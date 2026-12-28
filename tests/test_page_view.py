"""A long chat opens with what can be seen of it; the steps' words, the thoughts and the subagents' transcripts come
when they are opened, and nothing of the chat is lost on the way. Bytes and requests are counted here, not seconds."""
from __future__ import annotations

import copy
import json
import sys

import pytest

from sim_gui import page_view
from test_qt_bridge import bridge_with_chat

EMOJI = "\U0001f7e1"
OUTPUT, THOUGHT = "строка вывода инструмента\n" * 40, "The file has to be read before it is changed. " * 20


def turn(prefix, index, steps):
    """An answer of so many steps, half of them thoughts."""
    blocks = []
    for step in range(steps // 2):
        blocks.append({"type": "thinking", "text": f"{prefix} thought {index}.{step} {THOUGHT}"})
        blocks.append({"type": "tool", "call_id": f"call-{index}-{step}", "name": "run_command", "state": "error" if step == 3 else "done", "started": 1.0, "ended": 2.5,
                       "args": {"command": f"python step_{index}_{step}.py " + "--flag " * 200, "description": "Runs a step", "note": "n" * 500},
                       "result": f"{prefix} output {index}.{step} {OUTPUT}", "result_bytes": 2000, "result_chars": 1100})
    blocks.append({"type": "content", "text": f"Готово {EMOJI} {prefix} answer {index}: see `src/module_{index}.py`."})
    return {"id": f"{prefix}-a{index}", "role": "assistant", "complete": True, "elapsed": 12.0, "blocks": blocks,
            "turn_files": [{"path": f"src/module_{row}.py", "backup": f"b{row}"} for row in range(30)]}


def talk(prefix, turns, steps):
    rows = []
    for index in range(turns):
        rows += [{"id": f"{prefix}-u{index}", "role": "user", "text": f"Question {index}", "attachments": [], "images": []}, turn(prefix, index, steps)]
    return rows


@pytest.fixture(scope="module")
def shape():
    """As the long chats of a real use are: 250 messages, 2500 steps, nine subagents of a megabyte each."""
    chat = talk("main", 125, 20)
    todos = [{"content": "First", "status": "completed"}, {"content": "Second", "status": "in_progress"}]
    chat[-3]["blocks"].insert(0, {"type": "tool", "name": "todo_write", "state": "done", "args": {"todos": todos}, "result": "ok"})
    agents = {f"g{index}": {"id": f"g{index}", "name": f"reader {index}", "agent": "general-purpose", "status": "completed", "task": "Read",
                            "messages": talk(f"g{index}", 20, 30)} for index in range(9)}
    return {"messages": chat, "subagents": agents}


@pytest.fixture
def opened(tmp_path, shape):
    """The bridge with that chat, and everything it says to the page."""
    _app, bridge, session = bridge_with_chat(tmp_path)
    session.update(copy.deepcopy(shape))
    said = []
    bridge.changed.connect(said.append)
    bridge.response.connect(said.append)

    def ask(method, **args):
        said.clear()
        bridge.request(json.dumps({"id": "q", "method": method, "args": {"id": session["id"], **args}}))
        answer = next(row for row in map(json.loads, said) if row.get("id") == "q")
        assert answer["error"] is None, answer["error"]
        return answer["result"]
    ask("bootstrap", incremental=True)
    yield bridge, session, said, ask
    bridge.close()


# -- What goes to the page -------------------------------------------------------------------------------------------

def test_a_long_chat_opens_with_a_small_part_of_it(opened):
    bridge, session, said, ask = opened
    whole = len(json.dumps(session, ensure_ascii=False))
    assert whole > 12_000_000
    page = ask("get_session")
    assert len(said) == 1 and len(said[0]) < whole / 12  # one text for Qt to take over, and a short one
    assert sys.getsizeof(said[0]) < 2.1 * len(said[0])  # the emoji did not make each letter four bytes wide
    assert "Готово" in said[0] and page["messages"][-1]["blocks"][-1]["text"].startswith(f"Готово {EMOJI}")
    said.clear()
    bridge.mark(session, True)  # "the chat as it is now" goes the same way
    assert len(said) == 1 and json.loads(said[0])["type"] == "session" and len(said[0]) < whole / 12


def test_what_can_be_seen_of_a_closed_step_is_there(opened, shape):
    _bridge, session, _said, ask = opened
    page = ask("get_session")
    assert [row["id"] for row in page["messages"]] == [row["id"] for row in session["messages"]]
    for shown, real in zip(page["messages"], session["messages"]):
        assert [block["type"] for block in shown.get("blocks") or []] == [block["type"] for block in real.get("blocks") or []]
    thought, call = page["messages"][1]["blocks"][:2]
    assert thought.keys() == {"type", "held"}
    assert call["name"] == "run_command" and call["state"] == "done" and (call["started"], call["ended"]) == (1.0, 2.5)
    assert call["args"]["description"] == "Runs a step" and call["args"]["command"].startswith("python step_0_0.py") and "note" not in call["args"]
    assert "result" not in call and len(json.dumps(call)) < 800
    # The list over the message field, the turn's files under the chat, and how many an earlier turn had.
    assert page["messages"][-3]["blocks"][0]["args"]["todos"][1]["content"] == "Second"
    assert len(page["messages"][-1]["turn_files"]) == 30 and page["messages"][1]["turn_files"] == {"length": 30}
    assert all("messages" not in agent and agent["name"] for agent in page["subagents"].values())
    assert session["messages"] == shape["messages"] and session["subagents"] == shape["subagents"]  # the chat itself is as it was


def test_every_word_left_out_can_be_asked_for(opened):
    _bridge, session, _said, ask = opened
    page = ask("get_session")
    asked = 0
    for shown, real in [*zip(page["messages"], session["messages"])][1:120:17]:
        for index, block in enumerate(shown.get("blocks") or []):
            if "held" in block:
                assert ask("chat_step", message_id=real["id"], index=index) == real["blocks"][index]
                asked += 1
    assert asked > 50
    assert ask("turn_files", message_id="main-a0") == session["messages"][1]["turn_files"]
    rows = ask("subagent_messages", subagent_id="g4")
    real = session["subagents"]["g4"]["messages"]
    assert [row["id"] for row in rows] == [row["id"] for row in real] and "held" in rows[1]["blocks"][1]
    assert ask("chat_step", message_id="g4-a0", index=1, subagent_id="g4") == real[1]["blocks"][1]


def test_what_is_not_there_is_an_answer_not_a_crash(opened):
    bridge, session, said, _ask = opened
    for method, args in (("chat_step", {"message_id": "gone", "index": 0}), ("chat_step", {"message_id": "main-a0", "index": 999}),
                         ("chat_step", {"message_id": "main-a0", "index": -1}), ("subagent_messages", {"subagent_id": "gone"}), ("turn_files", {"message_id": "gone"})):
        said.clear()
        bridge.request(json.dumps({"id": "q", "method": method, "args": {"id": session["id"], **args}}))
        assert json.loads(said[-1])["error"], method


def test_the_mark_of_a_step_changes_with_its_words_only(opened):
    _bridge, session, _said, ask = opened
    before = ask("get_session")["messages"][1]["blocks"]
    session["messages"][1]["bookmark"] = True
    assert ask("get_session")["messages"][1]["blocks"] == before
    session["messages"][1]["blocks"][1]["result"] = "[hidden]"
    after = ask("get_session")["messages"][1]["blocks"]
    assert [index for index, (one, two) in enumerate(zip(before, after)) if one != two] == [1]


def test_a_step_being_written_goes_whole_and_grows_piece_by_piece(opened):
    bridge, session, said, ask = opened
    bridge.receive(session["id"], {"type": "tool_start", "payload": {"id": "now", "name": "run_command", "args": {"command": "x" * 3000}}})
    bridge.receive(session["id"], {"type": "thinking", "payload": "I look at it. "})
    blocks = ask("get_session")["messages"][-1]["blocks"]
    assert blocks[-1]["text"] == "I look at it. "
    assert all(len(block["args"]["command"]) == 3000 for block in blocks if block.get("state") == "running")
    said.clear()
    bridge.receive(session["id"], {"type": "thinking", "payload": "Then I write. "})
    bridge.publish_dirty()
    news = json.loads(said[-1])
    assert news["type"] == "session_delta" and [change for _index, change in news["payload"]["blocks"]] == [{"append": "Then I write. "}]


def test_a_subagents_news_come_from_when_it_is_looked_at(opened):
    bridge, session, said, ask = opened
    agent = session["subagents"]["g2"]
    agent["status"] = "running"
    agent["messages"].append({"id": "g2-now", "role": "assistant", "complete": False, "blocks": [{"type": "content", "text": "Reading"}]})

    def news():
        said.clear()
        agent["messages"][-1]["blocks"][-1]["text"] += " on"
        bridge.dirty_agents.setdefault(session["id"], set()).add("g2")
        bridge.mark(session)
        bridge.publish_dirty()
        row = json.loads(said[-1])
        return row, row["payload"]["agents"]["g2"] if row["type"] == "session_delta" else row["payload"]["subagents"]["g2"]
    ask("get_session")
    row, told = news()
    assert row["type"] == "session_delta" and told["status"] == "running" and not {"messages", "tail", "blocks", "message_count"} & told.keys()
    assert ask("subagent_messages", subagent_id="g2")[-1]["blocks"][-1]["text"] == "Reading on"
    _row, told = news()
    assert told["message_count"] == 41 and told["blocks"] == [[0, {"append": " on"}]]
    # The whole chat goes: with the transcript that is open, and no other.
    bridge.published.pop(session["id"])
    row, told = news()
    assert row["type"] == "session" and told["messages"][-1]["blocks"][-1]["text"] == "Reading on on on"
    assert [key for key, one in row["payload"]["subagents"].items() if "messages" in one] == ["g2"]
    # Another chat, and back: nothing of it is open.
    other = bridge.store.create(session["project"], {})
    bridge.sessions[other["id"]] = other
    bridge.request(json.dumps({"id": "o", "method": "get_session", "args": {"id": other["id"]}}))
    assert not any("messages" in one for one in ask("get_session")["subagents"].values())


def test_a_step_of_any_shape_can_be_shown():
    odd = [{"type": "tool", "name": "x", "state": "done", "args": args, "result": result} for args, result in
           ((None, None), ("text", ["a"]), ([1], {"a": [1]}), ({"path": {"a": "b" * 900}, "query": 5}, 7))] + [{"type": "thinking"}, {"type": "content", "text": "Done"}]
    shown = page_view.messages([{"id": "a", "role": "assistant", "blocks": odd}, {"id": "u", "role": "user", "text": "q"}])[0]["blocks"]
    assert [block["args"] for block in shown[:3]] == [{}] * 3 and shown[3]["args"]["query"] == 5 and len(shown[3]["args"]["path"]) == 401
    assert all("held" in block for block in shown[:5]) and shown[5] == odd[5]


@pytest.mark.parametrize("value", [EMOJI, f"a{EMOJI}б\U0010ffff\U00010000", "только русский", "plain", "\ud83d", '"\\' + EMOJI, "\uffff\u2028"])
def test_the_text_for_the_page_reads_back_as_it_was(value):
    text = page_view.to_json({"text": value, EMOJI: [value]})
    assert json.loads(text) == {"text": value, EMOJI: [value]} and max(text) <= "\uffff"


# -- What the page does with it --------------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_a_web_host import host  # noqa: F401,E402 (fixture)
from test_frontend import away, launch, page  # noqa: F401,E402 (fixture)
from test_nothing_lost_page import calls, open_chat, reply  # noqa: E402
from test_qt_bridge import spin_until  # noqa: E402


def test_the_page_opens_every_hidden_part_from_the_app(host, shape):  # noqa: F811
    """The real page on the real bridge: a step, a thought, a step of a subagent, an earlier turn's files."""
    import threading
    app, server, bridge = host
    session = bridge.store.create(bridge.settings.values["default_project"], {})
    session.update(copy.deepcopy(shape), title="Long one")
    bridge.sessions[session["id"]] = session
    failed = []

    def drive():
        with playwright.sync_playwright() as pw:
            browser = launch(pw)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(server.url)
                page.locator(f'[data-action="session"][data-id="{session["id"]}"]').first.click()
                article = page.locator('#messages [data-message="main-a124"]')
                article.locator(".work-summary").click()
                article.locator(".sequence-summary").click()
                expect(article.locator(".tool-name").first).to_have_text("Runs a step")
                article.locator(".thought-block > summary").nth(2).click()
                expect(article.locator(".thought-body").nth(2)).to_contain_text("main thought 124.2")
                away(page)
                article.locator(".tool-summary").nth(4).click()
                step = article.locator(".tool-block").nth(4)
                expect(step.locator(".tool-result")).to_contain_text("main output 124.4")
                expect(step.locator(".tool-arguments")).to_contain_text('"note"')
                # What an earlier turn changed, asked for by its button.
                page.evaluate("""() => { const button = document.createElement('button'); button.dataset.action = 'turn-files'; button.dataset.id = 'main-a100'; document.body.append(button); button.click(); }""")
                expect(page.locator(".turn-file-list .change-file")).to_have_count(30)
                page.keyboard.press("Escape")
                page.locator('[data-action="agent-tab"][data-id="g3"]').first.click()
                own = page.locator('#agent-tab-content [data-message="g3-a19"]')
                own.locator(".work-summary").click()
                own.locator(".sequence-summary").click()
                own.locator(".tool-summary").nth(1).click()
                expect(own.locator(".tool-result").first).to_contain_text("g3 output 19.1")
                assert page.evaluate("window.uiErrors.length") == 0
            except Exception as error:  # told by the test's own thread
                failed.append(error)
            finally:
                browser.close()
    worker = threading.Thread(target=drive, daemon=True)
    worker.start()
    spin_until(app, lambda: not worker.is_alive(), timeout=120)
    if failed:
        raise failed[0]


HELD = [{"id": "u", "role": "user", "text": "Question", "attachments": [], "images": []},
        {"id": "a", "role": "assistant", "complete": True, "blocks": [
            {"type": "thinking", "held": 11}, {"type": "tool", "name": "read_file", "state": "done", "args": {"path": "a.py"}, "held": 22},
            {"type": "tool", "name": "read_file", "state": "done", "args": {"path": "b.py"}, "held": 33}, {"type": "content", "text": "Done."}]}]
STEP = {"type": "tool", "name": "read_file", "state": "done", "args": {"path": "a.py", "lines": 40}, "result": "the words of a.py\n" * 30}
GIVE = "return method === 'chat_step' ? { result: args.index ? %s : { type: 'thinking', text: 'a thought' }, delay: %d } : null"


def steps(page, delay, rows=None):  # noqa: F811
    open_chat(page)
    page.evaluate("(rows) => { const f = window.__fixture; f.session.status = 'idle'; f.session.messages = rows; f.emit(); }", rows or HELD)
    reply(page, GIVE % (json.dumps(STEP), delay))
    page.locator('[data-message="a"] .work-summary').click()
    page.locator('[data-message="a"] .sequence-summary').click()
    step = page.locator('[data-message="a"] .tool-block').first
    step.wait_for()
    return step


# Every state of the step a frame shows: closed, open with nothing in it, open with something.
WATCH = """() => { window.__seen = []; const node = document.querySelector('[data-message="a"] .tool-block');
  const look = () => { const now = !node.open ? 'closed' : node.querySelector('.tool-result') ? 'whole' : node.querySelector('.step-waiting') ? 'waiting' : 'empty';
    if (window.__seen.at(-1) !== now) window.__seen.push(now); requestAnimationFrame(look); }; look(); }"""


def test_a_step_opens_with_its_words_already_in_it_and_asks_once(page):  # noqa: F811
    step = steps(page, 40)
    page.evaluate(WATCH)
    step.locator("summary").click()
    expect(step.locator(".tool-result")).to_contain_text("the words of a.py")
    page.wait_for_function("window.__seen.at(-1) === 'whole'")
    assert page.evaluate("window.__seen") == ["closed", "whole"]
    for _ in range(2):
        step.locator("summary").click()
        page.wait_for_timeout(60)
    assert step.evaluate("(node) => node.open")
    assert calls(page, "chat_step") == [{"id": "fixture-session", "message_id": "a", "index": 1}]


def test_a_step_opens_from_the_keyboard_too(page):  # noqa: F811
    step = steps(page, 0)
    step.locator("summary").focus()
    page.keyboard.press("Enter")
    expect(step.locator(".tool-result")).to_contain_text("the words of a.py")


def test_words_long_in_coming_are_said_to_be_on_their_way(page):  # noqa: F811
    step = steps(page, 700)
    page.evaluate(WATCH)
    step.locator("summary").click()
    step.locator("summary").click()  # impatient: nothing breaks, and nothing is asked twice
    expect(step.locator(".step-waiting")).to_be_visible()
    expect(step.locator(".tool-result")).to_contain_text("the words of a.py")
    page.wait_for_function("window.__seen.at(-1) === 'whole'")
    assert page.evaluate("window.__seen") == ["closed", "waiting", "whole"] and step.locator(".step-waiting").count() == 0
    assert len(calls(page, "chat_step")) == 1


@pytest.mark.parametrize("delay", [0, 400])
def test_a_step_that_cannot_be_had_stays_closed_and_says_why(page, delay):  # noqa: F811
    step = steps(page, 0)
    reply(page, "return method === 'chat_step' ? { error: 'The app is busy', delay: %d } : null" % delay)
    step.locator("summary").click()
    expect(page.locator(".toast").first).to_contain_text("The app is busy")
    assert not step.evaluate("(node) => node.open") and step.locator(".step-waiting").count() == 0
    reply(page, GIVE % (json.dumps(STEP), 0))
    step.locator("summary").click()  # and can be tried again
    expect(step.locator(".tool-result")).to_contain_text("the words of a.py")


def test_an_open_step_stays_as_it_is_when_the_chat_comes_again(page):  # noqa: F811
    # Watched while it ran, so its words are on the page; then the turn ends and the chat comes without them.
    live = json.loads(json.dumps(HELD))
    live[1]["blocks"][1] = STEP
    step = steps(page, 60, live)
    step.locator("summary").click()
    expect(step.locator(".tool-result")).to_be_visible()
    page.evaluate(WATCH)
    page.evaluate("""() => { const node = document.querySelector('[data-message="a"] .tool-result'); node.dataset.same = 'yes'; node.scrollTop = 50; }""")
    page.evaluate("(rows) => { const f = window.__fixture; f.session.messages = rows; f.emit(); }", HELD)
    page.wait_for_timeout(300)
    assert page.evaluate("window.__seen") == ["whole"] and len(calls(page, "chat_step")) == 1
    assert step.locator(".tool-result").evaluate("(node) => [node.dataset.same, node.scrollTop]") == ["yes", 50]
    # Its words changed (a secret hidden since): the new ones take their place.
    changed = json.loads(json.dumps(HELD))
    changed[1]["blocks"][1]["held"] = 23
    reply(page, GIVE % (json.dumps({**STEP, "result": "[hidden]"}), 0))
    page.evaluate("(rows) => { const f = window.__fixture; f.session.messages = rows; f.emit(); }", changed)
    expect(step.locator(".tool-result")).to_have_text("[hidden]")


AGENT = {"id": "a1", "name": "reader", "agent": "general-purpose", "status": "running", "task": "Read"}


def test_a_subagents_transcript_comes_with_its_tab_and_lives_on(page):  # noqa: F811
    open_chat(page)
    page.evaluate("(agent) => { const f = window.__fixture; f.session.subagents = { a1: agent }; f.emit(); }", AGENT)
    reply(page, "return method === 'subagent_messages' ? { delay: 60, result: %s } : null" % json.dumps(
        [{"id": "s1", "role": "assistant", "complete": False, "blocks": [{"type": "content", "text": "I read"}]}]))
    tab = page.locator('[data-action="agent-tab"][data-id="a1"]').first
    expect(tab).to_be_visible()
    # News of a subagent nobody looked at: its state only.
    page.evaluate("""() => { const s = window.__fixture.session; window.__fixture.send('session_delta', { id: s.id, message_count: s.messages.length, agents: { a1: { id: 'a1', status: 'running' } } }); }""")
    page.wait_for_timeout(100)
    assert calls(page, "subagent_messages") == [] and len(calls(page, "get_session")) == 1
    tab.click()
    transcript = page.locator("#agent-tab-content .subagent-messages")
    expect(transcript).to_contain_text("I read")
    page.evaluate("""() => { const s = window.__fixture.session; window.__fixture.send('session_delta', { id: s.id, message_count: s.messages.length, agents: { a1: { id: 'a1', status: 'running',
      message_count: 1, tail: { id: 's1', role: 'assistant', complete: false }, block_count: 1, blocks: [[0, { append: ' the file' }]] } } }); }""")
    expect(transcript).to_contain_text("I read the file")
    assert len(calls(page, "subagent_messages")) == 1 and len(calls(page, "get_session")) == 1


def test_a_transcript_that_cannot_be_had_is_not_asked_for_with_every_piece(page):  # noqa: F811
    open_chat(page)
    page.evaluate("(agent) => { const f = window.__fixture; f.session.subagents = { a1: agent }; f.emit(); }", AGENT)
    reply(page, "return method === 'subagent_messages' ? { error: 'The app is busy' } : null")
    page.locator('[data-action="agent-tab"][data-id="a1"]').first.click()
    expect(page.locator(".toast").first).to_contain_text("The app is busy")
    for _ in range(5):
        page.evaluate("() => window.__fixture.emit()")
        page.wait_for_timeout(60)
    assert len(calls(page, "subagent_messages")) == 1


def test_the_changed_files_are_looked_through_once_for_a_list(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const f = window.__fixture; window.__read = 0;
      const words = Array.from({ length: 60 }, (_, index) => `\\`src/part_${index}.py\\` and \\`part_${index}.py\\``).join(', ');
      f.session.status = 'idle'; f.session.changes = { count: 3000, files: Array.from({ length: 3000 }, (_, index) => ({ path: `Src\\\\part_${index}.py`, status: 'M', added: 1, removed: 0 })) };
      f.session.messages = [{ id: 'u', role: 'user', text: 'q', attachments: [] }, { id: 'a', role: 'assistant', complete: true, blocks: [{ type: 'content', text: words }] }];
      const lower = String.prototype.toLowerCase; String.prototype.toLowerCase = function () { if (/part_\\d+\\.py/i.test(this)) window.__read++; return lower.call(this); };
      f.emit(); }""")
    links = page.locator('[data-message="a"] .path-link')
    expect(links).to_have_count(120)
    assert page.evaluate("window.__read") < 6000  # each of the 120 names through the whole list: 360 000
