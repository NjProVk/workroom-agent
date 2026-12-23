"""The lock on a whole project (Settings -> Locks): what its chats may reach of the network.

The chat goes out by ports of its own on the relay (services/proxy_relay.py), as a chat under a
security program does; here is who says yes or no there: only the addresses the user listed, and for
one command the user let out, whatever it asks for. Every connection and every refusal is a line in
the project's journal, with the bytes that were sent.

A program that goes past the relay is not seen here. The page says so.
"""
from __future__ import annotations

import secrets
import threading

from .services import proxies
from .services.program_desk import UNNAMED, USES, Refused
from .services.program_scope import Unreadable, own, read

NO_OTHER_WAY = ("Do not try to reach it another way. If the work needs it, tell the user: only they can add an address, in Settings -> Locks.")


class HomeSeat:
    """A chat of a closed project."""

    def __init__(self, session):
        self.session, self.chat, self.token = session, session["id"], secrets.token_urlsafe(24)
        self.calls = {}      # the tool calls under way: id -> {"tool", "use", "agent", "out"}
        self.refused = []    # what was refused since the last call ended: (use, address)


class HomePassage:
    """A connection let through, in the shape the relay takes (program_desk.Passage)."""

    def __init__(self, host, port, addresses=(), kind="", done=None):
        self.host, self.port, self.addresses = host, port, list(addresses)
        self.own, self.by_address, self.headers, self.row, self.ticket = kind == "own", False, {}, None, None
        self.done, self.result, self.size = done, "", 0

    def finish(self, result, retry_after=None):
        self.result = self.result or str(result)

    def count(self, size):
        self.size += size

    def touch(self):
        pass

    def rest(self, after):
        pass

    def leave(self):
        if self.done is not None:
            done, self.done = self.done, None
            done(self.result, self.size)


class HomeDesk:
    def __init__(self, locks, journal, proxies=lambda: []):
        """locks(session): the project's LockList; journal(session, **fields): a line of its journal."""
        self.locks, self.journal, self.proxies = locks, journal, proxies
        self.seats, self.lock = {}, threading.Lock()

    def seat(self, session) -> HomeSeat:
        with self.lock:
            seat = self.seats.get(session["id"])
            if seat is None:
                seat = self.seats[session["id"]] = HomeSeat(session)
            seat.session = session
            return seat

    def leave(self, chat):
        with self.lock:
            self.seats.pop(chat, None)

    def way(self, seat, use) -> str:
        entry = proxies.default_for(self.proxies() or [], USES[use])
        return entry["id"] if entry else ""

    async def admit(self, seat, use, target, method="CONNECT") -> HomePassage:
        locks = self.locks(seat.session)
        try:
            address = read(target)
            if address is None or address.port is None:
                raise Unreadable("it names no host and port")
        except Unreadable as exc:
            raise Refused(f"Not an address: {exc}", 400) from None
        host = address.hosts[0]
        if all(own(one) for one in address.hosts):
            return HomePassage(str(host), address.port, [] if isinstance(host, str) else [host], "own")
        calls = [call for call in seat.calls.values() if call["use"] == use]
        call = calls[0] if len(calls) == 1 else {}
        shown = f"{host}:{address.port}"
        line = {"who": "agent", "tool": call.get("tool") or UNNAMED[use], "target": shown, "note": call.get("agent") or ""}
        # One command the user let out: whatever console connection opens while it runs is taken for its own.
        out = use == "console" and any(one["out"] for one in calls)
        if locks.home_lock["on"] and not out and not locks.lets_out(target):
            if (use, shown) not in seat.refused:
                seat.refused = [*seat.refused, (use, shown)][-50:]
            self.journal(seat.session, result="refused", **line)
            raise Refused(f"{shown} is not among the addresses this closed project may reach. {NO_OTHER_WAY}")
        return HomePassage(str(host), address.port, [] if isinstance(host, str) else [host], done=lambda result, size: self.journal(
            seat.session, result="sent" if result == "connected" or result.isdigit() else result, size=size or None, **line))

    # What the chat's gate asks (engine/home_gate.py) -------------------------------------------------
    async def api(self, seat, action, body) -> dict:
        locks, call = self.locks(seat.session), str(body.get("call") or "")
        if action == "gate":
            outside = [str(text)[:300] for text in body.get("addresses") or [] if not locks.lets_out(str(text))]
            seat.calls[call] = {"tool": str(body.get("tool") or ""), "use": str(body.get("use") or ""), "agent": str(body.get("agent") or ""), "out": False}
            while len(seat.calls) > 200:
                seat.calls.pop(next(iter(seat.calls)))
            return {"on": locks.home_lock["on"], "outside": outside}
        if action == "asked":
            if call in seat.calls:
                seat.calls[call]["out"] = bool(body.get("yes"))
            self.journal(seat.session, who="agent", tool=body.get("tool"), target=body.get("target"), note=body.get("agent"),
                         result="allowed" if body.get("yes") else "declined")
            return {}
        if action == "ended":
            seat.calls.pop(call, None)
            uses = {str(use) for use in body.get("uses") or []}
            told, seat.refused = [address for use, address in seat.refused if use in uses], [row for row in seat.refused if row[0] not in uses]
            return {"refused": list(dict.fromkeys(told))[:10]}
        return {}
