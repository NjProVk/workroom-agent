"""Clouds other than OpenRouter as the chat's own server: the key arrives, the request has only fields
they know, a field a model refuses is left out, and OpenRouter's companies follow the chosen model."""
from __future__ import annotations

import json

import httpx
import pytest

from agent_sim.core import config, server_probe
from agent_sim.core.chat_client import ChatOpenAI
from sim_gui.services import external_models
from sim_gui.services.settings import Settings

CLOUDS = ["https://api.openai.com/v1", "https://api.deepseek.com/v1", "https://api.deepseek.com", "https://api.groq.com/openai/v1",
          "https://api.mistral.ai/v1", "https://api.x.ai/v1", "https://api.together.xyz/v1", "https://api.fireworks.ai/inference/v1",
          "https://llm.example.com/v1", "https://generativelanguage.googleapis.com/v1beta/openai"]
LLAMA_ONLY = {"top_k", "min_p", "repetition_penalty", "chat_template_kwargs", "reasoning", "reasoning_format"}


@pytest.fixture(autouse=True)
def nothing_refused_yet(monkeypatch):
    from agent_sim.core import chat_client
    monkeypatch.setattr(chat_client, "_REFUSED", {})


def use(monkeypatch, **values):
    settings = config.Settings(**{"api_provider": "auto", "api_key": "sk-mine", **values})
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr(server_probe, "cached_provider", lambda *args, **kwargs: "")
    return settings


@pytest.mark.parametrize("host", CLOUDS)
def test_a_cloud_gets_the_key_and_no_llama_fields(monkeypatch, host):
    use(monkeypatch, ollama_host=host, reasoning_effort="high")
    assert config.get_api_provider() == "openai"
    assert config.llm_api_key() == "sk-mine"
    assert not LLAMA_ONLY & config.build_chat_extra_body(False).keys()
    thinking = config.build_chat_extra_body(True)
    assert not LLAMA_ONLY & thinking.keys() and thinking["reasoning_effort"] == "high"


@pytest.mark.parametrize("host,base", [
    ("https://api.deepseek.com", "https://api.deepseek.com/v1"), ("http://127.0.0.1:8080/v1/", "http://127.0.0.1:8080/v1"),
    ("http://localhost:11434", "http://localhost:11434/v1"),
    ("https://generativelanguage.googleapis.com/v1beta/openai/", "https://generativelanguage.googleapis.com/v1beta/openai"),
    ("https://api.z.ai/api/paas/v4", "https://api.z.ai/api/paas/v4")])
def test_an_address_with_its_own_version_stays_as_it_is(monkeypatch, host, base):
    from sim_gui.services import providers
    use(monkeypatch, ollama_host=host)
    assert config.llm_base_url() == base
    assert external_models.chat_base(host) == base
    assert providers.models_url(host) == base + "/models"


@pytest.mark.parametrize("host", ["http://localhost:8080/v1", "http://192.168.1.20:8000/v1", "http://mybox:8080/v1",
                                  "http://box.local:1234/v1", "http://100.80.1.2:8080/v1"])
def test_a_server_at_home_keeps_the_llama_dialect(monkeypatch, host):
    use(monkeypatch, ollama_host=host)
    assert config.get_api_provider() == "llamacpp"
    assert "chat_template_kwargs" in config.build_chat_extra_body(False)


def test_a_llama_server_elsewhere_is_told_by_its_model_list():
    assert server_probe.dialect_of({"data": [{"id": "q", "owned_by": "llamacpp"}]}) == "llamacpp"
    assert server_probe.dialect_of({"data": [{"id": "q", "owned_by": "vllm"}]}) == "llamacpp"
    assert server_probe.dialect_of({"data": [{"id": "q", "owned_by": "strata"}]}) == "strata"
    assert server_probe.dialect_of({"data": [{"id": "gpt", "owned_by": "openai"}]}) == ""


def test_a_local_server_with_a_key_of_its_own_gets_it(monkeypatch):
    settings = use(monkeypatch, ollama_host="http://127.0.0.1:8080/v1")
    assert config.llm_api_key() == "sk-no-key-required"  # config.ini's key may be another server's
    settings.api_key_host = "http://127.0.0.1:8080/v1"
    assert config.llm_api_key() == "sk-mine"


