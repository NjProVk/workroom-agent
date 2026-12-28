"""Fetch live model metadata from llama-server / OpenAI-compatible /v1/models."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from . import claude, hosts


@dataclass
class ModelInfo:
    """Display + context limits for the active LLM."""

    model_id: str = ""
    display_name: str = "unknown"
    n_ctx: int = 0
    n_params: int = 0
    raw: dict[str, Any] = field(default_factory=dict)
    # What is wrong with the server already, by core/refusals.py: offline, key, access, model; "" when nothing is known to be.
    problem: str = ""
    # Where n_ctx came from: "list" (the model list names the context), "train" (only the training
    # maximum there), "server" (the server's own /props, /slots or /models/<id>), "" (unknown).
    ctx_source: str = ""

    @property
    def ctx_limit(self) -> int:
        return int(self.n_ctx or 0)


def _models_url(base_url: str) -> str:
    return hosts.api_base(base_url) + "/models"


def _short_name(model_id: str) -> str:
    if not model_id:
        return "unknown"
    name = Path(str(model_id).replace("\\", "/")).name
    name = re.sub(r"\.(gguf|bin|safetensors)$", "", name, flags=re.IGNORECASE)
    return name or str(model_id)


def _pick_entry(payload: dict[str, Any], preferred_id: str | None) -> dict[str, Any]:
    models = payload.get("models") or []
    data = payload.get("data") or []
    preferred = (preferred_id or "").strip()

    # Prefer OpenAI-style data[] (has meta.n_ctx on llama.cpp)
    candidates: list[dict[str, Any]] = []
    if isinstance(data, list):
        candidates.extend(x for x in data if isinstance(x, dict))
    if isinstance(models, list):
        candidates.extend(x for x in models if isinstance(x, dict))

    if not candidates:
        return {}

    if preferred and preferred.lower() not in ("default", ""):
        for item in candidates:
            mid = str(item.get("id") or item.get("model") or item.get("name") or "")
            if mid == preferred or preferred in mid or _short_name(mid) == preferred:
                return item

    return candidates[0]


def parse_model_info(payload: dict[str, Any], preferred_id: str | None = None) -> ModelInfo:
    entry = _pick_entry(payload, preferred_id)
    if not entry:
        return ModelInfo()

    model_id = str(entry.get("id") or entry.get("model") or entry.get("name") or "")
    meta = entry.get("meta") if isinstance(entry.get("meta"), dict) else {}
    details = entry.get("details") if isinstance(entry.get("details"), dict) else {}

    n_ctx, n_ctx_key = 0, ""
    for key in ("n_ctx", "n_ctx_train", "context_length", "max_model_len", "max_input_tokens"):
        val = meta.get(key) if key in meta else entry.get(key)
        if val is None and key in details:
            val = details.get(key)
        try:
            if val is not None and int(val) > 0:
                n_ctx, n_ctx_key = int(val), key
                if key == "n_ctx":
                    break
        except (TypeError, ValueError):
            continue

    n_params = 0
    try:
        n_params = int(meta.get("n_params") or 0)
    except (TypeError, ValueError):
        n_params = 0

    return ModelInfo(
        model_id=model_id,
        display_name=_short_name(model_id),
        n_ctx=n_ctx,
        n_params=n_params,
        raw=entry,
        ctx_source="list" if n_ctx_key in {"context_length", "max_model_len", "max_input_tokens"}
        else ("train" if n_ctx else ""),
    )


def _problem(error: Exception, host: str) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return {401: "key", 403: "access"}.get(error.response.status_code, "")
    # A server on this computer that is not there: Windows says so by its silence. A far one may only be slow.
    silent = isinstance(error, httpx.ConnectTimeout) and hosts.is_local(host)
    return "offline" if isinstance(error, httpx.ConnectError) or silent else ""


def _is_missing(payload: dict[str, Any], preferred: str) -> bool:
    """Ollama lists every model it has. Other servers answer to any name with the one they hold, or list only some."""
    names = [str(row.get("id") or row.get("name") or "") for row in payload.get("data") or payload.get("models") or [] if isinstance(row, dict)]
    if not preferred or any(name == preferred or name.startswith(preferred + ":") for name in names):
        return False
    from agent_sim.core.config import get_api_provider
    return get_api_provider() == "ollama"


_ahead: dict[str, ModelInfo] = {}


def fetch_ahead(preferred_id: str | None) -> None:
    """Ask the server about the model before the model is made, while something else is waited for:
    the first fetch_model_info for it takes this answer."""
    from agent_sim.core.config import get_settings

    preferred = preferred_id or get_settings().model
    _ahead[str(preferred or "")] = fetch_model_info(preferred_id=preferred)


def fetch_model_info(
    base_url: str | None = None,
    preferred_id: str | None = None,
    timeout: float | None = None,
) -> ModelInfo:
    """Sync fetch of /v1/models. Safe to call at startup / stats time."""
    from agent_sim.core.config import get_settings, llm_base_url

    settings = get_settings()
    if base_url is None and timeout is None:
        known = _ahead.pop(str(preferred_id if preferred_id is not None else settings.model or ""), None)
        if known is not None:
            return known
    host = (base_url or llm_base_url() or "").strip()
    timeout = max(0.1, settings.model_info_timeout if timeout is None else timeout)
    preferred = preferred_id if preferred_id is not None else settings.model
    if not host:
        return ModelInfo(display_name=str(preferred or "unknown"))

    url = _models_url(host)
    headers: dict[str, str] = {}
    api_key = (settings.api_key or "").strip()
    if claude.is_anthropic(host):
        headers = claude.model_headers(api_key)
    elif api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        with httpx.Client(timeout=timeout, verify=hosts.tls()) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            payload = resp.json()
            if not isinstance(payload, dict):
                return ModelInfo(display_name=_short_name(str(preferred or "")))
            info = parse_model_info(payload, preferred)
            if _is_missing(payload, str(preferred or "")):
                info.problem, info.display_name = "model", str(preferred)
            if not info.display_name or info.display_name == "unknown":
                info.display_name = _short_name(str(preferred or info.model_id))
            if getattr(settings, "context_auto", True) and info.ctx_source != "list":
                # /v1/models of llama.cpp and Strata has only the training maximum; the context the
                # server really runs with (its -c) is in /props and /slots. A list that names the
                # context itself (OpenRouter, Anthropic, OpenAI-style APIs) needs no second look.
                from agent_sim.core.server_probe import detect_context
                detected = detect_context(host, api_key, str(preferred or info.model_id or ""), timeout)
                if detected:
                    info.n_ctx, info.ctx_source = detected, "server"
            return info
    except Exception as error:
        return ModelInfo(
            model_id=str(preferred or ""),
            display_name=_short_name(str(preferred or "unknown")),
            problem=_problem(error, host),
        )


@lru_cache(maxsize=4)
def fetch_model_info_cached(base_url: str, preferred_id: str) -> ModelInfo:
    return fetch_model_info(base_url=base_url, preferred_id=preferred_id or None)


def invalidate_model_info_cache() -> None:
    fetch_model_info_cached.cache_clear()


def host_label(base_url: str | None = None) -> str:
    from agent_sim.core.config import get_settings

    host = (base_url or get_settings().ollama_host or "").strip()
    parsed = urlparse(host if "://" in host else f"http://{host}")
    return parsed.netloc or host or "local"
