"""A press lands on what the person aimed at, or on nothing (sim_gui/frontend/aim.js): by itself on a bare page, then on the
app's page, where what is answered or gone keeps its place while a hand is over it."""
from __future__ import annotations

from pathlib import Path
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_agents_in_the_list_page import CHANGE, ROWS, places as rows_places, row  # noqa: E402
from test_frontend import launch, page  # noqa: F401,E402 (page: fixture)
from test_interface_additions import setting  # noqa: E402
from test_settings_hurry import reply  # noqa: E402

FRONTEND = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend"
SEEN = 1100  # ms: another thing is seen to have come

BARE = """<style>body { margin: 0 } #list { width: 300px } #list > * { display: block; box-sizing: border-box; width: 300px; height: 40px; margin: 0 }
.modal-overlay { position: fixed; inset: 0 }</style><div id="list"></div>"""


@pytest.fixture(params=[False, True], ids=["mouse", "finger"])
def bare(request):
    """A page with nothing but the guard and a list that a press changes. `press(x, y)`: with the mouse or with a finger."""
    with playwright.sync_playwright() as pw:
        browser = launch(pw)
        one = browser.new_context(viewport={"width": 600, "height": 500}, has_touch=request.param).new_page()
        one.set_content(BARE)
        one.add_script_tag(path=str(FRONTEND / "aim.js"))
        one.evaluate("""() => { window.done = []; window.draw = () => {}; const list = document.getElementById('list');
          document.addEventListener('click', (event) => { const button = event.target.closest('[data-action], .modal-overlay'); if (!button) return;
            done.push([button.dataset.action || 'beside', button.dataset.id ?? button.dataset.index ?? ''].join(':')); draw(button.dataset, button); });
          window.show = (rows) => { list.innerHTML = rows.join(''); }; }""")
        one.finger = request.param
        one.press = one.touchscreen.tap if request.param else one.mouse.click
        one.done = lambda: one.evaluate("done")
        yield one
        browser.close()


@pytest.mark.parametrize("name", ["id", "index", "number"])
def test_the_next_row_is_not_taken_by_a_second_press(bare, name):
    """Known by an id, or by its number in the list alone."""
    bare.evaluate("""(name) => { window.rows = ['a', 'b', 'c', 'd'];
      const all = () => show(rows.map((row, at) => `<button data-action="remove" data-${name}="${name === 'id' ? row : at}">${row}</button>`));
      draw = (data) => { rows.splice(name === 'id' ? rows.indexOf(data.id) : Number(data[name]), 1); all(); }; all(); }""", name)
    bare.press(60, 20)
    for _again in range(3):
        bare.press(61, 21)
        bare.wait_for_timeout(120)
    assert bare.evaluate("rows") == ["b", "c", "d"]
    bare.wait_for_timeout(SEEN)
    bare.press(60, 20)
    assert bare.evaluate("rows") == ["c", "d"]


def test_the_same_button_goes_on_and_on(bare):
    """Drawn anew by every press, "Next" is still "Next", wherever it leads, and a switch is the same one, on or off. So is a
    button that stands where it stood, whatever it has come to say (the seconds of a recording)."""
    bare.evaluate("""() => { let on = false; const all = () => show([`<button data-action="next" data-to="${done.length + 1}">${done.length}</button>`,
        `<button data-action="switch" data-id="one" data-on="${on ? '' : '1'}">${on}</button>`, '<button data-action="record" data-time="">record</button>']);
      draw = (data, button) => { if (data.action === 'record') { button.dataset.time = done.length; return; }
        if (data.action === 'switch') on = !on; all(); }; all(); }""")
    for times, y in ((10, 20), (3, 60), (3, 100)):
        for _again in range(times):
            bare.press(60, y)
    assert bare.done() == ["next:"] * 10 + ["switch:one"] * 3 + ["record:"] * 3


def test_a_neighbour_is_pressed_when_the_hand_goes_there(bare):
    """By a hair too, as long as the page stands still. A finger that missed by little comes again at once."""
    bare.evaluate("() => show(['one', 'two'].map((id) => `<button data-action=\"press\" data-id=\"${id}\">${id}</button>`))")
    bare.press(60, 38)
    bare.press(60, 42)
    bare.press(60, 20)
    assert bare.done() == ["press:one", "press:two", "press:one"]


