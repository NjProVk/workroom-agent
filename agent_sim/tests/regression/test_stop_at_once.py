"""Stop while the model is silent: the wait for its next piece ends at once, and the request is closed."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import time

from agent_sim.core.run_control import RunControl, until_stopped

PLACE = ContextVar("place", default="")


def run(body):
    return asyncio.run(body())


def test_a_silent_stream_ends_with_the_stop_and_is_closed():
    closed = []

    async def silent():
        try:
            yield "first"
            await asyncio.sleep(30)
            yield "never"
        finally:
            closed.append(True)

    async def body():
        control, seen = RunControl(), []
        control.reset_for_turn()
        asyncio.get_running_loop().call_later(0.1, control.request_cancel)
        started = time.monotonic()
        async for event in until_stopped(silent(), control):
            seen.append(event)
        return seen, time.monotonic() - started

    seen, took = run(body)
    assert seen == ["first"] and took < 0.5 and closed == [True]


def test_a_request_that_does_not_let_go_does_not_hold_the_turn():
    async def stubborn():
        yield 1
        end = time.monotonic() + 3
        while time.monotonic() < end:
            try:
                await asyncio.sleep(0.2)
            except asyncio.CancelledError:
                continue
        yield 2

    async def body():
        control = RunControl()
        control.reset_for_turn()
        asyncio.get_running_loop().call_later(0.05, control.request_cancel)
        started = time.monotonic()
        seen = [event async for event in until_stopped(stubborn(), control)]
        return seen, time.monotonic() - started

    seen, took = run(body)
    assert seen == [1] and took < 1


def test_the_stream_keeps_one_context_and_its_errors_come_through():
    async def stream():
        token = PLACE.set("inside")
        try:
            yield PLACE.get()
            yield PLACE.get()
        finally:
            PLACE.reset(token)  # raises when the steps ran in contexts of their own
        raise ValueError("broken")

    async def body():
        control, seen = RunControl(), []
        control.reset_for_turn()
        try:
            async for event in until_stopped(stream(), control):
                seen.append(event)
        except ValueError as error:
            return seen, str(error), PLACE.get()

    assert run(body) == (["inside", "inside"], "broken", "")


def test_without_a_control_it_is_the_stream_itself():
    async def stream():
        yield 1
        yield 2

    async def body():
        return [event async for event in until_stopped(stream(), None)]

    assert run(body) == [1, 2]
