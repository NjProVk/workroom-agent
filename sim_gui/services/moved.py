"""A project's folder was renamed or moved: what the app keeps of it goes on in the new place (sim_gui/bridge.py, folder_moved).

Everything bound to a project is bound by its path: its chats and settings by the path itself, its locks, memory and library by a
folder named after it. None of that may be left behind: a file closed to the model would be open under its new name."""
from __future__ import annotations

import json
import os
from pathlib import Path

from agent_sim.core import folders
from . import library, locks, notebook, worktrees
from .settings import atomic_json


def _plain(path) -> str:
    """One way of writing for the two of Windows, sign for sign."""
    return (str(path).replace("\\", "/") if os.name == "nt" else str(path)).rstrip("/")


def within(path, folder) -> str | None:
    """What of the path stands after the folder ("" for the folder itself); None: it is elsewhere."""
    one, other = _plain(path), _plain(folder)
    if not other or os.path.normcase(one[:len(other)]) != os.path.normcase(other) or one[len(other):len(other) + 1] not in ("", "/"):
        return None
    return one[len(other) + 1:]


def carried(value, old, new):
    """The same with every path inside the folder old leading into the folder new, and what stands after it left as it is. A text
    that speaks of the folder is no path."""
    if isinstance(value, dict):
        return {key: carried(one, old, new) for key, one in value.items()}
    if isinstance(value, list):
        return [carried(one, old, new) for one in value]
    if not isinstance(value, str) or "\n" in value or within(value, old) is None:
        return value
    return (_plain(new) if os.name == "nt" and "/" in value and "\\" not in value else str(new)) + value[len(_plain(old)):]


def chat(session, old, new) -> bool:
    """A chat of the project, or of a folder inside it: where it works, and the files its turns can still put back. Its words stay
    as they were said. Whether anything of it was there."""
    keys = [key for key in ("project", "worktree") if session.get(key) and carried(session[key], old, new) != session[key]]
    for key in keys:
        session[key] = carried(session[key], old, new)
    if keys:
        for message in session.get("messages") or []:
            for key in ("turn_files", "turn_beyond"):
                if message.get(key):
                    message[key] = carried(message[key], old, new)
    return bool(keys)


def places(data, old, more=()) -> set[str]:
    """The folder, and those inside it that the app keeps something of: each has locks and a memory of its own."""
    found = {str(old), *(str(path) for path in more)}
    for path in Path(data).glob("locks/*/locks.json"):
        try:
            found.add(str(json.loads(path.read_text(encoding="utf-8")).get("project") or ""))
        except (OSError, ValueError, AttributeError):
            continue
    for path in Path(data).glob("projects/*/project.txt"):
        try:
            found.add(path.read_text(encoding="utf-8").strip())
        except OSError:
            continue
    return {path for path in found if path and within(path, old) is not None}


def project_stores(data, old, new) -> None:
    """The locks, the memory and the library of the project. What the new place has already stays, and the old joins it."""
    data = Path(data)
    _locks(data, old, new)
    before, after = data / "projects" / notebook.project_mark(old), data / "projects" / notebook.project_mark(new)
    if (before / "notebook.sqlite3").exists():
        if (after / "notebook.sqlite3").exists():
            notebook.Notebook(after).adopt(notebook.Notebook(before))
        else:
            folders.remove(after)
            folders.carry(before, after)
            (after / "project.txt").write_text(str(new), encoding="utf-8")
    before, after = data / "library" / library.folder_key(old), data / "library" / library.folder_key(new)
    if before.is_dir() and not (after.is_dir() and library.Shelf(after).docs()):
        folders.remove(after)
        folders.carry(before, after)
        library.Shelf(after).moved(lambda source: carried(source, old, new))


def _locks(data, old, new):
    before, after = data / "locks" / locks.project_key(old), data / "locks" / locks.project_key(new)
    if not (before / "locks.json").exists():
        return
    kept = carried(json.loads((before / "locks.json").read_text(encoding="utf-8")), old, new)
    if (after / "locks.json").exists():  # what is closed by either is closed
        there = json.loads((after / "locks.json").read_text(encoding="utf-8"))
        known = {row.get("rule") for row in there.get("rules") or []}
        there["rules"] = [*(there.get("rules") or []), *(row for row in kept.get("rules") or [] if row.get("rule") not in known)]
        there["file_rules"] = {**(kept.get("file_rules") or {}), **(there.get("file_rules") or {})}
        there["seen"] = {**(kept.get("seen") or {}), **(there.get("seen") or {})}
        there["closed_chats"] = list(dict.fromkeys([*(there.get("closed_chats") or []), *(kept.get("closed_chats") or [])]))
        if (kept.get("home_lock") or {}).get("on") and not (there.get("home_lock") or {}).get("on"):
            there["home_lock"] = kept["home_lock"]
        kept = there
    else:
        folders.remove(after)
        folders.carry(before, after)
    atomic_json(after / "locks.json", {**kept, "project": str(new)})


def branches(chats) -> None:
    """The branches of these chats: git keeps the way from the project to a working copy, and back, as paths."""
    for info in {row["worktree"]["root"]: row["worktree"] for row in chats if row.get("worktree")}.values():
        worktrees.git(info["repo"], "worktree", "repair", info["root"], timeout=60)
