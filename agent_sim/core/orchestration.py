"""Consecutive read batches execute together; mutations form ordered barriers."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
import threading

from agent_sim.core.tool_meta import get_tool_meta
from agent_sim.core.debug import ignored as _ignored


def concurrency_safe(call: dict) -> bool:
    try:
        meta = get_tool_meta(call.get("name", ""))
        if meta.read_only and meta.concurrency_safe and not meta.destructive:
            return True
    except Exception as error:
        _ignored("core/orchestration.py:17", error)
    return False


def partition_tool_calls(calls: list[dict]) -> list[list[dict]]:
    batches = []
    for call in calls:
        if concurrency_safe(call) and batches and concurrency_safe(batches[-1][-1]):
            batches[-1].append(call)
        else:
            batches.append([call])
    return batches


@dataclass
class _Batch:
    remaining: set[str]
    done: asyncio.Event = field(default_factory=asyncio.Event)


class ToolOrchestrator:
    def __init__(self, max_concurrency=10, known_tools=None):
        self.max_concurrency = max(1, int(max_concurrency))
        self._plans = {}
        self._semaphores = {}
        self.sync_lock = threading.RLock()
        self._sync_condition = threading.Condition(self.sync_lock)
        self._sync_plans = {}
        self.known_tools = set(known_tools) if known_tools is not None else None

    @contextmanager
    def sync_gate(self, request):
        from langchain_core.messages import AIMessage
        calls = [request.tool_call]
        for message in reversed(request.state.get("messages", [])):
            if isinstance(message, AIMessage) and message.tool_calls:
                calls = message.tool_calls
                break
        if self.known_tools is not None:
            calls = [call for call in calls if call.get("name") in self.known_tools]
        key = tuple(str(call.get("id")) for call in calls)
        identifier = str(request.tool_call.get("id"))
        index = key.index(identifier) if identifier in key else 0
        with self._sync_condition:
            completed = self._sync_plans.setdefault(key, set())
            self._sync_condition.wait_for(lambda: all(prior in completed for prior in key[:index]))
            try:
                yield
            finally:
                completed.add(identifier)
                self._sync_condition.notify_all()
                if len(completed) == len(key):
                    self._sync_plans.pop(key, None)

    def _plan(self, request):
        from langchain_core.messages import AIMessage

        calls = [request.tool_call]
        for message in reversed(request.state.get("messages", [])):
            if isinstance(message, AIMessage) and message.tool_calls:
                calls = message.tool_calls
                break
        if self.known_tools is not None:
            calls = [call for call in calls if call.get("name") in self.known_tools]
        key = (asyncio.get_running_loop(), tuple(str(c.get("id")) for c in calls))
        if key not in self._plans:
            self._plans[key] = [_Batch({str(c.get("id")) for c in group}) for group in partition_tool_calls(calls)]
        return key, self._plans[key]

    @asynccontextmanager
    async def gate(self, request):
        key, batches = self._plan(request)
        identifier = str(request.tool_call.get("id"))
        index = next((i for i, b in enumerate(batches) if identifier in b.remaining), 0)
        batch = batches[index]
        semaphore = self._semaphores.setdefault(key[0], asyncio.Semaphore(self.max_concurrency))
        try:
            if index:
                await asyncio.gather(*(b.done.wait() for b in batches[:index]))
            async with semaphore:
                yield
        finally:
            batch.remaining.discard(identifier)
            if not batch.remaining:
                batch.done.set()
            if all(b.done.is_set() for b in batches):
                self._plans.pop(key, None)


async def execute_tool_calls(calls, handler, max_concurrency=10):
    """Standalone executor, also useful to graph nodes outside LangChain."""
    semaphore = asyncio.Semaphore(max(1, int(max_concurrency)))

    async def one(call):
        async with semaphore:
            return await handler(call)

    result = []
    for batch in partition_tool_calls(calls):
        result.extend(await asyncio.gather(*(one(call) for call in batch)))
    return result
