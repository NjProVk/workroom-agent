"""Base model: async streaming interface for all models."""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import AsyncIterator

from agent_sim.core import ChatMemory, StreamEvent, WorkingMemory


def load_prompt_from_model_dir(model_dir: Path, name: str) -> str:
    """Load prompt from model folder: <model_dir>/<name>.md"""
    path = model_dir / f"{name}.md"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return ""


class BaseModel(ABC):
    """Abstract base for all models. All models stream StreamEvents."""

    def __init__(self, system_prompt: str = ""):
        self.memory = ChatMemory(system_prompt=system_prompt)
        self.working_memory = WorkingMemory()
        self._pending_skill_inject = ""
        self._persistent_memory = False
        self._restored_session_context = ""

    def queue_inject(self, text: str) -> None:
        """Prepend text to the next user turn (skills, /recall, …)."""
        extra = (text or "").strip()
        if not extra:
            return
        prev = (self._pending_skill_inject or "").strip()
        self._pending_skill_inject = f"{prev}\n\n{extra}".strip() if prev else extra

    def consume_pending_inject(self, user_message: str) -> str:
        pending = (self._pending_skill_inject or "").strip()
        if not pending:
            return user_message
        self._pending_skill_inject = ""
        return f"{pending}\n\n---\n\nUser message:\n{user_message}"

    @abstractmethod
    async def stream(self, user_message: str) -> AsyncIterator[StreamEvent]:
        """Process user message and yield stream events."""
        ...

    def add_to_memory(self, assistant: str) -> None:
        """Add assistant response to memory after stream completes."""
        self.memory.add_assistant(assistant)
