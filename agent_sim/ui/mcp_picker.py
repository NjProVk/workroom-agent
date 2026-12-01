"""Interactive MCP server picker (does not rewrite mcp_servers.json)."""
from __future__ import annotations

from agent_sim.core.i18n import t

import asyncio
from typing import Optional


def pick_mcp_servers_interactive(names: list[str]) -> Optional[list[str]]:
    """
    Checkbox of MCP servers (all selected by default).
    Returns selected names, empty list if all disabled, or None if cancelled.

    questionary.ask() internally calls asyncio.run(), which crashes if a loop
    is already running. Call this *before* asyncio.run(), or we fall back to stdin.
    """
    if not names:
        print(t("picker.noServers"))
        return []

    if _event_loop_running():
        print("[MCP] " + t("picker.textChoice"))
        return _pick_mcp_fallback(names)

    try:
        import questionary
        from questionary import Choice
    except ImportError:
        print(t("picker.noQuestionary"))
        return _pick_mcp_fallback(names)

    choices = [Choice(title=name, value=name, checked=True) for name in names]
    selected = questionary.checkbox(
        t("picker.serversTitle"),
        choices=choices,
        instruction=t("picker.serversHint"),
    ).ask()
    if selected is None:
        return None
    return list(selected)


def _event_loop_running() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _pick_mcp_fallback(names: list[str]) -> Optional[list[str]]:
    print(t("picker.fallbackTitle"))
    for i, name in enumerate(names, 1):
        print(f"  {i}. {name}")
    try:
        raw = input(t("picker.turnOff")).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None
    if not raw:
        return list(names)
    disable: set[int] = set()
    for part in raw.replace(",", " ").split():
        part = part.strip()
        if part.isdigit():
            disable.add(int(part))
        else:
            for i, name in enumerate(names, 1):
                if name.lower() == part.lower():
                    disable.add(i)
    return [name for i, name in enumerate(names, 1) if i not in disable]
