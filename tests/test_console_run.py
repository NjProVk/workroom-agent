"""workroom run: the answer in stdout, the work in stderr, an exit code that says how it ended; and nothing waits when nobody is there."""
from __future__ import annotations

import base64
import io
import json

import pytest

from a_desk import ASKED, CHAT, COMMAND, SETTINGS, Desk, answer, step
from sim_gui.console import run as run_module
from sim_gui.console.link import NoApp, Refused
from sim_gui.console.main import Wrong, read
from sim_gui.console.paper import Nobody
from sim_gui.console.run import Run, allowed_by, seconds_of

USER = {"id": "u", "role": "user", "text": "Почини"}


class Task(Desk):
    def __init__(self, monkeypatch, text="Почини", person=False, settings=None, **about):
        self.out, self.err = io.StringIO(), io.StringIO()
        monkeypatch.setattr(run_module, "Piped", lambda inbox: None)

        def make(terminal, *given, **more):
            return Run(terminal if person else Nobody(terminal.inbox, self.err), *given, text=text, person=person, out=self.out, **more)
        super().__init__(monkeypatch, make=make, settings=settings, **about)

    def ends(self, *blocks, failed=False, **more):
        """The task's last news; what stdout has, what stderr has, and the exit code."""
        chat = {**CHAT, "status": "idle", "messages": [USER, answer(*blocks, **more)], "changes": {"files": [{"path": "cart.py", "status": "M", "added": 2, "removed": 1, "mark": "x"}]}}
        self.news("run_done", {"id": "c", "failed": failed})
        self.answer("get_session", chat)
        return self.over()

    def over(self):
        assert self.talk.over
        self.talk.end()
        return self.out.getvalue(), self.told, self.talk.code

    @property
    def told(self):
        return self.err.getvalue().replace("\u00a0", " ")


@pytest.fixture
def task(monkeypatch):
    return lambda *given, **about: Task(monkeypatch, *given, **about)


def test_the_answer_goes_to_stdout_and_the_work_to_stderr(task):
    one = task()
    sent = one.answer("send", CHAT)
    assert sent["text"] == "Почини" and sent["run"] == {"allow": [], "alone": True} and sent["permission_mode"] == "default"
    one.chat(messages=[USER, answer("Сначала посмотрю.", step("read_file", args={"path": "cart.py"}), "Нашлось", complete=False)])
    assert one.out.getvalue() == ""
    out, err, code = one.ends("Сначала посмотрю.", step("read_file", args={"path": "cart.py"}), "Нашлось: **скидка** бралась дважды.")
    assert (out, code) == ("Нашлось: **скидка** бралась дважды.\n", 0)
    assert err.split("\n") == ["› Почини", "", "Сначала посмотрю.", "", "● Прочитан cart.py", "", "Готово, 4 с, 210 токенов", ""]
    assert "\x1b" not in err


def test_an_answer_that_was_not_the_last_is_a_part_of_the_work(task):
    one = task()
    one.answer("send", CHAT)
    first = answer("Поправлено.")
    one.chat(messages=[USER, first])
    one.chat(messages=[USER, first, {"id": "n", "role": "user", "automatic": True, "facts": True, "text": "…"}, {**answer("Тесты прошли."), "id": "b"}])
    one.news("run_done", {"id": "c", "failed": False})
    one.answer("get_session", {**CHAT, "status": "idle", "messages": [USER, first, {"id": "n", "role": "user", "automatic": True, "facts": True, "text": "…"}, {**answer("Тесты прошли."), "id": "b"}]})
    out, err, code = one.over()
    assert (out, code) == ("Тесты прошли.\n", 0) and "Поправлено." in err


def test_a_model_that_refuses_is_code_one_and_the_reason_in_words(task):
    one = task()
    one.answer("send", CHAT)
    out, err, code = one.ends({"type": "error", "key": "modelKeyRefused", "detail": "Error code: 401"}, interrupted=True, failed=True)
    assert (out, code) == ("", 1)
    assert "✗ Сервер модели не принял ключ" in err and "Error code: 401" in err and "workroom check" in err and "/модель" not in err


