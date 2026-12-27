"""The window of actions and somebody in a hurry (sim_gui/frontend/shown.js): what is typed stays, whatever comes from the
app meanwhile, and what waits for an answer is seen and can be stopped."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_shown_page import Desk, action, until, window  # noqa: E402


@pytest.fixture
def desk(page, tmp_path, monkeypatch):  # noqa: F811
    made = Desk(page, tmp_path, monkeypatch)
    yield made
    made.bridge.close()


class Waiting:
    """A run that stands at a step, with a question or without."""

    def __init__(self, desk, row, asks=None, step=3):
        self.chat, self.row, self.asks, self.step, self.question, self.said = desk.session["id"], row, asks, step, asks, []
        desk.hub.runs[row["id"]] = self

    def view(self):
        return {"step": self.step, "began": "2026-12-24T10:00:00", "by": "person", "chat": self.chat, **({"asks": self.asks} if self.asks else {})}

    def end(self, why):
        self.said.append(why)

    def join(self, seconds):
        pass


def question(number="q1", **more):
    return {"id": number, "message": "Шаг 3. Нужен пароль: поле «Пароль».", "options": None, "picture": "", "on_page": None, "secret": "password", **more}


def other_goes_on(desk, row, step):
    """Another action has come a step further: the app tells the page of all of them anew."""
    desk.hub.runs.get(row["id"], Waiting(desk, row)).step = step
    desk.tell()
    expect(desk.page.locator(f'.shown-list [data-id="{row["id"]}"]')).to_contain_text(f"Идёт шаг {step}")


def held_back(desk, asked):
    """That answer of the app comes when the test lets it."""
    desk.page.evaluate("""(asked) => { const before = window.__fixtureReply; window.__fixtureReply = (method, args) => method === 'shown' && args.action === asked
      ? new Promise((done) => { window.letGo = () => done(window.shownAnswer(args)); }) : before(method, args); }""", asked)


def test_what_is_typed_among_the_steps_stays_when_another_action_goes_on(desk):
    row, other = action(desk), action(desk, name="Второе")
    page, box = desk.page, window(desk, row)
    box.locator('[data-action="shown-edit"]').click()
    box.locator(".shown-step").nth(1).locator(".inline-select-trigger").click()
    page.locator(".inline-select-menu [role=option]", has_text="Говорю при запуске").click()
    given = box.locator('[data-shown-value="name"]')
    expect(given).to_be_visible()
    box.locator("#shown-name").fill("Новое длинное имя")
    box.locator("#shown-said").fill("объяснил подробно")
    other_goes_on(desk, other, 3)
    expect(box.locator("#shown-name")).to_have_value("Новое длинное имя")
    expect(box.locator("#shown-said")).to_have_value("объяснил подробно")
    given.fill("поч")
    other_goes_on(desk, other, 4)
    expect(box.locator("#shown-name")).to_have_value("Новое длинное имя")
    expect(box.locator("#shown-said")).to_have_value("объяснил подробно")
    expect(given).to_have_value("поч")
    expect(given).to_be_focused()
    page.keyboard.type("та")
    # Its steps are said anew by the app: the words and the name stay all the same.
    box.locator(".shown-step").nth(3).locator('[data-action="shown-off"]').click()
    expect(given).to_have_value("почта")
    expect(box.locator("#shown-name")).to_have_value("Новое длинное имя")
    box.locator('[data-action="shown-save"]').click()
    assert until(desk, lambda: desk.hub.find(row["id"])["name"] == "Новое длинное имя")
    kept = desk.hub.find(row["id"])
    assert kept["said"] == "объяснил подробно" and kept["steps"][1]["value"]["name"] == "почта"


def test_a_half_typed_password_stays_in_its_field_and_nowhere_else(desk):
    row, other = action(desk), action(desk, name="Второе")
    run = Waiting(desk, row, question())
    desk.tell()
    page, box = desk.page, window(desk, row)
    field = box.locator("#shown-answer")
    field.press_sequentially("Sunny-Har")
    other_goes_on(desk, other, 4)
    expect(field).to_have_value("Sunny-Har")
    # The action itself is drawn anew as well: what it is called, its runs.
    desk.hub.find(row["id"])["name"] = "Счёт"
    desk.tell()
    expect(box.locator(".shown-title")).to_have_text("Счёт")
    expect(field).to_have_value("Sunny-Har")
    expect(field).to_be_focused()
    page.keyboard.type("bor")
    expect(field).to_have_value("Sunny-Harbor")
    assert "Sunny" not in page.content() and "Sunny" not in page.evaluate("JSON.stringify([{ ...localStorage }, { ...sessionStorage }, window.__fixture.calls])")
    # The next question is another one: nothing of the first stands in it.
    run.asks = run.question = question("q2", message="Шаг 5. Введи код: поле «Код».", secret="code")
    desk.tell()
    expect(box.locator(".shown-asks")).to_contain_text("Введи код")
    expect(field).to_have_value("")


def test_the_models_answer_takes_nothing_the_person_did_meanwhile(desk):
    row = action(desk, name="Старое")
    held_back(desk, "weigh")
    page, box = desk.page, window(desk, row)
    box.locator('[data-action="shown-edit"]').click()
    name, rows = box.locator("#shown-name"), box.locator(".shown-step")
    name.fill("")
    box.locator('[data-action="shown-weigh"]').click()
    expect(box.locator('[data-action="shown-weigh"]')).to_be_disabled()
    name.fill("Моё имя")
    box.locator("#shown-said").fill("скачал счёт")
    rows.nth(0).locator('[data-action="shown-off"]').click()
    expect(rows.nth(0)).to_contain_text("убрано тобой")
    page.evaluate("window.letGo()")
    expect(rows.nth(3)).to_contain_text("случайный щелчок")  # what the model said is there
    expect(name).to_have_value("Моё имя")
    expect(box.locator("#shown-said")).to_have_value("скачал счёт")
    expect(rows.nth(0)).to_contain_text("убрано тобой")
    # No name was given: the model's is taken.
    name.fill("")
    box.locator('[data-action="shown-weigh"]').click()
    page.evaluate("window.letGo()")
    expect(name).to_have_value("Счёт за прошлый месяц")
    # Thrown away while the model thinks: it does not come back with its answer.
    box.locator('[data-action="shown-weigh"]').click()
    box.locator('[data-action="shown-drop"]').click()
    expect(box.locator(".shown-title")).to_have_text("Старое")
    page.evaluate("window.letGo()")
    page.wait_for_timeout(300)
    expect(box.locator(".shown-title")).to_have_text("Старое")


def test_a_field_of_the_action_is_typed_to_its_end_and_kept(desk):
    row, other = action(desk), action(desk, name="Второе")
    page, box = desk.page, window(desk, row)
    folder = box.locator("#shown-folder")
    folder.press_sequentially("C:/Сч")
    Waiting(desk, row)
    desk.tell()  # it was started from elsewhere: all of it is drawn anew
    expect(box.locator(".shown-going")).to_be_visible()
    expect(folder).to_have_value("C:/Сч")
    assert desk.hub.find(row["id"])["folder"] == ""  # half a path is nobody's folder
    # Left as it stands: kept as if nothing had been drawn in between.
    box.locator("#shown-command").click()
    assert until(desk, lambda: desk.hub.find(row["id"])["folder"] == "C:/Сч")
    # Refused or not reached: what was typed stands there still.
    page.evaluate("""() => { const before = window.__fixtureReply; window.__fixtureReply = (method, args) => method === 'shown' && args.action === 'save' ? { error: 'The disk is full' } : before(method, args); }""")
    folder.fill("D:/Счета")
    box.locator("#shown-command").click()
    expect(page.locator("#toasts")).to_contain_text("The disk is full")
    other_goes_on(desk, other, 2)
    expect(folder).to_have_value("D:/Счета")


def test_what_the_app_refuses_stays_and_the_window_waits_for_the_answer(desk):
    """A field is kept as it is left, also by the press that closes the window: what the app takes is no question, what it
    refuses is still only typed."""
    row = action(desk)
    page, box, asked = desk.page, window(desk, row), desk.page.locator(".settings-confirm")
    command = box.locator("#shown-command")
    cross = box.locator('[data-action="close-modal"]')
    command.fill("счёт")
    cross.click()
    expect(box).to_have_count(0)
    assert until(desk, lambda: desk.hub.find(row["id"])["command"] == "счёт")
    box = window(desk, row)
    command.fill("счёт за месяц")
    box.locator("#shown-folder").click()
    expect(page.locator("#toasts")).to_contain_text("Такое имя занято или не подходит")
    expect(command).to_have_value("счёт за месяц")  # to be put right, not typed anew
    for leave in (cross.click, lambda: page.mouse.click(4, 400)):
        leave()
        asked.locator('[data-confirm="no"]').click()
        expect(command).to_have_value("счёт за месяц")
    cross.click()
    asked.locator('[data-confirm="yes"]').click()
    expect(box).to_have_count(0)
    # Its steps looked at and nothing changed: nothing to ask about.
    window(desk, row).locator('[data-action="shown-edit"]').click()
    expect(box.locator("#shown-name")).to_be_visible()
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    expect(asked).to_have_count(0)


def test_what_is_said_at_the_start_waits_while_another_action_is_looked_at(desk):
    steps = [dict(step) for step in action(desk)["steps"]]
    row = desk.hub.rows[0]
    steps[1]["value"] = {"kind": "given", "name": "почта", "text": "maria@example.com"}
    desk.hub.save({**row, "steps": steps})
    other = action(desk, name="Второе")
    box = window(desk, row)
    box.locator("#shown-give-0").press_sequentially("x")
    typed = box.locator("#shown-give-0").input_value()
    box.locator(f'.shown-list [data-id="{other["id"]}"]').click()
    expect(box.locator(".shown-title")).to_have_text("Второе")
    box.locator(f'.shown-list [data-id="{row["id"]}"]').click()
    expect(box.locator("#shown-give-0")).to_have_value(typed)


def test_how_many_wait_for_an_answer_is_seen_with_the_window_closed(desk):
    row, other = action(desk), action(desk, name="Второе")
    page = desk.page
    mark, chat = page.locator("#shown-link .watch-mark"), page.locator(f'.session-row[data-id="{page.evaluate("window.__fixture.session.id")}"]')
    expect(mark).to_be_hidden()
    first, second = Waiting(desk, row, question()), Waiting(desk, other, question("q2"))
    first.chat, second.chat = page.evaluate("window.__fixture.session.id"), "elsewhere"
    desk.tell()
    expect(mark).to_be_visible()
    expect(mark).to_have_text("22 действия ждут ответа")
    expect(chat.locator(".row-state")).to_have_attribute("title", "Ждёт ответа")
    # Answered: both go.
    first.asks = None
    desk.tell()
    expect(mark).to_have_text("11 действие ждёт ответа")
    expect(chat.locator(".row-state")).to_have_count(0)
    second.asks = None
    desk.tell()
    expect(mark).to_be_hidden()


def test_earlier_runs_say_what_nobody_saw(desk):
    row = action(desk)
    blank = {"at": "2026-12-24T10:00:00", "by": "schedule", "seconds": 0, "step": 0, "files": [], "places": [], "note": ""}
    desk.hub.find(row["id"])["runs"] = [{**blank, "state": "cut", "step": 3}, {**blank, "state": "missed"}, {**blank, "state": "failed", "note": "shownNoBrowser"}, {**blank, "state": "stopped"}]
    desk.tell()
    runs = window(desk, row).locator(".shown-runs li span")
    expect(runs).to_have_text(["Приложение закрыли на шаге 3. Сделано ли дальше, неизвестно.", "Пропустил: в это время приложение было закрыто.",
                               "Не запустилось. Включи браузер для агента: «Настройки → Браузер».", "Остановлено до первого шага."])


def test_a_chat_is_deleted_with_a_word_about_the_action_in_it(desk):
    row, other = action(desk), action(desk, name="Второе")
    page = desk.page
    chat = page.evaluate("window.__fixture.session.id")
    Waiting(desk, row, question()).chat = chat
    desk.tell()
    page.locator(f'.session-row[data-id="{chat}"]').click(button="right")
    page.locator('[data-action="session-delete"]').click()
    asks = page.locator("[role=alertdialog], .ask-modal, .modal").last
    expect(asks).to_contain_text("Остановится и то, что сейчас идёт в «Действиях»: «Счёт за прошлый месяц».")
    page.keyboard.press("Escape")
    expect(page.locator(f'.session-row[data-id="{chat}"]')).to_be_visible()
    # Several at once.
    page.locator(f'.session-row[data-id="{chat}"]').click(modifiers=["Control"])
    page.locator('[data-action="bulk-trash"]').click()
    expect(page.locator(".modal").last).to_contain_text("«Счёт за прошлый месяц»")
    page.keyboard.press("Escape")
    desk.hub.runs.clear()
    desk.tell()
    page.locator('[data-action="bulk-trash"]').click()
    expect(page.locator(".modal").last).to_contain_text("в корзину")
    expect(page.locator(".modal").last).not_to_contain_text("Остановится")


def test_it_can_be_stopped_whatever_it_asks(desk):
    row = action(desk)
    run = Waiting(desk, row, question())
    desk.tell()
    page, box = desk.page, window(desk, row)
    stop = box.get_by_role("button", name="Остановить", exact=True)
    expect(stop).to_have_count(1)
    stop.click()
    assert until(desk, lambda: run.said == ["stopped"])
    # A question with answers to choose from has one such button too, in the same place.
    words = desk.bridge.settings.text
    run.asks = run.question = question("q2", secret=None, options=[words("shownYes"), words("shownStop")])
    desk.tell()
    expect(box.locator(".shown-options .btn")).to_have_text([words("shownYes")])
    expect(stop).to_have_count(1)
    expect(box.locator(".shown-head").get_by_role("button", name="Остановить")).to_be_visible()
    page.keyboard.press("Escape")
    # And in the chat.
    page.locator('[data-action="session"]').first.click()
    ask = """(more) => { const s = window.__fixture.session; s.question = { kind: 'text', message: 'Нужен пароль', shown: more.shown, shown_name: 'Счёт', ...more }; window.__fixture.emit(); }"""
    page.evaluate(ask, {"id": "q3", "shown": row["id"], "secret": "password"})
    card = page.locator("#question")
    expect(card.locator("#question-answer")).to_be_visible()
    card.get_by_role("button", name="Остановить", exact=True).click()
    assert until(desk, lambda: run.said == ["stopped", "stopped"])
    page.evaluate(ask, {"id": "q4", "shown": row["id"], "options": [words("shownYes"), words("shownStop")]})
    expect(card.get_by_role("button", name="Остановить")).to_have_count(1)
    page.evaluate(ask, {"id": "q5", "shown": None})  # the agent's own question: stopping it is the message field's button
    expect(card.locator("#question-answer")).to_be_visible()
    expect(card.get_by_role("button", name="Остановить")).to_have_count(0)


def test_a_second_start_is_refused_in_words(desk):
    row = action(desk, command="раз")
    Waiting(desk, row)
    desk.bridge.processes[desk.session["id"]] = object()
    page = desk.page
    page.locator('[data-action="session"]').first.click()
    page.locator("#prompt").fill("/раз")
    page.locator("#send-button").click()
    expect(page.locator("#toasts")).to_contain_text("Это действие уже идёт")
    desk.bridge.processes.clear()
