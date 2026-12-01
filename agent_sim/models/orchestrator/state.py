"""State definition for the orchestrator LangGraph."""
from typing import Any, TypedDict


class OrchestratorState(TypedDict, total=False):
    """Mutable graph state shared across all orchestrator nodes."""

    user_request: str
    chat_context: str

    spec: str
    tasks: list[str]

    current_task_index: int
    current_task: str
    current_task_result: str
    current_task_trace: list[dict[str, Any]]

    reviewer_status: str
    reviewer_feedback: str
    retry_count: int

    completed_results: list[str]
    final_response: str
    error: str
