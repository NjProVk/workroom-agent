"""Per-call cancellation and cleanup of owned local subprocesses."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
from dataclasses import dataclass, field
import os
import signal
import subprocess
import threading
from typing import Callable


@dataclass
class ToolCallControl:
    call_id: str
    name: str
    loop: asyncio.AbstractEventLoop
    stop_requested: threading.Event = field(default_factory=threading.Event)
    stop_signal: asyncio.Event = field(default_factory=asyncio.Event)
    reason: str = ""
    # A command in the foreground can go on in the background at the user's word: movable while it is waited for.
    movable: bool = False
    # It only waits for something that goes on without it (task_wait): a message for the agent may end the wait.
    waits: bool = False
    move_requested: threading.Event = field(default_factory=threading.Event)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _cleanups: dict[object, Callable[[], None]] = field(default_factory=dict)
    cleanup_notes: list[str] = field(default_factory=list)

    def request_stop(self, reason: str) -> None:
        with self._lock:
            if self.stop_requested.is_set():
                return
            self.reason = reason
            self.stop_requested.set()
        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.stop_signal.set)

    def register_cleanup(self, callback):
        token = object()
        with self._lock:
            stopped = self.stop_requested.is_set()
            if not stopped:
                self._cleanups[token] = callback
        # Covers cancellation just before a worker spawned/registered its process.
        if stopped:
            callback()

        def unregister():
            with self._lock:
                self._cleanups.pop(token, None)
        return unregister

    def cleanup(self):
        with self._lock:
            callbacks = list(self._cleanups.values())
            self._cleanups.clear()
        for callback in callbacks:
            try:
                callback()
            except Exception as exc:
                self.cleanup_notes.append(f"Cleanup failed: {exc}")


_current_tool_call: ContextVar[ToolCallControl | None] = ContextVar("current_tool_call", default=None)


def _descendants(process: subprocess.Popen) -> list:
    """The processes the command started, while it still runs (needs psutil; none without it)."""
    try:
        import psutil
        return psutil.Process(process.pid).children(recursive=True)
    except Exception:
        return []


def stop_process_tree(process: subprocess.Popen) -> None:
    """Only target the process created by this tool; never kill by executable name.
    Returns once the command and the processes it started have exited."""
    children = _descendants(process) if process.poll() is None else []
    _stop_tree(process)
    if children:
        import psutil
        # The kill reaches the children at once, but they may need a moment to be gone.
        psutil.wait_procs(children, timeout=3)


def _stop_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        if process.poll() is not None:
            return
        result = subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode and process.poll() is None:
            raise RuntimeError(f"Could not stop command process tree (PID {process.pid})")
    else:
        # run_command starts its shell in a new session, so this group belongs to it.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            # No group of its own (started some other way): the process itself, or it would live on.
            if process.poll() is not None:
                return
            try:
                process.kill()
            except ProcessLookupError:
                return
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Command process {process.pid} did not exit after termination")


def register_tool_process(process: subprocess.Popen):
    call = _current_tool_call.get()
    if call is None:
        return lambda: None

    def stop():
        stop_process_tree(process)
        call.cleanup_notes.append(f"Local command process tree stopped (PID {process.pid}).")

    return call.register_cleanup(stop)


def cancellation_message(request, call: ToolCallControl):
    from langchain_core.messages import ToolMessage

    notes = "\n".join(call.cleanup_notes)
    return ToolMessage(
        content=(
            f"SYSTEM EVENT: Tool '{call.name}' was cancelled by the user.\n"
            f"Reason: {call.reason}\n"
            "The user stopped it on purpose. Do not run it again: not unchanged, not in the background, and "
            "not as the same command through another tool. The original task is still active: go on with the "
            "rest of it without this result, or tell the user what is blocked and ask how to proceed. "
            "Cancellation does not roll back changes already made.\n"
            + (notes or "Client-side waiting was cancelled. External servers or non-cooperative "
               "workers may still be finishing the operation.")
        ),
        tool_call_id=call.call_id, name=call.name, status="error",
    )


def _consume_task(task):
    if not task.cancelled():
        task.exception()


async def run_cancellable_tool(request, handler, control):
    """Return a real tool result on user cancellation, keeping parallel calls intact."""
    raw = request.tool_call or {}
    call = ToolCallControl(str(raw.get("id") or "unknown"), str(raw.get("name") or "tool"),
                           asyncio.get_running_loop())
    control.register_tool_call(call)
    token = _current_tool_call.set(call)
    try:
        operation = asyncio.create_task(handler(request))
    finally:
        _current_tool_call.reset(token)
    stopped = asyncio.create_task(call.stop_signal.wait())
    turn_stopped = asyncio.create_task(control.cancel.wait())
    try:
        done, _ = await asyncio.wait((operation, stopped, turn_stopped), return_when=asyncio.FIRST_COMPLETED)
        if operation in done:
            return operation.result()
        if turn_stopped in done:
            call.request_stop("The user stopped the whole turn (Ctrl+P).")
        operation.cancel()
        # Cleanup callbacks are bounded (taskkill + wait); the event loop stays responsive.
        await asyncio.to_thread(call.cleanup)
        operation.add_done_callback(_consume_task)
        return cancellation_message(request, call)
    except BaseException:
        call.request_stop("The call was stopped as the turn ended.")
        operation.cancel()
        await asyncio.to_thread(call.cleanup)
        operation.add_done_callback(_consume_task)
        raise
    finally:
        stopped.cancel()
        turn_stopped.cancel()
        control.unregister_tool_call(call)
