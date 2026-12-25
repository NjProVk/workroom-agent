"""The gate of a security program (Settings -> Bug bounty) before an agent's tools, on the engine's side.

It reads what a call names of the network (program_calls.py) and asks the app whether the program lets it
go, over the chat's own port of the relay: the rules, the pace and the journal are the app's
(services/program_desk.py). No answer is a no.

What only the gate sees:
- a command that goes past the relay (nmap, ping, ssh, curl --noproxy) can be neither slowed down nor
  written down there, so the user reads its targets on a card, full access or not. What was allowed is
  kept by the app, for the chat or for the whole run of a scheme: its next round does not ask again;
- a host that keeps answering with errors is left alone until the user says to go on;
- a page or a command hears only "403" of what the relay refused, so the reason comes with the result.

The program is never in the system prompt and changes no tool: the agent reads it with program_rules."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.request

from agent_sim.core.tool_meta import get_tool_meta
from sim_gui.engine.network_paths import foreign, host_of, near
from sim_gui.engine.program_calls import Named, behind, of_command, of_tool

COMMANDS = {"run_command": "cmd_command", "terminal_run": "command"}
REMOTE = {"ssh_run_command": "cmd_command", "device_run": "command", "machine_run": "command"}  # run on another computer
# The user's other machines (machine-pilot-mcp, Settings -> Devices): where a tool's call names them.
MACHINES = {"machine_run": ("on",), "machine_read": ("on",), "machine_write": ("on",), "machine_copy": ("source", "to"), "machine_screen": ("on",), "machine_control": ("on",),
            "device_run": ("devices", "labels")}
# They read what a command left running has printed, and with it what it was refused meanwhile.
READERS = {"task_output", "task_wait", "terminal_read"}
ANSWERS = 90.0  # seconds: a call may name many hosts, each looked up first
LOOKS = 1.0     # seconds between two looks, while a card is open, at whether another card allowed the same
SILENT = ("The app did not answer whether the security program of this chat lets this go, so nothing was sent. Try once more; if it stays so, "
          "tell the user.")
PATHS = {"read_file", "write_file", "edit_file", "multi_edit", "apply_patch", "list_directory", "create_directory", "delete_file", "grep_search",
         "find_files", "get_file_stats", "file_diff", "view_image", "rag_search"}
TEXTS = {"content", "new_string", "old_string", "edits", "description"}  # what a file is given, not which file
A_PATH = re.compile(r"(?i)\s*(?:[\\/]{2}|\\\?\?\\|file:)")
RULES_DOC = ("The rules of the security program this chat works under, as the user set them in the app: what may be tested, what is excluded, the helper "
             "addresses that may only be read, the pace, the headers to send and the program's own rules. Call it before you reach any address, and "
             "again when a call is refused. query: an address or a word; then only the lines about it come back, and whether the address is in scope.")
FINDING_DOC = ("Keep a finding of the security program this chat works under: what is wrong, where, and how to see it. The same target, place and "
               "class is one finding, however often it is saved: what is new is added to it, so save it as soon as you see it, and again when you know "
               "more. title: one line. target: the address, as https://host. place: the method, the path and the parameter, as GET /orders/{id}. kind: "
               "its class, best as CWE-639. steps: how to see it, from the start. impact, fix; cvss: the vector, if you know it. evidence: the request "
               "and the answer, or the command and its output (keys and cookies are hidden for you); evidence_file: a screenshot, a HAR recording or a text in "
               "this chat's folder; evidence_title: what that is. After you did the "
               "whole of it again from the start: finding=\"F1\" and repeated=\"yes\" or \"no\", with what you saw as evidence or note, and machine: where "
               "you did it, if not on this computer. Only the user confirms a finding.")
FINDINGS_DOC = ("List the findings of this chat's security program, or read one whole, with its steps, its evidence and who came upon it. query: a number "
                "such as F1, or a word to look for. which: \"run\" for what this run of the scheme came upon, \"to_repeat\" for what was not done again yet.")
CLOSED = ("This path holds the user's security programs, their journals or the app's settings. The agent's tools may not touch it: only the user "
          "changes what may be reached, in Settings -> Bug bounty.")


def aside(work):
    """work() here, or in a thread when a loop runs here: it asks the app and maybe the user."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return work()
    return asyncio.to_thread(work)


