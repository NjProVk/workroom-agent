"""Tool/MCP errors must become tool results, not crash the chat."""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from unittest.mock import MagicMock

from agent_sim.core.run_control import apply_tool_error
from agent_sim.core.tool_errors import (
    CatchToolErrorsMiddleware,
    format_tool_error,
    is_fatal_tool_error,
)
from agent_sim.mcp_client.client import wrap_mcp_tool


def _boom(url: str = "") -> str:
    raise RuntimeError("MCP session closed")


def _ok(url: str = "") -> str:
    return "ok"


class TestFormatToolError:
    def test_includes_tool_name_and_exception(self):
        text = format_tool_error("browser_click", RuntimeError("no tab"))
        assert "browser_click" in text
        assert "RuntimeError" in text
        assert "no tab" in text
        assert "chat continues" in text

    def test_flattens_exception_group(self):
        group = ExceptionGroup("task group", [ConnectionError("broken pipe")])
        text = format_tool_error("ghidra", group)
        assert "ghidra" in text
        assert "broken pipe" in text

    def test_cancel_is_fatal(self):
        assert is_fatal_tool_error(KeyboardInterrupt()) is True
        assert is_fatal_tool_error(RuntimeError("x")) is False


class TestWrapMcpTool:
    def test_sync_error_returns_string(self):
        inner = StructuredTool.from_function(_boom, name="browser_click", description="click")
        wrapped = wrap_mcp_tool(inner, require_confirmation=False)
        result = wrapped.invoke({"url": "x"})
        assert isinstance(result, str)
        assert "browser_click" in result
        assert "MCP session closed" in result

    def test_sync_success_passthrough(self):
        inner = StructuredTool.from_function(_ok, name="browser_click", description="click")
        wrapped = wrap_mcp_tool(inner, require_confirmation=False)
        assert wrapped.invoke({"url": "x"}) == "ok"

    def test_async_error_returns_string(self):
        import asyncio

        inner = StructuredTool.from_function(_boom, name="browser_click", description="click")
        wrapped = wrap_mcp_tool(inner, require_confirmation=False)
        result = asyncio.run(wrapped.ainvoke({"url": "x"}))
        assert isinstance(result, str)
        assert "MCP session closed" in result

    def test_exception_group_does_not_raise(self):
        def explode(url: str = "") -> str:
            raise ExceptionGroup("tg", [ConnectionError("pipe")])

        inner = StructuredTool.from_function(explode, name="ghidra_xrefs", description="x")
        wrapped = wrap_mcp_tool(inner, require_confirmation=False)
        result = wrapped.invoke({"url": ""})
        assert "ghidra_xrefs" in result
        assert "pipe" in result


class TestCatchToolErrorsMiddleware:
    def test_wrap_tool_call_returns_tool_message(self):
        mw = CatchToolErrorsMiddleware()
        request = MagicMock()
        request.tool_call = {"id": "call_1", "name": "browser_click", "args": {}}

        def handler(_req):
            raise RuntimeError("session closed")

        msg = mw.wrap_tool_call(request, handler)
        assert isinstance(msg, ToolMessage)
        assert msg.tool_call_id == "call_1"
        assert msg.name == "browser_click"
        assert msg.status == "error"
        assert "session closed" in msg.content

    def test_awrap_tool_call_returns_tool_message(self):
        import asyncio

        mw = CatchToolErrorsMiddleware()
        request = MagicMock()
        request.tool_call = {"id": "call_2", "name": "read_file", "args": {}}

        async def handler(_req):
            raise ConnectionError("MCP stdio died")

        msg = asyncio.run(mw.awrap_tool_call(request, handler))
        assert isinstance(msg, ToolMessage)
        assert "read_file" in msg.content
        assert "MCP stdio died" in msg.content


class TestApplyToolError:
    def test_fills_pending_tool_call(self):
        msgs = [
            HumanMessage(content="task"),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_nav",
                        "name": "browser_navigate",
                        "args": {"url": "x"},
                        "type": "tool_call",
                    }
                ],
            ),
        ]
        out = apply_tool_error(msgs, "Tool failed: boom")
        assert isinstance(out[-1], ToolMessage)
        assert out[-1].tool_call_id == "call_nav"
        assert out[-1].name == "browser_navigate"
        assert "boom" in out[-1].content

    def test_injects_synthetic_result_when_no_pending(self):
        msgs = [HumanMessage(content="task")]
        out = apply_tool_error(msgs, "Tool failed: boom", tool_name="mcp")
        assert isinstance(out[-1], ToolMessage)
        assert out[-1].name == "mcp"
        assert "boom" in out[-1].content
        assert isinstance(out[-2], AIMessage)
