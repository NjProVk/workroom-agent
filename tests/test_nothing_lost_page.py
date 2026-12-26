"""On the page: what was typed stays with its chat and is never wiped, a message that could not be sent
comes back, a planned retry can be called off, and an answer put back is told of."""
from __future__ import annotations

import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)

CHATS = """() => {
  const fixture = window.__fixture, make = (id, title, options) => ({ ...JSON.parse(JSON.stringify(fixture.session)), id, title, options,
    messages: [{ id: id + '-u', role: 'user', text: 'question of ' + title, attachments: [] },
               { id: id + '-a', role: 'assistant', complete: true, blocks: [{ type: 'content', text: 'Answer of ' + title }] }] });
  for (const [id, title] of [['b', 'Beta'], ['c', 'Gamma']]) {
    const chat = make(id, title, { model: 'old-model', ollama_host: 'https://old.example/v1' });
    fixture.sessions.push(chat);
    fixture.send('session_summary', { ...chat, messages: undefined });
  }
}"""


def reply(page, script):  # noqa: F811
    page.evaluate("(body) => { window.__fixtureReply = new Function('method', 'args', body); }", script)


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((call) => call.method === method).map((call) => call.args)", method)


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(.02)
    return False


def open_chat(page, sid="fixture-session"):  # noqa: F811
    page.locator(f'[data-action="session"][data-id="{sid}"]').first.click()
    expect(page.locator('#session-topline')).to_be_visible()


def typed(page):  # noqa: F811
    return page.locator("#prompt").input_value()


@pytest.fixture
def fast(page):  # noqa: F811
    """No wait before a message leaves."""
    page.evaluate("() => { window.__fixture.settings.send_delay_ms = 0; window.__fixture.send('settings', window.__fixture.settings); }")
    return page


def test_what_is_typed_right_after_enter_stays(fast):
    page = fast  # noqa: F811
    open_chat(page)
    reply(page, "return method === 'send' ? { delay: 400 } : null")
    page.fill("#prompt", "the first")
    page.press("#prompt", "Enter")
    assert until(lambda: typed(page) == "", 0.3)  # emptied at once, not when the app has answered
    page.keyboard.type("and the second")
    page.wait_for_timeout(700)
    assert typed(page) == "and the second" and calls(page, "send")[-1]["text"] == "the first"
    assert until(lambda: calls(page, "save_draft")[-1]["text"] == "and the second")


def test_enter_pressed_while_a_message_goes_sends_the_next_one_after_it(fast):
    """On a slow computer the first is still on its way: the key did nothing, and the second message stayed in the field."""
    page = fast  # noqa: F811
    open_chat(page)
    reply(page, "return method === 'send' ? { delay: 400 } : null")
    sent = lambda: [one["text"] for one in calls(page, "send")]  # noqa: E731
    page.fill("#prompt", "the first")
    page.press("#prompt", "Enter")
    page.fill("#prompt", "the second")
    page.press("#prompt", "Enter")
    assert sent() == ["the first"] and typed(page) == "the second"
    assert until(lambda: sent() == ["the first", "the second"]) and typed(page) == ""
    # What was written further after the key is not finished: it stays. Neither does a key alone send anything.
    page.wait_for_timeout(500)
    page.fill("#prompt", "the third")
    page.press("#prompt", "Enter")
    page.fill("#prompt", "and a")
    page.press("#prompt", "Enter")
    page.keyboard.type(" thought more")
    page.wait_for_timeout(600)
    assert sent()[2:] == ["the third"] and typed(page) == "and a thought more"
    page.press("#prompt", "Enter")
    page.press("#prompt", "Enter")
    page.wait_for_timeout(600)
    assert sent()[3:] == ["and a thought more"] and not calls(page, "cancel")


def test_the_next_message_does_not_go_after_one_that_came_back(fast):
    page = fast  # noqa: F811
    open_chat(page)
    reply(page, "return method === 'send' ? { delay: 300, error: 'No such model' } : null")
    page.fill("#prompt", "the first")
    page.press("#prompt", "Enter")
    page.fill("#prompt", "the second")
    page.press("#prompt", "Enter")
    expect(page.locator("#toasts")).to_contain_text("No such model")
    page.wait_for_timeout(400)
    assert len(calls(page, "send")) == 1 and typed(page) == "the first\n\nthe second"


def test_a_message_that_could_not_be_sent_comes_back_before_what_was_typed_after_it(fast):
    page = fast  # noqa: F811
    open_chat(page)
    reply(page, "return method === 'send' ? { delay: 300, error: 'No such model' } : null")
    page.fill("#prompt", "the first")
    page.press("#prompt", "Enter")
    page.wait_for_timeout(50)
    page.keyboard.type("and the second")
    expect(page.locator("#toasts")).to_contain_text("No such model")
    assert typed(page) == "the first\n\nand the second"


def test_a_chat_left_while_its_message_goes_stays_left(fast):
    page = fast  # noqa: F811
    page.evaluate(CHATS)
    open_chat(page)
    reply(page, "return method === 'send' ? { delay: 400, error: 'No such model' } : null")
    page.fill("#prompt", "for the first chat")
    page.press("#prompt", "Enter")
    open_chat(page, "c")
    expect(page.locator("#session-title")).to_have_text("Gamma")
    expect(page.locator("#toasts")).to_contain_text("No such model")
    assert typed(page) == ""
    open_chat(page)
    assert until(lambda: typed(page) == "for the first chat")


