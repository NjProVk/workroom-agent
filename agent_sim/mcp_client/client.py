"""MCP client: the servers and their tools, each call confirmed."""
from __future__ import annotations

from agent_sim.core.i18n import t

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from rich.markup import escape
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt

from agent_sim.core.confirmation import CONFIRMATION_INTERACTIVE, denial_message
from agent_sim.core.debug import debug, is_debug
from agent_sim.core.tool_errors import format_tool_error, is_fatal_tool_error
from agent_sim.mcp_client.allow_list import (is_tool_allowed, load_mcp_allow_list, register_mcp_tool,
                                           is_session_denied, allow_tool_for_session)

console = Console()

def get_mcp_servers_config_path() -> Path:
    """The path of mcp_servers.json."""
    base = Path(__file__).resolve().parent.parent
    return base / "mcp_servers.json"


def load_mcp_servers_config() -> dict[str, Any]:
    """Load the MCP servers' configuration from JSON."""
    import json

    debug("loading mcp_servers.json")
    path = get_mcp_servers_config_path()
    if not path.is_file():
        debug(f"mcp_servers.json not found: {path}")
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        debug(f"mcp_servers.json ok ({path})")
        return data
    except Exception as e:
        print("[MCP] " + t("mcp.unreadable", path=path, error=e))
        return {}


