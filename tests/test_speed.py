"""What keeps the interface fast. Nothing here waits for a stopwatch: a slow or a busy computer counts the same bytes,
the same elements and the same requests as a fast one; the one test of time compares a long chat with a short one in
the same page, by the page's own processor time."""
from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_qt_bridge import FakeProcess, bridge_with_chat  # noqa: E402

FRONTEND = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend"
# Elements the whole chat is inside of: watched by :has(), each piece of an answer has the chat looked through.
ABOVE_THE_CHAT = {"app-shell", "workspace", "workspace-body", "conversation", "conversation-scroll", "messages", "composer-area"}
WORDS = "The parser reads the header first and then every record in turn; when a record is cut off it keeps what it has. " * 3


def long_chat(count):
    rows = []
    for index in range(count // 2):
        rows.append({"id": f"u{index}", "role": "user", "text": f"Question {index}", "attachments": [], "images": []})
        rows.append({"id": f"a{index}", "role": "assistant", "complete": True, "blocks": [
            {"type": "tool", "name": "read_file", "args": {"path": "a.py"}, "state": "done", "result": "line\n" * 20},
            {"type": "content", "text": f"### Answer {index}\n\n{WORDS}\n\n```python\nprint({index})\n```\n\n- one\n- two"}]})
    return rows


# -- The styles ------------------------------------------------------------------------------------------------------

def rules_with_has():
    text = re.sub(r"/\*.*?\*/", "", (FRONTEND / "styles.css").read_text(encoding="utf-8"), flags=re.S)
    for selectors in re.findall(r"([^{}]+)\{", text):
        if ":has(" in selectors and not selectors.strip().startswith("@"):
            # Commas inside brackets belong to one selector.
            for selector in re.split(r",(?![^(]*\))", selectors):
                if ":has(" in selector:
                    yield " ".join(selector.split())


def without_brackets(selector):
    while "(" in selector:
        cut = re.sub(r"\([^()]*\)", "", selector)
        if cut == selector:
            break
        selector = cut
    return selector


def test_no_has_rule_restyles_every_button_of_the_chat():
    """The browser keeps one list of what :has() rules may touch, for the whole page: with a bare "button" in it every
    button of a long chat was restyled at each piece of an answer."""
    bare = [selector for selector in rules_with_has()
            if not re.search(r"[.#\[]|:has", re.split(r"[\s>+~]+", without_brackets(selector))[-1])]
    assert bare == []


def test_nothing_above_the_chat_is_watched_by_has():
    watched = [selector for selector in rules_with_has()
               for part in re.split(r"[\s>+~]+", re.sub(r":has\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)", ":HAS", selector))
               if ":HAS" in part and ABOVE_THE_CHAT & set(re.findall(r"\.([\w-]+)", part))]
    assert watched == []


# -- What goes to the page -------------------------------------------------------------------------------------------

def counted(bridge):
    sent = []
    for signal in (bridge.changed, bridge.response):
        signal.connect(sent.append)
    return sent


def test_the_page_starts_with_its_own_language_and_the_names_of_the_others(tmp_path):
    _app, bridge, _session = bridge_with_chat(tmp_path, {"language": "ru"})
    sent = counted(bridge)
    try:
        bridge.request(json.dumps({"id": "b", "method": "bootstrap", "args": {"incremental": True, "own_language": True}}))
        words = json.loads(sent[-1])["result"]["translations"]
        assert len(words["ru"]) > 1000 and len(words["en"]) > 1000 and words["de"] == {"languageName": "Deutsch"} and len(words) == 15
        assert len(sent[-1].encode()) < 1_200_000  # all fifteen: 3.7 MB
        # Another language is chosen: its words are there before the settings that name it, and once only.
        known = {"ru"}
        for language in ("de", "de", "ru"):
            sent.clear()
            bridge.request(json.dumps({"id": "s", "method": "save_settings", "args": {"language": language}}))
            told = [json.loads(raw) for raw in sent]
            named = next(index for index, row in enumerate(told) if (row.get("payload") or row.get("result") or {}).get("language") == language
                         and row.get("type") != "words")
            words = [index for index, row in enumerate(told) if row.get("type") == "words"]
            assert words == ([] if language in known else [0]) and named >= len(words)
            known.add(language)
    finally:
        bridge.close()


def test_a_sent_message_brings_only_what_is_new(tmp_path):
    _app, bridge, session = bridge_with_chat(tmp_path)
    session["messages"] = long_chat(400)
    session["status"] = "idle"
    bridge.start_process = lambda chat, options: bridge.processes.setdefault(chat["id"], FakeProcess())
    sent = counted(bridge)
    try:
        for name, args in (("bootstrap", {"incremental": True}), ("get_session", {"id": session["id"]})):
            bridge.request(json.dumps({"id": name, "method": name, "args": args}))
        whole = len(sent[-1])
        # The last answer still has something to tell when the message goes: it is told, too.
        session["messages"][-1]["elapsed"] = 12.5
        bridge.mark(session)
        sent.clear()
        bridge.request(json.dumps({"id": "s", "method": "send", "args": {"id": session["id"], "text": "and now?", "lean": True}}))
        told = [json.loads(raw) for raw in sent]
        answer = next(row for row in told if row.get("id") == "s")
        assert answer["error"] is None and answer["result"]["lean"] and "messages" not in answer["result"]
        news = [row["payload"] for row in told if row.get("type") == "session_delta"]
        assert news[0]["tail"]["elapsed"] == 12.5 and news[0]["message_count"] == 400
        assert news[-1]["tail"]["text"] == "and now?" and news[-1]["message_count"] == 401
        assert sum(map(len, sent)) < 60_000 < whole
        # Something before the new message changed as well: the chat goes whole.
        session.update(status="idle", retry={"message": session["messages"][-2]["id"]})
        sent.clear()
        bridge.request(json.dumps({"id": "s", "method": "send", "args": {"id": session["id"], "text": "and?", "lean": True}}))
        assert any(json.loads(raw).get("type") == "session" for raw in sent)
    finally:
        bridge.processes.clear()
        bridge.close()


def test_a_running_turn_brings_its_own_times_not_those_of_every_turn(tmp_path):
    """The turns' timeline: the running turn comes every second, the nineteen before it lie still."""
    _app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    session["messages"] = long_chat(4)

    def turn(number, spans):
        return {"id": f"t{number}", "title": "Fix it", "started": number, "ended": None, "spans": [
            {"lane": "tools", "kind": "tool", "start": number, "end": number + 1, "label": "grep"} for _ in range(spans)]}
    sent = counted(bridge)
    try:
        for name, args in (("bootstrap", {"incremental": True}), ("get_session", {"id": sid})):
            bridge.request(json.dumps({"id": name, "method": name, "args": args}))
        for number in range(20):
            bridge.receive(sid, {"type": "turn_timeline", "payload": turn(number, 200)})
        bridge.publish_dirty()
        first = json.loads(sent[-1])["payload"]
        assert [row["id"] for row in first["timeline_turns"]] == first["timeline_ids"] == [f"t{number}" for number in range(20)]
        sent.clear()
        bridge.receive(sid, {"type": "turn_timeline", "payload": turn(19, 201)})
        bridge.publish_dirty()
        news = json.loads(sent[-1])["payload"]
        assert [row["id"] for row in news["timeline_turns"]] == ["t19"] and len(news["timeline_ids"]) == 20 and "timeline" not in news
        # A new turn takes the place of the oldest; nothing changed, nothing sent.
        bridge.receive(sid, {"type": "turn_timeline", "payload": turn(20, 1)})
        bridge.publish_dirty()
        news = json.loads(sent[-1])["payload"]
        assert [row["id"] for row in news["timeline_turns"]] == ["t20"] and news["timeline_ids"][0] == "t1"
        bridge.receive(sid, {"type": "content", "payload": "word "})
        bridge.publish_dirty()
        assert not {"timeline", "timeline_turns", "timeline_ids"} & json.loads(sent[-1])["payload"].keys()
    finally:
        bridge.close()


def test_the_page_joins_the_running_turn_to_the_others(page):  # noqa: F811
    """A block's own tab shows the joined list, and it is told of nothing while another tab is in front."""
    code = "let told = 0; Workroom.onData((data) => { told += 1; document.body.textContent = JSON.stringify([(data.timeline || []).map((turn) => [turn.id, turn.spans.length]), told]); });"
    preload(page, [{"id": "probe", "name": "Probe", "enabled": True, "places": ["tab"], "data": ["timeline"], "code": code, "css": "", "height": 40}])
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.locator('[data-tab-key="ext:probe"] [data-action="extension-tab"]').click()
    body = page.frame_locator('.ext-block[data-extension="probe"] iframe').locator("body")
    expect(body).to_contain_text("[[],")
    news = """(changes) => { const f = window.__fixture, s = f.session;
      const turn = ([id, spans]) => ({ id, title: id, started: 1, ended: null, spans: Array(spans).fill({ lane: 'tools', kind: 'tool', start: 1, end: 2, label: 'x' }) });
      for (const [turns, ids] of changes) f.send('session_delta', { id: s.id, message_count: s.messages.length, timeline_turns: turns.map(turn), timeline_ids: ids }); }"""
    page.evaluate(news, [[[["a", 1], ["b", 1]], ["a", "b"]], [[["b", 3], ["c", 1]], ["b", "c"]]])
    expect(body).to_contain_text('[[["b",3],["c",1]],')
    times = json.loads(body.inner_text())[1]
    page.locator("#code-tab").click()
    for spans in (4, 5, 6):
        page.evaluate(news, [[[["c", spans]], ["b", "c"]]])
        page.wait_for_timeout(200)
    page.locator('[data-tab-key="ext:probe"] [data-action="extension-tab"]').click()
    expect(body).to_contain_text('[[["b",3],["c",6]],')
    assert json.loads(body.inner_text())[1] == times + 1


def test_a_window_of_the_systems_may_stay_open_as_long_as_it_takes(tmp_path, monkeypatch):
    """The page gives a request thirty seconds, and a file chosen after them was thrown away."""
    from PySide6.QtWidgets import QFileDialog
    _app, bridge, session = bridge_with_chat(tmp_path)
    told = []
    bridge.changed.connect(lambda raw: told.append(json.loads(raw)))
    bridge.response.connect(lambda raw: told.append(json.loads(raw)))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(tmp_path / "check.py"), ""))
    try:
        bridge.request(json.dumps({"id": "77", "method": "project_file", "args": {"id": session["id"], "title": "A script"}}))
        kinds = [row.get("type") or row.get("id") for row in told if row.get("type") == "under_way" or row.get("id") == "77"]
        assert kinds == ["under_way", "77"] and told[-1]["result"]["path"].endswith("check.py")
        assert next(row for row in told if row.get("type") == "under_way")["payload"] == {"id": "77"}
    finally:
        bridge.close()


