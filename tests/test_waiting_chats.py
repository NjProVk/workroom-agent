"""The chats that wait for the user: a block above the list of chats, F8 from one to the next, and their number in the window's title."""
from __future__ import annotations

import json

import pytest

from sim_gui.task_queue import wants
from test_frontend import page, preload  # noqa: F401 (fixture)
from test_retry_tray_icons import ENGINE, FakeProcess, bridge_with_chat


@pytest.mark.parametrize("question, told", [
    ({"kind": "tool_confirm", "call": {"name": "run_command", "args": {"cmd_command": "npm run\n  build"}}, "asked": 5}, {"kind": "allow", "what": "npm run build", "since": 5}),
    ({"kind": "tool_confirm", "call": {"name": "edit_file", "args": {"path": "C:\\work\\src\\app.py"}}}, {"kind": "change", "what": "app.py", "since": 0}),
    ({"kind": "text", "message": "Tiles or\nlaminate?"}, {"kind": "answer", "what": "Tiles or laminate?", "since": 0}),
    ({"kind": "confirm", "purpose": "plan", "view": {"title": "Plan"}}, {"kind": "plan", "what": "", "since": 0}),
    ({"kind": "hunks", "hunks": {"path": "src/a.py", "items": []}}, {"kind": "review", "what": "a.py", "since": 0}),
    ({"kind": "tool_confirm", "mcp": {"server": "x", "tool": "send_mail"}, "call": {"name": "mcp__x__send_mail", "args": {}}}, {"kind": "allow", "what": "send_mail", "since": 0}),
    ({"kind": "confirm", "view": {"title": "Web address"}}, {"kind": "allow", "what": "Web address", "since": 0}),
])
def test_what_a_chat_waits_for(question, told):
    assert wants({"status": "waiting", "question": question}) == told


def test_who_does_not_wait_and_who_does_without_a_question():
    assert wants({"status": "running"}) is None and wants({"status": "running", "question": {"kind": "text", "message": "x"}}) is None
    assert wants({"status": "running", "question": {"kind": "text", "message": "x", "subagent_id": "s"}})["kind"] == "answer"
    assert wants({"status": "idle", "server": {"state": "off", "name": "Qwen", "since": 3}}) == {"kind": "server", "what": "Qwen", "since": 3}
    assert wants({"status": "idle", "server": {"state": "starting", "name": "Qwen", "since": 3}}) is None


