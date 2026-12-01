"""Stream event types for async streaming (CLI + future SSE)."""
from dataclasses import dataclass
from typing import Any, Literal

StreamEventType = Literal[
    "thinking",
    "thinking_done",
    "tool_args",  # streaming tool-call argument generation (before confirm)
    "tool_call",
    "tool_result",
    "content",
    "done",
    "error",
    "stats",
    "status",
    "cancelled",
]


@dataclass
class StreamEvent:
    """Single event in the async stream."""

    type: StreamEventType
    payload: Any = None