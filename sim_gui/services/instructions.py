"""Project instruction files, the convention coding agents read before they start work."""
from pathlib import Path

# First match wins. AGENTS.md is the shared convention; the others are common aliases.
NAMES = ("AGENTS.md", "Agent.md", "CLAUDE.md")
DEFAULT_NAME = NAMES[0]
LIMIT = 64000
CONTEXT_LIMIT = 32000


def instructions_file(project):
    """Return the existing file inside the project, or None."""
    root = Path(project).resolve()
    for name in NAMES:
        path = (root / name).resolve()
        if path.is_relative_to(root) and path.is_file():
            return path
    return None


def read_instructions(project) -> dict:
    path = instructions_file(project)
    if path is None:
        return {"path": DEFAULT_NAME, "content": "", "exists": False}
    with path.open("r", encoding="utf-8", errors="replace") as source:
        return {"path": path.name, "content": source.read(LIMIT), "exists": True}


def write_instructions(project, text: str) -> None:
    if len(text.encode("utf-8")) > LIMIT:
        raise ValueError("Project instructions exceed 64 KB")
    root = Path(project).resolve()
    path = instructions_file(root) or root / DEFAULT_NAME
    # A link named AGENTS.md (one the agent may have made) would carry the write to any file the
    # user can change: only a file of the project's own is written.
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError(f"{path.name} links to a file outside the project; edit that file itself")
    path.write_text(text, encoding="utf-8")


def notes_hint(project, included=False) -> str:
    """How the agent keeps the project's notes file. The text is the same whether the file is there
    yet or not, and whatever its size: the agent creating or editing the file, which this very text
    asks for, must not change the system prompt, or a server with the conversation in its cache
    reads all of it again. included: the file's text is in the system prompt, as it was when the
    chat began."""
    path = instructions_file(project)
    name = path.name if path else DEFAULT_NAME
    if included:
        start = (f"This project keeps notes for agents in {name} at its root; its text as it was when this conversation "
                 "began is included above, and you are told with a message when the file changes.")
    else:
        start = (f"This project's notes for agents are kept in {name} at its root. If the file is there, read it before "
                 "you start work here: it is the quickest way to get the picture. If it is not there yet, create it "
                 "as soon as you have learned something about the project that is worth keeping.")
    return (f"## Project notes ({name})\n{start}\n"
            "Keep it up to date as you work, as a short handbook for the next agent, or for you in a new session "
            "that remembers nothing of this one:\n"
            "- what the project is and how it is laid out; how to build, run and test it; conventions to follow;\n"
            "- the context of ongoing work: what was decided and why, what is left to do;\n"
            "- tricks and pitfalls you ran into, and what worked;\n"
            "- the tools, scripts and services the project relies on.\n"
            "Edit it in place under clear headings, keep it short, and delete what is no longer true. Leave out "
            "tool output, logs and one-off errors. What is not about this project goes in your notebook instead.")


def instructions_text(project):
    """The notes file's name and as much of its text as goes into a prompt; "" when there is none."""
    path = instructions_file(project)
    if path is None:
        return DEFAULT_NAME, ""
    with path.open("r", encoding="utf-8", errors="replace") as source:
        return path.name, source.read(CONTEXT_LIMIT)


def instructions_context(project) -> str:
    name, text = instructions_text(project)
    return f"Project instructions ({name}):\n{text}" if text else ""


def instructions_change(told: str, now: str, name: str) -> str:
    """What the agent is told, with a message, when the notes file no longer says what the agent
    last saw of it (told): what changed when that is short, else the whole text. "" when it says
    the same. The copy in the system prompt stays as it was, and with it the server's cache."""
    if now == told:
        return ""
    head = (f"{name} changed since you last saw its text; the copy in your system prompt is the one from the start "
            "of this conversation. ")
    if not now:
        return f"{name} is no longer in the project; the copy in your system prompt is all that is left of it."
    import difflib
    diff = "\n".join(difflib.unified_diff(told.splitlines(), now.splitlines(), "before", "now", lineterm="", n=1))
    if len(diff) <= min(6000, len(now)):
        return head + "What changed:\n" + diff
    if len(now) <= 12000:
        return head + "Its text now:\n" + now
    return head + "Much of it changed: read the file again when you need what it says."