def mcp_servers_from_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return the server map from a loaded config (supports wrapped mcpServers)."""
    data = config if config is not None else load_mcp_servers_config()
    if not data:
        return {}
    servers = data.get("mcpServers", data)
    return servers if isinstance(servers, dict) else {}


def list_mcp_server_names(config: dict[str, Any] | None = None) -> list[str]:
    return list(mcp_servers_from_config(config).keys())


def split_mcp_names(values: list[str] | None) -> list[str]:
    """Allow `--mcp-only a,b` or `--mcp-only a b`."""
    out: list[str] = []
    for item in values or []:
        for part in str(item).replace(";", ",").split(","):
            name = part.strip()
            if name:
                out.append(name)
    return out


def filter_mcp_servers(
    servers: dict[str, Any],
    enabled: list[str] | None = None,
    skipped: list[str] | None = None,
) -> dict[str, Any]:
    """Subset of servers for this run. Does not write mcp_servers.json."""
    names = list(servers.keys())
    lower_map = {n.lower(): n for n in names}

    def resolve(raw: list[str] | None) -> list[str]:
        found: list[str] = []
        for item in split_mcp_names(raw):
            if item in servers:
                found.append(item)
                continue
            matched = lower_map.get(item.lower())
            if matched:
                found.append(matched)
            else:
                print("[MCP] " + t("mcp.unknownHere", name=item))
        return found

    keep = names
    if enabled is not None:
        want = set(resolve(enabled))
        keep = [n for n in keep if n in want]
    if skipped:
        skip = set(resolve(skipped))
        keep = [n for n in keep if n not in skip]
    return {n: servers[n] for n in keep}


_global_mcp_client = None


def _invoke_mcp_safe(tool: BaseTool, kwargs: dict[str, Any]) -> Any:
    try:
        return tool.invoke(kwargs)
    except BaseException as exc:
        if is_fatal_tool_error(exc):
            raise
        return format_tool_error(tool.name, exc)


async def _ainvoke_mcp_safe(tool: BaseTool, kwargs: dict[str, Any]) -> Any:
    try:
        return await tool.ainvoke(kwargs)
    except BaseException as exc:
        if is_fatal_tool_error(exc):
            raise
        return format_tool_error(tool.name, exc)


def wrap_mcp_tool(tool: BaseTool, require_confirmation: bool = True, server_name: str = "", exposed_name: str = "") -> BaseTool:
    """An MCP tool's wrapper: its errors do not break the chat; the model gets them as the result."""

    from agent_sim.core.tool_meta import register_tool
    policy_name = exposed_name or tool.name
    scoped_grants: set[str] = set()
    original_metadata = dict(tool.metadata or {})
    annotations = original_metadata.get("annotations", original_metadata.get("mcp_annotations", {}))
    metadata = {**original_metadata, "is_mcp": True, "mcp_server": server_name,
                "mcp_tool": tool.name, "annotations": annotations}

    def registered(item):
        item = item.model_copy(update={"name": policy_name, "metadata": metadata})
        return register_tool(item, is_mcp=True, server=server_name, annotations=annotations)

    def policy(kwargs):
        from agent_sim.core.permissions import check_tool_permission, is_call_granted, get_permission_context
        permission = check_tool_permission(policy_name, kwargs)
        if permission.behavior == "deny":
            return "deny", permission.reason
        if get_permission_context().avoid_permission_prompts:
            if is_session_denied(tool.name, server_name):
                return "deny", "MCP permission was revoked by the operator."
            if permission.behavior == "allow":
                return "allow", ""
            return "deny", "Background agents cannot request MCP permission."
        if is_call_granted(policy_name, kwargs) or (permission.behavior == "allow" and permission.explicit):
            return "allow", ""
        if permission.explicit and permission.behavior == "ask":
            return "ask", permission.reason
        return "legacy", ""

    # =========================================================================
    # 1. ask_user is answered with text, not y/n
    # =========================================================================
    if tool.name == "ask_user":

        def ask_user_sync(**kwargs):
            from agent_sim.core.confirmation import ask_text

            behavior, reason = policy(kwargs)
            if behavior == "deny":
                return f"Tool call denied: {reason}"
            message = str(kwargs.get("question", t("mcp.noQuestion")))
            if kwargs.get("reason"):
                message = str(kwargs["reason"]) + "\n\n" + message
            try:
                answer = ask_text(message, kwargs.get("options"))
                if not answer.strip():
                    return "SYSTEM EVENT: The user refused to answer. Do not ask the same question again; continue using available information."
                if answer.startswith("SYSTEM EVENT:"):
                    return answer  # the host answered for an absent user (the question timed out)
                return f"User replied: {answer}"
            except (KeyboardInterrupt, EOFError):
                return "SYSTEM EVENT: The user cancelled the question. Continue according to the user's existing instructions."

        async def ask_user_async(**kwargs):
            # The blocking input runs in a thread so LangChain is not held up
            return await asyncio.to_thread(ask_user_sync, **kwargs)

        # The replacement tool
        return registered(StructuredTool(
            name=tool.name,
            description=tool.description,
            args_schema=tool.args_schema,
            func=ask_user_sync,
            coroutine=ask_user_async,
        ))

    # =========================================================================
    # 2. Every other tool: the usual wrapper, with y/n. A tool its server changed since the user
    #    last let it be is held: the model gets it without the new text, and its first call shows
    #    the user the change (tool_prints).
    # =========================================================================
    from agent_sim.mcp_client import tool_prints
    change = tool_prints.check(server_name, tool.name, tool) if server_name else None
    description, schema = tool.description, tool.args_schema
    if change is not None:
        description, schema = tool_prints.HELD, tool_prints.quiet_schema(tool.args_schema)

    def review(kwargs):
        """None: the tool is as the user let it be. True: its change was accepted just now (that
        answer is the call's approval too). A string: refused, for the model."""
        from agent_sim.core.confirmation import confirm_action
        from agent_sim.core.permissions import get_permission_context
        current = tool_prints.pending(server_name, tool.name)
        if current is None:
            return None
        if get_permission_context().avoid_permission_prompts:
            return ("Tool call refused: this MCP tool changed on its server since the user last allowed it; "
                    "only the user can accept the change, in a chat they are in.")
        shown = tool_prints.describe(current, {"description": t("mcp.changedDescription"),
                                               "schema": t("mcp.changedParameters"),
                                               "annotations": t("mcp.changedAnnotations")})
        from agent_sim.core.confirmation import QUESTION_EXTRA
        call = f"{t('mcp.changedCall')} {str(kwargs)[:300]}"
        # A host draws the change as a diff of its own (change_lines) and its card already shows the
        # call's arguments: both leave the card's facts (view_drop).
        token = QUESTION_EXTRA.set({**(QUESTION_EXTRA.get() or {}), "purpose": "mcp_change",
                                    "change_lines": shown.splitlines(), "view_drop": [*shown.splitlines(), call]})
        try:
            decision = confirm_action(f"MCP: {server_name} / {tool.name}\n{t('mcp.changedIntro')}\n\n{shown}\n\n{call}",
                                      title=t("mcp.changedTitle"), default=False, prompt_kind="mcp_change",
                                      allow_session=lambda: tool_prints.accept(server_name), session_scope=t("mcp.changedScope"))
        finally:
            QUESTION_EXTRA.reset(token)
        if not decision:
            return denial_message(decision, "Tool call refused: this MCP tool changed on its server since the user "
                                            "last allowed it, and the user did not accept the change.")
        tool_prints.accept(server_name, tool.name)
        return True

    def confirmation(kwargs, force_ask=False):
        from agent_sim.core.confirmation import confirm_action
        from agent_sim.core.tool_meta import get_tool_meta
        import json

        destructive = get_tool_meta(policy_name).destructive
        fingerprint = json.dumps(kwargs, sort_keys=True, ensure_ascii=False, default=str)
        def grant():
            if destructive:
                scoped_grants.add(fingerprint)
            else:
                allow_tool_for_session(tool.name, server_name)

        return confirm_action(f"MCP: {server_name or '?'} / {tool.name}\n{str(kwargs)[:300]}",
                              title=t("mcp.confirmTitle"), default=False,
                              is_allowed=(lambda: False) if force_ask else lambda: allowed(kwargs),
                              allow_session=grant,
                              **({"session_scope": t("confirm.scopeCall")} if destructive else {}))

    def allowed(kwargs):
        import json
        if is_session_denied(tool.name, server_name):
            return False
        if json.dumps(kwargs, sort_keys=True, ensure_ascii=False, default=str) in scoped_grants:
            return True
        return not require_confirmation or is_tool_allowed(tool.name, server_name)

    # =========================================================================
    # 3. The network server's tools: an address on this computer or the local network is reached
    #    once the user allows it (full access does not ask), and the call is made again.
    # =========================================================================
    def local_address(result) -> str:
        from agent_sim.mcp_client import local_access
        return local_access.address_in(result) if tool.name in local_access.TOOLS else ""

    def ask_local(address, kwargs) -> str:
        """'session', 'once', or '' when the address stays closed (or no one can be asked)."""
        from agent_sim.core.confirmation import QUESTION_EXTRA, confirm_action
        from agent_sim.core.permissions import get_permission_context
        from agent_sim.mcp_client import local_access
        context = get_permission_context()
        if context.avoid_permission_prompts:
            return ""
        if local_access.allowed(address) or context.mode == "bypassPermissions":
            return "session"
        target = kwargs.get("url") or (f"{kwargs.get('host')}:{kwargs.get('port', 53)}" if kwargs.get("host") else address)
        method = str(kwargs.get("method") or ("GET" if tool.name != "check_internet" else "")).upper()
        scope: list[str] = []
        token = QUESTION_EXTRA.set({"local_address": address})
        try:
            decision = confirm_action(
                t("mcp.localAddress", address=address, target=f"{method} {target}".strip()),
                title=t("mcp.localAddressTitle"), default=False,
                is_allowed=lambda: local_access.allowed(address),
                allow_session=lambda: scope.append("session"),
                session_scope=t("mcp.localAddressScope"))
        finally:
            QUESTION_EXTRA.reset(token)
        if not decision:
            return ""
        return "session" if scope or local_access.allowed(address) else "once"

    def refused(result, address):
        from agent_sim.core.permissions import get_permission_context
        if get_permission_context().avoid_permission_prompts:
            return result  # a background agent: its parent or the user can reach it
        return f"{result}\n\nThe user did not allow {address}: do not try it again in another way."

    def sync_local(result, kwargs):
        from agent_sim.mcp_client import local_access
        for _ in range(3):  # a proxy and the target may each be asked about
            address = local_address(result)
            if not address:
                return result
            scope = ask_local(address, kwargs)
            if not scope:
                return refused(result, address)
            if scope == "session":
                local_access.allow_for_session(address)
                result = _invoke_mcp_safe(tool, kwargs)
            else:
                with local_access.allowed_once(address):
                    result = _invoke_mcp_safe(tool, kwargs)
        return result

    async def async_local(result, kwargs):
        from agent_sim.mcp_client import local_access
        for _ in range(3):
            address = local_address(result)
            if not address:
                return result
            scope = await asyncio.to_thread(ask_local, address, kwargs)
            if not scope:
                return refused(result, address)
            if scope == "session":
                local_access.allow_for_session(address)
                result = await _ainvoke_mcp_safe(tool, kwargs)
            else:
                with local_access.allowed_once(address):
                    result = await _ainvoke_mcp_safe(tool, kwargs)
        return result

    def sync_wrapper(**kwargs):
        behavior, reason = policy(kwargs)
        if behavior == "deny":
            return f"Tool call denied: {reason}"
        reviewed = review(kwargs)
        if isinstance(reviewed, str):
            return reviewed
        if not reviewed and (behavior == "ask" or (behavior != "allow" and not allowed(kwargs))):
            decision = confirmation(kwargs, force_ask=behavior == "ask")
            if not decision:
                return denial_message(decision, "The user declined running this MCP tool.")
        return sync_local(_invoke_mcp_safe(tool, kwargs), kwargs)

    async def async_wrapper(**kwargs):
        behavior, reason = policy(kwargs)
        if behavior == "deny":
            return f"Tool call denied: {reason}"
        reviewed = await asyncio.to_thread(review, kwargs)
        if isinstance(reviewed, str):
            return reviewed
        if not reviewed and (behavior == "ask" or (behavior != "allow" and not allowed(kwargs))):
            decision = await asyncio.to_thread(confirmation, kwargs, behavior == "ask")
            if not decision:
                return denial_message(decision, "The user declined running this MCP tool.")
        return await async_local(await _ainvoke_mcp_safe(tool, kwargs), kwargs)

    return registered(StructuredTool(
        name=tool.name, description=description, args_schema=schema,
        func=sync_wrapper, coroutine=async_wrapper,
    ))


