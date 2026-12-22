"""The page: help of a stronger model (Settings -> Experimental): the card over the message box with the exact text
that would leave, the wait, the advice as a folded row, the chat menu's own button, the settings and the costs."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_honest_summary_page import RATIO  # noqa: E402
from test_interface_additions import setting  # noqa: E402

SPENT, LIMITS = {"chat": 0.1, "day": 0.2, "month": 1.4, "calls": 0}, {"chat": 0.5, "day": 2, "month": 10, "calls": 10}
OFFER = {"id": "o1", "sign": {"sign": "check", "check": "pytest -q <x>", "count": 3}, "at": 1, "tokens": 1900, "estimate": 0.02, "most": 0.07, "over": "",
         "to": {"id": "big", "name": "Qwen4 Max", "model": "qwen/qwen4-max", "own": False}, "spent": SPENT, "limits": LIMITS}
BIG = {"id": "big", "name": "Qwen4 Max", "host": "https://openrouter.ai/api/v1", "model": "qwen/qwen4-max", "api_provider": "openrouter", "access": "none"}


def show(page, status="running", messages=(), **session):  # noqa: F811
    setting(page, strong_help=True, strong_help_model="big", external_agents=[BIG])
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    page.wait_for_selector("#messages [data-message]")
    page.evaluate("""([status, messages, more]) => { const session = window.__fixture.session; delete session.help; Object.assign(session, more, { status, changes: null });
      if (messages.length) session.messages = messages; window.__fixture.emit(); }""", [status, list(messages), session])


def replies(page, body):  # noqa: F811
    page.evaluate("(body) => { window.__fixtureReply = new Function('method', 'args', body); }", body)


def asked(page):  # noqa: F811
    return page.evaluate("window.__fixture.calls.filter((c) => c.method === 'help').map((c) => c.args)")


def test_the_card_says_whom_why_and_how_much_and_shows_the_very_text(page):  # noqa: F811
    replies(page, "return method === 'help' ? { result: args.action === 'text' ? { text: '## The task\\nFix <b>it</b>' } : true } : null;")
    show(page, help={"offer": OFFER})
    card = page.locator('#help-card')
    expect(card.locator('.help-title')).to_have_text("Спросить Qwen4 Max?")
    expect(card.locator('.help-why')).to_have_text("Своя модель, похоже, застряла: pytest -q <x> не проходит 3 раза, хотя каждый раз что-то менялось.")
    expect(card.locator('.help-why code')).to_have_text("pytest -q <x>")
    expect(card.locator('.help-money')).to_have_text(re.compile(r"Примерно 0,02\s\$, не больше 0,07\s\$\s*За месяц потрачено 1,40\s\$ из 10,00\s\$"))
    expect(card.locator('.help-text')).to_have_count(0)
    leaves = card.locator('[data-action="help-text"]')
    expect(leaves).to_have_text(re.compile(r"Что уйдёт: короткая справка, примерно токенов: 1\s900, секреты скрыты"))
    expect(leaves).to_have_attribute("aria-expanded", "false")
    leaves.click()
    expect(card.locator('.help-text')).to_have_text("## The task\nFix <b>it</b>")
    page.evaluate("window.__fixture.emit()")  # the chat goes on under it: what is open stays open
    expect(card.locator('.help-text')).to_be_visible()
    # The message box stays in the window, however low that is.
    page.set_viewport_size({"width": 1000, "height": 620})
    page.wait_for_timeout(200)
    assert page.evaluate("document.querySelector('#composer').getBoundingClientRect().bottom <= innerHeight")
    page.set_viewport_size({"width": 1440, "height": 940})
    for theme in ("light", "dark"):
        setting(page, theme=theme)
        page.wait_for_timeout(300)
        for node in card.locator('.help-why, .help-money span, [data-action="help-text"], .help-never').all():
            assert node.evaluate(RATIO) >= 4.5, theme
    for action, button in (("ask", "Спросить"), ("no", "Нет, пусть продолжает"), ("mute", "Не предлагать в этом чате")):
        card.locator('button', has_text=re.compile(f"^{button}$")).click()
        assert wait_call(page, "help", lambda args, action=action: args["action"] == action) == {"id": "fixture-session", "action": action, "offer": "o1"}
    assert page.evaluate("window.__fixture.calls.filter((c) => c.method === 'send').length") == 0


@pytest.mark.parametrize("sign, more, words", [
    ({"sign": "errors", "count": 5}, {}, "неудачных вызовов подряд: 5"),
    ({"sign": "loop", "name": "read_file"}, {}, "повторяет один и тот же вызов, read_file"),
    ({"sign": "attempts", "check": "make test", "count": 2}, {}, "проверка проекта make test так и не прошла"),
    ({"sign": "goal", "count": 3}, {}, "цель не достигнута 3 раза подряд"),
    ({"sign": "asked", "question": "Why <so>?"}, {}, "Своя модель просит совета. Why <so>?"),
    ({"sign": "user"}, {"estimate": None, "most": None}, "Цена неизвестна"),
    ({"sign": "user"}, {"to": {**OFFER["to"], "own": True}, "estimate": 0, "most": 0}, "Свой сервер, бесплатно"),
    ({"sign": "user"}, {"over": "month"}, "Достигнут потолок: на месяц"),
])
def test_each_reason_and_each_price_in_words(page, sign, more, words):  # noqa: F811
    show(page, help={"offer": {**OFFER, "sign": sign, **more}})
    expect(page.locator('#help-card')).to_contain_text(words)
    if sign["sign"] == "user":
        expect(page.locator('#help-card .help-why')).to_have_count(0)
    if (more.get("to") or {}).get("own"):
        expect(page.locator('#help-card')).not_to_contain_text("потрачено")  # nothing about money for a server of one's own


def test_while_it_is_asked_the_user_may_stop_waiting(page):  # noqa: F811
    show(page, help={"preparing": True})
    card = page.locator('#help-card')
    expect(card).to_have_text(re.compile("Готовлю справку…"))
    page.evaluate("() => { window.__fixture.session.help = { asking: { id: 'o1', name: 'Qwen4 Max', since: Date.now() / 1000 - 12 } }; window.__fixture.emit(); }")
    expect(card).to_contain_text("Спрашиваю Qwen4 Max…")
    expect(card).to_contain_text(re.compile(r"1[2-9] с"))
    card.locator('button', has_text="Не ждать").click()
    assert wait_call(page, "help", lambda args: args["action"] == "stop")["id"] == "fixture-session"
    page.evaluate("() => { delete window.__fixture.session.help; window.__fixture.emit(); }")
    expect(card).to_be_hidden()


ADVICE = {"name": "Qwen4 Max", "model": "qwen/qwen4-max", "text": "Move `if not row` up.\n\n1. Then run it.", "cost": 0.021, "read": 1900, "written": 240, "cut": False,
          "sign": {"sign": "user"}}


def test_the_advice_is_a_folded_row_with_its_price(page):  # noqa: F811
    messages = [{"id": "u", "role": "user", "text": "Fix", "attachments": []},
                {"id": "adv", "role": "user", "text": "[Advice from another model]", "automatic": True, "advice": ADVICE, "attachments": []},
                {"id": "adv2", "role": "steering", "text": "[Advice]", "automatic": True, "pending": True, "attachments": [],
                 "advice": {**ADVICE, "cost": None, "cut": True}},
                {"id": "a", "role": "assistant", "complete": False, "blocks": [{"type": "content", "text": "Moving."}]}]
    show(page, messages=messages)
    row = page.locator('[data-message="adv"]')
    expect(row.locator('summary')).to_have_text(re.compile(r"Совет от Qwen4 Max\s*·\s*0,021\s\$"))
    expect(row).not_to_contain_text("[Advice from another model]")
    expect(row.locator('.advice-body')).to_be_hidden()
    row.locator('summary').click()
    expect(row.locator('.advice-body code')).to_have_text("if not row")
    expect(row.locator('.advice-body ol li')).to_have_text("Then run it.")
    look = "(node) => { const style = getComputedStyle(node); return [style.fontFamily, style.color]; }"
    assert row.locator('.advice-body p').evaluate(look) == page.locator('[data-message="a"] .markdown p').evaluate(look)  # words, not a log
    # The row and the box under it begin at one line, and the text has as much room under it as over it.
    edges = row.evaluate("""(node) => { const at = (selector) => node.querySelector(selector).getBoundingClientRect(), box = at('.advice-body');
      return [at('summary').left - box.left, at('.advice-body > :first-child').top - box.top, box.bottom - at('.advice-body > :last-child').bottom]; }""")
    assert abs(edges[0]) < 1 and abs(edges[1] - edges[2]) < 2, edges
    # Not the user's message: nothing to edit, delete or take back.
    expect(row.locator('.message-actions button:visible')).to_have_count(0)
    second = page.locator('[data-message="adv2"]')
    expect(second.locator('summary')).to_contain_text("оборван в конце")
    expect(second.locator('[data-action="steering-take"], [data-action="steering-now"]')).to_have_count(0)
    for theme in ("light", "dark"):
        setting(page, theme=theme)
        page.wait_for_timeout(300)
        assert row.locator('.advice-price').evaluate(RATIO) >= 4.5, theme
    # The arrow keys bring back what the user wrote, not the advice.
    page.locator('#prompt').focus()
    page.keyboard.press("ArrowUp")
    expect(page.locator('#prompt')).to_have_value("Fix")


def test_the_chats_menu_asks_at_any_time(page):  # noqa: F811
    show(page, status="idle")
    menu = page.locator('.conversation-header [data-action="session-menu"], [data-action="session-menu"]').last
    menu.click()
    expect(page.locator('#popover .menu-item').first).to_have_attribute("data-action", "help-open")
    page.locator('#popover [data-action="help-open"]').click()
    assert wait_call(page, "help", lambda args: args["action"] == "prepare")["id"] == "fixture-session"
    page.evaluate("() => { window.__fixture.session.help = { muted: true }; window.__fixture.emit(); }")
    menu.click()
    page.locator('#popover [data-action="help-unmute"]').click()
    assert wait_call(page, "help", lambda args: args["action"] == "unmute")
    setting(page, strong_help=False)
    menu.click()
    expect(page.locator('#popover .menu-item').first).to_be_visible()
    expect(page.locator('#popover [data-action^="help-"]')).to_have_count(0)


def test_a_refusal_is_told_in_words(page):  # noqa: F811
    replies(page, "return method === 'help' ? { error: 'This project is closed' } : null;")
    show(page, help={"offer": OFFER})
    page.locator('#help-card .btn.primary').click()
    expect(page.locator('#toasts')).to_contain_text("This project is closed")


def test_the_settings_section(page):  # noqa: F811
    replies(page, "return method === 'help' && args.action === 'view' ? { result: { spent: { chat: 0, day: 0, month: 1.4, calls: 0 } } } : null;")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    section = page.locator('[data-experiment="strong_help"]')
    expect(page.locator('#toggle-strong_help')).not_to_be_checked()
    expect(section.locator('.experiment-body')).to_have_count(0)
    page.locator('#toggle-strong_help').check()
    expect(section).to_contain_text("Сначала добавь модель в разделе «Другие модели».")  # there is none to ask yet
    expect(section.locator('#setting-strong_help_mode')).to_have_count(0)
    page.locator('.settings-modal [data-action="close-modal"]').first.click()
    page.locator('[data-action="settings-discard"].danger').click()
    setting(page, strong_help=True, external_agents=[BIG], strong_help_mode="ask", strong_help_model="",
            strong_help_chat_limit=0.5, strong_help_day_limit=2, strong_help_month_limit=10, strong_help_calls=10)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    expect(section).to_contain_text(re.compile(r"За этот месяц потрачено: 1,40\s\$\."))
    expect(section.locator('#setting-strong_help_model option')).to_have_text(["Выбери модель", "Qwen4 Max · openrouter.ai"])
    section.locator('#setting-strong_help_model').select_option("big")
    section.locator('#setting-strong_help_mode').select_option("auto")
    section.locator('#setting-strong_help_chat_limit').fill("0.25")
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: args.get("strong_help_model"))
    assert (saved["strong_help"], saved["strong_help_model"], saved["strong_help_mode"], saved["strong_help_chat_limit"], saved["strong_help_calls"]) == (True, "big", "auto", 0.25, 10)


def test_the_chats_cost_and_the_statistics_have_it(page):  # noqa: F811
    show(page, status="idle", others_cost=0.106)
    page.locator('[data-action="toggle-details"]').first.click()
    page.locator('.details-tabs [data-tab="activity"]').click()
    tile = page.locator('.cost-tile').first
    expect(tile).to_contain_text(re.compile(r"0,106\s\$"))
    expect(tile).to_contain_text(re.compile(r"Другие модели: 0,106\s\$"))
