"""Media an answer shows: an image, a GIF, a video or a sound, named by a path or a web address.

The page cannot read the disk and, by its content policy, loads nothing from other sites. So a file
is shown through the app: it is told what it is by its first bytes (never by its name alone), and
the page gets a ticket, a random name under which the app's own local server gives out that one
file. A file on the web is fetched by the app into its cache first, and only when the user allowed
it: an address a model wrote may carry what it was asked to leak."""
from __future__ import annotations

from collections import OrderedDict
import hashlib
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import unquote, urlsplit

from .workspace import remote_path

IMAGE_BYTES = 64 * 1024 * 1024  # an image or a file from the web larger than this is not shown
KEPT = 64 * 1024 * 1024  # bytes of what lies in no file, held for the page
CACHE_DAYS = 30
EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/bmp": ".bmp", "image/x-icon": ".ico",
              "image/avif": ".avif", "image/svg+xml": ".svg", "video/mp4": ".mp4", "video/quicktime": ".mov",
              "video/webm": ".webm", "video/ogg": ".ogv", "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/ogg": ".ogg",
              "audio/flac": ".flac", "audio/mp4": ".m4a"}


class Refused(ValueError):
    """Why a file is not shown: a short code the page has words for."""


def sniff(head: bytes, name: str = ""):
    """(kind, MIME type) of a file by its first bytes; kind is image, gif, video or audio. None when
    it is nothing the chat can show."""
    suffix = Path(name).suffix.lower()
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif", "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", "image/webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio", "audio/wav"
    if head[:2] == b"BM" and suffix == ".bmp":
        return "image", "image/bmp"
    if head[:4] == b"\0\0\1\0" and suffix == ".ico":
        return "image", "image/x-icon"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "image", "image/avif"
        if brand in (b"heic", b"heix", b"hevc", b"mif1"):
            return None  # a browser does not draw these
        if brand.startswith(b"M4A"):
            return "audio", "audio/mp4"
        return "video", "video/quicktime" if brand == b"qt  " else "video/mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "video", "video/webm"
    if head[:4] == b"OggS":
        return ("video", "video/ogg") if suffix == ".ogv" else ("audio", "audio/ogg")
    if head[:4] == b"fLaC":
        return "audio", "audio/flac"
    if head[:3] == b"ID3" or (suffix == ".mp3" and len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "audio", "audio/mpeg"
    text = head[:2048].lstrip(b"\xef\xbb\xbf \t\r\n")
    if text[:4].lower() == b"<svg" or (text[:5] == b"<?xml" and b"<svg" in text.lower()):
        return "image", "image/svg+xml"
    return None


def local_path(source: str, project) -> Path:
    """The file a path in an answer names: absolute, with ~, a file:// address, or relative to the
    chat's project folder."""
    text = str(source or "").strip()
    if text.lower().startswith("file://"):
        parts = urlsplit(text)
        text = unquote(parts.path)
        if re.match(r"^/[A-Za-z]:", text):  # file:///C:/folder/picture.png
            text = text[1:]
        elif parts.netloc and parts.netloc != "localhost":
            text = f"//{parts.netloc}{text}"
    # A share on another computer (\\host\share, //host/share, file://host/...) is never opened: even
    # looking at it makes Windows contact the host, which learns what the model put in the name and
    # gets the user's login (NTLM). A model can write such a path into any answer.
    if remote_path(text):
        raise Refused("private")
    path = Path(text).expanduser()
    return (path if path.is_absolute() else Path(project) / path).resolve()


def describe(path: Path) -> dict:
    """What the page needs to show a file; Refused when it is missing, too large or not media."""
    try:
        if not path.is_file():
            raise Refused("missing")
        size = path.stat().st_size
        with path.open("rb") as source:
            head = source.read(4096)
    except OSError as exc:
        raise Refused("missing") from exc
    found = sniff(head, path.name)
    if found is None:
        raise Refused("kind")
    kind, mime = found
    if kind in ("image", "gif") and size > IMAGE_BYTES:
        raise Refused("large")
    return {"kind": kind, "mime": mime, "size": size, "name": path.name}


class Tickets:
    """Random names under which the local server gives out the files the app agreed to show. A
    file that changed gets a new ticket, so the page never shows its old picture."""

    def __init__(self, limit=600):
        self.limit, self.lock = limit, threading.Lock()
        self.rows, self.given, self.held = OrderedDict(), {}, 0

    def give(self, path: Path, mime: str) -> str:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        with self.lock:
            ticket = self.given.get(key)
            if ticket in self.rows:
                self.rows.move_to_end(ticket)
                return ticket
            return self.add(path, mime, key)

    def keep(self, data: bytes, mime: str) -> str:
        """A ticket for what lies in no file: a picture as it was before a change, an array drawn as one. The same bytes keep
        their ticket, and the oldest are let go when the page has been shown too many."""
        key = (hashlib.sha256(data).digest(), mime)
        with self.lock:
            ticket = self.given.get(key)
            if ticket in self.rows:
                self.rows.move_to_end(ticket)
                return ticket
            self.held += len(data)
            ticket = self.add(data, mime, key)
            for old in [one for one, row in self.rows.items() if isinstance(row[0], bytes) and one != ticket]:
                if self.held <= KEPT:
                    break
                self.drop(old)
            return ticket

    def add(self, source, mime, key) -> str:
        ticket = secrets.token_urlsafe(18)
        self.rows[ticket] = (source, mime, key)
        self.given[key] = ticket
        while len(self.rows) > self.limit:
            self.drop(next(iter(self.rows)))
        return ticket

    def drop(self, ticket) -> None:
        source, _mime, key = self.rows.pop(ticket)
        self.given.pop(key, None)
        if isinstance(source, bytes):
            self.held -= len(source)

    def file(self, ticket: str):
        """(path or bytes, MIME type) of a ticket, or None."""
        with self.lock:
            row = self.rows.get(str(ticket))
        return (row[0], row[1]) if row and (isinstance(row[0], bytes) or row[0].is_file()) else None


def byte_range(header: str, size: int):
    """A Range header as (first, last) bytes of a file of this size; None for the whole file,
    False when the range lies outside it."""
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", str(header or "").strip())
    if not match or not (match.group(1) or match.group(2)):
        return None
    if match.group(1):
        first = int(match.group(1))
        last = min(int(match.group(2)), size - 1) if match.group(2) else size - 1
    else:
        first, last = max(0, size - int(match.group(2))), size - 1
    return (first, last) if size and first <= last < size else False


def fetch(url: str, folder: Path, proxy: str = "") -> Path:
    """A media file from the web in the app's cache (fetched once, kept for a month), through the
    proxy chosen for HTTP tools. Only public hosts are asked, redirects are followed one by one, and
    nothing but media is kept."""
    import asyncio
    from sim_gui.services import research

    folder.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha1(url.encode("utf-8")).hexdigest()[:24]
    now = time.time()
    for old in folder.iterdir():
        try:
            if now - old.stat().st_mtime > CACHE_DAYS * 86400:
                old.unlink()
            elif old.stem == name:
                return old
        except OSError:
            pass

    async def ask():
        async with research.web_client(proxy, 30) as client:
            return await research.fetch_page(client, url, "image/*,video/*,audio/*", limit=IMAGE_BYTES,
                                             allowed=research.public_host)

    try:
        answer = asyncio.run(ask())
    except research.Blocked as exc:
        raise Refused("private") from exc
    except Exception as exc:
        raise Refused("fetch") from exc
    if answer["status"] >= 400:
        raise Refused("fetch")
    if answer["cut"]:
        raise Refused("large")
    found = sniff(answer["body"][:4096], urlsplit(answer["url"]).path)
    if found is None:
        raise Refused("kind")
    path = folder / (name + EXTENSIONS.get(found[1], ".bin"))
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_bytes(answer["body"])
    temporary.replace(path)
    return path
