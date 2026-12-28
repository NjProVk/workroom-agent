"""SQLite conversation storage; interrupted sessions recover on the next launch.

Deleted chats go to a trash table first; a copy of the whole database is made once a day. A damaged one is put right at the
start (kept_base.py), and one bad record never keeps the app from opening."""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import re
import sqlite3
import threading
import time
import uuid

from . import kept_base, refusals


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


FINISHED = {"completed", "error", "cancelled", "timeout", "interrupted"}
UPSERT ="INSERT INTO sessions VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET updated=excluded.updated,data=excluded.data"


# With which tools a chat began ("began"): their descriptions stand before everything in its requests, so a chat keeps them
# for good, or the model server would read the whole conversation again. 0: a chat of the versions before 0.10; it has the
# tools and the descriptions of then (engine/desktop_tools.py, agent_sim/tools/ask_user_tool.py) and none that came since.
# 1: of 0.10, which had no message_chat (engine/talk_tool.py). The user may give an older chat the tools of now (renew_tools).
BEGAN = 2


def sound(table: str, row: dict) -> bool:
    """Whether a record can be read: a write cut off leaves half of its text."""
    try:
        data = json.loads(row["data"])
    except (KeyError, TypeError, ValueError):
        return False
    return table != "sessions" or isinstance(data, dict) and data.get("id") == row["id"] and isinstance(data.get("messages"), list)


