"""The user's proxies (Settings -> Proxies): a name, the real proxy and its login, and what it is
the default for. The login is kept like the API key (secrets.protect); the agent knows each proxy
by its name and its address on this computer (proxy_relay.py), never by its login.

An entry in settings: {"id", "name", "kind", "host", "port", "note", "defaults": [...],
"enabled", "local_port", "protected_login"}. A proxy switched off keeps its port, where the relay
answers that it is off; nothing uses it by default, and it comes back at the same address.

The agent is told nothing of the proxies in its system prompt (a change there would make the model
read the whole chat anew): it asks the proxy_list tool, whose description never changes. protected_login never reaches the page nor an export (the
"protected_" fields are left out of both).
"""
from __future__ import annotations

import json
import re
import secrets as tokens
from urllib.parse import unquote, urlsplit

from sim_gui.services.secrets import forget_key, protect, unprotect

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
HOST = re.compile(r"(?:\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?)")
KINDS = ("http", "https", "socks5")
# What a proxy may be the default for: the network server's tools, the browser, the agent's commands.
USES = ("http", "browser", "console")
LIMIT = 20  # proxies a user keeps


def enabled(entry: dict) -> bool:
    return entry.get("enabled", True) is not False


def keyring_name(identifier: str) -> str:
    return "proxy-" + identifier


def parse(text: str) -> dict:
    """A proxy as a provider gives it, pasted whole: "socks5://user:pass@host:1080",
    "http://host:8080", or "host:port:user:pass". The parts the form fills in."""
    value = str(text or "").strip()
    if not value:
        return {}
    if "://" not in value:
        pieces = value.split(":")
        if len(pieces) == 4 and "@" not in value and not value.startswith("["):
            host, port, user, password = pieces
            return {"kind": "http", "host": host, "port": port, "username": user, "password": password}
        value = "http://" + value
    parts = urlsplit(value)
    kind = {"socks5h": "socks5", "socks": "socks5"}.get(parts.scheme.lower(), parts.scheme.lower())
    try:
        port = parts.port
    except ValueError:
        port = None
    return {"kind": kind, "host": parts.hostname or "", "port": port or "",
            "username": unquote(parts.username or ""), "password": unquote(parts.password or "")}


def clean(entry: dict, existing: list[dict], relay_ports=()) -> dict:
    """The entry as it is kept, or ValueError with the key of what is wrong (the page says it in
    the reader's language)."""
    name = str(entry.get("name") or "").strip().lower()
    if not NAME.fullmatch(name):
        raise ValueError("proxyBadName")
    identifier = str(entry.get("id") or "")
    if any(row["name"] == name and row["id"] != identifier for row in existing):
        raise ValueError("proxyNameTaken")
    kind = str(entry.get("kind") or "").lower()
    if kind not in KINDS:
        raise ValueError("proxyBadKind")
    host = str(entry.get("host") or "").strip()
    if not HOST.fullmatch(host):
        raise ValueError("proxyBadHost")
    try:
        port = int(entry.get("port"))
    except (TypeError, ValueError):
        raise ValueError("proxyBadPort") from None
    if not 0 < port < 65536:
        raise ValueError("proxyBadPort")
    from sim_gui.services.proxy_relay import loopback
    own = {int(row.get("local_port") or 0) for row in existing} | {int(value) for value in relay_ports}
    if loopback(host) and port in own:
        # One of the app's own relays as the real proxy: a circle of connections.
        raise ValueError("proxyCircle")
    previous = next((row for row in existing if row["id"] == identifier), None)
    if previous is None:
        if len(existing) >= LIMIT:
            raise ValueError("proxyTooMany")
        identifier = tokens.token_hex(6)
    defaults = [use for use in USES if use in (entry.get("defaults") or [])]
    kept = {"id": identifier, "name": name, "kind": kind, "host": host.strip("[]") if ":" in host else host, "port": port,
            "note": str(entry.get("note") or "").strip()[:80], "defaults": defaults,
            "enabled": bool(entry.get("enabled", (previous or {}).get("enabled", True))),
            "local_port": int((previous or {}).get("local_port") or 0)}
    if previous and previous.get("protected_login"):
        kept["protected_login"] = previous["protected_login"]
    return kept


