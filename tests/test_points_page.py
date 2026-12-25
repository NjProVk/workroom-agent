"""Pointing at places of a page in the app's browser panel (sim_gui/frontend/point_mode.js, points.js): the marks, the
keys, one message with all of them, and how the places look after the turn. The site is tests/point_site.py."""
from __future__ import annotations

import json

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from point_site import HOME, MENU, open_site  # noqa: E402
from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402

LAYER = ".point-layer"


def side(page):  # noqa: F811
    """The chat with the browser at its side."""
    open_site(page)
    setting(page, point_edit=True)
    page.locator('[data-action="session"]').first.click()
    page.locator('[data-action="toggle-details"]').first.click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    expect(page.locator(".browser-image")).to_be_visible()


def large(page):  # noqa: F811
    """The browser in a tab of its own."""
    side(page)
    page.locator('[data-browser="open-page"]').click()
    expect(page.locator("#browser-tab-content .browser-image")).to_be_visible()


def spot(page, selector, view=""):  # noqa: F811
    """Where the middle of the site's element is on the picture, from the layer's corner."""
    x, y = page.evaluate("""(selector) => { const frame = [...document.querySelectorAll('iframe')].find((one) => one.style.left === '-9000px');
      const { x, y, width, height } = frame.contentDocument.querySelector(selector).getBoundingClientRect();
      return [(x + width / 2) / frame.clientWidth, (y + height / 2) / frame.clientHeight]; }""", selector)
    box = page.locator(view + " " + LAYER).bounding_box()
    return {"x": x * box["width"], "y": y * box["height"]}


def point(page, selector, view="", **how):  # noqa: F811
    page.locator(view + " " + LAYER).click(position=spot(page, selector, view), **how)


def typed(page, words):  # noqa: F811
    """Into a mark's field, once it is there: letters no key of this keyboard has come as text, with no key pressed, and a page has nothing to hold them by."""
    expect(page.locator(".point-editor textarea")).to_be_focused()
    page.keyboard.type(words)


def sent(page):  # noqa: F811
    return wait_call(page, "send", lambda args: args.get("points"))


def test_the_button_is_there_from_the_start_and_can_be_put_away(page):  # noqa: F811
    from sim_gui.services.settings import DEFAULTS
    assert DEFAULTS["point_edit"] is True
    side(page)
    toggle = page.locator(".point-toggle")
    expect(toggle).to_be_visible()
    expect(toggle).to_have_attribute("aria-pressed", "false")
    setting(page, point_edit=False)
    expect(toggle).to_be_hidden()
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="browser"]').click()
    expect(page.locator("#settings-main")).to_contain_text("Ткни и поправь")
    page.locator('[data-setting="point_edit"]').check()
    page.locator('[data-action="save-settings"]').click()
    assert wait_call(page, "save_settings", lambda args: "point_edit" in args)["point_edit"] is True


