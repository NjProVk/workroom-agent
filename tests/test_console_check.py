"""workroom check and workroom help: what is well, what is not, why, and what to do about it."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import threading

import pytest

from sim_gui import i18n
from sim_gui.console import check, once
from sim_gui.console.help import told
from sim_gui.console.link import NoApp, Refused
from sim_gui.console.text import width
from sim_gui.console.words import Words
from sim_gui.services import model_check, model_sight

GOOD = {"ok": True, "host": "http://127.0.0.1:8080/v1", "model": "models/qwen3-coder-30b", "models": ["models/qwen3-coder-30b"], "local": True, "seconds": 0.8, "context": 128000, "sees": True, "saved_key": False}
NEWEST = {"available": False, "version": "0.12.0", "current": "0.12.0"}


class Played:
    """An app that answers what the check asks."""
    def __init__(self, version="0.12.0", settings=None, **answers):
        self.words, self.version, self.answers, self.link = Words("ru"), version, {"model_check": GOOD, "update_check": NEWEST, **answers}, self
        self.settings, self.asked = {"update_check": True, **(settings or {})}, []

    def wait(self, method, **_about):
        self.asked.append(method)
        answer = self.answers[method]
        if isinstance(answer, Exception):
            raise answer
        return answer


def said(app, folder, branch="main", command=None, monkeypatch=None):
    if monkeypatch is not None:
        from sim_gui.services import terminal_command
        monkeypatch.setattr(terminal_command, "state", lambda: command or {"can": True, "on": True, "other": "", "line": ""})
    out = io.StringIO()
    code = check.all_of_it(app, check.Report(app.words, out, tty=False), str(folder), branch, "0.12.0")
    return code, out.getvalue().replace("\u00a0", " ")


def test_all_is_well(tmp_path, monkeypatch):
    code, text = said(Played(), tmp_path, monkeypatch=monkeypatch)
    lines = text.rstrip("\n").split("\n")
    assert code == 0 and lines[:4] == ["✓ Приложение   работает, версия 0.12.0", "✓ Модель       qwen3-coder-30b, 127.0.0.1:8080", "               ответила за 0,8 с, контекст 128 000, видит картинки", "✓ Ключ         не нужен"]
    assert lines[4].startswith("✓ Папка        ") and lines[4].endswith(", ветка main") and lines[5:] == ["✓ Сеть         есть, версия у тебя последняя", "✓ Команда      workroom найдётся в любой папке"]


def test_no_line_is_broken_in_a_file(tmp_path, monkeypatch):
    """`workroom check > report.txt`: a long path goes whole into it, to be found and copied."""
    folder = tmp_path / ("long-name-" * 6) / ("of-a-folder-" * 6)
    monkeypatch.setattr(check.os, "access", lambda *_about: True)
    _code, text = said(Played(), folder, monkeypatch=monkeypatch)
    assert any(line.endswith(f"{folder.name}, ветка main") and folder.parent.name in line for line in text.split("\n"))


@pytest.mark.parametrize("found, words", [
    ({"why": "consoleOffline", "detail": "Connection refused"}, ["✗ Модель       Сервер модели не отвечает: qwen3-coder-30b, 127.0.0.1:8080", "Connection refused", "Запусти его или выбери другую модель: набери workroom, потом /модель"]),
    ({"why": "modelKeyRefused", "detail": "HTTP 401", "saved_key": True}, ["✗ Модель       Сервер модели не принял ключ", "Впиши другой ключ: набери workroom, потом /модель", "✗ Ключ         сохранённый ключ сервер не принял"]),
    ({"why": "modelKeyRefused", "detail": "HTTP 401", "saved_key": False}, ["✗ Ключ         ключа нет, а сервер его требует"]),
    ({"why": "consoleNoModel", "detail": "", "model": ""}, ["✗ Модель       Модель не выбрана\n", "Выбери её: набери workroom, потом /модель"]),
])
def test_what_is_wrong_says_why_and_what_to_do(tmp_path, monkeypatch, found, words):
    code, text = said(Played(model_check={**GOOD, "ok": False, **found}), tmp_path, monkeypatch=monkeypatch)
    assert code == 1 and all(one in text for one in words) and text.rstrip().endswith("Когда исправишь, проверь ещё раз: workroom check")


def test_what_wants_care_is_no_failure(tmp_path, monkeypatch):
    app = Played(version="0.11.1", update_check=Refused("<urlopen error timed out>"))
    code, text = said(app, tmp_path, command={"can": True, "on": True, "other": "/usr/bin/workroom", "line": ""}, monkeypatch=monkeypatch)
    assert code == 0 and "! Приложение   работает версия 0.11.1, а команда workroom от версии 0.12.0" in text and "Закрой приложение (и в трее)" in text
    assert "! Сеть         до GitHub не достучаться" in text and "! Команда      по имени workroom терминал находит другую программу: /usr/bin/workroom" in text
    _code, text = said(Played(model_check={**GOOD, "busy": True}, update_check={"available": True, "version": "0.13.0", "page": "https://github.com/x"}), tmp_path, command={"can": True, "on": False, "other": "", "line": "echo x"}, monkeypatch=monkeypatch)
    assert "отвечает в чате, поэтому вопроса сейчас не задано" in text and "есть новая версия: 0.13.0" in text and "echo x" in text


def test_github_is_not_asked_when_that_is_switched_off(tmp_path, monkeypatch):
    """Whoever has switched the search for updates off does not expect a request to go there because of a check either."""
    app = Played(settings={"update_check": False})
    code, text = said(app, tmp_path, monkeypatch=monkeypatch)
    assert code == 0 and "update_check" not in app.asked and app.asked == ["model_check"]
    assert "· Сеть         не проверялась: поиск новых версий выключен в настройках" in text and "✓ Сеть" not in text


def test_an_app_that_does_not_start_is_the_first_line(monkeypatch, capsys):
    monkeypatch.setattr(once, "reach", lambda data: (_ for _ in ()).throw(NoApp("start", "line one\nline two")))
    assert check.run(None, Words("ru"), "/srv/shop", "") == 1
    text = capsys.readouterr().out
    assert text.startswith("✗ Приложение   Workroom Agent не запустился") and "line two" in text


# The question to the model ----------------------------------------------------------------------------------------------------------
@pytest.fixture
def server():
    """A model's server that does as it is told."""
    plan = {"models": ["qwen3-coder"], "status": 200, "asked": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, value, status=200):
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.endswith("/models"):
                return self.reply({"data": [{"id": name} for name in plan["models"]]}, plan.get("listing", 200))
            if self.path.startswith("/props"):
                return self.reply({"default_generation_settings": {"n_ctx": 65536}, "modalities": {"vision": True}})
            return self.reply({}, 404)

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            plan["asked"].append((request["model"], self.headers.get("Authorization")))
            self.reply({"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]} if plan["status"] == 200 else {"error": {"message": plan["message"]}}, plan["status"])
    made = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=made.serve_forever, daemon=True).start()
    plan["url"] = f"http://127.0.0.1:{made.server_port}/v1"
    model_sight.known.clear()
    yield plan
    made.shutdown()
    model_sight.known.clear()


def test_a_model_is_asked_one_question(server):
    found = model_check.check(server["url"], "sk-1", timeout=20)  # the only one the server has
    assert found["ok"] and found["model"] == "qwen3-coder" and found["context"] == 65536 and found["sees"] is True and found["local"] and found["seconds"] >= 0
    assert server["asked"] == [("qwen3-coder", "Bearer sk-1")]


@pytest.mark.parametrize("plan, why", [({"listing": 401}, "modelKeyRefused"), ({"status": 401, "message": "Incorrect API key provided"}, "modelKeyRefused"), ({"models": ["a", "b"]}, "consoleNoModel"),
                                       ({"status": 402, "message": "Insufficient credits"}, "modelNoMoney"), ({"status": 500, "message": "boom"}, "consoleModelFailed")])
def test_a_refusal_has_its_words(server, plan, why):
    server.update(plan)
    found = model_check.check(server["url"], "", timeout=20)
    assert not found["ok"] and found["why"] == why


def test_a_server_that_is_not_there(server):
    import socket
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    assert model_check.check(f"http://127.0.0.1:{port}/v1", "", "m", timeout=20)["why"] == "consoleOffline"


def test_the_help_is_one_screen():
    for language in ("ru", "en"):
        first, more = told(Words(language)), told(Words(language), "run")
        assert len(first.split("\n")) <= 22 and max(map(len, first.split("\n"))) <= 100 and first.count("workroom") >= 9 and "serve" in first
        assert '--allow "npm *"' in more and [line.split()[0] for line in more.split("\n")[-4:]] == ["0", "1", "2", "3"]


@pytest.mark.parametrize("language", sorted(i18n.names()))
def test_the_help_keeps_within_the_window(language):
    words = Words(language)
    for command in ("", "run"):
        whole = told(words, command)
        for room in (80, 60, 40):
            lines = told(words, command, room).split("\n")
            assert all(width(line) <= room for line in lines if "result.json" not in line and not line.startswith("workroom run")), room  # a command to be copied stays in one piece
            assert "".join("".join(lines).split()) == "".join(whole.split())
