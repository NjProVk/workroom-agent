"""A plan made before the work, a compaction, what a subagent was given: steps the app shows in an answer, and no tools the
agent called. They are named, not counted, and "no tool calls" beside an answer that has only a plan says no other thing."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)

ANSWER = """([steps, more]) => { const f = window.__fixture, at = Date.now() / 1000;
  const step = ([name, state = 'done']) => ({ type: 'tool', name, args: {}, result: 'ok', state, started: at - 6, ended: at });
  f.session.messages = [f.session.messages[0], { id: 'planned', role: 'assistant', complete: true, elapsed: 6, blocks: [...steps.map(step), { type: 'content', text: 'Готово: посмотрел и ответил.' }], ...more }];
  f.session.status = more.complete === false ? 'running' : 'idle'; f.emit(); }"""


def answer(page, *steps, **more):  # noqa: F811
    page.evaluate(ANSWER, [[list(step) for step in steps], more])
    return page.locator('.message.assistant').last


@pytest.fixture
def chat(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    return page


def test_a_plan_is_named_and_not_counted(chat):
    row = answer(chat, ("planning",), usage={"tools": 0})
    expect(row.locator(".work-label")).to_have_text("Ход работы · 6 с · план")
    expect(row.locator(".tools-chip")).to_have_text("без инструментов")  # which is so
    row.locator(".work-summary").click()
    expect(row.locator(".sequence-label")).to_have_text("План")
    expect(row.locator(".sequence-latest")).to_have_count(0)  # said once
    expect(row.locator(".sequence-status svg")).to_have_count(1)
    row = answer(chat, ("planning",), ("read_file",), ("run_command", "error"), usage={"tools": 2})
    expect(row.locator(".work-label")).to_have_text("Ход работы · 6 с · план · 2 вызова инструментов")
    # One of two went through: the plan is not the third.
    expect(row.locator(".work-summary .sequence-partial")).to_have_text(["1", "1"])


def test_the_other_steps_of_the_app_are_no_calls_either(chat):
    row = answer(chat, ("compact_context",), ("read_file",))
    expect(row.locator(".work-label")).to_have_text("Ход работы · 6 с · 1 вызов инструмента")
    row = answer(chat, ("compact_context", "error"),)
    expect(row.locator(".work-label")).to_have_text("Ход работы · 6 с")
    expect(row.locator(".work-summary .sequence-failed")).to_have_count(1)  # one that failed is still said


def test_while_the_plan_is_made_it_is_called_a_plan(chat):
    row = answer(chat, ("planning", "running"), complete=False)
    expect(row.locator(".sequence-label")).to_have_text("План")
    expect(row.locator(".sequence-status .spinner")).to_be_visible()


def test_the_panel_counts_calls_only(chat):
    answer(chat, ("planning",), ("read_file",), ("compact_context",), ("read_file",))
    chat.keyboard.press("Control+Shift+E")
    chat.locator('[data-action="details-tab"][data-tab="activity"]').click()
    expect(chat.locator(".stat-tile", has_text="Вызовы инструментов").locator("strong")).to_have_text("2")


@pytest.mark.parametrize("language, said", [("de", "Plan"), ("ar", "الخطة"), ("en", "plan")])
def test_it_is_said_in_the_language_of_the_page(chat, language, said):
    chat.evaluate("(language) => { const f = window.__fixture; f.settings.language = language; f.send('settings', f.settings); }", language)
    row = answer(chat, ("planning",), usage={"tools": 0})
    expect(row.locator(".work-label")).to_contain_text(said)
