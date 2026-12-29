"""The whole console in a real terminal, with keys pressed as a person presses them (Linux and macOS; the reader itself is
checked on every system in test_live_keys.py)."""
import json
import os
import sys
import time

import pytest

if sys.platform == "win32":
    pytest.skip("A pseudo-terminal of its own needs Linux or macOS", allow_module_level=True)

from agent_sim.core.i18n import table
from agent_sim.tests.console_terminal import PLAN, ROOT, Console, after, refusal, slowly

FILE = ("write_file", {"path": "hello.py", "content": "print('hello')\n"})
LONG = ("run_command", {"cmd_command": "sleep 300", "run_in_background": True})


def played(before=0.0):
    def play(request, words, planning, last):
        if planning and "wait for me" not in words:
            return PLAN
        if last == "tool":
            return "Done with it."
        if words.startswith("write"):
            return after(before, FILE)
        if words.startswith("start"):
            return LONG
        if words.startswith("long"):
            return slowly([f"word{number}" for number in range(1, 200)])
        if "wait for me" in words:  # the orchestrator puts its own words around the person's
            return after(30, "late")
        return "Hello from the model."
    return play


def test_an_enter_pressed_beforehand_allows_nothing(tmp_path):
    with Console(tmp_path, played(before=1.5)) as console:
        console.ready()
        console.send("write a file\r")
        time.sleep(0.8)
        console.send("\r")  # the model still thinks: nobody has seen a question
        assert console.shows("Run it?")
        time.sleep(1.5)
        assert not (console.work / "hello.py").exists()
        console.send("y\r")
        assert console.shows("Done with it.")
        assert (console.work / "hello.py").is_file()


def test_the_end_of_a_message_does_not_answer_the_question_that_came_up_under_it(tmp_path):
    with Console(tmp_path, played(before=1.0)) as console:
        console.ready()
        console.send("write a file\r")
        assert console.shows(table("en")["view.generated"].format(name="write_file"))  # the question comes right after this
        for letter in "and a test too":
            console.send(letter)
            time.sleep(0.05)
        console.send("\r\r")
        assert console.shows("Run it?")
        time.sleep(1.0)
        assert not (console.work / "hello.py").exists()
        console.send("n\r")
        assert console.shows("Done with it.")
        console.send("\r")  # what was typed stood in the message line all the while
        assert console.shows("Hello from the model.")
        assert any("and a test too" in str(request["messages"][-1]["content"]) for request in console.model.requests)


@pytest.mark.parametrize("mode", ["agent", "chat", "orchestrator"])
@pytest.mark.parametrize("key", ["\x03", "\x10"])
def test_the_answer_stops_and_the_console_goes_on(tmp_path, mode, key):
    with Console(tmp_path, played(), "--mode", mode) as console:
        before = console.ready()
        console.send("wait for me\r")  # the model says nothing: only the key ends the turn
        time.sleep(2.0)
        started = time.monotonic()
        console.send(key)
        assert console.shows("Stopping", since=before) and console.shows("Stopped.", since=before)
        assert time.monotonic() - started < 5
        assert not console.ended()


def test_ctrl_c_on_a_question_answers_no_at_once(tmp_path):
    with Console(tmp_path, played()) as console:
        console.ready()
        console.send("write a file\r")
        assert console.shows("Run it?")
        time.sleep(0.3)
        console.send("\x03")
        assert console.shows("Stopped.", 5)
        assert not console.ended() and not (console.work / "hello.py").exists()


def test_one_ctrl_c_loses_neither_the_message_nor_the_console(tmp_path):
    with Console(tmp_path, played()) as console:
        console.ready()
        console.send("a long message")
        time.sleep(0.3)
        console.send("\x03")
        time.sleep(0.5)
        assert not console.ended()
        console.send("\x1b[A\r")  # the arrow up brings it back
        assert console.shows("Hello from the model.")
        assert "a long message" in str(console.model.requests[-1]["messages"])
        time.sleep(0.5)
        console.send("\x03")
        assert console.shows("Ctrl+C once more, or Ctrl+D, to leave.")
        console.send("\x03")
        assert console.exit_code() == 0


def saved(console):
    """The messages of the conversation as it was saved."""
    path = next((console.work.parent / "home").rglob("conversation.json"))
    return json.loads(path.read_text(encoding="utf-8"))["messages"]


@pytest.mark.parametrize("ending,code", [("keys", 130), ("window", 129)])
def test_an_answer_broken_off_by_the_end_of_the_program_is_kept(tmp_path, ending, code):
    import signal
    with Console(tmp_path, played()) as console:
        console.ready()
        console.send("long, please\r")
        assert console.shows("word5")
        console.send("\x03\x03") if ending == "keys" else console.process.send_signal(signal.SIGHUP)
        assert console.exit_code() == code
        last = saved(console)[-1]
        assert last["role"] == "assistant" and last["content"].startswith("word1 word2 word3")


def test_a_command_typed_behind_ctrl_c_waits_in_the_message_line(tmp_path):
    with Console(tmp_path, played()) as console:
        console.ready()
        console.send("long, please\r")
        assert console.shows("word5")
        before = len(console.text)
        console.send("\x03/exit\r")
        assert console.shows("Stopped.", since=before) and console.shows("You: /exit", since=before)
        assert "works between answers" not in console.text[before:] and not console.ended()
        time.sleep(0.3)
        console.send("\r")
        assert console.exit_code() == 0


