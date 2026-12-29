"""Other models the agent may hand a task to: a model on another server or API.

A profile names one model: where it is, which server dialect it speaks, how hard it should
think and what it may use. Keys are kept apart from the profile, like the main API key, so
they never reach the page or the saved chats.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid

from agent_sim.core import claude, hosts, refused_fields
from . import providers
from .wrong import Wrong

PROVIDERS = providers.PROVIDERS
REASONING = {"default", "off", "low", "medium", "high"}
# OpenRouter: how it picks the company that serves the model (Settings -> Model has the same).
SORTS = {"", "throughput", "price", "latency"}
TAG = re.compile(r"[a-z0-9][a-z0-9._/-]{0,80}")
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
        raise Wrong(f"Other models: at most {MAX_PROFILES} entries", "wrongTooMany", tab="external", most=MAX_PROFILES)
    stored = {row.get("id"): row for row in previous if isinstance(row, dict)}
    result, names = [], set()
    for number, row in enumerate(profiles):
        if not isinstance(row, dict):
            raise ValueError("Other models: invalid entry")
        item = {key: str(row.get(key) or "").strip()[:limit] for key, limit in FIELDS.items()}
        item["id"] = item["id"] if re.fullmatch(r"[a-z0-9-]{4,64}", item["id"]) else uuid.uuid4().hex[:12]
        place = {"tab": "external", "row": number}
        for field, key in (("name", "wrongNoName"), ("host", "wrongNoAddress"), ("model", "wrongNoModel")):
            if not item[field]:
                raise Wrong("Other models: each needs a name, an address and a model", key, **place, field=field)
        if item["name"].lower() in names:
            raise Wrong(f"Other models: the name {item['name']!r} is used twice", "wrongNameTwice", **place, field="name", name=item["name"])
        names.add(item["name"].lower())
        parsed = urlparse(item["host"])
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            raise Wrong(f"{item['name']}: enter an HTTP(S) address without embedded credentials", "wrongAddress", **place, field="host")
        for key, choices, default in (("api_provider", PROVIDERS, "auto"), ("reasoning", REASONING, "default"),
                                      ("access", ACCESS, "none")):
            value = str(row.get(key) or default)
            if value not in choices:
                raise ValueError(f"{item['name']}: invalid {key}")
            item[key] = value
        order = []
        for tag in row.get("openrouter_order") if isinstance(row.get("openrouter_order"), list) else []:
            tag = str(tag).strip().lower()
            if tag and TAG.fullmatch(tag) and tag not in order:
                order.append(tag)
        item["openrouter_order"] = order[:30]
        sort = str(row.get("openrouter_sort") or "")
        item["openrouter_sort"] = sort if sort in SORTS else ""
        fallbacks = row.get("openrouter_fallbacks", True)
        item["openrouter_fallbacks"] = True if fallbacks is None else bool(fallbacks)
        item["openrouter_zdr"] = bool(row.get("openrouter_zdr"))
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
    return hosts.api_base(base)


def as_chat_model(profile):
    """One of these models as a chat's own (the fallback, a scheme's block): its server, its name and,
    for OpenRouter, the companies chosen for it, not those of Settings -> Model."""
    provider = profile.get("api_provider") or "auto"
    return {"ollama_host": profile.get("host") or "", "model": profile.get("model") or "",
            "api_provider": provider if provider in PROVIDERS else "auto",
            "openrouter_order": list(profile.get("openrouter_order") or []),
            "openrouter_sort": str(profile.get("openrouter_sort") or ""),
            "openrouter_fallbacks": profile.get("openrouter_fallbacks") is not False,
            "openrouter_zdr": bool(profile.get("openrouter_zdr"))}


def provider_of(profile, api_key="", probe=True):
    chosen = profile.get("api_provider") or "auto"
    if chosen != "auto":
        return chosen
    host = str(profile.get("host") or "").lower()
    if claude.is_anthropic(host):
        return "anthropic"
    if "openrouter.ai" in host:
        return "openrouter"
    if ":11434" in host or "ollama" in host:
        return "ollama"
    if probe:
        from sim_gui.engine.turn_support import detect_provider
        if detect_provider(chat_base(profile.get("host")), api_key) == "strata":
            return "strata"
    return "openai"


def routing_of(values, model="") -> dict:
    """What a connection says of OpenRouter's companies, for a request the app makes itself, outside of a chat's
    engine. Another model than the connection's own is served by others: of the chosen ones only the rule
    that they keep nothing goes with it, as in a chat (Bridge.chosen_options)."""
    own = not model or model == values.get("model")
    return {"openrouter_order": list(values.get("openrouter_order") or []) if own else [], "openrouter_sort": str(values.get("openrouter_sort") or ""),
            "openrouter_fallbacks": not own or values.get("openrouter_fallbacks") is not False, "openrouter_zdr": bool(values.get("openrouter_zdr"))}


def openrouter_routing(profile):
    """The request's `provider` object for OpenRouter, or {} for its own choice: the companies to
    try first (in that order), only those when fallbacks are off, how to sort the rest, and whether
    only those are asked that keep nothing."""
    provider = {}
    order = [str(tag).strip() for tag in (profile.get("openrouter_order") or []) if str(tag).strip()]
    if order:
        provider["order"] = order
        if profile.get("openrouter_fallbacks", True) is False:
            provider["allow_fallbacks"] = False
    sort = str(profile.get("openrouter_sort") or "")
    if sort in ("throughput", "price", "latency"):
        provider["sort"] = sort
    if profile.get("openrouter_zdr"):
        provider["zdr"] = True
    return provider


def extra_body(provider, reasoning, routing=None):
    """Each server switches thinking in its own words; "default" sends nothing."""
    if provider == "anthropic":
        return claude.no_thinking() if reasoning == "off" else claude.thinking(reasoning)
    if provider == "openrouter":
        body = {"usage": {"include": True}}
        if reasoning != "default":
            body["reasoning"] = {"effort": reasoning} if reasoning != "off" else {"enabled": False}
        if routing:
            body["provider"] = routing
        return body
    if reasoning == "default":
        return {}
    on = reasoning != "off"
    if provider == "strata":
        return {"reasoning_effort": reasoning if on else "none"}
    if provider == "llamacpp":
        return {"chat_template_kwargs": {"enable_thinking": on}}
    if provider == "ollama":
        return {"reasoning_effort": reasoning if on else "none"}
    return {"reasoning_effort": reasoning} if on else {}


class Gathered:
    """An answer that came in pieces, in the form of one given at once."""

    def __init__(self, status_code, headers, text="", data=None):
        self.status_code, self.headers, self.text, self.data = status_code, headers, text, data

    def json(self):
        return json.loads(self.text) if self.data is None else self.data


def gather(httpx, url, body, headers, timeout, stop):
    """Asks for a stream and puts it together. A server, or a proxy on the way, that drops a request after a few minutes of
    silence lets it live, and the model's work ends as soon as stop() raises."""
    with httpx.stream("POST", url, json=body, headers=headers, timeout=timeout, follow_redirects=False) as response:
        if response.status_code != 200 or "text/event-stream" not in response.headers.get("content-type", ""):
            return Gathered(response.status_code, response.headers, response.read().decode("utf-8", "replace"))
        said, end, usage, model = [], None, {}, ""
        for line in response.iter_lines():
            if stop:
                stop()
            if not line.startswith("data:"):
                continue
            if line[5:].strip() == "[DONE]":
                end = end or "stop"
                break
            try:
                part = json.loads(line[5:])
            except ValueError:
                continue
            if isinstance(part, dict) and part.get("error"):
                code = part["error"].get("code") if isinstance(part["error"], dict) else None
                return Gathered(code if isinstance(code, int) and 400 <= code < 600 else 502, response.headers, json.dumps(part, ensure_ascii=False))
            usage, model = part.get("usage") or usage, part.get("model") or model
            for choice in part.get("choices") or ():
                said.append((choice.get("delta") or choice.get("message") or {}).get("content") or "")
                end = choice.get("finish_reason") or end
        if end is None:
            return Gathered(502, response.headers, "The answer broke off")
        return Gathered(200, response.headers, data={"choices": [{"message": {"content": "".join(said)}, "finish_reason": end}], "usage": usage, "model": model})


