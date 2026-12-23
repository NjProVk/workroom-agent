"""The agent's one tool for watchers (Settings -> Experimental -> Watchers). The app looks, keeps and runs them
(sim_gui/watch_hub.py); here the call is put together, the user is asked, and the app is told.

Setting one up always begins with a look at the source: without data there is no watcher, whatever the model says. The
description never changes with the user's settings, so the model server's cache of the conversation stays whole."""
from __future__ import annotations

from typing import Literal

from .outside_frame import framed_text

DOC = """Watchers: the app itself looks at something again and again, around the clock and at no cost, and tells the user (or gives an agent a task) only when what they asked for happens. Use it when the user asks to watch, follow, keep an eye on or be told about something later; never poll in a loop instead.
You find the source: a feed or a JSON address is better than a page, a place on a page better than the whole page. "add" first reads the source: when nothing comes, nothing is set up, and you get the reason to tell the user or to try another source.
action: "try" reads a source once and shows what it gives; "add" sets a watcher up; "list"; "change", "pause", "resume", "remove" take watcher, its id from list.
Source: kind and its fields.
- feed: address of an RSS or Atom feed, or of the site (its feed is found).
- json: address, path of the value ("data.rows[0].price"; try without path lists the values there are).
- page: address, and for one place on it near (words that stand beside the value) or selector (CSS).
- folder: folder, mask ("*.pdf; *.docx").
- alive: whether an address (https://...) or a port ("server:22") answers.
- command: command (a shell line, up to a minute), folder it runs in. It runs unattended each time.
- mcp: server, tool, arguments: a read-only tool of the user's own MCP server.
when: a list of conditions, each {"is": ..., "value": ...}: "change"; "below", "above" a number; "moved", "fell", "rose" by value percent; "appears", "gone" a word; "new" entry of a feed or file of a folder; "down" (times: so many times in a row), "up" again. match: "any" or "all" of them.
matters: only when needed, what matters in the user's own words ("only new models, no reviews"); a model then reads just what changed, up to 3 times a day.
tell: where the user is told, in this order: "app", "telegram", "channels" (all they set up) or a channel's name. Default: app and channels.
task: only when the user asked for work, what an agent is to do when it happens; it asks for approvals as usual.
every: minutes between looks (5 at the least; alive and command 1); 0 is a sensible usual. name: a few words in the user's language."""

READS = {"try", "list"}
USUAL = {"feed": 60, "page": 60, "json": 15, "alive": 5, "folder": 5, "command": 30, "mcp": 60}
FIRST = {"feed": "new", "folder": "new", "alive": "down"}
LOOK = 130  # seconds a source may take: a page that Chrome draws, a command


