"""Model servers the first-run setup knows: local ones it looks for, and clouds that need a key.

Each speaks the OpenAI chat API at its `url` (the engine adds /v1 when an address lacks it, so every
address here ends with it). The setup looks for the local ones on their usual ports and asks each one
it finds for its models; a cloud's key is checked the same way, by listing its models, before it is
saved. The key travels from the page to Python only, as the Settings window's key field does.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from agent_sim.core import claude, hosts

from sim_gui.services import app_requests, container

# provider: the engine's own name for how to talk to it ("auto" is a plain OpenAI-compatible API).
PRESETS = [
    {"id": "llamacpp", "name": "llama.cpp", "url": "http://127.0.0.1:8080/v1", "provider": "llamacpp", "local": True,
     "site": "https://github.com/ggml-org/llama.cpp"},
    # Strata answers on llama.cpp's address: its /health tells the two apart (detect_local).
    {"id": "strata", "name": "Strata", "url": "http://127.0.0.1:8080/v1", "provider": "strata", "local": True},
    {"id": "ollama", "name": "Ollama", "url": "http://127.0.0.1:11434/v1", "provider": "ollama", "local": True,
     "site": "https://ollama.com"},
    {"id": "lmstudio", "name": "LM Studio", "url": "http://127.0.0.1:1234/v1", "provider": "auto", "local": True,
     "site": "https://lmstudio.ai"},
    {"id": "vllm", "name": "vLLM", "url": "http://127.0.0.1:8000/v1", "provider": "auto", "local": True,
     "site": "https://docs.vllm.ai"},
    {"id": "jan", "name": "Jan", "url": "http://127.0.0.1:1337/v1", "provider": "auto", "local": True,
     "site": "https://jan.ai"},
    {"id": "openrouter", "name": "OpenRouter", "url": "https://openrouter.ai/api/v1", "provider": "openrouter",
     "keys": "https://openrouter.ai/keys"},
    {"id": "anthropic", "name": "Anthropic (Claude)", "url": "https://api.anthropic.com/v1", "provider": "anthropic",
     "keys": "https://platform.claude.com/settings/keys"},
    {"id": "openai", "name": "OpenAI", "url": "https://api.openai.com/v1", "provider": "auto",
     "keys": "https://platform.openai.com/api-keys"},
    {"id": "deepseek", "name": "DeepSeek", "url": "https://api.deepseek.com/v1", "provider": "auto",
     "keys": "https://platform.deepseek.com/api_keys"},
    {"id": "groq", "name": "Groq", "url": "https://api.groq.com/openai/v1", "provider": "auto",
     "keys": "https://console.groq.com/keys"},
    {"id": "mistral", "name": "Mistral", "url": "https://api.mistral.ai/v1", "provider": "auto",
     "keys": "https://console.mistral.ai/api-keys"},
    {"id": "together", "name": "Together AI", "url": "https://api.together.xyz/v1", "provider": "auto",
     "keys": "https://api.together.ai/settings/api-keys"},
    {"id": "fireworks", "name": "Fireworks", "url": "https://api.fireworks.ai/inference/v1", "provider": "auto",
     "keys": "https://fireworks.ai/account/api-keys"},
    {"id": "xai", "name": "xAI", "url": "https://api.x.ai/v1", "provider": "auto", "keys": "https://console.x.ai"},
]
PROVIDERS = {"auto", "openai", "llamacpp", "ollama", "openrouter", "strata", "anthropic"}


def models_url(url: str) -> str:
    return hosts.api_base(url) + "/models"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A request that carries a key goes nowhere else: urllib would send the key on to wherever a
    redirect points, another host included."""

    def redirect_request(self, *args, **kwargs):
        return None


KEYED = urllib.request.build_opener(_NoRedirect)


def same_origin(first, second) -> bool:
    """Whether two addresses name the same server (scheme, host and port): a key stored for one is
    only ever sent to it."""
    from urllib.parse import urlsplit

    def origin(value):
        parts = urlsplit(str(value or "").strip())
        try:
            port = parts.port or {"http": 80, "https": 443}.get(parts.scheme.lower())
        except ValueError:
            port = None
        return parts.scheme.lower(), (parts.hostname or "").lower(), port
    one = origin(first)
    return bool(one[1]) and one == origin(second)


def list_models(url: str, key: str = "", timeout: float = 8.0) -> dict:
    """The server's models, or why it did not answer. The key never goes into the error."""
    if not str(url).startswith(("http://", "https://")):
        return {"ok": False, "models": [], "error": "Enter an http:// or https:// address"}
    headers = {"Accept": "application/json", "User-Agent": "WorkroomAgent"}
    if claude.is_anthropic(url):
        headers.update(claude.model_headers(key))
    elif key:
        headers["Authorization"] = "Bearer " + key
    try:
        app_requests.told(models_url(url))
        with KEYED.open(urllib.request.Request(models_url(url), headers=headers), timeout=timeout) as answer:
            data = json.loads(answer.read(4_000_000))
    except urllib.error.HTTPError as exc:
        reason = {401: "the key was refused", 403: "the key may not list models"}.get(exc.code, f"HTTP {exc.code}")
        return {"ok": False, "models": [], "error": reason, "status": exc.code}
    except (OSError, ValueError) as exc:
        return {"ok": False, "models": [], "error": str(getattr(exc, "reason", exc))[:200]}
    rows = data.get("data", data.get("models", [])) if isinstance(data, dict) else []
    models = sorted({str(row.get("id") or row.get("name") or row.get("model")) for row in rows if isinstance(row, dict)} - {"None"})
    return {"ok": True, "models": models}