def test_the_page_waits_for_a_request_that_is_under_way(page):  # noqa: F811
    page.clock.install()
    page.evaluate("""() => { window.__fixtureReply = (method) => (method === 'project_file' || method === 'hook_try' ? { delay: 90000 } : null);
      const f = window.__fixture; f.settings.hooks = [{ id: 'h1', event: 'pre_tool_use', match: '', command: 'x', timeout: 30, enabled: true }]; f.send('settings', f.settings); }""")
    page.locator('[data-action="settings"]').first.click()
    page.clock.run_for(500)
    page.locator('[data-action="settings-tab"][data-tab="hooks"]').click()
    page.locator('[data-action="hook-file"]').click()
    page.evaluate("window.__fixture.send('under_way', { id: window.__fixture.lastId })")
    page.clock.run_for(91_000)
    expect(page.locator('#hook-0-command')).to_have_value(re.compile("check.py"))


def test_the_list_of_changed_files_goes_once_not_with_every_piece(tmp_path):
    _app, bridge, session = bridge_with_chat(tmp_path)
    sent = counted(bridge)
    try:
        for name, args in (("bootstrap", {"incremental": True}), ("get_session", {"id": session["id"]})):
            bridge.request(json.dumps({"id": name, "method": name, "args": args}))
        bridge.receive(session["id"], {"type": "content", "payload": "The beginning. "})
        bridge.receive(session["id"], {"type": "file_changes", "payload": {"count": 300, "files": [
            {"path": f"src/module_{index}/parser.py", "status": "M", "added": 3, "removed": 1} for index in range(300)]}})
        bridge.publish_dirty()
        assert "module_299" in sent[-1]
        sent.clear()
        for _ in range(10):
            bridge.receive(session["id"], {"type": "content", "payload": "word "})
            bridge.publish_dirty()
        assert len(sent) == 10 and max(map(len, sent)) < 4000
    finally:
        bridge.close()


