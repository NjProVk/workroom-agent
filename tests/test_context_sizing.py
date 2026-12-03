"""The chat's context breakdown adds up with what the model server counted, and says what left it."""
from types import SimpleNamespace

from sim_gui.engine import context_breakdown


def test_between_turns_the_breakdown_takes_the_servers_figure():
    assert context_breakdown.server_figure(SimpleNamespace(meter=None, next_start=48213)) == 48213
    # While a turn runs, its messages are not in the history yet: no figure to size to.
    assert context_breakdown.server_figure(SimpleNamespace(meter=object(), next_start=48213)) is None
    assert context_breakdown.server_figure(SimpleNamespace(meter=None, next_start=None)) is None


def test_the_last_turns_tool_calls_and_results_are_counted_apart():
    calls = [{"name": "read_file", "args": {"path": "app.py"}, "result": "print('hi')"},
             {"name": "run_command", "args": {"command": "pytest"}, "result": ""}]
    worker = SimpleNamespace(options={}, previous_tools=calls)
    dropped = context_breakdown.dropped_text(worker)
    assert any("read_file" in row for row in dropped) and "print('hi')" in dropped and "" not in dropped
    # Settings -> Agent keeps the whole turn: nothing left the context.
    assert context_breakdown.dropped_text(SimpleNamespace(options={"keep_turn_tools": True}, previous_tools=calls)) == []