OPENROUTER = "https://openrouter.ai/api/v1"
# author/model, with a variant after a colon (":free"), as OpenRouter names its models.
OPENROUTER_MODEL = re.compile(r"[A-Za-z0-9][\w.-]{0,80}/[\w.:-]{1,120}")


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # NaN stays out


def _per_million(pricing: dict) -> dict:
    """Prices per million tokens: in, out, read from the cache, written to it (None: not charged
    apart), and the steps at which a longer request costs more ("from": its length in tokens)."""
    def prices(row):
        values = ((name, _number(row.get(part))) for name, part in (
            ("prompt", "prompt"), ("completion", "completion"), ("cache_read", "input_cache_read"), ("cache_write", "input_cache_write")))
        return {name: None if value is None else round(value * 1_000_000, 4) for name, value in values}
    steps = [{"from": int(_number(row.get("min_prompt_tokens"))), **prices(row)} for row in pricing.get("overrides") or []
             if isinstance(row, dict) and _number(row.get("min_prompt_tokens"))]
    return {**prices(pricing), **({"steps": steps} if steps else {})}


def openrouter_endpoints(model: str, key: str = "", timeout: float = 10.0) -> dict:
    """The companies OpenRouter routes one model to, for Settings -> Model: each one's tag (what the
    request's provider.order and provider.only take), name, quantization, context, price per million
    tokens in and out (and read from or written to its cache), uptime, and with a key its speed and latency. error: "model" (not an OpenRouter
    model name), "unknown" (OpenRouter has no such model), "network" (with detail). The key goes to
    OpenRouter only, never into the answer."""
    model = str(model or "").strip()
    if not OPENROUTER_MODEL.fullmatch(model):
        return {"ok": False, "endpoints": [], "error": "model"}
    headers = {"Accept": "application/json", "User-Agent": "WorkroomAgent"}
    if key:
        headers["Authorization"] = "Bearer " + key
    url = f"{OPENROUTER}/models/{urllib.parse.quote(model, safe='/:._-')}/endpoints"
    try:
        app_requests.told(url)
        with KEYED.open(urllib.request.Request(url, headers=headers), timeout=timeout) as answer:
            data = json.loads(answer.read(4_000_000))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"ok": False, "endpoints": [], "error": "unknown"}
        return {"ok": False, "endpoints": [], "error": "network", "detail": f"HTTP {exc.code}"}
    except (OSError, ValueError) as exc:
        return {"ok": False, "endpoints": [], "error": "network", "detail": str(getattr(exc, "reason", exc))[:200]}
    body = data.get("data") if isinstance(data, dict) else None
    rows = body.get("endpoints") if isinstance(body, dict) else None
    endpoints = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not str(row.get("tag") or "").strip():
            continue
        pricing = row.get("pricing") if isinstance(row.get("pricing"), dict) else {}
        speed = row.get("throughput_last_30m") if isinstance(row.get("throughput_last_30m"), dict) else {}
        delay = row.get("latency_last_30m") if isinstance(row.get("latency_last_30m"), dict) else {}
        first = _number(delay.get("p50"))  # milliseconds to the first token
        parameters, off = row.get("supported_parameters"), _number(pricing.get("discount")) or 0  # the prices are with it already
        endpoints.append({
            "tag": str(row["tag"]).strip(), "name": str(row.get("provider_name") or "")[:80],
            "quantization": str(row.get("quantization") or "")[:20],
            "context": int(_number(row.get("context_length")) or 0),
            **_per_million(pricing),
            "uptime": _number(row.get("uptime_last_30m")), "throughput": _number(speed.get("p50")),
            "latency": None if first is None else first / 1000,
            "tools": "tools" in parameters if isinstance(parameters, list) else None,
            **({"discount": round(off * 100)} if 0.005 <= off < 1 else {})})
    # Its own name for the model, whatever it was asked for by.
    return {"ok": True, "id": str(body.get("id") or model) if isinstance(body, dict) else model, "endpoints": endpoints}


MODELS_AGE = 6 * 3600  # how long OpenRouter's list of models serves, in seconds
_models: dict = {"at": 0.0, "rows": []}


def _plain(name: str) -> str:
    """A model's name without what servers write differently: "claude-opus-5-5-20260401",
    "anthropic/claude-opus-5.5:beta" and "Claude-Opus-5.5" are one."""
    name = str(name or "").lower().replace("\\", "/").rsplit("/", 1)[-1].split(":")[0]
    name = re.sub(r"\.gguf$", "", name)
    name = re.sub(r"[-_@]20\d\d-?\d\d-?\d\d$", "", name)
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")