class Store:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "sessions.sqlite3"
        self.suspected = directory / "sessions.sqlite3.damaged"  # found out while the app worked: put right at the next start
        self.mended = None  # what was saved, and how (kept_base.mend)
        self.writer, self.connection = None, None
        # The file once through in large pieces: after a restart of the computer the disk gives it so in half the time that
        # the small ones take which SQLite asks for. Before SQLite opens it: on Linux and macOS a file closed by the same
        # process loses the locks that SQLite holds on it.
        with contextlib.suppress(OSError), open(self.path, "rb", buffering=0) as file:
            while file.read(4 << 20):
                pass
        self.writes = queue.Queue()
        self.failed = ""  # the last write the database refused, for diagnostics
        self.backup_lock = threading.Lock()  # the hourly check and a manual copy never overlap
        if self.copies() and not (self.path.exists() and self.path.stat().st_size):
            return self.mend()  # emptied by a power cut, or gone: it did not begin today
        if self.suspected.exists():
            try:
                return self.mend()
            except (OSError, sqlite3.Error) as exc:  # no room for it now: as much as opens is better than nothing
                print(f"Workroom Agent: the damaged database was not put right: {exc}", flush=True)
        try:
            self.open()
        except sqlite3.DatabaseError as exc:
            if not kept_base.damaged(exc):
                raise
            self.mend()

    def open(self) -> None:
        self.connection = sqlite3.connect(self.path)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=NORMAL")
        self.connection.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, updated TEXT, data TEXT NOT NULL)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        # Deleted chats wait here until restored or until their time runs out.
        self.connection.execute("CREATE TABLE IF NOT EXISTS trash (id TEXT PRIMARY KEY, deleted TEXT NOT NULL, data TEXT NOT NULL, draft TEXT)")
        # The user's own notes (notes_hub.py). They outlive the chats they were taken from.
        self.connection.execute("CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, made TEXT NOT NULL, data TEXT NOT NULL)")
        self.connection.commit()

    def mend(self) -> None:
        """A database that cannot be read, or not all of it: what is whole goes on, the rest comes from the last daily copy."""
        if self.connection is not None:
            self.connection.close()
        self.mended = kept_base.mend(self.path, self.copies(), sound, (("sessions", "trash"),))
        self.suspected.unlink(missing_ok=True)
        self.open()

    def copies(self) -> list[Path]:
        """The daily ones, the newest first."""
        return sorted((self.path.parent / "backups").glob("sessions-????-??-??.sqlite3"), reverse=True)

    def suspect(self, exc=None) -> bool:
        """The database turned out to be damaged while the app works: it is put right at the next start."""
        if exc is not None and not kept_base.damaged(exc):
            return False
        with contextlib.suppress(OSError):
            self.suspected.touch()
        return True

    def list(self) -> list[dict]:
        """The chats, the newest first. This is the first look at them, at the start: what cannot be read is found out here."""
        def read():
            chats = []
            for identifier, data in self.connection.execute("SELECT id, data FROM sessions ORDER BY updated DESC"):
                session = json.loads(data)
                if session["id"] != identifier or not isinstance(session["messages"], list):
                    raise ValueError(identifier)
                chats.append(session)
            return chats
        try:
            return read()
        except (sqlite3.DatabaseError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, sqlite3.DatabaseError) and not kept_base.damaged(exc):
                raise
            self.mend()
            return read()

    def get(self, session_id: str) -> dict:
        row = self.connection.execute("SELECT data FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not row:
            raise ValueError("Session not found")
        return json.loads(row[0])

    def create(self, project: str, options: dict, identifier: str = "") -> dict:
        session = {"id": identifier or uuid.uuid4().hex, "title": "", "project": str(Path(project).resolve()),
                   "created": now(), "updated": now(), "pinned": False, "archived": False,
                   "messages": [], "stats": {}, "options": options, "status": "idle", "began": BEGAN}
        self.save(session)
        return session

    def save(self, session: dict) -> None:
        self.settle()
        self.connection.execute(UPSERT, (session["id"], session["updated"], json.dumps(session, ensure_ascii=False)))
        self.connection.commit()

    def save_later(self, session: dict) -> int:
        """Serialize now, while the caller owns the dict; commit away from the UI thread. Returns the
        size written, by which the caller can tell a large chat."""
        text = json.dumps(session, ensure_ascii=False)
        self.writes.put((session["id"], session["updated"], text))
        # A writer that ended for any reason is started again: a write queued with nobody to take
        # it would be lost, and the next settle() would wait for it forever.
        if self.writer is None or not self.writer.is_alive():
            self.writer = threading.Thread(target=self.write_queued, name="session-writer", daemon=True)
            self.writer.start()
        return len(text)

    def write_queued(self) -> None:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.execute("PRAGMA synchronous=NORMAL")
        try:
            while True:
                row = self.writes.get()
                try:
                    if row is None:
                        return
                    self.write_one(connection, row)
                except Exception as exc:  # noqa: BLE001 - whatever it was, the writer must go on
                    self.failed = f"{type(exc).__name__}: {exc}"
                    print(f"Workroom Agent: chat {row[0]} was not saved: {self.failed}", flush=True)
                finally:
                    self.writes.task_done()
        finally:
            connection.close()

    def write_one(self, connection, row) -> None:
        """One chat's write. A busy or briefly failing database is tried again; one write that still
        fails is reported and the writer goes on, so one bad moment never stops every later save."""
        for attempt in range(5):
            try:
                connection.execute(UPSERT, row)
                connection.commit()
                return
            except sqlite3.Error as exc:
                try:
                    connection.rollback()
                except sqlite3.Error:
                    pass
                if attempt == 4 or self.suspect(exc):
                    self.failed = f"{type(exc).__name__}: {exc}"
                    print(f"Workroom Agent: chat {row[0]} was not saved: {self.failed}", flush=True)
                    return
                time.sleep(0.2 * (attempt + 1))

    def settle(self) -> None:
        """Wait for queued writes so a later delete or read cannot be overtaken."""
        if self.writer is not None:
            self.writes.join()

    def close(self) -> None:
        if self.writer is not None:
            self.writes.put(None)
            self.writer.join(5)
            self.writer = None
        self.connection.close()

    def delete(self, session_id: str) -> None:
        self.settle()
        with self.connection:
            self.connection.execute("DELETE FROM sessions WHERE id=?", (session_id,))
            self.connection.execute("DELETE FROM drafts WHERE id=?", (session_id,))

    def trash(self, session_id: str) -> None:
        """Move a chat to the trash: it leaves the list but can be restored with its draft."""
        self.settle()
        with self.connection:
            row = self.connection.execute("SELECT data FROM sessions WHERE id=?", (session_id,)).fetchone()
            if not row:
                raise ValueError("Session not found")
            draft = self.connection.execute("SELECT data FROM drafts WHERE id=?", (session_id,)).fetchone()
            self.connection.execute("INSERT OR REPLACE INTO trash VALUES (?,?,?,?)",
                                    (session_id, now(), row[0], draft[0] if draft else None))
            self.connection.execute("DELETE FROM sessions WHERE id=?", (session_id,))
            self.connection.execute("DELETE FROM drafts WHERE id=?", (session_id,))

    def in_trash(self) -> set[str]:
        return {identifier for identifier, in self.connection.execute("SELECT id FROM trash")}

    def trashed(self) -> list[dict]:
        """Chats in the trash, newest deletion first, without their messages."""
        rows = []
        for identifier, deleted, data in self.connection.execute("SELECT id, deleted, data FROM trash ORDER BY deleted DESC"):
            try:
                session = json.loads(data)
            except ValueError:
                continue
            rows.append({"id": identifier, "deleted": deleted, "title": session.get("title", ""),
                         "project": session.get("project", ""), "updated": session.get("updated", ""),
                         "branch": (session.get("worktree") or {}).get("branch", ""),
                         "messages": len(session.get("messages") or [])})
        return rows

    def restore(self, session_id: str) -> dict:
        """Put a chat from the trash back in the list, as it was when deleted."""
        self.settle()
        with self.connection:
            row = self.connection.execute("SELECT data, draft FROM trash WHERE id=?", (session_id,)).fetchone()
            if not row:
                raise ValueError("This chat is no longer in the trash")
            session = json.loads(row[0])
            session["status"] = "idle"
            session.pop("question", None)
            self.connection.execute(UPSERT, (session_id, session.get("updated", now()), json.dumps(session, ensure_ascii=False)))
            if row[1]:
                self.connection.execute("INSERT OR REPLACE INTO drafts VALUES (?,?)", (session_id, row[1]))
            self.connection.execute("DELETE FROM trash WHERE id=?", (session_id,))
        return session

    def trash_places(self) -> dict[str, dict]:
        """{id: {"title", "project", "worktree"}} of the chats in the trash: where each worked."""
        rows = self.connection.execute("SELECT id, json_extract(data, '$.title'), json_extract(data, '$.project'), json_extract(data, '$.worktree') "
                                       "FROM trash WHERE json_valid(data)")
        return {row[0]: {"title": row[1] or "", "project": row[2] or "", "worktree": json.loads(row[3]) if row[3] else None} for row in rows}

    def purge(self, session_id: str = "", older_than_days: float | None = None) -> dict[str, dict]:
        """Delete chats from the trash for good: one, everything, or those deleted long enough ago. Returns
        {id: where it worked (see trash_places)}: something of it may be left there."""
        self.settle()
        rows = self.connection.execute("SELECT id, deleted FROM trash").fetchall()
        if session_id:
            chosen = [identifier for identifier, _ in rows if identifier == session_id]
        elif older_than_days is not None:
            limit = datetime.now(timezone.utc).timestamp() - older_than_days * 86400
            chosen = []
            for identifier, deleted in rows:
                try:
                    if datetime.fromisoformat(deleted).timestamp() < limit:
                        chosen.append(identifier)
                except ValueError:
                    chosen.append(identifier)
        else:
            chosen = [identifier for identifier, _ in rows]
        places = self.trash_places() if chosen else {}
        gone = {identifier: places.get(identifier) or {"title": "", "project": "", "worktree": None} for identifier in chosen}
        with self.connection:
            self.connection.executemany("DELETE FROM trash WHERE id=?", [(identifier,) for identifier in chosen])
        return gone

    def backup(self, folder: Path, keep: int) -> Path | None:
        """Today's copy of the database (one a day), keeping the newest `keep` copies.
        Uses its own connections, so it may run away from the UI thread."""
        if keep <= 0:
            return None
        with self.backup_lock:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"sessions-{datetime.now().strftime('%Y-%m-%d')}.sqlite3"
            made = None
            if not target.exists():
                if not kept_base.copy(self.path, target):
                    self.suspect()
                    return None  # and no older copy goes: they are what the base is put right from
                made = target
            kept = sorted(folder.glob("sessions-????-??-??.sqlite3"))
            if kept and not backup_sessions(kept[-1], any_at_all=True):
                return made  # a base without a single chat pushes no older copy out
            for old in kept[:-keep]:
                old.unlink(missing_ok=True)
            return made

    def notes(self) -> list[dict]:
        """The user's notes, the newest first."""
        return [json.loads(row[0]) for row in self.connection.execute("SELECT data FROM notes WHERE json_valid(data) ORDER BY made DESC, rowid DESC")]

    def keep_note(self, note: dict) -> None:
        self.connection.execute("INSERT INTO notes VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                                (note["id"], note["made"], json.dumps(note, ensure_ascii=False)))
        self.connection.commit()

    def drop_note(self, identifier: str) -> None:
        self.connection.execute("DELETE FROM notes WHERE id=?", (identifier,))
        self.connection.commit()

    def drafts(self) -> dict:
        return {row[0]: json.loads(row[1]) for row in self.connection.execute("SELECT id,data FROM drafts WHERE json_valid(data)")}

    def save_draft(self, identifier: str, draft: dict) -> None:
        self.connection.execute("INSERT INTO drafts VALUES (?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                                (identifier, json.dumps(draft, ensure_ascii=False)))
        self.connection.commit()


def backup_sessions(path: Path, any_at_all=False) -> list[dict] | bool:
    """The chats saved in a database copy, opened read-only (the copy is never changed). any_at_all: only whether there are."""
    connection = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro&immutable=1", uri=True)  # and nothing is left beside it
    try:
        if any_at_all:
            return any(connection.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() for table in ("sessions", "trash"))
        rows = connection.execute("SELECT data FROM sessions").fetchall()
        try:
            rows += connection.execute("SELECT data FROM trash").fetchall()
        except sqlite3.OperationalError:
            pass  # a copy made before the trash existed
    finally:
        connection.close()
    sessions = {}
    for (data,) in rows:
        try:
            session = json.loads(data)
        except ValueError:
            continue
        if isinstance(session, dict) and session.get("id") and isinstance(session.get("messages"), list):
            sessions.setdefault(session["id"], session)
    return list(sessions.values())


SEAM_WORD_END, SEAM_WORD_START = re.compile(r"[^\W\d_]+$"), re.compile(r"[^\W\d_]+")


def seam(before: str, after: str):
    """How a continued answer joins the part before it: (before, after) to keep, or None when they
    join as they are. Asked to go on from the exact place, a model often begins with the last words
    again ("If this" + "If this letter reached you"), and now and then writes the whole answer anew."""
    start = before.strip()
    again = after.lstrip()
    if len(start) >= 40 and again.startswith(start[:300]):
        return "", again  # written anew from its start: the part it repeats goes
    held = before.rstrip()
    for size in range(min(len(held), len(again), 600), 3, -1):
        if held.endswith(again[:size]) and (size == len(held) or not held[-size - 1].isalnum()):
            return held, again[size:]
    if held != before or again != after or not before or not after:
        return None  # a space or a line break stands at the seam already
    # Stopped in the middle of a word, and the word written again whole (the request to continue
    # asks for that): its first half goes. A whole word followed by a longer one that begins the
    # same way ("the then") is left alone: the longer word must be longer by two letters or more.
    half, whole = SEAM_WORD_END.search(before, max(0, len(before) - 200)), SEAM_WORD_START.match(after)
    if half and whole and len(half.group()) >= 2 and len(whole.group()) >= len(half.group()) + 2 \
            and whole.group().casefold().startswith(half.group().casefold()):
        return before[:half.start()], after
    # Two words that met with nothing between them.
    if before[-1].isalnum() and after[0].isalnum():
        return before + " ", after
    return None


def mend_continuation(message: dict) -> bool:
    """An answer the user stopped and then continued (the bridge marks where it stood): what the
    continuation repeats at the seam is taken out. True when the text before the seam changed."""
    mark = message.pop("continued", None)
    blocks = message.get("blocks") or []
    if not isinstance(mark, dict) or not isinstance(mark.get("block"), int) or not 0 <= mark["block"] < len(blocks):
        return False
    first, length = blocks[mark["block"]], int(mark.get("length") or 0)
    if first.get("type") != "content" or len(first["text"]) < length:
        return False
    if len(first["text"]) > length:  # it went on in the same block
        joined = seam(first["text"][:length], first["text"][length:])
        if joined is None:
            return False
        first["text"] = joined[0] + joined[1]
        return True
    later = next((index for index in range(mark["block"] + 1, len(blocks)) if blocks[index].get("type") == "content"), None)
    # Only reasoning may stand between the two parts: tools mean the agent did more than continue.
    if later is None or any(block.get("type") != "thinking" for block in blocks[mark["block"] + 1:later]):
        return False
    # One answer is one text: the part before the stop joins its continuation, past the reasoning.
    joined = seam(first["text"], blocks[later]["text"]) or (first["text"], blocks[later]["text"])
    blocks[later]["text"] = joined[0] + joined[1]
    del blocks[mark["block"]]
    return True


# How a tool's own words say that it failed or was refused ("Error: …", "Error in edit #1: …"), where the
# engine does not: a result that only begins with the word ("Errors: 0") is not one.
FAILED_RESULT = re.compile(r"\s*(?:(?:error|ошибка)(?::| (?:\w+ing|in|at|on)\b[^\n]*:)|tool call (?:denied|refused)|access denied"
                           r"|the user declined |the action was not carried out)", re.I)


def agents_at_work(session: dict) -> int:
    """How many of a chat's subagents work now. They may go on after the main agent has answered: the chat is idle then."""
    return sum(agent.get("status") == "running" for agent in (session.get("subagents") or {}).values())


def apply_event(session: dict, event: dict) -> None:
    """Project core stream events into a serializable transcript, in stream order."""
    kind, payload = event.get("type"), event.get("payload")
    messages = session["messages"]
    if kind == "file_changes":
        session["changes"] = payload
        return
    if kind in {"subagent_status", "subagent_event"}:
        agents = session.setdefault("subagents", {})
        identifier = payload["id"]
        agent = agents.setdefault(identifier, {"id": identifier, "name": identifier, "status": "running", "messages": [], "stats": {}})
        if kind == "subagent_status":
            run = payload.get("run", 1)
            if agent.get("status") in FINISHED and payload.get("status") == "running" and run <= agent.get("run", 1):
                return  # a late "running" report must not revive a finished run; a follow-up is a new run
            if payload.get("followup") and payload.get("status") == "running" and agent.get("followup_run") != run:
                # The parent continued this subagent: its message joins the subagent's transcript.
                agent["followup_run"] = run
                agent["messages"].append({"id": uuid.uuid4().hex, "role": "user", "text": str(payload["followup"]),
                                          "attachments": [], "images": []})
            agent.update(payload)
            if agent["status"] != "running":
                apply_event(agent, {"type": "turn_finished"})
                agent["status"] = payload["status"]
        else:
            apply_event(agent, payload["event"])
        return
    if kind in {"ready", "status"}:
        if isinstance(payload, dict):
            session["stats"].update(payload)
        return
    if kind == "stats":
        if isinstance(payload, dict):
            if "out_tok" in payload:
                session["stats"]["total_tok"] = session["stats"].get("total_tok", 0) + payload.get("in_tok", 0) + payload["out_tok"]
                # A live turn adds its wall-clock time when it finishes; replayed history has only this figure.
                if "turn_started" not in session["stats"]:
                    session["stats"]["total_elapsed"] = round(session["stats"].get("total_elapsed", 0) + payload.get("elapsed", 0), 2)
                session["stats"]["total_estimated"] = session["stats"].get("total_estimated", False) or payload.get("tps_estimated", False)
            session["stats"].update(payload)
        return
    if kind == "telemetry":
        payload = dict(payload)
        added = payload.pop("cost_add", None)  # a subagent's call: its own price adds up
        if isinstance(added, (int, float)) and not isinstance(added, bool):
            session["stats"]["cost_usd"] = round(session["stats"].get("cost_usd", 0) + added, 8)
        session["stats"].update(payload)
        return
    if kind in {"tool_catalog", "mcp_state", "pause"}:
        session[kind] = payload
        return
    if kind in {"turn_finished", "worker_exit"}:
        session["status"] = "idle"
        session.pop("pause", None)
        session.pop("activity", None)
        session.get("stats", {}).pop("model_wait", None)
        started = session.get("stats", {}).pop("turn_started", None)
        if started:
            spent = max(0.0, time.time() - started)
            session["stats"]["total_elapsed"] = round(session["stats"].get("total_elapsed", 0) + spent, 2)
            if messages and messages[-1]["role"] == "assistant":
                messages[-1]["elapsed"] = round(messages[-1].get("elapsed", 0) + spent, 1)
        if kind == "worker_exit" or not session.get("question", {}).get("subagent_id"):
            session.pop("question", None)
        elif session.get("question"):
            session["question"]["return_status"] = "idle"
        if messages and messages[-1]["role"] == "assistant":
            if kind == "worker_exit" and not messages[-1].get("complete"):
                messages[-1]["interrupted"] = True
            messages[-1]["complete"] = True
            for block in messages[-1]["blocks"]:
                if block.get("state") == "running":
                    block["state"] = "interrupted"
        if kind == "worker_exit":
            session.pop("engine_only", None)
            session["browser_connected"] = False
            for agent in session.get("subagents", {}).values():
                if agent.get("status") == "running":
                    apply_event(agent, {"type": "turn_finished"})
                    agent["status"] = "interrupted"
                # What the user wrote to it and it had not read: the engine is gone, it never will.
                for message in agent.get("messages") or []:
                    if message.get("role") == "steering" and message.pop("pending", None):
                        message["left"] = True
        return
    if kind == "question":
        session["question"] = {**payload, "return_status": session.get("status", "idle")}
        if not (payload.get("subagent_id") and session.get("status") == "idle"):
            session["status"] = "waiting"
        return
    if kind == "question_resolved":
        previous = session.get("question", {}).get("return_status", "running")
        if session.get("question", {}).get("id") == payload.get("id"):
            session.pop("question", None)
            session["status"] = "idle" if previous == "idle" else "running"
        return
    if kind not in {"content", "thinking", "thinking_done", "tool_args", "tool_call", "tool_result", "error", "cancelled", "done", "notice",
                    "thinking_stopped"}:
        return
    if not messages or messages[-1]["role"] != "assistant" or messages[-1].get("complete"):
        messages.append({"id": uuid.uuid4().hex, "role": "assistant", "blocks": [], "complete": False})
    blocks = messages[-1]["blocks"]
    if kind in {"content", "thinking", "tool_call"}:
        session.pop("activity", None)  # the call was written: a running tool has a block of its own to be told by
    if kind in {"content", "thinking"}:
        if blocks and blocks[-1]["type"] == kind:
            blocks[-1]["text"] += str(payload or "")
        else:
            blocks.append({"type": kind, "text": str(payload or "")})
    elif kind == "tool_args":
        # Avoid writing every partial JSON token to the database.
        session["activity"] = str((payload or {}).get("name", "tool"))
    elif kind == "tool_call":
        data = payload if isinstance(payload, dict) else {"name": str(payload)}
        blocks.append({"type": "tool", "name": data.get("name", "tool"), "args": data.get("args", {}),
                       "call_id": data.get("call_id") or data.get("id", ""), "state": "running", "result": ""})
    elif kind == "tool_result":
        data = payload if isinstance(payload, dict) else {"content": str(payload)}
        call_id = data.get("call_id") or data.get("tool_call_id")
        running = [b for b in blocks if b["type"] == "tool" and b["state"] == "running"]
        # By the call's id; by the tool's name only where one side has no id (a result with an id
        # is never given to another call that has its own).
        block = next((b for b in running if call_id and b.get("call_id") == call_id), None) or next(
            (b for b in running if b["name"] == data.get("name") and not (call_id and b.get("call_id"))), None)
        if block is None:
            block = {"type": "tool", "name": data.get("name", "tool"), "args": {}}
            blocks.append(block)
        block["result"] = str(data.get("content", ""))
        if isinstance(data.get("args"), dict):
            block["args"] = data["args"]  # a step the app shows says at the end how it went
        for key in ("output", "media", "result_chars", "result_bytes", "heard"):
            if key in data:
                block[key] = data[key]
        failed = data["failed"] if isinstance(data.get("failed"), bool) else bool(FAILED_RESULT.match(block["result"]))
        block["state"] = "error" if failed else "done"
    elif kind == "error":
        messages[-1]["interrupted"] = True
        blocks.append(refusals.block_of(str(payload)))
    elif kind == "notice":
        if isinstance(payload, dict):
            # A notice in the reader's language (key) with the raw detail beside it, and numbers
            # its words take (params).
            block = {"type": "notice", "text": str(payload.get("detail") or ""), "key": payload.get("key"),
                     "detail": str(payload.get("detail") or "")}
            if isinstance(payload.get("params"), dict):
                block["params"] = payload["params"]
            if payload.get("group"):
                block["group"] = str(payload["group"])
            if payload.get("ended"):
                messages[-1]["ended_as"] = str(payload["ended"])  # why there is no answer, or only its beginning
                if payload["ended"] == "too_long":
                    messages[-1]["interrupted"] = True
            # One of a group (each try of a waiting request) takes the place of the one before it.
            if block.get("group") and blocks and blocks[-1].get("type") == "notice" and blocks[-1].get("group") == block["group"]:
                blocks[-1] = block
            elif block["key"] in refusals.BROKEN:
                refusals.begin_again(blocks, block)
            elif payload.get("before") and blocks and blocks[-1]["type"] in {"content", "thinking"}:
                # About the call whose words are still coming in: over them, not in their middle.
                blocks.insert(len(blocks) - 1, block)
            else:
                blocks.append(block)
        else:
            blocks.append({"type": "notice", "text": str(payload)})
    elif kind == "thinking_stopped":
        # Shown in the reader's language; the text is the fallback.
        blocks.append({"type": "notice", "text": "Reasoning stopped by the user.", "key": "thinkingStopped"})
    elif kind == "cancelled":
        messages[-1]["cancelled"] = True
    elif kind == "done":
        # AgentModel.done is a memory summary including traces; never replace streamed prose with it.
        # A turn the user stopped says so by itself: the engine's note for its memory ("Task completed.
        # [Interrupted by user ...]", in English) is not its answer.
        if not any(b["type"] == "content" for b in blocks) and payload and not any(b["type"] == "tool" for b in blocks) \
                and not messages[-1].get("cancelled") and not messages[-1].get("ended_as"):
            blocks.append({"type": "content", "text": str(payload)})
