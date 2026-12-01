"""Debug flag, MCP server filter, session dump/load, working memory."""
from __future__ import annotations

import json
from types import SimpleNamespace

from langchain_core.messages import HumanMessage, SystemMessage

from agent_sim.core.debug import debug, debug_span, is_debug, set_debug
from agent_sim.core.memory import ChatMemory
from agent_sim.core.session_io import apply_dump_to_mode, build_dump_payload, dump_session, load_dump_file, recall_text_for_mode
from agent_sim.core.stream import StreamEvent
from agent_sim.core.working_memory import WorkingMemory, attach_text_to_last_human, format_tool_cycles
from agent_sim.mcp_client.client import filter_mcp_servers, split_mcp_names
from agent_sim.ui.mcp_picker import pick_mcp_servers_interactive


class TestDebug:
    def setup_method(self):
        set_debug(False)

    def teardown_method(self):
        set_debug(False)

    def test_off_by_default(self, capsys):
        debug("should not print")
        assert is_debug() is False
        assert "should not print" not in capsys.readouterr().err

    def test_on_prints_stderr(self, capsys):
        set_debug(True)
        debug("hello-trace")
        err = capsys.readouterr().err
        assert "hello-trace" in err
        assert "[debug" in err

    def test_span_logs_duration(self, capsys):
        set_debug(True)
        with debug_span("mcp connect"):
            pass
        err = capsys.readouterr().err
        assert "mcp connect" in err
        assert "done" in err


class TestFilterMcpServers:
    SERVERS = {
        "hasher_server": {"command": "python"},
        "ghidra_server": {"command": "uv"},
        "ida-pro-mcp": {"command": "uv"},
    }

    def test_none_keeps_all(self):
        out = filter_mcp_servers(self.SERVERS, enabled=None)
        assert list(out) == list(self.SERVERS)

    def test_empty_enabled_selects_none(self):
        out = filter_mcp_servers(self.SERVERS, enabled=[])
        assert out == {}

    def test_only_and_skip(self):
        out = filter_mcp_servers(
            self.SERVERS,
            enabled=["hasher_server", "ghidra_server"],
            skipped=["ghidra_server"],
        )
        assert list(out) == ["hasher_server"]

    def test_case_insensitive_and_comma(self):
        assert split_mcp_names(["hasher_server,ghidra_server", "ida-pro-mcp"]) == [
            "hasher_server",
            "ghidra_server",
            "ida-pro-mcp",
        ]
        out = filter_mcp_servers(self.SERVERS, enabled=["GHIDRA_SERVER"])
        assert list(out) == ["ghidra_server"]


class TestWorkingMemory:
    def test_observe_tools_and_thoughts(self):
        wm = WorkingMemory()
        wm.begin_turn()
        wm.observe(StreamEvent(type="thinking", payload="need to read file"))
        wm.observe(StreamEvent(type="thinking_done", payload=""))
        wm.observe(StreamEvent(type="tool_call", payload={"name": "read_file", "args": {"path": "a.py"}}))
        wm.observe(StreamEvent(type="tool_result", payload={"name": "read_file", "content": "print(1)"}))
        wm.end_turn()

        assert wm.has_content()
        block = wm.format_prompt_block()
        assert "read_file" in block
        assert "print(1)" in block
        assert "need to read file" in block
        recall = wm.format_recall()
        assert "RESTORED SESSION MEMORY" in recall
        assert "read_file" in recall

    def test_tool_cycles_skip_recall_tool(self):
        wm = WorkingMemory()
        wm.load_list([{
            "thought": "",
            "tools": [
                {"name": "recall_past_tools", "content": "x"},
                {"name": "read_file", "content": "ok"},
            ],
        }])
        cycles = wm.tool_cycles()
        assert cycles == [[{"name": "read_file", "content": "ok"}]]

    def test_attach_text_to_last_human(self):
        msgs = [HumanMessage(content="do the task")]
        out = attach_text_to_last_human(msgs, "MEM BLOCK")
        assert "do the task" in out[-1].content
        assert "MEM BLOCK" in out[-1].content
        assert msgs[-1].content == "do the task"


class TestSessionDump:
    def _mode(self) -> SimpleNamespace:
        mem = ChatMemory(system_prompt="You are agent.")
        mem.add_user("hello")
        mem.add_assistant("hi there")
        wm = WorkingMemory()
        wm.load_list([{"thought": "plan x", "tools": [{"name": "read_file", "content": "abc"}]}])
        return SimpleNamespace(
            memory=mem,
            working_memory=wm,
            _past_tool_executions=[[{"name": "read_file", "content": "abc"}]],
            _persistent_memory=True,
            _display_name="test-model",
            queue_inject=lambda text: None,
        )

    def test_roundtrip_file(self, tmp_path):
        mode = self._mode()
        path = tmp_path / "chat.json"
        dump_session(mode, path, mode_name="agent", model_name="test-model")
        data = load_dump_file(path)
        assert data["version"] == 1
        assert data["messages"][-1]["content"] == "hi there"

        live = ChatMemory(system_prompt="LIVE SYSTEM")
        live_mode = SimpleNamespace(
            memory=live,
            working_memory=WorkingMemory(),
            _past_tool_executions=[],
            _persistent_memory=False,
        )
        stats = apply_dump_to_mode(live_mode, data)
        assert stats["messages"] >= 2
        msgs = live.get_messages_for_llm()
        assert isinstance(msgs[0], SystemMessage)
        assert msgs[0].content == "LIVE SYSTEM"
        assert any(isinstance(m, HumanMessage) and m.content == "hello" for m in msgs)
        assert live_mode._past_tool_executions
        assert "read_file" in recall_text_for_mode(live_mode)

    def test_payload_includes_working_memory(self):
        payload = build_dump_payload(self._mode(), mode_name="agent")
        raw = json.dumps(payload)
        assert "plan x" in raw
        assert "hello" in raw


class TestChatMemoryReplace:
    def test_keeps_system(self):
        mem = ChatMemory(system_prompt="SYS")
        n = mem.replace_conversation(
            [
                {"role": "system", "content": "OLD SYS"},
                {"role": "user", "content": "u"},
                {"role": "assistant", "content": "a"},
            ],
            keep_system=True,
        )
        assert n == 2
        msgs = mem.get_all()
        assert msgs[0].content == "SYS"
        assert msgs[1].content == "u"
        assert msgs[2].content == "a"

    def test_format_tool_cycles_empty(self):
        text = format_tool_cycles([])
        assert "empty" in text.lower()


class TestMcpPickerLoop:
    def test_inside_running_loop_uses_fallback_not_asyncio_run(self):
        import asyncio
        from unittest.mock import patch

        async def _inside():
            with patch("builtins.input", return_value="2"):
                return pick_mcp_servers_interactive(["hasher_server", "ghidra_server"])

        selected = asyncio.run(_inside())
        assert selected == ["hasher_server"]
