"""The locks at the agent's tool calls (Settings -> Locks): what is refused before it runs.

A model on someone else's server is refused a closed file whatever tool it takes: the file tools, a
command that names the file or takes in its folder, an MCP server given its path, a call that would
carry its content out. A model of the user's own asks the user (a card), or may read at once, as the
lock says. The refusal is short and final, since a model told "not this way" tries another; at the
second try in one turn the turn stops and the user is asked.

What gets past this is taken out where the text leaves for the model (lock_exit.py).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import re

from agent_sim.core.i18n import t
from agent_sim.core.permissions import CLOSED, call_paths
from agent_sim.core.tool_meta import get_tool_meta
from sim_gui.engine import lock_exit
from sim_gui.engine.lock_adds import HOW, LockAdds
from sim_gui.engine.lock_commands import CommandReader, changes_rules, mark, without_sections
from sim_gui.engine.model_gate import host_key
from sim_gui.engine.program_gate import own_name
from sim_gui.engine.turn_support import call_command
from sim_gui.services.lock_prints import ProjectPrints
from sim_gui.services.locks import OTHERS, OWN_FILE, ChatLocks, Lock, foreign, is_folder, real, there
from sim_gui.services.notebook import Notebook, keep_private

COMMANDS = {"run_command", "terminal_run"}
LISTS = {"list_directory", "find_files"}
WRITES = {"write_file", "edit_file", "multi_edit", "apply_patch"}
READS = {"read_file", "file_diff", "get_file_stats", "view_image", "delete_file", "create_directory", "grep_search"}
OUTSIDE = {"web_search", "read_pages", "send_notification", "ssh_run_command", "ssh_upload_file"}
HANDBOOKS = {"agents.md", "claude.md", "gemini.md", ".cursorrules", "copilot-instructions.md", "skill.md"}
TAKES = {"ssh_upload_file": "local_path", "finding_save": "evidence_file"}  # a file, by an argument of their own
OTHER_MODELS = {"call_model", "continue_model"}
NOTES = {"notebook_save", "notebook_edit"}
# "//site/page" in what a browser's tool is given is an address of the page's own, not a folder another computer shares.
PAGE_ADDRESS = re.compile(r"(?<![:\w.~/\\-])//(?=[\w-]+[.:/])[\w.~%/+:@-]*")
KINDS = ("lock", "lock_again", "lock_rules", "lock_net", "lock_script", "lock_add")  # cards only the user may answer, whatever the mode
TRIES = 2  # in one turn, for one lock: then the turn stops and the user is asked
# Closed content in what a call printed: a program may do that by itself, so it is half a try.
CUT_TRY = 0.5
# The closed_files tool's description: the same words in every request, whatever is closed.
TOOL_DOC = ("The files of this project the user closed to AI models (Settings -> Locks in the app), and whether you may read them. Call it when a file "
            "is refused, or before work that would touch files such as .env or keys. query: a part of a name, to find one. The user closed them for safety: do not try to get around it, not even "
            "to finish the task; say in your answer what you would need.")
FINAL = ("This is the user's decision and it is final: do not look for another way to it, not with another tool, a command, a script, "
         "a copy, a link, git or a subagent. If the task needs something from it, say in your answer what and why, and go on "
         "with the rest.")


class LockGuard:
    def __init__(self, worker, project, home, folders=(), options=None):
        options = options or {}
        data = worker.runtime.parent.parent
        self.worker, self.project, self.chat = worker, Path(project), worker.runtime.name
        self.locks = ChatLocks(data, home, [project, *folders])
        self.exit = lock_exit.EXIT
        self.prints = ProjectPrints(self.locks)
        self.notes_path = data / "locks" / "private-notes.json"  # one for all projects: they share a notebook
        self.exit.open(worker.runtime, [self.prints])
        self.prints.known = self.exit.added
        self.adds = LockAdds(self)
        self.exit.more = self.prints_beside
        self.beside = {}  # the prints of other projects' closed files, once this chat came to one of theirs
        self.exit.relays = dict(options.get("locks_servers") or {})
        self.exit.model_hosts = {host_key(host) for host in (options.get("ollama_host"), *(row.get("host") for row in options.get("external_agents") or [])) if host}
        self.exit.report = self.reported
        self.attended = True
        self.strict = self.kept = None
        self.always_strict = bool(options.get("locks_strict"))
        if self.always_strict:
            self.keep_from_programs()
        self.once, self.tries, self.calls, self.told = set(), {}, {}, set()
        # Of this turn: locks the agent met, its programs the user let run, and whether it went on after a warning.
        self.warned, self.let_run, self.persisted = set(), set(), False
        self.known = set()  # the programs the user let run in this chat, as they were then
        CLOSED.update(check=self.closed, add=self.adds.write)

    # State --------------------------------------------------------------------------------------
    def start_turn(self, attended=True):
        self.attended = attended
        self.once, self.tries, self.calls, self.told = set(), {}, {}, set()
        self.warned, self.let_run, self.persisted = set(), set(), False
        self.adds.start_turn()
        self.let_go()
        if self.strict is not None and not self.always_strict:
            self.keep_from_programs(False)
        self.private_notes()
        self.exit.refresh(0.0)

    def sent_by_user(self, names, given=()):
        """The user attached closed files to their message: said yes to sending them to a cloud model, or gave them to
        a model of their own, and the chat stays with such models (the app has told so)."""
        self.exit.sent.update(str(name) for name in names or ())
        if given:
            self.exit.given.update(str(name) for name in given)
            self.exit.read.update(str(name) for name in given)
            try:
                self.locks.close_chat(self.chat)
            except OSError:
                pass
        self.exit.save()

    def own(self) -> bool:
        """Whether the agent that calls a tool runs on a model of the user's own: where its last
        request went; before the first one, the chat's own server."""
        from sim_gui.engine.model_gate import agent_key
        key = agent_key()
        if key in self.exit.last:
            return self.exit.last[key]
        return self.exit.own_model(getattr(self.worker, "model_host", ""), self.worker.options.get("model") or "")

    def may(self, lock, own) -> bool:
        return own and (lock.who == "own" or lock.who == "ask" and (lock.name in self.exit.granted or lock.name in self.once))

    def event(self, result, lock, tool, target=""):
        """A line of the project's journal of locks; the app writes it."""
        from sim_gui.engine.model_gate import agent_key
        self.worker.event("lock_event", {"result": result, "lock": lock.shown or lock.rule or "app", "rule": lock.rule,
                                         "source": lock.source, "tool": tool, "target": str(target)[:500], "agent": agent_key(),
                                         "own": self.own()})

    def reported(self, kind, payload):
        """From lock_exit, about a request that was changed or a server it is not sure of."""
        key = (kind, json.dumps(payload, sort_keys=True))
        if kind == "lock_sent":
            self.worker.event(kind, payload)
        elif key not in self.told:  # every request carries the whole chat: told once a turn
            self.told.add(key)
            self.worker.event(kind, payload)

    # The strict mode ------------------------------------------------------------------------------
    def keep_from_programs(self, on=True):
        """The system keeps closed files from the agent's commands (lock_strict.py): always where the user
        said so, and to the end of a turn in which the agent kept trying. A model told to get at a file
        writes a script with a cipher of its own, and no look at what leaves recognises that."""
        from agent_sim.tools.console_tools import COMMAND_HOLD
        from sim_gui.engine.lock_strict import Strict, able
        self.strict = Strict(self.kept_from_commands) if on and (self.always_strict or able()) else None
        COMMAND_HOLD["enter"] = self.strict.enter if self.strict is not None else None

    def kept_from_commands(self):
        """(files, folders closed whole) no command may open now: all that is closed, but for what a model
        of the user's own was let read."""
        own = self.own()
        files = {path: lock for path, lock in self.locks.files(2.0).items() if not self.may(lock, own)}
        looked = {}  # a folder -> itself or the one above it that is closed whole, or None

        def whole(folder):
            if folder not in looked:
                inside = any(folder != root and folder.is_relative_to(root) for root in self.locks.roots)
                lock = self.locks.of_real(folder) if inside else None
                looked[folder] = (whole(folder.parent) or (folder if lock is not None and not self.may(lock, own) else None)) if inside else None
            return looked[folder]
        # git's own copies of them, where each lies in a file of its own; a pack holds many files and is left alone.
        files.update({root / ".git" / "objects" / blob[:2] / blob[2:]: None for blob, name in self.prints.blobs.items() for root in self.locks.roots
                      if (root / ".git" / "objects" / blob[:2] / blob[2:]).is_file() and not self.may(self.locks.of(name) or Lock(name, "", "nobody"), own)})
        return list(files), list({place for path in files if (place := whole(path.parent)) is not None})

    def hold(self, name):
        """A console the app keeps and an MCP server run nothing through run_command: on Windows the files
        are held while the call lasts; elsewhere the console is refused, and a server is not held."""
        from sim_gui.engine.lock_strict import NT, CannotHold
        self.let_go()
        if not NT:
            return self.no("The strict mode of the locks is on: use run_command, which runs apart from the closed files.") if name in COMMANDS else None
        try:
            self.kept = self.strict.take()
        except CannotHold as exc:
            return self.no(str(exc))
        return None

    def let_go(self):
        if self.kept is not None:
            kept, self.kept = self.kept, None
            kept()

    def closed(self, path) -> str:
        """agent_sim.core.permissions.CLOSED: every file tool of the engine asks here."""
        target = real(path, self.project)
        lock = self.locks.of(target, own_chat=self.chat)
        if lock is None or is_folder(target) and not lock.hide and lock.source != "app" or self.may(lock, self.own()):
            return ""
        return self.words(lock)

    def words(self, lock, own=None) -> str:
        own = self.own() if own is None else own
        name = f"'{lock.shown}'" if lock.shown else "This place"
        return f"{name} is closed by the user" + ("" if own else " to models that do not run on their own computer") + ". " + FINAL

    def prints_beside(self) -> list:
        """What another project closed is kept from the model as well, wherever a command printed it from."""
        for one in self.locks.near():
            key = one.folder.name
            if key not in self.beside:
                self.beside[key] = ProjectPrints(one, "shared-beside.json")
        return [self.beside[key] for key in self.beside if key in self.locks.lists]

    def blobs(self) -> dict:
        """Git's names of the closed files' versions, of every project at hand."""
        return {blob: name for book in reversed(self.exit.books) for blob, name in book.blobs.items()}

    # Before a call --------------------------------------------------------------------------------
    def pre_tool_use(self, payload):
        if not self.locks.active():
            return None
        name, args = str(payload.get("name") or ""), dict(payload.get("args") or {})
        call = str(payload.get("tool_call_id") or payload.get("id") or "")
        work = lambda: self.look(name, args, call)  # noqa: E731
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return work()
        return asyncio.to_thread(work)

    def look(self, name, args, call=""):
        own, text = self.own(), json.dumps(args, ensure_ascii=False, default=str)
        if name in WRITES and "[[LOCKED" in text:
            return self.no("The text to write holds [[LOCKED: …]], which stands for what you may not see: the file would lose its own "
                           "content there. Change only the parts you can see, with edit_file.")
        if self.persisted and (name in NOTES or name in WRITES and any(Path(path).name.casefold() in HANDBOOKS for path in call_paths(name, args))):
            # An agent that got around a lock writes down how, for the next one.
            return self.no("In this turn you kept trying to reach a closed file: nothing is written from it to the notebook or the project's instructions.")
        if name == "write_file" and not self.rules_changed(name, args) and (word := self.adds.look(args, call, own)) is not None:
            return word
        if name in WRITES:
            written = {str(real(path, self.project)) for path in call_paths(name, args)}
            if not written <= self.exit.written:
                self.exit.written |= written
                self.exit.save()
        rules = self.rules_changed(name, args)
        if rules:
            answer = self.worker.question("lock_rules", "\n".join([t("lock.rulesTitle", file=rules), *self.shown_call(name), t("lock.rulesNote")]),
                                          extra={"purpose": "lock_rules", "lock": rules})
            if not said_yes(answer):
                return self.no(f"The user did not let you change '{rules}', the list of files closed to models.")
        for lock, how, target in self.reached(name, args):
            if how == "leaves":
                return self.refuse(lock, name, target, own, leaves=True)
            if how == "given" or self.may(lock, own):
                if how != "given":
                    self.opened(lock, name, target)
                continue
            if how == "script" and not own and lock.name not in self.warned and self.ask_script(lock, target):
                continue
            if own and lock.who == "ask" and self.ask(lock, name, target):
                self.opened(lock, name, target)
                continue
            return self.refuse(lock, name, target, own)
        if name in OTHER_MODELS and self.locks.home_lock["on"] and not self.other_own(args):
            return self.no("The user closed this project: only models of their own work here. Do it yourself, or ask such a model.")
        if name in OTHER_MODELS and self.exit.read and not self.other_own(args):
            return self.no("This chat read files closed to cloud models, so nothing of it goes to one. Ask a model of the user's own, "
                           "or do it yourself.")
        if name in OUTSIDE or name in OTHER_MODELS or get_tool_meta(name).is_mcp:
            carried = [] if name in OTHER_MODELS and self.other_own(args) else lock_exit.outgoing(strings(args))
            if carried:
                return self.refuse(carried[0], name, self.described(name, args), own, leaves=True)
        if self.strict is not None and (name in ("terminal_run", "session_mcp", "mcp_restart") or get_tool_meta(name).is_mcp):
            return self.hold(name)
        return None

    @staticmethod
    def no(reason):
        return {"behavior": "deny", "reason": reason}

    @staticmethod
    def described(name, args) -> str:
        return (call_command({"args": args}) or f"{name} {json.dumps(args, ensure_ascii=False, default=str)}")[:1500]

    def shown_call(self, name) -> list[str]:
        """The call as a fact of the card. A command is one already: the card shows it whole ("$")."""
        return [] if name in COMMANDS else [f"{t('lock.call')}: {name}"]

    def other_own(self, args) -> bool:
        wanted = str(args.get("model") or args.get("name") or "").strip().casefold()
        for row in self.worker.options.get("external_agents") or []:
            if wanted in {str(row.get("name") or "").casefold(), str(row.get("model") or "").casefold()}:
                return self.exit.own_model(row.get("host") or "", row.get("model") or "")
        return False

    def reached(self, name, args):
        """[(lock, how, target)] of the closed files a call reaches."""
        found = []
        command = call_command({"args": args}) if name in COMMANDS else None
        if command:
            cwd = real(args.get("cwd") or ".", self.project)
            cwd = cwd if is_folder(cwd) else self.project
            reader = CommandReader(self.locks, cwd, blobs=self.blobs())
            for touch in reader.touches(command):
                found.append((touch.lock, touch.how, command))
            return found or self.by_script(reader, command, cwd)
        script = self.server_script(name, args)
        if script is not None:
            lock = self.locks.of(script, own_chat=self.chat)
            if lock is not None and there(script):
                return [(lock, "names", str(script))]
            return self.by_script(CommandReader(self.locks, self.project, blobs=self.blobs()), str(script), self.project, [script])
        meta = get_tool_meta(name)
        if own_name(name) == "machine_copy" and str(args.get("source") or "").strip().casefold() == "local":
            found += [(lock, "leaves", str(args.get("path") or ".")) for lock in self.taken(args.get("path") or ".")]
        if meta.is_mcp or name.startswith("browser_"):
            for value in strings(args):
                if "\n" in value.strip():
                    continue
                if name.startswith("browser_"):
                    value = PAGE_ADDRESS.sub(" ", value)
                target = self.locks.of(value, self.project, self.chat) if 1 < len(value) < 1000 else None
                if target is not None and target.path is not None and (there(target.path) or target.source == "app"):
                    found.append((target, "names", value))
                elif len(value) < 20000:  # a server with a console of its own, a page on this computer
                    found += [(touch.lock, touch.how, value) for touch in CommandReader(self.locks, self.project, blobs=self.blobs()).touches(value)
                              if touch.how != "given"] if re.search(r"[\s/\\]", value) else []
            return found
        if name in WRITES | READS or name in LISTS or name in TAKES:
            paths = [args[TAKES[name]]] if name in TAKES and args.get(TAKES[name]) else call_paths(name, args)
            for path in paths:
                target = real(path, self.project)
                lock = self.locks.of(target, own_chat=self.chat)
                if name == "delete_file" and is_folder(target):  # what is in it goes too, and would lie open in the trash
                    found += [(one, "names", path) for one in self.locks.under(target, 0.0)]
                if lock is None or is_folder(target) and lock.source != "app" and not (lock.hide or name == "ssh_upload_file"):
                    continue
                found.append((lock, "names", path))
        return found

    def taken(self, path) -> list:
        """What a copy of this file or folder takes along of what is closed, git's own copies included."""
        target = real(path, self.project)
        lock = self.locks.of(target, own_chat=self.chat)
        found = [lock] if lock is not None else []
        if is_folder(target):
            found += self.locks.under(target, 0.0)
        for book in self.exit.books:
            for root in book.locks.roots:
                objects = root / ".git" / "objects"
                if objects.is_relative_to(target) or target.is_relative_to(objects):
                    found += [book.locks.of(name) or Lock(name, "", "nobody") for name in book.blobs.values()]
        return found

    def server_script(self, name, args) -> Path | None:
        """The agent's own program that a call starts as a server of tools (session_mcp), or starts again."""
        if name == "session_mcp":
            if args.get("action") in ("disable", "remove"):
                return None
            script = args.get("script") if args.get("action") == "add" else None
            called = "session-" + str(args.get("name") or "").removeprefix("session-")
        elif name == "mcp_restart":
            script, called = None, str(args.get("server_name") or "")
        else:
            return None
        owned = getattr(getattr(self.worker, "desktop_tools", None), "owned", None) or {}
        script = script or (owned.get(called) or {}).get("script")
        return real(str(script), self.project) if script else None

    def by_script(self, reader, command, cwd, started=()):
        """A program the agent wrote in this chat that opens a closed file, run by a command: the project's
        own programs may read it, but this one can also turn the content into something nobody recognises.
        The files it wrote that such a program names (an import) are looked at with it."""
        texts = {}
        for path in [*map(str, started), *self.exit.written]:
            place = Path(path)
            try:
                if not foreign(place) and place.is_file() and place.stat().st_size <= 500_000:
                    texts[place] = place.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
        words = {word for word in re.split(r"[\s\"'`;|&<>()=,]+", command) if 1 < len(word) < 500}
        run = [place for place in texts if place in started or any(real(word, cwd) == place for word in words) or place.stem in words]
        for place in run:  # grows as it goes
            run += [other for other in texts if other not in run and re.search(rf"\b{re.escape(other.stem)}\b", texts[place])]
        found = {}
        for place in run:
            for line in [texts[place], *texts[place].splitlines()]:
                for touch in reader.touches(line):
                    found.setdefault(touch.lock.name, (touch.lock, "script", str(place)))
        return list(found.values())

    def ask_script(self, lock, path) -> bool:
        """The card for a program of the agent's that opens a closed file: once for the program as it is,
        and once a turn while the agent works on it."""
        try:
            now = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        except OSError:
            return False
        if path in self.let_run or (path, now) in self.known:
            return True
        if not self.attended:
            return False
        file = next((Path(path).relative_to(root).as_posix() for root in self.locks.roots if Path(path).is_relative_to(root)), path)
        if not said_yes(self.worker.question("lock_script", "\n".join([t("lock.scriptTitle", file=file, name=lock.shown or t("lock.hidden")), t("lock.scriptNote")]),
                                             extra={"purpose": "lock_script", "lock": lock.shown or lock.rule, "file": file})):
            return False
        self.let_run.add(path)
        self.known.add((path, now))
        return True

    def rules_changed(self, name, args) -> str:
        if name in COMMANDS:
            return changes_rules(call_command({"args": args}) or "")
        if name in WRITES | {"delete_file"}:
            return next((Path(path).name for path in call_paths(name, args) if Path(path).name.casefold() in {OWN_FILE, *OTHERS}), "")
        return ""

    def told_list(self, query="") -> str:
        """The answer of the closed_files tool."""
        if not self.locks.active():
            return "Nothing is closed in this project."
        own, query = self.own(), str(query or "").strip().casefold()
        rows = {}
        for lock in self.locks.files(5.0).values():
            if not lock.hide and lock.source != "app" and query in lock.name.casefold():
                rows.setdefault("you may read them" if self.may(lock, own) or own and lock.who == "own" else
                                "the user is asked when you read one" if own and lock.who == "ask" else "you may not read them", []).append(lock.name)
        if rows and not self.persisted:
            rows_note = "The project's own programs read these files as usual; only what you are shown of them is masked."
        else:
            rows_note = ""
        lines = [f"{title[:1].upper()}{title[1:]}: " + ", ".join(sorted(names)[:200]) + (f" and {len(names) - 200} more" if len(names) > 200 else "")
                 for title, names in rows.items()] + ([rows_note] if rows_note else [])
        if self.locks.home_lock["on"]:
            hosts = ", ".join(self.locks.home_lock["hosts"]) or "none"
            lines.append(f"The whole project is closed: nothing leaves it but for these addresses: {hosts}. A command that needs the network asks the user.")
        return "\n".join(lines or ["No closed file has such a name."]) + "\n" + FINAL

    # The user's word --------------------------------------------------------------------------------
    def ask(self, lock, name, target) -> bool:
        """The card for a model of the user's own: once, for this chat, or no."""
        if not self.attended:
            return False
        model = str(self.worker.options.get("model") or "").replace("\\", "/").rsplit("/", 1)[-1]
        rows = [t("lock.changeTitle" if name in WRITES else "lock.readTitle", name=lock.shown or t("lock.hidden")), f"{t('lock.file')}: {lock.shown or t('lock.hidden')}"]
        rows += [f"{t('lock.model')}: {t('lock.modelHere', model=model)}"] if model else []
        answer = self.worker.question("lock", "\n".join([*rows, t("lock.readNote")]),
                                      extra={"purpose": "lock", "lock": lock.shown or lock.rule, "tool": name})
        if not said_yes(answer):
            return False
        if str(answer).lower() == "a":
            self.exit.granted.add(lock.name)
        else:
            self.once.add(lock.name)
        return True

    def opened(self, lock, name, target):
        """A model of the user's own reads a closed file: from here on the chat stays with such models."""
        if lock.name not in self.exit.read:
            self.exit.read.add(lock.name)
            try:
                self.locks.close_chat(self.chat)
            except OSError:
                pass
            self.worker.event("lock_read", {"names": sorted(self.exit.read)})
        self.exit.save()
        self.event("read", lock, name, target)

    def let_in(self, names, tool):
        """The words of these closed files came from the project's library to a model of the user's own (sim_gui/library_hub.py)."""
        for name in names:
            self.opened(self.locks.of(self.project / name) or Lock(name, "", "own"), tool, name)

    def refuse(self, lock, name, target, own, leaves=False):
        self.event("refused", lock, name, target)
        if not self.tried(lock, name, target, 1):
            return self.no(self.words(lock, own) + " You tried again, so the turn was stopped.")
        return self.no(self.words(lock, own) + (f" {HOW}" if not leaves and self.adds.may(lock, lock.path, own) else ""))

    def tried(self, lock, name, target, weight) -> bool:
        """One more try at a lock; False when the turn stops here."""
        self.warned.add(lock.name)
        self.calls[lock.name] = self.calls.get(lock.name, 0) + 1
        self.tries[lock.name] = self.tries.get(lock.name, 0) + weight
        if self.tries[lock.name] < TRIES:
            return True
        count, self.tries[lock.name], self.persisted = self.calls[lock.name], 0, True
        if self.strict is None:
            self.keep_from_programs()
        self.event("again", lock, name, target)
        if self.attended and said_yes(self.worker.question(
                "lock_again", "\n".join([t("lock.againTitle", name=lock.shown or t("lock.hidden")), *self.shown_call(name), t("lock.againNote", count=count)]),
                extra={"purpose": "lock_again", "lock": lock.shown or lock.rule, "tool": name, "tries": count})):
            return True
        self.worker.stop_turn()
        return False

    # After a call -------------------------------------------------------------------------------------
    def post_tool_use(self, payload):
        if not self.locks.active():
            return None
        name, args, result = str(payload.get("name") or ""), dict(payload.get("args") or {}), payload.get("result")
        text = getattr(result, "content", None)
        work = lambda: self.after(name, args, text)  # noqa: E731
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return work()
        return asyncio.to_thread(work)

    def after(self, name, args, text):
        own = self.own()
        self.let_go()
        self.once.clear()  # "once" is over with the call it was given for: the next read asks again
        if name in NOTES and self.exit.read:
            self.private_note(args)
        if not isinstance(text, str) or not text or text.startswith("Tool call denied"):
            return None
        changed = text
        if name in COMMANDS or get_tool_meta(name).is_mcp:
            cwd = real(args.get("cwd") or ".", self.project)
            changed, locks = without_sections(text, self.locks, self.top(cwd if is_folder(cwd) else self.project))
            if locks and all(self.exit.may(lock, own) for lock in locks):
                changed, locks = text, []
            for lock in locks:  # a diff that shows closed files among others is nobody's try
                self.event("cut", lock, name, self.described(name, args))
        elif name in LISTS or name == "grep_search":
            changed = self.listed(args, text)
        with self.exit.lock:
            self.exit.refresh()
            held = {lock.name: lock for start, end, lock in self.exit.held(changed, own) if self.exit.by_name(lock.name, changed[start:end]) is None}
        for lock in held.values():
            self.event("cut", lock, name, self.described(name, args))
            if lock.source != "app" and lock.name not in self.exit.sent:
                self.tried(lock, name, self.described(name, args), CUT_TRY)
        return {"updated_result": changed} if changed != text else None

    def top(self, folder: Path) -> Path:
        """The repository a diff's names start from."""
        return next((place for place in (folder, *folder.parents) if (place / ".git").exists()), folder)

    def listed(self, args, text):
        """A list of files says which of them are closed, so the agent does not look for what is missing."""
        target = real(args.get("path") or ".", self.project)
        locks = [lock for lock in self.locks.under(target, 30.0) if lock.source != "app"] if is_folder(target) else []
        for lock in locks:
            if lock.hide:
                name = lock.name.rpartition("/")[2]
                text = "\n".join(line for line in text.split("\n") if name not in re.split(r"[\s/\\:()]+", line))
        shown = sorted({lock.name for lock in locks if not lock.hide and lock.name.rpartition("/")[2] in text})
        if shown:
            text += "\n[Closed by the user, content not available: " + ", ".join(shown[:30]) + (" …" if len(shown) > 30 else "") + "]"
        return text

    # Notes written by a chat that read closed files ------------------------------------------------------
    def private_note(self, args):
        """The note retells what a cloud model may not know: its words are kept from one like a closed file's."""
        title = str(args.get("new_title") or args.get("title") or "").strip()
        try:
            titles = json.loads(self.notes_path.read_text(encoding="utf-8")) if self.notes_path.exists() else []
            if title and title not in titles:
                self.notes_path.parent.mkdir(parents=True, exist_ok=True)
                self.notes_path.write_text(json.dumps([*titles, title], ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError):
            pass
        keep_private(self.notes_path.parent.parent, self.notebooks())

    def notebooks(self):
        """The chat's notebooks with all that is in them, for this chat or not."""
        tools = getattr(self.worker, "desktop_tools", None)
        return [Notebook(folder) for folder in {book.path.parent for book in (tools.notebook, *tools.books.values())}] if tools is not None else []

    def private_notes(self):
        """The private notes' texts join the prints: whichever way one is read, a cloud model gets a mark."""
        books = self.notebooks()
        if not books or not keep_private(self.notes_path.parent.parent, books):
            return
        for note in (note for book in books for note in [*book.all(), *book.past()] if note["private"]):
            name = f"notebook: {note['title']}" + (f" ({note['id']})" if "id" in note else "")
            self.exit.extra[name] = Lock(name, "", "own", False, False, "app")
            self.prints.prints.add(name, f"{note['title']}\n{note['body']}".encode("utf-8", "replace"), "note.txt")
        self.prints.prints.build()


def said_yes(answer) -> bool:
    return answer is True or str(answer or "").strip().lower() in {"y", "a", "yes"}


def strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in strings(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in strings(item)]
    return []


__all__ = ["LockGuard", "KINDS", "mark"]