def test_a_hand_that_goes_on_has_seen_where_it_goes(bare):
    if bare.finger:
        pytest.skip("a finger is not seen on its way")
    bare.evaluate("() => { draw = () => show(['<button data-action=\"came\">came</button>']); show(['<button data-action=\"first\">first</button>']); }")
    bare.press(60, 20)
    bare.mouse.move(120, 20)
    bare.mouse.click(120, 20)
    assert bare.done() == ["first:", "came:"]


def test_keys_and_screen_readers_do_not_aim(bare):
    bare.evaluate("() => { draw = () => show(['<button data-action=\"came\">came</button>']); show(['<button data-action=\"first\">first</button>']); }")
    bare.press(60, 20)
    bare.press(60, 20)
    assert bare.done() == ["first:"]
    bare.locator("button").focus()
    bare.keyboard.press("Enter")
    bare.evaluate("document.querySelector('button').click()")
    assert bare.done() == ["first:", "came:", "came:"]


def test_what_the_persons_own_wheel_brings_was_aimed_at(bare):
    if bare.finger:
        pytest.skip("a finger has no wheel")
    bare.evaluate("""() => { const list = document.getElementById('list'); Object.assign(list.style, { height: '200px', overflow: 'auto' });
      show([...Array(30).keys()].map((id) => `<button data-action="press" data-id="${id}">${id}</button>`)); }""")
    bare.mouse.click(60, 20)
    bare.mouse.wheel(0, 400)
    bare.wait_for_function("document.getElementById('list').scrollTop > 0")
    bare.wait_for_timeout(250)
    bare.mouse.click(60, 20)
    assert len(bare.done()) == 2 and bare.done()[1] != "press:0"


def test_what_the_persons_own_search_brings_was_aimed_at(bare):
    """What was typed brought another row under the hand that rests, and it is the one looked for."""
    if bare.finger:
        pytest.skip("a finger does not rest")
    bare.evaluate("""() => { const all = (query) => show(['shop', 'blog', 'site'].filter((row) => row.includes(query)).map((row) => `<button data-action="open" data-id="${row}">${row}</button>`));
      document.body.insertAdjacentHTML('beforeend', '<input type="search" id="find"><input id="other">');
      for (const field of ['find', 'other']) document.getElementById(field).addEventListener('input', (event) => all(event.target.value)); all(''); }""")
    bare.mouse.move(60, 20)
    bare.locator("#find").press_sequentially("bl")
    bare.wait_for_timeout(120)
    bare.mouse.click(61, 20)
    assert bare.done() == ["open:blog"]
    # Another field is no search: what changes meanwhile was not looked for.
    bare.wait_for_timeout(SEEN)
    bare.locator("#other").press_sequentially("si")
    bare.wait_for_timeout(120)
    bare.mouse.click(60, 20)
    assert bare.done() == ["open:blog"]


def test_a_field_takes_the_cursor_and_a_window_is_not_closed_by_the_press_that_opened_it(bare):
    bare.evaluate("""() => { draw = (data) => { if (data.action === 'write') show(['<textarea></textarea>']);
        if (data.action === 'open') document.body.insertAdjacentHTML('beforeend', '<div class="modal-overlay"></div>'); };
      show(['<button data-action="write">write</button>', '<button data-action="open">open</button>']); }""")
    bare.press(60, 60)
    bare.press(60, 60)
    assert bare.done() == ["open:"]
    bare.evaluate("document.querySelector('.modal-overlay').remove()")
    bare.wait_for_timeout(SEEN)
    bare.press(60, 20)
    bare.press(60, 20)
    assert bare.evaluate("document.activeElement.localName") == "textarea"


# The app's page ----------------------------------------------------------------------------------------------------------
BOARD = """(waiting) => { window.__fixture.board = { queue_on: false, queue: [], working: [], done: [],
  waiting: waiting.map((name) => ({ id: 'chat-' + name, title: 'Чат ' + name, project: 'shop', branch: '',
    question: { id: 'q-' + name, kind: 'approval', title: 'Выполнить команду?', detail: 'git push ' + name, partial: false } })) }; }"""


def answers(page):  # noqa: F811
    return [[row["args"]["question_id"], row["args"]["value"]] for row in page.evaluate("window.__fixture.calls") if row["method"] == "answer"]