def test_a_large_chat_is_not_written_whole_every_two_seconds_while_it_is_answered(tmp_path, monkeypatch):
    from sim_gui import bridge as module
    _app, bridge, session = bridge_with_chat(tmp_path)
    clock, written = [1000.0], []
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    try:
        for size, most in ((20_000, 60), (900_000, 10), (1_800_000, 5), (9_000_000, 4)):
            monkeypatch.setattr(bridge.store, "save_later", lambda session, size=size: written.append(size) or size)
            session["status"] = "running"
            bridge.dirty.add(session["id"])
            bridge.flush()
            for _ in range(30):  # a minute of an answer, looked at every two seconds
                clock[0] += 2
                bridge.dirty.add(session["id"])
                bridge.flush(force=False)
            assert 4 <= written.count(size) <= most + 1, size
            bridge.dirty.add(session["id"])
            before = len(written)
            bridge.flush()  # its end, a sent message: at once
            assert len(written) == before + 1
    finally:
        monkeypatch.undo()
        bridge.close()


def test_the_servers_figures_are_asked_without_reading_the_certificates_anew(monkeypatch):
    import ssl
    from agent_sim.core.hosts import tls
    from sim_gui.services import server_metrics
    tls()
    read = []
    load = ssl.SSLContext.load_verify_locations
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", lambda self, *args, **kwargs: (read.append(1), load(self, *args, **kwargs))[1])
    for _ in range(3):
        server_metrics.fetch("http://127.0.0.1:9/v1", timeout=0.05)
    assert read == []


