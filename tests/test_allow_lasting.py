""""Always…" on an approval card: such a command in this project or in any of them, whatever only looks, a file or a folder. The rules are in
Settings -> Permissions, where they are taken away again."""
from __future__ import annotations

import json
import os

import pytest

from agent_sim.core.command_split import lasting_patterns
from agent_sim.core.only_looks import RULE
from test_frontend import page, preload  # noqa: F401 (fixture)
from test_retry_tray_icons import ENGINE, FakeProcess, bridge_with_chat


def card(identifier, name="run_command", **call):
    return {"id": identifier, "kind": "tool_confirm", "message": "Run?", "call": {"name": name, "args": {}, "allow": [], "same": "=0", "always": [], "looks": False, **call}}


@pytest.mark.parametrize("command, kept", [
    ("npm run build", ["npm run build *"]), ("make", ["make"]), ("npm run build && npm test", ["npm run build *", "npm test *"]), ("git status", ["git status *"]),
    # Never for good: what takes away, speaks to another computer, or runs whatever it is given.
    ("rm -rf dist", []), ("git push", []), ("npm test && rm a", []), ("sudo ls", []), ("node -e \"1\"", []), ("npm install", []), ("curl http://x", []), ("bash x.sh", []), ("echo hi > a.txt", []),
])
def test_what_may_be_allowed_for_good(command, kept):
    assert lasting_patterns(command) == kept


