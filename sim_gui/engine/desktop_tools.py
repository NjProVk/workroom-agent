"""Desktop-only tools layered on the engine's existing MCP and permission runtime."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import json
from pathlib import Path
import sys
import time

from sim_gui.services.mcp import NAME, configured_servers, local_url, matches
from sim_gui.services.notebook import Notebook
from sim_gui.services.settings import atomic_json

# Lets the confirmation card offer "always allow" for exactly the call being asked about.
CURRENT_MCP_CALL = ContextVar("desktop_mcp_call", default=None)
MAX_PAUSE = 300
PAUSE_BUDGET = 900
PREVIEW = 400
PAGE = 8000
ATTACH_BUDGET = 6000
ATTACH_NOTE = 2500
NOTEBOOK_PROMPT = """## Your notebook (long-term memory across all projects)
You have a private notebook that persists across every session and every project. Only you write in it. It holds leads for your future self, not records of what happened: things that stay true and tell you where to look or what to try.
What belongs there:
- the user: name, language, preferences, habits, hardware and software setup, the projects they work on;
- know-how that holds beyond one project: how a tool, server or API behaves, which approach works for a kind of problem, where to find things;
- lessons with their cause: "X fails when Y; do Z instead".
What does not belong there:
- tool output, file contents, logs, versions, statuses or any data you can fetch again: it goes stale;
- one-off events: an error you got once may not happen next time. Record a cause and its fix only once you understand them;
- anything about one project: that goes in the project's notes file (AGENTS.md), not here.
Write a lead, not a result: "the build log is in out/build.log", not what the log said today.
How to use it:
- When a task may touch something you have met before, check the notebook first: notebook_search, then notebook_read for the full text.
- Write as soon as you learn something durable, not only at the end of a task. Skip trivia. One topic per note, a clear title, short factual lines; add dates when time matters.
- Update instead of duplicating: notebook_edit replaces or deletes one exact fragment, appends text, or renames a note. notebook_save replaces a whole note, so read it in full first.
- Never store passwords, tokens or other secrets.
"""
NOTIFICATION_PROMPT = """## Notifications to the user's phone
The user is often away from the computer. send_notification puts a message on their phone (their Telegram bot or the notification channels they set up).
- Before you call a tool that needs the user's approval, first call send_notification: say what you are about to do and that it waits for their approval. Then call that tool right away. {asking}
- Before ask_user, notify the same way, with the question in one line, so they know to come back.
- When a long task has finished or failed and the user should look at it, notify once.
- Do not send routine progress. Never put passwords, keys or tokens in a notification.
"""


def send_notification_doc():
    return """Send a short message to the user's phone: their Telegram bot and the notification channels they set up.
