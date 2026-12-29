"""Saved connections (Settings -> Connection): a model server with its key, its model and everything that goes with that
server, to switch between with one press.

The connection in use stands in the settings' own fields (ollama_host, model, sampling...), which the whole app reads; its
row in "connections" is brought up to date at every save (sync). The other rows wait as they were left. A chat may work
with another one than the app (bridge.py, chosen_options): what it needs from the row is options().

A key belongs to its row and to the server it was typed for (key_host): it goes to no other address."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import re
from urllib.parse import urlsplit
import uuid

from . import providers, sampling
from .wrong import Wrong

# What depends on the server. The mode, the permissions, the tools and the rest of the agent stay as they are.
KEYS = ("ollama_host", "api_provider", "model", "model_context_tokens", "context_auto", "use_think", "reasoning_effort",
        "sampling", "sampling_extra", "openrouter_sort", "openrouter_order", "openrouter_fallbacks", "openrouter_zdr", "single_model_stream",
        "llama_slots", "slot_save", "slot_save_min_tokens", "claude_prompt_cache", "model_silence_timeout")
LIMIT, NAME = 50, 60
USUAL = "http://localhost:11434"  # where the engine looks when no address is given
NAMES = {"openrouter": "OpenRouter", "anthropic": "Claude", "ollama": "Ollama", "llamacpp": "llama.cpp", "strata": "Strata"}


# What each value may be: for a save, a settings file and the file on the disk alike -----------------------------------------
def address(key, value) -> str:
    try:
        text = value.strip()
        parts = urlsplit(text)
        fine = parts.scheme in {"http", "https"} and bool(parts.hostname) and "@" not in parts.netloc and not re.search(r"[\s\\\x00-\x1f\x7f]", text) \
            and (parts.port is None or parts.port > 0)
    except (AttributeError, ValueError):
        text, fine = value, False
    if text != "" and not fine:
        raise Wrong("Enter an HTTP(S) API URL without embedded credentials", "wrongAddress", field=key)
    return text


def number(low, high):
    def checked(key, value):
        try:
            whole = int(value)
        except (TypeError, ValueError, OverflowError):
            whole = low - 1
        if not low <= whole <= high:
            raise Wrong(f"{key}: expected {low}–{high}", "wrongNumber", field=key, low=low, high=high)
        return whole
    return checked


def one_of(choices):
    def checked(key, value):
        if not isinstance(value, str) or value not in choices:
            raise ValueError(f"Invalid {key}")
        return value
    return checked


def flag(key, value):
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be a boolean")
    return value


def model_name(key, value):
    if not isinstance(value, str) or len(value) > 1000:
        raise ValueError(f"Invalid {key}")
    return value


def parameters(_key, values):
    """sampling.clean, one number at a time, for the page to know which is wrong."""
    for key, value in values.items() if isinstance(values, dict) else ():
        try:
            sampling.clean({key: value})
        except (ValueError, OverflowError) as exc:
            if key not in sampling.FIELDS:
                raise
            _kind, low, high = sampling.FIELDS[key]
            raise Wrong(str(exc), "wrongNumber", field=key, low=low, high=high) from None
    return sampling.clean(values)


def own_fields(key, value):
    try:
        if not isinstance(value, str):
            raise ValueError("The request's own fields are written as JSON")
        sampling.extra(value)
    except ValueError as exc:
        raise Wrong(str(exc), "samplingExtraTaken" if "cannot change" in str(exc) else "samplingExtraInvalid", field=key) from None
    return value


def companies(_key, order):
    """OpenRouter's provider tags, as its endpoint list names them ("deepinfra/turbo", "groq")."""
    if not isinstance(order, list) or len(order) > 30 or not all(isinstance(row, str) and COMPANY.fullmatch(row.strip()) for row in order):
        raise ValueError("Invalid OpenRouter providers")
    return list(dict.fromkeys(row.strip().lower() for row in order))


COMPANY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,80}")
RULES = {"ollama_host": address, "api_provider": one_of(providers.PROVIDERS), "model": model_name, "model_context_tokens": number(1024, 10_000_000),
         "reasoning_effort": one_of({"low", "medium", "high"}), "sampling": parameters, "sampling_extra": own_fields,
         "openrouter_sort": one_of({"", "throughput", "price", "latency"}), "openrouter_order": companies,
         "slot_save_min_tokens": number(0, 10_000_000), "model_silence_timeout": number(0, 3600)}


def checked(values) -> dict:
    """What a connection holds, as it may be kept; raises for the first value that may not."""
    return {key: RULES.get(key, flag)(key, values[key]) for key in KEYS if key in values}


