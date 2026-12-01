"""Reviewer node: validates the developer output for a single task."""
from __future__ import annotations

import json
import re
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


class ReviewerAgent:
    """QA agent that approves or rejects developer output."""

    def __init__(self, model: str, use_think: bool = False):
        settings = get_settings()
        self._system_prompt = load_prompt_from_model_dir(_MODEL_DIR, "system")
        self._planning_prompt = load_prompt_from_model_dir(_MODEL_DIR, "planning")
        self.last_result: dict[str, str] = {"status": "error", "feedback": ""}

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

    @staticmethod
    def _extract_json_block(text: str) -> str:
        fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
        if fence_match:
            return fence_match.group(1).strip()
        return text.strip()

    @classmethod
    def _parse_review(cls, raw: str) -> dict[str, str]:
        payload = cls._extract_json_block(raw)
        status = "error"
        feedback = raw.strip()

        try:
            parsed = json.loads(payload)
            if isinstance(parsed, dict):
                raw_status = str(parsed.get("status", "")).strip().lower()
                if raw_status in {"ok", "approved", "pass", "success"}:
                    status = "ok"
                elif raw_status in {"error", "fail", "failed", "reject", "rework"}:
                    status = "error"
                feedback = str(parsed.get("feedback", "") or "").strip() or feedback
        except Exception:
            lowered = raw.lower()
            if any(token in lowered for token in ("ok", "approved", "pass")):
                status = "ok"
            if any(token in lowered for token in ("error", "fail", "rework", "reject")):
                status = "error"

        return {"status": status, "feedback": feedback}

    def _messages(
        self,
        spec: str,
        task: str,
        developer_result: str,
        retry_count: int = 0,
    ):
        system_prompt = self._system_prompt.strip()
        if self._planning_prompt:
            system_prompt = f"{system_prompt}\n\n{self._planning_prompt}".strip()

        user_payload = (
            "Validate whether developer output satisfies the current task.\n"
            "Return STRICT JSON object:\n"
            '{"status":"ok|error","feedback":"short actionable feedback"}\n\n'
            f"Specification:\n{spec.strip()}\n\n"
            f"Task:\n{task.strip()}\n\n"
            f"Attempt number: {retry_count + 1}\n\n"
            f"Developer output:\n{str(developer_result).strip()}"
        )
        return [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_payload),
        ]

    async def review_stream(
        self,
        spec: str,
        task: str,
        developer_result: str,
        retry_count: int = 0,
    ) -> AsyncIterator[StreamEvent]:
        """Stream reviewer reasoning/output live."""
        full = ""
        async for chunk in self._llm.astream(
            self._messages(spec, task, developer_result, retry_count)
        ):
            reasoning = ""
            if hasattr(chunk, "additional_kwargs") and chunk.additional_kwargs:
                reasoning = chunk.additional_kwargs.get("reasoning_content", "") or ""
            if reasoning:
                yield StreamEvent(type="thinking", payload=reasoning)

            text = _chunk_text(chunk)
            if text:
                full += text
                yield StreamEvent(type="thinking", payload=text)

        self.last_result = self._parse_review(full.strip())

    async def review(
        self,
        spec: str,
        task: str,
        developer_result: str,
        retry_count: int = 0,
    ) -> dict[str, str]:
        """Review one task result and return status + feedback."""
        async for _ in self.review_stream(spec, task, developer_result, retry_count):
            pass
        return self.last_result
