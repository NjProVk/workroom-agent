"""What each command does (commands.py). Most open a list of the app's own things; some ask one question; some only tell the app to do what a button
of the window does.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path
import re

from .commands import slash
from .text import at_home, one_line

SENT_AT_MOST = 20 * 2 ** 20  # bytes of a file that goes with a message
SAVED_AS = (("md", "consoleSaveText"), ("html", "consoleSaveHtml"), ("json", "consoleSaveWhole"))


def last_answer(talk) -> dict:
    messages = (talk.chats.open or {}).get("messages") or []
    return messages[-1] if messages and messages[-1]["role"] == "assistant" else {}


def chat_of(talk) -> dict | None:
    """The open chat; without one the user is told that there is nothing yet."""
    if talk.chats.open is None:
        talk.say(talk.words("consoleNothingYet"))
    return talk.chats.open


def idle(talk) -> bool:
    if talk.working():
        talk.say(talk.words("consoleWhileWorks"), "y")
    return not talk.working()


# The chats -----------------------------------------------------------------------------------------------------------------------
def chats(talk, rest: str) -> None:
    from .chat_list import ChatList
    talk.page = ChatList(talk, rest)


def new(talk, rest: str) -> None:
    talk.new_chat()
    if rest:
        talk.send(rest)


def branch(talk, _rest: str) -> None:
    chat, answer = chat_of(talk), next((one for one in reversed((talk.chats.open or {}).get("messages") or []) if one["role"] == "assistant" and one.get("complete")), None)
    if chat is None:
        return
    if answer is None:
        return talk.say(talk.words("consoleNothingYet"))

    def made(result, refused):
        if refused:
            return talk.refuse(refused)
        talk.go_to(result["session"]["id"])
        return talk.say(talk.words("consoleBranched"), "g")
    talk.ask("fork_session", made, id=chat["id"], message_id=answer["id"])


def export(talk, rest: str) -> None:
    chat, t = chat_of(talk), talk.words
    if chat is None:
        return

    def save(path: Path, **over):
        def saved(result, refused):
            if refused:
                return talk.refuse(refused)
            hidden = f" ({t('exportHidden', count=result['hidden'])})" if result.get("hidden") else ""
            return talk.say(f"{t('exportSaved')}: {at_home(result['path'])}{hidden}", "g")
        talk.ask("export", saved, paths=[path], id=chat["id"], **over)
    if rest:
        path = place_of(talk, rest)
        path = path / f"{file_name(chat)}.md" if path.is_dir() else path if path.suffix else path.with_name(path.name + ".md")
        if path.exists():
            return talk.choose_from(t("consoleFileThere", name=path.name), "", [(t("consoleWriteOver"), "", lambda: save(path, write_over=True)), (t("cancel"), "", lambda: None)])
        return save(path)
    paths = [free_name(Path(talk.folder) / f"{file_name(chat)}.{kind}") for kind, _words in SAVED_AS]
    return talk.choose_from(t("consoleSaveTitle"), at_home(talk.folder), [(t(words), path.name, lambda path=path: save(path)) for path, (_kind, words) in zip(paths, SAVED_AS)] + [(t("cancel"), "", lambda: None)])


def file_name(chat: dict) -> str:
    return " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", one_line(chat.get("title"))).split()).strip(" .")[:60] or "chat"


def free_name(path: Path) -> Path:
    return next(one for number in range(1, 10_000) if not (one := path if number == 1 else path.with_name(f"{path.stem} {number}{path.suffix}")).exists())


def place_of(talk, words: str) -> Path:
    """A path as it is typed in a terminal: from this folder, ~ for the user's own."""
    return Path(os.path.normpath(os.path.join(talk.folder, os.path.expanduser(words.strip().strip("\"'")))))


# The work ------------------------------------------------------------------------------------------------------------------------
def model(talk, rest: str) -> None:
    if talk.fresh():
        return talk.set_up_first()
    from .lists import Models
    talk.page = Models(talk, rest)


def mode(talk, _rest: str) -> None:
    t, now = talk.words, str(talk.settings.get("mode") or "agent")

    def set_it(name):
        def kept(result, refused):
            if refused:
                return talk.refuse(refused)
            talk.settings = result
            return talk.say(t("consoleModeSet", mode=t("modeName_" + name)), "g")
        return lambda: talk.ask("save_settings", kept, mode=name)
    talk.choose_from(t("consoleModeAsk"), t("consoleModeWhen"), [(t("modeName_" + name) + (" ✓" if name == now else ""), t("consoleMode_" + name), set_it(name)) for name in ("agent", "chat", "orchestrator", "debug")])


def plan(talk, _rest: str) -> None:
    talk.set_rights("default" if talk.rights == "plan" else "plan")


def rights(talk, _rest: str) -> None:
    from .settings_page import RIGHTS_MEAN
    from .talk import RIGHTS, RIGHTS_WORDS
    t = talk.words
    talk.choose_from(t("consoleRightsAsk"), "", [(t(RIGHTS_WORDS[name]) + (" ✓" if name == talk.rights else ""), t(RIGHTS_MEAN[name]), lambda name=name: talk.set_rights(name)) for name in RIGHTS])


def changes(talk, _rest: str) -> None:
    from .lists import Changes
    if chat_of(talk) is not None:
        talk.page = Changes(talk)


