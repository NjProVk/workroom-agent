"""Menus, rows of tabs and choices the way the ARIA patterns have them (sim_gui/frontend/roles.js): what a screen reader is
told, and the keys that go with it. Checked in Chromium by its accessibility tree; no screen reader was heard."""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from test_accessibility import open_chat, tab_to
from test_frontend import page  # noqa: F401 (fixture)

AT = "() => { const n = document.activeElement; return n.dataset.value ?? n.dataset.tab ?? n.dataset.key ?? n.dataset.action ?? n.id; }"
HELPERS = """() => { const s = window.__fixture.session, agent = (id, name) => ({ id, name, status: 'completed', task: 'x', stats: {}, messages: [{ id: 'm' + id, role: 'assistant', complete: true, blocks: [{ type: 'content', text: 'Done by ' + name }] }] });
  s.subagents = { a1: agent('a1', 'Scout'), a2: agent('a2', 'Reviewer') }; window.__fixture.emit(); }"""


@pytest.fixture
def chat(page):  # noqa: F811
    open_chat(page)
    page.at = lambda: page.evaluate(AT)
    return page


def press(page, *keys):  # noqa: F811
    for key in keys:
        page.keyboard.press(key)


# Menus --------------------------------------------------------------------------------------------------------------
def test_a_menu_is_gone_through_by_the_arrows(chat):
    button, menu = chat.locator("#permission-button"), chat.locator("#popover")
    expect(button).to_have_attribute("aria-haspopup", "menu")
    button.focus()
    press(chat, "Enter")
    expect(menu).to_have_attribute("role", "menu")
    assert menu.get_attribute("aria-labelledby") and menu.locator(".menu-label").first.get_attribute("id") == menu.get_attribute("aria-labelledby")
    expect(button).to_have_attribute("aria-expanded", "true")
    items = menu.locator(".menu-item")
    values = items.evaluate_all("(nodes) => nodes.map((node) => node.dataset.value)")
    assert items.evaluate_all("(nodes) => nodes.map((node) => [node.getAttribute('role'), node.tabIndex])") == [["menuitemradio", -1]] * len(values)
    assert [value for value, on in zip(values, items.evaluate_all("(nodes) => nodes.map((node) => node.getAttribute('aria-checked'))")) if on == "true"] == ["default"]
    assert chat.at() == "default"  # the one in use
    at = values.index("default")
    press(chat, "ArrowDown")
    assert chat.at() == values[(at + 1) % len(values)]
    press(chat, "Home")
    assert chat.at() == values[0]
    press(chat, "ArrowUp")
    assert chat.at() == values[-1]
    press(chat, "ArrowDown")
    assert chat.at() == values[0]
    press(chat, "End")
    assert chat.at() == values[-1]
    press(chat, "Escape")
    expect(menu).to_be_hidden()
    expect(button).to_be_focused()
    expect(button).to_have_attribute("aria-expanded", "false")


def test_a_letter_goes_to_the_item_that_begins_with_it(chat):
    menu = chat.locator('#session-topline [data-action="session-menu"]')
    menu.focus()
    press(chat, "Enter")
    words = chat.locator("#popover .menu-item span").all_inner_texts()
    wanted = next(text for text in words[1:] if not words[0].startswith(text[0]))
    typed = lambda letter: chat.evaluate("(key) => document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))", letter)  # noqa: E731
    typed(wanted[0].lower())
    assert chat.evaluate("document.activeElement.textContent.trim()").startswith(wanted[0])
    first = chat.at()
    # A letter nothing begins with leaves the focus where it is.
    typed("0")
    assert chat.at() == first


def test_tab_leaves_a_menu_and_goes_on_from_its_button(chat):
    button = chat.locator("#permission-button")
    button.focus()
    press(chat, "Enter", "Tab")
    expect(chat.locator("#popover")).to_be_hidden()
    expect(chat.locator("#mode-button")).to_be_focused()


