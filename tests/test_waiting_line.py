"""Where a message is until the model's first word, told above the message box: the engine starts and nothing has been sent,
the request is made, it is on its way, the server has it. The moments are the HTTP library's own (model_gate.WAITING)."""
from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import threading
import time

import httpx
import httpx2
import pytest
from playwright.sync_api import expect

from sim_gui.engine import model_gate
from sim_gui.services.store import apply_event
from test_frontend import page  # noqa: F401 (fixture)
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

PAUSE = 0.25
WORD = {"choices": [{"delta": {"content": "Hello"}}]}


class Model(BaseHTTPRequestHandler):
    """Takes its time as a cloud does: with the head of its answer, then with the first word, saying meanwhile that it lives."""

    def log_message(self, *_args):
        pass

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.got.append(time.time())
        time.sleep(PAUSE)
        self.send_response(self.server.status)
        self.send_header("Content-Type", "text/event-stream" if asked.get("stream") else "application/json")
        self.end_headers()
        if not asked.get("stream") or self.server.status != 200:
            self.wfile.write(json.dumps({"choices": [{"message": {"content": "Hello"}}]}).encode())
            return
        self.wfile.write(b": OPENROUTER PROCESSING\n\n")
        self.wfile.flush()
        time.sleep(PAUSE)
        for part in (WORD, WORD):
            self.wfile.write(b"data: " + json.dumps(part).encode() + b"\n\n")
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")


