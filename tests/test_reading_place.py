"""The page opens whole on a busy computer, and what is read stays in view: every way up while an answer
is written, a side panel or a narrower window in the middle of a long chat, a chat opened beside, text
selected in an answer being written, and the buttons of a long message in a narrow window."""
from __future__ import annotations

import json
import socket

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_a_web_host import host  # noqa: F401,E402 (fixture)
from test_chat_times_and_scroll import TOP, grow, running_chat  # noqa: E402
from test_frontend import AT_END, launch, page  # noqa: F401,E402 (fixture)
from test_qt_bridge import bridge_with_chat, spin_until  # noqa: E402


# -- The window opens whole ------------------------------------------------------------------------

def test_many_connections_at_once_wait_instead_of_being_refused():
    from http.server import BaseHTTPRequestHandler
    from sim_gui.web_host import PageServer
    server = PageServer(("127.0.0.1", 0), BaseHTTPRequestHandler)  # nobody accepts yet: the app is busy
    clients = []
    try:
        for _ in range(60):
            clients.append(socket.create_connection(("127.0.0.1", server.server_port), timeout=3))
    finally:
        for client in clients:
            client.close()
        server.server_close()
    assert len(clients) == 60


@pytest.mark.parametrize("name,fails,ready", [("tail.js", 1, True), ("styles.css", 1, True), ("tail.js", 99, False)])
def test_a_page_that_lost_a_file_loads_itself_once_more(host, name, fails, ready):  # noqa: F811
    import threading
    app, server, bridge = host
    seen, outcome = [], {}

    def drive():
        with playwright.sync_playwright() as pw:
            browser = launch(pw)
            page = browser.new_page()

            def route(request):
                seen.append(request.request.url)
                request.abort() if len(seen) <= fails else request.continue_()
            page.route("**/" + name, route)
            page.goto(server.url)
            page.wait_for_timeout(2500)
            outcome.update(ready=page.evaluate("window.agentSimReady === true"), times=len(seen))
            browser.close()
    worker = threading.Thread(target=drive, daemon=True)
    worker.start()
    spin_until(app, lambda: not worker.is_alive(), timeout=60)
    assert outcome == {"ready": ready, "times": 2}  # once more, and never again and again


# -- Up while an answer is written -----------------------------------------------------------------

@pytest.mark.parametrize("way", ["find", "Alt+ArrowUp", "Shift+Space", "select"])
def test_every_way_up_leaves_the_end(page, way):  # noqa: F811
    running_chat(page)
    if way == "find":  # what the browser itself scrolls to: a found word, a place in the text
        page.evaluate("() => { document.querySelector('#conversation-scroll').scrollTop -= 700; }")
    elif way == "select":
        page.mouse.move(700, 400)
        page.mouse.down()
        page.mouse.move(690, 100, steps=4)
        page.mouse.move(690, 20, steps=4)
        page.wait_for_timeout(700)
        page.mouse.up()
    else:
        if way == "Alt+ArrowUp":
            page.locator("#prompt").focus()
        else:  # the keys move the list last clicked
            page.mouse.click(420, 500)
            page.evaluate("() => document.activeElement.blur()")
        page.keyboard.press(way)
    # A new piece of the answer comes at once, as while it is written.
    grow(page, 5)
    page.wait_for_timeout(500)
    top = page.evaluate(TOP)
    assert not page.evaluate(AT_END)
    grow(page)
    assert abs(page.evaluate(TOP) - top) < 2


def test_a_window_made_higher_or_a_list_made_shorter_is_not_the_reader(page):  # noqa: F811
    running_chat(page)
    for height in (700, 940):
        page.set_viewport_size({"width": 1440, "height": height})
        page.wait_for_timeout(150)
    page.evaluate("() => { const s = window.__fixture.session; s.messages.at(-1).blocks.splice(5); window.__fixture.emit(); }")
    page.wait_for_timeout(150)
    grow(page)
    page.wait_for_function(AT_END)