def test_with_the_mouse_the_focus_stays_until_an_arrow_is_pressed(chat):
    chat.locator("#permission-button").click()
    expect(chat.locator("#popover")).to_be_visible()
    assert not chat.evaluate("document.querySelector('#popover').contains(document.activeElement)")
    press(chat, "ArrowDown")
    assert chat.at() == "default"
    press(chat, "Escape")
    expect(chat.locator("#permission-button")).to_be_focused()


def test_a_menu_at_a_row_gives_the_focus_back_to_the_row(chat):
    row = chat.locator('.sidebar [data-action="session"]').first
    row.focus()
    press(chat, "Shift+F10")
    menu = chat.locator("#popover")
    expect(menu).to_have_attribute("role", "menu")
    expect(menu.locator(".menu-item").first).to_be_focused()
    expect(menu.locator(".menu-separator").first).to_have_attribute("role", "separator")
    chat.evaluate("window.__fixture.emit()")  # the list is drawn anew under the open menu
    press(chat, "Escape")
    expect(menu).to_be_hidden()
    expect(chat.locator('.sidebar [data-action="session"]').first).to_be_focused()


def test_a_switch_in_a_menu_is_flipped_and_keeps_the_focus(chat):
    button = chat.locator("#mode-button")
    button.focus()
    press(chat, "Enter")
    plan = chat.locator('#popover [data-action="toggle-planning"]')
    expect(plan).to_be_focused()
    expect(plan).to_have_attribute("role", "menuitemcheckbox")
    was = plan.get_attribute("aria-checked")
    press(chat, "Space")
    expect(plan).to_have_attribute("aria-checked", "false" if was == "true" else "true")
    expect(plan).to_be_focused()
    # A list opened in the menu's place begins at what is chosen there, and Esc still leads to the button.
    chat.locator('#popover [data-action="prompt-menu"]').focus()
    press(chat, "Enter")
    expect(chat.locator('#popover [data-action="prompt-role"].selected')).to_be_focused()
    press(chat, "Escape")
    expect(button).to_be_focused()


def test_esc_closes_the_menu_and_not_what_is_behind_it(chat):
    chat.locator('.sidebar [data-action="session"]').first.click(modifiers=["Control"])
    chosen = chat.locator(".session-row.selected")
    expect(chosen).to_have_count(1)
    chat.locator("#permission-button").focus()
    press(chat, "Enter", "Escape")
    expect(chat.locator("#popover")).to_be_hidden()
    expect(chosen).to_have_count(1)
    press(chat, "Escape")
    expect(chosen).to_have_count(0)


def test_the_models_are_searched_and_gone_through(chat):
    chat.evaluate("() => { window.__fixture.modelList = ['local-coder', 'qwen3:8b', 'llama3.2']; }")
    button, box = chat.locator("#model-button"), chat.locator("#popover")
    button.focus()
    press(chat, "Enter")
    # A field to type in: not a menu, whose items only are gone through.
    expect(box).to_have_attribute("role", "dialog")
    assert box.get_attribute("aria-label") or box.get_attribute("aria-labelledby")
    expect(chat.locator("#model-search")).to_be_focused()
    assert chat.locator("#model-search").get_attribute("aria-label")
    expect(box.locator('[data-action="set-model"].selected')).to_have_attribute("aria-current", "true")
    press(chat, "ArrowDown")
    assert chat.at() == "local-coder"
    press(chat, "ArrowUp")
    expect(chat.locator("#model-search")).to_be_focused()
    press(chat, "Escape")
    expect(button).to_be_focused()


def test_who_is_among_the_models_stays_there_when_the_server_answers(chat):
    """The list comes from the server a while after the menu is open, and is drawn anew: the arrows went on from nowhere."""
    chat.evaluate("""() => { const before = window.__fixtureReply;
      window.__fixtureReply = (method, args) => method === 'models' ? { delay: 500 } : before?.(method, args); }""")
    chat.locator("#model-button").focus()
    press(chat, "Enter")
    expect(chat.locator("#model-search")).to_be_focused()
    press(chat, "ArrowDown")
    assert chat.at() == "local-coder"
    models = chat.locator('#model-list [data-action="set-model"]')
    expect(models.nth(1)).to_be_visible()
    assert chat.at() == "local-coder"
    press(chat, "ArrowDown")
    assert chat.at() == models.nth(1).get_attribute("data-value")


