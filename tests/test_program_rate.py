"""How fast a program's hosts may be asked (sim_gui/services/program_rate.py): requests a second with a
burst, so many at once, Retry-After kept, a pause for a host in trouble and then the user's word."""
from __future__ import annotations

import asyncio
import time

import pytest

from sim_gui.services.program_rate import Later, NeedsWord, Pace


class Clock:
    """Time that moves when somebody sleeps, so a minute's pause takes no minute."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.now += max(0.0, seconds)
        await asyncio.sleep(0)


def pace(rate=5, burst=10, parallel=4):
    clock = Clock()
    return Pace(rate, burst, parallel, clock=clock, sleep=clock.sleep), clock


def run(work):
    return asyncio.run(work)


async def ask(limits, host="example.com", status=200, **more):
    ticket = await limits.enter(host)
    limits.answered(host, status, **more)
    ticket.leave()


def test_a_burst_goes_at_once_and_the_rest_at_the_rate():
    limits, clock = pace(rate=5, burst=10)
    times = []

    async def work():
        for _ in range(20):
            await ask(limits)
            times.append(clock.now - 1000)
    run(work())
    assert times[9] == 0  # the burst
    assert times[10] == pytest.approx(0.2) and times[19] == pytest.approx(2.0)
    for start in range(20):  # in no second more than the burst and the rate allow
        assert sum(times[start] <= at < times[start] + 1 for at in times[start:]) <= 15


def test_the_rate_holds_with_many_asking_at_once_in_real_time():
    limits = Pace(50, 5, 100)

    async def work():
        started = time.monotonic()
        await asyncio.gather(*(ask(limits) for _ in range(30)))
        return time.monotonic() - started
    assert 0.48 <= run(work()) < 2.5


def test_each_host_has_its_own_measure():
    limits, clock = pace(rate=1, burst=1)

    async def work():
        await ask(limits, "a.example.com")
        await ask(limits, "b.example.com")
    run(work())
    assert clock.now == 1000


def test_only_so_many_at_once():
    limits = Pace(1000, 1000, 2)
    seen = {"now": 0, "most": 0}

    async def one():
        ticket = await limits.enter("example.com")
        seen["now"] += 1
        seen["most"] = max(seen["most"], seen["now"])
        await asyncio.sleep(0.01)
        seen["now"] -= 1
        ticket.leave()
        ticket.leave()  # twice frees one place, not two

    async def work():
        await asyncio.gather(*(one() for _ in range(12)))
    run(work())
    assert seen == {"now": 0, "most": 2}


def test_a_place_nobody_frees_does_not_hold_the_others_for_ever():
    limits = Pace(1000, 1000, 1, patience=0.05)

    async def work():
        await limits.enter("example.com")
        with pytest.raises(Later):
            await limits.enter("example.com")
    run(work())


def test_retry_after_is_kept_a_short_one_by_waiting_a_long_one_by_saying_so():
    limits, clock = pace()

    async def work():
        await ask(limits, status=429, retry_after=30)
        await ask(limits)
        assert clock.now == pytest.approx(1030)
        await ask(limits, status=503, retry_after=600)
        with pytest.raises(Later) as caught:
            await limits.enter("example.com")
        assert 599 <= caught.value.seconds <= 600 and clock.now == pytest.approx(1030)
        await ask(limits, "other.example.com")
    run(work())


def test_five_errors_in_a_row_pause_the_host_then_one_try_then_the_users_word():
    limits, clock = pace(rate=100, burst=100)

    async def work():
        for status in (500, 502, 200, 503, 429, 500, 500):  # an answer in between starts the count anew
            await ask(limits, status=status)
        assert limits.state("example.com")["mode"] == "ok"
        await ask(limits, status=504)
        assert limits.state("example.com") == {"mode": "paused", "errors": 5, "seconds": 60}
        await ask(limits, status=200)  # waited for: the try after the pause went well
        assert clock.now == pytest.approx(1060) and limits.state("example.com")["mode"] == "ok"
        for _ in range(5):
            await ask(limits, status=500)
        await ask(limits, status=500)  # the one try failed too
        with pytest.raises(NeedsWord) as caught:
            await limits.enter("example.com")
        assert caught.value.errors == 6 and limits.state("example.com")["mode"] == "asks"
        limits.resume("example.com")
        await ask(limits, status=200)
        assert limits.state("example.com")["mode"] == "ok"
    run(work())


def test_during_the_try_after_a_pause_the_others_wait_for_what_it_brings():
    limits = Pace(1000, 1000, 10, pause=0.02, patience=0.5)
    order = []

    async def work():
        for _ in range(5):
            await ask(limits, status=500)
        first = await limits.enter("example.com")

        async def second():
            try:
                await limits.enter("example.com")
                order.append("let in")
            except NeedsWord:
                order.append("asks")
        waiting = asyncio.create_task(second())
        await asyncio.sleep(0.05)
        assert order == []
        limits.answered("example.com", 500)
        first.leave()
        await waiting
    run(work())
    assert order == ["asks"]


def test_a_try_that_got_no_answer_leaves_the_next_one_to_try():
    limits = Pace(1000, 1000, 10, pause=0.01, patience=0.5)

    async def work():
        for _ in range(5):
            await ask(limits, status=500)
        (await limits.enter("example.com")).leave()  # the connection broke: no status
        await ask(limits, status=200)
        assert limits.state("example.com")["mode"] == "ok"
    run(work())


def test_a_new_rate_holds_from_the_next_request():
    limits, clock = pace(rate=1, burst=1)

    async def work():
        await ask(limits)
        limits.configure(10, 1, 4)
        await ask(limits)
        await ask(limits)
    run(work())
    assert clock.now - 1000 <= 1.2


def test_a_tunnel_at_rest_gives_its_place_back_and_takes_it_again_with_new_traffic():
    limits, clock = pace(parallel=1)

    async def work():
        first = await limits.enter("example.com")
        clock.now += 1
        assert first.rest(3) is False  # still busy a moment ago
        clock.now += 3
        assert first.rest(3) is True
        second = await limits.enter("example.com")
        first.touch()
        assert limits.places["example.com"].busy == 2  # an open tunnel cannot be told to wait: it counts
        first.leave()
        second.leave()
        assert limits.places["example.com"].busy == 0
    run(work())


def test_a_whole_time_is_not_a_second_longer():
    """Asked again in the same tick of the clock, what is left of 900 s may come out as 900.0000001."""
    assert [Later(left).seconds for left in (900.0000001, 900, 899.5, 1.2, 0.0)] == [900, 900, 900, 2, 1]