def set_login(entry: dict, username: str | None, password: str | None, clear: bool = False) -> None:
    """The login in the system's store: a new one replaces the old; clear forgets it. A field left
    empty keeps what was saved (the page never has the saved password to send back)."""
    old = unprotect(entry.get("protected_login", ""), keyring_name(entry["id"])) if entry.get("protected_login") else ""
    saved = json.loads(old) if old else {}
    if clear:
        forget_key(entry.pop("protected_login", ""), keyring_name(entry["id"]))
        return
    user = saved.get("username", "") if username is None else str(username)
    secret = saved.get("password", "") if not password else str(password)
    if not user and not secret:
        return
    if entry.get("protected_login"):
        forget_key(entry["protected_login"], keyring_name(entry["id"]))
    entry["protected_login"] = protect(json.dumps({"username": user, "password": secret}), keyring_name(entry["id"]))


def login(entry: dict) -> tuple[str, str]:
    raw = unprotect(entry.get("protected_login", ""), keyring_name(entry["id"])) if entry.get("protected_login") else ""
    try:
        saved = json.loads(raw) if raw else {}
    except ValueError:
        saved = {}
    return str(saved.get("username") or ""), str(saved.get("password") or "")


def forget(entry: dict) -> None:
    forget_key(entry.get("protected_login", ""), keyring_name(entry["id"]))


def relay_rows(proxies: list[dict]) -> list[dict]:
    """Every proxy listens; one switched off only says so (its login is not even read)."""
    rows = []
    for entry in proxies:
        on = enabled(entry)
        user, password = login(entry) if on else ("", "")
        rows.append({"id": entry["id"], "kind": entry["kind"], "host": entry["host"], "port": entry["port"],
                     "username": user, "password": password, "local_port": entry.get("local_port") or 0, "off": not on})
    return rows


def local_url(entry: dict) -> str:
    """The proxy as everything on this computer uses it: a plain HTTP proxy with no login (the
    browser then needs no relay of its own: leanpage starts one only for a SOCKS login)."""
    return f"http://127.0.0.1:{entry['local_port']}" if entry.get("local_port") else ""


def public(proxies: list[dict]) -> list[dict]:
    """For the page: everything but the login, which it only knows is there."""
    shown = []
    for entry in proxies:
        user, _ = login(entry) if entry.get("protected_login") else ("", "")
        shown.append({**{key: value for key, value in entry.items() if not key.startswith("protected_")},
                      "has_login": bool(entry.get("protected_login")), "username": user, "url": local_url(entry),
                      "enabled": enabled(entry)})
    return shown


def default_for(proxies: list[dict], use: str) -> dict | None:
    return next((entry for entry in proxies if use in (entry.get("defaults") or []) and local_url(entry) and enabled(entry)), None)


def for_engine(proxies: list[dict]) -> list[dict]:
    """What the chat's engine gets: names, addresses on this computer, notes, defaults, on or off."""
    return [{"name": entry["name"], "kind": entry["kind"], "note": entry.get("note", ""), "url": local_url(entry),
             "defaults": list(entry.get("defaults") or []), "enabled": enabled(entry)}
            for entry in proxies if local_url(entry)]


def in_use(row: dict, use: str) -> bool:
    """A row of for_engine() that is on and the default for use ("http", "browser", "console")."""
    return row.get("enabled", True) is not False and use in (row.get("defaults") or []) and bool(row.get("url"))


def url_for(rows: list[dict], use: str) -> str:
    """The address of the proxy chosen for use among for_engine()'s rows, or ""."""
    return next((row["url"] for row in rows or [] if in_use(row, use)), "")


# Reached without a proxy: this computer and the local network. Not every program reads the ranges
# (Python's urllib does not): there an address of the local network goes to the proxy too.
NEAR = "localhost,127.0.0.1,::1,.local,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
# Under a security program the local network is asked about like the rest: a program may name it.
OWN = "localhost,127.0.0.1,::1"
# Who goes out by which of such a chat's ports (program_desk.USES), by the use it is the default for.
PROGRAM_USES = {"network": "network", "mcp": "http", "pages": "pages", "browser": "browser", "console": "console"}


