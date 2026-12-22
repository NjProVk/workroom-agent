"""What keeps the interface fast. Nothing here waits for a stopwatch: a slow or a busy computer counts the same bytes,
the same elements and the same requests as a fast one; the one test of time compares a long chat with a short one in
the same page, by the page's own processor time."""
from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_qt_bridge import bridge_with_chat  # noqa: E402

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
