"""Showing the app something once, in the page (sim_gui/frontend/shown_record.js, shown.js): the recording in the browser
panel and the window of actions. What the page asks is answered by the app's own code (sim_gui/shown_hub.py)."""
from __future__ import annotations

from datetime import datetime
import json

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from point_site import open_site  # noqa: E402
from sim_gui import shown_hub  # noqa: E402
from sim_gui.services import shown  # noqa: E402
from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_qt_bridge import bridge_with_chat  # noqa: E402
from test_shown import SALT, visit  # noqa: E402

PICTURE = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AN//Z"


class Desk:
    """The page with the app's own hub behind it; its browser says what the test puts into `told`."""

    def __init__(self, page, tmp_path, monkeypatch, language="ru"):  # noqa: F811
        _app, self.bridge, self.session = bridge_with_chat(tmp_path, {"language": language})
        self.hub, self.page, self.told, self.asked = self.bridge.shown, page, {"on": False, "steps": []}, []
        monkeypatch.setattr(shown_hub, "relay_request", self.relay)
        self.bridge.lock_desk.secret_desk.save({"name": "Кабинет", "kind": "password", "source": "kept", "value": "Sunny-Harbor-91!"})
        page.expose_function("shownAnswer", self.answer)
        page.evaluate("""() => { const before = window.__fixtureReply; window.shownAsked = 0; window.__fixtureReply = (method, args) => {
          if (method !== 'shown') return before?.(method, args);
          window.shownAsked += 1;
          const told = window.shownAnswer(args);
          told.finally(() => setTimeout(() => setTimeout(() => { window.shownAsked -= 1; }))); // after the fixture's own timer: the page has it
          return told; }; }""")

    def relay(self, _runtime, action="frame", arguments=None):
        self.asked.append(action)
        if action == "record_start":
            self.told = {"on": True, "steps": visit()[:1]}
        elif action == "record_stop":
            self.told = {**self.told, "on": False}
        return self.told

    def answer(self, args):
        try:
            action = args["action"]
            if action.startswith("record_"):
                return {"result": self.hub.record(action, self.session["id"], SALT)}
            if action == "command":
                return {"result": self.hub.command(args["text"], args.get("chat") or "")}
            if action == "weigh":
                row = shown.clean(args["row"])
                row["steps"][3].update(off="model", why="случайный щелчок")
                return {"result": {"action": self.hub.view({**row, "said": args["said"], "name": "Счёт за прошлый месяц"})}}
            return {"result": self.hub.do(action, args)}
        except ValueError as exc:
            return {"error": str(exc), "wrong": getattr(exc, "told", None)}  # as Bridge.reply says it

    def tell(self):
        self.page.wait_for_function("!window.shownAsked")  # the app answers and tells in one line: its news never overtakes an answer
        self.page.evaluate("(payload) => window.__fixture.send('shown', payload)", self.hub.listing())


@pytest.fixture
def desk(page, tmp_path, monkeypatch):  # noqa: F811
    made = Desk(page, tmp_path, monkeypatch)
    yield made
    made.bridge.close()


def side(desk):
    page = desk.page  # noqa: F811
    open_site(page)
    page.locator('[data-action="session"]').first.click()
    page.locator('[data-action="toggle-details"]').first.click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    expect(page.locator(".browser-image")).to_be_visible()


def action(desk, **more):
    row = shown.begin(visit(), [("s1", "x", "Sunny-Harbor-91!")], SALT, datetime(2026, 12, 23, 21, 0))
    row = desk.hub.save({**row, "name": "Счёт за прошлый месяц", **more})
    desk.tell()
    return row


def window(desk, row=None):
    desk.page.locator("#shown-link").click()
    if row:
        desk.page.locator(f'.shown-list [data-id="{row["id"]}"]').click()
    return desk.page.locator(".shown-modal")