def answer(text="OK"):
    return httpx.Response(200, json={"id": "1", "model": "m", "object": "chat.completion", "created": 1, "choices": [
        {"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]})


@pytest.mark.parametrize("status,error", [
    (400, {"error": {"message": "Unsupported value: 'temperature' does not support 0.6 with this model.",
                     "param": "temperature", "code": "unsupported_value"}}),
    (422, {"detail": [{"type": "extra_forbidden", "loc": ["body", "temperature"], "msg": "Extra inputs are not permitted"}]}),
    (400, {"error": "Argument not supported on this model: temperature"})])
def test_a_field_the_model_refuses_is_left_out_and_not_sent_again(status, error):
    seen = []

    def reply(request):
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(status, json=error) if "temperature" in body else answer()

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        model = ChatOpenAI(model="m", base_url="https://api.openai.com/v1", api_key="k", temperature=0.6, http_client=client)
        assert model.invoke("hi").content == "OK"
        assert model.invoke("again").content == "OK"
    assert ["temperature" in body for body in seen] == [True, False, False]


def test_another_refusal_is_not_hidden():
    calls = []

    def reply(request):
        calls.append(1)
        return httpx.Response(400, json={"error": {"message": "The model `m` does not exist", "code": "model_not_found"}})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        model = ChatOpenAI(model="m", base_url="https://api.openai.com/v1", api_key="k", temperature=0.6, http_client=client)
        with pytest.raises(Exception, match="does not exist"):
            model.invoke("hi")
    assert len(calls) == 1


def test_the_check_of_another_model_asks_for_tokens_the_way_the_model_takes(monkeypatch):
    seen = []

    def post(url, json=None, **kwargs):
        seen.append(json)
        if "max_tokens" in json:
            return httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'max_tokens' is not supported with this "
                                                                  "model. Use 'max_completion_tokens' instead.", "param": "max_tokens"}})
        return answer()

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: httpx.Response(200, json={"data": [{"id": "gpt"}]}))
    result = external_models.test({"host": "https://api.openai.com/v1", "api_provider": "openai", "model": "gpt"}, "k")
    assert result["ok"] and result["reply"] == "OK"
    assert seen[-1].get("max_completion_tokens") and "max_tokens" not in seen[-1]


def test_a_stored_key_stays_with_its_server(tmp_path):
    settings = Settings(tmp_path)
    settings.save({"ollama_host": "https://openrouter.ai/api/v1", "api_key": "sk-or"})
    assert settings.api_key() == "sk-or" and settings.public()["has_api_key"]
    settings.save({"ollama_host": "https://api.openai.com/v1"})
    assert settings.api_key() == "" and not settings.public()["has_api_key"]
    settings.save({"ollama_host": "https://openrouter.ai/api/v1"})  # back: the key is still there
    assert Settings(tmp_path).api_key() == "sk-or"
    settings.save({"ollama_host": "http://127.0.0.1:8080/v1", "api_key": "local"})
    settings.save({"ollama_host": "http://localhost:9090/v1"})  # another port may be another's program: the key is offered, not sent
    assert settings.api_key() == "" and settings.public()["key_offer"]["host"] == "http://127.0.0.1:8080/v1"


def test_the_engines_own_key_stays_with_the_engines_own_server(tmp_path, monkeypatch):
    from sim_gui.services import settings as module
    ini = "[agent_sim]\nollama_host = https://openrouter.ai/api/v1\napi_key = sk-ini\n"
    assert module.engine_key(ini, "https://openrouter.ai/api/v1") == "sk-ini"
    assert module.engine_key(ini, "https://api.openai.com/v1") == ""
    assert module.engine_key("[agent_sim]\nmodel = x\n", "http://localhost:11434") == ""


KNOWN = "[agent_sim]\nollama_host = http://127.0.0.1:1/v1\napi_key = K\nmodel = m\n"


@pytest.mark.parametrize("written", [
    KNOWN.encode(), KNOWN.encode("utf-8-sig"), KNOWN.encode("utf-16"), KNOWN.partition("\n")[2].encode(),
    KNOWN.replace("http://", "").encode(), KNOWN.replace("/v1", "/v1 ; mine").encode()])
def test_the_window_reads_the_consoles_file_as_the_console_does(tmp_path, monkeypatch, written):
    """Its connection and its key: a file without [agent_sim], or saved by Notepad, kept the window from opening."""
    from sim_gui.services import settings as module
    for key in module.ENGINE_KEYS:
        monkeypatch.delenv("AGENT_SIM_" + key.upper(), raising=False)
    (tmp_path / "config.ini").write_bytes(written)
    assert module.engine_defaults(tmp_path) == {"ollama_host": "http://127.0.0.1:1/v1", "model": "m"}
    assert module.engine_key(module.console_text(tmp_path / "config.ini"), "http://127.0.0.1:1/v1") == "K"