# Rows of tabs ---------------------------------------------------------------------------------------------------------
def tabs_of(page, place):  # noqa: F811
    return page.locator(place).locator('[role="tab"]').evaluate_all("""(nodes) => nodes.filter((node) => node.getClientRects().length).map((node) =>
      [node.dataset.tab || node.dataset.id || node.dataset.key || node.dataset.action, node.getAttribute('aria-selected'), node.tabIndex])""")


def settled(page, place, holds):  # noqa: F811
    """The row of tabs once this holds for it: it is drawn a moment after what was pressed, and sometimes once more."""
    for _ in range(100):
        told = tabs_of(page, place)
        if holds(told):
            return told
        page.wait_for_timeout(30)
    raise AssertionError(told)


def shows(page, place, wanted):  # noqa: F811
    settled(page, place, lambda told: (told if isinstance(wanted[0], list) else [name for name, _on, _stop in told]) == wanted)


def named_panel(page, tab):  # noqa: F811
    """The panel a tab says it opens, and whether the panel says so too."""
    return page.evaluate("""(selector) => { const tab = document.querySelector(selector), panel = document.getElementById(tab.getAttribute('aria-controls'));
      return !!panel && panel.getAttribute('role') === 'tabpanel' && panel.getAttribute('aria-labelledby') === tab.id && panel.getClientRects().length > 0; }""", tab)


def test_the_tabs_above_the_chat(chat):
    chat.evaluate(HELPERS)
    row = chat.locator(".surface-tabs")
    expect(row).to_have_attribute("role", "tablist")
    assert row.get_attribute("aria-label")
    shows(chat, ".surface-tabs", [["code-tab", "true", 0], ["a1", "false", -1], ["a2", "false", -1]])
    assert named_panel(chat, "#code-tab")
    chat.locator("#code-tab").focus()
    press(chat, "ArrowRight")
    expect(chat.locator("#agent-tab-content")).to_contain_text("Done by Scout")
    expect(chat.locator('.agent-tab [data-id="a1"][role="tab"]')).to_be_focused()
    shows(chat, ".surface-tabs", [["code-tab", "false", -1], ["a1", "true", 0], ["a2", "false", -1]])
    assert named_panel(chat, '.agent-tab [data-id="a1"][role="tab"]')
    press(chat, "End")
    expect(chat.locator("#agent-tab-content")).to_contain_text("Done by Reviewer")
    press(chat, "ArrowRight")  # round to the first
    expect(chat.locator("#code-tab")).to_be_focused()
    press(chat, "ArrowLeft")
    shows(chat, ".surface-tabs", [["code-tab", "false", -1], ["a1", "false", -1], ["a2", "true", 0]])


def test_delete_closes_a_tab(chat):
    chat.evaluate(HELPERS)
    shows(chat, ".surface-tabs", ["code-tab", "a1", "a2"])
    chat.locator("#code-tab").focus()
    press(chat, "ArrowRight", "Delete")
    shows(chat, ".surface-tabs", ["code-tab", "a2"])
    assert chat.evaluate("document.activeElement.getAttribute('role')") == "tab"
    # The chat's own tab stays, whatever is pressed.
    chat.locator("#code-tab").focus()
    press(chat, "Delete")
    chat.wait_for_timeout(200)
    shows(chat, ".surface-tabs", ["code-tab", "a2"])
    # The cross is for the mouse: a row of tabs holds nothing else for the keyboard.
    cross = chat.locator(".tab-close").first
    assert cross.get_attribute("aria-hidden") == "true" and cross.evaluate("(node) => node.tabIndex") == -1
    chat.locator(".agent-tab").first.hover()
    cross.click()
    shows(chat, ".surface-tabs", ["code-tab"])