def watch_tool(tools, StructuredTool):
    worker = tools.worker

    def ask(action, seconds=30, **payload):
        reply = worker.ask_app("watch", {"action": action, **payload}, seconds)
        return reply if isinstance(reply, dict) else {"error": "the app did not answer"}

    def agreed(card) -> bool:
        from sim_gui.engine.lock_guard import said_yes
        return said_yes(worker.question("watch", card, extra={"purpose": "watch"}))

    def allowed(arguments, words) -> str:
        """"" once the call may go on: the rules and the mode of the chat, and the user's yes where they ask for one."""
        from agent_sim.core.permissions import check_tool_permission, get_permission_context, isolated_permissions
        # The runtime has let this call in as one that only reads: that is no yes to setting anything up.
        with isolated_permissions(get_permission_context()):
            decision = check_tool_permission("watch", arguments, read_only=False)
        if decision.behavior == "deny":
            return f"Error: {decision.reason}"
        if decision.behavior == "ask":
            card = ask(**words)
            if card.get("error"):
                return f"Error: {card['error']}"
            if not agreed(card["card"]):
                return "The user declined: nothing was changed."
        return ""

    def closed_to_this(source, arguments) -> str:
        """"" for a source the agent could read itself: the app must not run, call or list for it what the rules, the
        chat's mode or the user keep from the agent."""
        from agent_sim.core.permissions import check_tool_permission, resolve_allowed_path
        kind = source["kind"]
        if kind == "folder" and source["folder"].strip():
            decision = check_tool_permission("list_directory", {"path": source["folder"]})
            if decision.behavior == "deny":
                return f"Error: {decision.reason}"
            try:  # a folder outside the project is asked about here, as for any other tool
                source["folder"] = str(resolve_allowed_path(source["folder"], tools.project))
            except PermissionError as exc:
                return f"Error: {exc}"
            return allowed(arguments, {"action": "ask", "what": "folder", "name": source["folder"]}) if decision.behavior == "ask" else ""
        if kind == "command":
            from agent_sim.tools.console_tools import _guard
            refused, decision, name = _guard(source["command"]), check_tool_permission("run_command", {"cmd_command": source["command"], "cwd": source["cwd"]}), source["command"]
        elif kind == "mcp":
            from agent_sim.core.tool_meta import TOOL_META
            from sim_gui.services.mcp import matches
            server, tool, given = source["server"], source["tool"], source["args"]
            if not tools.options.get("use_mcp") or server not in (tools.options.get("mcp_enabled") or []):
                return f"Error: the MCP server {server!r} is switched off or does not exist. Servers: {', '.join(tools.options.get('mcp_enabled') or []) or 'none'}."
            published = next((name for name, meta in TOOL_META.items() if meta.is_mcp and meta.server == server and (meta.original or name) == tool), f"mcp__{server}__{tool}")
            refused = f"Error: the user switched off the tool {tool!r}." if published in (tools.options.get("disabled_tools") or []) else ""
            decision, name = check_tool_permission(published, given, read_only=False), f"{server} / {tool}"
            if decision.behavior == "ask" and not decision.explicit and matches(tools.rules, server, tool, given):
                return ""  # the user lets this call pass without a question (Settings -> MCP)
        else:
            return ""
        if refused or decision.behavior == "deny":
            return refused or f"Error: {decision.reason}"
        if worker.locks is not None and tools.options.get("locks_enabled"):
            return "Error: some files are closed to models here (Settings -> Locks), so only the user can set up a watcher with a command or a tool of a server, on the Watchers page."
        return allowed(arguments, {"action": "ask", "what": "command" if kind == "command" else "tool", "name": name}) if decision.behavior == "ask" else ""

    def look(source, watcher, arguments) -> tuple[dict, str]:
        """(what the app read, "" or why there is nothing): the user's network and a command need the user's word first."""
        said = closed_to_this(source, arguments)
        if said:
            return {}, said
        found = ask("try", LOOK, source=source, watcher=watcher)
        if found.get("failed") == "local":
            said = allowed(arguments, {"action": "ask", "what": "local", "name": found["detail"]})
            if said:
                return {}, said
            found = ask("try", LOOK, source=source, watcher=watcher, local=True)
        if found.get("error"):
            return {}, f"Error: {found['error']}"
        if found.get("failed"):
            return {}, (f"Nothing could be read ({found['failed']}), so there is no watcher.\n{framed_text('watch', found['words'])}\n"
                        "Try another source, or tell the user plainly what stands in the way.")
        return found, ""

    def watch(action: Literal["try", "add", "list", "change", "pause", "resume", "remove"], name: str = "", kind: str = "", address: str = "", near: str = "",
              selector: str = "", path: str = "", folder: str = "", mask: str = "", command: str = "", server: str = "", tool: str = "", arguments: dict | None = None,
              when: list[dict] | None = None, match: Literal["any", "all"] = "any", matters: str = "", tell: list[str] | None = None, task: str = "",
              every: int = 0, watcher: str = "") -> str:
        from agent_sim import embed
        if embed.running_subagent() is not None:
            return "Error: only the main agent has watchers."
        call = {"action": action, **{key: value for key, value in {"name": name, "kind": kind, "address": address, "folder": folder, "command": command, "watcher": watcher}.items() if value}}
        if action == "list":
            return listing(ask("list"))
        if action in {"pause", "resume", "remove"}:
            said = allowed(call, {"action": "ask", "what": action, "watcher": watcher})
            done = {} if said else ask(action, watcher=watcher)
            return said or (f"Error: {done['error']}" if done.get("error") else f"Done: {action} \"{done['name']}\".")
        source = {"kind": kind, "address": address, "path": path, "folder": folder, "mask": mask, "command": command, "cwd": folder or str(tools.project),
                  "server": server, "tool": tool, "args": arguments or {}, "place": {"near": near, "selector": selector}}
        found = {}
        if kind or action != "change":
            found, trouble = look(source, watcher, call)
            if trouble:
                return trouble
        if action == "try":
            return f"{found['seen']}\nNothing is set up yet: call \"add\" with the same source to do it."
        given = {"name": name, "when": when, "match": match, "every": every, "judge": {"on": bool(matters), "ask": matters}, "do": steps(tell, task, tools)}
        if action == "add":
            given.update(name=name or found["summary"][:60], when=when or [{"is": FIRST.get(kind, "change")}], every=every or USUAL.get(kind, 30))
        else:  # only what was named
            given = {key: value for key, value in given.items() if {"name": name, "when": when, "match": when, "every": every, "judge": matters, "do": tell or task}[key]}
            given.update({"source": source} if found else {})
        words = {"action": "card", "trial": found["trial"], "given": given} if action == "add" else {"action": "ask", "what": "change", "watcher": watcher}
        said = allowed(call, words)
        if said:
            return said
        done = ask(action, watcher=watcher, trial=found.get("trial", ""), given=given)
        if done.get("error"):
            return f"Error: {done['error']}"
        if action == "change":
            return f"Changed: \"{done['name']}\" (watcher {done['id']}). {done['note']}".rstrip()
        now = " The condition holds already, so it tells the next time it comes true: say so to the user." if done["holds"] else ""
        return f"Set up: \"{done['name']}\" (watcher {done['id']}). {found['seen']}\n{now} {done['note']}\nThe user has its card under this answer, to change or pause it. Say in a line or two what it watches and when they will hear of it."

    return StructuredTool.from_function(watch, name="watch", description=DOC)


def steps(tell, task, tools) -> list[dict]:
    """The names a model uses for where to tell, as the steps of a watcher; a channel's name is found by the app."""
    rows = []
    for place in tell or ([] if task else ["app", "channels"]):
        word = str(place).strip()
        rows.append({"do": "app"} if word.casefold() == "app" else {"do": "channel", "to": "" if word.casefold() == "channels" else "telegram" if word.casefold() == "telegram" else word})
    if task:
        rows.append({"do": "agent", "task": task, "folder": "" if tools.options.get("temporary_project") else str(tools.project), "permission_mode": "default"})
    return rows


def listing(reply) -> str:
    if reply.get("error"):
        return f"Error: {reply['error']}"
    rows = [f"- {row['name']} (watcher {row['id']}){', paused' if row['paused'] else ''}: {row['said']['source']}; tells when: {row['said']['when']}; does: {row['said']['do']}; {row['said']['every']}; last: {row['last'] or 'nothing yet'}"
            + (f"; TROUBLE: {row['trouble']}" if row["trouble"] else "") for row in reply["watchers"]]
    # Names, last values and troubles hold words of what is watched.
    return framed_text("watch", "\n".join(rows)) if rows else "There are no watchers yet."
