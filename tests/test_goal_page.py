"""The goal bar and dialog, /goal in the command list, a subagent's Stop thinking, and their settings."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    # Loaded: what the test sends next is for the open chat, not for the one before it.
    expect(page.locator('#session-topline')).to_be_visible()


def set_goal(page, **values):  # noqa: F811
    page.evaluate("""(values) => { const s = window.__fixture.session;
      s.goal = { condition: 'all tests in test/auth pass and lint is clean', started: Date.now() / 1000 - 600,
        turns: 3, checks: 3, quiet: 0, verdict: 'not_met', reason: '2 tests still fail', paused: '', checking: '', waiting: false, ...values };
      window.__fixture.emit(); }""", values)


def test_the_goal_bar_shows_how_the_goal_goes(page):  # noqa: F811
    open_chat(page)
    bar = page.locator('#goal-bar')
    expect(bar).to_be_hidden()
    set_goal(page)
    expect(bar).to_be_visible()
    expect(bar).to_contain_text('all tests in test/auth pass')
    expect(bar).to_contain_text('агент работает · 10 мин · ходов 3 · проверок 3 · 2 tests still fail')
    set_goal(page, checking="c1")
    expect(bar).to_contain_text('проверяю, достигнута ли')
    # Paused: Continue is there, and it is asked for.
    set_goal(page, paused="stalled")
    expect(bar).to_have_class(re.compile(r"\bpaused\b"))
    expect(bar).to_contain_text('на паузе: агент перестал действовать')
    bar.locator('[data-action="goal-resume"]').click()
    assert page.evaluate("window.__fixture.calls.filter((c) => c.method === 'goal').at(-1).args") == {"id": "fixture-session", "action": "resume"}
    expect(bar.locator('[data-action="goal-resume"]')).to_have_count(0)
    # The dialog: the goal in full; Drop clears it.
    bar.locator('[data-action="goal-status"]').click()
    dialog = page.locator('.goal-modal')
    expect(dialog).to_contain_text('Условие')
    expect(dialog).to_contain_text('2 tests still fail')
    dialog.locator('[data-action="goal-clear"]').click()
    expect(page.locator('.goal-modal')).to_have_count(0)
    expect(bar).to_be_hidden()
    # /goal alone afterwards: how the last one ended.
    page.locator('#prompt').fill('/goal')
    page.locator('#prompt').press('Enter')
    expect(page.locator('.goal-modal')).to_contain_text('Цели нет.')
    expect(page.locator('.goal-modal')).to_contain_text('Снята')


def test_goal_is_in_the_command_list_and_its_messages_are_marked(page):  # noqa: F811
    open_chat(page)
    page.locator('#prompt').fill('/go')
    picker = page.locator('#command-picker')
    expect(picker).to_contain_text('/goal')
    picker.locator('[data-value="/goal "]').click()
    expect(page.locator('#prompt')).to_have_value('/goal ')
    page.evaluate("""() => { const s = window.__fixture.session;
      s.messages.push({ id: 'g1', role: 'user', text: '/goal ship it', goal: true, attachments: [] },
                      { id: 'g2', role: 'user', text: '[Goal check: not met yet. no build]', goal: true, automatic: true, attachments: [] });
      window.__fixture.emit(); }""")
    expect(page.locator('.message[data-message="g1"] .goal-label')).to_have_text('Цель')
    expect(page.locator('.message[data-message="g2"] .goal-label')).to_have_text('Продолжение к цели')


def test_a_subagents_thinking_is_stopped_from_its_tab(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      s.subagents = { w1: { id: 'w1', name: 'Проверка', agent: 'verification', status: 'running', task: 'Проверить',
        messages: [{ id: 'm', role: 'assistant', complete: false, blocks: [{ type: 'thinking', text: 'Hmm, maybe…' }] }] } };
      window.__fixture.emit(); }""")
    page.locator('[data-action="agent-tab"]').click()
    stop = page.locator('#agent-tab-content [data-action="subagent-stop-thinking"]')
    expect(stop).to_have_text('Прервать размышления')
    stop.click()
    assert page.evaluate("window.__fixture.calls.filter((c) => c.method === 'stop_thinking').at(-1).args") == {"id": "fixture-session", "subagent_id": "w1"}
    # Thinking over: the button goes.
    page.evaluate("""() => { const a = window.__fixture.session.subagents.w1;
      a.messages[0].blocks.push({ type: 'content', text: 'Done.' }); window.__fixture.emit(); }""")
    expect(page.locator('#agent-tab-content [data-action="subagent-stop-thinking"]')).to_have_count(0)


def test_goal_thinking_and_subagent_settings(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    main = page.locator('#settings-main')
    expect(main).to_contain_text('Цель (/goal)')
    expect(page.locator('#setting-goal_judge option').first).to_have_text('Модель чата (без перечитывания контекста)')
    page.locator('#setting-goal_max_turns').fill('12')
    page.locator('#agent-expert > summary').click()
    page.locator('#setting-thinking_stop_mode').select_option('message')
    page.locator('#setting-thinking_stop_note').fill('Хватит думать. Вот что было: {reasoning}')
    page.locator('[data-action="settings-tab"][data-tab="subagents"]').click()
    expect(main).to_contain_text('Разрешить запуск субагентов в фоне')
    main.locator('[data-setting="subagents_background"]').uncheck()
    page.locator('[data-action="save-settings"]').click()
    saved = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1).args")
    assert saved["goal_max_turns"] == 12 and saved["thinking_stop_mode"] == "message"
    assert saved["thinking_stop_note"] == "Хватит думать. Вот что было: {reasoning}" and saved["subagents_background"] is False
