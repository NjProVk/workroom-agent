"""Restartable MCP connections, each with its own task-owned transport lifetime."""
from __future__ import annotations

import asyncio
import atexit
from contextlib import AsyncExitStack
from contextvars import ContextVar
import inspect
import os
import re
import threading
import time
import uuid

from langchain_core.tools import StructuredTool

from agent_sim.core.tool_search import switched_off_note
from agent_sim.mcp_client import given_files, known_tools
from agent_sim.mcp_client.error_output import ErrorOutput, listen
from agent_sim.mcp_client.tool_prints import definition

# How long one tool call may take before the agent gets an error instead of waiting for ever (a
# server that hangs would otherwise hold the turn, and an unattended task would never end). An
# hour, as for a call run in the background, so that those keep their own limit. A server's own
# "call_timeout" (seconds) in mcp_servers.json, or AGENT_SIM_MCP_CALL_TIMEOUT, sets another;
# 0 means none.
CALL_TIMEOUT = 3600.0

# How long a chat's start waits for the servers it knows nothing of, in seconds; they go on starting beside it. A
# server's own "start_timeout" (seconds, 0 for not at all) in its settings sets another; a server that is given more
# than the usual limit there is not given up before that either.
PATIENCE = 15.0
# Told the names of the servers a start still waits for and for how many seconds at most, at its beginning and as each
# comes up, and [] at the end. Set by a host program that shows it.
WAITING = None


# What a server is told with a call beside its arguments (the request's _meta): server name -> a
# function asked in the caller's own context, where it can see which agent calls. Empty by default.
CALL_META: dict = {}
_META: ContextVar = ContextVar("mcp_call_meta", default=None)


def tell_meta(session):
    """The session's calls carry the _meta of the call being made."""
    plain = session.call_tool

    async def call_tool(*args, **kwargs):
        meta = _META.get()
        return await plain(*args, **({"meta": meta, **kwargs} if meta else kwargs))

    session.call_tool = call_tool


# Servers told that a call was given up (notifications/cancelled), by name: they undo what it began. The SDK's client
# only stops waiting. Empty by default.
TELLS_STOP: set = set()


def tell_stop(session):
    plain = session.send_request

    async def send_request(request, *args, **kwargs):
        number = session._request_id  # the one this request takes
        try:
            return await plain(request, *args, **kwargs)
        except asyncio.CancelledError:
            from mcp.types import CancelledNotification, CancelledNotificationParams, ClientNotification
            word = CancelledNotificationParams(requestId=number, reason="timed out" if _LATE.get()() else "the user stopped it")
            told = asyncio.ensure_future(session.send_notification(ClientNotification(CancelledNotification(method="notifications/cancelled", params=word))))
            _TOLD.add(told)
            told.add_done_callback(_TOLD.discard)
            raise

    session.send_request = send_request


_LATE: ContextVar = ContextVar("mcp_call_late", default=lambda: False)  # whether the call's own time limit gave it up
_TOLD: set = set()


def start_timeout(config) -> float | None:
    """The server's own setting, or None."""
    try:
        seconds = float((config or {}).get("start_timeout"))
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def call_timeout(config) -> float | None:
    for value in ((config or {}).get("call_timeout"), os.environ.get("AGENT_SIM_MCP_CALL_TIMEOUT")):
        if value is None or str(value).strip() == "":
            continue
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            continue
        return seconds if seconds > 0 else None
    return CALL_TIMEOUT


def reason(exc, words="", config=None) -> str:
    """Why a server did not start: what broke inside the groups the library wraps it in, and the server's last words."""
    found = [exc]
    while any(isinstance(one, BaseExceptionGroup) for one in found):
        found = [inner for one in found for inner in (one.exceptions if isinstance(one, BaseExceptionGroup) else (one,))]
    if words and all(type(one).__name__ in {"McpError", "ClosedResourceError", "BrokenResourceError", "BrokenPipeError"} for one in found):
        return f"The server stopped: {words}"
    told = "; ".join(dict.fromkeys(f"{type(one).__name__}: {one}" for one in found))
    if any(isinstance(one, FileNotFoundError) for one in found) and (config or {}).get("command"):
        told = f"{config['command']}: {told}"
    return told + (f" ({words})" if words else "")