def revert(talk, _rest: str) -> None:
    chat, t = chat_of(talk), talk.words
    if chat is None or not idle(talk):
        return
    answer = next((one for one in reversed(chat["messages"]) if one["role"] == "assistant" and one.get("turn_files") and not one.get("reverted")), None)
    if answer is None:
        return talk.say(t("consoleNothingToRevert"))

    def ask(files):
        names = list(dict.fromkeys(talk.story.steps.name(one["path"]) for one in files))

        def back():
            talk.ask("turn_revert", lambda result, refused: talk.refuse(refused) if refused else talk.say(t("consoleReverted", files=t.count("layerFiles", len(result.get("restored") or []))), "g"),
                     id=chat["id"], message_id=answer["id"])
        # The answers after it wrote the same files since, and go back with it.
        talk.choose_from(t("consoleRevertAsk"), ", ".join(names[:12]) + (f" +{len(names) - 12}" if len(names) > 12 else ""), [(t("consoleRevertYes"), "", back), (t("consoleRevertNo"), "", lambda: None)])
    if isinstance(answer["turn_files"], list):
        return ask(answer["turn_files"])
    return talk.ask("turn_files", lambda result, refused: talk.refuse(refused) if refused else ask(result), id=chat["id"], message_id=answer["id"])


def goal(talk, rest: str) -> None:
    t, now = talk.words, (talk.chats.open or {}).get("goal")
    if rest:
        return talk.send(f"/goal {rest}")
    if not now:
        talk.field.put(slash(t, "goal") + " ")
        return talk.say(t("consoleGoalHow"))

    def tell(action):
        return lambda: talk.ask("goal", id=talk.chats.open["id"], action=action)
    return talk.choose_from(t("goalTitle"), one_line(now.get("condition"), 600), [*([(t("consoleGoalOn"), "", tell("resume"))] if now.get("paused") else []), (t("commandGoalClear"), "", tell("clear")), (t("consoleLeaveSo"), "", lambda: None)])


def compact(talk, rest: str) -> None:
    if chat_of(talk) is not None and idle(talk):
        talk.send(f"/compact {rest}".strip())


def carry_on(talk, _rest: str) -> None:
    answer = last_answer(talk)
    if chat_of(talk) is None or not idle(talk):
        return
    if not (answer.get("interrupted") or answer.get("cancelled") or answer.get("ended_as") == "length"):
        return talk.say(talk.words("consoleNotCut"))
    talk.told_again("continue", message_id=answer["id"])


def again(talk, _rest: str) -> None:
    if chat_of(talk) is None or not idle(talk):
        return
    if not last_answer(talk):
        return talk.say(talk.words("consoleNothingYet"))
    talk.screen.print(talk.story.piece("note", lambda room: [[("· " + talk.words("consoleAnswersAnew"), "d")]]))
    talk.told_again("regenerate")


def file(talk, rest: str) -> None:
    """A file goes with the next message, whatever computer the model is on: its bytes are read here."""
    t = talk.words
    if not rest:
        talk.field.put(slash(t, "file") + " ")
        return talk.say(t("consoleFileHow"))
    path = place_of(talk, rest)
    try:
        if path.is_dir():
            return talk.say(t("consoleFileIsFolder", name=path.name), "y")
        if path.stat().st_size > SENT_AT_MOST:
            return talk.say(t("consoleFileLarge", name=path.name), "r")
        data = path.read_bytes()
    except OSError:
        return talk.say(t("consoleNoFile", path=at_home(str(path))), "r")
    talk.files = [*(one for one in talk.files if one["name"] != path.name), {"name": path.name, "data": base64.b64encode(data).decode("ascii")}]


def copy(talk, _rest: str) -> None:
    """The last answer, through the terminal: it reaches the clipboard of the computer its user sits at, over SSH too."""
    answer = next((one for one in reversed((talk.chats.open or {}).get("messages") or []) if one["role"] == "assistant"), {})
    words = next((str(block["text"]) for block in reversed(answer.get("blocks") or []) if block.get("type") == "content" and str(block.get("text") or "").strip()), "")
    if not words:
        return talk.say(talk.words("consoleNothingYet"))
    talk.terminal.write(f"\x1b]52;c;{base64.b64encode(words.encode('utf-8', 'replace')).decode('ascii')}\x07")
    talk.say(talk.words("consoleCopied"), "g")


# The project, what goes by itself, and the rest -----------------------------------------------------------------------------------
def opens(name: str):
    def act(talk, rest: str) -> None:
        from . import lists
        talk.page = getattr(lists, name)(talk, rest)
    return act


def rules(talk, _rest: str) -> None:
    from .lists import Rules
    talk.page = Rules(talk)


def settings(talk, rest: str, at: str = "") -> None:
    from .settings_page import Settings
    talk.page = Settings(talk, rest, at)


def notifications(talk, _rest: str) -> None:
    settings(talk, "", "desktop_notifications")


def usage(talk, _rest: str) -> None:
    from .lists import Usage
    talk.page = Usage(talk)


def help_page(talk, _rest: str) -> None:
    from .lists import Help
    talk.page = Help(talk)


ACTS = {"chats": chats, "find": chats, "new": new, "branch": branch, "export": export, "model": model, "mode": mode, "plan": plan, "rights": rights, "changes": changes, "revert": revert, "goal": goal,
        "compact": compact, "continue": carry_on, "again": again, "file": file, "copy": copy, "memory": opens("Memory"), "locks": opens("Locks"), "secrets": opens("Secrets"), "rules": rules,
        "library": opens("Library"), "schedule": opens("Schedule"), "queue": opens("Queue"), "watchers": opens("Watchers"), "notifications": notifications, "mcp": opens("Servers"), "skills": opens("Skills"),
        "usage": usage, "settings": settings, "help": help_page, "exit": lambda talk, _rest: talk.leave_asked()}
