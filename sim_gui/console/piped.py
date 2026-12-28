"""What is led into the program: git diff | workroom run "...". It is read to its end, on a thread of its own; when nothing comes for a while,
that is said, for a pipe somebody has left open would keep a script for ever."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import sys
import threading

LARGEST = 15 * 2 ** 20  # bytes; the app takes a file of 20 MB at most
SILENT = 3.0            # seconds without a word that are worth telling
GIVEN_UP = 600.0        # ... and after which nothing is waited for any more


def kind() -> str:
    """What the input is: "file", "pipe", "socket"; "" when nothing can come of it: a terminal, or no input at all."""
    try:
        mode = os.fstat(0).st_mode
    except OSError:
        return ""
    if stat.S_ISREG(mode):
        return "file"
    if stat.S_ISFIFO(mode):
        return "pipe"
    return "socket" if stat.S_ISSOCK(mode) else ""


def somebody_writes() -> bool:
    """Whether a program of this very command line holds the other end of the pipe: how long that one takes is its own business. A pipe an
    agent of a build server or a line of ssh has left open is of another session. Linux says it; elsewhere it is taken to be so."""
    if not sys.platform.startswith("linux"):
        return True
    try:
        pipe, mine = os.readlink("/proc/self/fd/0"), os.getsid(0)
    except OSError:
        return True
    for process in Path("/proc").iterdir():
        if not process.name.isdigit() or int(process.name) == os.getpid():
            continue
        try:
            if os.getsid(int(process.name)) != mine:
                continue
            for one in (process / "fd").iterdir():
                if os.readlink(one) == pipe and int((process / "fdinfo" / one.name).read_text().split("flags:")[1].split()[0], 8) & 3:
                    return True
        except (OSError, ValueError, IndexError):
            continue
    return False


class Piped:
    """The input, read from now on; into the inbox comes ("piped", its bytes), or ("piped", None) when it is larger than a message may be."""
    def __init__(self, inbox):
        self.inbox, self.got = inbox, 0
        threading.Thread(target=self.read, name="workroom-piped", daemon=True).start()

    def read(self) -> None:
        parts = []
        while True:
            try:
                part = os.read(0, 1 << 16)
            except OSError:
                part = b""
            if not part:
                break
            self.got += len(part)
            if self.got > LARGEST:
                self.inbox.put(("piped", None))
                return
            parts.append(part)
        self.inbox.put(("piped", b"".join(parts)))
