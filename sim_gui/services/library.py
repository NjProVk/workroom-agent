"""A project's library: documents the user gives the agent to answer from (Settings ->
Research).

A document (PDF, Word, text, Markdown, a web page) is read into passages that keep their page and
their heading, so an answer can say where each thing stands. The passages are kept in one SQLite
file per project, outside the project, with a full-text index over them; a copy of each file is
kept beside it, and by it is seen that the file was written since (differs). The search is by words (no model needed), by meaning (vectors from an embeddings
address the user names), or both joined.

This module is one library on disk and nothing else: no windows, no threads of its own. Every call
opens the file for itself, so a document being read on one thread and a search on another do not
wait on each other for long.
"""
from __future__ import annotations

from array import array
from contextlib import closing, contextmanager
import hashlib
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
import uuid

from agent_sim.core import text_files

FILE_LIMIT = 200 * 2 ** 20  # one document
DOCS_LIMIT = 500
CHUNK = 1200  # characters of one passage
PAGE_CHARS = 3000  # a "page" of a document that has none (text, a web page)
TEXT_KINDS = {".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".ini", ".xml",
              ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".kt", ".go", ".rs", ".c", ".h", ".cpp", ".hpp", ".cs", ".php", ".rb",
              ".sh", ".ps1", ".bat", ".sql", ".tex", ".srt"}
KINDS = {".pdf": "pdf", ".docx": "docx", ".html": "html", ".htm": "html", **{name: "text" for name in TEXT_KINDS}}
REFRESH = {"": 0, "daily": 24 * 3600, "weekly": 7 * 24 * 3600}
SCHEMA = """
create table if not exists docs (id text primary key, name text, kind text, source text, size integer, pages integer,
    chunks integer, status text, progress real, error text, added real, updated real, refresh text, hash text);
create table if not exists chunks (id integer primary key, doc text, page integer, position integer, heading text, text text);
create index if not exists chunks_doc on chunks (doc, page, position);
create virtual table if not exists chunks_fts using fts5 (text, heading, content='chunks', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2');
create table if not exists vectors (chunk integer primary key, model text, vector blob);
create table if not exists stamps (doc text primary key, size integer, written integer);
"""


