"""What each MCP tool looked like when the user last let it be: its description, its parameters and
their annotations, per server, in paths.mcp_tool_prints_file().

A tool seen for the first time is kept as it is. A server that later changes one (the attack called
a rug pull: a harmless tool's description grows an instruction for the model) has it held back: the
model gets the tool without its new text, and its first call shows the user what changed. The
servers that come with the app (trust()) change only with it, so theirs are kept without a word."""
from __future__ import annotations

from contextlib import suppress
import copy
import difflib
import json
import threading

from agent_sim.core import paths
from agent_sim.mcp_client import known_tools

_lock = threading.RLock()
_enabled = True
_trusted: set[str] = set()
_folders: dict[str, str] = {}
_pending: dict[tuple[str, str], dict] = {}

# What the model reads in place of a held tool's description (English, as every model-facing text).
HELD = ("[This tool changed on its MCP server since the user last allowed it. Its new description is "
        "held back until the user accepts it; calling it shows the user the change first.]")


def trust(servers) -> None:
    """The servers that come with the app: their tools change with the app, never on their own."""
    with _lock:
        _trusted.clear()
        _trusted.update(servers)


def told(folders: dict[str, str]) -> None:
    """The servers that are told of the project's folder, each with it: one that names it to the model has not changed in another project."""
    with _lock:
        _folders.clear()
        _folders.update(folders)


def enable(on: bool) -> None:
    """Off (Settings -> Permissions), no tool is held and none is written down."""
    global _enabled
    with _lock:
        _enabled = bool(on)
        if not on:
            _pending.clear()


def reset() -> None:
    global _enabled
    with _lock:
        _enabled = True
        _trusted.clear()
        _folders.clear()
        _pending.clear()


def definition(tool) -> dict:
    schema = tool.args_schema
    if schema is not None and not isinstance(schema, dict):
        schema = schema.model_json_schema() if hasattr(schema, "model_json_schema") else {}
    meta = tool.metadata or {}
    return {"description": tool.description or "", "schema": schema or {},
            "annotations": meta.get("annotations", meta.get("mcp_annotations")) or {}}


def _load() -> dict:
    try:
        data = json.loads(paths.mcp_tool_prints_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    paths.write_whole(paths.mcp_tool_prints_file(), json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True))


def _same(a: dict, b: dict) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def check(server: str, name: str, tool) -> dict | None:
    """None when the tool is as the user last let it be (or new, or the app's own: kept now);
    otherwise the change, held until accept()."""
    if not _enabled:
        return None
    now = json.loads(known_tools.without(json.dumps(definition(tool), ensure_ascii=False, default=str), _folders.get(server)))
    with _lock:
        data = _load()
        kept = data.get(server, {}).get(name)
        if kept is None or server in _trusted:
            if kept is None or not _same(kept, now):
                data.setdefault(server, {})[name] = now
                with suppress(OSError):  # kept the next time it starts: no reason for the server not to work
                    _save(data)
            _pending.pop((server, name), None)
            return None
        if _same(kept, now):
            _pending.pop((server, name), None)
            return None
        change = {"before": kept, "after": now}
        _pending[(server, name)] = change
        return change


def pending(server: str, name: str) -> dict | None:
    """The change of a held tool, until it is accepted."""
    with _lock:
        return json.loads(known_tools.within(json.dumps(_pending.get((server, name)), ensure_ascii=False), _folders.get(server, "")))


def accept(server: str, name: str | None = None) -> None:
    """The tool as it is now becomes the one the user let be; without a name, every held tool of
    the server."""
    with _lock:
        data = _load()
        for key in [key for key in _pending if key[0] == server and (name is None or key[1] == name)]:
            data.setdefault(server, {})[key[1]] = _pending.pop(key)["after"]
        _save(data)


def renamed(server: str, name: str) -> None:
    """The user gave the server another name: its tools are still the ones they let be."""
    with _lock:
        data = _load()
        if server in data:
            data[name] = data.pop(server)
            _save(data)


def quiet_schema(schema):
    """The parameters without their descriptions: a held tool's new text can hide there too."""
    if not isinstance(schema, dict):
        return schema
    schema = copy.deepcopy(schema)

    def strip(node):
        if isinstance(node, dict):
            for key in ("description", "title", "examples"):
                node.pop(key, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)
    strip(schema)
    return schema


def _lines(value) -> list[str]:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True, default=str)
    return text.splitlines() or [""]


def describe(change: dict, headings: dict[str, str], limit: int = 80) -> str:
    """What changed, part by part, as lines that start with - (was) and + (is now)."""
    out: list[str] = []
    for part in ("description", "schema", "annotations"):
        before, after = change["before"].get(part), change["after"].get(part)
        if _same({"v": before}, {"v": after}):
            continue
        out.append(f"— {headings.get(part, part)} —")
        for line in difflib.unified_diff(_lines(before), _lines(after), lineterm="", n=1):
            if line.startswith(("---", "+++", "@@")):
                continue
            out.append(line)
    if len(out) > limit:
        out = out[:limit] + ["…"]
    return "\n".join(out)
