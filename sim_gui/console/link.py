"""The line to the app: the one at work on this data folder is found by it, or one is started without a window (console_host.py).

Questions go out and are answered in any order; between the answers come the news. All that is heard lies in one box, inbox, where the
keys of the terminal go too, so whoever draws takes one thing after another and never waits for the app.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading
import time

from agent_sim.core.own_command import own_image

from . import place
from .surroundings import for_the_app

ROOT = Path(__file__).resolve().parents[2]
START = 120  # seconds a start may take on a computer just turned on
TAKEN, NO_SCREEN = 3, 4  # app.py: another app has the data folder; the screen that is named does not answer


class NoApp(Exception):
    """The app cannot be reached. why: "old" (one of an earlier version is at work, and knows nothing of terminals), "start" (it did not
    start: words has what it said), "slow", or "qt" (it cannot run here: the system has no packages of Qt)."""
    def __init__(self, why, words=""):
        super().__init__(words or why)
        self.why, self.words = why, words


class Refused(Exception):
    """The app said no. told: its sentence, by the key of the locales, with the values for it (services/wrong.py)."""
    def __init__(self, error, told=None):
        super().__init__(error)
        self.told = told or {}


class Line(socket.socket):
    def close(self) -> None:
        try:
            self.shutdown(socket.SHUT_RDWR)  # else the thread that waits for its next words would hold it open
        except OSError:
            pass
        super().close()


def connect(folder: Path):
    """An open line to the app at work on this folder, or None."""
    for address in place.doors(folder):
        try:
            if os.name == "nt":
                from .windows import Pipe
                return Pipe(address)
            if not place.is_own(Path(address)) or Path(address).parent == place.own_corner() and not place.is_own(place.own_corner()):
                continue
            line = Line(socket.AF_UNIX, socket.SOCK_STREAM)
            line.connect(address)
            return line
        except PermissionError:
            raise
        except OSError:
            continue
    return None


def start_command(folder: Path) -> list[str]:
    """How the app is started without a window."""
    after = ["--for-console", "--data-dir", str(folder)]
    if image := own_image():
        return [str(image), *after]  # the disk this program runs from goes when it ends; the app gets one of its own
    python = Path(sys.executable)
    if os.name == "nt" and (quiet := python.with_name("pythonw.exe")).is_file():
        python = quiet
    # As this program was started itself: a PYTHONHOME of the terminal's would end the app before its first line.
    alone = [flag for flag, on in (("-E", sys.flags.ignore_environment), ("-s", sys.flags.no_user_site)) if on]
    # A package installed with pip has no main.py beside it.
    program = [str(ROOT / "main.py")] if (ROOT / "main.py").is_file() else ["-c", "import sys; from sim_gui.launch import main; sys.exit(main())"]
    return [str(python), *alone, *program, *after]


def begin(folder: Path, blind: bool = False):
    """The app started without a window, on its own: it goes on when this terminal is closed or its SSH line breaks. blind: without the
    screen this terminal names (DISPLAY), which may be gone or somebody else's."""
    folder.mkdir(parents=True, exist_ok=True)
    command = start_command(folder)
    with open(folder / "terminal-start.log", "wb") as said:
        about = {"stdin": subprocess.DEVNULL, "stdout": said, "stderr": said, "cwd": str(folder if own_image() else ROOT),
                 "env": {**for_the_app(), **({"QT_QPA_PLATFORM": "offscreen"} if blind else {})}}
        if os.name != "nt":
            return subprocess.Popen(command, start_new_session=True, **about)
        alone = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        try:  # out of the terminal's job too, which would end it with the terminal
            return subprocess.Popen(command, creationflags=alone | subprocess.CREATE_BREAKAWAY_FROM_JOB, **about)
        except OSError:
            return subprocess.Popen(command, creationflags=alone, **about)


