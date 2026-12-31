"""A chat whose model server does not answer (sim_gui/server_wait.py): the message waits, the server is started from the card or by itself, and the
message leaves when the model is there."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import sys
import threading

import pytest

from sim_gui.bridge import Bridge
from sim_gui.server_wait import NO_MODEL, WRONG_KEY, near, place
from sim_gui.services.model_servers import clean
from sim_gui.services.settings import Settings
from test_frontend import page, preload  # noqa: F401 (fixture)
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until
from test_retry_tray_icons import ENGINE

pytestmark = pytest.mark.real_servers  # conftest.py: the other checks have made-up addresses

SERVER = ("import sys, time; from http.server import *; print('loading the model', flush=True); time.sleep(float(sys.argv[2])); "
          "h = type('H', (BaseHTTPRequestHandler,), {'do_GET': lambda s: (s.send_response(200), s.end_headers(), s.wfile.write(b'{}')), 'log_message': lambda *a: None}); "
          "HTTPServer(('127.0.0.1', int(sys.argv[1])), h).serve_forever()")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def profile(port, script, wait=0.0, **more):
    return {"id": "qwen", "name": "Qwen", "engine": "custom", "url": f"http://127.0.0.1:{port}/v1", "command": f'"{sys.executable}" "{script}" {port} {wait}', "manual": True, **more}


@pytest.fixture()
def desk(tmp_path):
    port, script = free_port(), tmp_path / "server.py"
    script.write_text(SERVER, encoding="utf-8")
    app, bridge, session = bridge_with_chat(tmp_path, {"ollama_host": f"http://127.0.0.1:{port}/v1", "model": "qwen", "auto_retry_delay": 60})
    session["messages"] = []
    started = []

    def start(chat, options):
        started.append(options)
        return bridge.processes.setdefault(chat["id"], FakeProcess())
    bridge.start_process = start
    yield app, bridge, session, port, script, started
    bridge.close()


def listen(port):
    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_args): pass  # noqa: E704
    server = ThreadingHTTPServer(("127.0.0.1", port), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def sent(bridge, session):
    process = bridge.processes.get(session["id"])
    return [row["text"] for row in (process.written if process else []) if row["type"] == "send"]


def say(bridge, session, text, **more):
    return bridge.send_message({"id": session["id"], "text": text, **more})


@ENGINE
def test_a_message_waits_for_a_server_started_elsewhere(desk):
    app, bridge, session, port, _script, started = desk
    say(bridge, session, "count the mugs")
    card = session["server"]
    assert card["state"] == "silent" and card["address"] == f"127.0.0.1:{port}" and card["held"] and session["status"] == "idle" and started == []
    assert [row["text"] for row in session["messages"]] == ["count the mugs"]
    say(bridge, session, "and the plates")  # both go together
    server = listen(port)
    try:
        spin_until(app, lambda: started, 15)
        assert sent(bridge, session) == ["count the mugs\n\nand the plates"] and "server" not in session and session["status"] == "starting"
        assert [row["text"] for row in session["messages"]] == ["count the mugs", "and the plates"] and not bridge.server_wait.held
    finally:
        server.shutdown()
        server.server_close()


@ENGINE
def test_the_card_starts_a_server_of_the_list(desk):
    app, bridge, session, port, script, started = desk
    bridge.settings.values["model_servers"] = clean([profile(port, script, 1.0)])
    say(bridge, session, "count the mugs")
    assert (session["server"]["state"], session["server"]["name"]) == ("off", "Qwen")
    try:
        bridge.server_wait.action({"id": session["id"], "action": "start"})
        assert session["server"]["state"] == "starting" and "itself" not in session["server"]
        spin_until(app, lambda: started or session.get("server", {}).get("line"), 15)
        spin_until(app, lambda: started, 20)
        assert sent(bridge, session) == ["count the mugs"] and "server" not in session
        # A next message finds it there.
        session["status"] = "idle"
        say(bridge, session, "again")
        assert sent(bridge, session)[-1] == "again" and "server" not in session
    finally:
        bridge.servers.stop("qwen")


@ENGINE
def test_it_starts_by_itself_when_the_user_said_so_once(desk):
    app, bridge, session, port, script, started = desk
    bridge.settings.values["model_servers"] = clean([profile(port, script)])
    try:
        say(bridge, session, "one")
        bridge.server_wait.action({"id": session["id"], "action": "on_demand", "on": True})
        assert bridge.settings.values["model_servers"][0]["on_demand"] is True and bridge.server_wait.action({"id": session["id"], "action": "drop"})["withdrawn"]
        say(bridge, session, "two")
        assert session["server"]["state"] == "starting" and session["server"]["itself"] is True
        spin_until(app, lambda: started, 20)
        assert sent(bridge, session) == ["two"]
        # A task nobody watches starts it too; with that switched off it goes on at once, and fails or falls back as it did before.
        bridge.servers.stop("qwen")
        session["status"] = "idle"
        say(bridge, session, "three", scheduled="Daily", automatic=True)
        assert session["server"]["state"] == "starting"
        bridge.server_wait.drop(session)
        bridge.servers.stop("qwen")
        bridge.server_wait.set_on_demand("qwen", False)
        say(bridge, session, "four", scheduled="Daily", automatic=True)
        assert "server" not in session and sent(bridge, session)[-1] == "four"
    finally:
        bridge.servers.stop("qwen")


@ENGINE
def test_a_server_that_does_not_come_up_says_why(desk):
    app, bridge, session, port, script, started = desk
    script.write_text("print('no such file: qwen.gguf'); raise SystemExit(3)", encoding="utf-8")
    bridge.settings.values["model_servers"] = clean([profile(port, script)])
    say(bridge, session, "count")
    bridge.server_wait.action({"id": session["id"], "action": "start"})
    spin_until(app, lambda: session["server"]["state"] == "failed", 20)
    assert session["server"]["line"] == "no such file: qwen.gguf" and started == []


@ENGINE
def test_not_sent_after_all(desk):
    app, bridge, session, port, _script, started = desk
    session["messages"] = [{"id": "m1", "role": "user", "text": "earlier", "attachments": [], "images": []}, {"id": "m2", "role": "assistant", "blocks": [], "complete": True}]
    say(bridge, session, "count the mugs")
    say(bridge, session, "and the plates")
    result = bridge.server_wait.action({"id": session["id"], "action": "drop"})
    assert result["withdrawn"] and not result["deleted"] and result["written"]["text"] == "count the mugs\n\nand the plates"
    assert [row["id"] for row in session["messages"]] == ["m1", "m2"] and "server" not in session and not bridge.server_wait.held
    # A chat made for the message goes with it; Stop does the same as the button.
    made = bridge.send_message({"text": "a new one", "undo": 0})
    assert made["server"]["state"] == "silent"
    result = bridge.cancel({"id": made["id"]})
    assert result["deleted"] and result["written"]["text"] == "a new one" and made["id"] not in bridge.sessions and started == []


@ENGINE
def test_an_answer_goes_on_when_its_server_is_back(desk, monkeypatch):
    app, bridge, session, port, _script, started = desk
    server = listen(port)
    say(bridge, session, "count the mugs")
    assert sent(bridge, session) == ["count the mugs"]
    server.shutdown()
    server.server_close()
    went_on = []
    monkeypatch.setattr(bridge, "continue_answer", went_on.append)
    bridge.receive(session["id"], {"type": "assistant_start", "payload": {"id": "a1"}})
    bridge.receive(session["id"], {"type": "error", "payload": "APIConnectionError: Connection error."})
    bridge.receive(session["id"], {"type": "turn_finished"})
    assert session["server"]["state"] == "silent" and "held" not in session["server"] and not session.get("retry") and session["status"] == "idle"
    server = listen(port)
    try:
        spin_until(app, lambda: went_on, 15)
        assert went_on == [{"id": session["id"], "automatic": True}] and "server" not in session
    finally:
        server.shutdown()
        server.server_close()


@ENGINE
def test_a_key_that_is_refused_is_told_and_another_one_goes_on(desk, monkeypatch):
    app, bridge, session, port, _script, started = desk
    server = listen(port)
    went_on = []
    monkeypatch.setattr(bridge, "continue_answer", went_on.append)
    try:
        say(bridge, session, "count the mugs")
        bridge.receive(session["id"], {"type": "assistant_start", "payload": {"id": "a1"}})
        bridge.receive(session["id"], {"type": "error", "payload": "AuthenticationError: Error code: 401 - {'error': {'message': 'No auth credentials found'}}"})
        bridge.receive(session["id"], {"type": "turn_finished"})
        assert session["server"]["state"] == "key" and not session.get("retry")
        bridge.update_configuration({"theme": "light"})
        assert went_on == [], "nothing of it has changed"
        monkeypatch.setattr(bridge, "server_of", lambda _session: (f"http://127.0.0.1:{port}/v1", "another key"))
        bridge.update_configuration({"theme": "dark"})
        assert went_on == [{"id": session["id"], "automatic": True}]
    finally:
        server.shutdown()
        server.server_close()


@ENGINE
def test_a_message_that_waited_when_the_app_went(desk, tmp_path):
    """The power is cut while it waits: nothing runs by itself after the start, and nothing of the message is lost."""
    app, bridge, session, port, _script, _started = desk
    picture = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    say(bridge, session, "count the mugs", images=[{"name": "shelf.png", "data": picture}])
    say(bridge, session, "and the plates", files=[{"name": "list.txt", "data": "data:text/plain;base64,cGxhdGVz"}])
    assert session["server"]["held"] == 2
    bridge.flush()
    later = Bridge(Settings(tmp_path / "data"))
    try:
        chat = later.sessions[session["id"]]
        assert "server" not in chat and not later.server_wait.held and chat["status"] == "idle"
        asked, answer = chat["messages"]
        assert asked["text"] == "count the mugs\n\nand the plates" and (asked["images"][0]["name"], asked["attachments"][0]["path"]) == ("shelf.png", "list.txt")
        assert [(block["key"], block["params"]) for block in answer["blocks"]] == [("serverNotSent", {"name": f"127.0.0.1:{port}"})] and answer["interrupted"]
        memory = (tmp_path / "data" / "runtime" / session["id"] / "memory.json").read_text(encoding="utf-8")
        assert "count the mugs" in memory and "before this message reached a model" in memory
        later.start_process = lambda one, _options: later.processes.setdefault(one["id"], FakeProcess())
        later.continue_answer({"id": session["id"]})
        said = sent(later, chat)[-1]
        assert said.startswith("count the mugs\n\nand the plates") and all(row["copy"] in said for row in (asked["images"][0], asked["attachments"][0]))
        assert len(chat["messages"]) == 2 and chat["messages"][1]["blocks"] == [] and not chat["messages"][1].get("interrupted")
    finally:
        later.close()


@ENGINE
def test_a_closed_file_does_not_go_to_a_cloud_after_the_wait(desk, tmp_path):
    """It was given to a model of one's own; the chat is switched to a cloud while the message waits."""
    _app, bridge, session, port, _script, started = desk
    (tmp_path / ".env").write_text("KEY=1\n", encoding="utf-8")
    bridge.lock_setting("locks_enabled", True)
    bridge.lock_desk.add(bridge.lock_desk.list(tmp_path), tmp_path, {"paths": [".env"]})
    say(bridge, session, "what is in it?", attachments=[".env"])
    assert session["server"]["held"] == 1 and session["locks_read"] == [".env"]
    session["overrides"] = {}
    bridge.settings.save({"ollama_host": "https://api.example.com/v1", "model": "big"})
    session["options"].update(ollama_host="https://api.example.com/v1", model="big")
    bridge.server_wait.changed()
    assert started == [] and "server" not in session and not bridge.server_wait.held
    answer = session["messages"][-1]
    assert answer["interrupted"] and answer["blocks"][-1]["type"] == "error" and answer["blocks"][-1]["text"] == bridge.settings.text("lockedChatError")


