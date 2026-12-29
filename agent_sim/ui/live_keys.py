"""The keyboard while the agent works, and the line a question is answered on.

One reader for Windows, Linux and macOS: prompt_toolkit's own input, which the message line between two turns uses too. While
a turn runs every key goes through it, so a key pressed before a question was seen belongs to the message being written and
never answers the question.
"""
from __future__ import annotations

import _thread
from collections import deque
import sys
import threading
import time

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.keys import Keys
from rich.text import Text

from agent_sim.core.debug import ignored as _ignored
from agent_sim.core.i18n import t

QUIET = 0.6     # seconds without a key, once a question is shown, before it takes the keyboard
ESCAPE = 0.1    # an Esc this long alone is the Esc key, not the beginning of an arrow's code
PAUSE = 0.03    # between two looks at the keyboard

EDITS = {Keys.Left: "left", Keys.Right: "right", Keys.Home: "home", Keys.End: "end", Keys.ControlA: "home", Keys.ControlE: "end",
         Keys.ControlLeft: "word-left", Keys.ControlRight: "word-right", Keys.Delete: "delete", Keys.ControlDelete: "word-delete",
         Keys.ControlW: "word-backspace", Keys.ControlU: "clear", Keys.Escape: "clear", Keys.ControlZ: "undo", Keys.ControlY: "redo"}
ENTER = (Keys.ControlM, Keys.ControlJ)


def is_terminal(stream) -> bool:
    """Whether the stream is a terminal. For Windows' NUL isatty() says so too: it is asked for its console there."""
    try:
        if stream is None or not stream.isatty():
            return False
        if sys.platform != "win32":
            return True
        import ctypes
        import msvcrt
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
        return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(ctypes.c_uint32())))
    except (AttributeError, ValueError, OSError):  # closed, or no real file
        return False


def at_terminal() -> bool:
    """Whether a person can answer here: a script, a pipe or a service cannot."""
    return is_terminal(sys.stdin)


def _open():
    if not at_terminal():
        return None
    try:
        from prompt_toolkit.input import create_input
        return create_input()
    except Exception as error:  # no console after all: the turn goes on without the keys
        _ignored("ui/live_keys.py:open", error)
        return None


def _waiting(source) -> bool:
    """Whether something has come from the keyboard (and is not read yet)."""
    if sys.platform == "win32":
        from prompt_toolkit.eventloop.win32 import wait_for_handles
        return wait_for_handles([source.handle], timeout=0) is not None
    import select
    return bool(select.select([source.fileno()], [], [], 0)[0])


def _pasting(on: bool) -> None:
    """Text pasted while the agent works comes as one piece, not as a message for each of its lines."""
    screen = sys.__stdout__  # the terminal itself: the live answer puts a writer of its own in place of sys.stdout
    if sys.platform == "win32" or not is_terminal(screen):  # Windows' reader knows a paste by itself
        return
    screen.write("\x1b[?2004h" if on else "\x1b[?2004l")
    screen.flush()


_writers = deque(maxlen=64)


def keep_writers() -> None:
    """Something has just been put in place of sys.stdout: it is held on to for a while after it is taken away again. A word of another thread,
    a key's or a tool's, may be on its way into it then, and print() of an older Python does not hold on to what it writes to."""
    _writers.append((sys.stdout, sys.stderr))


_kept = False


def keep_terminal() -> None:
    """However the program ends, in the middle of an answer too, its terminal is as it was before."""
    global _kept
    if _kept or not at_terminal():
        return
    _kept = True
    import atexit
    number = sys.stdin.fileno()
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        handle, before = ctypes.c_void_p(msvcrt.get_osfhandle(number)), ctypes.c_uint32()
        ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(before))
    else:
        import termios
        before = termios.tcgetattr(number)

    def back():
        try:
            if sys.platform == "win32":
                ctypes.windll.kernel32.SetConsoleMode(handle, before)
            else:
                termios.tcsetattr(number, termios.TCSANOW, before)
                _pasting(False)
        except Exception as error:  # the terminal itself has gone
            _ignored("ui/live_keys.py:keep_terminal", error)
    for _ in range(2):  # a Ctrl+C at this very moment breaks off the first one
        atexit.register(back)