def test_a_place_is_named_marked_and_told_about(page):  # noqa: F811
    side(page)
    page.locator(".point-toggle").click()
    expect(page.locator(".point-count")).to_contain_text("Щёлкни по тому")
    page.locator(LAYER).hover(position=spot(page, ".cta"))
    expect(page.locator(".point-hover bdi")).to_have_text("кнопка «Заказать»")
    point(page, ".cta")
    field = page.locator(".point-editor textarea")
    expect(field).to_be_focused()
    expect(page.locator(".point-title")).to_have_text("1кнопка «Заказать»")
    # The quick words begin the sentence and join it.
    page.locator('[data-word="pointWordColor"]').click()
    page.keyboard.type("зелёный")
    page.locator('[data-word="pointWordMove"]').click()
    expect(field).to_have_value("Другой цвет зелёный, сдвинуть ")
    field.fill("Крупнее")
    page.keyboard.press("Shift+Enter")
    page.keyboard.type("и зелёная")
    page.keyboard.press("Enter")
    expect(page.locator(".point-editor")).to_have_count(0)
    chip = page.locator("#attachments .point-chip")
    expect(chip).to_have_count(1)
    expect(chip).to_contain_text("кнопка «Заказать»")
    # Its number stands outside of it, over none of its letters, and not over the words beside it.
    number, box = page.locator(".point-mark .point-number").bounding_box(), page.locator(".point-mark").bounding_box()
    assert number["x"] + number["width"] <= box["x"] or number["x"] >= box["x"] + box["width"]
    at = page.locator(".point-mark").get_attribute("data-at")
    assert at in {"start", "end"}
    # The mark lies on the button, and a click on its number opens it again.
    mark, layer = page.locator(".point-mark").bounding_box(), page.locator(LAYER).bounding_box()
    middle = spot(page, ".cta")
    assert abs(mark["x"] + mark["width"] / 2 - layer["x"] - middle["x"]) < 2 and abs(mark["y"] + mark["height"] / 2 - layer["y"] - middle["y"]) < 2
    page.locator(".point-mark .point-number").click()
    expect(field).to_have_value("Крупнее\nи зелёная")
    # Esc leaves what was written and takes away a mark nothing was said about.
    page.keyboard.press("Escape")
    expect(chip).to_have_count(1)
    point(page, "h1")
    expect(page.locator(".point-mark")).to_have_count(2)
    page.keyboard.press("Escape")
    expect(page.locator(".point-mark")).to_have_count(1)
    assert not [row for row in page.evaluate("window.pointSite.asked") if row[0] in {"click", "press"}]  # the site was not touched


def test_what_is_typed_before_the_field_is_there_is_not_lost(page):  # noqa: F811
    side(page)
    page.locator(".point-toggle").click()
    page.evaluate("""() => { const answer = window.__fixtureReply;
      window.__fixtureReply = (method, args) => ({ ...answer(method, args), ...(args.action === 'point_look' ? { delay: 700 } : {}) }); }""")
    point(page, ".cta")
    page.keyboard.type("Make")
    expect(page.locator(".point-editor")).to_have_count(0)
    expect(page.locator(".point-editor textarea")).to_have_value("Make")
    page.keyboard.type(" it green")
    page.keyboard.press("Enter")
    expect(page.locator("#attachments .point-chip")).to_contain_text("Make it green")


def test_an_arrow_pressed_before_the_answer_is_not_lost(page):  # noqa: F811
    side(page)
    page.locator(".point-toggle").click()
    expect(page.locator(LAYER)).to_be_visible()
    page.evaluate("""() => { const answer = window.__fixtureReply;
      window.__fixtureReply = (method, args) => ({ ...answer(method, args), ...(['point_look', 'point_step'].includes(args.action) ? { delay: 400 } : {}) }); }""")
    page.locator(LAYER).focus()
    page.locator(LAYER).hover(position=spot(page, "#cards .card:nth-child(2) h3"))
    page.keyboard.press("ArrowUp")
    expect(page.locator(".point-hover bdi")).to_have_text("блок «Флэт уайт»")
    # Held down, it goes at the pace of the answers and stops with the key.
    steps = "window.pointSite.asked.filter(([action]) => action === 'point_step').length"
    for _ in range(6):
        page.keyboard.down("ArrowRight")
    page.keyboard.up("ArrowRight")
    expect(page.locator(".point-hover bdi")).to_have_text("блок «Фильтр»")
    page.wait_for_timeout(500)
    assert page.evaluate(steps) == 2
    # Enter is about what the arrows lead to, and what is typed next is for the field it opens.
    page.keyboard.press("ArrowUp")
    page.keyboard.press("Enter")
    page.keyboard.type("Wider")
    expect(page.locator(".point-editor textarea")).to_have_value("Wider")
    expect(page.locator(".point-title")).to_have_text("1раздел «Эспрессо»")


