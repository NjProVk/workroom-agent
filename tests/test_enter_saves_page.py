"""Enter in a field of one line does what the main button beside it does: in the small windows (a chat's name, a workspace)
and in the forms of Settings (a command, a prompt, a webhook, a proxy). In a text of several lines it is a new line."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_secrets_page import filled as a_secret  # noqa: E402


def last(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((call) => call.method === method).at(-1)?.args ?? null", method)


def rename(page):  # noqa: F811
    page.locator('.session-row').first.click(button="right")
    page.locator('#popover [data-action="session-edit"]').click()
    expect(page.locator("#session-name")).to_be_focused()


def test_a_chat_is_renamed_with_enter(page):  # noqa: F811
    rename(page)
    # The field is called what it holds; "Rename" is the window's own name.
    expect(page.locator('label[for="session-name"]')).to_have_text("Название")
    expect(page.locator("#window-title")).to_have_text("Переименовать")
    page.locator("#session-name").fill("Поиск по проекту")
    page.keyboard.press("Enter")
    expect(page.locator(".compact-modal")).to_have_count(0)
    asked = last(page, "session_action")
    assert asked["action"] == "rename" and asked["title"] == "Поиск по проекту"
    # Its description is a text of several lines: Enter is a new line there.
    rename(page)
    page.locator("#session-description").fill("Первая")
    page.keyboard.press("Enter")
    page.keyboard.type("вторая")
    expect(page.locator("#session-description")).to_have_value("Первая\nвторая")
    expect(page.locator(".compact-modal")).to_be_visible()


def test_a_workspace_is_saved_with_enter_and_a_letter_being_composed_is_not_the_end(page):  # noqa: F811
    page.locator('[data-action="workspace-edit"]').first.click()
    name = page.locator("#workspace-name")
    page.locator('[data-action="workspace-add-folder"]').click()
    expect(page.locator(".compact-modal .folder-row")).to_have_count(1)
    name.fill("Магазин")
    # Japanese, Chinese and Korean are typed with Enter that ends a word, not the form.
    name.evaluate("(node) => node.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, isComposing: true }))")
    assert last(page, "workspace") is None
    page.keyboard.press("Enter")
    expect(page.locator(".compact-modal")).to_have_count(0)
    asked = last(page, "workspace")
    assert asked["action"] == "save" and asked["name"] == "Магазин"


@pytest.mark.parametrize("tab, opener, field, value, button", [
    ("commands", '[data-action="command-new"]', "#command-name", "report", "command-done"),
    ("prompts", '[data-action="prompt-new"]', "#prompt-name", "Кратко", "prompt-done"),
    ("proxies", '[data-action="proxy-add"]', "#proxy-paste", "http://127.0.0.1:8080", "proxy-save"),
    ("webhooks", '[data-action="webhook-add"]', "#hook-name", "Сборка", "webhook-save"),
    ("servers", '[data-action="server-new"]', "#server-name", "Быстрый", "server-done"),
    ("mcp", "#mcp-config-editor > summary", "#mcp-name", "github", "mcp-save"),
    ("notifications", '[data-action="channel-add"]', "#channel-name", "Рабочий чат", "channel-save"),
    ("locks", '[data-action="secret-edit"]', ".secret-row.editing #secret-name", "пароль склада", "secret-save")])
def test_a_form_of_settings_is_done_with_enter(page, tab, opener, field, value, button):  # noqa: F811
    if tab == "locks":
        a_secret(page)
    page.keyboard.press("Control+Comma")
    page.locator(f'[data-action="settings-tab"][data-tab="{tab}"]').click()
    if tab == "locks":
        page.locator("#locks-tab-secrets").click()
    page.locator(opener).first.click()
    page.locator(field).fill(value)
    # What its button does, once: the form is done, or it says what is still missing.
    page.evaluate("() => { window.pressed = []; document.addEventListener('click', (event) => window.pressed.push(event.target.closest('[data-action]')?.dataset.action), true); }")
    page.locator(field).press("Enter")
    assert page.evaluate("window.pressed") == [button]
    expect(page.locator(".settings-modal")).to_be_visible()


def test_enter_in_the_search_keeps_its_own_meaning(page):  # noqa: F811
    page.keyboard.press("Control+Comma")
    page.locator("#settings-search").fill("размер текста")
    page.keyboard.press("Enter")
    expect(page.locator("#settings-search")).to_have_value("")
    expect(page.locator(".setting-flash")).to_contain_text("Размер текста")