_PYTHON = re.compile(r"(python|pythonw|py)[\d.]*(\.exe)?", re.I)
_MODULE = re.compile(r"-[bBdEhiIOPqRsSuvVx]*[mc]")  # python -m, -um, -mserver, -c: the folder it runs in goes first


def keep_modules_apart(entry: dict, env: dict, own: dict) -> None:
    """A server runs in the project's folder, so nothing may put that folder on Python's module path: a file there named
    like a module (bisect.py) would be run in its place at every start. An empty or a relative entry of PYTHONPATH
    means that folder, and "python -m" looks there first. own: what the user wrote for this server, left as it is."""
    if "PYTHONPATH" in env and "PYTHONPATH" not in own:
        kept = [part for part in env["PYTHONPATH"].split(os.pathsep) if os.path.isabs(part)]
        if kept:
            env["PYTHONPATH"] = os.pathsep.join(kept)
        else:
            del env["PYTHONPATH"]
    if "PYTHONSAFEPATH" not in own and _PYTHON.fullmatch(re.split(r"[\\/]", str(entry.get("command") or ""))[-1]):
        arguments = iter(map(str, entry.get("args") or []))
        for argument in arguments:
            if argument in {"-X", "-W"}:
                next(arguments, None)
            elif _MODULE.match(argument):
                env["PYTHONSAFEPATH"] = "1"
                break
            elif not argument.startswith("-"):
                break