def ask(profile, api_key, body, timeout, stop=None):
    """One answer in the Chat Completions form, outside a chat's engine: Claude's own API behind
    Anthropic's address, and without the fields another server's model refuses. With "stream" in the
    body it is gathered as it comes, and stop() is asked at every piece whether anybody still waits."""
    import httpx

    url = chat_base(profile.get("host")) + "/chat/completions"
    if claude.is_anthropic(url):
        from sim_gui.engine import claude_messages
        return claude_messages.post(httpx, url, api_key, {**body, "stream": False}, timeout)
    body, refused, headers = dict(body), set(), {"Authorization": "Bearer " + api_key} if api_key else {}
    if body.get("stream"):
        body["stream_options"] = {"include_usage": True}
    while True:
        response = gather(httpx, url, body, headers, timeout, stop) if body.get("stream") else \
            httpx.post(url, json=body, headers=headers, timeout=timeout, follow_redirects=False)
        field = refused_fields.refused_field(response, body) if response.status_code in (400, 422) else None
        if field is None or field in refused:
            return response
        refused.add(field)
        refused_fields.drop(body, refused)


def test(profile, api_key="", timeout=90):
    """One tiny request, with thinking off when the server allows it, plus the model list."""
    import httpx

    base = chat_base(profile.get("host"))
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    started = time.monotonic()
    models = []
    try:
        listing_headers = claude.model_headers(api_key) if claude.is_anthropic(base) else headers
        listing = httpx.get(base + "/models", headers=listing_headers, timeout=6)
        if listing.status_code == 200:
            models = [str(row.get("id")) for row in listing.json().get("data", []) if isinstance(row, dict) and row.get("id")][:300]
    except Exception:
        pass
    provider = provider_of(profile, api_key)
    model = str(profile.get("model") or "").strip() or (models[0] if len(models) == 1 else "")
    if not model:
        return {"ok": False, "error": "Choose a model", "models": models, "provider": provider}
    # A model that always thinks spends its first tokens on that.
    body = {"model": model, "stream": False, "max_tokens": 2048 if provider in {"anthropic", "openai"} else 32,
            "messages": [{"role": "user", "content": "Reply with the single word OK."}],
            **extra_body(provider, "default" if provider in {"openai", "ollama"} else "off", openrouter_routing(profile))}
    try:
        response = ask(profile, api_key, body, timeout)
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
