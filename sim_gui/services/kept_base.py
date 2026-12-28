"""A database of the app's own that cannot be read any more: a failing disk, a write cut off, somebody's cleaning. What can still
be read of it goes into a new one, what cannot comes from its last copy, and the damaged file is put aside as it is."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import shutil
import sqlite3

from agent_sim.core import folders

GAP = 100_000  # rows between two bad places that are asked for one by one
# The user's own that has no other copy, beside the chats (services/store.py): what the agent remembers, how the studies go.
OTHERS = ("notebook.sqlite3", "projects/*/notebook.sqlite3", "study/*/progress.sqlite3")
DAYS = "memory-and-study-????-??-??"


def damaged(exc) -> bool:
    """The file is not what it was. Not so when another program holds it, the disk is full or the folder is gone."""
    return isinstance(exc, sqlite3.DatabaseError) and (getattr(exc, "sqlite_errorcode", None) or 0) & 0xFF in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def whole(path) -> bool:
    """Every page is in its place. A large one takes a second: away from the window's thread."""
    try:
        with closing(sqlite3.connect(path, timeout=30)) as base:
            return base.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
    except sqlite3.DatabaseError as exc:
        return not damaged(exc)


def copy(path, target) -> bool:
    """A copy of the database as it is now, though the app works with it. False, and no copy: the database is damaged."""
    target = Path(target)
    part = target.with_name(f".{target.name}.tmp")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(path, timeout=30)) as source, closing(sqlite3.connect(part)) as made:
            source.backup(made)
        if not whole(part):
            return False
        os.replace(part, target)
        return True
    except sqlite3.DatabaseError as exc:
        if not damaged(exc):
            raise
        return False
    finally:
        _away(part)


def _rows(base, table) -> tuple[dict, bool]:
    """({rowid: row} of all that can be read, whether that is all of it). A bad place ends a walk: there is one from each end,
    and what lies between them is asked for row by row."""
    found, ends = {}, []
    for order in ("", " DESC"):
        last = None
        try:
            for row in base.execute(f'SELECT rowid, * FROM "{table}" ORDER BY rowid{order}'):
                last = row[0]
                found[last] = row[1:]
            return found, True
        except sqlite3.DatabaseError:
            ends.append(last)
    low = ends[0] or 0
    for rowid in range(low + 1, min(ends[1] or low + 2000, low + GAP)):
        try:
            row = base.execute(f'SELECT * FROM "{table}" WHERE rowid=?', (rowid,)).fetchone()
        except sqlite3.DatabaseError:
            continue
        if row:
            found[rowid] = row
    return found, False


def _read(path, finished=False) -> dict[str, dict]:
    """{table: {"sql": how it is made, "columns", "key" and "full": which of them, "rows": {rowid: row}, "all": …}} of what can still be read.
    finished: nobody writes in the file, and nothing may be left beside it."""
    tables = {}
    with closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}{'?mode=ro&immutable=1' if finished else ''}", uri=True)) as base:
        base.text_factory = lambda raw: raw.decode("utf-8", "replace")
        try:
            base.execute("PRAGMA writable_schema=ON")  # a file cut short is refused as a whole otherwise
            made = base.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
        except sqlite3.DatabaseError:
            return {}
        for name, sql in made:
            try:
                columns = base.execute(f'PRAGMA table_info("{name}")').fetchall()
            except sqlite3.DatabaseError:
                continue
            rows, every = _rows(base, name)
            tables[name] = {"sql": sql, "columns": [row[1] for row in columns], "key": [row[0] for row in columns if row[5]],
                            "full": [row[0] for row in columns if row[3] or row[5]], "rows": rows, "all": every}
    return tables


def _sound(name, table, sound) -> dict[tuple, tuple]:
    """{key: row} of the rows that are what they should be, in the order they were written. Of a page that is gone comes a row
    without what must be in it, or a text full of zeros."""
    return {tuple(row[at] for at in table["key"]) or (rowid,): row for rowid, row in sorted(table["rows"].items())
            if all(row[at] is not None for at in table["full"]) and not any(isinstance(value, str) and "\0" in value for value in row)
            and (not sound or sound(name, dict(zip(table["columns"], row))))}


