"""Debug model: raw chunks, tokens, internal JSON."""
import json
from pathlib import Path
from typing import AsyncIterator, Any

from agent_sim.core.chat_client import create_chat_model
from langchain_core.messages import AIMessageChunk

from agent_sim.models.base import BaseModel, load_prompt_from_model_dir
from agent_sim.core import StreamEvent, get_settings
from agent_sim.core.plain_answer import plain_answer

_MODEL_DIR = Path(__file__).resolve().parent


class DebugModel(BaseModel):
    """Debug mode: stream content and raw debug info."""

    def __init__(self, model: str | None = None, use_think: bool = False, **kwargs):
        prompt = load_prompt_from_model_dir(_MODEL_DIR, "system")
        super().__init__(system_prompt=prompt)
        settings = get_settings()
        model_name = model or settings.model
        self._use_think = use_think
        self._llm = create_chat_model(model_name, use_think)

    def _chunk_to_debug_info(self, chunk: AIMessageChunk) -> dict[str, Any]:
        info = {"type": "AIMessageChunk", "content": getattr(chunk, "content", "") or ""}
        if hasattr(chunk, "additional_kwargs") and chunk.additional_kwargs:
            info["additional_kwargs"] = chunk.additional_kwargs
        if hasattr(chunk, "response_metadata") and chunk.response_metadata:
            info["response_metadata"] = chunk.response_metadata
        return info

    async def stream(self, user_message: str) -> AsyncIterator[StreamEvent]:
        self.memory.add_user(user_message)
        def raw(chunk):
            return json.dumps(self._chunk_to_debug_info(chunk), ensure_ascii=False, default=str)

        async for event in plain_answer(self, self.memory.get_messages_for_llm(), raw):
            yield event


MODEL_CLASS = DebugModel