@ENGINE
def test_the_page_hears_of_it_with_the_chat(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    process = bridge.processes[session["id"]] = FakeProcess()
    try:
        assert bridge.summary(session)["wants"] is None
        session["status"] = "running"
        bridge.receive(session["id"], {"type": "question", "payload": {"id": "q", "kind": "text", "message": "Which one?"}})
        told = bridge.summary(session)["wants"]
        assert told["kind"] == "answer" and told["since"] > 1_700_000_000
        bridge.request(json.dumps({"id": "1", "method": "answer", "args": {"id": session["id"], "question_id": "q", "value": "this"}}))
        assert process.written[-1]["value"] == "this"
    finally:
        bridge.close()


PUT = """(rows) => { const f = window.__fixture, now = Date.now() / 1000; for (const [id, title, kind, what, minutes] of rows) { const known = f.sessions.find((one) => one.id === id);
  const row = { ...(known || { id, messages: [], stats: {}, options: {}, description: '', project: 'C:/work/' + id, workspace_id: '', pinned: false, archived: false, created: new Date().toISOString() }), title,
    status: kind ? 'waiting' : 'idle', asks: !!kind, updated: new Date(Date.now() - 60000).toISOString(), wants: kind ? { kind, what, since: now - minutes * 60 } : null };
  if (known) Object.assign(known, row); else f.sessions.push(row); f.send('session_summary', { ...row, messages: undefined }); } }"""
FOUR = [["roof", "Игра: погоня по крышам", "", "", 0], ["shop", "Магазин: корзина", "allow", "npm run build", 26], ["home", "Смета на ремонт", "answer", "плитка или ламинат?", 14], ["report", "Отчёт за декабрь", "plan", "", 8],
        ["banner", "Баннер к праздникам", "change", "banner.svg", 3]]


def names(page, where):  # noqa: F811
    return page.locator(f"{where} .session-row strong").all_text_contents()  # a row that has only just come is not laid out yet, and has no inner text


def test_those_that_wait_stand_above_the_list(page):  # noqa: F811
    page.set_viewport_size({"width": 1280, "height": 860})
    block = page.locator("#waiting-chats")
    assert block.is_hidden() and page.title() == "Workroom Agent"
    page.evaluate(PUT, FOUR)
    block.wait_for()
    assert block.locator(".waiting-head").inner_text().split() == ["Ждут", "тебя", "4", "следующий", "F8"] and page.title() == "(4) Workroom Agent"
    assert names(page, "#waiting-chats") == ["Магазин: корзина", "Смета на ремонт", "Отчёт за декабрь"], "the longest waiting first"
    assert block.locator(".row-wants").all_inner_texts() == ["разрешить: npm run build", "вопрос: плитка или ламинат?", "план готов, посмотри"]
    assert block.locator("time").all_inner_texts() == ["26 мин", "14 мин", "8 мин"]
    assert not {"Магазин: корзина", "Баннер к праздникам"} & set(names(page, "#sessions")) and "Игра: погоня по крышам" in names(page, "#sessions")
    block.locator('[data-action="waiting-more"]').click()
    page.wait_for_function("[...document.querySelectorAll('#waiting-chats .session-row strong')].at(-1)?.innerText === 'Баннер к праздникам'")
    # One answered: it goes back to its place, and the last of them takes the block along.
    page.mouse.move(900, 500)
    page.evaluate(PUT, [["shop", "Магазин: корзина", "", "", 0]])
    page.wait_for_function("document.title === '(3) Workroom Agent'")
    assert "Магазин: корзина" in names(page, "#sessions") and "Магазин: корзина" not in names(page, "#waiting-chats")
    page.evaluate(PUT, [[one, one, "", "", 0] for one in ("home", "report", "banner")])
    page.wait_for_function("document.title === 'Workroom Agent'")
    assert block.is_hidden()


def test_f8_goes_from_one_to_the_next(page):  # noqa: F811
    page.set_viewport_size({"width": 1280, "height": 860})
    page.set_default_timeout(8000)
    page.keyboard.press("F8")
    page.locator(".toast", has_text="Никто не ждёт").wait_for()
    page.evaluate(PUT, FOUR)
    page.locator("#waiting-chats").wait_for()
    opened = []
    for _ in range(5):
        page.keyboard.press("F8")
        page.wait_for_function("(was) => { const row = document.querySelector('.session-row.active'); return row && row.dataset.id !== was; }", arg=opened[-1] if opened else "")
        opened.append(page.evaluate("document.querySelector('.session-row.active').dataset.id"))
    assert opened == ["shop", "home", "report", "banner", "shop"]


def test_the_card_of_the_open_chat_says_who_else_waits(page):  # noqa: F811
    page.set_viewport_size({"width": 1280, "height": 860})
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'waiting'; s.wants = { kind: 'answer', what: 'x', since: 1 }; s.question = { id: 'q', kind: 'text', message: 'Which?' }; window.__fixture.emit(); }""")
    page.locator("#question .question-header").wait_for()
    assert page.locator(".waiting-also").count() == 0
    # Its card is before the user's eyes: the list on the left stays as it is until there is somebody else, or another chat is opened.
    page.wait_for_function("document.title === '(1) Workroom Agent'")
    page.wait_for_timeout(200)
    assert page.locator("#waiting-chats").is_hidden() and page.locator('#sessions .session-row[data-id="fixture-session"]').count() == 1
    page.evaluate(PUT, FOUR[1:3])
    also = page.locator("#question .waiting-also")
    also.wait_for()
    assert also.inner_text() == "Ещё ждут: 2 · следующий F8"
    also.click()
    page.wait_for_function("document.querySelector('.session-row.active')?.dataset.id === 'shop'")


def test_a_low_window_has_one_line_and_its_press_opens_the_rows(page):  # noqa: F811
    page.set_viewport_size({"width": 1280, "height": 700})
    page.evaluate(PUT, FOUR)
    head = page.locator("#waiting-chats .waiting-head")
    head.wait_for()
    assert page.locator("#waiting-chats .session-row").count() == 0
    head.click()
    rows = page.locator("#popover .waiting-list .session-row")
    rows.first.wait_for()
    assert rows.count() == 4
    rows.nth(1).click()
    page.wait_for_function("document.querySelector('#chat-title, #session-title, .conversation-title')?.textContent.includes('Смета') || [...document.querySelectorAll('h1,h2')].some((node) => node.textContent.includes('Смета'))")


def test_nothing_moves_under_the_pointer(page):  # noqa: F811
    page.set_viewport_size({"width": 1280, "height": 860})
    page.evaluate(PUT, FOUR[:1])
    row = page.locator('#sessions .session-row[data-id="roof"]')
    row.wait_for()
    box = row.bounding_box()
    page.mouse.move(box["x"] + 30, box["y"] + 10)
    page.mouse.move(box["x"] + 34, box["y"] + 12)
    page.evaluate(PUT, FOUR[1:2])
    page.wait_for_timeout(400)
    assert page.locator("#waiting-chats").is_hidden() and row.bounding_box()["y"] == box["y"], "the list went from under the pointer"
    page.mouse.move(900, 400)
    page.locator("#waiting-chats").wait_for(timeout=4000)
