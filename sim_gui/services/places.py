"""Where the folder of a project went when it is not where it was, and what a folder was called before.

The disk gives each folder a number that stays with it through a new name. With what lies in it (a number may be given again, to
another folder) that tells a renamed project from a new one: its locks, its memory and its chats go on under the new name."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .settings import atomic_json
from .workspace import remote_path

NAMES = 60  # of what lies in a folder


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
        self.path, self.rows = Path(data) / "places.json", {}
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))
            self.rows = {str(name): {"path": str(row["path"]), "number": str(row["number"]), "names": [str(one) for one in row["names"]]}
                         for name, row in rows.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def see(self, folders, again=True):
        """The projects are in these folders. again=False: one that is another folder than it was is left for the user to say."""
        rows = dict(self.rows)
        for folder in folders:
            now = look(folder)
            if now and (again or key(folder) not in rows or same(rows[key(folder)], now)):
                rows[key(folder)] = now
        if rows != self.rows:
            self.rows = rows
            atomic_json(self.path, rows)

    def forget(self, folder):
        if self.rows.pop(key(folder), None):
            atomic_json(self.path, self.rows)

    def names_of(self, folder) -> list[str]:
        """The paths this very folder was known under, and is there no more."""
        now = look(folder)
        return [row["path"] for name, row in self.rows.items() if name != key(folder) and same(row, now) and not same(row, look(row["path"]))]

    def now(self, folder) -> str:
        """Where the folder is that was in this place: renamed, or one above it was. "" when it is there, or not to be seen."""
        was = self.rows.get(key(folder))
        if was is None or same(was, look(folder)):
            return ""
        above = next((path for path in Path(folder).parents if path.is_dir()), None) if not Path(folder).is_dir() else Path(folder).parent
        rest = Path(folder).relative_to(above).parts[1:] if above else ()
        try:
            beside = [Path(entry.path, *rest) for entry in os.scandir(above) if entry.is_dir()] if above else []
        except OSError:
            beside = []
        return next((str(path) for path in [*(row["path"] for row in self.rows.values()), *beside] if same(was, look(path))), "")