def test_the_recording_is_always_seen_and_ends_as_a_draft(desk):
    side(desk)
    page = desk.page  # noqa: F811
    page.locator(".shown-record").click()
    live = page.locator(".shown-live")
    expect(live).to_contain_text("Идёт запись")
    expect(page.locator(".shown-steps li")).to_have_text(["1Открыть «Office»"])
    desk.told = {"on": True, "steps": visit()[:3]}
    expect(page.locator(".shown-steps li")).to_have_count(3)
    expect(page.locator(".shown-steps li").nth(2)).to_contain_text("«Кабинет» из «Секретов»")
    # Pointing and recording are two things: one begins, the other ends.
    page.locator(".point-toggle").click()
    expect(live).to_be_visible()
    expect(page.locator(".point-toggle")).to_have_attribute("aria-pressed", "false")
    desk.told = {"on": True, "steps": visit()}
    # In a tab of its own the steps stand beside the page, and nothing changes its place.
    page.locator('[data-browser="open-page"]').click()
    tab = "#browser-tab-content "
    expect(page.locator(tab + ".shown-side")).to_be_visible()
    order = [page.locator(tab + part).bounding_box()["y"] for part in (".browser-navigation", ".shown-live", ".browser-viewport", ".browser-status", ".browser-input")]
    assert order == sorted(order), order
    side_box, view_box = page.locator(tab + ".shown-side").bounding_box(), page.locator(tab + ".browser-viewport").bounding_box()
    assert side_box["x"] >= view_box["x"] + view_box["width"] - 1
    page.locator(tab + '[data-shown="stop"]').click()
    draft = page.locator(".shown-modal")
    expect(draft).to_contain_text("Что ты сделал")
    expect(live).to_have_count(0)
    rows = draft.locator(".shown-step")
    expect(rows).to_have_count(8)
    expect(draft.locator(".shown-step.off")).to_have_count(2)
    expect(rows.nth(4)).to_contain_text("ушёл и вернулся")
    assert desk.hub.rows == []


def test_the_person_puts_it_in_order(desk):
    side(desk)
    page = desk.page  # noqa: F811
    page.locator(".shown-record").click()
    expect(page.locator(".shown-live")).to_be_visible()
    steps = visit()
    now = datetime.now()
    y, m = shown.month_back(now, 1)
    steps[6]["date"] = {"y": y, "m": m}
    desk.told = {"on": True, "steps": steps}
    page.locator('[data-shown="stop"]').click()
    draft, rows = page.locator(".shown-modal"), page.locator(".shown-step")
    # A few words, and the model marks what was not part of it.
    draft.locator("#shown-said").fill("скачал счёт за прошлый месяц")
    draft.locator('[data-action="shown-weigh"]').click()
    expect(rows.nth(3)).to_contain_text("случайный щелчок")
    expect(draft.locator("#shown-name")).to_have_value("Счёт за прошлый месяц")
    # A grey step comes back, another goes: by hand, with no model.
    rows.nth(3).locator('[data-action="shown-off"]').click()
    expect(draft.locator(".shown-step.off")).to_have_count(2)
    # What changes is offered with a click, or chosen.
    offered = rows.nth(6).locator('[data-action="shown-offer"]')
    expect(offered).to_have_text("меняется: прошлый месяц?")
    offered.click()
    expect(rows.nth(6)).to_contain_text("Выбрать прошлый месяц")
    rows.nth(1).locator(".inline-select-trigger").click()
    page.locator('.inline-select-menu [role=option]', has_text="Говорю при запуске").click()
    name = rows.nth(1).locator('[data-shown-value="name"]')
    expect(name).to_be_visible()
    name.fill("почта")
    draft.locator(".shown-main").evaluate("(node) => { node.scrollTop = node.scrollHeight; }")
    draft.locator('[data-action="shown-save"]').click()
    expect(draft.locator(".shown-head")).to_be_in_viewport()  # another thing to read begins at its beginning
    expect(draft.locator(".shown-title")).to_have_text("Счёт за прошлый месяц")
    [row] = desk.hub.rows
    assert row["steps"][1]["value"] == {"kind": "given", "name": "почта", "text": "maria@example.com"} and row["steps"][6]["value"]["what"] == "month" and row["steps"][6]["value"]["back"] == 1
    assert row["steps"][2]["value"]["kind"] == "secret" or row["steps"][2]["value"] == {"kind": "ask", "secret": "password"}
    assert row["said"] == "скачал счёт за прошлый месяц"