def test_the_tabs_of_the_side_panel(chat):
    press(chat, "Control+Shift+E")
    row = chat.locator(".details-tabs")
    expect(row).to_have_attribute("role", "tablist")
    assert row.get_attribute("aria-label")
    names = [name for name, _on, _stop in settled(chat, ".details-tabs", lambda told: [name for name, on, stop in told if on == "true" and stop == 0] == ["changes"])]
    assert names[0] == "changes"
    chat.locator('.details-tabs [data-tab="changes"]').focus()
    press(chat, "ArrowRight")
    settled(chat, ".details-tabs", lambda told: [name for name, on, _stop in told if on == "true"] == [names[1]])
    assert chat.at() == names[1]
    assert named_panel(chat, f'.details-tabs [data-tab="{names[1]}"]')
    press(chat, "Home", "ArrowLeft")
    assert chat.at() == names[-1]


def test_the_pages_of_settings(chat):
    press(chat, "Control+,")
    row = chat.locator("#settings-nav-tabs")
    expect(row).to_have_attribute("role", "tablist")
    expect(row).to_have_attribute("aria-orientation", "vertical")
    first = row.locator('[role="tab"]').first
    first.focus()
    press(chat, "ArrowDown", "ArrowDown")
    # A page is opened by Enter: some of them ask the servers when they are.
    assert chat.at() == "accessibility" and chat.locator("#settings-main h3").first.inner_text() != "Доступность"
    press(chat, "Enter")
    expect(chat.locator("#settings-main h3").first).to_have_text("Доступность")
    assert chat.at() == "accessibility" and named_panel(chat, '#settings-nav-tabs [data-tab="accessibility"]')
    settled(chat, "#settings-nav-tabs", lambda told: [name for name, on, stop in told if on == "true" and stop == 0] == ["accessibility"])
    # While a setting is searched for, none of the pages is the one shown.
    chat.locator("#settings-search").fill("шрифт")
    settled(chat, "#settings-nav-tabs", lambda told: told and not [name for name, on, _stop in told if on == "true"])


@pytest.mark.parametrize("language, forward", [("ru", "ArrowRight"), ("ar", "ArrowLeft")])
def test_the_tabs_of_a_page_of_settings(chat, language, forward):
    """The locks, whose tabs are drawn anew at each press; one written later has the same for nothing."""
    chat.evaluate("(language) => { window.__fixture.settings.language = language; window.__fixture.send('settings', window.__fixture.settings); }", language)
    press(chat, "Control+,")
    chat.locator('[data-action="settings-tab"][data-tab="locks"]').click()
    chat.locator("#locks-tab-locks").focus()
    press(chat, forward)
    expect(chat.locator("#locks-tab-secrets")).to_be_focused()
    expect(chat.locator("#locks-tab-secrets")).to_have_attribute("aria-selected", "true")
    assert named_panel(chat, "#locks-tab-secrets") and chat.locator(".locks-tabs").get_attribute("aria-label")
    shows(chat, ".locks-tabs", [["locks", "false", -1], ["secrets", "true", 0]])
    press(chat, "Home")
    expect(chat.locator("#locks-tab-locks")).to_be_focused()


# What a row's buttons belong to, and windows drawn anew ----------------------------------------------------------------
def test_buttons_that_sound_the_same_say_what_they_belong_to(chat):
    from test_locks_page import filled, settings
    filled(chat)
    settings(chat)
    # The table may be drawn once more when the app's answer comes: every row of it, not the first drawing's last button.
    rows = chat.locator('#locks-root .locks-table [data-action="lock-remove"]')
    expect(rows).to_have_count(3)
    for row in range(3):
        expect(rows.nth(row)).to_have_attribute("aria-describedby", re.compile("."))
    said = chat.locator('#locks-root .locks-table [data-action="lock-remove"]').evaluate_all("(nodes) => nodes.map((node) => node.getAttribute('aria-describedby').split(' ').map((id) => document.getElementById(id).textContent).join(' '))")
    assert said == ["/.env", "*.pem", "docs/contract.pdf"]
    # A button with a name of its own needs none.
    assert chat.locator("#locks-tab-secrets").get_attribute("aria-describedby") is None


