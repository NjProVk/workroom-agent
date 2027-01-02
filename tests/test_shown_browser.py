"""What a person does in the app's browser panel, written down as steps and done again without a model
(sim_gui/engine/page_record.py, page_replay.py): a real hidden browser, asked through the same relay as the panel asks."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from pathlib import Path
import time

import pytest

from a_folder import what_is_in
from shown_site import PASSWORD, serve
from sim_gui.services import mcp as mcp_service
from sim_gui.services import shown
from test_cancel_sent import app, until as engine_until  # noqa: F401 (fixture)
from test_points_browser import ask, js, panel  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif("browser" not in mcp_service.bundled_servers(),
                                reason="the browser's own packages are not installed (setup installs them)")
SALT = "one-time"


@pytest.fixture
def office(panel):  # noqa: F811
    server = serve()
    server.panel = panel
    yield server
    ask(server, "record_stop")
    server.shutdown()
    server.server_close()


def until(check, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = check()
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError("it did not come")


def click(site, code):
    """The panel's click: at a point of the page, in its pixels."""
    until(lambda: js(site, f"!!({code})") is True)
    ask(site, "click", **js(site, f"(() => {{ const r = ({code}).getBoundingClientRect(); return {{x: r.x + r.width / 2, y: r.y + r.height / 2}}; }})()"))


def one(selector):
    return f"document.querySelector({json.dumps(selector)})"


def choose(site, selector, words):
    """The panel's own list over the page's: what was opened, and what was picked in it."""
    until(lambda: js(site, f"!!({one(selector)})") is True)
    at = js(site, f"(() => {{ const r = {one(selector)}.getBoundingClientRect(); return {{x: r.x + 9, y: r.y + 9}}; }})()")
    choices = ask(site, "click", **at)["choices"]
    ask(site, "choose", place=choices["place"], value=next(option["value"] for option in choices["options"] if option["text"] == words))


def typed(site, text):
    for piece in (text[:4], text[4:]):  # as the panel sends it: by pieces
        ask(site, "text", text=piece)


def taken(site):
    return ask(site, "record_take")["steps"]


def record(site):
    """The whole visit: sign in, an advertisement by accident, back, a month, the first invoice."""
    ask(site, "navigate", url=site.address + "/")
    ask(site, "record_start", salt=SALT)
    click(site, one("#mail"))
    typed(site, "maria@example.com")
    ask(site, "key", key="Tab")
    typed(site, PASSWORD)
    click(site, one("button"))
    click(site, one("p a"))
    until(lambda: js(site, "document.title") == "Скидка")
    ask(site, "history", direction="back")
    choose(site, "#month", "ноябрь 2026")
    until(lambda: "month=2026-11" in js(site, "location.href"))
    click(site, one(".get"))
    until(lambda: any(step["effect"].get("download") for step in taken(site)))
    return ask(site, "record_stop")["steps"]


def test_a_visit_becomes_steps_and_the_password_stays_in_the_browser(office):
    steps = record(office)
    assert [step["do"] for step in steps] == ["open", "type", "type", "click", "click", "back", "choose", "click"], json.dumps(steps, ensure_ascii=False, indent=1)
    opened, mail, password, enter, ad, _back, month, download = steps
    assert opened["url"] == office.address + "/" and opened["title"] == "Кабинет"
    assert (mail["place"]["name"], mail["text"]) == ("Почта", "maria@example.com")  # typed by pieces, one step
    assert password["secret"] == "password" and password["place"]["name"] == "Пароль" and "text" not in password
    # What tells it from the user's own secrets is a print with a salt nobody keeps.
    assert password["print"] == hmac.new(SALT.encode(), PASSWORD.encode(), hashlib.sha256).hexdigest()
    assert PASSWORD not in json.dumps(steps)
    assert (enter["place"]["role"], enter["place"]["name"]) == ("button", "Войти")
    assert enter["effect"]["url"] == office.address + "/invoices" and enter["effect"]["sends"] == "POST /login"
    assert ad["place"]["name"].startswith("Скидка") and ad["effect"]["url"].endswith("/ad")
    assert month["option"] == "ноябрь 2026" and month["date"] == {"y": 2026, "m": 11} and month["effect"]["url"].endswith("month=2026-11")
    assert download["place"]["name"] == "Скачать" and download["effect"]["download"] == "invoice-1103.pdf"
    assert "№ 1103" in download["place"]["hints"]["row"] and download["image"].startswith("data:image/jpeg")
    assert ask(office, "record_take") == {"on": False, "steps": [], "missed": 0}  # nothing of it is kept there


