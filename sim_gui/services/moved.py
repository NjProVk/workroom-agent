"""A project's folder was renamed or moved: what the app keeps of it goes on in the new place (sim_gui/bridge.py, folder_moved).

Everything bound to a project is bound by its path: its chats and settings by the path itself, its locks, memory and library by a
folder named after it. None of that may be left behind: a file closed to the model would be open under its new name."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil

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
    that speaks of the folder is no path. What is in new already (a folder inside old) stays there."""
    if isinstance(value, dict):
        return {key: carried(one, old, new) for key, one in value.items()}
    if isinstance(value, list):
        return [carried(one, old, new) for one in value]
    if not isinstance(value, str) or "\n" in value or within(value, old) is None or within(new, old) and within(value, new) is not None:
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


def known(data) -> set[str]:
    """The folders the app keeps locks or a memory of."""
    found = set()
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
    return found - {""}


def places(data, old, more=()) -> set[str]:
    """The folder, and those inside it that the app keeps something of: each has locks and a memory of its own."""
    return {path for path in {str(old), *(str(path) for path in more)} | known(data) if path and within(path, old) is not None}


def project_stores(data, old, new) -> None:
    """The locks, the memory and the library of the project. What the new place has already stays, and the old joins it."""
    data = Path(data)
    close(data, old, new, Path(old).is_dir())
    before, after = data / "projects" / notebook.project_mark(old), data / "projects" / notebook.project_mark(new)
    if (before / "notebook.sqlite3").exists():
        if (after / "notebook.sqlite3").exists():
            notebook.Notebook(after).adopt(notebook.Notebook(before), Path(old).name)
            folders.remove(before)
        else:
            folders.remove(after)
            folders.carry(before, after)
            (after / "project.txt").write_text(str(new), encoding="utf-8")
    before, after = data / "library" / library.folder_key(old), data / "library" / library.folder_key(new)
    if before.is_dir():
        if after.is_dir() and library.Shelf(after).docs():
            library.Shelf(after).adopt(library.Shelf(before), lambda source: carried(source, old, new))
            folders.remove(before)
        else:
            folders.remove(after)
            folders.carry(before, after)
            library.Shelf(after).moved(lambda source: carried(source, old, new))


def _stricter(one, other) -> dict:
    """The same line in two lists."""
    rows = [locks.clean_choice(one), locks.clean_choice(other)]
    return {**one, "who": max((row["who"] for row in rows), key=locks.WHO.index), "programs": all(row["programs"] for row in rows),
            "hide": any(row["hide"] for row in rows)}


def _both(one, other) -> dict:
    """Two lists of locks as one: what is closed by either is closed, as strictly as the stricter says."""
    rules, lines = {row.get("rule"): row for row in one.get("rules") or []}, dict(one.get("file_rules") or {})
    for row in other.get("rules") or []:
        rules[row.get("rule")] = _stricter(rules[row.get("rule")], row) if row.get("rule") in rules else row
    for line, row in (other.get("file_rules") or {}).items():
        lines[line] = _stricter(lines[line], row) if line in lines else row
    seen = {name: list(dict.fromkeys([*((one.get("seen") or {}).get(name) or []), *((other.get("seen") or {}).get(name) or [])]))
            for name in {**(one.get("seen") or {}), **(other.get("seen") or {})}}
    homes = [row for row in (one.get("home_lock") or {}, other.get("home_lock") or {}) if row.get("on")]
    if len(homes) == 2:
        homes = [{"on": True, "hosts": [host for host in homes[0].get("hosts") or [] if host in (homes[1].get("hosts") or [])]}]
    return {**one, "rules": list(rules.values()), "file_rules": lines, "seen": seen, "others": bool(one.get("others", True) or other.get("others", True)),
            "home_lock": homes[0] if homes else one.get("home_lock") or {},
            **{name: list(dict.fromkeys([*(one.get(name) or []), *(other.get(name) or [])])) for name in ("closed_chats", "left")}}


def close(data, old, new, stays=False) -> None:
    """What is closed in the folder old is closed in new. stays: there is a folder in the old place too, and it is closed there."""
    before, after = Path(data) / "locks" / locks.project_key(old), Path(data) / "locks" / locks.project_key(new)
    if not (before / "locks.json").exists():
        return
    try:
        kept = carried(json.loads((before / "locks.json").read_text(encoding="utf-8")), old, new)
    except ValueError:  # a list that cannot be read closes all there is, and so it does in the new place
        if not (after / "locks.json").exists():
            after.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(before / "locks.json", after / "locks.json")
        return
    if (after / "locks.json").exists():
        kept = _both(json.loads((after / "locks.json").read_text(encoding="utf-8")), kept)
    elif stays:
        after.mkdir(parents=True, exist_ok=True)
    else:
        folders.remove(after)
        folders.carry(before, after)
    atomic_json(after / "locks.json", {**kept, "project": str(new)})
    if not stays:
        folders.remove(before)


def alive(chats) -> set[str]:
    """The working copies of these chats whose repository is where it was: it did not move, whatever the project does."""
    roots = {row["worktree"]["root"] for row in chats if row.get("worktree")}
    return {root for root in roots if worktrees.git(root, "rev-parse", "--git-dir", timeout=30)[0]}


def branches(chats) -> None:
    """The branches of these chats: git keeps the way from the project to a working copy, and back, as paths."""
    for info in {row["worktree"]["root"]: row["worktree"] for row in chats if row.get("worktree")}.values():
        worktrees.git(info["repo"], "worktree", "repair", info["root"], timeout=60)
