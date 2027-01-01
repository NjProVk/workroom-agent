"""Persistent subprocess protocol. stdout is JSONL; engine diagnostics use stderr.

No Qt imports here. One process owns all core globals, permissions and MCP clients
for exactly one conversation. A stdin thread can answer blocking tool questions.
"""
from __future__ import annotations

if __name__ == "__main__":  # both before every other import: they decide where their code comes from
    from sim_gui.own_packages import alone
    alone()

from sim_gui.engine import quick_start

if __name__ == "__main__":
    quick_start.begin()

import asyncio
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys
import threading
import time
import traceback
import uuid

_output = sys.stdout
sys.stdout = sys.stderr
_output_lock = threading.Lock()


PLANNING_OFF = ("Planning is off for this turn: no separate plan was made. Work out the steps yourself as you go.")
SWITCH_TOLD = 2000  # tokens lost to another company on OpenRouter that are worth a line in the chat
CACHE_SLACK = 32  # tokens of a prompt's end that a server never finds in its cache
STOPPED_ANSWER = ("The user stopped your previous answer before it was finished: the history holds what you had "
                  "written until then.")
PLAN_MODE_OVER = ("Permission mode is no longer PLAN: you may make changes again (tools ask for approval as the "
                  "rules say).")


def unwrapped(payload):
    """A deferred tool called through use_tool (Settings -> Agent, "Fixed tool list") is shown and
    recorded as that tool's own call."""
    if not isinstance(payload, dict) or payload.get("name") != "use_tool":
        return payload
    args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
    inner = str(args.get("name") or "").strip()
    if not inner:
        return payload
    arguments = args.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            pass
    return {**payload, "name": inner, "args": arguments if isinstance(arguments, dict) else {}}
# The chat draws media an answer names (sim_gui/frontend/media.js); the agent is told how to name it.
MEDIA_NOTE = ("## Showing media\n"
              "To show the user an image, a GIF, a video or a sound, put it in your answer as a Markdown image on a "
              "line of its own: ![what it shows](path or https address). A path is absolute or relative to the working "
              "directory. The app draws the file in the chat, and a click opens it larger. Show a file when seeing it "
              "helps the user; never paste a file's bytes or base64 into the answer.")
TEMPORARY_FOLDER = (
    "This chat has no project folder. Your working directory, {folder}, is a temporary folder the app "
    "created for this chat in the system's Temp folder: it started empty and belongs to no project of the "
    "user's. Work and create files there. The system may clear Temp later, so when you make something the "
    "user will want to keep, say where it is and suggest moving it to a folder of their own.")
PREAMBLE_ON = ("Before each tool call, write one short sentence telling the user what you are about to do and why.")
PREAMBLE_OFF = ("You may call tools without writing anything first. Do not narrate routine steps; write text when it "
                "tells the user something new, and give the complete answer at the end.")


def emit(kind: str, payload=None):
    with _output_lock:
        _output.write(json.dumps({"type": kind, "payload": payload}, ensure_ascii=False, default=str) + "\n")
        _output.flush()


def command_stream():
    """The app's commands: a copy of the standard input, which is then pointed at nothing.

    On Windows, whatever looks at the standard input waits while a thread waits for a line on
    the same pipe, and loading numpy looks at it (the C runtime its libraries bring checks the
    standard handles as it starts). The reader of the commands is such a thread, so an engine
    that imported numpy stood still until the app's next command: at "Loading engine
    configuration" for good, once langchain 1.6 began to import numpy with its agents. Programs
    the engine starts do not inherit the commands either."""
    try:
        number = sys.stdin.fileno()
        copy = os.dup(number)
    except (AttributeError, OSError, ValueError):  # no file behind it: read it as it is
        return sys.stdin
    try:
        nothing = os.open(os.devnull, os.O_RDONLY)
        try:
            os.dup2(nothing, number)
        finally:
            os.close(nothing)
    except OSError:
        os.close(copy)
        return sys.stdin
    return os.fdopen(copy, "r", encoding=sys.stdin.encoding or "utf-8", errors=sys.stdin.errors or "strict")


# Servers that answer many requests at once; the others run on somebody's own computer.
CLOUD_PROVIDERS = {"openrouter", "anthropic", "openai"}


def preload():
    """The libraries every engine needs, loaded before the app says which chat this one is for: a
    process that waits with them starts a chat in a fraction of the time. Nothing here may depend on
    the chat's options; the settings some modules look at while they load are read anew afterwards."""
    try:
        from agent_sim.models import get_model
        get_model("agent")
        import agent_sim.embed, agent_sim.mcp_client.client, agent_sim.core.summarize  # noqa: E401,F401
        import agent_sim.core.working_memory, agent_sim.ui.prompt_bridge  # noqa: E401,F401
        import sim_gui.engine.desktop_tools, sim_gui.engine.subagents, sim_gui.engine.external_agents  # noqa: E401,F401
        import sim_gui.engine.model_gate, sim_gui.engine.turn_support, sim_gui.services.changes  # noqa: E401,F401
        # What a chat's start and its first request load in any case (initialize, turn).
        import sim_gui.engine.program_gate, sim_gui.engine.device_tools, sim_gui.engine.secret_guard  # noqa: E401,F401
        import sim_gui.engine.secret_keeper, sim_gui.engine.cache_summary, sim_gui.engine.compaction  # noqa: E401,F401
        import sim_gui.engine.subagent_questions, sim_gui.engine.script_guard, sim_gui.engine.command_snapshots  # noqa: E401,F401
        import sim_gui.engine.context_breakdown, sim_gui.engine.slot_keeper, sim_gui.engine.turn_timeline  # noqa: E401,F401
        import sim_gui.services.outputs, sim_gui.services.proxies  # noqa: E401,F401
        import agent_sim.core.model_info, agent_sim.core.session_io, agent_sim.core.plan_mode  # noqa: E401,F401
        import agent_sim.core.tool_args_stream, agent_sim.core.model_retry, agent_sim.core.session_history  # noqa: E401,F401
        import httpcore, openai.resources.chat.completions  # noqa: E401,F401
        from agent_sim.core import hosts
        from agent_sim.core.config import get_settings
        hosts.tls()
        load_vocabulary()
        get_settings.cache_clear()
    except Exception:  # the start itself meets the same trouble, and tells the user
        traceback.print_exc(file=sys.stderr)


def load_vocabulary():
    """With the vocabulary loaded the engine counts tokens by it from the start (summarize.py); without it, by
    the text's length."""
    try:
        import tiktoken
        restore = quick_start.vocabulary()
        try:
            tiktoken.get_encoding("cl100k_base")
        finally:
            restore()
    except Exception:
        traceback.print_exc(file=sys.stderr)


def one_at_a_time(options, provider) -> bool:
    """Whether the chats and their subagents ask the model in turn (Settings -> Model): a local server
    with one slot needs that; in a cloud they would only wait for each other."""
    return bool(options.get("single_model_stream", True)) and provider not in CLOUD_PROVIDERS


