"""keep_turn_tools: a finished agent turn joins the history whole instead of as a summary."""
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent_sim.core.config import get_settings
from agent_sim.core.memory import ChatMemory
from agent_sim.models.agent.run import AgentModel


def turn(monkeypatch, messages, start, anchor, final="Done.", keep=True):
    monkeypatch.setattr(get_settings(), "keep_turn_tools", keep)
    owner = SimpleNamespace(memory=ChatMemory())
    kept = AgentModel._keep_turn(owner, messages, start, anchor, final)
    return kept, owner.memory.get_all()


def test_the_turn_is_kept_whole_without_its_reasoning(monkeypatch):
    question = HumanMessage(content="Read notes.txt")
    call = AIMessage(content="<think>where is it</think>Reading it.", tool_calls=[{"id": "c1", "name": "read_file", "args": {"path": "notes.txt"}}],
                     additional_kwargs={"reasoning_content": "long thoughts"})
    result = ToolMessage(content="MARKER", tool_call_id="c1", name="read_file")
    answer = AIMessage(content="<think>easy</think>It says MARKER.")
    kept, memory = turn(monkeypatch, [question, call, result, answer], 1, question)
    assert kept
    assert [type(message).__name__ for message in memory] == ["AIMessage", "ToolMessage", "AIMessage"]
    assert memory[0].content == "Reading it." and "reasoning_content" not in memory[0].additional_kwargs
    assert memory[0].tool_calls[0]["id"] == "c1" and memory[1].content == "MARKER"
    assert memory[2].content == "It says MARKER."
    # The dump keeps the calls and results, so a restart restores them.
    restored = ChatMemory()
    restored.replace_conversation(ChatMemory.to_dict_list(SimpleNamespace(_messages=memory)), keep_system=False)
    assert [message.type for message in restored.get_all()] == ["ai", "tool", "ai"]


def test_an_unfinished_call_gets_a_result_and_the_answer_closes_the_turn(monkeypatch):
    question = HumanMessage(content="Build it")
    call = AIMessage(content="", tool_calls=[{"id": "a", "name": "run_command", "args": {}},
                                             {"id": "b", "name": "read_file", "args": {}}])
    only_one = ToolMessage(content="ok", tool_call_id="a", name="run_command")
    kept, memory = turn(monkeypatch, [question, call, only_one], 1, question, final="Stopped by the user.")
    assert kept
    placeholder = memory[2]
    assert isinstance(placeholder, ToolMessage) and placeholder.tool_call_id == "b" and "No result" in placeholder.content
    assert isinstance(memory[-1], AIMessage) and memory[-1].content == "Stopped by the user."


def test_off_or_compacted_during_the_turn_falls_back_to_the_summary(monkeypatch):
    question = HumanMessage(content="Read")
    messages = [question, AIMessage(content="Answer.")]
    assert turn(monkeypatch, messages, 1, question, keep=False) == (False, [])
    # The history was replaced while the turn ran: the start no longer points at this question.
    assert turn(monkeypatch, [HumanMessage(content="summary"), AIMessage(content="Answer.")], 1, question) == (False, [])
    assert turn(monkeypatch, [question], 1, question) == (False, [])  # nothing of the turn to keep
