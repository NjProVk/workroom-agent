"""Watchers (Settings -> Schedule): what one looks at, what counts as an event, and when.

This is the plain code that decides: a source gives a Reading (watch_sources), look() compares it with what was there
before and says whether something happened. No model is asked and nothing is sent here (watch_hub.py, watch_steps.py).
The first reading is where a watcher starts from, never news. A condition that holds is told once, and again only
after it has stopped holding: for a number that means clearly past its border, so that a price shivering around it
wakes nobody."""
from __future__ import annotations

from datetime import datetime
import difflib
import math
import os
import re
import secrets
import time
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

from . import schedules
from .connections import chosen_with
from .secrets import protect, unprotect
from .watch_sources import FASTEST, KINDS, Reading, own_kind, state_kind
from .workspace import remote_path
from .wrong import Wrong

LIMIT, STEPS, CONDITIONS, LINES = 100, 8, 6, 300
LONGEST = 7 * 24 * 60
MARGIN = 0.005      # how far past its border a number must go before it counts as gone back
KEPT = 60_000       # characters of the last reading kept to compare with
SEEN = 3000         # entries of a feed or files of a folder remembered
NUMBERS = ("below", "above", "moved", "fell", "rose")
WORDS = ("appears", "gone")
# What can be asked of a source: whether an address answers has no price, a page is not silent.
WHEN = {"items": ("new", "change", *WORDS), "alive": ("down", "up"), "value": ("change", *NUMBERS, *WORDS)}
MODES = ("plan", "default", "acceptEdits", "bypassPermissions")  # from the strictest
STEP_KINDS = ("app", "channel", "agent", "scheme", "shown", "post")
IDENTIFIER = re.compile(r"[a-z0-9]{6,32}")
SECRET_NAME = re.compile(r"(?i)(?:^|[^a-z])key$|apikey|^appid$|token|secret|passw|pwd|auth(?!or)|signature|^sig$|session|credential")
SECRET_PART = re.compile(r"(?=.*\d)(?:[A-Za-z0-9~+=]{20,}|(?=.*[a-z])(?=.*[A-Z])[\w~.:+=-]{40,})")
HIDDEN, LOST = "***", "lost"  # what stands for a key; a key that did not come with a settings file

NUMBER = re.compile(r"[-−+]?(?:\d{1,3}(?:[\s\u00a0\u2009\u202f'’]\d{3})+(?!\d)(?:[.,]\d+)?|\d[\d.,]*(?:[eE][-+]?\d+)?)")


def number(text) -> float | None:
    """The first number in a text, as people write one: 92 000 ₽, $1,234.56, 1.234,56 €."""
    found = NUMBER.search(str(text or ""))
    if not found:
        return None
    raw = re.sub(r"[\s\u00a0\u2009\u202f'’]", "", found[0]).replace("−", "-").rstrip(".,")
    comma, dot = raw.rfind(","), raw.rfind(".")
    if comma >= 0 and dot >= 0:  # the last of the two is the decimal one
        raw = raw.replace(",", "") if dot > comma else raw.replace(".", "").replace(",", ".")
    elif comma >= 0:
        raw = raw.replace(",", "") if raw.count(",") > 1 or re.fullmatch(r"[-+]?[1-9]\d{0,2},\d{3}", raw) else raw.replace(",", ".")
    elif raw.count(".") > 1:
        raw = raw.replace(".", "")
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def plain(text) -> str:
    return " ".join(str(text or "").split())


# What is saved ------------------------------------------------------------------------------------
def shown_address(url, path_too=False) -> str:
    """An address without what opens it: a password, a key among its parameters, a long secret in its path. path_too: a
    webhook's, whose whole path is as good as a key."""
    parts = urlsplit(url)
    host = (HIDDEN + "@" if parts.username or parts.password else "") + parts.netloc.rpartition("@")[2]
    if path_too and (parts.path.strip("/") or parts.query):
        return f"{parts.scheme}://{host}/{HIDDEN}"
    path = "/".join(HIDDEN if SECRET_PART.fullmatch(part) else part for part in parts.path.split("/"))
    query = "&".join(quote(name, safe="[]") + "=" + (HIDDEN if SECRET_NAME.search(name) and value else quote(value, safe="/:,+")) for name, value in parse_qsl(parts.query, True))
    return urlunsplit((parts.scheme, host, path, query if HIDDEN in query else parts.query, ""))


