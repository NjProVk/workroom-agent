"""Cross-feature contracts that are easy to regress while extending the runtime."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core import tool_results
from agent_sim.core.chat_commands import handle_chat_control
from agent_sim.core.memory import ChatMemory
from agent_sim.core.observability import SessionMetrics
from agent_sim.core.summarize import estimate_tokens
from agent_sim.core.vision import has_images, prepare_vision_messages
from agent_sim.tools.todo_tools import todo_write, todo_list


@pytest.fixture(autouse=True)
def local_artifacts(monkeypatch, tmp_path):
    from agent_sim.core.config import get_settings
    monkeypatch.setattr(get_settings(), "context_compression_enabled", True)
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path)
    monkeypatch.setattr(tool_results, "_persisted", tool_results.OrderedDict())


def test_large_vision_result_stays_visible_to_vision_encoder():
    content = json.dumps({"is_vision_content": True, "screenshot_base64": "a" * 300_000,
                          "mime_type": "image/png", "url": "screen.png"})
    message = ToolMessage(name="view_image", tool_call_id="vision", content=content)
    bounded = tool_results.bound_message_batch([message])
    assert bounded[0].content == content
    assert has_images(prepare_vision_messages(bounded, enabled=True))
    assert 1024 <= estimate_tokens(bounded) < 2000
    assert not (tool_results.get_session_dir() / "tool-results").exists()


def test_multimodal_result_caps_text_without_removing_image():
    media = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "a" * 300_000}}
    message = ToolMessage(name="browser_screenshot", tool_call_id="mixed",
                          content=[{"type": "text", "text": "large text " * 30_000}, media])
    result = tool_results.bound_tool_message(message)
    assert result.content[-1] == media
    assert "<persisted-output>" in result.content[0]["text"]
    assert len(tool_results.budget_text(result.content)) < 4000
    assert len(list((tool_results.get_session_dir() / "tool-results").glob("*.txt"))) == 1


def test_untrusted_persisted_tag_cannot_bypass_output_budget():
    text = "<persisted-output>" + "x" * 300_000
    output = tool_results.persist_output(text, "fake-tag")
    assert len(output) < 4000
    saved = next((tool_results.get_session_dir() / "tool-results").glob("*.txt"))
    assert saved.read_text(encoding="utf-8") == text


def test_todo_rejects_invalid_activity_and_completes_all_steps(monkeypatch):
    from agent_sim.tools import todo_tools
    monkeypatch.setattr(todo_tools, "_todos", [])
    items = [{"content": "Read source", "activeForm": "Reading source", "status": "in_progress"},
             {"content": "Run tests", "activeForm": "Running tests", "status": "pending"}]
    assert "[>] Reading source" in todo_write.invoke({"todos": items})
    invalid = [{**item, "status": "in_progress"} for item in items]
    with pytest.raises(ValueError, match="Exactly one"):
        todo_write.invoke({"todos": invalid})
    assert json.loads(todo_list.invoke({}))[1]["status"] == "pending"
    complete = [{**item, "status": "completed"} for item in items]
    assert "[>]" not in todo_write.invoke({"todos": complete})


def test_waiting_for_the_same_task_once_more_is_no_loop():
    metrics = SessionMetrics()
    assert not any(metrics.begin("task_wait", {"task_id": "a"})[1] for _ in range(3))
    assert [bool(metrics.begin("task_output", {"task_id": "a"})[1]) for _ in range(2)] == [False, True]


def test_metrics_counts_usage_once_and_warns_on_repeated_errors(monkeypatch):
    metrics = SessionMetrics()
    for index in range(3):
        start, warning = metrics.begin("read_file", {"path": "src/main.py"})
        assert bool(warning) == (index >= 1)
        repeated = metrics.end("read_file", {}, start, "File not found")
    assert "three times" in repeated
    assert metrics.activity == ""
    message = AIMessage(content="ok", id="usage-1",
                        usage_metadata={"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
                        response_metadata={"cost": .003})
    metrics.record_usage(message)
    metrics.record_usage(message)
    snapshot = metrics.snapshot()
    assert snapshot["input_tokens"] == 100
    assert snapshot["cost_usd"] == .003
    assert snapshot["tool_calls"] == 3
    assert all(call["duration_seconds"] >= 0 for call in snapshot["recent_tools"])


def test_activity_does_not_expose_arbitrary_credentials():
    metrics = SessionMetrics()
    metrics.begin("connect_service", {"api_key": "secret-value"})
    assert metrics.activity == "connect_service"


def test_new_control_commands_validate_without_calling_llm():
    mode = SimpleNamespace(memory=ChatMemory("system"))
    control = SimpleNamespace()
    assert "compact" in handle_chat_control("/compact", mode, control)
    assert "Nothing was rewound" in handle_chat_control("/rewind no-number", mode, control)
    assert "tool_calls" in handle_chat_control("/stats", mode, control)


def test_planning_catalog_does_not_expand_deferred_descriptions(monkeypatch):
    from agent_sim.core.config import get_settings
    monkeypatch.setattr(get_settings(), "full_tools_and_skills", False)
    from langchain_core.tools import StructuredTool
    from agent_sim.core import tool_meta
    from agent_sim.core.tool_search import format_tool_catalog_for_prompt
    from agent_sim.core.permissions import PermissionContext, isolated_permissions
    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))
    def operation() -> str:
        return "ok"
    native = StructuredTool.from_function(operation, name="read_file", description="Read native source")
    remote = StructuredTool.from_function(operation, name="remote_lookup",
        description="VERY_LARGE_REMOTE_DESCRIPTION" * 10_000,
        metadata={"mcp_server": "reference", "annotations": {"readOnlyHint": True}})
    with isolated_permissions(PermissionContext()):
        prompt = format_tool_catalog_for_prompt([native, remote])
    assert "Read native source" in prompt
    assert "remote_lookup" in prompt
    assert "VERY_LARGE_REMOTE_DESCRIPTION" not in prompt
    assert len(prompt) < 300


def test_native_disable_override_is_respected_by_registration(monkeypatch):
    from agent_sim.core import tool_meta
    from agent_sim.tools import file_tools
    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))
    from dataclasses import replace
    tool_meta.TOOL_META["read_file"] = replace(tool_meta.get_tool_meta("read_file"), enabled=False)
    tool_meta.register_tool(file_tools.read_file)
    assert tool_meta.assemble_tool_pool([file_tools.read_file]) == []
