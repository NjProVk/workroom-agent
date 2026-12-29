"""The terminal itself: its keys come one by one, unseen, and it is left as it was found, however the program ends."""
from __future__ import annotations

import atexit
import codecs
import os
import signal
import sys
import threading
import time

# Asked of the terminal for the time the program runs; one that does not know a request passes over it. A paste comes between marks, as one
# piece. The window says when it is in front, for an approval need not go to the phone then. Enter is told from Ctrl+Enter and Shift+Enter, in
# the way of kitty and of xterm. And of what colour the ground is.
ASKED = "\x1b[?2004h\x1b[?1004h\x1b[>4;1m\x1b[>1u"
TAKEN_BACK = "\x1b[<u\x1b[>4m\x1b[?1004l\x1b[?2004l\x1b[?7h\x1b[?25h\x1b[0m"
# The name of its tab is kept meanwhile, and given back.
NAMED, NAMED_BACK = "\x1b[22;2t", "\x1b[23;2t"
GROUND = "\x1b]11;?\x1b\\"
# The same of Windows' own terminals, which say every key whole.
WHOLE_KEYS, NO_WHOLE_KEYS = "\x1b[?9001h", "\x1b[?9001l"


class Terminal:
    """Its keys go into the inbox as ("keys", (signs, when they were read)), a change of its window as ("size", None), its end as ("hangup",
    None). The moment counts: on a busy computer they are taken up later, and in jerks."""
    def __init__(self, inbox):
        self.inbox, self.thread, self.entered = inbox, None, False
        # A terminal that knows none of the requests would show some of them.
        self.simple = os.environ.get("TERM", "") in ("linux", "vt100", "vt102", "vt220")
        self.whole_keys = os.name == "nt" or bool(os.environ.get("WT_SESSION"))
        self.console = Windows() if os.name == "nt" else Unix()

    def enter(self) -> None:
        if self.entered:
            return
        self.entered = True
        atexit.register(self.leave)
        self.console.enter()
        if not self.simple:
            self.write(NAMED + ASKED + (WHOLE_KEYS if self.whole_keys else "") + GROUND)
        self.thread = threading.Thread(target=self.listen, name="workroom-keys", daemon=True)
        self.thread.start()

    def leave(self) -> None:
        """As it was before: also after an error, and when the program is stopped for a while."""
        if not self.entered:
            return
        self.entered = False
        atexit.unregister(self.leave)
        try:
            if not self.simple:
                self.write((NO_WHOLE_KEYS if self.whole_keys else "") + TAKEN_BACK + NAMED_BACK)
        finally:
            self.console.leave()

    def listen(self) -> None:
        while self.entered:
            got = self.console.read()
            if got is None:
                if self.entered:
                    self.inbox.put(("hangup", None))
                return
            signs, sized = got
            if sized:
                self.inbox.put(("size", None))
            if signs:
                self.inbox.put(("keys", (signs, time.time())))

    def write(self, text: str) -> None:
        self.console.write(text)

    def size(self) -> tuple[int, int]:
        columns, rows = self.console.size()
        return columns if columns > 0 else 80, rows if rows > 0 else 24  # a terminal that was given no size yet (docker exec) says 0

    @property
    def erase(self) -> str:
        return self.console.erase