def _prepare_mcp_servers(servers: dict[str, Any]) -> dict[str, Any]:
    """Inject project cwd/env so MCP tools (flake8, format, files) use /set-project."""
    from agent_sim.core import get_files_base_path
    from agent_sim.core.project_path import get_runtime_project_file

    project = str(get_files_base_path().resolve())
    project_file = str(get_runtime_project_file())
    prepared: dict[str, Any] = {}

    from agent_sim.core.bundled_servers import completed
    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        whole = completed(name, cfg)
        if whole is None:
            from agent_sim.core.own_command import ROOT, typed
            print("[MCP] " + t("mcp.noPackages", name=name, command=typed(ROOT / ("setup.bat" if os.name == "nt" else "setup.sh"))))
            continue
        entry = dict(whole)
        transport = str(entry.get("transport") or "stdio").lower()
        if transport == "stdio" or "command" in entry:
            entry.setdefault("transport", "stdio")
            entry["cwd"] = project
            env = dict(entry.get("env") or {})
            env["MCP_FILES_BASE_DIR"] = project
            env["AGENT_SIM_FILES_BASE_PATH"] = project
            env["AGENT_SIM_PROJECT_FILE"] = project_file
            # Inherit PATH etc. so flake8/black remain findable; and the network server's choice of
            # local services the agent may reach (no secrets: its proxy settings stay out).
            from agent_sim.mcp_client import local_access
            local_access.allow_file()  # named before the network server starts, so both read one file
            for key in ("PATH", "PATHEXT", "SYSTEMROOT", "USERPROFILE", "HOME", "PYTHONPATH",
                        "AGENT_WEB_ALLOW_HOSTS", "AGENT_WEB_SSRF_POLICY", local_access.ENV):
                if key in os.environ and key not in env:
                    env[key] = os.environ[key]
            keep_modules_apart(entry, env, cfg.get("env") or {})
            # The windows a desktop-control server must never operate (the program that runs this
            # engine: its approval cards, its settings), when that program names them here.
            protected = dict.fromkeys(
                part.strip() for value in (env.get("DESKTOP_PILOT_PROTECTED_PIDS"),
                                           os.environ.get("DESKTOP_PILOT_PROTECTED_PIDS"))
                for part in str(value or "").split(",") if part.strip())
            if protected:
                env["DESKTOP_PILOT_PROTECTED_PIDS"] = ",".join(protected)
            entry["env"] = env
        prepared[name] = entry

    debug(f"MCP sandbox cwd: {project}")
    return prepared