@ENGINE
def test_who_began_it_hears_that_it_was_not_sent(desk):
    _app, bridge, session, _port, _script, _started = desk
    told = []
    bridge.schemes.finished = lambda sid, failed=False: told.append(("scheme", sid, failed))
    bridge.queue.chat_finished = lambda sid, stopped=False: told.append(("queue", sid, stopped))
    bridge.watchers.steps.chat_finished = lambda sid: told.append(("watcher", sid))
    say(bridge, session, "count the mugs")
    session["scheme_block"] = "block"
    bridge.server_wait.action({"id": session["id"], "action": "drop"})
    assert told == [("queue", session["id"], True), ("scheme", session["id"], True), ("watcher", session["id"])] and session["messages"] == []


@ENGINE
def test_what_could_not_go_on_says_why(desk, tmp_path):
    app, bridge, session, port, _script, started = desk
    def gone(_chat, _options): raise ValueError("The engine did not start")  # noqa: E306
    bridge.start_process, told = gone, []
    bridge.run_done = lambda sid, failed=False: told.append((sid, failed))
    say(bridge, session, "count the mugs")
    server = listen(port)
    try:
        spin_until(app, lambda: "server" not in session, 15)
        answer = session["messages"][-1]
        assert (session["status"], answer["interrupted"], answer["blocks"][-1]["type"], answer["blocks"][-1]["text"]) == ("idle", True, "error", "The engine did not start")
        assert told == [(session["id"], True)], "the queue goes on to its next task"
    finally:
        server.shutdown()
        server.server_close()
    from sim_gui.services.wrong import Wrong
    assert "C:/gone" in bridge.server_wait.words(Wrong("x", "folderGone", path="C:/gone")) and bridge.server_wait.words(ValueError("lockedChat")) == bridge.settings.text("lockedChatError")


