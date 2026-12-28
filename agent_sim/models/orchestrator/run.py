"""Orchestrator model: multi-agent workflow built on LangGraph."""
from __future__ import annotations

import time
from typing import Any, AsyncIterator

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph

from agent_sim.core import StreamEvent, fetch_model_info, get_settings
from agent_sim.core.model_retry import words
from agent_sim.core.run_control import RunControl, format_user_steering, get_active_control, until_stopped
from agent_sim.models.base import BaseModel
from agent_sim.models.orchestrator.developer.agent import DeveloperAgent
from agent_sim.models.orchestrator.enhancer.agent import EnhancerAgent
from agent_sim.models.orchestrator.planner.agent import PlannerAgent
from agent_sim.models.orchestrator.reviewer.agent import ReviewerAgent
from agent_sim.models.orchestrator.state import OrchestratorState
from agent_sim.core.debug import ignored as _ignored

# Prevent infinite reviewer↔developer death spirals
MAX_TASK_RETRIES = 3


class OrchestratorModel(BaseModel):
    """LangGraph orchestrator with enhancer/planner/developer/reviewer nodes."""

    def __init__(
        self,
        model: str | None = None,
        use_think: bool = False,
        mcp_tools: list[BaseTool] | None = None,
        use_skills: bool | None = None,
        own_sampling: bool = True,
        **kwargs,
    ):
        super().__init__(system_prompt="")
        settings = get_settings()
        model_name = model or settings.model
        if use_skills is None:
            use_skills = settings.skills_enabled

        self._model_name = model_name
        self._model_info = fetch_model_info(preferred_id=model_name)
        self._display_name = self._model_info.display_name or model_name
        self._ctx_limit = self._model_info.ctx_limit or 0

        self._enhancer = EnhancerAgent(model=model_name, use_think=use_think, own_sampling=own_sampling)
        self._planner = PlannerAgent(
            model=model_name,
            use_think=use_think,
            mcp_tools=mcp_tools or [],
            own_sampling=own_sampling,
        )
        self._developer = DeveloperAgent(
            model=model_name,
            use_think=use_think,
            mcp_tools=mcp_tools or [],
            use_skills=use_skills,
            own_sampling=own_sampling,
        )
        self._reviewer = ReviewerAgent(model=model_name, use_think=use_think, own_sampling=own_sampling)

        self._graph = self._build_graph()
        # Filled during stream for live developer node (outside compiled graph callbacks)
        self._live_control: RunControl | None = None
        self._pending_user_steering: str = ""

    def _build_graph(self):
        graph = StateGraph(OrchestratorState)
        graph.add_node("enhancer", self._enhancer_node)
        graph.add_node("planner", self._planner_node)
        # developer is driven manually in stream() for live yields — graph uses stub
        graph.add_node("developer", self._developer_node)
        graph.add_node("reviewer", self._reviewer_node)

        graph.add_edge(START, "enhancer")
        graph.add_edge("enhancer", "planner")
        graph.add_edge("planner", "developer")
        graph.add_edge("developer", "reviewer")

        graph.add_conditional_edges(
            "reviewer",
            self._route_after_reviewer,
            {
                "developer": "developer",
                "end": END,
            },
        )
        return graph.compile()

    @staticmethod
    def _ensure_tasks(state: OrchestratorState) -> list[str]:
        tasks = state.get("tasks", []) or []
        return [str(t).strip() for t in tasks if str(t).strip()]

    @staticmethod
    def _safe_index(state: OrchestratorState) -> int:
        try:
            return int(state.get("current_task_index", 0))
        except Exception as error:
            _ignored("models/orchestrator/run.py:97", error)
            return 0

    @staticmethod
    def _normalize_trace(trace: Any) -> list[dict[str, Any]]:
        if not isinstance(trace, list):
            return []
        out: list[dict[str, Any]] = []
        for item in trace:
            if isinstance(item, dict):
                out.append(item)
        return out

    async def _enhancer_node(self, state: OrchestratorState) -> OrchestratorState:
        spec = await self._enhancer.enhance(
            user_request=state.get("user_request", ""),
            chat_context=state.get("chat_context", ""),
        )
        return {"spec": spec}

    async def _planner_node(self, state: OrchestratorState) -> OrchestratorState:
        spec = state.get("spec", "") or state.get("user_request", "")
        tasks = await self._planner.plan(spec=spec)
        if not tasks:
            fallback = (spec or state.get("user_request", "")).strip()
            tasks = [fallback] if fallback else ["Resolve user request end-to-end."]
        return {
            "tasks": tasks,
            "current_task_index": 0,
            "retry_count": 0,
            "completed_results": [],
        }

    async def _developer_node(self, state: OrchestratorState) -> OrchestratorState:
        """Graph stub — real streaming execution happens in stream() via _run_developer."""
        tasks = self._ensure_tasks(state)
        idx = self._safe_index(state)
        if idx >= len(tasks):
            return {}

        # Prefer precomputed result from live stream driver
        if state.get("current_task_result") and state.get("current_task") == tasks[idx]:
            return {}

        task = tasks[idx]
        steering = self._pending_user_steering
        self._pending_user_steering = ""

        result_text = ""
        trace: list[dict[str, Any]] = []
        try:
            async for _ev in self._developer.execute_task(
                spec=state.get("spec", ""),
                task=task,
                task_index=idx,
                task_total=len(tasks),
                completed_results=state.get("completed_results", []),
                reviewer_feedback=state.get("reviewer_feedback", ""),
                user_steering=steering,
                control=self._live_control,
            ):
                pass
            packed = self._developer.last_result
            result_text = str(packed.get("result", "")).strip()
            trace = self._normalize_trace(packed.get("trace", []))
        except Exception as exc:
            result_text = f"Developer failed to execute task: {exc}"
            trace = [{"type": "developer_error", "content": str(exc)}]

        return {
            "current_task": task,
            "current_task_result": result_text,
            "current_task_trace": trace,
        }

    def _apply_review_result(
        self,
        state: OrchestratorState,
        review: dict[str, Any],
    ) -> OrchestratorState:
        """Apply a finished reviewer verdict to orchestrator state (no LLM call)."""
        tasks = self._ensure_tasks(state)
        idx = self._safe_index(state)
        if idx >= len(tasks):
            return {
                "reviewer_status": "ok",
                "final_response": self._compose_final_response(state),
            }

        retry_count = int(state.get("retry_count", 0) or 0)
        status = str(review.get("status", "error")).strip().lower()
        feedback = str(review.get("feedback", "")).strip()

        # Hard stop: do not loop forever
        if retry_count >= MAX_TASK_RETRIES and status == "error":
            completed_results = list(state.get("completed_results", []) or [])
            completed_results.append(
                str(state.get("current_task_result", "")).strip()
                + f"\n\n[Accepted after {MAX_TASK_RETRIES} retries with unresolved reviewer notes]"
            )
            next_index = idx + 1
            update: OrchestratorState = {
                "reviewer_status": "ok",
                "reviewer_feedback": "",
                "completed_results": completed_results,
                "current_task_index": next_index,
                "retry_count": 0,
            }
            if next_index >= len(tasks):
                snapshot: OrchestratorState = dict(state)
                snapshot.update(update)
                update["final_response"] = self._compose_final_response(snapshot)
            return update

        if status == "ok":
            completed_results = list(state.get("completed_results", []) or [])
            completed_results.append(str(state.get("current_task_result", "")).strip())
            next_index = idx + 1

            update = {
                "reviewer_status": "ok",
                "reviewer_feedback": "",
                "completed_results": completed_results,
                "current_task_index": next_index,
                "retry_count": 0,
            }
            if next_index >= len(tasks):
                snapshot = dict(state)
                snapshot.update(update)
                update["final_response"] = self._compose_final_response(snapshot)
            return update

        next_retry = retry_count + 1
        if next_retry >= MAX_TASK_RETRIES:
            completed_results = list(state.get("completed_results", []) or [])
            note = feedback or "Reviewer found issues."
            completed_results.append(
                str(state.get("current_task_result", "")).strip()
                + f"\n\n[Stopped after {MAX_TASK_RETRIES} retries. Last feedback: {note}]"
            )
            next_index = idx + 1
            update = {
                "reviewer_status": "ok",
                "reviewer_feedback": "",
                "completed_results": completed_results,
                "current_task_index": next_index,
                "retry_count": 0,
            }
            if next_index >= len(tasks):
                snapshot = dict(state)
                snapshot.update(update)
                update["final_response"] = self._compose_final_response(snapshot)
            return update

        return {
            "reviewer_status": "error",
            "reviewer_feedback": feedback or "Reviewer found issues. Rework is required.",
            "retry_count": next_retry,
        }

    async def _reviewer_node(self, state: OrchestratorState) -> OrchestratorState:
        tasks = self._ensure_tasks(state)
        idx = self._safe_index(state)
        if idx >= len(tasks):
            return {
                "reviewer_status": "ok",
                "final_response": self._compose_final_response(state),
            }

        task = tasks[idx]
        retry_count = int(state.get("retry_count", 0) or 0)
        review = await self._reviewer.review(
            spec=state.get("spec", ""),
            task=task,
            developer_result=state.get("current_task_result", ""),
            retry_count=retry_count,
        )
        return self._apply_review_result(state, review)

    def _route_after_reviewer(self, state: OrchestratorState) -> str:
        if self._live_control and self._live_control.cancel.is_set():
            return "end"
        status = str(state.get("reviewer_status", "error")).lower()
        if status == "error":
            retry = int(state.get("retry_count", 0) or 0)
            if retry >= MAX_TASK_RETRIES:
                return "end"
            return "developer"
        tasks = self._ensure_tasks(state)
        idx = self._safe_index(state)
        if idx >= len(tasks):
            return "end"
        return "developer"

    def _format_chat_context(self) -> str:
        lines: list[str] = []
        for message in self.memory.get_messages_for_llm():
            if isinstance(message, SystemMessage):
                if message.name != "context_summary":
                    continue
                text = str(message.content).strip()
                if text:
                    lines.append(f"Previous conversation summary: {text}")
                continue
            role = "User"
            if isinstance(message, AIMessage):
                role = "Assistant"
            elif isinstance(message, HumanMessage):
                role = "User"

            text = str(getattr(message, "content", "") or "").strip()
            if text:
                lines.append(f"{role}: {text}")
        # ChatMemory already enforces the token budget. A second pair/line
        # window would silently discard task constraints before compaction.
        return "\n".join(lines)

    def _compose_final_response(self, state: OrchestratorState) -> str:
        spec = str(state.get("spec", "") or "").strip()
        tasks = self._ensure_tasks(state)
        results = list(state.get("completed_results", []) or [])

        if not tasks:
            fallback = str(state.get("current_task_result", "") or "").strip()
            return fallback or "Workflow completed."

        lines: list[str] = []
        lines.append("Orchestration completed.")
        if spec:
            lines.append("")
            lines.append("Detailed specification:")
            lines.append(spec)

        lines.append("")
        lines.append("Task results:")
        for i, task in enumerate(tasks):
            result = results[i] if i < len(results) else ""
            if not result and i == self._safe_index(state):
                result = str(state.get("current_task_result", "") or "").strip()
            lines.append(f"{i + 1}. {task}")
            if result:
                lines.append(result)
        return "\n".join(lines).strip()

    async def _run_developer_live(
        self,
        state: OrchestratorState,
        control: RunControl | None,
    ) -> AsyncIterator[StreamEvent]:
        """Run developer with live StreamEvents and mutate state dict in-place."""
        tasks = self._ensure_tasks(state)
        idx = self._safe_index(state)
        if idx >= len(tasks):
            return

        task = tasks[idx]
        yield StreamEvent(type="thinking", payload=f"[developer] Executing task ({idx + 1}/{len(tasks)}): {task}\n")
        yield StreamEvent(type="thinking_done", payload="")

        steering = ""
        if control:
            injected = await control.drain_inject()
            if injected:
                steering = format_user_steering(injected)
                yield StreamEvent(
                    type="tool_result",
                    payload={"name": "user_steering", "content": steering},
                )

        async for ev in self._developer.execute_task(
            spec=state.get("spec", ""),
            task=task,
            task_index=idx,
            task_total=len(tasks),
            completed_results=state.get("completed_results", []),
            reviewer_feedback=state.get("reviewer_feedback", ""),
            user_steering=steering,
            control=control,
        ):
            yield ev

        packed = self._developer.last_result
        state["current_task"] = task
        state["current_task_result"] = str(packed.get("result", "")).strip()
        state["current_task_trace"] = self._normalize_trace(packed.get("trace", []))
        state["_in_tok"] = int(state.get("_in_tok", 0) or 0) + int(packed.get("in_tok", 0) or 0)
        state["_out_tok"] = int(state.get("_out_tok", 0) or 0) + int(packed.get("out_tok", 0) or 0)
        if packed.get("cancelled"):
            state["error"] = "cancelled"

    async def stream(self, user_message: str) -> AsyncIterator[StreamEvent]:
        chat_context = self._format_chat_context()
        self.memory.add_user(user_message)

        control = get_active_control()
        self._live_control = control
        if control:
            control.update_stats(
                model_name=self._display_name,
                ctx_limit=self._ctx_limit,
            )

        runtime_state: OrchestratorState = {
            "user_request": user_message,
            "chat_context": chat_context,
            "spec": "",
            "tasks": [],
            "current_task_index": 0,
            "current_task": "",
            "current_task_result": "",
            "current_task_trace": [],
            "reviewer_status": "",
            "reviewer_feedback": "",
            "retry_count": 0,
            "completed_results": [],
            "final_response": "",
            "error": "",
            "_in_tok": 0,
            "_out_tok": 0,
        }

        start_time = time.time()
        cancelled = False

        try:
            yield StreamEvent(type="status", payload={"model": self._display_name, "ctx_limit": self._ctx_limit})
            yield StreamEvent(type="thinking", payload="[enhancer] Expanding specification…\n")

            # Enhancer — live token stream
            if control and control.cancel.is_set():
                cancelled = True
            else:
                async for ev in until_stopped(self._enhancer.enhance_stream(
                    user_request=runtime_state.get("user_request", ""),
                    chat_context=runtime_state.get("chat_context", ""),
                ), control):
                    yield ev
                cancelled = bool(control and control.cancel.is_set())
                if not cancelled:
                    runtime_state["spec"] = self._enhancer.last_result
                yield StreamEvent(type="thinking_done", payload="")

            # Drain inject between nodes
            if control and not cancelled:
                injected = await control.drain_inject()
                if injected:
                    steering = format_user_steering(injected)
                    runtime_state["spec"] = (
                        str(runtime_state.get("spec", "")) + f"\n\nUser guidance:\n{steering}"
                    ).strip()
                    yield StreamEvent(
                        type="tool_result",
                        payload={"name": "user_steering", "content": steering},
                    )

            # Planner — live tool + draft stream
            if control and control.cancel.is_set():
                cancelled = True
            elif not cancelled:
                yield StreamEvent(type="thinking", payload="[planner] Decomposing into tasks…\n")
                spec = runtime_state.get("spec", "") or runtime_state.get("user_request", "")
                async for ev in until_stopped(self._planner.plan_stream(spec=spec), control):
                    yield ev
                cancelled = bool(control and control.cancel.is_set())
                if not cancelled:
                    tasks = list(self._planner.last_result)
                    if not tasks:
                        fallback = (spec or runtime_state.get("user_request", "")).strip()
                        tasks = [fallback] if fallback else ["Resolve user request end-to-end."]
                    runtime_state.update(
                        {
                            "tasks": tasks,
                            "current_task_index": 0,
                            "retry_count": 0,
                            "completed_results": [],
                        }
                    )
                    task_list = "\n".join(f"{i + 1}. {task}" for i, task in enumerate(tasks))
                    yield StreamEvent(
                        type="thinking",
                        payload=f"\n[planner] Task list ready ({len(tasks)}):\n{task_list}\n",
                    )
                yield StreamEvent(type="thinking_done", payload="")

            # Developer ↔ Reviewer loop (manual, so we can stream + cancel cleanly)
            while not cancelled:
                if control and control.cancel.is_set():
                    cancelled = True
                    break

                tasks = self._ensure_tasks(runtime_state)
                idx = self._safe_index(runtime_state)
                if idx >= len(tasks):
                    break

                async for ev in self._run_developer_live(runtime_state, control):
                    yield ev

                if runtime_state.get("error") == "cancelled" or (control and control.cancel.is_set()):
                    cancelled = True
                    break

                yield StreamEvent(type="thinking", payload="[reviewer] Checking task result…\n")
                task = tasks[idx]
                retry_count = int(runtime_state.get("retry_count", 0) or 0)
                async for ev in until_stopped(self._reviewer.review_stream(
                    spec=str(runtime_state.get("spec", "") or ""),
                    task=task,
                    developer_result=str(runtime_state.get("current_task_result", "") or ""),
                    retry_count=retry_count,
                ), control):
                    yield ev
                if control and control.cancel.is_set():
                    cancelled = True
                    break

                review = self._reviewer.last_result
                runtime_state.update(self._apply_review_result(runtime_state, review))
                status = str(runtime_state.get("reviewer_status", "") or "").strip().lower()
                feedback = str(runtime_state.get("reviewer_feedback", "") or "").strip()
                if status == "error":
                    payload = "[reviewer] Rework required."
                    if feedback:
                        payload = f"{payload}\nFeedback: {feedback}"
                    yield StreamEvent(type="thinking", payload="\n" + payload + "\n")
                else:
                    payload = "[reviewer] Task approved."
                    if feedback:
                        payload = f"{payload}\nNote: {feedback}"
                    yield StreamEvent(type="thinking", payload="\n" + payload + "\n")
                yield StreamEvent(type="thinking_done", payload="")

                # Route
                nxt = self._route_after_reviewer(runtime_state)
                if nxt == "end":
                    break

            final_content = str(runtime_state.get("final_response", "") or "").strip()
            if not final_content:
                final_content = self._compose_final_response(runtime_state)

            if cancelled:
                note = "\n\n[Interrupted by user — partial results kept in memory.]"
                if note.strip() not in final_content:
                    final_content = (final_content + note).strip()

            if final_content:
                self.memory.add_assistant(final_content)

            if cancelled:
                yield StreamEvent(type="cancelled", payload=final_content)

            if final_content:
                yield StreamEvent(type="content", payload=final_content)

            yield StreamEvent(type="done", payload=final_content)

            elapsed = time.time() - start_time
            in_tok = int(runtime_state.get("_in_tok", 0) or 0)
            out_tok = int(runtime_state.get("_out_tok", 0) or 0)
            tps = out_tok / elapsed if elapsed > 0 and out_tok else 0
            ctx_limit = self._ctx_limit or 0
            if control:
                control.update_stats(model_name=self._display_name, in_tok=in_tok, ctx_limit=ctx_limit)
            stats = {
                "elapsed": round(elapsed, 2),
                "tps": round(tps, 1),
                "ctx_limit": ctx_limit,
                "in_tok": in_tok,
                "out_tok": out_tok,
                "model": self._display_name,
                "cancelled": cancelled,
            }
            yield StreamEvent(type="stats", payload=stats)

        except Exception as exc:
            # Keep whatever we have in memory if anything useful was produced
            partial = str(runtime_state.get("final_response", "") or "").strip()
            if not partial:
                partial = self._compose_final_response(runtime_state)
            if partial:
                self.memory.add_assistant(partial + f"\n\n[Stopped with error: {exc}]")
            yield StreamEvent(type="error", payload=words(exc))
        finally:
            self._live_control = None


MODEL_CLASS = OrchestratorModel
