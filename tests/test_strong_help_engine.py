"""Help of a stronger model (Settings -> Experimental) with the real engine and scripted model servers: advice leaves
the beginning of the chat's requests as it was, the agent can ask for it, and call_model keeps to the ceilings."""
from __future__ import annotations

import json

import pytest

from fake_server import Api, text_plan, tool_plan
from sim_gui.services import strong_model
from sim_gui.services.settings import DEFAULT_ENGINE
from test_model_answers import OPTIONS, Worker

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
ADVICE = strong_model.told({"name": "Big", "text": "Look at line 3.", "cut": False, "sign": {"sign": "errors", "count": 5}})
TASK = "Explain in one sentence why the sky looks blue."


@pytest.fixture
def start(tmp_path):
    made = []

    def begin(script, **options):
        api = Api(script)
        big = Api(lambda request, number: text_plan("Because of scattering.", {"prompt_tokens": 40, "completion_tokens": 5, "cost": 0.02}))
        profile = {"id": "big", "name": "Big", "host": big.url, "model": "big-1", "api_provider": "openai", "reasoning": "default", "access": "none"}
        worker = Worker(tmp_path / str(len(made)), api, mode="agent", permission="bypassPermissions", extra_options={
            **OPTIONS, "external_agents_enabled": True, "external_agents": [profile], **options})
        made.extend([worker, api, big])
        return worker, api, big
    yield begin
    for row in made:
        row.close()


def answering(worker, replies):
    """The turn's events; the app's part is played here: replies[kind] is what the engine is told."""
    events = []
    while not events or events[-1]["type"] != "turn_finished":
        event = worker.events.get(timeout=60)
        events.append(event)
        if event["type"] in replies:
            value = replies[event["type"]]
            worker.send(type="answer", id=event["payload"]["id"], value=value(event["payload"]) if callable(value) else value)
    return events


def result_of(events, name):
    return next(event["payload"]["content"] for event in events if event["type"] == "tool_result" and event["payload"].get("name") == name)


def test_advice_changes_nothing_that_the_server_has_read(start):
    """While the agent works and after its turn: each request begins with the whole of the one before."""
    worker, api, _ = start(lambda request, number: tool_plan([(f"c{number}", "list_directory", {"path": "."})]) if number in (0, 1, 3) else text_plan("Done."))
    told = []

    def script(request, number):
        if number == 1:
            worker.send(type="inject", text=ADVICE, wait=True, id="adv")
            told.append(number)
        return tool_plan([(f"c{number}", "list_directory", {"path": "."})]) if number in (0, 1, 3) else text_plan("Done.")
    api.server.script = script
    worker.turn("List the files")
    worker.turn(ADVICE)
    assert told and len(api.requests) >= 4
    for before, after in zip(api.requests, api.requests[1:]):
        assert after["messages"][:len(before["messages"])] == before["messages"]
        assert after.get("tools") == before.get("tools")
    assert json.dumps(api.requests[2]["messages"]).count("Look at line 3.") == 1
    assert "Look at line 3." in json.dumps(api.requests[-1]["messages"][-3:])


def test_what_the_app_says_while_the_agent_works_is_not_the_users_word(start):
    """Advice is another model's opinion, and "stop trying" must not come with "do not finish yet"."""
    worker, api, _ = start(lambda request, number: text_plan("Done."))

    def told(*texts):
        first = len(api.requests)

        def script(request, number):
            if number == first:
                for text in texts:
                    worker.send(type="inject", text=text, wait=True)
                return tool_plan([(f"c{number}", "list_directory", {"path": "."})])
            return text_plan("Done.")
        api.server.script = script
        worker.turn("List the files")
        return next(message["content"] for message in reversed(api.requests[-1]["messages"]) if message["role"] == "tool")
    for text in (ADVICE, strong_model.GIVE_UP):
        heard = told(text)
        assert text in heard and "not from the user" in heard
        assert "The user interrupted you" not in heard and "Do NOT produce a final answer" not in heard
    assert "the user's own instructions stay in force" in ADVICE
    users = told("Use the other file")
    assert "The user interrupted you" in users and "not from the user" not in users
    both = told("Use the other file", ADVICE)
    assert both.index("The user interrupted you") < both.index("Use the other file") < both.index("not from the user") < both.index("Look at line 3.")


def test_the_agent_may_ask_for_advice_where_the_experiment_is_on(start):
    script = lambda request, number: tool_plan([("c", "ask_stronger_model", {"question": "Why is the lock never freed?"})]) if number == 0 else text_plan("Ok.")  # noqa: E731
    for state, word in (("offered", "asked the user"), ("asking", "comes as a message"), ("no", "without it")):
        worker, api, _ = start(script, strong_help=True, strong_help_model="big")
        worker.send(type="send", text="Go", planning=False)
        asked = []
        events = answering(worker, {"strong_help": lambda payload: asked.append(payload["question"]) or {"state": state}})
        assert asked == ["Why is the lock never freed?"] and word in result_of(events, "ask_stronger_model")
    for options in ({"strong_help": False, "strong_help_model": "big"}, {"strong_help": True, "strong_help_model": ""},
                    {"strong_help": True, "strong_help_model": "big", "strong_help_mode": "button"}):
        worker, api, _ = start(lambda request, number: text_plan("Ok."), **options)
        worker.turn("Hello")
        assert "ask_stronger_model" not in json.dumps(api.requests[0].get("tools"))


def test_a_called_model_keeps_to_the_ceilings(start):
    script = lambda request, number: tool_plan([("c", "call_model", {"model": "Big", "task": TASK})]) if number == 0 else text_plan("Ok.")  # noqa: E731
    over = {"over": "month", "question": "Go over it?", "yes": "Allow", "no": "Do not"}
    cases = [({"ok": True}, None, 1, "scattering"), (over, "Allow", 1, "scattering"), (over, "Do not", 0, "ceiling"), ({"over": "month"}, None, 0, "ceiling")]
    for budget, choice, calls, word in cases:
        worker, _, big = start(script, strong_help=True, strong_help_model="big")
        worker.send(type="send", text="Go", planning=False)
        events = answering(worker, {"model_budget": budget, "question": choice})
        assert len(big.requests) == calls and word in result_of(events, "call_model")
        assert [event["payload"]["options"] for event in events if event["type"] == "question"] == ([["Allow", "Do not"]] if choice else [])
        spent = [event["payload"] for event in events if event["type"] == "model_spent"]
        assert len(spent) == calls
        if calls:
            started = next(event["payload"]["id"] for event in events if event["type"] == "subagent_status")
            assert spent[0] == {"profile": "big", "run": started, "read": 40, "written": 5, "cost": 0.02}


def test_without_the_experiment_a_called_model_is_as_it_was(start):
    worker, _, big = start(lambda request, number: tool_plan([("c", "call_model", {"model": "Big", "task": TASK})]) if number == 0 else text_plan("Ok."))
    events = worker.turn("Go")
    assert len(big.requests) == 1 and not {"model_budget", "model_spent"} & {event["type"] for event in events}