@pytest.fixture
def model(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    server.got, server.status, server.told, server.calls = [], 200, [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    originals = {module: (module.Client.send, module.AsyncClient.send) for module in (httpx, httpx2)}
    model_gate.install()
    model_gate.set_main_host("")
    monkeypatch.setattr(model_gate.WAITING, "listener", lambda state, at: server.told.append((state, at)))
    monkeypatch.setattr(model_gate.TIMELINE, "listener", server.calls.append)
    yield server
    for module, (sync, asynchronous) in originals.items():
        module.Client.send, module.AsyncClient.send = sync, asynchronous
    server.shutdown()
    server.server_close()


def ask(server, library, stream=True, sync=False):
    url, body = f"http://127.0.0.1:{server.server_port}/v1/chat/completions", {"model": "m", "stream": stream, "messages": [{"role": "user", "content": "Hi"}]}

    async def go():
        async with library.AsyncClient(trust_env=False) as client:
            if not stream:
                return await client.post(url, json=body)
            async with client.stream("POST", url, json=body) as answer:
                return [piece async for piece in answer.aiter_bytes()]
    if not sync:
        return asyncio.run(go())
    with library.Client(trust_env=False) as client:
        with client.stream("POST", url, json=body) as answer:
            return list(answer.iter_bytes())


@pytest.mark.parametrize("sync", [False, True])
@pytest.mark.parametrize("library", [httpx, httpx2])
def test_each_step_is_told_when_it_happens(model, library, sync):
    ask(model, library, sync=sync)
    states, at = [state for state, _at in model.told], dict(model.told)
    assert states == ["sending", "sent", "heard", ""]
    assert at["sending"] <= at["sent"] <= model.got[0] + 0.1
    assert at["heard"] - at["sent"] > PAUSE * 0.8
    assert at[""] - at["heard"] > PAUSE * 0.8  # the server's "I am alive" is no word of the model's
    call = model.calls[0]
    assert call["first"] - call["sent"] > PAUSE * 1.8  # nor is it on the turn's timeline


def test_a_refusal_and_an_answer_in_one_piece_leave_nothing_behind(model):
    ask(model, httpx, stream=False)
    assert [state for state, _at in model.told] == ["sending", "sent", ""]
    model.told.clear()
    model.status = 503
    ask(model, httpx)
    assert [state for state, _at in model.told] == ["sending", "sent", ""]


def test_a_server_that_is_not_there_is_never_said_to_have_the_request(model):
    model.shutdown()
    model.server_close()
    with pytest.raises(httpx.ConnectError):
        ask(model, httpx)
    assert [state for state, _at in model.told] == ["sending", ""]


def test_a_subagents_request_is_not_the_chats(model):
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    token = CURRENT_SUBAGENT.set({"id": "a1", "name": "Helper"})
    try:
        ask(model, httpx)
    finally:
        CURRENT_SUBAGENT.reset(token)
    assert not model.told


def test_a_turn_of_the_engine_tells_every_step_and_leaves_nothing(tmp_path, api):  # noqa: F811
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Hello")
        client.until("turn_finished")
        rows = [(event["type"], ((event["payload"].get("model_wait") or {}).get("state", "") if event["type"] == "telemetry" and "model_wait" in event["payload"] else None))
                for event in client.seen]
    finally:
        client.close()
    states = [state for _kind, state in rows if state is not None]
    assert states[:4] == ["preparing", "sending", "sent", "heard"] and states[-1] == ""
    # Gone with the first word, not after it.
    word = next(index for index, (kind, _state) in enumerate(rows) if kind in {"content", "thinking", "tool_call", "tool_args"})
    assert [state for _kind, state in rows[:word] if state is not None][-1] == ""


@pytest.mark.parametrize("end", ["turn_finished", "worker_exit"])
def test_it_goes_with_the_turn(end):
    chat = {"id": "c", "messages": [], "stats": {}, "status": "running"}
    apply_event(chat, {"type": "telemetry", "payload": {"model_wait": {"state": "sent", "at": 1.0}}})
    assert chat["stats"]["model_wait"]["state"] == "sent"
    apply_event(chat, {"type": end})
    assert "model_wait" not in chat["stats"]


def test_the_name_of_a_tool_goes_when_its_call_is_written():
    """Kept with the chat, it stood beside the first message of the next day: "The engine is starting · run_command"."""
    chat = {"id": "c", "messages": [], "stats": {}, "status": "running"}
    for after in ({"type": "tool_call", "payload": {"name": "run_command", "args": {}, "call_id": "1"}}, {"type": "content", "payload": "Now"},
                  {"type": "thinking", "payload": "Hm"}, {"type": "turn_finished"}, {"type": "worker_exit"}):
        apply_event(chat, {"type": "tool_args", "payload": {"name": "run_command"}})
        assert chat["activity"] == "run_command"
        apply_event(chat, after)
        assert "activity" not in chat, after


# The line above the message box ------------------------------------------------------------------------------------------
def show(page, status="running", wait=None, ago=0, **stats):  # noqa: F811
    page.evaluate("""([status, wait, ago, stats]) => { const f = window.__fixture, s = f.session, now = Date.now() / 1000; s.status = status;
      s.messages = [{ id: 'u1', role: 'user', text: 'Hello', attachments: [], images: [] }];
      Object.assign(s.stats, { turn_started: now - ago, model_queued: false, ...stats, model_wait: wait ? { state: wait, at: now - ago } : null }); f.emit(); }""", [status, wait, ago, stats])


@pytest.mark.parametrize("wait, words", [
    ("preparing", "Готовим запрос к модели"), ("sending", "Отправляем запрос"), ("sent", "Запрос отправлен, ждём ответа сервера"),
    ("heard", "Сервер получил запрос, ждём первое слово модели")])
def test_the_line_says_where_the_message_is(page, wait, words):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    show(page, wait=wait, ago=4)
    line = page.locator("#run-status")
    expect(line).to_contain_text(words)
    expect(line).to_contain_text("· 4 с")
    expect(line).to_contain_text(re.compile("· ([6-9]|1[0-9]) с"))  # and it counts by itself
    assert line.locator("[data-run-silent]").evaluate("(node) => getComputedStyle(node).color === getComputedStyle(node.parentElement).color")  # no warning
    show(page)
    expect(line).to_contain_text("Агент работает")
    expect(line).not_to_contain_text(re.compile("· [0-9]+ с"))


def test_while_the_engine_starts_nothing_has_been_sent(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    show(page, status="starting", ago=3)
    line = page.locator("#run-status")
    expect(line).to_contain_text("Движок запускается, сообщение ещё не отправлено")
    expect(line).to_contain_text("· 3 с")
    expect(line.locator('[data-action="withdraw"]')).to_be_visible()


def test_the_line_names_only_a_tool_at_work(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    line = page.locator("#run-status")
    page.evaluate("window.__fixture.session.activity = 'run_command'")  # as earlier versions left it in a chat
    show(page, status="starting", ago=3)
    expect(line).to_contain_text("Движок запускается")
    expect(line).not_to_contain_text("run_command")
    show(page, wait="sent", ago=3)
    expect(line).to_contain_text("Запрос отправлен")
    expect(line).not_to_contain_text("run_command")
    show(page)
    page.evaluate("""() => { const f = window.__fixture, s = f.session; delete s.activity; s.messages.push({ id: 'a1', role: 'assistant', complete: false, blocks: [
      { type: 'tool', name: 'run_command', args: {}, call_id: '1', state: 'running', result: '' }] }); f.emit(); }""")
    expect(line).to_contain_text("run_command")
    page.evaluate("() => { const f = window.__fixture; f.session.messages.at(-1).blocks[0].state = 'done'; f.emit(); }")
    expect(line).not_to_contain_text("run_command")


def test_a_wait_of_a_moment_shows_no_seconds_and_a_busy_model_says_so(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    show(page, wait="sent")
    line = page.locator("#run-status")
    expect(line).to_contain_text("Запрос отправлен")
    assert " 0 " not in line.inner_text()
    show(page, wait="preparing", ago=20, model_queued=True)
    expect(line).to_contain_text("Ждёт, пока модель освободится")
    expect(line).not_to_contain_text("Нет новых токенов")


# Before the app is there --------------------------------------------------------------------------------------------------
def test_the_first_look_is_in_the_users_language_and_theme():
    from sim_gui.web_host import first_paint
    from pathlib import Path
    whole = (Path(__file__).resolve().parents[1] / "sim_gui/frontend/index.html").read_bytes()
    said = first_paint(whole, "dark", "ru", True).decode("utf-8")
    assert '<html lang="ru" data-theme="dark" data-motion="less"' in said
    assert ">Запускаем приложение…<" in said and "Starting the app" not in said and "The first start" not in said
    assert 'data-motion' not in first_paint(whole, "light").decode("utf-8")[:200]


def test_the_page_is_not_seen_before_its_words_and_pictures(page):  # noqa: F811
    """What stood there for seconds while the app started: English words, no icons, no menus."""
    look = "() => ['.first-look', '.app-shell'].map((name) => { const style = getComputedStyle(document.querySelector(name)); return style.display !== 'none' && style.visibility === 'visible'; })"
    assert page.evaluate(look) == [False, True]
    page.evaluate("() => { delete document.documentElement.dataset.ready; }")
    assert page.evaluate(look) == [True, False]
