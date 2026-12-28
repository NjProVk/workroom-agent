"""Desktop-only tools layered on the engine's existing MCP and permission runtime."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import json
from pathlib import Path
import sys
import time
from typing import Literal

from sim_gui.engine.memory_use import TEMPORARY, UNTIL_DOC, Memory
from sim_gui.services import chat_titles, machine_pilot
from sim_gui.services.mcp import NAME, configured_servers, local_url, matches, switched_off
from sim_gui.services.mcp_rename import without_permits
from sim_gui.services.notebook import Notebook, project_mark, project_notebook
from sim_gui.services.settings import atomic_json

# What the chats of the versions before 0.10 read of these two (services/store.py, BEGAN).
OWN_MODELS_BEFORE = """Models that would run on this computer itself, chosen for its graphics card and memory, and
the model files and engines that are here already. Call it when the user asks which model
their computer can run, wants a local model, or asks how a download is going."""
OWN_MODEL_DOWNLOAD_BEFORE = """Download a model from own_models and start it on this computer, the engine with it when
there is none. Only when the user asked for it. Pass model, build, size_gb and folder exactly
as own_models gives them: the user sees them on the card and allows the download by them. It
goes on in the background; the app shows it in Settings -> Model servers."""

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
NOTEBOOKS_PROMPT = """## Your notebooks (memory outside this conversation)
You keep two private notebooks. Only you write in them. Both outlive this conversation: what you write there stays when the context is compacted and in every later session, which nothing else you learn here does.
- scope "project": this project's notebook, your working memory here: what you found out about the code and the task, decisions with their reasons, where things are, what is done and what is left. Keep it up while you work, above all in long tasks: after a compaction or in a new session you go on from these notes.
- scope "global": the notebook shared by all projects: the user (name, language, preferences, habits, hardware and software setup, the projects they work on) and know-how that holds beyond one project (how a tool, server or API behaves, which approach works for a kind of problem).
The project's notes file (AGENTS.md) stays the short handbook that everyone reads; the project notebook is for your own notes, which may be longer and more detailed.
What belongs in neither:
- tool output, file contents, logs, versions or any data you can fetch again: it goes stale. Write a lead, not a result: "the build log is in out/build.log", not what the log said today;
- one-off events: an error you got once may not happen next time. Record a cause and its fix only once you understand them;
- passwords, tokens or other secrets.
How to use them:
- When a task may touch something you have met before, check first: notebook_search looks in both, notebook_read gives the full text.
- Write as soon as you learn something that will matter later, not only at the end of a task. One topic per note, a clear title, short factual lines; add dates when time matters.
- Update instead of duplicating: notebook_edit replaces or deletes one exact fragment, appends text, or renames a note. notebook_save replaces a whole note, so read it in full first.
"""
PROJECT_NOTEBOOK_PROMPT = """## Your project notebook (memory outside this conversation)
You keep a private notebook for this project. Only you write in it. It outlives this conversation: what you write there stays when the context is compacted and in every later session here.
It is your working memory for this project: what you found out about the code and the task, decisions with their reasons, where things are, what is done and what is left. Keep it up while you work, above all in long tasks. The project's notes file (AGENTS.md) stays the short handbook that everyone reads.
What does not belong there: tool output, file contents, logs or any data you can fetch again (write a lead, not a result: where the build log is, not what it said today); one-off events (an error you got once may not happen next time); passwords, tokens or other secrets.
How to use it: check it when a task may touch something you have met before (notebook_search, then notebook_read); write as soon as you learn something that will matter later, one topic per note; update instead of duplicating (notebook_edit).
"""
DOC_SAVE = ("Create a note in your notebook, or replace a whole note that has this title. To change part of an "
            "existing note use notebook_edit instead, so nothing else is lost. Never store passwords, tokens or "
            "other credentials.")
DOC_SEARCH = ("Find notes by keywords; an empty query lists the newest notes. Returns a preview of each note; "
              "call notebook_read for the full text before editing it.")
DOC_READ = "Read a note in full. Long notes come in pages: pass next_offset to continue."
DOC_EDIT = ("Change part of a note and keep the rest as it is. Replace: old_text is an exact, unique fragment of "
            "the note, new_text replaces it. Delete a fragment: old_text with an empty new_text. Append: empty "
            "old_text, new_text goes at the end. Rename: new_title, alone or together with an edit.")
DOC_DELETE = "Delete a whole note that is wrong or no longer useful, by its exact title."
DOC_SCOPE_SAVE = ' scope: "project" for this project\'s notebook (what you learn about this project and task), "global" for the one shared by all projects (the user, know-how for any project).'
DOC_SCOPE_SEARCH = ' Looks in both notebooks; scope "project" or "global" narrows it.'
DOC_SCOPE_TITLE = " scope is needed only when both notebooks have a note with this title."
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
        from agent_sim.core import tool_search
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
            "ask_stronger_model": {"read_only": True},
            # The user's proxies: names and addresses on this computer, never a login.
            "proxy_list": {"read_only": True},
            "closed_files": {"read_only": True},
            # The security program over this chat (Settings -> Bug bounty), as the app holds it.
            "program_rules": {"read_only": True, "concurrency_safe": True},
            # Its findings: kept by the app, beside its journal; nothing of the user's is touched.
            "finding_save": {"read_only": True},
            "finding_list": {"read_only": True, "concurrency_safe": True},
            # Goes to the user's own bot, before approvals: asking for approval to send it would defeat it.
            "send_notification": {"read_only": True},
            # The chat's console: running a command there asks like run_command; reading it does not.
            "terminal_run": {},
            "terminal_read": {"read_only": True},
            # A scheme block asking the block before it: a question, like ask_parent_agent; no approval.
            "ask_previous_block": {"read_only": True},
            # A team block's messages, finish and helpers (team_tools.py): the run itself is the user's
            # choice; what the other chats do is approved in those chats.
            "ask_block": {"read_only": True, "concurrency_safe": True},  # several blocks asked in one step work at once
            "finish_scheme": {"read_only": True},
            "run_helper": {"read_only": True, "concurrency_safe": True},
            "helper_result": {"read_only": True, "concurrency_safe": True},
            "stop_helper": {"read_only": True},
            # Only returns the rules for drawing a visual in the answer.
            "visual_guide": {"read_only": True},
            # Deep research: reading the web and the chat's own research notes.
            "web_search": {"read_only": True},
            "read_pages": {"read_only": True},
            "research_note": {"read_only": True},
            "research_notes": {"read_only": True},
            "research_brief": {"read_only": True},
            # The project's library: reading the documents the user added to it.
            "library_search": {"read_only": True},
            "library_read": {"read_only": True},
            "library_list": {"read_only": True},
            # The user's own model: what suits this computer; a download asks on a card, with its size and folder.
            "own_models": {"read_only": True},
            "own_model_download": {"destructive": True},
            # Watchers: the tool itself asks before it sets one up or changes one (watch_tools.py).
            "watch": {"read_only": True},
            # Other chats of the app: the tool itself asks before the first message (talk_tool.py).
            "message_chat": {"read_only": True},
            # What the user showed once in the browser: the tool itself asks before it starts one (shown_tool.py).
            "recorded_actions": {"read_only": True},
        }.items():
            BUILTIN_TOOL_META[name] = define(name, always_load=True, **properties)
        BUILTIN_TOOL_META["rename_chat"] = define("rename_chat", read_only=True)  # asked for once in a while: found by a search
        self.worker = worker
        self.project = project
        self.options = options
        self.path = runtime / "owned-mcp.json"
        self.owned = {}
        self.servers = configured_servers(engine, options.get("mcp_overrides", {}))
        tool_search.SWITCHED_OFF[:] = switched_off(self.servers, options)
        # Settings -> Devices: the user's other machines, through the app's own copy of machine-pilot; the same tools
        # whatever machines there are. device_tools.py asks before each call.
        self.pilot = "machine-pilot" if options.get("devices_enabled") and machine_pilot.available() else ""
        if self.pilot:
            self.servers[self.pilot] = machine_pilot.server(project)
        self.runtime = runtime
        home = getattr(worker, "home_project", None) or project
        self.notebook = Notebook(runtime.parent.parent, runtime.name, project_mark(home))
        # The notebooks the agent has: the one shared by all projects, and this project's own.
        self.books = {}
        if options.get("project_notebook", True):
            self.books["project"] = project_notebook(runtime.parent.parent, home, runtime.name)
        if options.get("global_notebook", True):
            self.books["global"] = self.notebook
        self.memory = Memory(self.books, runtime.name, TEMPORARY if options.get("temporary_project") else Path(home).name)
        self.research = None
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
        from sim_gui.services.mcp import instrument_network, is_network

        instrument_mcp(engine, runtime, self.options)
        instrument_network(self.options, getattr(self.worker, "render_key", ""), program=getattr(self.worker, "program", None))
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
        # The app's own servers change with the app: a changed tool of theirs is not held back.
        from agent_sim.mcp_client import tool_prints
        from sim_gui.services.mcp import bundled_names
        tool_prints.trust(bundled_names(configs))
        tool_prints.enable(self.options.get("mcp_tool_changes", True))
        enabled = [*self.options.get("mcp_enabled", []), *(name for name in self.owned if name in configs)] if self.options.get("use_mcp") else []
        if self.pilot:
            from mcp.types import Implementation
            from agent_sim.core.permissions import ELSEWHERE
            from agent_sim.mcp_client import manager
            from sim_gui.version import VERSION
            manager.TELLS_STOP.add(self.pilot)  # the user's Stop reaches the command on the machine
            ELSEWHERE.add(self.pilot)
            configs[self.pilot] = {**configs[self.pilot], "session_kwargs": {"client_info": Implementation(name="Workroom Agent", version=VERSION)}}  # for the journal
            enabled = [*(name for name in enabled if name != self.pilot), self.pilot]
        from agent_sim.mcp_client import known_tools, manager as starting
        for name, config in configs.items():
            if isinstance(config, dict) and is_network(config):  # what it offers depends on these
                known_tools.DEPENDS[name] = [bool(self.options.get("web_render")), bool(self.options.get("web_render_url")),
                                             getattr(self.worker, "program", None) is not None]
        starting.WAITING = self.waiting_for
        tools = await client.get_mcp_tools(require_confirmation=True, enabled=enabled,
                                           known=not self.options.get("mcp_ask_all")) if enabled else []
        if not self.options.get("use_mcp"):  # the user has no servers here, so there are none to restart
            tools = [tool for tool in tools if (tool.metadata or {}).get("is_mcp")]
        self.manager = client.get_mcp_manager()
        if self.manager is None:
            self.manager = MCPManager({}, True)
            client._global_mcp_client = self.manager
            tools = self.manager.control_tools()
        return tools

    def waiting_for(self, names, seconds):
        """The page says what holds the message: these servers, for so many seconds at most."""
        self.worker.event("telemetry", {"mcp_wait": {"names": names, "until": round(time.time() + seconds, 1)} if names else None})

    def own_servers(self) -> tuple:
        """(the browser's MCP servers, the app's own network server), by name: each goes out by a port of
        its own in a chat under a security program (program_gate.py)."""
        from agent_sim.mcp_client import manager
        from sim_gui.services.mcp import is_network
        return manager.CALL_META, {name for name, config in self.servers.items() if isinstance(config, dict) and is_network(config)}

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
            offered = background and tool.name != "ask_user" and server_name != self.pilot and mcp_background.offers(tool.args_schema)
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
            if server_name == self.pilot and (whole := {"machine_run": "command", "machine_control": "call"}.get(tool.name)):
                update["description"] = f"{wrapped.description} The user is asked about each call, so put into one {whole} what belongs together."
            if offered:
                update["args_schema"] = mcp_background.with_parameter(wrapped.args_schema)
            return wrapped.model_copy(update=update)

        return wrap

    async def change_owned(self, action: str, name: str, script: str = "", url: str = "") -> str:
        """Add/update, restart or remove only servers created by this conversation."""
        from agent_sim.core.permissions import get_permission_context
        from agent_sim.mcp_client import known_tools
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
            # What the user allowed a server of this name before was allowed to another program.
            self.rules[:] = without_permits({"mcp_approvals": self.rules}, name)["mcp_approvals"]
            context = get_permission_context()
            context.allow_rules[:] = without_permits({"permission_allow": context.allow_rules}, name)["permission_allow"]
            self.worker.event("mcp_forget", {"server": name})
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
                manager.marks[name] = known_tools.mark(name, config, self.project)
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
        from agent_sim.core.run_control import get_active_control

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
                    if getattr(get_active_control(), "message_waiting", False):  # a subagent's is its own
                        return f"The wait was cut short after {round(time.monotonic() - started)} seconds: a message has come for you, read it first."
                    await asyncio.sleep(.15)
                return f"Waited {seconds} seconds."
            finally:
                self.pause_used += round(time.monotonic() - started)
                self.pausing = False
                self.worker.event("pause", None)

        memory = self.memory

        def remember(title, text, scope, until=""):
            book = books[scope]
            existed = book.get(title) is not None
            try:
                book.save(title, text, **memory.extras(until))
            except ValueError as exc:
                return "Error: " + str(exc)
            where = f" in the {scope} notebook" if both else ""
            memory.changed.add((scope, title.strip()))
            return (f"{'Replaced' if existed else 'Created'} note {title.strip()!r}{where} ({len(text.strip())} characters)."
                    + ("" if existed else memory.saved(scope, title, text)))

        def recall(query, scope):
            results = []
            for name, book in books.items():
                if scope and scope != name:
                    continue
                for note in book.search(query)[:15]:
                    body = note["body"]
                    row = {"title": note["title"], "updated": note["updated"], **memory.about(note), "chars": len(body),
                           "preview": body[:PREVIEW] + ("…" if len(body) > PREVIEW else ""),
                           "complete": len(body) <= PREVIEW}
                    results.append({"scope": name, **row} if both else row)
            return json.dumps(results[:20], ensure_ascii=False) if results else "No notes match."

        def find(title, scope):
            """The notebook that has this note: (name, note), or an error to return."""
            held = [(name, book.get(title)) for name, book in books.items() if not scope or scope == name]
            held = [(name, note) for name, note in held if note is not None]
            if not held:
                return None, f"No note is titled {title!r}. Use notebook_search to find the exact title."
            if len(held) > 1:
                return None, f"Error: both notebooks have a note titled {title!r}: pass scope."
            return held[0], ""

        def read(title, offset, scope):
            found, error = find(title, scope)
            if found is None:
                return error
            name, note = found
            body = note["body"]
            start = max(0, min(int(offset or 0), len(body)))
            end = min(len(body), start + PAGE)
            memory.was_read(name, note, start, end)
            row = {"title": note["title"], "updated": note["updated"], **memory.about(note), "chars": len(body), "offset": start,
                   "text": body[start:end], "next_offset": end if end < len(body) else None}
            return json.dumps({"scope": name, **row} if both else row, ensure_ascii=False)

        def edit(title, old_text, new_text, new_title, scope):
            found, error = find(title, scope)
            if found is None:
                return error
            try:
                note = books[found[0]].edit(title, old_text, new_text, new_title)
            except ValueError as exc:
                return "Error: " + str(exc)
            memory.changed |= {(found[0], found[1]["title"]), (found[0], note["title"])}
            return f"Updated note {note['title']!r}; it now has {len(note['body'])} characters."

        def forget(title, scope):
            found, error = find(title, scope)
            if found is None:
                return "No note has that title." if not error.startswith("Error") else error
            return "Deleted." if books[found[0]].retire(found[1]["title"], "agent") else "No note has that title."

        books = self.books
        both = len(books) == 2
        # A chat keeps the tools it began with: another description in it would cost the server its cache.
        terms = bool(self.options.get("memory_terms"))

        def notebook_tools():
            """One notebook: the tools as they always were. Two: each call says which one it means."""
            def make(function, name, doc):
                return StructuredTool.from_function(function, name=name, description=doc)
            if both:
                def save(title: str, text: str, scope: Literal["project", "global"]) -> str:
                    return remember(title, text, scope)
                def save_for(title: str, text: str, scope: Literal["project", "global"], until: str = "") -> str:
                    return remember(title, text, scope, until)
                def search(query: str = "", scope: Literal["", "project", "global"] = "") -> str:
                    return recall(query, scope)
                def read_note(title: str, offset: int = 0, scope: Literal["", "project", "global"] = "") -> str:
                    return read(title, offset, scope)
                def edit_note(title: str, old_text: str = "", new_text: str = "", new_title: str = "",
                              scope: Literal["", "project", "global"] = "") -> str:
                    return edit(title, old_text, new_text, new_title, scope)
                def delete(title: str, scope: Literal["", "project", "global"] = "") -> str:
                    return forget(title, scope)
                return [make(search, "notebook_search", DOC_SEARCH + DOC_SCOPE_SEARCH), make(read_note, "notebook_read", DOC_READ + DOC_SCOPE_TITLE),
                        make(save_for, "notebook_save", DOC_SAVE + DOC_SCOPE_SAVE + UNTIL_DOC) if terms else make(save, "notebook_save", DOC_SAVE + DOC_SCOPE_SAVE),
                        make(edit_note, "notebook_edit", DOC_EDIT + DOC_SCOPE_TITLE),
                        make(delete, "notebook_delete", DOC_DELETE + DOC_SCOPE_TITLE)]
            only = next(iter(books))

            def save(title: str, text: str) -> str:
                return remember(title, text, only)
            def save_for(title: str, text: str, until: str = "") -> str:
                return remember(title, text, only, until)
            def search(query: str = "") -> str:
                return recall(query, only)
            def read_note(title: str, offset: int = 0) -> str:
                return read(title, offset, only)
            def edit_note(title: str, old_text: str = "", new_text: str = "", new_title: str = "") -> str:
                return edit(title, old_text, new_text, new_title, only)
            def delete(title: str) -> str:
                return forget(title, only)
            return [make(search, "notebook_search", DOC_SEARCH), make(read_note, "notebook_read", DOC_READ),
                    make(save_for, "notebook_save", DOC_SAVE + UNTIL_DOC) if terms else make(save, "notebook_save", DOC_SAVE), make(edit_note, "notebook_edit", DOC_EDIT),
                    make(delete, "notebook_delete", DOC_DELETE)]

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
        if books:
            self.notebook_ready = True
            additions.extend(notebook_tools())
        # Deep research (Settings -> Research): search, pages as text and the research notes.
        if self.options.get("deep_research"):
            from sim_gui.engine.research_tools import Research
            self.research = Research(self.worker, self.runtime, self.options, getattr(self.worker, "search_keys", {}))
            additions.extend(self.research.tools(StructuredTool))
        # The project's library (Settings -> Research): documents the user added to answer from. Without any the
        # tools would only take up room; with the first one the prompt that names it is another anyway.
        if (self.options.get("library") or {}).get("docs") or self.options.get("library_tools") and self.options.get("library") is not None:
            additions.extend(self.library_tools(StructuredTool))
        if self.options.get("chat_model_tools"):
            additions.extend(self.model_tools(StructuredTool))
        if self.options.get("chat_watch_tools"):
            from sim_gui.engine.watch_tools import watch_tool
            additions.append(watch_tool(self, StructuredTool))
        if self.options.get("chat_talk_tool"):
            from sim_gui.engine.talk_tool import talk_tool
            additions.append(talk_tool(self, StructuredTool))
        if self.options.get("chat_shown_tool"):
            from sim_gui.engine.shown_tool import shown_tool
            additions.append(shown_tool(self, StructuredTool))

        def rename_chat(title: str) -> str:
            """Rename this chat: the conversation you are in, its title in the app's list of chats, which the user may call
            its tab. Only when the user asks for it. title: two to six words, in the user's language or as they gave it.
            It has nothing to do with the tabs and page titles of a browser."""
            if embed.running_subagent() is not None:
                return "Error: only the main agent of a chat can rename it."
            name = chat_titles.clean(title)
            if not name:
                return "Error: a title needs at least one word."
            self.worker.event("chat_named", name)
            return f"The chat is now called: {name}"

        if self.options.get("chat_began", True):  # one more name in the prompt of an older chat would cost the server its cache
            additions.append(StructuredTool.from_function(rename_chat, name="rename_chat"))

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
            context = get_permission_context()
            reply = self.worker.request("spawn_session", {"task": task.strip()[:60000], "title": title.strip()[:75], "folder": folder.strip(),
                                                          "rules": {"deny": list(context.deny_rules), "ask": list(context.ask_rules)}})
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

        def ask_stronger_model(question: str) -> str:
            """Ask for the advice of a stronger model the user chose, when you are truly stuck: you tried
            different ways and none worked. The app writes it a short summary of the task, of what you
            tried and of the last error; question: what exactly you cannot work out. It costs the user
            money, so not for what you can find out yourself. The advice does not come back here: it
            comes later, as a message in this chat."""
            from agent_sim import embed
            if embed.running_subagent() is not None:
                return "Error: only the main agent can ask."
            text = str(question or "").strip()[:20000]
            if len(text) < 10:
                return "Error: write what exactly you cannot work out."
            reply = self.worker.request("strong_help", {"question": text})
            state = reply.get("state") if isinstance(reply, dict) else "no"
            if state == "asking":
                return "It is being asked. The advice comes as a message in this chat; until then go on with what you can, or end your turn."
            if state == "offered":
                return ("The app asked the user whether to ask it. If they agree, the advice comes as a message in this chat; until then go on "
                        "with what you can, or end your turn and say where you are stuck.")
            return "No advice can be had in this chat now. Go on without it, or say plainly where you are stuck."

        if self.options.get("strong_help") and self.options.get("strong_help_model") and self.options.get("strong_help_mode") != "button":
            additions.append(StructuredTool.from_function(ask_stronger_model, name="ask_stronger_model"))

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

        if self.options.get("scheme_block") and not self.options.get("scheme_team"):
            additions.append(StructuredTool.from_function(ask_previous_block, name="ask_previous_block"))
        # A scheme in the team mode: messages to the other blocks, the leader's finish, the helpers.
        if self.options.get("scheme_team"):
            from sim_gui.engine.team_tools import team_tools
            additions.extend(team_tools(self, StructuredTool))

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
        # The user's proxies (Settings -> Proxies): a tool, not words in the system prompt, so a
        # proxy switched on or off changes nothing the model has read (its cache stays).
        if any(not row.get("program") for row in self.options.get("proxies") or []):
            from sim_gui.services.proxies import TOOL_DOC, listing

            def proxy_list() -> str:
                reply = self.worker.request("proxy_list", {}, timeout=10)
                rows = reply.get("proxies") if isinstance(reply, dict) and "proxies" in reply else self.options.get("proxies")
                return listing(rows or [])
            additions.append(StructuredTool.from_function(proxy_list, name="proxy_list", description=TOOL_DOC))
        # What is closed to the models (Settings -> Locks): a tool for the same reason.
        if self.options.get("locks_enabled"):
            from sim_gui.engine.lock_guard import TOOL_DOC as LOCKS_DOC

            def closed_files(query: str = "") -> str:
                return self.worker.locks.told_list(query) if self.worker.locks is not None else "Nothing is closed in this project."
            additions.append(StructuredTool.from_function(closed_files, name="closed_files", description=LOCKS_DOC))
        # The chat's security program (Settings -> Bug bounty): a tool for the same reason, and one the
        # chat has from its first message or never.
        if self.options.get("program_tools"):
            from sim_gui.engine.program_gate import FINDING_DOC, FINDINGS_DOC, RULES_DOC, ProgramGate

            def told(kind, payload) -> str:
                reply = self.worker.request(kind, payload, timeout=30) or {}
                return str(reply.get("text") or ("Error: " + str(reply["error"]) if reply.get("error") else "Error: the desktop app did not answer"))

            def program_rules(query: str = "") -> str:
                return told("program_rules", {"query": str(query or "")[:300]})

            def finding_save(title: str = "", target: str = "", place: str = "", kind: str = "", steps: str = "", impact: str = "", fix: str = "",
                             cvss: str = "", evidence: str = "", evidence_title: str = "", evidence_file: str = "", finding: str = "", repeated: str = "",
                             note: str = "", machine: str = "") -> str:
                given = {"title": title, "target": target, "place": place, "kind": kind, "steps": steps, "impact": impact, "fix": fix, "cvss": cvss,
                         "evidence": evidence, "evidence_title": evidence_title, "evidence_file": evidence_file, "finding": finding, "repeated": repeated, "note": note, "machine": machine}
                return told("finding_save", {**{key: str(value)[:30_000] for key, value in given.items() if value not in (None, "")}, "agent": ProgramGate.agent()})

            def finding_list(query: str = "", which: str = "") -> str:
                return told("finding_list", {"query": str(query or "")[:300], "which": str(which or "")[:20]})
            for work, words in ((program_rules, RULES_DOC), (finding_save, FINDING_DOC), (finding_list, FINDINGS_DOC)):
                additions.append(StructuredTool.from_function(work, name=work.__name__, description=words))
        if self.options.get("use_mcp"):
            additions.append(StructuredTool.from_function(coroutine=self.change_owned, name="session_mcp",
                             description="Add or update a session MCP using a local Python script or private-IP HTTP endpoint. Actions: add, restart, disable, remove. Only session-owned servers can be changed."))
        self.builtins.extend(additions)
        disabled = set(self.options.get("disabled_tools", []))
        for pool in pools:
            pool[:] = [tool for tool in [*pool, *additions] if tool.name not in disabled or tool.name == "mcp_restart"]
        if self.pilot:
            from sim_gui.engine.device_tools import reworded
            for pool in pools:
                reworded(pool)
        self.publish()

    def library_tools(self, StructuredTool):
        """The app searches and reads; the engine only asks, so the key of an embeddings address
        never comes here."""
        def ask(kind, payload, timeout=60):
            # Which documents a lock leaves to it depends on whose model asks.
            locks = getattr(self.worker, "locks", None)
            reply = self.worker.request(kind, {**payload, "own": locks.own()} if locks is not None else payload, timeout=timeout)
            if not isinstance(reply, dict):
                return None, "Error: the desktop app did not answer."
            if reply.get("error"):
                return None, "Error: " + str(reply["error"])
            if locks is not None and reply.get("locked"):
                locks.let_in(reply["locked"], kind)
            return reply, ""

        def late(reply):
            """Files that changed on the disk a moment ago and take long to read."""
            names = [str(name) for name in reply.get("late") or []]
            return [f"Changed since, and still being read again: {', '.join(names)}. What stands here from them is their earlier text."] if names else []

        def where(row):
            return " · ".join(part for part in (str(row.get("document") or ""), f"page {row['page']}" if row.get("page") else "",
                                                str(row.get("heading") or "")) if part)

        def library_search(query: str, limit: int = 6) -> str:
            """Search the documents of this project's library: files and web pages the user added for you
            to answer from (contracts, manuals, specifications, books). Returns numbered passages, each
            with its document, page and heading. Search before answering anything the documents may
            cover, with the words the document itself would use and in its language; search again with
            other words when the passages do not answer. Cite each fact you take as [n], the passage's
            number, right after the fact. Do not write a list of sources: the app shows the passages
            you cited under your answer."""
            if len(str(query or "").strip()) < 2:
                return "Error: write what to look for."
            reply, error = ask("library_search", {"query": str(query)[:500], "limit": limit}, timeout=120)
            if reply is None:
                return error
            rows = reply.get("passages") or []
            if not rows:
                return "\n\n".join(["Nothing in the library matches these words. Try other words, the document's own language, "
                                    "or library_list to see which documents there are.", *late(reply)])
            parts = [f'Library search "{reply.get("query", query)}": {len(rows)} passages from {reply.get("documents", 1)} documents.']
            parts += [f"[{row['n']}] {where(row)}\n{row['text']}" for row in rows]
            parts.append("Cite what you use as [n] right after the fact, with these numbers.")
            return "\n\n".join(parts + late(reply))

        def library_read(document: str, page: int = 1) -> str:
            """A whole page of a library document, for when a passage is cut short or you need what
            stands around it. document: its name as library_search or library_list gives it."""
            reply, error = ask("library_read", {"document": str(document)[:300], "page": page})
            if reply is None:
                return error
            return "\n\n".join([f"{reply['name']} · page {reply['page']} of {reply.get('pages') or '?'}", reply["text"], *late(reply)])

        def library_list() -> str:
            """The documents in this project's library, with their pages and whether each is ready to
            be searched."""
            reply, error = ask("library_list", {})
            if reply is None:
                return error
            rows = reply.get("documents") or []
            if not rows:
                return "The library of this project is empty: the user has added no documents yet."
            return "\n".join(f"- {row['name']}" + (f" ({row['pages']} pages)" if row.get("pages") else "")
                             + ("" if row.get("status") == "ready" else f" [{row.get('status')}]") for row in rows)

        return [StructuredTool.from_function(library_search, name="library_search"),
                StructuredTool.from_function(library_read, name="library_read"),
                StructuredTool.from_function(library_list, name="library_list")]

    def model_tools(self, StructuredTool):
        """The app chooses, downloads and starts; the engine only asks."""
        def ask(kind, payload):
            reply = self.worker.request(kind, payload, timeout=90)
            if not isinstance(reply, dict):
                return None, "Error: the desktop app did not answer."
            return (None, "Error: " + str(reply["error"])) if reply.get("error") else (reply, "")

        def own_models() -> str:
            """Models this computer can run itself, those that are here already, and how a download is going.
            For when the user asks about a model of their own."""
            reply, error = ask("own_models", {})
            if reply is None:
                return error
            pc = reply["computer"]
            lines = [f"Computer: {pc['card'] or 'no graphics card for models'}" + (f", {pc['card_gb']} GB" if pc["card"] else "") + f"; {pc['memory_gb']} GB of memory."]
            words = {"best": "suits best", "smarter": "stronger, slower here", "lighter": "smaller, leaves memory free"}
            lines += [f"- {row['name']} ({words[row['role']]}): model={row['model']}, build={row['build']}, size_gb={row['size_gb']}, folder={row['folder']}, "
                      f"license {row['license']}" + (" - NOT ENOUGH ROOM on that disk" if row["short"] else "") for row in reply["models"]] or ["No model of the app's table would run here."]
            if reply["files"]:
                lines.append("Here already:\n" + "\n".join(f"- {row['name']}, {row['size_gb']} GB: {row['path']}" for row in reply["files"]))
            if reply["engines"]:
                lines.append("Engines here: " + ", ".join(reply["engines"]))
            job = reply.get("job")
            if job:
                lines.append(f"Download: {job['name']}, {job['state']}, {job['done_gb']} of {job['size_gb']} GB.")
            return "\n".join(lines)

        def own_model_download(model: str, build: str, size_gb: float, folder: str) -> str:
            """Download a model and start it, in the background. Only when the user asked for it; every
            argument exactly as own_models gives it."""
            reply, error = ask("own_model_download", {"model": model, "build": build, "size_gb": size_gb, "folder": folder})
            if reply is None:
                return error
            return f"Started: {reply['job']['name']}, {reply['job']['size_gb']} GB. The user follows it in Settings -> Model servers; own_models tells how far it is."

        if not self.options.get("chat_began", True):
            own_models.__doc__, own_model_download.__doc__ = OWN_MODELS_BEFORE, OWN_MODEL_DOWNLOAD_BEFORE
        return [StructuredTool.from_function(own_models, name="own_models"), StructuredTool.from_function(own_model_download, name="own_model_download")]

    def library_hint(self):
        """What the system prompt says about the library: its documents by name, or nothing."""
        library = self.options.get("library")
        rows = library.get("docs") if isinstance(library, dict) else None
        if not rows or not self.has_tools:
            return ""
        names = "\n".join(f"- {row['name']}" + (f" ({row['pages']} pages)" if row.get("pages") else "") for row in rows[:40])
        return ("This project has a library: documents the user added for you to answer from.\n" + names +
                "\nWhen a question may be answered by them, search them with library_search before you answer, and cite each "
                "fact you take as [n], the number of its passage. When the documents do not answer the question, say so plainly "
                "rather than answering from memory as if they did.")

    @staticmethod
    def library_news(changes, told):
        """The documents that came to the library or left it since the agent was last told, for the end of the conversation
        (with the user's message): the list in the system prompt, and the cache behind it, stay as they are."""
        changes = changes or {}
        pages = {str(row["name"]): row.get("pages") for row in changes.get("new") or []}
        now = (frozenset(pages), frozenset(changes.get("gone") or []))
        new, gone = told or (frozenset(), frozenset())
        came = [name for name in pages if name not in new] + sorted(gone - now[1])
        left = sorted((now[1] - gone) | (new - now[0]))
        if not came and not left:
            return None, told
        parts = ["This project's library has changed."]
        for title, names in (("New in it, to search and cite like the rest:", came), ("No longer in it:", left)):
            if names:
                rows = [f"- {name}" + (f" ({pages[name]} pages)" if pages.get(name) else "") for name in names[:40]]
                parts.append("\n".join([title, *rows, *([f"- and {len(names) - 40} more (library_list names them all)"] if len(names) > 40 else [])]))
        return "<library_changes>\n" + "\n".join(parts) + "\n</library_changes>", now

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
            # The same guard as run_command: a destructive or self-killing command is refused here too,
            # whatever the permission mode (the console must not be the way around it).
            from agent_sim.tools.console_tools import _guard
            blocked = _guard(str(command))
            if blocked:
                return blocked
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

    def begin_turn(self, text=""):
        self.pause_used = 0
        self.memory.begin(text)

    def notebook_hint(self):
        if not self.notebook_ready:
            return ""
        attached = ("Notes that look related to a user message are attached to that message automatically; "
                    "search for anything else you need.\n" if self.options.get("notebook_auto") else "")
        prompt = NOTEBOOKS_PROMPT if len(self.books) == 2 else NOTEBOOK_PROMPT if "global" in self.books else PROJECT_NOTEBOOK_PROMPT
        if self.options.get("notebook_titles_in_prompt"):
            # The way before: the titles in the system prompt, at the very start of every request. A
            # new note changes it, and a server with the conversation in its cache reads it all again.
            return prompt + attached + self.titles_text(self.titles())
        return prompt + attached + "The titles of your notes come with the user's messages whenever they change."

    def titles(self):
        return tuple((name, tuple(book.titles())) for name, book in self.books.items())

    def titles_text(self, titles):
        if len(titles) == 1:
            return "Your notes now: " + "; ".join(titles[0][1]) + "." if titles[0][1] else "Your notebook is empty so far."
        names = {"project": "This project's notes", "global": "Notes shared by all projects"}
        return "\n".join(f"{names[name]}: " + ("; ".join(rows) + "." if rows else "none so far.") for name, rows in titles)

    def notebook_index(self, told):
        """The note titles, for the end of the conversation (with the user's message) when they changed
        since the agent was last told: the system prompt, and the cache behind it, stay as they are."""
        if not self.notebook_ready or self.options.get("notebook_titles_in_prompt"):
            return None, told
        titles = self.titles()
        if titles == told:
            return None, told
        return "<notebook_index>\n" + self.titles_text(titles) + "\n</notebook_index>", titles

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
        return text + (" Each call that works on another machine (machine_*) asks, unless the user trusts that machine." if self.pilot else "")

    def related_notes(self, text, shown):
        """Notes worth attaching to a user message. Each version of a note is attached once per chat."""
        blocks, budget = [], ATTACH_BUDGET
        for name, book in self.books.items():
            for note in book.related(text):
                key = (name, note["title"], note["updated"])
                if key in shown:
                    continue
                body = note["body"]
                if len(body) > ATTACH_NOTE:
                    body = body[:ATTACH_NOTE] + f"\n… ({len(note['body']) - ATTACH_NOTE} more characters: notebook_read)"
                where = f"{name} notebook, " if len(self.books) == 2 else ""
                block = f"### {note['title']} ({where}updated {note['updated'][:10]}{self.memory.line(note)})\n{body}"
                if len(block) > budget:
                    continue
                shown.add(key)
                blocks.append(block)
                self.memory.attached.append((name, note["title"]))
                budget -= len(block)
                if len(blocks) >= 5:
                    return "\n\n".join(blocks)
        return "\n\n".join(blocks)
