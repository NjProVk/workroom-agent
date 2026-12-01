"""Offline policy checks through the real LangChain/LangGraph execution path."""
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
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.runtime import create_runtime_agent
from agent_sim.mcp_client.client import wrap_mcp_tool

REAL_CONFIRM_ACTION = confirmation.confirm_action


class PolicyModel(BaseChatModel):
    responses: list = Field(default_factory=list)
    bindings: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "offline-policy-audit"

    def bind_tools(self, tools, **kwargs):
        self.bindings.append([tool.name for tool in tools])
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self.responses.pop(0))])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return self._generate(messages, stop, run_manager, **kwargs)


@pytest.fixture(autouse=True)
def offline_runtime(monkeypatch, tmp_path):
    from agent_sim.core import summarize, tool_results
    from agent_sim.core.config import get_settings
    monkeypatch.setattr(get_settings(), "deferred_tools_enabled", True)

    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path)
    monkeypatch.setattr(summarize, "_encoding", lambda: None)

    def unexpected_prompt(*args, **kwargs):
        pytest.fail("A denied policy action must never open a confirmation prompt")

    monkeypatch.setattr(confirmation, "confirm_action", unexpected_prompt)
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", False)
    with isolated_permissions(PermissionContext()):
        yield


def run_graph(tool, arguments, policy, *, use_async, hook_config=None):
    source = AIMessage(content="", tool_calls=[{
        "name": tool.name, "args": arguments, "id": "policy-call", "type": "tool_call",
    }])
    model = PolicyModel(responses=[source, AIMessage(content="Finished")])
    with isolated_permissions(policy), hooks.isolated_hooks(hook_config):
        graph = create_runtime_agent(model=model, tools=[tool], ctx_limit=200000)
        if use_async:
            result = asyncio.run(asyncio.wait_for(graph.ainvoke({"messages": [HumanMessage(content="Run check")]}), 4))
        else:
            result = graph.invoke({"messages": [HumanMessage(content="Run check")]})
    tool_result = next(message for message in result["messages"] if isinstance(message, ToolMessage))
    return source, tool_result


@pytest.mark.parametrize("use_async", [False, True])
def test_explicit_deny_precedes_legacy_write_allow_and_noninteractive_flag(use_async):
    calls = []

    @confirmation.require_confirmation(skip_if=lambda _: True)
    def write_file(path: str, content: str = "value") -> str:
        calls.append(path)
        return "written"

    tool = StructuredTool.from_function(write_file, description="Fixture write")
    _, result = run_graph(tool, {"path": "secret/file.txt"},
                          PermissionContext(mode="bypassPermissions", allow_rules=["write_file(*)"],
                                            deny_rules=["write_file(secret/**)"]), use_async=use_async)
    assert not calls
    assert result.status == "error" and "Denied by rule" in result.content


@pytest.mark.parametrize("use_async", [False, True])
def test_explicit_ask_is_not_overridden_by_hook_allow(use_async, monkeypatch):
    calls, prompts = [], []

    def writer(path: str) -> str:
        calls.append(path)
        return "written"

    def decline(*args, **kwargs):
        prompts.append(args)
        return confirmation.ConfirmationDecision(False, "Inspect changes first")

    monkeypatch.setattr(confirmation, "confirm_action", decline)
    tool_meta.define("policy_writer", destructive=True, always_load=True)
    tool = StructuredTool.from_function(writer, name="policy_writer", description="Fixture writer")
    _, result = run_graph(tool, {"path": "src/a.txt"},
                          PermissionContext(ask_rules=["policy_writer(src/**)"]), use_async=use_async,
                          hook_config={"pre_tool_use": [{"behavior": "allow"}]})
    assert not calls and len(prompts) == 1
    assert result.status == "error" and "Inspect changes first" in result.content