def middle(node):
    box = node.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def still(node):
    """Its middle once it stands: a window goes back to its place after the hand has left it."""
    was = None
    while (now := middle(node)) != was:
        was = now
        node.page.wait_for_timeout(120)
    return now


@pytest.fixture
def board(page):  # noqa: F811
    """The board with two chats that wait. The one that is answered no longer waits, as in the app."""
    setting(page, task_board=True)
    page.evaluate(BOARD, ["Альфа", "Бета"])
    page.locator("#tasks-link").click()
    cards = page.locator('[data-column="waiting"] .board-card')
    expect(cards).to_have_count(2)
    page.cards = cards
    return page


def test_the_command_of_another_chat_is_not_allowed_by_a_second_press(board):
    """The card that was answered stays where it is, with what was said, for as long as the pointer is over the column."""
    allow = board.cards.nth(0).get_by_role("button", name="Разрешить")
    x, y = middle(allow)
    before = [card.bounding_box() for card in board.cards.all()]
    board.mouse.click(x, y)
    board.evaluate(BOARD, ["Бета"])
    for pause in (30, 700, 1500, 2300):  # the window asks the app again every two seconds
        board.wait_for_timeout(pause)
        board.mouse.click(x, y)
    assert answers(board) == [["q-Альфа", "y"]]
    expect(board.locator(".tasks-modal")).to_be_visible()  # and no chat was opened by it
    expect(board.cards.nth(0)).to_have_class(re.compile(r"\bgone\b"))
    expect(board.cards.nth(0)).to_contain_text("Разрешено")
    assert [card.bounding_box() for card in board.cards.all()] == before
    # What comes meanwhile comes last.
    board.evaluate(BOARD, ["Гамма", "Бета"])
    expect(board.cards).to_have_count(3, timeout=4000)
    expect(board.cards.locator("strong")).to_have_text(["Чат Альфа", "Чат Бета", "Чат Гамма"])
    expect(board.locator('[data-column="waiting"] header small')).to_have_text("2")
    # One that was answered elsewhere keeps its place too, and says so.
    board.evaluate(BOARD, ["Гамма"])
    expect(board.cards.nth(1)).to_contain_text("Этот вопрос уже закрыт", timeout=4000)
    # The hand goes away: they go too.
    board.mouse.move(x, 4)
    expect(board.cards.locator("strong")).to_have_text(["Чат Гамма"])
    board.cards.nth(0).get_by_role("button", name="Отклонить").click()
    assert answers(board)[-1] == ["q-Гамма", "n"]


def test_a_card_answered_from_the_keyboard_keeps_its_place_and_the_focus_goes_on(board):
    board.cards.nth(0).get_by_role("button", name="Разрешить").focus()
    board.keyboard.press("Enter")
    board.evaluate(BOARD, ["Бета"])
    expect(board.cards.nth(0)).to_contain_text("Разрешено")
    assert board.evaluate("document.activeElement.closest('.tasks-modal') !== null")
    board.keyboard.press("Enter")
    assert answers(board) == [["q-Альфа", "y"]]
    for _step in range(4):
        if board.evaluate("document.activeElement.dataset.question") == "q-Бета":
            break
        board.keyboard.press("Tab")
    assert board.evaluate("document.activeElement.dataset.question") == "q-Бета"