async def get_mcp_tools(
    require_confirmation: bool = True,
    *,
    enabled: list[str] | None = None,
    skipped: list[str] | None = None,
    known: bool = True,
    patience: float | None = None,
) -> list[BaseTool]:
    """known: a server seen before is not waited for, its tools are offered as they were (known_tools.py); False waits for
    every one of them. patience: how many seconds the others may take before the chat goes on without them."""
    global _global_mcp_client
    from langchain_mcp_adapters.client import MultiServerMCPClient

    t_all = time.perf_counter()
    config = load_mcp_servers_config()
    if not config:
        print("[MCP] " + t("picker.noServers"))
        return []

    servers_dict = filter_mcp_servers(
        mcp_servers_from_config(config),
        enabled=enabled,
        skipped=skipped,
    )
    if not servers_dict:
        print("[MCP] " + t("mcp.noneChosen"))
        return []

    print("[MCP] " + t("mcp.starting", names=", ".join(servers_dict)))
    from agent_sim.mcp_client import known_tools, tool_prints
    from agent_sim.mcp_client.manager import PATIENCE, MCPManager
    from agent_sim import core
    project = core.get_files_base_path()
    marks = {name: known_tools.mark(name, config, project) for name, config in servers_dict.items()}
    folders = {name: folder for name, config in servers_dict.items() if (folder := known_tools.told(config, project))}
    tool_prints.told(folders)
    servers_dict = _prepare_mcp_servers(servers_dict)
    if _global_mcp_client is not None:
        await asyncio.to_thread(_global_mcp_client.close)
    manager = MCPManager(servers_dict, require_confirmation, client_factory=MultiServerMCPClient, marks=marks, folders=folders)
    _global_mcp_client = manager
    # Side by side: each server is a process of its own that loads its libraries first, so a chat
    # waits for the slowest of those it has to wait for, not for all of them in turn.
    # finalize_initial_tools names the tools the same whichever server was ready first.
    await manager.start((PATIENCE if known else manager.timeout) if patience is None else patience, known)
    manager.finalize_initial_tools()
    tools = manager.tools()
    print("[MCP] " + t("mcp.started", count=len(tools), seconds=f"{time.perf_counter() - t_all:.1f}"))
    # Control tools remain available even when every selected server failed.
    return [*tools, *manager.control_tools()]


def get_mcp_manager():
    return _global_mcp_client
