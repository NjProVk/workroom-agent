"""Vendor profiles for ChatOpenAI extra_body / api_key (llama vs OpenRouter)."""
from unittest.mock import patch

from agent_sim.core.config import Settings, build_chat_extra_body, is_openrouter_host, llm_api_key

OPENROUTER = "https://openrouter.ai/api/v1"
LLAMA = "http://127.0.0.1:8080/v1"


class TestIsOpenrouterHost:
    def test_openrouter_url(self):
        assert is_openrouter_host(OPENROUTER) is True
        assert is_openrouter_host("https://OPENROUTER.AI/api/v1") is True

    def test_llama_and_ollama(self):
        assert is_openrouter_host(LLAMA) is False
        assert is_openrouter_host("http://localhost:11434") is False
        assert is_openrouter_host("") is False


class TestBuildChatExtraBody:
    def test_openrouter_think_uses_object(self):
        body = build_chat_extra_body(True, host=OPENROUTER)
        assert body["reasoning"] == {"effort": "high"}
        assert isinstance(body["reasoning"], dict)
        assert body["usage"] == {"include": True}

    def test_openrouter_no_think(self):
        body = build_chat_extra_body(False, host=OPENROUTER)
        assert body["reasoning"] == {"enabled": False}
        assert body["usage"] == {"include": True}
        assert "top_k" not in body
        assert "chat_template_kwargs" not in body

    def test_llama_think_uses_bool(self):
        body = build_chat_extra_body(True, host=LLAMA)
        assert body["reasoning"] is True
        assert body["reasoning_format"] == "none"
        assert body["top_k"] == 20
        assert body["chat_template_kwargs"]["enable_thinking"] is True

    def test_llama_no_think(self):
        body = build_chat_extra_body(False, host=LLAMA)
        assert "reasoning" not in body
        assert body["chat_template_kwargs"]["enable_thinking"] is False

    def test_openrouter_session_id_sticky(self):
        body = build_chat_extra_body(True, host=OPENROUTER, session_id="agent-sim-abc")
        assert body["session_id"] == "agent-sim-abc"
        assert body["prompt_cache_key"] == "agent-sim-abc"

    def test_openrouter_no_session_without_id(self):
        body = build_chat_extra_body(True, host=OPENROUTER)
        assert "session_id" not in body


class TestLlmApiKey:
    def test_openrouter_uses_configured_key(self):
        fake = Settings(ollama_host=OPENROUTER, api_key="sk-or-test")
        with patch("agent_sim.core.config.get_settings", return_value=fake):
            assert llm_api_key(host=OPENROUTER) == "sk-or-test"

    def test_llama_uses_dummy_even_if_key_set(self):
        fake = Settings(ollama_host=LLAMA, api_key="sk-or-test")
        with patch("agent_sim.core.config.get_settings", return_value=fake):
            assert llm_api_key(host=LLAMA) == "sk-no-key-required"
