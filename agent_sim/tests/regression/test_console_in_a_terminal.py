"""The whole console in a real terminal, with keys pressed as a person presses them (Linux and macOS; the reader itself is
checked on every system in test_live_keys.py)."""
import sys
import time

import pytest

if sys.platform == "win32":
    pytest.skip("A pseudo-terminal of its own needs Linux or macOS", allow_module_level=True)

from agent_sim.tests.console_terminal import PLAN, Console, after, slowly

FILE = ("write_file", {"path": "hello.py", "content": "print('hello')\n"})


def played(before=0.0):
    def play(request, words, planning, last):
        if planning and "wait for me" not in words:
            return PLAN
        if last == "tool":
            return "Done with it."
        if words.startswith("write"):
            return after(before, FILE)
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
        assert console.shows("Generated write_file") or console.shows("Write a file")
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
        assert console.shows("Stopping", since=before) and console.shows("Interrupted", since=before)
        assert time.monotonic() - started < 5
        assert not console.ended()


def test_ctrl_c_on_a_question_answers_no_at_once(tmp_path):
    with Console(tmp_path, played()) as console:
        console.ready()
        console.send("write a file\r")
        assert console.shows("Run it?")
        time.sleep(0.3)
        console.send("\x03")
        assert console.shows("Interrupted", 5)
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


def test_what_is_typed_while_the_agent_answers_is_not_lost(tmp_path):
    with Console(tmp_path, played(), "--mode", "chat") as console:
        console.ready()
        console.send("long, please\r")
        assert console.shows("word5")
        console.send("hello after that\r")  # this mode reads nothing while it answers
        assert console.shows("goes as your next message: hello after that")
        assert console.shows("Hello from the model.", 60)
        assert [request["messages"][-1]["content"] for request in console.model.requests] == ["long, please", "hello after that"]


def test_the_terminal_is_as_it_was_afterwards(tmp_path):
    import termios
    with Console(tmp_path, played()) as console:
        before = termios.tcgetattr(console.terminal)
        console.ready()
        console.send("long, please\r")
        assert console.shows("word5")
        assert not termios.tcgetattr(console.terminal)[3] & termios.ECHO  # typed letters do not land in the answer
        console.send("\x03")
        time.sleep(0.05)
        console.send("\x03\x03")
        console.shows("Interrupted")
        console.send("\x03")
        time.sleep(0.2)
        console.send("\x03")
        console.exit_code()
        assert termios.tcgetattr(console.terminal)[:4] == before[:4]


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