@ENGINE
def test_what_was_chosen_for_the_message_is_what_it_leaves_with(desk):
    app, bridge, session, port, script, started = desk
    say(bridge, session, "count the mugs", permission_mode="acceptEdits", planning_enabled=False)
    waited = dict(session["options"])
    server = listen(port)
    try:
        spin_until(app, lambda: started, 15)
        assert {key: value for key, value in started[-1].items() if waited.get(key) != value and key != "mcp_overrides"} == {} and started[-1]["permission_mode"] == "acceptEdits"
    finally:
        server.shutdown()
        server.server_close()


def test_whose_server_it_is_and_what_an_error_says():
    assert place("http://localhost:8080/v1") == place("http://127.0.0.1:8080") == ("127.0.0.1", 8080)
    assert all(map(near, ("http://127.0.0.1:1", "http://192.168.1.20:8080/v1", "http://nas:11434", "http://box.local:1", "http://[::1]:8080")))
    assert not any(map(near, ("https://openrouter.ai/api/v1", "https://api.example.com", "", None)))
    assert all(map(WRONG_KEY.search, ("Error code: 401 - x", "Incorrect API key provided: sk-…", "invalid_api_key")))
    assert all(map(NO_MODEL.search, ("Error code: 404 - {'error': {'message': 'model \"qwen9\" not found, try pulling it first'}}", "The model `x` does not exist", "No endpoints found for x/y.", "x is not a valid model ID")))
    assert not any(pattern.search(text) for pattern in (WRONG_KEY, NO_MODEL) for text in ("Error code: 429 - rate limited", "Connection error.", "Error code: 400 - context too long", "port 4010 is closed"))


