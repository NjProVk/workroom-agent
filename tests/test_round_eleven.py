"""What the author found on screen on 2026-12-11, behind the page: OpenRouter's choice of company,
hidden MCP servers that can come back, and a subagent's speed and what its model is doing now."""
from __future__ import annotations

import asyncio
import io
import json
import urllib.error
from types import SimpleNamespace

import pytest

from sim_gui.services import providers
from sim_gui.services.settings import PROFILE_KEYS, Settings
from test_qt_bridge import bridge_with_chat, spin_until


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


ENDPOINTS = {"data": {"id": "meta-llama/llama-3.3-70b-instruct", "endpoints": [
    {"provider_name": "DeepInfra", "tag": "deepinfra/turbo", "quantization": "fp8", "context_length": 131072,
     "pricing": {"prompt": "0.0000001", "completion": "0.00000032"}, "uptime_last_30m": 100,
     "throughput_last_30m": {"p50": 88.5}, "latency_last_30m": {"p50": 410}, "supported_parameters": ["tools", "temperature"]},
    {"provider_name": "Groq", "tag": "groq", "quantization": "unknown", "context_length": "131072",
     "pricing": {"prompt": "0", "completion": "0"}, "uptime_last_30m": None, "throughput_last_30m": None,
     "supported_parameters": ["temperature"]},
    {"provider_name": "No tag", "tag": ""},
]}}


def test_openrouter_names_the_companies_of_a_model_with_their_tags_and_prices(monkeypatch):
    asked = []

    def opened(request, timeout):
        asked.append(request)
        return Answer(json.dumps(ENDPOINTS).encode())
    monkeypatch.setattr(providers.KEYED, "open", opened)
    answer = providers.openrouter_endpoints("meta-llama/llama-3.3-70b-instruct:free", "sk-or-1")
    assert asked[0].full_url == "https://openrouter.ai/api/v1/models/meta-llama/llama-3.3-70b-instruct:free/endpoints"
    assert asked[0].get_header("Authorization") == "Bearer sk-or-1"
    assert answer["ok"] and [row["tag"] for row in answer["endpoints"]] == ["deepinfra/turbo", "groq"]
    first, second = answer["endpoints"]
    # Per million tokens, as OpenRouter's pages show prices; speed and latency only with a key. The
    # first token comes in milliseconds and is kept in seconds.
    assert (first["prompt"], first["completion"], first["throughput"], first["latency"], first["tools"]) == (0.1, 0.32, 88.5, 0.41, True)
    assert (second["prompt"], second["context"], second["uptime"], second["throughput"], second["tools"]) == (0, 131072, None, None, False)
    # Without a key the question goes out without one.
    providers.openrouter_endpoints("meta-llama/llama-3.3-70b-instruct")
    assert asked[1].get_header("Authorization") is None


def test_a_wrong_model_name_or_an_unknown_model_is_said_plainly(monkeypatch):
    assert providers.openrouter_endpoints("qwen4-35b-a3b")["error"] == "model"
    assert providers.openrouter_endpoints("../../etc/passwd")["error"] == "model"

    def missing(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)
    monkeypatch.setattr(providers.KEYED, "open", missing)
    assert providers.openrouter_endpoints("someone/nothing") == {"ok": False, "endpoints": [], "error": "unknown"}

    def down(request, timeout):
        raise urllib.error.URLError("timed out")
    monkeypatch.setattr(providers.KEYED, "open", down)
    answer = providers.openrouter_endpoints("someone/nothing", "sk-or-secret")
    assert answer["error"] == "network" and "sk-or-secret" not in json.dumps(answer)