def test_a_list_of_the_page_can_be_seen_and_chosen_from(office):
    """The browser opens a list in a window of its own, which the panel's picture never had."""
    ask(office, "navigate", url=office.address + "/")
    js(office, "document.cookie = 'in=1'")
    ask(office, "navigate", url=office.address + "/invoices")
    at = js(office, "(() => { const r = document.querySelector('#month').getBoundingClientRect(); return {x: r.x + 9, y: r.y + 9}; })()")
    choices = ask(office, "click", **at)["choices"]
    assert [(row["text"], row["on"]) for row in choices["options"]][:2] == [("декабрь 2026", True), ("ноябрь 2026", False)] and len(choices["options"]) == 12
    ask(office, "choose", place=choices["place"], value="2026-10")
    until(lambda: "month=2026-10" in js(office, "location.href"))  # the page heard of it as of a person's choice
    with pytest.raises(ValueError, match="list has changed"):
        ask(office, "choose", place=choices["place"], value="1999-01")


def test_only_what_the_person_does_while_it_is_on_is_written_down(office):
    ask(office, "navigate", url=office.address + "/")
    click(office, one("#mail"))
    typed(office, "before")
    ask(office, "record_start", salt=SALT)
    js(office, "document.title = 'the agent was here'")
    assert ask(office, "frame")["recording"] == 1  # the page it began on
    ask(office, "move", x=5, y=5)
    ask(office, "scroll", x=5, y=5, dx=0, dy=40)
    click(office, "document.body")
    steps = ask(office, "record_stop")["steps"]
    assert [step["do"] for step in steps] == ["open"]
    click(office, one("button"))
    assert ask(office, "record_take")["steps"] == [] and "recording" not in ask(office, "frame")


def test_a_field_says_its_last_word_and_its_kind(office):
    ask(office, "navigate", url=office.address + "/")
    js(office, """document.body.innerHTML = '<label>Сумма<input id=sum></label><label>Код из СМС<input id=code autocomplete=one-time-code></label>'
      + '<label>Согласен<input id=yes type=checkbox></label><label>Номер карты<input id=card autocomplete=cc-number></label><label>Дата<input id=day placeholder=дд.мм.гггг></label>'""")
    ask(office, "record_start", salt=SALT)
    click(office, one("#sum"))
    typed(office, "12345")
    for _ in range(2):
        ask(office, "key", key="Backspace")
    click(office, one("#code"))
    typed(office, "904412")
    click(office, one("#yes"))
    click(office, one("#card"))
    typed(office, "4111111111111111")
    click(office, one("#day"))
    typed(office, "30.11.2026")
    ask(office, "key", key="Enter")
    steps = ask(office, "record_stop")["steps"][1:]
    assert [(step["do"], step.get("text"), step.get("secret"), step.get("on")) for step in steps] == [
        ("type", "123", None, None), ("type", None, "code", None), ("check", None, None, True), ("type", None, "card", None),
        ("type", "30.11.2026", None, None), ("key", None, None, None)]
    assert steps[4]["date"] == {"y": 2026, "m": 11, "d": 30} and steps[5]["key"] == "Enter"
    assert "904412" not in json.dumps(steps) and "4111" not in json.dumps(steps)


def test_a_password_is_nowhere_on_the_disk(office):
    record(office)
    folder = Path(office.panel.runtime)
    # The browser's own folder is its own: it may hold what was typed for as long as it runs; nothing of ours does.
    ours = [path for path in folder.rglob("*") if path.is_file() and "browser-data" not in path.parts]
    assert ours and not [path for path in ours if PASSWORD.encode() in what_is_in(path)]


