"""A call that gives a required argument under nearly its name (cmd for cmd_command) is made with the right one."""
from __future__ import annotations

from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
import pytest

from agent_sim.core.tool_call_parsing import rightly_named


def run_command(cmd_command: str, timeout: int = 120, description: str = "") -> str:
    """Run."""
    return ""


def edit_file(path: str, old_string: str, new_string: str) -> str:
    """Edit."""
    return ""


def move(source_path: str, target_path: str) -> str:
    """Move."""
    return ""


def list_directory(path: str = ".", with_sizes: bool = True) -> str:
    """List."""
    return ""


TOOLS = [StructuredTool.from_function(one) for one in (run_command, edit_file, move, list_directory)]
FREE = StructuredTool.from_function(func=lambda **_: "", name="free", description="Takes anything",
                                    args_schema={"type": "object", "properties": {}, "additionalProperties": True})
SERVERS = StructuredTool.from_function(func=lambda **_: "", name="ticket", description="Ticket",
                                       args_schema={"type": "object", "properties": {"title": {"type": "string"}, "issue_id": {"type": "integer"}}, "required": ["issue_id"]})


@pytest.mark.parametrize("name, given, right", [
    ("run_command", {"cmd": "dir", "timeout": 5}, {"cmd_command": "dir", "timeout": 5}),
    ("run_command", {"command": "dir"}, {"cmd_command": "dir"}),
    ("edit_file", {"filePath": "a", "old_str": "b", "new_str": "c"}, {"path": "a", "old_string": "b", "new_string": "c"}),
    ("edit_file", {"file-path": "a", "oldString": "b", "newString": "c"}, {"path": "a", "old_string": "b", "new_string": "c"}),
    ("ticket", {"id": 7, "title": "x"}, {"issue_id": 7, "title": "x"}),
    ("run_command", {"arguments": {"cmd_command": "dir", "timeout": 5}}, {"cmd_command": "dir", "timeout": 5}),  # one object inside another
    ("run_command", {"parameters": {"cmd": "dir"}}, {"cmd_command": "dir"}),
    ("ticket", {"input": '{"issue_id": 7}'}, {"issue_id": 7}),
    ("list_directory", {"arguments": {"path": "src"}}, {"path": "src"}),  # nothing is required: it listed the wrong folder
])
def test_the_right_name_is_put(name, given, right):
    message = AIMessage(content="", tool_calls=[{"name": name, "args": given, "id": "c1", "type": "tool_call"}])
    mended = rightly_named(message, [*TOOLS, SERVERS, FREE])
    assert mended.tool_calls[0]["args"] == right and list(mended.tool_calls[0]["args"]) == list(right) and mended.tool_calls[0]["id"] == "c1"


@pytest.mark.parametrize("name, given", [
    ("run_command", {"cmd_command": "dir", "cmd": "other"}),        # nothing is missing
    ("run_command", {"script": "dir"}),                             # no word in common
    ("run_command", {"cmd": ["dir"]}),                              # not what the argument holds
    ("run_command", {"cmd": "a", "command": "b"}),                  # which of the two?
    ("edit_file", {"path": "a", "old_string": "b", "content": "c"}),  # a whole file is no replacement
    ("move", {"path": "a", "target_path": "b", "x": 1, "source": 3}),  # source is not a text, path is not certain
    ("move", {"path": "a"}),                                        # it may be either
    ("ticket", {"id": "7"}),
    ("unknown", {"cmd": "dir"}),
    ("edit_file", {"arguments": "a, b, c"}),
    ("edit_file", {"arguments": {"path": "a"}, "path": "b"}),
    ("ticket", {"arguments": {}}),
    ("list_directory", {"folder": "src"}),
    ("free", {"arguments": {"path": "src"}}),
])
def test_what_is_not_certain_stays_for_the_tool_to_refuse(name, given):
    message = AIMessage(content="", tool_calls=[{"name": name, "args": given, "id": "c1", "type": "tool_call"}])
    assert rightly_named(message, [*TOOLS, SERVERS, FREE]) is message
