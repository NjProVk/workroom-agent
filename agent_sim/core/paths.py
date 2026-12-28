"""Where the engine keeps what it writes, in one place.

An app that embeds the engine, and the tests, point it elsewhere with configure(); everything
else asks the functions below at the moment it needs a path.

The data folder (home) is, in order:
  1. AGENT_SIM_HOME, when set;
  2. the .agent_sim folder inside the engine, when it already exists (a checkout that has been
     used: its sessions and grants stay where they are);
  3. ~/.agent_sim (a release build: its own folder is replaced on every update).
Files that older versions kept elsewhere are still used where they already exist.
"""
from __future__ import annotations

import os
from pathlib import Path
import time
import uuid

ENGINE_DIR = Path(__file__).resolve().parents[1]

NAMES = ("home", "sessions", "external_access", "runtime_project", "own_project", "chat_dumps", "mcp_allow_list", "mcp_tool_prints",
         "mcp_known", "ssh_logs")
_overrides: dict[str, Path] = {}


def configure(**paths: str | os.PathLike | None) -> None:
    """Point the engine at other places, for example configure(sessions=..., external_access=...).
    None returns a name to its default."""
    unknown = set(paths) - set(NAMES)
    if unknown:
        raise ValueError(f"Unknown engine path(s): {', '.join(sorted(unknown))}; known: {', '.join(NAMES)}")
    for name, value in paths.items():
        if value is None:
            _overrides.pop(name, None)
        else:
            _overrides[name] = Path(value).expanduser()


def reset() -> None:
    """Every path back to its default."""
    _overrides.clear()


def configured() -> dict[str, Path]:
    return dict(_overrides)


def write_whole(path: Path, text: str) -> None:
    """A file others may read or write at the same moment (each chat has an engine of its own): whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        for attempt in range(6):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:  # Windows: another one has it open for a moment
                if attempt == 5:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        temporary.unlink(missing_ok=True)


def of_the_user() -> Path:
    """~/.agent_sim, whatever AGENT_SIM_HOME says. A trial run (WORKROOM_TRIAL, as the tests are) with a home of its own keeps to that: it neither
    reads nor writes what is there of whoever runs it."""
    return home() if os.environ.get("WORKROOM_TRIAL") and os.environ.get("AGENT_SIM_HOME", "").strip() else Path.home() / ".agent_sim"


def _existing(*candidates: Path) -> Path | None:
    return next((path for path in candidates if path.exists()), None)


def home() -> Path:
    if "home" in _overrides:
        return _overrides["home"]
    from_env = os.environ.get("AGENT_SIM_HOME", "").strip()
    if from_env:
        return Path(from_env).expanduser()
    legacy = ENGINE_DIR / ".agent_sim"
    return legacy if legacy.is_dir() else Path.home() / ".agent_sim"


def sessions_dir() -> Path:
    """Every console session's archive (history.jsonl, conversation.json, file history)."""
    return _overrides.get("sessions") or home() / "sessions"


def external_access_file() -> Path:
    """Grants to work outside the project that the user chose to keep ("a" in the prompt)."""
    return _overrides.get("external_access") or home() / "external-access.json"


def runtime_project_file() -> Path:
    """The project /set-project chose last, in whichever console: for MCP servers that run on their own. No console takes its
    folder from here: one would move all the others."""
    if "runtime_project" in _overrides:
        return _overrides["runtime_project"]
    return _existing(ENGINE_DIR / ".runtime_project") or home() / "runtime-project.txt"


def own_project_file() -> Path:
    """The project of this very process, read by the MCP servers it starts; a console has a file of its own in its session."""
    return _overrides.get("own_project") or runtime_project_file()


def chat_dumps_dir() -> Path:
    """Where /dump writes a chat and /load looks first."""
    if "chat_dumps" in _overrides:
        return _overrides["chat_dumps"]
    return _existing(ENGINE_DIR / "chat_dumps") or home() / "chat_dumps"


def mcp_allow_list_file() -> Path:
    """MCP tools the user allowed without asking."""
    if "mcp_allow_list" in _overrides:
        return _overrides["mcp_allow_list"]
    return _existing(of_the_user() / "mcp_allow_list.txt") or home() / "mcp_allow_list.txt"


def mcp_tool_prints_file() -> Path:
    """What each MCP tool looked like when the user last let it be (mcp_client/tool_prints.py)."""
    return _overrides.get("mcp_tool_prints") or home() / "mcp-tools.json"


def user_skills_dir() -> Path:
    """The user's own skills: ~/.agent_sim/skills, wherever the rest is kept."""
    return of_the_user() / "skills"


def mcp_known_dir() -> Path:
    """What each MCP server offered when it last ran (mcp_client/known_tools.py)."""
    return _overrides.get("mcp_known") or home() / "mcp-known"


def ssh_logs_dir() -> Path:
    """SSH session logs, unless config.ini names a folder (ssh_log_dir)."""
    return _overrides.get("ssh_logs") or home() / "ssh_logs"