@pytest.mark.parametrize("scale", [70, 90, 125])
def test_the_scrollbar_is_known_at_every_scale(page, scale):  # noqa: F811
    running_chat(page)
    page.evaluate("(scale) => { window.__fixture.settings.ui_scale = scale; window.__fixture.send('settings', window.__fixture.settings); }", scale)
    page.wait_for_timeout(200)
    pressed = page.evaluate("""() => { const s = document.querySelector('#conversation-scroll'), box = s.getBoundingClientRect();
      // Headless pages draw their scrollbars over the text: this one is given a width of its own.
      Object.defineProperty(s, 'clientWidth', { get: () => s.offsetWidth - 10 });
      const zoom = box.width / s.offsetWidth, press = (x) => {
        s.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: x, clientY: box.top + 50, button: 0 }));
        const held = document.body.classList.contains('scrollbar-drag');
        window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
        return held; };
      return [press(box.right - 5 * zoom), press(box.right - 14 * zoom), press(box.left + box.width * .85)]; }""")
    assert pressed == [True, False, False]


# -- The place read --------------------------------------------------------------------------------

LONG = """() => { const s = window.__fixture.session; s.status = 'idle';
  s.messages = Array.from({ length: 80 }, (_, i) => i % 2 ? { id: 'a' + i, role: 'assistant', complete: true, blocks: [{ type: 'content',
      text: Array.from({ length: 4 }, (_, k) => `Paragraph ${i}.${k}: ` + 'words that wrap to another line in a narrower window '.repeat(9)).join('\\n\\n') }] }
    : { id: 'u' + i, role: 'user', text: `Question ${i} ` + 'with its own long words '.repeat(12), attachments: [] });
  window.__fixture.emit(); }"""
# The paragraph at the top of the view, and how far from the top it is.
READ = """() => { const box = document.querySelector('#conversation-scroll').getBoundingClientRect();
  const rows = [...document.querySelectorAll('#messages p, #messages .message-text')];
  const row = rows.find((node) => node.getBoundingClientRect().bottom > box.top + 1);
  return [row.textContent.slice(0, 16), row.getBoundingClientRect().top - box.top]; }"""


def long_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    page.wait_for_selector("#messages [data-message]")  # opened: from now on its messages are drawn over, not anew
    page.evaluate(LONG)
    page.wait_for_selector('#messages [data-message="a79"]')
    page.wait_for_function(AT_END)
    page.wait_for_timeout(200)


def place(page, text):  # noqa: F811
    return page.evaluate("""(text) => { const box = document.querySelector('#conversation-scroll').getBoundingClientRect();
      const row = [...document.querySelectorAll('#messages p, #messages .message-text')].find((node) => node.textContent.startsWith(text));
      return row.getBoundingClientRect().top - box.top; }""", text)


def test_the_place_read_stays_when_the_chat_gets_narrower_or_wider(page):  # noqa: F811
    long_chat(page)
    page.evaluate("() => { const s = document.querySelector('#conversation-scroll'); s.scrollTop = s.scrollHeight / 2; }")
    page.wait_for_timeout(200)
    text, before = page.evaluate(READ)
    for width in (1000, 1180, 1440):
        page.set_viewport_size({"width": width, "height": 940})
        page.wait_for_timeout(300)
        assert abs(place(page, text) - before) < 30, width
    page.set_viewport_size({"width": 1180, "height": 940})
    page.wait_for_timeout(300)
    for _ in range(2):  # the side panel opened, and closed again
        page.locator('[data-action="toggle-details"]').first.click()
        page.wait_for_timeout(500)
        assert abs(place(page, text) - before) < 30


def test_the_end_stays_the_end_when_the_chat_gets_narrower(page):  # noqa: F811
    long_chat(page)
    page.set_viewport_size({"width": 1000, "height": 700})
    page.wait_for_timeout(300)
    page.wait_for_function(AT_END)


