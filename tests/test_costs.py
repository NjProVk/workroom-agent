"""What a chat on OpenRouter costs: each call's price, cache writes and provider read from its
stream; the turn's sum in the answer, with the provider's precision; costs in the statistics."""
from __future__ import annotations

import io
import json
import time

from sim_gui.engine import model_gate
from sim_gui.services import providers, stats
from sim_gui.services.store import apply_event
from test_qt_bridge import bridge_with_chat, spin_until


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_each_call_says_its_price_what_went_into_the_cache_and_who_served_it():
    chunk = {"id": "gen-1", "provider": "Google", "model": "meta/muse-ember-1.1:free", "choices": [],
             "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "cost": 0.0012,
                       "prompt_tokens_details": {"cached_tokens": 800, "cache_write_tokens": 150}}}
    usage = model_gate.usage_of(chunk)
    assert usage == {"prompt": 1000, "completion": 50, "cached": 800, "fresh": 200,
                     "cost": 0.0012, "cache_write": 150, "provider": "Google"}
    # A server that says none of it: only the tokens, as before.
    plain = model_gate.usage_of({"usage": {"prompt_tokens": 10, "completion_tokens": 2}})
    assert set(plain) == {"prompt", "completion", "cached", "fresh"}


def test_the_list_of_companies_has_the_prices_of_the_cache(monkeypatch):
    listed = {"data": {"endpoints": [{"provider_name": "Amazon Bedrock", "tag": "amazon-bedrock", "quantization": "unknown",
                                      "pricing": {"prompt": "0.000003", "completion": "0.000015", "input_cache_read": "0.0000003",
                                                  "input_cache_write": "0.00000375"}},
                                     {"provider_name": "SiliconFlow", "tag": "siliconflow/fp8", "quantization": "fp8",
                                      "pricing": {"prompt": "0.00000027", "completion": "0.000001"}}]}}
    monkeypatch.setattr(providers.KEYED, "open", lambda request, timeout: Answer(json.dumps(listed).encode()))
    first, second = providers.openrouter_endpoints("anthropic/claude-sonnet-4.5")["endpoints"]
    assert (first["prompt"], first["completion"], first["cache_read"], first["cache_write"]) == (3.0, 15.0, 0.3, 3.75)
    assert (second["cache_read"], second["cache_write"], second["quantization"]) == (None, None, "fp8")


def test_a_turn_sums_its_calls_and_a_late_call_joins_the_last_answer(monkeypatch):
    from sim_gui.engine import worker as worker_module
    sent = []
    monkeypatch.setattr(worker_module, "emit", lambda kind, payload=None: sent.append((kind, payload)))
    engine = worker_module.Worker()
    engine.meter = object()  # a turn runs
    for cost in (0.001, 0.0025, None, "free", -1):
        engine.add_cost(cost)
    assert engine.turn_cost == {"usd": 0.0035, "calls": 2}
    assert sent[-1] == ("telemetry", {"cost_turn": 0.0035})
    engine.meter = None  # the turn is over: a subagent still at work
    engine.add_cost(0.0004)
    assert sent[-1] == ("extra_cost", {"usd": 0.0004})


def test_the_answer_keeps_its_price_provider_and_precision(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    asked = []
    listed = {"ok": True, "endpoints": [{"tag": "google-vertex", "name": "Google", "quantization": "fp8", "prompt": 0.1, "completion": 0.4}]}
    monkeypatch.setattr(providers, "openrouter_endpoints", lambda model, key="": asked.append(model) or listed)
    try:
        # The engine names the model short; the chat asked for it by its full id.
        session["stats"]["model"] = "muse-ember-1.1:free"
        session.setdefault("options", {})["model"] = "meta/muse-ember-1.1:free"
        apply_event(session, {"type": "content", "payload": "Привет"})
        bridge.receive(sid, {"type": "turn_usage", "payload": {"read": 30000, "written": 44, "calls": 1, "exact": True,
                                                               "cost": 0.0031, "provider": "Google"}})
        answer = session["messages"][-1]
        assert answer["usage"]["cost"] == 0.0031 and answer["usage"]["provider"] == "Google"
        spin_until(app, lambda: answer["usage"].get("quantization") == "fp8")
        assert asked == ["meta/muse-ember-1.1:free"] and answer["model_id"] == "meta/muse-ember-1.1:free"
        assert answer["model"] == "muse-ember-1.1:free"
        # A subagent's call after the turn: its price joins the answer.
        bridge.receive(sid, {"type": "extra_cost", "payload": {"usd": 0.0009}})
        assert answer["usage"]["cost"] == 0.004
        # A free model's answer keeps its price of nothing.
        apply_event(session, {"type": "content", "payload": "Ещё"})
        bridge.receive(sid, {"type": "turn_usage", "payload": {"read": 10, "written": 2, "calls": 1, "exact": True, "cost": 0}})
        assert session["messages"][-1]["usage"]["cost"] == 0
    finally:
        bridge.close()


def test_the_statistics_count_what_openrouter_charged():
    from sim_gui.services.store import now as stamp
    now = stamp()  # as the app writes it: UTC with its offset (a local time without one read as UTC moved late evenings a day on)
    sessions = [{"id": "a", "title": "Чат", "messages": [
        {"role": "assistant", "at": now, "elapsed": 3, "model": "anthropic/claude", "usage": {"read": 100, "written": 10, "calls": 1, "cost": 0.02}},
        {"role": "assistant", "at": now, "elapsed": 2, "model": "anthropic/claude", "usage": {"read": 50, "written": 5, "calls": 1, "cost": 0.01}},
        {"role": "assistant", "at": now, "elapsed": 1, "model": "local", "usage": {"read": 40, "written": 4, "calls": 1}}]}]
    data = stats.compute(sessions)
    assert data["total"]["cost"] == 0.03 and data["total"]["priced"] == 2
    assert sum(day["cost"] for day in data["by_day"]) == 0.03
    by_model = {row["model"]: row["cost"] for row in data["by_model"]}
    assert by_model == {"anthropic/claude": 0.03, "local": 0}
    assert data["chats"][0]["cost"] == 0.03
