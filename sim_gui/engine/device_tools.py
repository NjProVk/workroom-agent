"""The gate before the tools of machine-pilot (Settings -> Devices): what an agent does on the user's other machines.

First, before any other gate, a call's names, labels and "all" become the ids of the machines they mean now. So
every gate and every card speaks of the machines the call will run on, whatever is renamed or labelled meanwhile.

Last, after all of them, comes the card: a person says yes to each call, in a chat with full access too, until one press
on that card lets everything go on these machines: to the end of the chat, or for good (`device_trust`). A machine's
screen is apart from that: the user opens it for each one in Settings, to be looked at or to be used, and until then a
call to it is refused before any card. There is one
card for a call. When another gate has asked about it already (a security program, a hidden secret, a closed project),
its card names the machines and its yes is enough. None is shown for what only looks at the app's own list, and none
in a chat with full access for machines that the user trusts with that.

A new machine is the user's yes as well: machine_add leaves a request with the hub, and its card comes when the
machine is found and has proved itself.

The ways around the card are closed to the agent's tools: the hub's folder, which holds the way into it, and its
commands for a terminal. It looks at what a call names; a script that hides it is for the approvals and the sandbox."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

from agent_sim import embed
from agent_sim.core.command_split import split_top_level
from agent_sim.core.i18n import t
from sim_gui.engine.program_calls import SHELLS, inline, leading, words_of
from sim_gui.engine.program_gate import COMMANDS, ProgramFiles, ProgramGate, aside, own_name
from sim_gui.engine.turn_support import result_text
from sim_gui.services import machine_pilot

KIND, ADD = "machine", "machine_add"  # cards that only a person at this computer answers
FULL = "bypassPermissions"
# Where a call names the machines it works on.
WORKS = {"machine_run": ("on",), "machine_read": ("on",), "machine_write": ("on",), "machine_copy": ("source", "to"), "machine_label": ("on",),
         "machine_screen": ("on",), "machine_control": ("on",)}
SCREENS = {"machine_screen": "look", "machine_control": "control"}  # and what of a screen each needs to be open
LOCAL = "local"  # this computer, as machine_copy calls it
SHOWN = 300      # lines of a file on the card
WAITING = re.compile(r"(.+) waits until \d\d:\d\d for the user's yes")
HARMLESS = {"list", "log", "status", "doctor"}  # commands of the hub's program that only show something
HELPS = {"-h", "--help", "--version"}
KEYS = ("This path holds the keys of the user's other devices, or the app's settings that say which of them ask. The agent's tools may not touch it. "
        "The machine_* tools work on the devices.")
TERMINAL = ("Only the user starts this, in a terminal of their own: it acts on the user's other devices, or lets another computer act on this one, "
            "without their yes. The machine_* tools work on the devices and ask the user.")
SILENT = "The app did not answer which devices there are, so nothing was sent. Try once more; if it stays so, tell the user."
SHUT = {"off": "{name}: the user has not opened this device's screen to agents. Only they can, in Settings -> Devices -> {name}. Go on without it, or tell them what "
               "you would look at there.",
        "look": "{name}: the user has opened this device's screen only to be looked at. Only they can let you use its mouse and keyboard, in Settings -> Devices -> {name}.",
        "stopped": "{name}: the person at that device has pressed Stop, and its screen is closed to agents now. Only the user can open it again, in Settings -> Devices -> {name}. "
                   "Tell them what was done there and what is left.",
        "closed": "{name}: you were at this device's screen a moment ago, and now it is closed to agents: the person there has pressed Stop, or the user has closed it here. "
                  "Only the user can open it again, in Settings -> Devices -> {name}. Tell them what was done there and what is left."}
# What the engine's own ways to another computer say of themselves in a chat with devices: a model takes the tool whose name it
# knows, and asks nobody. Put there before the first request and never changed in a chat, so the server's cache holds.
WORDS = {
    "ssh_connect": ("For the user's own servers and computers there is a better way: machine_run works on those in machine_list, and machine_add takes in one that is "
                    "missing. Use this only for a login that needs a password, or when the user asks for exactly this.\n\n", ""),
    "ssh_run_command": ("Only after ssh_connect. On the user's own servers and computers use machine_run.\n\n", ""),
    "run_command": ("", "\n\nThis runs on this computer. For another one of the user's (a server, a laptop, a phone) there is machine_run: do not go there with ssh from here."),
    "terminal_run": ("", "\nIt is this computer's console: on another one of the user's, use machine_run."),
}
SSH_TAKES = set("bcDEeFIiJLlmOopQRSWw")  # ssh's options that take the next word
NO_COMPUTER = re.compile(r"(?i)git@|(?:.*@)?(?:[\w.-]*\.)?(?:github|gitlab|bitbucket)\.(?:com|org)$|(?:.*@)?(?:localhost|127\.[\d.]+|::1)$")  # nobody works there
KNOWN = ("{target} is one of the user's devices: {name}. machine_run(on=\"{name}\", command=...) works there without a login of its own, and machine_read, machine_write and "
         "machine_copy are for its files. Nothing was run. If it has to be ssh itself, do the same once more, and it goes through.")
UNKNOWN = ("The user has a list of their other computers, and {target} is not on it. If it is one of theirs, call machine_add(ssh=\"{target}\"): they are asked, and from then on "
           "machine_run works there. Nothing was run. If it is not theirs, or they want this only once, do the same once more, and it goes through.")
SUBAGENT = "Only the user can allow this, and you cannot ask them. Say in your report what is to be done on which device; the main agent can do it."


def no(reason) -> dict:
    return {"behavior": "deny", "reason": reason}


def yes(reason="") -> dict:
    return {"behavior": "allow", "reason": reason}


def listed(value) -> list[str]:
    """Models often write one name where a list is meant."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
    return [str(item).strip() for item in items if str(item).strip()]


