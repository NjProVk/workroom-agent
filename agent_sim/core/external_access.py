"""Persistent, explicit per-tool external path grants (paths.external_access_file())."""
from __future__ import annotations

import json
import threading

from agent_sim.core import paths

_lock = threading.RLock()
_cache_signature = None
_cache: dict[str, list[str]] = {}


def _load():
    global _cache_signature, _cache
    path = paths.external_access_file()
    try:
        stat = path.stat()
        signature = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError:
        signature = (str(path.resolve()), None, None)
    if signature == _cache_signature:
        return _cache
    try:
        data = json.loads(path.read_text(encoding="utf-8")).get("tools", {})
        _cache = {name: [mode for mode in modes if mode in {"read", "write"}]
                  for name, modes in data.items() if isinstance(name, str) and isinstance(modes, list)}
    except (OSError, ValueError, AttributeError, TypeError):
        _cache = {}
    _cache_signature = signature
    return _cache


def external_access_grants() -> dict[str, list[str]]:
    with _lock:
        return {name: list(modes) for name, modes in _load().items()}


def has_external_access(tool_name: str, operation: str) -> bool:
    with _lock:
        modes = _load().get(tool_name, [])
        return operation in modes or (operation == "read" and "write" in modes)


def _save(data):
    global _cache_signature
    path = paths.external_access_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"version": 1, "tools": data}, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    _cache_signature = None


def allow_external_access(tool_name: str, operation: str):
    if operation not in {"read", "write"}:
        raise ValueError("External access operation must be read or write")
    with _lock:
        data = external_access_grants()
        data[tool_name] = sorted(set([*data.get(tool_name, []), operation]))
        _save(data)


def clear_external_access():
    with _lock:
        if paths.external_access_file().exists():
            _save({})
