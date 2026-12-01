"""Dump / load chat sessions (messages + working memory) as JSON."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_sim.core.memory import ChatMemory
from agent_sim.core.working_memory import format_tool_cycles

DUMP_VERSION = 1


def _wm(mode: Any) -> Any | None:
    wm = getattr(mode, "working_memory", None)
    if wm is None:
        return None
    if callable(getattr(wm, "to_list", None)) and callable(getattr(wm, "format_recall", None)):
        return wm
    return None


def default_dump_dir() -> Path:
    from agent_sim.core import paths
    return paths.chat_dumps_dir()


def default_dump_path() -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return default_dump_dir() / f"chat_{stamp}.json"


def resolve_dump_path(raw: str | None) -> Path:
    if not raw or not raw.strip():
        return default_dump_path()
    path = Path(raw.strip()).expanduser()
    if path.exists() and path.is_dir():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return path / f"chat_{stamp}.json"
    if not path.suffix:
        path = path.with_suffix(".json")
    return path


def build_dump_payload(mode: Any, *, mode_name: str = "", model_name: str = "") -> dict[str, Any]:
    memory: ChatMemory = mode.memory
    wm = _wm(mode)
    past = getattr(mode, "_past_tool_executions", None) or []
    if wm is not None and not past and callable(getattr(wm, "tool_cycles", None)):
        past = wm.tool_cycles()
    return {
        "version": DUMP_VERSION,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode_name,
        "model": model_name or getattr(mode, "_display_name", "") or getattr(mode, "_model_name", ""),
        "persistent_memory": bool(getattr(mode, "_persistent_memory", False)),
        "messages": memory.to_dict_list(),
        "tool_cycles": past,
        "working_memory": wm.to_list() if wm is not None else [],
    }


def dump_session(mode: Any, path: str | Path, *, mode_name: str = "", model_name: str = "") -> Path:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = build_dump_payload(mode, mode_name=mode_name, model_name=model_name)
    dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest


def load_dump_file(path: str | Path) -> dict[str, Any]:
    raw = Path(path).expanduser().read_text(encoding="utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Dump file must be a JSON object")
    if "messages" not in data and isinstance(data.get("history"), list):
        data["messages"] = data["history"]
    if not isinstance(data.get("messages"), list):
        raise ValueError("Dump file has no 'messages' list")
    return data


def apply_dump_to_mode(mode: Any, data: dict[str, Any]) -> dict[str, int]:
    """Restore conversation + journals onto a live mode. Keeps current system prompt."""
    memory: ChatMemory = mode.memory
    n_msgs = memory.replace_conversation(data.get("messages") or [], keep_system=True)
    mode._restored_session_context = ""
    mode._pending_skill_inject = ""

    wm = _wm(mode)
    n_wm = 0
    if wm is not None and callable(getattr(wm, "load_list", None)):
        n_wm = wm.load_list(data.get("working_memory") or [])

    cycles = data.get("tool_cycles") or []
    if not isinstance(cycles, list):
        cycles = []
    if not cycles and wm is not None and callable(getattr(wm, "tool_cycles", None)):
        cycles = wm.tool_cycles()
    if hasattr(mode, "_past_tool_executions"):
        mode._past_tool_executions = cycles  # noqa: SLF001 — session restore
    elif wm is not None and cycles and not n_wm:
        # Reconstruct journal turns from legacy tool_cycles
        fake = [{"thought": "", "tools": list(cycle)} for cycle in cycles if isinstance(cycle, list)]
        n_wm = wm.load_list(fake)

    return {"messages": n_msgs, "working_memory": n_wm, "tool_cycles": len(cycles)}


def recall_text_for_mode(mode: Any) -> str:
    wm = _wm(mode)
    if wm is not None and callable(getattr(wm, "has_content", None)) and wm.has_content():
        current = wm.format_recall()
        restored = getattr(mode, "_restored_session_context", "")
        return restored + "\n\n" + current if restored else current
    past = getattr(mode, "_past_tool_executions", None) or []
    restored = getattr(mode, "_restored_session_context", "")
    current = format_tool_cycles(past)
    return restored + "\n\n" + current if restored else current
