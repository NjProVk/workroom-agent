"""Observe the existing SubagentManager without replacing its executor or permissions."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import json
import time
from types import MethodType

CURRENT_SUBAGENT = ContextVar("desktop_subagent", default=None)
CURRENT_OBSERVER = ContextVar("desktop_subagent_observer", default=None)
# A request the app makes on the side (the main agent answering a subagent): not the chat's context.
SIDE_REQUEST = ContextVar("desktop_side_request", default=False)
LEVELS = {"plan": 0, "default": 1, "acceptEdits": 2, "bypassPermissions": 3}
# The user pressed "Answer now" on a subagent: what the tool it runs, and any call after, is answered with.
ANSWER_NOW_NOTE = ("The user asked for your answer now. This tool call was not carried out, and no further call "
                   "will be: do not call tools again. Write your final report at once from what you already "
                   "have: what you found or did, and what is left undone.")


def limits(manager, options, prefix="subagents"):
    """The user's limits for every subagent run: model calls and seconds, 0 meaning none."""
    if f"{prefix}_max_turns" in options:
        manager.max_turns = max(0, int(options.get(f"{prefix}_max_turns") or 0))
    if f"{prefix}_timeout" in options:
        manager.timeout = max(0, int(options.get(f"{prefix}_timeout") or 0))


def foreground_only(manager, owner):
    """Settings -> Subagents, "May run in the background" off: every subagent is waited for, as
    a server with one slot can serve only one model at a time anyway. The tools lose their
    background argument, and a definition that asks for the background is waited for too."""
    from langchain_core.tools import StructuredTool

    original = manager._wait

    async def wait(self, job, operation, background):
        return await original(job, operation, False)
    manager._wait = MethodType(wait, manager)

    async def delegate_task(task: str, name: str = "", agent: str = "") -> str:
        return await manager.delegate(task, name, agent, False)

    async def continue_subagent(subagent_id: str, message: str) -> str:
        return await manager.continue_job(subagent_id, message, False)

    replacements = {"delegate_task": delegate_task, "continue_subagent": continue_subagent}
    tools = getattr(owner, "_tools", None)
    for index, tool in enumerate(list(tools or [])):
        if tool.name in replacements:
            description = (tool.description.replace("; optional background returns task_id immediately", "")
                           .replace(" background=true returns at once; read the answer with subagent_output.", ""))
            tools[index] = StructuredTool.from_function(coroutine=replacements[tool.name], name=tool.name,
                                                        description=description + " It runs while you wait for its result.",
                                                        metadata=tool.metadata)


def tell_when_done(manager, finished):
    """A subagent the main agent left running in the background: its end is told as a background
    command's is (Worker.subagent_finished), unless the main agent has read its result by then. The
    engine itself only keeps the result for subagent_output, and an agent that answered "we go on
    once it is done" would wait for the user."""
    original_wait, original_output = manager._wait, manager.output

    async def wait(self, job, operation, background):
        before = job.get("monitor")
        answer = await original_wait(job, operation, background)
        monitor = job.get("monitor")
        if monitor is not None and monitor is not before:
            job["told"] = False

            def ended(task, job=job):
                if not task.cancelled() and task.exception() is None and not job.get("told"):
                    job["told"] = True
                    finished(job, task.result())
            monitor.add_done_callback(ended)
        return answer

    def output(self, identifier):
        answer = original_output(identifier)
        job = self.jobs.get(identifier) or {}
        if job.get("status") not in (None, "running"):
            job["told"] = True  # read by the agent: nothing to tell
        return answer
    manager._wait = MethodType(wait, manager)
    manager.output = MethodType(output, manager)


