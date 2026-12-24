"""ask_user is the engine's own tool: always offered, answered by the host, never loaded twice."""
import pytest
from langchain_core.tools import StructuredTool

from agent_sim.core import confirmation
from agent_sim.tools import get_agent_tools
from agent_sim.tools.ask_user_tool import ask_user_tool, offer_places


def test_ask_user_is_built_in_and_the_host_answers_it(monkeypatch):
    assert [tool.name for tool in get_agent_tools()].count("ask_user") == 1
    asked = {}

    def answer(message, options=None):
        asked.update(message=message, options=options)
        return "Keep it"

    monkeypatch.setattr(confirmation, "ask_text", answer)
    result = ask_user_tool.invoke({"question": "Delete the old config?", "reason": "It may conflict.",
                                   "options": ["Delete it", "Keep it"]})
    assert result == "User replied: Keep it"
    assert asked == {"message": "It may conflict.\n\nDelete the old config?", "options": ["Delete it", "Keep it"]}
    # No answer, or the host answering for an absent user, goes back as an event the model accepts.
    monkeypatch.setattr(confirmation, "ask_text", lambda message, options=None: "")
    assert ask_user_tool.invoke({"question": "Which one?"}).startswith("SYSTEM EVENT: The user refused")
    monkeypatch.setattr(confirmation, "ask_text", lambda message, options=None: "SYSTEM EVENT: no answer in time")
    assert ask_user_tool.invoke({"question": "Which one?"}) == "SYSTEM EVENT: no answer in time"


@pytest.fixture(autouse=True)
def as_it_was():
    yield
    offer_places(False)


def test_without_such_a_host_the_places_are_not_offered():
    assert not {"on_page", "on_screen"} & set(ask_user_tool.args)
    offer_places(True)
    assert {"on_page", "on_screen"} <= set(ask_user_tool.args)


def test_a_question_about_the_screen_says_so_to_the_host(monkeypatch):
    seen = []
    monkeypatch.setattr(confirmation, "ask_text", lambda message, options=None: seen.append(dict(confirmation.QUESTION_EXTRA.get() or {})) or "This one")
    offer_places(True)
    ask_user_tool.invoke({"question": "Which window?", "on_screen": True})
    ask_user_tool.invoke({"question": "Which file?"})
    assert seen == [{"on_screen": True}, {}] and not confirmation.QUESTION_EXTRA.get()


def test_an_mcp_servers_ask_user_is_left_out():
    from agent_sim.mcp_client.manager import MCPManager

    def tool(name):
        return StructuredTool.from_function(func=lambda question="": "", name=name, description=name)

    manager = MCPManager({"asker": {}}, False, client_factory=lambda config: None)
    try:
        manager._publish("asker", [tool("ask_user"), tool("lookup")])
        assert "ask_user" not in manager._wrapped and "lookup" in manager._wrapped
    finally:
        manager.close()


def test_a_question_about_a_place_on_the_page_says_so_to_the_host(monkeypatch):
    seen = []

    def answer(message, options=None):
        seen.append(dict(confirmation.QUESTION_EXTRA.get() or {}))
        return "This one"

    monkeypatch.setattr(confirmation, "ask_text", answer)
    offer_places(True)
    ask_user_tool.invoke({"question": "Which button?", "on_page": True})
    ask_user_tool.invoke({"question": "Which file?"})
    assert seen == [{"on_page": True}, {}] and not confirmation.QUESTION_EXTRA.get()
