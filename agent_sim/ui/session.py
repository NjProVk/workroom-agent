"""Interactive chat session helpers."""
from __future__ import annotations

from contextlib import contextmanager
import signal
import threading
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
        print("\n⏹ " + t("keys.stopping"), flush=True)

    previous = signal.signal(signal.SIGINT, interrupted)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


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
    finally:
        control.left_over = await control.drain_inject()  # sent after the agent's last step: nobody read them
        control.finish()
        set_active_control(None)


def build_idle_session(
    completer=None,
    extra_bindings: KeyBindings | None = None,
) -> PromptSession:
    from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
    from prompt_toolkit.history import InMemoryHistory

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
    )