def test_a_permission_nobody_can_give_ends_the_task(task):
    one = task()
    one.answer("send", CHAT)
    one.chat(status="waiting", question=COMMAND)
    err = one.err.getvalue()
    assert "Нужно разрешение, а спросить некого: команда в консоли" in err and "  npm publish" in err
    assert 'Разреши заранее: --allow "npm publish"' in err and "workroom continue" in err
    assert one.wanted("cancel") == [{"id": "c"}] and one.wanted("answer") == []
    one.answer("cancel", {"withdrawn": False})
    out, err, code = one.ends(step("run_command", "interrupted", args={"cmd_command": "npm publish"}), cancelled=True, failed=True)
    assert (out, code) == ("", 2) and err.count("npm publish") == 2  # the stop itself is not told as a step


@pytest.mark.parametrize("question, option", [
    ({**COMMAND, "call": {**COMMAND["call"], "name": "edit_file", "args": {"path": "cart.py"}}}, "--allow edits"),
    ({**COMMAND, "call": {"name": "mcp__github__create_issue", "args": {}}, "mcp": {"server": "github", "tool": "create_issue"}}, '--allow "mcp__github__create_issue"'),
    ({**COMMAND, "call": {"name": "delete_file", "args": {"path": "a"}}}, '--allow "delete_file(*)"'),
    ({**COMMAND, "kind": "lock"}, "")])
def test_how_to_allow_it_beforehand(task, question, option):
    one = task()
    one.answer("send", CHAT)
    one.chat(status="waiting", question=question)
    assert (f"Разреши заранее: {option}" if option else "Продолжи сам: workroom continue") in one.err.getvalue()
    assert option or "--allow" not in one.err.getvalue()


def test_a_command_no_pattern_holds_for_is_told_as_it_is(task):
    one = task()
    one.answer("send", CHAT)
    one.chat(status="waiting", question={**COMMAND, "call": {**COMMAND["call"], "allow": [], "same": "=0f"}})
    assert "Заранее такую команду не описать" in one.told and "--allow all" in one.told and "ни о чём не спрашивая" in one.told and "workroom continue" in one.told


def test_a_question_of_the_agents_waits_for_nobody(task):
    one = task()
    one.answer("send", CHAT)
    one.chat(status="waiting", question=ASKED)
    assert one.wanted("answer") == [{"id": "c", "question_id": "q", "value": ""}]
    assert "Возвраты считать в месяце покупки?" in one.err.getvalue() and "Ответить некому" in one.err.getvalue()
    one.chat(status="waiting", question=ASKED)
    assert len(one.wanted("answer")) == 1


def test_time_is_up(task):
    one = task(seconds=600)
    one.answer("send", CHAT)
    one.wait(599)
    assert one.wanted("cancel") == []
    one.wait(1)
    assert one.wanted("cancel") == [{"id": "c"}] and "Время вышло: 10 мин" in one.told
    out, err, code = one.ends("Не успел", cancelled=True, failed=True)
    assert (out, code) == ("", 3) and "workroom continue" in err


def test_an_agent_that_does_not_stop_is_not_waited_for(task):
    one = task(seconds=5)
    one.answer("send", CHAT)
    one.wait(5)
    assert not one.talk.over
    one.wait(20)
    assert one.over()[2] == 3


def test_ctrl_c_stops_the_agent(task):
    one = task()
    one.answer("send", CHAT)
    one.press("\x03")
    assert one.wanted("cancel") == [{"id": "c"}] and not one.talk.over
    one.press("\x03")  # once more: nothing is waited for
    assert one.over()[2] == 130


def test_all_for_a_script_in_one_object(task):
    one = task(as_json=True, allow=["npm *", "edits"])
    sent = one.answer("send", CHAT)
    assert sent["run"]["allow"] == ["npm *"] and sent["permission_mode"] == "acceptEdits"
    out, _err, code = one.ends("Готово.", usage={"read": 100, "written": 20, "cost": 0.0123})
    told = json.loads(out)
    assert told["status"] == "done" and told["code"] == code == 0 and told["answer"] == "Готово." and told["error"] is None and told["needed"] is None
    assert told["files"] == [{"path": "cart.py", "status": "M", "added": 2, "removed": 1}] and told["tokens"] == {"read": 100, "written": 20} and told["cost"] == 0.0123
    assert told["chat"] == "c" and told["seconds"] == 4.0 and told["model"] == "models/qwen3-coder"


