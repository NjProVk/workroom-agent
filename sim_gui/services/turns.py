"""Putting back the files a turn changed (the "revert this turn" button).

The engine keeps a copy of a file before each write by its file tools (write_file, edit_file),
in the chat's own folder; each answer of the app records which of those writes its turn made.
Reverting a turn puts back every write from that turn on, newest first: later turns built on
it. Before anything is touched the whole plan is checked, as the engine's own /rewind does: a
file changed since by anything else (a command, an editor, the user) stops the revert, so no
one's work is overwritten. What console commands changed is among the writes while the app
follows them (sim_gui/engine/command_snapshots.py). What was too much to copy when the agent deleted
it lies somewhere as it was ("moved") and goes back from there.
"""
from __future__ import annotations

from pathlib import Path

from agent_sim.core.taking_back import Changed, TakingBack, Unfinished, digest  # noqa: F401 (digest: for who compares with after_hash)
from agent_sim.core.text_files import decode, is_binary
from .wrong import Wrong


def files_of(message) -> list[dict]:
    return [row for row in message.get("turn_files") or [] if isinstance(row, dict) and row.get("path")]


def work_of(message) -> list[dict]:
    """Of these, the turn's work: what git ignores (a local database, a cache) can be put back, but is no
    change to check, to sum up or to count."""
    return [row for row in files_of(message) if not row.get("ignored")]


def plan(messages, index, runtime: Path):
    """How the answer at index and every later one are taken back, with these answers. Raises ValueError when it cannot be
    done safely."""
    runtime = Path(runtime).resolve()
    answers = [row for row in messages[index:] if row.get("role") == "assistant" and files_of(row) and not row.get("reverted")]
    if not answers or not files_of(messages[index]) or messages[index].get("reverted"):
        raise Wrong("This turn changed no files with the file tools", "turnRevertNothing")
    if any(answer.get("turn_files_partial") for answer in answers):
        # Putting back only the later writes would leave the earliest changes and call it done.
        raise Wrong("The app has no copy of some files this turn changed (there were too many, or they were "
                    "deleted for good), so it cannot be put back "
                    "as a whole; use git or your editor's history for it", "turnRevertPartial")
    taking, changed = TakingBack(), None
    for write in reversed([write for answer in answers for write in files_of(answer)]):
        path, copy = Path(write["path"]), Path(write["backup"]) if write.get("backup") else None
        if copy is not None and (not copy.resolve().is_relative_to(runtime) or not copy.is_file()):
            raise Wrong(f"The engine no longer keeps the copy of {path.name}; it cannot be put back", "turnRevertNoCopy", path=str(path))
        held = taking.add(path, write.get("after_hash"), copy, write.get("moved"), write.get("folder"))
        if held == "gone":
            raise Wrong(f"What was deleted as {path} is no longer kept", "turnRevertGone", path=str(path))
        if held == "way":
            raise Wrong(f"{path} is there again; putting back the deleted one would overwrite it", "turnRevertWay", path=str(path))
        if held:
            changed = Wrong(str(Changed(path)), "turnRevertChanged", path=str(path))
            if not write.get("ignored"):  # a local database, a cache: it changes by itself, stays as it is and holds nothing up
                raise changed
    if not taking.steps:
        raise changed
    return answers, taking


def revert(messages, index, runtime: Path) -> list[str]:
    """Undo the turn at index and every later one; returns the files put back (or removed).

    All or nothing: each file is copied as it is now before anything is touched (in the chat's
    folder, under reverted/), and when one file cannot be written the ones already put back return
    to how they were. The copies stay, so a revert can itself be undone: a command's changes were
    found by comparing the folder before and after it, and may hold someone else's work."""
    import uuid
    answers, taking = plan(messages, index, runtime)
    keep = Path(runtime) / "reverted" / uuid.uuid4().hex[:12]
    try:
        kept = taking.run(keep)
    except Changed as exc:
        raise Wrong(str(exc), "turnRevertChanged", path=str(exc.path)) from exc
    except Unfinished as exc:
        path = exc.filename or "A file"
        if exc.whole:
            raise Wrong(f"{path} could not be put back ({exc.strerror}); nothing was changed", "turnRevertFailed", path=str(path), why=exc.strerror) from exc
        raise Wrong(f"{path} could not be put back ({exc.strerror}), nor could all the others return to how they were: "
                    f"their copies are in {keep}", "turnRevertHalf", path=str(path), why=exc.strerror, place=str(keep)) from exc
    for answer in answers:
        answer["reverted"] = True
        if kept:
            answer["revert_copies"] = str(keep)
    return list(dict.fromkeys(str(step.path) for step in taking.steps))


def diff(write) -> dict:
    """What a turn did to one file: the copy before it against the file now."""
    import difflib
    from .changes import MAX_BYTES
    path = Path(write["path"])
    if write.get("moved"):
        kept = Path(write["moved"]).exists()
        return {"path": str(path), "content": "", **({"moved": write["moved"], "kept": kept} if kept or not path.exists() else {})}
    backup = Path(write["backup"]) if write.get("backup") and Path(write["backup"]).is_file() else None
    sizes = {"old_bytes": backup.stat().st_size if backup else 0, "new_bytes": path.stat().st_size if path.is_file() else 0}
    if max(sizes.values()) > MAX_BYTES:
        return {"path": str(path), "content": "", "large": True, **sizes}
    before, after = backup.read_bytes() if backup else b"", path.read_bytes() if path.is_file() else b""
    if is_binary(before) or is_binary(after):
        return {"path": str(path), "content": "", "binary": True, **sizes}
    old, new = decode(before), decode(after)
    content = "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                          fromfile="a/" + path.name if write.get("backup") else "/dev/null",
                                          tofile="b/" + path.name if path.is_file() else "/dev/null", n=4))
    return {"path": str(path), "content": content}
