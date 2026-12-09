"""
Allow-list for console commands (run_command) that skip y/n confirmation.

Examples:
  add_cmd_allow("node")          # node / node.exe ...
  add_cmd_allow("npm", "cd")     # several at once
  allow_all_commands()           # every console command without confirm
"""
from __future__ import annotations

import re
from pathlib import Path

_ALLOWED_CMDS: set[str] = set()
_ALLOW_ALL: bool = False

# Split chained commands (PowerShell / sh)
# ; | || && and a single &, and a new line: both shells run what follows as the next command.
_SEGMENT_SPLIT = re.compile(r"\s*(?:\r?\n|;|\|\||&&|\||&)\s*")
# What an allow list cannot judge by a command's first word: substitutions, script blocks, redirects.
_UNJUDGED = re.compile(r"[$`<>(){}]")


def list_cmd_allow() -> list[str]:
    if _ALLOW_ALL:
        return ["*"]
    return sorted(_ALLOWED_CMDS)


def clear_cmd_allow() -> None:
    global _ALLOW_ALL
    _ALLOWED_CMDS.clear()
    _ALLOW_ALL = False


def allow_all_commands(enabled: bool = True) -> None:
    """If True, every run_command skips confirmation."""
    global _ALLOW_ALL
    _ALLOW_ALL = bool(enabled)


def is_allow_all_commands() -> bool:
    return _ALLOW_ALL


def _normalize_cmd_name(name: str) -> str:
    n = (name or "").strip().lower()
    if not n:
        return ""
    # strip path → basename
    n = Path(n.replace("\\", "/")).name
    for suf in (".exe", ".cmd", ".bat", ".ps1", ".com"):
        if n.endswith(suf):
            n = n[: -len(suf)]
            break
    return n


def add_cmd_allow(*names: str) -> list[str]:
    """
    Add command name(s) to the allow list.
    Use ``*`` or ``all`` to allow every console command.
    """
    global _ALLOW_ALL
    added: list[str] = []
    for raw in names:
        for part in re.split(r"[\s,]+", str(raw).strip()):
            if not part:
                continue
            if part in ("*", "all", "ANY", "any"):
                _ALLOW_ALL = True
                added.append("*")
                continue
            n = _normalize_cmd_name(part)
            if n:
                _ALLOWED_CMDS.add(n)
                added.append(n)
    return added


def remove_cmd_allow(*names: str) -> list[str]:
    global _ALLOW_ALL
    removed: list[str] = []
    for raw in names:
        for part in re.split(r"[\s,]+", str(raw).strip()):
            if not part:
                continue
            if part in ("*", "all", "ANY", "any"):
                if _ALLOW_ALL:
                    _ALLOW_ALL = False
                    removed.append("*")
                continue
            n = _normalize_cmd_name(part)
            if n in _ALLOWED_CMDS:
                _ALLOWED_CMDS.discard(n)
                removed.append(n)
    return removed


def _primary_command(segment: str) -> str:
    """Best-effort first executable / cmdlet name from a command segment."""
    s = segment.strip()
    if not s:
        return ""

    # Skip common PowerShell wrappers
    # & 'C:\...\node.exe' args
    if s.startswith("&"):
        s = s[1:].strip()

    # Quoted path/exe
    if s[:1] in ('"', "'"):
        q = s[0]
        end = s.find(q, 1)
        if end > 1:
            return _normalize_cmd_name(s[1:end])

    # Strip leading (
    while s.startswith("("):
        s = s[1:].lstrip()

    # Skip simple VAR=value prefixes (unix)
    tokens = s.split()
    while tokens and re.match(r"^[A-Za-z_][\w]*=", tokens[0]):
        tokens = tokens[1:]
    if not tokens:
        return ""

    return _normalize_cmd_name(tokens[0])


def _segments(cmd_command: str) -> list[str]:
    parts = [p.strip() for p in _SEGMENT_SPLIT.split(cmd_command or "") if p.strip()]
    return parts or ([cmd_command.strip()] if (cmd_command or "").strip() else [])


def is_cmd_allowed(cmd_command: str) -> bool:
    """
    True if the full command line is allowed without confirmation.

    - allow-all: always True
    - otherwise every segment's primary command must be in the allow list
      (e.g. ``node -v; npm -v`` needs both node and npm)
    """
    if _ALLOW_ALL:
        return True
    if not _ALLOWED_CMDS:
        return False
    if _UNJUDGED.search(cmd_command or ""):
        return False

    segs = _segments(cmd_command)
    if not segs:
        return False

    for seg in segs:
        name = _primary_command(seg)
        if not name or name not in _ALLOWED_CMDS:
            return False
    return True


def skip_cmd_confirmation(ctx: dict) -> bool:
    """Callback for require_confirmation(skip_if=...)."""

    from agent_sim.tools import command_needs_human
    cmd = ctx.get("cmd_command")
    if not cmd or command_needs_human(str(cmd)):
        return False
    return is_cmd_allowed(str(cmd))