class Worker:
    def __init__(self):
        self.loop = None
        self.queue = None
        self.control = None
        self.model = None
        self.pending = {}
        self.lock = threading.RLock()
        self.shutting_down = False
        self.permission_context = None
        self.secrets = None  # the hidden secrets' values at the tool calls (engine/secret_keeper.py)
        self.locks = None  # Settings -> Locks (engine/lock_guard.py)
        self.device_gate = None  # Settings -> Devices (engine/device_tools.py)
        self.attended = True  # the user is there to answer a card (not a schedule, a webhook, a scheme)
        # The permission mode as the app knows it; the engine changes it too (a plan approved).
        self.mode_told = None
        self.subagent_managers = []
        self.changes_dirty = False
        self.final_changes = None
        self.job_states = {}
        self.options = {}
        self.planning = True
        self.previous_tools = []
        self.shown_notes = set()
        self.told_titles = None  # the note titles the agent was last told (with a user message)
        # The permission mode and the tools that ask, as the agent was last told (with a user message).
        self.told_permissions = None
        # What the model server says the chat holds; the engine's own figure is an estimate.
        self.server_tokens = None
        self.meter = None
        # Where the next turn starts: the first request of this turn as the server counted it,
        # plus the answer that joins the history. Tool results of a turn are not kept.
        self.turn_prompt = None
        self.next_start = None
        self.model_host, self.api_key, self.provider = "", "", ""
        # The system prompt the user picked in the composer; it rides on each message the user
        # sends, and stays for the turns the app starts itself (set_role_prompt).
        self.role_prompt = ""
        # The project's instructions as this chat's system prompt holds them (shown_instructions).
        self.instructions_state = None
        # Hears subagents' questions and approvals before the user does.
        self.desk = None
        # Things that happened between turns (the user stopped a background command): told with the next message.
        self.app_notes = []
        # Messages for the agent that arrived while it works, held until its current step ends so
        # they do not cut its reasoning off (Settings -> Agent; the app says so with each message).
        self.held = []
        self.steering_wait = True
        # For a moment a message just sent can be cancelled (Settings -> General): no tool runs until
        # it no longer can (settled). taken: the last message cancelled, by its id; before: what the
        # engine held before the message, to go back to.
        self.settled = threading.Event()
        self.settled.set()
        self.taken, self.before = "", None
        # The calls of the current turns, by id (the call an approval is about).
        self.recent_calls = {}
        self.latest_calls = {}  # by tool name, for calls a server sent without an id
        # The engine's newest file checkpoint when the turn began: what this turn changed comes after.
        self.history_mark, self.history_missed = None, 0
        self.known_path = self.known_kept = None  # what the agent last saw of the project's files
        # The turn limit and the loop guard (Settings -> Agent), asked before every tool call.
        from sim_gui.engine.turn_guard import TurnGuard
        self.guard = TurnGuard(self)
        # What the main agent's model calls of this turn read and wrote, as the server counted it.
        self.turn_usage = {"calls": 0, "prompt": 0, "completion": 0}
        # What this turn's model calls cost, as OpenRouter counts it (dollars; subagents and the
        # compactor too), how many it priced, and the company that served the main agent.
        self.turn_cost = {"usd": 0.0, "calls": 0}
        self.turn_provider = ""
        self.turn_switches = []
        # Each of this turn's model calls: how much of its prompt came from the server's cache, and
        # what the server held after the agent's last call (None: no call yet in this engine).
        self.turn_cache = []
        self.turn_tokens = {}
        self.cache_held = None
        self.cache_provider = ""  # the company on OpenRouter that answered last: the cache is there
        self.refused = False  # the server turned the agent's request away since its last answer
        # Of that, the last call's prompt alone, and whether its answer began with reasoning.
        self.cache_prompt, self.cache_reasoned = None, False
        # How fast the server says it wrote the turn's last answer (tokens a second), when it says.
        self.turn_speed = 0
        # The turn's timeline (Settings -> Extensions, "Turn timeline"); None when it is off.
        self.timeline = None
        # The user's hooks, the hunk review and the copies before console commands (Settings).
        self.user_hooks = self.hunk_review = self.command_copies = None
        self.hook_notes = []
        # What the user ran in the chat's console since the agent was last told (Settings -> Console).
        self.terminal_note = ""
        # What the project's library has beyond the list in the system prompt, and how much of it the agent was told.
        self.library_changes = self.told_library = None
        # Deep research's brief: its texts while the user is there to answer one, else None.
        self.brief_texts = None
        # Settings -> Generation: foreign scripts found in this turn's answers and calls.
        self.script_notes = []
        # KV-cache slots of a llama.cpp server (None: not asked yet; 0: unknown or not llama.cpp).
        self.llama_total = None

    def server_context(self, prompt, completion=0):
        """The server's count at the end of a model call: the prompt it read plus the answer.
        Between calls the meter grows on its own; here it is set right."""
        from sim_gui.engine.subagents import CURRENT_OBSERVER, CURRENT_SUBAGENT, SIDE_REQUEST
        from agent_sim.core.summarize import SUMMARIZING
        total = prompt + completion
        observer = CURRENT_OBSERVER.get()
        if observer is not None and not SUMMARIZING.get() and not SIDE_REQUEST.get():
            observer.usage(prompt, completion)  # a subagent's own conversation has its own meter
            return
        if CURRENT_SUBAGENT.get() is not None or SUMMARIZING.get() or SIDE_REQUEST.get() or total <= 0:
            return  # a subagent's own conversation, the compactor, or the main agent answering a subagent
        self.server_tokens = total
        self.turn_usage["calls"] += 1
        self.turn_usage["prompt"] = prompt
        self.turn_usage["completion"] += completion
        if self.meter is not None:
            if self.turn_prompt is None:
                self.turn_prompt = prompt
            self.meter.sync(total)
        emit("telemetry", {"context_used": total, "context_exact": True})

    def background_finished(self, task):
        """A command the agent started in the background has ended (called from its thread).
        While the agent works, the result joins its next step; once it has answered, the app
        starts a new turn with it (Settings -> Agent)."""
        if self.shutting_down or task.status == "stopped" or task.delivered or task.waiting:
            return  # stopped by the agent itself, or it is already waiting on this task
        from agent_sim.core.background_tasks import background_tasks
        text = background_tasks.notice(task)
        detail = f"{task.label or task.id} · {task.status}"
        if self.control is not None and self.control.running:
            if self.steering_wait:
                self.hold(text)  # joins the next step, without cutting the current one off
            else:
                self.control.push_inject(text)
            emit("notice", {"key": "backgroundDone", "detail": detail})
        else:
            emit("background_done", {"task_id": task.id, "text": text, "detail": detail})

    def subagent_finished(self, job, report):
        """A subagent the agent left in the background has ended: told as a background command's end
        (background_finished), with its report."""
        if self.shutting_down:
            return
        name = str(job.get("name") or job.get("id") or "")
        text = f"[Background task {job.get('id')} has finished: the subagent {name} you left in the background.]\n{report}"
        if self.control is not None and self.control.running:
            if self.steering_wait:
                self.hold(text)
            else:
                self.control.push_inject(text)
            emit("notice", {"key": "backgroundSubagentDone", "detail": name})
        else:
            emit("background_done", {"task_id": str(job.get("id") or ""), "text": text, "detail": name, "key": "backgroundSubagentDone"})

    @staticmethod
    def switched_off(options):
        """Tools switched off (Settings, a scheme block's MCP tools) as deny rules: the engine reloads
        its MCP tools whenever a server restarts and must never bring one of them back, nor run it
        through tool_search or a subagent."""
        return [str(name) for name in (options or {}).get("disabled_tools") or [] if name and name != "mcp_restart"]

    def answer_all_on_stop(self):
        """Stop (or the app closing) answers every open question: it refuses an approval, and says
        nothing to a question that wants words (a guard's card, ask_user), which must never hear "n"
        as the user's; a request to the app gets no answer."""
        with self.lock:
            for pending in self.pending.values():
                kind = pending.get("kind")
                pending["value"] = "" if kind == "text" else None if kind == "app" else "n"
                pending["event"].set()

    def guard_note(self, text):
        """A word to the agent from the turn guard (or the user's own words given with a choice):
        it joins the next step without cutting the current one off."""
        if self.steering_wait:
            self.hold(text)
        elif self.control is not None:
            self.control.push_inject(text)

    def stop_turn(self):
        if self.control is not None:
            self.control.request_cancel()

    @staticmethod
    def last_checkpoint():
        try:
            from agent_sim.core.file_history import get_file_history
            snapshots = get_file_history().snapshots
            return snapshots[-1] if snapshots else None
        except Exception:
            return None

    @staticmethod
    def missed_copies():
        try:
            from agent_sim.core.file_history import get_file_history
            return get_file_history().missed
        except Exception:
            return 0

    def publish_turn_files(self):
        """The files this turn changed with the file tools (subagents included), with the copies
        the engine kept of them: the app can show them and put them back."""
        try:
            from agent_sim.core.file_history import get_file_history
            snapshots = list(get_file_history().snapshots)
        except Exception:
            return
        # The oldest checkpoints are dropped past the engine's limit, so the turn's start is found by
        # the checkpoint itself; when even that one was dropped, every one left is newer.
        mark = self.history_mark
        # The engine keeps a bounded number of copies: when the turn's first one is gone (the mark
        # was dropped), the earliest writes of this turn have no copy left and the turn cannot be
        # put back whole.
        complete = (mark is None or mark in snapshots) and self.missed_copies() == self.history_missed
        if mark is not None:
            snapshots = snapshots[snapshots.index(mark) + 1:] if mark in snapshots else snapshots
        # A console command's changes go where they happened among the file tools' writes: after the
        # write that came last before the command ended (or before all of this turn's writes).
        if self.command_copies is not None:
            # A stopped command's changes are copied now, after this turn's last write.
            self.command_copies.finish(snapshots[-1] if snapshots else None)
        commands = self.command_copies.take() if self.command_copies is not None else []
        shown = ("path", "backup", "after_hash", "command", "by", "ignored", "folder")
        files = [{key: row[key] for key in shown if key in row} for row in commands
                 if not any(row["anchor"] is item for item in snapshots)]
        for item in snapshots:
            files.append({"path": str(item.path), "backup": str(item.backup) if item.backup else "", "after_hash": item.after_hash,
                          **({"moved": str(item.moved)} if item.moved else {}), **({"folder": str(item.folder)} if item.folder else {})})
            files.extend({key: row[key] for key in shown if key in row} for row in commands if row["anchor"] is item)
        # A file the turn made for a check of its own and put away again is no change.
        first, last = {}, {}
        for row in files:
            first.setdefault(row["path"], row)
            last[row["path"]] = row
        files = [row for row in files if first[row["path"]].get("backup") or last[row["path"]].get("after_hash") or row.get("moved")]
        beyond = self.command_copies.beyond if self.command_copies is not None else {}
        followed = bool(self.command_copies is not None and self.command_copies.usable and not self.command_copies.missed
                        and not set(beyond.values()) - {"made", "history", "lost"})
        if files or followed or beyond:
            # followed: every command's changes were looked for, so what is not among the files was not changed.
            # beyond: where the commands of the turn worked and their changes are not among the files, and why.
            emit("turn_files", {"files": files, "complete": complete, "followed": followed,
                                "beyond": [{"path": str(path), "why": why} for path, why in beyond.items()]})

    def ask_choice(self, message, options, timeout, source):
        """A question with answers to pick; None when nobody answered within timeout seconds."""
        deadline = time.monotonic() + max(10, int(timeout or 0))
        answer = self.question("text", message, list(options), check=lambda: time.monotonic() >= deadline,
                               extra={"timeout": max(10, int(timeout or 0)), "source": source})
        return None if answer is True else answer

    def hold(self, text, identifier=None):
        """identifier: of a message somebody wrote; the app's own notices have none."""
        with self.lock:
            self.held.append({"id": identifier, "text": text})
        self.tell_waits()

    def tell_waits(self):
        """A step that only waits (for a command in the background, a pause) ends once somebody has written: it is read now
        and not when the build is over. What the app itself notes can wait."""
        if self.control is not None:
            self.control.message_waiting = any(row["id"] for row in self.held)

    def take_held(self):
        """The held messages' texts, now on their way to the agent; the app hears which ones."""
        with self.lock:
            held, self.held = self.held, []
        self.tell_waits()
        delivered = [row["id"] for row in held if row["id"]]
        if delivered:
            emit("steering_delivered", {"ids": delivered})
        return [row["text"] for row in held]

    def send_now(self, identifier):
        """The user does not want a held message to wait for the agent's step to end: it goes in
        now, even if that cuts the agent's reasoning short."""
        with self.lock:
            found = next((row for row in self.held if row["id"] == identifier), None)
            if found is not None:
                self.held.remove(found)
        if found is None or self.control is None:
            return
        self.tell_waits()
        self.control.push_inject(found["text"])
        emit("steering_delivered", {"ids": [identifier]})

    def take_back(self, identifier):
        """The user took a message back before it reached the agent: it never will."""
        with self.lock:
            found = next((row for row in self.held if row["id"] == identifier), None)
            if found is not None:
                self.held.remove(found)
        self.tell_waits()
        emit("steering_taken", {"id": identifier, "ok": found is not None})

    # What a cancelled message leaves in no trace: told to the agent with it, they are told again.
    TOLD = ("app_notes", "terminal_note", "told_titles", "told_library", "told_permissions", "instructions_state", "shown_notes",
            "previous_tools", "next_start", "server_tokens")

    def remember(self, identifier):
        from copy import copy
        from agent_sim import embed
        self.before = (identifier, {name: copy(getattr(self, name)) for name in self.TOLD}, embed.state(self.model))

    def undo(self, identifier):
        """The message was cancelled, and its turn has ended (stopped, or by itself): the engine is as it was before it."""
        from agent_sim import embed
        if self.before is not None and self.before[0] == identifier:
            _, told, state = self.before
            for name, value in told.items():
                setattr(self, name, value)
            embed.go_back(self.model, state)
            self.before = None
            try:
                self.snapshot()
            except OSError as exc:
                emit("notice", "Memory snapshot could not be saved: " + str(exc))
        self.settled.set()
        emit("turn_undone", {"id": identifier})
        self.publish_breakdown()

    def wait_settled(self, identifier) -> bool:
        """Until the message cannot be cancelled any more; False when it was, or its turn is stopped."""
        end = time.monotonic() + 30  # the app says when; should it not, the agent is not left standing
        while not self.settled.wait(0.05) and time.monotonic() < end:
            if self.taken == identifier or (self.control.running and self.control.cancel.is_set()):
                return False
        return self.taken != identifier

    def hold_tool(self, _payload):
        """The hook before every tool: a message that can still be cancelled has changed nothing."""
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        if self.settled.is_set() or CURRENT_SUBAGENT.get() is not None:  # a subagent at work since an earlier message
            return None
        identifier = self.before[0] if self.before else ""

        def wait():
            return None if self.wait_settled(identifier) else {"behavior": "deny", "reason": "The user cancelled the message."}
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return wait()
        return asyncio.to_thread(wait)

    def mask_secrets(self, values):
        """Settings -> Locks -> Secrets: which models are kept from the secrets, and the user's own list."""
        if isinstance(values, dict):
            from sim_gui.engine.secret_mask import MASK
            MASK.configure(values.get("mode"), values.get("words"), getattr(self, "known_keys", ()), getattr(self, "mask_salt", b""),
                           values.get("secrets") or (), values.get("names_mode") or "all", values.get("hosts"))
            missing = ", ".join(str(name) for name in values.get("missing") or [] if values.get("names_mode") != "off")
            if missing and missing != getattr(self, "told_missing", ""):
                self.event("notice", {"key": "secretsMissing", "detail": missing})
            self.told_missing = missing

    @staticmethod
    def compaction_keep(keep):
        """What every compaction keeps: the user's standing instructions, the messages they
        pinned and whether the replaced messages are saved. It comes with each message, and at
        once when a message is pinned while the agent works."""
        if isinstance(keep, dict):
            from agent_sim import embed
            embed.set_compaction_keep(instructions=str(keep.get("instructions") or "")[:4000],
                                      pinned=[row for row in keep.get("pinned") or [] if isinstance(row, dict)][:30],
                                      archive=bool(keep.get("archive")))

    def compacted(self, after):
        """After compaction the context starts again from its compacted size."""
        self.server_tokens = self.next_start = None
        self.told_permissions = None  # the summary may not keep it: told again with the next message
        self.told_titles = None  # so are the titles of the notes
        self.told_library = None  # and the documents that came to the library
        if self.instructions_state is not None:
            # And what changed in the project's notes since the copy in the system prompt.
            self.instructions_state["told"] = self.instructions_state["shown"]
            self.keep_instructions()
        if getattr(getattr(self, "desktop_tools", None), "research", None) is not None:
            self.desktop_tools.research.after_compaction()
        if self.meter is not None:
            self.meter.base, self.meter.added, self.meter.synced = max(0, after), 0.0, False
            self.turn_prompt = None
        emit("telemetry", {"context_used": after, "context_exact": False})

    async def command(self, text):
        from agent_sim.core.chat_commands import compact_report, handle_chat_control
        from agent_sim.core.summarize import GAUGE, estimate_tokens
        word, _, argument = text.strip().partition(" ")
        memory = getattr(self.model, "memory", None)
        llm = getattr(self.model, "_llm", None)
        if word.lower() == "/compact" and memory is not None and llm is not None:
            # In the engine's own loop, with the model writing the summary; the rest of the
            # text says what the summary should keep in most detail.
            self.control.reset_for_turn()
            try:
                result = await memory.acompact(llm, force=True, instructions=argument.strip(), trigger="manual")
            finally:
                self.control.finish()
            emit("notice", compact_report(result))
        else:
            with __import__("agent_sim.ui.prompt_bridge", fromlist=["prompt_handler"]).prompt_handler(self.question):
                result = await asyncio.to_thread(handle_chat_control, text, self.model, self.control)
            emit("notice", result or "This command is not available in Desktop.")
        # /compact and /clear change the history; the server's last count no longer holds.
        self.server_tokens = self.next_start = None
        if memory is not None:
            emit("telemetry", {"context_used": GAUGE.scale(estimate_tokens(memory.get_all())), "context_exact": False})
        self.snapshot()
        emit("turn_finished")
        self.publish_breakdown()

    writing = None  # the tool whose call is being written, as the app was last told
    name_chat = False  # the turn's message asks for the chat's title (sim_gui/services/chat_titles.py)

    def event(self, kind, payload=None):
        if kind == "tool_args" and isinstance(payload, dict):
            # The app says which tool is being written; the arguments so far would go whole with every piece of them.
            if payload.get("name") == self.writing:
                return
            self.writing = payload.get("name")
            payload = {"name": self.writing}
        elif kind not in {"stats", "status"}:
            self.writing = None
        if kind == "tool_call":
            payload = unwrapped(payload)
        elif kind == "subagent_event" and isinstance(payload, dict) and isinstance(payload.get("event"), dict) \
                and payload["event"].get("type") == "tool_call":
            payload = {**payload, "event": {**payload["event"], "payload": unwrapped(payload["event"].get("payload"))}}
        # The calls of this turn by id: an approval card names the call it is about.
        inner = payload.get("event") if kind == "subagent_event" and isinstance(payload, dict) else None
        call = payload if kind == "tool_call" else (inner.get("payload") if isinstance(inner, dict) and inner.get("type") == "tool_call" else None)
        if isinstance(call, dict) and call.get("call_id"):
            self.recent_calls[str(call["call_id"])] = {"name": str(call.get("name") or ""), "args": call.get("args") or {}}
            while len(self.recent_calls) > 200:
                self.recent_calls.pop(next(iter(self.recent_calls)))
        if isinstance(call, dict) and call.get("name"):
            # A server that gives its calls no id: the card still names the latest call of that tool.
            self.latest_calls[str(call["name"])] = {"name": str(call["name"]), "args": call.get("args") or {}}
        if kind == "tool_result":
            payload = self.outputs.capture(payload if isinstance(payload, dict) else {"content": payload})
            self.changes_dirty = True
        if kind == "subagent_event" and payload.get("event", {}).get("type") == "tool_result":
            self.changes_dirty = True
        if kind == "notice" and isinstance(payload, dict) and payload.get("group") == "model-retry":
            self.refused = True
        if self.timeline is not None:
            self.on_timeline(kind, payload, inner)
        emit(kind, payload)
        if kind == "tool_result":
            self.sync_mode()
        if kind == "tool_result" and self.hook_notes:
            self.flush_hook_notes()

    def on_timeline(self, kind, payload, inner):
        """Tools and subagents on the turn's timeline."""
        line = self.timeline
        if kind in {"tool_call", "tool_result"} and isinstance(payload, dict):
            # The main agent's calls may come without an id: then the name pairs them.
            identifier = payload.get("call_id") or payload.get("id") or payload.get("tool_call_id") or "name:" + str(payload.get("name") or "")
            if kind == "tool_call":
                line.tool_start(identifier, payload.get("name"))
            else:
                line.tool_end(identifier, str(payload.get("content") or "").startswith(("Error", "Tool call denied")))
        elif kind == "subagent_status" and isinstance(payload, dict):
            line.subagent(payload)
        elif kind == "notice" and isinstance(payload, dict) and payload.get("group") == "model-retry":
            line.retry(payload)
        elif isinstance(inner, dict) and inner.get("type") == "notice" and (inner.get("payload") or {}).get("group") == "model-retry":
            line.retry(inner["payload"], agent=payload.get("id"))
        elif isinstance(inner, dict) and inner.get("type") in {"tool_call", "tool_result"}:
            data = inner.get("payload") if isinstance(inner.get("payload"), dict) else {}
            if data.get("name") == "subagent_setup":
                return
            if inner["type"] == "tool_call":
                line.tool_start(data.get("call_id"), data.get("name"), agent=payload.get("id"))
            else:
                line.tool_end(data.get("call_id"), str(data.get("content") or "").startswith(("Error", "Tool call denied")))

    def cache_summary(self):
        """How much of the turn's prompts the server had in its cache, for the answer to show:
        the turn's totals, the first call's split (where a lost cache costs most), and the call
        that read the most anew with what probably made it."""
        calls = self.turn_cache
        if not calls:
            return {}
        worst = max(calls, key=lambda row: (row["lost"], row["fresh"]))
        totals = {}
        if any("cache_write" in row for row in calls):
            totals = {"cache_write": sum(row.get("cache_write", 0) for row in calls),
                      "cache_read": sum(row["cached"] for row in calls)}
        return {"cache": {**totals, "calls": len(calls), "cached": calls[0]["cached"], "cached_all": sum(row["cached"] for row in calls), "fresh_first": calls[0]["fresh"],
                          "fresh": sum(row["fresh"] for row in calls), "lost": worst["lost"], "worst": worst["fresh"],
                          "cause": worst["cause"], "rows": calls[-40:]}}

    def hook_feedback(self, text, key="hookFeedback"):
        """What a hook (or the hunk review) has to tell the agent about a tool call. It is told once
        that call's result is in: a word slipped in while the call still runs would take the
        result's place."""
        emit("notice", {"key": key, "detail": text[:300]})
        self.hook_notes.append(text)

    def flush_hook_notes(self, later=False):
        notes, self.hook_notes = self.hook_notes, []
        for note in notes:
            if not later and self.control is not None and self.control.running:
                self.control.push_inject(note)
            else:
                self.app_notes.append(note)  # told with the next message

    def add_tokens(self, usage, who):
        """Every model call of the turn in its sum, by who made it: the agent itself, its helpers
        (subagents, answers to them) or a compaction's summary. What a chat would cost elsewhere is
        counted from these (sim_gui/services/what_if.py); one made after the turn joins the last answer."""
        prompt, cached = int(usage.get("prompt") or 0), int(usage.get("cached") or 0)
        row = {"calls": 1, "cached": cached, "fresh": max(0, prompt - cached), "written": int(usage.get("completion") or 0)}
        if self.meter is None:
            emit("extra_tokens", {"who": who, **row})
            return
        total = self.turn_tokens.setdefault(who, {"calls": 0, "cached": 0, "fresh": 0, "written": 0})
        for key, value in row.items():
            total[key] += value

    def on_usage(self, usage, url=None):
        """The server's counts for one model call: the context meter, and how much of the prompt it
        took from its cache (the chat's own agent only; each answer shows it)."""
        self.add_cost(usage.get("cost"))
        self.server_context(usage["prompt"], usage["completion"])
        from sim_gui.engine.subagents import CURRENT_SUBAGENT, SIDE_REQUEST
        self.subagent_cost(CURRENT_SUBAGENT.get(), usage.get("cost"))
        from agent_sim.core.summarize import SUMMARIZING
        helper = CURRENT_SUBAGENT.get() is not None or SIDE_REQUEST.get()
        from sim_gui.engine.model_gate import host_key
        if url is None or host_key(url) == host_key(self.model_host):  # not another model the agent consults
            self.add_tokens(usage, "summaries" if SUMMARIZING.get() else "helpers" if helper else "main")
        if helper or SUMMARIZING.get():
            return
        if usage.get("cached") is not None or usage.get("fresh") is not None:
            # What the server held after the last call (its prompt and answer) but did not use now:
            # read again for nothing. New text (the user's message, a tool's result) is not lost.
            cached = usage.get("cached") or 0
            held = self.cache_held
            if held is not None and self.cache_reasoned and self.turn_usage["calls"] <= 1 and not usage.get("claude_cache"):
                # A new turn does not send the last answer's reasoning back, and the answer came
                # after it: the server can find the last prompt in its cache, nothing of the answer.
                held = self.cache_prompt
            lost = max(0, held - cached) if held is not None else 0
            if lost < CACHE_SLACK:
                lost = 0  # the few tokens a chat template ends a prompt with
            row = {"cached": cached, "fresh": usage.get("fresh") or 0, "lost": lost,
                   "prompt": usage.get("prompt") or 0, "cause": usage.get("cause") or ""}
            if lost and row["cause"] != "model" and self.switched(usage, lost):
                row["cause"] = "provider"
            elif lost and not row["cause"] and (self.refused or self.in_a_cloud()):
                # No chat of the user's takes the place in a cloud: it keeps a cache for minutes, on one of its machines.
                row["cause"] = "refused" if self.refused else "cloud"
            if usage.get("claude_cache"):
                row["cache_write"] = usage.get("cache_write", 0)
            restored = (usage.get("slot_cache") or {}).get("restored")
            if restored:
                row["restored"] = restored  # loaded back from the server's disk before this call
            self.turn_cache.append(row)
        self.refused = False
        self.turn_speed = usage.get("speed") or self.turn_speed
        self.turn_provider = usage.get("provider") or self.turn_provider
        self.cache_provider = usage.get("provider") or self.cache_provider
        # Claude caches the input prefix only, not the newly generated output.
        self.cache_held = ((usage.get("cached") or 0) + usage.get("cache_write", 0) if usage.get("claude_cache")
                           else (usage.get("prompt") or 0) + (usage.get("completion") or 0))
        self.cache_prompt, self.cache_reasoned = usage.get("prompt") or 0, bool(usage.get("reasoned"))

    def in_a_cloud(self) -> bool:
        from agent_sim.core.hosts import is_local
        return self.provider in {"openrouter", "anthropic"} or bool(self.model_host) and not is_local(self.model_host)

    def switched(self, usage, lost):
        """OpenRouter gave this request to another company than the last one: the chat's cache stayed
        there. The chat says so where it happened, with the status the first company refused with;
        a chat thrown back and forth between the two says it once a turn."""
        before, now = self.cache_provider, usage.get("provider") or ""
        if not before or not now or before == now:
            return False
        refused = usage.get("refused") or []
        status = next((row["status"] for row in refused if row["provider"].lower() == before.lower()), 0)
        told = any((row["from"], row["to"]) == (before, now) for row in self.turn_switches)
        self.turn_switches.append({"from": before, "to": now, "status": status, "lost": lost})
        if lost >= SWITCH_TOLD and not told:
            key = "providerSwitched" + ("429" if status == 429 else "Error" if status else "")
            emit("notice", {"key": key, "before": True, "params": {"from": before, "to": now, "status": status, "tokens": lost}})
        return True

    @staticmethod
    def subagent_cost(agent, cost):
        """A subagent's call priced by the server (OpenRouter): added to the subagent's own sum, in its
        row; the app keeps the sum, so a subagent continued by a later engine adds to it."""
        if agent is None or not isinstance(cost, (int, float)) or isinstance(cost, bool) or cost < 0:
            return
        identifier = str(agent.get("id") if isinstance(agent, dict) else agent)
        emit("subagent_event", {"id": identifier, "event": {"type": "telemetry", "payload": {"cost_add": round(float(cost), 8)}}})

    def add_cost(self, cost):
        """One model call's price (OpenRouter's figure): the turn's sum while a turn runs, shown as it
        grows; a call after the turn (a subagent still at work) is added to the last answer."""
        if not isinstance(cost, (int, float)) or isinstance(cost, bool) or cost < 0:
            return
        if self.meter is None:
            emit("extra_cost", {"usd": round(float(cost), 8)})
            return
        self.turn_cost["usd"] += float(cost)
        self.turn_cost["calls"] += 1
        emit("telemetry", {"cost_turn": round(self.turn_cost["usd"], 8)})

    def read_commands(self, commands):
        for line in commands:
            try:
                command = json.loads(line)
                kind = command.get("type")
                if command.get("from_chat"):
                    self.heard_from = str(command["from_chat"])  # another chat's agent wrote this (rule_of_two.py)
                if kind == "answer":
                    with self.lock:
                        pending = self.pending.get(command.get("id"))
                        if pending:
                            pending["value"] = command.get("value")
                            pending["event"].set()
                elif kind in {"cancel", "shutdown"}:
                    if kind == "shutdown":
                        self.shutting_down = True
                    if self.control:
                        self.control.request_cancel()
                    self.answer_all_on_stop()
                    if kind == "shutdown":
                        self.loop.call_soon_threadsafe(self.queue.put_nowait, command)
                elif kind == "settle":
                    self.settled.set()
                elif kind == "undo":
                    # Its turn stops; what it left is put back in the engine's own loop, after the turn (undo).
                    self.taken = str(command.get("id") or "")
                    if self.control:
                        self.control.request_cancel()
                    self.loop.call_soon_threadsafe(self.queue.put_nowait, command)
                elif kind == "inject_cancel":
                    self.take_back(str(command.get("id") or ""))
                elif kind == "inject_now":
                    self.send_now(str(command.get("id") or ""))
                elif kind == "permission_rules" and self.permission_context:
                    # Rules changed in Settings (or "deny always" on a card): at once, no new engine.
                    for name in ("allow", "ask", "deny"):
                        rules = getattr(self.permission_context, name + "_rules")
                        rules[:] = [str(rule) for rule in command.get(name) or []]
                    self.permission_context.deny_rules.extend(self.switched_off(self.options))
                    if "web_allow_hosts" in command:  # a local address allowed always, on a card or in Settings
                        from agent_sim.mcp_client import local_access
                        local_access.set_listed(command.get("web_allow_hosts") or [])
                elif kind == "ask_again":  # "any until the chat ends" taken back in the menu of permissions
                    from agent_sim.core.confirmation import ask_again
                    ask_again(command.get("tools") or [])
                elif kind == "program_files" and hasattr(self, "program_files"):
                    self.program_files.paths = [str(path) for path in command.get("paths") or []]
                elif kind == "mask":  # the list of secrets changed in Settings: from the next request on
                    self.mask_secrets(command.get("mask"))
                elif kind == "keep":
                    self.compaction_keep(command.get("keep"))
                elif kind == "inject" and self.control:
                    if self.locks is not None and (command.get("locks_sent") or command.get("locks_given")):
                        self.locks.sent_by_user(command.get("locks_sent"), command.get("locks_given") or ())
                    if command.get("wait"):
                        self.hold(command.get("text", ""), command.get("id"))
                    else:
                        self.control.push_inject(command.get("text", ""))
                elif kind == "stop_tool" and self.control:
                    emit("notice", self.control.request_tool_cancel())
                elif kind == "tool_background" and self.control:
                    # Ended meanwhile, there is nothing to send there. message: another chat's agent waits for this one
                    # to read what it wrote, so everything the step runs goes there, and not the latest command alone.
                    while self.control.request_tool_background() and command.get("message"):
                        pass
                elif kind == "stop_thinking":
                    # The chat's own agent, or the subagent the user stopped in its tab.
                    from sim_gui.engine.model_gate import THINKING
                    THINKING.request(str(command["subagent"]) if command.get("subagent") else None)
                elif kind == "goal_check" and self.loop is not None:
                    self.loop.call_soon_threadsafe(lambda cmd=command: asyncio.ensure_future(self.goal_check(cmd)))
                elif kind == "end_pause" and hasattr(self, "desktop_tools"):
                    self.desktop_tools.end_pause()
                elif kind == "mcp_rules" and hasattr(self, "desktop_tools"):
                    self.desktop_tools.rules[:] = command.get("rules", [])
                elif kind == "permission" and self.permission_context:
                    if command.get("mode") in {"default", "plan", "acceptEdits", "bypassPermissions"}:
                        self.set_mode(command["mode"])
                elif kind == "subagent_cancel":
                    for manager in self.subagent_managers:
                        if command.get("id") in manager.jobs:
                            manager.cancel(command["id"])
                elif kind == "context_breakdown":
                    self.publish_breakdown(bool(command.get("exact")))
                elif kind == "subagent_stop_tool":
                    self.stop_subagent_tool(str(command.get("id", "")), str(command.get("reason") or ""))
                elif kind == "subagent_answer_now":
                    self.subagent_answer_now(str(command.get("id", "")))
                elif kind == "subagent_inject":
                    self.subagent_message(str(command.get("id", "")), str(command.get("text") or ""), str(command.get("message") or ""))
                elif kind == "subagent_inject_cancel":
                    self.subagent_take_back(str(command.get("id", "")), str(command.get("message") or ""))
                elif kind == "background_stop":
                    threading.Thread(target=self.stop_background, args=(str(command.get("task_id", "")),),
                                     daemon=True, name="background-stop").start()
                else:
                    if kind in {"send", "command"}:
                        (self.settled.clear if command.get("undo") else self.settled.set)()
                    self.loop.call_soon_threadsafe(self.queue.put_nowait, command)
            except (ValueError, TypeError) as exc:
                emit("error", "Invalid GUI command: " + str(exc))
        self.shutting_down = True
        if self.control:
            self.control.request_cancel()
        self.loop.call_soon_threadsafe(self.queue.put_nowait, {"type": "shutdown"})

    def request(self, kind, payload, timeout=60):
        """Ask the desktop app for something without showing a card, such as starting a session."""
        identifier = uuid.uuid4().hex
        item = {"event": threading.Event(), "value": None, "kind": "app"}
        with self.lock:
            self.pending[identifier] = item
        emit(kind, {**payload, "id": identifier})
        try:
            item["event"].wait(timeout)
            return item["value"]
        finally:
            with self.lock:
                self.pending.pop(identifier, None)

    def ask_app(self, kind, payload, timeout, on_cancel=None):
        """request(), for a wait that may be long (a console command): a stopped turn ends it, and
        on_cancel tells the app to stop what it started."""
        identifier = uuid.uuid4().hex
        item = {"event": threading.Event(), "value": None, "kind": "app"}
        with self.lock:
            self.pending[identifier] = item
        emit(kind, {**payload, "id": identifier})
        deadline = time.monotonic() + timeout
        try:
            while not item["event"].wait(0.25):
                if self.control is not None and self.control.cancel.is_set():
                    if on_cancel:
                        emit(on_cancel, {"id": identifier})  # which of the waits ended
                        item["event"].wait(15)
                    break
                if time.monotonic() > deadline:
                    break
            return item["value"]
        finally:
            with self.lock:
                self.pending.pop(identifier, None)

    def set_mode(self, mode):
        """The mode the user chose in the app. Plan mode keeps the mode it was entered from, so an
        approved plan goes back to that one (the engine's own enter_plan_mode does the same)."""
        context = self.permission_context
        if mode == "plan" and context.mode != "plan":
            context.pre_plan_mode = context.mode
        elif mode != "plan":
            context.pre_plan_mode = None
        context.mode = self.mode_told = mode

    def sync_mode(self):
        """The engine changed the mode itself (the user approved a plan, the agent entered plan
        mode): the app hears of it, or its picker would say "Plan" while the agent edits files."""
        context = getattr(self, "permission_context", None)
        if context is not None and context.mode != getattr(self, "mode_told", None):
            self.mode_told = context.mode
            emit("permission_mode", context.mode)

    def card_reason(self, reason):
        """Why the engine's own card asks, in the interface's language where the app knows the
        reason: a rule of the user's (the engine writes its reasons in English, for the model)."""
        import re
        found = re.fullmatch(r"Confirmation required by rule: (.+?)(?: \(the (command|call|folder) (?:names )?(.+?)( is too large to look through, .+)?\))?",
                             str(reason or ""), re.S)
        if not found:
            return str(reason or "")
        from sim_gui.i18n import text
        return text(self.options.get("language"), "ruleAsks" + (found.group(2) or "").capitalize(),
                    rule=found.group(1), word=found.group(3) or "")

    def full_access(self, kind):
        """Full access means no approvals, including paths outside the sandbox, which the engine
        checks apart from the permission mode. The user's explicit ask rules still ask."""
        from sim_gui.engine.subagent_questions import HUMAN_KINDS
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        context = self.permission_context
        if kind == "text" or context is None or context.mode != "bypassPermissions":
            return False
        if kind == "hunks" and self.options.get("hunk_review_full_access", True):
            return False  # the user asked to see every file change, full access or not
        if kind in HUMAN_KINDS:
            return False  # a key or data on its way out, a tool swapped by its server: no going back
        if CURRENT_SUBAGENT.get() and self.options.get("subagents_permission_mode", "inherit") not in {"inherit", "bypassPermissions"}:
            return False
        return kind in {"path_read_confirm", "path_write_confirm"} or not context.ask_rules

    def question(self, kind, message, default=None, check=None, extra=None):
        if self.shutting_down or (self.control and self.control.cancel.is_set()):
            return "n" if kind != "text" else ""
        # A rule or a hook of the user's asks in full access too: the engine asks so of a deny it is not sure of as well.
        from agent_sim.core.confirmation import QUESTION_EXTRA
        users_word = bool((QUESTION_EXTRA.get() or {}).get("users_word"))
        if not users_word and self.full_access(kind):
            return "y"
        from agent_sim import embed
        current, more = embed.current_tool_call(), {}
        if self.device_gate is not None and current is not None:
            message, more = self.device_gate.named(kind, str(message))
            if kind != "text" and self.device_gate.knows():
                more = {**more, "at_computer": True}  # its yes lets the call go: subagent_questions.at_computer
        if self.secrets is not None:
            message = self.secrets.screen(str(message))  # a card also goes to the user's channels
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        from sim_gui.engine.subagent_questions import QUESTION_NOTE
        subagent = CURRENT_SUBAGENT.get()
        note = QUESTION_NOTE.get()
        if subagent is not None and self.desk is not None:
            # The main agent may settle it; otherwise the card says why it came to the user.
            answer, reason = self.desk.screen(kind, message, subagent)
            if answer is not None:
                return answer
            note = reason or note
        identifier = uuid.uuid4().hex
        item = {"event": threading.Event(), "value": None, "kind": "text" if kind == "text" else "approval"}
        with self.lock:
            self.pending[identifier] = item
        from sim_gui.engine.desktop_tools import CURRENT_MCP_CALL
        from agent_sim.core.run_control import get_active_control
        # What the engine's question carries beside its text (a local address a card can allow always).
        extra = {**(QUESTION_EXTRA.get() or {}), **more, **(extra or {})}
        extra.pop("users_word", None)
        active_control = get_active_control() or self.control
        from sim_gui.engine.turn_support import call_command, question_view
        # A text question's default carries the answers the agent offers (ask_user options).
        options = [str(row)[:120] for row in default][:8] if kind == "text" and isinstance(default, (list, tuple)) else None
        call = command = None
        if kind != "text" and current is not None:
            known = (self.recent_calls.get(str(current.call_id)) or self.latest_calls.get(str(current.name))
                     or {"name": current.name, "args": {}})
            # The card shows each argument's start (a command, a path); a long one (a file's new
            # text) is cut, not the call's arguments dropped as a whole.
            args = {key: (value[:1500] + " …" if isinstance(value, str) and len(value) > 1500 else value)
                    for key, value in (known.get("args") or {}).items()}
            text = json.dumps(args, ensure_ascii=False, default=str)
            call = {"name": known.get("name") or current.name, "args": args if len(text) <= 12000 else {}}
            # The command as it will run, uncut, for the card's own line.
            command = call_command({"args": known.get("args") or {}})
            if command and call["name"] in ("run_command", "terminal_run"):
                from agent_sim.core.command_split import allow_patterns, deny_prefixes, lasting_patterns
                from agent_sim.core.permissions import looks_only, same_command
                # What "Deny always" and "until the end of the chat" offer; where no pattern can hold, that is this very command alone.
                call["deny"], call["allow"], call["same"] = deny_prefixes(command), allow_patterns(command), same_command(known.get("args") or {})
                # And "Always": in this project, in any of them, or whatever only looks, when this command does.
                call["always"], call["looks"] = lasting_patterns(command), looks_only(call["name"], known.get("args") or {})
            elif known.get("args"):
                from agent_sim.core.permissions import lasting_files
                call["files"] = lasting_files(call["name"], known["args"])
        # The engine's own card of a tool with no card of its own: drawn from the call itself.
        asked_call = ({"name": known.get("name") or current.name, "args": known.get("args") or {}}
                      if call is not None and extra.get("purpose") == "tool_permission" else None)
        # Lines the card draws in a block of its own (an MCP tool's change) leave its facts.
        dropped = set(extra.pop("view_drop", None) or ())
        seen = "\n".join(line for line in str(message or "").splitlines() if line not in dropped) if dropped else message
        view = question_view(seen, command, CURRENT_MCP_CALL.get(), call=asked_call, reason=self.card_reason(extra.get("reason") or ""),
                             plan=extra.get("plan"), plan_id=extra.get("plan_id") or "") if kind != "text" else None
        if view and view.get("diff"):
            message = str(message)[:6000]  # the change is whole in the card's own lines
        emit("question", {"id": identifier, "kind": kind, "message": message,
                          "default": None if options else default, "options": options or None,
                          "view": view,
                          "subagent_id": subagent["id"] if subagent else None, "subagent_name": subagent["name"] if subagent else None,
                          "mcp": CURRENT_MCP_CALL.get(), "note": note or None, "call": call, **(extra or {})})
        asked, waited = time.time(), None
        if self.timeline is not None:  # the time the user is waited for
            # An approval is named by its tool (the engine's own text is Russian); a question by its first line.
            waited = self.timeline.waiting(kind, asked, label=call["name"] if call else str(message or "").split("\n")[0])
        try:
            while not item["event"].wait(0.15):
                if self.shutting_down or (active_control and active_control.cancel.is_set()):
                    return "n" if kind != "text" else ""
                if check is not None and check():
                    return True
                # Switching to full access while a card is open answers it.
                if not users_word and self.full_access(kind):
                    return "y"
            if kind != "text" and self.device_gate is not None and str(item["value"]).lower() in {"y", "a", "true"}:
                self.device_gate.agree()
            return item["value"]
        finally:
            with self.lock:
                self.pending.pop(identifier, None)
            if self.command_copies is not None and call is not None and call.get("name") == "run_command":
                # Files other chats or the user changed while the card was open are not this command's.
                known = self.recent_calls.get(str(current.call_id)) or self.latest_calls.get("run_command") or {}
                self.command_copies.waited(known.get("args"))
            if self.timeline is not None:
                self.timeline.answered(waited)
            emit("question_resolved", {"id": identifier})

    @staticmethod
    def follow_language(language):
        """The engine's own texts (approvals, questions, notices) in the interface's language. It
        comes with the engine's start and again with each message, so a change needs no restart."""
        if language:
            from agent_sim import embed
            embed.set_language(str(language))

    @staticmethod
    def read_certificates():
        from agent_sim.core import hosts
        from sim_gui.engine import late_certificates
        late_certificates.read_ahead(hosts.tls())

    async def initialize(self, command):
        emit("status", {"startup": "Loading engine configuration"})
        if command.get("terminal"):  # the chat is written in a terminal: the agent works in that one's environment
            from agent_sim.core.child_env import as_in_a_terminal
            as_in_a_terminal(command["terminal"])
        os.environ.update(command.get("environment") or {})
        options = command["options"]
        self.options = options
        engine = Path(options["engine_path"]).resolve()
        project = Path(command["project"]).resolve(strict=True)
        runtime = Path(command["runtime_directory"]).resolve()
        runtime.mkdir(parents=True, exist_ok=True)
        self.runtime = runtime
        self.project = project
        try:
            # The system prompt the user chose for this chat, as the engine before this one had it.
            self.role_prompt = (runtime / "role-prompt.txt").read_text(encoding="utf-8")[:20000]
        except OSError:
            pass
        # A chat on a branch of its own works in another folder: its notebook is the project's.
        self.home_project = Path(command.get("home_project") or project)
        self.search_keys = (command.get("secrets") or {}).get("search_keys") or {}
        # Settings -> Research: the key of the user's own page-rendering server, for the
        # network server's environment only (sim_gui/services/mcp.py, network_env).
        self.render_key = str((command.get("secrets") or {}).get("render_key") or "")
        # Settings -> Bug bounty: where the app is asked whether the chat's security program lets an
        # address be reached, and the chat's token for it. Without them everything is refused.
        self.program = {"url": "http://127.0.0.1:9/", "token": "", **((command.get("secrets") or {}).get("program") or {})} \
            if options.get("program") else None
        self.program_gate = None
        from sim_gui.services.changes import ChangeTracker
        from sim_gui.services.outputs import Outputs
        self.outputs = Outputs(runtime, project)
        # The project's baseline is read while the MCP servers start: neither waits for the other.
        tracker = asyncio.create_task(asyncio.to_thread(ChangeTracker, project, runtime))
        project_file = runtime / "project.txt"
        project_file.write_text(str(project), encoding="utf-8")
        sys.path.insert(0, str(engine.parent))
        os.environ.update(AGENT_SIM_FILES_BASE_PATH=str(project), MCP_FILES_BASE_DIR=str(project),
                          AGENT_SIM_PROJECT_FILE=str(project_file))
        # A chat of a version before that asked without them goes on so (services/store.py, BEGAN).
        from agent_sim.tools.ask_user_tool import offer_places
        offer_places(bool(options.get("chat_began", True)))
        # A card is scrolled: the change of a file can be read to its end there before it is approved.
        from agent_sim.tools import file_tools
        file_tools.DIFF_PREVIEW_LINES, file_tools.DIFF_PREVIEW_CHARS = 5000, 200_000
        # Settings -> Proxies: the agent's commands go through the proxy chosen for them.
        from agent_sim.tools import console_tools
        from sim_gui.services.proxies import console_env, console_setup
        console_tools.COMMAND_ENV.clear()
        console_tools.COMMAND_ENV.update(console_env(options.get("proxies") or []))
        console_tools.POWERSHELL_SETUP = console_setup(options.get("proxies") or [])
        # One id for the chat's requests to OpenRouter across engine starts: the chat stays with the
        # provider that holds it in its cache (a new engine used to start a new session).
        from sim_gui.engine.turn_support import chat_session_id
        os.environ["AGENT_SIM_OPENROUTER_SESSION"] = chat_session_id(runtime)
        # Addresses on this computer or the local network the agent's internet tools may reach: the
        # user's list (Settings -> Permissions) and what the user allows in this chat, in a file the
        # network server reads for every request (agent_sim/mcp_client/local_access.py).
        os.environ["AGENT_WEB_ALLOW_FILE"] = str(runtime / "web_allow.txt")
        from agent_sim.mcp_client import local_access
        local_access.set_listed(options.get("web_allow_hosts") or [])
        from agent_sim.core.child_env import programs_from_path_only
        programs_from_path_only()
        os.chdir(project)
        # Set both environment and cached settings: core versions may differ in config precedence.
        from sim_gui.services.settings import ENGINE_KEYS
        for key in ENGINE_KEYS:
            value = options.get(key)
            if value is not None and value != "":
                os.environ["AGENT_SIM_" + key.upper()] = str(value).lower() if isinstance(value, bool) else str(value)
        # The key goes into the engine's settings only, never into this process's environment: the
        # agent's commands, hooks and consoles copy the environment, and one `echo` would show it.
        # A key the user put in the environment themselves is taken out of it the same way.
        own_key = os.environ.pop("AGENT_SIM_API_KEY", "")
        if not (command.get("secrets") or {}).get("env_key", True):
            own_key = ""  # it was given for another server than this chat's
        from agent_sim.core import config
        from sim_gui.services.settings import console_text, engine_key
        ini = config.get_config_path()
        try:
            settings = config.get_settings()
        except config.SettingsError as error:
            # A mistake in the console's file: the chats do not depend on it, and go on without it.
            self.follow_language(options.get("language") or "en")
            emit("notice", str(error))
            config.CONFIG_PATHS = []
            settings = config.get_settings()
        settings.api_key = command.get("api_key") or own_key or (engine_key(console_text(ini), options.get("ollama_host")) if ini else "")
        settings.files_base_path = str(project)
        for key in ENGINE_KEYS:
            value = options.get(key)
            if value is not None and value != "":
                setattr(settings, key, value)
        # The app's key is this very server's: a llama.cpp started with --api-key gets it too.
        settings.api_key_host = settings.ollama_host if command.get("api_key") else ""
        # OpenRouter's choice of company (a list, so not through the environment like the keys above).
        settings.openrouter_sort = str(options.get("openrouter_sort") or "")
        settings.openrouter_order = [str(tag) for tag in options.get("openrouter_order") or [] if str(tag).strip()]
        settings.openrouter_fallbacks = options.get("openrouter_fallbacks") is not False
        settings.openrouter_zdr = bool(options.get("openrouter_zdr"))
        from sim_gui.services.skills import extra_dir
        folder = extra_dir(runtime.parent.parent, options.get("skills_install_target"), options.get("skills_custom_path", ""))
        if folder is not None:
            # The test folder, or the chosen one, is the engine's extra skills folder while selected.
            folder.mkdir(parents=True, exist_ok=True)
            settings.skills_path = str(folder)
            os.environ["AGENT_SIM_SKILLS_PATH"] = str(folder)
        if str(settings.ollama_host or "").lower().startswith("https:"):
            self.read_certificates()
        # Before the model is built: its request options depend on the provider.
        await self.resolve_provider(settings)
        from sim_gui.engine.model_gate import REDIRECTED, THINKING, USAGE, WAITING, Gate, install, set_attribution, set_main_host
        REDIRECTED["told"] = lambda detail: emit("notice", {"key": "modelRedirected", "detail": detail})
        WAITING.listener = lambda state, at: emit("telemetry", {"model_wait": {"state": state, "at": at} if state else None})
        set_attribution(options.get("openrouter_attribution", True))
        # One request at a time to one server: chats of another connection wait for nobody here.
        server = hashlib.sha256(str(options.get("ollama_host") or "").rstrip("/").encode()).hexdigest()[:10]
        install(Gate(runtime.parent.parent / f"model-request-{server}.lock", lambda waiting: emit("telemetry", {"model_queued": waiting}))
                if one_at_a_time(options, self.provider) else None,
                claude_cache=options.get("claude_prompt_cache", True))
        THINKING.on_cut = lambda owner=None: (emit("thinking_stopped") if owner is None else
                                              emit("subagent_event", {"id": owner, "event": {"type": "thinking_stopped"}}))
        self.model_host, self.api_key = settings.ollama_host, settings.api_key
        set_main_host(self.model_host)
        USAGE.listener = lambda url, usage: self.on_usage(usage, url)
        if options.get("turn_timeline", True):
            from sim_gui.engine.model_gate import TIMELINE
            from sim_gui.engine.turn_timeline import TurnTimeline
            self.timeline = TurnTimeline(emit)
            TIMELINE.listener = TIMELINE.going = self.timeline.model_call
        # Automatic compaction starts at this share of the context (Settings -> Agent).
        settings.compact_trigger_ratio = min(0.95, max(0.3, float(options.get("compact_trigger_percent", 80) or 80) / 100))
        # The chat's own folder holds what the engine writes: its sessions (the other chats' folders
        # beside it), the grants to work outside the project and the project file MCP servers read.
        from agent_sim import embed
        embed.configure_paths(runtime_project=project_file, sessions=runtime.parent,
                              external_access=runtime / "external-access.json")
        self.follow_language(options.get("language") or "en")
        load_vocabulary()
        from agent_sim.core.tool_results import set_session_dir
        set_session_dir(runtime / "core")
        from agent_sim.core.run_control import RunControl, set_active_control
        from agent_sim.core.permissions import get_permission_context
        from sim_gui.engine.turn_support import retry_notice
        self.control = RunControl()
        self.control.update_stats(ctx_limit=settings.model_context_tokens)
        # A model request that waits to be asked again (a limit, a busy server) is one line in the
        # answer, rewritten at each try.
        self.control.on_model_retry = lambda info: self.event("notice", retry_notice(info))
        self.control.on_field_refused = lambda field: self.event("notice", {"key": "fieldRefused", "detail": field})
        self.control.on_vision_refused = lambda: self.event("vision_refused")
        set_active_control(self.control)
        # The agent hears when a command it left running in the background ends.
        from agent_sim.core.background_tasks import background_tasks
        background_tasks.notifies = True
        background_tasks.listeners.append(self.background_finished)
        context = get_permission_context()
        context.mode = self.mode_told = options.get("permission_mode", "default")
        self.permission_context = context  # from here on the app's commands change it
        self.permission_context.allow_rules.extend(options.get("permission_allow", []))
        self.permission_context.ask_rules.extend(options.get("permission_ask", []))
        self.permission_context.deny_rules.extend(options.get("permission_deny", []))
        self.permission_context.deny_rules.extend(self.switched_off(options))
        self.permission_context.rule_roots.extend(Path(folder) for folder in options.get("rule_roots") or [])
        self.extra_folders = [Path(folder) for folder in options.get("workspace_folders", [])]
        # The same mechanism as /permissions add-dir; subagents inherit these roots.
        self.permission_context.additional_working_directories.extend(self.extra_folders)
        mcp_tools = None
        from sim_gui.engine.desktop_tools import DesktopTools
        self.desktop_tools = DesktopTools(self, engine, project, runtime, options)
        # The server is asked about the model meanwhile: the model is made with its answer.
        from agent_sim.core.model_info import fetch_ahead
        asked = asyncio.create_task(asyncio.to_thread(fetch_ahead, options.get("model") or None))
        if options.get("use_mcp") or self.desktop_tools.pilot:
            mcp_tools = await self.desktop_tools.connect(engine, runtime)
        self.tracker = await tracker
        await asyncio.gather(asked, return_exceptions=True)
        # How long the model may send nothing (reading a long prompt, thinking) before a step
        # is given up; langchain's own default of 120 s cut off long prompts on local servers.
        os.environ["LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S"] = str(max(0, int(options.get("model_silence_timeout", 600) or 0)))
        self.cache_options(options)
        from agent_sim.models import get_model
        emit("status", {"startup": "Loading model and dependencies"})
        model_class = get_model(options.get("mode", "agent"))
        kwargs = {"model": options.get("model") or None, "use_think": options.get("use_think", False),
                  "use_rag": options.get("use_rag", False), "mcp_tools": mcp_tools,
                  "tools_memory": options.get("tools_memory", False), "persistent_memory": options.get("persistent_memory", True),
                  # Deep research is the app's own: its tools and its part of the prompt are added to the
                  # agent's usual ones (desktop_tools, context_parts), not put in their place.
                  "deep_research": False, "use_skills": options.get("skills_enabled", True),
                  "plan_read": options.get("plan_read", True),
                  # The app puts its own generation parameters into each request (set_overrides); the engine's config.ini is the console's.
                  "own_sampling": False}
        accepted = inspect.signature(model_class).parameters
        emit("status", {"startup": "Creating model"})
        self.model = model_class(**{k: v for k, v in kwargs.items() if k in accepted})
        self.desktop_tools.install(self.model)
        from agent_sim import embed
        embed.set_shared_plan_prefix(self.model, bool(options.get("planning_shared_prefix", True)))
        from agent_sim.ui.prompt_bridge import prompt_handler
        self.prompt_context = prompt_handler(self.question)
        self.prompt_context.__enter__()
        from sim_gui.engine.subagents import attach_subagents
        from sim_gui.engine.subagent_questions import ParentDesk
        self.desk = ParentDesk(self, options)
        # A subagent may ask when the user takes its questions or the main agent answers them.
        asking = options.get("subagents_can_ask") or options.get("subagents_parent_answers")
        self.subagent_managers = attach_subagents(self.model, options, self.event, self.outputs,
                                                  context_limit=lambda: self.control.ctx_limit,
                                                  extra_tools=[self.desk.tool()] if asking else [],
                                                  finished=self.subagent_finished)
        from sim_gui.engine.external_agents import install_external
        self.subagent_managers += install_external(self, options, (command.get("secrets") or {}).get("external_keys") or {},
                                                   self.event, self.outputs)
        # Settings -> Agent: a compaction's summary asked in the chat's own conversation.
        from sim_gui.engine.cache_summary import CacheSummary
        self.summary_writer = CacheSummary(self)  # switched on and off with each message
        self.summary_writer.install()
        # Settings -> Locks -> Secrets: secrets kept from a model on someone else's server. The keys the
        # app holds are secrets wherever they turn up; the placeholders' names are keyed by a value
        # of this chat's own.
        from sim_gui.engine.secret_mask import chat_salt
        self.mask_salt = chat_salt(runtime)
        self.known_keys = [self.api_key, *((command.get("secrets") or {}).get("external_keys") or {}).values()]
        from sim_gui.engine.compaction import CompactionView
        self.compaction = CompactionView(self, emit)
        self.compaction.install()
        snapshot = runtime / "memory.json"
        if snapshot.exists():
            from agent_sim.core.session_io import apply_dump_to_mode, load_dump_file
            apply_dump_to_mode(self.model, load_dump_file(snapshot))
        self.known_path = runtime / "core" / "known-files.json"
        self.recall_files()
        self.use_project_instructions = options.get("project_instructions", False)
        self.context_applied = False
        self.base_system = next((message for message in self.model.memory.get_all()
                                 if message.type == "system" and message.name != "context_summary"), None)
        self.instruction_targets = [(member, embed.system_prompt(member)) for member in embed.system_prompt_targets(self.model)]
        self.snapshot_path = snapshot
        self.mode_name = options.get("mode", "agent")
        from agent_sim.core.hooks import dispatch
        dispatch("session_start", {"mode": self.mode_name, "model": options.get("model", "default")})
        limit, source = await self.context_limit(settings, options)
        emit("ready", {"model": getattr(self.model, "_display_name", options.get("model", "")),
                       "ctx_limit": limit, "ctx_source": source, "provider": self.provider,
                       "reasoning": settings.reasoning_effort if options.get("use_think") else "off"})
        self.change_watch = asyncio.create_task(self.watch_changes())
        from agent_sim.core.hooks import register_hook
        register_hook("pre_tool_use", self.hold_tool)
        register_hook("pre_tool_use", self.guard.pre_tool_use)
        if self.desktop_tools.research is not None:
            # Addresses in any tool's result are ones the agent may open.
            register_hook("post_tool_use", self.desktop_tools.research.tool_result)
        # Settings -> Hooks: the user's own scripts before and after the agent's tool calls.
        if options.get("hooks_enabled") and options.get("hooks"):
            from sim_gui.engine.user_hooks import UserHooks
            self.user_hooks = UserHooks(self, options["hooks"], self.project)
            register_hook("pre_tool_use", self.user_hooks.pre_tool_use)
            register_hook("post_tool_use", self.user_hooks.post_tool_use)
        # Settings -> Bug bounty: the programs' files are closed to the agent's tools, and in a program's
        # chat no call goes past it. After the user's own hooks, which may change the call.
        from sim_gui.engine.program_gate import ProgramFiles, ProgramGate
        self.program_files = ProgramFiles(options.get("program_files") or [], self.project)
        register_hook("pre_tool_use", self.program_files.pre_tool_use)
        # Settings -> Devices: a call to the user's other machines names exact ones before any gate looks at it, and
        # after all of them comes its card.
        from sim_gui.services import machine_pilot
        if self.desktop_tools.pilot or machine_pilot.hub_folder().is_dir():
            from sim_gui.engine.device_tools import DeviceGate, DeviceKeys
            closed = [machine_pilot.hub_folder(), *([runtime.parent.parent / "settings.json", runtime.parent.parent / "settings.json.new"] if self.desktop_tools.pilot else [])]
            register_hook("pre_tool_use", DeviceKeys(self.project, closed).pre_tool_use)
            if self.desktop_tools.pilot:
                self.device_gate = DeviceGate(self)
                register_hook("pre_tool_use", self.device_gate.exact)
        if self.program is not None:
            self.program_gate = ProgramGate(self, self.program, *self.desktop_tools.own_servers())
            register_hook("pre_tool_use", self.program_gate.pre_tool_use)
            register_hook("post_tool_use", self.program_gate.post_tool_use)
        # Settings -> Permissions: a key written where git would take it gets a notice; a commit or a
        # push that would carry one out asks first, full access or not.
        if options.get("secret_guard", True):
            from sim_gui.engine.secret_guard import SecretGuard
            from sim_gui.engine.secret_mask import MASK
            register_hook("pre_tool_use", SecretGuard(self, self.project, MASK).pre_tool_use)
        # Settings -> Locks: files closed to the models, at the tool calls and where requests leave.
        if options.get("locks_enabled"):
            from sim_gui.engine.lock_guard import LockGuard
            self.locks = LockGuard(self, self.project, self.home_project, self.extra_folders, options)
            register_hook("pre_tool_use", self.locks.pre_tool_use)
            register_hook("post_tool_use", self.locks.post_tool_use)
            # The whole project closed: the network of the agent's tools.
            home = (command.get("secrets") or {}).get("home") or {}
            if home.get("url"):
                from sim_gui.engine.home_gate import HomeGate
                gate = HomeGate(self, home)
                register_hook("pre_tool_use", gate.pre_tool_use)
                register_hook("post_tool_use", gate.post_tool_use)
        # Settings -> Permissions: the rule of two (outside content, private data, a call out).
        if options.get("rule_of_two"):
            from sim_gui.engine.rule_of_two import RuleOfTwo
            rule = RuleOfTwo(self)
            register_hook("pre_tool_use", rule.pre_tool_use)
            register_hook("post_tool_use", rule.post_tool_use)
        # A hidden secret's value put in place of its name, where the user lets it go.
        from sim_gui.engine.secret_keeper import SecretKeeper
        from sim_gui.engine.secret_mask import MASK
        self.secrets = SecretKeeper(self, self.project, MASK, self.runtime.parent.parent / "secrets" / "places.json")
        register_hook("pre_tool_use", self.secrets.pre_tool_use)
        register_hook("post_tool_use", self.secrets.post_tool_use)
        # Settings -> Permissions: what a page, a search, an MCP server or a file gives comes framed.
        if options.get("outside_frame"):
            from sim_gui.engine.outside_frame import OutsideFrame
            register_hook("post_tool_use", OutsideFrame().post_tool_use)
        # Settings -> Agent: a hunk-by-hunk review of each file change before it is written.
        if options.get("hunk_review"):
            from sim_gui.engine.hunk_review import HunkReview
            self.hunk_review = HunkReview(self)
            register_hook("pre_tool_use", self.hunk_review.pre_tool_use)
        # Settings -> Generation: letters of another alphabet that look like the ones around them,
        # in a file name or a command. It reads the setting at each call, so a switch needs no new engine.
        from sim_gui.engine.script_guard import GUARD, CallCheck
        GUARD.report = lambda owner, kind, text: self.script_notes.append((kind, str(text)))
        register_hook("pre_tool_use", CallCheck(GUARD, self.project).pre_tool_use)
        # Files a console command changes are copied first, so reverting the turn puts them back.
        if options.get("command_snapshots", True):
            from sim_gui.engine.command_snapshots import CommandSnapshots
            self.command_copies = CommandSnapshots(self.project, runtime, options.get("command_snapshot_max_files", 20000), self.extra_folders)
            register_hook("pre_tool_use", self.command_copies.pre_tool_use)
            register_hook("post_tool_use", lambda payload: self.command_copies.post_tool_use(payload, self.last_checkpoint))
        # Settings -> Agent: whose lines are whose is known by every change of a file as it happens.
        if options.get("layers", True):
            from agent_sim.core import file_history
            from sim_gui.engine.layer_events import LayerEvents
            follower = LayerEvents(emit, self.project, runtime)
            file_history.listeners.append(follower.wrote)
            if self.command_copies is not None:
                self.command_copies.told = follower.command
        if self.device_gate is not None:
            register_hook("pre_tool_use", self.device_gate.ask)
            register_hook("post_tool_use", self.device_gate.after)
        self.publish_breakdown()

    def cache_options(self, options):
        """Settings -> Agent and Provider: what keeps the server's prompt cache. An older engine
        without these switches works as before."""
        from agent_sim import embed
        embed.configure_prompts(permission_mode_in_system_prompt=bool(options.get("mode_in_system_prompt", False)),
                                stable_tool_list=bool(options.get("stable_tool_list", True)))
        from sim_gui.engine.slot_keeper import KEEPER
        KEEPER.path = self.runtime.parent.parent / "slot-cache.json"
        KEEPER.chat = self.runtime.name
        KEEPER.min_tokens = max(0, int(options.get("slot_save_min_tokens", 8000) or 0))
        KEEPER.enabled = bool(options.get("slot_save", False))
        KEEPER.notify = lambda key, detail="": emit("notice", {"key": key, "detail": detail})

    def set_role_prompt(self, text):
        """The system prompt the user chose for this chat. A turn the app starts itself (a background
        command ended, a message that waited, a goal, a schedule, an answer written again) carries
        none and keeps the chat's: dropped for that one turn and back with the next, it would change
        the system prompt twice, and a server with the conversation in its cache would read all of
        it both times. Kept beside the chat, so a new engine starts with it."""
        if text == self.role_prompt:
            return
        self.role_prompt = text
        try:
            (self.runtime / "role-prompt.txt").write_text(text, encoding="utf-8")
        except OSError:
            pass

    def shown_instructions(self):
        """The project's instructions for this chat's system prompt: the file's text as it was when
        the chat began, kept beside the chat so a new engine sends the same. An edit of the file,
        the agent's own included, would otherwise change the system prompt, and a server with the
        conversation in its cache would read all of it again; the agent hears of the change with
        the user's next message instead (instructions_note)."""
        if self.instructions_state is None:
            from sim_gui.services.instructions import instructions_text
            try:
                saved = json.loads((self.runtime / "instructions-shown.json").read_text(encoding="utf-8"))
                self.instructions_state = {key: str(saved[key]) for key in ("name", "shown", "told")}
            except (OSError, ValueError, KeyError, TypeError):
                name, text = instructions_text(self.project)
                self.instructions_state = {"name": name, "shown": text, "told": text}
                self.keep_instructions()
        return self.instructions_state

    def keep_instructions(self):
        from sim_gui.services.settings import atomic_json
        try:
            atomic_json(self.runtime / "instructions-shown.json", self.instructions_state)
        except OSError:
            pass

    def instructions_note(self):
        """What changed in the project's notes since the agent last saw them, for the user's message."""
        from sim_gui.services.instructions import instructions_change, instructions_text
        state = self.shown_instructions()
        if not state["shown"]:
            return ""  # nothing of it is in the system prompt: the agent reads the file itself
        _name, text = instructions_text(self.project)
        note = instructions_change(state["told"], text, state["name"])
        if not note:
            return ""
        state["told"] = text
        self.keep_instructions()
        return "<project_notes_changed>\n" + note + "\n</project_notes_changed>"

    def permission_note(self):
        """The permission mode and the tools that ask right now, for the end of the conversation
        (with the user's message) when they changed since the agent was last told. In the system
        prompt they would make a server with the conversation in its cache read it all again at
        every switch (Settings -> Agent, "Mode in the system prompt": the way before)."""
        if self.options.get("mode_in_system_prompt") or self.permission_context is None:
            return ""
        plan = self.permission_context.mode == "plan"
        asking = self.desktop_tools.approval_state()
        key = (plan, asking)
        told, self.told_permissions = self.told_permissions, key
        if key == told or (told is None and not plan and not asking):
            return ""
        lines = []
        if plan:
            from agent_sim.core.plan_mode import get_plan_state
            try:
                from agent_sim.core.runtime import PLAN_MODE_NOTE
            except ImportError:
                PLAN_MODE_NOTE = "Permission mode: PLAN. Only inspect and propose. Plan file: "
            lines.append(PLAN_MODE_NOTE + str(get_plan_state().path))
        elif told and told[0]:
            lines.append(PLAN_MODE_OVER)
        if asking and (told is None or told[1] != asking):
            lines.append(asking)
        return "<permission_state>\n" + "\n".join(lines) + "\n</permission_state>" if lines else ""

    def watch_scripts(self, values, text):
        """Settings -> Generation, as they came with this message. The reader's own scripts are
        those of everything the user wrote in this chat, this message included."""
        from sim_gui.engine.script_guard import GUARD
        values = values if isinstance(values, dict) else {}
        texts = []
        if values.get("mode") in ("mark", "fix") and self.model is not None:
            texts = [str(message.content) for message in self.model.memory.get_all() if message.type == "human"] + [text]
        GUARD.configure(values, texts, getattr(self, "provider", ""))

    def script_notices(self):
        """What the turn's answers and calls had of other scripts, as one notice of each kind;
        returns how many slips there were, for the statistics by model."""
        notes, self.script_notes = self.script_notes, []
        slips = 0
        for key, kinds in (("scriptFixed", {"fixed"}), ("scriptFound", {"found", "kept"}),
                           ("scriptNames", {"held", "name"}), ("scriptFailed", {"failed"})):
            found = list(dict.fromkeys(text for kind, text in notes if kind in kinds))
            if found:
                self.event("notice", {"key": key, "detail": ", ".join(found[:20])})
            if key in ("scriptFixed", "scriptFound"):
                slips += sum(1 for kind, _text in notes if kind in kinds)
        return slips

    async def resolve_provider(self, settings):
        """The engine names the server; with "auto" it asks a /v1 server whether it is Strata
        (once, before the model is built: its request options depend on the answer)."""
        from agent_sim.core.config import get_api_provider
        self.provider = await asyncio.to_thread(get_api_provider)

    async def context_limit(self, settings, options):
        """Ask the server for its real context; the number in settings is the fallback."""
        manual = int(options.get("model_context_tokens") or settings.model_context_tokens or 0)
        from agent_sim import embed
        # The model asked the server when it was built (fetch_model_info): a list that names the
        # context, or the server's own answer, is not asked for a second time.
        known = getattr(getattr(self.model, "_model_info", None), "ctx_source", "") in {"list", "server"}
        limit, source = embed.context_limit(self.model) or manual, "api" if known else "manual"
        if not options.get("context_auto", True):
            limit, source = manual, "manual"
        elif not known:
            from agent_sim.core.config import llm_base_url
            from sim_gui.engine.turn_support import detect_context
            try:
                detected = await asyncio.to_thread(detect_context, llm_base_url(), settings.api_key or "",
                                                   options.get("model") or settings.model or "")
            except Exception as exc:
                print("Context size: " + str(exc), file=sys.stderr)
                detected = 0
            if detected:
                limit, source = detected, "api"
        embed.set_context_limit(self.model, limit)
        self.control.update_stats(ctx_limit=limit)
        return limit, source

    async def use_slots(self, plan):
        """Settings -> Provider: this chat's KV-cache slot on a llama.cpp server, and the ones
        its subagents may use. The server itself is asked once how many slots it has (the
        provider's name is no guide: Strata, for one, no longer runs on llama.cpp); a server
        that reports none, or one slot, gets its requests as before."""
        from sim_gui.engine.model_gate import SLOTS, set_slots
        from sim_gui.engine.slot_keeper import KEEPER
        local = self.provider not in {*CLOUD_PROVIDERS, "ollama"}
        if local and KEEPER.enabled and self.llama_total is None and not isinstance(plan, dict):
            # Keeping the chat's cache needs to know the slot: on a one-slot server it is slot 0.
            from agent_sim.core.config import llm_base_url
            from sim_gui.engine.turn_support import detect_slots
            try:
                self.llama_total = await asyncio.to_thread(detect_slots, llm_base_url(), self.api_key or "")
            except Exception:
                self.llama_total = 0
        KEEPER.default_slot = 0 if local and self.llama_total == 1 else None
        if not isinstance(plan, dict) or not local:
            if SLOTS["main"] is not None:
                emit("telemetry", {"llama_slot": None})  # the statistics stop naming a slot
            set_slots(None)
            return
        if self.llama_total is None:
            from agent_sim.core.config import llm_base_url
            from sim_gui.engine.turn_support import detect_slots
            try:
                self.llama_total = await asyncio.to_thread(detect_slots, llm_base_url(), self.api_key or "")
            except Exception as exc:
                print("Slots: " + str(exc), file=sys.stderr)
                self.llama_total = 0
            emit("telemetry", {"llama_slots": self.llama_total})
        total = self.llama_total or 0
        KEEPER.default_slot = 0 if total == 1 else None
        if total < 2:
            set_slots(None)
            return
        main = int(plan.get("main") or 0) % total
        spare = list(dict.fromkeys(int(index) % total for index in plan.get("spare") or [] if str(index).lstrip("-").isdigit()))
        spare = [index for index in spare if index != main] or [index for index in range(total) if index != main]
        set_slots(main, spare)
        emit("telemetry", {"llama_slot": main})

    def background_list(self, ended):
        """The background commands as the app shows them; ended remembers when each one stopped."""
        from agent_sim.core.background_tasks import background_tasks
        rows, clock, wall = [], time.monotonic(), time.time()
        for task in list(background_tasks.tasks.values()):
            if task.done.is_set():
                ended.setdefault(task.id, wall)
            rows.append({"id": task.id, "label": task.label, "description": getattr(task, "description", ""), "status": task.status,
                         "started": round(wall - (clock - task.started), 1), "ended": ended.get(task.id),
                         "exit_code": task.process.poll(), "output": str(task.output), **({"serves": True} if getattr(task, "serves", False) else {})})
        return rows

    async def goal_check(self, command):
        """/goal: is the goal met? The chat's own model is asked at the end of the conversation
        it just answered (its last request, its answer, then the question), with the same settings
        and tools, so a server that keeps the conversation in its cache reads only the question.
        The question and its answer stay out of the chat's memory."""
        import httpx
        from sim_gui.engine import model_gate
        from sim_gui.services.goals import judge_message, strip_thinking, verdict_of
        check = command.get("id")
        last = dict(model_gate.LAST_MAIN)
        if not last.get("body"):
            emit("goal_verdict", {"id": check, "error": "this chat has not asked its model anything yet"})
            return
        body = dict(last["body"])
        messages = list(body.get("messages") or [])
        answer = strip_thinking(last.get("answer") or "").strip()
        if answer:
            messages.append({"role": "assistant", "content": answer})
        messages.append({"role": "user", "content": judge_message(str(command.get("condition") or ""), command.get("running") or ())})
        body.update(messages=messages, stream=False)
        body.pop("stream_options", None)
        token = model_gate.GOAL_CHECK.set(True)
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(900, connect=20)) as client:
                response = await client.post(last["url"], json=body, headers=last["headers"])
            if response.status_code != 200:
                raise ValueError(f"HTTP {response.status_code}: {response.text[:200]}")
            message = (response.json().get("choices") or [{}])[0].get("message") or {}
            text = str(message.get("content") or "")
            if not text.strip() and message.get("tool_calls"):
                verdict, reason = "unknown", "the check answered with a tool call instead of a verdict"
            else:
                verdict, reason = verdict_of(text)
            emit("goal_verdict", {"id": check, "verdict": verdict, "reason": reason})
        except Exception as exc:
            emit("goal_verdict", {"id": check, "error": f"{type(exc).__name__}: {exc}"[:300]})
        finally:
            model_gate.GOAL_CHECK.reset(token)

    def publish_breakdown(self, exact=False):
        """What the context is made of, counted away from the agent's loop (Statistics panel)."""
        if self.model is None:
            return

        def run():
            from sim_gui.engine.context_breakdown import compute
            try:
                emit("context_breakdown", compute(self, exact))
            except Exception as exc:
                emit("context_breakdown", {"error": str(exc)[:500], "time": time.time()})
        threading.Thread(target=run, daemon=True, name="context-breakdown").start()

    def stop_subagent_tool(self, identifier, reason):
        """The user stops the tool a subagent is running; the subagent gets the reason in that
        tool's result and goes on with its task. Each subagent run has its own control."""
        reason = reason.strip()[:2000] or "The user stopped this tool call."
        name = None
        for manager in self.subagent_managers:
            job = getattr(manager, "jobs", {}).get(identifier)
            control = job.get("control") if isinstance(job, dict) else None
            if control is None or not hasattr(control, "_tool_calls"):
                continue
            with control._tool_lock:
                active = [call for call in control._tool_calls.values() if not call.stop_requested.is_set()]
            if active:
                call = active[-1]
                call.request_stop(reason)
                name = call.name
            break
        notice = {"key": "subagentToolStopped" if name else "subagentNoTool", "detail": f"{name}: {reason}" if name else ""}
        emit("subagent_event", {"id": identifier, "event": {"type": "notice", "payload": notice}})

    def subagent_answer_now(self, identifier):
        """The user wants a subagent's answer now, not its cancellation: the tool it runs is stopped,
        every later call is refused with the same words, and its reasoning is cut short. It writes
        its report from what it has, and the main agent gets that report as usual."""
        from sim_gui.engine.model_gate import THINKING
        from sim_gui.engine.subagents import ANSWER_NOW_NOTE
        asked = False
        for manager in self.subagent_managers:
            job = getattr(manager, "jobs", {}).get(identifier)
            observer = job.get("observer") if isinstance(job, dict) else None
            if observer is None or job.get("status") != "running":
                continue
            observer.answer_now = asked = True
            control = job.get("control")
            if control is not None and hasattr(control, "_tool_calls"):
                with control._tool_lock:
                    active = [call for call in control._tool_calls.values() if not call.stop_requested.is_set()]
                for call in active:
                    call.request_stop(ANSWER_NOW_NOTE)
            THINKING.request(identifier)
            break
        notice = {"key": "subagentAnswerNow" if asked else "subagentNotRunning", "detail": ""}
        emit("subagent_event", {"id": identifier, "event": {"type": "notice", "payload": notice}})

    def subagent_message(self, identifier, text, message):
        """The user writes to a subagent while it works (Settings -> Subagents). The engine keeps
        the message until the subagent's step ends and then adds it to the end of the subagent's own
        conversation, as it does for the main agent; its manager reports the delivery (observe()).
        A subagent that is not running takes none, and the app hears that this one was left."""
        taken = any(manager.steer(identifier, text, message) for manager in self.subagent_managers
                    if identifier in getattr(manager, "jobs", {}))
        if not taken:
            emit("subagent_steering", {"id": identifier, "kind": "left", "ids": [message]})

    def subagent_take_back(self, identifier, message):
        """The user took a message back before the subagent had it: it never will."""
        taken = any(manager.take_back(identifier, message) for manager in self.subagent_managers
                    if identifier in getattr(manager, "jobs", {}))
        emit("subagent_steering", {"id": identifier, "kind": "taken", "ids": [message], "ok": taken})

    def stop_background(self, task_id):
        """The user pressed Stop on a background command in the app (runs on its own thread)."""
        from agent_sim.core.background_tasks import background_tasks
        task = background_tasks.tasks.get(task_id)
        if task is None:
            return
        result = background_tasks.stop(task_id)
        note = (f"[The user stopped your background command {task_id}"
                + (f" ({task.label})" if task.label else "") + f" from the app. {result}]")
        if self.control is not None and self.control.running:
            self.control.push_inject(note)
        else:
            self.app_notes.append(note)  # told with the next message

    async def watch_changes(self):
        signature, ended = None, {}
        while not self.shutting_down:
            await asyncio.sleep(1.2)
            self.publish_jobs()
            # The app keeps this engine alive while it has commands running in the background,
            # and shows each one with its status (Stop and the output are there too).
            tasks = self.background_list(ended)
            current = tuple((row["id"], row["status"]) for row in tasks)
            if current != signature:
                signature = current
                emit("background_state", {"running": sum(row["status"] == "running" and row["id"] not in ended for row in tasks),
                                          "tasks": tasks[-30:]})
            self.desktop_tools.publish()
            if self.timeline is not None:
                self.timeline.publish()  # the running turn's timeline, at most once a second
            if self.changes_dirty:
                self.changes_dirty = False
                try:
                    emit("file_changes", await asyncio.to_thread(self.tracker.summary))
                except Exception as exc:
                    print("Changes: " + str(exc), file=sys.stderr)

    def publish_jobs(self):
        for manager in self.subagent_managers:
            for job in manager.status():
                if self.job_states.get(job["id"]) != job["status"]:
                    self.job_states[job["id"]] = job["status"]
                    emit("subagent_status", job)

    def snapshot(self):
        from agent_sim.core.session_io import build_dump_payload
        from sim_gui.services.settings import atomic_json
        atomic_json(self.snapshot_path, build_dump_payload(self.model, mode_name=self.mode_name))
        self.keep_known_files()

    def keep_known_files(self):
        """A chat opened again tomorrow must know that a file has changed since it was read (file_tools.write_file)."""
        from agent_sim.tools.file_tools import known_files
        from sim_gui.services.settings import atomic_json
        known = known_files()
        if known != self.known_kept:
            atomic_json(self.known_path, known)
            self.known_kept = known

    def recall_files(self):
        from agent_sim.tools.file_tools import restore_known_files
        try:
            restore_known_files(json.loads(self.known_path.read_text(encoding="utf-8")))
        except (OSError, ValueError, AttributeError):
            pass  # a new chat, or a file cut short: the agent starts knowing nothing

    def context_parts(self):
        """Per-turn additions to the system prompt as (kind, text): "memory:…" for the project's
        instructions and notes and the notebook, "system" for the rest."""
        parts = [("system", MEDIA_NOTE)]
        if self.options.get("temporary_project"):
            parts.append(("system", TEMPORARY_FOLDER.format(folder=self.project)))
        if self.extra_folders:
            folders = "\n".join(f"- {folder}" for folder in self.extra_folders)
            parts.append(("system", f"This chat belongs to a workspace with several folders. The working directory is {self.project}. "
                                    f"These folders are also available through absolute paths:\n{folders}"))
        from sim_gui.services.instructions import notes_hint
        # The text the chat began with, not the file's text now: see shown_instructions.
        shown = self.shown_instructions() if self.use_project_instructions else None
        included = bool(shown and shown["shown"])
        if included:
            parts.append(("memory:instructions", f"Project instructions ({shown['name']}):\n{shown['shown']}"))
        if self.options.get("project_notes", True) and self.desktop_tools.has_tools:
            parts.append(("memory:notes", notes_hint(self.project, included)))
        parts.append(("memory:notebook", self.desktop_tools.notebook_hint()))
        from sim_gui.services.answer_extras import CHOICES_NOTE, SUGGEST_NOTE
        if self.options.get("suggest_next"):
            parts.append(("system", SUGGEST_NOTE))
        if self.options.get("answer_choices"):
            parts.append(("system", CHOICES_NOTE))
        if self.desktop_tools.research is not None:
            parts.append(("system", self.desktop_tools.research.prompt()))
        if self.desktop_tools.library_hint():
            parts.append(("system", self.desktop_tools.library_hint()))
        in_system = bool(self.options.get("mode_in_system_prompt"))
        parts.append(("system", self.desktop_tools.notification_hint(live=in_system)))
        if self.options.get("mcp_background") and self.options.get("use_mcp"):
            from sim_gui.engine.mcp_background import PROMPT
            parts.append(("system", PROMPT))
        parts.append(("system", PREAMBLE_ON if self.options.get("tool_preamble") else PREAMBLE_OFF))
        if self.plans() and not self.planning and in_system:
            parts.append(("system", PLANNING_OFF))
        if self.role_prompt.strip():
            parts.append(("system", "<user_system_prompt>\nThe user chose these instructions for this chat. Follow them "
                                    "together with the rules above; where they conflict on how to work, these win:\n\n"
                                    + self.role_prompt.strip() + "\n</user_system_prompt>"))
        return [(kind, text) for kind, text in parts if text]

    def context_notes(self):
        """Per-turn additions to the system prompt, rebuilt so edits apply to the next turn."""
        return "\n\n".join(text for _kind, text in self.context_parts())

    def plans(self):
        """Only the agent mode has a separate planning phase."""
        from agent_sim import embed
        return self.model is not None and embed.plans(self.model)

    def set_planning(self, enabled):
        from agent_sim import embed
        self.planning = bool(enabled)
        if self.plans():
            embed.set_planning(self.model, self.planning)

    def attachments(self, text):
        """What the settings ask to send with a message: related notes and the last turn's tool results."""
        parts = []
        if self.app_notes:
            notes, self.app_notes = self.app_notes, []
            parts.append("<app_events>\n" + "\n".join(notes) + "\n</app_events>")
        if self.terminal_note.strip():
            parts.append("<terminal_activity>\nThe user ran these in the chat's console (the app's Console tab) "
                         "since your last turn, with what they printed:\n\n" + self.terminal_note.strip()
                         + "\n</terminal_activity>")
        self.terminal_note = ""
        index, self.told_titles = self.desktop_tools.notebook_index(self.told_titles)
        if index:
            parts.append(index)
        library, self.told_library = self.desktop_tools.library_news(self.library_changes, self.told_library)
        if library:
            parts.append(library)
        permissions = self.permission_note()
        if permissions:
            parts.append(permissions)
        changed = self.instructions_note() if self.use_project_instructions else ""
        if changed:
            parts.append(changed)
        if self.plans() and not self.planning and not self.options.get("mode_in_system_prompt"):
            parts.append("<planning>\n" + PLANNING_OFF + "\n</planning>")
        if self.options.get("notebook_auto") and self.desktop_tools.notebook_ready:
            notes = self.desktop_tools.related_notes(text, self.shown_notes)
            if notes:
                parts.append("<notebook_notes>\nNotes from your notebook that may relate to this message:\n\n"
                             + notes + "\n</notebook_notes>")
        # With the whole turn kept in the history, a digest of its tool results would repeat it.
        if self.options.get("carry_tool_results") and self.previous_tools and not self.options.get("keep_turn_tools"):
            from sim_gui.engine.turn_support import tool_digest
            budget = min(40000, max(4000, int(self.control.ctx_limit or 0) // 2))
            digest = tool_digest(self.previous_tools, budget)
            if digest:
                parts.append("<previous_tool_results>\nTools you called in your previous answer and what they "
                             "returned, so you can build on them without calling them again:\n\n" + digest
                             + "\n</previous_tool_results>")
        self.previous_tools = []
        if self.name_chat:
            from sim_gui.services.chat_titles import ASK
            parts.append("<name_this_chat>\n" + ASK + "\n</name_this_chat>")
        if not parts:
            return text
        return ("Added by the desktop app, not typed by the user:\n\n" + "\n\n".join(parts)
                + "\n\n---\n\nUser message:\n" + text)

    def refresh_instructions(self):
        from langchain_core.messages import SystemMessage
        notes = self.context_notes()
        if not notes and not self.context_applied:
            return
        self.context_applied = bool(notes)
        extra = "\n\n" + notes if notes else ""
        from agent_sim import embed
        for member, prompt in self.instruction_targets:
            embed.set_system_prompt(member, prompt + extra)
        text = (self.base_system.content if self.base_system else "") + extra
        # Preserve native ToolMessages and the compacted conversation summary.
        messages = embed.conversation(self.model)
        for index, message in enumerate(messages):
            if message.type == "system" and message.name != "context_summary":
                messages[index] = SystemMessage(content=text)
                break
        else:
            if text:
                messages.insert(0, SystemMessage(content=text))

    async def turn(self, text, planning=True, title=None, asked=None):
        from agent_sim.core.working_memory import tap_stream
        from agent_sim.ui.prompt_bridge import prompt_handler
        from agent_sim.core.run_control import set_active_control
        from agent_sim.core.summarize import estimate_tokens, count_tokens
        from agent_sim.core.tool_results import event_blocks, media_summary, result_words
        from sim_gui.engine.turn_support import ContextMeter, Speed, ended_notice, result_tokens, step_notice
        from sim_gui.services import chat_titles
        from agent_sim import embed
        self.set_planning(planning)
        self.guard.start_turn()
        if self.locks is not None:
            await asyncio.to_thread(self.locks.start_turn, self.attended)
        self.turn_usage = {"calls": 0, "prompt": 0, "completion": 0}
        self.turn_cost = {"usd": 0.0, "calls": 0}
        self.turn_provider = ""
        self.turn_switches = []
        emit("telemetry", {"cost_turn": None})
        from sim_gui.engine.model_gate import WAITING
        WAITING.tell("preparing")
        self.turn_cache = []
        self.turn_tokens = {}
        self.turn_speed = 0
        self.script_notes = []
        if self.timeline is not None:
            self.timeline.cloud = self.in_a_cloud()
            self.timeline.begin(text if title is None else title, asked)
        if self.command_copies is not None:
            self.command_copies.begin_turn()
        if self.program_gate is not None:
            await asyncio.to_thread(self.program_gate.begin_turn)
        self.history_mark, self.history_missed = self.last_checkpoint(), self.missed_copies()
        self.refresh_instructions()
        self.desktop_tools.begin_turn(text)
        if self.desktop_tools.research is not None:
            self.desktop_tools.research.user_text(text, self.brief_texts)
        text = self.attachments(text)
        self.control.reset_for_turn()
        if self.before is not None and self.taken == self.before[0]:
            self.control.cancel.set()  # cancelled before the turn began
        self.control.update_stats(in_tok=estimate_tokens(self.model.memory.get_all()) + count_tokens(text),
                                  ctx_limit=embed.context_limit(self.model) or self.control.ctx_limit)
        # The server's figure from the last answer plus this message beats re-estimating the
        # whole history, which counts tool output the engine never sends again.
        from agent_sim.core.summarize import GAUGE
        start = self.next_start + count_tokens(text) if self.next_start else GAUGE.scale(self.control.ctx_used)
        meter = self.meter = ContextMeter(start)
        self.turn_prompt = None
        emit("telemetry", {"in_tok": self.control.ctx_used, "context_used": meter.used, "context_exact": False,
                           "ctx_limit": self.control.ctx_limit, "tps": 0, "elapsed": 0})
        set_active_control(self.control)
        partial, cancelled_event, failed = [], False, False
        # A title is taken out of the answer it was asked of. With one in the conversation the model may begin its later
        # answers the same way: that goes too, and nothing else, so the user sees all that the model wrote.
        titles, cut_short = None, False
        if self.name_chat or chat_titles.seen(self.model.memory.get_all()):
            titles = chat_titles.TitleCutter(only_first=not self.name_chat)
        started = time.monotonic()
        last_telemetry = started
        streamed_chars, received_stats = 0, False
        speed = Speed()
        calls = []
        # The planner's text arrives as thinking until the first thinking_done; it is shown
        # as its own "planning" step, like a tool call.
        plan = {"open": self.plans() and self.planning, "id": None, "text": []}
        step = {"open": set(), "answered": False}  # the ids of the calls made at once whose results are still to come

        def step_ended(event) -> bool:
            """Whether the last result of a step has come. A step may be several calls: a message that goes in with the
            first result cuts the others off, and the agent makes them again."""
            identifier = str(event.payload.get("call_id") or "") if isinstance(event.payload, dict) else ""
            if event.type == "tool_call":
                if step["answered"]:
                    step.update(open=set(), answered=False)
                step["open"].update({identifier} - {""})
            elif event.type == "tool_result":
                step["answered"] = True
                step["open"].discard(identifier)
            return event.type == "tool_result" and not step["open"]

        def close_plan():
            plan["open"] = False
            if plan["id"]:
                text, names = "".join(plan["text"]), []
                if titles:
                    text, names = chat_titles.split(text)
                for name in names[:1]:
                    self.event("chat_title", name)
                self.event("tool_result", {"name": "planning", "call_id": plan["id"], "content": text.strip()})

        async def produce():
            nonlocal cancelled_event, failed, cut_short, streamed_chars, last_telemetry, received_stats
            with prompt_handler(self.question):
                async for event in tap_stream(self.model.stream(text), self.model):
                    # Held messages go in when nothing is cut off by them: while planning (the
                    # engine adds them to the plan's end) or right after the step's tools returned,
                    # before the model starts its next step. A step ending in an answer leaves them
                    # for the next turn.
                    ended = step_ended(event)
                    if self.held and (plan["open"] or ended):
                        for message in self.take_held():
                            self.control.push_inject(message)
                    if event.type == "tool_result" and partial and not partial[-1].endswith("\n"):
                        partial.append("\n\n")  # the next step's text is another paragraph, not this word's end
                    if event.type == "tool_result" and plan["text"] and not plan["text"][-1].endswith("\n"):
                        plan["text"].append("\n\n")
                    if event.type == "content":
                        partial.append(str(event.payload or ""))
                    if event.type in {"content", "thinking"}:
                        streamed_chars += len(str(event.payload or ""))
                    now = time.monotonic()
                    written = speed.chars
                    speed.event(now, event.type, event.payload)
                    # What the model writes, and later what tools return, is in the context at once.
                    meter.grow((speed.chars - written) / 4)
                    if (event.type == "tool_result" and isinstance(event.payload, dict) and event.payload.get("name") == "mcp"
                            and not any(row["name"] == "mcp" and "result" not in row for row in calls)):
                        # The engine's "mcp" result with no "mcp" call: its step broke, no tool ran.
                        self.event("notice", step_notice(event.payload.get("content")))
                        continue
                    if event.type == "tool_call" and isinstance(event.payload, dict):
                        calls.append({"name": event.payload.get("name", "tool"), "args": event.payload.get("args") or {},
                                      "id": str(event.payload.get("call_id") or "")})
                    if event.type == "tool_result" and isinstance(event.payload, dict):
                        name = event.payload.get("name")
                        if name in {"delegate_task", "call_model", "subagent_output", "model_result", "continue_subagent", "continue_model"}:
                            self.publish_jobs()  # the agent has the subagent's result: its tab says so now
                        # By the call's id; by the name only where one side has none.
                        identifier = str(event.payload.get("call_id") or "")
                        call = next((row for row in calls if identifier and row.get("id") == identifier and "result" not in row), None) or next(
                            (row for row in reversed(calls) if "result" not in row and row["name"] == name
                             and not (identifier and row.get("id"))), None)
                        if call is None:
                            call = {"name": name or "tool", "args": {}}
                            calls.append(call)
                        content = event_blocks(str(event.payload.get("content") or ""))
                        meter.grow(result_tokens(content))
                        # What is left of it for the next message and the breakdown: a picture's bytes are no words.
                        call["result"], call["media"] = result_words(content), media_summary(content) is not None
                    if (now - last_telemetry >= 0.25 or event.type == "tool_result") and event.type != "stats":
                        emit("telemetry", {"in_tok": self.control.ctx_used, "ctx_limit": self.control.ctx_limit,
                                           "context_used": meter.used, "context_exact": meter.synced,
                                           "elapsed": round(now - started, 1), "tps": speed.rate(),
                                           "out_tok": round(speed.chars / 4), "tps_estimated": True})
                        last_telemetry = now
                    if event.type == "stats" and isinstance(event.payload, dict):
                        received_stats = True
                        # What the server counted for the turn's answers, their reasoning included,
                        # before the engine's own count of the answer's text alone.
                        reported = self.turn_usage["completion"] or event.payload.get("out_tok")
                        if reported:
                            event.payload["out_tok"] = reported
                        event.payload["tps_estimated"] = not reported and bool(streamed_chars)
                        if event.payload["tps_estimated"]:
                            event.payload["out_tok"] = round(speed.chars / 4)
                        # The engine divides by the whole turn, waits included. An answer too short
                        # to time here (a word or two) has the server's own figure, or none at all.
                        event.payload["tps"] = speed.rate(reported or None) or self.turn_speed or 0
                    if event.type == "ended":
                        cut_short = True
                        failed = failed or event.payload.get("reason") == "too_long"
                        self.event("notice", ended_notice(event.payload))
                        continue
                    if event.type == "cancelled":
                        cancelled_event = True
                    if event.type == "error":
                        failed = True
                    if plan["open"] and event.type == "thinking":
                        if plan["id"] is None:
                            plan["id"] = "planning-" + uuid.uuid4().hex[:12]
                            self.event("tool_call", {"name": "planning", "args": {}, "call_id": plan["id"]})
                        plan["text"].append(str(event.payload or ""))
                        continue
                    if plan["open"] and event.type == "thinking_done":
                        close_plan()
                    # The page gets the answer without the chat's title; the history and the counts above have it.
                    for kind, payload in titles.events(event.type, event.payload) if titles else [(event.type, event.payload)]:
                        self.event(kind, payload)
                    if event.type == "done" and titles and titles.alone and not cut_short:
                        self.event("notice", ended_notice({"reason": "empty"}))

        producer = asyncio.create_task(produce())
        cancel_wait = asyncio.create_task(self.control.cancel.wait())
        try:
            await asyncio.wait({producer, cancel_wait}, return_when=asyncio.FIRST_COMPLETED)
            if cancel_wait.done() and not producer.done():
                try:
                    # The agent ends by itself at once; this is for work that does not look at the stop.
                    await asyncio.wait_for(asyncio.shield(producer), timeout=1.7 if self.control.tools_running() else 0.6)
                except asyncio.TimeoutError:
                    producer.cancel()
                    await asyncio.gather(producer, return_exceptions=True)
                    # Some simple/custom modes do not implement the core cancellation plane.
                    memory = self.model.memory.get_all()
                    if partial and memory and getattr(memory[-1], "type", "") == "human":
                        # As it was written, with no mark inside it: a model that finds "[Interrupted
                        # by user]" in its own answer ends the next one with a mark of its own making.
                        self.model.memory.add_assistant("".join(partial))
                        self.app_notes.append(STOPPED_ANSWER)
            else:
                await producer
            if self.control.cancel.is_set() and not cancelled_event:
                emit("cancelled", "")
        except Exception as exc:
            failed = True
            from agent_sim.core.model_retry import words
            emit("error", words(exc))
            traceback.print_exc(file=sys.stderr)
        finally:
            cancel_wait.cancel()
            await asyncio.gather(cancel_wait, return_exceptions=True)
            self.control.finish()
            # A background result or a message of the user that arrived after the agent's last
            # step would be lost with the turn: it goes to the app, which starts the next turn with it.
            with self.lock:
                held, self.held = self.held, []
            leftover = held + [{"id": None, "text": text} for text in await self.control.drain_inject()]
            steering = []
            for row in leftover:
                if row["text"].startswith("[Background task "):
                    emit("background_done", {"task_id": "", "text": row["text"], "detail": ""})
                elif row["text"].strip():
                    steering.append(row)
            if steering:
                emit("steering_left", {"texts": [row["text"] for row in steering], "ids": [row["id"] for row in steering]})
            memory = self.model.memory.get_all()
            if failed and partial and memory and memory[-1].type == "human":
                self.model.memory.add_assistant("".join(partial))
            self.previous_tools = calls
            try:
                used = self.desktop_tools.memory.used("".join(partial), calls)
                if used:
                    emit("memory_used", used)
            except Exception as exc:  # the notebook is held by another process: the answer stands without the line
                print(f"Notes used: {exc}", file=sys.stderr)
            self.sync_mode()
            if plan["open"]:
                close_plan()
            if self.desktop_tools.research is not None and partial and not failed:
                # Links in the answer that the agent never saw anywhere are most likely made up.
                unseen = self.desktop_tools.research.unknown_links("".join(partial))
                if unseen:
                    self.event("notice", {"key": "researchUnseenLinks", "detail": "\n".join(unseen)})
            if not received_stats:
                elapsed = max(0.01, time.monotonic() - started)
                # What the server counted for the turn (its reasoning too): the time the speed is
                # divided by covers the reasoning, so the answer's own few tokens gave "3 tok/s".
                counted = self.turn_usage["completion"]
                out_tok = counted or count_tokens("".join(partial))
                emit("stats", {"in_tok": self.control.ctx_used, "out_tok": out_tok, "ctx_limit": self.control.ctx_limit,
                               "elapsed": round(elapsed, 2), "tps": speed.rate(out_tok or None) or self.turn_speed or 0,
                               "tps_estimated": not counted})
            if self.options.get("keep_turn_tools"):
                # The whole turn stays in the history: the next one starts where this one ended.
                self.next_start = round(meter.used) if meter.synced else None
            elif self.turn_prompt:
                # Between turns only the answer joins the history; this turn's tool results do not.
                self.next_start = self.turn_prompt + count_tokens("".join(partial))
            if meter.synced:
                # The last call as the server counted it, plus anything written after it.
                emit("telemetry", {"context_used": meter.used, "context_exact": True})
            else:
                emit("telemetry", {"context_used": estimate_tokens(self.model.memory.get_all()), "context_exact": False})
            self.meter = None
            emit("pause", None)
            self.publish_jobs()
            # What must not be lost comes first: after Stop the app ends a silent engine within
            # seconds, and hashing a large project for the changes list can take longer than that.
            try:
                self.snapshot()
            except Exception as exc:
                emit("notice", "Memory snapshot could not be saved: " + str(exc))
            self.publish_turn_files()
            # Each answer shows what its turn read and wrote: the server's figures when it reported
            # them, otherwise the engine's estimate.
            usage = self.turn_usage
            slips = self.script_notices()
            from sim_gui.engine.secret_mask import MASK
            hidden = MASK.take()
            if hidden:
                # The user's own by name, "shop password ×2"; the ones found without a name by their number.
                own = {MASK.labels.get(name, name): places for name, places in hidden.items() if not name.startswith(("_", "hidden_"))}
                if own:
                    self.event("notice", {"key": "secretsNamed", "detail": ", ".join(name + (f" ×{places}" if places > 1 else "") for name, places in own.items())})
                if len(hidden) > len(own):
                    self.event("notice", {"key": "secretsHidden", "detail": str(len(hidden) - len(own))})
            emit("turn_usage", {"read": usage["prompt"] or self.control.ctx_used,
                                "written": usage["completion"] or count_tokens("".join(partial)),
                                "calls": usage["calls"], "exact": bool(usage["calls"]), **self.cache_summary(),
                                **({"all": self.turn_tokens} if self.turn_tokens else {}),
                                # What the turn cost, as OpenRouter counted it, and who served it.
                                **({"cost": round(self.turn_cost["usd"], 8)} if self.turn_cost["calls"] else {}),
                                **({"provider": self.turn_provider} if self.turn_provider else {}),
                                **({"switches": self.turn_switches[:20]} if self.turn_switches else {}),
                                **({"slips": slips} if slips else {}),
                                # How many tools the agent called: an answer that reports work after
                                # none is marked on the page (a model can make such a report up).
                                **({"tools": sum(1 for row in calls if row["name"] != "user_steering")}
                                   if self.plans() and partial and not failed and not self.control.cancel.is_set() else {})})
            if self.timeline is not None:
                self.timeline.end()
            if self.hook_notes:
                self.flush_hook_notes(later=True)
            WAITING.tell()
            emit("turn_finished")
            # Reading the project for the list of changes takes as long as the project is large: the
            # answer (or the stop) does not wait for it.
            self.final_changes = asyncio.create_task(self.count_changes())
            self.publish_breakdown()  # what the context is made of now (estimate; exact on request)

    async def count_changes(self):
        self.changes_dirty = False
        try:
            emit("file_changes", await asyncio.to_thread(self.tracker.summary, True))
        except Exception as exc:
            emit("notice", "Cannot calculate file changes: " + str(exc))

    async def run(self):
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue()
        threading.Thread(target=self.read_commands, args=(command_stream(),), daemon=True).start()
        quick_start.libraries()
        if os.environ.pop("WORKROOM_PRELOAD", ""):
            preload()
            quick_start.ready()
            await asyncio.sleep(0)  # a command that came meanwhile gets into the queue
            if self.queue.empty():  # the spare: it has the time now
                self.read_certificates()
            quick_start.write_later(lambda: self.model is None and self.queue.empty())
        try:
            while not self.shutting_down:
                command = await self.queue.get()
                kind = command.get("type")
                if kind == "shutdown":
                    break
                if kind == "init":
                    await self.initialize(command)
                    quick_start.ready()
                elif kind == "send" and self.model:
                    from sim_gui.engine.model_gate import set_overrides, set_thinking_stop
                    set_overrides(command.get("sampling") or {})
                    set_thinking_stop(command.get("thinking_stop"))
                    self.watch_scripts(command.get("scripts"), str(command.get("text", "")))
                    if command.get("compact_cache") is not None:
                        self.summary_writer.enabled = bool(command["compact_cache"])
                    if command.get("cache_marks") is not None:
                        # Settings -> Connection: cache marks for Claude and Qwen through OpenRouter.
                        from agent_sim.core.config import get_settings
                        get_settings().prompt_cache_marks = bool(command["cache_marks"])
                    self.compaction_keep(command.get("keep"))
                    self.mask_secrets(command.get("mask"))
                    self.attended = command.get("attended", True) is not False
                    if self.locks is not None:
                        self.locks.sent_by_user(command.get("locks_sent"), command.get("locks_given") or ())
                    await self.use_slots(command.get("slots"))
                    self.guard.configure(command.get("guard"))
                    self.follow_language((command.get("guard") or {}).get("language"))
                    if command.get("system_prompt") is not None:
                        self.set_role_prompt(str(command["system_prompt"])[:20000])
                    self.steering_wait = bool(command.get("steering_wait", True))
                    self.name_chat = bool(command.get("name_chat"))
                    self.before = None
                    if command.get("undo"):
                        self.remember(str(command["undo"]))
                    self.terminal_note = (self.terminal_note + "\n\n" + str(command.get("terminal") or "")).strip()[:100000]
                    self.library_changes = command.get("library") if isinstance(command.get("library"), dict) else None
                    if moved := command.get("folder_moved"):
                        self.app_notes.append(f"The project's folder was renamed or moved: it is {moved['to']} now. Paths under {moved['from']} "
                                              "in what was said before lead to the same files there.")
                    # Deep research's brief: its texts come when the user is there to answer one.
                    self.brief_texts = command.get("brief") if isinstance(command.get("brief"), dict) else None
                    await self.turn(str(command.get("text", "")), command.get("planning", True), command.get("title"), command.get("asked"))
                    quick_start.over()
                elif kind == "mcp_control" and self.model:
                    server = command.get("server")
                    if server:
                        try:
                            emit("mcp_state", await self.desktop_tools.restart(server))
                        except (OSError, ValueError) as exc:
                            emit("mcp_state", str(exc))
                    self.desktop_tools.publish()
                elif kind == "permission" and self.permission_context:
                    from agent_sim.core.permissions import MODES
                    if command.get("mode") in MODES:
                        self.set_mode(command["mode"])
                elif kind == "undo" and self.model:
                    self.undo(str(command.get("id") or ""))
                elif kind == "command" and self.model:
                    self.before = None
                    if command.get("undo") and not await asyncio.to_thread(self.wait_settled, str(command["undo"])):
                        continue
                    self.brief_texts = None
                    if command.get("compact_cache") is not None:
                        self.summary_writer.enabled = bool(command["compact_cache"])  # /compact follows it too
                    self.compaction_keep(command.get("keep"))
                    self.mask_secrets(command.get("mask"))
                    await self.command(str(command.get("text", "")))
        except Exception as exc:
            emit("error", f"Engine startup failed: {exc}")
            traceback.print_exc(file=sys.stderr)
            return 1
        finally:
            if self.final_changes is not None and not self.final_changes.done():
                await asyncio.wait({self.final_changes}, timeout=3)  # the last turn's list of changes
            for manager in self.subagent_managers:
                manager.set_enabled(False)
            if hasattr(self, "prompt_context"):
                self.prompt_context.__exit__(None, None, None)
            if hasattr(self, "change_watch"):
                self.change_watch.cancel()
            try:
                # Commands the agent left running in the background end with their engine: the
                # next one (after a revert or a changed setting) could not reach them.
                from agent_sim.core.background_tasks import background_tasks
                await asyncio.to_thread(background_tasks.stop_all)
            except Exception:
                pass
            try:
                from agent_sim.mcp_client.client import get_mcp_manager
                manager = get_mcp_manager()
                if manager is not None:
                    await asyncio.to_thread(manager.close)
            except Exception:
                pass
        return 0


if __name__ == "__main__":
    if os.environ.get("AGENT_SIM_GUI_TRACE"):
        import faulthandler
        faulthandler.dump_traceback_later(20, repeat=True)
    raise SystemExit(asyncio.run(Worker().run()))
