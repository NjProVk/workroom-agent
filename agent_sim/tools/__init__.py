"""LangChain tools for the agent.

  * SSH tools: ssh_status, ssh_upload_file, ssh_download_file among them;
  * degrade gently: without paramiko or the MCP network server the agent still starts;
  * one tool per name: local and MCP tools do not clash;
  * the network tools load lazily and only when asked for (an MCP server registers its own).
"""
from __future__ import annotations

import logging
from typing import Any, List, Optional, Sequence

from .file_tools import (list_directory, read_file, write_file, create_directory, edit_file,
                         grep_search, find_files, get_file_stats,
                         multi_edit, apply_patch, file_diff, delete_file)
from .console_tools import run_command, command_needs_human
from .todo_tools import todo_write, todo_list
from .ask_user_tool import ask_user_tool
from agent_sim.core.background_tasks import task_output, task_stop, task_wait
from agent_sim.core.tool_meta import register_tools

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------------------
# SSH needs paramiko, which is optional: without it the agent works as usual.
# --------------------------------------------------------------------------------------
try:
    from .ssh_tools import (ssh_connect, ssh_run_command, ssh_disconnect, ssh_status,
                            ssh_upload_file, ssh_download_file)
    SSH_AVAILABLE = True
except ImportError as exc:
    SSH_AVAILABLE = False
    ssh_connect = ssh_run_command = ssh_disconnect = None
    ssh_status = ssh_upload_file = ssh_download_file = None
    log.warning("SSH tools are disabled (pip install paramiko): %s", exc)


# --------------------------------------------------------------------------------------
# Tool groups
# --------------------------------------------------------------------------------------
FILE_TOOLS = [
    list_directory, read_file, write_file, create_directory, edit_file,
    multi_edit, apply_patch, file_diff, delete_file,                        
    grep_search, find_files, get_file_stats,
]

CONSOLE_TOOLS = [run_command]

SSH_TOOLS = [t for t in (ssh_connect, ssh_run_command, ssh_disconnect, ssh_status,
                         ssh_upload_file, ssh_download_file) if t is not None]

TODO_TOOLS = [todo_write, todo_list]
TASK_TOOLS = [task_output, task_wait, task_stop]

PLANNING_READ_TOOL_NAMES = (
    "list_directory", "read_file", "grep_search", "find_files", "get_file_stats",
    "file_diff",                                                            # read-only: allowed while planning
)


def get_planning_tools():
    """Read-only file tools for the agent planning phase (--plan-read)."""
    return register_tools([
        list_directory,
        read_file,
        grep_search,
        find_files,
        get_file_stats,
        file_diff,
    ])


def get_network_tools() -> List[Any]:
    """Old wrappers over an MCP network server, imported lazily: the server may not be there.

    When an MCP server registers the network tools already, do not add them here again
    (include_network is False by default).
    """
    try:
        from .internet import http_request, dns_lookup, check_internet
        return [http_request, dns_lookup, check_internet]
    except Exception as exc:
        log.warning("Network tools are unavailable: %s", exc)
        return []


def _dedupe(tools: Sequence[Any]) -> List[Any]:
    """Drop None and repeated names, keeping the order (the first one wins)."""
    seen = set()
    result: List[Any] = []
    for item in tools:
        if item is None:
            continue
        name = getattr(item, "name", None) or getattr(item, "__name__", None)
        if name is None:
            result.append(item)
            continue
        if name in seen:
            log.debug("Duplicate tool skipped: %s", name)
            continue
        seen.add(name)
        result.append(item)
    return result


def get_agent_tools(include_rag: bool = False, rag_manager=None,
                    include_ssh: bool = True, include_network: bool = False,
                    extra_tools: Optional[Sequence[Any]] = None):
    """Return list of LangChain tools for the agent.

    include_ssh: the SSH tools (off by themselves when paramiko is not installed).
    include_network: the old network wrappers; leave False when an MCP server registers
        them, or the model sees two tools with one name.
    extra_tools: any other tools (plugins, the project's own).
    """
    tools: List[Any] = []
    tools.extend(FILE_TOOLS)
    tools.extend(CONSOLE_TOOLS)
    if include_ssh:
        tools.extend(SSH_TOOLS)
    tools.extend(TODO_TOOLS)
    tools.extend(TASK_TOOLS)
    # The agent asks the user when it must not guess (the host shows the question).
    tools.append(ask_user_tool)

    try:
        from agent_sim.core.plan_mode import get_plan_tools
        tools.extend(get_plan_tools())
    except Exception as exc:
        log.warning("Plan-mode tools are unavailable: %s", exc)

    if include_network:
        tools.extend(get_network_tools())

    if include_rag and rag_manager is not None:
        try:
            from .rag_tool import create_rag_search_tool
            tools.append(create_rag_search_tool(rag_manager))
        except Exception as exc:
            log.warning("RAG tool is unavailable: %s", exc)

    if extra_tools:
        tools.extend(extra_tools)

    return register_tools(_dedupe(tools))


def get_tool_names(include_rag: bool = False, rag_manager=None, **kwargs) -> List[str]:
    """The names of the tools there are, for prompts, logs and the interface."""
    return [getattr(t, "name", getattr(t, "__name__", "?"))
            for t in get_agent_tools(include_rag=include_rag, rag_manager=rag_manager, **kwargs)]


__all__ = [
    # file
    "list_directory", "read_file", "write_file", "create_directory", "edit_file",
    "grep_search", "find_files", "get_file_stats",
    # console
    "run_command", "command_needs_human",
    # ssh
    "ssh_connect", "ssh_run_command", "ssh_disconnect", "ssh_status",
    "ssh_upload_file", "ssh_download_file", "SSH_AVAILABLE",
    # todo / background
    "todo_write", "todo_list", "task_output", "task_wait", "task_stop", "ask_user_tool",
    # groups & helpers
    "FILE_TOOLS", "CONSOLE_TOOLS", "SSH_TOOLS", "TODO_TOOLS", "TASK_TOOLS",
    "PLANNING_READ_TOOL_NAMES", "get_planning_tools", "get_network_tools",
    "get_agent_tools", "get_tool_names",
]