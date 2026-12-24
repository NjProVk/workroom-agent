"""OpenRouter handing a chat over to another company in the middle of it: the cache stays with the first
one, and the chat says so, with the reason when there is one (the first company answered 429)."""
import json

import pytest

from sim_gui.engine import model_gate
from sim_gui.engine import worker as worker_module


def chunk(**fields):
    return b"data: " + json.dumps(fields).encode() + b"\n\n"


USAGE = {"prompt_tokens": 9000, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 0}}


def observed(monkeypatch, *events):
    told = []
    monkeypatch.setattr(model_gate.USAGE, "listener", lambda url, usage: told.append(usage))
    state = model_gate.StreamState("https://openrouter.ai/api/v1/chat/completions", {"cause": ""})
    for event in (*events, b"data: [DONE]\n\n"):
        state.observe(event)
    return told


def test_the_companies_that_refused_come_with_the_call(monkeypatch):
    routed = {"attempt": 2, "attempts": [{"provider": "Morph", "model": "x", "status": 429}, {"provider": "Relace", "model": "x", "status": 200}]}
    refused = [{"provider": "Morph", "status": 429}]
    # In the piece with the usage, or in one of its own after it.
    assert observed(monkeypatch, chunk(provider="Relace", choices=[], usage=USAGE, openrouter_metadata=routed))[0]["refused"] == refused
    assert observed(monkeypatch, chunk(provider="Relace", choices=[], usage=USAGE), chunk(choices=[], openrouter_metadata=routed))[0]["refused"] == refused
    assert "refused" not in observed(monkeypatch, chunk(provider="Morph", choices=[], usage=USAGE, openrouter_metadata={
        "attempt": 1, "attempts": [{"provider": "Morph", "model": "x", "status": 200}]}))[0]
    assert "refused" not in observed(monkeypatch, chunk(provider="Morph", choices=[], usage=USAGE, openrouter_metadata="odd"))[0]


def test_only_openrouter_is_asked_who_refused():
    httpx = pytest.importorskip("httpx")
    for address, asked in (("https://openrouter.ai/api/v1/chat/completions", "enabled"), ("https://api.openai.com/v1/chat/completions", None),
                           ("http://127.0.0.1:8080/v1/chat/completions", None), ("https://openrouter.ai.example.com/v1/chat/completions", None)):
        request = httpx.Request("POST", address, json={})
        model_gate.ask_route(request)
        assert request.headers.get("X-OpenRouter-Metadata") == asked


def test_requests_to_openrouter_say_which_app_they_come_from():
    """Every request of the engine to OpenRouter (the chat's model, a summary, a subagent, another model
    there) names the app, so OpenRouter counts it as Workroom Agent; other servers hear nothing of it,
    and with the switch off nobody does. A referer the request set itself stays."""
    httpx = pytest.importorskip("httpx")
    httpx2 = pytest.importorskip("httpx2")
    originals = {module: (module.Client.send, module.AsyncClient.send) for module in (httpx, httpx2)}
    model_gate.install()
    seen = []
    try:
        for on in (True, False):
            model_gate.set_attribution(on)
            for library in (httpx, httpx2):
                transport = library.MockTransport(lambda request: seen.append(request) or library.Response(200, json={}))
                with library.Client(transport=transport) as client:
                    client.post("https://openrouter.ai/api/v1/chat/completions", json={})
                    client.post("https://api.openai.com/v1/chat/completions", json={})
                    client.post("https://openrouter.ai/api/v1/chat/completions", json={}, headers={"HTTP-Referer": "https://mine.example"})
    finally:
        model_gate.set_attribution(True)
        for module, (sync, asynchronous) in originals.items():
            module.Client.send, module.AsyncClient.send = sync, asynchronous
    told = [(request.url.host, request.headers.get("HTTP-Referer"), request.headers.get("X-OpenRouter-Title"),
             request.headers.get("X-OpenRouter-Categories")) for request in seen]
    app = ("openrouter.ai", "https://github.com/NjProVk/workroom-agent", "Workroom Agent", "personal-agent")
    own = ("openrouter.ai", "https://mine.example", "Workroom Agent", "personal-agent")
    assert told[:6] == [app, ("api.openai.com", None, None, None), own] * 2
    assert told[6:] == [("openrouter.ai", None, None, None), ("api.openai.com", None, None, None),
                        ("openrouter.ai", "https://mine.example", None, None)] * 2


@pytest.fixture
def worker(monkeypatch):
    events = []
    monkeypatch.setattr(worker_module, "emit", lambda kind, payload=None: events.append((kind, payload)))
    instance = worker_module.Worker()
    instance.events = events
    return instance


def call(worker, provider, cached, fresh, **more):
    worker.on_usage({"prompt": cached + fresh, "completion": 10, "cached": cached, "fresh": fresh, "cause": "", "provider": provider, **more})


def notices(worker):
    return [payload for kind, payload in worker.events if kind == "notice"]


