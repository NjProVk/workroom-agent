"""Operator choices execute once, grant a session scope, or return a correction."""
import asyncio
from contextlib import contextmanager
from io import StringIO
from pathlib import Path
import sys

import pytest
from rich.console import Console
from langchain_core.tools import StructuredTool

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from agent_sim.core import confirmation
from agent_sim.mcp_client import allow_list
from agent_sim.mcp_client.client import wrap_mcp_tool


@pytest.fixture
def menu(monkeypatch):
    from agent_sim.ui import console as classic
    from agent_sim.ui import prompt_bridge

    answers, prompts, suspended = [], [], []
    terminal = Console(file=StringIO(), width=100)

    @contextmanager
    def suspend():
        suspended.append(True)
        try:
            yield
        finally:
            suspended.pop()

    def read(prompt, **kwargs):
        assert suspended, "Classic's key reader must stay paused until the reason is read"
        prompts.append(str(prompt))
        answer = answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(terminal, "input", read)
    monkeypatch.setattr(confirmation, "console", terminal)
    # A person at the terminal, whose keys come from the list above.
    monkeypatch.setattr(confirmation, "somebody_there", lambda: True)
    monkeypatch.setattr(confirmation._Asked, "get_input", classmethod(
        lambda cls, console, prompt, password, stream=None: console.input(prompt, password=password, stream=stream)))
    monkeypatch.setattr(classic, "suspend_stream_ui", suspend)
    monkeypatch.setattr(prompt_bridge, "_handler", None)
    monkeypatch.setattr(confirmation, "_session_allowed_tools", set())
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", True)
    monkeypatch.setattr(allow_list, "_session_allowed", set())
    monkeypatch.setattr(allow_list, "_session_denied", set())
    monkeypatch.setattr(allow_list, "_servers", {})
    monkeypatch.setattr(allow_list, "load_mcp_allow_list", lambda: set())
    monkeypatch.setattr(allow_list, "save_mcp_allow_list", lambda *_: pytest.fail("Session grants must not persist"))
    return answers, prompts


def test_local_allowed_executes_now_and_later_but_not_another_same_named_tool(menu):
    answers, prompts = menu
    calls = []

    def make_tool(label):
        @confirmation.require_confirmation()
        def write(value):
            calls.append((label, value))
            return "written"
        return write

    first, second = make_tool("first"), make_tool("second")
    answers.extend(["allowed", "n"])
    assert first("one") == "written"
    assert first("different arguments") == "written"
    assert "declined" in second("two")
    assert calls == [("first", "one"), ("first", "different arguments")]
    assert len(prompts) == 2


def test_plain_n_stays_one_question_and_r_returns_reason_to_local_tool(menu):
    answers, prompts = menu
    calls = []

    @confirmation.require_confirmation(deny_result="Refused.")
    def write():
        calls.append(True)

    answers.extend(["n", "r", "Do not overwrite the file, add a new section"])
    # A plain no: the tool's own words, and that the result is not wanted another way either.
    assert write() == "Refused.\n" + confirmation.NO_WORKAROUND
    assert len(prompts) == 1
    result = write()
    assert "Do not overwrite the file, add a new section" in result
    assert "Do not repeat" in result and not calls
    assert len(prompts) == 3


@pytest.mark.parametrize("choice", ["y", ""])
def test_y_and_local_default_only_execute_once(menu, choice):
    answers, _ = menu
    calls = []

    @confirmation.require_confirmation()
    def action():
        calls.append(True)
        return "ok"

    answers.extend([choice, "n"])
    assert action() == "ok"
    assert "declined" in action()
    assert calls == [True]


def test_an_empty_line_of_a_script_is_no_consent(menu, monkeypatch):
    answers, prompts = menu
    monkeypatch.setattr(confirmation, "somebody_there", lambda: False)
    calls = []

    @confirmation.require_confirmation()
    def action():
        calls.append(True)
        return "ok"

    answers.extend(["", "y", EOFError()])
    assert "declined" in action() and calls == []
    assert action() == "ok"  # a script may say yes, in so many words
    # Nobody was asked: the model is not told that the user refused.
    result = action()
    assert "nobody is at this console" in result and "declined" not in result and calls == [True]
    assert "--write-allow" in confirmation.console.file.getvalue()


def test_ctrl_c_on_a_question_stops_the_turn_and_ctrl_k_the_call(menu):
    from agent_sim.core.run_control import RunControl, set_active_control
    from agent_sim.core.tool_control import ToolCallControl, _current_tool_call

    answers, _ = menu
    control = RunControl()
    loop = asyncio.new_event_loop()
    call = ToolCallControl("id", "write_file", loop)
    control.running = True
    set_active_control(control)
    token = _current_tool_call.set(call)
    try:
        answers.append(confirmation.ToolStopped())
        assert not confirmation.confirm_action("Do it?")
        assert call.stop_requested.is_set() and "Ctrl+K" in call.reason and not control.cancelled
        call.stop_requested.clear()
        answers.append(KeyboardInterrupt())
        assert not confirmation.confirm_action("Do it?")
        assert control.cancelled
    finally:
        _current_tool_call.reset(token)
        set_active_control(None)
        loop.close()


