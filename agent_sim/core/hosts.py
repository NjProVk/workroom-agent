"""What a model server's address says by itself, without asking the server."""
from __future__ import annotations

from functools import lru_cache
import ipaddress
import re
from urllib.parse import urlsplit

# A version anywhere in the path: /v1, /api/paas/v4, /v1beta/openai.
VERSION = re.compile(r"/v\d+[a-z]*(?:/|$)", re.I)
# OpenAI-style clouds that need no probing (and whose address is often given without /v1).
CLOUDS = {"api.openai.com", "api.deepseek.com", "api.groq.com", "api.mistral.ai", "api.together.xyz", "api.together.ai",
          "api.fireworks.ai", "api.x.ai", "generativelanguage.googleapis.com", "api.cerebras.ai", "api.moonshot.ai", "api.z.ai"}
TAILNET = ipaddress.ip_network("100.64.0.0/10")


@lru_cache(maxsize=1)
def tls():
    """One TLS setup for the engine's own short questions to servers: reading the certificates anew
    for each of them took longer than the question."""
    import httpx
    return httpx.create_ssl_context()


def hostname(url) -> str:
    try:
        return (urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""


def has_version(url) -> bool:
    try:
        return bool(VERSION.search(urlsplit(str(url or "").strip()).path))
    except ValueError:
        return False


def api_base(url) -> str:
    """The address requests go under: as given when it names a version, else with /v1 added."""
    base = str(url or "").strip().rstrip("/")
    return base if has_version(base) else base + "/v1"


def is_cloud(url) -> bool:
    return hostname(url) in CLOUDS


def is_loopback(url) -> bool:
    name = hostname(url)
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def same_server(first, second) -> bool:
    """Two addresses of one server: the same scheme, host and port, or both on this computer (a local
    server changes its port, not its owner)."""
    def origin(value):
        try:
            parts = urlsplit(str(value or "").strip())
            return parts.scheme.lower(), (parts.hostname or "").lower(), parts.port or {"http": 80, "https": 443}.get(parts.scheme.lower())
        except ValueError:
            return "", "", None
    one = origin(first)
    return bool(one[1]) and one == origin(second) or (is_loopback(first) and is_loopback(second))


def is_local(url) -> bool:
    """This computer or the network around it: a model server there is one the user runs."""
    name = hostname(url)
    if not name or "." not in name and ":" not in name or name.endswith((".local", ".lan", ".localhost", ".internal", ".home.arpa")):
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local or (address.version == 4 and address in TAILNET)
