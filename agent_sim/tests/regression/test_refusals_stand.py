"""A refusal stands: what the model reads after the user's "no", after a rule's "no" and after
"Stop tool", and a rule about a file that a shell command runs into."""
import asyncio
from pathlib import Path
import sys

import pytest
from pydantic import Field
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core import confirmation, hooks, tool_meta
from agent_sim.core.confirmation import NO_WORKAROUND, ConfirmationDecision, denial_message
from agent_sim.core.permissions import RULE_STANDS, PermissionContext, check_tool_permission, isolated_permissions
from agent_sim.core.runtime import create_runtime_agent


class ScriptedModel(BaseChatModel):
    responses: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "offline-refusals"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self.responses.pop(0))])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return self._generate(messages, stop, run_manager, **kwargs)


@pytest.fixture(autouse=True)
def offline_runtime(monkeypatch, tmp_path):
    from agent_sim.core import summarize, tool_results
    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path)
    monkeypatch.setattr(summarize, "_encoding", lambda: None)
    with isolated_permissions(PermissionContext()):
        yield


def result_of(tool, arguments, policy, use_async):
    call = AIMessage(content="", tool_calls=[{"name": tool.name, "args": arguments, "id": "call-1", "type": "tool_call"}])
    model = ScriptedModel(responses=[call, AIMessage(content="Finished")])
    with isolated_permissions(policy), hooks.isolated_hooks(None):
        graph = create_runtime_agent(model=model, tools=[tool], ctx_limit=200000)
        if use_async:
            state = asyncio.run(asyncio.wait_for(graph.ainvoke({"messages": [HumanMessage(content="Go")]}), 4))
        else:
            state = graph.invoke({"messages": [HumanMessage(content="Go")]})
    return next(message for message in state["messages"] if isinstance(message, ToolMessage))


def test_a_plain_no_says_the_result_is_not_wanted_another_way():
    plain = denial_message(ConfirmationDecision(False), "The user declined writing this file.")
    assert plain.startswith("The user declined writing this file.") and NO_WORKAROUND in plain
    # With a reason the user's instruction leads: it may itself ask for another way.
    reasoned = denial_message(ConfirmationDecision(False, "Call it summary.md"), "The user declined writing this file.")
    assert "Call it summary.md" in reasoned and "unless the instruction asks for that" in reasoned
    assert NO_WORKAROUND not in reasoned
    # A question that never reached the user is not the user's refusal.
    unasked = denial_message(ConfirmationDecision(False, "A background subagent cannot ask the user for permission.",
                                                  unasked=True), "The user declined writing this file.")
    assert unasked == "The action was not carried out: A background subagent cannot ask the user for permission."


@pytest.mark.parametrize("use_async", [False, True])
def test_no_at_the_runtimes_own_card_reaches_the_model_as_the_users_no(use_async, monkeypatch):
    asked, answers = [], [ConfirmationDecision(False)]

    def decline(message, **kwargs):
        asked.append((message, dict(confirmation.QUESTION_EXTRA.get() or {})))
        return answers[0]

    monkeypatch.setattr(confirmation, "confirm_action", decline)

    def apply_patch(patch: str) -> str:
        return "applied"

    tool = StructuredTool.from_function(apply_patch, description="Fixture patch")
    patch = "--- a/x.txt\n+++ b/x.txt\n@@ -1 +1 @@\n-old\n+new"
    result = result_of(tool, {"patch": patch}, PermissionContext(), use_async)
    assert result.status == "error" and result.content.startswith("Tool call denied: The user declined this action.")
    assert NO_WORKAROUND in result.content and "requires confirmation" not in result.content
    # The card names the tool and shows each argument with its own lines, not as a one-line repr.
    message, extra = asked[0]
    assert message.splitlines()[0] == "apply_patch" and "patch:\n  --- a/x.txt\n  +++ b/x.txt" in message
    assert "requires confirmation" not in message and "\\n" not in message
    assert extra == {"purpose": "tool_permission", "reason": ""}
    # "Deny with a reason": the reason reaches the model.
    answers[0] = ConfirmationDecision(False, "Use edit_file for this")
    reasoned = result_of(tool, {"patch": patch}, PermissionContext(), use_async)
    assert "Use edit_file for this" in reasoned.content and "requires confirmation" not in reasoned.content


