"""What a file that is no text is shown as: a picture, a sound, a clip, or an array of numbers that NumPy has saved.

The changes of a chat, of Git and of a turn, and the files of a project, say of such a file what it is and show it. The page
cannot read the disk, so it gets a ticket (media.Tickets) for the file; and one for what lies in no file, which is an earlier
version of a picture, or an array drawn as one. NumPy itself is not among what the app comes with: its files are simple."""
from __future__ import annotations

import ast
from pathlib import Path
import struct
from urllib.parse import quote
import zlib

from . import media

ARRAY = b"\x93NUMPY"
HEAD = 12_000  # bytes read to tell what a file is; NumPy itself does not trust a longer head of an array
DRAWN = 24 * 1024 * 1024  # an array of more bytes than this is told in words alone
SMALL, LARGE, LONG = 8, 8192, 20  # the sides of an array that is a picture, and how many times one may be the other
FAINT = 32  # a mask of so few classes would be black: it is drawn brighter
PICTURES = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
NAMES = {"b": "bool", "i": "int", "u": "uint", "f": "float", "c": "complex", "S": "bytes", "a": "bytes", "U": "str", "O": "object", "V": "void",
         "M": "datetime64", "m": "timedelta64"}


def look(tickets, source: Path | bytes, path: Path) -> dict | None:
    """What the page needs to show a file: {kind, url, name, size}; of an array its shape and type too. None: it is nothing
    that can be shown. source: the file, or the bytes it had; path: where it lies, for its name and what lies beside it."""
    try:
        if isinstance(source, bytes):
            head, size = source[:HEAD], len(source)
        else:
            size = source.stat().st_size
            with source.open("rb") as file:
                head = file.read(HEAD)
        if head.startswith(ARRAY):
            return array(tickets, source, path, head, size)
        found = media.sniff(head[:4096], path.name)
        if found is None or found[0] in ("image", "gif") and size > media.IMAGE_BYTES:
            return None
        ticket = tickets.keep(source, found[1]) if isinstance(source, bytes) else tickets.give(source, found[1])
    except OSError:
        return None
    return {"kind": found[0], "url": address(ticket, path.name), "name": path.name, "size": size}


def address(ticket: str, name: str) -> str:
    return f"/media/{ticket}/{quote(name)}"


# Arrays -------------------------------------------------------------------------------------------------------------

def array(tickets, source, path: Path, head: bytes, size: int) -> dict | None:
    told = heading(head)
    if told is None:
        return None
    shape, kind, by_columns, begin = told
    seen = {"kind": "array", "name": path.name, "size": size, "shape": list(shape), "type": type_name(kind)}
    sides = None if by_columns or kind not in ("|u1", "|b1") else picture(shape)
    if sides is None or size - begin != sides[0] * sides[1] * sides[2]:
        return seen
    raw = (source if isinstance(source, bytes) else source.read_bytes())[begin:]
    if len(raw) != size - begin:
        return seen  # it was written to meanwhile
    width, height, channels, apart = sides
    seen.update(low=min(raw), high=max(raw))
    if apart:  # one colour after another, as networks take pictures
        planes, area = raw, width * height
        raw = bytearray(len(planes))
        for one in range(channels):
            raw[one::channels] = planes[one * area:(one + 1) * area]
    if channels == 1:
        if 0 < seen["high"] < FAINT:
            step = 255 // seen["high"]
            raw = bytes(raw).translate(bytes(min(255, value * step) for value in range(256)))
        return {**seen, "url": address(tickets.keep(png(width, height, 1, raw), "image/png"), path.name + ".png")}
    # Whether red comes first is written nowhere. OpenCV puts blue first, and so do the copies that training keeps beside
    # its pictures (0.npy beside 0.jpg); all others put red first.
    turned = bytearray(raw)
    turned[0::channels], turned[2::channels] = raw[2::channels], raw[0::channels]
    seen["pictures"] = {order: address(tickets.keep(png(width, height, channels, rows), "image/png"), path.name + ".png")
                        for order, rows in (("RGB", raw), ("BGR", turned))}
    seen["order"] = "BGR" if any(path.with_suffix(end).is_file() for end in PICTURES) else "RGB"
    return seen


def heading(head: bytes):
    """(shape, type, whether it goes by columns, where the numbers begin) of a .npy file; None when it says no such thing."""
    long = 2 if head[6:7] == b"\1" else 4
    begin = 8 + long + int.from_bytes(head[8:8 + long], "little")
    if len(head) < begin or begin == 8 + long:
        return None
    try:
        said = ast.literal_eval(head[8 + long:begin].decode("utf-8" if head[6] > 2 else "latin-1").strip())
        shape, kind, by_columns = said["shape"], said["descr"], bool(said["fortran_order"])
    except (ValueError, SyntaxError, KeyError, TypeError, MemoryError, RecursionError):
        return None
    if not isinstance(shape, tuple) or len(shape) > 64 or not all(type(one) is int and 0 <= one < 2 ** 63 for one in shape) or type_name(kind) is None:
        return None
    return shape, kind, by_columns, begin


def type_name(kind) -> str | None:
    """A type as NumPy's own words have it: "<f4" is float32. Of a record its fields are named."""
    if isinstance(kind, list):
        fields = [(one[0][-1] if isinstance(one[0], tuple) else one[0], type_name(one[1])) for one in kind if isinstance(one, tuple) and len(one) > 1]
        return ", ".join(f"{name} {what}" for name, what in fields) if fields and all(what for _name, what in fields) else None
    if not isinstance(kind, str) or not kind:
        return None
    letter, rest = (kind[1], kind[2:]) if kind[0] in "<>|=" and len(kind) > 1 else (kind[0], kind[1:])
    if letter not in NAMES:
        return None
    if letter in "Mm":
        return NAMES[letter] + rest[1:]
    return NAMES[letter] + (str(int(rest) * 8) if letter in "iufc" and rest.isdigit() else "")


def picture(shape) -> tuple | None:
    """(width, height, channels, whether each colour lies apart) of an array that looks like a picture; None for others."""
    while len(shape) > 2 and shape[0] == 1:
        shape = shape[1:]
    if len(shape) == 2:
        height, width, channels, apart = *shape, 1, False
    elif len(shape) == 3 and shape[2] in (1, 3, 4):
        height, width, channels, apart = *shape, False
    elif len(shape) == 3 and shape[0] in (1, 3, 4):
        (channels, height, width), apart = shape, True
    else:
        return None
    short, long = sorted((width, height))
    if short < SMALL or long > LARGE or long > short * LONG or width * height * channels > DRAWN:
        return None
    return width, height, channels, apart


def png(width: int, height: int, channels: int, rows) -> bytes:
    """The rows of a picture, one byte for a colour, as a PNG file."""
    stride, lines = width * channels, bytearray((width * channels + 1) * height)
    for row in range(height):
        lines[row * (stride + 1) + 1:(row + 1) * (stride + 1)] = rows[row * stride:(row + 1) * stride]

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    about = struct.pack(">IIBBBBB", width, height, 8, {1: 0, 3: 2, 4: 6}[channels], 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", about) + chunk(b"IDAT", zlib.compress(bytes(lines), 1)) + chunk(b"IEND", b"")
