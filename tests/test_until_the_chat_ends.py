"""A command's card lets such commands run until the chat ends, and says which they are; what a chat runs without asking is
listed in the menu of permissions, where it can be taken back."""
import json

import pytest

from test_frontend import builtin, page, preload  # noqa: F401 (fixture)
from test_retry_tray_icons import ENGINE, FakeProcess, bridge_with_chat

CARD = """(call) => { const s = window.__fixture.session; s.status = 'waiting';
  s.question = { id: 'q-' + Math.random().toString(36).slice(2), kind: 'tool_confirm', message: 'Run?', ...call.more,
    view: { title: 'Run a command', rows: [['$', 'npm run build']], notes: [], options: { a: 'every one after it' } }, call: call.call };
  window.__fixture.emit(); return s.question.id; }"""


def card(page, more=None, **call):  # noqa: F811
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    question = page.evaluate(CARD, {"more": more or {}, "call": {"name": "run_command", "args": {"cmd_command": "npm run build"}, **call}})
    page.locator(f'#question[data-id="{question}"]').wait_for()
    return question


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((c) => c.method === method).map((c) => c.args)", method)


def buttons(page):  # noqa: F811
    return page.locator("#question .question-actions > button").all_inner_texts()


def test_such_commands_are_allowed_until_the_chat_ends(page):  # noqa: F811
    question = card(page, allow=["npm run *"])
    assert [" ".join(text.split()) for text in buttons(page)[:4]] == ["Разрешить", "npm run * до конца чата", "Любые до конца чата", "Отклонить"]
    such = page.locator('#question [data-action="allow-here"]')
    assert such.locator("code").inner_text() == "npm run *"
    assert such.get_attribute("aria-label") == such.get_attribute("title") == "Разрешать такие до конца чата: npm run *"
    such.click()
    assert calls(page, "allow_here") == [{"id": "fixture-session", "question_id": question}]
    assert calls(page, "answer") == []  # the bridge says yes itself, once the rule holds
    assert "npm run *" in page.locator(".toast").last.inner_text()


def test_a_line_of_several_commands_names_each_and_one_without_a_pattern_is_allowed_as_it_stands(page):  # noqa: F811
    card(page, allow=["git add *", "git commit *"])
    assert page.locator('#question [data-action="allow-here"] code').inner_text() == "git add *, git commit *"
    card(page, allow=[], same="=0f")
    such = page.locator('#question [data-action="allow-here"]')
    assert such.inner_text() == "Эту до конца чата" and such.get_attribute("aria-label") == "Разрешать эту команду до конца чата"


@pytest.mark.parametrize("more, call", [({}, {"allow": [], "same": ""}), ({"same_call": True}, {"allow": ["npm run *"]}), ({}, {"name": "write_file", "args": {"path": "a"}, "allow": ["npm run *"]})])
def test_where_no_rule_can_hold_there_is_no_such_button(page, more, call):  # noqa: F811
    card(page, more, **call)
    assert page.locator('#question [data-action="allow-here"]').count() == 0 and "Отклонить" in buttons(page)


def test_only_a_command_is_said_to_open_every_command(page):  # noqa: F811
    card(page, name="write_file", args={"path": "a.txt"})
    assert "До конца сессии" in buttons(page) and "Любые до конца чата" not in buttons(page)


def test_a_long_pattern_leaves_room_for_the_refusal(page):  # noqa: F811
    page.set_viewport_size({"width": 1100, "height": 700})
    card(page, allow=["python scripts/a_very_long_name_of_a_script_that_nobody_would_shorten.py *"])
    such, card_box = page.locator('#question [data-action="allow-here"]').bounding_box(), page.locator("#question").bounding_box()
    assert such["width"] <= 330
    refuse = page.locator('#question [data-action="answer"][data-value="n"]').bounding_box()
    assert refuse["x"] + refuse["width"] <= card_box["x"] + card_box["width"], "the refusal is out of sight"


def test_the_menu_lists_what_the_chat_runs_without_asking(page):  # noqa: F811
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    page.evaluate("""() => { const here = { rules: [{ rule: 'npm run *', said: 'npm run *' }, { rule: '=0f', said: 'cat a.txt > b.txt' }], any: true };
      window.__fixtureReply = (method, args) => { if (method !== 'chat_permits') return {};
        if (args.drop === '*') here.any = false; else if (args.drop) here.rules = here.rules.filter((one) => one.rule !== args.drop);
        return { result: structuredClone(here) }; };
      const s = window.__fixture.session; s.permits = here.rules.map((one) => one.rule); s.permits_said = { '=0f': 'cat a.txt > b.txt' }; window.__fixture.emit(); }""")
    page.locator('[data-action="permission-menu"]').first.click()
    rows = page.locator('#popover [data-action="permit-drop"]')
    page.wait_for_function("document.querySelectorAll('#popover [data-action=\"permit-drop\"]').length === 3")  # whether any command is allowed only the engine knows
    assert page.locator("#popover").inner_text().casefold().count("разрешено в этом чате") == 1 and rows.all_inner_texts() == ["Любые команды", "npm run *", "cat a.txt > b.txt"]
    assert rows.nth(1).get_attribute("title") == "Снова спрашивать: npm run *"
    rows.nth(1).click()
    page.wait_for_function("document.querySelectorAll('#popover [data-action=\"permit-drop\"]').length === 2")
    assert page.evaluate("document.activeElement.dataset.rule") == "=0f", "the keyboard lost its place"
    page.keyboard.press("ArrowUp")
    page.wait_for_timeout(500)
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelectorAll('#popover [data-action=\"permit-drop\"]').length === 1")
    assert [one.get("drop") for one in calls(page, "chat_permits")] == [None, "npm run *", "*"] and page.locator("#popover .menu-item.selected").count() == 1


