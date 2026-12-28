"""Ctrl+Enter sends a message, and finishes a form with a text of several lines, whichever key was chosen for sending."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_connection_page import calls, open_tab  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_own_keys_page import chats  # noqa: E402
from test_subagent_messages import open_subagent  # noqa: E402


def sent(page):  # noqa: F811
    return [call["text"] for call in calls(page, "send")]


def write(page, text, keys):  # noqa: F811
    prompt = page.locator("#prompt")
    prompt.fill(text)
    prompt.press(keys)
    return prompt


@pytest.mark.parametrize("keys", ["Enter", "Control+Enter", "NumpadEnter", "Control+NumpadEnter"])
def test_these_keys_send_a_message(page, keys):  # noqa: F811
    prompt = write(page, "Посчитай заказы", keys)
    expect(prompt).to_have_value("")
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'send')")
    assert sent(page) == ["Посчитай заказы"]


def test_shift_enter_still_begins_a_line(page):  # noqa: F811
    write(page, "Первая", "Shift+Enter")
    page.keyboard.type("вторая")
    expect(page.locator("#prompt")).to_have_value("Первая\nвторая")
    assert not sent(page)


def test_it_sends_with_another_key_chosen_too(page):  # noqa: F811
    setting(page, shortcuts={"send": "Shift+Enter"})
    prompt = write(page, "Строка", "Enter")
    expect(prompt).to_have_value("Строка\n")
    prompt.press("Control+Enter")
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'send')")
    assert len(sent(page)) == 1


def test_it_does_what_it_was_given_to(page):  # noqa: F811
    setting(page, shortcuts={"sidebar": "Ctrl+Enter"})
    write(page, "Не уходи", "Control+Enter")
    expect(page.locator("body")).to_have_class(__import__("re").compile("sidebar-hidden"))
    expect(page.locator("#prompt")).to_have_value("Не уходи")
    assert not sent(page)


def test_the_page_of_keys_and_the_sheet_name_it(page):  # noqa: F811
    page.keyboard.press("F1")
    expect(page.locator(".modal").last).to_contain_text("Enter / Ctrl+Enter")
    page.keyboard.press("Escape")
    open_tab(page, "shortcuts")
    expect(page.locator("#shortcut-also-send")).to_have_text("или Ctrl+Enter")
    page.locator('[data-shortcut="send"]').click()
    page.keyboard.press("Control+Enter")  # chosen for sending, it is no second key any more
    expect(page.locator("#shortcut-also-send")).to_be_hidden()
    page.locator('[data-action="shortcut-default"][data-key="send"]').click()
    expect(page.locator("#shortcut-also-send")).to_be_visible()


def test_a_changed_message_goes_with_it(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    user = page.locator(".message.user").first
    user.hover()
    user.locator('[data-action="message-edit"]').click()
    field = page.locator("#message-edit-text")
    field.fill("Новый текст\nвторая строка")
    field.press("Enter")
    expect(field).to_be_visible()
    assert not calls(page, "message_edit")
    field.press("Control+Enter")
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'message_edit')")
    call = calls(page, "message_edit")[-1]
    assert call["resend"] is True and call["text"].startswith("Новый текст\nвторая строка")


def test_a_subagent_and_the_chat_beside_hear_it_too(page):  # noqa: F811
    field = open_subagent(page).locator("textarea")
    field.fill("и tests/test_auth.py")
    field.press("Control+Enter")
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'subagent_send')")
    assert calls(page, "subagent_send")[-1]["text"] == "и tests/test_auth.py"


def test_the_chat_beside_sends_with_the_chosen_key(page):  # noqa: F811
    chats(page, "shop", "docs")
    page.locator('.session-row[data-id="docs"]').click(button="right")
    page.locator('#popover [data-action="split-open"]').click()
    setting(page, shortcuts={"send": "Shift+Enter"})
    field = page.locator("#split-prompt")
    field.fill("Добавь раздел")
    field.press("Enter")
    expect(field).to_have_value("Добавь раздел\n")
    field.fill("Добавь раздел о поиске")
    field.press("Control+Enter")
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'send')")
    assert [call["text"] for call in calls(page, "send") if call.get("split")] == ["Добавь раздел о поиске"]


def test_it_finishes_a_form_of_settings(page):  # noqa: F811
    open_tab(page, "commands") if page.locator("#settings-tab-commands").count() else open_tab(page, "prompts")
    page.locator('[data-action="prompt-new"], [data-action="command-new"]').first.click()
    text = page.locator(".prompt-editor textarea").first
    page.locator(".prompt-editor input").first.fill("proba")
    text.fill("Проверь тесты\nи скажи итог")
    text.press("Control+Enter")
    expect(page.locator(".prompt-editor")).to_have_count(0)
    expect(page.locator(".settings-modal")).to_be_visible()  # the form alone, not the whole window
    assert not calls(page, "save_settings")