def one_line(value) -> str:
    """What the agent wrote, as one line of the card: it cannot add a line of its own there."""
    return re.sub(r"\s*[\r\n\u2028\u2029]+\s*", " ⏎ ", str(value or "").strip())


def described(row) -> str:
    return f"{row['name']} ({row['system']})" if row.get("system") else str(row["name"])


def by_terminal(command, depth=0) -> bool:
    """Whether a command starts the hub's program to act on machines, or this computer's as a device of another."""
    for stage in split_top_level(str(command or "")):
        program, rest, _started = leading(words_of(stage))
        if depth < 3 and program in SHELLS and any(by_terminal(payload, depth + 1) for payload in inline(program, stage, rest)):
            return True
        if program in {"python", "python3", "py"}:
            at = next((index for index, word in enumerate(rest) if word == "-m" or not word.startswith("-")), len(rest))
            named = rest[at + 1:] if rest[at:at + 1] == ["-m"] else rest[at:]
            program, rest = re.split(r"[\\/]", named[0])[-1] if named else "", named[1:]
        program = program.removesuffix(".py").replace("_", "-")
        if HELPS & set(rest):
            continue
        if program == "machine-pilot-device":
            return True
        if program in {"machine-pilot-mcp", "machine-pilot"}:
            words = [word for index, word in enumerate(rest) if not word.startswith("-") and rest[index - 1:index] not in (["--only"], ["--local-files"])]
            if not words or words[0] not in HARMLESS:
                return True
    return False


def reworded(tools):
    """These tools of the engine say where the devices are the better way (WORDS). The same objects: each chat is a process of its own."""
    for tool in tools:
        before, after = WORDS.get(getattr(tool, "name", ""), ("", ""))
        if (before or after) and not (tool.description.startswith(before) and tool.description.endswith(after)):
            tool.description = before + tool.description + after
    return tools


