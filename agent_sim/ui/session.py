"""Interactive chat session helpers."""
from __future__ import annotations

from contextlib import contextmanager
import os
import signal
import sys
import threading
import time
from typing import AsyncIterator

from prompt_toolkit import PromptSession
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.styles import Style

from agent_sim.core import StreamEvent
from agent_sim.core.i18n import t
from agent_sim.core.run_control import RunControl, set_active_control
from agent_sim.ui.console import print_stream

SESSION_STYLE = Style.from_dict({
    "completion-menu": "bg:#2b2b2b #ffffff",
    "completion-menu.completion": "bg:#2b2b2b #ffffff",
    "completion-menu.completion.current": "bg:#007acc #ffffff bold",
    "completion-menu.meta.completion": "bg:#2b2b2b #888888",
    "completion-menu.meta.completion.current": "bg:#007acc #eeeeee",
    "scrollbar.background": "bg:#222222",
    "scrollbar.button": "bg:#555555",
    "toolbar": "bg:#1e1e1e #cccccc",
    "toolbar-model": "bg:#1e1e1e #7bd88f bold",
    "toolbar-sep": "bg:#1e1e1e #555555",
    "toolbar-ctx": "bg:#1e1e1e #9cdcfe",
    "toolbar-hint": "bg:#1e1e1e #ce9178",
})


@contextmanager
def ctrl_c_stops_the_turn(control: RunControl):
    """Ctrl+C ends the answer, not the program; pressed again while the answer is still ending, it ends the program. At a terminal
    the key itself comes to ui/live_keys.py, this is for the signal: input from a pipe, `kill -INT`."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def interrupted(number, frame):
        if control.cancelled and callable(previous):
            previous(number, frame)
            return
        control.request_cancel()
        try:
            print("\n⏹ " + t("keys.stopping"), flush=True)
        except RuntimeError:  # the signal came in the middle of other words on their way to the screen
            pass

    previous = signal.signal(signal.SIGINT, interrupted)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


@contextmanager
def ends_with_the_terminal(control: RunControl | None = None):
    """The window of the terminal is closed, or the program is told to end: it ends as after Ctrl+C, and with it what the agent
    has started. Without this such a command went on by itself."""
    def told(number, frame):
        if number != signal.SIGTERM:  # nobody reads here any more, and a word written would be an error
            sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
        raise SystemExit(128 + number)

    before = {}
    for name in ("SIGHUP", "SIGTERM"):
        number = getattr(signal, name, None)
        if number is not None and signal.getsignal(number) != signal.SIG_IGN:  # ignored: started with nohup
            before[number] = signal.signal(number, told)
    try:
        with _told_of_a_closed_window(control) as told_by_windows:
            yield told_by_windows
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


@contextmanager
def _told_of_a_closed_window(control: RunControl | None):
    """Windows gives a program whose console window is closed about five seconds, and tells it on a thread of its own: enough to end
    the turn as Ctrl+C does, which saves what there is of the answer."""
    if os.name != "nt":
        yield None
        return
    import ctypes
    from agent_sim.core.background_tasks import background_tasks

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
    def told(event):
        if event in (2, 5, 6):  # closed, logged off, shut down
            until = time.monotonic() + 4
            if control is not None and control.running:
                control.request_cancel()
            background_tasks.stop_all()
            while control is not None and control.running and time.monotonic() < until:
                time.sleep(0.05)
        return 0

    ctypes.windll.kernel32.SetConsoleCtrlHandler(told, 1)
    try:
        yield told
    finally:
        ctypes.windll.kernel32.SetConsoleCtrlHandler(told, 0)


class PlainLines:
    """The message line where there is no terminal to draw one on: the messages of a script or a pipe, one in a line, and a
    console whose output goes into a file."""

    async def prompt_async(self, *_, default="", **__) -> str:
        """Reads in the main thread: nothing else goes on between two messages of a script."""
        if default:
            print(t("console.you"), default)
            return default
        line = sys.stdin.buffer.readline() if sys.stdin is not None else b""
        if not line:
            raise EOFError
        text = self._decoded(line).rstrip("\r\n")
        print(t("console.you"), text)
        return text

    @staticmethod
    def _decoded(line: bytes) -> str:
        try:
            return line.decode("utf-8-sig")
        except UnicodeDecodeError:  # `echo` of Windows' cmd writes in the code page of its window
            import locale
            page = "oem" if os.name == "nt" else locale.getencoding()
            return line.decode(page, errors="replace")


async def run_turn(
    stream: AsyncIterator[StreamEvent],
    session: PromptSession,
    control: RunControl,
) -> str:
    """Rich Live stream with › footer inside the Live panel (Esc/inject via keys)."""
    control.reset_for_turn()
    set_active_control(control)
    try:
        with ctrl_c_stops_the_turn(control):
            if control.ui_mode == "tui":
                from agent_sim.ui.turn_tui import TurnTUI

                return await TurnTUI(control).run_stream(stream)
            return await print_stream(stream, control=control, use_live=True)
    except Exception:
        control.outcome = "error"
        raise
    finally:
        control.left_over = await control.drain_inject()  # sent after the agent's last step: nobody read them
        control.finish()
        set_active_control(None)


def _screen():
    """Where the message line is drawn: the terminal, also while the output goes into a file (| tee); False without one."""
    from agent_sim.ui.live_keys import at_terminal, is_terminal
    if not at_terminal():
        return False
    if is_terminal(sys.stdout):
        return None  # prompt_toolkit's own choice
    if os.name == "nt" or not is_terminal(sys.stderr):
        return False
    from prompt_toolkit.output import create_output
    return create_output(always_prefer_tty=True)


def build_idle_session(
    completer=None,
    extra_bindings: KeyBindings | None = None,
) -> PromptSession | PlainLines:
    from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
    from prompt_toolkit.history import InMemoryHistory

    screen = _screen()
    if screen is False:
        return PlainLines()

    kb = extra_bindings or KeyBindings()

    def after_delete(event):
        text = event.app.current_buffer.text
        if text.startswith("/") and " " not in text:
            event.app.current_buffer.start_completion(select_first=False)

    from agent_sim.ui.editing import add_editing_bindings
    add_editing_bindings(kb, after_delete=after_delete)

    @kb.add("c-c")
    def _(event):
        # A message that has been written is not lost to one key: the line is cleared, and ↑ brings it back.
        if event.current_buffer.text:
            event.current_buffer.append_to_history()
            event.current_buffer.reset()
        else:
            event.app.exit(exception=KeyboardInterrupt)

    @kb.add("/")
    def _(event):
        event.app.current_buffer.insert_text("/")
        text = event.app.current_buffer.text
        if text.startswith("/") and " " not in text:
            event.app.current_buffer.start_completion(select_first=False)

    return PromptSession(
        completer=completer,
        complete_while_typing=True,
        key_bindings=kb,
        style=SESSION_STYLE,
        reserve_space_for_menu=6,
        auto_suggest=AutoSuggestFromHistory(),
        history=InMemoryHistory(),
        output=screen,
    )
