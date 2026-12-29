"""One task for a script: workroom run "...". The answer goes to stdout, what the agent does meanwhile to stderr, and the exit code says how it
ended. Whoever sits at the terminal may be asked; when nobody does, nothing is asked and nothing waits: what needs a permission ends it."""
from __future__ import annotations

import base64
import json
import os
import re
import sys

from .asking import Asking, hint
from .keys import Key
from .markdown import Answer
from .paper import Paper
from .piped import GIVEN_UP, SILENT, Piped, somebody_writes
from .steps import EDITS, seen
from .story import WIDEST, Story
from .talk import PIPED, Talk, command
from .text import clean, exact, one_line, wrap

DONE, FAILED, WANTED, LATE, MISUSED = 0, 1, 2, 3, 64
STATUS = {DONE: "done", FAILED: "failed", WANTED: "permission", LATE: "timeout"}
PATIENCE = 15.0  # seconds the agent has to stop in
SPAN = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?", re.I)


def seconds_of(words: str) -> int:
    """90, 90s, 10m, 1h30m; 0: it is no time."""
    found = SPAN.fullmatch(words.strip())
    hours, minutes, seconds = (int(part or 0) for part in found.groups()) if found else (0, 0, 0)
    return hours * 3600 + minutes * 60 + seconds


def allowed_by(allow) -> tuple[list[str], str]:
    """(the patterns, the mode of permissions they ask for): "edits" are changes of the folder's files, "all" is everything."""
    rows = [one.strip() for one in allow if one.strip()]
    mode = "bypassPermissions" if "all" in rows else "acceptEdits" if "edits" in rows else ""
    return [one for one in rows if one not in ("all", "edits")], mode


class Result(Story):
    """The agent's steps; what it has said after the last of them is its answer, which is told apart."""
    result = ""

    def __init__(self, words, project: str = ""):
        super().__init__(words, project)
        self.closing = []

    def answered(self, message: dict, meanwhile: list, whole: bool) -> list:
        blocks, before = message.get("blocks") or [], []
        if message["id"] != self.now and self.result:  # that was not the end yet
            earlier, self.result = self.result, ""
            before = [self.piece("text", lambda room: Answer(room).feed(earlier, whole=True))]
        last = max((number for number, block in enumerate(blocks) if block.get("type") == "tool" and seen(block)), default=-1)
        after = [number for number, block in enumerate(blocks) if number > last and block.get("type") == "content"]
        self.result = "\n\n".join(words for number in after if (words := str(blocks[number].get("text") or "").strip()))
        return before + super().answered({**message, "blocks": [{"type": "cut"} if number in after else block for number, block in enumerate(blocks)]}, meanwhile, whole)

    def advice(self, key: str) -> str:
        return self.words("runDo", command=command("check"))

    def ended(self, message: dict) -> list:
        kept, self.last = self.last, "text"
        self.closing, self.last = super().ended(message), kept
        return []