TASK = {"prompt": "Собери сводку", "repeat": "daily", "time": "03:00", "date": "", "days": [], "day": 1, "every": 60, "target": "new", "session_id": "", "folder": "", "enabled": True}
HOOK = {"event": "pre_tool_use", "command": "python check.py", "timeout": 30, "enabled": True}
THREE = ("Раз", "Два", "Три")
LISTS = {  # the page of Settings, the button, what is in the list
    "rules": ("permissions", "rule-remove", {"permission_deny": ["write_file(.env)", "read_file(secrets/**)", "run_command(git push*)"]}),
    "rules above other rules": ("permissions", "rule-remove", {"permission_ask": ["run_command(git push*)"], "permission_deny": ["write_file(.env)", "read_file(secrets/**)"]}),
    "prompts": ("prompts", "prompt-delete", {"custom_prompts": [{"id": f"own-{n}", "kind": "system", "name": n, "description": "", "text": n, "icon": "quote", "home": False} for n in THREE]}),
    "commands": ("commands", "command-delete", {"custom_commands": [{"name": f"do-{at}", "description": n, "text": n, "action": "send"} for at, n in enumerate(THREE)]}),
    "schedules": ("schedules", "schedule-remove", {"schedules": [{"id": n, "name": n, **TASK} for n in THREE]}),
    "tray": ("tray", "tray-remove", {"tray_enabled": True, "tray_items": [{"id": n, "label": n, "action": "url", "value": "https://example.com"} for n in THREE]}),
    "hooks": ("hooks", "hook-remove", {"hooks_enabled": True, "hooks": [{"id": n, "match": "write_file", **HOOK} for n in THREE]}),
    "tools of a hook": ("hooks", "hook-drop", {"hooks_enabled": True, "hooks": [{"id": "one", "match": "write_file|edit_file|run_command", **HOOK}]}),
    "models": ("external", "ext-remove", {"external_agents_enabled": True, "external_agents": [{"id": n, "name": n, "host": "http://127.0.0.1:9/v1", "model": "m", "description": "", "access": "read"} for n in THREE]}),
    "search services": ("research", "research-service-remove", {"research_services": [{"id": n, "name": n, "url": "http://127.0.0.1:9/?q={query}", "enabled": True} for n in THREE]}),
    "own keys": ("shortcuts", "own-key-remove", {"own_shortcuts": [{"id": n, "keys": f"Alt+{at}", "action": "url", "value": "https://example.com"} for at, n in enumerate(THREE, 1)]}),
}


@pytest.mark.parametrize("name", LISTS)
def test_a_double_click_takes_one_row_of_a_list(page, name):  # noqa: F811
    """The next row comes to where the last one was, with its own bin: it stays."""
    tab, action, values = LISTS[name]
    setting(page, **values)
    page.locator('[data-action="settings"]').first.click()
    page.locator(f'#settings-nav-tabs [data-tab="{tab}"]').click()
    bins = page.locator(f'.settings-modal [data-action="{action}"]')
    expect(bins.nth(1)).to_be_attached()
    count = bins.count()
    bins.first.scroll_into_view_if_needed()
    x, y = middle(bins.first)
    page.mouse.dblclick(x, y)
    page.wait_for_timeout(600)
    page.mouse.click(x, y)
    page.wait_for_timeout(100)
    assert bins.count() == count - 1


@pytest.mark.parametrize("size", [(1440, 940), (1000, 620)])
@pytest.mark.parametrize("language", ["ru", "de", "ar"])
def test_a_switch_does_not_move_from_its_own_press(page, language, size):  # noqa: F811
    """"Changed · put back" comes into the line of its name, where its place is kept: neither it nor those under it move."""
    page.set_viewport_size({"width": size[0], "height": size[1]})
    setting(page, language=language)
    page.locator('[data-action="settings"]').first.click()
    places = lambda: page.locator("#settings-main input.switch").evaluate_all("(all) => all.map((one) => [one.id, one.getBoundingClientRect().x, one.getBoundingClientRect().y])")  # noqa: E731
    for tab in ("general", "appearance"):
        page.locator(f'#settings-nav-tabs [data-tab="{tab}"]').click()
        row = page.locator("#settings-main .setting-toggle:has(.setting-changed)").first
        row.scroll_into_view_if_needed()
        mark, before, (x, y) = row.locator(".setting-changed"), places(), middle(row.locator("input.switch"))
        shown = mark.is_visible()
        for changed in (not shown, shown, not shown):
            page.mouse.click(x, y)
            expect(mark).to_be_visible() if changed else expect(mark).to_be_hidden()
            assert places() == before


UNDER = "([x, y, action, key, step]) => document.elementFromPoint(x, y)?.closest(`[data-action=\"${action}\"][data-key=\"${key}\"][data-step=\"${step}\"]`) != null"