def attach_subagents(mode, options: dict, emit, outputs, context_limit=None, extra_tools=(), finished=None):
    register_tool_hook()
    managers, owners, pending, seen = [], {}, [mode], set()
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        manager = getattr(item, "_subagent_manager", None)
        if manager is not None:
            managers.append(manager)
            owners[id(manager)] = item
        developer = getattr(item, "_developer", None)
        if developer is not None:
            pending.append(developer)

    for manager in managers:
        if not options.get("subagents_background", True):
            foreground_only(manager, owners[id(manager)])
        manager.max_concurrent = options.get("subagents_max_concurrent", 2)
        # A team block's subagent helpers (sim_gui/scheme_team.py), over the built-in definitions.
        if options.get("scheme_team"):
            from sim_gui.engine.team_tools import helper_definitions
            manager.definitions = {**manager.definitions, **helper_definitions(options["scheme_team"])}
        limits(manager, options)
        # Its own conversation kept within its model's context (Settings -> Subagents).
        manager.compaction = bool(options.get("subagents_compaction", True))
        manager.context_limit = context_limit
        if finished is not None:
            tell_when_done(manager, finished)
        manager.set_enabled(bool(options.get("subagents_enabled")))
        native, mcp = split_tools(manager.tools)
        manager.tools = (native if options.get("subagents_allow_tools", True) else []) + (mcp if options.get("subagents_allow_mcp") else [])
        manager.extra_tools = list(extra_tools)
        if extra_tools:
            from sim_gui.engine.subagent_questions import ASK_NOTE
            manager.extra_prompt = ASK_NOTE
        # A copy enables token callbacks for delegated models without changing the parent client.
        if "streaming" in type(manager.llm).model_fields:
            manager.llm = manager.llm.model_copy(update={"streaming": True})
        observe(manager, emit, outputs, options.get("subagents_permission_mode", "inherit"),
                options.get("subagents_can_ask", False), context_limit=context_limit,
                parent_answers=bool(options.get("subagents_parent_answers")))
    return managers


def register_tool_hook():
    """Tool calls of a delegated run reach the panel through the runtime's pre-tool hook,
    which also sees calls refused before they run. Other models' runs use the same hook."""
    from agent_sim.core.hooks import register_hook

    def before_tool(payload):
        observer = CURRENT_OBSERVER.get()
        if observer is not None:
            observer.send("tool_call", {"name": payload["name"], "args": payload.get("args", {}),
                                        "call_id": payload.get("tool_call_id", "")})
            if observer.answer_now:
                # The user wants this subagent's answer now: its calls are refused from here on.
                return {"behavior": "deny", "reason": ANSWER_NOW_NOTE}
        return None
    register_hook("pre_tool_use", before_tool)


def split_tools(tools):
    native, mcp = [], []
    for tool in tools:
        metadata = getattr(tool, "metadata", None) or {}
        is_mcp = metadata.get("is_mcp") or metadata.get("mcp_server") or tool.name.startswith("mcp_")
        (mcp if is_mcp else native).append(tool)
    return native, mcp


def split_think(state, token):
    """A llama.cpp server sends the reasoning inside the answer, as <think>…</think> at its start:
    shown as the subagent's thinking (and stopped as such), the rest as its answer. A tag split
    across tokens is held until the next one."""
    out, text = [], state["held"] + token
    state["held"] = ""
    while text:
        if state["mode"] == "start":
            begun = text.lstrip()
            if not begun or ("<think>".startswith(begun) and begun != "<think>"):
                state["held"] = text  # only spaces, or the tag's first letters, so far
                break
            if begun.startswith("<think>"):
                state["mode"], text = "think", begun[len("<think>"):]
            else:
                state["mode"] = "content"
            continue
        if state["mode"] == "think":
            end = text.find("</think>")
            if end < 0:
                keep = next((size for size in range(min(len(text), 7), 0, -1) if "</think>".startswith(text[-size:])), 0)
                out.append(("thinking", text[:len(text) - keep]))
                state["held"] = text[len(text) - keep:]
                break
            out.append(("thinking", text[:end]))
            state["mode"], text = "content", text[end + len("</think>"):].lstrip("\n")
            continue
        out.append(("content", text))
        break
    return [(kind, piece) for kind, piece in out if piece]


