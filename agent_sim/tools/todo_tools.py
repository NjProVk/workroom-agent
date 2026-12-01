"""Session task tracking with an explicit current step."""
from __future__ import annotations

import json
import threading
from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field

_lock = threading.RLock()
_todos = []


class TodoItem(BaseModel):
    content: str = Field(min_length=1, description="Imperative task, e.g. Run tests")
    activeForm: str = Field(min_length=1, description="Current activity, e.g. Running tests")
    status: Literal["pending", "in_progress", "completed"]


@tool
def todo_write(todos: list[TodoItem]) -> str:
    """Update session tasks. Use for 3+ steps. Exactly one unfinished task must be in_progress.

    Set a task in_progress before working; mark completed immediately after successful validation.
    Never mark incomplete work completed; create a task for its blocker instead.
    """
    items = [TodoItem.model_validate(item) for item in todos]
    current = sum(item.status == "in_progress" for item in items)
    unfinished = any(item.status != "completed" for item in items)
    if current != (1 if unfinished else 0):
        raise ValueError("Exactly one unfinished task must be in_progress; completed lists have none.")
    if any(not item.content.strip() or not item.activeForm.strip() for item in items):
        raise ValueError("Both content and activeForm must contain text.")
    with _lock:
        _todos[:] = [item.model_dump() for item in items]
    markers = {"pending": "[ ]", "in_progress": "[>]", "completed": "[x]"}
    return "\n".join(f"{markers[item.status]} {item.activeForm if item.status == 'in_progress' else item.content}" for item in items) or "Task list cleared."


@tool
def todo_list() -> str:
    """Read the current session task list and its statuses."""
    with _lock:
        return json.dumps(_todos, ensure_ascii=False)