def test_an_action_says_what_it_is_and_is_set_up(desk):
    row = action(desk, folder="C:/Счета", command="счёт")
    desk.hub.find(row["id"])["runs"] = [{"at": "2026-12-01T10:00:06", "by": "schedule", "state": "done", "seconds": 6, "step": 8, "files": ["invoice-1184.pdf"], "places": ["C:/x"], "note": ""},
                                        {"at": "2026-11-01T10:00:06", "by": "person", "state": "unanswered", "seconds": 60, "step": 8, "files": [], "places": [], "note": ""}]
    page = desk.page  # noqa: F811
    box = window(desk, row)
    expect(box.locator(".shown-facts")).to_contain_text("обычно 6 с")
    expect(box.locator("#shown-another")).to_be_visible()  # how to record the next one
    expect(box.locator(".shown-rows b")).to_have_text([str(at) for at in range(1, box.locator(".shown-rows b").count() + 1)])  # what was put aside leaves no hole
    expect(box.locator(".shown-facts")).to_contain_text("0 токенов")
    expect(box.locator(".shown-facts")).to_contain_text("/счёт")
    expect(box.locator(".shown-runs li")).to_have_count(2)
    expect(box.locator(".shown-runs li").first).to_contain_text("invoice-1184.pdf")
    expect(box.locator(".shown-runs li").nth(1)).to_contain_text("Не доделал")
    # The switch is on the action itself, off as it comes.
    alone = box.locator("#shown-alone")
    expect(alone).not_to_be_checked()
    alone.check()
    page.wait_for_function("document.querySelector('#shown-alone').checked")
    assert until(desk, lambda: desk.hub.find(row["id"])["alone"] is True)
    box.locator("#shown-repeat").locator("xpath=..").locator(".inline-select-trigger").click()
    page.locator('.inline-select-menu [role=option]', has_text="Каждый месяц").click()
    box.locator("#shown-day").fill("5")
    box.locator("#shown-day").press("Tab")
    assert until(desk, lambda: (desk.hub.find(row["id"])["schedule"] or {}).get("day") == 5)
    expect(box).to_contain_text("навёрстывать не буду")
    expect(box.locator(".shown-facts")).to_contain_text("дальше")


def until(desk, check):
    for _ in range(100):
        if check():
            return True
        desk.page.wait_for_timeout(50)
    return False


def test_the_site_has_changed_is_asked_in_the_window(desk):
    row, said = action(desk), []
    text = desk.bridge.settings.text

    class Asking:
        def view(self):
            return {"step": 8, "began": "2026-12-23T21:00:00", "by": "schedule", "chat": desk.session["id"], "asks": {"id": "q1", "message": "Сайт изменился. Это оно?", "picture": PICTURE,
                    "options": [text(key) for key in ("shownYes", "shownNo", "shownSkip", "shownStop")], "on_page": None, "secret": None}}

        def end(self, why):
            said.append(why)

        def join(self, seconds):
            pass
    desk.hub.runs[row["id"]] = Asking()
    desk.hub.answer = lambda identifier, value, points=None: said.append((identifier, value))
    box = window(desk, row)
    card = box.locator(".shown-asks")
    expect(card).to_contain_text("Сайт изменился")
    expect(card.locator("img")).to_have_attribute("src", PICTURE)
    expect(card.locator(".btn.primary")).to_have_text("Да, это оно")
    card.locator(".btn.primary").click()
    assert until(desk, lambda: said == [(row["id"], "Да, это оно")])
    # The same question in the chat, with its picture.
    desk.page.keyboard.press("Escape")
    desk.page.locator('[data-action="session"]').first.click()
    desk.page.evaluate("""(picture) => { const s = window.__fixture.session; s.question = { id: 'q1', kind: 'text', message: 'Сайт изменился. Это оно?', picture, shown: 'a', shown_name: 'Счёт за прошлый месяц',
      options: ['Да, это оно', 'Нет, покажу сам'] }; window.__fixture.emit(); }""", PICTURE)
    card = desk.page.locator("#question")
    expect(card.locator(".question-picture")).to_be_visible()
    expect(card.locator(".question-header")).to_contain_text("Счёт за прошлый месяц")  # who asks: not the chat's agent
    expect(card.locator(".question-option")).to_have_count(2)
    expect(card.locator("#question-answer")).to_have_count(0)  # one of these answers, and no other words
    desk.page.evaluate("""() => { const s = window.__fixture.session; s.question = { id: 'q3', kind: 'text', message: 'Нужен пароль', shown: 'a', shown_name: 'Счёт', secret: 'password' }; window.__fixture.emit(); }""")
    expect(card.locator("#question-answer")).to_have_attribute("type", "password")