def test_the_focus_stays_in_a_window_that_is_drawn_anew(chat):
    from test_locks_page import filled, settings
    filled(chat)
    settings(chat)
    box = chat.locator('#locks-root [data-locks-programs]').nth(1)
    box.focus()
    press(chat, "Space")
    expect(box).to_be_focused()
    # What had the focus goes away with its row, once the question is answered: it stays near, on the row beside it, and not
    # at the top of the page.
    remove = chat.locator('#locks-root [data-action="lock-remove"]')
    remove.last.focus()
    press(chat, "Enter")
    expect(chat.locator('.settings-confirm [data-confirm="no"]')).to_be_focused()
    press(chat, "Enter")
    expect(remove).to_have_count(3)
    expect(remove.last).to_be_focused()
    press(chat, "Enter", "Tab", "Enter")
    expect(remove).to_have_count(2)
    expect(remove.last).to_be_focused()


def test_a_choice_is_told_in_words_too(chat):
    """Not by its colour alone: the first run's language, look and server, the periods of the statistics, the open chat."""
    expect(chat.locator(".session-row.active")).to_have_attribute("aria-current", "true")
    chat.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    chat.reload()
    chat.wait_for_function("window.agentSimReady === true")
    dark = chat.locator('.setup-modal [data-action="setup-theme"][data-theme="dark"]')
    expect(dark).to_have_attribute("aria-pressed", "false")
    dark.focus()
    press(chat, "Enter")
    expect(dark).to_have_attribute("aria-pressed", "true")
    expect(dark).to_be_focused()  # the step was drawn anew under it
    expect(chat.locator('.setup-steps [aria-current="step"]')).to_have_text(re.compile("1"))
    for change in chat.locator('.setup-modal [data-action="setup-size"]').all():
        assert re.search(r"\w", change.get_attribute("aria-label")), "a sign alone says nothing"


def test_one_of_several_is_chosen_by_the_arrows(page):  # noqa: F811
    page.evaluate("""() => { const box = document.createElement('div'); box.id = 'box'; document.querySelector('.workspace').append(box); window.picked = [];
      box.innerHTML = '<div role="radiogroup" aria-label="x">' + ['a', 'b', 'c'].map((name) => `<button role="radio" aria-checked="${name === 'b'}" data-key="${name}">${name}</button>`).join('') + '</div>' +
        '<div role="radiogroup" data-keys="manual" aria-label="y"><button role="radio" aria-checked="false" data-key="d">d</button><button role="radio" aria-checked="false" data-key="e">e</button></div>';
      box.addEventListener('click', ({ target }) => { window.picked.push(target.dataset.key); for (const one of target.parentElement.children) one.setAttribute('aria-checked', one === target); }); }""")
    page.locator('#box [data-key="b"]').focus()
    press(page, "ArrowDown")
    assert page.evaluate(AT) == "c" and page.evaluate("window.picked") == ["c"]
    press(page, "ArrowRight", "ArrowUp")
    assert page.evaluate("window.picked") == ["c", "a", "c"]
    # Where a choice does something at once (a file is asked for), the arrows only lead to it.
    page.locator('#box [data-key="d"]').focus()
    press(page, "ArrowDown")
    assert page.evaluate(AT) == "e" and page.evaluate("window.picked") == ["c", "a", "c"]


# Lists ------------------------------------------------------------------------------------------------------------------
MORE = """() => { const s = window.__fixture.session; for (const id of ['b', 'c']) { const other = { id, title: 'Chat ' + id, project: 'F:/work/atlas', status: 'idle', created: s.created, updated: s.updated, options: {}, stats: {}, subagents: {}, messages: [{ id: 'm' + id, role: 'user', text: 'Hello', attachments: [] }] };
  window.__fixture.sessions.push(other); window.__fixture.send('session_summary', other); } }"""


