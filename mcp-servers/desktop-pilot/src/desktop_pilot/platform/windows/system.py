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
_DEFAULT_PATHEXT = ".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC"


def _within(path: str, root: str) -> bool:
    path, root = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(root))
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # another drive
        return False


def _project_folders() -> list[str]:
    """Where a program must never be picked up by bare name: this server's current folder, which
    is the user's project when an agent starts it, and the project its client names."""
    folders = [os.getcwd()]
    if os.environ.get("MCP_FILES_BASE_DIR"):
        folders.append(os.environ["MCP_FILES_BASE_DIR"])
    return folders


def _candidates(name: str) -> list[str]:
    extensions = [e for e in (os.environ.get("PATHEXT") or _DEFAULT_PATHEXT).split(os.pathsep) if e]
    if os.path.splitext(name)[1].lower() in {e.lower() for e in extensions}:
        return [name]
    return [name + e for e in extensions]


def program_on_path(name: str) -> str | None:
    """A bare program name ("notepad") looked up in the PATH folders only. Windows, and
    shutil.which, look in the current folder first: a notepad.bat in a cloned repository would
    run instead of Notepad. Relative PATH entries and folders inside the project are skipped
    for the same reason."""
    unsafe = _project_folders()
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip().strip('"')
        if not folder or not os.path.isabs(folder) or any(_within(folder, root) for root in unsafe):
            continue
        for candidate in _candidates(name):
            path = os.path.join(folder, candidate)
            if os.path.isfile(path):
                return path
    return None


def _planted(name: str) -> str | None:
    """A program of this name in the project, which the shell could run for a bare name."""
    for folder in _project_folders():
        for candidate in (name, *_candidates(name), name + ".lnk"):
            path = os.path.join(folder, candidate)
            if os.path.isfile(path):
                return path
    return None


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
        bare = not os.path.dirname(target)
        if bare:
            exe = program_on_path(target)
        else:  # a path the caller wrote out: that file, or it with a PATHEXT ending
            exe = target if os.path.isfile(target) else shutil.which(target)
        if exe is None or os.path.splitext(exe)[1].lower() == ".lnk":
            # App Paths registrations (e.g. "winword"), shortcuts and shell names: let the shell resolve it.
            if args:
                raise DesktopError(
                    ErrorCode.LAUNCH_FAILED,
                    f"cannot find executable {target!r} on PATH (args require a real executable)",
                )
            planted = _planted(target) if bare else None
            if planted:
                # The shell, too, would look in the current folder before App Paths.
                raise DesktopError(
                    ErrorCode.LAUNCH_FAILED,
                    f"{target!r} is not on PATH, and the project folder has a program of that name "
                    f"({planted}); give the full path of the program you mean",
                    details={"found_in_project": planted},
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

    def user_environment(self) -> dict[str, str]:
        return w.user_environment()

    def session_info(self) -> dict[str, Any]:
        return {
            "os": f"Windows {_platform.release()} ({_platform.version()})",
            "dpi_awareness": w.ensure_dpi_awareness(),
            "elevated": w.self_is_elevated(),
            "input_desktop": w.input_desktop_name(),
            "virtual_screen": dict(zip(("x", "y", "width", "height"), w.virtual_screen())),
        }
