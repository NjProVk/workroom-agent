"""What a person does in the app's browser panel, written down as steps and done again without a model
(sim_gui/engine/page_record.py, page_replay.py): a real hidden browser, asked through the same relay as the panel asks."""
from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
import time

import pytest

from shown_site import PASSWORD, serve
from sim_gui.services import mcp as mcp_service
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
    assert ask(office, "record_take") == {"on": False, "steps": []}  # nothing of it is kept there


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
    found = [path for path in folder.rglob("*") if path.is_file() and PASSWORD.encode() in path.read_bytes()]
    # The browser's own profile may hold what was typed into it for as long as it runs; nothing of ours does.
    assert not [path for path in found if "browser-data" not in path.parts], found