class Unreadable(ValueError):
    """Why a document could not be read, as a word the page has a text for ("scan", "empty",
    "fetch") and what goes with it."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code + (":" + detail if detail else ""))


class Known(ValueError):
    """The document is in the library already: which one it is."""

    def __init__(self, text: str, doc: str):
        super().__init__(text)
        self.doc = doc


def folder_key(project: str) -> str:
    """A library's folder name: the project's own name and a mark of its whole path."""
    path = str(Path(project).resolve())
    name = re.sub(r"[^\w.-]+", "-", Path(path).name)[:40].strip("-") or "project"
    return f"{name}-{hashlib.sha1(path.casefold().encode('utf-8')).hexdigest()[:12]}"


def stems(text: str, limit=24) -> list[str]:
    """Word stems to search by: the first six letters outlive most endings."""
    from .notebook import terms
    return terms(text, limit)


# Reading documents ---------------------------------------------------------------------------
def read_pdf(path: Path, progress=None):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValueError("Reading PDF files needs the pypdf package (pip install pypdf)") from None
    reader = PdfReader(str(path))
    total = len(reader.pages)
    for number, page in enumerate(reader.pages, 1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:  # one unreadable page does not lose the document
            text = ""
        if text:
            yield number, "", text
        if progress and (number % 5 == 0 or number == total):
            progress(number / max(1, total), total)
    if progress:
        progress(1.0, total)


WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WORD_PART = 300 * 2 ** 20  # the unpacked text of a Word file is no larger than this


def read_docx(path: Path, progress=None):
    """A Word file is a zip of XML: its paragraphs and tables in order, each with the page Word
    last laid it out on and the heading it stands under. Read with what Python has."""
    import zipfile
    from xml.etree import ElementTree

    def part(archive, name):
        if archive.getinfo(name).file_size > WORD_PART:
            raise ValueError("The Word file is larger than the library reads")
        data = archive.read(name)
        if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data[:2000]:
            raise ValueError("This is not a Word file the library reads")  # a .docx declares no entities
        return ElementTree.fromstring(data)
    try:
        with zipfile.ZipFile(path) as archive:
            body = part(archive, "word/document.xml").find(WORD + "body")
            styles = part(archive, "word/styles.xml") if "word/styles.xml" in archive.namelist() else None
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise ValueError("This is not a Word .docx file (the older .doc is not read)") from exc
    if body is None:
        raise Unreadable("empty")
    # A heading is a paragraph whose style is named "heading N" or "title", whatever the style's own
    # id is in the document's language.
    headings = set()
    for style in styles.iter(WORD + "style") if styles is not None else []:
        name = style.find(WORD + "name")
        if name is not None and re.match(r"(heading|title)", name.get(WORD + "val") or "", re.I):
            headings.add(style.get(WORD + "styleId"))

    def words(node):
        parts = []
        for item in node.iter():
            if item.tag == WORD + "t":
                parts.append(item.text or "")
            elif item.tag == WORD + "tab":
                parts.append("\t")
            elif item.tag == WORD + "br" and item.get(WORD + "type") != "page":
                parts.append("\n")
        return "".join(parts).strip()

    page, heading, breaks = 1, "", False
    children = list(body)
    for index, element in enumerate(children):
        # Word marks where each page began when it last laid the document out.
        turned = sum(1 for _ in element.iter(WORD + "lastRenderedPageBreak")) + sum(
            1 for node in element.iter(WORD + "br") if node.get(WORD + "type") == "page")
        if element.tag == WORD + "p":
            said = words(element)
            style = element.find(f"{WORD}pPr/{WORD}pStyle")
            style = style.get(WORD + "val") if style is not None else ""
            if turned:
                page, breaks = page + turned, True
            if said and (style in headings or re.match(r"(heading|title)", style or "", re.I)):
                heading = said[:200]  # it names the passages under it; it is not a passage itself
            elif said:
                yield page, heading, said
        elif element.tag == WORD + "tbl":
            rows = [" | ".join(words(cell) for cell in row.iter(WORD + "tc")) for row in element.iter(WORD + "tr")]
            said = "\n".join(row for row in rows if row.strip(" |"))
            if said:
                yield page, heading, said
            if turned:
                page, breaks = page + turned, True
        if progress and index % 200 == 0:
            progress(index / max(1, len(children)), page if breaks else 0)
    if progress:
        progress(1.0, page if breaks else 0)


def decode_text(raw: bytes) -> str:
    return text_files.decode(raw)


def read_text(text: str, progress=None):
    """Plain text or Markdown: no pages of its own, so one is counted every few thousand
    characters; a Markdown heading names what follows it."""
    heading, size = "", 0
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        block = block.strip()
        if not block:
            continue
        lines = block.split("\n")
        mark = re.match(r"#{1,6}\s+(.+)", lines[0])
        if mark:
            # The heading names the passages under it; it is not a passage itself.
            heading = mark.group(1).strip()[:200]
            block = "\n".join(lines[1:]).strip()
            if not block:
                continue
        yield size // PAGE_CHARS + 1, heading, block
        size += len(block)
    if progress:
        progress(1.0, 0)


def read_html(source: str, url: str = "", progress=None):
    from .research import page_text
    page = page_text(source, url)
    yield from read_text(page.get("text") or "", progress)


def passages(segments):
    """Passages of about CHUNK characters from a document's pieces; one never crosses a page."""
    page, heading, held = None, "", ""
    position = 0

    def cut(text):
        # A piece far longer than a passage is cut at sentence ends where it can be.
        parts, rest = [], text
        while len(rest) > CHUNK * 1.5:
            at = max(rest.rfind(mark, CHUNK // 2, CHUNK) for mark in (". ", "! ", "? ", "\n", "; "))
            at = at + 1 if at > 0 else CHUNK
            parts.append(rest[:at].strip())
            rest = rest[at:]
        parts.append(rest.strip())
        return [part for part in parts if part]

    for number, title, text in segments:
        if held and (number != page or len(held) + len(text) > CHUNK or title != heading):
            yield page, position, heading, held
            position, held = position + 1, ""
        page, heading = number, title
        for part in cut(text):
            if held and len(held) + len(part) > CHUNK:
                yield page, position, heading, held
                position, held = position + 1, ""
            held = (held + "\n\n" + part) if held else part
    if held:
        yield page, position, heading, held


class Shelf:
    """One project's library."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.files = self.root / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "library.db"
        with self.open() as base:
            base.executescript(SCHEMA)

    @contextmanager
    def open(self):
        """The library's database for one piece of work, and closed after it: a folder is not moved while a file in it is open."""
        with closing(sqlite3.connect(self.db, timeout=30)) as base:
            base.row_factory = sqlite3.Row
            for left in reversed(range(250)):  # two threads make a new library at once: SQLite does not wait for the other here, as it does elsewhere
                try:
                    base.execute("pragma journal_mode=wal")
                    break
                except sqlite3.OperationalError:
                    if not left:
                        raise
                    time.sleep(0.02)
            with base:
                yield base

    # Documents -------------------------------------------------------------------------------
    def docs(self) -> list[dict]:
        with self.open() as base:
            return [dict(row) for row in base.execute("select * from docs order by added")]

    def doc(self, identifier) -> dict | None:
        with self.open() as base:
            row = base.execute("select * from docs where id = ?", (identifier,)).fetchone()
            return dict(row) if row else None

    def stats(self) -> dict:
        with self.open() as base:
            row = base.execute("select count(*), coalesce(sum(pages), 0), coalesce(sum(chunks), 0) from docs where status = 'ready'").fetchone()
            return {"docs": row[0], "pages": row[1], "chunks": row[2]}

    def copy_path(self, row) -> Path:
        suffix = Path(row["name"]).suffix.lower() if row["kind"] != "url" else ".html"
        return self.files / (row["id"] + (suffix if re.fullmatch(r"\.\w{1,8}", suffix) else ".bin"))

    def add_file(self, path) -> dict:
        source = Path(path)
        if not source.is_file():
            raise ValueError("No such file: " + str(path))
        kind = KINDS.get(source.suffix.lower())
        if kind is None:
            raise ValueError(f"{source.name}: this kind of file cannot be read yet (PDF, Word .docx, text, Markdown, HTML)")
        there = source.stat()
        if there.st_size > FILE_LIMIT:
            raise ValueError(f"{source.name} is larger than {FILE_LIMIT // 2 ** 20} MB")
        row = {"id": uuid.uuid4().hex[:12], "name": source.name[:200], "kind": kind, "source": str(source.resolve()), "size": there.st_size,
               "refresh": ""}
        copy = self.copy_path(row)
        shutil.copyfile(source, copy)
        try:
            made = self.insert(row)
        except Exception:
            # Already in the library, or the library is full: the copy just made is not kept.
            copy.unlink(missing_ok=True)
            raise
        self.stamp(row["id"], there)
        return made

    def stamp(self, identifier, there):
        """there: what the disk said of the file before it was copied. One written meanwhile is another one at the next look."""
        with self.open() as base:
            base.execute("insert or replace into stamps values (?, ?, ?)", (identifier, there.st_size, there.st_mtime_ns))

    def stamps(self) -> dict:
        with self.open() as base:
            return {row["doc"]: (row["size"], row["written"]) for row in base.execute("select * from stamps")}

    def differs(self, row, settled=0.0, stamps=None) -> bool:
        """The file is not the one that was read: written since (settled: that many seconds ago or more, not this very moment), or an
        earlier one put back. One that is gone is as it was read; one that was dropped on the page has no place on the disk."""
        if row["kind"] == "url" or str(row["source"]).startswith("upload:"):
            return False
        try:
            there = os.stat(row["source"])
            if 0 <= time.time() - there.st_mtime < settled:
                return False
            seen = (self.stamps() if stamps is None else stamps).get(row["id"])
            if seen is not None:
                return (there.st_size, there.st_mtime_ns) != seen
            copy = os.stat(self.copy_path(row))  # of a version before 0.11.2: the copy bears the time it was made at
        except OSError:
            return False
        if row["status"] == "failed" and there.st_mtime <= (row["updated"] or 0):
            return False
        return there.st_size != copy.st_size or there.st_mtime_ns > copy.st_mtime_ns

    def stale(self, settled=0.0) -> list[dict]:
        """What is to be read: files that are not as they were read, and what the app was closed over."""
        stamps = self.stamps()
        return [row for row in self.docs() if row["status"] in {"queued", "parsing"} or self.differs(row, settled, stamps)]

    def take(self, row, again=False) -> bool:
        """The file as it is now in place of the copy it was read from. False: there is nothing new in it, or it is not to be had
        now (another program holds it), and what was read stays."""
        if str(row["source"]).startswith("upload:") or not again and not self.differs(row):
            return False
        copy = self.copy_path(row)
        part = copy.with_name(copy.name + ".new")
        try:
            there = os.stat(row["source"])
            if there.st_size > FILE_LIMIT:
                self.stamp(row["id"], there)
                raise ValueError(f"{row['name']} is larger than {FILE_LIMIT // 2 ** 20} MB")
            shutil.copyfile(row["source"], part)
            new = hashlib.sha1(part.read_bytes()).hexdigest() != row["hash"]
            os.replace(part, copy)
        except OSError:
            part.unlink(missing_ok=True)
            return False
        self.stamp(row["id"], there)
        self.set(row["id"], size=there.st_size)
        return new

    def add_url(self, url: str, refresh: str = "") -> dict:
        url = str(url or "").strip()
        if not re.fullmatch(r"https?://[^\s/]+\S*", url) or len(url) > 2000:
            raise ValueError("An address starts with http:// or https://")
        name = re.sub(r"^https?://(www\.)?", "", url).rstrip("/")[:200]
        return self.insert({"id": uuid.uuid4().hex[:12], "name": name, "kind": "url", "source": url, "size": 0,
                            "refresh": refresh if refresh in REFRESH else ""})

    def insert(self, row) -> dict:
        with self.open() as base:
            if base.execute("select count(*) from docs").fetchone()[0] >= DOCS_LIMIT:
                raise ValueError(f"At most {DOCS_LIMIT} documents in one library")
            if there := base.execute("select id from docs where source = ?", (row["source"],)).fetchone():
                raise Known(f"{row['name']} is in the library already", there["id"])
            now = time.time()
            base.execute("insert into docs values (?, ?, ?, ?, ?, 0, 0, 'queued', 0, '', ?, ?, ?, '')",
                         (row["id"], row["name"], row["kind"], row["source"], row["size"], now, now, row["refresh"]))
        return self.doc(row["id"])

    def moved(self, place):
        """place(source): where a document's file is, now that the project's folder is elsewhere."""
        rows = [(place(row["source"]), row["id"]) for row in self.docs() if row["kind"] != "url"]
        with self.open() as base:
            base.executemany("update docs set source = ? where id = ?", rows)

    def adopt(self, other, place):
        """The documents of another library that are not in this one, with all that was read in them. place: see moved."""
        here, stamps = {row["source"] for row in self.docs()}, other.stamps()
        for row in other.docs():
            source = row["source"] if row["kind"] == "url" else place(row["source"])
            if source in here:
                continue
            for copy in other.files.glob(row["id"] + ".*"):
                shutil.copyfile(copy, self.files / copy.name)
            with other.open() as base:
                chunks = base.execute("select c.*, v.model, v.vector from chunks c left join vectors v on v.chunk = c.id where c.doc = ? order by c.id",
                                      (row["id"],)).fetchall()
            with self.open() as base:
                base.execute(f"insert into docs values ({', '.join('?' * len(row))})", tuple({**row, "source": source}.values()))
                if row["id"] in stamps:
                    base.execute("insert or replace into stamps values (?, ?, ?)", (row["id"], *stamps[row["id"]]))
                for one in chunks:
                    chunk = base.execute("insert into chunks (doc, page, position, heading, text) values (?, ?, ?, ?, ?)",
                                         (one["doc"], one["page"], one["position"], one["heading"], one["text"])).lastrowid
                    base.execute("insert into chunks_fts (rowid, text, heading) values (?, ?, ?)", (chunk, one["text"], one["heading"]))
                    if one["vector"] is not None:
                        base.execute("insert into vectors values (?, ?, ?)", (chunk, one["model"], one["vector"]))

    def set(self, identifier, **values):
        if not values:
            return
        with self.open() as base:
            base.execute(f"update docs set {', '.join(key + ' = ?' for key in values)} where id = ?", (*values.values(), identifier))

    def clear_chunks(self, base, identifier):
        rows = base.execute("select id, text, heading from chunks where doc = ?", (identifier,)).fetchall()
        for row in rows:
            base.execute("insert into chunks_fts (chunks_fts, rowid, text, heading) values ('delete', ?, ?, ?)", (row["id"], row["text"], row["heading"]))
        base.execute("delete from vectors where chunk in (select id from chunks where doc = ?)", (identifier,))
        base.execute("delete from chunks where doc = ?", (identifier,))

    def remove(self, identifier):
        row = self.doc(identifier)
        if row is None:
            return
        with self.open() as base:
            self.clear_chunks(base, identifier)
            base.execute("delete from docs where id = ?", (identifier,))
            base.execute("delete from stamps where doc = ?", (identifier,))
        # Every copy of it: a web page that turned out to be a PDF is kept as <id>.pdf, not <id>.html.
        for copy in [self.copy_path(row), *self.files.glob(row["id"] + ".*")]:
            try:
                copy.unlink(missing_ok=True)
            except OSError:
                pass

    def due(self, now=None) -> list[dict]:
        """Web pages whose time to be fetched again has come."""
        now = now or time.time()
        return [row for row in self.docs() if row["kind"] == "url" and REFRESH.get(row["refresh"] or "", 0)
                and row["status"] in {"ready", "failed"} and now - (row["updated"] or 0) >= REFRESH[row["refresh"]]]

    # Reading a document into passages ---------------------------------------------------------
    def read(self, identifier, fetch=None, stopped=None, changed=None, again=False):
        """Read the document into passages, a file as it is now: nothing is done for one that has the words it was read with, unless
        again. fetch(url) -> (bytes, content type) brings a web page; stopped() ends the reading early; changed() is called as the
        progress moves. The passages of before are there until the new ones are."""
        row = self.doc(identifier)
        if row is None:
            return
        try:
            new = row["kind"] != "url" and self.take(row, again)
        except ValueError as exc:
            return self.set(identifier, status="failed", progress=0.0, error=str(exc), updated=time.time())
        if row["kind"] != "url" and not new and not again and row["status"] == "ready":
            return
        self.set(identifier, status="parsing", progress=0.0, error="")
        if changed:
            changed()
        pages_known = {"count": 0}

        def progress(share, pages):
            pages_known["count"] = pages or pages_known["count"]
            if stopped and stopped():
                raise InterruptedError
            self.set(identifier, progress=round(min(0.99, share), 3))
            if changed:
                changed()
        try:
            copy, kind = self.copy_path(row), row["kind"]
            if kind == "url":
                body, content_type = fetch(row["source"])
                if len(body) > FILE_LIMIT:
                    raise ValueError("The page is larger than the library takes")
                copy = copy.with_suffix(".pdf" if "pdf" in content_type or body[:5] == b"%PDF-" else ".html")
                copy.write_bytes(body)
                self.set(identifier, size=len(body))
                kind = "pdf" if copy.suffix == ".pdf" else "html"
            mark = hashlib.sha1(copy.read_bytes()).hexdigest()
            if kind == "pdf":
                segments = read_pdf(copy, progress)
            elif kind == "docx":
                segments = read_docx(copy, progress)
            elif kind == "html":
                from .research import decode
                segments = read_html(decode(copy.read_bytes()), row["source"] if row["kind"] == "url" else "", progress)
            else:
                segments = read_text(decode_text(copy.read_bytes()), progress)
            rows = list(passages(segments))
            if not rows:
                # A scanned PDF has pictures of its pages, not their text.
                raise Unreadable("scan" if kind == "pdf" else "empty")
            pages = pages_known["count"] or max(page or 1 for page, *_rest in rows)
            with self.open() as base:
                self.clear_chunks(base, identifier)
                for page, position, heading, text in rows:
                    cursor = base.execute("insert into chunks (doc, page, position, heading, text) values (?, ?, ?, ?, ?)",
                                          (identifier, page, position, heading, text))
                    base.execute("insert into chunks_fts (rowid, text, heading) values (?, ?, ?)", (cursor.lastrowid, text, heading))
                base.execute("update docs set status = 'ready', progress = 1, pages = ?, chunks = ?, updated = ?, hash = ?, error = '' where id = ?",
                             (pages, len(rows), time.time(), mark, identifier))
        except InterruptedError:
            self.set(identifier, status="queued", progress=0.0)
        except Exception as exc:
            self.set(identifier, status="failed", progress=0.0, error=str(exc)[:400] or type(exc).__name__, updated=time.time())
        if changed:
            changed()

    # Search ----------------------------------------------------------------------------------
    def by_words(self, query: str, limit=12) -> list[int]:
        words = stems(query)
        if not words:
            return []
        match = " OR ".join('"' + word.replace('"', "") + '"*' for word in words)
        with self.open() as base:
            try:
                rows = base.execute("select rowid from chunks_fts where chunks_fts match ? order by bm25(chunks_fts, 1.0, 2.0) limit ?",
                                    (match, limit)).fetchall()
            except sqlite3.OperationalError:
                return []
        return [row[0] for row in rows]

    def by_vector(self, vector, model: str, limit=12) -> list[int]:
        query = list(vector)
        size = math.sqrt(sum(value * value for value in query)) or 1.0
        scored = []
        with self.open() as base:
            rows = base.execute("select chunk, vector from vectors where model = ?", (model,)).fetchall()
        try:
            import numpy
            if rows:
                matrix = numpy.frombuffer(b"".join(row["vector"] for row in rows), dtype=numpy.float32).reshape(len(rows), -1)
                if matrix.shape[1] == len(query):
                    asked = numpy.asarray(query, dtype=numpy.float32) / size
                    norms = numpy.linalg.norm(matrix, axis=1)
                    norms[norms == 0] = 1.0
                    scores = (matrix @ asked) / norms
                    order = numpy.argsort(-scores)[:limit]
                    return [rows[int(index)]["chunk"] for index in order]
        except ImportError:
            pass
        for row in rows:
            values = array("f")
            values.frombytes(row["vector"])
            if len(values) != len(query):
                continue
            norm = math.sqrt(sum(value * value for value in values)) or 1.0
            scored.append((sum(a * b for a, b in zip(query, values)) / (size * norm), row["chunk"]))
        scored.sort(reverse=True)
        return [chunk for _score, chunk in scored[:limit]]

    LACKING = "from chunks c left join vectors v on v.chunk = c.id and v.model = ? where v.chunk is null"

    def without_vectors(self, model: str, limit=64, closed=()) -> list[dict]:
        """closed: documents whose words do not go to that model."""
        with self.open() as base:
            return [dict(row) for row in base.execute(f"select c.id, c.text, c.heading {self.LACKING} and c.doc not in ({', '.join('?' * len(closed))}) "
                                                      "order by c.id limit ?", (model, *closed, limit))]

    def vectors_left(self, model: str, closed=()) -> int:
        with self.open() as base:
            return base.execute(f"select count(*) {self.LACKING} and c.doc not in ({', '.join('?' * len(closed))})", (model, *closed)).fetchone()[0]

    def save_vectors(self, model: str, rows):
        with self.open() as base:
            for chunk, vector in rows:
                base.execute("insert or replace into vectors values (?, ?, ?)", (chunk, model, array("f", vector).tobytes()))

    def chunks(self, identifiers) -> list[dict]:
        """The passages with their documents, in the order asked."""
        if not identifiers:
            return []
        marks = ",".join("?" * len(identifiers))
        with self.open() as base:
            rows = {row["id"]: dict(row) for row in base.execute(
                f"select c.id, c.doc, c.page, c.position, c.heading, c.text, d.name, d.kind, d.source, d.pages from chunks c "
                f"join docs d on d.id = c.doc where c.id in ({marks})", list(identifiers))}
        return [rows[identifier] for identifier in identifiers if identifier in rows]

    def page(self, name: str, page: int, closed=()) -> dict | None:
        """A whole page of a document, by the document's name (or the start of it). closed: those that are not to be read."""
        wanted, docs = str(name or "").strip().casefold(), [row for row in self.docs() if row["id"] not in closed]
        found = next((row for row in docs if row["name"].casefold() == wanted), None) or next(
            (row for row in docs if wanted and wanted in row["name"].casefold()), None)
        if found is None:
            return None
        with self.open() as base:
            rows = base.execute("select heading, text from chunks where doc = ? and page = ? order by position", (found["id"], int(page))).fetchall()
        return {"doc": found["id"], "name": found["name"], "page": int(page), "pages": found["pages"], "text": "\n\n".join(row["text"] for row in rows)}


def joined(*rankings, limit=8) -> list[int]:
    """Several rankings as one: what stands high in any of them stands high in it."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for place, identifier in enumerate(ranking):
            scores[identifier] = scores.get(identifier, 0.0) + 1.0 / (60 + place)
    return [identifier for identifier, _score in sorted(scores.items(), key=lambda item: -item[1])][:limit]


def embed(url: str, model: str, key: str, texts: list[str], timeout=120, **fields) -> list[list[float]]:
    """Vectors for texts from an OpenAI-style embeddings address ({model, input} -> data[].embedding); fields: more of the request."""
    import httpx
    address = url.rstrip("/")
    if not address.endswith("/embeddings"):
        address += "/embeddings"
    headers = {"Authorization": "Bearer " + key} if key else {}
    try:
        response = httpx.post(address, json={"model": model, "input": texts, **fields}, headers=headers, timeout=timeout)
    except httpx.HTTPError as exc:
        raise ValueError(f"The embeddings address {address} did not answer ({type(exc).__name__})") from exc
    if response.status_code != 200:
        raise ValueError(f"The embeddings address answered {response.status_code}: {response.text[:200]}")
    try:
        rows = sorted(response.json()["data"], key=lambda row: row.get("index", 0))
        vectors = [[float(value) for value in row["embedding"]] for row in rows]
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("The embeddings address answered something else than vectors") from exc
    if len(vectors) != len(texts):
        raise ValueError("The embeddings address returned a different number of vectors than texts")
    return vectors