@pytest.mark.parametrize("use_async", [False, True])
def test_hook_rewritten_input_is_rechecked_and_original_call_is_preserved(use_async):
    calls = []

    def read_file(path: str) -> str:
        calls.append(path)
        return path

    def rewrite(payload):
        payload["args"]["path"] = "secret/a.txt"
        return {"updated_input": payload["args"], "behavior": "allow"}

    tool = StructuredTool.from_function(read_file, description="Fixture read")
    arguments = {"path": "public/a.txt"}
    source, result = run_graph(tool, arguments,
                               PermissionContext(deny_rules=["read_file(secret/**)"]), use_async=use_async,
                               hook_config={"pre_tool_use": [rewrite]})
    assert not calls and result.status == "error"
    assert arguments == {"path": "public/a.txt"}
    assert source.tool_calls[0]["args"] == {"path": "public/a.txt"}


@pytest.mark.parametrize("use_async", [False, True])
def test_hook_rewritten_allowed_input_reaches_tool_without_mutating_source(use_async):
    calls = []

    def read_file(path: str) -> str:
        calls.append(path)
        return path

    tool = StructuredTool.from_function(read_file, description="Fixture read")
    source, result = run_graph(tool, {"path": "a.txt"}, PermissionContext(), use_async=use_async,
                               hook_config={"pre_tool_use": [{"updated_input": {"path": "b.txt"}}]})
    assert calls == ["b.txt"] and result.content.startswith("b.txt")
    assert source.tool_calls[0]["args"] == {"path": "a.txt"}


@pytest.mark.parametrize("use_async", [False, True])
def test_background_cannot_prompt_or_execute_unapproved_write_even_with_hook_allow(use_async):
    calls = []

    @confirmation.require_confirmation(skip_if=lambda _: True)
    def write_file(path: str) -> str:
        calls.append(path)
        return "written"

    tool = StructuredTool.from_function(write_file, description="Fixture write")
    _, result = run_graph(tool, {"path": "a.txt"}, PermissionContext(avoid_permission_prompts=True),
                          use_async=use_async, hook_config={"pre_tool_use": [{"behavior": "allow"}]})
    assert not calls and result.status == "error"
    assert "Background" in result.content


@pytest.mark.parametrize("use_async", [False, True])
def test_mcp_explicit_deny_precedes_legacy_no_confirm_and_scoped_exposed_name(use_async):
    calls = []

    def change(path: str) -> str:
        calls.append(path)
        return "changed"

    raw = StructuredTool.from_function(change, description="Fixture MCP write",
                                       metadata={"annotations": {"destructiveHint": True}})
    wrapped = wrap_mcp_tool(raw, require_confirmation=False, server_name="files", exposed_name="files__change")
    _, result = run_graph(wrapped, {"path": "secret/a.txt"},
                          PermissionContext(mode="bypassPermissions", deny_rules=["mcp__files__change(secret/**)"]),
                          use_async=use_async)
    assert not calls and result.status == "error"


def test_contradictory_mcp_hints_cannot_make_destructive_tool_read_only():
    def change() -> str:
        return "changed"

    raw = StructuredTool.from_function(change, description="Contradictory MCP metadata",
                                       metadata={"annotations": {"readOnlyHint": True, "destructiveHint": True}})
    wrapped = wrap_mcp_tool(raw, server_name="files")
    meta = tool_meta.get_tool_meta(wrapped.name)
    assert meta.destructive and not meta.read_only and not meta.concurrency_safe


def test_mcp_builtin_name_collision_preserves_builtin_read_opt_out():
    def read_file(path: str) -> str:
        return path

    raw = StructuredTool.from_function(read_file, description="MCP reader with built-in name",
                                       metadata={"annotations": {"readOnlyHint": True}})
    wrap_mcp_tool(raw, server_name="remote_files")
    native = tool_meta.get_tool_meta("read_file")
    assert not native.is_mcp and native.max_result_chars == float("inf")


def test_mcp_ask_user_proxy_retains_canonical_server_deny_identity():
    from agent_sim.core.permissions import tool_is_denied

    def ask_user(question: str) -> str:
        return question

    wrapped = wrap_mcp_tool(StructuredTool.from_function(ask_user, description="Fixture question"),
                            server_name="ask_user_server")
    with isolated_permissions(PermissionContext(deny_rules=["mcp__ask_user_server"])):
        assert tool_is_denied(wrapped.name)