@pytest.mark.parametrize("wrong", [b"[agent_sim]\nmodel = m\nmodel = n\n", b"just words\n", b"[agent-sim]\nmodel = m\n", b"\xff\xfe\x00", b"\x98\x98 = \x98\n", b""])
def test_the_window_opens_whatever_stands_in_the_consoles_file(tmp_path, monkeypatch, wrong):
    from sim_gui.services import settings as module
    for key in module.ENGINE_KEYS:
        monkeypatch.delenv("AGENT_SIM_" + key.upper(), raising=False)
    (tmp_path / "config.ini").write_bytes(wrong)
    assert module.engine_defaults(tmp_path) == {} and module.engine_key(module.console_text(tmp_path / "config.ini"), "http://127.0.0.1:1/v1") == ""


def test_a_key_saved_before_belongs_to_the_server_in_use(tmp_path):
    settings = Settings(tmp_path)
    settings.save({"ollama_host": "https://openrouter.ai/api/v1", "api_key": "sk-or"})
    path = next(tmp_path.glob("settings.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("key_host")
    path.write_text(json.dumps(data), encoding="utf-8")
    again = Settings(tmp_path)
    assert again.api_key() == "sk-or"
    again.save({"ollama_host": "https://api.openai.com/v1"})
    assert again.api_key() == ""


def test_openrouters_companies_go_with_the_model_they_were_chosen_for():
    row = {"id": "a", "host": "https://openrouter.ai/api/v1", "model": "z/glm", "api_provider": "openrouter",
           "openrouter_order": ["z-ai"], "openrouter_fallbacks": False, "openrouter_sort": "price"}
    chosen = external_models.as_chat_model(row)
    assert chosen["model"] == "z/glm" and chosen["openrouter_order"] == ["z-ai"]
    assert chosen["openrouter_fallbacks"] is False and chosen["openrouter_sort"] == "price"
    plain = external_models.as_chat_model({"id": "b", "host": "https://openrouter.ai/api/v1", "model": "q/w"})
    assert plain["openrouter_order"] == [] and plain["openrouter_fallbacks"] is True and plain["openrouter_sort"] == ""
    from sim_gui.bridge import OVERRIDABLE
    assert {"openrouter_order", "openrouter_fallbacks", "openrouter_sort"} <= OVERRIDABLE


def sent_options(tmp_path, monkeypatch, saved, options, **message):
    from sim_gui.engine.process import AgentProcess
    from test_qt_bridge import bridge_with_chat
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        bridge.settings.save(saved)
        session["options"] = {**session["options"], **options}
        bridge.send_message({"id": session["id"], "text": "Hello", **message})
        return dict(session["options"])
    finally:
        bridge.close()


ROUTED = {"ollama_host": "https://openrouter.ai/api/v1", "api_provider": "openrouter", "model": "z/glm",
          "openrouter_order": ["z-ai"], "openrouter_fallbacks": False}


def test_a_chat_does_not_take_its_model_to_another_server(tmp_path, monkeypatch):
    claude = {"ollama_host": "https://api.anthropic.com/v1", "api_provider": "anthropic", "model": "claude-opus-5-5"}
    old = {"ollama_host": "https://openrouter.ai/api/v1", "model": "z/glm"}
    assert sent_options(tmp_path, monkeypatch, claude, old)["model"] == "claude-opus-5-5"
    same = {"ollama_host": "https://api.anthropic.com/v1/", "model": "claude-haiku-5-5"}
    assert sent_options(tmp_path, monkeypatch, claude, same)["model"] == "claude-haiku-5-5"
    # A chat that went on with the fallback model goes back to the main one.
    assert sent_options(tmp_path, monkeypatch, claude, {**same, "fallback_profile": "x"})["model"] == "claude-opus-5-5"


def test_the_companies_chosen_for_a_model_are_not_asked_for_another(tmp_path, monkeypatch):
    own = sent_options(tmp_path, monkeypatch, ROUTED, {}, model="z/glm")
    assert own["openrouter_order"] == ["z-ai"] and own["openrouter_fallbacks"] is False
    other = sent_options(tmp_path, monkeypatch, ROUTED, {}, model="q/w")
    assert other["openrouter_order"] == [] and other["openrouter_fallbacks"] is True


def test_only_a_server_at_home_is_asked_one_request_at_a_time():
    import sys
    stdout = sys.stdout
    try:
        from sim_gui.engine.worker import one_at_a_time
    finally:
        sys.stdout = stdout
    assert all(one_at_a_time({}, name) for name in ("llamacpp", "strata", "ollama"))
    assert not any(one_at_a_time({}, name) for name in ("openrouter", "anthropic", "openai"))
    assert not one_at_a_time({"single_model_stream": False}, "strata")
