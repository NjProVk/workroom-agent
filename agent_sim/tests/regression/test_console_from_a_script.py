"""The console started by a script, a service or a program: nobody is at the keyboard, and the exit code says how it ended. On every
system; with a person at the keys: test_console_in_a_terminal.py. All the starts go side by side, and each test looks at its own."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

from agent_sim.tests.console_terminal import PLAN, ROOT, Played, refusal, surroundings

MAIN = [sys.executable, str(ROOT / "main.py"), "--cli"]
WRITE = ("write_file", {"path": "hello.py", "content": "print('hello')\n"})


def answers(request, words, planning, last):
    if planning:
        return PLAN
    if last == "tool":
        return "Done with it."
    return WRITE if words.startswith("write") else f"You wrote: {words.splitlines()[0]} ✔"


def refuses(*_):
    return refusal(401, "Invalid API key")


class Run:
    """One start of the console; typed: what comes down the pipe (None: no input at all), ini: more lines of its config.ini
    (None: there is none), files: what stands in its folder already."""

    def __init__(self, *arguments, play=answers, typed: bytes | None = None, ini: str | None = "", files=(), **variables):
        self.arguments, self.play, self.typed, self.ini, self.files, self.variables = arguments, play, typed, ini, files, variables

    def start(self, folder: Path, command=MAIN) -> "Run":
        server = Played(self.play)
        environment = {**surroundings(folder, server.url, self.ini or ""), **self.variables}
        environment.pop("PYTHONUTF8")  # as it is on a computer where nobody has set it
        if self.ini is None:
            (folder / "home" / ".agent_sim" / "config.ini").unlink()
        self.work = folder / "work"
        self.work.mkdir(exist_ok=True)
        for name, text in self.files:
            (self.work / name).write_text(text, encoding="utf-8-sig")
        given = {"stdin": subprocess.DEVNULL} if self.typed is None else {"input": self.typed}
        try:
            done = subprocess.run([*command, *self.arguments], cwd=self.work, env=environment, capture_output=True, timeout=150, **given)
        finally:
            server.close()
        self.code, self.requests = done.returncode, server.requests
        self.output, self.errors = done.stdout.decode("utf-8"), done.stderr.decode("utf-8", "replace")
        return self


RUNS = {
    "answered": Run("--single", "good morning"),
    "a file": Run("--single", "task.txt", "--mode", "chat", "--model", "another", files=[("task.txt", "the words of the file\n")]),
    "agent": Run("--single", "hello", play=refuses),
    "chat": Run("--single", "hello", "--mode", "chat", play=refuses),
    "orchestrator": Run("--single", "hello", "--mode", "orchestrator", play=refuses),
    "blank": Run("--single", "  "),
    "a question": Run("--single", "write a file"),
    "allowed": Run("--single", "write a file", "--write-allow", "."),
    "a pipe": Run("--mode", "chat", typed="first\nпривіт\n/exit\nnever read\n".encode()),
    "no input": Run("--mode", "chat"),
    "a wrong setting": Run("--single", "hello", ini="reasoning_effort = xhigh\n"),
    "a wrong option": Run("--singel", "hello"),
    "help": Run("--help", AGENT_SIM_LANGUAGE="uk"),
    "the first start": Run(typed=b"/exit\n", ini=None, AGENT_SIM_OLLAMA_HOST="http://127.0.0.1:9/v1"),
}


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    with ThreadPoolExecutor(6) as pool:
        started = {name: pool.submit(run.start, tmp_path_factory.mktemp("run")) for name, run in RUNS.items()}
        yield lambda name: started[name].result()


def test_no_start_ends_in_a_traceback(ran):
    assert {name: text[-2000:] for name in RUNS if "Traceback" in (text := ran(name).output + ran(name).errors)} == {}


# --single -------------------------------------------------------------------------------------------------
def test_an_answered_message_ends_with_zero(ran):
    assert ran("answered").code == 0 and "You wrote: good morning ✔" in ran("answered").output


def test_the_message_may_stand_in_a_file_and_the_model_on_the_line(ran):
    run = ran("a file")
    assert run.code == 0 and "You wrote: the words of the file" in run.output
    assert {request["model"] for request in run.requests} == {"another"}


@pytest.mark.parametrize("mode", ["agent", "chat", "orchestrator"])
def test_a_refused_message_ends_with_one_and_says_why(ran, mode):
    run = ran(mode)
    assert run.code == 1 and "The model server did not accept the key" in run.output and "Invalid API key" in run.output
    assert str(run.work.parent / "home" / ".agent_sim" / "config.ini") in run.output or os.name != "nt"  # whole, to be copied


def test_nothing_to_do_is_no_success(ran):
    assert ran("blank").code == 2 and "--single has no message" in ran("blank").output and not ran("blank").requests


# Nobody to ask --------------------------------------------------------------------------------------------
def test_a_question_nobody_can_answer_is_refused_with_the_way_to_allow_it(ran):
    assert not (ran("a question").work / "hello.py").exists() and "--write-allow" in ran("a question").output
    allowed = ran("allowed")
    assert allowed.code == 0 and (allowed.work / "hello.py").read_text(encoding="utf-8") == "print('hello')\n"


def test_messages_come_down_a_pipe_one_in_a_line(ran):
    run = ran("a pipe")
    assert run.code == 0 and "You wrote: first" in run.output and "You wrote: привіт" in run.output and "never read" not in run.output


def test_no_input_at_all_is_a_quiet_end(ran):
    assert ran("no input").code == 0 and not ran("no input").requests and not ran("no input").errors.strip()


# What cannot be started -----------------------------------------------------------------------------------
def test_a_wrong_setting_ends_with_two_and_its_line(ran):
    run = ran("a wrong setting")
    assert run.code == 2 and "line 5, reasoning_effort = xhigh: expected low, medium, high" in run.output and not run.requests


def test_an_unknown_option_is_named_and_not_what_follows_it(ran):
    run = ran("a wrong option")
    assert run.code == 2 and "--singel" in run.errors and "Did you mean --single" in run.errors and "invalid choice" not in run.errors


def test_help_is_in_the_language_of_the_reader(ran):
    from agent_sim.core.i18n import table
    run = ran("help")
    assert run.code == 0 and run.output.startswith(table("uk")["opt.usage"]) and "--single" in run.output and "show this help" not in run.output


# What is set up nowhere -----------------------------------------------------------------------------------
def test_the_first_start_says_what_is_missing_what_to_copy_and_where_it_works(ran):
    run = ran("the first start")
    assert "The model server does not answer" in run.output and "nothing is set up yet" in run.output and "config.ini.example" in run.output
    assert str(run.work) in run.output


def test_the_packages_of_the_document_base_go_to_the_python_that_runs(monkeypatch, capsys):
    from agent_sim import main as console
    monkeypatch.setattr(sys, "argv", ["main.py", "rag", "list"])
    monkeypatch.setitem(sys.modules, "agent_sim.rag", None)
    assert console.main() == 1
    told = capsys.readouterr().err
    assert f"{sys.executable} -m pip install -r" in told.replace('"', "") and "requirements-rag.txt" in told


def test_a_command_named_in_a_hint_runs_from_any_folder(tmp_path):
    hint = Run("mcp", "allow", "list").start(tmp_path).output.strip().splitlines()[-1].partition(": ")[2]
    assert "NAME" in hint
    command = [word.strip('"') for word in shlex.split(hint.replace("NAME", "a_tool"), posix=os.name != "nt")]
    assert "a_tool" in Run().start(tmp_path, command).output
    assert "a_tool" in Run("mcp", "allow", "list").start(tmp_path).output
