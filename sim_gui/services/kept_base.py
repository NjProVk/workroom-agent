"""A database of the app's own that cannot be read any more: a failing disk, a write cut off, somebody's cleaning. What can still
be read of it goes into a new one, what cannot comes from its last copy, and the damaged file is put aside as it is."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import shutil
import sqlite3
import time

from agent_sim.core import folders

GAP = 100_000  # rows between two bad places that are asked for one by one
PATIENCE = 10  # seconds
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


def _missing(own, good) -> dict[str, set | None]:
    """{table: the keys of the records that cannot be read; None when not even those are known} of the tables that lack something."""
    lack = {}
    for name, table in own.items():
        keys = {tuple(row[at] for at in table["key"]) or (rowid,) for rowid, row in table["rows"].items()}
        if not table["all"] or None in {one for key in keys for one in key}:
            lack[name] = None
        elif len(good[name]) < len(table["rows"]):
            lack[name] = keys - set(good[name])
    return lack


def mend(path, copies=(), sound=None, apart=()) -> dict:
    """The database at path, put right, or made anew when it is gone. copies: the newest first. sound(table, row as a dict): whether
    a row that was read is what it should be. apart: pairs of tables that never have the same key both. A record that is known to
    have been deleted does not come back with the copy. The database is in its place all the while, as it was or as it is now; when
    it cannot be put right, it raises and nothing has changed. Returns {"kept": {table: rows of its own}, "copied": {table: rows of
    the copies}, "copy": the newest they are from, "all": the tables of which nothing was unreadable, "aside": where the damaged
    file is, None when there was none}."""
    path = Path(path)
    there = path.exists() and path.stat().st_size > 0
    aside = path.with_name(f"{path.stem}.damaged-{datetime.now():%Y-%m-%d-%H%M%S}{path.suffix}")
    work, fresh = _free(path, ".mending"), _free(path, ".new")
    try:
        for rest in ("", "-wal") if there else ():  # the last changes may still be in the second
            if Path(f"{path}{rest}").exists():
                shutil.copyfile(f"{path}{rest}", f"{work}{rest}")
        own = _read(work) if there else {}
        good = {name: _sound(name, table, sound) for name, table in own.items()}
        lack, more, last = _missing(own, good), {}, None
        made = {name: table["sql"] for name, table in own.items()}
        for one in copies if lack or not own else ():
            theirs = _read(one, finished=True)
            for name, table in theirs.items():
                made.setdefault(name, table["sql"])
                if name in own and (name not in lack or not set(table["columns"]) <= set(own[name]["columns"])):
                    continue
                other = {key for pair in apart if name in pair for near in pair if near != name for key in (*good.get(near, ()), *more.get(near, ()))}
                for key, row in _sound(name, table, sound).items():
                    if key not in good.get(name, ()) and key not in more.get(name, ()) and key not in other and (lack.get(name) is None or key in lack[name]):
                        more.setdefault(name, {})[key] = dict(zip(table["columns"], row))
                        last = last or Path(one)
            if theirs and all(table["all"] for table in theirs.values()):
                break  # an older one would bring back what was deleted since
        with closing(sqlite3.connect(fresh)) as base, base:
            for name, sql in made.items():
                base.execute(sql)
                for row in (*more.get(name, {}).values(), *(dict(zip(own[name]["columns"], row)) for row in good.get(name, {}).values())):
                    names = ", ".join(f'"{column}"' for column in row)
                    base.execute(f'INSERT INTO "{name}" ({names}) VALUES ({", ".join("?" * len(row))})', tuple(row.values()))
        _put(fresh, path, aside, there)
        return {"kept": {name: len(rows) for name, rows in good.items()}, "copied": {name: len(rows) for name, rows in more.items()}, "copy": last,
                "all": set(own) - set(lack), "aside": aside if there else None}
    finally:
        for left in (work, fresh):
            _away(left)


def _put(fresh, path, aside, there) -> None:
    """The new file takes the place of the old one in one step, and the old one is kept aside. What has just been written is
    often looked through by another program (an antivirus, the search of the system), which holds it for a moment."""
    set_aside = []
    try:
        if there:
            shutil.copyfile(path, aside)
        for rest in ("-wal", "-shm"):  # of the old file: they would be read into the new one
            if Path(f"{path}{rest}").exists():
                os.replace(f"{path}{rest}", f"{aside}{rest}")
                set_aside.append(rest)
        until = time.monotonic() + PATIENCE
        while True:
            try:
                return os.replace(fresh, path)
            except PermissionError:
                if time.monotonic() > until:
                    raise
                time.sleep(0.1)
    except OSError:
        for rest in set_aside:
            os.replace(f"{aside}{rest}", f"{path}{rest}")
        folders.remove(aside)
        raise


def _free(path, ending) -> Path:
    """A name beside the database that is free: what an earlier time left there may still be held."""
    for number in range(1000):
        name = path.with_name(f"{path.name}{ending}{number or ''}")
        _away(name)
        if not name.exists():
            return name
    raise FileExistsError(str(path) + ending)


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
    days, done = sorted(Path(folder).glob(DAYS), reverse=True), []
    # One that is gone while its folder is there was not deleted by the app, which takes the folder along.
    gone = {Path(data, one.relative_to(day)) for day in days[:1] for one in _others(day)}
    for path in sorted({*_others(data), *(one for one in gone if one.parent.is_dir())}):
        copies = [day / path.relative_to(data) for day in days if (day / path.relative_to(data)).exists()]
        if copies and not (path.exists() and path.stat().st_size) or path.exists() and not whole(path):
            done.append((path, mend(path, copies)))
    return done