def test_the_keyboard_alone_is_enough(page):  # noqa: F811
    side(page)
    page.locator(".point-toggle").focus()
    page.keyboard.press("Enter")
    layer, name = page.locator(LAYER), page.locator(".point-hover bdi")
    expect(layer).to_be_focused()
    layer.hover(position=spot(page, "#cards .card:nth-child(2) h3"))
    expect(name).to_have_text("заголовок «Флэт уайт»")
    page.keyboard.press("ArrowUp")
    expect(name).to_have_text("блок «Флэт уайт»")
    page.keyboard.press("ArrowRight")
    expect(name).to_have_text("блок «Фильтр»")
    expect(page.locator(LAYER + " [role=status]")).to_have_text("блок «Фильтр»")
    page.keyboard.press("ArrowUp")
    expect(name).to_have_text("раздел «Эспрессо»")
    page.keyboard.press("ArrowDown")  # back to where it came from
    expect(name).to_have_text("блок «Фильтр»")
    page.keyboard.press("Enter")
    typed(page, "Убрать")
    page.keyboard.press("Enter")
    expect(layer).to_be_focused()
    expect(page.locator("#attachments .point-chip")).to_contain_text("блок «Фильтр»")
    page.keyboard.press("Escape")
    expect(page.locator(".point-toggle")).to_have_attribute("aria-pressed", "false")
    expect(page.locator(".point-toggle")).to_be_focused()
    expect(page.locator(".point-mark")).to_have_count(1)  # the mark stays


def test_marks_on_two_pages_go_as_one_message(page):  # noqa: F811
    side(page)
    page.locator(".point-toggle").click()
    point(page, ".cta")
    typed(page, "Зелёная")
    point(page, "#cards .card:nth-child(1)")  # a click elsewhere keeps what was written
    typed(page, "Сделай одинаковыми")
    point(page, "#cards .card:nth-child(3)", modifiers=["Shift"])
    expect(page.locator(".point-title")).to_contain_text("и ещё 1")
    expect(page.locator(".point-mark")).to_have_count(3)
    page.keyboard.press("Enter")
    # With Ctrl the site itself is clicked: another page, where the marks of the first are only told of.
    point(page, "nav a", modifiers=["Control"])
    expect(page.locator(".point-others button")).to_have_text("ещё 2 на /")
    expect(page.locator(".point-mark")).to_have_count(0)
    point(page, "h1")
    typed(page, "Другое слово")
    page.keyboard.press("Enter")
    expect(page.locator(".point-count")).to_have_text("3 правки на 2 страницах")
    # A mark at the message field leads to its page and opens there.
    page.locator("#attachments .point-open").first.click()
    expect(page.locator(".point-editor textarea")).to_have_value("Зелёная")
    assert page.evaluate("window.pointSite.url()") == HOME
    page.keyboard.press("Enter")
    # With the browser closed it says why nothing opens.
    page.evaluate("() => { window.__fixture.session.browser_connected = false; window.__fixture.emit(); }")
    page.locator("#attachments .point-open").first.click()
    expect(page.locator("#toasts")).to_contain_text("Браузер закрыт")
    page.evaluate("() => { window.__fixture.session.browser_connected = true; window.__fixture.emit(); }")
    page.locator('#attachments [data-action="point-remove"]').nth(1).click()
    expect(page.locator("#attachments .point-chip")).to_have_count(2)
    page.locator("#prompt").fill("Всё в одном стиле")
    page.locator("#send-button").click()
    request = sent(page)
    assert request["text"] == "Всё в одном стиле" and [(mark["note"], mark["url"]) for mark in request["points"]] == [("Зелёная", HOME), ("Другое слово", MENU)]
    [item] = request["points"][0]["items"]
    assert item["html"].startswith('<button class="cta">') and item["image"].startswith("data:image/jpeg") and item["label"] == "кнопка «Заказать»"
    expect(page.locator("#attachments .point-chip")).to_have_count(0)
    expect(page.locator(".point-mark")).to_have_count(0)
    expect(page.locator(".point-toggle")).to_have_attribute("aria-pressed", "false")  # sent: the panel shows the page again
    said = page.locator(".message.user .points-sent li")
    expect(said).to_have_count(2)
    expect(said.first).to_contain_text("Зелёная")