def test_showing_it_opens_the_page_ready_to_point(desk):
    side(desk)
    desk.page.evaluate("""() => { const s = window.__fixture.session; s.question = { id: 'q2', kind: 'text', message: 'Щёлкни по тому, что теперь стоит на этом месте', shown: 'a', on_page: true,
      options: ['Пропустить шаг', 'Остановить'] }; window.__fixture.emit(); }""")
    expect(desk.page.locator(".point-toggle")).to_have_attribute("aria-pressed", "true")
    expect(desk.page.locator(".point-question")).to_contain_text("Щёлкни по тому")


def test_what_is_missing_is_said_in_words(desk):
    row = action(desk)
    box = window(desk, row)
    box.locator('[data-action="shown-run"]').click()  # no browser is open, and none is switched on for the agent
    expect(desk.page.locator("#toasts")).to_contain_text("Включи браузер для агента")


def test_nothing_shown_yet_and_a_file_of_a_stranger(desk):
    box = window(desk)
    expect(box).to_contain_text("Покажи один раз")
    expect(box.locator('.shown-empty [data-action="shown-begin"]')).to_be_visible()
    expect(box.locator("#shown-another")).to_be_hidden()
    row = desk.hub.save(shown.unpack(shown.pack({**shown.begin(visit(), [], SALT), "name": "Чужое"})))
    desk.tell()
    desk.page.locator(f'.shown-list [data-id="{row["id"]}"]').click()
    expect(box.locator(".shown-strange")).to_contain_text("office.example")
    expect(box.locator('[data-action="shown-run"]')).to_have_count(0)
    box.locator('[data-action="shown-trust"]').click()
    expect(box.locator('[data-action="shown-run"]')).to_be_visible()


def test_a_command_starts_it_from_the_message_field(desk, monkeypatch):
    row, started = action(desk, command="счёт"), []
    monkeypatch.setattr(desk.hub, "run", lambda identifier, data=None, **more: started.append((identifier, data)))
    page = desk.page  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    page.locator("#prompt").fill("/сч")
    expect(page.locator("#command-picker")).to_contain_text("/счёт")
    page.locator("#prompt").fill("/счёт Globex")
    page.locator("#send-button").click()
    assert until(desk, lambda: started == [(row["id"], {"1": "Globex"})])
    expect(page.locator("#prompt")).to_have_value("")
    expect(page.locator("#toasts")).to_contain_text("Счёт за прошлый месяц")
    assert not [call for call in page.evaluate("window.__fixture.calls") if call["method"] == "send"]
    asked = "window.__fixture.calls.filter((call) => call.method === 'shown' && call.args.action === 'command').length"
    before = page.evaluate(asked)
    page.locator("#prompt").fill("/неизвестное")
    page.locator("#send-button").click()
    assert wait_call(page, "send", lambda args: args["text"] == "/неизвестное")
    assert page.evaluate(asked) == before == 1  # a command of nobody's is not even asked about


def test_the_buttons_go_with_the_switch(desk):
    side(desk)
    page = desk.page  # noqa: F811
    expect(page.locator(".shown-record")).to_be_visible()
    setting(page, show_once=False)
    expect(page.locator(".shown-record")).to_be_hidden()
    expect(page.locator("#shown-link")).to_be_hidden()
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="browser"]').click()
    page.locator('[data-setting="show_once"]').check()
    page.locator('[data-action="save-settings"]').click()
    assert wait_call(page, "save_settings", lambda args: "show_once" in args)["show_once"] is True


