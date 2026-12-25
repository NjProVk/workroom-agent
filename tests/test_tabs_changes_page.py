"""Tabs above the chat: the browser's side, pinning a subagent tab, the changes in a tab of their
own, and the settings for them (background MCP calls, the shortcut without a console)."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    # Loaded: what the test sends next is for the open chat, not for the one before it.
    expect(page.locator('#session-topline')).to_be_visible()


def open_browser_tab(page):  # noqa: F811
    page.evaluate("() => { window.__fixture.browserStarted = true; window.__fixture.emit(); }")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    expect(page.locator('#details-content .browser-image')).to_be_visible()  # the panel is drawn
    page.locator('#details-content [data-browser="open-page"]').click()
    expect(page.locator('[data-action="browser-tab"]')).to_have_count(1)


def add_subagents(page, *names):  # noqa: F811
    page.evaluate("""(names) => { const s = window.__fixture.session; s.subagents = {};
      names.forEach((name, index) => { s.subagents['a' + index] = { id: 'a' + index, name, agent: 'general-purpose',
        status: 'completed', task: 'Task ' + name, messages: [] }; });
      window.__fixture.emit(); }""", list(names))


def test_the_browser_tab_keeps_to_the_side_chosen(page):  # noqa: F811
    open_chat(page)
    add_subagents(page, *[f"agent-{n}" for n in range(12)])
    open_browser_tab(page)
    expect(page.locator('#tabs-left [data-action="browser-tab"]')).to_be_visible()
    # Right-click: keep it on the right, at the edge; it is saved for next time.
    page.locator('#tabs-left [data-tab-key="browser"]').click(button="right")
    page.locator('#popover [data-action="tab-side"][data-side="right"]').click()
    expect(page.locator('#tabs-right [data-action="browser-tab"]')).to_be_visible()
    assert page.evaluate("window.__fixture.settings.browser_tab_side") == "right"
    # However far the subagent tabs scroll, it stays in view at the right edge.
    page.locator('#agent-tabs').evaluate("node => { node.scrollLeft = node.scrollWidth; }")
    box, row = page.locator('#tabs-right').bounding_box(), page.locator('.surface-tabs').bounding_box()
    assert box["x"] + box["width"] <= row["x"] + row["width"] + 1 and box["x"] > row["x"] + row["width"] / 2
    page.locator('#agent-tabs').evaluate("node => { node.scrollLeft = 0; }")
    expect(page.locator('#tabs-right [data-action="browser-tab"]')).to_be_in_viewport()
    # And from the settings back to the left.
    setting(page, browser_tab_side="left")
    expect(page.locator('#tabs-left [data-action="browser-tab"]')).to_be_visible()


def test_the_browser_tab_stays_until_it_is_closed(page):  # noqa: F811
    """The agent closed its browser, or another chat was looked at meanwhile, and the tab had to be brought back by hand."""
    open_chat(page)
    open_browser_tab(page)
    tab = page.locator('[data-action="browser-tab"]')
    # The agent ends its turn and closes the browser: an empty tab, but a tab.
    page.evaluate("() => { window.__fixture.browserStarted = false; window.__fixture.session.status = 'completed'; window.__fixture.emit(); }")
    expect(page.locator('#browser-tab-content .browser-empty')).to_be_visible()
    expect(tab).to_have_count(1)
    # Another chat, a new one and back: it opens on the conversation, and the tab is at its place.
    page.evaluate("""() => { const f = window.__fixture; f.sessions.push({ ...f.sessions[0], id: 'other', title: 'Another chat' }); f.send('session_summary', f.sessions.at(-1)); }""")
    page.locator('[data-action="session"][data-id="other"]').click()
    expect(page.locator('#session-title')).to_contain_text('Another')
    expect(tab).to_have_count(1)
    expect(page.locator('#browser-tab-content')).to_be_hidden()
    page.locator('[data-action="new"]').first.click()
    open_chat(page)
    expect(tab).to_have_count(1)
    tab.click()
    expect(page.locator('#browser-tab-content')).to_be_visible()
    # After a restart too.
    page.reload()
    page.wait_for_function("window.agentSimReady === true")
    open_chat(page)
    expect(tab).to_have_count(1)
    # Closed by the user, it is gone for good.
    page.locator('[data-action="browser-tab-close"]').click()
    expect(tab).to_have_count(0)
    page.reload()
    page.wait_for_function("window.agentSimReady === true")
    open_chat(page)
    expect(tab).to_have_count(0)


def test_a_subagent_tab_is_pinned_with_a_right_click(page):  # noqa: F811
    open_chat(page)
    add_subagents(page, "reviewer", "tests", "docs")
    tab = page.locator('[data-tab-key="agent:tests"]')
    expect(page.locator('#agent-tabs [data-tab-key="agent:tests"]')).to_be_visible()
    tab.click(button="right")
    page.locator('#popover [data-action="tab-pin"][data-side="left"]').click()
    expect(page.locator('#tabs-left [data-tab-key="agent:tests"]')).to_be_visible()
    expect(page.locator('#tabs-left [data-tab-key="agent:tests"] .tab-pin')).to_be_visible()
    # Pinned: no close button, it stays; the others still scroll.
    expect(page.locator('#tabs-left [data-tab-key="agent:tests"] .tab-close')).to_have_count(0)
    expect(page.locator('#agent-tabs .agent-tab')).to_have_count(2)
    pins = page.evaluate("window.__fixture.settings.pinned_tabs")
    assert pins == [{"key": "agent:tests", "side": "left", "label": "tests"}]
    # Moved to the right, then unpinned.
    page.locator('[data-tab-key="agent:tests"]').click(button="right")
    page.locator('#popover [data-action="tab-pin"][data-side="right"]').click()
    expect(page.locator('#tabs-right [data-tab-key="agent:tests"]')).to_be_visible()
    page.locator('[data-tab-key="agent:tests"]').click(button="right")
    page.locator('#popover [data-action="tab-unpin"]').click()
    expect(page.locator('#agent-tabs [data-tab-key="agent:tests"]')).to_be_visible()
    assert page.evaluate("window.__fixture.settings.pinned_tabs") == []
    # The same name in another run (or chat) is pinned too: the pin is by name.
    setting(page, pinned_tabs=[{"key": "agent:docs", "side": "right", "label": "docs"}])
    add_subagents(page, "docs")
    expect(page.locator('#tabs-right [data-tab-key="agent:docs"]')).to_be_visible()
    # A pinned tab opens its subagent as any other.
    page.locator('#tabs-right [data-action="agent-tab"]').click()
    expect(page.locator('#agent-tab-content')).to_be_visible()


def test_the_changes_open_in_a_tab_of_their_own(page):  # noqa: F811
    open_chat(page)
    page.locator('[data-action="view-session-changes"]').click()
    # The side panel, as before; its button opens the tab.
    page.locator('#details-content [data-action="changes-tab-open"]').click()
    expect(page.locator('#tabs-left [data-action="changes-tab"]')).to_contain_text('Изменения')
    content = page.locator('#changes-tab-content')
    expect(content).to_be_visible()
    expect(page.locator('#messages')).to_be_hidden()
    expect(content.locator('.changes-page-diff')).to_contain_text('Выбери файл слева')
    content.locator('[data-action="changes-tab-file"][data-path="src/search.py"]').click()
    expect(content.locator('.changes-page-file.active')).to_have_count(1)
    expect(content.locator('.changes-page-path')).to_contain_text('src/search.py')
    expect(content.locator('.diff-add').first).to_have_text('+def search_project(query):')
    # Git sees the project: its files and their difference.
    content.locator('[data-action="changes-tab-scope"][data-scope="git"]').click()
    expect(content.locator('.changes-page-branch')).to_contain_text('feature/project-search')
    expect(content.locator('.changes-page-file')).to_have_count(2)
    content.locator('[data-action="changes-tab-file"][data-path="tests/test_search.py"]').click()
    expect(content.locator('.changes-page-path')).to_contain_text('tests/test_search.py')
    assert page.evaluate("window.__fixture.calls.filter((c) => c.method === 'diff').at(-1).args.path") == "tests/test_search.py"
    # Code shows the chat again; the tab stays until closed.
    page.locator('#code-tab').click()
    expect(content).to_be_hidden()
    expect(page.locator('#messages')).to_be_visible()
    page.locator('[data-tab-key="changes"]').click(button="right")
    page.locator('#popover [data-action="changes-tab-close"]').click()
    expect(page.locator('[data-action="changes-tab"]')).to_have_count(0)


def test_a_file_opened_in_the_side_panel_follows_the_agent(page):  # noqa: F811
    """Its text stood there as it was opened, however often the agent changed the file after that."""
    open_chat(page)
    page.locator('[data-action="view-session-changes"]').first.click()
    page.evaluate("""() => { window.file = Array.from({length: 200}, (_, i) => 'line ' + i).join('\\n'); window.reads = [];
      window.__fixtureReply = (method, args) => { if (!['read_file', 'session_diff'].includes(method)) return;
        window.reads.push(args.path); return { result: { path: args.path, content: window.file } }; };
      window.changed = (path, text, mark) => { const now = window.__fixture.session.changes, row = { path, status: 'M', added: 1, removed: 1, new_bytes: 9, mark };
        window.file = text; window.__fixture.session.changes = { ...now, files: [...now.files.filter((one) => one.path !== path), row] }; window.__fixture.emit(); }; }""")
    page.locator('.details-tabs [data-tab="files"]').click()
    page.locator('#details-content [data-action="open-file"][data-path="README.md"]').click()
    panel, lines = page.locator('#details-content'), page.locator('#details-content .line-text')
    expect(lines).to_have_count(200)
    panel.evaluate("(node) => { node.scrollTop = 900; }")
    # The same counts and the same size both times: what the file holds is another thing.
    for mark, first in (("a1", "one"), ("b2", "two")):
        page.evaluate("([text, mark]) => changed('README.md', text, mark)", ["\n".join([first, *(f"row {i}" for i in range(199))]), mark])
        expect(lines.first).to_have_text(first)
    assert panel.evaluate("(node) => node.scrollTop") == 900 and page.evaluate("window.reads") == ["README.md"] * 3
    # Another file is not this one's business, and neither is an answer that goes on being written.
    page.evaluate("changed('src/other.py', 'none of it', 'c3')")
    page.evaluate("window.__fixture.emit()")
    page.wait_for_timeout(200)
    expect(lines.first).to_have_text("two")
    assert page.evaluate("window.reads.length") == 3
    # A difference opened here goes the same way.
    page.locator('#details-content [data-action="refresh-details"]').click()
    page.locator('.details-tabs [data-tab="changes"]').click()
    page.locator('#details-content [data-action="open-session-diff"][data-path="README.md"]').click()
    expect(page.locator('#details-content .diff-line')).to_have_text(["none of it"])
    page.evaluate("changed('README.md', '+new', 'd4')")
    expect(page.locator('#details-content .diff-add')).to_have_text("+new")


def test_view_changes_can_open_the_tab_and_a_diff_from_the_side_panel(page):  # noqa: F811
    open_chat(page)
    setting(page, changes_open_in_tab=True, changes_tab_side="right")
    page.locator('[data-action="view-session-changes"]').first.click()
    expect(page.locator('#tabs-right [data-action="changes-tab"]')).to_be_visible()
    expect(page.locator('#changes-tab-content')).to_be_visible()
    # A difference opened in the side panel moves to the tab with its button.
    setting(page, changes_open_in_tab=False)
    page.locator('#code-tab').click()
    page.locator('[data-action="view-session-changes"]').first.click()
    page.locator('#details-content [data-action="open-session-diff"]').click()
    page.locator('#details-content .file-back-row [data-action="changes-tab-open"]').click()
    expect(page.locator('#changes-tab-content .changes-page-path')).to_contain_text('src/search.py')
    # The chat's changes arrive while it is open: the list follows them.
    page.evaluate("""() => { const c = window.__fixture.session.changes;
      window.__fixture.session.changes = { ...c, count: 2, files: [...c.files, { path: 'src/new.py', status: 'A', added: 3, removed: 0 }] };
      window.__fixture.emit(); }""")
    expect(page.locator('#changes-tab-content .changes-page-file')).to_have_count(2)
    expect(page.locator('[data-action="changes-tab"] .tab-count')).to_have_text('2')


def test_settings_for_tabs_background_mcp_and_the_shortcut(page):  # noqa: F811
    setting(page, pinned_tabs=[{"key": "agent:tests", "side": "left", "label": "tests"}])
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    main = page.locator('#settings-main')
    expect(main).to_contain_text('Вкладки над чатом')
    expect(main.locator('.pinned-tab-row')).to_contain_text('tests')
    main.locator('[data-action="pinned-tab-remove"]').click()
    expect(main).to_contain_text('Пока нет')
    page.locator('#setting-browser_tab_side').select_option('right')
    page.locator('[data-action="save-settings"]').click()
    saved = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1).args")
    assert saved["pinned_tabs"] == [] and saved["browser_tab_side"] == "right"
    page.locator('[data-action="settings"]').click()  # saving closed the dialog
    page.locator('[data-action="settings-tab"][data-tab="mcp"]').click()
    expect(main).to_contain_text('Разрешить MCP-инструменты в фоне')
    main.locator('[data-setting="mcp_background"]').check()
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate("window.__fixture.settings.mcp_background") is True
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="about"]').click()
    main.locator('[data-action="make-shortcut"]').click()
    expect(page.locator('#shortcut-result')).to_contain_text(re.compile(r"Готово: .*Workroom Agent\.lnk"))


def test_a_list_of_the_page_opens_in_the_panel(page):  # noqa: F811
    """Its own window is in no picture of the page: the panel shows the choices, and the page hears of the one picked."""
    open_chat(page)
    open_browser_tab(page)
    page.evaluate("""() => { window.asked = []; window.__fixtureReply = (method, args) => {
      if (method !== 'browser' || !['click', 'choose'].includes(args.action)) return;
      window.asked.push(args);
      return { result: args.action === 'click' ? { connected: true, choices: { place: { tag: 'select', selector: '#month' }, options: [
        { text: 'December', value: '12', on: true }, { text: 'November', value: '11' }, { text: 'October', value: '10', off: true }] } } : { connected: true } }; }; }""")
    image = page.locator("#browser-tab-content .browser-image")
    image.click(position={"x": 60, "y": 50})
    menu = page.locator(".inline-select-menu")
    expect(menu.locator("[role=option]")).to_have_text(["December", "November"])
    expect(menu.locator('[aria-selected="true"]')).to_be_focused()
    assert abs(menu.bounding_box()["x"] - image.bounding_box()["x"] - 60) < 12  # by the place that was clicked
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_function("window.asked.length === 2")
    assert page.evaluate("window.asked[1]")["args"] == {"place": {"tag": "select", "selector": "#month"}, "value": "11"}
    expect(menu).to_have_count(0)
    expect(image).to_be_focused()
    # The list is as wide as its longest name, which stands on one line.
    page.evaluate("""() => { const reply = window.__fixtureReply; window.__fixtureReply = (method, args) => { const told = reply(method, args);
      if (told?.result.choices) told.result.choices.options.push({ text: 'The whole of the year before', value: '0' });
      return told; }; }""")
    image.click(position={"x": 60, "y": 50})
    expect(menu.locator("[role=option]")).to_have_count(3)
    assert len(set(menu.locator("[role=option]").evaluate_all("(rows) => rows.map((row) => row.offsetHeight)"))) == 1
    # Closed without a choice, nothing is sent.
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    assert len(page.evaluate("window.asked")) == 3
