"""Opt-in compression, full catalog defaults and durable per-tool path consent."""
import asyncio
import json
from pathlib import Path
import sys
import subprocess
from types import SimpleNamespace

import pytest
from pydantic import Field
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from agent_sim.core import config, confirmation, external_access, paths, tool_results
from agent_sim.core.memory import ChatMemory
from agent_sim.core.permissions import PermissionContext, isolated_permissions, permissions_command
from agent_sim.core.runtime import create_runtime_agent
from agent_sim.core.summarize import SUMMARY_NAME
from agent_sim.core.skills import registry
from agent_sim.core.skills.models import Skill
from agent_sim.tools import file_tools
from agent_sim.ui import prompt_bridge


class RecordingModel(BaseChatModel):
    seen: list = Field(default_factory=list)
    bound: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "offline-options-test"

    def bind_tools(self, tools, **kwargs):
        self.bound[:] = [tool.name for tool in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen[:] = messages
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Done"))])


@pytest.fixture(autouse=True)
def local_settings(monkeypatch, tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    settings = config.Settings(files_base_path=str(root))
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr("agent_sim.core.memory.get_settings", lambda: settings)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: root)
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")
    paths.configure(external_access=tmp_path / "external-access.json")  # the shared fixture resets it
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", True)
    monkeypatch.setattr(confirmation, "_session_allowed_tools", set())
    with isolated_permissions(PermissionContext()):
        yield settings, root


def test_defaults_are_uncompressed_full_catalogues_and_ask(local_settings):
    settings, _ = local_settings
    assert settings.context_compression_enabled is False
    assert settings.full_tools_and_skills is True
    assert config.use_full_tool_schemas(settings)
    assert settings.external_access_mode == "ask"


def test_ini_and_explicit_cli_switches_override_in_both_directions(monkeypatch, tmp_path, local_settings):
    settings, _ = local_settings
    ini = tmp_path / "settings.ini"
    ini.write_text("[agent_sim]\ncontext_compression_enabled=true\nfull_tools_and_skills=false\nexternal_access_mode=deny\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATHS", [ini])
    loaded = config.Settings(**config._load_ini_values())
    assert loaded.context_compression_enabled and not loaded.full_tools_and_skills
    assert loaded.external_access_mode == "deny"
    import agent_sim.main as main
    settings.context_compression_enabled = True
    settings.full_tools_and_skills = False
    monkeypatch.setattr(sys, "argv", ["main.py"])
    main.apply_runtime_options(main.parse_args())
    assert settings.context_compression_enabled and not settings.full_tools_and_skills
    settings.deferred_tools_enabled = True
    monkeypatch.setattr(sys, "argv", ["main.py", "--no-context-compression", "--full-tools-and-skills", "--external-access", "allow"])
    main.apply_runtime_options(main.parse_args())
    assert not settings.context_compression_enabled and config.use_full_tool_schemas(settings)
    assert settings.external_access_mode == "allow"
    monkeypatch.setattr(sys, "argv", ["main.py", "--context-compression", "--no-full-tools-and-skills", "--external-access", "deny"])
    main.apply_runtime_options(main.parse_args())
    assert settings.context_compression_enabled and not config.use_full_tool_schemas(settings)
    assert settings.external_access_mode == "deny"


@pytest.mark.parametrize("enabled", [False, True])
def test_a_large_result_is_saved_whole_and_shown_in_part_with_compression_or_without(local_settings, enabled, tmp_path):
    settings, _ = local_settings
    settings.context_compression_enabled = enabled
    text = "original full stdout\n" * 15000  # 315,000 characters
    source = ToolMessage(content=text, name="run_command", tool_call_id="output")
    result = tool_results.bound_message_batch([source])[0]
    # Either way nothing is lost, and the context is not flooded.
    assert "<persisted-output>" in result.content
    path = next((tmp_path / "session" / "tool-results").glob("*.txt"))
    assert path.read_text(encoding="utf-8") == text
    if enabled:
        assert len(result.content) < 4000  # compaction on: a short preview
    else:
        # Compaction off: about 20,000 tokens of its start, and where to read on.
        assert 70_000 < len(result.content) <= 80_000 and "read_file from line " in result.content
        middling = ToolMessage(content="original full stdout\n" * 3000, name="run_command", tool_call_id="middling")
        assert tool_results.bound_message_batch([middling])[0] is middling  # 63,000 characters come whole


def history():
    messages = [HumanMessage(content="Original task and plan; src/original.py")]
    for index in range(12):
        messages.extend([HumanMessage(content=f"step {index}"), AIMessage(content="findings " * 400)])
    messages.append(HumanMessage(content="Continue original task"))
    return messages


@pytest.mark.parametrize("enabled", [False, True])
def test_chat_memory_auto_compaction_is_optional(local_settings, enabled):
    settings, _ = local_settings
    settings.context_compression_enabled = enabled
    settings.compact_trigger_tokens = 1200
    settings.compact_keep_tokens = 200
    memory = ChatMemory("Policy")
    memory._messages.extend(history())
    original = memory.get_all()
    messages = memory.get_messages_for_llm()
    assert any(message.name == SUMMARY_NAME for message in messages) == enabled
    if not enabled:
        assert messages == original
    else:
        assert "src/original.py" in str(messages)


@pytest.mark.parametrize("compression", [False, True])
@pytest.mark.parametrize("full", [False, True])
def test_real_graph_honors_independent_catalogue_and_compression_switches(local_settings, compression, full):
    settings, _ = local_settings
    settings.context_compression_enabled = compression
    settings.full_tools_and_skills = full
    settings.compact_trigger_tokens = 1200
    settings.compact_keep_tokens = 200
    def remote_operation() -> str:
        """Read remote state."""
        return "ok"
    remote = StructuredTool.from_function(remote_operation, metadata={"mcp_server": "server", "annotations": {"readOnlyHint": True}})
    model = RecordingModel()
    graph = create_runtime_agent(model=model, tools=[remote], ctx_limit=20000)
    asyncio.run(graph.ainvoke({"messages": history()}))
    assert ("remote_operation" in model.bound) == full
    assert any(message.name == SUMMARY_NAME for message in model.seen) == compression
    if not compression:
        assert sum(len(str(m.content)) for m in model.seen) > 30000


@pytest.mark.parametrize("full", [False, True])
def test_full_skill_catalogue_retains_descriptions_and_compact_mode_keeps_budget(local_settings, monkeypatch, full):
    settings, _ = local_settings
    settings.full_tools_and_skills = full
    description = "Complete detailed description " * 30
    skills = [Skill(f"skill-{index}", description, "body", Path("."), "project", when_to_use="Exact use case") for index in range(30)]
    monkeypatch.setattr(registry, "list_skills", lambda **kwargs: skills)
    settings.skills_catalog_context_tokens = 1000
    catalogue = registry.build_skills_catalog()
    assert all(skill.name in catalogue for skill in skills)
    assert (description in catalogue) == full
    if full:
        assert "Exact use case" in catalogue
    else:
        assert len(catalogue) < 1000


def test_grep_a_is_permanent_anywhere_and_specific_to_that_tool(local_settings, tmp_path, monkeypatch):
    first, second = tmp_path / "outside-one", tmp_path / "outside-two"
    first.mkdir()
    second.mkdir()
    (first / "one.txt").write_text("UNIQUE_NEEDLE", encoding="utf-8")
    (second / "two.txt").write_text("UNIQUE_NEEDLE", encoding="utf-8")
    prompts, answers = [], iter(["a", "n"])
    def ask(kind, message, *args, **kwargs):
        prompts.append((kind, message))
        return True, next(answers)
    monkeypatch.setattr(prompt_bridge, "request", ask)
    assert "one.txt" in file_tools.grep_search.invoke({"path": str(first), "query": "UNIQUE_NEEDLE"})
    assert "two.txt" in file_tools.grep_search.invoke({"path": str(second), "query": "UNIQUE_NEEDLE"})
    assert len(prompts) == 1 and "ANY" in prompts[0][1]
    assert json.loads(paths.external_access_file().read_text())["tools"]["grep_search"] == ["read"]
    program = ("import sys;from pathlib import Path;sys.path.insert(0,str(Path.cwd().parent));"
               "from agent_sim.core import external_access, paths;"
               "paths.configure(external_access=Path(sys.argv[1]));"
               "print(external_access.has_external_access('grep_search','read'))")
    inherited = subprocess.check_output([sys.executable, "-c", program, str(paths.external_access_file())],
                                      cwd=Path(__file__).resolve().parents[2], text=True)
    assert inherited.strip() == "True"
    # Simulate fresh process/context state: the disk grant must still work.
    monkeypatch.setattr(external_access, "_cache_signature", None)
    monkeypatch.setattr(external_access, "_cache", {})
    with isolated_permissions(PermissionContext()):
        assert "two.txt" in file_tools.grep_search.invoke({"path": str(second), "query": "UNIQUE_NEEDLE"})
        assert "Access denied" in file_tools.read_file.invoke({"path": str(second / "two.txt")})
    assert len(prompts) == 2


def test_config_deny_overrides_saved_a_and_allow_never_prompts(local_settings, tmp_path, monkeypatch):
    settings, _ = local_settings
    target = tmp_path / "outside.txt"
    target.write_text("needle", encoding="utf-8")
    external_access.allow_external_access("grep_search", "read")
    monkeypatch.setattr(prompt_bridge, "request", lambda *a, **k: pytest.fail("No prompt under explicit allow/deny"))
    settings.external_access_mode = "deny"
    settings.files_sandbox_enabled = False
    assert "Access denied" in file_tools.grep_search.invoke({"path": str(target), "query": "needle"})
    settings.files_sandbox_enabled = True
    settings.external_access_mode = "allow"
    assert "needle" in file_tools.read_file.invoke({"path": str(target)})
    assert "grep_search" in permissions_command("status")
    permissions_command("clear")
    assert external_access.external_access_grants() == {}


def test_saved_read_grant_does_not_authorize_write(local_settings, tmp_path, monkeypatch):
    target = tmp_path / "outside.txt"
    target.write_text("original", encoding="utf-8")
    external_access.allow_external_access("read_file", "read")
    monkeypatch.setattr(prompt_bridge, "request", lambda *a, **k: (True, "n"))
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        result = file_tools.edit_file.invoke({"path": str(target), "old_string": "original", "new_string": "changed"})
    assert "Access denied" in result and target.read_text() == "original"


@pytest.mark.parametrize("enabled", [False, True])
def test_large_subagent_reply_obeys_same_compression_switch(local_settings, enabled, tmp_path):
    from agent_sim.core.subagents import SubagentManager
    from agent_sim.core.run_control import RunControl
    settings, _ = local_settings
    settings.context_compression_enabled = enabled
    content = "complete worker findings\n" * 1500
    class LargeReplyModel(RecordingModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])
    manager = SubagentManager(LargeReplyModel(), [])
    result = asyncio.run(manager._execute("Return findings", RunControl()))
    if enabled:
        assert "Full subagent result:" in result and len(result) < len(content)
        saved = next((tmp_path / "session" / "subagent-results").glob("*.txt"))
        assert saved.read_text(encoding="utf-8") == content
    else:
        assert result == content
        assert not (tmp_path / "session" / "subagent-results").exists()