@pytest.mark.parametrize("size", [(1440, 940), (1000, 620)])
def test_larger_and_smaller_stay_under_the_pointer(page, size):  # noqa: F811
    """The window they are in changes its own size with every press: it moves, and not the button; and goes back once the hand
    has left."""
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.locator('[data-action="settings"]').first.click()
    page.locator('#settings-nav-tabs [data-tab="accessibility"]').click()
    window, home = page.locator(".settings-modal"), lambda: page.locator(".settings-modal").evaluate("(node) => getComputedStyle(node).translate")
    for key, step, last in (("ui_scale", 10, "200"), ("ui_scale", -10, "70"), ("font_size", 1, "24"), ("font_size", -1, "10"), ("line_spacing", 10, "200"), ("line_spacing", -10, "80")):
        button = page.locator(f'[data-action="size-step"][data-key="{key}"][data-step="{step}"]')
        button.scroll_into_view_if_needed()
        x, y = middle(button)
        for _press in range(15):
            page.mouse.click(x, y)
            assert page.evaluate(UNDER, [x, y, "size-step", key, str(step)]), (key, step, page.locator(f"#setting-{key}").input_value())
        assert page.locator(f"#setting-{key}").input_value() == last
        page.mouse.move(4, 4)
        page.wait_for_function("getComputedStyle(document.querySelector('.settings-modal')).translate === 'none'")
        # Back at the usual size for the next one.
        page.locator(f'[data-action="setting-reset"][data-key="{key}"]').click()
        box = window.bounding_box()
        assert abs(box["x"] + box["width"] / 2 - size[0] / 2) < 2 and home() == "none"


def test_the_first_setup_keeps_its_size_buttons_under_the_pointer(page):  # noqa: F811
    page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    page.reload()
    page.wait_for_function("window.agentSimReady === true")
    for key, step, last in (("ui_scale", 10, "160%"), ("font_size", 1, "21")):
        button = page.locator(f'.setup-modal [data-action="setup-size"][data-key="{key}"][data-step="{step}"]')
        button.scroll_into_view_if_needed()
        x, y = still(button)
        for _press in range(6):
            page.mouse.click(x, y)
            assert page.evaluate(UNDER, [x, y, "setup-size", key, str(step)])
        expect(page.locator(f'[data-setup-value="{key}"]')).to_have_text(last)
        page.mouse.move(4, 4)


def test_the_buttons_of_a_prompt_stay_where_they_are(page):  # noqa: F811
    """Taken off the start page, a prompt of the app gets a button of its own to be put back as it was: the pin stays under the hand."""
    page.locator('[data-action="settings"]').first.click()
    page.locator('#settings-nav-tabs [data-tab="prompts"]').click()
    card = page.locator('.prompt-card:has([data-action="prompt-home"])').first
    places = lambda: [card.locator(f'[data-action="prompt-{name}"]').bounding_box() for name in ("home", "edit", "delete")]  # noqa: E731
    card.scroll_into_view_if_needed()
    expect(card.locator('[data-action="prompt-reset"]')).to_have_count(0)
    before, (x, y) = places(), middle(card.locator('[data-action="prompt-home"]'))
    page.mouse.click(x, y)
    expect(card.locator('[data-action="prompt-reset"]')).to_have_count(1)
    assert places() == before
    pinned = card.locator('[data-action="prompt-home"]').get_attribute("class")
    page.mouse.click(x, y)
    expect(card.locator('[data-action="prompt-home"]')).not_to_have_class(pinned)
    expect(page.locator("#prompt-editor")).to_have_count(0)


WINDOWS = {"settings": '[data-action="settings"]', "tasks": "#tasks-link", "library": "#library-link", "notes": '[data-action="bookmarks-open"]', "memory": '[data-action="notebook"]'}
COVERED = """() => { const told = document.querySelector('#toasts').getBoundingClientRect(), window_ = [...document.querySelectorAll('.modal')].pop();
  const over = (one, other) => one.left < other.right - 1 && one.right > other.left + 1 && one.top < other.bottom - 1 && one.bottom > other.top + 1;
  return [...window_.querySelectorAll('button, input, select, textarea, summary, a[href], [data-action]')].filter((node) => { let box = node.getBoundingClientRect();
    for (let around = node.parentElement; around && window_.contains(around); around = around.parentElement) // what is scrolled out of sight is not covered
      if (getComputedStyle(around).overflowY !== 'visible') { const edge = around.getBoundingClientRect(); box = new DOMRect(box.left, Math.max(box.top, edge.top), box.width, Math.min(box.bottom, edge.bottom) - Math.max(box.top, edge.top)); }
    return node.getClientRects().length && box.height > 0 && over(told, box); }).map((node) => node.outerHTML.slice(0, 90)); }"""