class LiveKeys:
    """What is typed while the agent works: the draft shown under the answer, and the keys that stop a tool or the turn."""

    def __init__(self, control, source=None):
        self.control = control
        self.lock = threading.Lock()
        self.dirty = False
        self._editor = Buffer()
        self._source = source
        self._raw = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._let_go = threading.Event()
        self._last = 0.0        # when a key was pressed last
        self._asked = False     # a question is on the screen and does not take the keyboard yet

    # The draft ------------------------------------------------------------------------------------
    @property
    def buffer(self) -> str:
        return self._editor.text

    @buffer.setter
    def buffer(self, value: str) -> None:
        self._editor.document = Document(value, len(value))

    def edit(self, key: str) -> None:
        """An edit of the draft by its name (word-backspace, undo, left...), or text to write into it."""
        from agent_sim.ui.editing import delete_word
        with self.lock:
            editor = self._editor
            if key == "undo":
                editor.undo()
            elif key == "redo":
                editor.redo()
            elif key in ("left", "right", "word-left", "word-right", "home", "end"):
                if key == "home":
                    editor.cursor_position = 0
                elif key == "end":
                    editor.cursor_position = len(editor.text)
                elif key == "word-left":
                    editor.cursor_position += editor.document.find_start_of_previous_word() or -editor.cursor_position
                elif key == "word-right":
                    editor.cursor_position += editor.document.find_next_word_ending() or len(editor.text) - editor.cursor_position
                else:
                    editor.cursor_position = max(0, min(len(editor.text), editor.cursor_position + (1 if key == "right" else -1)))
            else:
                editor.save_to_undo_stack()
                if key == "backspace":
                    editor.delete_before_cursor(1)
                elif key == "delete":
                    editor.delete(1)
                elif key in ("word-backspace", "word-delete"):
                    delete_word(editor, backward=key == "word-backspace")
                elif key == "clear":
                    editor.text = ""
                else:
                    editor.insert_text(key)
            self.dirty = True

    def footer_text(self, tps: float = 0.0) -> Text:
        with self.lock:
            pos = self._editor.cursor_position
            typed = (self.buffer[:pos] + "▋" + self.buffer[pos:]).replace("\n", " ⏎ ")
        model = ctx = ""
        if self.control:
            model = self.control.model_name or ""
            if self.control.ctx_limit > 0:
                pct = self.control.ctx_percent() or 0.0
                ctx = f"  ctx {self.control.ctx_used:,}/{self.control.ctx_limit:,} ({pct:.1f}%)"
        right = t("keys.hint")
        if model:
            right = f"{model}{ctx}  ·  {right}"
        if tps > 0:
            right = f"{tps:.1f} t/s  ·  {right}"
        return Text.assemble((f"› {typed}", "bold yellow"), ("\n", ""), (right, "dim"))

    # The keyboard ---------------------------------------------------------------------------------
    def start(self) -> None:
        """From here to stop() the keys are read as they are pressed and nothing is echoed over the answer."""
        if self.control is None or self._thread is not None:
            return
        self._source = self._source or _open()
        if self._source is None:
            return
        self._raw = self._source.raw_mode()
        self._raw.__enter__()
        _pasting(True)
        self._stop.clear()
        self._paused.clear()
        # What was pressed after the message's Enter was read together with it.
        from prompt_toolkit.input.typeahead import get_typeahead
        self.take(get_typeahead(self._source))
        self._thread = threading.Thread(target=self._read, name="live-keys", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        try:
            self._give_back()
        except KeyboardInterrupt:  # Ctrl+C pressed once more while the turn ends: the shell would be left without an echo
            self._give_back()
            raise

    def _give_back(self) -> None:
        """What is done is forgotten only then: begun anew, it goes on from there."""
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=0.5)
        self._thread = None
        if self._raw is not None:
            self._raw.__exit__(None, None, None)
            _pasting(False)
            self._raw = None

    def pause(self) -> None:
        """Let go of the keyboard: a question reads it now. What is pressed meanwhile waits."""
        if self._thread is None:
            return
        self._let_go.clear()
        self._paused.set()
        if threading.current_thread() is not self._thread:
            self._let_go.wait(0.5)

    def resume(self) -> None:
        if self._raw is not None:
            _pasting(True)  # a question's line switches it off when it ends
        self._paused.clear()

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    def settle(self, over=lambda: False) -> None:
        """A question has just been shown. Until the keyboard rests, what is typed goes on into the message being written, and
        an Enter does nothing: it was meant for the message, or came before anybody could read the question."""
        if self._thread is None:
            return  # nobody types here
        shown, empty = time.monotonic(), not self.buffer
        self._asked = True
        self.resume()
        try:
            while not over():
                rest = QUIET - (time.monotonic() - max(shown, self._last))
                if rest <= 0:
                    break
                time.sleep(min(rest, 0.05))
        finally:
            self.pause()
            self._asked = False
        from agent_sim.core.confirmation import normalize_answer
        if empty and normalize_answer(self.buffer) in ("y", "n", "a", "r"):
            self.buffer = ""  # an answer given too soon is not the beginning of a message

    def _read(self) -> None:
        fresh = 0.0
        while not self._stop.is_set():
            try:
                if self._paused.is_set():
                    self._let_go.set()
                    time.sleep(PAUSE)
                elif _waiting(self._source):
                    fresh = time.monotonic()
                    self.take(self._source.read_keys())
                    if self._source.closed:  # the terminal is gone
                        break
                else:
                    if time.monotonic() - fresh > ESCAPE:
                        self.take(self._source.flush_keys())
                    time.sleep(PAUSE)
            except Exception as error:
                _ignored("ui/live_keys.py:read", error)
                time.sleep(0.05)
        self._let_go.set()

    def take(self, presses) -> None:
        alt = False
        for index, press in enumerate(presses):
            if press.key == Keys.Escape and index + 1 < len(presses):
                alt = True  # Alt with the next key comes as Esc and the key
                continue
            self._press(press.key, press.data, alt)
            alt = False

    def _press(self, key, data: str, alt: bool) -> None:
        if key == Keys.CPRResponse:  # the terminal's answer about its cursor, not a key
            return
        self._last = time.monotonic()
        control = self.control
        if key == Keys.ControlK:  # only the tool started last; the turn goes on
            print("\n" + control.request_tool_cancel(), flush=True)
        elif key in (Keys.ControlC, Keys.ControlP):
            if key == Keys.ControlC and control.cancelled:
                _thread.interrupt_main()  # pressed again while the turn is still ending: the program itself ends
                return
            control.request_cancel()
            print("\n⏹ " + t("keys.stopping"), flush=True)
        elif key in ENTER:
            if not self._asked:
                self._send()
        elif key == Keys.ControlH:
            from agent_sim.ui.editing import _native_windows_input
            whole = "\x7f" if _native_windows_input(self._source) else "\x08"
            self.edit("word-backspace" if alt or data == whole else "backspace")
        elif key == Keys.BracketedPaste:
            self.edit(data.replace("\r\n", "\n").replace("\r", "\n"))
        elif alt:
            word = {"b": "word-left", "f": "word-right", "d": "word-delete"}.get(str(key))
            if word:
                self.edit(word)
        elif key in EDITS:
            self.edit(EDITS[key])
        elif not isinstance(key, Keys) and key.isprintable():
            self.edit(key)
        self.dirty = True

    def _send(self) -> None:
        with self.lock:
            text = self.buffer.strip()
            self._editor.reset()
            self.dirty = True
        if text:
            print("\n" + self.control.say(text), flush=True)