# -- The engine ------------------------------------------------------------------------------------------------------

def test_a_long_file_being_written_is_not_sent_again_with_every_piece(monkeypatch):
    from agent_sim.core.tool_args_stream import iter_tool_args_events
    from sim_gui.engine import worker as module
    told, so_far = [], {}
    monkeypatch.setattr(module, "emit", lambda kind, payload=None: told.append(json.dumps({"type": kind, "payload": payload})))
    engine = module.Worker()
    for call in range(2):
        for index in range(300):
            chunk = {"index": 0, "id": f"c{call}" if not index else None, "name": "write_file" if not index else None, "args": "a line of the file "}
            for event in iter_tool_args_events([chunk], so_far):
                engine.event(event.type, event.payload)
        engine.event("tool_call", {"name": "write_file", "call_id": f"c{call}", "args": {}})
        so_far.clear()
    names = [json.loads(row)["payload"]["name"] for row in told if json.loads(row)["type"] == "tool_args"]
    assert names == ["write_file"] * 2 and sum(map(len, told)) < 1000


def test_the_window_opens_without_the_engines_libraries():
    """A chat's tools and langchain are its engine's, a process of its own. One import that reaches them from the app's
    own code costs a second and a half of every start, while the window has nothing to show."""
    import subprocess
    import sys
    code = ("import sys; from sim_gui import bridge; "
            "print(sorted({'agent_sim.tools', 'langchain_core', 'langsmith', 'requests', 'rich', 'pydantic'} & set(sys.modules)))")
    said = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120)
    assert said.stdout.strip() == "[]", said.stdout + said.stderr[-2000:]


def test_an_engine_starts_without_the_consoles_and_ssh_libraries():
    import subprocess
    import sys
    code = ("import sys; from sim_gui.engine import worker; worker.preload(); from agent_sim.core.summarize import _encoding; "
            "print(sorted({'paramiko', 'prompt_toolkit', 'rich.markdown', 'markdown_it'} & set(sys.modules)), _encoding() is not None)")
    said = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120)
    assert "[] True" in said.stderr, said.stderr[-2000:]  # the engine keeps its own output for its events