def own_name(name: str) -> str:
    """A tool as its server calls it: when two servers have one name, theirs goes before it ("pilot__machine_run",
    "pilot__machine_run_2": agent_sim/mcp_client/manager.py)."""
    return re.sub(r"_\d+$", "", name.rsplit("__", 1)[-1]) if "__" in name and get_tool_meta(name).is_mcp else name


def machines_of(name, args) -> list[str] | None:
    """The machines a call works on, as it names them; None for a tool that works on none."""
    if name == "machine_job":  # "j12/web1": what a command did on one of its machines
        machine = str(args.get("id") or "").partition("/")[2].strip()
        return [machine] if machine else None
    if name not in MACHINES:
        return None
    found = []
    for key in MACHINES[name]:
        value = args.get(key)
        items = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
        found += [("label:" if key == "labels" else "") + str(item).strip() for item in items if str(item).strip()]
    return found


def call_line(name, args) -> str:
    """The call as the user allows it: a command with the place it runs in, or a tool's arguments whole. How
    long to wait for it, and what the agent says it is for, change nothing of what it does."""
    command = {**COMMANDS, **REMOTE}.get(name)
    kept = {key: args.get(key) for key in (command, "cwd", "env")} if command else {key: value for key, value in args.items() if key != "description"}
    return json.dumps([name, kept], ensure_ascii=False, sort_keys=True, default=str)


