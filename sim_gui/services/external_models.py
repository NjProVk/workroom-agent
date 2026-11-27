"""Other models the agent may hand a task to: a model on another server or API.

A profile names one model: where it is, which server dialect it speaks, how hard it should
think and what it may use. Keys are kept apart from the profile, like the main API key, so
they never reach the page or the saved chats.
"""
from __future__ import annotations

import hashlib
import re
import time
import uuid

PROVIDERS = {"auto", "openai", "openrouter", "strata", "llamacpp", "ollama"}
REASONING = {"default", "off", "low", "medium", "high"}
# none: answers from what it is told; read: may read and search the project; tools: the
# chat's own tools and permission rules; all: the same plus MCP servers.
ACCESS = {"none", "read", "tools", "all"}
FIELDS = {"id": 64, "name": 80, "host": 400, "model": 200, "description": 1200}
MAX_PROFILES = 12


def clean(profiles, previous=()):
    """Validated profiles for settings.json. A typed key replaces the stored one; an empty
    field keeps it; clear_key forgets it."""
    from .secrets import forget_key, protect
    from urllib.parse import urlparse

    if not isinstance(profiles, list) or len(profiles) > MAX_PROFILES:
        raise ValueError(f"Other models: at most {MAX_PROFILES} entries")
    stored = {row.get("id"): row for row in previous if isinstance(row, dict)}
    result, names = [], set()
    for row in profiles:
        if not isinstance(row, dict):
            raise ValueError("Other models: invalid entry")
        item = {key: str(row.get(key) or "").strip()[:limit] for key, limit in FIELDS.items()}
        item["id"] = item["id"] if re.fullmatch(r"[a-z0-9-]{4,64}", item["id"]) else uuid.uuid4().hex[:12]
        if not item["name"] or not item["host"] or not item["model"]:
            raise ValueError("Other models: each needs a name, an address and a model")
        if item["name"].lower() in names:
            raise ValueError(f"Other models: the name {item['name']!r} is used twice")
        names.add(item["name"].lower())
        parsed = urlparse(item["host"])
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError(f"{item['name']}: enter an HTTP(S) address without embedded credentials")
        for key, choices, default in (("api_provider", PROVIDERS, "auto"), ("reasoning", REASONING, "default"),
                                      ("access", ACCESS, "none")):
            value = str(row.get(key) or default)
            if value not in choices:
                raise ValueError(f"{item['name']}: invalid {key}")
            item[key] = value
        old = stored.get(item["id"], {})
        protected = old.get("protected_key", "")
        if row.get("clear_key"):
            forget_key(protected)
            protected = ""
        if str(row.get("api_key") or "").strip():
            protected = protect(str(row["api_key"]).strip())
        if protected:
            item["protected_key"] = protected
        result.append(item)
    for identifier, old in stored.items():
        if old.get("protected_key") and not any(row["id"] == identifier for row in result):
            forget_key(old["protected_key"])
    return result


def public(profiles):
    """What the page may see: everything but the key."""
    return [{**{k: v for k, v in row.items() if k != "protected_key"}, "has_key": bool(row.get("protected_key"))}
            for row in profiles or []]


def for_worker(profiles):
    """The engine gets the profiles without keys; a key change still restarts it."""
    return [{**{k: v for k, v in row.items() if k != "protected_key"},
             "key_tag": hashlib.sha256(row["protected_key"].encode()).hexdigest()[:10] if row.get("protected_key") else ""}
            for row in profiles or []]


def keys(profiles):
    from .secrets import unprotect
    return {row["id"]: unprotect(row["protected_key"]) for row in profiles or [] if row.get("protected_key")}


def chat_base(host):
    """The OpenAI-compatible base address: Ollama and llama.cpp both serve one under /v1."""
    base = str(host or "").rstrip("/")
    for suffix in ("/chat/completions", "/completions"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return base if re.search(r"/v\d+$", base) else base + "/v1"


def provider_of(profile, api_key="", probe=True):
    chosen = profile.get("api_provider") or "auto"
    if chosen != "auto":
        return chosen
    host = str(profile.get("host") or "").lower()
    if "openrouter.ai" in host:
        return "openrouter"
    if ":11434" in host or "ollama" in host:
        return "ollama"
    if probe:
        from sim_gui.engine.turn_support import detect_provider
        if detect_provider(chat_base(profile.get("host")), api_key) == "strata":
            return "strata"
    return "openai"


def extra_body(provider, reasoning):
    """Each server switches thinking in its own words; "default" sends nothing."""
    if reasoning == "default":
        return {"usage": {"include": True}} if provider == "openrouter" else {}
    on = reasoning != "off"
    if provider == "strata":
        return {"reasoning_effort": reasoning if on else "none"}
    if provider == "openrouter":
        return {"usage": {"include": True}, "reasoning": {"effort": reasoning} if on else {"enabled": False}}
    if provider == "llamacpp":
        return {"chat_template_kwargs": {"enable_thinking": on}}
    if provider == "ollama":
        return {"reasoning_effort": reasoning if on else "none"}
    return {"reasoning_effort": reasoning} if on else {}


def test(profile, api_key="", timeout=90):
    """One tiny request, with thinking off when the server allows it, plus the model list."""
    import httpx

    base = chat_base(profile.get("host"))
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    started = time.monotonic()
    models = []
    try:
        listing = httpx.get(base + "/models", headers=headers, timeout=6)
        if listing.status_code == 200:
            models = [str(row.get("id")) for row in listing.json().get("data", []) if isinstance(row, dict) and row.get("id")][:300]
    except Exception:
        pass
    provider = provider_of(profile, api_key)
    model = str(profile.get("model") or "").strip() or (models[0] if len(models) == 1 else "")
    if not model:
        return {"ok": False, "error": "Choose a model", "models": models, "provider": provider}
    body = {"model": model, "stream": False, "max_tokens": 32,
            "messages": [{"role": "user", "content": "Reply with the single word OK."}],
            **extra_body(provider, "off" if provider in {"strata", "llamacpp", "openrouter"} else "default")}
    try:
        response = httpx.post(base + "/chat/completions", json=body, headers=headers, timeout=timeout)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:400], "models": models, "provider": provider}
    if response.status_code != 200:
        return {"ok": False, "error": f"HTTP {response.status_code}: {response.text[:300]}", "models": models, "provider": provider}
    try:
        data = response.json()
        message = (data.get("choices") or [{}])[0].get("message") or {}
        reply = str(message.get("content") or message.get("reasoning_content") or "").strip()
    except (ValueError, AttributeError, IndexError):
        return {"ok": False, "error": "The server's answer is not OpenAI-compatible JSON", "models": models, "provider": provider}
    return {"ok": True, "reply": reply[:200], "seconds": round(time.monotonic() - started, 1),
            "model": data.get("model") or model, "models": models, "provider": provider}
