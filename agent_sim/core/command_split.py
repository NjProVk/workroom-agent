"""How a command line falls into its parts, for the tools that run it and the checks that read it. It loads nothing: the
app's own process reads commands too, and has no use for the tools."""
from __future__ import annotations

import base64
import re
from typing import List, Optional

from agent_sim.core.debug import ignored


def split_top_level(cmd: str, split_pipes: bool = True) -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    quote: Optional[str] = None
    depth, i, n = 0, 0, len(cmd)
    while i < n:
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if quote == "'" and ch == "'" and i + 1 < n and cmd[i + 1] == "'":
                buf.append(cmd[i + 1]); i += 2; continue
            if quote == '"' and ch == "`" and i + 1 < n:
                buf.append(cmd[i + 1]); i += 2; continue
            if ch == quote:
                quote = None
            i += 1; continue
        if ch in "'\"":
            quote = ch; buf.append(ch); i += 1; continue
        if ch == "`" and i + 1 < n:
            buf.append(ch); buf.append(cmd[i + 1]); i += 2; continue
        if ch in "([{":
            depth += 1; buf.append(ch); i += 1; continue
        if ch in ")]}":
            depth = max(0, depth - 1); buf.append(ch); i += 1; continue
        if depth == 0:
            if ch in ";\n":
                parts.append("".join(buf)); buf = []; i += 1; continue
            if ch in "&|" and i + 1 < n and cmd[i + 1] == ch:      # && / ||
                parts.append("".join(buf)); buf = []; i += 2; continue
            if split_pipes and ch in "&|":
                parts.append("".join(buf)); buf = []; i += 1; continue
        buf.append(ch); i += 1
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def nested_payloads(cmd: str) -> List[str]:
    """What will really run: -enc, FromBase64String, -c '...', iex '...'."""
    out: List[str] = []

    def _b64(value: str) -> None:
        try:
            raw = base64.b64decode(value + "=" * (-len(value) % 4))
        except Exception as error:
            ignored("core/command_split.py", error)
            return
        for enc in ("utf-16-le", "utf-8"):
            try:
                out.append(raw.decode(enc))
                return
            except UnicodeDecodeError:
                continue

    for match in re.finditer(r"-(?:e|en|enc|encodedcommand)\s+([A-Za-z0-9+/=]{16,})", cmd, re.I):
        _b64(match.group(1))
    for match in re.finditer(r"FromBase64String\(\s*['\"]([A-Za-z0-9+/=]{16,})['\"]", cmd, re.I):
        _b64(match.group(1))
    for match in re.finditer(r"(?:-c|-command|/c|invoke-expression)\s+(['\"])(.+?)\1", cmd, re.I | re.S):
        out.append(match.group(2))
    return out