def test_a_narrow_window_from_right_to_left(page, tmp_path, monkeypatch):  # noqa: F811
    desk = Desk(page, tmp_path, monkeypatch, "ar")
    try:
        setting(page, language="ar")
        row = action(desk)
        box = window(desk, row)
        page.set_viewport_size({"width": 700, "height": 800})
        frame = box.bounding_box()
        for part in (".shown-step", ".shown-title", ".shown-facts"):
            place = box.locator(part).first.bounding_box()
            assert frame["x"] - 1 <= place["x"] and place["x"] + place["width"] <= frame["x"] + frame["width"] + 1, part
        assert page.evaluate("getComputedStyle(document.querySelector('.shown-step')).direction") == "rtl"
        assert json.dumps(desk.hub.listing())
    finally:
        desk.bridge.close()


def test_a_strangers_page_is_shown_by_its_whole_address(desk):
    file = shown.pack({**shown.begin(visit(), [], SALT), "name": "Чужое"})
    file["steps"][0].update(url="https://office.example/go?to=https://evil.example/", title="Мой банк")
    row = desk.hub.save(shown.unpack(file))
    desk.tell()
    box = window(desk, row)
    expect(box.locator(".shown-address").first).to_have_text("https://office.example/go?to=https://evil.example/")
    expect(box).not_to_contain_text("Мой банк")


def test_a_step_that_sends_something_comes_marked(desk):
    side(desk)
    page = desk.page  # noqa: F811
    page.locator(".shown-record").click()
    expect(page.locator(".shown-live")).to_be_visible()
    steps = visit()
    steps[7]["effect"]["sends"] = "POST /graphql"
    desk.told = {"on": True, "steps": steps, "missed": 2}
    expect(page.locator(".shown-side")).to_contain_text("Не записалось: 2")
    page.locator('[data-shown="stop"]').click()
    draft = page.locator(".shown-modal")
    expect(draft.locator(".shown-note")).to_contain_text("Не записалось: 2")
    expect(draft.locator(".shown-note")).to_contain_text("щит")
    guard = draft.locator(".shown-step").nth(7).locator('[data-action="shown-careful"]')
    expect(guard).to_have_attribute("aria-pressed", "true")
    guard.click()
    expect(guard).to_have_attribute("aria-pressed", "false")


def test_a_file_that_came_is_shown_in_its_folder(desk, tmp_path):
    row, opened = action(desk), []
    desk.bridge.reveal = opened.append
    file = tmp_path / "invoice-1184.pdf"
    file.write_bytes(b"x")
    desk.hub.find(row["id"])["runs"] = [{"at": "2026-12-01T10:00:06", "by": "schedule", "state": "done", "seconds": 6, "step": 8, "files": [file.name], "places": [str(file)], "note": ""}]
    box = window(desk, row)
    expect(box.locator("#shown-folder")).to_have_attribute("placeholder", "«Загрузки»")
    box.locator('.shown-runs [data-action="shown-file"]').click()
    assert until(desk, lambda: opened == [file])


def test_how_often_is_written_over_while_the_action_is_heard_of(desk):
    row = action(desk, schedule={"repeat": "interval", "every": 60, "time": "10:00", "enabled": True})
    every = window(desk, row).locator("#shown-every")
    every.click()
    desk.page.keyboard.press("Control+a")
    desk.hub.save({**desk.hub.find(row["id"]), "name": "Счёт за этот месяц"})
    desk.tell()
    expect(desk.page.locator(".shown-main")).to_contain_text("Счёт за этот месяц")
    desk.page.keyboard.type("15")
    expect(every).to_have_value("15")
    desk.page.keyboard.press("Tab")
    assert until(desk, lambda: desk.hub.find(row["id"])["schedule"]["every"] == 15)


def test_an_empty_day_of_the_month_is_no_first_of_it(desk):
    row = action(desk, schedule={"repeat": "monthly", "day": 5, "time": "10:00", "enabled": True})
    box = window(desk, row)
    box.locator("#shown-day").fill("")
    box.locator("#shown-day").press("Tab")
    expect(desk.page.locator("#toasts")).to_contain_text("от 1 до 31")
    expect(box.locator("#shown-day")).to_have_value("5")
    assert desk.hub.find(row["id"])["schedule"]["day"] == 5