# Done again ---------------------------------------------------------------------------------------------------

RISKY = "удал|delete|оплат"


class Player:
    """One run, step by step, as the app asks for it (sim_gui/shown_hub.py)."""

    def __init__(self, site):
        self.site, self.id = site, "run1"
        ask(site, "replay_open", id=self.id)

    def seek(self, step, **more):
        return ask(self.site, "replay_seek", id=self.id, step=step, wait=4, risky=RISKY, **more)

    def act(self, step, value=None, **more):
        done = ask(self.site, "replay_act", id=self.id, step=step, value=value, **more)
        return done if not done["ok"] else self.check(step)

    def check(self, step, after=None):
        found = {}

        def done():
            found.update(ask(self.site, "replay_check", id=self.id, step=step, next=after))
            return found["done"]
        try:
            until(done, 6)
        except AssertionError:
            return {**found, "ok": False}
        return {**found, "ok": True}

    def go(self, steps, **values):
        for step in steps:
            if step["do"] not in {"open", "back"}:
                found = self.seek(step, date=values.get("date") if step["do"] == "choose" else None)
                assert found["state"] == "sure", (step, found)
            value = values.get(step["do"], {}).get(step["n"]) if isinstance(values.get(step["do"]), dict) else None
            done = self.act(step, value)
            assert done["ok"], (step, done)
        return done


def inside(site, code):
    """JavaScript in the run's own tab."""
    return asyncio.run(site.panel.ask("show:run1", "browser_execute_js", js_code=code))["result"]


def useful(steps):
    return [step for step in steps if step["do"] != "back" and not str((step.get("place") or {}).get("name")).startswith("Скидка")]


@pytest.fixture
def recorded(office):
    steps = record(office)
    ask(office, "navigate", url="about:blank")
    yield steps
    ask(office, "replay_close", id="run1")


def words(steps, month="2026-11"):
    mail, password = steps[1]["n"], steps[2]["n"]
    y, m = map(int, month.split("-"))
    return {"type": {mail: {"text": "maria@example.com"}, password: {"text": PASSWORD}}, "choose": {steps[4]["n"]: {"date": {"y": y, "m": m}}}}


def test_the_visit_is_done_again_in_a_tab_of_its_own(office, recorded):
    steps = useful(recorded)
    assert [step["do"] for step in steps] == ["open", "type", "type", "click", "choose", "click"]
    tabs = ask(office, "frame")
    player = Player(office)
    done = player.go(steps, **words(steps, "2026-10"))
    # Another month was asked for than was shown: the list was gone through by its dates, not by its words.
    assert done["download"]["name"] == "invoice-1003.pdf" and Path(done["download"]["path"]).read_bytes() == b"%PDF /file/1003"
    assert office.posts[-1] == ("/login", {"mail": "maria@example.com", "password": PASSWORD})
    # The page in the panel stayed as it was, and so did the agent's own tabs.
    now = ask(office, "frame")
    assert (now["url"], now["active"]) == (tabs["url"], tabs["active"]) and sorted(tab["agent"] for tab in now["tabs"]) == ["", "show:run1"]
    ask(office, "replay_close", id="run1")
    assert len(ask(office, "frame")["tabs"]) == 1


def test_a_password_goes_to_the_site_it_was_shown_on_and_to_no_other(office, recorded):
    steps = useful(recorded)
    player = Player(office)
    player.go(steps[:2], **words(steps))
    # The same field on the page of another address, as after a link that leads elsewhere now.
    for step in ({**steps[2], "url": "https://office.example/"}, {**steps[2], "secret": "", "value": {"kind": "secret", "id": "s1"}, "url": "https://office.example/"}):
        assert player.act(step, {"text": PASSWORD}) == {"ok": False, "why": "site", "url": office.address + "/"}
    assert PASSWORD not in str(inside(office, "[...document.querySelectorAll('input')].map((one) => one.value).join()"))
    assert player.act(steps[2], {"text": PASSWORD})["ok"]


