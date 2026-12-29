"""Shared control plane for cancel / mid-run user steering."""
from __future__ import annotations

from agent_sim.core.i18n import t

import asyncio
import queue
import threading
from typing import Callable
from dataclasses import dataclass, field
from contextlib import contextmanager
from contextvars import ContextVar, copy_context


async def end_task(task: asyncio.Task) -> None:
    """Ends a task that only went along with a turn, and waits for it. That whoever waits is told to end meanwhile (Ctrl+C pressed once more,
    and the program itself ends) is not taken for the task's own end."""
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            raise
    except Exception:
        pass


@dataclass
class RunControl:
    """Signals between console input and model stream loops.

    - cancel (Ctrl+P, Ctrl+C): stop current turn, keep partial memory
    - stop tool (Ctrl+K): cancel only the latest active call, continue the turn
    - inject (Enter): deliver steering like a tool result
    """

    cancel: asyncio.Event = field(default_factory=asyncio.Event)
    # Thread-safe: key thread (msvcrt) writes here; async loops drain it.
    _inject_sync: queue.Queue[str] = field(default_factory=queue.Queue)
    running: bool = False
    model_name: str = ""
    ctx_used: int = 0
    ctx_limit: int = 0
    status_text: str = ""
    partial_content: str = ""
    cancelled: bool = False
    injected_count: int = 0
    # Somebody wrote to the agent, and the message waits for its step to end: a call that only waits for what goes on
    # without it (task_wait, a pause) ends now, for nothing is cut off by that.
    message_waiting: bool = False
    # Whether the mode reads messages while it works. Others wait for the answer to end (left_over).
    takes_messages: bool = True
    # What was typed while the agent worked and has not reached it: the draft, and messages sent after its last step.
    draft: str = ""
    left_over: list[str] = field(default_factory=list)
    # How the last turn ended: "" with an answer, else "error", "cancelled", or the reason it has none (too_long, empty...).
    outcome: str = ""
    ui_mode: str = "classic"
    runtime_command_handler: Callable[[str], str | None] | None = field(default=None, repr=False)
    # Told when a model request waits to be repeated (model_retry): the server's limit or trouble.
    on_model_retry: Callable[[dict], None] | None = field(default=None, repr=False)
    # Told once when the model does not take a field of the request the user set (chat_client).
    on_field_refused: Callable[[str], None] | None = field(default=None, repr=False)
    # Told once when the server turned a picture away: the model goes on without seeing it (chat_client).
    on_vision_refused: Callable[[], None] | None = field(default=None, repr=False)
    _tool_calls: dict = field(default_factory=dict, repr=False)
    _tool_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _loop: asyncio.AbstractEventLoop | None = field(default=None, repr=False)

    def reset_for_turn(self) -> None:
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None
        self.cancel = asyncio.Event()
        self._inject_sync = queue.Queue()
        self.running = True
        self.cancelled = False
        self.injected_count = 0
        self.message_waiting = False
        self.partial_content = ""
        self.outcome = ""
        self.status_text = t("keys.hint")

    def finish(self) -> None:
        self.running = False
        self.status_text = ""

    def request_cancel(self) -> None:
        self.cancelled = True
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self.cancel.set)
        else:
            self.cancel.set()

    def register_tool_call(self, call) -> None:
        with self._tool_lock:
            self._tool_calls[id(call)] = call

    def unregister_tool_call(self, call) -> None:
        with self._tool_lock:
            self._tool_calls.pop(id(call), None)

    def tools_running(self) -> bool:
        with self._tool_lock:
            return bool(self._tool_calls)

    def request_tool_cancel(self, reason: str = "The user stopped the tool (Ctrl+K).") -> str:
        with self._tool_lock:
            active = [call for call in self._tool_calls.values() if not call.stop_requested.is_set()]
            call = active[-1] if active else None
        if call is None:
            return f"{t('system')} {t('cancel.nothing')}"
        call.request_stop(reason)
        return f"{t('system')} {t('cancel.requested', name=call.name)}"

    def _movable(self):
        with self._tool_lock:
            return next((call for call in reversed(list(self._tool_calls.values()))
                         if call.movable and not call.move_requested.is_set() and not call.stop_requested.is_set()), None)

    def can_move(self) -> bool:
        """Whether a command runs in the foreground that the user may send to the background."""
        return self._movable() is not None

    def request_tool_background(self) -> bool:
        """The latest such command goes on in the background, and the turn goes on without it. False when there is none."""
        call = self._movable()
        if call is not None:
            call.move_requested.set()
        return call is not None

    def handle_runtime_command(self, text: str) -> str | None:
        if self.runtime_command_handler is not None:
            return self.runtime_command_handler(text)
        if text.strip().split(maxsplit=1)[:1] == ["/stop-tool"]:
            parts = text.strip().split(maxsplit=1)
            return self.request_tool_cancel(parts[1] if len(parts) > 1 else "Stopped by the user.")
        return None

    def say(self, text: str) -> str:
        """What was typed and sent while the agent works: a command is carried out, anything else is a message for the agent.
        Returns the line that tells the person what became of it."""
        response = self.handle_runtime_command(text)
        if response is not None:
            return response
        self.push_inject(text)
        return "↳ " + t("keys.added" if self.takes_messages and not self.cancelled else "keys.queued", text=text)

    def push_inject(self, text: str) -> None:
        """Called from keyboard thread — must be thread-safe."""
        text = (text or "").strip()
        if text:
            self._inject_sync.put(text)

    def ctx_percent(self) -> float | None:
        if self.ctx_limit <= 0:
            return None
        return min(100.0, 100.0 * max(0, self.ctx_used) / self.ctx_limit)

    def toolbar_parts(self) -> list[tuple[str, str]]:
        parts: list[tuple[str, str]] = []
        model = self.model_name or "?"
        parts.append(("class:toolbar-model", f" {model} "))
        if self.ctx_limit > 0:
            pct = self.ctx_percent() or 0.0
            parts.append(("class:toolbar-sep", "│"))
            parts.append(
                (
                    "class:toolbar-ctx",
                    f" ctx {self.ctx_used:,}/{self.ctx_limit:,} ({pct:.1f}%) ",
                )
            )
        elif self.ctx_used > 0:
            parts.append(("class:toolbar-sep", "│"))
            parts.append(("class:toolbar-ctx", f" in {self.ctx_used:,} tok "))
        if not self.running:
            from agent_sim.core.project_path import shown_folder
            parts.append(("class:toolbar-sep", "│"))
            parts.append(("class:toolbar-hint", f" {shown_folder(60)} "))
        if self.running:
            parts.append(("class:toolbar-sep", "│"))
            hint = self.status_text or t("keys.hint")
            parts.append(("class:toolbar-hint", f" {hint} "))
            from agent_sim.core.observability import session_metrics
            if session_metrics.activity:
                parts.append(("class:toolbar-hint", f" · {session_metrics.activity} "))
        return parts

    async def drain_inject(self) -> list[str]:
        items: list[str] = []
        while True:
            try:
                items.append(self._inject_sync.get_nowait())
            except queue.Empty:
                break
        if items:
            self.injected_count += len(items)
        return items

    def update_stats(
        self,
        *,
        model_name: str | None = None,
        in_tok: int | None = None,
        ctx_limit: int | None = None,
    ) -> None:
        if model_name is not None:
            self.model_name = model_name
        if in_tok is not None:
            self.ctx_used = max(0, int(in_tok))
        if ctx_limit is not None and int(ctx_limit) > 0:
            self.ctx_limit = int(ctx_limit)


