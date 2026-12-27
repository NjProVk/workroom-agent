"""On the page: an answer that came without one tool call says so, a plan is approved as it is
written, the engine's own card shows the call, the mode picker follows the engine, and a speed
nobody measured is not shown as zero."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.engine.turn_support import question_view  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)

LEGEND = "y — выполнить один раз · n — отказать\nr — отказать и написать причину для агента"
PLAN = """# План

1. Прочитать `data.csv`: структура — три столбца
2. Написать `count.py`:

```python
import csv
for row in csv.reader(open("data.csv")):
    print(row)
```

3. Проверка: stdout должен быть `3`"""
ASK = "(q) => { const s = window.__fixture.session; s.status = 'waiting'; s.question = q; window.__fixture.emit(); }"


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#session-topline')).to_be_visible()


def change(page, script, *values):  # noqa: F811
    page.evaluate("(values) => { const s = window.__fixture.session; (" + script + ")(s, ...values); window.__fixture.emit(); }", list(values))


def test_an_answer_without_one_tool_call_says_so(page):  # noqa: F811
    open_chat(page)
    change(page, "(s) => { s.messages[1].usage = { read: 900, written: 14, calls: 1, exact: true, tools: 0 }; }")
    chip = page.locator('.message.assistant .tools-chip').first
    expect(chip).to_have_text('без инструментов')
    assert 'файлы не менялись' in chip.get_attribute('title') and 'выдумано' in chip.get_attribute('title')
    # A turn that called tools, and a chat without tools, carry no mark.
    change(page, "(s) => { s.messages[1].usage = { read: 900, written: 14, calls: 2, exact: true, tools: 3 }; }")
    expect(page.locator('.message.assistant .tools-chip')).to_have_count(0)
    change(page, "(s) => { s.messages[1].usage = { read: 900, written: 14, calls: 1, exact: true }; }")
    expect(page.locator('.message.assistant .tools-chip')).to_have_count(0)


def test_a_plan_is_shown_as_it_is_written(page):  # noqa: F811
    message = (f"Утвердить план\nПлан 1a2b3c4d5e6f\nФайл: C:\\data\\plans\\1a2b3c4d5e6f.md\n\n{PLAN}\n\n"
               f"Разрешить выполнение этого плана?\n\n{LEGEND}")
    open_chat(page)
    page.evaluate(ASK, {"id": "q-plan", "kind": "confirm", "message": message, "view": question_view(message, plan=PLAN),
                        "purpose": "plan", "plan": PLAN})
    card = page.locator('#question[data-id="q-plan"]')
    expect(card.locator('.question-header')).to_contain_text('Утвердить план')
    plan = card.locator('.question-plan')
    # Its list, its code with the indent kept, every line in its place.
    expect(plan.locator('ol > li')).to_have_count(3)
    expect(plan.locator('ol > li').first).to_contain_text('структура — три столбца')
    assert "\n    print(row)" in plan.locator('pre code').evaluate("node => node.textContent")
    expect(plan.locator('ol > li').last).to_contain_text('stdout должен быть')
    # None of the plan's lines became a fact of the card.
    expect(card.locator('.question-facts dt')).to_have_text(['Файл'])
    expect(card.locator('[data-action="answer"][data-value="y"]')).to_be_in_viewport()
    assert card.evaluate("node => node.scrollWidth <= node.clientWidth + 1")


def test_an_edit_waits_with_its_change_in_colours(page):  # noqa: F811
    lines = ["@@ -1,3 +1,3 @@", " def f():", "-    return {'a': 1}", "+    return {'a': 2}", " "]
    message = "Правка файла (diff)\nИнструмент: edit_file\nИзменить файл: a.py\n\n--- a/a.py\n+++ b/a.py\n" + "\n".join(lines) + "\n\n" + LEGEND
    open_chat(page)
    page.evaluate(ASK, {"id": "q-edit", "kind": "tool_confirm", "message": message, "view": question_view(message)})
    card = page.locator('#question[data-id="q-edit"]')
    expect(card.locator('.question-facts dt')).to_have_text(['Инструмент', 'Изменить файл'])
    change = card.locator('.question-diff')
    assert change.evaluate("(node) => [...node.children].map((line) => [line.className, line.textContent])") == [
        ["diff-line diff-place", "Строки 1–3"], ["diff-line", lines[1]], ["diff-line diff-remove", lines[2]], ["diff-line diff-add", lines[3]], ["diff-line", lines[4]]]
    expect(card.locator('[data-action="answer"][data-value="y"]')).to_be_in_viewport()


def test_the_engines_own_card_names_the_tool_and_shows_the_call(page):  # noqa: F811
    patch = "--- /dev/null\n+++ b/hello.txt\n@@ -0,0 +1,2 @@\n+привет\n+мир"
    message = ("Разрешение инструмента\napply_patch\npatch:\n  --- /dev/null\n  +++ b/hello.txt\n  @@ -0,0 +1,2 @@\n  +привет\n  +мир\n\n"
               + LEGEND)
    call = {"name": "apply_patch", "args": {"patch": patch}}
    open_chat(page)
    page.evaluate(ASK, {"id": "q-own", "kind": "confirm", "message": message, "view": question_view(message, call=call),
                        "purpose": "tool_permission", "call": call})
    card = page.locator('#question[data-id="q-own"]')
    expect(card.locator('.question-header')).to_contain_text('Разрешение инструмента: apply_patch')
    expect(card.locator('.question-arg dt')).to_have_text(['patch'])
    value = card.locator('.question-arg dd')
    assert value.evaluate("node => node.textContent") == patch
    assert value.evaluate("node => getComputedStyle(node).whiteSpace") == "pre-wrap"
    text = card.inner_text()
    assert "{'patch'" not in text and "\\n" not in text and "requires confirmation" not in text


def test_the_mode_picker_follows_the_engine(page):  # noqa: F811
    open_chat(page)
    page.locator('#permission-button').click()
    page.locator('[data-action="set-permission"][data-value="plan"]').click()
    expect(page.locator('#permission-button')).to_have_text('Только смотреть')
    change(page, "(s) => { s.options = { ...s.options, permission_mode: 'plan' }; }")  # as the app keeps it
    expect(page.locator('#permission-button')).to_have_text('Только смотреть')
    # The user approved a plan: the engine went back to its mode and the chat's options say so.
    change(page, "(s) => { s.options = { ...s.options, permission_mode: 'default' }; }")
    expect(page.locator('#permission-button')).not_to_have_text('Только смотреть')
    page.locator('#prompt').fill('дальше')
    page.locator('#prompt').press('Enter')
    sent = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'send').at(-1).args")
    assert sent["permission_mode"] == "default"


def test_a_speed_nobody_measured_is_not_shown_as_zero(page):  # noqa: F811
    open_chat(page)
    change(page, "(s) => { s.stats = { ...s.stats, tps: 0, out_tok: 30, tps_estimated: true }; }")
    speed = page.locator('#context-meter .context-speed')
    expect(speed).to_have_text('')
    change(page, "(s) => { s.stats = { ...s.stats, tps: 66.2, tps_estimated: false }; }")
    expect(speed).to_contain_text('66')