def logs_in_to(command, depth=0) -> str:
    """The computer that a command of the console goes to by itself, as it names it; "" for none."""
    for stage in split_top_level(str(command or "")):
        program, rest, _started = leading(words_of(stage))
        found, program = "", program.lower().removesuffix(".exe")
        if depth < 3 and program in SHELLS:
            found = next(filter(None, (logs_in_to(payload, depth + 1) for payload in inline(program, stage, rest))), "")
        elif program in {"ssh", "autossh", "mosh", "plink", "ssh-copy-id"}:
            taken = False
            for word in rest:
                if taken or word.startswith("-"):
                    taken = not taken and len(word) == 2 and word[1] in SSH_TAKES
                    continue
                found = word
                break
        elif program in {"scp", "sftp", "rsync", "pscp", "psftp"}:
            plain = [word for word in rest if not word.startswith("-")]
            found = next((place[1] for word in plain if (place := re.match(r"([^\s/\\:]{2,}):(?!//|\\)", word))), "")  # C:\ has one letter
            if not found and program in {"sftp", "psftp"}:
                found = next((word for word in plain if "@" in word), "")
        elif program in {"enter-pssession", "etsn", "new-pssession", "nsn", "invoke-command", "icm"}:
            at = next((index for index, word in enumerate(rest) if word.lower() in {"-computername", "-cn", "-hostname"}), None)
            found = rest[at + 1].strip(",") if at is not None and at + 1 < len(rest) else ""
        found = found.removeprefix("ssh://")
        if found and not NO_COMPUTER.match(found):
            return found
    return ""


class DeviceKeys:
    """The ways around the card. They stay closed while devices are off: then the user has let no agent near them."""

    def __init__(self, project, files):
        self.files = ProgramFiles(files, project, KEYS)

    def pre_tool_use(self, payload):
        tool, args = str(payload.get("name") or ""), dict(payload.get("args") or {})
        if tool in COMMANDS and by_terminal(args.get(COMMANDS[tool])):
            return no(TERMINAL)
        return self.files.pre_tool_use(payload)