CARD = """([card, more]) => { const s = window.__fixture.session; s.status = 'idle'; delete s.question; s.messages = [{ id: 'u1', role: 'user', text: 'Собери отчёт', attachments: [], images: [] }];
  s.server = { address: '127.0.0.1:8080', url: 'http://127.0.0.1:8080/v1', since: Date.now() / 1000 - 14, held: true, ...card }; Object.assign(s, more || {}); window.__fixture.emit(); }"""


def shown(page, card, **more):  # noqa: F811
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    page.evaluate("document.querySelector('#server-card .question-header')?.setAttribute('data-old', '')")
    page.evaluate(CARD, [card, more])
    page.locator("#server-card:not(.hidden) .question-header:not([data-old])").wait_for()
    return page.locator("#server-card")


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((one) => one.method === method).map((one) => one.args)", method)


def test_the_card_of_a_server_that_is_off(page):  # noqa: F811
    card = shown(page, {"state": "off", "id": "qwen", "name": "Qwen4 35B"})
    assert card.locator(".question-header").inner_text() == "Сервер «Qwen4 35B» не запущен"
    assert card.locator(".question-actions .btn").all_inner_texts() == ["Запустить и отправить", "Подключение", "Не отправлять"]
    # Where the switch is turned off later is said beside it, and leads there.
    assert card.locator(".server-by-itself").inner_text().replace("\n", " | ") == "Впредь запускать самому, когда он нужен | Выключить потом: Настройки → Серверы моделей → Qwen4 35B."
    card.locator(".switch").check()
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'server_wait')")
    card.locator('[data-act="start"]').click()
    page.wait_for_function("window.__fixture.calls.filter((one) => one.method === 'server_wait').length === 2")
    assert calls(page, "server_wait") == [{"id": "fixture-session", "action": "on_demand", "on": True}, {"id": "fixture-session", "action": "start"}]
    card.locator(".link-button").click()
    page.locator('.settings-modal [data-server], .settings-modal [data-action="server-new"]').first.wait_for()