class Run(Talk):
    steers = False

    def __init__(self, terminal, words, folder: str, data, text: str = "", person: bool = False, allow=(), seconds: int = 0, as_json: bool = False, piped: str = "", out=None, **about):
        """person: somebody sits at the terminal. allow: what the agent may do unasked. piped: what kind of an input is led in (piped.kind)."""
        super().__init__(terminal, words, folder, data, text=text, piped=piped, **about)
        self.person, self.as_json, self.out = person, as_json, out or sys.stdout
        self.allow, self.mode = allowed_by(allow)
        self.story = Result(words, folder)
        if not person:
            self.screen = Paper(terminal.write, look=self.look if about.get("environment") is None and sys.stderr and sys.stderr.isatty() else None)
        self.until = self.clock() + seconds if seconds else None
        self.seconds, self.began_at = seconds, self.clock()
        self.ending = None             # the exit code, once something has ended the task before its end
        self.needed = None             # what a permission was needed for
        self.gone_wrong = ""           # why there is no answer
        self.warned = False
        self.asked = ""                # the question that was seen last

    # The app ------------------------------------------------------------------------------------------------------------------
    def begin(self) -> None:
        if self.piped:
            Piped(self.inbox)
        self.reach()

    def heard(self, kind: str, value) -> None:
        if kind == "piped":
            self.input = value
            if value is None:
                return self.fail(self.words("runTooMuch"))
            return self.go()
        if kind == "unreachable":
            super().heard(kind, value)
            self.gone_wrong, self.ending = " ".join(words for line in self.last_words for words, _style in line).strip(), FAILED
            return None
        if kind == "end":
            return self.stop_with(143)
        if kind == "hangup":
            self.ending, self.over = 129, True  # the agent goes on without this program
            return None
        return super().heard(kind, value)

    def began(self, result, refused) -> None:
        if self.other_version(result, refused, self.began):
            return None
        if refused:
            return self.fail(self.words.said(refused))
        self.settings = result["settings"]
        self.words.follow(self.settings)
        self.chats.rows, self.known = {row["id"]: row for row in result["sessions"]}, True
        self.rights = self.mode or self.settings.get("permission_mode") or "default"
        self.ask("use_folder", folder=self.folder)
        self.where()
        return self.go()

    def go(self) -> None:
        """The task goes to the agent once the app is there and the input has been read."""
        if not self.known or self.input is None or self.sent or self.over:
            return
        if self.fresh():
            return self.fail(self.words("runNoModel", command=command()))
        text, extra = self.first.strip(), self.input
        if not text:
            text, extra = extra.decode("utf-8", "replace").strip(), b""
        if not text:
            self.ending = MISUSED
            return self.fail(self.words("runNoText", command=command('run "..."')))
        files = [{"name": PIPED, "data": base64.b64encode(extra).decode("ascii")}] if extra.strip() else []

        def sent(result, refused):
            self.busy = ""
            if refused:
                return self.fail(self.words.said(refused))
            self.chats.show(result)
            return self.changed()
        self.sent = text
        self.wait(self.words("waitSending"))
        self.ask("send", sent, text=text, permission_mode=self.rights, run={"allow": self.allow, "alone": not self.person}, **({"files": files} if files else {}))

    def gone(self) -> None:
        self.link = None
        self.fail(self.words("runAppGone"))

    def refuse(self, refused) -> None:
        self.fail(self.words.said(refused))

    @property
    def typed(self) -> str:
        return "continue" if self.chats.open else "run"

    def make_way(self) -> None:
        self.fail(self.words("consoleUpdating", command=command(self.typed)))

    def news(self, event: dict) -> None:
        kind, payload = event.get("type"), event.get("payload")
        if kind == "app_gone" and payload == "update":
            return self.make_way()
        if kind == "run_done" and self.chats.open and payload["id"] == self.chats.open["id"]:
            self.ask("get_session", self.finished, id=payload["id"])
        elif kind == "session_gone" and self.chats.open and payload == self.chats.open["id"]:
            self.fail(self.words("chatDeletedElsewhere"))
        elif kind in ("session", "session_delta", "session_summary"):
            what = self.chats.take(event)
            if what == "lost":
                self.open(self.chats.open["id"], again=True)
            elif what == "open":
                self.changed()

    def changed(self) -> None:
        chat = self.chats.open
        if self.ending is None:  # else what goes on is only the stop itself
            self.screen.print(*self.story.go_on(chat))
        question = chat.get("question")
        if (question or {}).get("id", "") == self.asked:
            return
        self.asked, self.asking = (question or {}).get("id", ""), None
        if not question or self.ending is not None:
            return
        if self.person:
            self.asking = Asking(self.words, question, chat.get("project") or self.folder, self.clock(), wanted=self.reason and question.get("purpose") == "deny_reason")
            self.reason = False
        elif question.get("kind") == "text":
            self.note(self.words("runAsked", text=one_line(question.get("message"), 300)))
            self.ask("answer", lambda *_: None, id=chat["id"], question_id=question["id"], value="")
        else:
            self.needs(question)

    # How it ends ------------------------------------------------------------------------------------------------------------------
    def needs(self, question: dict) -> None:
        """Nobody is there to give this permission: what for, and how to give it beforehand."""
        t, asking = self.words, Asking(self.words, question, (self.chats.open or {}).get("project") or self.folder, self.clock())
        what, name, body = asking.about() or asking.title(), str(asking.call.get("name") or ""), asking.body(WIDEST - 2)
        mcp = question.get("mcp") or {}
        never = ""
        if asking.kind != "tool_confirm" and not asking.kind == "confirm":
            allow = []  # a lock, a secret, a place outside of the folder: that is a person's to say
        elif name in ("run_command", "terminal_run"):
            allow = [str(one) for one in asking.call.get("allow") or []]
            never = "" if allow else t("runNoPattern")  # brackets, a redirect: no pattern holds for it, and what opens everything is called so
        elif name in EDITS or name == "create_directory":
            allow = ["edits"]
        else:
            allow = [f"mcp__{mcp['server']}__{mcp['tool']}" if mcp.get("tool") else f"{name}(*)"] if name else []
        self.needed = {"what": what, "text": "\n".join("".join(piece[0] for piece in line if isinstance(piece, tuple)).strip() for line in body).strip(), "allow": allow}
        out = [[], [("! ", "y"), (t("runNeeds", what=what), "")], *([("  ", ""), *line] for line in body[:40])]
        if allow:
            out += wrap([(t("runAllowSo", option=" ".join(f'--allow "{exact(one)}"' if one not in ("all", "edits") else f"--allow {one}" for one in allow)), "")], WIDEST, [("  ", "")], [("  ", "")])
        if never:
            out += wrap([(never, "")], WIDEST, [("  ", "")], [("  ", "")])
        out.append([("  " + t("runGoOn" if allow or never else "runGoOnOnly", command=command("continue")), "")])
        self.screen.print(lambda room: out)
        self.stop_with(WANTED)

    def note(self, words: str) -> None:
        self.screen.print(self.story.piece("note", lambda room: wrap([(words, "d")], room, [("· ", "d")], [("  ", "")])))

    def fail(self, why: str) -> None:
        """There is no answer, and none will come."""
        self.gone_wrong, self.over = why, True
        self.ending = FAILED if self.ending is None else self.ending
        if why:
            self.screen.print(lambda room: wrap([(clean(why), "")], room, [("✗ ", "r")], [("  ", "")]))

    def stop_with(self, code: int) -> None:
        """The agent is stopped; asked for once more, nothing is waited for."""
        if self.ending is not None or not self.chats.open or self.link is None:
            self.ending, self.over = code if self.ending is None else self.ending, True
            return
        self.ending, self.until = code, self.clock() + PATIENCE

        def stopped(result, refused):
            if refused or isinstance(result, dict) and result.get("withdrawn"):
                self.over = True  # it had not begun yet
        self.ask("cancel", stopped, id=self.chats.open["id"])

    def interrupt(self) -> None:
        self.stop_with(130)

    def finished(self, result, refused) -> None:
        """The task is over: the chat as it is now."""
        self.over = True
        if refused:
            return self.fail(self.words.said(refused))
        self.chats.show(result)
        if self.ending is None:
            self.screen.print(*self.story.go_on(result))
        last = next((one for one in reversed(result["messages"]) if one["role"] == "assistant"), {})
        wrong = next((block for block in reversed(last.get("blocks") or []) if block.get("type") == "error"), None)
        if self.ending is None:
            self.ending = FAILED if not last or last.get("interrupted") or last.get("cancelled") else DONE
        if wrong and self.ending == FAILED:
            key = str(wrong.get("key") or "")
            self.gone_wrong = ": ".join(filter(None, (self.words(key) if key and self.words.has(key) else "", one_line(wrong.get("detail") or wrong.get("text"), 600))))
        return None

    def next_at(self) -> float | None:
        moments = [super().next_at(), self.until, self.began_at + SILENT + 0.01 if self.input is None and not self.warned else None,
                   self.began_at + GIVEN_UP if self.input is None else None]
        return min((one for one in moments if one is not None), default=None)

    def draw(self) -> None:
        now = self.clock()
        if self.until and now >= self.until and not self.over:
            self.until = None
            if self.ending is None:
                self.screen.print(lambda room: [[], [("! ", "y"), (self.words("runLate", time=self.words.took(self.seconds)), "")]])
                self.stop_with(LATE)
            else:
                self.over = True
        if self.input is None and now - self.began_at > SILENT and not self.warned:
            self.warned = True
            if self.piped == "socket" or self.piped == "pipe" and not somebody_writes():
                self.note(self.words("runNoInput"))
                self.input = b""
                self.go()
            else:
                self.note(self.words("runWaitsInput", empty="< nul" if os.name == "nt" else "< /dev/null"))
        if self.input is None and now - self.began_at > GIVEN_UP and not self.over:
            self.ending = LATE
            self.fail(self.words("runGaveUp"))
        if self.person:
            super().draw()
        self.drawn = now

    def end(self) -> None:
        code, chat = self.ending if self.ending is not None else DONE, self.chats.open or {}
        if code in (LATE, 130, 143) and chat.get("messages"):
            if said := self.story.result:  # it is no answer, and still what was said
                self.screen.print(self.story.piece("text", lambda room: Answer(room).feed(said, whole=True)))
            self.note(self.words("consoleComeBack", command=command("continue")))
        for line in self.last_words if not chat else ():
            self.screen.print(lambda room, line=line: [line])
        self.screen.close()
        answer = self.story.result if code in (DONE, FAILED) else ""
        shown = answer and not self.as_json and self.person and self.out.isatty()
        if shown:
            self.screen.print(lambda room: [[]] * bool(self.screen.kept) + Answer(min(room, WIDEST)).feed(answer, whole=True))
        if code == DONE and not answer:
            self.note(self.words("runNoAnswer"))
        if behind := [one_line(one.get("description") or one.get("label"), 60) for one in chat.get("background_tasks") or [] if one.get("status") == "running"]:
            self.note(self.words("runBehind", list=", ".join(behind)))
        self.screen.print(*(self.story.closing if code == DONE or code == FAILED and chat else ()))
        self.code = code
        if self.link is not None:
            self.link.close()
        try:
            if self.as_json:
                print(json.dumps(self.report(code, chat), ensure_ascii=os.name == "nt", indent=2), file=self.out)
            elif answer and not shown:
                print(answer, file=self.out)
            self.out.flush()
        except (OSError, ValueError):  # what read the answer has had enough of it (run ... | head)
            sys.stdout = None

    def report(self, code: int, chat: dict) -> dict:
        """For --json: how it ended and all that a script may ask of it."""
        answers = [message for message in chat.get("messages") or [] if message["role"] == "assistant"]
        used = [message.get("usage") or {} for message in answers]
        return {"status": STATUS.get(code, "stopped"), "code": code, "answer": self.story.result, "error": self.gone_wrong or None, "needed": self.needed, "model": self.model or None,
                "seconds": round(sum(float(message.get("elapsed") or 0) for message in answers), 1), "tokens": {"read": sum(int(one.get("read") or 0) for one in used), "written": sum(int(one.get("written") or 0) for one in used)},
                "cost": round(sum(float(one.get("cost") or 0) for one in used), 6), "files": [{key: row.get(key) for key in ("path", "status", "added", "removed")} for row in (chat.get("changes") or {}).get("files") or [] if row.get("whose", "own") == "own"],
                "folder": chat.get("project") or self.folder, "chat": chat.get("id")}

    # Before a person ------------------------------------------------------------------------------------------------------------------
    def act(self, key: Key, now: float) -> None:
        if key.name == "ctrl-c":
            return self.interrupt()
        if self.page is not None:
            if self.page.press(key) == "close":
                self.page = None
        elif self.asking is not None and not self.asking.before_it(now):
            self.answer(self.asking.press(key, now))
        elif key.name == "esc":
            self.interrupt()
        return None

    def stop(self) -> None:
        self.interrupt()

    def edit(self, key: Key) -> None:
        return None

    def name_window(self) -> None:
        pass

    def region(self, columns: int, rows: int) -> tuple[list, tuple | None]:
        if self.asking is not None:
            return super().region(columns, rows)
        room, chat = min(columns, WIDEST), self.chats.open
        self.story.time, self.story.agents = self.clock(), (chat or {}).get("subagents") or {}
        out = self.story.under_way(chat, room) if chat else []
        about = [*self.tasks(room), *self.beside(room), *(self.doing(room) or [hint([self.words("consoleKeyStop")], room)])]
        return [*([] if out and not out[0] or not self.screen.kept else [[]]), *out, *([[]] if out else []), *about], None