def test_what_is_typed_while_the_agent_answers_is_not_lost(tmp_path):
    with Console(tmp_path, played(), "--mode", "chat") as console:
        console.ready()
        console.send("long, please\r")
        assert console.shows("word5")
        console.send("hello after that\r")  # this mode reads nothing while it answers
        assert console.shows("goes as your next message: hello after that")
        assert console.shows("Hello from the model.", 60)
        assert [request["messages"][-1]["content"] for request in console.model.requests] == ["long, please", "hello after that"]


def ways(terminal) -> list:
    """How the terminal takes and shows what is typed. macOS keeps a sign among them that something typed waits to be read again (PENDIN)."""
    import termios
    now = termios.tcgetattr(terminal)[:4]
    return [*now[:3], now[3] & ~0x20000000 if sys.platform == "darwin" else now[3]]


def test_the_terminal_is_as_it_was_afterwards(tmp_path):
    import termios
    with Console(tmp_path, played()) as console:
        before = ways(console.terminal)
        console.ready()
        console.send("long, please\r")
        assert console.shows("word5")
        assert not termios.tcgetattr(console.terminal)[3] & termios.ECHO  # typed letters do not land in the answer
        console.send("\x03")
        time.sleep(0.05)
        console.send("\x03\x03")
        console.shows("Stopped.")
        console.send("\x03")
        time.sleep(0.2)
        console.send("\x03")
        assert console.exit_code() is not None, console.text[-2000:]
        assert ways(console.terminal) == before


@pytest.mark.parametrize("late", ["", "import _thread, atexit; atexit.register(_thread.interrupt_main); "])
def test_the_terminal_comes_back_however_the_program_ends(late):
    """The last resort: the program has ended with the keyboard still taken. late: Ctrl+C is pressed once more at that very moment."""
    import pty
    import subprocess
    ended = ("import sys; from agent_sim.core.run_control import RunControl; from agent_sim.ui.live_keys import LiveKeys, keep_terminal; keep_terminal(); keys = LiveKeys(RunControl()); keys.start(); "
             f"assert keys._raw is not None; {late}sys.exit(3)")
    ours, its = pty.openpty()
    before = ways(its)
    assert subprocess.run([sys.executable, "-c", ended], stdin=its, stdout=its, stderr=its, cwd=ROOT, timeout=60).returncode == 3
    assert ways(its) == before
    os.close(ours), os.close(its)


def test_another_folder_in_one_console_moves_no_other(tmp_path):
    first, second, third = (tmp_path / name for name in ("first", "second", "third"))
    for folder in (first, second, third):
        folder.mkdir()
    with Console(tmp_path, played(), work=first) as one, Console(tmp_path, played(), work=second) as two:
        one.ready(), two.ready()
        assert one.shows("first") and two.shows("second")  # each says where it works
        two.send(f"/set-project {third}\r")
        assert two.shows("For this console only")
        one.send("write a file\r")
        assert one.shows("Run it?")
        time.sleep(0.3)
        one.send("y\r")
        assert one.shows("Done with it.")
        assert (first / "hello.py").is_file() and not (third / "hello.py").exists()
        with Console(tmp_path, played(), work=second) as later:
            later.ready()
            later.send("write a file\r")
            assert later.shows("Run it?")
            time.sleep(0.3)
            later.send("y\r")
            assert later.shows("Done with it.")
        assert (second / "hello.py").is_file() and not (third / "hello.py").exists()


# Leaving --------------------------------------------------------------------------------------------------
def alive(process) -> bool:
    import psutil
    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def left_running(console):
    """The agent has started a command that outlives its turn: the process of it."""
    import psutil
    console.ready()
    console.send("start a server\r")
    assert console.shows("Run it?")
    time.sleep(0.9)
    console.send("y\r")
    assert console.shows("Done with it.")
    time.sleep(0.5)
    return next(child for child in psutil.Process(console.process.pid).children(recursive=True) if child.name() == "sleep")


@pytest.mark.parametrize("answer,stays,told", [("\r", False, "Stopped."), ("n\r", True, "It goes on by itself.")])
def test_a_command_left_running_is_asked_about_on_leaving(tmp_path, answer, stays, told):
    with Console(tmp_path, played()) as console:
        command = left_running(console)
        try:
            console.send("/exit\r")
            assert console.shows("Still running in the background:") and console.shows("Stop it before leaving?")
            assert str(command.pid) in console.text or str(command.ppid()) in console.text
            time.sleep(0.9)  # what is typed before the question can be read answers nothing
            console.send(answer)
            assert console.shows(told) and console.exit_code() == 0
            assert alive(command) is stays
        finally:
            if alive(command):
                command.kill()


def test_a_closed_terminal_ends_the_console_and_what_it_started(tmp_path):
    import signal
    with Console(tmp_path, played()) as console:
        command = left_running(console)
        console.process.send_signal(signal.SIGHUP)
        assert console.exit_code() == 128 + signal.SIGHUP and not alive(command)


@pytest.mark.parametrize("play,code", [(played(), 0), (lambda *_: refusal(401, "Invalid API key"), 1)])
def test_one_message_ends_by_itself_in_a_terminal_too(tmp_path, play, code):
    with Console(tmp_path, play, "--single", "hello") as console:
        assert console.exit_code(40) == code


def test_a_question_of_one_message_can_be_answered(tmp_path):
    with Console(tmp_path, played(), "--single", "write a file") as console:
        assert console.shows("Run it?")
        time.sleep(0.9)
        console.send("y\r")
        assert console.exit_code(40) == 0 and (console.work / "hello.py").is_file()
