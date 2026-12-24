"""Desktop MCP configuration and explicit argument-scoped approval rules."""
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from .wrong import Wrong

# The MCP servers that come with the app (scripts/vendor_mcp.py copies them in at pinned versions).
BUNDLED = Path(__file__).resolve().parents[2] / "mcp-servers"

NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")
ANY_TOOL = "*"
LAN = tuple(ipaddress.ip_network(value) for value in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7",
))


def local_url(url):
    parsed = urlsplit(url)
    try:
        address = ipaddress.ip_address("127.0.0.1" if parsed.hostname == "localhost" else parsed.hostname or "")
    except ValueError:
        address = None
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password or not any(address in net for net in LAN if address):
        raise ValueError("Use an HTTP(S) URL with localhost or a literal loopback or private LAN IP")
    return url


LONGEST_START = 3600  # seconds


def server_config(value):
    if not isinstance(value, dict):
        raise ValueError("MCP configuration must be an object")
    transport = value.get("transport", "stdio")
    # The engine's own settings of a server (agent_sim/mcp_client/manager.py): how long the first message waits for it, how long a call may take.
    times = {key: value[key] for key in ("start_timeout", "call_timeout") if value.get(key) not in (None, "")}
    start = times.get("start_timeout", 0)
    if not isinstance(start, int) or isinstance(start, bool) or not 0 <= start <= LONGEST_START:
        raise Wrong(f"Enter whole seconds from 0 to {LONGEST_START}", "wrongMcpWait", field="wait", most=LONGEST_START)
    if transport == "stdio":
        command = value.get("command", "")
        args = value.get("args", [])
        env = value.get("env", {})
        if not isinstance(command, str) or not command.strip() or not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise Wrong("Enter a command and an array of string arguments", "wrongMcpCommand", field="command")
        if not isinstance(env, dict) or not all(isinstance(a, str) for a in env.values()):
            raise Wrong("Environment values must be strings", "wrongMcpValues", field="env")
        return {"transport": "stdio", "command": command, "args": args, "env": env, **times}
    if transport not in {"streamable_http", "sse"}:
        raise Wrong("Unknown MCP transport", "wrongMcpTransport")
    url = value.get("url", "")
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise Wrong("Enter an HTTP(S) MCP URL without credentials in the address", "wrongAddress", field="url")
    headers = value.get("headers", {})
    if not isinstance(headers, dict) or not all(isinstance(a, str) for a in headers.values()):
        raise Wrong("HTTP header values must be strings", "wrongMcpValues", field="headers")
    return {"transport": transport, "url": url, "headers": headers, **times}