def test_two_chats_clicked_one_after_another_keep_their_own_drafts(page):  # noqa: F811
    page.evaluate(CHATS)
    open_chat(page, "b")
    page.fill("#prompt", "PRIVATE NOTES FOR BETA")
    open_chat(page)
    expect(page.locator("#prompt")).to_have_value("")
    # Beta takes longer to load than Gamma, clicked right after it: its reply comes too late.
    reply(page, "return method === 'get_session' ? { delay: args.id === 'b' ? 300 : 80 } : null")
    page.evaluate("""() => { const row = (id) => document.querySelector(`[data-action=session][data-id="${id}"]`);
                             row('b').click(); setTimeout(() => row('c').click(), 10); }""")
    page.wait_for_timeout(600)
    expect(page.locator("#session-title")).to_have_text("Gamma")
    assert typed(page) == ""
    reply(page, "return null")
    open_chat(page, "b")
    expect(page.locator("#prompt")).to_have_value("PRIVATE NOTES FOR BETA")


def test_what_is_typed_while_a_chat_loads_is_that_chats(page):  # noqa: F811
    page.evaluate(CHATS)
    open_chat(page)
    page.fill("#prompt", "mine")
    reply(page, "return method === 'get_session' ? { delay: 900 } : null")
    page.locator('[data-action="session"][data-id="b"]').first.click()
    page.locator("#prompt").focus()
    page.keyboard.press("End")
    page.keyboard.type(" for beta")
    page.wait_for_timeout(700)  # longer than a draft waits to be saved
    page.locator('[data-action="session"][data-id="c"]').first.click()
    expect(page.locator("#session-title")).to_have_text("Gamma")
    reply(page, "return null")
    assert typed(page) == ""
    open_chat(page)
    expect(page.locator("#prompt")).to_have_value("mine")
    open_chat(page, "b")
    expect(page.locator("#prompt")).to_have_value(" for beta")


def test_the_field_of_the_chat_beside_keeps_each_chats_own_text(page):  # noqa: F811
    page.evaluate(CHATS)
    open_chat(page)
    beside = "(id) => { const b = document.createElement('button'); b.dataset.action = 'split-open'; b.dataset.id = id; document.body.append(b); b.click(); b.remove(); }"
    page.evaluate(beside, "b")
    field = page.locator("#split-prompt")
    field.fill("only for Beta")
    page.evaluate(beside, "c")
    expect(page.locator(".split-head")).to_contain_text("Gamma")
    expect(field).to_have_value("")
    # The model the chat goes on with, not the one of a server that is no longer in Settings.
    page.evaluate("() => { Object.assign(window.__fixture.settings, { ollama_host: 'https://new.example/v1', model: 'new-model' }); window.__fixture.send('settings', window.__fixture.settings); }")
    reply(page, "return method === 'send' ? { delay: 300, error: 'refused' } : null")
    field.fill("hello Gamma")
    field.press("Enter")
    assert until(lambda: calls(page, "send"))
    assert calls(page, "send")[-1]["model"] == "new-model" and calls(page, "send")[-1]["id"] == "c"
    expect(field).to_have_value("")
    field.press_sequentially("more")
    expect(page.locator("#toasts")).to_contain_text("refused")
    expect(field).to_have_value("hello Gamma\n\nmore")
    page.evaluate(beside, "b")
    expect(field).to_have_value("only for Beta")
    # The same draft where the chat is opened itself.
    page.locator('.split-head [data-action="split-main"]').click()
    expect(page.locator("#session-title")).to_have_text("Beta")
    expect(page.locator("#prompt")).to_have_value("only for Beta")


def test_a_planned_retry_can_be_called_off_on_its_notice(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session, last = s.messages.at(-1);
      s.status = 'idle'; last.interrupted = true; last.complete = true;
      last.blocks.push({ type: 'notice', key: 'retryScheduled', detail: '1/3 · 10 s', text: '1/3 · 10 s' });
      s.retry = { message: last.id, at: Date.now() / 1000 + 10 }; window.__fixture.emit(); }""")
    button = page.locator('.notice-block [data-action="retry-cancel"]')
    expect(button).to_have_text("Отменить")
    button.click()
    assert until(lambda: calls(page, "retry_cancel") == [{"id": "fixture-session"}])
    page.evaluate("""() => { const s = window.__fixture.session; delete s.retry; s.messages.at(-1).blocks.at(-1).key = 'retryDropped'; window.__fixture.emit(); }""")
    expect(page.locator('.notice-block [data-action="retry-cancel"]')).to_have_count(0)
    expect(page.locator('.notice-block').last).to_contain_text("Повтор отменён")


@pytest.mark.parametrize("restored,text,field", [("edit", "better worded", "better worded"), ("again", "", ""), ("continue", "", "")])
def test_an_answer_put_back_is_told_of(fast, restored, text, field):
    page = fast  # noqa: F811
    open_chat(page)
    page.fill("#prompt", "an earlier message")
    page.press("#prompt", "Enter")
    expect(page.locator("#prompt")).to_have_value("")
    page.evaluate("() => { window.__fixture.session.status = 'starting'; window.__fixture.emit(); }")
    reply(page, f"return method === 'cancel' ? {{ result: {{ withdrawn: true, deleted: false, restored: '{restored}', text: '{text}' }} }} : null")
    page.locator("#send-button").click()
    expect(page.locator("#toasts")).to_contain_text("вернул его в поле ввода" if restored == "edit" else "прежний ответ на месте")
    assert typed(page) == field


def test_what_the_app_could_not_do_is_shown_as_a_toast(page):  # noqa: F811
    page.evaluate("() => window.__fixture.send('toast', 'Cannot start Python: no such file')")
    expect(page.locator("#toasts")).to_contain_text("Cannot start Python")
