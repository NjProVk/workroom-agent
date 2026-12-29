"""The keyboard while the agent works (ui/live_keys.py): the same reader on every system."""
import asyncio
from contextlib import contextmanager
import gc
import io
import os
import signal
import sys
import threading
import time
from types import SimpleNamespace
import weakref

from prompt_toolkit.input import create_pipe_input
import pytest

from agent_sim.core.run_control import RunControl, end_task
from agent_sim.ui import live_keys
from agent_sim.ui.live_keys import LiveKeys


@contextmanager
def keyboard(control=None):
    """The reader at work, and a function that presses keys and waits until they are read."""
    with create_pipe_input() as pipe:
        keys = LiveKeys(control or RunControl(), source=pipe)
        keys.start()

        def press(text, until=lambda: True):
            seen = keys._last
            pipe.send_text(text)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and (keys._last == seen or not until()):
                time.sleep(0.01)
        try:
            yield keys, press
        finally:
            keys.stop()


def test_ctrl_k_stops_the_tool_and_ctrl_p_the_turn(capsys):
    control, stopped = RunControl(), []
    control.request_tool_cancel = lambda: stopped.append(True) or "tool stopped"
    with keyboard(control) as (keys, press):
        press("\x0b", lambda: stopped)
        assert stopped == [True] and not control.cancelled
        press("\x10", lambda: control.cancelled)
        assert control.cancelled and control.cancel.is_set()
    assert "tool stopped" in capsys.readouterr().out


def test_ctrl_c_stops_the_turn_and_pressed_again_ends_the_program(monkeypatch):
    left = []
    monkeypatch.setattr(live_keys._thread, "interrupt_main", lambda: left.append(True))
    control = RunControl()
    with keyboard(control) as (keys, press):
        press("\x03", lambda: control.cancelled)
        assert control.cancelled and not left
        press("\x03", lambda: left)
        assert left == [True]


def test_a_ctrl_c_in_the_last_moment_of_an_answer_still_ends_the_program(monkeypatch):
    """The turn ends what drew its last line and waits for that. A Ctrl+C that comes just then is told to the turn, and is the program's end:
    it was taken for the end of the line, and the program stood there as if nobody had pressed."""
    from agent_sim.core import StreamEvent
    from agent_sim.ui import console
    monkeypatch.setattr(console, "console", console.Console(file=io.StringIO(), width=100))
    pressed = LiveKeys.stop
    monkeypatch.setattr(LiveKeys, "stop", lambda keys: (pressed(keys), asyncio.current_task().cancel()))

    async def answer():
        yield StreamEvent(type="content", payload="word")
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(console.print_stream(answer(), control=RunControl()))

    async def ends_what_went_along():
        async def goes_along():
            await asyncio.sleep(30)
        beside = asyncio.create_task(goes_along())
        await asyncio.sleep(0)
        await end_task(beside)  # its own end is no news to who waits
        assert beside.cancelled()
        return "went on"
    assert asyncio.run(ends_what_went_along()) == "went on"


def test_what_an_answer_writes_through_outlives_it(monkeypatch):
    """A key's own word may be on its way into it when the answer ends. print() of Python 3.12.3, which is Ubuntu 24.04's, does not hold on to
    what it writes to: the whole program crashed, once in a hundred times."""
    from agent_sim.core import StreamEvent
    from agent_sim.ui import console, turn_tui
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.output import DummyOutput
    monkeypatch.setattr(console, "console", console.Console(file=io.StringIO(), force_terminal=True, width=100))
    writers = []

    async def answer():
        yield StreamEvent(type="content", payload="word")
        writers.append((type(sys.stdout).__name__, weakref.ref(sys.stdout)))
        yield StreamEvent(type="done", payload="word")

    async def at_full_screen(pipe):
        with create_app_session(input=pipe, output=DummyOutput()):
            await turn_tui.TurnTUI(RunControl(ui_mode="tui")).run_stream(answer())
    asyncio.run(console.print_stream(answer(), control=RunControl()))
    with create_pipe_input() as pipe:
        asyncio.run(asyncio.wait_for(at_full_screen(pipe), 10))
    gc.collect()
    assert [name for name, _writer in writers] == ["FileProxy", "LogOutput"] and all(writer() is not None for _name, writer in writers)


def test_ctrl_c_while_a_word_is_on_its_way_to_the_screen(monkeypatch):
    """A signal's own words cannot be written in the middle of others: they are left out, and the turn ends all the same."""
    from agent_sim.ui.session import ctrl_c_stops_the_turn
    control = RunControl()

    class Screen(io.RawIOBase):
        def writable(self):
            return True

        def write(self, data):
            if not control.cancelled:
                signal.raise_signal(signal.SIGINT)
            return len(data)
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BufferedWriter(Screen()), encoding="utf-8"))
    with ctrl_c_stops_the_turn(control):
        print("word", flush=True)
    assert control.cancelled