def test_the_browsers_own_tab_sends_by_itself(page):  # noqa: F811
    large(page)
    tab = "#browser-tab-content"
    page.locator(f"{tab} .point-toggle").click()
    expect(page.locator(f"{tab} .point-all")).to_be_hidden()
    point(page, ".cta", tab)
    typed(page, "Крупнее")
    page.keyboard.press("Enter")
    general = page.locator(f"{tab} .point-all textarea")
    general.fill("Не трогай цвета")
    expect(page.locator("#prompt")).to_have_value("Не трогай цвета")
    general.press("Enter")
    assert sent(page)["text"] == "Не трогай цвета"
    expect(page.locator("#toasts")).to_contain_text("Правки ушли агенту")
    expect(page.locator(f"{tab} .point-toggle")).to_have_attribute("aria-pressed", "false")
    # Ctrl+Enter in a mark's field sends at once, and no general words are needed.
    page.evaluate("window.__fixture.calls.length = 0")
    page.locator(f"{tab} .point-toggle").click()
    point(page, "h1", tab)
    typed(page, "Короче")
    page.keyboard.press("Control+Enter")
    request = sent(page)
    assert request["text"] == "Поправь то, что я отметил на странице." and request["points"][0]["note"] == "Короче"


def test_marks_belong_to_the_chat_and_come_back_with_a_failed_message(page):  # noqa: F811
    side(page)
    page.locator(".point-toggle").click()
    point(page, ".cta")
    typed(page, "Зелёная")
    page.keyboard.press("Enter")
    page.locator('[data-action="new"]').first.click()
    expect(page.locator("#attachments .point-chip")).to_have_count(0)
    page.locator('[data-action="session"]').first.click()
    expect(page.locator("#attachments .point-chip")).to_have_count(1)
    page.evaluate("window.__fixture.refuseSend = () => 'No model answers'")
    page.locator("#send-button").click()
    expect(page.locator("#toasts")).to_contain_text("No model answers")
    expect(page.locator("#attachments .point-chip")).to_contain_text("Зелёная")
    assert "points" not in json.dumps([call for call in page.evaluate("window.__fixture.calls") if call["method"] == "save_draft"])


def test_while_the_agent_drives_the_page_can_still_be_pointed_at(page):  # noqa: F811
    side(page)
    page.evaluate("() => { window.__fixture.session.status = 'running'; window.__fixture.emit(); }")
    expect(page.locator(".browser-lock")).to_be_visible()
    page.locator(".point-toggle").click()
    expect(page.locator(".browser-lock")).to_be_hidden()
    point(page, ".cta")
    typed(page, "Зелёная")
    page.keyboard.press("Enter")
    point(page, "nav a", modifiers=["Control"])  # not while it is the agent's
    page.locator(LAYER).focus()
    page.keyboard.press("ArrowUp")
    page.wait_for_function("window.pointSite.asked.some(([action]) => action === 'point_step')")
    asked = page.evaluate("window.pointSite.asked")
    assert not [row for row in asked if row[0] == "click"] and [row[1]["still"] for row in asked if row[0] == "point_step"] == [True]
    expect(page.locator("#attachments .point-chip")).to_have_count(1)


AFTER = """(marks) => { const s = window.__fixture.session; s.messages.push({ id: 'fixed', role: 'assistant', complete: true,
  blocks: [{ type: 'content', text: 'Готово.' }], turn_files: [{ path: 'F:/work/atlas/look.css', backup: 'x' }], points_after: marks }); window.__fixture.emit(); }"""
PIXEL = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AN//Z"


