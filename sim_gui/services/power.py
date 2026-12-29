"""The computer's sleep: held off while the app works, and called for when the user asked so ("When everything is done")."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

CONTINUOUS, SYSTEM = 0x80000000, 0x00000001  # SetThreadExecutionState
QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}


def checking() -> bool:
    """Under the app's own checks nothing here touches the computer they run on."""
    return "PYTEST_CURRENT_TEST" in os.environ


def holder(pid: int) -> list[str] | None:
    """The command that keeps a computer awake while the process pid lives, where a system has one."""
    if sys.platform == "darwin":
        return ["caffeinate", "-i", "-w", str(pid)]
    alive = ["sh", "-c", f"while kill -0 {pid} 2>/dev/null; do sleep 5; done"]
    if "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() and shutil.which("gnome-session-inhibit"):
        return ["gnome-session-inhibit", "--inhibit", "suspend", "--app-id", "workroom-agent", "--reason", "An agent is working", *alive]
    if shutil.which("systemd-inhibit"):
        return ["systemd-inhibit", "--what=idle", "--who=Workroom Agent", "--why=An agent is working", *alive]
    return None


class Awake:
    """Off the sleep that comes by itself; the screen goes dark as it would, and a closed lid sends the computer to sleep all the same.
    Windows asks for it thread by thread: set() is always called on one and the same."""

    def __init__(self):
        self.on, self.process = False, None

    def set(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        if checking():
            return
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(CONTINUOUS | (SYSTEM if on else 0)))
        elif on:
            command = holder(os.getpid())
            try:
                self.process = subprocess.Popen(command, start_new_session=True, **QUIET) if command else None
            except OSError:
                self.process = None
        elif self.process is not None:
            self.process.terminate()
            self.process.wait(5)
            self.process = None


def battery() -> int | None:
    """How full it is, in percent, while the computer runs on it; None: it is plugged in, or has none."""
    try:
        import psutil
        told = psutil.sensors_battery()
    except (AttributeError, OSError, RuntimeError, ImportError):
        return None
    return None if told is None or told.power_plugged else round(told.percent)


def _run(command: list[str]) -> None:
    done = subprocess.run(command, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, **({"creationflags": 0x08000000} if os.name == "nt" else {}))
    if done.returncode:
        raise OSError((done.stderr or done.stdout or f"{command[0]}: {done.returncode}").strip()[:300])


def sleep() -> None:
    """The computer falls asleep now. Raises OSError with what the system said when it does not let it."""
    if checking():
        raise OSError("not under a check")
    if os.name != "nt":
        return _run(["pmset", "sleepnow"] if sys.platform == "darwin" else ["systemctl", "suspend"])
    import ctypes
    _shutdown_right()
    if ctypes.WinDLL("powrprof", use_last_error=True).SetSuspendState(False, False, False):
        return
    # A computer without the old kind of sleep falls into the new one when its screen goes off.
    ctypes.windll.user32.SendNotifyMessageW(0xFFFF, 0x0112, 0xF170, 2)


def _shutdown_right() -> None:
    """The right to change the computer's state, which every user has and no program has switched on."""
    import ctypes
    from ctypes import wintypes as w

    class Privileges(ctypes.Structure):
        _pack_ = 4
        _fields_ = [("count", w.DWORD), ("luid", ctypes.c_longlong), ("attributes", w.DWORD)]
    advapi, kernel, token = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32"), w.HANDLE()
    kernel.GetCurrentProcess.restype = w.HANDLE
    advapi.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0028, ctypes.byref(token)):
        return
    told = Privileges(1, 0, 2)
    luid = ctypes.c_longlong()
    if advapi.LookupPrivilegeValueW(None, "SeShutdownPrivilege", ctypes.byref(luid)):
        told.luid = luid.value
        advapi.AdjustTokenPrivileges(token, False, ctypes.byref(told), 0, None, None)
    kernel.CloseHandle(token)


def shut_down() -> None:
    """The computer turns off now; a program with something unsaved in it may still stop that. Raises OSError as sleep() does."""
    if checking():
        raise OSError("not under a check")
    _run(["shutdown", "/s", "/t", "0"] if os.name == "nt" else ["osascript", "-e", 'tell application "System Events" to shut down'] if sys.platform == "darwin" else ["systemctl", "poweroff"])
