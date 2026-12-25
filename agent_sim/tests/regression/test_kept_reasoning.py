"""The reasoning of finished turns: kept for a server whose chat template renders it, so that its cache holds."""
import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
import pytest

from agent_sim.core import reasoning, server_probe, summarize
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.config import get_settings
from agent_sim.core.memory import ChatMemory
from agent_sim.models.agent.run import AgentModel

RENDERS = {"chat_template": "... message.reasoning_content ...", "chat_template_caps": {"supports_preserve_reasoning": True}}
LAST_ONLY = {"chat_template": "... message.reasoning_content ...", "chat_template_caps": {"supports_preserve_reasoning": False}}
NO_FIELD = {"chat_template": "{{ message.content }}", "chat_template_caps": {"supports_preserve_reasoning": False}}


@pytest.fixture
def server(monkeypatch):
    """A model server that tells of its template; .props is what it says, None for a server without /props."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            server.asked.append(self.path)
            found = self.path.startswith("/props") and server.props is not None
            body = json.dumps(server.props if found else {"error": "no such page"}).encode()
            self.send_response(200 if found else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.asked, server.props = [], RENDERS
    server.url = f"http://127.0.0.1:{server.server_port}/v1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(get_settings(), "api_provider", "llamacpp")
    monkeypatch.setattr(get_settings(), "keep_turn_tools", True)
    server_probe.forget_providers()
    yield server
    server.shutdown()
    server_probe.forget_providers()


def client(server):
    return ChatOpenAI(model="local", base_url=server.url, api_key="sk-no-key-required")


def sent(llm, messages):
    """The messages of the request as they leave."""
    payload = llm._get_request_payload(messages)
    return payload["extra_body"]["messages"]


ASK = [SystemMessage(content="You are an agent."), HumanMessage(content="Read notes.txt")]
CALL = [{"id": "c1", "name": "read_file", "args": {"path": "notes.txt"}}]


def turn(inside):
    """A turn of two steps, its reasoning inside the answers (llama.cpp's reasoning_format none) or beside them."""
    def step(thought, text, calls=()):
        if inside:
            return AIMessage(content=f"<think>\n{thought}\n</think>\n\n{text}", tool_calls=list(calls))
        return AIMessage(content=text, tool_calls=list(calls), additional_kwargs={"reasoning_content": thought})
    return [step("where is it", "Reading it.", CALL), ToolMessage(content="MARKER", tool_call_id="c1", name="read_file")], step("easy", "It says MARKER.")


def finished(llm, inside):
    """(the messages of the turn's last request, the history after the turn)"""
    steps, answer = turn(inside)
    memory = ChatMemory()
    for message in ASK:
        memory.add_message(message)
    assert AgentModel._keep_turn(SimpleNamespace(memory=memory, _llm=llm), [*ASK, *steps, answer], len(ASK), ASK[-1], "It says MARKER.")
    return [*ASK, *steps], memory


def test_a_server_tells_what_its_template_does_and_is_asked_once(server):
    for said, facts in ((RENDERS, {"field": True, "keeps": True}), (LAST_ONLY, {"field": True, "keeps": False}),
                        (NO_FIELD, {"field": False, "keeps": False}), ({"error": "Unexpected endpoint"}, {}), (None, {})):
        server_probe.forget_providers()
        server.props, server.asked[:] = said, []
        assert server_probe.template_facts(server.url, model="local") == facts
        assert server_probe.template_facts(server.url, model="local") == facts and len(server.asked) == 1


def test_a_server_that_does_not_answer_is_asked_again_later(server, monkeypatch):
    server.shutdown()
    server.server_close()
    assert server_probe.template_facts(server.url, model="local", timeout=0.2) == {}
    now = server_probe.time.monotonic()
    calls = []
    monkeypatch.setattr(server_probe, "_ask_template", lambda *args: calls.append(args) or {"field": True, "keeps": True})
    assert server_probe.template_facts(server.url, model="local") == {} and not calls  # not before every request
    monkeypatch.setattr(server_probe.time, "monotonic", lambda: now + 120)
    assert server_probe.template_facts(server.url, model="local")["keeps"]


@pytest.mark.parametrize("inside", [False, True], ids=["beside", "inside"])
def test_the_next_turn_starts_with_all_the_last_one_sent(server, inside):
    llm = client(server)
    last, memory = finished(llm, inside)
    before = sent(llm, last)
    memory.add_user("And now?")
    after = sent(llm, memory.get_all())
    assert after[:len(before)] == before  # so the server finds all of it in its cache
    assert after[len(before)]["reasoning_content"] == "easy" and after[len(before)]["content"] == "It says MARKER."


@pytest.mark.parametrize("said", [LAST_ONLY, NO_FIELD, None], ids=["last-turn-only", "no-field", "says-nothing"])
def test_where_it_is_not_rendered_it_is_not_kept(server, said):
    server.props = said
    _last, memory = finished(client(server), inside=False)
    assert all(not message.additional_kwargs for message in memory.get_all() if isinstance(message, AIMessage))


def test_reasoning_inside_an_answer_goes_beside_it_where_the_template_takes_it(server):
    # Left inside, a template that writes its own <think> before the answer wrote two of them.
    steps, _answer = turn(inside=True)
    row = sent(client(server), [*ASK, *steps])[2]
    assert (row["reasoning_content"], row["content"]) == ("where is it", "Reading it.") and row["tool_calls"]
    server.props = NO_FIELD
    server_probe.forget_providers()
    row = sent(client(server), [*ASK, *steps])[2]
    assert "reasoning_content" not in row and row["content"].startswith("<think>\nwhere is it\n</think>")
    # Cut off in the middle of it: it stays as it came.
    server.props = RENDERS
    server_probe.forget_providers()
    assert sent(client(server), [*ASK, AIMessage(content="<think>\nwhere is")])[2]["content"] == "<think>\nwhere is"


def test_another_server_gets_none_of_it(server, monkeypatch):
    _last, memory = finished(client(server), inside=False)
    monkeypatch.setattr(get_settings(), "api_provider", "auto")
    asked = len(server.asked)
    cloud = ChatOpenAI(model="local", base_url="https://api.deepseek.com/v1", api_key="k")
    assert all(not {"reasoning_content", "reasoning", reasoning.KEPT} & set(row) for row in sent(cloud, memory.get_all()))
    assert len(server.asked) == asked


def test_it_is_saved_with_the_chat_counted_and_the_first_to_go(server):
    llm = client(server)
    last, memory = finished(llm, inside=False)
    restored = ChatMemory()
    restored.replace_conversation(json.loads(json.dumps(memory.to_dict_list())), keep_system=False)
    restored.add_user("And now?")
    assert sent(llm, restored.get_all())[1:4] == sent(llm, last)[1:4]
    # It takes its room in the context, and a compaction leaves it out before anything else.
    thought = AIMessage(content="Done.", additional_kwargs={reasoning.KEPT: {"reasoning_content": "deep thought " * 400}})
    assert summarize.estimate_tokens([thought]) > 700
    history = [HumanMessage(content="One"), thought, HumanMessage(content="Two")]
    result = asyncio.run(summarize.acompact_messages(history, ctx_limit=4000, threshold_tokens=500, keep_tokens=200))
    assert result.compacted and result.method == "thoughts" and result.after_tokens < 100
    assert [message.content for message in result.messages] == ["One", "Done.", "Two"]
    assert not result.messages[1].additional_kwargs