def mended(values, usual) -> tuple[dict, list]:
    """The same of a file on the disk: a wrong value gives way to the usual one. (the values, the keys that were wrong)."""
    good, wrong = {}, []
    for key in KEYS:
        if key in values:
            try:
                good[key] = RULES.get(key, flag)(key, values[key])
            except (ValueError, OverflowError):
                good[key] = deepcopy(usual[key])
                wrong.append(key)
    return good, wrong


def same(first, second) -> bool:
    """One server, by scheme, name and port. Two servers on this computer are two."""
    first, second = (str(url or "").strip().rstrip("/") or USUAL for url in (first, second))
    try:
        return first == second or providers.same_origin(first, second)
    except ValueError:
        return False  # not an address at all


def find(values, identifier):
    return next((row for row in values.get("connections") or [] if row["id"] == identifier), None) if identifier else None


def active(values):
    return find(values, values.get("connection"))


def options(row) -> dict:
    return {key: deepcopy(value) for key, value in row["values"].items() if key in KEYS}


def named(values, identifier="") -> str:
    """A name the user knows the server by, unlike the others' names."""
    host, provider = str(values.get("ollama_host") or "") or USUAL, values.get("api_provider") or "auto"
    preset = next((row for row in providers.PRESETS if same(row["url"], host)), None)
    if provider == "auto" and preset and not (preset.get("local") and preset["provider"] in {"llamacpp", "strata"}):
        name = NAMES.get(preset["id"], preset["name"])
    else:
        parts = urlsplit(host)
        name = NAMES.get(provider) or parts.netloc.rpartition("@")[2] or host
    return free(values, name, identifier)


def free(values, name, identifier="") -> str:
    taken = {row["name"].casefold() for row in values.get("connections") or [] if row["id"] != identifier}
    number, made = 1, name[:NAME]
    while made.casefold() in taken:
        number += 1
        made = f"{name[:NAME - 4]} {number}"
    return made


def clean_name(values, name, identifier="") -> str:
    name = " ".join(str(name or "").split())[:NAME]
    if not name:
        raise Wrong("Name the connection", "wrongNoName")
    if any(row["name"].casefold() == name.casefold() and row["id"] != identifier for row in values.get("connections") or []):
        raise Wrong(f"The name {name} is taken", "wrongNameTwice", name=name)
    return name


def sync(values) -> None:
    """The row of the connection in use takes what the settings' fields hold now. Rows are never written to: a save that
    is refused half way leaves the old ones as they were."""
    rows, now = list(values.get("connections") or []), active(values)
    if now is None:
        if not (values.get("ollama_host") or values.get("model")):
            return
        # The first one: what the user had before there were connections, or has just set up.
        now = {"id": values.get("connection") or ("first" if not rows else uuid.uuid4().hex[:12]), "name": ""}
        rows.append(now)
        values["connection"] = now["id"]
    row = {"id": now["id"], "name": now["name"], "values": {key: deepcopy(values[key]) for key in KEYS if key in values}}
    if now.get("window") and same(now["values"].get("ollama_host"), values.get("ollama_host")) and now["values"].get("model") == values.get("model"):
        row["window"] = now["window"]
    if values.get("protected_key"):
        row.update(protected_key=values["protected_key"], key_host=values.get("key_host") or "")
    values["connections"] = [row if one["id"] == row["id"] else one for one in rows]
    if not row["name"]:
        row["name"] = named(values, row["id"])


def returned(values) -> None:
    """A version without connections was in use for a while and may have moved to another server: the row in use then
    stays as it was, and the one with that server, or a new one (sync), is in use now."""
    row, host = active(values), values.get("ollama_host")
    if row is None or same(row["values"].get("ollama_host"), host):
        return
    rows = [one for one in values["connections"] if same(one["values"].get("ollama_host"), host)]
    values["connection"] = next((one for one in rows if one["values"].get("model") == values.get("model")), rows[0])["id"] if rows else uuid.uuid4().hex[:12]


def used(values, identifier) -> dict:
    """The settings with another connection in use."""
    new = dict(values)
    sync(new)
    row = find(new, identifier)
    if row is None:
        raise ValueError("This connection no longer exists")
    new.update(options(row), connection=row["id"], key_host=row.get("key_host") or "")
    new.pop("protected_key", None)
    if row.get("protected_key"):
        new["protected_key"] = row["protected_key"]
    return new


def begun(values, name="") -> dict:
    """The settings with a connection of its own begun from them, without the key."""
    new = dict(values)
    sync(new)
    if len(new.get("connections") or []) >= LIMIT:
        raise Wrong(f"At most {LIMIT} connections", "wrongTooMany", most=LIMIT)
    row = {"id": uuid.uuid4().hex[:12], "name": name, "values": {}}
    new.update(connections=[*(new.get("connections") or []), row], connection=row["id"], key_host="")
    new.pop("protected_key", None)
    return new