@pytest.mark.parametrize("size", [(1820, 960), (1280, 800), (1000, 620)])
@pytest.mark.parametrize("language", ["ru", "de", "ar"])
def test_a_message_lies_over_no_button_of_the_window_it_speaks_about(page, size, language):  # noqa: F811
    """Where a window fills the screen it stands in the free middle of its head: the page that it is about goes by under
    everything else, with the button that is to be pressed again."""
    page.set_viewport_size({"width": size[0], "height": size[1]})
    setting(page, language=language, task_board=True, project_library=True)
    for name, link in WINDOWS.items():
        page.evaluate("(link) => document.querySelector(link).click()", link)
        expect(page.locator(".modal").last).to_be_visible()
        for words in ("Не похоже на JSON темы: Unexpected token", "Не удалось сохранить: файл занят другой программой, закрой её и попробуй ещё раз"):
            page.evaluate("(words) => window.__fixture.send('toast', words)", words)
            expect(page.locator("#toasts .toast")).to_have_count(1)
            page.wait_for_timeout(60)
            assert page.evaluate(COVERED) == [], (name, words)
            box = page.locator("#toasts .toast").bounding_box()
            assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= size[0] and box["y"] + box["height"] <= size[1]
            page.locator("#toasts .toast-close").click()
        page.keyboard.press("Escape")
        expect(page.locator(".modal")).to_have_count(0)


def test_a_themes_mistake_is_said_at_its_field(page):  # noqa: F811
    page.locator('[data-action="settings"]').first.click()
    page.locator('#settings-nav-tabs [data-tab="appearance"]').click()
    field = page.locator("#theme-paste")
    field.fill('{"name": ')
    page.locator('[data-action="theme-import"]').click()
    expect(page.locator(".field-wrong")).to_contain_text("Не похоже на JSON темы")
    expect(field).to_be_focused()
    expect(page.locator("#toasts .toast")).to_have_count(0)
    # So is what the app refuses in it.
    reply(page, "return method === 'theme_check' ? { error: 'accent: write a colour as #1f883d' } : null;")
    field.fill('{"name": "Моя", "colors": {"accent": "оранжевый"}}')
    expect(page.locator(".field-wrong")).to_have_count(0)
    page.locator('[data-action="theme-import"]').click()
    expect(page.locator(".field-wrong")).to_have_text("accent: write a colour as #1f883d")
    expect(page.locator("#toasts .toast")).to_have_count(0)


def test_a_link_pressed_twice_presses_nothing_on_the_page_it_opens(page):  # noqa: F811
    """Links are pressed twice by habit. Here the other page has its main switch where the link was: it is saved at once, and
    the app begins to listen."""
    setting(page, hooks_enabled=True)
    page.locator('[data-action="settings"]').first.click()
    page.locator('#settings-nav-tabs [data-tab="hooks"]').click()
    link = page.locator('#settings-main [data-action="settings-tab"][data-tab="webhooks"]')
    link.scroll_into_view_if_needed()
    x, y = middle(link)
    page.mouse.click(x, y)
    switch = page.locator('.channel-flag input.switch').first
    expect(switch).to_be_attached()
    for pause in (100, 500):
        page.wait_for_timeout(pause)
        page.mouse.click(x, y)
        page.wait_for_timeout(100)
        assert not switch.is_checked()
    assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('.channel-flag')", [x, y])  # it is there indeed
    page.wait_for_timeout(SEEN)
    page.mouse.click(x, y)
    expect(switch).to_be_checked()


ORDER = "() => [...document.querySelectorAll('.session-row')].map((one) => one.dataset.id)"
LIVES = "(id) => { const f = window.__fixture; f.send('session_summary', { id, title: 'Разговор ' + id, project: 'C:/projects/shop', status: 'running', updated: new Date().toISOString(), created: new Date().toISOString() }); }"


@pytest.fixture
def chats(page):  # noqa: F811
    page.evaluate(ROWS, [{"id": str(number), "title": f"Разговор {number}"} for number in range(1, 7)])
    expect(page.locator(".session-row")).to_have_count(7)
    rows_places(page)  # drawn, with the sizes the rows really have
    return page


