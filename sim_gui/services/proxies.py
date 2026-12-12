"""The user's proxies (Settings -> Proxies): a name, the real proxy and its login, and what it is
the default for. The login is kept like the API key (secrets.protect); the agent knows each proxy
by its name and its address on this computer (proxy_relay.py), never by its login.

An entry in settings: {"id", "name", "kind", "host", "port", "note", "defaults": [...],
"local_port", "protected_login"}. protected_login never reaches the page nor an export (the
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
    rows = []
    for entry in proxies:
        user, password = login(entry)
        rows.append({"id": entry["id"], "kind": entry["kind"], "host": entry["host"], "port": entry["port"],
                     "username": user, "password": password, "local_port": entry.get("local_port") or 0})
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
                      "has_login": bool(entry.get("protected_login")), "username": user, "url": local_url(entry)})
    return shown


def default_for(proxies: list[dict], use: str) -> dict | None:
    return next((entry for entry in proxies if use in (entry.get("defaults") or []) and entry.get("local_port")), None)


def for_engine(proxies: list[dict]) -> list[dict]:
    """What the chat's engine is told: names, addresses on this computer, notes, defaults."""
    return [{"name": entry["name"], "kind": entry["kind"], "note": entry.get("note", ""), "url": local_url(entry),
             "defaults": list(entry.get("defaults") or [])} for entry in proxies if entry.get("local_port")]


def agent_note(rows: list[dict]) -> str:
    """The proxies in the agent's system prompt: what to write where, and that no login is needed."""
    if not rows:
        return ""
    lines = []
    for row in rows:
        socks = row["url"].replace("http://", "socks5h://", 1)
        extra = f" ({row['note']})" if row.get("note") else ""
        uses = ", ".join({"http": "HTTP tools", "browser": "the browser", "console": "commands"}[use] for use in row["defaults"])
        lines.append(f"- {row['name']}{extra}: {row['url']} (SOCKS5 clients: {socks})" + (f"; used by default for {uses}" if uses else ""))
    return ("The user's proxies, kept by the app (it logs in to the real proxy itself: no login or password is needed, "
            "and none is known here). Use one by its address wherever a proxy is asked for: http_request(proxy=...), "
            "browser_init(proxy_string=...), curl -x ..., or HTTPS_PROXY for a command.\n" + "\n".join(lines))


def console_env(rows: list[dict]) -> dict:
    """The environment a command gets for the proxy chosen for commands (only commands: the
    engine's own requests to its model do not go through it)."""
    row = next((row for row in rows if "console" in row["defaults"]), None)
    if row is None:
        return {}
    url = row["url"]
    local = "localhost,127.0.0.1,::1"
    return {"HTTP_PROXY": url, "HTTPS_PROXY": url, "ALL_PROXY": url, "http_proxy": url, "https_proxy": url,
            "all_proxy": url, "NO_PROXY": local, "no_proxy": local}
