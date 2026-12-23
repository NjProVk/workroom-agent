"""Single contract for native and MCP tools. Unknown capabilities stay conservative."""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import inf
from typing import Any, Callable, Iterable


@dataclass(frozen=True)
class ToolMeta:
    name: str
    read_only: bool = False
    destructive: bool = False
    concurrency_safe: bool = False
    max_result_chars: float = 50_000
    always_load: bool = False
    search_hint: str = ""
    permission_pattern: str | None = None
    validate_input: Callable | None = None
    aliases: tuple[str, ...] = ()
    enabled: bool = True
    is_mcp: bool = False
    server: str = ""
    original: str = ""  # an MCP tool's own name: the published one may have the server's before it
    # An MCP tool's openWorldHint: whether it reaches anything outside (true unless the server says not).
    open_world: bool = True
    requires_user_interaction: bool = False
    interrupt_behavior: str = "block"


TOOL_META: dict[str, ToolMeta] = {}


def define(name: str, **kwargs: Any) -> ToolMeta:
    meta = ToolMeta(name, **kwargs)
    # A writer may never enter a concurrent read batch, including misleading MCP hints.
    if meta.concurrency_safe and (not meta.read_only or meta.destructive):
        meta = replace(meta, concurrency_safe=False)
    TOOL_META[name] = meta
    return meta


for _name in ("list_directory", "read_file", "grep_search", "find_files", "get_file_stats",
              "rag_search", "get_time", "recall_past_tools", "load_skill", "view_image",
              "list_subagents", "subagent_output", "task_output", "task_wait", "todo_list",
              "file_diff", "ssh_status"):
    define(_name, read_only=True, concurrency_safe=True,
           always_load=_name in {"list_directory", "read_file", "grep_search", "find_files",
                                  "get_file_stats", "load_skill", "view_image"},
           max_result_chars=inf if _name == "read_file" else 50_000)
for _name in ("write_file", "edit_file"):
    define(_name, destructive=True, always_load=True)
for _name in ("create_directory", "run_command", "ssh_connect", "ssh_run_command",
              "ssh_disconnect", "delegate_task", "continue_subagent", "cancel_subagent", "task_stop", "todo_write",
              "enter_plan_mode", "exit_plan_mode"):
    define(_name, always_load=_name in {"run_command", "todo_write"})
define("ask_user", always_load=True, requires_user_interaction=True)
define("tool_search", read_only=True, concurrency_safe=True, always_load=True)
define("mcp_restart", always_load=True)
define("mcp_status", read_only=True, concurrency_safe=True, always_load=True)
for _name in ("enter_plan_mode", "exit_plan_mode"):
    define(_name, always_load=True)
BUILTIN_TOOL_META = dict(TOOL_META)


def names_of(name: str) -> list[str]:
    """What a rule may call this tool: its published name and, for an MCP tool, mcp__<server>__<tool>, which stays the
    same whether or not another server has a tool of that name."""
    meta = get_tool_meta(name)
    if not (meta.is_mcp and meta.server):
        return [name]
    return [name, f"mcp__{meta.server}__{meta.original or name.removeprefix(meta.server + '__')}"]


def get_tool_meta(name: str) -> ToolMeta:
    if name in TOOL_META:
        return TOOL_META[name]
    for meta in list(TOOL_META.values()):
        if name in meta.aliases:
            return meta
    return ToolMeta(name)


def register_tool(tool: Any, *, is_mcp: bool = False, server: str = "",
                  annotations: dict | None = None) -> Any:
    """Every exposed tool is registered, including ones added by extensions."""
    name = tool.name
    metadata = getattr(tool, "metadata", None) or {}
    is_mcp = is_mcp or bool(metadata.get("mcp_server")) or bool(metadata.get("is_mcp"))
    server = server or metadata.get("mcp_server", "")
    if is_mcp:
        # An extension cannot change the contract (especially Read's hard opt-out)
        # of a native tool with the same name. The loader namespaces these collisions.
        if name in BUILTIN_TOOL_META:
            if name == "ask_user":
                TOOL_META[name] = replace(BUILTIN_TOOL_META[name], is_mcp=True, server=server)
            else:
                TOOL_META.setdefault(name, BUILTIN_TOOL_META[name])
            return tool
        hints = annotations or metadata.get("annotations") or metadata.get("mcp_annotations") or {}
        if not isinstance(hints, dict):
            hints = hints.model_dump() if hasattr(hints, "model_dump") else {}
        destructive = hints.get("destructiveHint") is True
        # Contradictory server annotations must never grant read-only privileges.
        readonly = hints.get("readOnlyHint") is True and not destructive
        define(name, is_mcp=True, server=server, original=str(metadata.get("mcp_tool") or ""), read_only=readonly, destructive=destructive,
               open_world=hints.get("openWorldHint") is not False,
               concurrency_safe=readonly and not destructive,
               always_load=name == "ask_user", requires_user_interaction=name == "ask_user",
               search_hint=str(getattr(tool, "description", ""))[:200])
    elif name in BUILTIN_TOOL_META:
        TOOL_META.setdefault(name, BUILTIN_TOOL_META[name])
    elif name not in TOOL_META:
        define(name)
    return tool


def register_tools(tools: Iterable[Any]) -> list[Any]:
    return [register_tool(tool) for tool in tools]


def assemble_tool_pool(native: Iterable[Any], mcp: Iterable[Any] = ()) -> list[Any]:
    """Stable native prefix; a native name wins a collision with an extension."""
    result, seen = [], set()
    for group in (sorted(native, key=lambda t: t.name), sorted(mcp, key=lambda t: t.name)):
        for tool in group:
            if tool.name not in seen and get_tool_meta(tool.name).enabled:
                result.append(register_tool(tool))
                seen.add(tool.name)
    return result