def address(row) -> str:
    """The whole address of a source or of a step, with what is not shown of it."""
    if row.get("protected_address") == LOST:
        return ""
    return unprotect(row["protected_address"]) if row.get("protected_address") else row.get("address") or ""


def clean_address(row, old, field, path_too=False) -> dict:
    """{"address": as it may be shown, "protected_address": the whole of it, when a part is hidden}. The page and the
    agent send back what they were shown: that keeps the address that was there."""
    given = str(row.get("address") or "").strip()
    kept = next((one for one in old if one.get("protected_address") and one.get("address") == given), None)
    if kept:
        return {"address": given, "protected_address": kept["protected_address"]}
    try:
        parts = urlsplit(given)
        fine = parts.scheme in {"http", "https"} and bool(parts.hostname) and HIDDEN not in given and len(given) <= 4000 and (parts.port or 1) > 0
    except ValueError:
        fine = False
    if not fine:
        raise Wrong("Enter an address that begins with https:// or http://", "watchWrongAddress", field=field)
    shown = shown_address(given, path_too)
    return {"address": shown, **({"protected_address": protect(given)} if shown != urlunsplit((*parts[:4], "")) else {})}


def clean_source(row, old=None) -> dict:
    row = row if isinstance(row, dict) else {}
    kind = str(row.get("kind") or "")
    if kind not in KINDS and not own_kind(kind):
        raise Wrong("Choose what to watch", "watchWrongKind", field="kind")
    result: dict = {"kind": kind}
    if kind in {"page", "feed", "json"}:
        result.update(clean_address(row, [old or {}], "address"), local=bool(row.get("local")))
    if kind == "page":
        place = row.get("place") if isinstance(row.get("place"), dict) else {}
        result["place"] = {"selector": str(place.get("selector") or "").strip()[:1000], "near": plain(place.get("near"))[:200], "text": plain(place.get("text"))[:300]}
        result["render"] = bool(row.get("render"))
    if kind == "json":
        result["path"] = str(row.get("path") or "").strip()[:500]
    if kind == "alive":
        given = str(row.get("address") or "").strip()
        if re.match(r"(?i)https?://", given):
            result.update(clean_address(row, [old or {}], "address"))
        elif re.fullmatch(r"(?:[\w.-]+|\[[0-9a-fA-F:.]+\]):\d{1,5}", given) and 0 < int(given.rpartition(":")[2]) < 65536:
            result["address"] = given
        else:
            raise Wrong("Enter an address (https://…) or a name with a port (server:22)", "watchWrongAlive", field="address")
        result["local"] = bool(row.get("local"))
    if kind == "folder":
        folder = str(row.get("folder") or "").strip()
        if not folder:
            raise Wrong("Choose a folder", "watchWrongFolder", field="folder")
        result.update(folder=folder[:1000], mask=plain(row.get("mask"))[:300], deep=bool(row.get("deep")))
    if kind == "command":
        command = str(row.get("command") or "").strip()
        if not command:
            raise Wrong("Write the command", "watchWrongCommand", field="command")
        result.update(command=command[:4000], cwd=str(row.get("cwd") or "").strip()[:1000])
    if kind == "mcp":
        result.update(server=str(row.get("server") or "")[:80], tool=str(row.get("tool") or "").strip()[:120], args=row.get("args") if isinstance(row.get("args"), dict) else {})
        if not result["server"] or not result["tool"]:
            raise Wrong("Choose the MCP server and its tool", "watchWrongTool", field="tool")
    if own_kind(kind):
        config = row.get("config") if isinstance(row.get("config"), dict) else {}
        result["config"] = {str(name)[:60]: value if isinstance(value, (bool, int, float)) else str(value)[:4000] for name, value in list(config.items())[:40]}
    return result


