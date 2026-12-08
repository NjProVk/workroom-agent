"""The history keeps the user's message as the turn's request sent it, so the next request starts
with that one and a model server serves it from its cache (it holds states only where earlier
requests ended: anything rewritten is read again)."""
from langchain_core.messages import AIMessage, HumanMessage

from agent_sim.core.llm_stream import attach_plan_to_last_human, user_words
from agent_sim.core.memory import ChatMemory
from agent_sim.core.summarize import _transcript, _user_texts
from agent_sim.core.working_memory import attach_text_to_last_human


def test_the_message_is_kept_with_its_plan_and_working_memory():
    memory = ChatMemory("rules")
    memory.add_user("fix the parser")
    sent = attach_text_to_last_human(attach_plan_to_last_human(memory.get_all(), "1. read parser.py"),
                                     "[PERSISTENT WORKING MEMORY — facts]\nTurn -1:\n  read_file: ok")
    assert memory.keep_last_user_as(sent[-1]) is True
    kept = memory.get_all()[-1]
    assert isinstance(kept, HumanMessage) and kept.content == sent[-1].content
    assert "<plan>" in kept.content and "PERSISTENT WORKING MEMORY" in kept.content
    # The user's own words, for summaries and edits.
    assert user_words(kept.content) == "fix the parser"


def test_only_the_same_message_grown_at_its_end_is_taken():
    memory = ChatMemory("rules")
    memory.add_user("fix the parser")
    assert memory.keep_last_user_as(HumanMessage(content="something else")) is False
    assert memory.get_all()[-1].content == "fix the parser"
    memory.add_assistant("done")
    assert memory.keep_last_user_as(HumanMessage(content="fix the parser\n\nplan")) is False  # the turn is over
    assert memory.get_all()[-2].content == "fix the parser"
    # A message with pictures: its parts stay, the plan comes as one more part.
    memory = ChatMemory("rules")
    parts = [{"type": "text", "text": "what is on it"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}]
    memory.add_message(HumanMessage(content=parts))
    sent = attach_plan_to_last_human(memory.get_all(), "1. look")
    assert memory.keep_last_user_as(sent[-1]) is True and memory.get_all()[-1].content[:2] == parts


def test_summaries_read_the_users_words_without_the_turns_additions():
    messages = [HumanMessage(content="fix the parser\n\n## EXECUTION PHASE\nYou must now execute the plan below.\n<plan>\n1. read\n</plan>"
                                     "\n\n[PERSISTENT WORKING MEMORY — facts from earlier in this session.]\nTurn -1:\n  grep: 3 hits"),
                AIMessage(content="Fixed.")]
    assert _user_texts(messages) == ["fix the parser"]
    transcript = _transcript(messages)
    assert "USER:\nfix the parser" in transcript and "<plan>" not in transcript and "WORKING MEMORY" not in transcript
