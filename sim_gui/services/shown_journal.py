"""What an action's runs leave behind when nobody sees their end (sim_gui/shown_hub.py).

A small file says which runs are under way and at which step, and when the app was last there. The next start finds in
it the runs the app was closed on, and the hours of the schedules that passed meanwhile. Nothing of it is made up for:
it is written into the action's runs and said."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import threading

from . import schedules
from .settings import atomic_json

ALIVE_EVERY = 300  # seconds between the notes that the app is there
OFTEN = 1440       # minutes: what comes again within a day by itself is not told of as missed


def entry(state, at, by="schedule", step=0, note="") -> dict:
    """A line among an action's runs for a run that said nothing itself."""
    return {"at": at, "by": by, "state": state, "seconds": 0, "step": step, "files": [], "places": [], "note": note}


class Journal:
    def __init__(self, path: Path):
        self.path, self.lock, self.closed = path, threading.Lock(), False
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        kept = kept if isinstance(kept, dict) else {}
        self.left = kept.get("going") if isinstance(kept.get("going"), dict) else {}  # as the last session left them
        self.alive, self.off = schedules.moment(kept.get("alive")), kept.get("off") is True
        self.going, self.noted, self.seen = {}, None, self.alive

    def save(self):
        atomic_json(self.path, {"alive": self.seen.isoformat() if self.seen else "", "off": self.off, "going": self.going})

    # A run, from its own thread too -------------------------------------------------------------------
    def at(self, identifier, began, by, step):
        """Written before the step is done: closed in the middle of it, the app knows which one it was."""
        with self.lock:
            if not self.closed:
                self.going[identifier] = {"at": began.replace(microsecond=0).isoformat(), "by": by, "step": step}
                self.save()

    def over(self, identifier):
        with self.lock:
            if not self.closed and self.going.pop(identifier, None):
                self.save()

    # The app ------------------------------------------------------------------------------------------
    def tick(self, now, off):
        """The app is there. off: the person wants nothing to start by itself, so nothing is missed either."""
        with self.lock:
            self.seen = now
            if self.noted is None or off != self.off or abs((now - self.noted).total_seconds()) > ALIVE_EVERY:
                self.noted, self.off = now, off
                self.save()

    def close(self):
        """What ends after this ends because the app does: it stays under way in the file."""
        with self.lock:
            if self.seen or self.going:
                self.save()
            self.closed = True

    # The next start -----------------------------------------------------------------------------------
    def look_back(self, rows, since) -> list[tuple[dict, dict]]:
        """(the action, a line for its runs) for all that happened to them between the last session and this one."""
        found = []
        for row in rows:
            run = self.left.get(row["id"])
            if isinstance(run, dict) and not any(one["at"] == run.get("at") for one in row["runs"]):
                found.append((row, entry("cut", str(run.get("at") or ""), str(run.get("by") or "person"), int(run.get("step") or 0))))
            when = self.missed(row, since)
            if when:
                row["last"] = when.isoformat()
                found.append((row, entry("missed", when.isoformat())))
        return found

    def missed(self, row, since) -> datetime | None:
        plan = row["schedule"]
        if not plan or self.off or self.alive is None or plan["repeat"] == "interval" and timedelta(minutes=plan["every"]) < timedelta(minutes=OFTEN):
            return None
        return schedules.due(plan, since, self.alive, schedules.moment(row["last"]))