def test_another_word_in_the_same_place_is_never_taken_for_the_same(office, recorded):
    steps = useful(recorded)
    office.version = 2
    player = Player(office)
    player.go(steps[:-1], **words(steps))  # the same names in another order are found
    found = player.seek(steps[-1])
    # Where "download" stood there is "delete" now: that one is not even offered.
    assert found["state"] == "unsure" and found["place"]["name"] == "Выгрузить" and found["picture"].startswith("data:image/jpeg")
    assert "№ 1103" in found["place"]["hints"]["row"]
    done = player.act({**steps[-1], "place": found["place"]})
    assert done["ok"] and done["download"]["name"] == "invoice-1103.pdf"
    assert not [post for post in office.posts if post[0].startswith("/invoice/")]  # nothing was deleted
    # Once remembered it is found by itself.
    ask(office, "replay_close", id="run1")
    again = Player(office)
    again.go([*steps[:-1], {**steps[-1], "place": found["place"]}], **words(steps))


def test_what_is_gone_covered_or_dangerous_is_said(office, recorded):
    steps = useful(recorded)
    player = Player(office)
    player.go(steps[:-1], **words(steps))
    page = lambda code: inside(office, code)  # noqa: E731
    remove = {**steps[-1], "place": {**steps[-1]["place"], "role": "button", "tag": "button", "name": "Удалить", "selector": "tr:nth-of-type(1) > td > button", "path": ""}}
    found = player.seek({**remove, "place": player.seek(remove)["place"]})
    assert found["state"] == "sure" and found["risky"] is True
    assert player.seek(steps[-1])["risky"] is False
    page("document.body.insertAdjacentHTML('beforeend', '<div id=veil style=\"position:fixed;inset:0;background:#0008\"></div>')")
    assert ask(office, "replay_act", id="run1", step=steps[-1], value=None) == {"ok": False, "why": "covered"}
    page("document.querySelector('#veil').remove()")
    page("document.querySelector('table').remove()")
    assert player.seek(steps[-1])["state"] == "none"
    page("document.body.insertAdjacentHTML('beforeend', '<iframe title=reCAPTCHA src=\"/ad?recaptcha\" style=\"width:300px;height:80px\"></iframe>')")
    assert player.seek(steps[-1])["state"] == "robot"


def test_a_step_that_brought_something_else_is_noticed(office, recorded):
    steps = useful(recorded)
    player = Player(office)
    player.go(steps[:2], **words(steps))
    wrong = {"text": "not the password"}
    assert player.act(steps[2], wrong)["ok"]
    assert player.seek(steps[3])["state"] == "sure"
    done = player.act(steps[3])
    assert done["ok"] is False and done["title"] == "Вход"  # not the page the recording came to
    # A field that did not take the words says so.
    player.go(steps[:1])
    inside(office, "document.querySelector('#mail').addEventListener('input', (e) => { e.target.value = ''; })")
    assert ask(office, "replay_act", id="run1", step=steps[1], value={"text": "maria"}) == {"ok": False, "why": "value"}


# The whole way: shown, put in order, done again, the site made over, asked, remembered --------------------------------