Use it right BEFORE a tool call that needs the user's approval and before ask_user, so the user,
who may be away from the computer, knows the agent is waiting for them; then make that call.
Also use it once when a long task has finished or failed. Not for routine progress, never with secrets.
text: the message, at most 4096 characters; lead with what you need from the user.
format: "text" (plain, the default), "markdown" (Telegram Markdown: *bold*, _italic_, `code`,
```code block```, [link](https://example.com)) or "html" (<b>, <i>, <u>, <s>, <code>, <pre>,
<a href="...">, <blockquote>; write &lt; &gt; &amp; for <, >, & in plain text). If Telegram cannot
parse the formatting, the text is sent as plain text and you are told so; other channels show the text as it is.
silent: true delivers the message without a sound."""


class DesktopTools:
    def __init__(self, worker, engine, project, runtime, options):
        from agent_sim.core.tool_meta import define, BUILTIN_TOOL_META

        # The notebook is the agent's own memory, not the user's project. Asking on every
        # note would defeat it, so confirmation is opt-in; every note stays visible in the UI.
        private = {"destructive": True} if options.get("notebook_confirm") else {"read_only": True}
        for name, properties in {
            "agent_pause": {"read_only": True},
            "notebook_search": {"read_only": True},
            "notebook_read": {"read_only": True},
            "notebook_save": private,
            "notebook_edit": private,
            "notebook_delete": private,
            "session_mcp": {"destructive": True},
            # A new session runs an agent of its own, so starting one asks like any action would.
            "start_session": {"destructive": True},
            "session_status": {"read_only": True},
            # Goes to the user's own bot, before approvals: asking for approval to send it would defeat it.
            "send_notification": {"read_only": True},
            # The chat's console: running a command there asks like run_command; reading it does not.
            "terminal_run": {},
            "terminal_read": {"read_only": True},
            # A scheme block asking the block before it: a question, like ask_parent_agent; no approval.
            "ask_previous_block": {"read_only": True},
            # Only returns the rules for drawing a visual in the answer.
            "visual_guide": {"read_only": True},
        }.items():
            BUILTIN_TOOL_META[name] = define(name, always_load=True, **properties)
        self.worker = worker
        self.project = project
        self.options = options
        self.path = runtime / "owned-mcp.json"
        self.owned = {}
        self.servers = configured_servers(engine, options.get("mcp_overrides", {}))
        self.notebook = Notebook(runtime.parent.parent)
        self.last_catalog = None
        self.rules = list(options.get("mcp_approvals", []))
        self.pausing = False
        self.pause_stop = False
        self.pause_used = 0
        self.notebook_ready = False
        self.notifications_ready = False
        self.has_tools = False
        if self.path.exists():
            for name, entry in json.loads(self.path.read_text(encoding="utf-8")).items():
                if NAME.fullmatch(name) and name.startswith("session-") and name not in self.servers:
                    self.owned[name] = entry

    def owned_config(self, entry):
        if entry.get("url"):
            import httpx

            async def check(request):
                local_url(str(request.url))

            def client_factory(headers=None, timeout=None, auth=None):
                return httpx.AsyncClient(headers=headers, timeout=timeout, auth=auth, trust_env=False,
                                         follow_redirects=False, event_hooks={"request": [check]})

            return {"transport": "streamable_http", "url": local_url(entry["url"]),
                    "httpx_client_factory": client_factory}
        path = (self.project / entry["script"]).resolve(strict=True)
        roots = [self.project, *(Path(folder).resolve() for folder in self.options.get("workspace_folders", []))]
        if not any(path.is_relative_to(root) for root in roots) or not path.is_file() or path.suffix.lower() != ".py":
            raise ValueError("Use an existing Python script within the current project")
        return {"transport": "stdio", "command": sys.executable, "args": [str(path)]}

    async def connect(self, engine, runtime):
        from agent_sim.mcp_client import client
        from agent_sim.mcp_client.manager import MCPManager
        from sim_gui.services.browser import instrument_mcp

        instrument_mcp(engine, runtime, self.options)
        client.wrap_mcp_tool = self.mcp_wrapper(client.wrap_mcp_tool)
        configs = dict(self.servers)
        for name, entry in self.owned.items():
            if not entry.get("enabled", True):
                continue
            try:
                configs[name] = self.owned_config(entry)
            except (ValueError, OSError) as exc:
                self.worker.event("notice", f"{name}: {exc}")
        client.load_mcp_servers_config = lambda: {"mcpServers": configs}
        selected = list(self.options.get("mcp_enabled", []))
        enabled = [*selected, *(name for name in self.owned if name in configs)]
        tools = await client.get_mcp_tools(require_confirmation=True, enabled=enabled) if enabled else []
        self.manager = client.get_mcp_manager()
        if self.manager is None:
            self.manager = MCPManager({}, True)
            client._global_mcp_client = self.manager
            tools = self.manager.control_tools()
        return tools

    def mcp_wrapper(self, original_wrap):
        """The engine's MCP wrapper with the app's approval rules and, when switched on
        (Settings -> MCP servers), the choice to run any call in the background."""
        from sim_gui.engine import mcp_background
        rules = self.rules
        background = bool(self.options.get("mcp_background"))

        def wrap(tool, require_confirmation=True, server_name="", exposed_name=""):
            from agent_sim.core.permissions import check_tool_permission, permission_granted, get_permission_context
            from agent_sim.mcp_client.allow_list import is_session_denied
            # ask_user waits for the user's answer: there is nothing to leave running.
            offered = background and tool.name != "ask_user" and mcp_background.offers(tool.args_schema)
            wrapped = original_wrap(mcp_background.launcher(tool) if offered else tool,
                                    require_confirmation, server_name, exposed_name)
            where = f"{server_name or '?'}/{tool.name}"

            def approved(arguments):
                decision = check_tool_permission(wrapped.name, arguments)
                return (decision.behavior != "deny" and not (decision.behavior == "ask" and decision.explicit)
                        and not get_permission_context().avoid_permission_prompts
                        and not is_session_denied(tool.name, server_name)
                        and matches(rules, server_name, tool.name, arguments))

            def described(arguments):
                return {"server": server_name, "tool": tool.name, "args": arguments}

            def launch(arguments):
                """The argument is the app's, not the server's: rules, approvals and the call see
                the arguments without it. Set, the approved call starts in the background."""
                if offered and arguments.pop(mcp_background.PARAMETER, False) is True:
                    return mcp_background.LAUNCH.set(where)
                return None

            def invoke(**arguments):
                launched = launch(arguments)
                try:
                    if approved(arguments):
                        with permission_granted(wrapped.name, arguments):
                            return wrapped.func(**arguments)
                    token = CURRENT_MCP_CALL.set(described(arguments))
                    try:
                        return wrapped.func(**arguments)
                    finally:
                        CURRENT_MCP_CALL.reset(token)
                finally:
                    if launched is not None:
                        mcp_background.LAUNCH.reset(launched)

            async def ainvoke(**arguments):
                launched = launch(arguments)
                try:
                    if approved(arguments):
                        with permission_granted(wrapped.name, arguments):
                            return await wrapped.coroutine(**arguments)
                    token = CURRENT_MCP_CALL.set(described(arguments))
                    try:
                        return await wrapped.coroutine(**arguments)
                    finally:
                        CURRENT_MCP_CALL.reset(token)
                finally:
                    if launched is not None:
                        mcp_background.LAUNCH.reset(launched)

            update = {"func": invoke, "coroutine": ainvoke}
            if offered:
                update["args_schema"] = mcp_background.with_parameter(wrapped.args_schema)
            return wrapped.model_copy(update=update)

        return wrap

    async def change_owned(self, action: str, name: str, script: str = "", url: str = "") -> str:
        """Add/update, restart or remove only servers created by this conversation."""
        from agent_sim.core.permissions import get_permission_context
        from agent_sim import embed
        if embed.running_subagent() is not None or get_permission_context().mode == "plan":
            return "Error: only the primary agent in execution mode can manage session MCP."
        if not NAME.fullmatch(name) or len(name) > 80:
            return "Error: use a short alphanumeric server name."
        name = "session-" + name.removeprefix("session-")
        if any(key.casefold() == name.casefold() for key in self.servers) or any(
                key.casefold() == name.casefold() and key != name for key in self.manager.servers):
            return "Error: that name is reserved by another server."
        if action not in {"add", "restart", "disable", "remove"} or (action != "add" and name not in self.owned):
            return "Error: choose add, restart, disable or remove on a session-owned server."
        if action == "add":
            if len(self.owned) >= 8 and name not in self.owned:
                return "Error: at most 8 session servers are allowed."
            if bool(script) == bool(url):
                return "Error: specify either a local Python script or a local HTTP URL."
            entry = {"script": script, "url": url, "enabled": True}
            config = self.owned_config(entry)
        else:
            entry = {**self.owned[name], "enabled": action == "restart"}
            config = self.owned_config(entry) if action == "restart" else None

        async def mutate():
            manager = self.manager
            if action in {"remove", "disable"}:
                async with manager._locks.setdefault(name, asyncio.Lock()):
                    await manager._stop(name)
                    with manager._snapshot_lock:
                        manager.servers.pop(name, None)
                        manager._states.pop(name, None)
                        for key in [key for key in manager._names if key[0] == name]:
                            manager._wrapped.pop(manager._names.pop(key), None)
                return f"{name}: {'disabled' if action == 'disable' else 'removed'}"
            with manager._snapshot_lock:
                manager.servers[name] = config
                manager._states.setdefault(name, {"status": "stopped", "error": "", "tools": {}})
            return await manager._restart(name)

        updated = dict(self.owned)
        if action == "remove":
            updated.pop(name)
        else:
            updated[name] = entry
        atomic_json(self.path, updated)
        try:
            result = await asyncio.wrap_future(self.manager.submit(mutate()))
        except Exception:
            atomic_json(self.path, self.owned)
            raise
        self.owned = updated
        self.publish()
        return result

    def install(self, model):
        from langchain_core.tools import StructuredTool

        async def pause(seconds: int, reason: str = "") -> str:
            """Wait for something that needs time, such as a build, a download or a slow server.
            Use it instead of polling in a loop. seconds is 1-300; the user can end the wait early."""
            if not 1 <= seconds <= MAX_PAUSE:
                return f"Error: choose a delay from 1 to {MAX_PAUSE} seconds."
            if self.pausing:
                return "A pause is already in progress."
            if self.pause_used + seconds > PAUSE_BUDGET:
                return f"Error: this turn already waited {self.pause_used} seconds. Continue or report to the user instead of waiting."
            self.pausing, self.pause_stop = True, False
            started = time.monotonic()
            self.worker.event("pause", {"until": time.time() + seconds, "seconds": seconds, "reason": reason[:180]})
            try:
                # Plain polling works from any event loop, including a subagent's.
                while time.monotonic() - started < seconds:
                    control = self.worker.control
                    if control is not None and control.cancel.is_set():
                        return "The run was cancelled during the wait."
                    if self.pause_stop:
                        return f"The user ended the wait after {round(time.monotonic() - started)} seconds."
                    await asyncio.sleep(.15)
                return f"Waited {seconds} seconds."
            finally:
                self.pause_used += round(time.monotonic() - started)
                self.pausing = False
                self.worker.event("pause", None)

        def remember(title: str, text: str) -> str:
            """Create a note in your notebook, or replace a whole note that has this title.
            To change part of an existing note use notebook_edit instead, so nothing else is lost.
            Never store passwords, tokens or other credentials."""
            existed = self.notebook.get(title) is not None
            self.notebook.save(title, text)
            return f"{'Replaced' if existed else 'Created'} note {title.strip()!r} ({len(text.strip())} characters)."

        def recall(query: str = "") -> str:
            """Find notes by keywords; an empty query lists the newest notes.
            Returns a preview of each note; call notebook_read for the full text before editing it."""
            results = []
            for note in self.notebook.search(query)[:15]:
                body = note["body"]
                results.append({"title": note["title"], "updated": note["updated"], "chars": len(body),
                                "preview": body[:PREVIEW] + ("…" if len(body) > PREVIEW else ""),
                                "complete": len(body) <= PREVIEW})
            return json.dumps(results, ensure_ascii=False) if results else "No notes match."

        def read(title: str, offset: int = 0) -> str:
            """Read a note in full. Long notes come in pages: pass next_offset to continue."""
            note = self.notebook.get(title)
            if note is None:
                return f"No note is titled {title!r}. Use notebook_search to find the exact title."
            body = note["body"]
            start = max(0, min(int(offset or 0), len(body)))
            end = min(len(body), start + PAGE)
            return json.dumps({"title": note["title"], "updated": note["updated"], "chars": len(body), "offset": start,
                               "text": body[start:end], "next_offset": end if end < len(body) else None}, ensure_ascii=False)

        def edit(title: str, old_text: str = "", new_text: str = "", new_title: str = "") -> str:
            """Change part of a note and keep the rest as it is.
            Replace: old_text is an exact, unique fragment of the note, new_text replaces it.
            Delete a fragment: old_text with an empty new_text. Append: empty old_text, new_text goes at the end.
            Rename: new_title, alone or together with an edit."""
            try:
                note = self.notebook.edit(title, old_text, new_text, new_title)
            except ValueError as exc:
                return "Error: " + str(exc)
            return f"Updated note {note['title']!r}; it now has {len(note['body'])} characters."

        def forget(title: str) -> str:
            """Delete a whole note that is wrong or no longer useful, by its exact title."""
            note = self.notebook.get(title)
            return "Deleted." if note and self.notebook.delete(note["title"]) else "No note has that title."

        self.model = model
        from agent_sim import embed
        pools = embed.tool_pools(model)
        self.builtins = list({tool.name: tool for pool in pools for tool in pool
                              if not (tool.metadata or {}).get("is_mcp")}.values())
        # Modes without tools (chat) cannot read files or keep notes.
        self.has_tools = bool(pools)
        if not pools:
            self.publish()
            return
        additions = [StructuredTool.from_function(coroutine=pause, name="agent_pause")]
        if self.options.get("global_notebook", True):
            self.notebook_ready = True
            additions.extend([StructuredTool.from_function(recall, name="notebook_search"),
                              StructuredTool.from_function(read, name="notebook_read"),
                              StructuredTool.from_function(remember, name="notebook_save"),
                              StructuredTool.from_function(edit, name="notebook_edit"),
                              StructuredTool.from_function(forget, name="notebook_delete")])
        def start_session(task: str, title: str = "", folder: str = "") -> str:
            """Start a separate chat session that works on its own task, like handing work to a colleague.
            Use it when the user asks for work in a new or separate session, or to split off a
            self-contained task. The new session starts from zero and never sees this chat, so task
            must be a complete brief: the goal, everything you already know that it needs (files,
            findings, decisions, constraints), and what done looks like. title: a few words.
            folder: the project folder; by default this chat's folder (it may be one of the
            workspace folders or a folder inside them). Returns the new session's id."""
            from agent_sim.core.permissions import get_permission_context
            from agent_sim import embed
            if embed.running_subagent() is not None:
                return "Error: only the main agent can start sessions."
            if get_permission_context().mode == "plan":
                return "Error: sessions cannot be started in plan mode."
            if len(task.strip()) < 40:
                return ("Error: task is too short. The session sees nothing of this chat: write the goal, "
                        "the context it needs and what done looks like.")
            reply = self.worker.request("spawn_session", {"task": task.strip()[:60000], "title": title.strip()[:75],
                                                          "folder": folder.strip()})
            if not isinstance(reply, dict) or reply.get("error"):
                return "Error: " + str((reply or {}).get("error") or "the desktop app did not answer")
            return (f'Started session "{reply["title"]}" (id: {reply["session_id"]}) in {reply["folder"]}. '
                    "It works on its own and does not see this chat; use session_status to check on it.")

        def session_status(session_id: str) -> str:
            """Status and latest answer of a session you started with start_session."""
            reply = self.worker.request("session_status", {"session_id": session_id.strip()})
            if not isinstance(reply, dict) or reply.get("error"):
                return "Error: " + str((reply or {}).get("error") or "the desktop app did not answer")
            return json.dumps(reply, ensure_ascii=False)

        additions.extend([StructuredTool.from_function(start_session, name="start_session"),
                          StructuredTool.from_function(session_status, name="session_status")])

        def ask_previous_block(question: str) -> str:
            """Ask the block of this scheme that handed you your work, when something in its handoff is
            unclear or missing. It answers from its own conversation; what it cannot say, or a question
            of a block whose questions go to the user, is put to the user. It sees only what you write
            here: ask the whole question."""
            text = str(question or "").strip()[:8000]
            if len(text) < 10:
                return "Error: write the whole question; the block sees nothing else of your work."
            reply = self.worker.ask_app("scheme_ask", {"question": text}, timeout=1800)
            if isinstance(reply, dict) and reply.get("answer"):
                return f"The block before you answered: {reply['answer']}"
            # No block before this one, it did not know, or this block's questions go to the user.
            answer = self.worker.question("text", text)
            return f"The user answered: {answer}" if answer else "No answer came; go on with what you know, and say what was missing."

        if self.options.get("scheme_block"):
            additions.append(StructuredTool.from_function(ask_previous_block, name="ask_previous_block"))

        def send_notification(text: str, format: str = "text", silent: bool = False) -> str:
            reply = self.worker.request("notify_send", {"text": str(text)[:4096], "format": str(format or "text"),
                                                        "silent": bool(silent)}, timeout=45)
            if not isinstance(reply, dict):
                return "Error: the desktop app did not answer; the notification was not sent."
            if reply.get("ok"):
                if reply.get("plain"):
                    return "Sent as plain text: Telegram could not parse the formatting (" + str(reply.get("error") or "") + ")."
                return "Sent."
            return "Error: " + str(reply.get("error") or "the notification was not sent")

        if self.options.get("terminal_enabled", True) and self.options.get("terminal_agent", True):
            additions.extend(self.terminal_tools(StructuredTool))
        if self.options.get("notifications_ready"):
            self.notifications_ready = True
            additions.append(StructuredTool.from_function(send_notification, name="send_notification",
                                                          description=send_notification_doc()))
        # Visuals in the answer (Settings -> Agent): a short description in every request, the rules
        # only when the agent is about to draw.
        if self.options.get("visuals", True):
            from sim_gui.engine.visual_guide import VISUAL_TOOL_DOC, visual_guide
            additions.append(StructuredTool.from_function(visual_guide, name="visual_guide", description=VISUAL_TOOL_DOC))
        if self.options.get("use_mcp"):
            additions.append(StructuredTool.from_function(coroutine=self.change_owned, name="session_mcp",
                             description="Add or update a session MCP using a local Python script or private-IP HTTP endpoint. Actions: add, restart, disable, remove. Only session-owned servers can be changed."))
        self.builtins.extend(additions)
        disabled = set(self.options.get("disabled_tools", []))
        for pool in pools:
            pool[:] = [tool for tool in [*pool, *additions] if tool.name not in disabled or tool.name == "mcp_restart"]
        self.publish()

    def publish(self):
        manager = getattr(self, "manager", None)
        mcp = []
        if manager is not None:
            with manager._snapshot_lock:
                for name, state in manager._states.items():
                    tools = [{"name": key, "description": str(getattr(tool, "description", "") or "")[:240]}
                             for key, tool in sorted(state["tools"].items())]
                    mcp.append({"name": name, "status": state["status"], "error": state["error"],
                                "tools": tools, "owned": name in self.owned})
            for name, entry in self.owned.items():
                if not entry.get("enabled", True):
                    mcp.append({"name": name, "status": "disabled", "error": "", "tools": [], "owned": True})
        from agent_sim.core.tool_meta import get_tool_meta
        builtins = []
        for tool in getattr(self, "builtins", []):
            if not (tool.metadata or {}).get("mcp_manager"):
                meta = get_tool_meta(tool.name)
                builtins.append({"name": tool.name, "description": tool.description[:300],
                                 "read_only": bool(meta.read_only), "destructive": bool(meta.destructive)})
        catalog = {"mcp": mcp, "builtins": builtins}
        if catalog != self.last_catalog:
            self.last_catalog = catalog
            self.worker.event("tool_catalog", catalog)

    async def restart(self, name):
        manager = getattr(self, "manager", None)
        if not manager:
            return "MCP is disabled"
        if name in self.owned and not self.owned[name].get("enabled", True):
            return await self.change_owned("restart", name)
        return await manager.arestart(name)

    def terminal_tools(self, StructuredTool):
        """The chat's console (Settings -> Console), which the user sees and types into too."""
        worker = self.worker

        def terminal_run(command: str, timeout_seconds: int = 0) -> str:
            """Run a command in the chat's console: the one the user sees in the app's Console tab
            and types into too (PowerShell on Windows, bash elsewhere). The shell keeps its state
            between commands: the current folder, variables, an environment you activated. Use it
            when the user asks you to work in their console, to go on from what they ran there, or
            for a command they should watch; run_command is fine for the rest. It waits until the
            command ends (timeout_seconds: 0 is the app's limit) and returns what the command
            printed and its exit code. A command that waits for input waits for the user to type it."""
            limit = int(self.options.get("terminal_timeout", 600) or 600)
            seconds = max(1, min(limit, int(timeout_seconds or limit)))
            reply = worker.ask_app("terminal_run", {"command": str(command)[:100000], "timeout": seconds}, seconds + 30,
                                   on_cancel="terminal_stop")
            if not isinstance(reply, dict):
                return "Error: the app did not answer; the command may still run in the console (see terminal_read)."
            if reply.get("error"):
                return "Error: " + str(reply["error"])
            tail = (f"\n(Stopped after {seconds} s.)" if reply.get("timed_out") else "")
            return str(reply.get("text") or "") + tail + f"\nCurrent folder: {reply.get('cwd')}"

        def terminal_read(lines: int = 80) -> str:
            """Read the chat's console as it is now: the user's commands and yours with what they
            printed, newest last (lines: at most this many lines). What the user runs there also
            comes with their next message."""
            reply = worker.ask_app("terminal_read", {"lines": max(5, min(2000, int(lines or 80)))}, 30)
            if not isinstance(reply, dict):
                return "Error: the app did not answer."
            if reply.get("error"):
                return "Error: " + str(reply["error"])
            state = " A command is running now." if reply.get("running") else ""
            return f"Current folder: {reply.get('cwd')}.{state}\n\n" + str(reply.get("text") or "")

        return [StructuredTool.from_function(terminal_run, name="terminal_run"),
                StructuredTool.from_function(terminal_read, name="terminal_read")]

    def end_pause(self):
        self.pause_stop = True

    def begin_turn(self):
        self.pause_used = 0

    def notebook_hint(self):
        if not self.notebook_ready:
            return ""
        attached = ("Notes that look related to a user message are attached to that message automatically; "
                    "search for anything else you need.\n" if self.options.get("notebook_auto") else "")
        if self.options.get("notebook_titles_in_prompt"):
            # The way before: the titles in the system prompt, at the very start of every request. A
            # new note changes it, and a server with the conversation in its cache reads it all again.
            titles = self.notebook.titles()
            return NOTEBOOK_PROMPT + attached + ("Your notes: " + "; ".join(titles) + "." if titles else "The notebook is empty so far.")
        return NOTEBOOK_PROMPT + attached + "The titles of your notes come with the user's messages whenever they change."

    def notebook_index(self, told):
        """The note titles, for the end of the conversation (with the user's message) when they changed
        since the agent was last told: the system prompt, and the cache behind it, stay as they are."""
        if not self.notebook_ready or self.options.get("notebook_titles_in_prompt"):
            return None, told
        titles = tuple(self.notebook.titles())
        if titles == told:
            return None, told
        if not titles:
            return "<notebook_index>\nYour notebook is empty so far.\n</notebook_index>", titles
        return "<notebook_index>\nYour notes now: " + "; ".join(titles) + ".\n</notebook_index>", titles

    def notification_hint(self, live=True):
        """Which tools ask for approval right now, so the agent knows when to notify first. Not
        live: the list comes with the user's messages when it changes (approval_state), and the
        system prompt stays the same across permission modes."""
        if not self.notifications_ready:
            return ""
        if not live:
            return NOTIFICATION_PROMPT.format(asking="Which tools ask for approval right now comes with the "
                                                    "user's messages whenever that changes.")
        return NOTIFICATION_PROMPT.format(asking=self.asking_text())

    def approval_state(self):
        """The tools that ask right now, for the user's message; "" without notifications."""
        return self.asking_text() if self.notifications_ready else ""

    def asking_text(self):
        asking = []
        try:
            from agent_sim.core.permissions import check_tool_permission
            for tool in getattr(self, "builtins", []):
                if tool.name != "send_notification" and check_tool_permission(tool.name, {}).behavior == "ask":
                    asking.append(tool.name)
        except Exception:
            asking = None
        if asking is None:
            text = "Tools that change files, run commands or act outside the project usually ask."
        elif asking:
            text = ("Right now these tools ask for approval: " + ", ".join(sorted(asking))
                    + ". MCP tools and actions outside the project folder may ask too.")
        else:
            text = ("Right now no built-in tool asks for approval (full access); MCP tools and explicit "
                    "rules may still ask.")
        return text

    def related_notes(self, text, shown):
        """Notes worth attaching to a user message. Each version of a note is attached once per chat."""
        blocks, budget = [], ATTACH_BUDGET
        for note in self.notebook.related(text):
            key = (note["title"], note["updated"])
            if key in shown:
                continue
            body = note["body"]
            if len(body) > ATTACH_NOTE:
                body = body[:ATTACH_NOTE] + f"\n… ({len(note['body']) - ATTACH_NOTE} more characters: notebook_read)"
            block = f"### {note['title']} (updated {note['updated'][:10]})\n{body}"
            if len(block) > budget:
                continue
            shown.add(key)
            blocks.append(block)
            budget -= len(block)
            if len(blocks) >= 5:
                break
        return "\n\n".join(blocks)