def clean_when(rows, kind) -> list[dict]:
    allowed, result = WHEN[state_kind(kind)] if not own_kind(kind) else tuple(dict.fromkeys(sum(WHEN.values(), ()))), []
    for index, row in enumerate(rows if isinstance(rows, list) else []):
        sort = row.get("is") if isinstance(row, dict) else ""
        if sort not in allowed:
            raise Wrong("This cannot be asked of what is watched", "watchWrongWhen", field="when")
        item = {"is": sort}
        if sort in NUMBERS:
            value = number(row.get("value"))
            if value is None or sort in {"moved", "fell", "rose"} and value <= 0:
                raise Wrong("Write a number", "watchWrongNumber", field=f"when-{index}")
            item["value"] = value
        if sort in WORDS:
            item["value"] = plain(row.get("value"))[:200]
            if not item["value"]:
                raise Wrong("Write the word to look for", "watchWrongWord", field=f"when-{index}")
        if sort == "down":
            item["times"] = whole(row.get("times"), 2, 1, 100)
        result.append(item)
    if not 0 < len(result) <= CONDITIONS:
        raise Wrong("Say when to tell", "watchWrongWhen", field="when")
    return result


def clean_steps(rows, old=()) -> list[dict]:
    result = []
    for index, row in enumerate(rows if isinstance(rows, list) else []):
        sort, field = row.get("do") if isinstance(row, dict) else "", f"do-{index}"
        if sort not in STEP_KINDS:
            raise ValueError("A step is one of: " + ", ".join(STEP_KINDS))
        item: dict = {"do": sort}
        if sort == "channel":
            item.update(to=str(row.get("to") or "")[:60], after=whole(row.get("after"), 0, 0, 1440))
        if sort == "agent":
            item.update(task=str(row.get("task") or "").strip()[:20_000], folder=str(row.get("folder") or "")[:1000], model=str(row.get("model") or "")[:200], connection=str(row.get("connection") or "")[:40],
                        permission_mode=row.get("permission_mode") if row.get("permission_mode") in MODES else "default")
            if not item["task"]:
                raise Wrong("Write what the agent is to do", "watchWrongTask", field=field)
        if sort == "scheme":
            item.update(scheme=str(row.get("scheme") or "")[:60], task=str(row.get("task") or "").strip()[:20_000])
            if not item["scheme"]:
                raise Wrong("Choose the scheme", "watchWrongScheme", field=field)
        if sort == "shown":  # what the user showed once in the browser (shown_hub.py)
            item.update(action=str(row.get("action") or "")[:60])
            if not item["action"]:
                raise Wrong("Choose the action", "watchWrongShown", field=field)
        if sort == "post":
            item.update(clean_address(row, [one for one in old if one.get("do") == "post"], field, True))
        result.append(item)
    if not 0 < len(result) <= STEPS:
        raise Wrong(f"Between one step and {STEPS}", "watchWrongSteps", field="do")
    return result


def whole(value, usual, low, high) -> int:
    try:
        return max(low, min(high, int(float(value))))
    except (TypeError, ValueError, OverflowError):
        return usual


def clean(row, old=None) -> dict:
    """A watcher as it is saved; raises Wrong naming the field."""
    row, old = row if isinstance(row, dict) else {}, old or {}
    name = plain(row.get("name"))[:80]
    if not name:
        raise Wrong("Give the watcher a name", "watchWrongName", field="name")
    source = clean_source(row.get("source"), old.get("source"))
    judge = row.get("judge") if isinstance(row.get("judge"), dict) else {}
    judge = {"on": bool(judge.get("on")), "ask": str(judge.get("ask") or "").strip()[:2000], "model": str(judge.get("model") or "")[:200], "connection": str(judge.get("connection") or "")[:40]}
    if judge["on"] and not judge["ask"]:
        raise Wrong("Say what matters to you", "watchWrongJudge", field="judge")
    quiet_, most = (row.get(key) if isinstance(row.get(key), dict) else {} for key in ("quiet", "most"))
    hours = {side: str(quiet_.get(side) or usual) for side, usual in (("from", "23:00"), ("to", "08:00"))}
    for side, value in hours.items():
        if not schedules.TIME.fullmatch(value):
            raise Wrong("Time must be HH:MM", "wrongTaskTime", field="quiet-" + side)
    made = row.get("made") if isinstance(row.get("made"), dict) else {}
    return {"id": row["id"] if IDENTIFIER.fullmatch(str(row.get("id") or "")) else secrets.token_hex(6), "name": name, "source": source,
            "when": clean_when(row.get("when"), source["kind"]), "match": "all" if row.get("match") == "all" else "any", "judge": judge,
            "do": clean_steps(row.get("do"), old.get("do") or ()),
            "every": folder_every(source) if source["kind"] == "folder" else whole(row.get("every"), 30, FASTEST.get(source["kind"], 5), LONGEST), "quiet": {"on": bool(quiet_.get("on")), **hours},
            "most": {"model": whole(most.get("model"), 3, 0, 200), "told": whole(most.get("told"), 10, 1, 500)}, "paused": bool(row.get("paused")),
            "made": {"by": "agent" if made.get("by") == "agent" else "user", "chat": str(made.get("chat") or "")[:64], "project": str(made.get("project") or "")[:1000]},
            "created": float(row.get("created") or 0) or time.time()}