def test_how_the_places_were_and_how_they_are(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    row = lambda state, after: {"label": "кнопка «Заказать»", "before": PIXEL, "after": after, "state": state}  # noqa: E731
    page.evaluate(AFTER, [{"message": "m", "number": 1, "note": "Зелёная", "items": [row("changed", PIXEL)]},
                          {"message": "m", "number": 2, "note": "", "items": [row("same", PIXEL), row("missing", ""), row("closed", "")]}])
    card = page.locator(".points-after")
    expect(card.locator("li")).to_have_count(2)
    expect(card.locator("li").first.locator("img")).to_have_count(2)
    expect(card.locator("li").first.locator(".point-same")).to_have_count(0)
    second = card.locator("li").nth(1)
    expect(second.locator(".point-same")).to_have_text("На вид ничего не изменилось")
    expect(second).to_contain_text("Этого места на странице больше не видно")
    expect(second).to_contain_text("Страница не открыта")
    back = card.locator('[data-action="turn-revert"]')
    expect(back).to_have_text("Вернуть как было")
    back.click()  # asked twice, as everywhere
    expect(back).to_have_text("Точно откатить? Нажми ещё раз")
    back.click()
    assert wait_call(page, "turn_revert", lambda args: True)["message_id"] == "fixed"


def test_a_narrow_panel_and_a_page_from_right_to_left(page):  # noqa: F811
    open_site(page, "ar")
    setting(page, point_edit=True, language="ar")
    page.set_viewport_size({"width": 720, "height": 800})
    page.locator('[data-action="session"]').first.click()
    page.locator('[data-action="toggle-details"]').first.click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    page.locator(".point-toggle").click()
    point(page, ".cta")
    panel, editor = page.locator(".browser-viewport").bounding_box(), page.locator(".point-editor").bounding_box()
    assert panel["x"] <= editor["x"] and editor["x"] + editor["width"] <= panel["x"] + panel["width"] + 1
    assert panel["y"] <= editor["y"] and editor["y"] + editor["height"] <= panel["y"] + panel["height"] + 1
    # The mark lies over the element: a picture of a page is not turned round.
    mark, layer, middle = page.locator(".point-mark").bounding_box(), page.locator(LAYER).bounding_box(), spot(page, ".cta")
    assert abs(mark["x"] + mark["width"] / 2 - layer["x"] - middle["x"]) < 2
    assert page.evaluate("getComputedStyle(document.querySelector('.point-editor')).direction") == "rtl"


def test_the_agent_asks_to_be_shown_a_place(page):  # noqa: F811
    open_site(page)
    setting(page, point_edit=True)
    page.locator('[data-action="session"]').first.click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'waiting';
      s.question = { id: 'q1', kind: 'text', message: 'Какую кнопку сделать зелёной?', on_page: true }; window.__fixture.emit(); }""")
    page.locator('#question [data-action="point-show"]').click()
    tab = "#browser-tab-content"
    expect(page.locator(f"{tab} .point-question")).to_have_text("Какую кнопку сделать зелёной?")
    expect(page.locator(f"{tab} {LAYER}")).to_be_focused()
    point(page, ".cta", tab)
    typed(page, "")
    page.keyboard.press("Control+Enter")
    answer = wait_call(page, "answer", lambda args: args.get("points"))
    assert (answer["question_id"], answer["value"]) == ("q1", "Вот здесь.") and answer["points"][0]["items"][0]["name"] == "Заказать"
    assert not [call for call in page.evaluate("window.__fixture.calls") if call["method"] == "send"]
    expect(page.locator(f"{tab} .point-mark")).to_have_count(0)
    # Without the switch it is a question for words.
    setting(page, point_edit=False)
    page.locator('#code-tab').click()
    page.evaluate("() => { const s = window.__fixture.session; s.question = { ...s.question, id: 'q2' }; window.__fixture.emit(); }")
    expect(page.locator("#question")).to_have_attribute("data-id", "q2")
    expect(page.locator('#question [data-action="point-show"]')).to_have_count(0)