_active_control: RunControl | None = None
_control_override: ContextVar[RunControl | None] = ContextVar("run_control_override", default=None)


def get_active_control() -> RunControl | None:
    return _control_override.get() or _active_control


@contextmanager
def isolated_run_control(control):
    token = _control_override.set(control)
    try:
        yield
    finally:
        _control_override.reset(token)


def set_active_control(control: RunControl | None) -> None:
    global _active_control
    _active_control = control


# How a text of the app itself begins when it comes in while the agent works (another model's advice).
APP_NOTE = "[From the app, not typed by the user:"


def format_user_steering(texts: list[str]) -> str:
    texts = [t.strip() for t in texts if t and t.strip()]
    # The app's own notes have none of the user's authority, and may well ask to finish.
    notes = "\n\n".join(t for t in texts if t.startswith(APP_NOTE))
    body = "\n\n".join(t for t in texts if not t.startswith(APP_NOTE))
    if notes:
        notes = ("SYSTEM EVENT: A note from the app, not from the user and not a new user turn. Treat it like a tool result, "
                 "and go on with the original task unless the note says otherwise.\n\n" + notes)
    if not body:
        return notes
    return (
        "SYSTEM EVENT: Mid-run user steering — NOT a new user turn and NOT task completion.\n"
        "The user interrupted you to correct course. Treat this exactly like a tool result.\n"
        "Mandatory:\n"
        "- Do NOT produce a final answer just because you received this.\n"
        "- Do NOT only acknowledge. A short reply with no further work is a failure.\n"
        "- Apply the correction below and CONTINUE the original task.\n"
        "- Keep using tools until the original task is actually finished.\n"
        "- Only then give a final answer, incorporating this guidance.\n"
        "- Never call a tool named user_steering; the system injects it.\n\n"
        f"{body}"
    ) + ("\n\n" + notes if notes else "")