def observer_class(emit, outputs):
    from langchain_core.callbacks import AsyncCallbackHandler

    class Observer(AsyncCallbackHandler):
        def __init__(self, identifier, context_limit=0):
            from sim_gui.engine.turn_support import ContextMeter
            self.identifier = identifier
            self.streamed = set()
            self.think = {}  # run -> where its answer is: before, inside or after <think>…</think>
            self.tools = {}
            self.results = set()
            # The subagent's own conversation: how full its context is and how far it got.
            self.meter = ContextMeter(0)
            self.context_limit = int(context_limit or 0)
            self.model_calls = self.tool_calls = self.turn_limit = 0
            self.sent_at = 0.0
            self.answer_now = False  # set by the user's "Answer now": no more tool calls in this run
            # Its model calls under way (run -> when asked, first and last piece, pieces so far): the
            # page shows one that writes and how fast, or that waits for its first word, so a long
            # answer is told from one that hangs. speed: the last finished call's tokens a second.
            self.calls = {}
            self.speed = 0.0
            self.written = 0
            self.spent = None  # hears of each call's tokens and price (a model the agent called)

        def send(self, kind, payload):
            if kind == "tool_result":
                payload = outputs.capture(payload)
            emit("subagent_event", {"id": self.identifier, "event": {"type": kind, "payload": payload}})

        def report(self, force=False):
            now = time.monotonic()
            if not force and now - self.sent_at < 0.4:
                return
            self.sent_at = now
            live = next(iter(self.calls.values()), None)
            pieces, first = (live["pieces"], live["first"]) if live else (0, 0.0)
            self.send("telemetry", {"context_used": self.meter.used, "context_exact": self.meter.synced,
                                    "ctx_limit": self.context_limit, "model_calls": self.model_calls,
                                    "tool_calls": self.tool_calls, "turn_limit": self.turn_limit,
                                    "speed": round(self.speed, 1), "written": self.written,
                                    # "waiting": asked, no word yet (the server reads the prompt);
                                    # "writing": words coming, about live_tokens of them so far.
                                    "live": ("writing" if pieces else "waiting") if live else "",
                                    "live_tokens": pieces,
                                    "live_speed": round(pieces / (now - first), 1) if pieces > 3 and now - first > 0.5 else 0})

        def usage(self, prompt, completion):
            """The server's count after one of the subagent's model calls."""
            if prompt + completion > 0:
                self.meter.sync(prompt + completion)
                self.report(True)

        def setup(self, info):
            """What the subagent was given: shown as the first step of its transcript."""
            from agent_sim.core.summarize import count_tokens
            tools = list(info.get("tools") or [])
            self.turn_limit = int(info.get("turns") or 0)
            prompt = str(info.get("prompt") or "")
            # Its first request holds the system prompt and the task before the server counts it.
            self.meter.grow(count_tokens(prompt) + count_tokens(str(info.get("task") or "")) + 40 * len(tools)
                            + int(info.get("history_tokens") or 0))
            if info.get("continued"):
                # A follow-up: its transcript already shows what it was given, and its earlier
                # tool results were shown when they came.
                self.results.update(getattr(message, "tool_call_id", None) for message in info.get("history") or []
                                    if getattr(message, "type", "") == "tool")
                self.report(True)
                return
            call = "setup-" + self.identifier
            self.send("tool_call", {"name": "subagent_setup", "call_id": call,
                                    "args": {"model": info.get("model") or "", "tools": len(tools), "skills": bool(info.get("skills")),
                                             "turns": self.turn_limit, "timeout": int(info.get("timeout") or 0),
                                             "context": self.context_limit}})
            body = prompt.strip() + "\n\n---\nTools (" + str(len(tools)) + "): " + (", ".join(tools) or "none")
            self.send("tool_result", {"name": "subagent_setup", "call_id": call, "content": body})
            self.report(True)

        async def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
            self.calls[run_id] = {"asked": time.monotonic(), "first": 0.0, "last": 0.0, "pieces": 0}
            self.report(True)

        async def on_llm_new_token(self, token, *, run_id, chunk=None, **kwargs):
            from agent_sim.core.llm_stream import extract_reasoning_delta
            message = getattr(chunk, "message", None)
            reasoning = extract_reasoning_delta(message) if message else ""
            if token or reasoning:
                # A streamed piece is about one token on llama.cpp, Strata and OpenAI-style servers.
                call = self.calls.setdefault(run_id, {"asked": time.monotonic(), "first": 0.0, "last": 0.0, "pieces": 0})
                now = time.monotonic()
                call["first"] = call["first"] or now
                call["last"] = now
                call["pieces"] += 1
            if reasoning:
                self.send("thinking", reasoning)
                self.meter.grow(len(reasoning) / 4)
            if token:
                self.streamed.add(run_id)
                for kind, text in split_think(self.think.setdefault(run_id, {"mode": "start", "held": ""}), token):
                    self.send(kind, text)
                self.meter.grow(len(token) / 4)
            self.report()

        async def on_llm_end(self, response, *, run_id, **kwargs):
            self.model_calls += 1
            call = self.calls.pop(run_id, None)
            held = self.think.pop(run_id, None)
            if held and held["held"].strip():
                self.send("thinking" if held["mode"] == "think" else "content", held["held"])
            for batch in response.generations[:1]:
                for generation in batch[:1]:
                    message = getattr(generation, "message", None)
                    if run_id not in self.streamed and getattr(message, "content", None):
                        self.send("content", message.content if isinstance(message.content, str) else json.dumps(message.content, ensure_ascii=False))
                    usage = getattr(message, "usage_metadata", None)
                    written = int((usage or {}).get("output_tokens") or 0) or (call["pieces"] if call else 0)
                    if call and call["first"] and written:
                        self.written += written
                        # The server's own figure when it gives one (llama.cpp, Strata), else the
                        # tokens over the time they came in.
                        timings = (getattr(message, "response_metadata", None) or {}).get("timings") or {}
                        spent = call["last"] - call["first"]
                        self.speed = float(timings.get("predicted_per_second") or 0) or (written / spent if spent > 0.3 else self.speed)
                    if usage:
                        self.send("stats", {"in_tok": usage.get("input_tokens", 0), "out_tok": usage.get("output_tokens", 0)})
                        self.usage(usage.get("input_tokens", 0) or 0, usage.get("output_tokens", 0) or 0)
                        if self.spent is not None:
                            self.spent(self.identifier, usage.get("input_tokens", 0) or 0, usage.get("output_tokens", 0) or 0,
                                       (getattr(message, "response_metadata", None) or {}).get("cost"))
            self.report(True)

        async def on_llm_error(self, error, *, run_id, **kwargs):
            self.calls.pop(run_id, None)
            self.report(True)

        async def on_tool_start(self, serialized, input_str, *, run_id, inputs=None, **kwargs):
            # The runtime pre-hook reports the call; emitting here would duplicate successful
            # calls and miss calls refused before execution.
            self.tools[run_id] = serialized.get("name", "tool")

        async def on_tool_end(self, output, *, run_id, **kwargs):
            self.tools.pop(run_id, None)

        async def on_tool_error(self, error, *, run_id, **kwargs):
            self.tools.pop(run_id, None)

        async def on_chain_end(self, outputs, **kwargs):
            from langchain_core.messages import ToolMessage
            from agent_sim.core.summarize import count_tokens

            def visit(value, depth=0):
                if depth > 8:
                    return
                if isinstance(value, ToolMessage):
                    identifier = value.tool_call_id
                    if identifier not in self.results:
                        self.results.add(identifier)
                        self.tool_calls += 1
                        content = value.content if isinstance(value.content, str) else json.dumps(value.content, ensure_ascii=False)
                        self.meter.grow(count_tokens(content[:400000]))
                        self.send("tool_result", {"name": value.name or "tool", "call_id": identifier, "content": value.content})
                        self.report(True)
                elif isinstance(value, dict):
                    for item in value.values():
                        visit(item, depth + 1)
                elif isinstance(value, (list, tuple)):
                    for item in value:
                        visit(item, depth + 1)
            visit(outputs)

    return Observer


