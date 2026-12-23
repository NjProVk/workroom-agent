"""Figures the page shows: what a chat really cost, with every answer written for it; dates of another year;
lengths of time; when a server's limit ends; and the outline that is not drawn anew with every token."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import time

import pytest

from sim_gui.services import stats
from test_nothing_lost import answer, asked, chat, rpc  # noqa: F401 (fixture)

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import AT_END, page, preload  # noqa: F401,E402 (fixture)
from test_reading_place import LONG  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def paid(usd, **more):
    return {"at": datetime.now(timezone.utc).isoformat(), "elapsed": 10, "usage": {"read": 1000, "written": 100, "calls": 1, "cost": usd, **more}}


def test_statistics_count_every_answer_that_was_paid_for():
    session = {"id": "c", "title": "Chat", "messages": [asked("m", "q"), {**answer("a", "third"), **paid(.01), "model": "m1",
               "variants": [{**paid(.02), "model": "m1"}, {**paid(.03), "model": "m2"}], "variant_index": 2}],
               "cut_answers": [{**paid(.04), "model": "m1"}]}
    found = stats.compute([session])
    assert found["total"]["cost"] == pytest.approx(.10) and found["total"]["turns"] == 4 and found["total"]["read"] == 4000
    assert {row["model"]: row["cost"] for row in found["by_model"]} == {"m1": pytest.approx(.07), "m2": pytest.approx(.03)}


def test_answers_cut_off_a_chat_keep_their_figures(chat):  # noqa: F811
    bridge, session, _ = chat
    bridge.settings.values["answer_variants"] = False
    session["messages"][1].update(paid(.01), model="m1")
    session["messages"][3].update(paid(.02, cache={"rows": [{"cached": 5, "fresh": 1}] * 40}), model="m1", variants=[{**paid(.03), "blocks": []}])
    assert rpc(bridge, "message_edit", id=session["id"], message_id="m1", text="better", resend=True)[1] is None
    kept = session["cut_answers"]
    assert [row["usage"]["cost"] for row in kept] == [.02, .03] and "rows" not in kept[0]["usage"].get("cache", {})
    # Taken back before the model was asked: nothing was cut.
    rpc(bridge, "cancel", id=session["id"])
    assert "cut_answers" not in session
    session["messages"][3].pop("variants")
    rpc(bridge, "regenerate", id=session["id"])
    assert [row["usage"]["cost"] for row in session["cut_answers"]] == [.02]


COSTS = """([settings, session]) => { const state = { settings, current: session, model: '' };
  const prices = { ok: true, endpoints: [{ name: 'Google', tag: 'google', prompt: 1, completion: 1 }] };
  const costs = ChatCosts.create({ state, rpc: async () => prices });
  costs.chatCost(); return new Promise((done) => setTimeout(() => done(costs.chatCost()), 50)); }"""


def test_a_chats_cost_counts_its_variants_and_what_was_cut_off(page):  # noqa: F811
    session = {"messages": [{**answer("a", "x"), **paid(.01), "variants": [paid(.01), paid(.02)]}], "cut_answers": [paid(.04)]}
    found = page.evaluate(COSTS, [{"ollama_host": "https://openrouter.ai/api/v1", "api_provider": "openrouter"}, session])
    assert found["usd"] == pytest.approx(.08) and found["estimated"] is False


def test_a_chat_of_the_users_own_server_costs_nothing(page):  # noqa: F811
    row = {**answer("a", "x"), "model_id": "qwen/qwen3-coder", **paid(0)}
    del row["usage"]["cost"]
    settings = {"ollama_host": "https://openrouter.ai/api/v1", "api_provider": "openrouter", "model": "qwen/qwen3-coder"}
    local = {"messages": [row], "options": {"ollama_host": "http://127.0.0.1:8080/v1"}, "stats": {"provider": "llamacpp"}}
    assert page.evaluate(COSTS, [settings, local]) is None
    # The same chat on OpenRouter is priced, whatever Settings say now.
    routed = {**local, "options": {"ollama_host": "https://openrouter.ai/api/v1"}, "stats": {"provider": "openrouter"}}
    assert page.evaluate(COSTS, [{"ollama_host": "http://127.0.0.1:8080/v1", "api_provider": "llamacpp"}, routed])["usd"] > 0


def test_a_date_of_another_year_says_its_year(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session; s.created = '2023-12-20T10:00:00+00:00'; s.updated = s.created;
      s.messages[0].at = s.created; s.messages.at(-1).at = s.created; window.__fixture.emit(); }""")
    expect(page.locator("#session-subtitle")).to_contain_text("2023")
    expect(page.locator(".message.user .message-time").first).to_contain_text("2023")
    this_year = page.evaluate("""() => { const s = window.__fixture.session, day = new Date(); day.setMonth(day.getMonth() === 0 ? 1 : 0, 3);
      s.created = day.toISOString(); window.__fixture.emit(); return String(day.getFullYear()); }""")
    expect(page.locator("#session-subtitle")).not_to_contain_text(this_year)


