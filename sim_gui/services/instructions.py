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
    path.write_text(text, encoding="utf-8")


def notes_hint(project, included=False) -> str:
    """How the agent keeps the project's notes file. Only the file's existence goes into the
    prompt, not its size, so editing it does not change the cached prompt prefix."""
    path = instructions_file(project)
    name = path.name if path else DEFAULT_NAME
    if path is None:
        start = (f"This project has no notes file yet. Create {name} at the project root as soon as you have learned "
                 "something about the project that is worth keeping.")
    elif included:
        start = f"This project keeps notes for agents in {name} at its root; its current text is included above."
    else:
        start = (f"This project keeps notes for agents in {name} at its root. Read it before you start work here: "
                 "it is the quickest way to get the picture.")
    return (f"## Project notes ({name})\n{start}\n"
            "Keep it up to date as you work, as a short handbook for the next agent, or for you in a new session "
            "that remembers nothing of this one:\n"
            "- what the project is and how it is laid out; how to build, run and test it; conventions to follow;\n"
            "- the context of ongoing work: what was decided and why, what is left to do;\n"
            "- tricks and pitfalls you ran into, and what worked;\n"
            "- the tools, scripts and services the project relies on.\n"
            "Edit it in place under clear headings, keep it short, and delete what is no longer true. Leave out "
            "tool output, logs and one-off errors. What is not about this project goes in your notebook instead.")


def instructions_context(project) -> str:
    path = instructions_file(project)
    if path is None:
        return ""
    with path.open("r", encoding="utf-8", errors="replace") as source:
        return f"Project instructions ({path.name}):\n{source.read(CONTEXT_LIMIT)}"
