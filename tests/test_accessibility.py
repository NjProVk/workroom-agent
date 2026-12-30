"""The page from the keyboard and with a screen reader (sim_gui/frontend/access.js): where the focus goes back to when a
window closes, the page behind a window out of reach, edges that move with the arrow keys, and what the agent is doing said
once. Checked in Chromium by its accessibility tree; no screen reader was heard."""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

import test_secrets_page
from test_contrast import contrast
from test_frontend import page  # noqa: F401 (fixture)
from test_turn_timeline_page import USUAL, shown
from test_workbench_page import last_call

ACTIVE = "() => { const n = document.activeElement; return n.id || n.dataset.action || n.tagName; }"


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    expect(page.locator('#session-title')).to_be_visible()


# Windows -----------------------------------------------------------------------------------------------------------
def test_a_window_gives_the_focus_back_to_what_opened_it(page):  # noqa: F811
    button = page.locator('.sidebar [data-action="settings"]')
    button.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".settings-modal")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".modal")).to_have_count(0)
    expect(button).to_be_focused()
    # By its key, from the box the user was writing in.
    page.locator("#prompt").focus()
    page.keyboard.press("Control+K")
    expect(page.locator("#session-search")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#prompt")).to_be_focused()


def test_a_window_opened_from_a_menu_gives_the_focus_back_to_the_menus_button(page):  # noqa: F811
    open_chat(page)
    menu = page.locator('#session-topline [data-action="session-menu"]')
    menu.focus()
    page.keyboard.press("Enter")
    rename = page.locator('#popover [data-action="session-edit"]')
    rename.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".modal")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".modal")).to_have_count(0)
    expect(menu).to_be_focused()


# The page under the windows, drawn anew under the keyboard ----------------------------------------------------------
CHATS = """() => { const f = window.__fixture, now = Date.now(); f.settings.workspaces = [{ id: 'space', name: 'Atlas', folders: ['C:/projects/atlas'] }]; f.settings.collapsed_workspaces = []; f.send('settings', f.settings);
  ['one', 'two', 'three'].forEach((id, at) => { const row = { id, title: 'Чат ' + id, project: 'C:/projects/atlas', workspace_id: 'space', status: 'idle', archived: false, pinned: false, messages: [], options: {}, stats: {}, subagents: {},
    created: new Date(now).toISOString(), updated: new Date(now - at * 60000).toISOString() }; f.sessions.push(row); f.send('session_summary', row); }); }"""


def test_the_keyboard_stays_where_it_was_in_the_list_of_chats(page):  # noqa: F811
    """A workspace is folded and opened again with the same key, and a chat keeps the focus whatever its row comes to say."""
    page.evaluate(CHATS)
    fold = page.locator('[data-action="workspace-toggle"]')
    fold.focus()
    for expanded in ("false", "true", "false", "true"):
        page.keyboard.press("Enter")
        expect(fold).to_have_attribute("aria-expanded", expanded)
        expect(fold).to_be_focused()
    row = lambda name: page.locator(f'.session-row[data-id="{name}"]')  # noqa: E731
    row("two").focus()
    page.keyboard.press("Shift")
    page.evaluate("() => window.__fixture.send('session_summary', { id: 'two', title: 'Другое имя', status: 'running' })")
    expect(row("two")).to_contain_text("Другое имя")
    expect(row("two")).to_be_focused()
    # Its row goes: the focus is on the one that has come to its place.
    page.evaluate("() => window.__fixture.send('session_gone', 'two')")
    expect(row("two")).to_have_count(0)
    assert page.evaluate("document.activeElement.dataset.action") == "session"


def test_a_chats_menu_leaves_the_keyboard_at_the_chat(page):  # noqa: F811
    """Pinned, chosen or moved, its row is drawn anew after the menu has gone; put into the archive, it leaves its neighbour."""
    page.evaluate(CHATS)
    row = page.locator('.session-row[data-id="fixture-session"]')

    def choose(action):
        row.focus()
        page.keyboard.press("Shift+F10")
        item = page.locator(f'#popover [data-action="{action}"]').first
        item.focus()
        page.keyboard.press("Enter")
        expect(page.locator("#popover")).to_be_hidden()
    choose("pin")
    expect(row.locator(".pin")).to_be_visible()
    expect(row).to_be_focused()
    choose("session-choose")
    expect(row).to_have_class(re.compile("selected"))
    expect(row).to_be_focused()
    page.keyboard.press("Escape")
    choose("session-move")
    expect(page.locator('.workspace-chats .session-row[data-id="fixture-session"]')).to_have_count(1)
    expect(row).to_be_focused()
    choose("archive")
    expect(row).to_have_count(0)
    assert page.evaluate("document.activeElement.dataset.action") == "session"


def test_a_panel_put_away_leaves_the_focus_on_what_brings_it_back(page):  # noqa: F811
    page.locator('.sidebar [data-action="toggle-sidebar"]').focus()
    page.keyboard.press("Enter")
    expect(page.locator(".sidebar")).to_be_hidden()
    expect(page.locator('.sidebar-reopen')).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator(".sidebar")).to_be_visible()
    expect(page.locator('.sidebar [data-action="toggle-sidebar"]')).to_be_focused()


def test_what_leads_back_to_the_agent_leaves_the_focus_in_the_message_field(page):  # noqa: F811
    open_chat(page)
    page.keyboard.press("Shift")  # the hands are on the keys from here on
    field = page.locator("#prompt")
    # An answered question: not on the button of the next one, which nobody has read yet.
    ask = """(id) => { const f = window.__fixture; f.session.status = 'waiting'; f.session.question = { id, kind: 'tool_confirm', message: 'Run?', view: { title: 'Run ' + id, rows: [['$', 'echo ' + id]], notes: [], options: {} } }; f.emit(); }"""
    page.evaluate(ask, "one")
    yes = page.locator('#question [data-value="y"]')
    expect(yes).to_be_enabled()
    yes.focus()
    page.keyboard.press("Enter")
    page.evaluate(ask, "two")
    expect(page.locator('#question[data-id="two"]')).to_be_visible()
    expect(field).to_be_focused()
    page.evaluate("() => { const f = window.__fixture; f.session.status = 'idle'; f.session.question = null; f.emit(); }")
    # A new chat from a message: what comes next is written there.
    fork = page.locator('.message.assistant [data-action="message-fork"]').first
    fork.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#toasts")).to_contain_text("Новый чат с историей до этого места")
    expect(field).to_be_focused()


def test_a_model_is_chosen_by_its_name_and_the_next_enter_sends(page):  # noqa: F811
    open_chat(page)
    page.locator("#prompt").fill("Ещё раз")
    page.locator("#model-button").click()
    page.locator("#model-search").fill("local-coder")
    page.locator("#model-search").press("Enter")
    page.wait_for_timeout(300)
    page.locator("#prompt").press("Enter")
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'send' && call.args.text === 'Ещё раз')", timeout=5000)


