"""MCP tools the user allowed without the y/n question: this session's and the kept list."""
from pathlib import Path

from agent_sim.core.i18n import t
import threading

_lock = threading.RLock()
_servers: dict[str, set[str]] = {}
_session_allowed: set[str] = set()
_session_denied: set[str] = set()


def register_mcp_tool(server: str, name: str) -> None:
    with _lock:
        _servers.setdefault(server, set()).add(name)


def mcp_catalog() -> dict[str, list[str]]:
    with _lock:
        return {server: sorted(names) for server, names in sorted(_servers.items())}


def is_session_denied(tool_name: str, server_name: str = "") -> bool:
    scoped = f"{server_name}/{tool_name}".lower() if server_name else tool_name.lower()
    with _lock:
        return scoped in _session_denied


def allow_tool_for_session(tool_name: str, server_name: str = "") -> None:
    """Grant exactly the prompted server/tool, without writing the persistent list."""
    key = tool_name.strip().lower()
    if not key:
        raise ValueError("Tool name is required")
    scoped = f"{server_name}/{key}".lower() if server_name else key
    with _lock:
        _session_allowed.add(scoped)
        _session_denied.discard(scoped)


def session_mcp_command(arguments: str, *, on_restart=None) -> str:
    import shlex

    try:
        parts = shlex.split(arguments)
    except ValueError as exc:
        return f"[MCP] {exc}"
    action = parts[0].lower() if parts else "list"
    catalog = mcp_catalog()
    if action in ("restart", "list", "status"):
        from agent_sim.mcp_client.client import get_mcp_manager
        manager = get_mcp_manager()
        if action == "restart":
            if len(parts) != 2:
                return "[MCP] /mcp restart SERVER"
            if manager is None:
                return "[MCP] " + t("mcp.off")
            if on_restart is not None:
                name = manager.resolve(parts[1])
                if name is None:
                    return manager.restart(parts[1])
                future = manager.submit(manager._restart(name))
                def finished(result):
                    try:
                        message = result.result()
                    except Exception as exc:
                        message = f"Error: MCP '{name}' restart failed: {exc}"
                    on_restart(message)
                future.add_done_callback(finished)
                return f"[MCP] {name}: " + t("mcp.restarting")
            return manager.restart(parts[1])
        if action == "list" and manager is not None:
            return manager.status()
    if action == "list":
        return "[MCP] " + ("\n".join(f"{server}: {len(names)} tools" for server, names in catalog.items()) or t("mcp.noServers"))
    if action == "status":
        connection_status = manager.status() + "\n" if manager is not None else ""
        with _lock:
            return connection_status + "[MCP] " + t("mcp.sessionAllowed", tools=", ".join(sorted(_session_allowed)) or t("mcp.empty"))
    if action == "reset":
        with _lock:
            _session_allowed.clear()
            _session_denied.clear()
        return "[MCP] " + t("mcp.reset")
    if action not in ("tools", "allow", "revoke") or len(parts) < 2:
        return "[MCP] /mcp list | restart SERVER | tools SERVER | allow SERVER TOOL... | revoke SERVER TOOL... | status | reset"
    server = next((name for name in catalog if name.lower() == parts[1].lower()), None)
    if server is None:
        return "[MCP] " + t("mcp.unknownServer")
    if action == "tools":
        return f"[MCP: {server}]\n" + "\n".join(catalog[server])
    selected = parts[2:]
    lookup = {name.lower(): name for name in catalog[server]}
    if not selected or any(name != "*" and name.lower() not in lookup for name in selected):
        return "[MCP] " + t("mcp.chooseTools", server=server)
    # Expand wildcards now: future tools must receive a separate explicit grant.
    names = catalog[server] if "*" in selected else [lookup[name.lower()] for name in selected]
    with _lock:
        for name in names:
            key = f"{server}/{name}".lower()
            if action == "allow":
                _session_allowed.add(key)
                _session_denied.discard(key)
            else:
                _session_allowed.discard(key)
                _session_denied.add(key)
    return f"[MCP] {server}: " + t("mcp.allowed" if action == "allow" else "mcp.revoked", tools=", ".join(names))


def get_mcp_allow_list_path() -> Path:
    """The file of MCP tools allowed without asking (paths.mcp_allow_list_file())."""
    from agent_sim.core import paths
    return paths.mcp_allow_list_file()


def load_mcp_allow_list() -> set[str]:
    """The set of tool names in the allow list."""
    path = get_mcp_allow_list_path()
    if not path.is_file():
        return set()
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    return {line.strip().lower() for line in lines if line.strip()}


def save_mcp_allow_list(items: set[str]) -> None:
    """Save the allow list to its file."""
    path = get_mcp_allow_list_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(sorted(items)) + ("\n" if items else ""), encoding="utf-8")


def add_to_allow_list(tool_name: str) -> bool:
    """Add a tool to the allow list. True when it was added."""
    items = load_mcp_allow_list()
    key = tool_name.strip().lower()
    if not key:
        return False
    if key in items:
        return False
    items.add(key)
    save_mcp_allow_list(items)
    return True


def remove_from_allow_list(tool_name: str) -> bool:
    """Remove a tool from the allow list. True when it was removed."""
    items = load_mcp_allow_list()
    key = tool_name.strip().lower()
    if key not in items:
        return False
    items.discard(key)
    save_mcp_allow_list(items)
    return True


def is_tool_allowed(tool_name: str, server_name: str = "") -> bool:
    """Whether a tool is in the allow list (runs without asking)."""
    key = tool_name.strip().lower()
    scoped = f"{server_name}/{key}".lower() if server_name else key
    with _lock:
        if scoped in _session_denied:
            return False
        if scoped in _session_allowed:
            return True
    persistent = load_mcp_allow_list()
    return key in persistent or scoped in persistent