def test_a_chat_does_not_leave_from_under_the_hand(chats):
    """Another one begins to work, and one more is born: what goes on is told where they stand, and they go up when the hand has gone."""
    before = chats.evaluate(ORDER)
    x, y = middle(row(chats, "2"))
    chats.mouse.move(x, y)
    chats.evaluate(LIVES, "6")
    chats.evaluate(LIVES, "new")
    expect(row(chats, "6").locator(".row-running")).to_be_visible()
    assert chats.evaluate(ORDER) == before
    chats.mouse.click(x, y)
    chats.wait_for_function("window.__fixture.calls.some((row) => row.method === 'get_session')")
    assert [one["args"]["id"] for one in chats.evaluate("window.__fixture.calls") if one["method"] == "get_session"][-1] == "2"
    chats.mouse.move(900, 500)
    assert chats.evaluate(ORDER)[:2] == ["new", "6"]


@pytest.mark.parametrize("moves", [True, False])
def test_a_new_chat_is_seen_though_the_pointer_was_left_over_the_list(chats, moves):
    """A chat was opened there and is read for minutes: one that a schedule begins is not kept from its owner. A hand that
    goes on moving over the list is still choosing."""
    before = chats.evaluate(ORDER)
    x, y = middle(row(chats, "2"))
    chats.mouse.move(x, y)
    chats.evaluate(LIVES, "new")
    assert chats.evaluate(ORDER) == before
    for step in range(13):
        if moves:
            chats.mouse.move(x + step % 2 * 3, y)
        chats.wait_for_timeout(500)
    assert (chats.evaluate(ORDER) == before) is moves
    if not moves:
        assert chats.evaluate(ORDER)[0] == "new"
        # And later ones come at once: the hand is still there and does nothing.
        chats.evaluate(LIVES, "newer")
        assert chats.evaluate(ORDER)[:2] == ["newer", "new"]


def test_a_press_as_the_list_settles_opens_no_other_chat(chats):
    """The rows move under the pointer that lay there: what has come under it takes no press for its first second."""
    x, y = middle(row(chats, "2"))
    chats.mouse.move(x, y)
    chats.evaluate(LIVES, "new")
    chats.wait_for_function("document.querySelector('.session-row').dataset.id === 'new'", timeout=9000)
    chats.wait_for_timeout(150)
    chats.mouse.click(x, y)
    chats.wait_for_timeout(200)
    assert not [one for one in chats.evaluate("window.__fixture.calls") if one["method"] == "get_session"]
    chats.wait_for_timeout(SEEN)
    chats.mouse.click(x, y)
    chats.wait_for_function("window.__fixture.calls.some((row) => row.method === 'get_session')")


def test_the_list_settles_when_the_hands_are_on_the_keys(chats):
    """A pointer left lying over it while a message is written aims at nothing. Of a hand that holds Ctrl for a press that is not said."""
    before = chats.evaluate(ORDER)
    chats.mouse.move(*middle(row(chats, "2")))
    chats.evaluate(LIVES, "6")
    chats.keyboard.down("Control")
    chats.keyboard.up("Control")
    assert chats.evaluate(ORDER) == before
    chats.locator("#prompt").focus()
    chats.keyboard.press("a")
    assert chats.evaluate(ORDER)[0] == "6"


def test_the_keyboard_goes_along_with_its_row(chats):
    """It needs no order that stands still: Enter opens the chat that has the focus, wherever it has gone."""
    chats.keyboard.press("Tab")
    row(chats, "2").focus()
    chats.evaluate(LIVES, "new")
    assert chats.evaluate(ORDER)[0] == "new"
    expect(row(chats, "2")).to_be_focused()