def reach(folder: Path, starting=lambda: None, seconds: float = START, start: bool = True):
    """A line to the app of this folder; starting() is called when it has to be started first. None: it is not at work, and start is False."""
    if line := connect(folder):
        return line
    if not start:
        return None
    if place.updating(folder):
        raise NoApp("update")
    if not own_image() and importlib.util.find_spec("PySide6") is None:
        raise NoApp("qt")
    starting()
    app, until, blind = begin(folder), time.monotonic() + seconds, os.name == "nt" or bool(os.environ.get("QT_QPA_PLATFORM"))
    while time.monotonic() < until:
        if line := connect(folder):
            return line
        if app.poll() is not None:
            if app.returncode == NO_SCREEN and not blind:
                app, blind = begin(folder, blind=True), True
                continue
            if app.returncode != TAKEN:
                raise NoApp("start", last_words(folder))
            # Another one has the folder: it was started this very moment, by a console beside this one, or it is of a version before 0.12.
            until = min(until, time.monotonic() + 20) if app else until
            app = Waiting()
        time.sleep(0.03)
    raise NoApp("old" if isinstance(app, Waiting) else "slow", last_words(folder))


def reach_beside(folder: Path, inbox) -> None:
    """The same on a thread of its own, for whoever has keys to read meanwhile: into the inbox goes ("reached", the line) or ("unreachable", why)."""
    def look():
        try:
            inbox.put(("reached", reach(folder)))
        except (NoApp, OSError) as error:
            inbox.put(("unreachable", error if isinstance(error, NoApp) else NoApp("start", str(error))))
    threading.Thread(target=look, name="workroom-reach", daemon=True).start()


class Waiting:
    """In place of the app that found the folder taken."""
    returncode = None

    def poll(self):
        return None


def last_words(folder: Path) -> str:
    try:
        rows = (folder / "terminal-start.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError:
        return ""
    return "\n".join(rows[-12:])


class Link:
    def __init__(self, line, inbox=None):
        self.line, self.inbox, self.outbox = line, inbox or queue.SimpleQueue(), queue.SimpleQueue()
        self.number, self.then = 0, {}
        self.mouth = threading.Thread(target=self.speak, name="workroom-line", daemon=True)
        self.mouth.start()
        threading.Thread(target=self.listen, name="workroom-line", daemon=True).start()

    # On threads of their own ------------------------------------------------------------------------
    def listen(self) -> None:
        pieces = []
        while True:
            try:
                piece = self.line.recv(1 << 18)
            except OSError:
                piece = b""
            if not piece:
                self.inbox.put(("gone", None))
                return
            *ends, rest = piece.split(b"\n")
            for end in ends:
                pieces.append(end)
                row = json.loads(b"".join(pieces))
                pieces = []
                self.inbox.put(("news" if "type" in row else "answer", row))
            if rest:
                pieces.append(rest)

    def speak(self) -> None:
        while (raw := self.outbox.get()) is not None:
            try:
                self.line.sendall(raw)
            except OSError:
                return  # listen says that it is gone

    # On the thread that draws -------------------------------------------------------------------------
    def ask(self, method: str, then=None, paths=None, **args) -> int:
        """then(result, refused) is called with the answer, by whoever takes the inbox (answered)."""
        self.number += 1
        if then is not None:
            self.then[self.number] = then
        row = {"id": self.number, "method": method, "args": args, **({} if paths is None else {"paths": [str(path) for path in paths]})}
        self.outbox.put(json.dumps(row, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
        return self.number

    def answered(self, row: dict) -> None:
        if then := self.then.pop(row["id"], None):
            then(row.get("result"), Refused(row["error"], row.get("wrong")) if row.get("error") else None)

    def wait(self, method: str, seconds: float = 60, paths=None, **args):
        """The answer, waited for: for what has nothing to draw meanwhile. The news that come before it stay in their order."""
        got, kept = [], []
        self.ask(method, lambda result, refused: got.append((result, refused)), paths, **args)
        until = time.monotonic() + seconds
        try:
            while not got:
                try:
                    kind, value = self.inbox.get(timeout=max(0.01, until - time.monotonic()))
                except queue.Empty:
                    raise TimeoutError(method) from None
                if kind == "answer":
                    self.answered(value)
                else:
                    kept.append((kind, value))
                    if kind == "gone":
                        raise ConnectionError("The app is gone")
        finally:
            for one in kept:
                self.inbox.put(one)
        result, refused = got[0]
        if refused:
            raise refused
        return result

    def close(self) -> None:
        """What was asked last still goes out."""
        self.outbox.put(None)
        self.mouth.join(3)
        time.sleep(0.02)  # the other side takes it before it hears that the line is over
        self.line.close()
