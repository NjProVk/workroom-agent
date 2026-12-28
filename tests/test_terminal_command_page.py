"""Settings -> About: the command workroom is added to the user's terminals and taken away again."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_connection_page import calls, open_tab  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def test_the_command_is_added_and_taken_away_and_the_focus_stays(page):  # noqa: F811
    open_tab(page, "about")
    block = page.locator("#terminal-command")
    expect(block).to_contain_text("Те же чаты в терминале. Открой его в папке проекта и набери workroom.")
    button = block.locator('[data-action="terminal-command"]')
    expect(button).to_have_text("Добавить в терминал")
    button.focus()
    page.keyboard.press("Enter")
    expect(block.get_by_role("status")).to_have_text("Добавлена: работает в любом новом терминале")
    expect(button).to_have_text("Убрать из терминала")
    expect(button).to_be_focused()
    page.keyboard.press("Enter")
    expect(button).to_have_text("Добавить в терминал")
    expect(block.get_by_role("status")).to_have_text("")
    assert [call["what"] for call in calls(page, "terminal_command")] == ["state", "add", "remove"]
    # Nothing of the settings themselves has changed: closing them asks nothing.
    page.keyboard.press("Escape")
    expect(page.locator(".settings-modal")).to_have_count(0)


def test_what_is_left_to_type_is_shown_whole_and_can_be_copied(page):  # noqa: F811
    line = "echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> ~/.zshrc"
    page.evaluate("(line) => { window.__fixtureCommand = { can: true, on: true, other: '', line }; }", line)
    open_tab(page, "about")
    block = page.locator("#terminal-command")
    expect(block.locator(".terminal-command-line code")).to_have_text(line)
    expect(block).to_contain_text("Терминал ещё не ищет программы в ~/.local/bin")
    block.locator('[data-action="terminal-command-copy"]').click()
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'copy')")
    assert calls(page, "copy") == [{"text": line}]


def test_another_program_by_the_name_is_told_of(page):  # noqa: F811
    page.evaluate(r"() => { window.__fixtureCommand = { can: true, on: true, other: 'C:\\$& tools\\workroom.cmd', line: '' }; }")
    open_tab(page, "about")
    expect(page.locator("#terminal-command")).to_contain_text(r"Терминал первой находит другую программу с этим именем: C:\$& tools\workroom.cmd")


def test_the_search_in_settings_finds_it_and_a_copy_without_the_program_has_no_button(page):  # noqa: F811
    page.locator('[data-action="settings"]').first.click()
    for words in ("команда workroom", "терминал"):
        page.locator("#settings-search").fill(words)
        expect(page.locator('.settings-hit[data-tab="about"]')).to_be_visible()
    page.locator('.settings-hit[data-tab="about"]').click()
    expect(page.locator("#terminal-command strong")).to_have_text("Команда workroom для терминала")
    setting(page, has_terminal_command=False)
    page.locator("#settings-tab-about").click()
    expect(page.locator("#settings-main")).to_contain_text("Версия")
    expect(page.locator("#terminal-command")).to_have_count(0)
