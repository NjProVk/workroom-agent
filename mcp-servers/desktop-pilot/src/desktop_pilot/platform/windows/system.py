"""Windows system services: secure-desktop/UIPI checks, launching, emergency-stop hotkey."""

from __future__ import annotations

import ctypes
import logging
import os
import platform as _platform
import re
import shutil
import subprocess
import threading
from typing import Any, Callable

from ...errors import DesktopError, ErrorCode
from ...keys import base_modifier, parse_combo
from ..base import SystemBackend, WindowInfo
from . import win32 as w
from .input import VK

log = logging.getLogger(__name__)

_URI_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]{1,}:")
_EXECUTABLE_EXT = {".exe", ".com", ".bat", ".cmd", ".msc", ".lnk"}


class WindowsSystem(SystemBackend):
    def __init__(self) -> None:
        self._hotkey_thread: threading.Thread | None = None
        self._hotkey_tid: int | None = None

    # ------------------------------------------------------------------------------ safety
    def check_input_allowed(self, target: WindowInfo | None) -> None:
        desk = w.input_desktop_name()
        if desk is None or (desk and desk.lower() != "default"):
            raise DesktopError(
                ErrorCode.SECURE_DESKTOP,
                "a secure desktop is active (UAC prompt, lock screen or Ctrl+Alt+Del screen); "
                "injected input cannot reach it",
                details={"input_desktop": desk},
            )
        if target is not None and target.elevated and not w.self_is_elevated():
            raise DesktopError(
                ErrorCode.PERMISSION_DENIED,
                f"window '{target.title}' ({target.process}) runs with administrator rights; Windows (UIPI) "
                "blocks input from this non-elevated server",
                details={"window_id": target.id, "process": target.process},
            )

    # ------------------------------------------------------------------------------ launch
    def launch(self, target: str, args: list[str], cwd: str | None) -> dict[str, Any]:
        target = target.strip()
        if not target:
            raise DesktopError(ErrorCode.INVALID_ARGUMENT, "target is empty")
        if cwd and not os.path.isdir(cwd):
            raise DesktopError(ErrorCode.INVALID_ARGUMENT, f"cwd does not exist: {cwd}")
        is_drive_path = len(target) > 1 and target[1] == ":" and target[0].isalpha()
        if _URI_RE.match(target) and not is_drive_path:
            if args:
                raise DesktopError(ErrorCode.INVALID_ARGUMENT, "args are not supported when opening a URL/URI")
            self._shell_open(target)
            return {"method": "shell", "kind": "uri"}
        if os.path.exists(target) and os.path.splitext(target)[1].lower() not in _EXECUTABLE_EXT:
            if args:
                raise DesktopError(ErrorCode.INVALID_ARGUMENT, "args are not supported when opening a document/folder")
            self._shell_open(target)
            return {"method": "shell", "kind": "document" if os.path.isfile(target) else "folder"}
        exe = shutil.which(target) or (target if os.path.isfile(target) else None)
        if exe is None or os.path.splitext(exe)[1].lower() == ".lnk":
            # App Paths registrations (e.g. "winword"), shortcuts and shell names: let the shell resolve it.
            if args:
                raise DesktopError(
                    ErrorCode.LAUNCH_FAILED,
                    f"cannot find executable {target!r} on PATH (args require a real executable)",
                )
            self._shell_open(target)
            return {"method": "shell", "kind": "app"}
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NEW_CONSOLE
        try:
            proc = subprocess.Popen(
                [exe, *args],
                cwd=cwd or None,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=flags,
            )
        except OSError as exc:
            raise DesktopError(ErrorCode.LAUNCH_FAILED, f"failed to start {exe}: {exc}") from exc
        w.AllowSetForegroundWindow(proc.pid)
        return {"method": "process", "kind": "app", "pid": proc.pid, "executable": exe}

    @staticmethod
    def _shell_open(target: str) -> None:
        try:
            os.startfile(target)  # type: ignore[attr-defined]
        except OSError as exc:
            raise DesktopError(ErrorCode.LAUNCH_FAILED, f"the shell could not open {target!r}: {exc}") from exc

    # ------------------------------------------------------------------------------ hotkey
    def start_hotkey(self, combo: str, callback: Callable[[], None]) -> tuple[bool, str]:
        parsed = parse_combo(combo, check=False)
        if parsed.key is None or parsed.key not in VK:
            return False, f"hotkey {combo!r} must contain one non-modifier key"
        mods = 0
        for m in parsed.modifiers:
            mods |= {"ctrl": w.MOD_CONTROL, "alt": w.MOD_ALT, "shift": w.MOD_SHIFT, "win": w.MOD_WIN}[base_modifier(m)]
        vk = VK[parsed.key][0]
        ready = threading.Event()
        status: dict[str, Any] = {}

        def loop() -> None:
            self._hotkey_tid = w.GetCurrentThreadId()
            msg = w.MSG()
            w.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # create the message queue
            ok = bool(w.RegisterHotKey(None, 1, mods | w.MOD_NOREPEAT, vk))
            status["ok"] = ok
            status["err"] = ctypes.get_last_error()
            ready.set()
            if not ok:
                return
            try:
                while True:
                    r = w.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if r == 0 or r == -1:
                        break
                    if msg.message == w.WM_HOTKEY:
                        try:
                            callback()
                        except Exception:  # pragma: no cover
                            log.exception("emergency stop callback failed")
            finally:
                w.UnregisterHotKey(None, 1)

        t = threading.Thread(target=loop, name="estop-hotkey", daemon=True)
        t.start()
        ready.wait(2.0)
        self._hotkey_thread = t
        if status.get("ok"):
            return True, f"emergency stop hotkey {combo} registered"
        return False, f"could not register hotkey {combo} (winerror {status.get('err')}); another program may use it"

    def stop_hotkey(self) -> None:
        if self._hotkey_tid:
            w.PostThreadMessageW(self._hotkey_tid, w.WM_QUIT, 0, 0)
            self._hotkey_tid = None

    def beep(self, kind: str = "stop") -> None:
        w.MessageBeep(w.MB_ICONHAND if kind == "stop" else w.MB_ICONASTERISK)

    def session_info(self) -> dict[str, Any]:
        return {
            "os": f"Windows {_platform.release()} ({_platform.version()})",
            "dpi_awareness": w.ensure_dpi_awareness(),
            "elevated": w.self_is_elevated(),
            "input_desktop": w.input_desktop_name(),
            "virtual_screen": dict(zip(("x", "y", "width", "height"), w.virtual_screen())),
        }