@ENGINE
def test_a_command_is_allowed_in_its_project_alone(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    process = bridge.processes[session["id"]] = FakeProcess()
    try:
        def always(identifier, where, **call):
            bridge.receive(session["id"], {"type": "question", "payload": card(identifier, **call)})
            bridge.request(json.dumps({"id": "1", "method": "allow_lasting", "args": {"id": session["id"], "question_id": identifier, "where": where}}))
            return [row for row in process.written if row["type"] == "answer"][-1:] == [{"type": "answer", "id": identifier, "value": "y"}]
        allowed = lambda: [row["allow"] for row in process.written if row["type"] == "permission_rules"][-1]  # noqa: E731
        assert always("a", "project", always=["npm run build *"])
        assert allowed() == ["run_command(npm run build *)", "run_command(npm run build)"] and bridge.settings.values["permission_projects"] == {session["project"]: ["run_command(npm run build *)"]}
        # Another project knows nothing of it, a branch of this one does, and so does the same folder written in another way.
        other = tmp_path / "other"
        other.mkdir()
        assert not any("npm run build" in rule for rule in bridge.chat_rules({"id": "x", "project": str(other)})["permission_allow"])
        branch = {"id": "y", "project": str(other), "worktree": {"project": session["project"]}}
        assert "run_command(npm run build *)" in bridge.chat_rules(branch)["permission_allow"]
        if os.name == "nt":
            assert "run_command(npm run build *)" in bridge.chat_rules({"id": "z", "project": session["project"].upper().replace("\\", "/")})["permission_allow"]
        # In any project, changes of a folder, and whatever only looks.
        assert always("b", "everywhere", always=["npm test *"]) and "run_command(npm test)" in bridge.chat_rules({"id": "x", "project": str(other)})["permission_allow"]
        assert always("c", "folder", name="edit_file", files=["src/app.py", "src/*"])
        assert {"edit_file(src/*)", "write_file(src/*)", "multi_edit(src/*)", "apply_patch(src/*)"} <= set(allowed()) and "edit_file(src/app.py)" not in allowed()
        assert always("d", "file", name="write_file", files=["src/app.py", "src/*"]) and "write_file(src/app.py)" in allowed()
        assert RULE not in allowed() and always("e", "looks", looks=True) and RULE in allowed() and bridge.settings.values["permission_looks"] is True
        # A scheme's block has rules of its own.
        assert not bridge.chat_rules({"id": "s", "project": session["project"], "overrides": {"permission_allow": []}})["permission_allow"]
        # What the engine did not offer is not taken from the page.
        for number, (where, call) in enumerate([("project", {}), ("everywhere", {}), ("looks", {"always": ["git status *"]}), ("file", {"always": ["x *"]}), ("folder", {"name": "edit_file", "files": ["a.py"]}), ("nonsense", {"always": ["x *"]})]):
            assert not always(f"no{number}", where, **call), (where, call)
        # Taken away in Settings: the chat that runs is told at once.
        bridge.request(json.dumps({"id": "2", "method": "save_settings", "args": {"permission_projects": {}, "permission_looks": False}}))
        assert allowed() == []
    finally:
        bridge.close()


@ENGINE
def test_a_folder_made_for_one_chat_is_no_project(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    process = bridge.processes[session["id"]] = FakeProcess()
    folder = tmp_path / "AgentSim" / "chat-20261229-120000-abcdef"
    folder.mkdir(parents=True)
    session["project"] = str(folder)
    try:
        assert bridge.project_of(session) == ""
        bridge.receive(session["id"], {"type": "question", "payload": card("a", always=["npm test *"])})
        with pytest.raises(ValueError):
            bridge.allow_lasting({"id": session["id"], "question_id": "a", "where": "project"})
        assert bridge.allow_lasting({"id": session["id"], "question_id": "a", "where": "everywhere"})["rules"] == ["run_command(npm test *)"]
        assert process.written[-1] == {"type": "answer", "id": "a", "value": "y"}
    finally:
        bridge.close()


def test_the_files_a_card_offers(tmp_path, monkeypatch):
    from agent_sim.core import config, permissions
    monkeypatch.setattr(config, "get_files_base_path", lambda: tmp_path.resolve())
    (tmp_path / "src").mkdir()
    offered = permissions.lasting_files
    assert offered("edit_file", {"path": "src/app.py"}) == ["src/app.py", "src/*"] and offered("write_file", {"path": str(tmp_path / "src" / "new.py")}) == ["src/new.py", "src/*"]
    assert offered("edit_file", {"path": "a.py"}) == ["a.py"], "the project's own folder is not offered whole"
    assert offered("edit_file", {"path": "../a.py"}) == [] and offered("edit_file", {"path": ".git/hooks/x"}) == [] and offered("run_command", {"path": "a.py"}) == [] and offered("delete_file", {"path": "a.py"}) == []
    monkeypatch.setattr(permissions, "get_permission_context", lambda context=permissions.PermissionContext(allow_rules=["edit_file(src/*)"]): context)
    assert permissions.check_tool_permission("edit_file", {"path": "src/deep/app.py"}).behavior == "allow" and permissions.check_tool_permission("edit_file", {"path": "a.py"}).behavior == "ask"


ASK = """([call, more]) => { const s = window.__fixture.session; s.status = 'waiting'; s.project = 'C:/work/atlas'; s.question = { id: 'q-' + Math.random(), kind: 'tool_confirm', message: 'Run?',
  view: { title: 'Подтверждение команды', rows: [['$', (call.args || {}).cmd_command || '']], notes: [], options: { a: 'any' } }, call, ...more }; window.__fixture.emit(); return s.question.id; }"""


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((one) => one.method === method).map((one) => one.args)", method)


def asked(page, call, **more):  # noqa: F811
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    question = page.evaluate(ASK, [call, more])
    page.locator(f'#question[data-id="{question}"] .question-actions').wait_for()


def menu(page):  # noqa: F811
    page.wait_for_function("!document.querySelector('#question [data-action=\"always-menu\"]')?.ariaDisabled")
    page.locator('#question [data-action="always-menu"]').click()
    rows = page.locator('#popover [data-action="allow-lasting"]')
    rows.first.wait_for()
    return rows


def test_the_menu_says_what_it_opens(page):  # noqa: F811
    asked(page, {"name": "run_command", "args": {"cmd_command": "git status"}, "allow": ["git status *"], "always": ["git status *"], "looks": True})
    rows = menu(page)
    assert [row.replace("\n", " | ") for row in rows.all_inner_texts()] == ["git status * в проекте atlas | эта команда с любыми параметрами", "git status * в любом проекте | эта команда с любыми параметрами",
                                                                            "Все команды, которые только смотрят | git diff, ls, cat и похожие, внутри проекта"]
    assert "Настройки → Разрешения" in page.locator("#popover").inner_text()
    rows.first.click()
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'allow_lasting')")
    assert calls(page, "allow_lasting")[0]["where"] == "project" and calls(page, "allow_lasting")[0]["question_id"].startswith("q-")
    page.locator(".toast", has_text="Разрешено насовсем: git status * в проекте atlas").wait_for()
    # A command that does not only look; one word for word; a change of a file; and none where nothing may be allowed for good.
    asked(page, {"name": "run_command", "args": {"cmd_command": "make"}, "allow": ["make"], "always": ["make"], "looks": False})
    assert [row.replace("\n", " | ") for row in menu(page).all_inner_texts()] == ["make в проекте atlas | только эта команда, слово в слово", "make в любом проекте | только эта команда, слово в слово"]
    page.keyboard.press("Escape")
    asked(page, {"name": "edit_file", "args": {"path": "src/app.py"}, "files": ["src/app.py", "src/*"]})
    assert [row.replace("\n", " | ") for row in menu(page).all_inner_texts()] == ["src/app.py в проекте atlas | изменения этого файла", "src/* в проекте atlas | изменения файлов этой папки и вложенных в неё"]
    page.keyboard.press("Escape")
    asked(page, {"name": "run_command", "args": {"cmd_command": "git push"}, "allow": ["git push"], "always": [], "looks": False})
    page.locator('#question [data-action="always-menu"]').wait_for(state="detached")
    assert page.locator('#question [data-action="allow-here"]').count() == 1
    # The folder of one chat is no project: only what holds everywhere is offered.
    asked(page, {"name": "run_command", "args": {"cmd_command": "npm test"}, "allow": ["npm test *"], "always": ["npm test *"], "looks": False})
    page.evaluate("() => { const s = window.__fixture.session; s.project = 'C:/Users/me/AppData/Local/Temp/AgentSim/chat-20261229-120000-abcdef'; s.question = { ...s.question, id: 'own' }; window.__fixture.emit(); }")
    page.wait_for_function("document.querySelector('#question').dataset.id === 'own'")
    assert [row.split("\n")[0] for row in menu(page).all_inner_texts()] == ["npm test * в любом проекте"]


def test_the_keys_of_a_card(page):  # noqa: F811
    call = {"name": "run_command", "args": {"cmd_command": "npm test"}, "allow": ["npm test *"], "always": [], "looks": False}
    asked(page, call)
    hint, prompt = page.locator("#composer-hint"), page.locator("#prompt")
    assert hint.inner_text() == "Ctrl+Enter — разрешить · Ctrl+Backspace — отклонить · Enter — уточнить задачу"
    prompt.focus()
    page.keyboard.press("Control+Enter")  # it has only just come, and nobody has read it
    assert calls(page, "answer") == []
    page.wait_for_function("!document.querySelector('#question .btn.primary').ariaDisabled")
    page.keyboard.press("Control+Enter")
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'answer')")
    assert calls(page, "answer")[-1]["value"] == "y"
    asked(page, call)
    page.wait_for_function("!document.querySelector('#question .btn.primary').ariaDisabled")
    page.locator("#question").click(position={"x": 5, "y": 5})
    page.keyboard.press("Control+Backspace")
    page.wait_for_function("window.__fixture.calls.filter((one) => one.method === 'answer').length === 2")
    assert calls(page, "answer")[-1]["value"] == "n"
    # With words in the field the keys are what they always are: one takes a word away, the other sends.
    asked(page, call)
    prompt.fill("ещё раз")
    assert "разрешить" not in hint.inner_text()
    prompt.focus()
    page.keyboard.press("Control+Backspace")
    assert prompt.input_value() == "ещё " and len(calls(page, "answer")) == 2
    page.keyboard.press("Control+Enter")
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'send' || one.method === 'steer')")
    assert len(calls(page, "answer")) == 2
    # One press too many, after the last word was erased or sent, is no answer to the card.
    asked(page, call)
    page.wait_for_function("!document.querySelector('#question .btn.primary').ariaDisabled")
    prompt.fill("не то")
    prompt.focus()
    for _ in range(3):
        page.keyboard.press("Control+Backspace")
    assert prompt.input_value() == "" and len(calls(page, "answer")) == 2
    page.wait_for_timeout(1600)
    page.keyboard.press("Control+Backspace")
    page.wait_for_function("window.__fixture.calls.filter((one) => one.method === 'answer').length === 3")
    assert calls(page, "answer")[-1]["value"] == "n"