def test_enter_pressed_twice_on_a_button_does_not_send_what_is_half_written(page):  # noqa: F811
    """The answer takes its card away and the focus goes to the message field: the second press of the same Enter, or the
    key held down, is not for it."""
    open_chat(page)
    page.keyboard.press("Shift")
    field = page.locator("#prompt")
    field.fill("Ещё и скидку для")
    ask = """(id) => { const f = window.__fixture; f.session.status = 'waiting'; f.session.question = { id, kind: 'tool_confirm', message: 'Run?', view: { title: 'Run ' + id, rows: [['$', 'echo ' + id]], notes: [], options: {} } }; f.emit(); }"""
    gone = "() => { const f = window.__fixture; f.session.status = 'running'; f.session.question = null; f.emit(); }"
    sent = "() => window.__fixture.calls.filter((call) => ['send', 'stop'].includes(call.method)).length"
    for number, again in enumerate(("press", "held")):
        page.evaluate(ask, again)
        yes = page.locator(f'#question[data-id="{again}"] [data-value="y"]')
        expect(yes).to_be_enabled()
        page.wait_for_timeout(1050)  # a question is read before it is answered
        yes.focus()
        page.keyboard.down("Enter")
        page.wait_for_function("(count) => window.__fixture.calls.filter((call) => call.method === 'answer').length === count", arg=number + 1)
        page.evaluate(gone)
        expect(field).to_be_focused()
        if again == "press":
            page.keyboard.up("Enter")
        else:
            page.wait_for_timeout(1050)  # held for longer than two presses are apart
        page.keyboard.down("Enter")
        page.keyboard.up("Enter")
        page.wait_for_timeout(100)
        assert page.evaluate(sent) == 0, again
        expect(field).to_have_value("Ещё и скидку для")
    # What is written on goes as ever.
    page.keyboard.type(" VIP")
    page.keyboard.press("Enter")
    page.wait_for_function("(sent) => eval(sent)() === 1", arg=sent)


def test_an_answer_written_from_the_keyboard_leaves_the_focus_in_the_message_field(page):  # noqa: F811
    open_chat(page)
    page.keyboard.press("Shift")
    ask = "(question) => { const f = window.__fixture; f.session.status = 'waiting'; f.session.question = question; f.emit(); }"
    page.evaluate(ask, {"id": "run", "kind": "tool_confirm", "message": "Run?", "view": {"title": "Run", "rows": [["$", "echo 1"]], "notes": [], "options": {}}})
    page.wait_for_timeout(1050)  # a question is read before it is answered
    page.locator('#question [data-value="r"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'answer')")
    expect(page.locator("#prompt")).to_be_focused()
    # Why not? is asked next: the words are written there and not in a message to the agent.
    page.evaluate(ask, {"id": "why", "kind": "text", "message": "Why?", "purpose": "deny_reason"})
    expect(page.locator("#question-answer")).to_be_focused()
    page.keyboard.press("Enter")  # the same key pressed twice does not answer it with nothing
    page.keyboard.type("Not today")
    page.keyboard.press("Enter")
    page.wait_for_function("window.__fixture.calls.filter((call) => call.method === 'answer').length === 2")
    assert last_call(page, "answer")["value"] == "Not today"
    page.evaluate("() => { const f = window.__fixture; f.session.status = 'running'; f.session.question = null; f.emit(); }")
    expect(page.locator("#question-answer")).to_be_hidden()
    expect(page.locator("#prompt")).to_be_focused()


def test_the_arrows_between_answers_keep_the_focus(page):  # noqa: F811
    """Where they lead changes with every press. At the last answer the arrow is out of use, and the other one has the focus."""
    open_chat(page)
    page.keyboard.press("Shift")
    page.evaluate("""() => { const f = window.__fixture, last = f.session.messages.at(-1); last.variants = ['one', 'two'].map((text) => ({ blocks: [{ type: 'content', text }] })); last.variant_index = 0; f.emit(); }""")
    switch = page.locator('.message.assistant').last.locator('.variant-switch')
    before, after = switch.locator("button").first, switch.locator("button").last
    expect(switch).to_contain_text("1/3")
    after.focus()
    for place, held in (("2/3", after), ("3/3", before), ("2/3", before), ("1/3", after)):
        page.keyboard.press("Enter")
        expect(switch).to_contain_text(place)
        expect(held).to_be_focused()


def test_the_mouse_is_given_no_focus_back(page):  # noqa: F811
    page.evaluate(CHATS)
    page.locator('[data-action="workspace-toggle"]').click()
    expect(page.locator('[data-action="workspace-toggle"]')).to_have_attribute("aria-expanded", "false")
    page.wait_for_timeout(100)
    assert page.evaluate("document.activeElement === document.body")


def test_what_opened_a_window_may_be_gone_or_drawn_anew(page):  # noqa: F811
    button = page.locator('.sidebar [data-action="notebook"]')
    button.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".modal")).to_be_visible()
    # Drawn again meanwhile: the same button, another node.
    page.evaluate("""() => { const old = document.querySelector('.sidebar [data-action="notebook"]'); old.replaceWith(old.cloneNode(true)); }""")
    page.keyboard.press("Escape")
    expect(button).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator(".modal")).to_be_visible()
    page.evaluate("""() => document.querySelector('.sidebar [data-action="notebook"]').remove()""")
    page.keyboard.press("Escape")
    expect(page.locator("#prompt")).to_be_focused()


def test_with_the_mouse_the_message_box_is_ready_as_before(page):  # noqa: F811
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('.settings-modal .modal-header [data-action="close-modal"]').click()
    expect(page.locator(".modal")).to_have_count(0)
    expect(page.locator("#prompt")).to_be_focused()
    # Closed from the keyboard: the button is where the user was.
    page.locator('.sidebar [data-action="settings"]').click()
    expect(page.locator(".settings-modal")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator('.sidebar [data-action="settings"]')).to_be_focused()


def test_the_page_behind_a_window_is_out_of_reach(page):  # noqa: F811
    behind = "() => { document.querySelector('#prompt').focus(); return document.activeElement.id; }"
    assert page.evaluate(behind) == "prompt"
    page.locator("#prompt").focus()
    page.keyboard.press("F1")
    expect(page.locator(".shortcut-sheet")).to_be_visible()
    assert page.evaluate("document.querySelector('.app-shell').inert") and page.evaluate(behind) != "prompt"
    page.keyboard.press("Escape")
    expect(page.locator(".modal")).to_have_count(0)
    assert not page.evaluate("document.querySelector('.app-shell').inert") and page.evaluate(behind) == "prompt"


def test_a_question_over_a_window_gives_the_focus_back_to_the_window(page):  # noqa: F811
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="general"]').click()
    field = page.locator('#setting-trash_days')
    field.fill("12")
    page.keyboard.press("Escape")
    expect(page.locator(".settings-confirm")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".settings-confirm")).to_have_count(0)
    expect(field).to_be_focused()


# The edge of the side panel ----------------------------------------------------------------------------------------
def test_the_side_panels_edge_moves_with_the_arrow_keys(page):  # noqa: F811
    open_chat(page)
    page.keyboard.press("Control+Shift+E")
    grip, panel = page.locator("#resize-handle"), page.locator("#details")
    expect(panel).to_be_visible()
    expect(grip).to_have_attribute("role", "separator")
    expect(grip).to_have_attribute("aria-orientation", "vertical")
    assert grip.get_attribute("aria-label")
    width = panel.evaluate("(node) => node.offsetWidth")
    expect(grip).to_have_attribute("aria-valuenow", str(width))
    grip.focus()
    page.keyboard.press("ArrowLeft")  # away from the panel: it grows
    expect(grip).to_have_attribute("aria-valuenow", str(width + 16))
    assert panel.evaluate("(node) => node.offsetWidth") == width + 16
    page.keyboard.press("Shift+ArrowRight")
    assert panel.evaluate("(node) => node.offsetWidth") == max(290, width + 16 - 64)
    page.keyboard.press("Home")
    assert panel.evaluate("(node) => node.offsetWidth") == int(grip.get_attribute("aria-valuemin")) == 290
    page.keyboard.press("End")
    assert panel.evaluate("(node) => node.offsetWidth") == int(grip.get_attribute("aria-valuemax"))
    grip.dblclick(position={"x": 1, "y": 100})
    assert panel.evaluate("(node) => node.offsetWidth") == width


