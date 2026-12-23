"""The page from the keyboard and with a screen reader (sim_gui/frontend/access.js): where the focus goes back to when a
window closes, the page behind a window out of reach, edges that move with the arrow keys, and what the agent is doing said
once. Checked in Chromium by its accessibility tree; no screen reader was heard."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

from test_contrast import contrast
from test_frontend import page  # noqa: F401 (fixture)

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
    field = page.locator('#settings-main input:not([type="checkbox"])').first
    field.fill("something else")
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
    width = page.locator(".agent-tab").first.bounding_box()["width"]
    assert min(size(cross)) >= 24
    assert width < 90  # and the tab is no wider for it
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
    tab_to(page, '#question [data-action="answer"][data-value="y"]', key="Shift+Tab")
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


def test_the_focus_is_seen_on_whatever_has_it(page):  # noqa: F811
    page.keyboard.press("Control+,")
    seen = "() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2; }"
    for name, target in (("appearance", ".switch"), ("accessibility", 'input[type="range"]'), ("mcp", "summary"), ("appearance", '[data-action="theme-keys"]')):
        page.locator(f'#settings-nav-tabs [data-tab="{name}"]').click()
        tab_to(page, target)
        assert page.evaluate(seen), target


def test_the_focus_stays_on_a_button_that_is_drawn_anew(page):  # noqa: F811
    page.evaluate("""() => { const box = document.createElement('div'); box.id = 'box'; document.querySelector('.workspace').append(box);
      Transcript.markup(box, '<button data-action="a" data-id="1">One</button><button data-action="a" data-id="2">Two</button>'); box.lastElementChild.focus();
      Transcript.markup(box, '<button data-action="a" data-id="1">One</button><button data-action="a" data-id="2">Two!</button>'); }""")
    assert page.evaluate("document.activeElement.textContent") == "Two!"
    # Its button gone, nothing else takes the focus by chance.
    page.evaluate("Transcript.markup(document.querySelector('#box'), '<button data-action=\"a\" data-id=\"1\">One</button>')")
    assert page.evaluate("document.activeElement === document.body")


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
    for sheet in (*(root / "frontend").glob("*.css"), *(root / "builtin_extensions").glob("*/block.css")):
        for rule in re.finditer(r"([^{}]+)\{([^{}]*)\}", sheet.read_text(encoding="utf-8")):
            name = " ".join(rule.group(1).split("*/")[-1].split())
            for line in re.findall(r"(?:^|;|\n)\s*(font(?:-size)?:[^;]*?\d(?:\.\d+)?px[^;]*)", rule.group(2)):
                if "--text-scale" not in line and not any(own in name for own in OWN_SIZE) and not re.fullmatch(r"font-size:\s*0(px)?", line):
                    fixed.append(f"{sheet.parent.name}/{sheet.name}: {name}: {line.strip()}")
    assert not fixed, "\n".join(fixed)
