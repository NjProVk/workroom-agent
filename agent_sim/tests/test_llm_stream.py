"""OpenRouter reasoning deltas and prompt-cache usage parsing."""
from types import SimpleNamespace

from agent_sim.core.llm_stream import (
    extract_prompt_cache_tokens,
    extract_reasoning_delta,
    format_cache_stats_suffix,
    attach_plan_to_last_human,
)


class TestExtractReasoningDelta:
    def test_reasoning_content(self):
        msg = SimpleNamespace(additional_kwargs={"reasoning_content": "step 1"}, content="")
        assert extract_reasoning_delta(msg) == "step 1"

    def test_reasoning_string(self):
        msg = SimpleNamespace(additional_kwargs={"reasoning": "think hard"}, content="")
        assert extract_reasoning_delta(msg) == "think hard"

    def test_reasoning_details_text(self):
        msg = SimpleNamespace(
            additional_kwargs={
                "reasoning_details": [{"type": "reasoning.text", "text": "via details"}],
            },
            content="",
        )
        assert extract_reasoning_delta(msg) == "via details"

    def test_dedup_string_and_details(self):
        msg = SimpleNamespace(
            additional_kwargs={
                "reasoning": "same",
                "reasoning_details": [{"type": "reasoning.text", "text": "same"}],
            },
            content="",
        )
        assert extract_reasoning_delta(msg) == "same"

    def test_content_block_reasoning(self):
        msg = SimpleNamespace(
            additional_kwargs={},
            content=[{"type": "reasoning", "text": "block think"}],
        )
        assert extract_reasoning_delta(msg) == "block think"

    def test_empty(self):
        msg = SimpleNamespace(additional_kwargs={}, content="hello")
        assert extract_reasoning_delta(msg) == ""


class TestExtractPromptCacheTokens:
    def test_lang_chain_input_token_details(self):
        msg = SimpleNamespace(
            usage_metadata={"input_token_details": {"cache_read": 80, "cache_creation": 20}},
            response_metadata={},
        )
        assert extract_prompt_cache_tokens(msg) == (80, 20)

    def test_openrouter_prompt_tokens_details(self):
        msg = SimpleNamespace(
            usage_metadata={},
            response_metadata={
                "token_usage": {"prompt_tokens_details": {"cached_tokens": 1024}},
            },
        )
        assert extract_prompt_cache_tokens(msg) == (1024, 0)

    def test_anthropic_style_fields(self):
        msg = SimpleNamespace(
            usage_metadata={},
            response_metadata={
                "usage": {
                    "cache_read_input_tokens": 50,
                    "cache_creation_input_tokens": 10,
                }
            },
        )
        assert extract_prompt_cache_tokens(msg) == (50, 10)

    def test_missing_is_zero(self):
        msg = SimpleNamespace(usage_metadata={}, response_metadata={})
        assert extract_prompt_cache_tokens(msg) == (0, 0)


class TestFormatCacheStatsSuffix:
    def test_omitted_for_llama(self):
        assert format_cache_stats_suffix({"in_tok": 10}) == ""

    def test_hit(self):
        text = format_cache_stats_suffix({"cached_tok": 80, "in_tok": 100})
        assert "hit" in text
        assert "80" in text
        assert "80%" in text

    def test_miss(self):
        text = format_cache_stats_suffix({"cached_tok": 0, "in_tok": 100})
        assert "miss" in text

    def test_miss_with_write(self):
        text = format_cache_stats_suffix({"cached_tok": 0, "cache_write_tok": 4096})
        assert "miss" in text
        assert "4096" in text


class TestAttachPlanToLastHuman:
    def test_appends_plan_to_last_user(self):
        from langchain_core.messages import HumanMessage, AIMessage

        msgs = [HumanMessage(content="hello"), AIMessage(content="ok"), HumanMessage(content="do it")]
        out = attach_plan_to_last_human(msgs, "step 1")
        assert "<plan>\nstep 1\n</plan>" in out[-1].content
        assert out[-1].content.startswith("do it")
        assert "step 1" not in msgs[-1].content

    def test_empty_plan_unchanged(self):
        from langchain_core.messages import HumanMessage

        msgs = [HumanMessage(content="hello")]
        out = attach_plan_to_last_human(msgs, "  ")
        assert out[-1].content == "hello"
