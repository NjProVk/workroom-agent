"""MCP calls the agent runs in the background (Settings -> MCP servers, off by default).

Every MCP tool then takes one more argument, run_in_background. The call is checked and approved
as any other call of that tool, in the foreground; only the call itself goes on without the agent.
It joins the engine's background tasks, so it is one of them in every way: the app lists it
under the message field with Stop, task_output, task_wait and task_stop work on it, and the agent
is told its result when it ends, as it is told about a console command left running.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import threading
import uuid

PARAMETER = "run_in_background"
DESCRIPTION = ("Run this call in the background: you get a task_id at once and go on working; when the call "
               "ends you are told its result automatically. task_output(task_id) looks in on it, task_wait(task_id) "
               "waits for it, task_stop(task_id) cancels it. Use it for a slow call whose result the next step "
               "does not need.")
PROMPT = ("## MCP calls in the background\n"
          "Every MCP tool takes run_in_background: true. The call is approved as usual, then runs on without you: "
          "you get a task_id at once and are told its result when it ends, as with a console command left running "
          "in the background. Use it for slow MCP calls (a long search, a build, a crawl) when you can work on "
          "something else meanwhile; call normally when the next step needs the result.")
TIMEOUT = 3600  # an MCP call left running longer than an hour is cancelled
# Set while the outer call (already approved) reaches the MCP server: start it in the background.
LAUNCH = contextvars.ContextVar("desktop_mcp_background", default=None)


def offers(schema) -> bool:
    """A tool can take the argument unless it has one of that name itself."""
    return isinstance(schema, dict) and PARAMETER not in (schema.get("properties") or {})


def with_parameter(schema: dict) -> dict:
    return {**schema, "type": schema.get("type", "object"),
            "properties": {**(schema.get("properties") or {}), PARAMETER: {"type": "boolean", "description": DESCRIPTION}}}


class CallProcess:
    """Stands in for the process of a background command, for an MCP call."""
    pid = None

    def __init__(self):
        self.returncode = None
        self.finished = threading.Event()
        self.loop = None
        self.future = None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.finished.wait(timeout)
        return self.returncode

    def cancel(self):
        loop, future = self.loop, self.future
        if loop is not None and future is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(future.cancel)
            except RuntimeError:
                pass  # the loop has just ended: the call is over anyway


def text_of(result) -> str:
    """The call's result as the agent reads it in the task's output."""
    if isinstance(result, tuple) and len(result) == 2:
        result = result[0]  # (content, artifact)
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        parts = []
        for item in result:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif isinstance(item, dict) and item.get("type") in {"image", "image_url"}:
                parts.append("[An image is not kept in a background result; call the tool without run_in_background to see it.]")
            else:
                parts.append(item if isinstance(item, str) else json.dumps(item, ensure_ascii=False, default=str))
        return "\n".join(parts)
    return json.dumps(result, ensure_ascii=False, default=str) if not hasattr(result, "content") else str(result.content)


def start(call, label: str, timeout: float = TIMEOUT) -> str:
    """Start call (a function returning the coroutine of the MCP call) as a background task."""
    from agent_sim.core.background_tasks import BackgroundTask, background_tasks
    from agent_sim.core.tool_results import get_session_dir

    install()
    with background_tasks._lock:
        if sum(not task.done.is_set() for task in background_tasks.tasks.values()) >= 20:
            return "Error: background task limit (20) reached; stop or wait for an existing task."
        identifier = uuid.uuid4().hex[:12]
        folder = get_session_dir() / "background-tasks"
        folder.mkdir(parents=True, exist_ok=True)
        output = folder / (identifier + ".txt")
        output.write_text("", encoding="utf-8")
        task = BackgroundTask(identifier, CallProcess(), output, timeout, label=str(label)[:500])
        background_tasks.tasks[identifier] = task
    context = contextvars.copy_context()
    threading.Thread(target=context.run, args=(run, task, call), daemon=True,
                     name="agent-sim-mcp-" + identifier).start()
    note = ("The MCP call runs on while you work. " + ("You will be told automatically when it ends, with its result. "
            if background_tasks.notifies else "") + "To wait for it like a normal call, use task_wait(task_id); to look "
            "in on it, task_output(task_id); to cancel it, task_stop(task_id).")
    return json.dumps({"task_id": identifier, "status": "running", "output_file": str(output),
                       "timeout_seconds": timeout, "note": note})


def run(task, call):
    from agent_sim.core.background_tasks import background_tasks

    LAUNCH.set(None)  # the call itself reaches the server now
    process = task.process
    loop = asyncio.new_event_loop()

    async def bounded():
        return await asyncio.wait_for(call(), task.timeout)

    try:
        process.loop = loop
        process.future = loop.create_task(bounded())
        try:
            text = text_of(loop.run_until_complete(process.future))
            task.output.write_text(text, encoding="utf-8")
            # How the engine reports an MCP tool that failed or a server that is gone.
            failed = text.startswith(("Error:", "Error executing", "Tool call denied")) or (
                text.startswith("Tool '") and " failed with an error " in text[:300])
            process.returncode = 1 if failed else 0
            with background_tasks._lock:
                if task.status == "running":
                    task.status = "error" if failed else "completed"
        except asyncio.TimeoutError:
            process.returncode = 1
            task.status = "timeout"
            task.output.write_text(f"The MCP call did not end within {task.timeout:g}s and was cancelled.", encoding="utf-8")
        except asyncio.CancelledError:
            process.returncode = 1
            task.status = "stopped"
            task.output.write_text("The MCP call was cancelled.", encoding="utf-8")
        except Exception as exc:
            process.returncode = 1
            task.status, task.error = "error", f"{type(exc).__name__}: {exc}"
            task.output.write_text(task.error, encoding="utf-8")
    finally:
        process.finished.set()
        task.done.set()
        try:
            loop.close()
        except Exception:
            pass
        # As the engine does when a background command ends.
        with background_tasks._lock:
            finished = [key for key, value in background_tasks.tasks.items() if value.done.is_set()]
            for key in finished[:-100]:
                background_tasks.tasks.pop(key, None)
            listeners = list(background_tasks.listeners)
        for listener in listeners:
            try:
                listener(task)
            except Exception:
                pass


def install():
    """task_stop and the app's Stop button cancel an MCP call; a command is stopped as before."""
    from agent_sim.core.background_tasks import background_tasks

    if getattr(background_tasks.stop, "desktop_mcp", False):
        return
    original = background_tasks.stop

    def stop(task_id):
        task = background_tasks.tasks.get(task_id)
        if task is None or not isinstance(task.process, CallProcess):
            return original(task_id)
        if task.done.is_set():
            return f"Task {task_id} already finished ({task.status})."
        task.status = "stopped"
        task.process.cancel()
        task.done.wait(3)
        return f"Stopped task {task_id}; the MCP call was cancelled."

    stop.desktop_mcp = True
    background_tasks.stop = stop


def launcher(tool):
    """The MCP tool as the engine's wrapper sees it: when the call in progress was asked to run in
    the background, reaching the server starts it there and answers with the task at once."""
    from agent_sim.mcp_client import client

    def label(arguments):
        text = json.dumps(arguments, ensure_ascii=False, default=str)
        return f"MCP {LAUNCH.get()}" + (" " + text[:300] if arguments else "")

    def invoke(**arguments):
        if LAUNCH.get() is None:
            return tool.invoke(arguments)
        return start(lambda: client._ainvoke_mcp_safe(tool, arguments), label(arguments))

    async def ainvoke(**arguments):
        if LAUNCH.get() is None:
            return await tool.ainvoke(arguments)
        return start(lambda: client._ainvoke_mcp_safe(tool, arguments), label(arguments))

    return tool.model_copy(update={"func": invoke, "coroutine": ainvoke})