def test_the_sdk_does_not_look_through_the_whole_conversation():
    """What it is given to turn into JSON is as small in a long chat as in a short one; the server gets it whole."""
    import httpx
    from langchain_core.messages import AIMessage, HumanMessage
    from agent_sim.core.chat_client import ChatOpenAI
    asked = []

    def reply(request):
        asked.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "a", "object": "chat.completion", "model": "test", "created": 1,
                                         "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}]})
    tool = {"type": "function", "function": {"name": "read_file", "parameters": {"type": "object", "properties": {}}}}
    talk = [message for index in range(50) for message in (HumanMessage(f"Question {index}"), AIMessage(f"Answer {index}"))] + [HumanMessage("And now?")]
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        model = ChatOpenAI(model="test", api_key="test", base_url="http://test.invalid/v1", http_client=client)
        assert model._get_request_payload(talk, tools=[tool])["messages"] == []
        assert model.invoke(talk, tools=[tool]).content == "ok"
    assert [row["content"] for row in asked[0]["messages"]] == [message.content for message in talk]
    assert asked[0]["tools"] == [tool] and "extra_body" not in asked[0]


# -- What the page does with it --------------------------------------------------------------------------------------

# The three places a transcript is read in: the open chat, a subagent's tab, the chat beside.
PLACES = {"chat": "#messages", "subagent": "#agent-tab-content .subagent-messages", "beside": "#split-pane .split-messages"}
OPEN = """([rows, place]) => { const f = window.__fixture, s = f.session; s.status = 'idle';
  if (place === 'subagent') s.subagents = { a1: { id: 'a1', name: 'reader', agent: 'general-purpose', status: 'running', task: 'Read', messages: rows } };
  else if (place === 'beside') f.send('session', { ...JSON.parse(JSON.stringify(s)), id: 'b', title: 'Beta', messages: rows });
  else s.messages = rows;
  f.emit(); }"""
# What the app sends while an answer is written: its beginning, then piece after piece.
SEND = """([place, count, row]) => { const f = window.__fixture, id = f.session.id;
  f.send('session_delta', place === 'subagent' ? { id, status: 'running', message_count: f.session.messages.length, agents: { a1: { message_count: count, ...row } } }
    : { id: place === 'beside' ? 'b' : id, status: 'running', message_count: count, ...row }); }"""
LIVE = {"id": "live", "role": "assistant", "complete": False}
BEGIN = {"tail": {**LIVE, "blocks": [{"type": "content", "text": "The answer begins. "}]}}
PIECE = {"tail": LIVE, "block_count": 1, "blocks": [[0, {"append": "and one more word "}]]}
ALL_DRAWN = "(box) => [...document.querySelectorAll(box + ' > .message')].every((node) => node.textContent.trim())"


def put(page, count, place="chat"):  # noqa: F811
    """A chat of so many messages, shown in one of the three places."""
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    page.wait_for_selector("#messages [data-message]")
    if place == "subagent":
        page.evaluate(OPEN, [long_chat(2), place])
        page.evaluate("""() => { const button = document.createElement('button'); button.dataset.action = 'agent-tab'; button.dataset.id = 'a1'; document.body.append(button); button.click(); }""")
    elif place == "beside":
        page.evaluate("""() => { const f = window.__fixture; f.sessions.push({ ...JSON.parse(JSON.stringify(f.session)), id: 'b', title: 'Beta' });
          const button = document.createElement('button'); button.dataset.action = 'split-open'; button.dataset.id = 'b'; document.body.append(button); button.click(); }""")
    page.wait_for_selector(PLACES[place] + " [data-message]")
    page.evaluate(OPEN, [long_chat(count), place])
    page.wait_for_function("([box, count]) => document.querySelectorAll(box + ' > .message').length === count", arg=[PLACES[place], count])


def show(page, count, place="chat"):  # noqa: F811
    put(page, count, place)
    page.wait_for_function(ALL_DRAWN, arg=PLACES[place], timeout=60000)
    page.evaluate(SEND, [place, count + 1, BEGIN])
    page.wait_for_function("(box) => document.querySelector(box).lastElementChild.textContent.includes('begins')", arg=PLACES[place])
    page.wait_for_timeout(500)


