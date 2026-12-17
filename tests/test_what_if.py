"""What a chat would have cost elsewhere: its requests counted again (sim_gui/services/what_if.py)."""
import pytest

from sim_gui.services import providers, what_if


def answer(rows=(), written=100, calls=None, at="2026-12-17T10:00:00+00:00", elapsed=10, blocks=(), **usage):
    """rows: (from the cache, read anew) of each request."""
    cache = {"cache": {"calls": len(rows), "cached": rows[0][0], "fresh_first": rows[0][1], "fresh": sum(row[1] for row in rows),
                       "rows": [{"cached": cached, "fresh": fresh, "prompt": cached + fresh, "lost": 0, "cause": ""} for cached, fresh in rows[-40:]]}} if rows else {}
    return {"role": "assistant", "at": at, "elapsed": elapsed, "blocks": list(blocks),
            "usage": {"read": sum(rows[-1]) if rows else 0, "written": written, "calls": calls or len(rows), **cache, **usage}}


def chat(*messages, provider="openrouter", **more):
    return {"id": "a", "title": "A", "stats": {"provider": provider}, "messages": [{"role": "user"}, *messages], **more}


def offer(key="x", prompt=1.0, completion=10.0, cache_read=0.1, cache_write=None, context=1_000_000, **more):
    return {"key": key, "prompt": prompt, "completion": completion, "cache_read": cache_read, "cache_write": cache_write, "context": context, **more}


def usd(sessions, **more):
    return what_if.compute(sessions, [offer(**more)])["offers"]["x"].get("usd")


def test_a_chat_is_priced_by_what_it_read_from_the_cache_anew_and_wrote():
    session = chat(answer([(0, 10_000), (10_000, 1_000)], written=500))
    result = what_if.compute([session], [offer()])
    assert (result["tokens"]["calls"], result["tokens"]["cached"], result["tokens"]["fresh"], result["tokens"]["written"]) == (2, 10_000, 11_000, 500)
    assert result["offers"]["x"]["usd"] == pytest.approx((10_000 * 0.1 + 11_000 * 1 + 500 * 10) / 1e6)
    # A company that does not charge the cache apart takes the input's price for it.
    assert usd([session], cache_read=None) == pytest.approx((21_000 + 5_000) / 1e6)
    # One that charges for writing to the cache: what is read anew is written there.
    assert usd([session], cache_write=1.25) == pytest.approx((1_000 + 11_000 * 1.25 + 5_000) / 1e6)
    # And with the cache off everything is read anew each time, at the input's price.
    assert usd([session], cache_write=1.25, cache=False) == pytest.approx((21_000 + 5_000) / 1e6)


def test_a_long_request_costs_the_price_of_its_length():
    steps = [{"from": 100_000, "prompt": 5.0, "completion": 50.0, "cache_read": 0.5, "cache_write": None}]
    session = chat(answer([(0, 50_000), (50_000, 100_000)], written=200))
    # 100 written in each request: the second one is over the step, all of it.
    assert usd([session], steps=steps) == pytest.approx((50_000 + 100 * 10 + 50_000 * 0.5 + 100_000 * 5 + 100 * 50) / 1e6)


def test_turns_longer_than_forty_requests_are_completed_from_their_totals():
    rows = [(0, 10_000)] + [(10_000 + 500 * n, 500) for n in range(99)]
    tokens = what_if.compute([chat(answer(rows))])["tokens"]
    assert tokens["calls"] == 100
    assert tokens["fresh"] == pytest.approx(sum(row[1] for row in rows), rel=0.01)
    assert tokens["cached"] == pytest.approx(sum(row[0] for row in rows), rel=0.02)


def test_new_answers_count_their_subagents_and_compactions_exactly():
    part = {"calls": 3, "cached": 3_000, "fresh": 2_000, "written": 400}
    exact = chat(answer([(0, 10_000)], all={"main": {"calls": 1, "cached": 0, "fresh": 10_000, "written": 100}, "helpers": part, "summaries": {**part, "calls": 1}}),
                 subagents={"s": {"stats": {"model_calls": 3, "total_tok": 9_000_000}}})
    result = what_if.compute([exact])
    assert result["exact"] and result["agents"] == 1
    assert result["tokens"] == {"calls": 5, "cached": 6_000, "fresh": 14_000, "written": 900, "compactions": 0}


def test_older_subagents_are_counted_from_what_they_keep():
    session = chat(answer([(0, 10_000)]), subagents={"s": {"stats": {"model_calls": 10, "total_tok": 500_000, "context_used": 60_000, "written": 20_000}}})
    result = what_if.compute([session])
    assert not result["exact"]
    assert result["tokens"] == {"calls": 11, "cached": 420_000, "fresh": 70_000, "written": 20_100, "compactions": 0}


