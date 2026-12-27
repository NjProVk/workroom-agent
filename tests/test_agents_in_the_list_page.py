"""The list of chats says how many subagents of each chat work: in words under the title, with a sign and a number where a
row has one line only, and nothing in the list moves when they start and end."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402

ROWS = """(rows) => { const f = window.__fixture, now = Date.now();
  f.settings.workspaces = [{ id: 'space', name: 'Atlas', folders: ['C:/projects/atlas'] }]; f.settings.collapsed_workspaces = []; f.send('settings', f.settings);
  rows.forEach((row, at) => f.send('session_summary', { title: 'Проверка корзины перед выпуском', description: '', project: 'C:/projects/shop', workspace_id: '', pinned: false, archived: false, status: 'idle',
    unread: false, agents_running: 0, created: new Date(now - 9e6).toISOString(), updated: new Date(now - (at + 5) * 60000).toISOString(), ...row })); }"""
CHANGE = "(row) => window.__fixture.send('session_summary', row)"
PLACES = """() => [...document.querySelectorAll('.session-row, .workspace-row')].map((row) => { const at = row.getBoundingClientRect(), time = row.querySelector('time')?.getBoundingClientRect();
  return [row.dataset.id || row.dataset.workspace, at.top, at.height, time?.left, time?.top]; })"""
# What the browser itself has seen move on the screen since then. A row that is not drawn yet has a size for want of a better one.
WATCH = "() => { window.moved = []; new PerformanceObserver((list) => window.moved.push(...list.getEntries().map((one) => one.value))).observe({ type: 'layout-shift' }); }"
FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 60))))"


def places(page):  # noqa: F811
    page.evaluate(FRAMES)
    return page.evaluate(PLACES)


def row(page, name):  # noqa: F811
    return page.locator(f'.session-row[data-id="{name}"]')


def test_a_chat_says_in_words_how_many_of_its_subagents_work(page):  # noqa: F811
    page.evaluate(ROWS, [{"id": "busy", "status": "running", "agents_running": 3}, {"id": "answered", "agents_running": 1}, {"id": "asks", "status": "waiting", "agents_running": 5}, {"id": "quiet"}])
    expect(row(page, "busy").locator("small")).to_have_text("shop3 субагента")
    label = row(page, "busy").locator(".row-agents")
    expect(label).to_have_attribute("title", "Сейчас работают субагенты: 3")
    expect(row(page, "asks").locator(".row-agents")).to_have_text("5 субагентов")
    expect(row(page, "asks").locator(".row-state.waiting")).to_be_visible()  # your word is asked for: more than their number
    # The main agent has answered and one goes on: the chat is not asleep.
    expect(row(page, "answered").locator(".row-agents")).to_have_text("1 субагент")
    expect(row(page, "answered").locator(".row-running")).to_have_attribute("title", "Сейчас работают субагенты: 1")
    expect(row(page, "quiet").locator(".row-agents, .row-running")).to_have_count(0)
    # It asks for your word: that is told first, though the main agent waits for nothing.
    page.evaluate(CHANGE, {"id": "answered", "asks": True})
    expect(row(page, "answered").locator(".row-state.waiting")).to_have_attribute("title", "Ожидает твоего решения")
    expect(row(page, "answered").locator(".row-running")).to_have_count(0)
    page.evaluate(CHANGE, {"id": "answered", "asks": False, "agents_running": 0})
    expect(row(page, "answered").locator(".row-agents, .row-running, .row-state")).to_have_count(0)


@pytest.mark.parametrize("width", [1820, 720])
def test_nothing_in_the_list_moves_when_subagents_start_and_end(page, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 960})
    page.evaluate(ROWS, [{"id": "busy", "status": "running", "project": "C:/projects/internet-magazin-na-dvuh-serverah-v-kieve"}, {"id": "answered"},
                         {"id": "inside", "workspace_id": "space", "status": "running"}, {"id": "beside", "workspace_id": "space"}, {"id": "quiet"}])
    before = places(page)
    assert len(before) >= 6
    page.evaluate(WATCH)
    for name in ("busy", "answered", "inside"):
        page.evaluate(CHANGE, {"id": name, "agents_running": 12})
    expect(row(page, "inside").locator(".row-agents")).to_be_visible()
    assert places(page) == before
    # A long name of the project gives way, the number is whole.
    assert row(page, "busy").locator(".row-agents").evaluate("(node) => node.scrollWidth <= node.clientWidth + 1 && node.getBoundingClientRect().right <= node.closest('.session-row-text').getBoundingClientRect().right + 1")
    assert row(page, "busy").locator("small span").evaluate("(node) => node.scrollWidth > node.clientWidth")
    for name in ("busy", "answered", "inside"):
        page.evaluate(CHANGE, {"id": name, "agents_running": 0})
    expect(page.locator(".row-agents")).to_have_count(0)
    assert places(page) == before
    assert page.evaluate("window.moved") == []
    # The watch itself sees a row that grows.
    page.add_style_tag(content='.session-row[data-id="busy"] { padding-block: 24px; }')
    page.evaluate(FRAMES)
    assert page.evaluate("window.moved.length") > 0


def test_a_row_of_one_line_has_the_sign_of_the_subagents_tab(page):  # noqa: F811
    page.evaluate(ROWS, [{"id": "inside", "workspace_id": "space", "status": "running", "agents_running": 2}])
    mark = row(page, "inside").locator(".row-agents")
    expect(mark).to_have_text("2")
    expect(mark).to_have_attribute("title", "Сейчас работают субагенты: 2")
    expect(mark).to_have_attribute("aria-label", "Сейчас работают субагенты: 2")
    drawn = "(node) => node.querySelector('svg').innerHTML"
    assert mark.evaluate(drawn) == page.locator('.details-tabs [data-tab="subagents"]').evaluate(drawn)


def test_a_folded_workspace_says_what_goes_on_in_it(page):  # noqa: F811
    page.evaluate(ROWS, [{"id": "inside", "workspace_id": "space"}, {"id": "beside", "workspace_id": "space"}])
    fold = "(on) => { const f = window.__fixture; f.settings.collapsed_workspaces = on ? ['space'] : []; f.send('settings', f.settings); }"
    page.evaluate(fold, True)
    said, words = page.locator('.workspace-row[data-workspace="space"] small'), page.locator('.workspace-row[data-workspace="space"] .row-agents')
    expect(said).to_have_text("atlas")
    height = page.locator(".workspace-row").bounding_box()["height"]
    for change, text in (({"id": "inside", "unread": True}, "Новый ответ"), ({"id": "beside", "agents_running": 1}, "Агент работает"), ({"id": "beside", "asks": True}, "Ждёт ответа"), ({"id": "beside", "asks": False}, "Агент работает"), ({"id": "inside", "status": "waiting"}, "Ждёт ответа")):
        page.evaluate(CHANGE, change)
        expect(words).to_have_text(text)
        assert page.locator(".workspace-row").bounding_box()["height"] == height
    # The buttons that come with the pointer push nothing along.
    page.mouse.move(900, 500)
    at = words.bounding_box()["x"]
    page.locator(".workspace-row").hover()
    assert words.bounding_box()["x"] == at
    page.evaluate(fold, False)  # its chats are seen now and speak for themselves
    expect(said).to_have_text("atlas")


def test_the_open_chat_and_the_one_beside_it_keep_their_numbers(page):  # noqa: F811
    show = "(count) => { const f = window.__fixture; f.session.agents_running = count; f.emit(); }"
    here = row(page, "fixture-session").locator(".row-agents")
    page.evaluate(show, 2)
    expect(here).to_have_text("2 субагента")
    page.evaluate("() => { const s = window.__fixture.session; window.__fixture.send('session_delta', { id: s.id, status: s.status, message_count: s.messages.length, agents_running: 1 }); }")
    expect(here).to_have_text("1 субагент")
    page.evaluate(show, 0)
    expect(here).to_have_count(0)


def test_in_arabic_the_line_goes_the_other_way_and_a_latin_name_loses_its_end(page):  # noqa: F811
    setting(page, language="ar")
    page.evaluate(ROWS, [{"id": "long", "project": "C:/projects/internet-shop-on-two-servers-in-kyiv", "agents_running": 3}, {"id": "short", "agents_running": 1}])
    short = [row(page, "short").locator(".row-place " + part).bounding_box()["x"] for part in ("> span", ".row-agents")]
    assert short[0] > short[1]
    seen = row(page, "long").locator(".row-place > span").evaluate("""(node) => { const box = node.getBoundingClientRect(), at = (index) => { const range = document.createRange(); range.setStart(node.firstChild, index); range.setEnd(node.firstChild, index + 1); return range.getBoundingClientRect(); };
      return { cut: node.scrollWidth > node.clientWidth + 1, first: at(0).left - box.left, last: at(node.firstChild.length - 1).right - box.right }; }""")
    assert seen["cut"] and seen["first"] >= -1 and seen["last"] > 0, seen