# What the agent is doing -------------------------------------------------------------------------------------------
@pytest.fixture
def heard(page):  # noqa: F811
    """What the hidden region says, one line for each time it says something."""
    open_chat(page)
    page.evaluate("""() => { window.heard = []; const region = document.querySelector('#agent-status');
      new MutationObserver(() => { if (region.textContent) window.heard.push(region.textContent); }).observe(region, { childList: true, characterData: true, subtree: true }); }""")
    page.heard = lambda: page.evaluate("window.heard")
    page.state = lambda change: page.evaluate("(change) => { Object.assign(window.__fixture.session, change); window.__fixture.emit(); }", change)
    return page


def test_what_the_agent_is_doing_is_said_once(heard):
    region = heard.locator("#agent-status")
    expect(region).to_have_attribute("aria-live", "polite")
    assert heard.heard() == []  # nothing about a chat that was only opened
    heard.state({"status": "running"})
    expect(region).to_have_text("Агент отвечает")
    for number in range(12):
        heard.state({"stats": {"out_tok": number}})
    heard.wait_for_timeout(300)
    assert heard.heard() == ["Агент отвечает"]
    heard.wait_for_timeout(3000)
    heard.state({"status": "waiting", "question": {"id": "q", "kind": "text", "message": "Как назвать?"}})
    expect(region).to_have_text("Нужен твой ответ")
    heard.wait_for_timeout(3100)
    heard.state({"status": "idle", "question": None})
    expect(region).to_have_text("Готово")
    assert heard.heard() == ["Агент отвечает", "Нужен твой ответ", "Готово"]


def test_quick_changes_are_said_as_the_last_of_them(heard):
    heard.state({"status": "running"})
    expect(heard.locator("#agent-status")).to_have_text("Агент отвечает")
    heard.state({"status": "waiting", "question": {"id": "q", "kind": "text", "message": "Как назвать?"}})
    heard.state({"status": "running", "question": None})
    heard.state({"status": "idle"})
    expect(heard.locator("#agent-status")).to_have_text("Готово")
    assert heard.heard() == ["Агент отвечает", "Готово"]


@pytest.mark.parametrize("change, said", [("message.interrupted = true; message.blocks.push({ type: 'error', text: 'No model' })", "Ход остановился с ошибкой"), ("message.cancelled = true", "Остановлено")])
def test_a_turn_that_ended_badly_says_so(heard, change, said):
    heard.state({"status": "running"})
    expect(heard.locator("#agent-status")).to_have_text("Агент отвечает")
    heard.evaluate("() => { const s = window.__fixture.session, message = s.messages.at(-1); " + change + "; s.status = 'idle'; window.__fixture.emit(); }")
    expect(heard.locator("#agent-status")).to_have_text(said)


def test_a_question_open_already_is_said_when_its_chat_is_opened(page):  # noqa: F811
    page.evaluate("Object.assign(window.__fixture.session, { status: 'waiting', question: { id: 'q', kind: 'text', message: 'Как назвать?' } })")
    open_chat(page)
    expect(page.locator("#agent-status")).to_have_text("Нужен твой ответ")


# Targets -----------------------------------------------------------------------------------------------------------
def size(locator):
    box = locator.bounding_box()
    return round(box["width"]), round(box["height"])