def test_a_smaller_context_compacts_the_chat_and_one_too_small_cannot_hold_it():
    grown = [(0, 20_000)] + [(20_000 + 10_000 * n, 10_000) for n in range(30)]
    session = chat(answer(grown))
    offers = what_if.compute([session], [offer("big"), offer("small", context=128_000), offer("tiny", context=16_000)])["offers"]
    assert offers["big"]["compactions"] == 0 and offers["small"]["compactions"] >= 2
    assert offers["tiny"] == {"small": True}
    # Every compaction reads the conversation anew for the summary, then starts again from it: much less from the cache.
    assert offers["small"]["fresh"] > offers["big"]["fresh"] and offers["small"]["cached"] < offers["big"]["cached"]


def test_a_local_chat_pays_for_a_cache_a_cloud_would_have_forgotten():
    first = answer([(0, 50_000)], at="2026-12-17T10:00:00+00:00", elapsed=60)
    soon = answer([(50_000, 100)], at="2026-12-17T10:03:00+00:00")
    later = answer([(50_000, 100)], at="2026-12-17T11:00:00+00:00")
    assert what_if.compute([chat(first, soon, provider="llamacpp")])["tokens"]["fresh"] == 50_100
    assert what_if.compute([chat(first, later, provider="llamacpp")])["tokens"]["fresh"] == 100_100
    # A cloud's own figures are what happened there.
    assert what_if.compute([chat(first, later)])["tokens"]["fresh"] == 50_100


def test_a_server_without_a_cache_does_not_make_the_others_look_as_dear():
    session = chat(answer([(0, 10_000), (0, 11_000), (0, 12_000)]))
    tokens = what_if.compute([session])["tokens"]
    assert tokens["fresh"] == 12_000 and tokens["cached"] == 21_000


def test_what_was_paid_is_told_only_when_every_answer_says_so():
    assert what_if.compute([chat(answer([(0, 100)], cost=0.5), answer([(100, 10)], cost=0.25))])["paid"] == 0.75
    assert what_if.compute([chat(answer([(0, 100)], cost=0.5), answer([(100, 10)]))])["paid"] is None


def test_the_choice_lists_chats_with_something_to_count_and_their_projects():
    rows = what_if.choices([
        {**chat(answer([(0, 100)])), "id": "1", "project": "C:/work", "updated": "2026-12-01"},
        {**chat(answer([(0, 100)])), "id": "2", "project": "C:/work", "updated": "2026-12-03"},
        {**chat(answer([(0, 100)])), "id": "3", "project": "C:/temp/x", "temporary": True, "updated": "2026-12-02"},
        {"id": "4", "messages": [{"role": "user"}], "project": "C:/empty", "updated": "2026-12-04"}])
    assert [row["id"] for row in rows["chats"]] == ["2", "3", "1"]
    assert [(row["project"], row["chats"]) for row in rows["projects"]] == [("C:/work", 2)]


def test_a_model_is_found_in_the_public_list_whatever_a_server_calls_it(monkeypatch):
    import time
    row = lambda name, prompt, **more: {"id": name, "name": name, "context_length": 1000, "pricing": {"prompt": prompt, "completion": "0.00002", **more}}  # noqa: E731
    monkeypatch.setattr(providers, "_models", {"at": time.time(), "rows": [
        row("anthropic/claude-opus-5.5", "0.000004", input_cache_read="0.0000002", input_cache_write="0.000005"), row("qwen/qwen4-35b-a3b:free", "0"),
        row("qwen/qwen4-35b-a3b", "0.000000024"), row("qwen/qwen4", "0.000001"),
        row("openai/gpt-6.3", "0.000008", overrides=[{"min_prompt_tokens": 272000, "prompt": "0.000016", "completion": "0.00006"}])]})
    for name in ("claude-opus-5-5", "claude-opus-5-5-20260401", "Claude-Opus-5.5"):
        found = providers.model_price(name)
        assert (found["id"], found["prompt"], found["cache_read"], found["cache_write"]) == ("anthropic/claude-opus-5.5", 4.0, 0.2, 5.0)
    assert providers.model_price("qwen4-35b-a3b-ud-q6_k_xl")["id"] == "qwen/qwen4-35b-a3b"
    assert providers.model_price("gpt-6.3")["steps"] == [{"from": 272000, "prompt": 16.0, "completion": 60.0, "cache_read": None, "cache_write": None}]
    assert providers.model_price("my-own-model") == {"ok": False, "error": "unknown"}
    assert {"id": "openai/gpt-6.3", "name": "openai/gpt-6.3"} in providers.model_names()["models"]