def for_program(ports: dict, rows: list[dict]) -> list[dict]:
    """for_engine()'s rows for a chat under a security program: everything goes out by the chat's own
    ports of the relay, and from there on through the proxy chosen for the program. The user's own proxies
    stay in the list and are nobody's default, but for the search services: those are no targets."""
    own = [{**row, "defaults": ["search"] if "http" in (row.get("defaults") or []) else []} for row in rows]
    return own + [{"name": f"program-{use}", "kind": "http", "note": "", "url": f"http://127.0.0.1:{port}", "defaults": [PROGRAM_USES[use]],
                   "enabled": True, "program": True} for use, port in ports.items()]


def by_program(rows: list[dict]) -> bool:
    return any(row.get("program") for row in rows or [])


def server_env(rows: list[dict]) -> dict:
    """What an MCP server of the user's own gets for the proxy chosen for HTTP tools: the variables
    programs read by custom (Node only when told to), and the app's network server's own. A server
    that reads none of them goes around the proxy: nothing here can make it."""
    url = url_for(rows, "http")
    return {**variables(url, OWN if by_program(rows) else NEAR), "AGENT_WEB_PROXY": url} if url else {}


def variables(url: str, near: str = NEAR) -> dict:
    """The variables most programs take a proxy from; Node reads them only when told to."""
    if not url:
        return {}
    names = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
    return {**{name: url for name in names}, **{name.lower(): url for name in names},
            "NO_PROXY": near, "no_proxy": near, "NODE_USE_ENV_PROXY": "1"}


# The proxy_list tool's description: the same words in every request, whatever the proxies are.
TOOL_DOC = ("The user's proxies, kept by the app: each one's name, note and address on this computer, and whether it is "
            "on. Call it when the user asks for a proxy (\"go through us-1\") or a request through one fails. No login "
            "or password is needed, and none is known here: the app logs in to the real proxy itself. A proxy that is "
            "the default for HTTP tools, the browser or commands is already used there.")


def listing(rows: list[dict]) -> str:
    """The proxy_list tool's answer: what to write where for each proxy, and which are off."""
    if by_program(rows):
        return ("This chat works under a security program, and here the app itself picks the way out: every request goes by the app's own ports, "
                "and on through the proxy the user chose for the program, if any. A call that names a proxy is refused. If the work needs another "
                "one, ask the user to choose it in Settings -> Bug bounty.")
    if not rows:
        return "The user keeps no proxies in the app now (Settings -> Proxies)."
    lines = []
    for row in rows:
        extra = f" ({row['note']})" if row.get("note") else ""
        if row.get("enabled", True) is False:
            lines.append(f"- {row['name']}{extra}: switched off by the user; to use it, ask them to switch it on in Settings -> Proxies")
            continue
        socks = row["url"].replace("http://", "socks5h://", 1)
        uses = ", ".join({"http": "HTTP tools", "browser": "the browser", "console": "commands"}[use] for use in row["defaults"])
        lines.append(f"- {row['name']}{extra}: {row['url']} (SOCKS5 clients: {socks})" + (f"; used by default for {uses}" if uses else ""))
    return ("Use a proxy by its address wherever one is asked for: http_request(proxy=...), browser_init(proxy_string=...), "
            "curl -x ..., or HTTPS_PROXY for a command.\n" + "\n".join(lines))


def console_env(rows: list[dict]) -> dict:
    """The environment a command gets for the proxy chosen for commands (only commands: the
    engine's own requests to its model do not go through it)."""
    return variables(url_for(rows, "console"), OWN if by_program(rows) else NEAR)


def console_setup(rows: list[dict]) -> str:
    """What PowerShell runs before a command for that proxy. Windows PowerShell's own requests
    (Invoke-WebRequest, Invoke-RestMethod, .NET) do not read the variables; this computer and the
    local network stay without the proxy, as NEAR says."""
    url = url_for(rows, "console")
    if by_program(rows):  # $true would let a name with no dot in it (http://intranet/) go around the relay
        return f"try {{ [Net.WebRequest]::DefaultWebProxy = New-Object Net.WebProxy('{url}', $false) }} catch {{}}"
    near = r"^https?://(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|[^/:]+\.local[:/])"
    return f"try {{ [Net.WebRequest]::DefaultWebProxy = New-Object Net.WebProxy('{url}', $true, @('{near}')) }} catch {{}}" if url else ""


def set_console(terminal, rows: list[dict]) -> None:
    """The app's Console tab follows the proxy chosen for commands, a shell already open included."""
    terminal.EXTRA_ENV.clear()
    terminal.EXTRA_ENV.update(console_env(rows))
    terminal.SETUP = console_setup(rows)
