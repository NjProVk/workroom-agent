"""Chat model: simple conversation with memory, no tools."""
from pathlib import Path
from typing import AsyncIterator

from agent_sim.core.chat_client import create_chat_model
from langchain_core.messages import AIMessage, HumanMessage

from agent_sim.models.base import BaseModel, load_prompt_from_model_dir
from agent_sim.core import StreamEvent, get_settings
from agent_sim.core.llm_stream import extract_reasoning_delta
from agent_sim.core.model_retry import words

_MODEL_DIR = Path(__file__).resolve().parent


class ChatModel(BaseModel):
    """Simple chat with LLM, no tools."""

    def __init__(self, model: str | None = None, use_think: bool = False, **kwargs):
        prompt = load_prompt_from_model_dir(_MODEL_DIR, "system")
        super().__init__(system_prompt=prompt)
        settings = get_settings()
        model_name = model or settings.model
        self._use_think = use_think
        self._llm = create_chat_model(model_name, use_think)

    async def stream(self, user_message: str) -> AsyncIterator[StreamEvent]:
        self.memory.add_user(user_message)
        if get_settings().context_compression_enabled:
            await self.memory.acompact(self._llm, force=False, trigger="auto")  # the model writes the summary
        messages = self.memory.get_all()
        full_content = ""
        try:
            async for chunk in self._llm.astream(messages):
                thinking = extract_reasoning_delta(chunk)
                if thinking:
                    yield StreamEvent(type="thinking", payload=thinking)
                if hasattr(chunk, "content") and chunk.content:
                    full_content += chunk.content
                    yield StreamEvent(type="content", payload=chunk.content)
            if full_content:
                self.memory.add_assistant(full_content)
            yield StreamEvent(type="done", payload=full_content)
        except Exception as e:
            yield StreamEvent(type="error", payload=words(e))


MODEL_CLASS = ChatModel