def test_small_targets_can_be_hit(page):  # noqa: F811
    """24 by 24 (WCAG 2.5.8), also where the picture on it is smaller."""
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session; s.subagents = { a1: { id: 'a1', name: 'Scout', status: 'running', task: 'x', stats: {}, messages: [] } }; window.__fixture.emit(); }""")
    cross = page.locator(".agent-tab .tab-close").first
    width, name = (page.locator(part).first.bounding_box()["width"] for part in (".agent-tab", ".agent-tab > button:first-child"))
    assert min(size(cross)) >= 24
    assert width <= name + 24.5  # and the tab is no wider than its name and that
    for target in (page.locator(".topbar-project"), page.locator(".context-indicator")):
        assert size(target)[1] >= 24
    page.locator('[data-action="toggle-details"]').first.click()
    grip, panel = page.locator("#resize-handle"), page.locator("#details")
    # The edge is taken hold of a little inside the panel too, never over the chat's scrollbar.
    at = "([x, y]) => document.elementFromPoint(x, y)?.id"
    left, top = panel.bounding_box()["x"], panel.bounding_box()["y"] + 300
    assert page.evaluate(at, [left + 7, top]) == "resize-handle" and page.evaluate(at, [grip.bounding_box()["x"] - 2, top]) != "resize-handle"
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="accessibility"]').click()
    page.locator('[data-action="size-step"][data-key="font_size"]').last.click()
    assert size(page.locator('[data-action="setting-reset"]:visible').first)[1] >= 24 and size(page.locator("#settings-search"))[1] >= 24


@pytest.mark.parametrize("side", ["end", "start"])
def test_the_cross_of_a_tab_ends_where_the_tab_does(page, side):  # noqa: F811
    """Larger than its picture, the cross stays in its tab: past the edge it made a row that fits scroll, with a thick bar
    under the tabs, and where the row ends a part of the cross could not be hit."""
    open_chat(page)
    page.evaluate("""(side) => { const f = window.__fixture; f.settings.tab_close_side = side; f.send('settings', f.settings); f.session.subagents = {};
      for (const name of ['v16-analysis', 'firestone-xml-combat-log']) f.session.subagents[name] = { id: name, name, status: 'completed', task: 'x', stats: {}, messages: [] };
      f.emit(); }""", side)
    row = page.locator("#agent-tabs")
    expect(row.locator(".agent-tab")).to_have_count(2)
    expect(page.locator("html")).to_have_attribute("data-tab-close", side)
    assert row.evaluate("(node) => node.scrollWidth - node.clientWidth") == 0
    for tab in row.locator(".agent-tab").all():
        edge, cross, name = (part.bounding_box() for part in (tab, tab.locator(".tab-close"), tab.locator('[data-action="agent-tab"]')))
        assert cross["width"] >= 24 and edge["x"] <= cross["x"] and cross["x"] + cross["width"] <= edge["x"] + edge["width"] + 0.01
        # Nor over the name: each of the two takes its own clicks.
        assert name["x"] + name["width"] <= cross["x"] + 0.01 if side == "end" else cross["x"] + cross["width"] <= name["x"] + 0.01


# What the system asks for ------------------------------------------------------------------------------------------
COLOR = """([selector, property, part]) => { const canvas = document.createElement('canvas').getContext('2d'); canvas.fillStyle = getComputedStyle(document.querySelector(selector), part || null)[property]; canvas.fillRect(0, 0, 1, 1);
  return '#' + [...canvas.getImageData(0, 0, 1, 1).data].slice(0, 3).map((v) => v.toString(16).padStart(2, '0')).join(''); }"""


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_more_contrast_when_the_system_asks_for_it(page, theme):  # noqa: F811
    page.evaluate("(theme) => { const f = window.__fixture; f.settings.theme = theme; f.send('settings', f.settings); }", theme)
    open_chat(page)
    color = lambda *place: page.evaluate(COLOR, [*place])  # noqa: E731
    page.wait_for_timeout(300)
    usual = contrast(color("#composer-hint", "color"), color("body", "backgroundColor"))
    page.emulate_media(contrast="more")
    page.wait_for_timeout(300)
    ground = color("body", "backgroundColor")
    assert usual < contrast(color("#composer-hint", "color"), ground) >= 7
    assert contrast(color(".sidebar .sidebar-link", "color"), color(".sidebar", "backgroundColor")) >= 7
    for name in ("--accent", "--danger", "--warn", "--green"):
        assert contrast(page.evaluate("(name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()", name), ground) >= 7, name
    assert contrast(color(".composer", "borderTopColor"), ground) >= 4.5


# What an empty field asks for and is paler than text has to be: a checker does not look at it, and a browser's own grey is.
PALE_HINTS = r"""() => {
  const parts = (color) => { const p = color.match(/[\d.]+/g).map(Number); return p.length < 4 ? [...p, 1] : p; };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const ground = (node) => { const layers = []; for (let at = node; at; at = at.parentElement) { const c = parts(getComputedStyle(at).backgroundColor); if (c[3]) layers.push(c); if (c[3] === 1) break; } return layers.reverse().reduce((under, top) => over(top, under), [255, 255, 255, 1]); };
  const light = (color) => { const [r, g, b] = color.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (one, other) => { const [low, high] = [light(one), light(other)].sort((a, b) => a - b); return (high + 0.05) / (low + 0.05); };
  return [...document.querySelectorAll('input[placeholder], textarea[placeholder]')].filter((field) => field.placeholder && field.getClientRects().length && !field.disabled).flatMap((field) => {
    const style = getComputedStyle(field, '::placeholder'), color = parts(style.color), under = ground(field);
    color[3] *= parseFloat(style.opacity);
    const told = contrast(over(color, under), under);
    return told < 4.5 ? [['pale-hint', field.localName + '#' + (field.id || field.className), 'seen at ' + told.toFixed(2)]] : []; }); }"""


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_what_an_empty_field_asks_for_reads_too(page, theme):  # noqa: F811
    page.evaluate("(theme) => { const f = window.__fixture; f.settings.theme = theme; f.send('settings', f.settings); }", theme)
    open_chat(page)
    page.wait_for_timeout(300)
    assert page.evaluate(PALE_HINTS) == []
    for keys in ("Control+K", "Control+Shift+P"):
        page.keyboard.press(keys)
        expect(page.locator(".modal input").first).to_be_visible()
        assert page.evaluate(PALE_HINTS) == [], keys
        page.keyboard.press("Escape")
    page.locator('.sidebar [data-action="settings"]').click()
    for tab in ("appearance", "shortcuts", "provider", "generation"):
        page.locator(f'[data-action="settings-tab"][data-tab="{tab}"]').click()
        page.wait_for_timeout(150)
        assert page.evaluate(PALE_HINTS) == [], tab


def test_states_are_seen_in_the_systems_own_colours(page):  # noqa: F811
    page.emulate_media(forced_colors="active")
    open_chat(page)
    color = lambda *place: page.evaluate(COLOR, [*place])  # noqa: E731
    page.locator('[data-action="toggle-details"]').first.click()
    assert color("#code-tab", "backgroundColor", "::after") != color("body", "backgroundColor")
    assert color(".details-tabs button.active", "backgroundColor", "::after") != color("body", "backgroundColor")
    assert page.evaluate("getComputedStyle(document.querySelector('.session-row.active')).outlineStyle") == "solid"
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    on, off = "#settings-main .switch:checked", "#settings-main .switch:not(:checked)"
    assert color(on, "backgroundColor") != color(off, "backgroundColor") and color(on, "backgroundColor", "::before") != color(on, "backgroundColor")


# Everything from the keyboard ----------------------------------------------------------------------------------------
def tab_to(page, selector, key="Tab", most=90):  # noqa: F811
    """Tab pressed until the focus is on it: what a mouse would have clicked."""
    for _ in range(most):
        page.keyboard.press(key)
        if page.evaluate("(selector) => document.activeElement.matches(selector)", selector):
            return
    raise AssertionError(f"Tab never comes to {selector}")


def test_the_main_things_are_done_from_the_keyboard(page):  # noqa: F811
    called = lambda method: page.wait_for_function("(method) => window.__fixture.calls.some((call) => call.method === method)", arg=method)  # noqa: E731
    # A new chat and its first message.
    page.keyboard.press("Control+N")
    expect(page.locator("#prompt")).to_be_focused()
    page.keyboard.type("Look at the cart")
    page.keyboard.press("Enter")
    called("send")
    # A chat of the list.
    page.evaluate("document.activeElement.blur()")
    tab_to(page, '[data-action="session"][data-id="fixture-session"]')
    page.keyboard.press("Enter")
    expect(page.locator("#session-title")).to_be_visible()
    # A card that asks: its buttons are just before the message box.
    page.evaluate("""() => { const s = window.__fixture.session; s.subagents = { a1: { id: 'a1', name: 'Scout', status: 'running', task: 'x', stats: {}, messages: [] } }; s.status = 'waiting';
      s.question = { id: 'q1', kind: 'tool_confirm', message: 'run_command', call: { name: 'run_command', args: { cmd_command: 'pytest -q' } } }; window.__fixture.emit(); }""")
    expect(page.locator("#question")).to_be_visible()
    page.locator("#prompt").focus()
    yes = '#question [data-action="answer"][data-value="y"]'
    tab_to(page, yes, key="Shift+Tab", most=8)  # at once, though the card takes no answer for its first second
    expect(page.locator(yes)).to_be_enabled()
    expect(page.locator(yes)).to_be_focused()
    page.keyboard.press("Enter")
    called("answer")
    # The tabs above the chat are one stop: the arrows go along them, and Delete closes the one with the focus.
    page.evaluate("document.activeElement.blur()")
    tab_to(page, "#code-tab")
    page.keyboard.press("ArrowRight")
    expect(page.locator("#agent-tab-content")).to_be_visible()
    # The strip was drawn anew, and the focus is still on the tab.
    expect(page.locator('.agent-tab [data-action="agent-tab"]')).to_be_focused()
    page.keyboard.press("Delete")
    expect(page.locator('.agent-tab [data-action="agent-tab"]')).to_have_count(0)
    expect(page.locator("#code-tab")).to_be_focused()
    # Settings: a page of the list by the arrows, a switch by the space bar, kept, and the window gone.
    page.keyboard.press("Control+,")
    expect(page.locator("#settings-search")).to_be_focused()
    tab_to(page, '#settings-nav-tabs [data-tab="general"]', most=4)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator("#settings-main h3")).to_have_text("Доступность")
    tab_to(page, "#left-handed", most=25)
    page.keyboard.press("Space")
    expect(page.locator("#left-handed")).to_be_checked()
    tab_to(page, '[data-action="save-settings"]', most=20)
    page.keyboard.press("Enter")
    expect(page.locator(".modal")).to_have_count(0)
    assert page.evaluate("window.__fixture.settings.sidebar_side") == "end"


# The pages of Settings from the keyboard ----------------------------------------------------------------------------
@pytest.fixture
def desk(page):  # noqa: F811
    """Settings with something on every page, worked from the keyboard alone: page.at() is what has the focus, page.said() what was told."""
    page.evaluate("""() => { const f = window.__fixture; window.__fixtureServerModels = ['gpt-oss-20b', 'qwen3-coder'];
      f.settings.hooks = ['a', 'b'].map((id) => ({ id, event: 'pre_tool_use', match: 'read_file|write_file', command: 'python ' + id + '.py', timeout: 30, enabled: true }));
      Object.assign(f.settings, { permission_allow: ['read_file', 'run_command(git status*)'], web_allow_hosts: ['10.0.0.2'] });
      f.settings.proxies = ['us-1', 'de-1'].map((name, n) => ({ id: name, name, kind: 'http', host: name + '.example.com', port: 8080, url: 'http://127.0.0.1:4792' + n, defaults: [], note: '' }));
      f.webhooks = { enabled: true, host: '127.0.0.1', port: 8787, public_url: '', running: true, error: '', base_url: 'http://127.0.0.1:8787', schemes: [],
        hooks: ['h1', 'h2'].map((id) => ({ id, name: id, scheme: '', project: 'F:/x', instructions: '', permission_mode: 'plan', model: '', git: 'none', after_command: '', enabled: true, url: 'http://127.0.0.1:8787/hooks/' + id, last: null, running: [] })) };
      f.send('settings', f.settings); window.told = [];
      new MutationObserver(() => { const text = document.querySelector('#page-status').textContent; if (text) window.told.push(text); }).observe(document.querySelector('#page-status'), { childList: true, characterData: true, subtree: true }); }""")
    test_secrets_page.filled(page, 0)
    page.keyboard.press("Control+,")

    def turn(name):
        page.locator(f'#settings-tab-{name}').focus()
        page.keyboard.press("Enter")
        expect(page.locator(f'#settings-tab-{name}')).to_have_attribute("aria-selected", "true")
        page.wait_for_timeout(80)

    def press(selector, key="Enter"):
        node = page.locator("#settings-main " + selector).first
        node.focus()
        page.keyboard.press(key)
        page.wait_for_timeout(120)

    page.turn, page.press_on = turn, press
    page.at = lambda: page.evaluate("() => { const n = document.activeElement; return (n.id && !n.id.startsWith('named-') ? '#' + n.id : n.dataset.select ? '#' + n.dataset.select : [n.dataset.action || n.localName, n.dataset.index ?? n.dataset.id ?? n.dataset.name ?? n.dataset.secret].filter((one) => one !== undefined).join(' ')); }")
    page.said = lambda: page.evaluate("() => window.told.splice(0)")
    return page


def test_hooks_from_the_keyboard(desk):
    desk.turn("hooks")
    desk.press_on('[data-action="hook-drop"][data-index="0"]')
    assert desk.at() == "hook-drop 0"  # the next tool of the same hook, not one of another
    desk.keyboard.press("Enter")
    desk.wait_for_timeout(80)
    assert desk.at() == "hook-pick 0"
    desk.keyboard.press("Enter")
    expect(desk.locator('[data-tool-hook="find"]')).to_be_focused()
    # The tools under the search are gone through by the arrows; Esc puts the list away and not the window.
    desk.keyboard.press("ArrowDown")
    desk.keyboard.press("ArrowDown")
    assert desk.evaluate("[...document.querySelectorAll('.hook-tools input')].indexOf(document.activeElement)") == 1
    desk.keyboard.press("Space")
    expect(desk.locator('.hook-row').first.locator('.hook-chip')).to_have_count(1)
    desk.keyboard.press("Escape")
    expect(desk.locator('.hook-picker')).to_have_count(0)
    assert desk.at() == "hook-pick 0"
    desk.said()
    desk.evaluate("window.__fixture.hookTry = { kind: 'failed', text: 'no such file' }")
    desk.press_on('[data-action="hook-try"]')
    expect(desk.locator('.hook-tried')).to_be_visible()
    desk.wait_for_timeout(150)
    assert desk.at() == "hook-try 0"
    assert desk.said()[-1] == "Не сработал. Приложение сообщит об этом и продолжит без него: no such file"
    desk.press_on('[data-action="hook-remove"]')
    assert desk.at() == "hook-remove 0"
    desk.keyboard.press("Enter")
    desk.wait_for_timeout(80)
    assert desk.at() == "hook-add"
    # A pattern that cannot be read is told by the field itself.
    desk.keyboard.press("Enter")
    desk.press_on('[data-action="hook-pick"]')
    desk.press_on('[data-action="hook-rule"]')
    rule = desk.locator('#hook-0-match')
    rule.fill("mcp__(")
    expect(rule).to_have_attribute("aria-invalid", "true")
    expect(rule).to_have_accessible_description("Правило не читается, с ним хук не сработает.")
    rule.fill("mcp__.*")
    expect(rule).not_to_have_attribute("aria-invalid", "true")


def test_rules_from_the_keyboard(desk):
    desk.turn("permissions")
    tool = desk.locator("#rule-tool")
    expect(tool).to_have_accessible_name("Инструмент: run_command")
    desk.press_on("#rule-tool")
    desk.keyboard.press("ArrowDown")
    assert desk.evaluate("document.activeElement.matches('.rule-option')")
    desk.keyboard.press("Escape")
    expect(desk.locator(".settings-modal")).to_be_visible()
    expect(desk.locator(".hook-picker")).to_have_count(0)
    expect(tool).to_be_focused()
    # A rule is changed in the form and left as it was: back to its pencil, by Esc and by Cancel.
    for leave in ("Escape", "cancel"):
        desk.press_on('[data-action="rule-edit"][data-index="1"]')
        expect(desk.locator("#rule-about")).to_be_focused()
        desk.keyboard.press("Escape") if leave == "Escape" else desk.press_on('[data-action="rule-cancel"]')
        desk.wait_for_timeout(80)
        assert desk.at() == "rule-edit 1", leave
    expect(desk.locator(".rule-group")).to_have_accessible_name("Разрешать без запроса")
    for _ in range(2):
        desk.press_on('.rule-group [data-action="rule-remove"]')
    assert desk.at() in {"rule-remove 0", "#rule-list"}
    desk.press_on('[data-list="web_allow_hosts"][data-action="rule-remove"]')
    assert desk.at() == "rule-add"
    # What is wrong is tied to the field that has the focus, a list drawn over a select too.
    desk.press_on('[data-action="rule-by-hand"]')
    desk.locator("#rule-text").fill("a b")
    desk.keyboard.press("Enter")
    expect(desk.locator("#rule-text")).to_have_accessible_description(desk.locator(".field-wrong").inner_text())
    desk.evaluate("FieldWrong.show(document.querySelector('#rule-list'), 'Choose another')")
    expect(desk.locator('[data-select="rule-list"]')).to_be_focused()
    expect(desk.locator('[data-select="rule-list"]')).to_have_accessible_description("Choose another")
    desk.evaluate("FieldWrong.clear()")
    expect(desk.locator('[data-select="rule-list"]')).to_have_accessible_description("")


def test_the_servers_form_from_the_keyboard(desk):
    desk.turn("mcp")
    desk.press_on("#mcp-config-editor > summary")
    desk.press_on('#mcp-stdio [data-action="mcp-pair-add"]')
    desk.keyboard.type("TOKEN")
    desk.press_on('#mcp-stdio [data-action="mcp-pair-add"]')
    names = [desk.locator('#mcp-stdio .mcp-pair').first.locator(part) for part in ('[data-pair="value"]', '[data-action="mcp-pair-show"]', '[data-action="mcp-pair-remove"]')]
    for node, name in zip(names, ("Значение: TOKEN", "Показать значение: TOKEN", "Убрать строку: TOKEN")):
        expect(node).to_have_accessible_name(name)
    desk.press_on('#mcp-stdio [data-action="mcp-pair-remove"]')
    assert desk.evaluate("document.activeElement.dataset.action") == "mcp-pair-remove"
    desk.keyboard.press("Enter")
    desk.wait_for_timeout(80)
    assert desk.evaluate("[document.activeElement.dataset.action, document.activeElement.dataset.kind].join()") == "mcp-pair-add,env"
    # Esc leaves the form for what opened it.
    desk.keyboard.press("Escape")
    desk.wait_for_timeout(80)
    assert desk.evaluate("document.activeElement.matches('#mcp-config-editor > summary')")
    desk.press_on('[data-action="mcp-edit"][data-name="browser"]')
    expect(desk.locator("#mcp-name")).to_be_focused()
    desk.keyboard.press("Escape")
    desk.wait_for_timeout(80)
    assert desk.at() == "mcp-edit browser"
    # No form is open: Esc closes the window, from the buttons of the list too.
    desk.keyboard.press("Escape")
    expect(desk.locator(".settings-modal:not(:has(.settings-confirm))")).to_have_count(0)


def test_what_a_server_answers_is_said_and_leads_to_its_tools(desk):
    desk.evaluate("""() => { const f = window.__fixture, had = f.catalog; window.ready = false; f.catalog = () => { const all = had(); all.tools = { ...all.tools, mcp: { ...all.tools.mcp } };
      if (!window.ready) delete all.tools.mcp.browser; return all; }; }""")
    desk.keyboard.press("Escape")
    desk.keyboard.press("Control+,")
    desk.turn("mcp")
    desk.press_on('[data-action="mcp-load"][data-name="browser"]')
    desk.evaluate("() => { window.__fixture.send('probe', true); }")
    desk.wait_for_timeout(150)
    desk.evaluate("() => { window.ready = true; window.__fixture.send('tools', window.__fixture.catalog().tools); window.__fixture.send('probe', false); }")
    desk.wait_for_timeout(200)
    assert desk.evaluate("document.activeElement.matches('[data-keep=\"tools-browser\"] > summary')"), desk.at()
    assert re.search(r"\d+ инструмент", desk.said()[-1])


def test_secrets_from_the_keyboard(desk):
    desk.turn("locks")
    desk.press_on("#locks-tab-secrets")
    expect(desk.locator(".secret-row")).to_have_count(4)
    for leave in ("Escape", "cancel"):
        desk.press_on('[data-action="secret-edit"][data-secret="s2"]')
        expect(desk.locator("#secret-name")).to_be_focused()
        desk.keyboard.press("Escape") if leave == "Escape" else desk.press_on('[data-action="secret-cancel"]')
        desk.wait_for_timeout(80)
        assert desk.at() == "secret-edit s2", leave
    # A refusal belongs to its field for as long as nothing is changed there: under it for the eye, and its description too.
    desk.press_on('[data-action="secret-save"]')
    name = desk.locator("#secret-name")
    expect(name).to_be_focused()
    expect(name).to_have_attribute("aria-invalid", "true")
    expect(desk.locator(".field-wrong")).to_have_text("Дай имя: буквы или цифры.")
    expect(name).to_have_accessible_description("Дай имя: буквы или цифры.")
    desk.keyboard.type("ключ")
    expect(name).not_to_have_attribute("aria-invalid", "true")
    desk.locator("#secret-value").fill("long enough 1")
    desk.keyboard.press("Enter")
    expect(desk.locator(".secret-row")).to_have_count(5)
    desk.wait_for_timeout(150)
    assert desk.said()[-1] == "Сохранено: ключ" and desk.at() == "#secret-value"
    desk.press_on('[data-action="secret-find"]')
    desk.wait_for_timeout(150)
    assert desk.said()[-1] == "Добавить выбранное: 2" and desk.at() == "secret-find"
    desk.press_on('[data-action="secret-take"]')
    assert desk.at() == "secret-find"
    desk.locator("#secret-path").fill("src/config.py")
    desk.keyboard.press("Enter")
    desk.wait_for_timeout(100)
    desk.press_on(".secret-spot.doubt")
    desk.wait_for_timeout(100)
    assert "значение стоит здесь целиком" in desk.said()[-1]
    desk.press_on('[data-action="secret-fix"]')
    assert desk.evaluate("document.activeElement.matches('.secret-spot, .secret-code')")


def test_webhooks_and_proxies_from_the_keyboard(desk):
    desk.turn("webhooks")
    desk.press_on('[data-action="webhook-edit"][data-id="h2"]')
    expect(desk.locator("#hook-name")).to_be_focused()
    desk.keyboard.press("Escape")
    desk.wait_for_timeout(80)
    assert desk.at() == "webhook-edit h2"
    desk.press_on('[data-action="webhook-add"]')
    expect(desk.locator("#hook-name")).to_be_focused()
    desk.keyboard.type("Night")
    desk.locator("#hook-project").fill("F:/x")
    desk.press_on('[data-action="webhook-save"]')
    desk.wait_for_timeout(120)
    # Its token is shown this once: that is said, and the focus is on the button that copies it.
    assert desk.said()[-1].startswith("Токен вебхука. ") and desk.at() == "webhook-copy-token"
    desk.press_on('[data-action="webhook-token-hide"]')
    assert desk.at() == "webhook-edit h3"
    desk.press_on('[data-hook-server="enabled"]', "Space")
    desk.wait_for_timeout(150)
    assert desk.evaluate("document.activeElement.dataset.hookServer") == "enabled" and desk.said()[-1] == "Сервер вебхуков выключен."
    desk.turn("proxies")
    desk.press_on('[data-action="proxy-check"][data-id="de-1"]')
    desk.wait_for_timeout(200)
    assert desk.at() == "proxy-check de-1" and desk.said()[-1] == "Работает: сайты видят 203.0.113.7 (US)"
    for leave in ("Escape", "save"):
        desk.press_on('[data-action="proxy-edit"][data-id="de-1"]')
        expect(desk.locator("#proxy-name")).to_be_focused()
        desk.keyboard.press("Escape") if leave == "Escape" else desk.press_on('[data-action="proxy-save"]')
        desk.wait_for_timeout(100)
        assert desk.at() == "proxy-edit de-1", leave
    for left in ("proxy-delete us-1", "proxy-add"):
        desk.press_on('[data-action="proxy-delete"]' + ("" if left == "proxy-add" else '[data-id="de-1"]'))
        desk.locator('.settings-confirm [data-confirm="yes"]').focus()
        desk.keyboard.press("Enter")
        desk.wait_for_timeout(120)
        assert desk.at() == left


def test_a_button_that_asks_a_server_gives_the_focus_back(desk):
    """Out of use while it asks, it loses the focus in the browser; Tab pressed meanwhile goes on from it, not from the window's beginning."""
    desk.evaluate("window.__fixtureReply = (method) => method === 'setup_check' ? { result: { ok: false, models: [], error: 'x', status: 401 }, delay: 400 } : null")
    desk.turn("provider")
    for button in ('[data-action="test-connection"]', '[data-model-field="main"] [data-model-show]'):
        desk.press_on(button)
        desk.wait_for_timeout(700)
        expect(desk.locator(f"#settings-main {button}")).to_be_focused()
    after = desk.evaluate("""(button) => { const all = [...document.querySelectorAll('.settings-modal :is(a[href], button, input, select, textarea, summary, [tabindex="0"])')].filter((n) => n.tabIndex >= 0 && !n.disabled && n.getClientRects().length && n.checkVisibility());
      window.next = all[all.indexOf(document.querySelector(button)) + 1]; }""", '#settings-main [data-action="test-connection"]')
    assert after is None
    desk.press_on('[data-action="test-connection"]')
    desk.keyboard.press("Tab")
    assert desk.evaluate("document.activeElement === window.next"), desk.at()
    desk.wait_for_timeout(500)
    assert desk.evaluate("document.activeElement === window.next")  # nor is it taken from where the user went


def test_tab_goes_on_from_the_heading_of_a_closed_part(desk):
    """The window that keeps Tab inside did not know these headings: from one of them Tab went back to the window's beginning."""
    desk.turn("mcp")
    heading = "details[data-keep=json] > summary"
    desk.locator(heading).focus()
    desk.keyboard.press("Tab")
    assert desk.evaluate("document.activeElement.matches('#mcp-rule-editor > summary')")
    desk.keyboard.press("Tab")
    assert desk.evaluate("document.activeElement.matches('.settings-footer button')")
    for _ in range(2):
        desk.keyboard.press("Shift+Tab")
    assert desk.evaluate("(heading) => document.activeElement.matches(heading)", heading)


def test_every_page_of_settings_is_gone_through_by_tab(desk):
    """Whatever can be pressed is come to, and it is seen where the focus is."""
    look = """(node) => { const s = getComputedStyle(node), box = node.closest('.search-input, .field-with-button') || node, b = getComputedStyle(box); return [s.outlineStyle === 'none' ? '' : s.outlineWidth + s.outlineColor, s.boxShadow, s.borderColor, b.boxShadow, b.borderColor].join(); }"""
    opened = {"hooks": '[data-action="hook-pick"]', "permissions": "#rule-tool", "mcp": "#mcp-config-editor > summary", "locks": "#locks-tab-secrets", "voice": None, "webhooks": '[data-action="webhook-add"]',
              "proxies": '[data-action="proxy-add"]', "extensions": None}
    for name, first in opened.items():
        desk.turn(name)
        if first:
            desk.press_on(first)
        desk.evaluate("""([look]) => { const see = eval(look); document.activeElement.blur(); window.usual = new Map(); window.come = new Set(); window.unseen = [];
          const own = (n) => n.tabIndex >= 0 && !n.disabled && n.getClientRects().length && n.checkVisibility() && !n.closest('[aria-hidden="true"]');
          window.wanted = [...document.querySelectorAll('#settings-main :is(a[href], button, input, select, textarea, summary, [tabindex="0"])')].filter(own);
          for (const node of window.wanted) window.usual.set(node, see(node));
          window.see = see; }""", [look])
        desk.locator(f"#settings-tab-{name}").focus()
        for _ in range(desk.evaluate("window.wanted.length") + 15):  # a part that scrolls is a stop of its own
            desk.keyboard.press("Tab")
            desk.evaluate("""() => { const n = document.activeElement; window.come.add(n);
              if (window.usual.has(n) && window.see(n) === window.usual.get(n)) window.unseen.push(n.outerHTML.slice(0, 120)); }""")
        # A row of radio buttons is one stop.
        left = desk.evaluate("window.wanted.filter((n) => !window.come.has(n) && !(n.type === 'radio' && [...window.come].some((one) => one.name === n.name))).map((n) => n.outerHTML.replace(/<svg.*?<\\/svg>/gs, '').slice(0, 160))")
        assert (left, desk.evaluate("window.unseen")) == ([], []), name


# The timeline ----------------------------------------------------------------------------------------------------------
LIVE = USUAL + """ const live = { ...usual, id: 'live', title: 'Going on', started: t + 1, ended: null, spans: [...usual.spans, s('tools', 'tool', 96, null, 'web_fetch')] }; RETURN [usual, live]"""


def inside(page):  # noqa: F811
    return next(one for one in page.frames if one.url.endswith("extension.html") and one.evaluate("!!document.querySelector('.tl')"))


def test_the_steps_are_said_in_words_and_lead_back(page):  # noqa: F811
    frame = shown(page, USUAL + " RETURN [usual]")
    rows = frame.locator(".tl-list .tl-row")
    assert [row.get_attribute("aria-label").split(",")[0] for row in rows.all()] == ["Модель", "run_command", "Ждали разрешения", "Reviewer", "Модель"]
    expect(rows.nth(1)).to_have_accessible_name("run_command, 37 с, начало 0:33")
    rows.first.focus()
    # What the bar shows by its colours is in the hint, and the hint belongs to the line that has the focus.
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowUp")
    expect(rows.first).to_have_accessible_description(re.compile("Чтение промпта.*Размышление.*Генерация", re.S))
    expect(rows.nth(1)).to_have_accessible_description("")
    for _ in range(3):
        page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(frame.locator(".tl-crumbs")).to_be_visible()
    page.keyboard.press("Escape")
    expect(frame.locator(".tl-row:focus")).to_contain_text("Reviewer")  # the line it was opened from
    # Its way back pressed, the button is gone: the focus is on that line again.
    page.keyboard.press("Enter")
    frame.locator(".tl-crumbs button").focus()
    page.keyboard.press("Enter")
    expect(frame.locator(".tl-row:focus")).to_contain_text("Reviewer")
    # The button of the zoom is out of use at the end of its way.
    page.keyboard.press("+")
    frame.locator('[data-by="2"]').focus()
    page.keyboard.press("Enter")
    expect(frame.locator('[data-by="2"]')).to_be_disabled()
    expect(frame.locator(".tl-row:focus")).to_have_count(1)


def test_the_strips_are_said_in_words_and_lead_back(page):  # noqa: F811
    frame = shown(page, USUAL + " RETURN [usual]", view="lanes")
    plot, told = frame.locator(".plot"), frame.locator('.chart > [role="status"]')
    expect(plot).to_have_accessible_name(re.compile("Ход занял 1 мин 35 с.*Инструменты 30 с.*Субагент Reviewer: начал в 0:40, работал 40 с", re.S))
    frame.locator("body").press("Tab")
    plot.focus()
    page.keyboard.press("ArrowRight")
    expect(told).to_have_text(re.compile("^Размышление, 24 с, Агент, начало 0:06"))
    page.keyboard.press("ArrowDown")
    expect(told).to_contain_text("Reviewer")
    frame.locator('[data-key="close"]').focus()
    page.keyboard.press("Enter")
    expect(plot).to_be_focused()
    expect(told).to_have_text("")
    page.keyboard.press("+")
    expect(frame.locator('[data-key="all"]')).to_be_enabled()  # drawn with the next frame of the screen
    frame.locator('[data-key="all"]').focus()
    page.keyboard.press("Enter")
    expect(frame.locator('[data-key="all"]')).to_be_disabled()
    assert inside(page).evaluate("document.activeElement.localName") == "button"


@pytest.mark.parametrize("view, places", [("steps", ['.tl-row[data-live]', '.tl-turn[data-live]', '.tl-kind']), ("lanes", ['.plot', '.turn[data-live]', '.legend button', '.row[data-live]'])])
def test_a_turn_that_runs_does_not_speak_every_second(page, view, places):  # noqa: F811
    """A screen reader says the name of what has the focus whenever it changes, and a live part whenever it is filled."""
    frame = shown(page, LIVE, view=view)
    block = inside(page)
    for place in places:
        frame.locator(place).first.focus()
        if view == "lanes" and place == ".row[data-live]":
            frame.locator(place).first.press("Enter")  # chosen: its words stand under the strips as well
            expect(frame.locator(".unseen[role=status]")).not_to_have_text("")  # and are said, once
        page.wait_for_timeout(200)
        block.evaluate("""() => { const held = document.activeElement; window.heard = [];
          window.watch?.disconnect();
          window.watch = new MutationObserver((records) => { for (const { target, type } of records) { const node = target.nodeType === 1 ? target : target.parentElement;
            if (node?.closest('[aria-live], [role=status], [role=alert]') || (type === 'attributes' && target === held) || (!held.hasAttribute('aria-label') && held.contains(node))) window.heard.push(node.outerHTML.slice(0, 160)); }
            if (document.activeElement !== held) window.heard.push('the focus is gone'); });
          window.watch.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['aria-label', 'aria-describedby'] }); }""")
        before = frame.locator(".tl-total, .answer strong").inner_text()
        page.wait_for_timeout(2300)
        assert frame.locator(".tl-total, .answer strong").inner_text() != before  # it does go on
        assert block.evaluate("window.heard") == [], place


def test_the_focus_is_seen_on_whatever_has_it(page):  # noqa: F811
    page.keyboard.press("Control+,")
    seen = "() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2; }"
    for name, target in (("appearance", ".switch"), ("accessibility", 'input[type="range"]'), ("mcp", "summary"), ("appearance", '[data-action="theme-keys"]')):
        page.locator(f'#settings-nav-tabs [data-tab="{name}"]').click()
        tab_to(page, target)
        assert page.evaluate(seen), target


def test_a_whole_window_is_not_framed_when_the_user_comes_back_to_it(page):  # noqa: F811
    """What was pressed went away, and the focus is the window's own. A key and Alt+Tab, and the browser would draw its ring
    around all of it, until something else is pressed. A button in the same window still gets its ring."""
    page.locator('.sidebar [data-action="settings"]').click()
    page.evaluate("() => { const one = document.createElement('button'); one.id = 'gone'; one.textContent = 'x'; document.querySelector('#settings-main').prepend(one); }")
    page.locator("#gone").click()
    page.evaluate("document.querySelector('#gone').remove()")
    expect(page.locator(".settings-modal")).to_be_focused()
    page.keyboard.press("Shift")
    page.keyboard.press("a")
    page.evaluate("() => { const one = document.activeElement; one.blur(); one.focus({ preventScroll: true }); }")
    ring = "() => { const one = document.activeElement; return [one.matches('.modal'), one.matches(':focus-visible'), getComputedStyle(one).outlineStyle]; }"
    assert page.evaluate(ring) == [True, True, "none"]
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    assert page.evaluate(ring)[:2] == [False, True] and page.evaluate(ring)[2] != "none"


def test_the_focus_stays_on_a_button_that_is_drawn_anew(page):  # noqa: F811
    page.evaluate("""() => { const box = document.createElement('div'); box.id = 'box'; document.querySelector('.workspace').append(box);
      Transcript.markup(box, '<button data-action="a" data-id="1">One</button><button data-action="a" data-id="2">Two</button>'); box.lastElementChild.focus();
      Transcript.markup(box, '<button data-action="a" data-id="1">One</button><button data-action="a" data-id="2">Two!</button>'); }""")
    assert page.evaluate("document.activeElement.textContent") == "Two!"
    # Its button gone, no other one takes the focus by chance: it is in the message field.
    page.evaluate("Transcript.markup(document.querySelector('#box'), '<button data-action=\"a\" data-id=\"1\">One</button>')")
    expect(page.locator("#prompt")).to_be_focused()


def test_a_field_in_a_drawing_of_the_agents_has_an_edge_too(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""(text) => { const message = window.__fixture.session.messages.at(-1); message.complete = true;
      message.blocks = [{ type: 'content', text }]; window.__fixture.emit(); }""",
                  '```visual\n<input id="name" placeholder="Name"><select id="kind"><option>One</option></select>\n```')
    drawing = page.frame_locator('.code-copy-wrap[data-preview="visual"] iframe')
    wanted = page.evaluate("getComputedStyle(document.querySelector('#prompt').closest('.composer')).borderTopColor")
    for field in ("#name", "#kind"):
        expect(drawing.locator(field)).to_have_css("border-top-color", wanted)


# Letters ---------------------------------------------------------------------------------------------------------------
# Pictures of text, not text to read: the small screen that shows a theme, and a chart drawn to a scale of its own.
OWN_SIZE = ("theme-preview", ".tp-", ".stats-chart text")


def test_every_letter_grows_with_the_text_size():
    """A size in the styles that leaves the setting out stays small while the words around it grow."""
    from pathlib import Path
    import re
    root = Path(__file__).resolve().parents[1] / "sim_gui"
    fixed = []
    for sheet in (*(root / "frontend").glob("*.css"), *(root / "builtin_extensions").glob("*/*.css")):
        for rule in re.finditer(r"([^{}]+)\{([^{}]*)\}", sheet.read_text(encoding="utf-8")):
            name = " ".join(rule.group(1).split("*/")[-1].split())
            for line in re.findall(r"(?:^|;|\n)\s*(font(?:-size)?:[^;]*?\d(?:\.\d+)?px[^;]*)", rule.group(2)):
                if "--text-scale" not in line and not any(own in name for own in OWN_SIZE) and not re.fullmatch(r"font-size:\s*0(px)?", line):
                    fixed.append(f"{sheet.parent.name}/{sheet.name}: {name}: {line.strip()}")
    assert not fixed, "\n".join(fixed)


def rounds(page, name):  # noqa: F811
    """Both ways round the window on top until its first stop comes again: the stops, by their place in the window. Not before the window
    has what it shows: what comes in while Tab is pressed draws it anew, and its first field gets the focus."""
    page.evaluate("""() => new Promise((done) => { let timer; const later = () => { clearTimeout(timer); timer = setTimeout(() => { watch.disconnect(); done(); }, 300); };
      const watch = new MutationObserver(later); watch.observe(document.querySelector('#modal-root'), { subtree: true, childList: true }); later(); })""")
    ways = {}
    page.evaluate("() => { window.stops = []; }")
    for key in ("Tab", "Shift+Tab"):
        seen = []
        for _ in range(160):
            page.keyboard.press(key)
            at = page.evaluate("""() => { const layer = [...document.querySelectorAll('#modal-root :is(.settings-confirm, .modal-overlay)')].pop(), node = document.activeElement;
              if (!layer?.contains(node)) return -1;
              if (!window.stops.includes(node)) window.stops.push(node);
              return window.stops.indexOf(node); }""")
            assert at >= 0, f"{key} leaves the window {name} after " + str(page.evaluate("(at) => window.stops[at]?.outerHTML.slice(0, 160)", seen[-1] if seen else 0))
            if seen and at == seen[0]:
                break
            assert at not in seen, f"{key} goes round a part of the window {name}"
            seen.append(at)
        else:
            raise AssertionError(f"{key} does not come round in the window {name}")
        ways[key] = set(seen)
    assert ways["Tab"] == ways["Shift+Tab"], name
    return len(ways["Tab"])


# What stands in a window once the app has answered.
SHOWS = {"notebook": "#memory-panel .memory-card", "schemes-open": ".schemes-modal #scheme-task", "settings": "#settings-main h3"}


def test_every_window_keeps_the_keyboard_both_ways(page):  # noqa: F811
    for name in ("F1", "Control+K", "Control+Shift+P", "workspace-edit", "trash", "bookmarks-open", "notebook", "schemes-open", "shown-open", "instructions", "import", "settings"):
        page.keyboard.press(name) if name[0].isupper() else page.locator(f'.sidebar [data-action="{name}"]').first.click()
        expect(page.locator("#modal-root .modal-overlay")).to_be_visible()
        page.wait_for_function("!!document.activeElement?.closest('#modal-root')")
        if name in SHOWS:
            expect(page.locator(SHOWS[name]).first).to_be_visible()
        rounds(page, name)
        page.keyboard.press("Escape")
        expect(page.locator("#modal-root .modal-overlay")).to_have_count(0)


def test_a_window_that_begins_and_ends_with_what_is_no_stop_keeps_the_keyboard(page):  # noqa: F811
    """A list the app draws its own over is no stop, a group of radio buttons is one, and what is switched off is none."""
    way = "<label><input type='radio' name='{0}' value='{1}'{2}>{1}</label>".format
    page.evaluate("(inside) => { document.querySelector('#modal-root').innerHTML = `<div class='modal-overlay'><section class='modal' role='dialog'>${inside}</section></div>`; }",
                  "<select tabindex='-1'><option>1</option></select>" + way("first", "a", "") + way("first", "b", "") + "<button class='middle'>1</button>" + way("last", "c", " checked") + way("last", "d", "") +
                  "<select tabindex='-1'><option>1</option></select><fieldset disabled><button>2</button></fieldset>")
    page.locator(".middle").focus()
    assert rounds(page, "of a check") in (3, 4)  # a group nobody has chosen in is entered at either end
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("!!document.activeElement.closest('.modal')")


def test_the_sheet_of_keys_is_scrolled_from_the_keyboard(page):  # noqa: F811
    page.set_viewport_size({"width": 1100, "height": 480})
    page.keyboard.press("F1")
    sheet = page.locator(".shortcut-sheet .compact-modal-body")
    expect(sheet).to_be_visible()
    page.keyboard.press("Tab")
    expect(sheet).to_be_focused()
    # The window keeps the keyboard: round to its button, and back.
    page.keyboard.press("Tab")
    expect(page.locator('.shortcut-sheet [data-action="close-modal"]')).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(sheet).to_be_focused()
    page.keyboard.press("End")
    page.wait_for_function("(() => { const at = document.querySelector('.shortcut-sheet .compact-modal-body'); return at.scrollTop > 40 && at.scrollTop + at.clientHeight >= at.scrollHeight - 2; })()")
