"""Whether a model takes pictures, as its server tells: asked before a picture is sent, so that a model that cannot see
is not given one. True, False, or None when nobody says; then the picture goes and the server's own refusal tells
(refused)."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from agent_sim.core import claude, hosts

from . import app_requests, providers

AGE = 600  # a model may be started anew with its vision part, under the same name
known: dict[tuple[str, str], tuple[float, bool]] = {}


def sees(host: str, model: str, key: str = "", timeout: float = 3.0) -> bool | None:
    host = host or "http://localhost:11434"
    if claude.is_anthropic(host):
        return True
    at, answer = known.get((host, model), (0, None))
    if time.time() - at < AGE:
        return answer
    answer = _asked(host, model, key, timeout)
    if answer is not None:
        known[host, model] = (time.time(), answer)
    return answer


def refused(host: str, model: str):
    known[host or "http://localhost:11434", model] = (time.time(), False)


def _asked(host, model, key, timeout) -> bool | None:
    if providers.same_origin(host, providers.OPENROUTER):
        return providers.takes_pictures(model)
    if not hosts.is_local(host):
        return None
    root = hosts.api_base(host).removesuffix("/v1")
    for ask in (_llama, _ollama, _lm_studio):
        try:
            answer = ask(root, model, key, timeout)
        except urllib.error.HTTPError:
            continue  # another kind of server
        except (OSError, ValueError, AttributeError, TypeError):
            return None  # it does not answer, or not as a model server does
        if answer is not None:
            return answer
    return None


def _json(address, key, timeout, body=None):
    headers = {"Accept": "application/json", "User-Agent": "WorkroomAgent", **({"Authorization": "Bearer " + key} if key else {})}
    data = None if body is None else json.dumps(body).encode()
    app_requests.told(address)
    with providers.KEYED.open(urllib.request.Request(address, data, {**headers, **({"Content-Type": "application/json"} if data else {})}),
                              timeout=timeout) as answer:
        return json.loads(answer.read(4_000_000))


def _llama(root, _model, key, timeout):
    """llama.cpp: what the one model it runs was started with."""
    vision = (_json(root + "/props", key, timeout).get("modalities") or {}).get("vision")
    return vision if isinstance(vision, bool) else None


def _ollama(root, model, key, timeout):
    can = _json(root + "/api/show", key, timeout, {"model": model}).get("capabilities")
    return "vision" in can if isinstance(can, list) else None


def _lm_studio(root, model, key, timeout):
    kind = next((row.get("type") for row in _json(root + "/api/v0/models", key, timeout).get("data") or [] if row.get("id") == model), None)
    return {"vlm": True, "llm": False}.get(kind)