def test_the_agents_question_is_shown_as_it_was_written(menu):
    answers, _ = menu
    answers.append("2")
    assert confirmation.ask_text("Use [b] or [red]x[/red]?", ["the [a] one", "the [b] one"]) == "the [b] one"
    shown = confirmation.console.file.getvalue()
    assert "Use [b] or [red]x[/red]?" in shown and "2. the [b] one" in shown


def test_existing_local_skip_if_is_preserved(menu):
    @confirmation.require_confirmation(skip_if=lambda arguments: arguments["path"] == "allowed.txt")
    def write(path):
        return path
    assert write("allowed.txt") == "allowed.txt"
    assert menu[1] == []


def test_mcp_session_choice_is_scoped_revocable_and_resettable(menu):
    answers, prompts = menu
    calls = []

    def click(target: str) -> str:
        calls.append(target)
        return "clicked"

    tool = StructuredTool.from_function(click, description="Click")
    browser = wrap_mcp_tool(tool, server_name="browser")
    other = wrap_mcp_tool(tool, server_name="other")
    allow_list.register_mcp_tool("browser", "click")
    answers.extend(["a", "n", "n", "a", "n"])
    assert browser.invoke({"target": "one"}) == "clicked"
    assert asyncio.run(browser.ainvoke({"target": "two"})) == "clicked"
    assert "browser/click" in allow_list.session_mcp_command("status")
    assert "declined" in other.invoke({"target": "other server"})
    allow_list.session_mcp_command("revoke browser click")
    assert "declined" in asyncio.run(browser.ainvoke({"target": "revoked"}))
    assert asyncio.run(browser.ainvoke({"target": "grant again"})) == "clicked"
    assert not allow_list.is_session_denied("click", "browser")
    allow_list.session_mcp_command("reset")
    assert "declined" in browser.invoke({"target": "reset"})
    assert calls == ["one", "two", "grant again"] and len(prompts) == 5


@pytest.mark.parametrize("use_async", [False, True])
def test_mcp_reason_is_returned_without_executing(menu, use_async):
    answers, _ = menu

    def delete() -> str:
        pytest.fail("Rejected tool was executed")

    tool = wrap_mcp_tool(StructuredTool.from_function(delete, description="delete"), server_name="files")
    answers.extend(["r", "Show the diff first"])
    result = asyncio.run(tool.ainvoke({})) if use_async else tool.invoke({})
    assert "Show the diff first" in result
    assert not allow_list.is_tool_allowed("delete", "files")


@pytest.mark.parametrize("answers", [[""], [EOFError()], [KeyboardInterrupt()], ["r", EOFError()], ["r", ""]])
def test_mcp_defaults_and_interrupted_reason_always_deny(menu, answers):
    menu[0].extend(answers)

    def delete() -> str:
        pytest.fail("Rejected tool was executed")

    tool = wrap_mcp_tool(StructuredTool.from_function(delete, description="delete"), server_name="files")
    assert "declined" in tool.invoke({})
    assert not allow_list.is_tool_allowed("delete", "files")


def test_cancelled_tool_cannot_receive_session_grant(menu, monkeypatch):
    menu[0].append("a")
    monkeypatch.setattr(confirmation, "_cancelled", lambda: True)
    grants = []
    assert not confirmation.confirm_action("Do it?", allow_session=lambda: grants.append(True))
    assert grants == []


def test_tui_reads_separate_reason_and_restores_draft():
    from agent_sim.core.run_control import RunControl
    from agent_sim.ui.turn_tui import TurnTUI
    from agent_sim.ui.prompt_bridge import prompt_handler
    from prompt_toolkit.keys import Keys

    async def run():
        ui = TurnTUI(RunControl())
        ui._loop = asyncio.get_running_loop()
        import threading
        ui._ui_thread = threading.get_ident()
        ui.input_buffer.text = "my draft"
        grants = []
        with prompt_handler(ui._ask_from_worker):
            request = asyncio.create_task(asyncio.to_thread(confirmation.confirm_action, "Delete?",
                                         allow_session=lambda: grants.append(True)))
            for reply in ("r", "Keep the existing file"):
                for _ in range(200):
                    if ui._pending_prompt is not None and not ui._pending_prompt[2].done():
                        break
                    await asyncio.sleep(0.01)
                assert ui._pending_prompt is not None
                ui.input_buffer.text = reply
                ui.kb.get_bindings_for_keys((Keys.ControlM,))[0].handler(None)
            decision = await asyncio.wait_for(request, 3)
        assert not decision and decision.reason == "Keep the existing file"
        assert ui.input_buffer.text == "my draft" and not grants

    asyncio.run(run())