def absorb_graph_messages(messages: list, event_data: object) -> None:
    """Append new messages from a LangGraph `updates` payload onto `messages`."""
    if not isinstance(event_data, dict):
        return
    from langchain_core.messages import BaseMessage, RemoveMessage
    from langgraph.graph.message import REMOVE_ALL_MESSAGES

    for update in event_data.values():
        if not isinstance(update, dict):
            continue
        for msg in update.get("messages", []) or []:
            if isinstance(msg, RemoveMessage) and msg.id == REMOVE_ALL_MESSAGES:
                # Compaction replaced the whole history; what follows is the new one.
                messages.clear()
            elif isinstance(msg, BaseMessage):
                # The same message once more is its corrected form (a call recovered from the text, or
                # a broken one made whole): it takes the place of the first, as in the graph itself.
                same = next((index for index in range(len(messages) - 1, max(-1, len(messages) - 12), -1)
                             if msg.id and messages[index].id == msg.id), None)
                if same is None:
                    messages.append(msg)
                else:
                    messages[same] = msg


def apply_user_steering(
    messages: list,
    steering: str,
    *,
    partial_content: str = "",
) -> list:
    """Resume after inject: steering arrives as a synthetic tool result, not a HumanMessage.

    A trailing HumanMessage looks like a new user turn, so the model wraps up and
    answers immediately. After a ToolMessage the agent loop continues working.
    """
    import uuid

    from langchain_core.messages import AIMessage, ToolMessage

    out = list(messages)
    draft = (partial_content or "").strip()

    if out:
        # The step's own calls: the last assistant message, even when some of its calls already have
        # results after it. Every call left without one gets one, or the next request is refused by
        # servers that check the history (and the model sees calls that never ended).
        last = next((message for message in reversed(out) if isinstance(message, AIMessage)), None)
        pending = (getattr(last, "tool_calls", None) or []) if last is not None else []
        if pending:
            answered = {
                getattr(m, "tool_call_id", None)
                for m in out
                if isinstance(m, ToolMessage)
            }
            for tc in pending:
                if isinstance(tc, dict):
                    tid = tc.get("id")
                    name = tc.get("name") or "tool"
                else:
                    tid = getattr(tc, "id", None)
                    name = getattr(tc, "name", "tool") or "tool"
                if tid and tid not in answered:
                    if name == "read_file":
                        # Its text has reached nobody: "unchanged since last read" would send the model to look for it.
                        from agent_sim.tools.file_tools import clear_read_cache
                        clear_read_cache()
                    out.append(
                        ToolMessage(
                            content=(
                                "[Interrupted by a message from the user before this call finished: "
                                "it may not have run, or only in part. Check, and call it again if still needed.]"
                            ),
                            tool_call_id=str(tid),
                            name=str(name),
                        )
                    )

    if out and isinstance(out[-1], AIMessage) and not getattr(out[-1], "tool_calls", None):
        prev = str(getattr(out[-1], "content", "") or "").strip()
        if prev and not draft:
            draft = prev
        elif prev and draft and prev not in draft:
            draft = f"{prev}\n{draft}"
        out.pop()

    tid = f"user_steering_{uuid.uuid4().hex[:12]}"
    out.append(
        AIMessage(
            content="",
            tool_calls=[
                {
                    "id": tid,
                    "name": "user_steering",
                    "args": {"source": "user"},
                    "type": "tool_call",
                }
            ],
        )
    )
    body = steering
    if draft:
        body = (
            f"{steering}\n\n"
            "Interrupted assistant draft (not a finished answer — "
            "revise and continue, do not wrap up):\n"
            f"{draft}"
        )
    out.append(ToolMessage(content=body, tool_call_id=tid, name="user_steering"))
    return out


