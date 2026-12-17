"""What a chat, a project's chats or all of them would have cost with another provider or model
(Settings -> Connection, "Don't know what it will come to?"): their requests counted again, with the
subagents, the cache and the compactions, and priced one by one (a long request may cost more per token).

Nothing is asked of a model, and no text is read: each answer keeps what the server counted. Answers
from before everything was counted (usage["all"]) are completed from what they do keep: the last 40
requests of a turn, a subagent's total and the size of its last request.

A model with a smaller context would have had to compact the chat more often. That is replayed
request by request by the engine's own rules: a summary is written, the conversation starts again
from it, and what stood in the provider's cache is read anew.
"""
from __future__ import annotations

from sim_gui.services.stats import when

# The smallest system prompt and tools to assume when a chat's first request is not known.
LEAST_BASE = 4000
LOCAL = {"llamacpp", "strata", "ollama"}
CACHE_LIVES = 5 * 60  # seconds a cloud keeps a conversation in its cache after it was last read


def number(value) -> int:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


def limits(context: int, ratio: float = 0.8) -> tuple[int, int, int]:
    """(when the engine compacts, how much recent history it keeps, the summary's size), as in
    agent_sim/core/summarize.py with its settings left as they come."""
    threshold = int(context * min(0.95, max(0.3, ratio)))
    return threshold, min(int(threshold * 0.3), threshold // 2), min(12000, max(2048, context // 20), threshold // 4)


def turn_calls(usage: dict, before: int, local: bool) -> list[tuple[int, int, int]]:
    """A turn's requests as (prompt, from the cache, read anew), oldest first. before: the size of the
    chat's request before this turn."""
    cache = usage.get("cache") or {}
    calls = []
    for row in cache.get("rows") or []:
        cached, fresh = number(row.get("cached")), number(row.get("fresh"))
        if local and not row.get("cause"):
            # A local server gave the cache's place to another chat or agent: a cloud keeps both.
            again = min(number(row.get("lost")), fresh)
            cached, fresh = cached + again, fresh - again
        if cached + fresh:
            calls.append((cached + fresh, cached, fresh))
    count = number(usage.get("calls"))
    missing = count - len(calls)
    if calls and missing > 0:
        # Only the last requests were kept, and the first one's split: those between grew evenly.
        first = number(cache.get("cached")) + number(cache.get("fresh_first")) or calls[0][0]
        rest = max(0, number(cache.get("fresh")) - sum(row[2] for row in calls) - number(cache.get("fresh_first")))
        earlier = [(first, number(cache.get("cached")), first - min(first, number(cache.get("cached"))))]
        for index in range(1, missing):
            prompt = first + (calls[0][0] - first) * index // missing
            fresh = min(prompt, rest // max(1, missing - 1))
            earlier.append((prompt, prompt - fresh, fresh))
        return earlier + calls
    if calls or not count:
        return calls
    # No cache was reported: the chat grew evenly from its last request to this turn's.
    last = number(usage.get("read"))
    start = before if 0 < before <= last else last
    for index in range(1, count + 1):
        prompt = start + (last - start) * index // count
        known = calls[-1][0] if calls else before
        cached = min(known, prompt)
        calls.append((prompt, cached, prompt - cached))
    return calls


def part(count=0, cached=0, fresh=0, written=0) -> dict:
    return {"calls": count, "cached": cached, "fresh": fresh, "written": written}


def add(total: dict, more: dict) -> None:
    for key in ("calls", "cached", "fresh", "written"):
        total[key] += number(more.get(key))


def written_length(agent: dict) -> int:
    """About how many tokens a subagent wrote, by the length of what its transcript keeps."""
    size = 0
    for message in agent.get("messages") or []:
        for block in (message.get("blocks") or []) if message.get("role") == "assistant" else []:
            size += len(str(block.get("text") or "")) if block.get("type") in {"content", "thinking"} \
                else len(str(block.get("args") or "")) if block.get("type") == "tool" else 0
    return size // 4


def helper_tokens(agent: dict) -> dict:
    """A subagent's conversation: every request repeats the one before it, so what it ever read anew
    is about its last request, and the rest of all it read came from the cache."""
    stats = agent.get("stats") or {}
    calls, total = number(stats.get("model_calls")), number(stats.get("total_tok"))
    written = number(stats.get("written")) or written_length(agent)
    written = min(written, total // 2) if total else written
    read = max(0, total - written)
    fresh = min(read, number(stats.get("context_used")) or read // max(1, calls))
    return part(calls, read - fresh, fresh, written)


def requests(turns, context: int, ratio: float):
    """The main agent's requests with a model of this context (0: as they were), each as (cached,
    fresh, written), and how many compactions the context would have forced; None when the chat's
    system prompt and tools alone would not leave it room to work."""
    rows, compactions = [], 0
    threshold, keep, summary = limits(context, ratio) if context else (0, 0, 0)
    base, removed, last = 0, 0, 0
    for calls, written in turns:
        each, rest = divmod(written, len(calls))
        for index, (prompt, cached, fresh) in enumerate(calls):
            base = base or max(LEAST_BASE, min(prompt, 60000))
            if prompt < last * 0.6:
                removed = 0  # the chat itself was compacted here
            last = prompt
            size = max(prompt - removed, min(prompt, base))
            if threshold and size > threshold:
                after = min(size, base + summary + keep)
                if base + summary >= threshold or after >= threshold:
                    return None
                compactions += 1
                rows.append((0, size, summary))  # the summary is asked for in a request of its own
                removed, size = prompt - after, after
                cached, fresh = min(base, size), size - min(base, size)
            elif removed:
                fresh = size if not cached else min(fresh, size)
                cached = size - fresh
            rows.append((cached, fresh, each + (rest if index == len(calls) - 1 else 0)))
    return rows, compactions


def steady(turns):
    """A server that keeps no cache reports nothing taken from it; others would have had every
    request's beginning, the one before it."""
    calls = [call for rows, _written in turns for call in rows]
    if len(calls) < 3 or any(cached for _prompt, cached, _fresh in calls):
        return turns
    result, before = [], 0
    for rows, written in turns:
        again = []
        for prompt, _cached, _fresh in rows:
            cached = before if before <= prompt else 0
            again.append((prompt, cached, prompt - cached))
            before = prompt
        result.append((again, written))
    return result


def read_chat(session: dict) -> dict:
    """One chat's figures: its turns' requests, its subagents and compactions, what it did cost."""
    local = str((session.get("stats") or {}).get("provider") or "") in LOCAL
    turns, helpers, summaries = [], part(), part()
    before, cost, priced, answers, exact, compactions, agents_known, ended = 0, 0.0, 0, 0, True, 0, False, None
    for message in session.get("messages") or []:
        if message.get("role") != "assistant":
            continue
        usage = message.get("usage") or {}
        paid = usage.get("cost")
        if isinstance(paid, (int, float)) and not isinstance(paid, bool):
            cost += paid
            priced += 1
        folded = [block for block in message.get("blocks") or [] if block.get("type") == "tool" and block.get("name") == "compact_context"
                  and block.get("state") == "done" and number((block.get("args") or {}).get("before"))]
        compactions += len(folded)
        every = usage.get("all") if isinstance(usage.get("all"), dict) else None
        if every:
            add(helpers, every.get("helpers") or {})
            add(summaries, every.get("summaries") or {})
            agents_known = True
        else:
            for block in folded:
                size = number(block["args"]["before"])
                add(summaries, part(1, 0, size, limits(number(block["args"].get("limit")) or size)[2]))
        calls = turn_calls(usage, before, local)
        began, last = when(message.get("at")), ended
        if began:
            ended = began.timestamp() + float(message.get("elapsed") or 0)
        if not calls:
            continue
        if local and began and last and began.timestamp() - last > CACHE_LIVES:
            # Its own server still had the chat after the pause; a cloud would have forgotten it.
            calls[0] = (calls[0][0], 0, calls[0][0])
        answers += 1
        main = (every or {}).get("main") or {}
        exact = exact and bool(every)
        turns.append((calls, number(main.get("written")) or number(usage.get("written"))))
        before = calls[-1][0]
    turns = steady(turns)
    agents = session.get("subagents") or {}
    if not agents_known:
        for agent in agents.values():
            add(helpers, helper_tokens(agent))
    return {"turns": turns, "helpers": helpers, "summaries": summaries, "agents": len(agents), "compactions": compactions, "answers": answers,
            "cost": cost, "priced": priced, "exact": exact, "largest": max((call[0] for calls, _written in turns for call in calls), default=0)}


def price(offer: dict, rows) -> float:
    """Dollars for requests (cached, fresh, written, how many) at an offer's prices per million tokens.
    A request longer than one of its steps costs that step's prices, all of it."""
    steps = sorted((step for step in offer.get("steps") or [] if number(step.get("from"))), key=lambda step: step["from"])
    total = 0.0
    for cached, fresh, written, count in rows:
        size, at = (cached + fresh) / max(1, count), offer
        for step in steps:
            if size > step["from"]:
                at = step
        read_in = at.get("prompt") or 0
        read = at["cache_read"] if at.get("cache_read") is not None else read_in
        write = at["cache_write"] if at.get("cache_write") is not None else read_in
        if offer.get("cache") is False:
            cached, fresh, read, write = 0, cached + fresh, read_in, read_in
        total += cached * read + fresh * write + written * (at.get("completion") or 0)
    return total / 1e6


def compute(sessions, offers=(), ratio: float = 0.8) -> dict:
    """The chats' requests all together, and what they come to at each offer's prices: {"key", "context"
    (a company may run the model with a smaller one), "prompt", "completion", "cache_read",
    "cache_write", "steps", "cache": False when nothing would be kept in its cache}."""
    chats = [row for row in (read_chat(session) for session in sessions) if row["turns"] or row["helpers"]["calls"]]
    others = [(row[name]["cached"], row[name]["fresh"], row[name]["written"], row[name]["calls"])
              for row in chats for name in ("helpers", "summaries") if row[name]["calls"]]
    largest = max((row["largest"] for row in chats), default=0)
    made = {}

    def counted(context):
        if context * ratio >= largest:
            context = 0
        if context not in made:
            rows, compactions = list(others), 0
            for chat in chats:
                one = requests(chat["turns"], context, ratio)
                if one is None:
                    rows = None
                    break
                rows += [(*row, 1) for row in one[0]]
                compactions += one[1]
            made[context] = None if rows is None else (rows, {
                "calls": sum(row[3] for row in rows), "cached": sum(row[0] for row in rows), "fresh": sum(row[1] for row in rows),
                "written": sum(row[2] for row in rows), "compactions": compactions})
        return made[context]
    result = {}
    for offer in offers:
        one = counted(number(offer.get("context")) or 0)
        result[str(offer.get("key"))] = {"small": True} if one is None else {"usd": round(price(offer, one[0]), 8), **one[1]}
    answers = sum(row["answers"] for row in chats)
    priced = sum(row["priced"] for row in chats)
    return {"chats": len(chats), "answers": answers, "agents": sum(row["agents"] for row in chats),
            "compactions": sum(row["compactions"] for row in chats), "exact": bool(chats) and all(row["exact"] for row in chats),
            "tokens": (counted(0) or ([], {}))[1], "offers": result,
            # What was really paid, when every answer says so: something to hold the figure against.
            "paid": round(sum(row["cost"] for row in chats), 6) if priced and priced >= answers else None}


def choices(sessions) -> dict:
    """The chats there is something to count in, the latest first, and their projects."""
    chats, projects = [], {}
    for session in sessions:
        calls = tokens = 0
        for message in session.get("messages") or []:
            usage = message.get("usage") or {} if message.get("role") == "assistant" else {}
            count = number(usage.get("calls"))
            calls += count
            tokens += count * number(usage.get("read"))
        if not calls:
            continue
        project = str(session.get("project") or "") if not session.get("temporary") else ""
        chats.append({"id": session["id"], "title": str(session.get("title") or "")[:160], "project": project, "updated": session.get("updated") or "",
                      "tokens": tokens})
        if project:
            row = projects.setdefault(project, {"project": project, "chats": 0, "tokens": 0, "updated": ""})
            row["chats"] += 1
            row["tokens"] += tokens
            row["updated"] = max(row["updated"], session.get("updated") or "")
    return {"chats": sorted(chats, key=lambda row: row["updated"], reverse=True),
            "projects": sorted(projects.values(), key=lambda row: row["updated"], reverse=True)}
