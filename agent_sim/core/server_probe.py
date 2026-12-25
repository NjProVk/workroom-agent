"""What the model server says about itself: which server it is, the context it runs with, its slots.

Each function asks the server directly and returns 0 or "" when it cannot tell; none raises.
"""
from __future__ import annotations

import re
import threading
import time

from . import claude, hosts

# Names servers use for the context a model runs with; the training maximum is a last resort.
CONTEXT_KEYS = ("n_ctx", "n_ctx_slot", "ctx_size", "context_size", "context_length", "context_window",
                "loaded_context_length", "max_context_length", "max_model_len", "max_seq_len")

_provider_cache: dict[str, str] = {}
_template_cache: dict[tuple[str, str], tuple[dict, float]] = {}  # what a template does, and until when that is believed
_provider_lock = threading.Lock()


def number(*values) -> int:
    """The first value that is a positive integer, else 0."""
    for value in values:
        try:
            if value is not None and int(value) > 0:
                return int(value)
        except (TypeError, ValueError):
            continue
    return 0


def find_number(data, keys, depth=4) -> int:
    """The first positive integer under one of the keys, nearest level first."""
    level = [data]
    for _ in range(depth):
        nested = []
        for node in level:
            if isinstance(node, dict):
                found = number(*(node.get(key) for key in keys))
                if found:
                    return found
                nested.extend(value for value in node.values() if isinstance(value, (dict, list)))
            elif isinstance(node, list):
                nested.extend(value for value in node[:8] if isinstance(value, (dict, list)))
        level = nested
    return 0


def _root(base_url) -> tuple[str, str]:
    base = str(base_url or "").rstrip("/")
    return base, (base[:-3] if base.endswith("/v1") else base)


def _headers(api_key) -> dict:
    return {"Authorization": "Bearer " + api_key} if api_key and api_key != "sk-no-key-required" else {}


def detect_context(base_url, api_key="", model="", timeout=3.0) -> int:
    """The context the server actually runs with. llama.cpp and Strata report it in /props and
    /slots; their /v1/models has only the training maximum (n_ctx_train). Ollama: /api/show."""
    import httpx

    base, root = _root(base_url)
    if not base:
        return 0
    if claude.is_anthropic(base):
        from urllib.parse import quote
        if not model:
            return 0
        try:
            response = httpx.get(root + "/v1/models/" + quote(model, safe=""),
                                 headers=claude.model_headers(api_key), timeout=timeout)
            return number(response.json().get("max_input_tokens"))
        except (httpx.HTTPError, ValueError, AttributeError):
            return 0
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=_headers(api_key), verify=hosts.tls()) as client:
        def get(path, **params):
            try:
                response = client.get(root + path, params=params or None)
                return response.json() if response.status_code == 200 else None
            except Exception:
                return None

        for data in (get("/props", **({"model": model} if model else {})), get("/slots")):
            found = find_number(data, CONTEXT_KEYS) if data else 0
            if found:
                return found
        data = get(base[len(root):] + "/models") if base != root else get("/models")
        if isinstance(data, dict):
            rows = [row for row in (data.get("data") or data.get("models") or []) if isinstance(row, dict)]
            row = next((row for row in rows if model and model in str(row.get("id") or row.get("name") or "")),
                       rows[0] if rows else {})
            found = find_number(row, CONTEXT_KEYS) or find_number(row, ("n_ctx_train",))
            if found:
                return found
        if model:
            try:
                show = client.post(root + "/api/show", json={"model": model}).json()
                match = re.search(r"num_ctx\s+(\d+)", str(show.get("parameters") or ""))
                if match:
                    return int(match.group(1))
                info = show.get("model_info") or {}
                return number(*(value for key, value in info.items() if str(key).endswith(".context_length")))
            except Exception:
                pass
    return 0