class Unix:
    def __init__(self):
        import termios
        self.termios = termios
        # What is piped into the program is no keyboard: the terminal is asked for by its own name then.
        self.input = 0 if os.isatty(0) else os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
        self.output = 1 if os.isatty(1) else self.input
        self.before = termios.tcgetattr(self.input)
        sign = self.before[6][termios.VERASE]
        self.erase = sign.decode("latin-1") if sign in (b"\x7f", b"\x08") else "\x7f"
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.woken, self.wake = os.pipe()

    def enter(self):
        termios = self.termios
        now = termios.tcgetattr(self.input)
        now[0] &= ~(termios.BRKINT | termios.ICRNL | termios.INLCR | termios.IGNCR | termios.INPCK | termios.ISTRIP | termios.IXON)
        now[3] &= ~(termios.ECHO | termios.ICANON | termios.IEXTEN | termios.ISIG)
        now[6][termios.VMIN], now[6][termios.VTIME] = 1, 0
        termios.tcsetattr(self.input, termios.TCSADRAIN, now)  # what was typed while the program started is not lost

    def leave(self):
        os.write(self.wake, b"x")
        try:
            self.termios.tcsetattr(self.input, self.termios.TCSADRAIN, self.before)
        except self.termios.error:
            pass  # the terminal is gone

    def read(self):
        import select
        try:
            ready, _, _ = select.select([self.input, self.woken], [], [])
            if self.woken in ready:
                os.read(self.woken, 64)
                return None
            data = os.read(self.input, 65536)
        except (OSError, ValueError):
            return None
        return (self.decoder.decode(data), False) if data else None

    def write(self, text):
        data = text.encode("utf-8", "replace")
        while data:
            try:
                data = data[os.write(self.output, data):]
            except BlockingIOError:
                import select
                select.select([], [self.output], [])
            except OSError:
                return  # nobody sees it any more; the keys say so too

    def size(self):
        try:
            return tuple(os.get_terminal_size(self.output))
        except OSError:
            return 80, 24


class Windows:
    erase = "\x7f"

    def __init__(self):
        from .windows import Console
        self.console = Console()
        self.enter, self.leave, self.read, self.write, self.size = (getattr(self.console, name) for name in ("enter", "leave", "read", "write", "size"))


def person(piped: str) -> bool:
    """Whether somebody sits before the program and may be asked: its messages go to a terminal, and its input is one too or comes from
    another command of the line (piped: piped.kind). Not on a build server, and not for a program that was sent into the background: the
    terminal is another's then, and the system stops who takes it."""
    if os.environ.get("CI") or not (sys.stderr and sys.stderr.isatty()) or not piped and not (sys.stdin and sys.stdin.isatty()):
        return False
    try:
        if os.name == "nt":
            Windows()
            return True
        terminal = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
        try:
            return os.tcgetpgrp(terminal) == os.getpgrp()
        finally:
            os.close(terminal)
    except (OSError, ImportError):
        return False


def there() -> bool:
    """Whether somebody sits at a terminal: what is asked can be answered, and what is drawn is seen."""
    if not (sys.stdout and sys.stdout.isatty()):
        return False
    try:
        Windows() if os.name == "nt" else Unix()
        return True
    except (OSError, ImportError):
        return False


def signals(inbox) -> None:
    """The system's own words for the program, into the same box: the window has another size, or it is time to end."""
    def put(kind, value=None):
        return lambda *_: inbox.put((kind, value if kind != "keys" else (value, time.time())))
    for name, act in (("SIGWINCH", put("size")), ("SIGTERM", put("end", "stopped")), ("SIGHUP", put("end", "hangup")), ("SIGBREAK", put("end", "stopped")),
                      ("SIGINT", put("keys", "\x03"))):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), act)


def lend(terminal: Terminal, work) -> None:
    """The terminal is another program's (an editor) until that ends: its keys are not read here, and its Ctrl+C is not ours."""
    terminal.leave()
    if terminal.thread is not None:
        terminal.thread.join(2)
    was = signal.signal(signal.SIGINT, lambda *_: None)
    try:
        work()
    finally:
        signal.signal(signal.SIGINT, was)
        terminal.enter()


def stop_for_a_while(terminal: Terminal) -> None:
    """Ctrl+Z, for a shell with jobs: the program stands still until fg, and the terminal is the shell's meanwhile."""
    terminal.leave()
    was = signal.signal(signal.SIGTSTP, signal.SIG_DFL)
    os.kill(0, signal.SIGTSTP)  # the script that started it too, or the shell would wait for that
    signal.signal(signal.SIGTSTP, was)
    terminal.enter()
