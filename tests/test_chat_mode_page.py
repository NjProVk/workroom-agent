"""The composer's Mode menu chooses for the open chat: another chat keeps what it had, Settings stay as
they are, and a chat not made yet takes the choice with its first message."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((c) => c.method === method).map((c) => c.args)", method)


def open_chat(page, identifier):  # noqa: F811
    page.locator(f'.session-row[data-id="{identifier}"]').click()
    expect(page.locator('.session-row.active')).to_have_attribute("data-id", identifier)


def menu(page):  # noqa: F811
    page.locator('#mode-button').click()
    return page.locator('#popover .mode-menu')


def test_the_mode_menu_chooses_for_the_open_chat_only(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture;
      f.sessions.push({ id: 'docs', title: 'Документация', project: 'F:/work/atlas', status: 'idle', created: new Date().toISOString(),
        updated: new Date().toISOString(), messages: [{ id: 'd1', role: 'user', text: 'Write the docs', attachments: [] }],
        options: {}, stats: {}, subagents: {} });
      f.send('session_summary', f.sessions.at(-1)); }""")
    open_chat(page, "fixture-session")
    mode = menu(page)
    mode.locator('[data-action="toggle-planning"]').click()
    expect(mode.locator('[data-action="toggle-planning"]')).to_have_attribute('aria-checked', 'false')
    mode.locator('[data-action="prompt-menu"]').click()
    role = page.locator('#popover [data-action="prompt-role"]').nth(1)
    chosen, name = role.get_attribute("data-id"), role.locator('span').first.evaluate("node => node.firstChild.textContent")
    role.click()
    assert calls(page, "chat_mode") == [{"id": "fixture-session", "mode": {"planning_enabled": False}},
                                        {"id": "fixture-session", "mode": {"active_system_prompt": chosen}}]
    assert page.evaluate("window.__fixture.settings.planning_enabled") is not False
    assert not page.evaluate("window.__fixture.settings.active_system_prompt")
    # The other chat has the plan and no prompt, as Settings say.
    open_chat(page, "docs")
    mode = menu(page)
    expect(mode.locator('[data-action="toggle-planning"]')).to_have_attribute('aria-checked', 'true')
    expect(mode.locator('[data-action="prompt-menu"] small')).to_have_text("Без системного промпта")
    page.keyboard.press("Escape")
    page.locator('#prompt').fill("Напиши раздел")
    page.locator('#prompt').press("Enter")
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'send' && c.args.id === 'docs')")
    assert calls(page, "send")[-1]["system_prompt"] == ""
    # Back in the first one, its own choice is there.
    open_chat(page, "fixture-session")
    mode = menu(page)
    expect(mode.locator('[data-action="toggle-planning"]')).to_have_attribute('aria-checked', 'false')
    expect(mode.locator('[data-action="prompt-menu"] small')).to_have_text(name)


def test_a_new_chat_takes_its_mode_with_its_first_message(page):  # noqa: F811
    page.locator('[data-action="new"]').first.click()
    mode = menu(page)
    mode.locator('[data-action="toggle-planning"]').click()
    expect(mode.locator('[data-action="toggle-planning"]')).to_have_attribute('aria-checked', 'false')
    assert calls(page, "chat_mode") == [] and page.evaluate("window.__fixture.settings.planning_enabled") is not False
    page.keyboard.press("Escape")
    page.locator('#prompt').fill("Новый чат")
    page.locator('#prompt').press("Enter")
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'send')")
    assert calls(page, "send")[-1]["mode"] == {"planning_enabled": False}


def test_settings_say_what_a_new_chat_starts_with(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    page.locator('[data-setting="planning_enabled"]').uncheck()
    page.locator('[data-action="settings-tab"][data-tab="prompts"]').click()
    default = page.locator('[data-setting="active_system_prompt"]')
    expect(default.locator('option').first).to_have_text("Без системного промпта")
    chosen = default.locator('option').nth(1).get_attribute("value")
    default.select_option(chosen)
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.modal')).to_have_count(0)
    saved = calls(page, "save_settings")[-1]
    assert saved["planning_enabled"] is False and saved["active_system_prompt"] == chosen
    # A new chat starts so; the Mode menu changes it for that chat only.
    page.locator('[data-action="new"]').first.click()
    mode = menu(page)
    expect(mode.locator('[data-action="toggle-planning"]')).to_have_attribute('aria-checked', 'false')
    expect(mode.locator('[data-action="prompt-menu"] small')).not_to_have_text("Без системного промпта")