def test_a_length_of_time_never_has_sixty_of_anything(page):  # noqa: F811
    source = (ROOT / "sim_gui" / "builtin_extensions" / "turn-timeline" / "block.js").read_text(encoding="utf-8")
    code = re.search(r"  function length\(seconds\) \{.*?\n  \}\n", source, re.S).group(0)
    shown = page.evaluate("""([code, values]) => { const number = (value, digits = 0) => value.toFixed(digits), text = (key) => key[0];
      return values.map(eval('(' + code.trim().replace('function length', 'function') + ')')); }""", [code, [59.7, 119.6, 3599.6, 7199, 7201, 3660, 65]])
    assert shown == ["1 m", "2 m", "1 h", "2 h", "2 h", "1 h 1 m", "1 m 5 s"]


def test_a_limit_that_ends_another_day_names_the_day(page):  # noqa: F811
    from agent_sim.core import model_retry
    from sim_gui.engine.turn_support import retry_notice

    class Limited(Exception):
        status_code = 429

    def planned(seconds, now):
        error = Limited("later")
        error.response = type("Response", (), {"headers": {"retry-after": str(seconds)}, "status_code": 429})()
        return model_retry.plan(error, 0, now)
    noon = time.mktime((2098, 12, 22, 12, 0, 0, 0, 0, -1))  # no day this test is run on
    assert planned(3600, noon)["until"] == "13:00" and planned(24 * 3600, noon)["until"] == "2098-12-23 12:00"
    notice = retry_notice(planned(24 * 3600, noon))
    assert notice["params"]["until_at"] == noon + 24 * 3600
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""(notice) => { const m = window.__fixture.session.messages.at(-1);
      m.blocks.push({ type: 'notice', text: '', ...notice }); window.__fixture.emit(); }""", notice)
    expect(page.locator(".notice-block").last).to_contain_text("23 дек")


def test_the_outline_is_not_drawn_with_every_token(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate(LONG)
    page.wait_for_function(AT_END)
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      s.messages.push({ id: 'live', role: 'assistant', complete: false, blocks: [{ type: 'content', text: 'Start' }] }); window.__fixture.emit(); }""")
    page.wait_for_timeout(300)
    drawn = page.evaluate("""async () => { let count = 0; const strip = document.querySelector('#chat-outline');
      new MutationObserver(() => { count += 1; }).observe(strip, { childList: true });
      const find = document.querySelector; // one search of the whole page for each marked message
      document.querySelector = function (selector) { if (selector.includes('[data-message=')) count += 1; return find.call(this, selector); };
      for (let i = 0; i < 20; i++) { window.__fixture.session.messages.at(-1).blocks[0].text += ' word'; window.__fixture.emit(); await new Promise((done) => setTimeout(done, 40)); }
      delete document.querySelector;
      return count; }""")
    assert drawn == 0
    # A new mark is there at once, and an answer that has grown long moves the others.
    marks = page.locator("#chat-outline .outline-mark")
    before, first = marks.count(), marks.nth(20).evaluate("(node) => parseFloat(node.style.top)")
    page.evaluate("""() => { const s = window.__fixture.session; s.messages[3].bookmark = true;
      s.messages.at(-1).blocks[0].text += '\\n\\nA line of it.'.repeat(300); window.__fixture.emit(); }""")
    expect(marks).to_have_count(before + 1)
    page.wait_for_timeout(200)
    assert marks.nth(21).evaluate("(node) => parseFloat(node.style.top)") < first