def aimed(values, updates, how="match") -> tuple[dict, bool]:
    """(the settings the updates go into, whether that is another connection than before). An address of another server
    never overwrites the connection in use: the one with that server takes its place, or a new one ("new": always a new
    one). "change": the user's word that this very connection has moved."""
    wanted = updates.get("ollama_host")
    if how == "change" or wanted is None or active(values) is None or same(wanted, values.get("ollama_host")):
        return dict(values), False
    if how != "new":
        rows = [row for row in values["connections"] if row["id"] != values["connection"] and same(row["values"].get("ollama_host"), wanted)]
        if rows:
            row = next((row for row in rows if row["values"].get("model") == updates.get("model")), rows[0])
            return used(values, row["id"]), True
    new = begun(values)
    if values.get("openrouter_order") or values.get("openrouter_sort"):
        new.update(openrouter_order=[], openrouter_sort="", openrouter_fallbacks=True)  # companies of the server left behind; the rule for them stays
    if "api_provider" not in updates:
        new["api_provider"] = "auto"
    return new, True


def key_fits(row, host) -> bool:
    """Another port of this computer may be another's program: a key goes there only when the user says so (offer)."""
    kept, host = row.get("key_host"), host or USUAL
    return bool(row.get("protected_key") and kept) and (kept == host or same(kept, host) or here(kept) and here(kept) == here(host))


def here(url):
    """(scheme, port) of a server of this computer, under any of its names; None for one elsewhere."""
    from agent_sim.core.hosts import is_loopback
    if not is_loopback(url):
        return None
    try:
        parts = urlsplit(url)
        return parts.scheme, parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    except ValueError:
        return None


def offer(values):
    """A key the connection in use may take over, when it has none that fits: one typed for another port of this computer.
    Its own from before it moved comes first."""
    now, host = active(values), values.get("ollama_host") or USUAL
    if now is None or here(host) is None or key_fits(values, host):
        return None
    for row in (now, *(row for row in values["connections"] if row is not now)):
        if row.get("protected_key") and here(row.get("key_host") or ""):
            return {"connection": row["id"], "name": row["name"], "host": row["key_host"], "own": row is now}
    return None


def key_of(row) -> str:
    """The row's key for the row's own server, or ""."""
    from .secrets import unprotect
    return unprotect(row["protected_key"]) if key_fits(row, row["values"].get("ollama_host")) else ""


def key_tag(row) -> str:
    """Another key makes another tag, and an engine that began with the old one starts again."""
    return hashlib.sha256(row["protected_key"].encode()).hexdigest()[:10] if row.get("protected_key") else ""


def let_go(values, protected) -> None:
    """Forgets a key's keyring slot once no connection keeps it."""
    from .secrets import forget_key
    if protected and protected != values.get("protected_key") and all(row.get("protected_key") != protected for row in values.get("connections") or []):
        forget_key(protected)


def public(values) -> list[dict]:
    """What the page may see: no key, only whether there is one."""
    return [{"id": row["id"], "name": row["name"], "host": row["values"].get("ollama_host") or "", "model": row["values"].get("model") or "",
             "provider": row["values"].get("api_provider") or "auto", "has_key": key_fits(row, row["values"].get("ollama_host")),
             "imported": bool(row.get("imported")),
             "window": row.get("window") or (0 if row["values"].get("context_auto", True) else int(row["values"].get("model_context_tokens") or 0))}
            for row in values.get("connections") or []]