def apply_tool_error(
    messages: list,
    error_text: str,
    *,
    tool_name: str = "mcp",
) -> list:
    """Resume after a crashed tool: unanswered tool_calls get the error as a ToolMessage.

    If there is no pending call, inject a synthetic error result so the model can continue.
    """
    import uuid

    from langchain_core.messages import AIMessage, ToolMessage

    out = list(messages)
    filled = False
    if out:
        # The step's own calls: the last assistant message, even when some of its calls already have
        # results after it. Every call left without one gets one, or the next request is refused by
        # servers that check the history (and the model sees calls that never ended).
        last = next((message for message in reversed(out) if isinstance(message, AIMessage)), None)
        pending = (getattr(last, "tool_calls", None) or []) if last is not None else []
        if pending:
            answered = {
                getattr(m, "tool_call_id", None)
                for m in out
                if isinstance(m, ToolMessage)
            }
            for tc in pending:
                if isinstance(tc, dict):
                    tid = tc.get("id")
                    name = tc.get("name") or tool_name
                else:
                    tid = getattr(tc, "id", None)
                    name = getattr(tc, "name", tool_name) or tool_name
                if tid and tid not in answered:
                    out.append(
                        ToolMessage(
                            content=error_text,
                            tool_call_id=str(tid),
                            name=str(name),
                        )
                    )
                    filled = True
    if filled:
        return out

    tid = f"tool_error_{uuid.uuid4().hex[:12]}"
    out.append(
        AIMessage(
            content="",
            tool_calls=[
                {
                    "id": tid,
                    "name": tool_name,
                    "args": {"error": True},
                    "type": "tool_call",
                }
            ],
        )
    )
    out.append(ToolMessage(content=error_text, tool_call_id=tid, name=tool_name))
    return out


STOP_GRACE = 0.3   # seconds a closed model request may take to end
TOOL_GRACE = 1.5   # and tools that are being stopped (a command's processes are killed)


async def until_stopped(stream, control):
    """The stream's events until the user stops the turn.

    A loop over the stream itself sees the stop only with the next event, and a model that reads a
    long prompt or thinks in silence sends none for a while. Here the wait ends at once: the request
    is closed, and what is left of it ends by itself."""
    if control is None:
        async for event in stream:
            yield event
        return
    iterator, context = stream.__aiter__(), copy_context()
    stopped = asyncio.ensure_future(control.cancel.wait())
    step = None
    try:
        while not control.cancel.is_set():
            # Always the same context: the stream sets and resets its variables across events.
            step = asyncio.create_task(_next(iterator), context=context)
            await asyncio.wait({step, stopped}, return_when=asyncio.FIRST_COMPLETED)
            if not step.done():
                return
            try:
                event = step.result()
            except StopAsyncIteration:
                return
            step = None
            yield event
    finally:
        stopped.cancel()
        if step is not None and not step.done():
            step.cancel()
            await asyncio.wait({step}, timeout=TOOL_GRACE if control.tools_running() else STOP_GRACE)
            step.add_done_callback(_forget)
        elif step is None and hasattr(iterator, "aclose"):
            # Between two events: closed without keeping the turn waiting for it.
            asyncio.create_task(_close(iterator), context=context).add_done_callback(_forget)


async def _next(iterator):
    return await iterator.__anext__()


async def _close(iterator):
    await iterator.aclose()


def _forget(task):
    if not task.cancelled():
        task.exception()