class DeviceGate:
    def __init__(self, worker):
        self.worker = worker
        self.rows = {}         # id -> the machine as the app last told of it
        self.allowed = set()   # what the user allowed to the end of the chat
        self.screens = set()   # the machines whose screens this chat has been at
        self.pointed = False   # the chat has heard that another computer is reached better than with ssh
        self.jobs = set()      # the numbers of what this chat has begun

    # The app and the machines ---------------------------------------------------------------------------------
    def look(self) -> dict:
        """The machines, and who asks to become one, as the app has them now; {"error"} when it cannot say."""
        told = self.worker.request("device_rows", {}, timeout=30)
        if not isinstance(told, dict) or told.get("error"):
            return {"error": str((told or {}).get("error") or SILENT)}
        self.rows = {row["id"]: row for row in told.get("machines") or []}
        return told

    def meant(self, given) -> list[str]:
        """The ids of the machines a call means, in its order. SelectionError with the names there are when one fits nothing."""
        machine_pilot.load()
        from machine_pilot.selection import select
        machines = [SimpleNamespace(id=row["id"], name=row["name"], labels=row["labels"], off=row["state"] == "off") for row in self.rows.values()]
        wanted = listed(given)
        if not wanted or any(item.casefold() != LOCAL for item in wanted):
            select(machines, [item for item in wanted if item.casefold() != LOCAL])  # one name that fits nothing spoils the call
        found = [LOCAL] if [LOCAL] == [item.casefold() for item in wanted] else []
        for item in [] if found else wanted:
            found += [LOCAL] if item.casefold() == LOCAL else [row.id for row in select(machines, [item])]
        return list(dict.fromkeys(found))

    def machines(self, name, args) -> list[dict]:
        """The other machines of a call whose names are ids by now."""
        given = [item for key in WORKS.get(name, ()) for item in listed(args.get(key))]
        return [self.rows[item] for item in dict.fromkeys(given) if item in self.rows]

    # Before every other gate --------------------------------------------------------------------------------------
    def exact(self, payload):
        name, args = own_name(str(payload.get("name") or "")), dict(payload.get("args") or {})
        if name in WORKS:
            return aside(lambda: self.resolve(name, args))
        target = "" if self.pointed or getattr(self.worker, "program", None) else self.elsewhere(name, args)
        return aside(lambda: self.point(target)) if target else None

    @staticmethod
    def elsewhere(name, args) -> str:
        """The other computer that a call goes to past the devices. With a password there is no other way to it."""
        if name == "ssh_connect":
            host, user = str(args.get("hostname") or "").strip(), str(args.get("username") or "").strip()
            port = f":{args['port']}" if str(args.get("port") or 22) != "22" else ""
            target = f"{user}@{host}{port}" if user else host
            return "" if args.get("password") or not host or NO_COMPUTER.match(target) else target
        return logs_in_to(args.get(COMMANDS[name])) if name in COMMANDS else ""

    def point(self, target):
        """Once in a chat. Words in a description are easily passed over among a hundred tools; this is not, and whoever means ssh gets it."""
        self.pointed = True
        self.look()
        plain = lambda text: re.sub(r":\d+$", "", str(text or "").rsplit("@", 1)[-1]).strip("[]").casefold()  # noqa: E731
        name = next((row["name"] for row in self.rows.values() if plain(target) in {str(row["name"]).casefold(), plain(row.get("address"))}), "")
        return no((KNOWN if name else UNKNOWN).format(target=target, name=name))

    def resolve(self, name, args):
        told = self.look()
        if told.get("error"):
            return no(told["error"])
        try:
            for key in WORKS[name]:
                found = self.meant(args.get(key)) if name == "machine_copy" or listed(args.get(key)) != [LOCAL] else self.meant([])
                if key == "source" and len(found) != 1:
                    return no("source names one machine, or \"local\" for this computer. Copy from each of them by itself.")
                args[key] = found[0] if key == "source" else found
            if name in SCREENS:
                if len(args["on"]) != 1:
                    return no("on names one machine: a screen is looked at by itself. Call it once for each of them.")
                row = self.rows[args["on"][0]]
                right = row.get("screen") or "off"
                if right == "off" or right == "look" != SCREENS[name]:
                    return no(SHUT["closed" if right == "off" and row["id"] in self.screens else right].format(name=row["name"]))
                self.screens.add(row["id"])
        except ValueError as exc:
            return no(str(exc) + (", in Settings -> Devices." if "switched off by the user" in str(exc) else ""))
        call = embed.current_tool_call()
        if call is not None:
            call.on_machines = SimpleNamespace(name=name, args=args, agreed=False)
        return {"updated_input": args}

    # The card of any gate about such a call ---------------------------------------------------------------------------
    @staticmethod
    def this():
        """What is known of the call that runs here, if it is one to the machines. It is kept on the call itself: some servers
        number the calls of every reply anew, a refused call never comes to its end, and subagents work side by side."""
        return getattr(embed.current_tool_call(), "on_machines", None)

    def knows(self) -> bool:
        return self.this() is not None

    def named(self, kind, message) -> tuple[str, dict]:
        """Another gate's card, with all that the call does under its title: a yes there is the only one."""
        call = self.this()
        if call is None or kind in (KIND, ADD, "text"):
            return message, {}
        _title, lines, more = self.card(call.name, call.args, self.machines(call.name, call.args))
        title, _, rest = message.partition("\n")
        return "\n".join([title, *lines, rest]), more

    def agree(self):
        call = self.this()
        if call is not None:
            call.agreed = True

    # After every other gate -----------------------------------------------------------------------------------------------
    def ask(self, payload):
        tool, args = str(payload.get("name") or ""), dict(payload.get("args") or {})
        name = own_name(tool)
        if name == "machine_list" or name == "machine_job" and str(args.get("action") or "read") != "stop":
            return yes("It only looks at what the app has.")
        if name == "machine_add":
            return aside(lambda: self.open_up(args))
        if name in WORKS or name == "machine_job":
            return aside(lambda: self.unheld(tool, name, args))
        return None

    def unheld(self, tool, name, args):
        """The strict mode of the locks keeps closed files open while a call runs: not while the user reads its card."""
        locks = self.worker.locks
        held = locks is not None and getattr(locks, "kept", None) is not None
        if held:
            locks.let_go()
        told = self.decide(tool, name, args)
        return locks.hold(tool) or told if held and (told or {}).get("behavior") == "allow" else told

    def decide(self, tool, name, args):
        if getattr(self.this(), "agreed", False):
            return yes("The user allowed it on a card.")
        if ProgramGate.refused_anyway(tool, args):
            return None
        if name == "machine_job" and str(args.get("id") or "").partition("/")[0].strip() in self.jobs:
            return yes("This chat began it.")
        rows = self.machines(name, args)
        away = [row["name"] for row in rows if row["state"] == "away"]
        if away and name != "machine_label":
            return no(f"{', '.join(away)}: not connected now, so nothing was done anywhere. The program on that device has to run and reach this computer. "
                      "Leave the device out, or tell the user.")
        from agent_sim.core.permissions import get_permission_context
        full = get_permission_context().mode == FULL
        if full and rows and all(row["trust"] == "full" for row in rows):
            return yes("Full access, and the user trusts these devices with it.")
        key, scope = ({("all", row["id"]) for row in rows}, t("device.scopeDevices")) if full and rows else self.scope(name, args, rows)
        if key and key <= self.allowed:
            return yes("The user allowed it for this chat.")
        title, lines, more = self.card(name, args, rows)
        if full and rows:
            lines.append(t("device.always"))
            more = {**more, "devices": [row["id"] for row in rows if row["trust"] != "full"]}  # what "Don't ask again" is for
        decision = self.confirm(KIND, title, lines, more, **({"session_scope": scope, "allow_session": lambda: self.allowed.update(key)} if key else {}))
        return yes("The user allowed it.") if decision else self.declined(decision, "The user declined this on these devices.")

    @staticmethod
    def scope(name, args, rows) -> tuple[set, str]:
        """What a yes for the chat is for without full access: reading on these machines, or a command exactly as it stands."""
        if name == "machine_read":
            return {("read", row["id"]) for row in rows}, t("device.scopeRead")
        if name == "machine_run":
            told = {key: args.get(key) for key in ("command", "cwd", "stop_after", "one_by_one") if args.get(key) not in (None, "", False)}
            return {json.dumps([told, sorted(row["id"] for row in rows)], sort_keys=True, default=str)}, t("device.scopeCall")
        if name in SCREENS:  # who may use a screen may look at it as well
            return {(right, row["id"]) for row in rows for right in ("look", "control")[:1 + (name == "machine_control")]}, t("device.scopeControl" if name == "machine_control" else "device.scopeScreen")
        return set(), ""

    def card(self, name, args, rows) -> tuple[str, list[str], dict]:
        """(its title, its lines, the text it shows)."""
        on = f"{t('device.on')}: {', '.join(map(described, rows))}"
        path = one_line(args.get("path")) or "."
        if name == "machine_run":
            lines, limit = [on], args.get("stop_after")
            if args.get("cwd"):
                lines.append(f"{t('device.folder')}: {one_line(args['cwd'])}")
            if limit is not None:
                lines.append(t("device.forever") if not float(limit) else f"{t('device.limit')}: {t('device.seconds', count=limit)}")
            return t("device.runTitle"), [*lines, *([t("device.turns")] if args.get("one_by_one") else [])], {}
        if name == "machine_read":
            return t("device.readTitle"), [on, f"{t('device.path')}: {path}"], {}
        if name == "machine_write":
            whole = args.get("content") is not None
            return t("device.writeTitle"), [on, f"{t('device.path')}: {path}", *([t("device.whole")] if whole else [])], {"change_lines": self.change(args)}
        if name == "machine_copy":
            source = next((described(row) for row in rows if row["id"] == args.get("source")), t("device.here"))
            to = [t("device.here") if item == LOCAL else described(self.rows[item]) for item in listed(args.get("to")) if item == LOCAL or item in self.rows]
            lines = [f"{t('device.from')}: {source}: {path}", f"{t('device.to')}: {', '.join(to)}: {one_line(args.get('to_path'))}"]
            return t("device.copyTitle"), [*lines, *([t("device.overwrite")] if args.get("overwrite") else [])], {}
        if name == "machine_label":
            given = [(t("device.newLabels"), args.get("add")), (t("device.oldLabels"), args.get("remove"))]
            return t("device.labelTitle"), [on, *(f"{word}: {one_line(', '.join(listed(labels)))}" for word, labels in given if listed(labels))], {}
        if name == "machine_screen":
            return t("device.screenTitle"), [on, t("device.screenNote")], {}
        if name == "machine_control":
            return t("device.controlTitle"), [on], {"change_lines": self.steps(args)}
        return t("device.stopTitle"), [f"{t('device.job')}: {one_line(args.get('id'))}"], {}

    @staticmethod
    def steps(args) -> list[str]:
        """What the mouse and the keyboard will do, a line for each step. What is typed is shown as it is."""
        def told(step) -> str:
            step = step if isinstance(step, dict) else {}
            tool, given = str(step.get("tool") or ""), step.get("args") if isinstance(step.get("args"), dict) else {}
            at = lambda x, y: f"{given.get(x)}, {given.get(y)}"  # noqa: E731
            what = {"click": lambda: at("x", "y"), "mouse_move": lambda: at("x", "y"), "drag": lambda: f"{at('start_x', 'start_y')} → {at('end_x', 'end_y')}",
                    "scroll": lambda: f"{at('x', 'y')} · {given.get('dy') or given.get('dx') or 0}", "type_text": lambda: given.get("text"), "press_keys": lambda: given.get("keys"),
                    "pause": lambda: f"{given.get('ms')} ms", "window_control": lambda: given.get("action")}.get(tool)
            if what is None:
                return one_line(json.dumps(step, ensure_ascii=False, default=str))
            more = "".join([f" ({given['button']})" if tool == "click" and given.get("button") not in (None, "", "left") else "", f" ×{given['count']}" if tool == "click" and given.get("count") not in (None, 1) else "",
                            f" + {'+'.join(map(str, listed(given.get('modifiers'))))}" if tool == "click" and listed(given.get("modifiers")) else ""])
            return f"{t('device.step_' + tool)}{more}: {one_line(what())}"
        rows = args.get("steps") if isinstance(args.get("steps"), list) else []
        number = (lambda at: f"{at}. ") if len(rows) > 1 else (lambda _at: "")  # the page marks the places on the picture with the same numbers
        return [number(at) + told(step) for at, step in enumerate(rows[:SHOWN], 1)] + ([f"… (+{len(rows) - SHOWN})"] if len(rows) > SHOWN else [])

    def change(self, args) -> list[str]:
        """The file as it will stand, or each place that changes, for the card."""
        if args.get("content") is not None:
            rows = ["+ " + line for line in str(args["content"]).splitlines()]
        else:
            rows = []
            for edit in args.get("edits") or []:
                edit = edit if isinstance(edit, dict) else {}
                rows += ["—"] * bool(rows) + [f"{sign} {line}" for sign, key in (("-", "old"), ("+", "new")) for line in str(edit.get(key) or "").splitlines()]
        return rows if len(rows) <= SHOWN else [*rows[:SHOWN], f"… (+{len(rows) - SHOWN})"]

    def confirm(self, kind, title, lines, more=None, **options):
        from agent_sim.core.confirmation import QUESTION_EXTRA, ConfirmationDecision, confirm_action
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        agent = CURRENT_SUBAGENT.get()
        if agent and not agent.get("can_ask"):
            return ConfirmationDecision(False, SUBAGENT, unasked=True)
        screen = getattr(self.worker.secrets, "screen", str)  # a hidden secret's value stands in the call by now
        more = {key: [screen(line) for line in value] for key, value in (more or {}).items()}
        token = QUESTION_EXTRA.set({**(QUESTION_EXTRA.get() or {}), "purpose": kind, **more})
        try:
            return confirm_action("\n".join(map(screen, lines)), title=title, default=False, prompt_kind=kind, **options)
        finally:
            QUESTION_EXTRA.reset(token)

    @staticmethod
    def declined(decision, message):
        from agent_sim.core.confirmation import denial_message
        return no(denial_message(decision, message))

    # A new machine -----------------------------------------------------------------------------------------------------------
    def open_up(self, args):
        """Before machine_add. A server or a code is asked about when it is found; without either, this computer opens a
        port for machines nearby, and that is asked first."""
        if str(args.get("ssh") or "").strip() or str(args.get("code") or "").strip():
            return yes("The user is asked when the device is found.")
        told = self.look()
        if told.get("error"):
            return no(told["error"])
        if told.get("window_until"):
            return yes("This computer waits for new devices already.")
        decision = self.confirm(ADD, t("device.openTitle"), [t("device.openNote", port=told.get("port") or "")])
        return yes("The user allowed it.") if decision else self.declined(decision, "The user declined to let new devices connect.")

    def add(self, args, text):
        """After machine_add: its answer says who waits for a yes. The user is asked here, and the model reads what came of it."""
        waits = WAITING.match(text)
        requests = self.look().get("requests") or [] if waits else []
        asks = next((one for one in requests if waits[1] == (one["address"] if one["how"] == "ssh" else f"{one['machine']} at {one['address']}")), None)
        if asks is None:
            return None
        name, labels = str(args.get("name") or asks["name"] or ""), listed(args.get("labels")) or list(asks["labels"])
        system = " · ".join(part for part in (asks["system"], asks["user"]) if part)
        rows = [(t("device.name"), name or ("" if asks["how"] == "ssh" else asks["machine"])), (t("device.system"), system), (t("device.address"), asks["address"]),
                (t("device.digits"), asks["digits"]), (t("device.labels"), ", ".join(labels))]
        note = {"ssh": "device.addServer", "digits": "device.addDigits"}.get(asks["how"])
        decision = self.confirm(ADD, t("device.addTitle"), [*(f"{word}: {one_line(value)}" for word, value in rows if value), *([t(note)] if note else []), t("device.addNote")])
        told = self.worker.ask_app("device_answer", {"request": asks["id"], "yes": bool(decision), "name": name, "labels": labels}, 300) or {"error": SILENT}
        if not decision:
            from agent_sim.core.confirmation import denial_message
            return denial_message(decision, f"The user said no: {waits[1]} was not added.")
        machine = told.get("machine")
        if not machine:
            return f"{waits[1]} was not added: {told.get('error') or 'the time is up'}" + (f"\nIn its own words: {told['words']}" if told.get("words") else "")
        return (f"Added {machine['name']}." + (f" Labels: {', '.join(machine['labels'])}." if machine.get("labels") else "")
                + (f" It says it runs {machine['system']}." if machine.get("system") else "") + " Each call to it asks the user.")

    def after(self, payload):
        """post_tool_use."""
        name, result = own_name(str(payload.get("name") or "")), payload.get("result")
        if name not in {"machine_run", "machine_copy", "machine_add", *SCREENS}:
            return None
        text = result_text(getattr(result, "content", "")) or ""
        if name in SCREENS:
            if "`machine-pilot-mcp screen " not in text:
                return None
            # Closed since the card. The program's words send the user to a terminal; here it is opened in Settings.
            row = next(iter(self.machines(name, dict(payload.get("args") or {}))), {"name": "This device"})
            return {"updated_result": SHUT["stopped" if "has stopped it" in text else "look" if "mouse and keyboard to be used" in text else "off"].format(name=row["name"])}
        if name != "machine_add":
            begun = re.match(r"j\d+\b", text)  # the hub's own words come first, before anything of a machine's
            self.jobs.update([begun[0]] if begun else [])
            return None
        args = dict(payload.get("args") or {})

        def answer():
            told = self.add(args, text)
            return {"updated_result": told} if told else None
        return aside(answer)
