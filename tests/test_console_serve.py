"""workroom serve in a terminal: the address with its code, what else works, the way from another computer, and what is open to the network."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from a_desk import Terminal
from sim_gui.console import serve
from sim_gui.console.words import Words


def state(**more):
    return {"page": {"port": 8770, "url": "http://127.0.0.1:8770/#k7f2-9qxd", "until": 0, "visitors": 0}, "webhooks": {"on": True, "url": "http://127.0.0.1:8765", "count": 3, "error": "", "open": False},
            "schedule": {"on": True, "next": datetime.now().replace(hour=9, minute=0).isoformat(), "name": "Утренний отчёт"}, "phone": "", "channels": [], **more}


@pytest.fixture
def shown():
    def draw(told, columns=90, language="ru", ssh="10.0.0.7 51234 10.0.0.5 22"):
        terminal = Terminal(columns, 26)
        one = serve.Serve(terminal, Words(language), None, True, environment={"TERM": "xterm-256color", **({"SSH_CONNECTION": ssh} if ssh else {})})
        one.state = told
        one.draw()
        return one, [line.replace("\u00a0", " ") for line in terminal.glass.seen()]
    return draw


def test_the_screen_of_the_mockup(shown, monkeypatch):
    monkeypatch.setattr(serve.getpass, "getuser", lambda: "oleh")
    _one, said = shown(state())
    assert said[1] == "  Работает без экрана. Остановить: Ctrl+C" and said[3].startswith("  Страница     http://127.0.0.1:8770/#k7f2-9qxd     код на один вход")
    assert said[4].startswith("  Вебхуки      http://127.0.0.1:8765 ") and said[4].endswith("включено: 3") and said[5].startswith("  Расписание   следующая задача в 09:00") and said[5].endswith("«Утренний отчёт»")
    assert said[7:10] == ["  С другого компьютера", "    ssh -L 8770:127.0.0.1:8770 oleh@10.0.0.5", "    и открой адрес страницы в браузере"] and said[11] == "  Наружу ничего не открыто: страницу видно только через твой SSH."


def test_what_is_open_to_the_network_is_said(shown):
    """The webhooks may listen for others, and so does the page for a phone: "nothing is open" would be a lie then."""
    _one, said = shown(state(webhooks={"on": True, "url": "http://10.0.0.5:8787", "count": 1, "error": "", "open": True}, phone="http://10.0.0.5:8765/"))
    assert any("Наружу, в сеть, открыто: http://10.0.0.5:8787, http://10.0.0.5:8765/." in line for line in said) and not any("Наружу ничего" in line for line in said)


def test_what_does_not_work_says_so_and_tomorrow_is_tomorrow(shown, monkeypatch):
    monkeypatch.setattr(serve.getpass, "getuser", lambda: "oleh")
    soon = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0).isoformat()
    _one, said = shown(state(webhooks={"on": False, "url": "", "count": 0, "error": "", "open": False}, schedule={"on": True, "next": soon, "name": "Отчёт"}, channels=["Slack"]), ssh="fe80::7 1 fe80::5 2222")
    text = "\n".join(said)
    assert "включить: /настройки вебхуки" in text and "следующая задача завтра в 09:00" in text and "ssh -L 8770:127.0.0.1:8770 -p 2222 oleh@[fe80::5]" in text and "Slack" in text
    _one, said = shown(state(webhooks={"on": False, "url": "", "count": 0, "error": "address in use", "open": False}, schedule={"on": False, "next": "", "name": ""}), columns=60, ssh="")
    assert any("address in use" in line for line in said) and all(len(line) <= 60 for line in said)


def test_a_browser_that_came_and_the_next_code(shown):
    one, _said = shown(state())
    asked = []
    one.link = type("Link", (), {"ask": lambda _self, method, then, **args: asked.append((method, args, then)), "answered": None, "close": lambda _self: None})()
    one.heard("news", {"type": "served", "payload": None})
    assert asked[0][:2] == ("serve_page", {"action": "state"})
    asked[0][2]({**state(), "page": {"port": 8770, "url": "http://127.0.0.1:8770/#aaaa-bbbb", "until": 0, "visitors": 1}}, None)
    one.draw()
    said = one.terminal.glass.seen()
    assert any("aaaa-bbbb" in line for line in said) and not any("k7f2-9qxd" in line for line in said) and any("открыта в браузерах: 1" in line for line in said)
    one.heard("keys", ("\x03", 1.0))
    assert one.over and one.code == 0


def test_a_journal_has_the_address_once_for_each_code(capsys):
    from sim_gui.console.paper import Nobody
    one = serve.Serve(Nobody(__import__("queue").SimpleQueue()), Words("ru"), None, False, environment={})
    one.state = state()
    one.draw()
    one.draw()
    one.state["page"]["url"] = "http://127.0.0.1:8770/#aaaa-bbbb"
    one.draw()
    said = capsys.readouterr().out
    assert said.count("k7f2-9qxd") == 1 and said.count("aaaa-bbbb") == 1 and said.count("Работает без экрана") == 1 and "\x1b" not in said


def test_the_app_that_ends_or_is_replaced(shown, capsys):
    one, _said = shown(state())
    one.heard("gone", None)
    assert one.over and one.code == 1
    one, _said = shown(state())
    one.heard("news", {"type": "app_gone", "payload": "update"})
    assert one.over and one.code == 0 and "набери workroom serve" in capsys.readouterr().out