def test_text_and_enter_reach_the_agent_and_commands_are_carried_out(capsys):
    control, commands = RunControl(), []
    control.runtime_command_handler = lambda text: commands.append(text) or "vision off" if text.startswith("/") else None
    with keyboard(control) as (keys, press):
        press("also this\r", lambda: not keys.buffer)
        press("/vision off\r", lambda: commands)
    assert control._inject_sync.get_nowait() == "also this" and commands == ["/vision off"]
    said = capsys.readouterr().out
    assert "to the agent: also this" in said and "vision off" in said


@pytest.mark.parametrize("typed,left", [
    ("alpha beta\x7f", "alpha bet"), ("alpha beta\x08", "alpha "), ("alpha beta\x17", "alpha "), ("alpha beta\x17\x1a", "alpha beta"),
    ("alpha beta\x1b\x7f", "alpha "),                    # Alt+Backspace
    ("alpha beta\x1b[D\x1b[DX", "alpha beXta"),          # arrows are not Esc and letters
    ("alpha beta\x1b[H\x1b[3~", "lpha beta"), ("alpha beta\x15new", "new"), ("привет, 你好 🙂", "привет, 你好 🙂"),
])
def test_the_draft_is_edited_as_the_message_line_is(typed, left):
    with keyboard() as (keys, press):
        press(typed, lambda: keys.buffer == left)
        assert keys.buffer == left


def test_esc_alone_clears_the_draft_and_stops_nothing():
    control = RunControl()
    with keyboard(control) as (keys, press):
        press("draft", lambda: keys.buffer == "draft")
        press("\x1b", lambda: not keys.buffer)
        assert keys.buffer == "" and not control.cancelled


def test_a_paste_of_several_lines_is_one_message():
    control = RunControl()
    with keyboard(control) as (keys, press):
        press("\x1b[200~first\r\nsecond\x1b[201~", lambda: "second" in keys.buffer)
        assert keys.buffer == "first\nsecond" and control._inject_sync.empty()
        assert "first ⏎ second" in keys.footer_text().plain
        press("\r", lambda: not keys.buffer)
        assert control._inject_sync.get_nowait() == "first\nsecond"


def test_nobody_reads_the_keyboard_while_a_question_does():
    control = RunControl()
    with keyboard(control) as (keys, press):
        keys.pause()
        assert keys.paused
        keys._source.send_text("y\r")
        time.sleep(0.2)
        assert keys.buffer == "" and len(keys._source.read_keys()) == 2  # still there for the question's line
        keys.resume()
        press("on", lambda: keys.buffer == "on")
        assert keys.buffer == "on"


def test_ctrl_c_while_the_turn_ends_still_gives_the_keyboard_back(monkeypatch):
    """Pressed again and again, it comes at any line of that: the shell would be left without an echo."""
    class Raw:
        on = False

        def __enter__(self):
            Raw.on = True

        def __exit__(self, *_):
            Raw.on = False
    whole, step = False, 0
    while not whole:
        step += 1
        with create_pipe_input() as pipe:
            monkeypatch.setattr(pipe, "raw_mode", Raw, raising=False)
            keys, seen = LiveKeys(RunControl(), source=pipe), []
            keys.start()

            def line_by_line(frame, event, _what):
                if frame.f_code.co_filename != live_keys.__file__ or frame.f_code.co_name == "stop":
                    return line_by_line
                if event == "line":
                    seen.append(frame.f_lineno)
                    if len(seen) == step:
                        sys.settrace(None)
                        raise KeyboardInterrupt
                return line_by_line
            sys.settrace(line_by_line)
            try:
                keys.stop()
                whole = True  # it has no more lines than that
            except KeyboardInterrupt:
                pass
            finally:
                sys.settrace(None)
            assert not Raw.on, f"interrupted at line {seen[-1]}"
    assert step > 5


def test_a_question_waits_for_the_keyboard_to_rest(monkeypatch):
    monkeypatch.setattr(live_keys, "QUIET", 1.0)  # far more than the gaps below, which a slow machine makes longer
    control = RunControl()
    with keyboard(control) as (keys, press):
        press("add a te", lambda: keys.buffer == "add a te")
        keys.pause()
        done = []
        waiting = threading.Thread(target=lambda: (keys.settle(), done.append(time.monotonic())))
        started = time.monotonic()
        waiting.start()
        time.sleep(0.15)
        keys._source.send_text("st")  # written on under the question
        time.sleep(0.2)
        keys._source.send_text("\r")  # and its Enter
        waiting.join(10)
        assert done[0] - started > 1.3 and keys.paused
        assert keys.buffer == "add a test" and control._inject_sync.empty()  # neither an answer nor sent: it stays


