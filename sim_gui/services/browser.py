"""Python-only authenticated connection to the selected MCP browser relay."""
from __future__ import annotations

import json
from pathlib import Path
import urllib.request

from agent_sim.core.own_files import beside
from sim_gui.engine.browser_tabs import AGENT, DONE


def relay_request(runtime: Path, action="frame", arguments=None):
    manifests = sorted((Path(runtime) / "browser-relay").glob("*.json"))
    if not manifests:
        return {"available": False, "connected": False, "tabs": []}
    data = json.loads(manifests[0].read_text(encoding="utf-8"))
    port = int(data["port"])
    if not 1 <= port <= 65535:
        raise ValueError("Invalid browser relay port")
    request = urllib.request.Request(f"http://127.0.0.1:{port}/", method="POST",
        data=json.dumps({"action": action, "args": arguments or {}}).encode("utf-8"),
        headers={"Authorization": "Bearer " + data["token"], "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=22) as response:
        value = json.loads(response.read(12000000))
    if value.get("error"):
        raise ValueError(value["error"])
    return value["result"]


# The browser MCP that comes with the app (scripts/vendor_mcp.py).
BUNDLED_SERVER = beside("mcp-servers") / "browser" / "server.py"


def browser_source(value):
    """The browser MCP's server.py among a launch command's arguments, wherever that copy of
    browser-mcp lies (the one that comes with the app, or the user's own): a server.py beside its
    browser_mcp package. None for anything else."""
    path = Path(str(value))
    if path.name.lower() != "server.py":
        return None
    source = path.resolve()
    if source.is_file() and (source.parent / "browser_mcp" / "session.py").is_file():
        return source
    return None


# The browsers each subagent has used: subagent -> names of the MCP servers.
USED: dict[str, set] = {}


def caller_of(server: str):
    """What tells the browser whose call it is: the subagent that makes it (engine/browser_tabs.py)."""
    def meta():
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        agent = CURRENT_SUBAGENT.get()
        if agent is None:
            return None
        USED.setdefault(agent["id"], set()).add(server)
        return {AGENT: agent["id"]}
    return meta


def subagent_ended(identifier: str):
    """A subagent's tabs close once it has ended; nobody waits for that."""
    from agent_sim.mcp_client.client import get_mcp_manager
    servers, manager = USED.pop(identifier, ()), get_mcp_manager()
    for server in servers if manager is not None else ():
        closing = manager._invoke(server, "browser_close", {}, {AGENT: identifier, DONE: True})
        try:
            manager.submit(closing)
        except RuntimeError:  # the engine is stopping: the browser goes with it
            closing.close()


def instrument_mcp(engine: Path, runtime: Path, options: dict):
    """For a recognized browser MCP stdio launch command: its screenshots and downloads go to the
    session's folder (never the server's own folder, which may be read-only where the app is
    installed), its fingerprint protection follows Settings, and it runs through the app's launcher:
    a tab for each agent, the user's proxy and, with the browser tab on, the view relay."""
    from agent_sim.mcp_client import client, manager
    original = client._prepare_mcp_servers

    def prepare(servers):
        prepared = original(servers)
        launcher = Path(__file__).resolve().parents[1] / "engine" / "browser_server.py"
        for name, config in prepared.items():
            arguments = list(config.get("args", []))
            if str(launcher) in arguments:
                continue
            source_index = next((index for index, value in enumerate(arguments)
                                 if browser_source(value) is not None), None)
            if source_index is None:
                continue
            # Fingerprint protection: on unless switched off in Settings -> Browser.
            config["env"] = {**config.get("env", {}), "BROWSER_MCP_DATA_DIR": str(runtime / "browser-data"),
                             "BROWSER_MCP_PRIVACY": "standard" if options.get("browser_privacy", True) else "off"}
            # Settings -> Proxies: the proxy chosen for the browser, as a plain HTTP proxy on
            # 127.0.0.1 (leanpage then needs no relay of its own: no circle of relays).
            from sim_gui.services.proxies import url_for
            chosen = url_for(options.get("proxies"), "browser")
            if chosen:
                config["env"]["AGENT_SIM_BROWSER_PROXY"] = chosen
            source = browser_source(arguments[source_index])
            config["args"] = [*arguments[:source_index], str(launcher), "--server", str(source), *arguments[source_index + 1:]]
            manager.CALL_META[name] = caller_of(name)
            if not options.get("embedded_browser", True):
                continue
            manifest = runtime / "browser-relay" / ("".join(c for c in name if c.isalnum() or c in "_-") + ".json")
            manifest.unlink(missing_ok=True)
            config["env"]["AGENT_SIM_GUI_BROWSER_MANIFEST"] = str(manifest)
        return prepared

    client._prepare_mcp_servers = prepare