# Those turn what is read around; a name is shown beside an address.
TURNS = re.compile("[\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def plain_name(row) -> str:
    return " ".join(TURNS.sub("", row["name"]).split())[:NAME] if isinstance(row.get("name"), str) else ""


def clean(rows, usual) -> tuple[list[dict], bool]:
    """The rows of the file on the disk; whether anything in them had to give way to the usual."""
    result, seen, wrong = [], set(), not isinstance(rows, list)
    for row in rows if isinstance(rows, list) else []:
        identifier = row["id"][:40] if isinstance(row, dict) and isinstance(row.get("id"), str) else ""
        if not identifier or identifier in seen or not isinstance(row.get("values"), dict):
            wrong = True
            continue
        seen.add(identifier)
        values, bad = mended(row["values"], usual)
        wrong = wrong or bool(bad)
        kept = {"id": identifier, "name": plain_name(row), "values": values}
        kept.update({key: row[key] for key in ("protected_key", "key_host") if isinstance(row.get(key), str)})
        if isinstance(row.get("window"), int) and row["window"] > 0:
            kept["window"] = row["window"]
        if row.get("imported") is True:
            kept["imported"] = True
        kept["name"] = kept["name"] or named({**kept["values"], "connections": result})
        result.append(kept)
    return result[:LIMIT], wrong


def bind(values, identifier) -> None:
    """The models that webhooks and schemes name without saying whose they are belong to the connection there was then."""
    for hook in values.get("webhook_hooks") or []:
        if hook.get("model"):
            hook.setdefault("connection", identifier)
    for scheme in values.get("schemes") or []:
        for block in scheme.get("blocks") or []:
            for one in (block, *(block.get("helpers") or [])):
                if one.get("model") and not (one.get("profile") or (one.get("advanced") or {}).get("profile")):
                    one.setdefault("connection", identifier)


NOW, ELSEWHERE = "now", "elsewhere:"


def chosen_with(values, row, before=None) -> str:
    """Whose a model named somewhere is: as it was while the name is the same, else of the connection in use. One that is
    gone stays named, for the work to say so, until the user chooses the model anew (NOW)."""
    if not row.get("model"):
        return ""
    given = str(row.get("connection") or "")
    if given != NOW:
        if before and before.get("model") == row["model"] and before.get("connection"):
            return before["connection"]
        if before is None and (given.startswith(ELSEWHERE) or find(values, given)):
            return given  # a copy of a block, or a scheme that came with a file
    return values.get("connection") or ""


def users(values, identifier, tasks=(), watched=(), courses=()) -> list[dict]:
    """What names a model of this connection: [{"kind" (a word of the interface), "names"}]."""
    def named_in(parts):
        return any(isinstance(part, dict) and part.get("model") and part.get("connection") == identifier for part in parts)
    found = {"schemes": [scheme.get("name") for scheme in values.get("schemes") or [] if named_in(
                 one for block in scheme.get("blocks") or [] for one in (block, *(row for row in block.get("helpers") or [] if row.get("kind") != "subagent")))],
             "webhooks": [hook.get("name") for hook in values.get("webhook_hooks") or [] if not hook.get("scheme") and named_in([hook])],
             "queueTitle": [str(task.get("text") or "").strip().split("\n")[0][:80] for task in tasks if task.get("status") == "waiting" and named_in([task])],
             "watchersTitle": [row.get("name") for row in watched if named_in([row.get("judge"), *(row.get("do") or [])])],
             "study": [course.get("title") for course in courses if named_in((course.get("models") or {}).values())]}
    return [{"kind": kind, "names": [str(name or "?") for name in names]} for kind, names in found.items() if names]


def carried_over(value, theirs, values):
    """Schemes and watchers of a settings file, each connection they name turned into the one with that server here. An id
    is of the computer it was made on; one whose server is not here stays without, and its work says so."""
    known = {}
    for row in theirs if isinstance(theirs, list) else []:
        if isinstance(row, dict) and isinstance(row.get("values"), dict) and isinstance(row.get("id"), str):
            host = str(row["values"].get("ollama_host") or "")
            here = [one for one in values.get("connections") or [] if same(one["values"].get("ollama_host"), host)]
            if here:
                known[row["id"]] = next((one for one in here if one["values"].get("model") == row["values"].get("model")), here[0])["id"]

    def walk(part):
        if isinstance(part, dict):
            return {key: known.get(item, ELSEWHERE + item[:20]) if key == "connection" and isinstance(item, str) and item else walk(item)
                    for key, item in part.items()}
        return [walk(item) for item in part] if isinstance(part, list) else part
    return walk(value)


def taken_from(values, rows) -> tuple[list[dict], list[str]]:
    """The connections of a settings file beside those there are: without keys, and none that is here already. One that
    Save would refuse is left out, as is one there is no room for: (all the connections, the names of those left out)."""
    mine, left = list(values.get("connections") or []), []
    for row in rows if isinstance(rows, list) else []:
        name = plain_name(row) if isinstance(row, dict) else ""
        try:
            if not isinstance(row, dict) or not isinstance(row.get("values"), dict):
                raise ValueError("Not a connection")
            held = checked(row["values"])
        except (ValueError, OverflowError):
            left.append(name or "?")
            continue
        if any(same(one["values"].get("ollama_host"), held.get("ollama_host")) and one["values"].get("model") == held.get("model") for one in mine):
            continue
        if len(mine) >= LIMIT:
            left.append(name or "?")
            continue
        fresh = {"id": uuid.uuid4().hex[:12], "values": held, "imported": True}  # until it is used: its name says what its author wished
        fresh["name"] = free({"connections": mine}, name or named({**held, "connections": []}))
        mine.append(fresh)
    return mine, left
