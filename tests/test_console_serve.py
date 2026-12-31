"""workroom serve in a terminal: the address with its code, what else works, the way from another computer, and what is open to the network."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from a_desk import Terminal
from sim_gui.console import serve
from sim_gui.console.link import Refused
from sim_gui.console.words import Words
from sim_gui.version import VERSION


def state(**more):
    return {"page": {"port": 8770, "url": "http://127.0.0.1:8770/#k7f2-9qxd", "until": 0, "visitors": 0}, "webhooks": {"on": True, "url": "http://127.0.0.1:8765", "count": 3, "error": "", "open": False},
            "schedule": {"on": True, "next": datetime.now().replace(hour=9, minute=0).isoformat(), "name": "Утренний отчёт"}, "phone": "", "channels": [], **more}


@pytest.fixture
def shown():
    def draw(told, columns=90, language="ru", ssh="10.0.0.7 51234 10.0.0.5 22", **around):
        terminal = Terminal(columns, 26)
        one = serve.Serve(terminal, Words(language), None, True, environment={"TERM": "xterm-256color", **({"SSH_CONNECTION": ssh} if ssh else {}), **around})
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


@pytest.mark.parametrize("name, called", [("0123456789ab", "0123456789ab"), ("home", "CONTAINER")])
def test_the_journal_of_a_container_names_the_command_for_outside_of_it(monkeypatch, name, called):
    monkeypatch.setattr(serve.socket, "gethostname", lambda: name)
    for around, command in (({"WORKROOM_CONTAINER": "1"}, f"docker exec -it {called} workroom serve, typed"), ({}, "; workroom serve, typed")):
        one = serve.Serve(Terminal(200, 26), Words("en"), None, False, environment=around)
        one.state = state()
        assert command in " ".join(part[0] for row in one.lines(200) for part in row if isinstance(part, tuple))


def test_in_a_container_it_says_what_opens_the_page(shown):
    """There "nothing is open" may be a lie: with the usual "-p 8770:8770" the whole network has the page. And a page that stays inside opens nowhere."""
    for open_, words in ((True, "с -p 127.0.0.1:8770:8770 только этот компьютер, с -p 8770:8770 все в его сети."), (False, "добавь -e WORKROOM_PUBLISHED=1, иначе страница не откроется.")):
        page = {**state()["page"], "open": open_}
        _one, said = shown(state(page=page, webhooks={"on": True, "url": "http://0.0.0.0:8787", "count": 1, "error": "", "open": True}), WORKROOM_CONTAINER="1")
        text = " ".join(line.strip() for line in said)
        assert words in text and "SSH" not in text and "ssh" not in text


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


def test_the_language_of_the_app_is_followed(shown):
    """It is changed on the page, at another computer, and this terminal speaks the same."""
    one, _said = shown(state())
    one.link = type("Link", (), {"ask": lambda *_words, **_about: None})()
    one.heard("news", {"type": "settings", "payload": {"language": "en", "setup_done": True}})
    one.draw()
    said = one.terminal.glass.seen()
    assert "  From another computer" in said and not any("С другого" in line for line in said)


class App:
    """The line to an app: what it answers, and what it was asked."""
    def __init__(self, version=VERSION, code="k7f2-9qxd", until=0, **answers):
        self.asked, self.closed, self.code = [], False, code
        self.answers = {"bootstrap": {"version": version, "settings": {"language": "ru", "setup_done": True}}, "terminal": True, "serve_page": state(page={"port": 8770, "url": f"http://127.0.0.1:8770/#{code}", "until": until, "visitors": 0}), **answers}

    def wait(self, method, **about):
        self.asked.append(method)
        self.told = about
        if isinstance(answer := self.answers[method], Exception):
            raise answer
        return answer

    def ask(self, method, then=None, **about):
        self.asked.append(method)

    def close(self):
        self.closed = True


@pytest.fixture
def began(monkeypatch):
    """A serve that has only begun, and how often it has looked for an app."""
    def go(person=True):
        looked = []
        monkeypatch.setattr(serve, "reach_beside", lambda data, inbox: looked.append(data))
        monkeypatch.setattr(serve, "Link", lambda line, inbox: line)
        terminal = Terminal(100, 26)
        one = serve.Serve(terminal, Words("ru"), None, person, folder="/srv/shop", environment={"TERM": "xterm-256color"})
        one.reach()
        one.draw()
        return one, looked, lambda: "\n".join(line.replace("\u00a0", " ") for line in terminal.glass.seen())
    return go


def test_it_goes_over_to_the_app_that_takes_the_place(began):
    """Somebody opens the app at that computer: the one without a screen leaves its place to it, and the page is there again at the same address."""
    one, looked, said = began()
    assert len(looked) == 1 and "Запускаю" in said()
    first, second = App(), App(code="aaaa-bbbb")
    one.heard("reached", first)
    one.draw()
    assert "k7f2-9qxd" in said() and first.asked == ["bootstrap", "terminal", "serve_page"] and first.told == {"action": "open", "folder": "/srv/shop"}
    one.heard("news", {"type": "app_gone", "payload": "moved"})
    one.heard("gone", None)
    one.draw()
    assert not one.over and len(looked) == 2 and "k7f2-9qxd" not in said()
    one.heard("reached", second)
    one.draw()
    assert "aaaa-bbbb" in said()
    one.heard("gone", None)  # this one simply ended
    assert one.over and one.code == 1


def test_an_app_of_another_version(began, capsys):
    one, looked, said = began()
    old = App(version="0.1.0", step_aside=True)
    one.heard("reached", old)
    one.heard("news", {"type": "app_gone", "payload": "moved"})
    one.heard("gone", None)
    assert "serve_page" not in old.asked and len(looked) == 2 and not one.over
    one.heard("reached", App())
    one.draw()
    assert "k7f2-9qxd" in said() and "аботает версия" not in said()
    # One that has a window stays, and that is said.
    one, looked, said = began()
    one.heard("reached", App(version="0.1.0", step_aside=False))
    one.draw()
    assert "k7f2-9qxd" in said() and "! Работает версия 0.1.0, а команда workroom от версии" in said() and "Закрой приложение" in said()
    # From before there was such a page.
    one, looked, said = began()
    one.heard("reached", App(version="0.1.0", step_aside=Refused("Unknown Desktop method"), serve_page=Refused("Unknown Desktop method")))
    told = capsys.readouterr().err
    assert one.over and one.code == 1 and "Страницу открыть не удалось" in told and "Работает версия 0.1.0" in told


def test_ctrl_c_ends_it_while_the_app_is_still_starting(began):
    one, _looked, said = began()
    one.heard("keys", ("\x03", 1.0))
    one.end()
    assert one.over and one.code == 0 and "Страница закрыта" not in said()


def test_a_journal_has_the_address_once_and_where_the_next_code_is(began, capsys):
    """Nobody may read it for days: a line with each new code, every ten minutes, would fill it for nothing."""
    one, _looked, _said = began(person=False)
    one.clock = lambda: 1000.0
    for app in (App(until=1600.0), App(code="cccc-dddd", until=1600.0)):
        one.heard("reached", app)
        one.draw()
        one.draw()
        one.state["page"]["url"] = "http://127.0.0.1:8770/#aaaa-bbbb"
        one.draw()
        said = capsys.readouterr().out
        assert said.count(app.code) == 1 and "aaaa-bbbb" not in said and "\x1b" not in said and "Ctrl+C" not in said
        assert "Работает без экрана. Код в адресе действует 10 мин; новый покажет workroom serve, набранный на этом компьютере." in said
        one.heard("news", {"type": "app_gone", "payload": "moved"})  # another app takes the place: its code is another
        one.heard("gone", None)


def test_the_app_that_ends_or_is_replaced(shown, capsys):
    one, _said = shown(state())
    one.heard("gone", None)
    assert one.over and one.code == 1
    one, _said = shown(state())
    one.heard("news", {"type": "app_gone", "payload": "update"})
    assert one.over and one.code == 0 and "набери workroom serve" in capsys.readouterr().out