def test_settings_show_it_and_take_it_away(page):  # noqa: F811
    from test_interface_additions import setting
    setting(page, permission_projects={"C:/work/atlas": ["run_command(npm test *)", "edit_file(src/*)"], "*": ["run_command(make)"]}, permission_looks=True)
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="permissions"]').first.click()
    rows = page.locator('[data-action="lasting-remove"]')
    rows.first.wait_for()
    groups = page.locator(".rule-group:has([data-action='lasting-remove'])")
    assert [text.replace("\n", " | ") for text in groups.all_inner_texts()] == ["В любом проекте | make", "В проекте atlas | npm test * | src/* | изменения файлов"]
    assert page.locator("#toggle-permission_looks").is_checked()
    rows.nth(1).click()
    page.wait_for_function("document.querySelectorAll('[data-action=\"lasting-remove\"]').length === 2")
    rows.first.click()
    page.wait_for_function("document.querySelectorAll('[data-action=\"lasting-remove\"]').length === 1")
    page.locator('.settings-modal .btn.primary', has_text='Сохранить').click()
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'save_settings')")
    assert calls(page, "save_settings")[-1]["permission_projects"] == {"C:/work/atlas": ["edit_file(src/*)"]}


def test_the_console_has_it_after_the_refusals():
    from sim_gui.console.asking import Asking
    from sim_gui.console.words import Words
    def rows(call, folder="C:/work/atlas", name="run_command"):  # noqa: E306
        question = {"id": "q", "kind": "tool_confirm", "message": "Run?", "view": {"options": {"a": "any"}}, "call": {"name": name, "args": {"cmd_command": "git status"}, **call}}
        return [(words, act) for words, _beside, act in Asking(Words("ru"), question, folder, 0.0).choices]
    said = rows({"allow": ["git status *"], "always": ["git status *"], "looks": True})
    assert [act for _words, act in said] == [("answer", "y"), ("allow_here",), ("answer", "n"), ("answer", "r"), ("allow_lasting", "project"), ("allow_lasting", "looks")]
    assert said[4][0] == "Всегда: git status * в проекте atlas" and said[5][0] == "Всегда: Все команды, которые только смотрят"
    assert rows({"allow": ["npm test *"], "always": ["npm test *"]}, "C:/Temp/AgentSim/chat-20261229-120000-abcdef")[-1] == ("Всегда: npm test * в любом проекте", ("allow_lasting", "everywhere"))
    assert [act for _words, act in rows({"files": ["src/app.py", "src/*"]}, name="edit_file")][-2:] == [("allow_lasting", "file"), ("allow_lasting", "folder")]
    assert rows({"allow": ["git push"], "always": []})[-1][1] == ("answer", "r")