def _say_if_failed(starting):
    line = "" if starting.cancelled() or starting.exception() else str(starting.result())
    if line.startswith("Error"):
        print(line)


class MCPManager:
    def __init__(self, servers, require_confirmation=True, *, client_factory=None, timeout=60, marks=None, folders=None):
        """marks: server -> its known_tools.mark(). Nothing is kept of a server without one. folders: server -> the folder it is told of."""
        self.servers = dict(servers)
        self.require_confirmation = require_confirmation
        self.client_factory = client_factory
        self.timeout = timeout
        self.identifier = uuid.uuid4().hex
        self._states = {name: {"status": "stopped", "error": "", "tools": {}} for name in servers}
        self._tasks, self._stops, self._locks = {}, {}, {}
        self._names, self._wrapped = {}, {}
        self._offered = {}  # server -> its tools as last published, in its own order
        self._up, self._said = set(), {}
        self.marks, self.folders, self._closing = dict(marks or {}), dict(folders or {}), False
        self._initial_collisions = set()
        self._snapshot_lock = threading.RLock()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, name="mcp-runtime", daemon=True)
        self._thread.start()
        atexit.register(self.close)

    def _run(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()
        self._loop.close()

    def submit(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop)

    def resolve(self, name):
        """A server by its name, in any case. A model often writes "system-master" for
        "system_master" (or the other way round), so dashes, underscores and spaces count as one
        when that leaves a single server."""
        wanted = str(name or "").strip().casefold()
        exact = next((key for key in self.servers if key.casefold() == wanted), None)
        if exact is not None:
            return exact
        loose = re.sub(r"[-_\s]+", "_", wanted)
        found = [key for key in self.servers if re.sub(r"[-_\s]+", "_", key.casefold()) == loose]
        return found[0] if len(found) == 1 else None

    def status(self):
        with self._snapshot_lock:
            return "[MCP]\n" + "\n".join(
                f"{name}: {state['status']} ({len(state['tools'])} tools)"
                + (f" — {state['error']}" if state["error"] else "")
                for name, state in self._states.items()) + switched_off_note()

    def tools(self):
        """In the order of the servers and of what each offers, however they came up: the next start gives the same list."""
        with self._snapshot_lock:
            return [self._wrapped[self._names[server, name]]
                    for server, state in self._states.items() for name in self._offered.get(server, ())
                    if (server, name) in self._names and (state["status"] != "ready" or name in state["tools"])]

    def limit(self, name) -> float:
        """How long the server may take before it is given up."""
        return max(self.timeout, start_timeout(self.servers.get(name)) or 0)

    async def start(self, patience=PATIENCE, known=True):
        """Start them all, side by side, and wait for those this chat knows nothing of. A server seen before comes up while
        the chat goes on: its tools are offered as they were, and one that did not start last time offers none yet.
        known=False waits for every one of them until it is up or given up."""
        waited, began, until = {}, time.monotonic(), {}
        for name in self.servers:
            seen = known_tools.read(name, self.marks[name], self.folders.get(name, "")) if known and name in self.marks else None
            offered = seen["tools"] if seen else None
            self._state(name, status="starting", tools={tool.name: tool for tool in offered or ()})
            starting = self.submit(self._restart(name, offered))
            own = start_timeout(self.servers[name])
            until[name] = began + (self.limit(name) + 1 if not known else patience if own is None else own)
            if seen is None and until[name] > began:
                waited[asyncio.wrap_future(starting)] = name
            else:
                starting.add_done_callback(_say_if_failed)
        while waited:
            if WAITING is not None:
                WAITING(list(waited.values()), max(until[name] for name in waited.values()) - time.monotonic())
            left = min(until[name] for name in waited.values()) - time.monotonic()
            done, _ = await asyncio.wait(waited, timeout=max(0, left), return_when=asyncio.FIRST_COMPLETED)
            for one in done:
                del waited[one]
                print(one.result())
            for one, name in list(waited.items()):
                if until[name] <= time.monotonic():
                    del waited[one]
                    print(f"[MCP] {name}: still starting, the chat goes on without it")
        if WAITING is not None:
            WAITING([], 0)

    def finalize_initial_tools(self):
        """Keep the existing startup contract: namespace both sides of collisions."""
        from collections import Counter
        with self._snapshot_lock:
            counts = Counter(name for state in self._states.values() for name in state["tools"])
            self._initial_collisions = {name for name, count in counts.items() if count > 1}
            self._names.clear()
            self._wrapped.clear()
            for server, state in self._states.items():
                self._publish(server, list(state["tools"].values()))

    def _state(self, name, **updates):
        with self._snapshot_lock:
            self._states[name].update(updates)

    async def _serve(self, name, ready, offered=None):
        """Open AND close AnyIO cancel scopes in the same task, even on failure."""
        from agent_sim.mcp_client.client import _prepare_mcp_servers
        factory = self.client_factory
        if factory is None:
            from langchain_mcp_adapters.client import MultiServerMCPClient
            factory = MultiServerMCPClient
        said = self._said[name] = None
        try:
            cfg = _prepare_mcp_servers({name: self.servers[name]})[name]
            for own in ("call_timeout", "start_timeout"):  # the engine's own settings, not the transport's
                cfg.pop(own, None)
            async with AsyncExitStack() as stack:
                # Support both the persistent legacy API and the session API.
                if hasattr(factory, "connect_to_server"):
                    client = await stack.enter_async_context(factory({}))
                    await client.connect_to_server(name, **cfg)
                    raw = client.get_tools()
                    if inspect.isawaitable(raw):
                        raw = await raw
                else:
                    from langchain_mcp_adapters.tools import load_mcp_tools
                    client = factory({name: cfg})
                    if cfg.get("transport") == "stdio":
                        said = self._said[name] = ErrorOutput()
                        listen(said)
                    session = await stack.enter_async_context(client.session(name))
                    if said is not None:
                        said.started()
                    if name in CALL_META:
                        tell_meta(session)
                    if name in TELLS_STOP:
                        tell_stop(session)
                    given_files.keep(session)
                    raw = await load_mcp_tools(session)
                self._state(name, status="ready", error="", tools={tool.name: tool for tool in raw})
                if [known_tools.shown(tool) for tool in raw] != [known_tools.shown(tool) for tool in offered or ()]:
                    self._publish(name, raw)
                if name in self.marks:
                    known_tools.came_up(name, self.marks[name], raw, self.folders.get(name, ""))
                self._up.add(name)
                ready.set_result(True)
                await self._stops[name].wait()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            words = await asyncio.to_thread(said.last_words, self.servers.get(name)) if said is not None and name not in self._up else ""
            self._state(name, status="failed", error=reason(exc, words, self.servers.get(name)), tools={})
            if name in self.marks and name not in self._up:
                known_tools.did_not_start(name, self.marks[name])
        finally:
            self._up.discard(name)
            if said is not None:
                said.started()
            with self._snapshot_lock:
                if self._states[name]["status"] == "ready":
                    self._states[name].update(status="stopped", tools={})
            if not ready.done():
                ready.set_result(False)

    def _publish(self, server, raw):
        from agent_sim.core.tool_meta import BUILTIN_TOOL_META
        from agent_sim.mcp_client.client import wrap_mcp_tool
        from agent_sim.mcp_client.allow_list import register_mcp_tool
        with self._snapshot_lock:
            self._offered[server] = [tool.name for tool in raw]
            for tool in raw:
                if tool.name == "ask_user":
                    continue  # the engine asks the user itself (tools/ask_user_tool.py)
                key = (server, tool.name)
                if key not in self._names:
                    exposed = tool.name
                    if exposed in self._initial_collisions or (exposed in BUILTIN_TOOL_META and exposed != "ask_user") or exposed in self._names.values():
                        exposed = re.sub(r"[^a-zA-Z0-9_-]", "_", server) + "__" + tool.name
                    base, suffix = exposed, 2
                    while exposed in self._names.values() or (exposed in BUILTIN_TOOL_META and exposed != "ask_user"):
                        exposed = f"{base}_{suffix}"
                        suffix += 1
                    # Keep published names stable across reconnects and collisions.
                    self._names[key] = exposed
                exposed = self._names[key]
                proxy = self._proxy(server, tool)
                wrapped = wrap_mcp_tool(proxy, self.require_confirmation, server, exposed)
                self._wrapped[exposed] = wrapped.model_copy(update={"metadata": {
                    **(wrapped.metadata or {}), "mcp_manager": self.identifier}})
                register_mcp_tool(server, tool.name)

    def _proxy(self, server, tool):
        original_name = tool.name

        def call(kwargs):
            meta = CALL_META[server]() if server in CALL_META else None
            return self.submit(self._invoke(server, original_name, kwargs, meta, tool))

        def invoke(**kwargs):
            return call(kwargs).result()

        async def ainvoke(**kwargs):
            return await asyncio.wrap_future(call(kwargs))

        return StructuredTool(name=tool.name, description=tool.description, args_schema=tool.args_schema,
                              metadata=tool.metadata, func=invoke, coroutine=ainvoke)

    async def _invoke(self, server, name, args, meta=None, shown=None):
        """shown: the tool as the model saw it when it made the call."""
        _META.set(meta)  # this call's own task: nothing to set back
        state = self._states[server]
        if state["status"] in {"starting", "restarting"}:
            async with self._locks.setdefault(server, asyncio.Lock()):  # held until it is up or has failed
                pass
        tool = state["tools"].get(name)
        if state["status"] != "ready" or tool is None:
            return (f"Error: MCP '{server}' tool '{name}' is unavailable ({state['status']}). "
                    f"{state['error']} Use mcp_restart(server_name={server!r}), then tool_search to refresh schemas.")
        if shown is not None and shown is not tool and definition(shown) != definition(tool):
            return (f"Error: '{name}' of MCP '{server}' has changed since it was described to you, so nothing was done. "
                    "Look at its present description and parameters and make the call again.")
        limit = call_timeout(self.servers.get(server))
        deadline = asyncio.timeout(limit)
        _LATE.set(deadline.expired)
        try:
            async with deadline:
                return await tool.ainvoke(args)
        except Exception as exc:
            if isinstance(exc, TimeoutError) and deadline.expired():
                self._state(server, error=f"Last call: {name} timed out after {limit:g} s")
                return (f"Error: MCP '{server}' tool '{name}' did not answer within {limit:g} s, so the call was "
                        f"given up. The server may be stuck: mcp_restart(server_name={server!r}) restarts it. "
                        "A slower tool can be given more time with call_timeout in its server's settings.")
            from agent_sim.core.tool_errors import format_tool_error
            # An individual tool error is not proof that the whole server is dead.
            self._state(server, error=f"Last call: {type(exc).__name__}: {exc}")
            return format_tool_error(name, exc) + f"\nIf the connection is broken, use mcp_restart(server_name={server!r})."

    async def _stop(self, name):
        task = self._tasks.get(name)
        if task is None:
            return
        if task.done():
            await asyncio.gather(task, return_exceptions=True)
            self._tasks.pop(name, None)
            return
        self._stops[name].set()
        if name not in self._up:  # still starting: it would not look at the stop before it is up
            task.cancel()
            await asyncio.wait({task}, timeout=self.timeout)
            self._tasks.pop(name, None)
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), self.timeout)
        except asyncio.TimeoutError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._tasks.pop(name, None)

    async def _restart(self, name, offered=None):
        """offered: its tools from before, which stay on offer while it starts."""
        from agent_sim.core.subagents import _definition
        definition = _definition.get()
        if definition is not None and definition.mcp_servers and name not in definition.mcp_servers:
            return f"Error: MCP '{name}' is outside this subagent's selected MCP servers."
        async with self._locks.setdefault(name, asyncio.Lock()):
            if self._closing:
                return f"MCP '{name}' was not started: the engine is closing."
            if name in self._tasks:
                self._state(name, status="restarting")
            await self._stop(name)
            self._state(name, status="starting", error="", tools={tool.name: tool for tool in offered or ()})
            self._stops[name] = asyncio.Event()
            ready = self._loop.create_future()
            task = self._tasks[name] = self._loop.create_task(self._serve(name, ready, offered))
            try:
                await asyncio.wait_for(asyncio.shield(ready), self.limit(name))
            except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                self._tasks.pop(name, None)
                late = isinstance(exc, asyncio.TimeoutError)
                words = await asyncio.to_thread(self._said[name].last_words, self.servers.get(name)) if late and self._said.get(name) else ""
                self._state(name, status="failed", tools={}, error=(
                    f"It timed out: no answer in {self.limit(name):g} s" + (f". Its last line: {words}" if words else "") if late else "Its start was cancelled"))
                if not late:
                    raise
                if name in self.marks:
                    known_tools.did_not_start(name, self.marks[name])
            state = self._states[name]
            if self._closing:
                return f"MCP '{name}' was not started: the engine is closing."
            if state["status"] != "ready":
                return f"Error: MCP '{name}' failed to start: {state['error']}"
            names = [exposed for (server, original), exposed in self._names.items()
                     if server == name and original in state["tools"]]
            return f"[MCP] {name}: ready. Tools: {', '.join(names) or '(none)'}. Use tool_search for current schemas."

    def restart(self, server_name):
        name = self.resolve(server_name)
        if name is None:
            return f"Error: MCP '{server_name}' is not selected for this session. Available: {', '.join(self.servers)}"
        return self.submit(self._restart(name)).result()

    async def arestart(self, server_name):
        name = self.resolve(server_name)
        if name is None:
            return f"Error: MCP '{server_name}' is not selected for this session. Available: {', '.join(self.servers)}"
        return await asyncio.wrap_future(self.submit(self._restart(name)))

    def control_tools(self):
        def restart(server_name: str) -> str:
            return self.restart(server_name)

        async def arestart(server_name: str) -> str:
            return await self.arestart(server_name)

        return [StructuredTool.from_function(restart, coroutine=arestart, name="mcp_restart",
                    description="Restart one selected MCP connection by server_name without restarting the agent. "
                                "Also recovers servers that failed at startup. Use mcp_status to list names. "
                                "For remote HTTP/SSE servers this reconnects the client; it cannot restart the remote host.",
                    metadata={"mcp_manager": self.identifier}),
                StructuredTool.from_function(self.status, name="mcp_status",
                    description="List selected MCP server names, connection status and startup/last-call errors.",
                    metadata={"mcp_manager": self.identifier})]

    async def _close(self):
        self._closing = True
        await asyncio.gather(*(self._stop(name) for name in list(self._tasks)))
        for lock in list(self._locks.values()):
            async with lock:  # a start that was going on has heard of it
                pass

    def close(self):
        if self._loop.is_closed() or not self._thread.is_alive():
            return
        try:
            self.submit(self._close()).result(timeout=self.timeout + 5)
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=2)
            atexit.unregister(self.close)
