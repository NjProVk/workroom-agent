"""Scheduled tasks (Settings -> Schedule): a prompt that starts by itself in a chat at a set time.

A task runs once (a date and time), every day, on chosen weekdays, on a day of each month, or every N
minutes; into a chat of its own each time or into one existing chat. It runs only while the app is open: a time
missed while it was closed is not caught up later. Times are the computer's local time.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import calendar
import re

from .wrong import Wrong

REPEATS = ("once", "daily", "weekdays", "monthly", "interval")
TIME = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
LIMIT = 50


def parse_time(value: str) -> tuple[int, int]:
    match = TIME.fullmatch(str(value or ""))
    if not match:
        raise ValueError("Time must be HH:MM")
    return int(match.group(1)), int(match.group(2))


def moment(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


# When a task starts. One that is switched on, or given another hour, counts from that minute on, like a new one ("since"): an hour
# that has passed today is not one it missed, and its page has promised the next one.
PLAN = ("repeat", "time", "date", "days", "day", "every", "enabled")


def clean(rows, now: datetime | None = None, was=None) -> list[dict]:
    """The tasks as they are saved; raises ValueError saying what is wrong. was: the tasks there were until now."""
    now = now or datetime.now()
    earlier = {row.get("id"): row for row in was or [] if isinstance(row, dict)}
    if not isinstance(rows, list) or len(rows) > LIMIT:
        raise Wrong(f"At most {LIMIT} scheduled tasks", "wrongTooMany", tab="schedules", most=LIMIT)
    result, seen = [], set()
    for number, row in enumerate(rows):
        place = {"tab": "schedules", "row": number}
        if not isinstance(row, dict):
            raise ValueError("Invalid scheduled task")
        identifier = str(row.get("id") or "")
        if not re.fullmatch(r"[a-z0-9-]{3,40}", identifier) or identifier in seen:
            raise ValueError("Invalid scheduled task id")
        seen.add(identifier)
        name = " ".join(str(row.get("name") or "").split())[:120]
        prompt = str(row.get("prompt") or "").strip()[:20000]
        for field, key, value in (("name", "wrongNoName", name), ("prompt", "wrongTaskPrompt", prompt)):
            if not value:
                raise Wrong("A scheduled task needs a name and a prompt", key, **place, field=field)
        repeat = row.get("repeat")
        if repeat not in REPEATS:
            raise ValueError("Scheduled task: repeat must be once, daily, weekdays, monthly or interval")
        item = {"id": identifier, "name": name, "prompt": prompt, "repeat": repeat, "enabled": bool(row.get("enabled", True)),
                "time": str(row.get("time") or "09:00"), "date": str(row.get("date") or ""), "days": [], "every": 60,
                "target": "chat" if row.get("target") == "chat" else "new",
                "session_id": str(row.get("session_id") or "")[:64], "folder": str(row.get("folder") or "")[:1000],
                "created": str(row.get("created") or "")}
        try:
            parse_time(item["time"])
        except ValueError as exc:
            raise Wrong(str(exc), "wrongTaskTime", **place, field="time") from None
        if repeat == "once":
            if not DATE.fullmatch(item["date"]):
                raise Wrong(f"{name}: choose the date", "wrongTaskDate", **place, field="date")
            try:
                datetime.strptime(item["date"], "%Y-%m-%d")
            except ValueError:
                raise Wrong(f"{name}: choose the date", "wrongTaskDate", **place, field="date") from None
        if repeat == "weekdays":
            days = sorted({int(day) for day in row.get("days") or [] if str(day).isdigit() and 0 <= int(day) <= 6})
            if not days:
                raise Wrong(f"{name}: choose at least one day", "wrongTaskDays", **place, field="day")
            item["days"] = days
        if repeat == "monthly":
            day = str(1 if row.get("day") is None else row["day"])
            if not day.isdigit() or not 1 <= int(day) <= 31:
                raise Wrong(f"{name}: a day of the month, 1 to 31", "wrongNumber", **place, field="month_day", low=1, high=31)
            item["day"] = int(day)
        if repeat == "interval":
            try:
                item["every"] = int(row.get("every") or 0)
            except (TypeError, ValueError):
                item["every"] = 0
            if not 5 <= item["every"] <= 10080:
                raise Wrong(f"{name}: repeat every 5 minutes to 7 days", "wrongNumber", **place, field="every", low=5, high=10080)
        if item["target"] == "chat" and not item["session_id"]:
            raise Wrong(f"{name}: choose the chat", "wrongTaskChat", **place, field="session_id")
        if moment(item["created"]) is None:
            # When it was saved: a time before that is never a run that was missed.
            item["created"] = now.replace(microsecond=0).isoformat()
        old = earlier.get(identifier)
        if old is not None and all(old.get(key) == item.get(key) for key in PLAN):
            item["since"] = str(old.get("since") or "")
        elif was is not None:
            item["since"] = now.replace(microsecond=0).isoformat()
        result.append(item)
    return result


def _at(day: datetime, row) -> datetime:
    hour, minute = parse_time(row["time"])
    return day.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _monthly(row, now: datetime, step: int) -> datetime:
    """The day of this month or of one after it; a month too short for the day has it on its last."""
    months = now.year * 12 + now.month - 1 + step
    year, month = months // 12, months % 12 + 1
    return _at(datetime(year, month, min(row["day"], calendar.monthrange(year, month)[1])), row)


def last_due(row, now: datetime) -> datetime | None:
    """The latest moment not after now at which the task was meant to start."""
    if row["repeat"] == "once":
        when = _at(datetime.strptime(row["date"], "%Y-%m-%d"), row)
        return when if when <= now else None
    if row["repeat"] == "interval":
        start, step = moment(row["created"]), timedelta(minutes=int(row["every"]))
        if start is None or start <= now < start + step:
            return None
        return start + step * ((now - start) // step)
    if row["repeat"] == "monthly":
        return next(when for when in (_monthly(row, now, 0), _monthly(row, now, -1)) if when <= now)
    for back in range(8):
        day = now - timedelta(days=back)
        when = _at(day, row)
        if when <= now and (row["repeat"] == "daily" or day.weekday() in row["days"]):
            return when
    return None


def next_due(row, now: datetime) -> datetime | None:
    """When it starts next (shown in Settings); None for a one-time task that has passed."""
    if row["repeat"] == "once":
        when = _at(datetime.strptime(row["date"], "%Y-%m-%d"), row)
        return when if when > now else None
    if row["repeat"] == "interval":
        start, step = moment(row["created"]), timedelta(minutes=int(row["every"]))
        return None if start is None else start + step * ((now - start) // step + 1)
    if row["repeat"] == "monthly":
        return next(when for when in (_monthly(row, now, 0), _monthly(row, now, 1)) if when > now)
    for ahead in range(8):
        day = now + timedelta(days=ahead)
        when = _at(day, row)
        if when > now and (row["repeat"] == "daily" or day.weekday() in row["days"]):
            return when
    return None


# What is noted for later than this from now was noted under a clock that ran ahead (or in another time zone). By less,
# it is the hour that comes twice when summer time ends, or a second set right.
AHEAD = timedelta(hours=2)


def counted_from(since: datetime, seen: datetime | None, now: datetime) -> datetime:
    """The moment planned times count from: the app's start, or now if the clock was put back since it last looked (seen).
    What ran before that nobody can tell any more, so nothing is caught up."""
    return now if max(since, seen or since) > now + AHEAD else since


def due(row, now: datetime, since: datetime, last_run: datetime | None) -> datetime | None:
    """The moment to start it for now, or None. Only times after the app started, after the task
    was saved, switched on or given another hour, and after its last run count."""
    if not row.get("enabled") or since > now + AHEAD:
        return None
    when = last_due(row, now)
    floor = max(noted for noted in (since, moment(row.get("created")), moment(row.get("since")), last_run) if noted and noted <= now + AHEAD)
    return when if when is not None and when > floor else None
