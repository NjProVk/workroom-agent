"""Enhancer node: turns user request into a detailed technical spec."""
from __future__ import annotations

from pathlib import Path
from typing import Any, AsyncIterator

from langchain_core.messages import HumanMessage, SystemMessage
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.config import build_chat_extra_body, llm_api_key, llm_base_url

from agent_sim.core import StreamEvent, get_settings
from agent_sim.models.base import load_prompt_from_model_dir

_MODEL_DIR = Path(__file__).resolve().parent


def _chunk_text(chunk: Any) -> str:
    content = getattr(chunk, "content", None)
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return str(content)


class EnhancerAgent:
    """Business analyst agent for clarifying and expanding requirements."""

    def __init__(self, model: str, use_think: bool = False):
        settings = get_settings()
        self._system_prompt = load_prompt_from_model_dir(_MODEL_DIR, "system")
        self._planning_prompt = load_prompt_from_model_dir(_MODEL_DIR, "planning")
        self.last_result: str = ""

        extra_body = build_chat_extra_body(use_think)

        self._llm = ChatOpenAI(
            model=model,
            base_url=llm_base_url(),
            api_key=llm_api_key(),
            temperature=0.6,
            stream_usage=True,
            top_p=0.95,
            presence_penalty=0.0,
            extra_body=extra_body,
        )

    def _messages(self, user_request: str, chat_context: str = ""):
        system_prompt = self._system_prompt.strip()
        if self._planning_prompt:
            system_prompt = f"{system_prompt}\n\n{self._planning_prompt}".strip()

        context_block = chat_context.strip() or "No prior chat context."
        user_payload = (
            "Prepare a complete technical specification for implementation.\n\n"
            f"Chat context:\n{context_block}\n\n"
            f"User request:\n{user_request.strip()}"
        )
        return [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_payload),
        ]

    async def enhance_stream(
        self,
        user_request: str,
        chat_context: str = "",
    ) -> AsyncIterator[StreamEvent]:
        """Stream specification drafting live into the Thinking panel."""
        full = ""
        async for chunk in self._llm.astream(self._messages(user_request, chat_context)):
            reasoning = ""
            if hasattr(chunk, "additional_kwargs") and chunk.additional_kwargs:
                reasoning = chunk.additional_kwargs.get("reasoning_content", "") or ""
            if reasoning:
                yield StreamEvent(type="thinking", payload=reasoning)

            text = _chunk_text(chunk)
            if text:
                full += text
                yield StreamEvent(type="thinking", payload=text)

        self.last_result = full.strip() or user_request

    async def enhance(self, user_request: str, chat_context: str = "") -> str:
        """Return detailed specification (non-streaming; used by graph stub)."""
        async for _ in self.enhance_stream(user_request, chat_context):
            pass
        return self.last_result