def test_a_failure_is_told_in_the_object_too(task):
    one = task(as_json=True)
    one.answer("send", CHAT)
    out, _err, code = one.ends({"type": "error", "key": "modelKeyRefused", "detail": "Error code: 401"}, interrupted=True, failed=True)
    assert json.loads(out)["status"] == "failed" and json.loads(out)["error"] == "Сервер модели не принял ключ: Error code: 401" and code == 1
    one = task(as_json=True)
    one.answer("send", CHAT)
    one.chat(status="waiting", question=COMMAND)
    out, _err, code = one.ends(cancelled=True, failed=True)
    assert json.loads(out)["needed"] == {"what": "команда в консоли", "text": "npm publish", "allow": ["npm publish"]} and code == 2
    one = task(as_json=True)
    one.answer("send", refused=Refused("Choose an existing project folder first"))
    out, err, code = one.over()
    assert json.loads(out)["error"] and code == 1 and err


# What is piped in ---------------------------------------------------------------------------------------------------------
def test_what_is_piped_in_goes_with_the_task(task):
    one = task("Найди ошибки", piped="pipe")
    assert one.wanted("send") == []  # it may still be on its way
    one.talk.heard("piped", "--- a\n+строка\n".encode())
    sent = one.wanted("send")[0]
    assert sent["text"] == "Найди ошибки" and base64.b64decode(sent["files"][0]["data"]).decode() == "--- a\n+строка\n"
    one = task("", piped="pipe")
    one.talk.heard("piped", " почини тесты\n".encode())
    assert one.wanted("send")[0]["text"] == "почини тесты" and "files" not in one.wanted("send")[0]
    one = task("", piped="file")
    one.talk.heard("piped", b"\n")
    assert one.over()[2] == 64 and "Напиши задачу" in one.err.getvalue()


def test_an_open_pipe_nobody_writes_in_does_not_hold_the_task(task, monkeypatch):
    monkeypatch.setattr(run_module, "somebody_writes", lambda: False)
    one = task(piped="pipe")
    one.wait(2)
    assert one.wanted("send") == []
    one.wait(1.5)
    assert len(one.wanted("send")) == 1 and "ничего не пришло" in one.err.getvalue()


def test_a_command_that_takes_its_time_is_waited_for(task, monkeypatch):
    monkeypatch.setattr(run_module, "somebody_writes", lambda: True)
    one = task(piped="pipe")
    one.wait(4)
    one.wait(60)
    assert one.wanted("send") == [] and one.err.getvalue().count("Жду, что придёт из трубы") == 1
    one.wait(600)
    assert one.over()[2] == 3


# Before a person -----------------------------------------------------------------------------------------------------------
def test_who_sits_there_is_asked(task):
    one = task(person=True)
    assert one.wanted("send")[0]["run"]["alone"] is False
    one.answer("send", CHAT)
    one.chat()
    assert one.shows("Агент работает") and one.shows("Esc остановить") and not one.shows("дописать агенту") and not one.shows("Опиши задачу")
    one.chat(status="waiting", question=COMMAND)
    assert one.shows("Агент просит разрешение") and one.shows("npm publish")
    one.wait(2)
    one.press("1")
    assert one.wanted("answer") == [{"id": "c", "question_id": "q", "value": "y"}]
    out, _err, code = one.ends("Выложено.")
    assert (out, code) == ("Выложено.\n", 0)
    assert not one.shows("Агент работает") and one.lines[-1].startswith("Готово, 4 с")


def test_esc_stops_it_before_a_person(task):
    one = task(person=True)
    one.answer("send", CHAT)
    one.chat()
    one.press("\x1b", "")
    one.wait(0.1)
    assert one.wanted("cancel") == [{"id": "c"}]
    one.ends(cancelled=True, failed=True)
    assert one.talk.code == 130