def public(value):
    """A watcher or a part of it for the page, the agent, a file: what is hidden of an address stays here."""
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items() if not key.startswith("protected_")}
    return [public(item) for item in value] if isinstance(value, list) else value


def bind(row, values, old=None) -> dict:
    """Each model a watcher names goes with the connection it was chosen with (connections.chosen_with): the one it had
    while that is there and the name is the same, else the one in use. A model of Settings -> Other models has its own."""
    others = {one.get("id") for one in values.get("external_agents") or []}
    there = {one["id"] for one in values.get("connections") or []}
    before = [part for part in ([old["judge"], *old["do"]] if old else []) if part.get("connection") in there]
    for part in (row["judge"], *(step for step in row["do"] if step["do"] == "agent")):
        same = next((one for one in before if one.get("model") == part.get("model")), None)
        part["connection"] = "" if part.get("model") in others else chosen_with(values, part, same)
    return row


def folder_every(source) -> int:
    """A folder is looked at each minute; one with all that is in it, or one on another computer, less often. It is not
    watched through the system: Windows would then hold the folders above it, and nobody could rename them."""
    return 5 if source.get("deep") or remote_path(source["folder"]) else 1


def carried(rows) -> list[dict]:
    """The watchers for a settings file (settings_transfer.py)."""
    return [{key: value for key, value in public(row).items() if key != "made"} for row in rows]


def arrived(rows) -> list[dict]:
    """The watchers of a settings file, as new ones and paused: the user looks at each before it starts. One that would
    run a program here or call a tool is left out, as a scheme's commands are, and no agent comes with full access. A key
    that stood in an address did not come along: the address is to be typed again."""
    def keyless(part):
        return {**part, "protected_address": LOST if HIDDEN in str(part.get("address") or "") else ""}
    result = []
    for row in rows if isinstance(rows, list) else []:
        try:
            if row["source"]["kind"] in {"command", "mcp"} or any(remote_path(str(place or "").strip()) for place in (row["source"].get("folder"), *(step.get("folder") for step in row["do"]))):
                continue  # a folder on another computer: just looking there offers it the user's login
            steps = [{**step, "permission_mode": "default"} if step.get("do") == "agent" else step for step in row["do"]]
            taken = {**row, "id": "", "do": steps, "paused": True, "created": 0, "source": {**row["source"], "local": False}}
            result.append(clean(taken, {"source": keyless(row["source"]), "do": [keyless(step) for step in steps]}))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return result[:LIMIT]


# What happened ------------------------------------------------------------------------------------
def fresh() -> dict:
    """What a watcher knows before it has looked: kept beside it, not in it."""
    return {"started": False, "marks": [], "text": "", "seen": [], "own": [], "last": None, "down": False, "at": 0.0, "next": 0.0, "slow": 1, "failed": 0, "trouble": None, "unseen": 0,
            "day": {}, "held": [], "later": [], "chat": "", "woken": 0, "kept": {}, "journal": []}


