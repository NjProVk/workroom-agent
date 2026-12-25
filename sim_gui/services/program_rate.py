"""How fast the hosts of a security program may be asked, over all of its chats together.

Each host has its own measure: so many requests a second after a burst, so many at once. What the host
says counts too: Retry-After is kept, and five answers in a row that say 429 or a server's error pause
it for a minute; then one request goes to try, and if that fails as well the user is asked. The agent
has no way to raise any of it.

Lives on one event loop (the relay's): nothing here is locked against threads.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import math
import time

ERRORS = 5         # answers in a row that say the host is in trouble
PAUSE = 60.0       # seconds it is left alone then
PATIENCE = 60.0    # how long a request waits its turn before it is told to come back later
HOLD_MOST = 86400  # a Retry-After longer than a day is a day
KEPT = 2000        # hosts remembered


def whole(seconds: float) -> int:
    """Up to a whole second. What is left of 900 s in the same tick of the clock is 900.0000001, and that is not 901."""
    return math.ceil(seconds - 0.001)


class Later(Exception):
    """The turn does not come soon enough: seconds until it may."""

    def __init__(self, seconds: float, why: str = "busy"):
        super().__init__(why)
        self.seconds, self.why = max(1, whole(seconds)), why


class NeedsWord(Exception):
    """The host stayed in trouble after the pause: only the user says whether to go on."""

    def __init__(self, errors: int):
        super().__init__("unwell")
        self.errors = errors


class Place:
    """What is known of one host."""

    def __init__(self):
        self.due = 0.0        # when a request would come at the plain rate, all before it counted
        self.busy = 0
        self.errors = 0
        self.until = 0.0      # nothing goes before this moment
        self.paused = self.trying = self.asks = False
        self.turn = asyncio.Lock()     # whoever waits its turn waits in order
        self.changed = asyncio.Event()


class Ticket:
    """A request let through (or a tunnel): it holds one of the host's places until it leaves."""

    def __init__(self, pace, place, trial):
        self.pace, self.place, self.trial = pace, place, trial
        self.held, self.seen = True, pace.clock()

    def touch(self):
        """Traffic: a tunnel that rested holds a place again."""
        self.seen = self.pace.clock()
        if not self.held:
            self.held = True
            self.place.busy += 1

    def rest(self, after: float) -> bool:
        """A tunnel with no traffic for so long gives its place back; it may stay open."""
        if self.held and self.pace.clock() - self.seen >= after:
            self.free()
        return not self.held

    def free(self):
        if self.held:
            self.held = False
            self.place.busy -= 1
            self.place.changed.set()

    def leave(self):
        self.free()
        if self.trial and self.place.trying:  # no answer came: the next request tries
            self.place.trying = False
            self.place.changed.set()
        self.trial = False


class Pace:
    def __init__(self, rate=5.0, burst=10, parallel=4, *, clock=time.monotonic, sleep=asyncio.sleep, pause=PAUSE, patience=PATIENCE):
        self.clock, self.sleep, self.pause, self.patience = clock, sleep, pause, patience
        self.places: OrderedDict[str, Place] = OrderedDict()
        self.configure(rate, burst, parallel)

    def configure(self, rate, burst, parallel):
        self.rate, self.burst, self.parallel = max(0.001, float(rate)), max(1, int(burst)), max(1, int(parallel))

    def place(self, host: str) -> Place:
        place = self.places.get(host)
        if place is None:
            place = self.places[host] = Place()
            for old in list(self.places)[:-KEPT]:
                if not self.places[old].busy and not self.places[old].turn.locked():
                    del self.places[old]
        self.places.move_to_end(host)
        return place

    async def enter(self, host: str) -> Ticket:
        """Wait the host's turn; Later when that takes too long, NeedsWord when the user is asked."""
        place, last = self.place(host), self.clock() + self.patience
        if place.asks:
            raise NeedsWord(place.errors)
        try:
            await asyncio.wait_for(place.turn.acquire(), self.patience)
        except asyncio.TimeoutError:
            raise Later(self.patience) from None
        try:
            while True:
                if place.asks:
                    raise NeedsWord(place.errors)
                now = self.clock()
                if place.until > now:
                    if place.until > last:
                        raise Later(place.until - now, "paused" if place.paused else "asked")
                    await self.sleep(place.until - now)
                    continue
                if place.trying or place.busy >= self.parallel:
                    place.changed.clear()
                    try:
                        await asyncio.wait_for(place.changed.wait(), max(0.01, last - now))
                    except asyncio.TimeoutError:
                        raise Later(1) from None
                    continue
                step = 1 / self.rate
                due = min(max(place.due, now), now + step * self.burst)  # a rate made faster holds at once
                wait = due - now - step * (self.burst - 1)
                if wait > 1e-9:
                    if now + wait > last:
                        raise Later(wait)
                    await self.sleep(wait)
                    continue
                place.due = due + step
                place.busy += 1
                place.trying = place.paused
                return Ticket(self, place, place.paused)
        finally:
            place.turn.release()

    def answered(self, host: str, status, retry_after=None):
        """What the host answered. status: the HTTP status."""
        place, now = self.place(host), self.clock()
        if retry_after:
            place.until = max(place.until, now + min(float(retry_after), HOLD_MOST))
        if int(status) == 429 or int(status) >= 500:
            place.errors += 1
            if place.trying:
                place.asks = True
            elif place.errors >= ERRORS and not place.paused:
                place.paused, place.until = True, max(place.until, now + self.pause)
        else:
            place.errors, place.paused = 0, False
        place.trying = False
        place.changed.set()

    def resume(self, host: str):
        """The user's word that the host may be asked again."""
        place = self.place(host)
        place.asks = place.paused = place.trying = False
        place.errors, place.until = 0, 0.0
        place.changed.set()

    def resting(self, asks=False) -> list[dict]:
        """The hosts left alone now, each with the seconds to go; asks: those that wait for the user's word
        too, with none."""
        now = self.clock()
        return [{"host": host, "seconds": 0 if place.asks else whole(place.until - now)} for host, place in list(self.places.items())
                if (asks if place.asks else place.until > now)]

    def state(self, host: str) -> dict:
        place = self.places.get(host)
        if place is None:
            return {"mode": "ok", "errors": 0, "seconds": 0}
        left = max(0, math.ceil(place.until - self.clock()))
        mode = "asks" if place.asks else "paused" if place.paused or left else "ok"
        return {"mode": mode, "errors": place.errors, "seconds": left}
