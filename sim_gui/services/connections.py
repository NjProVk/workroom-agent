"""Saved connections (Settings -> Connection): a model server with its key, its model and everything that goes with that
server, to switch between with one press.

The connection in use stands in the settings' own fields (ollama_host, model, sampling...), which the whole app reads; its
row in "connections" is brought up to date at every save (sync). The other rows wait as they were left. A chat may work
with another one than the app (bridge.py, chosen_options): what it needs from the row is options().

A key belongs to its row and to the server it was typed for (key_host): it goes to no other address."""
from __future__ import annotations

from copy import deepcopy
import hashlib
from urllib.parse import urlsplit
import uuid

from . import providers
from .wrong import Wrong

# What depends on the server. The mode, the permissions, the tools and the rest of the agent stay as they are.
KEYS = ("ollama_host", "api_provider", "model", "model_context_tokens", "context_auto", "use_think", "reasoning_effort",
        "sampling", "sampling_extra", "openrouter_sort", "openrouter_order", "openrouter_fallbacks", "single_model_stream",
        "llama_slots", "slot_save", "slot_save_min_tokens", "claude_prompt_cache", "model_silence_timeout")
LIMIT, NAME = 50, 60
USUAL = "http://localhost:11434"  # where the engine looks when no address is given
NAMES = {"openrouter": "OpenRouter", "anthropic": "Claude", "ollama": "Ollama", "llamacpp": "llama.cpp", "strata": "Strata"}


def same(first, second) -> bool:
    """One server, by scheme, name and port. Two servers on this computer are two."""
    first, second = (str(url or "").strip().rstrip("/") or USUAL for url in (first, second))
    return first == second or providers.same_origin(first, second)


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
        new.update(openrouter_order=[], openrouter_sort="", openrouter_fallbacks=True)  # companies of the server left behind
    if "api_provider" not in updates:
        new["api_provider"] = "auto"
    return new, True


def key_fits(row, host) -> bool:
    from agent_sim.core.hosts import same_server
    kept, host = row.get("key_host"), host or USUAL
    return bool(row.get("protected_key")) and (not kept or kept == host or same_server(kept, host))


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
             "window": row.get("window") or (0 if row["values"].get("context_auto", True) else int(row["values"].get("model_context_tokens") or 0))}
            for row in values.get("connections") or []]


def clean(rows) -> list[dict]:
    """Rows as a settings file on the disk or from another computer has them."""
    result, seen = [], set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("values"), dict) or not isinstance(row.get("id"), str) or not row["id"] or row["id"] in seen:
            continue
        seen.add(row["id"])
        kept = {"id": row["id"][:40], "name": str(row.get("name") or "")[:NAME], "values": {key: value for key, value in row["values"].items() if key in KEYS}}
        kept.update({key: row[key] for key in ("protected_key", "key_host") if isinstance(row.get(key), str)})
        if isinstance(row.get("window"), int):
            kept["window"] = row["window"]
        kept["name"] = kept["name"] or named({**kept["values"], "connections": result})
        result.append(kept)
    return result[:LIMIT]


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


def chosen_with(values, row, before=None) -> str:
    """Whose a model named somewhere is: as it was while the name is the same, else of the connection in use."""
    if not row.get("model"):
        return ""
    return before["connection"] if before and before.get("model") == row["model"] and before.get("connection") else values.get("connection") or ""


def taken_from(values, rows) -> list[dict]:
    """The connections of a settings file beside those there are: without keys, and none that is here already."""
    mine = list(values.get("connections") or [])
    for row in clean(rows):
        if any(same(one["values"].get("ollama_host"), row["values"].get("ollama_host")) and one["values"].get("model") == row["values"].get("model") for one in mine):
            continue
        fresh = {"id": uuid.uuid4().hex[:12], "values": row["values"]}
        fresh["name"] = free({"connections": mine}, row["name"])
        mine.append(fresh)
    return mine[:LIMIT]