def test_text_selected_while_the_answer_is_written_does_not_cut_it_off(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session, m = s.messages.at(-1); s.status = 'running'; m.complete = false;
      m.blocks = [{ type: 'content', text: 'The beginning of the answer' }]; window.__fixture.emit(); }""")
    block = page.locator("#messages .message.assistant").last.locator(".markdown").last
    expect(block).to_have_text("The beginning of the answer")
    page.wait_for_timeout(100)
    page.evaluate("""() => { const node = [...document.querySelectorAll('#messages .markdown')].at(-1);
      const range = document.createRange(); range.selectNodeContents(node); getSelection().removeAllRanges(); getSelection().addRange(range); }""")
    page.evaluate("""() => { const s = window.__fixture.session, m = s.messages.at(-1); s.status = 'idle'; m.complete = true;
      m.blocks[0].text += ' and its end.'; window.__fixture.emit(); }""")
    page.wait_for_timeout(200)
    expect(block).to_have_text("The beginning of the answer")  # what is selected is not drawn anew
    page.evaluate("() => getSelection().removeAllRanges()")
    expect(block).to_have_text("The beginning of the answer and its end.")


@pytest.mark.parametrize("width", [1440, 1000, 760])
def test_the_buttons_of_a_long_message_are_all_in_view(page, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 760})
    long_chat(page)
    message = page.locator(".message.user").nth(-1)
    message.scroll_into_view_if_needed()
    message.hover()
    outside = page.evaluate("""() => { const box = document.querySelector('#conversation-scroll').getBoundingClientRect();
      const rows = [...document.querySelectorAll('.message.user')].at(-1).querySelectorAll('.user-actions button');
      return [rows.length, [...rows].filter((node) => { const r = node.getBoundingClientRect(); return r.left < box.left || r.right > box.right; }).length]; }""")
    assert outside[0] >= 4 and outside[1] == 0
    # The pointer reaches them: they stay shown on the way.
    button = message.locator(".user-actions button").first
    button.hover()
    assert button.evaluate("(node) => getComputedStyle(node.parentElement).opacity") == "1"


# -- A chat beside ---------------------------------------------------------------------------------

def test_a_chat_opened_beside_leaves_the_open_one_in_front(tmp_path):
    app, bridge, main = bridge_with_chat(tmp_path)
    beside = bridge.store.create(str(tmp_path), {})
    bridge.sessions[beside["id"]] = beside
    told = []
    bridge.changed.connect(lambda raw: told.append(json.loads(raw)))
    try:
        for method, args in (("get_session", {"id": main["id"]}), ("get_session", {"id": beside["id"], "beside": True}),
                             ("split_watch", {"id": beside["id"]})):
            bridge.request(json.dumps({"id": method, "method": method, "args": args}))
        told.clear()
        for session in (main, beside):
            session["status"] = "running"
            bridge.receive(session["id"], {"type": "content", "payload": "news"})
        bridge.publish_dirty()
        assert {row["payload"]["id"] for row in told if row["type"] in {"session", "session_delta"}} == {main["id"], beside["id"]}
        # Both are on the screen: neither has news nobody saw.
        for session in (main, beside):
            bridge.receive(session["id"], {"type": "turn_finished"})
            assert not session.get("unread")
    finally:
        bridge.close()


def test_the_page_asks_for_a_chat_beside_as_such(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { window.__fixture.sessions.push({ ...JSON.parse(JSON.stringify(window.__fixture.session)), id: 'b', title: 'Beta' });
      const button = document.createElement('button'); button.dataset.action = 'split-open'; button.dataset.id = 'b'; document.body.append(button); button.click(); }""")
    expect(page.locator(".split-head")).to_contain_text("Beta")
    asked = page.evaluate("() => window.__fixture.calls.filter((call) => call.method === 'get_session').map((call) => call.args)")
    assert asked == [{"id": "fixture-session"}, {"id": "b", "beside": True}]
