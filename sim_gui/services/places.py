"""Where the folder of a project went when it is not where it was, and what a folder was called before.

The disk gives each folder a number that stays with it through a new name. With what lies in it (a number may be given again, to
another folder) that tells a renamed project from a new one: its locks, its memory and its chats go on under the new name."""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading

from .settings import atomic_json
from .workspace import remote_path

NAMES = 60  # of what lies in a folder


def number(folder) -> str:
    """"" for a folder that is not there, or is another computer's."""
    if not folder or remote_path(folder):
        return ""
    try:
        return str(os.stat(folder).st_ino)
    except OSError:
        return ""


def look(folder) -> dict | None:
    """The folder as the disk knows it; None: there is none, or it is another computer's."""
    if not folder or remote_path(folder):
        return None
    try:
        with os.scandir(folder) as inside:
            names = sorted(entry.name for entry in inside)[:NAMES]
        return {"path": str(folder), "number": str(os.stat(folder).st_ino), "names": names}
    except OSError:
        return None


def same(was, now) -> bool:
    return bool(was and now and was["number"] != "0" and was["number"] == now["number"] and was["names"]
                and 2 * len(set(was["names"]) & set(now["names"])) >= len(was["names"]))


def key(folder) -> str:
    return os.path.normcase(os.path.abspath(str(folder)))


class Places:
    def __init__(self, data):
        self.path, self.rows, self.lock = Path(data) / "places.json", {}, threading.RLock()
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))
            self.rows = {str(name): {"path": str(row["path"]), "number": str(row["number"]), "names": [str(one) for one in row["names"]],
                                     **({"closed": str(row["closed"])} if row.get("closed") else {})} for name, row in rows.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def keep(self, rows):
        if rows != self.rows:
            self.rows = rows
            atomic_json(self.path, rows)

    def see(self, folders, again=True):
        """The projects are in these folders. again=False: one that is another folder than it was is left for the user to say."""
        seen = {key(folder): look(folder) for folder in folders}
        with self.lock:
            self.keep({**self.rows, **{name: now for name, now in seen.items()
                                       if now and (again or name not in self.rows or same(self.rows[name], now))}})

    def forget(self, folder):
        with self.lock:
            self.keep({name: row for name, row in self.rows.items() if name != key(folder)})

    def closes(self, old, new) -> bool:
        """Whether the locks of the folder that was renamed are still to be put on it in its new place. Once is enough: what the user
        opens there later stays open."""
        with self.lock:
            row = self.rows.get(key(old))
            if row is None or row.get("closed") == str(new):
                return False
            self.keep({**self.rows, key(old): {**row, "closed": str(new)}})
            return True

    def before(self, folder) -> list[tuple[str, str]]:
        """[(its path of then, its path of now)] when this folder, or one above it, is a project known under a path it has left."""
        found = []
        for here in [Path(folder), *Path(folder).parents] if folder else ():
            it = number(here)
            rows = [row for name, row in self.rows.items() if it and row["number"] == it and name != key(here)]
            now = look(here) if rows else None
            found += [(row["path"], str(here)) for row in rows if same(row, now) and number(row["path"]) != it]
        return found

    def inside(self, folder) -> list[tuple[str, str]]:
        """The same of the projects that lie in this folder."""
        rows = [row for name, row in self.rows.items() if folder and name.startswith(key(folder).rstrip(os.sep) + os.sep)]
        return [(row["path"], now) for row in rows if (now := self.now(row["path"]))]

    def now(self, folder) -> str:
        """Where the folder is that was in this place: renamed, or one above it was. "" when it is there, or not to be seen."""
        was = self.rows.get(key(folder))
        if was is None or was["number"] == number(folder):
            return ""
        above = Path(folder).parent if Path(folder).is_dir() else next((path for path in Path(folder).parents if path.is_dir()), None)
        rest = Path(folder).relative_to(above).parts[1:] if above else ()
        try:
            beside = [Path(entry.path, *rest) for entry in os.scandir(above) if entry.is_dir()] if above else []
        except OSError:
            beside = []
        return next((str(path) for path in [*(row["path"] for row in self.rows.values()), *beside]
                     if number(path) == was["number"] and same(was, look(path))), "")
