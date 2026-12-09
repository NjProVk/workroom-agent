"""A reply the model server cut at its output limit (finish_reason "length") may end in the middle of
a tool call's arguments: such a call never runs (a write_file would write the file's first half)."""
from __future__ import annotations

from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import StructuredTool

from agent_sim.core.runtime import ToolRuntimeMiddleware
from agent_sim.core.tool_search import ToolCatalog


def write_file(path: str, content: str) -> str:
    """Write a file."""
    return "written"


class Request(SimpleNamespace):
    def override(self, **changes):
        return Request(**{**self.__dict__, **changes})


def middleware():
    return ToolRuntimeMiddleware(ToolCatalog([StructuredTool.from_function(write_file)]))


def reply(finish_reason):
    return AIMessage(content="", tool_calls=[{"id": "call_1", "name": "write_file", "args": {"path": "a.py", "content": "half"}}],
                     response_metadata={"finish_reason": finish_reason})


def test_a_call_in_a_reply_cut_at_the_output_limit_does_not_run():
    runtime = middleware()
    runtime.after_model({"messages": [HumanMessage(content="write it"), reply("length")]}, None)
    _request, result = runtime._resolve_tool_request(Request(tool_call={"id": "call_1", "name": "write_file", "args": {}}))
    assert result is not None and result.status == "error" and "output limit" in result.content


def test_a_message_mid_batch_leaves_no_call_of_the_step_unanswered():
    # A message typed while three tools ran cut the step at the first result; the other two calls
    # never got one, and servers that check the history refused every request after it.
    from langchain_core.messages import ToolMessage
    from agent_sim.core.run_control import apply_tool_error, apply_user_steering
    step = AIMessage(content="", tool_calls=[{"id": f"c{n}", "name": "read_file", "args": {}} for n in range(3)])
    history = [HumanMessage(content="go"), step, ToolMessage(content="first", tool_call_id="c0", name="read_file")]
    for helper, extra in ((apply_user_steering, "stop and check the tests"), (apply_tool_error, "the server failed")):
        out = helper(list(history), extra)
        answered = [message.tool_call_id for message in out if isinstance(message, ToolMessage)]
        assert {"c0", "c1", "c2"} <= set(answered), helper.__name__
        assert answered.index("c1") < len(answered) and out.index(step) < min(
            index for index, message in enumerate(out) if getattr(message, "tool_call_id", None) == "c1")


def test_a_complete_reply_runs_its_calls():
    runtime = middleware()
    runtime.after_model({"messages": [HumanMessage(content="write it"), reply("tool_calls")]}, None)
    request, result = runtime._resolve_tool_request(Request(tool_call={"id": "call_1", "name": "write_file", "args": {}}))
    assert result is None and request.tool.name == "write_file"


def test_one_read_takes_at_most_a_quarter_of_a_small_context(tmp_path, monkeypatch):
    # read_file's results are never shortened afterwards: two full reads of big files used to
    # overflow a 32K context, and the turn failed after its retries.
    from agent_sim.core import tool_results
    from agent_sim.tools import file_tools
    monkeypatch.setattr(tool_results, "context_chars", lambda: 32_768 * tool_results.BYTES_PER_TOKEN)
    assert file_tools._read_tokens() == 8192
    monkeypatch.setattr(tool_results, "context_chars", lambda: 200_000 * tool_results.BYTES_PER_TOKEN)
    assert file_tools._read_tokens() == file_tools.FULL_READ_MAX_TOKENS