def test_an_answer_given_before_the_question_could_be_read_is_not_a_message(monkeypatch):
    monkeypatch.setattr(live_keys, "QUIET", 0.2)
    control = RunControl()
    with keyboard(control) as (keys, press):
        keys.pause()
        keys._source.send_text("y\r")
        keys.settle()
        assert keys.buffer == "" and control._inject_sync.empty()


def test_what_was_typed_ahead_of_the_turn_does_not_answer_its_question():
    """prompt_toolkit keeps what came in one read with the message's Enter for its next line, which a question would be."""
    from prompt_toolkit.input.typeahead import get_typeahead, store_typeahead
    from prompt_toolkit.key_binding.key_processor import KeyPress
    from prompt_toolkit.keys import Keys
    with create_pipe_input() as pipe:
        store_typeahead(pipe, [KeyPress("h", "h"), KeyPress("i", "i"), KeyPress(Keys.ControlM, "\r"), KeyPress("x", "x")])
        control = RunControl()
        keys = LiveKeys(control, source=pipe)
        keys.start()
        try:
            assert get_typeahead(pipe) == [] and keys.buffer == "x" and control._inject_sync.get_nowait() == "hi"
        finally:
            keys.stop()


def test_without_a_terminal_nothing_is_read_and_nothing_waits():
    keys = LiveKeys(RunControl())
    keys.start()
    started = time.monotonic()
    keys.settle()
    keys.pause(), keys.resume(), keys.stop()
    assert time.monotonic() - started < 0.2


def test_the_empty_device_is_no_terminal():
    """Windows' isatty() says that NUL is one: the console asked a question there and waited for good."""
    with open(os.devnull, encoding="utf-8") as nothing:
        assert not live_keys.is_terminal(nothing)
    assert not live_keys.is_terminal(None) and not live_keys.is_terminal(nothing)  # closed


@pytest.mark.skipif(os.name != "nt", reason="Windows tells of a closed window in a way of its own")
def test_a_closed_window_stops_what_was_started(monkeypatch):
    from agent_sim.core.background_tasks import background_tasks
    from agent_sim.ui.session import ends_with_the_terminal
    stopped, control = [], RunControl()
    monkeypatch.setattr(background_tasks, "stop_all", lambda: stopped.append(True))
    with ends_with_the_terminal(control) as told:
        assert told(0) == 0 and not stopped  # Ctrl+C goes its usual way
        assert told(2) == 0 and stopped and not control.cancelled  # the window; Windows ends the program itself after this
        control.running = True  # closed in the middle of an answer: the turn gets to its own end first, and is saved by it

        def the_turn():
            while not control.cancelled:
                time.sleep(0.01)
            time.sleep(0.2)
            control.finish()
        threading.Thread(target=the_turn, daemon=True).start()
        assert told(2) == 0 and control.cancelled and not control.running


@pytest.mark.parametrize("beside", [False, True])
def test_the_beginning_of_an_answer_is_kept_when_the_end_comes_while_it_is_drawn(monkeypatch, beside):
    """The signal finds the program at work on the turn, or on what goes along with it, not waiting for the next words."""
    from agent_sim import main
    from agent_sim.core import StreamEvent
    from agent_sim.core.memory import ChatMemory
    from agent_sim.core.model_info import ModelInfo
    from agent_sim.ui.session import ends_with_the_terminal
    memory, saved, control = ChatMemory(), [], RunControl()

    async def told():
        signal.raise_signal(signal.SIGTERM)

    async def stream(text):
        memory.add_user(text)
        yield StreamEvent("content", "word1 word2")
        await (asyncio.create_task(told()) if beside else told())

    monkeypatch.setattr("agent_sim.core.session_history.save_session_snapshot", lambda mode: saved.append(memory.get_all()[-1]))
    mode = SimpleNamespace(memory=memory, stream=stream, _model_info=ModelInfo(display_name="test"))
    with ends_with_the_terminal(control), pytest.raises(SystemExit) as end:
        asyncio.run(main.run_loop("chat", False, mode=mode, control=control, single_message="hi"))
    assert end.value.code == 128 + signal.SIGTERM
    assert saved[-1].type == "ai" and saved[-1].content.startswith("word1 word2")
