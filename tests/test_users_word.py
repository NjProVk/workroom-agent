"""What the user asked to be asked about is asked, whatever the mode: by a hook that says "ask", by a rule; and the card of
a command offers to refuse that very command."""
from __future__ import annotations

import json
import sys
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("langchain")
from agent_sim.core import permissions as P  # noqa: E402
from agent_sim.core.runtime import ToolRuntimeMiddleware as Runtime  # noqa: E402
from agent_sim.ui.prompt_bridge import prompt_handler  # noqa: E402
from sim_gui.engine import worker as W  # noqa: E402
from sim_gui.engine.user_hooks import UserHooks  # noqa: E402


@pytest.fixture
def chat(monkeypatch, tmp_path):
    """chat(mode, rules, hook's answer): what the user saw and whether the call runs."""
    shown = []

    def make(mode, answer=None, desk=None, **rules):
        shown.clear()
        worker = W.Worker.__new__(W.Worker)
        worker.__dict__.update(shutting_down=False, control=None, options={}, permission_context=P.PermissionContext(mode, **rules), pending={},
                               lock=threading.RLock(), device_gate=None, secrets=None, desk=desk, recent_calls={}, latest_calls={}, command_copies=None,
                               timeline=None, mode_told=mode)

        def emit(kind, payload=None):
            if kind == "question":
                shown.append(payload)
                worker.pending[payload["id"]]["value"] = "n"
                worker.pending[payload["id"]]["event"].set()
        monkeypatch.setattr(W, "emit", emit)
        script = tmp_path / "hook.py"
        script.write_text(f"print({json.dumps(json.dumps(answer or {}))})", encoding="utf-8")
        hooks = UserHooks(SimpleNamespace(event=lambda *a: None), [{"id": "one", "event": "pre_tool_use", "match": "run_command",
                                                                    "command": f'"{sys.executable}" "{script}"', "timeout": 30}], tmp_path)

        def call(command):
            wanted = {"name": "run_command", "args": {"cmd_command": command}, "id": "1"}
            request = SimpleNamespace(tool_call=wanted)
            request.override = lambda **changed: SimpleNamespace(tool_call=changed["tool_call"])
            worker.latest_calls["run_command"] = wanted
            with P.isolated_permissions(worker.permission_context), prompt_handler(worker.question):
                said = hooks.pre_tool_use({"name": wanted["name"], "args": wanted["args"]}) or {}
                request, behavior, reason, legacy = Runtime._prepare(request, said)
                return behavior == "allow" or behavior == "ask" and bool(Runtime._ask(request, reason))
        return call
    make.shown = shown
    return make


def test_a_hook_that_says_ask_asks_in_full_access_too(chat):
    for mode in ("default", "acceptEdits", "bypassPermissions"):
        assert chat(mode, {"decision": "ask", "reason": "production: look first"})("deploy.cmd --prod") is False
        assert len(chat.shown) == 1 and "production: look first" in chat.shown[0]["message"], mode
        assert "users_word" not in chat.shown[0]
    # Nobody asked for a card: full access is full access.
    assert chat("bypassPermissions", {"decision": "allow"})("deploy.cmd") is True and not chat.shown
    assert chat("bypassPermissions")("deploy.cmd") is True and not chat.shown
    # A rule about something else does not change what is asked.
    assert chat("bypassPermissions", {"decision": "ask"}, ask_rules=["run_command(git push*)"])("deploy.cmd") is False and len(chat.shown) == 1


def test_a_deny_the_engine_is_not_sure_of_asks_in_full_access(chat):
    assert chat("bypassPermissions", deny_rules=["edit_file(private/*)"])("rm -rf private") is False and len(chat.shown) == 1


def test_the_main_agent_does_not_answer_for_the_user(chat):
    from sim_gui.engine.subagent_questions import ParentDesk
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    desk = ParentDesk(SimpleNamespace(), {"subagents_parent_answers": True})
    desk.decide = lambda *a: ("ALLOW", "fine")
    desk.begin, desk.finish = lambda *a: None, lambda *a: None
    token = CURRENT_SUBAGENT.set({"id": "s", "name": "s", "can_ask": True})
    try:
        assert chat("default", {"decision": "ask", "reason": "look first"}, desk=desk)("deploy.cmd") is False and len(chat.shown) == 1
        assert chat("default", desk=desk, ask_rules=["run_command(deploy*)"])("deploy.cmd") is False and len(chat.shown) == 1
    finally:
        CURRENT_SUBAGENT.reset(token)


def test_the_card_offers_a_rule_that_holds_for_its_command(chat):
    from agent_sim.core.tool_control import _current_tool_call
    token = _current_tool_call.set(SimpleNamespace(name="run_command", call_id="", on_machines=None, stop_requested=threading.Event()))
    try:
        chat("bypassPermissions", ask_rules=["run_command(git*)"])("cd src && git  push --force")
    finally:
        _current_tool_call.reset(token)
    assert chat.shown[0]["call"]["deny"] == ["git push"]