# A question ----------------------------------------------------------------------------------------
def read_line(prompt: Text, console) -> str:
    """One line typed as the answer to a question. Ctrl+C raises KeyboardInterrupt at once (input() in a thread went on waiting
    for Enter on Linux), and so does Ctrl+P; Ctrl+K raises ToolStopped, Ctrl+D EOFError."""
    import asyncio
    from io import StringIO

    from prompt_toolkit import PromptSession
    from prompt_toolkit.formatted_text import ANSI
    from prompt_toolkit.history import DummyHistory
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.input.typeahead import clear_typeahead
    from rich.console import Console

    from agent_sim.core.confirmation import ToolStopped
    from agent_sim.ui.editing import add_editing_bindings

    keys = KeyBindings()
    add_editing_bindings(keys)

    @keys.add("c-p")
    def _(event):
        event.app.exit(exception=KeyboardInterrupt)

    @keys.add("c-k")
    def _(event):
        event.app.exit(exception=ToolStopped)

    from agent_sim.ui.session import _screen
    screen = _screen()
    if screen is False:  # Windows with its output in a file: a plain line, with the terminal as a plain line needs it
        from prompt_toolkit.input import create_input
        with create_input().cooked_mode():
            return console.input(prompt)
    drawn = StringIO()
    Console(file=drawn, force_terminal=True, color_system=console.color_system or "standard", width=10_000).print(prompt, end="")
    session = PromptSession(history=DummyHistory(), key_bindings=keys, output=screen)
    clear_typeahead(session.app.input)
    try:
        asyncio.get_running_loop()
        inside = True
    except RuntimeError:
        inside = False
    return session.prompt(ANSI(drawn.getvalue()), in_thread=inside)
