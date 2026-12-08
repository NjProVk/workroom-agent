"""Tool events name their call, so two calls of one tool in a step keep their results apart."""
from langchain_core.messages import ToolMessage

from agent_sim.models.agent.run import _with_call


def test_tool_events_carry_the_call_id():
    call = {"name": "read_file", "args": {"path": "a.py"}, "id": "call_1"}
    assert _with_call({"name": "read_file", "args": call["args"]}, call, "id") == {
        "name": "read_file", "args": {"path": "a.py"}, "call_id": "call_1"}
    message = ToolMessage(content="text", name="read_file", tool_call_id="call_1")
    assert _with_call({"name": "read_file", "content": "text"}, message, "tool_call_id") == {
        "name": "read_file", "content": "text", "call_id": "call_1"}


def test_an_event_without_an_id_stays_as_it_was():
    # A model server that gives its calls no id: the name pairs call and result, as before.
    assert _with_call({"name": "grep", "args": {}}, {"name": "grep", "args": {}, "id": None}, "id") == {"name": "grep", "args": {}}
    assert _with_call({"name": "grep", "content": ""}, {"name": "grep"}, "tool_call_id") == {"name": "grep", "content": ""}