def observe(manager, emit, outputs, permission_mode="inherit", can_ask=False, label=None,
            context_limit=None, parent_answers=False):
    """Report a manager's delegated runs to the desktop: status, streamed text and tool calls.
    permission_mode can only lower the chat's mode. label names the model in the Subagents
    panel instead of the agent definition. context_limit gives the subagent model's context
    (a number, or a function for one learned later). With parent_answers the main agent hears
    the subagent's questions and approvals first, so prompts must reach the app even when the
    user takes none of them (can_ask)."""
    from langchain_core.runnables.config import set_config_context
    from agent_sim.core.permissions import get_permission_context
    from agent_sim import embed

    Observer = observer_class(emit, outputs)
    original = manager._execute

    def setup(control, details):
        observer = CURRENT_OBSERVER.get()
        if observer is not None:
            observer.setup({**details, "task": (CURRENT_SUBAGENT.get() or {}).get("task", "")})
    manager.on_setup = setup

    def steering(job, kind, rows, text, call):
        """What the user wrote to a running subagent joined its conversation ("delivered"), or its
        run ended first ("left"). A delivered message is shown among the subagent's steps as in the
        main chat: a user_steering call with what the subagent read as its result."""
        observer = job.get("observer")
        # First what became of the messages: the app ends the subagent's answer so far there, and
        # the step below begins what it writes next.
        emit("subagent_steering", {"id": job["id"], "kind": kind, "ids": [row["key"] for row in rows if row.get("key")]})
        if kind == "delivered" and call and observer is not None:
            from agent_sim.core.summarize import count_tokens
            observer.results.add(call)  # the graph reports that tool result too: shown once
            observer.send("tool_call", {"name": "user_steering", "args": {"source": "user"}, "call_id": call})
            observer.send("tool_result", {"name": "user_steering", "call_id": call, "content": text})
            observer.meter.grow(count_tokens(text))
            observer.report(True)
    manager.on_steering = steering

    async def observed(self, task, control, *more, _original=original):
        job = next((job for job in self.jobs.values() if job.get("control") is control), None)
        identifier = job["id"] if job else __import__("uuid").uuid4().hex[:12]
        definition = embed.running_subagent()
        limit = int((context_limit() if callable(context_limit) else context_limit) or 0)
        # A follow-up (more holds the earlier conversation) keeps its tab: the first task stays in
        # the header, the follow-up joins the transcript, and "run" tells this run from the last.
        followup = task if more else ""
        info = {"id": identifier, "name": job["name"] if job else identifier,
                "agent": label or (definition.name if definition else "general-purpose"),
                "task": (job or {}).get("brief") or task, "status": "running",
                "can_ask": bool(can_ask), "ctx_limit": limit, "run": (job or {}).get("run", 1), "followup": followup}
        from sim_gui.services.browser import subagent_ended
        emit("subagent_status", info)
        token = CURRENT_SUBAGENT.set(info)
        observer = Observer(identifier, limit)
        observer.spent = getattr(self, "on_spent", None)
        # Its counts go on across follow-ups.
        observer.model_calls, observer.tool_calls = (job or {}).get("counts", (0, 0))
        observer_token = CURRENT_OBSERVER.set(observer)
        if job is not None:
            job["observer"] = observer  # this run's: "Answer now" reaches it through the job
        from sim_gui.engine.turn_support import retry_notice
        control.on_model_retry = lambda details: observer.send("notice", retry_notice(details))
        context = get_permission_context()
        if permission_mode != "inherit" and LEVELS[permission_mode] < LEVELS[context.mode]:
            context.mode = permission_mode
        context.avoid_permission_prompts = not (can_ask or parent_answers)
        try:
            with set_config_context({"callbacks": [observer]}) as runnable_context:
                result = await asyncio.create_task(_original(task, control, *more), context=runnable_context)
            observer.report(True)
            if job is not None:
                # Before the report: the job list, published on a timer, must not say "running" after it.
                job["status"] = "completed"
            emit("subagent_status", {**info, "status": "completed"})
            return result
        except asyncio.CancelledError:
            emit("subagent_status", {**info, "status": "cancelled"})
            raise
        except Exception as exc:
            from agent_sim.core.model_retry import words
            emit("subagent_event", {"id": identifier, "event": {"type": "error", "payload": words(exc)}})
            emit("subagent_status", {**info, "status": "error"})
            raise
        finally:
            if job is not None:
                job["counts"] = (observer.model_calls, observer.tool_calls)
            subagent_ended(identifier)
            CURRENT_OBSERVER.reset(observer_token)
            CURRENT_SUBAGENT.reset(token)

    manager._execute = MethodType(observed, manager)