def mend(path, copies=(), sound=None, apart=()) -> dict:
    """The database at path, put right. copies: the newest first. sound(table, row as a dict): whether a row that was read is what
    it should be. apart: pairs of tables that never have the same key both. When it cannot be done, it raises and nothing has
    changed. Returns {"kept": {table: rows of its own}, "copied": {table: rows of the copy}, "copy": the one they are from,
    "all": the tables of which nothing was unreadable, "aside": where the damaged file is}."""
    path = Path(path)
    aside = path.with_name(f"{path.stem}.damaged-{datetime.now():%Y-%m-%d-%H%M%S}{path.suffix}")
    work, fresh = path.with_name(path.name + ".mending"), path.with_name(path.name + ".new")
    for left in (work, fresh):
        _away(left)
    try:
        for rest in ("", "-wal"):  # the last changes may still be in the second
            if Path(f"{path}{rest}").exists():
                shutil.copyfile(f"{path}{rest}", f"{work}{rest}")
        own = _read(work) if work.exists() else {}
        last, theirs = next(((Path(one), found) for one in copies if (found := _read(one, finished=True))), (None, {}))
        good = {name: _sound(name, table, sound) for name, table in own.items()}
        every = {name for name, table in own.items() if table["all"] and len(good[name]) == len(table["rows"])}
        more = {}
        for name, table in theirs.items():
            if name in every or name in own and not set(table["columns"]) <= set(own[name]["columns"]):
                continue
            elsewhere = {key for pair in apart if name in pair for other in pair if other != name for key in good.get(other, ())}
            more[name] = {key: row for key, row in _sound(name, table, sound).items() if key not in good.get(name, ()) and key not in elsewhere}
        with closing(sqlite3.connect(fresh)) as base, base:
            for name, table in {**theirs, **own}.items():
                base.execute(table["sql"])
                for columns, rows in ((theirs[name]["columns"] if name in more else [], more.get(name)), (table["columns"], good.get(name))):
                    if rows:
                        names = ", ".join(f'"{column}"' for column in columns)
                        base.executemany(f'INSERT INTO "{name}" ({names}) VALUES ({", ".join("?" * len(columns))})', rows.values())
        if path.exists():
            os.replace(path, aside)
        for rest in ("-wal", "-shm"):
            folders.remove(f"{path}{rest}")
        os.replace(fresh, path)
        copied = {name: len(rows) for name, rows in more.items()}
        return {"kept": {name: len(rows) for name, rows in good.items()}, "copied": copied, "copy": last if any(copied.values()) else None,
                "all": every, "aside": aside}
    finally:
        for left in (work, fresh):
            _away(left)


def _away(path):
    for rest in ("", "-wal", "-shm", "-journal"):
        folders.remove(f"{path}{rest}")


def _others(data):
    return [path for mask in OTHERS for path in sorted(Path(data).glob(mask))]


def copy_others(data, folder, keep) -> None:
    """Once a day a copy of each, for as many days as the chats have. A damaged one is not copied over the good ones."""
    if keep <= 0:
        return
    today = Path(folder) / DAYS.replace("????-??-??", f"{datetime.now():%Y-%m-%d}")
    for path in _others(data):
        target = today / path.relative_to(data)
        if not target.exists():
            copy(path, target)
    for old in sorted(Path(folder).glob(DAYS))[:-keep]:
        folders.remove(old)


def mend_others(data, folder) -> list[tuple[Path, dict]]:
    """Those that are damaged, put right: [(which, what mend says of it)]."""
    done = []
    for path in _others(data):
        if not whole(path):
            copies = [day / path.relative_to(data) for day in sorted(Path(folder).glob(DAYS), reverse=True)]
            done.append((path, mend(path, [one for one in copies if one.exists()])))
    return done