def test_the_card_while_it_starts_and_when_it_did_not(page):  # noqa: F811
    card = shown(page, {"state": "starting", "id": "qwen", "name": "Qwen", "line": "load_tensors: 41 of 49", "itself": True})
    line = card.locator(".server-line")
    assert "14 с" in line.inner_text().replace("\u202f", " ").replace("\u00a0", " ") and "load_tensors: 41 of 49" in line.inner_text() and "Он запускается сам, когда нужен. Выключить: Настройки → Серверы моделей → Qwen" in card.inner_text()
    # The next line comes without the card being drawn anew: a button under the pointer stays the same one.
    page.evaluate("() => { document.querySelector('#server-card .btn').kept = true; window.__fixture.session.server.line = 'warming up'; window.__fixture.emit(); }")
    page.wait_for_function("document.querySelector('[data-server-line]').textContent === 'warming up'")
    assert page.evaluate("document.querySelector('#server-card .btn').kept") is True
    card = shown(page, {"state": "failed", "id": "qwen", "name": "Qwen", "line": "no such file"})
    assert card.locator(".server-last").inner_text() == "no such file" and card.locator(".btn.primary").inner_text() == "Запустить ещё раз"


def test_the_other_cards(page):  # noqa: F811
    card = shown(page, {"state": "silent"})
    assert card.locator(".question-header").inner_text() == "По адресу 127.0.0.1:8080 никто не отвечает" and card.locator(".btn").all_inner_texts() == ["Подключение", "Записать, как её запускать", "Не отправлять"]
    card = shown(page, {"state": "key", "address": "openrouter.ai", "held": False})
    assert "openrouter.ai ответил, что ключ неверный" in card.inner_text() and card.locator(".btn").all_inner_texts() == ["Вписать ключ", "Другая модель"]
    card = shown(page, {"state": "model", "address": "openrouter.ai", "model": "x/y", "held": False})
    card.locator('[data-act="model"]').click()
    page.locator("#model-search").wait_for()
    page.keyboard.press("Escape")
    # What the user takes back stands in the field again; an agent's question comes before the card.
    shown(page, {"state": "silent"})
    page.evaluate("window.__fixtureReply = (method, args) => method === 'server_wait' ? { result: { withdrawn: true, deleted: false, written: { text: 'Собери отчёт', images: [], files: [], points: [], attachments: [] } } } : {}")
    page.locator('#server-card [data-act="drop"]').click()
    page.wait_for_function("document.querySelector('#prompt').value === 'Собери отчёт'")
    page.evaluate("() => { const s = window.__fixture.session; s.question = { id: 'q', kind: 'text', message: 'Which?' }; s.status = 'waiting'; window.__fixture.emit(); }")
    page.locator("#question:not(.hidden)").wait_for()
    assert page.locator("#server-card").evaluate("(node) => node.classList.contains('hidden') && !node.innerHTML")