def import_servers(text):
    """Accept the mcpServers JSON that MCP documentation usually shows."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise Wrong(f"This is not valid JSON: {exc}", "wrongMcpJson", field="json") from exc
    servers = data.get("mcpServers", data) if isinstance(data, dict) else None
    if not isinstance(servers, dict) or not servers:
        raise Wrong("Paste an object with mcpServers", "wrongMcpJson", field="json")
    result = {}
    for name, config in servers.items():
        if not NAME.fullmatch(str(name)) or not isinstance(config, dict):
            raise Wrong(f"Invalid MCP server: {name}", "wrongMcpServer", field="json", name=str(name)[:60])
        transport = config.get("transport") or config.get("type") or ("streamable_http" if config.get("url") else "stdio")
        transport = {"http": "streamable_http", "streamable-http": "streamable_http"}.get(transport, transport)
        result[name] = server_config({**config, "transport": transport})
    return result


def bundled_servers(folder=BUNDLED, python=None):
    """The MCP servers that come with the app in Settings -> MCP servers.
    Each runs with a packages folder of its own (setup and the release builds fill it; desktop-pilot
    needs version 2 of the MCP SDK while the engine's client needs version 1); without that folder
    a server is not offered. network gives the agent the internet (HTTP, DNS, a connection check);
    browser drives the installed Chrome or Edge and shows in the browser tab; desktop-pilot runs
    on Windows and Linux."""
    python = python or sys.executable
    folder = Path(folder)
    servers = {}
    network = folder / "network"
    packages = network / "packages"
    if (network / "server.py").is_file() and (packages / "curl_cffi").is_dir() and (packages / "bs4").is_dir():
        servers["network"] = {"transport": "stdio", "command": python, "args": [str(network / "server.py")],
                              "env": {"PYTHONPATH": str(packages), "PYTHONNOUSERSITE": "1"}}
    pilot = folder / "desktop-pilot"
    packages = pilot / "packages"
    supported = sys.platform == "win32" or sys.platform.startswith("linux")
    if supported and (packages / "mcp").is_dir() and (pilot / "src" / "desktop_pilot").is_dir():
        # -P: the folder it runs in (the user's project) never goes first on the module path, so a
        # file there named like one of its modules cannot run in its place.
        safe = ["-P"] if sys.version_info >= (3, 11) else []
        servers["desktop-pilot"] = {"transport": "stdio", "command": python, "args": [*safe, "-m", "desktop_pilot"],
                                    "env": {"PYTHONPATH": os.pathsep.join([str(packages), str(pilot / "src")]),
                                            "PYTHONNOUSERSITE": "1"}}
    browser = folder / "browser"
    packages = browser / "packages"
    if (browser / "server.py").is_file() and (packages / "curl_cffi").is_dir():
        servers["browser"] = {"transport": "stdio", "command": python, "args": [str(browser / "server.py")],
                              "env": {"PYTHONPATH": os.pathsep.join([str(packages), str(browser)]),
                                      "PYTHONNOUSERSITE": "1"}}
    return servers


def network_env(options, key="", program=None):
    """What the app's network server is told: rendering pages (Settings -> Research:
    http_request(render=True)), off unless switched on, the key of the user's own server only with
    its address; and the user's proxies (Settings -> Proxies): the one for HTTP tools by default,
    and every proxy's address on this computer allowed as a proxy the agent names. program: in a chat
    under a security program, where the server asks about each request, and the chat's token."""
    env = proxy_env(options)
    if program:
        env.update(AGENT_WEB_PROGRAM=program["url"], AGENT_WEB_PROGRAM_TOKEN=program["token"])
    if not options.get("web_render"):
        return {**env, "AGENT_WEB_RENDER": "0"}
    env["AGENT_WEB_RENDER"] = "1"
    url = str(options.get("web_render_url") or "").strip()
    if url:
        env["AGENT_WEB_RENDER_URL"] = url
        if key:
            env["AGENT_WEB_RENDER_KEY"] = key
    return env


def proxy_env(options):
    rows = options.get("proxies") or []
    env = {}
    from sim_gui.services.proxies import in_use
    chosen = next((row for use in ("network", "http") for row in rows if in_use(row, use)), None)
    if chosen is not None:
        env["AGENT_WEB_PROXY"] = chosen["url"]
    hosts = [row["url"].split("://", 1)[-1] for row in rows if row.get("url")]
    if hosts:
        env["AGENT_WEB_ALLOW_HOSTS"] = ",".join(hosts)
    return env


# What each server that comes with the app is for, as the agent is told.
FOR = {"network": "http_request: web pages and APIs over HTTP as clean text, DNS, a check of the connection", "browser": "a real browser: opens sites, clicks, fills in forms",
       "desktop-pilot": "sees the screen and controls the programs on it"}


def switched_off(servers, options, folder=BUNDLED) -> list[str]:
    """What comes with the app and is not on in this chat. Asked for such a thing the agent has none, and would say that there
    is none; servers: all that are set up, by their names."""
    from .browser import browser_source
    names = (options.get("mcp_enabled") or []) if options.get("use_mcp") else []
    on = [servers[name] for name in names if isinstance(servers.get(name), dict)]

    def there(kind):
        return kind in names or any(is_own(config, kind, folder) or kind == "browser" and any(browser_source(part) for part in config.get("args") or []) for config in on)
    return [f"{kind} ({FOR[kind]})" for kind in bundled_servers(folder) if kind in FOR and not there(kind)]


def names_of_own(kind, configs) -> list:
    """What the app's own browser or network server goes by: the user may have given it another name."""
    return [name for name, config in configs.items() if isinstance(config, dict) and is_own(config, kind)] or [kind]


def is_network(config, folder=BUNDLED) -> bool:
    """Whether a server's launch command runs the app's own network server."""
    return is_own(config, "network", folder)


def is_own(config, kind, folder=BUNDLED) -> bool:
    script = (Path(folder) / kind / "server.py").resolve()

    def ours(argument):
        try:
            return Path(str(argument)).resolve() == script
        except (OSError, ValueError):
            return False
    return any(ours(argument) for argument in config.get("args") or [])