def test_a_rule_about_a_file_holds_for_a_command_that_names_it():
    with isolated_permissions(PermissionContext(mode="bypassPermissions", deny_rules=["write_file(private/*)"])):
        refused = check_tool_permission("write_file", {"path": "private/secret.txt", "content": "x"})
        assert refused.behavior == "deny" and RULE_STANDS in refused.reason
        # Full access lets commands through, but not past the user's rule: these are asked about.
        for command in ("Set-Content -Path private/secret.txt -Value x", "echo x > private\\secret.txt",
                        'New-Item -ItemType File "private/secret.txt"', "cd private; echo x > secret.txt",
                        "python make.py --out=private/a.txt", "Out-File -FilePath:private/a.txt"):
            decision = check_tool_permission("run_command", {"cmd_command": command})
            assert decision.behavior == "ask" and decision.explicit, command
            assert "write_file(private/*)" in decision.reason, command
        assert check_tool_permission("terminal_run", {"command": "Set-Content private/secret.txt x"}).behavior == "ask"
        assert check_tool_permission("run_command", {"cmd_command": "dir", "cwd": "private"}).behavior == "ask"
        # A command that names nothing the rule is about runs as the mode says.
        assert check_tool_permission("run_command", {"cmd_command": "python -m pytest tests -q"}).behavior == "allow"
        assert check_tool_permission("run_command", {"cmd_command": "echo privately > notes.txt"}).behavior == "allow"
    # What nobody may read is refused outright, with the word that ran into the rule.
    with isolated_permissions(PermissionContext(mode="bypassPermissions", deny_rules=["read_file(secrets/**)"])):
        decision = check_tool_permission("run_command", {"cmd_command": "cat secrets/key.txt"})
        assert decision.behavior == "deny" and "secrets/key.txt" in decision.reason and RULE_STANDS in decision.reason
    # An ask rule about a file asks about a command too, even one allowed by a rule.
    with isolated_permissions(PermissionContext(allow_rules=["run_command(git *)"], ask_rules=["edit_file(config/**)"])):
        assert check_tool_permission("run_command", {"cmd_command": "git checkout config/app.ini"}).behavior == "ask"
        assert check_tool_permission("run_command", {"cmd_command": "git status"}).behavior == "allow"
    # A background agent cannot ask, so it is refused.
    worker = PermissionContext(mode="bypassPermissions", deny_rules=["write_file(private/*)"]).for_worker()
    with isolated_permissions(worker):
        assert check_tool_permission("run_command", {"cmd_command": "rm private/a.txt"}).behavior == "deny"


@pytest.mark.parametrize("use_async", [False, True])
def test_a_command_that_runs_into_a_file_rule_is_asked_about_and_the_no_stands(use_async, monkeypatch):
    ran, asked = [], []

    def decline(message, **kwargs):
        asked.append((message, dict(confirmation.QUESTION_EXTRA.get() or {})))
        return ConfirmationDecision(False)

    monkeypatch.setattr(confirmation, "confirm_action", decline)
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", False)

    @confirmation.require_confirmation(skip_if=lambda _: True)
    def run_command(cmd_command: str) -> str:
        ran.append(cmd_command)
        return "done"

    tool = StructuredTool.from_function(run_command, description="Fixture command")
    policy = PermissionContext(mode="bypassPermissions", deny_rules=["write_file(private/*)"])
    result = result_of(tool, {"cmd_command": "Set-Content -Path private/secret.txt -Value x"}, policy, use_async)
    assert not ran and result.status == "error" and "The user declined this action." in result.content
    assert asked and "write_file(private/*)" in asked[0][1]["reason"] and "private/secret.txt" in asked[0][1]["reason"]
    # The rule's own refusal tells the model not to go around it.
    blocked = result_of(tool, {"cmd_command": "echo ok"}, PermissionContext(mode="bypassPermissions", deny_rules=["run_command(echo *)"]),
                        use_async)
    assert not ran and "Denied by rule: run_command(echo *)" in blocked.content and RULE_STANDS in blocked.content


def test_a_stopped_tool_is_not_to_be_started_again():
    from types import SimpleNamespace
    from agent_sim.core.tool_control import ToolCallControl, cancellation_message

    loop = asyncio.new_event_loop()
    try:
        call = ToolCallControl("call-1", "run_command", loop)
        call.request_stop("Stopped from the app")
        text = cancellation_message(SimpleNamespace(), call).content
    finally:
        loop.close()
    assert "was cancelled by the user" in text and "Stopped from the app" in text
    assert "not in the background" in text and "another approach" not in text