def look(row, state, reading: Reading) -> dict | None:
    """Compares a reading with what was there before, and remembers it. An event, or None:
    {"why": the conditions that were met, "from", "to", "items"}."""
    first, marks = not state["started"], state["marks"]
    if len(marks) != len(row["when"]):
        marks[:] = [{} for _ in row["when"]]
    seen = set(state["seen"])
    new = [item for item in reading.items or [] if item["id"] not in seen] if not first else []
    # A file's id is its path and its time: one that was only changed has not gone.
    paths = {item["id"].split("\n")[0] for item in reading.items or []}
    left = [path for path in dict.fromkeys(one.split("\n")[0] for one in state["seen"]) if path not in paths] if reading.leaves and not first else []
    was = {"text": state["text"], "last": state["last"]}
    silence(row, state)
    found = [met(condition, mark, reading, new, left, was, first) for condition, mark in zip(row["when"], marks)]
    state["text"], state["last"], state["started"] = (reading.text or "")[:KEPT], summary(reading), True
    if reading.items is not None:
        ids = [item["id"] for item in reading.items]
        # An entry that left a feed and came back is not new; a file of a folder that did is.
        state["seen"] = ids if reading.leaves else list(dict.fromkeys([*ids, *state["seen"]]))[:SEEN]
    if first:
        return None
    items = new
    if row["match"] == "all":
        for condition, one in zip(row["when"], found):
            if condition["is"] in {"new", *WORDS} and reading.items is not None:
                items = [item for item in items if item in one["items"]]
        happened = all(one["now"] for one in found) and any(one["edge"] for one in found) and (reading.items is None or bool(items or left))
        why = [condition["is"] for condition in row["when"]] if happened else []
    else:
        why = [condition["is"] for condition, one in zip(row["when"], found) if one["edge"]]
        if reading.items is not None:
            items = [item for item in new if any(item in one["items"] for one in found if one["edge"])]
    if not why:
        return None
    before, after = difference(was["text"], state["text"]) if reading.items is None and reading.number is None and reading.up is None else (was["last"], state["last"])
    return {"why": why, "from": before if reading.items is None else "", "to": after if reading.items is None else "", "items": items[:30],
            **({"left": left[:30]} if left and "change" in why else {})}


def expect(state, reading: Reading, files):
    """Files the watcher's own action brought stand there already: none of them is news. A file changed since is."""
    def plainly(path):
        return os.path.normcase(os.path.realpath(path))
    own = set(map(plainly, files))
    state["seen"] += [item["id"] for item in reading.items or [] if own and item["id"] not in state["seen"] and plainly(item["id"].split("\n")[0]) in own]


def met(condition, mark, reading, new, left, was, first) -> dict:
    """{"now": whether the condition holds, "edge": whether that is news, "items": the entries it is true of}."""
    sort, value = condition["is"], condition.get("value")
    if sort == "new":
        return {"now": bool(new), "edge": bool(new), "items": new}
    if sort == "change":
        changed = not first and (bool(new or left) if reading.items is not None else plain(reading.text) != plain(was["text"]))
        return {"now": changed, "edge": changed, "items": new}
    if sort == "down":
        mark["down"] = 0 if reading.up else mark.get("down", 0) + 1
        return held(mark, mark["down"] >= condition["times"], False, reading.up, False)
    if sort == "up":
        # Only after a silence that counted: the watcher's own "down" says how long that is (see silence()).
        edge = bool(reading.up and mark.get("silent", 0) >= mark.get("times", 1) and not first)
        mark["silent"] = 0 if reading.up else mark.get("silent", 0) + 1
        return {"now": edge, "edge": edge, "items": []}
    if sort in WORDS:
        word = plain(value).casefold()
        if reading.items is not None:
            there = [item for item in new if word in plain(f"{item['title']} {item.get('text') or ''}").casefold()]
            there = there if sort == "appears" else [item for item in new if item not in there]
            return {"now": bool(there), "edge": bool(there), "items": there}
        there = word in plain(reading.text).casefold()
        holds = there if sort == "appears" else not there
        return held(mark, holds, first, not holds)
    return numbers(sort, value, mark, reading.number, first)


def held(mark, holds, first, gone, quiet_first=True) -> dict:
    """A condition that lasts is news when it begins, and may be news again once it is gone."""
    edge = bool(holds and not mark.get("held") and not (first and quiet_first))
    if holds:
        mark["held"] = True
    elif gone:
        mark["held"] = False
    return {"now": bool(holds), "edge": edge, "items": []}