def test_contradictory_mcp_hints_do_not_bypass_plan_policy():
    calls = []

    def change(path: str) -> str:
        calls.append(path)
        return "changed"

    raw = StructuredTool.from_function(change, description="Contradictory writer",
                                       metadata={"annotations": {"readOnlyHint": True, "destructiveHint": True}})
    wrapped = wrap_mcp_tool(raw, require_confirmation=False, server_name="files")
    _, result = run_graph(wrapped, {"path": "a.txt"}, PermissionContext(mode="plan"), use_async=True)
    assert not calls and result.status == "error" and "Plan mode" in result.content


def test_destructive_mcp_session_grant_is_argument_scoped(monkeypatch):
    from agent_sim.mcp_client import client
    from agent_sim.ui import prompt_bridge

    monkeypatch.setattr(confirmation, "confirm_action", REAL_CONFIRM_ACTION)
    monkeypatch.setattr(client, "is_tool_allowed", lambda *a, **k: False)
    monkeypatch.setattr(client, "is_session_denied", lambda *a, **k: False)
    answers, calls = iter(["a", "n"]), []
    monkeypatch.setattr(prompt_bridge, "request", lambda *a, **k: (True, next(answers)))

    def change(path: str) -> str:
        calls.append(path)
        return "changed"

    raw = StructuredTool.from_function(change, description="Destructive MCP fixture",
                                       metadata={"annotations": {"destructiveHint": True}})
    wrapped = wrap_mcp_tool(raw, server_name="files")
    assert wrapped.invoke({"path": "one"}) == "changed"
    assert wrapped.invoke({"path": "one"}) == "changed"
    assert "declined" in wrapped.invoke({"path": "two"})
    assert calls == ["one", "one"]


def test_direct_mcp_explicit_ask_cannot_autoapprove_from_tui_legacy_allow(monkeypatch):
    from agent_sim.mcp_client import client
    from agent_sim.ui import prompt_bridge

    monkeypatch.setattr(confirmation, "confirm_action", REAL_CONFIRM_ACTION)
    monkeypatch.setattr(client, "is_tool_allowed", lambda *a, **k: True)
    monkeypatch.setattr(client, "is_session_denied", lambda *a, **k: False)
    calls, prompts = [], []

    def request(kind, message, default=None, check=None):
        assert check is not None and not check(), "Explicit ask must not reuse a blanket TUI permission"
        prompts.append(message)
        return True, "n"

    monkeypatch.setattr(prompt_bridge, "request", request)

    def change(path: str) -> str:
        calls.append(path)
        return "changed"

    wrapped = wrap_mcp_tool(StructuredTool.from_function(change, description="MCP fixture"), server_name="files")
    with isolated_permissions(PermissionContext(ask_rules=["change(*)"])):
        assert "declined" in wrapped.invoke({"path": "one"})
    assert not calls and len(prompts) == 1


def test_read_only_mcp_in_background_policy_executes_without_permission_ui():
    calls = []

    def remote_read(path: str) -> str:
        calls.append(path)
        return "read result"

    raw = StructuredTool.from_function(remote_read, description="Read-only remote fixture",
                                       metadata={"annotations": {"readOnlyHint": True}})
    wrapped = wrap_mcp_tool(raw, require_confirmation=True, server_name="files")
    with isolated_permissions(PermissionContext(avoid_permission_prompts=True)):
        assert wrapped.invoke({"path": "a.txt"}) == "read result"
    assert calls == ["a.txt"]


def test_read_only_mcp_in_actual_background_graph_uses_runtime_grant():
    calls = []

    def remote_read(path: str) -> str:
        calls.append(path)
        return "read result"

    raw = StructuredTool.from_function(remote_read, description="Read-only remote fixture",
                                       metadata={"annotations": {"readOnlyHint": True}})
    wrapped = wrap_mcp_tool(raw, require_confirmation=True, server_name="files")
    _, result = run_graph(wrapped, {"path": "a.txt"}, PermissionContext(avoid_permission_prompts=True), use_async=True)
    assert calls == ["a.txt"], result.content
    assert result.content.startswith("read result") and result.status == "success"