def _public_models(timeout: float = 12.0) -> dict | None:
    """OpenRouter's public list of models into _models, asked for once in a while; what went wrong, if it did."""
    import time

    if not _models["rows"] or time.time() - _models["at"] > MODELS_AGE:
        request = urllib.request.Request(OPENROUTER + "/models", headers={"Accept": "application/json", "User-Agent": "WorkroomAgent"})
        try:
            app_requests.told(request.full_url)
            with KEYED.open(request, timeout=timeout) as answer:
                data = json.loads(answer.read(20_000_000))
        except (OSError, ValueError) as exc:
            return {"ok": False, "error": "network", "detail": str(getattr(exc, "reason", exc))[:200]}
        _models.update(at=time.time(), rows=[row for row in data.get("data") or [] if isinstance(row, dict) and row.get("id")])
    return None


def model_names() -> dict:
    """The models there are public prices for, to pick one from."""
    return _public_models() or {"ok": True, "models": [{"id": row["id"], "name": str(row.get("name") or row["id"])[:120]} for row in _models["rows"]]}


def model_price(model: str) -> dict:
    """A model's prices per million tokens by OpenRouter's public list, which has the makers' own
    prices for their models: {"ok", "id", "name", "context", and those of _per_million}. Only the
    list is asked for; the model looked for is not told to anyone."""
    failed = _public_models()
    if failed:
        return failed
    wanted = _plain(model)
    rows = [row for row in _models["rows"] if wanted and _plain(row["id"]) == wanted]
    if not rows:
        # A local file's name says more than the model's ("qwen4-35b-a3b-ud-q6_k_xl"): the longest
        # listed name it begins with.
        near = [row for row in _models["rows"] if len(_plain(row["id"])) >= 6 and wanted.startswith(_plain(row["id"]) + "-")]
        longest = max((len(_plain(row["id"])) for row in near), default=0)
        rows = [row for row in near if len(_plain(row["id"])) == longest]
    if not rows:
        return {"ok": False, "error": "unknown"}
    # The same model may be listed free (with limits) and paid: the price is the paid one's.
    paid = [row for row in rows if _number((row.get("pricing") or {}).get("prompt"))] or rows
    return {"ok": True, "id": paid[0]["id"], "name": str(paid[0].get("name") or "")[:120], "context": int(_number(paid[0].get("context_length")) or 0),
            **_per_million(paid[0].get("pricing") or {})}


def takes_pictures(model: str) -> bool | None:
    """Whether a model of OpenRouter's takes pictures, by the same list; None when it does not say."""
    _public_models()
    row = next((row for row in _models["rows"] if str(row["id"]).split(":")[0] == str(model).split(":")[0]), {})
    kinds = (row.get("architecture") or {}).get("input_modalities")
    return "image" in kinds if isinstance(kinds, list) else None


def detect_provider(url: str, timeout: float = 1.5) -> str:
    """"strata" when the server's /health names Strata (it shares llama.cpp's address and /v1
    path, so the address cannot tell them apart), or, at the Strata app's own address, where
    /health is its page, when the list of models names Strata as the owner; else "". The engine
    asks the same way."""
    root = str(url or "").strip().rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root

    def ask(address):
        try:
            request = urllib.request.Request(address, headers={"Accept": "application/json", "User-Agent": "WorkroomAgent"})
            app_requests.told(request.full_url)
            with KEYED.open(request, timeout=timeout) as answer:
                return json.loads(answer.read(1_000_000))
        except (OSError, ValueError):
            return None

    data = ask(root + "/health")
    if isinstance(data, dict) and str(data.get("service", "")).lower() == "strata":
        return "strata"
    rows = (ask(models_url(url)) or {}).get("data") if root.startswith(("http://", "https://")) else None
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    return "strata" if rows and all(str(row.get("owned_by", "")).lower() == "strata" for row in rows) else ""


if container.own_network():  # the model servers are around the container, and not in it
    PRESETS = [{**row, "url": container.outward(row["url"])} if row.get("local") else row for row in PRESETS]


def detect_local(timeout: float = 1.5) -> list[dict]:
    """The local servers that answer on their usual ports, with their models, all asked at once.
    Where two presets share an address (llama.cpp and Strata), the server's /health says which."""
    local = [row for row in PRESETS if row.get("local")]
    urls = list(dict.fromkeys(row["url"] for row in local))
    with ThreadPoolExecutor(max_workers=len(urls)) as pool:
        answers = dict(zip(urls, pool.map(lambda url: list_models(url, timeout=timeout), urls)))
        shared = [url for url in urls if answers[url]["ok"] and sum(row["url"] == url for row in local) > 1]
        strata = dict(zip(shared, pool.map(lambda url: detect_provider(url, timeout=timeout) == "strata", shared)))
    found = []
    for row in local:
        if not answers[row["url"]]["ok"]:
            continue
        if row["url"] in strata and (row["provider"] == "strata") != strata[row["url"]]:
            continue
        found.append({**row, "models": answers[row["url"]]["models"]})
    return found