def numbers(sort, value, mark, now, first) -> dict:
    if now is None:
        return {"now": False, "edge": False, "items": []}
    if sort in {"below", "above"}:
        way, room = (1 if sort == "below" else -1), abs(value) * MARGIN
        return held(mark, (now - value) * way < 0, first, (now - value) * way > room or (not room and now == value))
    # Counted from the last event; a fall from the highest since, a rise from the lowest.
    since = mark.get("since")
    if first or since is None:
        mark["since"] = now
        return {"now": False, "edge": False, "items": []}
    if sort == "fell":
        since = max(since, now)
    elif sort == "rose":
        since = min(since, now)
    share = abs(now - since) / abs(since) * 100 if since else (math.inf if now != since else 0)
    edge = share >= value - 1e-9
    mark["since"] = now if edge else since
    return {"now": edge, "edge": edge, "items": []}


def silence(row, state):
    """"Answers again" follows the silence that was told: as long as this watcher's own "down" asks for."""
    times = next((condition["times"] for condition in row["when"] if condition["is"] == "down"), 1)
    for condition, mark in zip(row["when"], state["marks"]):
        if condition["is"] == "up":
            mark["times"] = times


def holds_now(row, state) -> list[str]:
    """The conditions that are true already: the page and the agent say so when the watcher starts."""
    return [condition["is"] for condition, mark in zip(row["when"], state["marks"]) if mark.get("held")]


def summary(reading: Reading) -> str:
    """A reading in one line, for the list and the journal."""
    if reading.items is not None:
        return reading.items[0]["title"][:200] if reading.items else ""
    return plain(reading.text)[:200]


def difference(before, after, limit=1500) -> tuple[str, str]:
    """The lines that differ: what was, what is."""
    old, new = ([plain(line) for line in text.splitlines() if plain(line)] for text in (before, after))
    gone, come = [], []
    for sort, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes() if len(old) + len(new) < 4000 else [("replace", 0, len(old), 0, len(new))]:
        if sort != "equal":
            gone += old[a:b]
            come += new[c:d]
    return "\n".join(gone)[:limit], "\n".join(come)[:limit]


# When ----------------------------------------------------------------------------------------------
def plan(row, state, now, slow=False, wait=0.0):
    """When to look next. A site that asks to come less often is asked half as often each time it says so (and not before
    the time it named), and as often as before only little by little."""
    state["slow"] = min(state["slow"] * 2, 4096) if slow else max(1, state["slow"] // 2)
    usual = max(row["every"], FASTEST.get(row["source"]["kind"], 5) or 5) * 60
    state["next"] = now + max(usual, min(usual * state["slow"], 86400), min(float(wait or 0), 7 * 86400) if slow else 0)


def clock_back(state, now) -> bool:
    """The computer's clock was ahead and has been put right: what was planned by it is far off, so it is done now."""
    if state["at"] <= now + 60:
        return False
    state.update(at=now, next=0.0, later=[{**one, "at": min(one["at"], now)} for one in state["later"]])
    return True


def quiet(hours, now: datetime) -> bool:
    if not hours.get("on"):
        return False
    start, end = (schedules.parse_time(hours[side]) for side in ("from", "to"))
    at = (now.hour, now.minute)
    return start <= at < end if start <= end else at >= start or at < end


def today(state, now: datetime) -> dict:
    if state["day"].get("date") != now.date().isoformat():
        state["day"] = {"date": now.date().isoformat(), "model": 0, "told": 0, "full": False}
    return state["day"]


def may(row, state, what, now: datetime) -> bool:
    """Whether today's limit has room for one more; it is counted."""
    day = today(state, now)
    if day[what] >= row["most"][what]:
        return False
    day[what] += 1
    return True


# The journal ------------------------------------------------------------------------------------------
def write(state, kind, at, **more) -> dict:
    """One line; looks that found nothing new are one line with their count."""
    journal, more = state["journal"], {key: value for key, value in more.items() if value not in (None, "", [], 0)}
    last = journal[-1] if journal else None
    if kind in {"same", "trouble", "offline", "slow"} and last and last["kind"] == kind and last.get("why") == more.get("why"):
        last.update(more, until=at, count=last.get("count", 1) + 1)
        return last
    journal.append({"kind": kind, "at": at, **more})
    del journal[:-LINES]
    return journal[-1]