def detect_slots(base_url, api_key="", timeout=3.0) -> int:
    """How many requests a llama.cpp server keeps a KV cache for at once (its -np / --parallel):
    /props reports total_slots, /slots lists them. 0 when the server says neither."""
    import httpx

    _, root = _root(base_url)
    if not root:
        return 0
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=_headers(api_key), verify=hosts.tls()) as client:
        try:
            data = client.get(root + "/props").json()
            if isinstance(data, dict) and number(data.get("total_slots")):
                return number(data.get("total_slots"))
        except Exception:
            pass
        try:
            data = client.get(root + "/slots").json()
            if isinstance(data, list) and data and all(isinstance(row, dict) and "id" in row for row in data):
                return len(data)
        except Exception:
            pass
    return 0


def _ask_template(root, api_key, model, timeout) -> dict | None:
    """None when the server did not answer."""
    import httpx

    try:
        response = httpx.get(root + "/props", params={"model": model} if model else None, headers=_headers(api_key),
                             timeout=timeout, follow_redirects=False, verify=hosts.tls())
        said = response.json() if response.status_code == 200 else {}
    except httpx.HTTPError:
        return None
    except ValueError:
        return {}
    template, caps = (said.get("chat_template"), said.get("chat_template_caps")) if isinstance(said, dict) else (None, None)
    if not isinstance(template, str) or not isinstance(caps, dict):
        return {}
    return {"field": "reasoning_content" in template, "keeps": bool(caps.get("supports_preserve_reasoning"))}


def template_facts(base_url, api_key="", model="", timeout=1.0) -> dict:
    """What a server's chat template does with reasoning (llama.cpp and Strata say it in /props): "field", it takes it beside
    the answer, as reasoning_content; "keeps", it renders that of every turn, not of the last one only. {} when the server
    does not say. Asked once for the life of the process; one that gave no answer is asked again after a minute."""
    _, root = _root(base_url)
    if not root:
        return {}
    key, now = (root, str(model or "")), time.monotonic()
    with _provider_lock:
        found, until = _template_cache.get(key, ({}, 0.0))
    if now < until:
        return found
    told = _ask_template(root, api_key, model, timeout)
    with _provider_lock:
        _template_cache[key] = (told or {}, now + 60 if told is None else float("inf"))
    return told or {}


def detect_provider(base_url, api_key="", timeout=2.0) -> str:
    """Strata shares llama.cpp's address and /v1 path, so the address alone cannot tell them
    apart; its /health names the service. The Strata app's own address answers /health with its
    page instead: there the list of models names the owner. "strata", or "" when it is not (or
    cannot be told); "llamacpp" when the list of models names llama.cpp or vLLM, which take the
    same request fields."""
    import httpx

    base, root = _root(base_url)
    if not root:
        return ""
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=_headers(api_key), verify=hosts.tls()) as client:
        try:
            data = client.get(root + "/health").json()
        except Exception:
            data = None
        if isinstance(data, dict) and str(data.get("service", "")).lower() == "strata":
            return "strata"
        try:
            data = client.get(hosts.api_base(base) + "/models").json()
        except Exception:
            return ""
    return dialect_of(data)


def dialect_of(listing) -> str:
    """The dialect a server's list of models (GET /v1/models) names as the owner of them all, or ""."""
    rows = listing.get("data") if isinstance(listing, dict) else None
    owners = {str(row.get("owned_by", "")).lower() for row in rows if isinstance(row, dict)} if isinstance(rows, list) else set()
    return {"strata": "strata", "llamacpp": "llamacpp", "vllm": "llamacpp"}.get(owners.pop(), "") if len(owners) == 1 else ""


def cached_provider(base_url, api_key="", timeout=1.0) -> str:
    """detect_provider, asked once per address for the life of the process."""
    key = str(base_url or "").rstrip("/")
    with _provider_lock:
        if key in _provider_cache:
            return _provider_cache[key]
    found = detect_provider(key, api_key, timeout)
    with _provider_lock:
        _provider_cache[key] = found
    return found


def forget_providers() -> None:
    with _provider_lock:
        _provider_cache.clear()
        _template_cache.clear()
