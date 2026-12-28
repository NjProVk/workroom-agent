"""The page: the line under an answer with what the app recorded of its turn (Settings -> Agent),
its details, the buttons that ask the agent, and the same line on a scheme's block."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_scheme_team_page import block, team, with_scheme  # noqa: E402

CHECK = {"agent": "", "block": 3, "key": "pytest", "text": "pytest -q", "kind": "tests", "result": "failed", "code": 1, "passed": 123, "failures": 1}


# How far a text's colour is from what is behind it (WCAG contrast).
RATIO = """(node) => { const parse = (value) => value.match(/[\\d.]+/g).slice(0, 3).map(Number);
  const light = (rgb) => { const [r, g, b] = rgb.map((v) => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
    return .2126 * r + .7152 * g + .0722 * b; };
  let back = node; while (getComputedStyle(back).backgroundColor === 'rgba(0, 0, 0, 0)') back = back.parentElement;
  const [a, b] = [light(parse(getComputedStyle(node).color)), light(parse(getComputedStyle(back).backgroundColor))];
  return (Math.max(a, b) + .05) / (Math.min(a, b) + .05); }"""


def facts(state="checked", **more):
    return {"state": state, "also": [], "check": CHECK, "checks": [CHECK], "edits": [], "undone": [], "running": [], "named": [],
            "errors": 0, "changed": 1, "later": False, **more}


def tool(name, args, result="", state="done"):
    return {"type": "tool", "name": name, "args": args, "state": state, "result": result, "started": 1, "ended": 2}


def show(page, *answers, status="idle"):  # noqa: F811
    messages = []
    for index, answer in enumerate(answers):
        messages += [{"id": f"u{index}", "role": "user", "text": "Исправь", "attachments": []},
                     {"id": f"a{index}", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Готово."}], **answer}]
    setting(page, turn_facts=True)
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    page.evaluate("""([messages, status]) => { const session = window.__fixture.session; session.messages = messages; session.status = status;
      session.changes = null; window.__fixture.emit(); }""", [messages, status])


def test_the_line_says_what_was_checked_and_only_trouble_stands_out(page):  # noqa: F811
    good = {**CHECK, "result": "passed", "passed": 124, "failures": None, "code": None}
    show(page, {"facts": facts(check=good, checks=[good])}, {"facts": facts("failed", also=["undone"], undone=[{"block": 0, "name": "x", "text": "x"}] * 2)},
         {"facts": facts("stale")}, {"facts": facts("unchecked", check=None, checks=[])}, {"facts": facts("unknown")}, {"facts": facts("cut")}, {})
    lines = page.locator('.turn-facts .facts-head')
    expect(lines).to_have_text(["Проверено после последней правки: pytest -q — 124 прошло",
                                "Проверка не прошла: pytest -q — 1 упал, 123 прошло · 2 действия не выполнены",
                                "Проверка была до последней правки: pytest -q", "Правки не проверялись",
                                "Результат проверки неизвестен: pytest -q", "Ответ оборван: кончился лимит токенов"])
    weight = [int(lines.nth(index).locator('.facts-said').first.evaluate("node => getComputedStyle(node).fontWeight")) for index in range(6)]
    assert weight[0] == 400 and all(value >= 550 for value in weight[1:])
    muted = page.evaluate("getComputedStyle(document.querySelector('.answer-ended, .facts-head')).color")
    assert lines.first.locator('.facts-said').evaluate("node => getComputedStyle(node).color") == muted
    assert lines.nth(1).locator('.facts-said').first.evaluate("node => getComputedStyle(node).color") != muted
    # Never by colour alone: each has a mark, and trouble has another one than what is good.
    marks = [lines.nth(index).locator('svg').first.inner_html() for index in range(6)]
    assert marks[0] not in marks[1:] and marks[1] != marks[2]


def test_edits_that_were_taken_back_wait_for_no_check(page):  # noqa: F811
    show(page, {"facts": facts("unchecked", check=None, checks=[]), "reverted": True}, {"facts": facts("stale", also=["undone"], undone=[{"block": 0, "name": "x", "text": "x"}]), "reverted": True})
    lines = page.locator(".turn-facts")
    expect(lines.nth(0)).to_be_hidden()
    expect(lines.nth(1).locator(".facts-head")).to_have_text("1 действие не выполнено")
    expect(page.locator('.turn-facts [data-action="facts-ask"]')).to_have_count(0)


def test_a_problem_has_a_button_beside_it_in_the_last_answer_alone(page):  # noqa: F811
    show(page, {"facts": facts("unchecked", check=None)}, {"facts": facts("failed")})
    ask = page.locator('.turn-facts [data-action="facts-ask"]')
    expect(ask).to_have_count(1)
    expect(ask).to_have_text("Попросить исправить")
    page.locator('#prompt').fill('черновик')
    ask.click()
    sent = wait_call(page, "send")
    assert sent["id"] == "fixture-session" and sent["text"] == \
        "Проверка не прошла: `pytest -q` — 1 упал, 123 прошло. Найди причину, исправь и запусти проверку снова."
    assert not sent.get("automatic") and not sent.get("facts")
    expect(page.locator('#prompt')).to_have_value('черновик')  # what was being typed stays
    for state, text in (("unchecked", "Правки этого хода не проверены. Проверь их (запусти тесты проекта, если они есть) и скажи, чем кончилось."),
                        ("stale", "После `pytest -q` были ещё правки. Запусти проверку снова и скажи, чем кончилось.")):
        show(page, {"facts": facts(state)})
        expect(ask).to_have_text("Попросить проверить")
        ask.click()
        assert wait_call(page, "send", lambda args: args["text"] == text)
    # Nothing to press while the agent works, and nothing where all is well or cannot be told.
    show(page, {"facts": facts("failed")}, status="running")
    expect(page.locator('.turn-facts')).to_have_count(1)
    expect(ask).to_have_count(0)
    for state in ("checked", "unknown", "running", "undone"):
        show(page, {"facts": facts(state, undone=[{"block": 0, "name": "x", "text": "x"}])})
        expect(page.locator('.turn-facts')).to_have_count(1)
        expect(ask).to_have_count(0)


def test_a_cut_answer_says_so_once_and_goes_on_from_there(page):  # noqa: F811
    cut = {"ended_as": "length", "blocks": [{"type": "content", "text": "Сначала"}, {"type": "notice", "key": "answerCut", "text": "cut"}]}
    show(page, cut)
    expect(page.locator('.notice-block')).to_have_count(1)
    show(page, {**cut, "facts": facts("cut", check=None, checks=[])})
    expect(page.locator('.turn-facts')).to_have_count(1)
    expect(page.locator('.facts-head')).to_have_text("Ответ оборван: кончился лимит токенов")
    expect(page.locator('[data-action="facts-open"], .facts-chevron')).to_have_count(0)  # there is nothing to open
    expect(page.locator('.notice-block')).to_have_count(0)
    expect(page.locator('[data-action="continue-reply"]')).to_have_count(1)


def test_the_details_lead_to_each_call(page):  # noqa: F811
    blocks = [tool("edit_file", {"path": "src/parser.py"}), {"type": "content", "text": "Теперь тесты."}, tool("read_file", {"path": "a"}),
              tool("run_command", {"command": "pytest -q"}, "1 failed", "error"), {"type": "content", "text": "Готово."}]
    show(page, {"blocks": blocks, "facts": facts(
        "failed", also=["undone"], changed=2,
        checks=[{**CHECK, "block": 0, "text": "ruff check .", "kind": "lint", "code": None, "failures": 2, "passed": None, "before": True},
                {**CHECK, "block": 1, "agent": "Проверяющий", "agent_id": "agent-1", "result": "unknown", "why": "code"}, CHECK],
        edits=[{"agent": "", "block": 0, "path": "src/parser.py", "text": "src/parser.py"}, {"agent": "", "text": "README.md", "path": "README.md", "document": True},
               {"agent": "", "block": 3, "text": "src/<b>.py", "path": "src/<b>.py", "command": True, "by": "ruff format"}],
        undone=[{"agent": "", "block": 3, "name": "run_command", "text": "git push", "why": "refused"}],
        running=[{"agent": "", "block": 3, "text": "npm run dev"}], named=["npm run lint"])})
    head = page.locator('.facts-head')
    expect(head).to_have_attribute("aria-expanded", "false")
    expect(page.locator('.facts-body')).to_have_count(0)
    head.click()
    expect(head).to_have_attribute("aria-expanded", "true")
    body = page.locator('.facts-body')
    assert abs(head.bounding_box()["x"] - body.bounding_box()["x"]) < 1  # the line and its box begin at one place
    expect(body.locator('h5')).to_have_text(["Правки: 2", "Проверки по порядку", "Не выполнено", "Работает в фоне", "Названо в ответе, но не запускалось в этом ходе"])
    expect(body.locator('.facts-row')).to_have_text([
        re.compile(r"src/parser\.py"), re.compile(r"README\.md\s*документ"), re.compile(r"src/<b>\.py\s*командой ruff format"),
        re.compile(r"ruff check \.\s*2 ошибки · до последней правки"), re.compile(r"pytest -q\s*результат неизвестен · код завершения .* · Проверяющий"),
        re.compile(r"pytest -q\s*1 упал, 123 прошло"), re.compile(r"git push\s*отказано"), re.compile("npm run dev"), re.compile("npm run lint")])
    # A new draw of the chat leaves the details open.
    page.evaluate("window.__fixture.emit()")
    expect(body).to_be_visible()
    # A row opens what holds its call, and the call itself.
    expect(page.locator('[data-block="a0-3"]')).to_have_count(0)
    body.locator('button.facts-row', has_text="1 упал").click()
    call = page.locator('[data-block="a0-3"]')
    expect(call).to_be_visible()
    expect(call).to_have_attribute("open", "")
    expect(call).to_have_class(re.compile("facts-lit"))
    # What has no call of its own to show is no button.
    assert body.locator('.facts-row', has_text="README.md").evaluate("node => node.tagName") == "DIV"
    # The notes are as readable as the design asks: 4.5 to 1.
    for theme in ("light", "dark"):
        setting(page, theme=theme)
        page.mouse.move(0, 0)
        page.wait_for_timeout(300)
        for node in body.locator('h5, .facts-row small').all():
            assert node.evaluate(RATIO) >= 4.5, theme


def test_the_agent_asked_from_the_keyboard_leaves_the_focus_in_the_message_field(page):  # noqa: F811
    """The button goes away with what it asked for: what is written next is written there."""
    show(page, {"facts": facts("unchecked", check=None)})
    ask = page.locator('.turn-facts [data-action="facts-ask"]')
    page.keyboard.press("Shift")
    ask.focus()
    page.keyboard.press("Enter")
    wait_call(page, "send")
    page.evaluate("() => { const f = window.__fixture; f.session.messages.push({ id: 'next', role: 'assistant', complete: false, blocks: [] }); f.session.status = 'running'; f.emit(); }")
    expect(ask).to_have_count(0)
    expect(page.locator("#prompt")).to_be_focused()


def test_the_line_opens_downwards_and_a_second_press_closes_it(page):  # noqa: F811
    """At the end of the chat it stays under the hand, and not a row of what it opened, which leads elsewhere."""
    edits = [{"block": 0, "name": "edit_file", "text": f"shop/page{number}.py"} for number in range(8)]
    show(page, {"blocks": [{"type": "content", "text": "Готово.\n\n" * 60}], "facts": facts("unchecked", check=None, checks=[], edits=edits)})
    page.wait_for_function("(() => { const s = document.querySelector('#conversation-scroll'); return s.scrollHeight - s.scrollTop - s.clientHeight < 4; })()")
    head, body = page.locator(".turn-facts .facts-head"), page.locator(".turn-facts .facts-body")
    box = head.bounding_box()
    for count in (1, 0, 1):
        page.mouse.click(box["x"] + 60, box["y"] + box["height"] / 2)
        expect(body).to_have_count(count)
        page.wait_for_timeout(250)
        assert abs(head.bounding_box()["y"] - box["y"]) < 6


def test_a_subagents_check_opens_its_tab(page):  # noqa: F811
    show(page, {"facts": facts("checked", checks=[{**CHECK, "agent": "Проверяющий", "agent_id": "agent-1", "block": 0}])})
    page.evaluate("""() => { window.__fixture.session.subagents = { 'agent-1': { id: 'agent-1', name: 'Проверяющий', task: 'x', status: 'done', messages: [
      { id: 'm1', role: 'assistant', complete: true, blocks: [{ type: 'content', text: 'Проверил' }] }] } }; window.__fixture.emit(); }""")
    page.locator('.facts-head').click()
    page.locator('button.facts-row').click()
    expect(page.locator('#agent-tab-content')).to_be_visible()


def test_the_apps_question_to_the_agent_is_told_from_the_users_words(page):  # noqa: F811
    show(page, {})
    page.evaluate("""() => { window.__fixture.session.messages.push({ id: 'auto', role: 'user', text: '[From the app]', automatic: true, facts: true, attachments: [] });
      window.__fixture.emit(); }""")
    expect(page.locator('[data-message="auto"] .automatic-label')).to_have_text("Приложение спрашивает о проверке")


def test_the_summary_has_its_switch_among_the_answers(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    section = page.locator('[data-feature="turn_facts"]')
    expect(section).to_contain_text("Честный итог")
    expect(page.locator('#toggle-turn_facts')).not_to_be_checked()
    expect(section.locator('.feature-body')).to_have_count(0)
    page.locator('#toggle-turn_facts').check()
    expect(section.locator('[data-setting="turn_facts_return"]')).not_to_be_checked()
    section.locator('[data-setting="turn_facts_return"]').check()
    section.locator('[data-setting="turn_facts_checks"]').fill('make smoke*')
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: args.get("turn_facts"))
    assert saved["turn_facts_return"] is True and saved["turn_facts_checks"] == "make smoke*"


def test_a_schemes_block_shows_what_its_turn_did(page):  # noqa: F811
    blocks = [block("b1", "Кодер", 40, 40, start=True), block("b2", "Проверяющий", 340, 40)]
    told = {"b1": {"level": "bad", "text": "✕ Проверка не прошла: pytest — 1 упал"}}
    steps = [{"block": "b1", "name": "Кодер", "chat": "fixture-session", "status": "done", "confident": True}]
    run = {"id": "r1", "scheme_id": "t1", "name": "Команда", "task": "x", "status": "done", "chat": "fixture-session", "current_block": "", "started": 1,
           "finished": 2, "result": "", "reason": "", "steps": steps, "facts": told}
    with_scheme(page, team(blocks, [], mode="chain"), [run])
    card = page.locator('#scheme-blocks [data-block="b1"] .scheme-facts')
    expect(card).to_have_text("✕ Проверка не прошла: pytest — 1 упал")
    expect(page.locator('.scheme-facts')).to_have_count(1)
    for theme in ("light", "dark"):
        setting(page, theme=theme)
        page.wait_for_timeout(300)
        for level in ("ok", "warn", "bad"):
            assert card.evaluate("(node, level) => { node.className = 'scheme-facts ' + level; return (" + RATIO + ")(node); }", level) >= 4.5, (theme, level)