def test_a_lost_cache_is_put_down_to_the_new_company(worker):
    call(worker, "Morph", 0, 50_000)
    call(worker, "Morph", 50_000, 500)
    assert not notices(worker)
    call(worker, "Relace", 0, 51_000, refused=[{"provider": "Morph", "status": 429}])
    assert worker.turn_cache[-1]["cause"] == "provider"
    assert notices(worker) == [{"key": "providerSwitched429", "before": True, "params": {"from": "Morph", "to": "Relace", "status": 429, "tokens": 50_510}}]
    assert worker.turn_switches == [{"from": "Morph", "to": "Relace", "status": 429, "lost": 50_510}]


def test_another_failure_and_no_failure_have_words_of_their_own(worker):
    call(worker, "Morph", 0, 50_000)
    call(worker, "Relace", 0, 51_000, refused=[{"provider": "Morph", "status": 502}])
    call(worker, "Novita", 0, 52_000)
    assert [(row["key"], row["params"]["status"]) for row in notices(worker)] == [("providerSwitchedError", 502), ("providerSwitched", 0)]


def test_a_chat_thrown_back_and_forth_is_told_once_a_turn(worker):
    for provider in ("Morph", "Relace", "Morph", "Relace", "Morph"):
        call(worker, provider, 0, 50_000)
    assert len(notices(worker)) == 2 and len(worker.turn_switches) == 4


def test_a_cache_lost_after_refusals_or_in_a_cloud_is_put_down_to_that(worker):
    """The same company refused four times with 429 and then answered without its cache. "Another chat, a subagent or a
    restart took it" was not true of it, nor is it of any cloud."""
    worker.provider = "openrouter"
    call(worker, "Pareto", 0, 50_000)
    call(worker, "Pareto", 50_000, 500)
    refusal = {"key": "modelRetryLimit", "detail": "429", "params": {}, "group": "model-retry"}
    for _ in range(4):
        worker.event("notice", refusal)
    call(worker, "Pareto", 0, 51_000)
    assert worker.turn_cache[-1]["cause"] == "refused"
    call(worker, "Pareto", 51_000, 600)
    call(worker, "Pareto", 0, 52_000)
    assert worker.turn_cache[-1]["cause"] == "cloud"
    worker.event("subagent_event", {"id": "w1", "event": {"type": "notice", "payload": refusal}})  # a subagent's is not the chat's
    call(worker, "Pareto", 0, 53_000)
    assert worker.turn_cache[-1]["cause"] == "cloud"
    worker.provider = "llamacpp"  # one's own server: there another chat does take the place
    call(worker, "", 0, 54_000)
    assert worker.turn_cache[-1]["cause"] == ""
    worker.event("notice", refusal)
    call(worker, "", 54_000, 300, cause="tools")
    call(worker, "", 0, 55_000, cause="tools")
    assert worker.turn_cache[-1]["cause"] == "tools"  # what the app itself changed comes first


def test_a_switch_that_lost_nothing_or_followed_another_model_is_no_news(worker):
    call(worker, "Morph", 0, 50_000)
    call(worker, "Relace", 50_000, 600)  # it had the chat too
    assert not notices(worker) and worker.turn_cache[-1]["cause"] == ""
    call(worker, "OpenAI", 0, 50_000, cause="model")
    assert not notices(worker) and worker.turn_cache[-1]["cause"] == "model"


def test_the_line_stands_over_the_answer_it_is_about_not_in_its_middle():
    from sim_gui.bridge import Bridge
    from sim_gui.services.store import apply_event
    session = {"messages": [], "status": "running"}
    apply_event(session, {"type": "thinking", "payload": "Hm."})
    apply_event(session, {"type": "content", "payload": "This is "})
    state = Bridge.tail_delta(session, None)[1]
    apply_event(session, {"type": "notice", "payload": {"key": "providerSwitched", "before": True, "params": {"from": "Morph", "to": "Relace"}}})
    apply_event(session, {"type": "content", "payload": "the answer."})
    blocks = session["messages"][-1]["blocks"]
    assert [block["type"] for block in blocks] == ["thinking", "notice", "content"] and blocks[-1]["text"] == "This is the answer."
    # The page is sent both places that changed.
    assert [index for index, _block in Bridge.tail_delta(session, state)[0]["blocks"]] == [1, 2]


def test_a_subagents_calls_add_up_to_its_own_price(worker):
    """What OpenRouter charged for a subagent's calls is its own sum in its row (the turn's sum keeps them
    too); the main agent's calls are not in it, and a subagent continued later adds to what it had."""
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    from sim_gui.services.store import apply_event
    token = CURRENT_SUBAGENT.set({"id": "sub1"})
    try:
        for cost in (0.01, 0.02):
            call(worker, "Relace", 0, 1000, cost=cost)
    finally:
        CURRENT_SUBAGENT.reset(token)
    call(worker, "Relace", 0, 1000, cost=0.5)
    told = [payload for kind, payload in worker.events if kind == "subagent_event" and "cost_add" in payload["event"]["payload"]]
    assert [(row["id"], row["event"]) for row in told] == [("sub1", {"type": "telemetry", "payload": {"cost_add": 0.01}}),
                                                          ("sub1", {"type": "telemetry", "payload": {"cost_add": 0.02}})]
    agent = {"stats": {"cost_usd": 0.1}, "messages": [], "status": "running"}
    for row in told:
        apply_event(agent, row["event"])
    assert agent["stats"]["cost_usd"] == pytest.approx(0.13) and "cost_add" not in agent["stats"]
