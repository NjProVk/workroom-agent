"""The journal of a security program: one line for every network action of its chats and every refusal.

Lines are only added (journal.jsonl in the program's folder). Each carries the print (SHA-256) of the
line before it, and the last line's number and print stand in a file beside it, so a line changed,
taken out or put in later shows, and so does an end that was cut off. That tells of an accident or a
late correction; the computer's owner can write the whole chain anew, so it proves nothing against
them. Keys, tokens, passwords, cookies and logins are replaced before a line is written.

Lines are written by a thread of the journal's own: nobody waits for the disk. When the disk refuses
them, failed says why, and the program lets nothing through until they are written.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import queue
import re
import threading

from sim_gui.engine.secret_mask import FORMATS

# machine: the user's other computer the action came from; none: this one. run, scheme, round: the run
# of a scheme the chat works in, the scheme's name, and which time its block works.
FIELDS = ("n", "at", "chat", "title", "run", "scheme", "round", "who", "machine", "tool", "method", "target", "kind", "result", "rule", "note", "before",
          "print")
HIDDEN = "***"
HEADER = re.compile(r"(?im)\b((?:proxy-)?authorization|(?:set-)?cookie|x-api-key|x-auth-token)(\s*[:=]\s*)[^\r\n]+")
PARAMETER = re.compile(r"(?i)([?&;](?:[\w.-]*(?:token|secret|password|passwd|session|signature|api[_-]?key|jwt)[\w.-]*|key|sig|auth|code|pwd)=)[^&#\s]+")
BLOCK = 65536
LOOKED, CHOICES = 50000, 100  # lines looked through for whose they are, and how many chats and runs are offered
KEPT, READ = 2000, 8000  # characters of a field that are written, and that are looked through for a secret


def masked(text) -> str:
    """The text without the secrets it may hold."""
    text = str(text if text is not None else "")
    for pattern, group in FORMATS:
        text = pattern.sub(lambda match: match.group(0)[:match.start(group) - match.start()] + HIDDEN
                           + match.group(0)[match.end(group) - match.start():], text)
    return PARAMETER.sub(r"\1" + HIDDEN, HEADER.sub(r"\1\2" + HIDDEN, text))


def print_of(row: dict) -> str:
    text = json.dumps({key: value for key, value in row.items() if key != "print"}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


class Journal:
    def __init__(self, folder):
        self.path = Path(folder) / "journal.jsonl"
        self.head = Path(folder) / "journal-head.json"
        self.failed = ""
        self.waiting = queue.Queue()
        self.lock = threading.Lock()
        self.thread = None
        self.last = None  # (number, print) of the last line; read when the first one is added

    # Writing ----------------------------------------------------------------------------------
    def add(self, **fields):
        row = {"at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
               **{key: fields[key] if isinstance(fields[key], int) else masked(str(fields[key])[:READ])[:KEPT]
                  for key in FIELDS if fields.get(key) not in (None, "")}}
        self.waiting.put(row)
        with self.lock:
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.write, name="program-journal", daemon=True)
                self.thread.start()

    def write(self):
        kept = []  # lines the disk refused: tried again with the next ones
        while True:
            row = self.waiting.get()
            batch, end = ([] if row is None else [row]), row is None
            while not end:
                try:
                    row = self.waiting.get_nowait()
                except queue.Empty:
                    break
                if row is None:
                    end = True
                else:
                    batch.append(row)
            kept += batch
            try:
                if kept:
                    self.append(kept)
                    kept = []
                self.failed = ""
            except OSError as exc:
                self.failed = f"{type(exc).__name__}: {exc}"[:300]
            for _ in range(len(batch) + end):
                self.waiting.task_done()
            if end:
                return

    def append(self, rows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.last is None:
            self.last = self.ending()
        number, before = self.last
        lines = []
        for row in rows:
            number += 1
            row = {"n": number, **row, "before": before}
            row["print"] = before = print_of(row)
            lines.append(json.dumps(row, ensure_ascii=False) + "\n")
        with self.path.open("a", encoding="utf-8", newline="\n") as target:
            target.write("".join(lines))
        if os.name != "nt" and number == len(rows):
            os.chmod(self.path, 0o600)  # what was tested and what was found is nobody else's to read
        self.last = (number, before)
        temporary = self.head.with_suffix(".tmp")
        temporary.write_text(json.dumps({"n": number, "print": before}), encoding="utf-8")
        temporary.replace(self.head)

    def ending(self) -> tuple[int, str]:
        """Where the journal goes on from. A last line without its end was cut by a crash while it was
        written, never a whole line: it goes."""
        if not self.path.exists():
            return 0, ""
        with self.path.open("r+b") as source:
            size = source.seek(0, os.SEEK_END)
            at = size
            tail = b""
            while at > 0 and b"\n" not in tail:
                at = max(0, at - BLOCK)
                source.seek(at)
                tail = source.read(size - at)
            if tail and not tail.endswith(b"\n"):
                source.truncate(size - (len(tail) - tail.rfind(b"\n") - 1))
        for line in self.backwards():
            try:
                row = json.loads(line)
                return int(row["n"]), str(row["print"])
            except (ValueError, KeyError, TypeError):
                break
        return sum(1 for _ in self.backwards()), ""

    def flush(self):
        if self.thread is not None and self.thread.is_alive():
            self.waiting.join()

    def close(self):
        if self.thread is not None and self.thread.is_alive():
            self.waiting.put(None)
            self.thread.join(5)

    # Reading ----------------------------------------------------------------------------------
    def backwards(self):
        """The lines, the newest first, without reading a long journal whole."""
        if not self.path.exists():
            return
        with self.path.open("rb") as source:
            at, rest = source.seek(0, os.SEEK_END), b""
            while at > 0:
                size = min(BLOCK, at)
                at -= size
                source.seek(at)
                lines = (source.read(size) + rest).split(b"\n")
                rest = lines[0]
                for line in reversed(lines[1:]):
                    if line.strip():
                        yield line.decode("utf-8", "replace")
            if rest.strip():
                yield rest.decode("utf-8", "replace")

    def view(self, limit=200, before=None, text="", only=(), **filters) -> dict:
        """The page's lines, the newest first; before: only those with a smaller number; only: the results wanted."""
        self.flush()
        wanted = {key: str(value) for key, value in filters.items() if key in FIELDS and value not in (None, "")}
        words = str(text or "").casefold()
        rows = []
        for line in self.backwards():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or (before is not None and int(row.get("n") or 0) >= int(before)):
                continue
            if any(str(row.get(key, "")) != value for key, value in wanted.items()) or (only and row.get("result") not in only):
                continue
            if words and words not in " ".join(str(row.get(key, "")) for key in ("target", "who", "scheme", "machine", "tool", "rule", "note", "title")).casefold():
                continue
            if len(rows) >= limit:
                return {"rows": rows, "more": True}
            rows.append(row)
        return {"rows": rows, "more": False}

    def places(self) -> dict:
        """Whose lines the page may choose among: {"chats": [{"id", "title"}], "runs": [{"id", "scheme",
        "rounds"}]}, the latest first, out of the last LOOKED lines."""
        self.flush()
        chats, runs = {}, {}
        for number, line in enumerate(self.backwards()):
            if number >= LOOKED:
                break
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("chat"):
                chats.setdefault(row["chat"], {"id": row["chat"], "title": row.get("title") or ""})
            if row.get("run"):
                run = runs.setdefault(row["run"], {"id": row["run"], "scheme": row.get("scheme") or "", "rounds": 1})
                run["rounds"] = max(run["rounds"], int(row.get("round") or 1))
        return {"chats": list(chats.values())[:CHOICES], "runs": list(runs.values())[:CHOICES]}

    def count(self, chat) -> dict:
        """How many of the last LOOKED lines are the chat's, and how many of those are refusals."""
        self.flush()
        lines = refused = 0
        for number, line in enumerate(self.backwards()):
            if number >= LOOKED:
                break
            if f'"chat": "{chat}"' in line:
                lines, refused = lines + 1, refused + ('"result": "refused"' in line)
        return {"lines": lines, "refused": refused}

    def check(self) -> dict:
        """Whether the lines are the ones that were written: {"ok", "lines", "line": the first that is not}."""
        self.flush()
        before, count, wrong = "", 0, 0
        if self.path.exists():
            with self.path.open(encoding="utf-8", errors="replace") as source:
                for line in source:
                    if not line.strip():
                        continue
                    count += 1
                    try:
                        row = json.loads(line)
                        fits = row["n"] == count and row["before"] == before and row["print"] == print_of(row)
                        before = row["print"]
                    except (ValueError, KeyError, TypeError):
                        fits = False
                    if not fits and not wrong:
                        wrong = count
        try:
            last = json.loads(self.head.read_text(encoding="utf-8"))["n"]
        except (OSError, ValueError, KeyError, TypeError):
            last = 0
        if not wrong and count < last:
            wrong = count + 1
        return {"ok": not wrong, "lines": count, "line": wrong}

    def export(self, kind="jsonl") -> str:
        self.flush()
        text = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
        if kind != "csv":
            return text
        table = io.StringIO()
        writer = csv.DictWriter(table, FIELDS, extrasaction="ignore", lineterminator="\r\n")
        writer.writeheader()
        for line in text.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            # A cell that begins like a formula would run in a spreadsheet: an address is the target's to choose.
            writer.writerow({key: "'" + value if isinstance(value, str) and value[:1] in "=+-@\t\r" else value for key, value in row.items()})
        return "\ufeff" + table.getvalue()  # with it, a spreadsheet reads the letters right