class ProgramGate:
    def __init__(self, worker, access, browsers=(), networks=()):
        """access: {"url", "token"} of the chat's seat. browsers, networks: the MCP servers by name whose
        way out is the browser's port, and the app's own network server."""
        self.worker = worker
        self.url, self.token = str(access["url"]), str(access["token"])
        self.browsers, self.networks = set(browsers), set(networks)
        self.open = {}        # calls the app was told of and not of their end: id -> the subagent's name
        self.ssh = ""         # the host the chat's SSH session is on
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def ask(self, action, body, patience=ANSWERS) -> dict | None:
        """The app's answer, or None."""
        request = urllib.request.Request(self.url + action, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
                                         headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=patience) as answer:
                told = json.loads(answer.read())
        except (OSError, ValueError):
            return None
        return told if isinstance(told, dict) else None

    @staticmethod
    def agent() -> str:
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        return str((CURRENT_SUBAGENT.get() or {}).get("name") or "")

    # What a call reaches -------------------------------------------------------------------------------
    def reads(self, name, args) -> tuple[str, Named, bool] | None:
        """(the relay's port the call goes out by, what it names, whether it picks its own way out where
        that is refused and not asked about); None for a tool that reaches nothing."""
        found = self.goes(name, args)
        folders = dict.fromkeys([*(found[1].folders if found else []), *self.folders(name, args)])
        if not folders:
            return found
        found = found or ("", Named(), False)
        for host in folders:  # a path that Windows opens on another computer, past the relay
            found[1].goes("smb")
            found[1].add(host, 445)
        found[1].blind = found[1].blind or "" in folders
        return found

    def folders(self, name, args) -> list[str]:
        """The other computers whose folders a tool is given to work in: \\\\server\\share, file://server/share."""
        name, own = own_name(name), get_tool_meta(name).is_mcp
        if name in REMOTE or name in MACHINES or not (own or name in PATHS or name in COMMANDS or name == "finding_save"):
            return []
        rows = [args.get("cwd")] if name in COMMANDS else [value for key, value in args.items() if own or key not in TEXTS]
        found = []
        while rows and len(found) < 50:
            value = rows.pop()
            if isinstance(value, dict):
                rows += value.values()
            elif isinstance(value, (list, tuple)):
                rows += value
            elif isinstance(value, str) and A_PATH.match(value) and "\n" not in value.strip():
                found += [host_of(folder) for folder in foreign("'" + value.strip() + "'", str(self.worker.project))]
        return list(dict.fromkeys(found))

    def goes(self, name, args) -> tuple[str, Named, bool] | None:
        project, exposed = Path(self.worker.project), name
        name = own_name(name)
        if name in COMMANDS:
            env, cwd = args.get("env") if isinstance(args.get("env"), dict) else {}, str(args.get("cwd") or "")
            # The folder of another computer is not looked into: to ask it whether a file is there is to call there.
            named = of_command(args.get(COMMANDS[name]), None if foreign(cwd, str(project)) else project / cwd, env=env)
            return "console", named, named.proxy in env
        if name in REMOTE:
            return "", of_command(args.get(REMOTE[name]), None, remote=True), False
        if name == "ssh_connect":
            named = of_tool({"host": args.get("hostname"), "port": args.get("port") or 22})
            named.goes("ssh")
            return "", named, False
        if name == "machine_add":  # an ssh connection too, when it names a server
            named = of_tool({"host": args.get("ssh")})
            if named.addresses:
                named.goes("ssh")
            return "", named, False
        if name in MACHINES or name == "machine_job":
            return "", Named(), False
        if name == "session_mcp":
            named = of_tool({"url": args.get("url")})
            if args.get("script"):  # a server the agent wrote: what it opens past the relay, as for a command
                named.take(of_command(f'python "{args["script"]}"', project))
            return "", named, False
        if name == "read_pages":
            return "pages", Named(), False  # each page and each step of a redirect is asked about by itself
        meta = get_tool_meta(exposed)
        if not (meta.is_mcp and meta.open_world):
            return None
        use = "browser" if meta.server in self.browsers else "network" if meta.server in self.networks else "mcp"
        named = of_tool(args, project, commands=use != "browser")
        if use == "mcp":
            behind(f"{meta.server} {name}", args, named)
        return use, named, bool(named.proxy)

    # Before a call ---------------------------------------------------------------------------------------
    def pre_tool_use(self, payload):
        name, args = str(payload.get("name") or ""), dict(payload.get("args") or {})
        found, machines = self.reads(name, args), machines_of(own_name(name), args)
        if found is None or (not found[0] and not found[1] and machines is None):
            return None
        return aside(lambda: self.judge(str(payload.get("tool_call_id") or ""), name, args, *found, machines))

    def judge(self, call, name, args, use, named, own_way, machines):
        agent = self.agent()
        later = any(args.get(key) for key in ("background", "run_in_background", "wait_for"))
        answer = self.ask("gate", {"tool": name, "call": call, "use": use, "agent": agent, "addresses": named.addresses, "later": later,
                                   "scanners": named.scanners, "around": named.around, "blind": named.blind, "line": call_line(own_name(name), args),
                                   "proxy": named.proxy if own_way else "", "way": named.proxy, "machines": machines,
                                   "login": own_name(name) in {"ssh_connect", "machine_add"},
                                   "machine": self.ssh if own_name(name) == "ssh_run_command" else ""})
        if answer is None:
            return {"behavior": "deny", "reason": SILENT} if named or machines is not None else None
        if answer.get("free"):
            return None
        if answer.get("allow") is not True:
            return {"behavior": "deny", "reason": str(answer.get("reason") or SILENT)}
        self.open[call] = agent
        if name == "ssh_connect":
            self.ssh = str(args.get("hostname") or "")
        for host in answer.get("asks") or []:
            decision = self.trouble(host)
            self.ask("asked", {"tool": name, "agent": agent, "target": host["host"], "note": "errors", "yes": bool(decision), "call": call})
            if not decision:
                return self.stop(call, decision, f"The user declined to go on with {host['host']}, which keeps answering with errors.")
            self.ask("resume", {"host": host["host"]})
        targets = [row for row in answer.get("verdicts") or [] if row.get("kind") in {"target", "unclear"}]
        if not named.around or not (targets or named.blind) or self.refused_anyway(name, args):
            return None
        decision, how = (True, "earlier") if answer.get("granted") else self.card(call, answer, named, targets)
        self.ask("asked", {"tool": name, "agent": agent, "target": ", ".join(row["shown"] for row in targets) or "?",
                           "note": ", ".join(named.around), "yes": bool(decision), "how": how, "call": call, "machine": str(answer.get("machine") or "")})
        if not decision:
            return self.stop(call, decision, "The user declined this command.")
        if machines and getattr(self.worker, "device_gate", None) is not None:
            self.worker.device_gate.agree()  # given earlier too: for the same command on the same machine
        return {"behavior": "allow", "reason": "The user allowed it on the program's card."}

    @staticmethod
    def refused_anyway(name, args) -> bool:
        """A rule or the mode refuses the call: the user is not asked about it."""
        from agent_sim.core.permissions import check_tool_permission
        return check_tool_permission(name, args).behavior == "deny"

    def stop(self, call, decision, message):
        from agent_sim.core.confirmation import denial_message
        self.end(call, ran=False)
        return {"behavior": "deny", "reason": denial_message(decision, message)}

    def trouble(self, host):
        from agent_sim.core.confirmation import confirm_action
        from agent_sim.core.i18n import t
        return confirm_action(t("program.errors", count=host.get("errors") or 0), title=t("program.errorsTitle", host=host["host"]),
                              default=False, prompt_kind="program")

    def card(self, call, answer, named, targets):
        """The card of a call that goes past the relay: (the decision, how it came: "once", "session", or
        "earlier" when the same was allowed on another card while this one was open). "a" allows the same
        programs, targets and machine to the end of the chat or of the scheme's run; what could not be read
        is asked about each time."""
        from agent_sim.core.confirmation import confirm_action
        from agent_sim.core.i18n import t
        work, how, looked = answer.get("work") or {}, ["once"], [time.monotonic()]

        def allowed() -> bool:
            if time.monotonic() - looked[0] < LOOKS:
                return False
            told = self.ask("granted", {"call": call}, 5) or {}
            looked[0] = time.monotonic()
            if told.get("granted") is True:
                how[0] = "earlier"
            return how[0] == "earlier"
        lines = [t("program.past", names=", ".join(named.around))]
        if work.get("run"):
            block, number = str(work.get("block") or ""), int(work.get("round") or 1)
            lines.append(f"{t('program.scheme')}: {work.get('scheme')}: " + (t("program.round", block=block, number=number) if number > 1 else block))
        gate = getattr(self.worker, "device_gate", None)
        if answer.get("machine") and not (gate is not None and gate.knows()):  # else they stand on it already
            lines.append(f"{t('program.machine')}: {answer['machine']}")
        if targets:
            lines.append(f"{t('program.targets')}: " + ", ".join(
                t("program.only", address=row["shown"], rule=row["rule"]) if row["kind"] == "unclear" else row["shown"] for row in targets))
        if named.blind:
            lines.append(t("program.blind"))
        if named.proxy:
            lines.append(f"{t('program.ownWay')}: {named.proxy}")
        lines.append(f"{t('program.name')}: {answer.get('program') or ''}")
        if work.get("run") and not named.blind:
            lines.append(t("program.repeat"))
        decision = confirm_action("\n".join(lines), title=t("program.pastTitle"), default=False, prompt_kind="program",
                                  **({} if named.blind else {
                                      "is_allowed": allowed, "session_scope": t("program.scopeRun" if work.get("run") else "program.scope"),
                                      "allow_session": lambda: how.__setitem__(0, "session")}))
        return decision, how[0]

    # After it ----------------------------------------------------------------------------------------------
    def post_tool_use(self, payload):
        name, call = str(payload.get("name") or ""), str(getattr(payload.get("result"), "tool_call_id", "") or "")
        if call not in self.open and name not in READERS:
            return None
        return aside(lambda: self.end(call, ["console", "mcp", "browser"] if name in READERS else []))

    def end(self, call, uses=(), ran=True):
        self.open.pop(call, None)
        told = str((self.ask("ended", {"call": call, "uses": list(uses), "ran": ran}) or {}).get("note") or "")
        return {"note": f"[While this ran, the app refused a connection. {told}]"} if told else None

    def begin_turn(self):
        """The calls of a turn that was stopped, or that something else refused, never came to an end."""
        for call in [call for call, agent in list(self.open.items()) if not agent]:
            self.end(call, ran=False)