def test_the_menu_does_not_wait_for_the_program(page):  # noqa: F811
    """It opens with the press, and the next key is its own, however long the answer takes."""
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    page.evaluate("""() => { const s = window.__fixture.session; s.permits = ['npm run *']; window.__fixture.emit();
      window.__fixtureReply = (method) => method === 'chat_permits' ? { result: new Promise(() => {}) } : {}; }""")
    page.wait_for_timeout(200)
    opened = page.evaluate("""async () => { document.querySelector('[data-action="permission-menu"]').click();
      await new Promise((done) => setTimeout(done)); // before any other key can come
      const menu = document.querySelector('#popover'); return [!menu.classList.contains('hidden'), [...menu.querySelectorAll('[data-action="permit-drop"]')].map((row) => row.innerText)]; }""")
    assert opened == [True, ["npm run *"]]
    page.keyboard.press("Escape")
    assert page.locator("#popover").is_hidden()


def test_a_chat_with_nothing_allowed_has_no_list(page):  # noqa: F811
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    page.locator('[data-action="permission-menu"]').first.click()
    page.locator('#popover [data-action="set-permission"]').first.wait_for()
    assert page.locator('#popover [data-action="permit-drop"]').count() == 0 and "разрешено в этом чате" not in page.locator("#popover").inner_text().casefold()


@ENGINE
def test_what_was_allowed_here_is_taken_back(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    process = FakeProcess()
    bridge.processes[session["id"]] = process
    try:
        session["permits"] = ["npm run *", "git add *"]
        assert bridge.chat_permits({"id": session["id"]}) == {"rules": [{"rule": "npm run *", "said": "npm run *"}, {"rule": "git add *", "said": "git add *"}], "any": False}
        assert bridge.chat_permits({"id": session["id"], "drop": "npm run *"}) == {"rules": [{"rule": "git add *", "said": "git add *"}], "any": False}
        assert [row["allow"] for row in process.written if row["type"] == "permission_rules"][-1] == ["run_command(git add *)", "run_command(git add)"]
        # "Any until the chat ends": the engine remembers it, and is told to ask again.
        ask = {"id": "q", "kind": "tool_confirm", "message": "Run?", "call": {"name": "run_command", "args": {"cmd_command": "npm test"}}}
        bridge.receive(session["id"], {"type": "question", "payload": ask})
        bridge.request(json.dumps({"id": "1", "method": "answer", "args": {"id": session["id"], "question_id": "q", "value": "a"}}))
        assert bridge.chat_permits({"id": session["id"]})["any"] is True
        assert bridge.chat_permits({"id": session["id"], "drop": "*"}) == {"rules": [{"rule": "git add *", "said": "git add *"}], "any": False}
        assert process.written[-1] == {"type": "ask_again", "tools": ["run_command", "terminal_run"]}
        # This very command is kept as a checksum, and shown as it was written.
        bridge.receive(session["id"], {"type": "question", "payload": {**ask, "id": "s", "call": {"name": "run_command", "args": {"cmd_command": "cat a.txt >  b.txt"}, "allow": [], "same": "=0f"}}})
        bridge.allow_here({"id": session["id"], "question_id": "s"})
        assert bridge.chat_permits({"id": session["id"]})["rules"][-1] == {"rule": "=0f", "said": "cat a.txt > b.txt"}
        # Another engine knows nothing of "any".
        process.any_commands = True
        bridge.processes[session["id"]] = FakeProcess()
        assert bridge.chat_permits({"id": session["id"]})["any"] is False
    finally:
        bridge.close()


def test_the_engine_asks_again_about_a_tool_allowed_for_the_session(monkeypatch):
    from agent_sim.core import confirmation
    asked = []
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", True)
    monkeypatch.setattr(confirmation, "confirm_action", lambda *_a, allow_session=None, **_k: (asked.append(1), allow_session(), confirmation.ConfirmationDecision(True))[-1])

    @confirmation.require_confirmation("Run {cmd_command}?", tool="run_command")
    def run(cmd_command: str) -> str: return "ran " + cmd_command

    @confirmation.require_confirmation("Write {path}?", tool="write_file")
    def write(path: str) -> str: return "wrote " + path

    try:
        assert run("one") == "ran one" and run("two") == "ran two" and write("a") == "wrote a" and len(asked) == 2
        confirmation.ask_again(["run_command", "terminal_run"])
        assert run("three") == "ran three" and len(asked) == 3 and write("b") == "wrote b" and len(asked) == 3
    finally:
        confirmation.ask_again(["run_command", "write_file"])
