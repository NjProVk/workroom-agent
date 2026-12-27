"""Putting back the files a turn changed (the "revert this turn" button).

The engine keeps a copy of a file before each write by its file tools (write_file, edit_file),
in the chat's own folder; each answer of the app records which of those writes its turn made.
Reverting a turn puts back every write from that turn on, newest first: later turns built on
it. Before anything is touched the whole plan is checked, as the engine's own /rewind does: a
file changed since by anything else (a command, an editor, the user) stops the revert, so no
one's work is overwritten. What console commands changed is among the writes while the app
follows them (sim_gui/engine/command_snapshots.py).
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil


def digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def files_of(message) -> list[dict]:
    return [row for row in message.get("turn_files") or [] if isinstance(row, dict) and row.get("path")]


def work_of(message) -> list[dict]:
    """Of these, the turn's work: what git ignores (a local database, a cache) can be put back, but is no
    change to check, to sum up or to count."""
    return [row for row in files_of(message) if not row.get("ignored")]


def plan(messages, index, runtime: Path):
    """The writes to undo for reverting the answer at index and every later one, newest first,
    with the answers they belong to. Raises ValueError when it cannot be done safely."""
    runtime = Path(runtime).resolve()
    answers = [row for row in messages[index:] if row.get("role") == "assistant" and files_of(row) and not row.get("reverted")]
    if not answers or not files_of(messages[index]) or messages[index].get("reverted"):
        raise ValueError("This turn changed no files with the file tools")
    if any(answer.get("turn_files_partial") for answer in answers):
        # Putting back only the later writes would leave the earliest changes and call it done.
        raise ValueError("The app has no copy of some files this turn changed (there were too many, or they were "
                         "deleted for good), so it cannot be put back "
                         "as a whole; use git or your editor's history for it")
    writes, simulated, changed = [], {}, ""
    for write in reversed([write for answer in answers for write in files_of(answer)]):
        path = Path(write["path"])
        backup = Path(write["backup"]) if write.get("backup") else None
        if backup is not None and (not backup.resolve().is_relative_to(runtime) or not backup.is_file()):
            raise ValueError(f"The engine no longer keeps the copy of {path.name}; it cannot be put back")
        current = simulated[path] if path in simulated else (path.read_bytes() if path.is_file() else None)
        if digest(current) != write.get("after_hash"):
            changed = f"{path} was changed after the agent wrote it; reverting would overwrite that"
            if write.get("ignored"):
                continue  # a local database, a cache: it changes by itself, stays as it is and holds nothing up
            raise ValueError(changed)
        simulated[path] = backup.read_bytes() if backup is not None else None
        writes.append(write)
    if not writes:
        raise ValueError(changed)
    return answers, writes


def revert(messages, index, runtime: Path) -> list[str]:
    """Undo the turn at index and every later one; returns the files put back (or removed).

    All or nothing: each file is copied as it is now before anything is touched (in the chat's
    folder, under reverted/), and when one file cannot be written the ones already put back return
    to how they were. The copies stay, so a revert can itself be undone: a command's changes were
    found by comparing the folder before and after it, and may hold someone else's work."""
    import uuid
    answers, writes = plan(messages, index, runtime)
    keep = Path(runtime) / "reverted" / uuid.uuid4().hex[:12]
    saved = {}
    for write in writes:
        path = Path(write["path"])
        if path in saved:
            continue
        data = path.read_bytes() if path.is_file() else None
        if digest(data) != write.get("after_hash"):  # by another chat, since the plan was checked
            raise ValueError(f"{path} was changed after the agent wrote it; reverting would overwrite that")
        saved[path] = None
        if data is not None:
            keep.mkdir(parents=True, exist_ok=True)
            saved[path] = keep / (uuid.uuid4().hex + ".bak")
            saved[path].write_bytes(data)
    restored = []
    try:
        for write in writes:
            path = Path(write["path"])
            if write.get("backup"):
                path.parent.mkdir(parents=True, exist_ok=True)
                absent = not path.exists()
                path.write_bytes(Path(write["backup"]).read_bytes())
                if absent:  # deleted by the turn: a private file comes back private
                    shutil.copymode(write["backup"], path)
            else:
                path.unlink(missing_ok=True)  # the turn created it
            if str(path) not in restored:
                restored.append(str(path))
    except OSError as exc:
        for path, copy in saved.items():
            try:
                if copy is not None:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(copy.read_bytes())
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                pass
        raise ValueError(f"{getattr(exc, 'filename', None) or 'A file'} could not be put back ({exc.strerror or exc}); "
                         "nothing was changed") from exc
    for answer in answers:
        answer["reverted"] = True
        if saved:
            answer["revert_copies"] = str(keep)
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
