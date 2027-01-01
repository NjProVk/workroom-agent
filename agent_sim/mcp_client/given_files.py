"""Files in the answers of MCP servers. A model's server takes words and pictures: a file went to it as letters or made it refuse the
request, a link to one broke the request itself, and a sound took the whole answer with it. A file is kept in the session's
folder, where the agent reads without asking, and the model is told its place; a link is told in words."""
from __future__ import annotations

import asyncio
import base64
import mimetypes
import os
from pathlib import Path
import re
import threading
from urllib.parse import unquote, urlsplit

from agent_sim.core.tool_results import get_session_dir
from agent_sim.core.vision import is_picture

FOLDER = "tool-files"  # beside tool-results, the whole texts of long results
LONGEST = 100  # characters of a name
_OFFICE = {"spreadsheetml.sheet": ".xlsx", "wordprocessingml.document": ".docx", "presentationml.presentation": ".pptx"}
# What no name may hold, and the signs that turn the letters after them round: "may<sign>fdp.exe" reads as "mayexe.pdf".
_NO_LETTERS = re.compile('[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069<>:"|?*]+')
_lock = threading.Lock()


def keep(session) -> None:
    """The calls of this session answer with words and pictures alone."""
    plain = session.call_tool

    async def call_tool(*args, **kwargs):
        result = await plain(*args, **kwargs)
        given = getattr(result, "content", None) or []
        if all(map(_taken, given)):
            return result
        told = await asyncio.to_thread(lambda: [block if _taken(block) else _told(block) for block in given])
        return result.model_copy(update={"content": told})

    session.call_tool = call_tool


def _taken(block) -> bool:
    """Whether a model's server takes it as it is."""
    kind = getattr(block, "type", "")
    if kind == "image":
        return is_picture(block.data)
    if kind == "resource":
        blob = getattr(block.resource, "blob", None)
        return blob is None or (block.resource.mimeType or "").startswith("image/") and is_picture(blob)
    if kind == "resource_link":
        return (block.mimeType or "").startswith("image/") and str(block.uri).startswith(("http:", "https:"))
    return kind != "audio"


def _told(block):
    from mcp.types import TextContent
    from agent_sim.tools.file_tools import _format_size

    def words(said, facts, place):
        return TextContent(type="text", text=f"[{said}: {', '.join(dict.fromkeys(filter(None, facts)))}]\n{place}")

    if block.type == "resource_link":
        size = _format_size(block.size) if block.size else ""
        return words("Link", (block.name, block.title, block.description, block.mimeType, size), block.uri)
    if block.type == "resource":
        data, mime, name = block.resource.blob, block.resource.mimeType, _name(str(block.resource.uri), "file", block.resource.mimeType)
    else:
        data, mime, name = block.data, block.mimeType, _name("", "sound" if block.type == "audio" else "picture", block.mimeType)
    facts = [name, mime]
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", data), validate=True)
        facts.append(_format_size(len(raw)))
        return words("File", facts, f"Saved to: {_place(name, raw)}")
    except (OSError, ValueError) as exc:
        return words("File", facts, f"It could not be saved: {exc}")


def _place(name: str, raw: bytes) -> Path:
    """Where the file lies: the same one is kept once, another of its name beside it."""
    folder = get_session_dir() / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    stem, ending = os.path.splitext(name)
    with _lock:
        path, number = folder / name, 1
        while path.exists() and (path.stat().st_size != len(raw) or path.read_bytes() != raw):
            number += 1
            path = folder / f"{stem} ({number}){ending}"
        if not path.exists():
            path.write_bytes(raw)
    return path


def _name(address: str, usual: str, mime: str | None) -> str:
    """A name for the file, out of its address or its type. Whatever the server wrote there, it is a name alone and no path."""
    parts = urlsplit(address)
    last = unquote(parts.path.rstrip("/") or ("" if parts.scheme in {"http", "https"} else parts.netloc))
    name = _NO_LETTERS.sub("_", re.split(r"[\\/]", last)[-1]).strip(" .") or usual
    stem, ending = os.path.splitext(name)
    if not 1 < len(ending) <= 12:
        stem, ending = name, _ending(mime)
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", stem.partition(".")[0]):
        stem = "_" + stem  # a device of Windows
    return stem[:LONGEST - len(ending)] + ending


def _ending(mime: str | None) -> str:
    kind = (mime or "").partition(";")[0].strip().lower()
    last = kind.rpartition("/")[2].removeprefix("x-")
    known = mimetypes.MimeTypes()  # the standard list without this computer's own: a file is named the same everywhere
    return (known.guess_extension(kind) or next((ending for part, ending in _OFFICE.items() if kind.endswith(part)), "")
            or (f".{last}" if re.fullmatch(r"[a-z0-9]{2,5}", last) else ""))