def way_out(config, options, key="", folder=BUNDLED, program=None) -> dict:
    """The environment a server that is started here gets for its way out: network_env() for the app's own network
    server, the proxy chosen for HTTP tools for the user's own, under what their own settings say. A browser has its
    own way (browser.instrument_mcp)."""
    from sim_gui.services.browser import browser_source
    from sim_gui.services.proxies import by_program, server_env
    own = config.get("env") or {}
    if is_network(config, folder):
        return {**own, **network_env(options, key, program)}
    if not config.get("command") or any(browser_source(argument) for argument in config.get("args") or []):
        return own
    given = server_env(options.get("proxies") or [])
    # Windows takes HTTP_PROXY and http_proxy for one.
    first, second = (given, own) if by_program(options.get("proxies")) else (own, given)
    named = {name.upper() for name in first}
    return {**{name: value for name, value in second.items() if name.upper() not in named}, **first}


def instrument_network(options, key="", folder=BUNDLED, program=None):
    """The app's network server gets network_env() in its own environment: never in the engine's,
    which the agent's commands copy; the user's own servers what way_out() says. In a chat under a
    security program the chat's port of the relay goes over a proxy of theirs."""
    from agent_sim.mcp_client import client
    original = client._prepare_mcp_servers

    def prepare(servers):
        prepared = original(servers)
        for config in prepared.values():
            if config.get("command"):
                config["env"] = way_out(config, options, key, folder, program)
        return prepared

    client._prepare_mcp_servers = prepare


def bundled_names(configs, folder=BUNDLED):
    """The servers among configs that run the app's own copies (their script or package folder is
    in mcp-servers): their tools change with the app, so a changed one is not held back."""
    root = Path(folder).resolve()

    def inside(value):
        try:
            return Path(str(value)).resolve().is_relative_to(root)
        except (OSError, ValueError):
            return False
    return {name for name, config in configs.items() if isinstance(config, dict) and (
        any(inside(argument) for argument in config.get("args") or [])
        or any(inside(part) for part in str((config.get("env") or {}).get("PYTHONPATH", "")).split(os.pathsep) if part))}


def configured_servers(engine, overrides, bundled=None):
    """The servers there are: the app's own first, then the engine's mcp_servers.json, then the
    user's changes in Settings (None removes one)."""
    try:
        data = json.loads((Path(engine) / "mcp_servers.json").read_text(encoding="utf-8"))
        inherited = data.get("mcpServers", data)
    except (OSError, ValueError, AttributeError):
        inherited = {}
    servers = dict(bundled_servers() if bundled is None else bundled)
    if isinstance(inherited, dict):
        servers.update({k: v for k, v in inherited.items() if isinstance(v, dict)})
    for name, config in overrides.items():
        if config is None:
            servers.pop(name, None)
        else:
            servers[name] = config
    return servers


def approval_rules(rules):
    if not isinstance(rules, list) or len(rules) > 500:
        raise Wrong("Expected a list of up to 500 MCP approvals", "wrongTooMany", tab="mcp", most=500)
    for number, rule in enumerate(rules):
        place = {"tab": "mcp", "row": number}
        if not isinstance(rule, dict) or not isinstance(rule.get("server"), str) or not NAME.fullmatch(rule["server"]):
            raise Wrong("Enter the exact MCP server name", "wrongMcpRule", **place)
        if not isinstance(rule.get("tool"), str) or not (rule["tool"] == ANY_TOOL or NAME.fullmatch(rule["tool"])):
            raise Wrong("Enter the exact MCP tool name", "wrongMcpRule", **place)
        if rule.get("args") is not None and not isinstance(rule["args"], dict):
            raise Wrong("Exact arguments must be a JSON object", "wrongMcpRule", **place)
        if rule.get("ask") is not None and (not isinstance(rule["ask"], bool) or (
                rule["ask"] and (rule["tool"] == ANY_TOOL or rule.get("args") is not None))):
            raise ValueError("An exception from allow-all names one tool")
    return rules


def matches(rules, server, tool, arguments):
    """An "ask" rule exempts one tool from its server's allow-all; rules for the tool itself still apply."""
    excluded = any(rule.get("ask") and rule["server"] == server and rule["tool"] == tool for rule in rules)
    return any(not rule.get("ask") and rule["server"] == server
               and (rule["tool"] == tool or (rule["tool"] == ANY_TOOL and not excluded))
               and (rule.get("args") is None or fingerprint(rule["args"]) == fingerprint(arguments)) for rule in rules)


def fingerprint(arguments):
    return json.dumps(arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