@pytest.mark.parametrize("place", PLACES)
def test_a_piece_of_an_answer_changes_its_own_message_only(page, place):  # noqa: F811
    show(page, 200, place)
    page.evaluate("""(box) => { window.__touched = new Set(); new MutationObserver((rows) => { for (const row of rows) {
        const article = (row.target.closest ? row.target : row.target.parentElement)?.closest('[data-message]'); if (article) window.__touched.add(article.dataset.message); } })
      .observe(document.querySelector(box), { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'title'] }); }""", PLACES[place])
    for _ in range(5):
        page.evaluate(SEND, [place, 201, PIECE])
        page.wait_for_timeout(80)
    assert page.evaluate("[...window.__touched]") == ["live"]


@pytest.mark.parametrize("place", PLACES)
def test_a_long_chat_opens_with_its_end_and_the_rest_comes_after(page, place):  # noqa: F811
    put(page, 2, place)
    # Other messages than the ones there: every one of the six hundred is new to the page.
    rows = [{**row, "id": "n" + row["id"]} for row in long_chat(600)]
    drawn = page.evaluate("""([box, open, rows, place]) => new Promise((done) => { const list = document.querySelector(box);
      new MutationObserver((_, seen) => { if (list.children.length < rows.length) return; seen.disconnect(); done([...list.children].map((node) => !!node.textContent.trim())); })
        .observe(list, { childList: true });
      eval(open)([rows, place]); })""", [PLACES[place], OPEN, rows, place])
    assert 0 < sum(drawn) <= 60 and all(drawn[-10:])
    page.wait_for_function(ALL_DRAWN, arg=PLACES[place], timeout=30000)


def test_a_piece_costs_about_the_same_in_a_long_chat(page):  # noqa: F811
    meter = page.context.new_cdp_session(page)
    meter.send("Performance.enable", {"timeDomain": "threadTicks"})

    def spent():
        return next(row["value"] for row in meter.send("Performance.getMetrics")["metrics"] if row["name"] == "TaskDuration")

    def cost(count):
        show(page, count)
        rows = []
        for _ in range(5):  # the best of five: what else runs on the computer only adds
            before = spent()
            for _ in range(6):
                page.evaluate(SEND, ["chat", count + 1, PIECE])
                page.wait_for_timeout(60)
            rows.append(spent() - before)
        return min(rows)
    short, long = cost(20), cost(800)
    assert long < 4 * short, (short, long)


# -- ... and what must not suffer from it ----------------------------------------------------------------------------

def test_the_whole_chat_can_be_looked_through_and_copied_as_soon_as_it_is_there(page):  # noqa: F811
    """Find in page and "select all" ask for words the page may not have drawn yet."""
    put(page, 2)
    page.evaluate("""([open, rows]) => { window.requestIdleCallback = () => 1; eval(open)([rows, 'chat']); }""", [OPEN, long_chat(400)])  # never any time to spare
    page.wait_for_function("document.querySelectorAll('#messages > .message').length === 400")
    assert not page.evaluate(ALL_DRAWN, "#messages")
    page.keyboard.press("Control+KeyF")
    assert page.evaluate(ALL_DRAWN, "#messages")
    assert page.evaluate("window.find('Answer 7')")


def test_a_message_far_away_is_brought_into_the_middle_and_stays_there(page):  # noqa: F811
    show(page, 400)
    where = """() => { const s = document.querySelector('#conversation-scroll').getBoundingClientRect(), r = document.querySelector('#messages [data-message="u60"]').getBoundingClientRect();
      return (r.top + r.bottom) / 2 - (s.top + s.bottom) / 2; }"""
    page.evaluate("document.querySelector('.outline-mark[data-message=\"u60\"]').click()")
    page.wait_for_timeout(300)
    assert abs(page.evaluate(where)) < 3
    page.wait_for_timeout(2500)  # its neighbours are let go again
    assert abs(page.evaluate(where)) < 3