def test_the_chats_of_the_list_are_gone_through_by_the_arrows(chat):
    chat.evaluate(MORE)
    rows = chat.locator("#sessions .session-row")
    expect(rows).to_have_count(3)
    ids = rows.evaluate_all("(nodes) => nodes.map((node) => node.dataset.id)")
    rows.first.focus()
    at = lambda: chat.evaluate("document.activeElement.dataset.id")  # noqa: E731
    press(chat, "ArrowDown")
    assert at() == ids[1]
    press(chat, "End")
    assert at() == ids[2]
    press(chat, "ArrowDown")  # no way round: a list has an end
    assert at() == ids[2]
    press(chat, "Home", "Enter")
    expect(chat.locator(f'.session-row[data-id="{ids[0]}"]')).to_have_attribute("aria-current", "true")


def test_what_was_found_is_gone_through_from_the_field(chat):
    chat.evaluate(MORE)
    press(chat, "Control+K")
    field, found = chat.locator("#session-search"), chat.locator("#search-results .search-result")
    chat.keyboard.type("Chat")
    expect(found).to_have_count(2)
    press(chat, "ArrowDown")
    expect(found.first).to_be_focused()
    press(chat, "ArrowDown")
    expect(found.last).to_be_focused()
    press(chat, "ArrowUp", "ArrowUp")
    expect(field).to_be_focused()
    press(chat, "ArrowDown", "Enter")
    expect(chat.locator(".modal")).to_have_count(0)


def test_the_palette_tells_the_row_it_is_at(chat):
    press(chat, "Control+Shift+P")
    field = chat.locator("#palette-search")
    expect(field).to_have_attribute("role", "combobox")
    told = lambda: chat.evaluate("document.getElementById(document.querySelector('#palette-search').getAttribute('aria-activedescendant')).innerText")  # noqa: E731
    first = told()
    press(chat, "ArrowDown")
    chat.wait_for_timeout(100)
    assert told() != first and chat.locator('#palette-results [aria-selected="true"]').count() == 1
    expect(field).to_be_focused()


def test_the_commands_of_the_message_box_are_told_too(chat):
    prompt = chat.locator("#prompt")
    prompt.focus()
    chat.keyboard.type("/co")
    chat.wait_for_timeout(200)
    row = lambda: chat.evaluate("document.getElementById(document.querySelector('#prompt').getAttribute('aria-activedescendant'))?.dataset.value")  # noqa: E731
    first = row()
    assert first and prompt.get_attribute("aria-controls") == "command-picker"
    press(chat, "ArrowDown")
    chat.wait_for_timeout(100)
    assert row() != first
    press(chat, "Escape")
    chat.wait_for_timeout(100)
    assert prompt.get_attribute("aria-activedescendant") is None and prompt.get_attribute("aria-controls") is None


def test_a_button_that_shows_a_panel_says_whether_it_is_shown(chat):
    side, details = chat.locator('.sidebar [data-action="toggle-sidebar"]'), chat.locator('.topbar [data-action="toggle-details"]')
    expect(side).to_have_attribute("aria-expanded", "true")
    expect(details).to_have_attribute("aria-expanded", "false")
    details.click()
    expect(details).to_have_attribute("aria-expanded", "true")
    press(chat, "Control+B")
    expect(chat.locator('.topbar [data-action="toggle-sidebar"]')).to_have_attribute("aria-expanded", "false")


def test_a_card_that_asks_is_a_part_with_a_name(chat):
    from test_strong_help_page import OFFER, show
    show(chat, help={"offer": OFFER})
    card = chat.locator("#help-card")
    expect(card).to_be_visible()
    expect(card).to_have_attribute("role", "group")
    expect(card).to_have_attribute("aria-label", "Нужен твой ответ")
    expect(chat.locator("#agent-status")).to_have_text("Нужен твой ответ")  # said aloud too, as of any card