def test_the_chat_beside_says_that_its_server_is_off(page):  # noqa: F811
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    page.evaluate("""() => { const f = window.__fixture, now = new Date().toISOString();
      f.sessions.push({ id: 'docs', title: 'Документация', project: 'F:/work/atlas', status: 'idle', created: now, updated: now, messages: [{ id: 'd1', role: 'user', text: 'Write the docs', attachments: [] }],
        server: { state: 'off', id: 'qwen', name: 'Qwen4 35B', address: '127.0.0.1:8080', url: 'http://127.0.0.1:8080/v1', since: Date.now() / 1000, held: 1 }, options: {}, stats: {}, subagents: {} });
      f.send('session_summary', f.sessions.at(-1)); }""")
    page.locator('.session-row[data-id="docs"]').click(button="right")
    page.locator('#popover [data-action="split-open"]').click()
    told = page.locator("#split-pane .split-waiting")
    told.wait_for()
    assert told.locator("strong").inner_text() == "Сервер «Qwen4 35B» не запущен" and told.locator('[data-action="split-main"]').inner_text() == "Сделать основным"


def test_the_dot_says_that_nobody_is_there(page):  # noqa: F811
    page.evaluate("window.__fixtureReply = (method) => method === 'model_place' ? { result: { own: true } } : method === 'model_there' ? { result: { there: false, address: '127.0.0.1:8080' } } : {}")
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    page.wait_for_function("[...document.querySelectorAll('[data-model-words]')].some((node) => node.textContent === 'Модель не отвечает')", timeout=9000)
    assert "127.0.0.1:8080" in page.locator("[data-model-place].away").first.get_attribute("title")
    dots = "[...document.querySelectorAll('[data-model-place].away :is(.status-dot, .tiny-dot)')].map((dot) => getComputedStyle(dot).backgroundColor)"
    grey = page.evaluate("() => { const one = document.body.appendChild(document.createElement('i')); one.style.color = 'var(--subtle)'; const colour = getComputedStyle(one).color; one.remove(); return colour; }")
    assert page.evaluate(dots) == [grey, grey], "in the corner and on the start page"
    # Words that take two lines, as they do in German: the dot stands at the first of them.
    page.locator(".profile [data-model-words]").evaluate("(node) => { node.textContent = 'Das Modell antwortet nicht, und das schon seit einer Weile'; }")
    middle, lines, round_still = page.locator(".profile [data-model-place]").evaluate("""(node) => { const dot = node.querySelector('.status-dot').getBoundingClientRect(), words = document.createRange();
      words.selectNodeContents(node.querySelector('[data-model-words]'));
      return [dot.top + dot.height / 2, [...words.getClientRects()].map((line) => [line.top, line.bottom]), dot.width === dot.height]; }""")
    assert len(lines) > 1 and abs(middle - sum(lines[0]) / 2) < 1.5 and round_still, (middle, lines, round_still)


def test_the_console_has_the_same_card():
    from sim_gui.console.asking import Asking, of_server
    from sim_gui.console.text import said
    from sim_gui.console.words import Words
    t = Words("ru")
    assert of_server(t, {"id": "x"}) is None
    def card(**more): return Asking(t, of_server(t, {"server": {"state": "off", "name": "Qwen", "address": "127.0.0.1:8080", "since": 1.5, "held": True, **more}}), "C:/work", 0.0)  # noqa: E306
    off = card()
    assert [(words, act) for words, _beside, act in off.choices] == [("Запустить и отправить", ("server", "start")), ("Не отправлять", ("server", "drop"))]
    drawn = "\n".join(said(line) for part in off.parts(80, 1, 40)[:3] for line in part)
    assert "Сервер «Qwen» не запущен" in drawn and "127.0.0.1:8080" in drawn and "уйдёт само" in drawn
    assert [act for _words, _beside, act in card(state="starting", held=False).choices] == [("server", "stop"), ("server", "drop")]
    assert "no such file" in "\n".join(said(line) for part in card(state="failed", line="no such file").parts(80, 1, 40)[:3] for line in part)
    for state in ("silent", "key", "model"):
        assert [act for _words, _beside, act in card(state=state).choices] == [("server", "drop")]