class PageLeave:
    """The app's word on every page the research tools open, and on each step of a redirect."""

    def __init__(self, gate):
        self.gate = gate

    async def ask(self, method, url, hop="") -> dict:
        """What the app says of the request: its id, and the headers a target gets. PermissionError in the
        app's words when it may not go."""
        told = await asyncio.to_thread(self.gate.ask, "check", {"method": method, "url": url, "hop": hop, "tool": "read_pages", "agent": self.gate.agent()})
        if told is None or told.get("allow") is not True:
            raise PermissionError(str((told or {}).get("reason") or SILENT))
        return told

    async def ended(self, told, status, retry_after=None):
        if told.get("id"):
            await asyncio.to_thread(self.gate.ask, "done", {"id": told["id"], "status": status, "retry_after": retry_after})


class ProgramFiles:
    """The programs, their journals and the app's settings (the mode is switched there), kept from the
    agent's tools in every chat once there is a program: what may be reached is the user's to say. It
    looks at what a call names; a command that hides the path is for the approvals and the sandbox."""

    def __init__(self, paths, project=".", reason=CLOSED):
        self.paths, self.project, self.reason = [str(path) for path in paths], project, reason

    @staticmethod
    def plain(text) -> str:
        return re.sub(r"/{2,}", "/", str(text).replace("\\", "/")).casefold()

    @staticmethod
    def spelled(text) -> str:
        """The text with the variables of the environment in it filled in, as a shell would."""
        text = re.sub(r"(?i)\$env:(\w+)|\$\{env:(\w+)\}", lambda match: os.environ.get(match[1] or match[2], match[0]), text)
        return os.path.expanduser(os.path.expandvars(text))

    def inside(self, value, base) -> bool:
        value = self.spelled(value)
        if any(self.plain(path) in self.plain(value) for path in self.paths):
            return True
        for word in {value, *re.split(r"[\s\"'`;|&<>()=,]+", value)}:
            if not word or len(word) > 1000 or "\n" in word:
                continue
            try:
                path = Path(base, os.path.expanduser(word))
                if not any(near(folder, path) for folder in (self.project, *self.paths)):
                    continue  # on another computer, where none of them is: to follow it is to call there
                place = self.plain(path.resolve())
            except (OSError, ValueError, RuntimeError):
                continue
            if any(place == self.plain(path) or place.startswith(self.plain(path) + "/") for path in self.paths):
                return True
        return False

    def pre_tool_use(self, payload):
        name = str(payload.get("name") or "")
        if not self.paths or not (name in PATHS or name in COMMANDS or get_tool_meta(name).is_mcp):
            return None
        args = dict(payload.get("args") or {})
        base = Path(self.project, str(args.get("cwd") or ""))
        texts, rows = [], [value for key, value in args.items() if name not in PATHS or key not in TEXTS]
        while rows and len(texts) < 500:
            value = rows.pop()
            if isinstance(value, dict):
                rows += value.values()
            elif isinstance(value, (list, tuple)):
                rows += value
            elif isinstance(value, str) and value:
                texts.append(value)
        if self.inside(str(base), ".") or any(self.inside(text[:100_000], base) for text in texts):
            return {"behavior": "deny", "reason": self.reason}
        return None
