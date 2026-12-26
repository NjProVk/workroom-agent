"""Read receipts belong to the graph that received content, including worker threads."""
import asyncio
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.tools import file_tools


@pytest.fixture
def project(monkeypatch, tmp_path):
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "count_tokens", lambda value: max(1, len(value) // 4))
    file_tools.clear_read_cache()
    return tmp_path


def test_independent_scopes_receive_full_content_then_their_own_stub(project):
    (project / "source.py").write_text("source text\n", encoding="utf-8")
    with file_tools.scoped_read_cache("worker"):
        assert "source text" in file_tools.read_file.invoke({"path": "source.py"})
        assert file_tools.read_file.invoke({"path": "source.py"}) == file_tools.FILE_UNCHANGED_STUB
    with file_tools.scoped_read_cache("parent"):
        assert "source text" in file_tools.read_file.invoke({"path": "source.py"})
        assert file_tools.read_file.invoke({"path": "source.py"}) == file_tools.FILE_UNCHANGED_STUB


def test_a_read_cut_off_by_a_message_is_read_anew(project):
    """Its text never reached the model, which would be sent to look for it in the conversation."""
    from langchain_core.messages import AIMessage, ToolMessage
    from agent_sim.core.run_control import apply_user_steering
    (project / "source.py").write_text("source text\n", encoding="utf-8")
    file_tools.read_file.invoke({"path": "source.py"})
    step = AIMessage(content="", tool_calls=[{"id": "a", "name": "read_file", "args": {"path": "source.py"}}])
    apply_user_steering([step, ToolMessage(content="source text", tool_call_id="a", name="read_file")], "Hurry")
    assert file_tools.read_file.invoke({"path": "source.py"}) == file_tools.FILE_UNCHANGED_STUB
    told = apply_user_steering([step], "Hurry")
    assert "Interrupted" in told[1].content and "source text" in file_tools.read_file.invoke({"path": "source.py"})


def test_nested_scopes_restore_parent_receipts(project):
    (project / "source.py").write_text("source text\n", encoding="utf-8")
    with file_tools.scoped_read_cache("parent"):
        assert "source text" in file_tools.read_file.invoke({"path": "source.py"})
        with file_tools.scoped_read_cache("worker"):
            assert "source text" in file_tools.read_file.invoke({"path": "source.py"})
        assert file_tools.read_file.invoke({"path": "source.py"}) == file_tools.FILE_UNCHANGED_STUB


def test_full_read_guard_counts_numbered_lines_instead_of_only_raw_text(project, monkeypatch):
    raw = "x\n" * 300
    (project / "many.txt").write_text(raw, encoding="utf-8")
    monkeypatch.setattr(file_tools, "FULL_READ_MAX_TOKENS", 400)
    assert file_tools.count_tokens(raw) < 400
    assert file_tools.count_tokens(file_tools._number_lines(raw)) > 400
    result = file_tools.read_file.invoke({"path": "many.txt", "full": True, "max_lines": 3})
    assert "[PARTIAL READ]" in result
    assert "start_line=4" in result


def test_full_read_guard_also_counts_returned_header(project, monkeypatch):
    raw = "x\n" * 20
    (project / "short.txt").write_text(raw, encoding="utf-8")
    budget = file_tools.count_tokens(file_tools._number_lines(raw))
    monkeypatch.setattr(file_tools, "FULL_READ_MAX_TOKENS", budget)
    result = file_tools.read_file.invoke({"path": "short.txt", "full": True, "max_lines": 2})
    assert "[PARTIAL READ]" in result
    assert "start_line=3" in result


def test_untrusted_line_limit_cannot_expand_eighty_thousand_blank_lines(project):
    (project / "blank.txt").write_text("\n" * 80000, encoding="utf-8")
    output = file_tools.read_file.invoke({"path": "blank.txt", "max_lines": 1000000, "max_chars": 80000})
    numbered_lines = re.findall(r"(?m)^\s*(\d+)\t", output)
    assert len(numbered_lines) == 2000
    assert numbered_lines[-1] == "2000"
    assert "start_line=2001" in output


def test_numbered_chunk_budget_shrinks_without_losing_continuation_characters(project, monkeypatch):
    # A conservative simulated tokenizer treats every Unicode code point as a
    # token, exposing the overhead hidden by a bytes/characters-only limit.
    monkeypatch.setattr(file_tools, "count_tokens", len)
    monkeypatch.setattr(file_tools, "FULL_READ_MAX_TOKENS", 80)
    raw = "Ж" * 200 + "\nnext\n"
    path = project / "unicode.txt"
    path.write_text(raw, encoding="utf-8")
    line, column, collected = 1, 1, []
    for _ in range(20):
        chunk = file_tools._read_budgeted_chunk(path, line, 1000000, 80000, column, "utf-8")
        assert len(file_tools._number_lines(chunk["content"], line)) <= 80
        collected.append(chunk["content"])
        if not chunk["has_more"]:
            break
        line, column = chunk["next_start_line"], chunk["next_start_column"]
    else:
        pytest.fail("Chunk cursor failed to reach end of file")
    assert "".join(collected) == raw
