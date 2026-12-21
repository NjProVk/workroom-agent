"""On the page: an answer that is missing or cut off says why in the reader's language, with what can be
done about it right there."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.engine.turn_support import ended_notice  # noqa: E402
from sim_gui.services.store import apply_event  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)


def ended(page, info, text="Начало ответа"):  # noqa: F811
    """The open chat's last answer, ended this way, as the app would have it."""
    session = {"messages": [{"id": "u", "role": "user", "text": "Вопрос", "attachments": []}], "stats": {}, "status": "running"}
    for event in ([{"type": "content", "payload": text}] if text else []) + \
            [{"type": "notice", "payload": ended_notice(info)}, {"type": "done", "payload": "[in English, for the model]"}, {"type": "turn_finished"}]:
        apply_event(session, event)
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("(messages) => { const s = window.__fixture.session; s.status = 'idle'; s.messages = messages; window.__fixture.emit(); }", session["messages"])
    return page.locator(".message.assistant").last


def test_an_answer_cut_at_the_limit_can_be_gone_on_with(page):  # noqa: F811
    answer = ended(page, {"reason": "length"})
    expect(answer.locator(".notice-block")).to_have_text("Ответ оборван: у модели кончился лимит на ответ")
    expect(answer.locator('[data-action="continue-reply"]')).to_be_visible()


def test_an_empty_answer_says_so_and_nothing_else(page):  # noqa: F811
    answer = ended(page, {"reason": "empty"}, "")
    expect(answer.locator(".message-content")).to_have_text("Модель ничего не ответила")
    expect(answer.locator('[data-action="continue-reply"]')).to_have_count(0)


def test_a_chat_too_long_is_compacted_from_its_notice(page):  # noqa: F811
    answer = ended(page, {"reason": "too_long", "limit": 32768, "detail": "maximum context length is 32768 tokens"}, "")
    notice = answer.locator(".notice-block")
    expect(notice).to_contain_text("Чат длиннее, чем вмещает модель (32")
    expect(answer.locator('[data-action="continue-reply"]')).to_have_count(0)  # it would be refused again
    notice.locator('[data-action="compact-chat"]').click()
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'send' && call.args.text === '/compact')")
