"""The page's part of asking about the screen: the key and who looks (Settings -> Keyboard shortcuts), a screenshot
from the menu beside the message field."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_console_stats_page import send, wait_call  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)

DOT = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII="
EYES = {"id": "eyes", "name": "Глаза", "host": "http://127.0.0.1:9090/v1", "model": "eyes-7b", "api_provider": "auto", "access": "none", "has_key": False}


def keys(page, **fixture):  # noqa: F811
    page.evaluate("(values) => Object.assign(window.__fixture, values)", fixture)
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('#settings-nav-tabs [data-tab="shortcuts"]').click()
    field = page.locator("[data-screen-key]")
    expect(field).to_be_visible()
    return field


def test_the_key_stands_first_among_the_keys_and_is_changed_there(page):  # noqa: F811
    preload(page, settings={"screen_key": "Ctrl+Alt+S", "external_agents": [EYES]})
    field = keys(page, heldKeys=["Ctrl+Shift+F9"])
    assert page.locator("#settings-main .own-keys ~ * input, #settings-main .own-keys ~ input").first.get_attribute("id") == "setting-screen_key"  # after the user's own
    # How a key is chosen is said before the first field, not after it.
    assert page.evaluate("document.querySelector('.own-keys ~ .settings-description').compareDocumentPosition(document.querySelector('#setting-screen_key')) & Node.DOCUMENT_POSITION_FOLLOWING")
    expect(page.locator(".own-keys ~ .settings-description").first).to_contain_text("нажми новое сочетание")
    expect(field).to_have_value("Ctrl+Alt+S")
    trouble = page.locator("#screen-key-wrong")
    expect(trouble).to_be_empty()
    # Held by another program: said at once, with one that is free; what was there stays.
    field.press("Control+Shift+F9")
    expect(trouble).to_contain_text("Ctrl+Shift+F9 занято другой программой")
    expect(field).to_have_value("Ctrl+Alt+S")
    field.press("Control+Alt+z")
    expect(trouble).to_contain_text("печатает букву «ż»")
    trouble.get_by_role("button", name="Взять Ctrl+Alt+Q").click()
    expect(field).to_have_value("Ctrl+Alt+Q")
    expect(field).to_be_focused()
    expect(page.locator('.screen-key .setting-changed')).to_be_visible()
    # A key of the window's own is not given away, and the window does nothing on it.
    field.press("Control+n")
    expect(trouble).to_contain_text("Новая сессия")
    expect(field).to_have_value("Ctrl+Alt+Q")
    # A chat of its own for each question, or the one that is open.
    where = page.locator("#setting-screen_where")
    expect(where).to_have_value("new")
    where.select_option("open")
    # Who looks when the chat's model does not see.
    page.locator("#setting-screen_model").select_option("eyes")
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: "screen_key" in args)
    assert saved["screen_key"] == "Ctrl+Alt+Q" and saved["screen_model"] == "eyes" and saved["screen_where"] == "open"


def test_the_key_is_turned_off_and_put_back(page):  # noqa: F811
    preload(page, settings={"screen_key": "Ctrl+Alt+S"})
    field = keys(page)
    page.get_by_role("button", name="Выключить").click()
    expect(field).to_have_value("")
    expect(field).to_have_attribute("placeholder", "Выключено")
    expect(page.get_by_role("button", name="Выключить")).to_have_count(0)
    page.locator('.screen-key [data-action="setting-reset"]').click()
    expect(field).to_have_value("Ctrl+Alt+S")


def test_a_key_taken_at_the_start_is_shown_where_it_is_chosen(page):  # noqa: F811
    preload(page, settings={"screen_key": "Ctrl+Alt+S"})
    keys(page, heldKeys=["Ctrl+Alt+S"])
    expect(page.locator("#screen-key-wrong [role=alert]")).to_contain_text("Ctrl+Alt+S занято другой программой")
    # The app says when that changes.
    send(page, "screen", {"key": "Ctrl+Alt+S", "command": "", "error": ""})
    expect(page.locator("#screen-key-wrong")).to_be_empty()


def test_where_the_system_gives_the_keys_there_is_a_command_for_it(page):  # noqa: F811
    preload(page, settings={"screen_key": "Ctrl+Alt+S"})
    page.evaluate("() => { window.__fixture.screenCommand = '\"/usr/bin/python3\" \"/opt/app/main.py\" --screen'; }")
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('#settings-nav-tabs [data-tab="shortcuts"]').click()
    expect(page.locator("#screen-command")).to_have_value('"/usr/bin/python3" "/opt/app/main.py" --screen')
    expect(page.locator("[data-screen-key]")).to_have_count(0)


def test_servers_pictures_go_to_are_named_and_may_be_asked_about_again(page):  # noqa: F811
    preload(page, settings={"screen_key": "", "screen_hosts": ["openrouter.ai:443"]})
    keys(page)
    line = page.locator(".settings-description", has_text="openrouter.ai")
    expect(line).to_contain_text("уходят без вопроса на openrouter.ai")
    line.get_by_role("button", name="Спрашивать снова").click()
    wait_call(page, "screen", lambda args: args["action"] == "forget")
    expect(line).to_have_count(0)


def test_a_screenshot_goes_into_the_message(page):  # noqa: F811
    page.evaluate("(data) => { window.__fixture.screenPicked = { name: 'screen.png', data }; }", DOT)
    page.locator('[data-action="add-menu"]').click()
    rows = page.locator("#popover .menu-item")
    expect(rows).to_have_count(2)
    assert rows.evaluate_all("(nodes) => nodes.map((node) => node.getAttribute('role'))") == ["menuitem"] * 2
    rows.filter(has_text="Снимок экрана").click()
    expect(page.locator("#attachments .image-chip")).to_have_count(1)
    expect(page.locator("#prompt")).to_be_focused()
    expect(page.locator("#popover")).to_have_class("popover hidden")
    # Changed their mind: nothing is added, nothing is said.
    page.evaluate("() => { window.__fixture.screenPicked = null; }")
    page.locator('[data-action="add-menu"]').click()
    page.locator('#popover [data-action="screen-shot"]').click()
    page.wait_for_timeout(200)
    expect(page.locator("#attachments .image-chip")).to_have_count(1)
    expect(page.locator(".toast")).to_have_count(0)


def test_a_chat_that_came_to_nothing_leaves_the_list(page):  # noqa: F811
    first = page.locator(".session-row").first
    chat = page.evaluate("() => window.__fixture.sessions?.[0]?.id") or first.get_attribute("data-id")
    before = page.locator(".session-row").count()
    send(page, "session_gone", chat)
    expect(page.locator(".session-row")).to_have_count(before - 1)


def test_a_question_about_the_screen_has_a_button_to_select_on_it(page):  # noqa: F811
    question = {"id": "q1", "kind": "text", "message": "Какое окно ты имеешь в виду?", "default": None}
    page.locator(".session-row").first.click()
    page.evaluate("(q) => { const f = window.__fixture; f.session.status = 'waiting'; f.session.question = q; f.send('session', f.session); }", question)
    expect(page.locator("#question-answer")).to_be_visible()
    expect(page.locator('[data-action="screen-answer"]')).to_have_count(0)
    page.evaluate("(q) => { const f = window.__fixture; f.session.question = q; f.send('session', f.session); }", {**question, "id": "q2", "on_screen": True})
    expect(page.locator('[data-action="screen-answer"]')).to_be_visible()  # the first question's field is gone with it
    page.locator("#question-answer").fill("Вот это")
    page.get_by_role("button", name="Выделить на экране").click()
    asked = wait_call(page, "screen", lambda args: args["action"] == "answer")
    assert asked["question_id"] == "q2" and asked["value"] == "Вот это" and asked["id"]
