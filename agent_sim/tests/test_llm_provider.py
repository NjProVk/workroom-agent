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
        # The depth chosen in the settings goes out (it was always "high"), whatever the machine's config says.
        for effort in ("high", "low"):
            with patch("agent_sim.core.config.get_settings", return_value=Settings(ollama_host=OPENROUTER, reasoning_effort=effort)):
                body = build_chat_extra_body(True, host=OPENROUTER)
            assert body["reasoning"] == {"effort": effort}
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

    def test_a_host_program_keeps_one_session_id_for_its_chat(self, monkeypatch):
        """An app that keeps a chat across engine starts names its id; the CLI gets a new one."""
        from agent_sim.core.llm_stream import SESSION_ENV, new_openrouter_session_id
        monkeypatch.delenv(SESSION_ENV, raising=False)
        first, second = new_openrouter_session_id(), new_openrouter_session_id()
        assert first != second and first.startswith("agent-sim-")
        monkeypatch.setenv(SESSION_ENV, "agent-sim-0123456789abcdef0123456789abcdef")
        assert new_openrouter_session_id() == "agent-sim-0123456789abcdef0123456789abcdef"
        monkeypatch.setenv(SESSION_ENV, "my chat title")  # not an id: a new one instead
        assert new_openrouter_session_id().startswith("agent-sim-")


class TestLlmApiKey:
    def test_openrouter_uses_configured_key(self):
        fake = Settings(ollama_host=OPENROUTER, api_key="sk-or-test")
        with patch("agent_sim.core.config.get_settings", return_value=fake):
            assert llm_api_key(host=OPENROUTER) == "sk-or-test"

    def test_llama_uses_dummy_even_if_key_set(self):
        fake = Settings(ollama_host=LLAMA, api_key="sk-or-test")
        with patch("agent_sim.core.config.get_settings", return_value=fake):
            assert llm_api_key(host=LLAMA) == "sk-no-key-required"