@pytest.mark.parametrize("width", [1820, 1000])
def test_the_bar_of_chosen_chats_moves_no_row(chats, width):
    """It stands where the heading of the list stood: a second press in the same place lets the chat go, and takes no other."""
    chats.set_viewport_size({"width": width, "height": 940})
    before = [place[:3] for place in rows_places(chats)]
    x, y = middle(row(chats, "2"))
    for number in (1, 0, 1):
        chats.keyboard.down("Control")
        chats.mouse.click(x, y)
        chats.keyboard.up("Control")
        expect(chats.locator(".session-row.selected")).to_have_count(number)
        assert [place[:3] for place in rows_places(chats)] == before
    expect(chats.locator(".sidebar-section-title")).to_be_hidden()
    bar, title = chats.locator("#bulk-bar").bounding_box(), chats.locator(".sidebar-section-title").bounding_box()
    assert title["y"] - 1 <= bar["y"] <= title["y"] + 4 and bar["y"] + bar["height"] <= before[0][1] + 1
    # Chosen again, it has its buttons again; the number is seen whole beside them, and all of it is inside.
    inside = """(node) => [...node.children, node.querySelector('b')].filter((one) => one.getClientRects().length).every((one) => { const [own, around] = [one, one.localName === 'b' ? one.parentElement : node].map((each) => each.getBoundingClientRect());
      return own.left >= around.left - .5 && own.right <= around.right + .5; })"""
    assert chats.locator("#bulk-bar").evaluate(inside)


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    expect(page.locator("#messages")).to_be_visible()


ASK = """([id, kind]) => { const f = window.__fixture; f.session.status = 'waiting'; f.session.question = { id, kind, message: 'Можно?',
  options: kind === 'text' ? ['Первый', 'Второй'] : [], view: kind === 'text' ? null : { title: 'Выполнить команду?', rows: [['$', 'git push ' + id]], notes: [], options: {} } };
  f.send('session', f.session); }"""


@pytest.mark.parametrize("kind, button, key", [("approval", '[data-value="y"]', "Enter"), ("text", ".question-option", "1")])
def test_a_card_that_has_just_come_is_there_to_be_read(page, kind, button, key):  # noqa: F811
    """The next question stands where the last one stood: neither a press nor a key answers it in its first second."""
    open_chat(page)
    page.evaluate(ASK, ["one", kind])
    first = page.locator("#question " + button).first
    expect(first).to_be_disabled()
    expect(first).to_be_enabled()
    x, y = middle(first)
    page.mouse.click(x, y)
    assert [row[0] for row in answers(page)] == ["one"]
    page.wait_for_timeout(700)
    page.evaluate(ASK, ["two", kind])
    expect(page.locator("#question")).to_have_attribute("data-id", "two")
    page.mouse.click(x, y)
    page.locator("#question " + button).first.focus()
    page.locator("body").press(key)
    page.wait_for_timeout(300)
    page.mouse.click(x, y)
    page.locator("body").press(key)
    assert [row[0] for row in answers(page)] == ["one"]
    expect(first).to_be_enabled()
    if key == "1":
        page.locator("body").press(key)
    else:
        page.mouse.click(x, y)
    page.wait_for_function("window.__fixture.calls.filter((row) => row.method === 'answer').length === 2")
    assert [row[0] for row in answers(page)] == ["one", "two"]


def test_a_double_click_sends_a_message_and_does_not_take_it_back(page):  # noqa: F811
    open_chat(page)
    page.evaluate("window.__fixture.settings.send_delay_ms = 3000; window.__fixture.send('settings', window.__fixture.settings)")
    page.locator("#prompt").fill("Проверь вход")
    page.locator("#send-button").dblclick()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'send')")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__fixture.calls.filter((row) => ['send', 'interrupt'].includes(row.method)).map((row) => row.method)") == ["send"]
    expect(page.locator("#prompt")).to_have_value("")
    page.locator("#send-button").click()  # a press of its own does
    expect(page.locator("#prompt")).to_have_value("Проверь вход")


def test_a_pointer_at_rest_costs_nothing_while_an_answer_is_written(page):  # noqa: F811
    """The guard asks where things stand only when somebody presses."""
    open_chat(page)
    page.locator("#messages").hover()
    asked = page.evaluate("""async () => { const own = Document.prototype.elementFromPoint; let asked = 0;
      Document.prototype.elementFromPoint = function (...at) { if (new Error().stack.includes('aim.js')) asked++; return own.apply(this, at); };
      const f = window.__fixture, last = { id: 'written', role: 'assistant', complete: false, blocks: [{ type: 'content', text: '' }] };
      f.session.messages.push(last); f.session.status = 'running';
      for (let line = 0; line < 60; line++) { last.blocks[0].text += `Строка ${line} ответа, который пишется.\\n\\n`; f.send('session', structuredClone(f.session)); await new Promise(requestAnimationFrame); }
      Document.prototype.elementFromPoint = own; return asked; }""")
    assert asked == 0
