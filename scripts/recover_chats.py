"""Find chats deleted from Workroom Agent's sessions.sqlite3 and save them so they can be put back.

SQLite in WAL mode keeps recent changes in sessions.sqlite3-wal; each committed transaction
there is an older state of the database. The script opens the database as it stood after
each of those commits, lists the chats that existed then but not now, and saves each to a
JSON file. It works only on a COPY of the data folder; the live files are never opened,
except by --restore, which needs Workroom Agent closed.

    python scripts/recover_chats.py find   "<copy of the data folder>"
    python scripts/recover_chats.py restore "<recovered .json>" "<live data folder>"
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import struct
import sys
import tempfile
from pathlib import Path


def commit_ends(wal: bytes):
    """Byte offsets at which each committed transaction in the WAL ends, oldest first."""
    if len(wal) < 32:
        return []
    magic, _version, page_size, _sequence, salt1, salt2 = struct.unpack(">IIIIII", wal[:24])
    if magic not in (0x377F0682, 0x377F0683) or not page_size:
        return []
    frame, offset, ends = 24 + page_size, 32, []
    while offset + frame <= len(wal):
        _page, size, first, second = struct.unpack(">IIII", wal[offset:offset + 16])
        if (first, second) != (salt1, salt2):
            break
        offset += frame
        if size:  # a commit frame records the database size after the transaction
            ends.append(offset)
    return ends


def rows_at(database: Path, wal: bytes, end: int, work: Path):
    folder = Path(tempfile.mkdtemp(dir=work))
    try:
        shutil.copyfile(database, folder / "state.sqlite3")
        if end:
            (folder / "state.sqlite3-wal").write_bytes(wal[:end])
        connection = sqlite3.connect(folder / "state.sqlite3")
        try:
            return connection.execute("SELECT id, updated, data FROM sessions").fetchall()
        finally:
            connection.close()
    except sqlite3.DatabaseError:
        return []
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def loose_sessions(blob: bytes):
    """Chats still readable in freed pages: a JSON object that starts like a saved chat."""
    decoder, found, start = json.JSONDecoder(), [], 0
    while True:
        start = blob.find(b'{"id": "', start)
        if start < 0:
            return found
        text = blob[start:start + 8_000_000].decode("utf-8", "ignore")
        try:
            value, _ = decoder.raw_decode(text)
            if isinstance(value, dict) and isinstance(value.get("messages"), list) and value.get("id"):
                found.append(value)
        except ValueError:
            pass
        start += 8


def find(folder: Path):
    database, wal_path = folder / "sessions.sqlite3", folder / "sessions.sqlite3-wal"
    if not database.is_file():
        sys.exit(f"No sessions.sqlite3 in {folder}")
    wal = wal_path.read_bytes() if wal_path.is_file() else b""
    out = folder / "recovered"
    out.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp())
    try:
        ends = commit_ends(wal)
        current = {row[0] for row in rows_at(database, wal, ends[-1] if ends else 0, work)}
        print(f"Chats now: {len(current)}; older states in the journal: {len(ends)}")
        best = {}
        for end in [0, *ends]:
            for identifier, updated, data in rows_at(database, wal, end, work):
                if identifier in current:
                    continue
                try:
                    session = json.loads(data)
                except ValueError:
                    continue
                if len(session.get("messages") or []) >= len((best.get(identifier) or {}).get("messages") or []):
                    best[identifier] = session
        for blob in (wal, database.read_bytes()):
            for session in loose_sessions(blob):
                if session["id"] not in current and len(session["messages"]) > len((best.get(session["id"]) or {}).get("messages") or []):
                    best[session["id"]] = session
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not best:
        print("No deleted chat was found in this copy.")
        return
    for identifier, session in best.items():
        path = out / f"{identifier}.json"
        path.write_text(json.dumps(session, ensure_ascii=False, indent=1), encoding="utf-8")
        first = next((row.get("text", "") for row in session.get("messages", []) if row.get("role") == "user"), "")
        print(f"\nFOUND {identifier}\n  title: {session.get('title') or '(untitled)'}\n  updated: {session.get('updated')}"
              f"\n  messages: {len(session.get('messages') or [])}\n  first message: {first[:120]!r}\n  saved: {path}")


def restore(file: Path, folder: Path):
    session = json.loads(file.read_text(encoding="utf-8"))
    session["status"] = "idle"
    session.pop("question", None)
    database = folder / "sessions.sqlite3"
    if (folder / "desktop.lock").exists():
        print("Close Workroom Agent first: it keeps the database open and would overwrite the change.")
    connection = sqlite3.connect(database)
    try:
        with connection:
            connection.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?)",
                               (session["id"], session.get("updated", ""), json.dumps(session, ensure_ascii=False)))
    finally:
        connection.close()
    print(f"Restored {session['id']} ({session.get('title') or 'untitled'}) into {database}")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "find":
        find(Path(sys.argv[2]).resolve())
    elif len(sys.argv) == 4 and sys.argv[1] == "restore":
        restore(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    else:
        print(__doc__)
