"""A saved plan remains read-only until the human approves its exact text."""
from __future__ import annotations

from agent_sim.core.i18n import t

from dataclasses import dataclass
from pathlib import Path
import threading
import uuid

from agent_sim.core.permissions import get_permission_context


@dataclass
class PlanState:
    identifier: str = ""
    path: Path | None = None
    content: str = ""
    status: str = "inactive"


_lock = threading.RLock()


def get_plan_state() -> PlanState:
    with _lock:
        context = get_permission_context()
        if not hasattr(context, "_plan_state"):
            context._plan_state = PlanState()
        return context._plan_state


def _begin(state: PlanState) -> None:
    """A new plan record: its id and its file in the session directory (the caller holds the lock)."""
    from agent_sim.core.tool_results import get_session_dir

    state.identifier = uuid.uuid4().hex[:12]
    state.path = get_session_dir() / "plans" / f"{state.identifier}.md"
    state.content = ""


def enter_plan_mode(plan: str = "") -> str:
    """Enter read-only planning; optional plan text is saved in the session directory."""
    context, state = get_permission_context(), get_plan_state()
    if context.avoid_permission_prompts:
        return "Subagents cannot enter plan mode. Return your proposal to the parent."
    with _lock:
        if context.mode != "plan":
            context.pre_plan_mode = context.mode
        context.mode = "plan"
        if state.status not in {"draft", "pending_approval"} or state.path is None:
            _begin(state)
        if plan.strip():
            state.content = plan.strip()
        state.status = "draft"
        state.path.parent.mkdir(parents=True, exist_ok=True)
        state.path.write_text(state.content or "# Plan\n\nDraft in progress.\n", encoding="utf-8")
    return (f"Plan mode entered. Plan ID: {state.identifier}; file: {state.path}. "
            "Only read operations are allowed. Submit the finished text with exit_plan_mode; changes require human approval.")


def _approve(state: PlanState) -> str:
    context = get_permission_context()
    if state.status != "pending_approval":
        return "No saved plan is waiting for approval."
    state.status = "approved"
    context.mode = context.pre_plan_mode or "default"
    context.pre_plan_mode = None
    return f"Plan {state.identifier} approved by the user. Restored permission mode: {context.mode}. Plan file: {state.path}"


def exit_plan_mode(approved_plan: str) -> str:
    """Save finished plan text and request explicit human approval before allowing changes."""
    from agent_sim.core.confirmation import QUESTION_EXTRA, confirm_action, denial_message

    context, state = get_permission_context(), get_plan_state()
    if context.mode != "plan":
        return "Enter plan mode before submitting a plan."
    if context.avoid_permission_prompts:
        return "Subagents cannot request plan approval. Return the plan to the parent."
    if not approved_plan.strip():
        return "The plan must contain a concrete proposal before requesting approval."
    with _lock:
        if state.path is None or state.status not in {"draft", "pending_approval"}:
            # The host program switched plan mode on itself (a mode picker): nothing began a record.
            _begin(state)
        state.content = approved_plan.strip()
        state.path.parent.mkdir(parents=True, exist_ok=True)
        state.path.write_text(state.content + "\n", encoding="utf-8")
        state.status = "pending_approval"
    # A host program shows the plan as it is written (lists, code), not as lines of a console text.
    token = QUESTION_EXTRA.set({**(QUESTION_EXTRA.get() or {}), "purpose": "plan", "plan": state.content,
                                "plan_id": state.identifier})
    try:
        decision = confirm_action(t("plan.approve", id=state.identifier, path=state.path, plan=state.content),
                                  title=t("plan.approveTitle"), default=False)
    finally:
        QUESTION_EXTRA.reset(token)
    if not decision:
        return denial_message(decision, f"Plan {state.identifier} was not approved. Plan mode remains active; no changes are permitted.")
    with _lock:
        return _approve(state)


def get_plan_tools():
    from langchain_core.tools import StructuredTool
    return [StructuredTool.from_function(enter_plan_mode), StructuredTool.from_function(exit_plan_mode)]


def plan_command(argument: str = "") -> str:
    """Human-only command; explicit approve applies to the saved pending proposal."""
    action = argument.strip().lower() or "status"
    state = get_plan_state()

    def told(key, **params):
        return f"{t('system')} {t(key, **params)}"

    if action in {"on", "enter"}:
        enter_plan_mode()
        return told("plan.on")
    if action == "approve":
        with _lock:
            waiting = state.status == "pending_approval"
            _approve(state)
        return told("plan.approved", mode=get_permission_context().mode) if waiting else told("plan.nothing")
    if action in {"reject", "cancel", "off"}:
        context = get_permission_context()
        context.mode = context.pre_plan_mode or "default"
        context.pre_plan_mode = None
        state.status = "rejected"
        return told("plan.off")
    if action != "status":
        return f"{t('system')} /plan on|status|approve|reject"
    return f"{t('system')} " + t("plan.status", id=state.identifier or t("none"), status=state.status,
                                  path=state.path or t("none"))