def test_the_saved_key_goes_to_openrouter_only_when_the_saved_address_is_openrouters(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    replies, keys = [], []
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
    monkeypatch.setattr(providers, "openrouter_endpoints", lambda model, key="": keys.append((model, key)) or {"ok": True, "endpoints": []})
    monkeypatch.setattr(bridge.settings, "api_key", lambda: "sk-or-saved")
    try:
        for index, host in enumerate(("http://127.0.0.1:47831/v1", "https://openrouter.ai/api/v1")):
            bridge.settings.values["ollama_host"] = host
            bridge.request(json.dumps({"id": f"e{index}", "method": "openrouter_endpoints", "args": {"model": "meta/llama:free"}}))
            spin_until(app, lambda: any(row["id"] == f"e{index}" for row in replies))
        assert keys == [("meta/llama:free", ""), ("meta/llama:free", "sk-or-saved")]
    finally:
        bridge.close()


def test_openrouter_choices_are_checked_when_saved_and_go_with_a_profile(tmp_path):
    settings = Settings(tmp_path / "data")
    assert (settings.values["openrouter_sort"], settings.values["openrouter_order"], settings.values["openrouter_fallbacks"]) == ("", [], True)
    saved = settings.save({"openrouter_sort": "throughput", "openrouter_order": ["Google-Vertex", "deepinfra/turbo", "google-vertex"],
                           "openrouter_fallbacks": False})
    assert saved["openrouter_order"] == ["google-vertex", "deepinfra/turbo"]
    for wrong in ({"openrouter_sort": "fastest"}, {"openrouter_order": ["groq; rm -rf"]}, {"openrouter_order": "groq"}):
        with pytest.raises(ValueError):
            settings.save(wrong)
    assert {"openrouter_sort", "openrouter_order", "openrouter_fallbacks"} <= set(PROFILE_KEYS)


def test_the_engine_sends_the_choice_as_openrouters_provider_object_and_the_chosen_depth():
    from agent_sim.core.config import build_chat_extra_body, get_settings, openrouter_provider
    settings = get_settings()
    kept = {key: getattr(settings, key) for key in ("api_provider", "ollama_host", "reasoning_effort", "openrouter_sort",
                                                    "openrouter_order", "openrouter_fallbacks")}
    try:
        settings.api_provider, settings.ollama_host = "openrouter", "https://openrouter.ai/api/v1"
        settings.openrouter_sort, settings.openrouter_order, settings.openrouter_fallbacks = "", [], True
        settings.reasoning_effort = "low"
        body = build_chat_extra_body(True, settings.ollama_host)
        # Nothing chosen: OpenRouter's own choice, no provider object. The depth is the chosen one
        # (it used to be "high" whatever Settings said).
        assert "provider" not in body and body["reasoning"] == {"effort": "low"}
        settings.openrouter_order, settings.openrouter_fallbacks, settings.openrouter_sort = ["meta", "google-vertex"], False, "price"
        assert openrouter_provider(settings) == {"order": ["meta", "google-vertex"], "allow_fallbacks": False, "sort": "price"}
        assert build_chat_extra_body(False, settings.ollama_host)["provider"]["order"] == ["meta", "google-vertex"]
        # Fallbacks on: allow_fallbacks is left out (OpenRouter's default is true).
        settings.openrouter_fallbacks = True
        assert openrouter_provider(settings) == {"order": ["meta", "google-vertex"], "sort": "price"}
        # Another server never gets it.
        settings.api_provider = "llamacpp"
        assert "provider" not in build_chat_extra_body(True, "http://127.0.0.1:8080/v1")
    finally:
        for key, value in kept.items():
            setattr(settings, key, value)


def test_a_hidden_server_comes_back_and_one_only_settings_added_goes_for_good(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    replies = []
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
    from sim_gui import bridge as bridge_module
    base = {"md-checker": {"transport": "stdio", "command": "python", "args": ["md.py"]}}
    real = bridge_module.configured_servers
    monkeypatch.setattr(bridge_module, "configured_servers",
                        lambda engine, overrides, bundled=None: real(engine, overrides, base) if bundled is None else real(engine, overrides, bundled))
    from sim_gui.services import settings as settings_module
    real_settings = settings_module.configured_servers
    monkeypatch.setattr(settings_module, "configured_servers", lambda engine, overrides, bundled=None: real_settings(engine, overrides, base))

    def call(action, name, config=None):
        bridge.request(json.dumps({"id": action + name, "method": "mcp_config", "args": {"action": action, "name": name, "config": config}}))
        spin_until(app, lambda: any(row["id"] == action + name for row in replies))  # the catalog is read in the background
        return next(row for row in replies if row["id"] == action + name)["result"]
    try:
        call("save", "mine", {"transport": "stdio", "command": "python", "args": ["mine.py"]})
        assert call("remove", "md-checker")["removed_mcp"] == ["md-checker"]
        # Removed, a server only Settings added leaves nothing behind to restore.
        assert call("remove", "mine")["removed_mcp"] == ["md-checker"]
        assert "mine" not in bridge.settings.values["mcp_overrides"]
        # A leftover from before (a name with nothing to restore) is not offered either.
        bridge.settings.values["mcp_overrides"]["gone"] = None
        assert bridge.settings.catalog()["removed_mcp"] == ["md-checker"]
        assert call("restore", "md-checker")["removed_mcp"] == []
    finally:
        bridge.close()


def test_a_subagent_reports_what_its_model_does_now_and_how_fast_it_wrote():
    from sim_gui.engine.subagents import observer_class
    sent = []
    Observer = observer_class(lambda kind, payload: sent.append(payload["event"]), SimpleNamespace(capture=lambda payload: payload))
    observer = Observer("w1", 131072)

    def telemetry():
        return [event["payload"] for event in sent if event["type"] == "telemetry"][-1]

    async def run():
        await observer.on_chat_model_start({}, [], run_id="r1")
        assert telemetry()["live"] == "waiting" and telemetry()["live_tokens"] == 0
        for piece in ["Пишу", " отчёт", " по", " файлам", " проекта"]:
            await observer.on_llm_new_token(piece, run_id="r1", chunk=None)
        observer.report(True)
        assert telemetry()["live"] == "writing" and telemetry()["live_tokens"] == 5
        observer.calls["r1"]["first"] -= 2.0  # as if the pieces came over two seconds
        observer.report(True)
        assert 2.0 <= telemetry()["live_speed"] <= 2.6
        message = SimpleNamespace(content="Пишу отчёт по файлам проекта", usage_metadata={"input_tokens": 900, "output_tokens": 120},
                                  response_metadata={"timings": {"predicted_per_second": 96.4}})
        await observer.on_llm_end(SimpleNamespace(generations=[[SimpleNamespace(message=message)]]), run_id="r1")
        done = telemetry()
        # The call is over: nothing live, the server's own speed, its tokens counted.
        assert (done["live"], done["speed"], done["written"]) == ("", 96.4, 120)
        # A call that failed leaves no live state behind.
        await observer.on_chat_model_start({}, [], run_id="r2")
        await observer.on_llm_error(RuntimeError("down"), run_id="r2")
        assert telemetry()["live"] == ""
    asyncio.run(run())