def test_a_plan_is_taken_in_a_plan_mode_the_host_switched_on(monkeypatch, tmp_path):
    from agent_sim.core import plan_mode, tool_results

    monkeypatch.setattr(tool_results, "_session_dir", tmp_path)
    asked = []

    def approve(message, **kwargs):
        asked.append((message, dict(confirmation.QUESTION_EXTRA.get() or {})))
        return ConfirmationDecision(True)

    monkeypatch.setattr(confirmation, "confirm_action", approve)
    context = PermissionContext(mode="acceptEdits")
    with isolated_permissions(context):
        # The host's mode picker: no enter_plan_mode came before the plan.
        context.pre_plan_mode, context.mode = context.mode, "plan"
        plan = "1. Read `data.csv`: three columns\n2. Write count.py"
        result = plan_mode.exit_plan_mode(plan)
        assert "approved by the user" in result and "Enter plan mode" not in result
        assert context.mode == "acceptEdits" and context.pre_plan_mode is None
        # The host gets the plan beside the card's text, to show it as it is written.
        state = plan_mode.get_plan_state()
        assert asked[0][1] == {"purpose": "plan", "plan": plan, "plan_id": state.identifier}
        assert state.path.read_text(encoding="utf-8").strip() == plan
        # Out of plan mode there is nothing to submit.
        assert plan_mode.exit_plan_mode(plan) == "Enter plan mode before submitting a plan."


def test_the_steps_of_a_turn_are_paragraphs_of_its_answer():
    from agent_sim.core.think_stream import ThinkStream

    think = ThinkStream()
    think.feed("Confirming with a test run first:")
    think.tool_calls_made()
    think.tools_ran()
    think.feed("All 4 tests pass now.")
    think.finish()
    assert think.answer == "Confirming with a test run first:\n\nAll 4 tests pass now."
    # A step that wrote nothing adds nothing.
    quiet = ThinkStream()
    quiet.tools_ran()
    quiet.feed("Done.")
    quiet.finish()
    assert quiet.answer == "Done."


def test_one_history_is_summarized_once():
    from langchain_core.messages import SystemMessage
    from agent_sim.core import summarize

    class Writer:
        calls = 0

        async def ainvoke(self, messages, **kwargs):
            Writer.calls += 1
            return AIMessage(content="## Task and intent\nRead the project files and report what each one says.\n"
                                     "## Progress\nFour files were read. ## Next step\nRead the remaining files.")

    summarize._WRITTEN.clear()
    older = [HumanMessage(content="Read part one. " * 40), AIMessage(content="Part one says the capital is Ostrin. " * 20)]

    model = Writer()

    async def twice():
        first = await summarize.model_summary(model, list(older), budget=600, ctx_limit=28000)
        second = await summarize.model_summary(model, list(older), budget=600, ctx_limit=28000)
        other = await summarize.model_summary(model, [*older, HumanMessage(content="And part two?")], budget=600, ctx_limit=28000)
        # Another model is asked itself: the summary kept is the first model's.
        await summarize.model_summary(Writer(), list(older), budget=600, ctx_limit=28000)
        return first, second, other

    monkey = summarize.SUMMARY_WRITER.get("write")
    summarize.SUMMARY_WRITER["write"] = None
    try:
        first, second, other = asyncio.run(twice())
    finally:
        summarize.SUMMARY_WRITER["write"] = monkey
    # The planner's graph and the executor's compact the same history: the model is asked once.
    assert first == second and Writer.calls == 3 and other

    # The turn's own compaction counts what every request carries beside the messages.
    from agent_sim.core.memory import ChatMemory
    memory = ChatMemory()
    memory.add_message(SystemMessage(content="You are an agent."))
    for number in range(6):
        memory.add_user(f"Question {number}: " + "words " * 30)
        memory.add_assistant(f"Answer {number}: " + "words " * 30)

    async def measured(overhead):
        return (await summarize.compact_memory(memory, None, ctx_limit=28000, force=False, overhead=overhead)).before_tokens

    assert asyncio.run(measured(13500)) - asyncio.run(measured(0)) == 13500