@ENGINE
def test_a_messenger_has_a_third_answer(tmp_path):
    from sim_gui.services.channels.base import Card, approval, choice_of
    app, bridge, session = bridge_with_chat(tmp_path)
    process = bridge.processes[session["id"]] = FakeProcess()
    try:
        bridge.receive(session["id"], {"type": "question", "payload": card("a", always=["npm test *"])})
        assert bridge.always_here(session, session["question"]) == "npm test *"
        bridge.answer_from_afar(session, "a", "always")
        assert process.written[-1] == {"type": "answer", "id": "a", "value": "y"} and bridge.settings.values["permission_projects"] == {session["project"]: ["run_command(npm test *)"]}
        # A question in words may be answered with this very word.
        bridge.receive(session["id"], {"type": "question", "payload": {"id": "b", "kind": "text", "message": "How often?"}})
        bridge.answer_from_afar(session, "b", "always")
        assert process.written[-1] == {"type": "answer", "id": "b", "value": "always"}
    finally:
        bridge.close()
    three = Card("approval", "t", "x", choices=[("Разрешить", "y"), ("Отклонить", "n"), ("Всегда в этом проекте", "always")])
    assert approval(three) and [choice_of(three, said) for said in ("да", "нет", "3", "всегда в этом проекте", "ok", "maybe")] == ["y", "n", "always", "always", "y", None]


def test_the_keys_of_a_card_for_one_hand(page):  # noqa: F811
    from test_interface_additions import setting
    setting(page, one_hand_keys="left")
    asked(page, {"name": "run_command", "args": {"cmd_command": "npm test"}, "allow": [], "always": [], "looks": False})
    page.wait_for_function("!document.querySelector('#question .btn.primary').ariaDisabled")
    page.keyboard.press("Alt+C")
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'answer')")
    assert calls(page, "answer")[-1]["value"] == "n"
