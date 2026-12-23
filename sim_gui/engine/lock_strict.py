"""The strict mode of the locks (Settings -> Experimental): a command cannot open a closed file either.

Without it a program reads what it likes, and only its output is looked at; one that hides the content
(encrypts it, prints it letter by letter) gets it past. Here the system itself refuses the file while the
agent's command runs: on Windows the app holds it open and shares it with nobody, on Linux the command
runs in bubblewrap with an empty file in its place, on macOS in sandbox-exec. The price is said beside
the switch: programs that need the file do not work, the user's own as well while a command runs.

When a file cannot be held (another program has it open, bubblewrap is missing), the command does not run.
"""
from __future__ import annotations

import os
import shutil
import sys
import threading

NT, MAC = os.name == "nt", sys.platform == "darwin"
MOST = 5000  # files held at once; a folder closed whole counts as one where the system can do that


class CannotHold(PermissionError):
    """The words for the agent when a closed file cannot be kept from a command."""


class Hold:
    """The closed files open in this process and shared with nobody (Windows)."""

    def __init__(self, paths):
        import ctypes
        from ctypes import wintypes
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateFileW.restype = wintypes.HANDLE
        self.kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.handles = []
        for path in paths:
            name = str(path)
            handle = self.kernel.CreateFileW(name if name.startswith("\\\\") else "\\\\?\\" + name, 0x80000000, 0, None, 3, 0x02000000, None)
            if handle in (None, wintypes.HANDLE(-1).value):
                error = ctypes.get_last_error()
                if error in (2, 3):
                    continue  # gone meanwhile
                self.release()
                raise CannotHold(f"'{path}' is closed by the user, and another program has it open now, so it cannot be kept from a command. The command "
                                 "did not run. Tell the user, or try again later.")
            self.handles.append(handle)

    def release(self):
        while self.handles:
            self.kernel.CloseHandle(self.handles.pop())


class Strict:
    def __init__(self, closed):
        """closed(): (files, folders) no command may read now: folders are those closed whole."""
        self.closed = closed
        self.held, self.count, self.lock = None, 0, threading.Lock()

    # Windows: one hold for all the commands that run at once --------------------------------------------
    def take(self):
        with self.lock:
            if self.count == 0:
                files, _folders = self.closed()
                if len(files) > MOST:
                    raise CannotHold(f"More than {MOST} files are closed: the strict mode cannot hold them all, so no command runs. Tell the user.")
                self.held = Hold(files)
            self.count += 1
        released = threading.Event()

        def release():
            with self.lock:
                if released.is_set():
                    return
                released.set()
                self.count -= 1
                if self.count == 0 and self.held is not None:
                    self.held.release()
                    self.held = None
        return release

    # Every system: around one command --------------------------------------------------------------------
    def enter(self, args):
        """(the command as it is to run, what to call when it is over)."""
        if NT:
            return args, self.take()
        files, folders = self.closed()
        if not files and not folders:
            return args, lambda: None
        inside = [path for path in files if not any(path.is_relative_to(folder) for folder in folders)]
        return (mac if MAC else bubble)(list(args), inside, folders), lambda: None


def able() -> bool:
    """Whether this system can keep files from a command with nothing to install."""
    return NT or MAC or shutil.which("bwrap") is not None


def bubble(args, files, folders) -> list[str]:
    tool = shutil.which("bwrap")
    if tool is None:
        raise CannotHold("The strict mode of the locks needs bubblewrap (the program bwrap) on this system, and it is not installed, so no command runs. "
                         "Tell the user: they can install it, or switch the strict mode off in Settings -> Experimental.")
    out = [tool, "--dev-bind", "/", "/", "--unshare-pid", "--proc", "/proc", "--die-with-parent"]
    for folder in folders:
        out += ["--tmpfs", str(folder)]
    for path in files[:MOST]:
        out += ["--ro-bind", "/dev/null", str(path)]
    if len(files) > MOST:
        raise CannotHold(f"More than {MOST} files are closed: the strict mode cannot hold them all, so no command runs. Tell the user.")
    return [*out, "--", *args]


def mac(args, files, folders) -> list[str]:
    def quoted(path):
        return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'
    places = [f"(subpath {quoted(folder)})" for folder in folders] + [f"(literal {quoted(path)})" for path in files]
    return ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny file-read* file-write* " + " ".join(places) + ")", *args]
