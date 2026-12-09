"""Linux helpers shared by the X11 and Wayland backends: processes, launching, lock screen, clipboard, OCR."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any

from PIL import Image

from ...errors import DesktopError, ErrorCode
from ...geometry import Rect
from ..base import ClipboardBackend, OcrBackend

log = logging.getLogger(__name__)
_URI_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]{1,}:")


def which(name: str) -> str | None:
    return shutil.which(name)


def _within(path: str, root: str) -> bool:
    path, root = os.path.realpath(path), os.path.realpath(root)
    return os.path.commonpath([path, root]) == root


def run(cmd: list[str], *, input: bytes | None = None, timeout: float = 5.0, check: bool = True) -> bytes:
    try:
        res = subprocess.run(cmd, input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                             check=False)
    except FileNotFoundError as exc:
        raise DesktopError(ErrorCode.UNSUPPORTED, f"{cmd[0]} is not installed") from exc
    except subprocess.TimeoutExpired as exc:
        raise DesktopError(ErrorCode.TIMEOUT, f"{cmd[0]} timed out") from exc
    if check and res.returncode != 0:
        raise DesktopError(ErrorCode.INTERNAL_ERROR, f"{cmd[0]} failed: {res.stderr.decode(errors='replace')[:300]}")
    return res.stdout


def launch_linux(target: str, args: list[str], cwd: str | None) -> dict[str, Any]:
    target = target.strip()
    if not target:
        raise DesktopError(ErrorCode.INVALID_ARGUMENT, "target is empty")
    common = dict(cwd=cwd or None, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                  start_new_session=True, close_fds=True)
    if (_URI_RE.match(target) and not os.path.exists(target)) or (os.path.exists(target) and not os.access(target, os.X_OK)) \
            or os.path.isdir(target):
        if args:
            raise DesktopError(ErrorCode.INVALID_ARGUMENT, "args are not supported when opening a URL/file")
        opener = which("xdg-open") or which("gio")
        if not opener:
            raise DesktopError(ErrorCode.LAUNCH_FAILED, "xdg-open is not installed")
        cmd = [opener, target] if opener.endswith("xdg-open") else [opener, "open", target]
        subprocess.Popen(cmd, **common)  # noqa: S603
        return {"method": "xdg-open", "kind": "uri" if _URI_RE.match(target) else "document"}
    if os.path.dirname(target):  # a path the caller wrote out
        exe = which(target) or (target if os.path.isfile(target) else None)
    else:
        # A bare name comes from PATH only: never from the current folder (the user's project
        # when an agent starts this server), even through a relative or empty PATH entry.
        project = [os.getcwd(), os.environ.get("MCP_FILES_BASE_DIR") or os.getcwd()]
        folders = [f for f in os.environ.get("PATH", "").split(os.pathsep)
                   if os.path.isabs(f) and not any(_within(f, root) for root in project)]
        exe = shutil.which(target, path=os.pathsep.join(folders)) if folders else None
    if exe is None:
        # desktop entry name, e.g. "org.gnome.Calculator"
        if which("gtk-launch") and not args:
            subprocess.Popen(["gtk-launch", target], **common)  # noqa: S603
            return {"method": "gtk-launch", "kind": "app"}
        raise DesktopError(ErrorCode.LAUNCH_FAILED, f"cannot find program {target!r}")
    try:
        proc = subprocess.Popen([exe, *args], **common)  # noqa: S603
    except OSError as exc:
        raise DesktopError(ErrorCode.LAUNCH_FAILED, f"failed to start {exe}: {exc}") from exc
    return {"method": "process", "kind": "app", "pid": proc.pid, "executable": exe}


_lock_cache: tuple[float, bool] = (0.0, False)


def screen_locked() -> bool:
    """Best-effort: ask org.freedesktop.ScreenSaver over D-Bus (cached for 3 s)."""
    global _lock_cache
    now = time.monotonic()
    if now - _lock_cache[0] < 3.0:
        return _lock_cache[1]
    locked = False
    tool = which("dbus-send")
    if tool:
        try:
            out = subprocess.run(
                [tool, "--session", "--dest=org.freedesktop.ScreenSaver", "--type=method_call", "--print-reply",
                 "--reply-timeout=500", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=1.5, check=False,
            ).stdout.decode(errors="replace")
            locked = "boolean true" in out
        except (OSError, subprocess.TimeoutExpired):
            locked = False
    _lock_cache = (now, locked)
    return locked


# ---------------------------------------------------------------------------------- clipboard


class CliClipboard(ClipboardBackend):
    """Clipboard through wl-clipboard (Wayland) or xclip/xsel (X11). Text only."""

    def __init__(self, wayland: bool) -> None:
        self.wayland = wayland

    def _get_cmd(self) -> list[str]:
        if self.wayland and which("wl-paste"):
            return ["wl-paste", "--no-newline"]
        if which("xclip"):
            return ["xclip", "-selection", "clipboard", "-o"]
        if which("xsel"):
            return ["xsel", "--clipboard", "--output"]
        raise DesktopError(ErrorCode.UNSUPPORTED, "install wl-clipboard (Wayland) or xclip/xsel (X11) for clipboard access")

    def _set_cmd(self) -> list[str]:
        if self.wayland and which("wl-copy"):
            return ["wl-copy"]
        if which("xclip"):
            return ["xclip", "-selection", "clipboard", "-i"]
        if which("xsel"):
            return ["xsel", "--clipboard", "--input"]
        raise DesktopError(ErrorCode.UNSUPPORTED, "install wl-clipboard (Wayland) or xclip/xsel (X11) for clipboard access")

    def get_text(self) -> str | None:
        try:
            out = run(self._get_cmd(), timeout=3, check=False)
        except DesktopError as exc:
            if exc.code == ErrorCode.TIMEOUT:
                return None
            raise
        return out.decode("utf-8", "replace") if out else None

    def set_text(self, text: str, *, private: bool = True) -> None:
        cmd = self._set_cmd()
        if private and cmd[0] == "wl-copy":
            cmd = cmd + ["--sensitive"] if _wl_copy_has_sensitive() else cmd
        # xclip/wl-copy fork a background owner process; don't wait for it.
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        assert p.stdin is not None
        p.stdin.write(text.encode("utf-8"))
        p.stdin.close()
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass

    def snapshot(self) -> Any:
        return {"text": self.get_text(), "complete": False}

    def restore(self, snap: Any) -> dict[str, Any]:
        text = snap.get("text") if isinstance(snap, dict) else None
        if text is None:
            return {"restored": False, "complete": False}
        self.set_text(text, private=False)
        return {"restored": True, "complete": False}  # only the text flavour is preserved


_sensitive: bool | None = None


def _wl_copy_has_sensitive() -> bool:
    global _sensitive
    if _sensitive is None:
        try:
            out = subprocess.run(["wl-copy", "--help"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=2).stdout
            _sensitive = b"--sensitive" in out
        except (OSError, subprocess.TimeoutExpired):
            _sensitive = False
    return _sensitive


# ---------------------------------------------------------------------------------- OCR


class TesseractOcr(OcrBackend):
    name = "tesseract"

    def available(self) -> bool:
        return which("tesseract") is not None

    def _langs(self, languages: list[str] | None) -> str:
        if languages:
            m = {"ru": "rus", "en": "eng", "de": "deu", "uk": "ukr", "fr": "fra"}
            return "+".join(m.get(l.split("-")[0].lower(), l) for l in languages)
        try:
            out = run(["tesseract", "--list-langs"], check=False).decode(errors="replace").split()
        except DesktopError:
            out = []
        langs = [l for l in ("rus", "eng") if l in out]
        return "+".join(langs) or "eng"

    def recognize(self, image: Image.Image, languages: list[str] | None = None) -> list[dict[str, Any]]:
        with tempfile.TemporaryDirectory(prefix="dp-ocr-") as tmp:  # removed immediately
            path = os.path.join(tmp, "in.png")
            image.save(path)
            tsv = run(["tesseract", path, "stdout", "-l", self._langs(languages), "--psm", "3", "tsv"],
                      timeout=30).decode("utf-8", "replace")
        lines: dict[tuple, dict[str, Any]] = {}
        for row in tsv.splitlines()[1:]:
            parts = row.split("\t")
            if len(parts) < 12 or parts[0] != "5" or not parts[11].strip():
                continue
            key = (parts[2], parts[3], parts[4])
            r = Rect(int(parts[6]), int(parts[7]), int(parts[8]), int(parts[9]))
            ln = lines.setdefault(key, {"words": [], "rect": r})
            ln["words"].append({"text": parts[11], "rect": r})
            ln["rect"] = ln["rect"].union(r)
        out = []
        for ln in lines.values():
            out.append({"text": " ".join(w["text"] for w in ln["words"]), "rect": ln["rect"], "words": ln["words"]})
        return out
