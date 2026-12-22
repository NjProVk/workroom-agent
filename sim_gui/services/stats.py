"""Statistics over every chat (Settings -> Statistics): tokens, working time and the server's cache,
by day and by model, with the longest turns and the chats that used the most.

Only what each answer already keeps is read: its time ("at"), how long the turn took ("elapsed"),
and what the server counted ("usage": read, written, model calls, the cache, and on OpenRouter the
price, "cost", in dollars). Answers from before these figures were kept count for time only; a price
is counted only where OpenRouter gave it (no estimate here). The main agent's turns are counted; subagents' own
conversations are not. An answer written again, or cut off with the message it replied to, was read,
written and paid for all the same: the earlier variants and the chat's "cut_answers" count too.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone


def when(text):
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def cut_rows(answers):
    """What the figures need of answers that leave a chat, their variants included."""
    rows = []
    for answer in answers:
        for row in (answer, *(answer.get("variants") or [])):
            if answer.get("role") == "assistant" and row.get("usage"):
                usage = {**row["usage"]}
                if isinstance(usage.get("cache"), dict):  # one row a call: its sums are enough
                    cached, fresh = cache_of(usage)
                    usage["cache"] = {"cached": cached, "fresh": fresh, "lost": usage["cache"].get("lost") or 0}
                rows.append({"usage": usage, **{key: row.get(key) or answer.get(key) for key in ("at", "elapsed", "model", "model_id")}})
    return rows


def answers_of(session):
    """Every answer the chat had written: the shown ones, their variants and those cut off."""
    for message in session.get("messages") or []:
        if message.get("role") == "assistant":
            yield message
            for row in message.get("variants") or []:
                yield {**row, "id": message.get("id"), "model": row.get("model") or message.get("model")}
    yield from session.get("cut_answers") or []


def cache_of(usage):
    """(from cache, read anew) over a turn's model calls, as the server counted them."""
    main = ((usage or {}).get("all") or {}).get("main")
    if isinstance(main, dict):  # every call of the turn; the rows below are only its last forty
        return int(main.get("cached") or 0), int(main.get("fresh") or 0)
    cache = (usage or {}).get("cache") or {}
    rows = cache.get("rows") or []
    if rows:
        return (sum(int(row.get("cached") or 0) for row in rows), sum(int(row.get("fresh") or 0) for row in rows))
    if cache:
        return int(cache.get("cached") or 0), int(cache.get("fresh") or 0)
    return 0, 0


def compute(sessions, days=30, today=None, top=10, day=None, others=()):
    """day: one day of the period (YYYY-MM-DD): the totals, models, longest turns and chats
    count that day only; the bars still show every day. others: what other models were asked
    (services/spending.py), a line of its own: the chats' answers do not have it in their price."""
    days = max(1, min(366, int(days or 30)))
    local = (today or datetime.now().astimezone()).astimezone()
    start = (local - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    keys = [(start + timedelta(days=offset)).date().isoformat() for offset in range(days)]
    by_day = {key: {"day": key, "turns": 0, "read": 0, "written": 0, "seconds": 0.0, "cached": 0, "fresh": 0, "cost": 0.0}
              for key in keys}
    by_model, by_chat, turns = {}, {}, []
    total = {"chats": 0, "turns": 0, "read": 0, "written": 0, "seconds": 0.0, "calls": 0, "cached": 0, "fresh": 0, "lost": 0,
             "cost": 0.0, "priced": 0}
    for session in sessions:
        counted = False
        fallback_model = str((session.get("stats") or {}).get("model") or "")
        for message in answers_of(session):
            moment = when(message.get("at"))
            if moment is None or moment.astimezone() < start:
                continue
            usage = message.get("usage") or {}
            read, written = int(usage.get("read") or 0), int(usage.get("written") or 0)
            seconds = float(message.get("elapsed") or 0)
            if not (read or written or seconds):
                continue
            cached, fresh = cache_of(usage)
            lost = int(((usage.get("cache") or {}).get("lost")) or 0)
            cost = usage.get("cost")
            cost = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
            model = str(message.get("model") or fallback_model or "—")
            key = moment.astimezone().date().isoformat()
            if day and key != day:
                bar = by_day.get(key)
                if bar is not None:  # the bars show the whole period
                    for name, amount in (("turns", 1), ("read", read), ("written", written), ("seconds", seconds),
                                         ("cached", cached), ("fresh", fresh), ("cost", cost or 0.0)):
                        bar[name] += amount
                continue
            for row in [total, by_day.get(key)]:
                if row is None:
                    continue
                row["turns"] += 1
                row["read"] += read
                row["written"] += written
                row["seconds"] += seconds
                row["cached"] += cached
                row["fresh"] += fresh
                row["cost"] += cost or 0.0
            total["calls"] += int(usage.get("calls") or 0)
            total["priced"] += cost is not None
            total["lost"] += lost
            entry = by_model.setdefault(model, {"model": model, "turns": 0, "read": 0, "written": 0, "seconds": 0.0,
                                                "cached": 0, "fresh": 0, "slips": 0, "cost": 0.0})
            chat = by_chat.setdefault(session["id"], {"id": session["id"], "title": session.get("title") or "",
                                                      "turns": 0, "read": 0, "written": 0, "seconds": 0.0, "cost": 0.0})
            for row in (entry, chat):
                row["turns"] += 1
                row["read"] += read
                row["written"] += written
                row["seconds"] += seconds
                row["cost"] += cost or 0.0
            entry["cached"] += cached
            entry["fresh"] += fresh
            # Words in a script the reader does not use (Settings -> Experimental), found or taken out.
            entry["slips"] += int(usage.get("slips") or 0)
            turns.append({"chat": session["id"], "title": session.get("title") or "", "message": message.get("id"),
                          "at": message.get("at"), "seconds": round(seconds, 1), "read": read, "written": written,
                          "model": model, "calls": int(usage.get("calls") or 0)})
            counted = True
        if counted:
            total["chats"] += 1
    asked = {"calls": 0, "read": 0, "written": 0, "cost": 0.0}
    for row in others:
        moment = when(row.get("at"))
        if row.get("counted") or moment is None or moment.astimezone() < start:
            continue
        key, cost = moment.astimezone().date().isoformat(), float(row.get("cost") or 0)
        if key in by_day:
            by_day[key]["cost"] += cost
        if day and key != day:
            continue
        asked["calls"] += 1
        asked["read"] += int(row.get("read") or 0)
        asked["written"] += int(row.get("written") or 0)
        asked["cost"] = round(asked["cost"] + cost, 6)
        total["cost"] += cost
    if asked["calls"]:
        total["others"] = asked
    for row in [total, *by_day.values(), *by_model.values(), *by_chat.values()]:
        row["seconds"] = round(row["seconds"], 1)
        row["cost"] = round(row["cost"], 6)
    for row in by_model.values():
        # Written tokens per second of the turns' wall-clock time: tools and waits included.
        row["speed"] = round(row["written"] / row["seconds"], 1) if row["seconds"] else 0
    longest = sorted(turns, key=lambda row: row["seconds"], reverse=True)[:top]
    heaviest = sorted(by_chat.values(), key=lambda row: row["read"] + row["written"], reverse=True)[:top]
    return {"days": days, "from": keys[0], "to": keys[-1], "day": day if day in by_day else None,
            "total": total, "by_day": list(by_day.values()),
            "by_model": sorted(by_model.values(), key=lambda row: row["read"] + row["written"], reverse=True),
            "longest": longest, "chats": heaviest}