def test_shown_once_and_done_for_good(office, tmp_path, monkeypatch):
    from sim_gui import shown_hub
    from test_qt_bridge import FakeProcess, bridge_with_chat
    app, bridge, session = bridge_with_chat(tmp_path)
    monkeypatch.setattr(shown_hub, "relay_request", lambda runtime, action="frame", arguments=None: ask(office, action, **(arguments or {})))
    hub = bridge.shown
    hub.FIND, hub.LOAD, hub.PAUSE = 3, 6, 0.1
    bridge.processes[session["id"]] = FakeProcess()
    session["browser_connected"] = True

    def pump(check, seconds=60):
        end = time.monotonic() + seconds
        while not check():
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() < end, [(run.at, run.view(), run.is_alive()) for run in hub.runs.values()]

    def go():
        done = []
        hub.run(row["id"], chat=session["id"], done=done.append)
        return done
    try:
        bridge.lock_desk.secret_desk.save({"name": "Office", "kind": "password", "source": "kept", "value": PASSWORD})
        hub.record("record_stop", session["id"], "")
        hub.salt = SALT
        steps = record(office)
        monkeypatch.setattr(shown_hub, "relay_request", lambda *_: {"on": False, "steps": steps})
        row = hub.record("record_stop", session["id"], SALT)["action"]
        monkeypatch.setattr(shown_hub, "relay_request", lambda runtime, action="frame", arguments=None: ask(office, action, **(arguments or {})))
        assert [step["n"] for step in row["steps"] if step["off"]] == [5, 6]  # the advertisement, and the way back
        month = row["steps"][6]
        assert month["offer"]["what"] == "month" or month["offer"] is None
        month["value"] = {"kind": "date", "what": "month", "back": 0}
        office.year = time.localtime().tm_year  # shown in 2026, done in whatever year it is by now
        row = hub.save({**row, "name": "Счёт за месяц", "folder": str(tmp_path / "Счета")})
        done = go()
        pump(lambda: done or session.get("question"))
        assert done and done[0]["state"] == "done", session.get("question")
        now = time.localtime().tm_mon
        assert [Path(file).name for file in done[0]["files"]] == [f"invoice-{now * 100 + 3}.pdf"] and Path(done[0]["files"][0]).read_bytes().startswith(b"%PDF")
        # The office is made over.
        office.version = 2
        done = go()
        pump(lambda: done or session.get("question"))
        question = session["question"]
        assert "Выгрузить" in question["message"] and "Скачать" in question["message"] and question["picture"].startswith("data:image/jpeg")
        hub.answer(row["id"], bridge.settings.text("shownYes"))
        pump(lambda: done)
        assert done[0]["state"] == "done" and len(list((tmp_path / "Счета").iterdir())) == 2
        done = go()
        pump(lambda: done or session.get("question"))
        assert done and done[0]["state"] == "done"  # remembered: nothing to ask
        assert not [post for post in office.posts if post[0].startswith("/invoice/")]
        kept = (tmp_path / "data" / "shown.json").read_text(encoding="utf-8")
        assert PASSWORD not in kept and "Выгрузить" in kept
        assert not [path for path in (tmp_path / "data").rglob("*") if PASSWORD.encode() in what_is_in(path)]
    finally:
        bridge.close()


def test_a_schedule_does_it_with_nobody_there(office, app, tmp_path):  # noqa: F811
    """By the real engine and a browser started for the action alone, in a chat that has none; both end with it."""
    from datetime import datetime
    row = shown.begin(record(office), [], SALT)
    row["steps"][2]["value"] = {"kind": "text", "text": PASSWORD}  # the office is made up, and so is its password
    app.settings.save({"use_mcp": True, "mcp_enabled": ["browser"]})
    row = app.shown.save({**row, "name": "Счёт", "folder": str(tmp_path / "Счета"), "schedule": {"repeat": "daily", "time": "10:00", "enabled": True}})
    app.shown.find(row["id"])["schedule"]["created"] = "2026-01-01T00:00:00"
    app.shown.since = datetime(2026, 12, 1)
    app.shown.tick(datetime(2026, 12, 24, 10, 1))
    assert engine_until(app, lambda: app.shown.find(row["id"])["runs"], 120), [run.view() for run in app.shown.runs.values()]
    [run] = app.shown.find(row["id"])["runs"]
    assert run["state"] == "done" and run["by"] == "schedule" and run["files"] == ["invoice-1103.pdf"], run
    assert (tmp_path / "Счета" / "invoice-1103.pdf").read_bytes() == b"%PDF /file/1103"
    chat = app.shown.find(row["id"])["chat"]
    assert engine_until(app, lambda: chat not in app.processes and not app.leaving, 20) and not app.api.requests  # no model was asked