# How it is typed -----------------------------------------------------------------------------------------------------------
def test_the_words_of_the_command_line():
    assert read(["run", "Обнови зависимости", "--allow", "npm *", "--allow=git diff", "--timeout", "10m", "--json"]) == {
        "command": "run", "words": ["Обнови зависимости"], "data": None, "allow": ["npm *", "git diff"], "timeout": "10m", "json": True, "plain": False}
    assert read(["почини", "run"])["command"] == "" and read(["run", "--", "--allow"])["words"] == ["--allow"]
    assert read(["run", "--help"]) | {"data": None} == read(["help", "run"])
    for wrong, key in ((["run", "--allow"], "consoleNoValue"), (["почини", "--json"], "consoleNoSuch"), (["--continue"], "consoleNoSuch"), (["run", "--json=yes", "x"], "consoleNoSuch")):
        with pytest.raises(Wrong) as error:
            read(wrong)
        assert error.value.args[0] == key


@pytest.mark.parametrize("typed, meant", [("chek", "workroom check"), ("hlep", "workroom help"), ("Chats", "workroom chats"), ("contniue", "workroom continue"), ("rnu", "workroom run"), ("server", "workroom serve"),
    ("resume", "workroom chats"), ("doctor", "workroom check"), ("version", "workroom --version"), ("помощь", "workroom help"), ("чаты", "workroom chats"), ("settings", "/настройки"), ("модель", "/модель")])
def test_a_word_that_looks_like_a_command_is_no_message(typed, meant, capsys, monkeypatch):
    """It would go to the model as the first words of a new chat: a slip of the finger that costs a request."""
    from sim_gui.console import main
    monkeypatch.setattr(main, "of_the_system", lambda: "ru")
    monkeypatch.setattr(main.place, "language_of", lambda _folder: "ru")
    assert main.begin(["--data-dir", "nowhere", typed]) == main.MISUSED == 64
    said = capsys.readouterr().err
    assert f"Команды {typed} нет." in said and meant in said and f"Отправить как сообщение: workroom -- {typed}" in said


def test_any_other_word_is_a_message():
    for typed in ("привет", "hello", "hi", "test", "tests", "start", "stop", "status", "explain", "review", "commit", "severe", "service", "почини"):
        assert read([typed])["words"] == [typed]
    assert read(["--", "chek"])["words"] == ["chek"] and read(["chek", "it"])["words"] == ["chek", "it"] and read(["chek it"])["words"] == ["chek it"]
    assert read(["continue", "chek"])["words"] == ["chek"] and read(["run", "chek"])["words"] == ["chek"] and read(["chats", "chek"])["words"] == ["chek"]


def test_words_after_a_command_that_takes_none_are_not_lost():
    """`workroom check the tests` is a message to somebody who has not learnt the commands yet."""
    for command in ("check", "serve"):
        with pytest.raises(Wrong) as error:
            read([command, "the", "tests"])
        assert error.value.args == ("cliTakesNothing", {"command": f"workroom {command}", "message": f'workroom "{command} the tests"'})
    with pytest.raises(Wrong) as error:
        read(["--resume"])
    assert error.value.args[1]["command"] == "workroom chats"


@pytest.mark.parametrize("words, seconds", [("90", 90), ("90s", 90), ("10m", 600), ("1h", 3600), ("1h30m", 5400), ("", 0), ("скоро", 0), ("10 мин", 0), ("-5", 0)])
def test_a_time(words, seconds):
    assert seconds_of(words) == seconds


def test_what_may_be_allowed():
    assert allowed_by(["npm *", "edits", " "]) == (["npm *"], "acceptEdits") and allowed_by(["all", "edits"]) == ([], "bypassPermissions") and allowed_by([]) == ([], "")


def test_an_app_that_does_not_start(monkeypatch):
    one = Task(monkeypatch)
    one.talk.heard("unreachable", NoApp("start", "ImportError: libGL.so.1"))
    out, err, code = one.over()
    assert (out, code) == ("", 1) and "Workroom Agent не запустился" in err and "libGL" in err
    assert SETTINGS["language"] == "ru"
