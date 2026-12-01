"""Runtime project/sandbox path shared with MCP child processes."""
from __future__ import annotations

import os
from pathlib import Path

from agent_sim.core import paths


def get_runtime_project_file() -> Path:
    """Written on /set-project so already-running MCP servers can pick up the new folder."""
    return paths.runtime_project_file()


def set_files_base_path(path: str | Path) -> Path:
    """Update in-process settings and persist path for MCP tools."""
    from agent_sim.core.config import get_settings

    target = Path(path).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        raise FileNotFoundError(f"Directory does not exist: {target}")

    settings = get_settings()
    settings.files_base_path = str(target)
    project_file = get_runtime_project_file()
    project_file.parent.mkdir(parents=True, exist_ok=True)
    project_file.write_text(str(target), encoding="utf-8")
    os.environ["MCP_FILES_BASE_DIR"] = str(target)
    os.environ["AGENT_SIM_FILES_BASE_PATH"] = str(target)
    os.environ["AGENT_SIM_PROJECT_FILE"] = str(project_file)
    return target


def format_project_context() -> str:
    """Short block for agent prompts: current sandbox + file:// hint."""
    from agent_sim.core.config import get_files_base_path

    base = get_files_base_path().resolve()
    # file:// URL: three slashes + absolute path with forward slashes
    as_posix = base.as_posix()
    if len(as_posix) >= 2 and as_posix[1] == ":":
        file_url = f"file:///{as_posix}"
    else:
        file_url = base.as_uri()

    return (
        "## Working Project Directory (sandbox)\n"
        f"- Absolute path: `{base}`\n"
        f"- file:// URL: `{file_url}`\n"
        "- All file tools (write_file, read_file, …) resolve relative paths against this directory.\n"
        "- After write_file/create_directory, use the **absolute path from the tool result** "
        "(or this sandbox path + relative name) for browser_navigate / screenshots.\n"
        "- NEVER invent paths under mcp_tools, agent_sim package dirs, or other guessed folders."
    )


def resolve_project_dir(fallback: str | Path | None = None) -> Path:
    """Resolve current project dir for MCP servers and shell tools.

    Priority:
    1. AGENT_SIM_PROJECT_FILE contents (live /set-project updates)
    2. MCP_FILES_BASE_DIR / AGENT_SIM_FILES_BASE_PATH env
    3. fallback / cwd
    """
    file_hint = os.environ.get("AGENT_SIM_PROJECT_FILE", "").strip()
    if not file_hint:
        file_hint = str(get_runtime_project_file())

    try:
        p = Path(file_hint)
        if p.is_file():
            text = p.read_text(encoding="utf-8").strip()
            if text:
                resolved = Path(text).expanduser().resolve()
                if resolved.is_dir():
                    return resolved
    except OSError:
        pass

    for key in ("MCP_FILES_BASE_DIR", "AGENT_SIM_FILES_BASE_PATH"):
        raw = os.environ.get(key, "").strip()
        if raw:
            resolved = Path(raw).expanduser().resolve()
            if resolved.is_dir():
                return resolved

    if fallback is not None:
        return Path(fallback).expanduser().resolve()
    return Path.cwd().resolve()
