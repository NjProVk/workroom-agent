"""Putting back the files a turn changed (the "revert this turn" button).

The engine keeps a copy of a file before each write by its file tools (write_file, edit_file),
in the chat's own folder; each answer of the app records which of those writes its turn made.
Reverting a turn puts back every write from that turn on, newest first: later turns built on
it. Before anything is touched the whole plan is checked, as the engine's own /rewind does: a
file changed since by anything else (a command, an editor, the user) stops the revert, so no
one's work is overwritten. Changes made by shell commands were never copied and stay as they are.
"""
from __future__ import annotations

import hashlib
from pathlib import Path


def digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def files_of(message) -> list[dict]:
    return [row for row in message.get("turn_files") or [] if isinstance(row, dict) and row.get("path")]


def plan(messages, index, runtime: Path):
    """The writes to undo for reverting the answer at index and every later one, newest first,
    with the answers they belong to. Raises ValueError when it cannot be done safely."""
    runtime = Path(runtime).resolve()
    answers = [row for row in messages[index:] if row.get("role") == "assistant" and files_of(row) and not row.get("reverted")]
    if not answers or not files_of(messages[index]) or messages[index].get("reverted"):
        raise ValueError("This turn changed no files with the file tools")
    writes = [write for answer in answers for write in files_of(answer)]
    simulated = {}
    for write in reversed(writes):
        path = Path(write["path"])
        backup = Path(write["backup"]) if write.get("backup") else None
        if backup is not None and (not backup.resolve().is_relative_to(runtime) or not backup.is_file()):
            raise ValueError(f"The engine no longer keeps the copy of {path.name}; it cannot be put back")
        current = simulated[path] if path in simulated else (path.read_bytes() if path.is_file() else None)
        if digest(current) != write.get("after_hash"):
            raise ValueError(f"{path} was changed after the agent wrote it; reverting would overwrite that")
        simulated[path] = backup.read_bytes() if backup is not None else None
    return answers, list(reversed(writes))


def revert(messages, index, runtime: Path) -> list[str]:
    """Undo the turn at index and every later one; returns the files put back (or removed)."""
    answers, writes = plan(messages, index, runtime)
    restored = []
    for write in writes:
        path = Path(write["path"])
        if write.get("backup"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(Path(write["backup"]).read_bytes())
        else:
            path.unlink(missing_ok=True)  # the turn created it
        if str(path) not in restored:
            restored.append(str(path))
    for answer in answers:
        answer["reverted"] = True
    return restored


def diff(write) -> dict:
    """What a turn did to one file: the copy before it against the file now."""
    import difflib
    path = Path(write["path"])
    before = Path(write["backup"]).read_bytes() if write.get("backup") and Path(write["backup"]).is_file() else b""
    after = path.read_bytes() if path.is_file() else b""
    if b"\0" in before[:8192] or b"\0" in after[:8192]:
        return {"path": str(path), "content": "", "binary": True}
    old, new = before.decode("utf-8", errors="replace"), after.decode("utf-8", errors="replace")
    content = "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                          fromfile="a/" + path.name if write.get("backup") else "/dev/null",
                                          tofile="b/" + path.name if path.is_file() else "/dev/null", n=4))
    return {"path": str(path), "content": content}
