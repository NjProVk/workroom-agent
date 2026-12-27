"""The check before the answer (Settings -> Agent): a project's own commands run when a turn
ends there; what fails goes back to the agent to fix, and the answer carries how it went."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
import threading

import pytest

from sim_gui import answer_checks
from test_goal_thinking_subagents import first_send
from test_qt_bridge import bridge_with_chat, spin_until

PYTHON = f'"{sys.executable}"'
PASS = f'{PYTHON} -c "print(\'lint ok\')"'
# Passes once the file the agent was sent to make is there.
NEEDS_FIX = f'{PYTHON} -c "import pathlib, sys; sys.exit(0 if pathlib.Path(\'fixed.txt\').exists() else \'FAILED test_cart.py::test_total\')"'


def check_chat(tmp_path, commands, **values):
    row = {"folder": str(tmp_path), "commands": commands, "when": "changed", "attempts": 2, "timeout": 60, **values}
    app, bridge, session = bridge_with_chat(tmp_path, {"answer_checks": [row]})
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    _, process = first_send(bridge, session["id"], "fix the cart total")
    return app, bridge, session, process, events


def turn(bridge, session, text="Fixed the total.", files=("cart.py",)):
    sid = session["id"]
    session["status"] = "running"
    bridge.receive(sid, {"type": "content", "payload": text})
    if files:
        bridge.receive(sid, {"type": "turn_files", "payload": {"files": [{"path": path, "backup": "", "after_hash": "x"} for path in files]}})
    bridge.receive(sid, {"type": "turn_finished"})


def settled(app, bridge, session):
    spin_until(app, lambda: session["id"] not in bridge.checks.running, timeout=40)
    return [block for message in session["messages"] if message["role"] == "assistant" for block in message["blocks"] if block["type"] == "check"]


def finished(events):
    return [row for row in events if row["type"] == "attention" and row["payload"]["kind"] == "finished"]


def test_a_cache_a_command_rewrote_is_no_change_to_check(tmp_path):
    # What git ignores is copied before a command too; that alone did not make the turn one that changed files.
    app, bridge, session, process, events = check_chat(tmp_path, [PASS])
    try:
        session["status"] = "running"
        bridge.receive(session["id"], {"type": "content", "payload": "Looked at the database."})
        bridge.receive(session["id"], {"type": "turn_files", "payload": {"followed": True, "files": [
            {"path": "db.sqlite3", "backup": "", "after_hash": "x", "command": True, "by": "migrate", "ignored": True}]}})
        bridge.receive(session["id"], {"type": "turn_finished"})
        answer = session["messages"][-1]
        assert answer["turn_files"][0]["ignored"] is True and session["id"] not in bridge.checks.running and len(finished(events)) == 1
    finally:
        bridge.close()


def test_a_turn_that_changed_files_is_checked_before_it_counts_as_finished(tmp_path):
    app, bridge, session, process, events = check_chat(tmp_path, [PASS, f'{PYTHON} -c "print(\'214 passed\')"'])
    try:
        turn(bridge, session)
        # The turn is over for the engine, not yet for the user: the check runs first.
        assert session["check"]["status"] == "running" and session["check"]["commands"] == [PASS, f'{PYTHON} -c "print(\'214 passed\')"']
        assert not finished(events)
        blocks = settled(app, bridge, session)
        assert len(blocks) == 1 and blocks[0]["ok"] is True and blocks[0]["count"] == 2 and blocks[0]["fix"] == 0
        assert [step["output"] for step in blocks[0]["steps"]] == ["lint ok", "214 passed"] and blocks[0]["text"].startswith("check passed")
        assert session["check"]["status"] == "passed" and len(finished(events)) == 1
        assert not [row for row in process.written if row.get("type") == "send"]  # nothing went to the agent
        # A turn that changed no file is not checked: it is finished at once.
        turn(bridge, session, "Nothing to change.", files=())
        assert len(settled(app, bridge, session)) == 1 and len(finished(events)) == 2
        # "After every answer" checks it all the same; "only by the button" never does by itself.
        bridge.settings.values["answer_checks"][0]["when"] = "always"
        turn(bridge, session, "Still nothing.", files=())
        assert len(settled(app, bridge, session)) == 2
        bridge.settings.values["answer_checks"][0]["when"] = "manual"
        turn(bridge, session, "Changed again.")
        assert len(settled(app, bridge, session)) == 2
        replies = []
        bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
        bridge.request(json.dumps({"id": "r", "method": "check", "args": {"id": session["id"], "action": "run"}}))
        assert replies[-1]["error"] is None and len(settled(app, bridge, session)) == 3
        # Switched off in Settings, or a block of a scheme (which has checks of its own): no check.
        bridge.settings.values["answer_checks"][0]["when"] = "always"
        session["scheme_block"] = True
        turn(bridge, session, "As a block.")
        session.pop("scheme_block")
        bridge.settings.values["answer_checks"][0]["enabled"] = False
        turn(bridge, session, "Switched off.")
        assert len(settled(app, bridge, session)) == 3
        bridge.request(json.dumps({"id": "n", "method": "check", "args": {"id": session["id"], "action": "run"}}))
        assert replies[-1]["error"]
    finally:
        bridge.close()


def test_in_accept_edits_the_check_waits_for_the_user(tmp_path):
    # The check runs the project's code, which then holds edits nobody approved one by one: run by
    # itself it lifted the approval a command needs in "Accept edits".
    app, bridge, session, process, events = check_chat(tmp_path, [PASS])
    try:
        session["options"] = {**(session.get("options") or {}), "permission_mode": "acceptEdits"}
        turn(bridge, session)
        assert session.get("check", {}).get("status") != "running" and session["id"] not in bridge.checks.running
        notices = [block for message in session["messages"] for block in message.get("blocks") or []
                   if block.get("type") == "notice" and block.get("key") == "checkWaitsAcceptEdits"]
        assert notices and PASS[:20] in notices[0]["detail"]
        # The user starts it, and it runs.
        replies = []
        bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
        bridge.request(json.dumps({"id": "r", "method": "check", "args": {"id": session["id"], "action": "run"}}))
        assert replies[-1]["error"] is None and len(settled(app, bridge, session)) == 1
    finally:
        bridge.close()


def test_a_failed_check_goes_back_to_the_agent_until_it_passes(tmp_path):
    app, bridge, session, process, events = check_chat(tmp_path, [PASS, NEEDS_FIX])
    try:
        turn(bridge, session)
        blocks = settled(app, bridge, session)
        failed = blocks[0]
        assert failed["ok"] is False and failed["sent"] is True and (failed["fix"], failed["fixes"]) == (0, 2)
        assert [step["ok"] for step in failed["steps"]] == [True, False] and "FAILED test_cart.py::test_total" in failed["steps"][1]["output"]
        # The agent is told what failed, in a message of the app's own; the user is not told the turn ended.
        sent = [row for row in process.written if row.get("type") == "send"][-1]
        assert sent["text"].startswith("SYSTEM EVENT: The project's check ran") and "(fix 1 of 2)" in sent["text"]
        assert "FAILED test_cart.py::test_total" in sent["text"] and "Exit code: 1" in sent["text"]
        last = session["messages"][-1]
        assert last["role"] == "user" and last["automatic"] is True and last["check"] is True
        assert session["status"] in {"starting", "running"} and not finished(events)
        # The agent fixes it: its next turn is checked again though it names no changed file.
        (tmp_path / "fixed.txt").write_text("ok", encoding="utf-8")
        turn(bridge, session, "Counted the discount once.", files=())
        blocks = settled(app, bridge, session)
        assert len(blocks) == 2 and blocks[1]["ok"] is True and blocks[1]["fix"] == 1
        assert session["check"]["status"] == "passed" and session["check_fixes"] == 0 and len(finished(events)) == 1
    finally:
        bridge.close()


def test_the_fixes_a_check_allows_are_spent_and_the_answer_says_so(tmp_path):
    app, bridge, session, process, events = check_chat(tmp_path, [NEEDS_FIX], attempts=1)
    try:
        turn(bridge, session)
        assert settled(app, bridge, session)[0]["sent"] is True and not finished(events)
        turn(bridge, session, "I could not find the cause.", files=())
        blocks = settled(app, bridge, session)
        assert len(blocks) == 2 and blocks[1]["ok"] is False and blocks[1]["sent"] is False and (blocks[1]["fix"], blocks[1]["fixes"]) == (1, 1)
        assert len([row for row in process.written if row.get("type") == "send"]) == 1  # sent back once, not twice
        assert session["check"]["status"] == "failed" and session["check"]["command"] == NEEDS_FIX and len(finished(events)) == 1
        # A check that allows no fix says its result and stops there.
        bridge.settings.values["answer_checks"][0]["attempts"] = 0
        turn(bridge, session, "Changed more.")
        blocks = settled(app, bridge, session)
        assert blocks[-1]["ok"] is False and blocks[-1]["sent"] is False and len(finished(events)) == 2
    finally:
        bridge.close()


def test_a_check_under_way_is_not_waited_for_when_the_user_writes_or_says_so(tmp_path):
    slow = f'{PYTHON} -c "import time; time.sleep(30)"'
    app, bridge, session, process, events = check_chat(tmp_path, [slow])
    try:
        turn(bridge, session)
        assert session["check"]["status"] == "running"
        # The user's own message: the check stops, and its result is nobody's business any more.
        bridge.send_message({"id": session["id"], "text": "wait, another thing"})
        assert session["id"] not in bridge.checks.running and "check" not in session
        session["status"] = "idle"
        turn(bridge, session, "Did the other thing.")
        assert session["check"]["status"] == "running"
        # "Do not wait": the command is stopped, the answer says the check was skipped, the turn is over.
        bridge.checks.skip(session["id"])
        blocks = settled(app, bridge, session)
        assert len(blocks) == 1 and blocks[0]["skipped"] is True and blocks[0]["ok"] is False and blocks[0]["sent"] is False
        assert session["check"]["status"] == "skipped" and len(finished(events)) == 1
    finally:
        bridge.close()


def test_a_command_is_stopped_at_its_time_limit_and_an_address_is_a_check_too(tmp_path):
    step = answer_checks.run_command(str(tmp_path), f'{PYTHON} -c "import time; print(\'started\', flush=True); time.sleep(30)"', 1, threading.Event())
    assert step["ok"] is False and "started" in step["output"] and "time limit" in step["output"] and step["seconds"] < 15
    assert answer_checks.run_command(str(tmp_path / "none"), "x", 5, threading.Event())["ok"] is False
    seen = []

    class Own(BaseHTTPRequestHandler):
        def log_message(self, *_values):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            reply = {"/ok": (200, {"ok": True, "output": "policy fine"}), "/no": (200, {"ok": False, "output": "policy says no"})}.get(self.path, (500, {}))
            data = json.dumps(reply[1]).encode()
            self.send_response(reply[0])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Own)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        payload = {"project": str(tmp_path), "chat": "Cart", "files": ["cart.py"], "attempt": 1}
        check = {"commands": [base + "/ok", base + "/no", PASS], "timeout": 20}
        steps = answer_checks.run(check, str(tmp_path), payload, threading.Event())
        # In order, up to the first that fails; the address is told the project and the changed files.
        assert [(step["ok"], step["output"]) for step in steps] == [(True, "policy fine"), (False, "policy says no")]
        assert seen[0] == payload
        assert answer_checks.run_address(base + "/broken", payload, 20)["ok"] is False
        assert answer_checks.run_address("http://127.0.0.1:9/none", payload, 2)["ok"] is False
    finally:
        server.shutdown()


def test_a_check_belongs_to_a_folder_and_is_kept_by_its_own_request(tmp_path):
    project, inner, other = tmp_path / "shop", tmp_path / "shop" / "api", tmp_path / "blog"
    for folder in (project, inner, other):
        folder.mkdir(parents=True)
    rows = answer_checks.clean([{"folder": str(project), "commands": " ruff  check . \n\n pytest -q ", "attempts": 99, "timeout": 1},
                                {"folder": str(inner), "commands": ["make test"], "when": "sometimes", "enabled": False}])
    assert rows[0]["commands"] == ["ruff check .", "pytest -q"] and (rows[0]["attempts"], rows[0]["timeout"], rows[0]["when"]) == (10, 10, "changed")
    assert rows[1]["enabled"] is False and rows[1]["when"] == "changed" and rows[0]["id"] != rows[1]["id"]
    with pytest.raises(ValueError, match="has a check already"):
        answer_checks.clean([rows[0], {**rows[0], "id": "check-other1"}])
    # The folder's own check, or the nearest one above it; a chat on a branch reads its project's.
    assert answer_checks.for_folder(rows, str(inner))["commands"] == ["make test"]
    assert answer_checks.for_folder(rows, str(project / "web"))["commands"] == ["ruff check .", "pytest -q"]
    assert answer_checks.for_folder(rows, str(other)) is None and answer_checks.for_folder(rows, "") is None
    assert answer_checks.home({"project": "X:/worktrees/a", "worktree": {"project": str(project)}}) == str(project)
    app, bridge, session = bridge_with_chat(project, {})
    replies = []
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
    try:
        bridge.request(json.dumps({"id": "s", "method": "check", "args": {"action": "save", "folder": str(project), "commands": ["pytest -q"], "attempts": 3}}))
        kept = replies[-1]["result"]
        assert kept["check"]["commands"] == ["pytest -q"] and kept["checks"] == bridge.settings.values["answer_checks"]
        bridge.request(json.dumps({"id": "v", "method": "check", "args": {"action": "state", "id": session["id"]}}))
        assert replies[-1]["result"]["check"]["id"] == kept["check"]["id"]
        # The folder of a check travels in no settings file: its commands would run on another computer.
        from sim_gui.services import settings_transfer
        assert "answer_checks" in settings_transfer.LOCAL
        # Saved with no commands, the check is gone.
        bridge.request(json.dumps({"id": "d", "method": "check", "args": {"action": "save", "folder": str(project), "commands": []}}))
        assert replies[-1]["result"]["check"] is None and bridge.settings.values["answer_checks"] == []
        bridge.request(json.dumps({"id": "x", "method": "check", "args": {"action": "save", "folder": str(tmp_path / "gone"), "commands": ["x"]}}))
        assert "existing project folder" in replies[-1]["error"]
    finally:
        bridge.close()
