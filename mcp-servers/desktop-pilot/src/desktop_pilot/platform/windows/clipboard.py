"""Windows clipboard: text get/set (kept out of clipboard history) and best-effort snapshot/restore."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from ...errors import DesktopError, ErrorCode
from ..base import ClipboardBackend
from . import win32 as w

log = logging.getLogger(__name__)

# Formats whose handles are GDI objects / not HGLOBAL memory: cannot be copied byte-wise.
_GDI_FORMATS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}  # BITMAP, METAFILEPICT, PALETTE, ENHMETAFILE, OWNERDISPLAY, DSP*
_MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024


@dataclass
class ClipboardSnapshot:
    items: list[tuple[int, bytes]] = field(default_factory=list)
    skipped: list[int] = field(default_factory=list)
    empty: bool = False
    complete: bool = True
    sequence: int = 0


class WindowsClipboard(ClipboardBackend):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hwnd: int | None = None
        self._fmt_private = [
            w.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"),
            w.RegisterClipboardFormatW("CanIncludeInClipboardHistory"),
            w.RegisterClipboardFormatW("CanUploadToCloudClipboard"),
        ]

    def _open(self, timeout: float = 1.5) -> None:
        # A temporary message-only STATIC window owns the clipboard while we use it
        # (EmptyClipboard with a NULL owner makes SetClipboardData fail). It is destroyed in
        # _close(), so no other application can ever block on sending messages to it.
        hwnd = w.CreateWindowExW(0, "STATIC", "desktop-pilot-clipboard", 0, 0, 0, 0, 0, w.HWND_MESSAGE, None, None, None)
        self._hwnd = hwnd or None
        end = time.monotonic() + timeout
        while True:
            if w.OpenClipboard(hwnd):
                return
            if time.monotonic() >= end:
                if hwnd:
                    w.DestroyWindow(hwnd)
                self._hwnd = None
                raise DesktopError(ErrorCode.CLIPBOARD_UNAVAILABLE, "clipboard is locked by another application")
            time.sleep(0.03)

    def _close(self) -> None:
        w.CloseClipboard()
        if self._hwnd:
            w.DestroyWindow(self._hwnd)
        self._hwnd = None

    def _set_global(self, fmt: int, data: bytes) -> None:
        h = w.GlobalAlloc(w.GMEM_MOVEABLE, max(1, len(data)))
        if not h:
            raise DesktopError(ErrorCode.CLIPBOARD_UNAVAILABLE, "GlobalAlloc failed")
        p = w.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        w.GlobalUnlock(h)
        if not w.SetClipboardData(fmt, h):
            w.GlobalFree(h)
            raise DesktopError(ErrorCode.CLIPBOARD_UNAVAILABLE, f"SetClipboardData failed for format {fmt}")

    def get_text(self) -> str | None:
        with self._lock:
            self._open()
            try:
                h = w.GetClipboardData(w.CF_UNICODETEXT)
                if not h:
                    return None
                p = w.GlobalLock(h)
                if not p:
                    return None
                try:
                    return ctypes.wstring_at(p)
                finally:
                    w.GlobalUnlock(h)
            finally:
                self._close()

    def set_text(self, text: str, *, private: bool = True) -> None:
        data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le") + b"\x00\x00"
        with self._lock:
            self._open()
            try:
                w.EmptyClipboard()
                self._set_global(w.CF_UNICODETEXT, data)
                if private:
                    # Keep the text out of Win+V history and cloud clipboard.
                    for fmt in self._fmt_private:
                        if fmt:
                            self._set_global(fmt, b"\x00\x00\x00\x00")
            finally:
                self._close()

    def snapshot(self) -> ClipboardSnapshot:
        snap = ClipboardSnapshot(sequence=w.GetClipboardSequenceNumber())
        total = 0
        with self._lock:
            self._open()
            try:
                fmt = 0
                formats: list[int] = []
                while True:
                    fmt = w.EnumClipboardFormats(fmt)
                    if not fmt:
                        break
                    formats.append(fmt)
                if not formats:
                    snap.empty = True
                    return snap
                for fmt in formats:
                    if fmt in _GDI_FORMATS:
                        snap.skipped.append(fmt)
                        continue
                    h = w.GetClipboardData(fmt)
                    if not h:
                        snap.skipped.append(fmt)
                        continue
                    size = w.GlobalSize(h)
                    if size == 0 or total + size > _MAX_SNAPSHOT_BYTES:
                        snap.skipped.append(fmt)
                        snap.complete = snap.complete and size == 0
                        continue
                    p = w.GlobalLock(h)
                    if not p:
                        snap.skipped.append(fmt)
                        continue
                    try:
                        snap.items.append((fmt, ctypes.string_at(p, size)))
                        total += size
                    finally:
                        w.GlobalUnlock(h)
            finally:
                self._close()
        # CF_BITMAP is synthesized from CF_DIB, so skipping it loses nothing if CF_DIB was saved.
        saved = {f for f, _ in snap.items}
        lossy = [f for f in snap.skipped if not (f == 2 and (8 in saved or 17 in saved))]
        if lossy:
            snap.complete = False
        return snap

    def restore(self, snap: Any) -> dict[str, Any]:
        if not isinstance(snap, ClipboardSnapshot):
            return {"restored": False}
        with self._lock:
            self._open()
            try:
                w.EmptyClipboard()
                if snap.empty:
                    return {"restored": True, "formats": 0, "complete": True}
                restored = 0
                for fmt, data in snap.items:
                    try:
                        self._set_global(fmt, data)
                        restored += 1
                    except DesktopError:
                        log.debug("could not restore clipboard format %s", fmt)
            finally:
                self._close()
        return {"restored": True, "formats": restored, "complete": snap.complete}
