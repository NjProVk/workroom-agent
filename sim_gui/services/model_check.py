"""One short question to a model, as the first start and `workroom check` put it: whether it answers, how soon, how much it holds and whether it
sees pictures. What a server says no with comes in the words of the chats (refusals.py).
"""
from __future__ import annotations

import re

from agent_sim.core import hosts

from . import external_models, model_sight, providers, refusals

UNREACHED = re.compile(r"Connect(?:ion)?(?:Error|Timeout|Refused|Reset)|connection (?:attempts )?(?:failed|refused|error)|refused|unreachable|getaddrinfo|Name or service|No route|timed? ?out", re.I)


def check(host: str, key: str = "", model: str = "", provider: str = "auto", timeout: float = 90, routing: dict | None = None) -> dict:
    """{"ok", "host", "model", "models": what the server lists, "local", "seconds", "context": 0 when nobody says, "sees": None when nobody
    says; "why": a key of the locales, "detail": the server's own words}."""
    from agent_sim.core.server_probe import detect_context
    listed = providers.list_models(external_models.chat_base(host), key)
    models = listed["models"]
    out = {"host": host, "local": hosts.is_local(host), "models": models, "model": model or (models[0] if len(models) == 1 else ""), "context": 0, "sees": None}
    if not listed["ok"] and listed.get("status") in (401, 403):
        return {**out, "ok": False, "why": "modelKeyRefused", "detail": f"HTTP {listed['status']}"}
    if not listed["ok"] and not listed.get("status"):  # nobody is there: a question would wait for as long again
        return {**out, "ok": False, "why": "consoleOffline", "detail": listed["error"]}
    if not out["model"]:
        return {**out, "ok": False, "why": "consoleNoModel", "detail": ""}
    asked = external_models.test({"host": host, "model": out["model"], "api_provider": provider, **(routing or {})}, key, timeout)
    if not asked["ok"]:
        error = str(asked.get("error") or "")
        why = refusals.key_of(re.sub(r"^HTTP (\d+): ", r"Error code: \1 - ", error)) or ("modelUnknown" if models and out["model"] not in models else "consoleOffline" if UNREACHED.search(error) else "consoleModelFailed")
        return {**out, "ok": False, "why": why, "detail": error}
    return {**out, "ok": True, "seconds": asked["seconds"], "context": detect_context(external_models.chat_base(host), key, out["model"]), "sees": model_sight.sees(host, out["model"], key)}
