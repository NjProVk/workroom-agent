"""Model servers the first-run setup knows: local ones it looks for, and clouds that need a key.

Each speaks the OpenAI chat API at its `url` (the engine adds /v1 when an address lacks it, so every
address here ends with it). The setup looks for the local ones on their usual ports and asks each one
it finds for its models; a cloud's key is checked the same way, by listing its models, before it is
saved. The key travels from the page to Python only, as the Settings window's key field does.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

# provider: the engine's own name for how to talk to it ("auto" is a plain OpenAI-compatible API).
PRESETS = [
    {"id": "llamacpp", "name": "llama.cpp", "url": "http://127.0.0.1:8080/v1", "provider": "llamacpp", "local": True,
     "site": "https://github.com/ggml-org/llama.cpp"},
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
PROVIDERS = {"auto", "llamacpp", "ollama", "openrouter", "strata"}


def models_url(url: str) -> str:
    base = str(url or "").strip().rstrip("/")
    return base + ("/models" if base.endswith("/v1") else "/v1/models")


def list_models(url: str, key: str = "", timeout: float = 8.0) -> dict:
    """The server's models, or why it did not answer. The key never goes into the error."""
    if not str(url).startswith(("http://", "https://")):
        return {"ok": False, "models": [], "error": "Enter an http:// or https:// address"}
    headers = {"Accept": "application/json", "User-Agent": "WorkroomAgent"}
    if key:
        headers["Authorization"] = "Bearer " + key
    try:
        with urllib.request.urlopen(urllib.request.Request(models_url(url), headers=headers), timeout=timeout) as answer:
            data = json.loads(answer.read(4_000_000))
    except urllib.error.HTTPError as exc:
        reason = {401: "the key was refused", 403: "the key may not list models"}.get(exc.code, f"HTTP {exc.code}")
        return {"ok": False, "models": [], "error": reason, "status": exc.code}
    except (OSError, ValueError) as exc:
        return {"ok": False, "models": [], "error": str(getattr(exc, "reason", exc))[:200]}
    rows = data.get("data", data.get("models", [])) if isinstance(data, dict) else []
    models = sorted({str(row.get("id") or row.get("name") or row.get("model")) for row in rows if isinstance(row, dict)} - {"None"})
    return {"ok": True, "models": models}


def detect_local(timeout: float = 1.5) -> list[dict]:
    """The local servers that answer on their usual ports, with their models, all asked at once."""
    local = [row for row in PRESETS if row.get("local")]
    with ThreadPoolExecutor(max_workers=len(local)) as pool:
        answers = list(pool.map(lambda row: list_models(row["url"], timeout=timeout), local))
    return [{**row, "models": answer["models"]} for row, answer in zip(local, answers) if answer["ok"]]