def test_a_message_not_drawn_over_a_selection_is_drawn_once_it_is_gone(page):  # noqa: F811
    show(page, 40)
    page.evaluate("""() => { const node = document.querySelector('#messages [data-message="a18"] .markdown'), range = document.createRange(); range.selectNodeContents(node);
      getSelection().removeAllRanges(); getSelection().addRange(range); }""")
    rows = long_chat(40)
    rows[37]["blocks"][1]["text"] = "Written anew."  # a18
    page.evaluate(OPEN, [rows, "chat"])
    page.wait_for_timeout(200)
    text = "document.querySelector('#messages [data-message=\"a18\"] .markdown').textContent"
    assert "Answer 18" in page.evaluate(text)
    page.evaluate("getSelection().removeAllRanges()")
    page.wait_for_function(text + ".includes('Written anew.')")


def test_a_chat_that_starts_draws_its_own_row_of_the_list_only(page):  # noqa: F811
    changed = page.evaluate("""async () => { const f = window.__fixture, row = (i) => ({ id: 'row' + i, title: 'Chat ' + i, project: 'C:/p', updated: new Date(1.7e12 + i * 6e4).toISOString(),
        created: '2026-12-01T00:00:00+00:00', status: 'idle', pinned: false, archived: false, workspace_id: i % 2 ? 'w' : '' });
      f.settings.workspaces = [{ id: 'w', name: 'Work', folders: ['C:/p'] }]; f.send('settings', f.settings);
      for (let i = 0; i < 60; i++) f.send('session_summary', row(i));
      const added = [], seen = new MutationObserver((rows) => { for (const { addedNodes } of rows) added.push(...[...addedNodes].filter((node) => node.nodeType === 1).map((node) => node.dataset.id || node.className)); });
      seen.observe(document.querySelector('#sessions'), { childList: true, subtree: true });
      for (const i of [40, 41]) f.send('session_summary', { ...row(i), status: 'running' });
      await new Promise((done) => setTimeout(done, 50));
      return added; }""")
    assert changed == ["row40", "row41"]
    order = page.evaluate("[...document.querySelectorAll('#sessions .session-row')].map((node) => node.dataset.id).filter((id) => id.startsWith('row'))")
    assert order == [f"row{index}" for index in (*range(59, 0, -2), *range(58, -1, -2))]
    assert page.locator('.session-row[data-id="row41"] .row-running').count() == 1


def test_nothing_moves_on_the_first_screen_once_it_was_seen(page):  # noqa: F811
    logo = "document.querySelector('[data-logo=animated] img').getAttribute('src')"
    assert page.evaluate(logo) == "brand/mark-animated.svg"
    page.wait_for_timeout(10100)
    assert page.evaluate(logo) == "brand/mark.svg"


@pytest.mark.parametrize("place", ["subagent", "beside"])
def test_the_end_of_a_list_beside_the_chat_stays_its_end_in_a_narrower_window(page, place):  # noqa: F811
    show(page, 60, place)
    rest = """(box) => { let node = document.querySelector(box); while (node.scrollHeight <= node.clientHeight + 1) node = node.parentElement; return node.scrollHeight - node.scrollTop - node.clientHeight; }"""
    assert page.evaluate(rest, PLACES[place]) < 2
    for width in (1000, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        page.wait_for_timeout(400)
        assert page.evaluate(rest, PLACES[place]) < 2, width


def test_another_language_comes_with_its_words_never_through_english(page):  # noqa: F811
    seen = page.evaluate("""async () => { const f = window.__fixture, all = window.__fixtureTranslations, german = all.de, heading = document.querySelector('#session-heading'), seen = [];
      all.de = { languageName: 'Deutsch' };  // as the page starts: another language by its name alone
      new MutationObserver(() => seen.push(heading.textContent)).observe(heading, { childList: true, characterData: true, subtree: true });
      f.send('words', { language: 'de', words: german }); f.send('settings', { ...f.settings, language: 'de' });
      await new Promise((done) => setTimeout(done, 100));
      return [heading.textContent, ...seen, german.workspaces, all.en.workspaces]; }""")
    *shown, german, english = seen
    assert shown[0] == german and english not in shown
