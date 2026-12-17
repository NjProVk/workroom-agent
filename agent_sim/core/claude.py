"""Claude at Anthropic's own address: which server it is, and what each model takes.

The engine speaks Chat Completions. Anthropic answers that too (its compatibility endpoint, which the
console uses), but without the cache and without showing any thinking, so the desktop app sends the
same request to the Messages API (sim_gui/engine/claude_messages.py). The fields made here are read
by both: `thinking` is the compatibility endpoint's form, and `reasoning_effort`, which it ignores,
tells the app how deep the user wants the model to think ("none": not at all).
"""
import re
from urllib.parse import urlsplit

# Only the prefix-binding error is recoverable this way, not arbitrary 400s.
BINDING_ERROR = re.compile(
    r"messages\.(\d+)\.content\.(\d+):\s*Invalid `?signature`? in `?(?:redacted_)?thinking`? block\."
    r"\s*The block is bound to a different conversation", re.I,
)
DECLINED = "Claude declined this request"
BUDGETS = {"low": 2048, "medium": 8192, "high": 16000}
# Room for a long file in one answer; a model that writes less has its own limit (output_limit).
OUTPUT = 64000


def is_anthropic(url):
    try:
        parts = urlsplit(str(url or "").strip())
        return parts.scheme == "https" and parts.hostname == "api.anthropic.com" and parts.port in (None, 443)
    except ValueError:
        return False


def model_headers(key):
    return {"anthropic-version": "2023-06-01", **({"x-api-key": key} if key else {})}


def thinking(effort):
    """The request fields for a chosen depth; {} leaves it to the model."""
    if effort not in BUDGETS:
        return {}
    return {"thinking": {"type": "enabled", "budget_tokens": BUDGETS[effort]}, "max_tokens": OUTPUT, "reasoning_effort": effort}


def no_thinking():
    return {"reasoning_effort": "none"}


def version_of(model):
    """("opus", (5, 5)) from claude-opus-5-5, ("", (3, 7)) from claude-3-7-sonnet-…; ("", None) for an
    id this does not know, which is taken for a model newer than the ones it does."""
    name = str(model or "").lower()
    found = re.search(r"claude-([a-z]+)-(\d{1,2})(?:-(\d{1,2}))?(?!\d)", name)
    if found:
        return found.group(1), (int(found.group(2)), int(found.group(3) or 0))
    found = re.search(r"claude-(\d)(?:-(\d{1,2}))?(?!\d)", name)
    return ("", (int(found.group(1)), int(found.group(2) or 0))) if found else ("", None)


KNOWN = {"opus", "sonnet", "haiku", "fable", "mythos"}


def output_limit(model):
    _family, version = version_of(model)
    if version is None or version >= (4, 6):
        return 128000
    if version >= (4, 5):
        return 64000
    return 32000 if version >= (4, 0) else 8192


def by_budget(model):
    """Models before 4.6 think by a budget of tokens; the later ones decide how much by themselves."""
    version = version_of(model)[1]
    return version is not None and version < (4, 6)


def thinking_off(model):
    """The `thinking` field that switches thinking off, or None where the model always thinks."""
    family, version = version_of(model)
    if family not in KNOWN or version is None or family in ("fable", "mythos") or (family == "opus" and version >= (5, 5)):
        return None
    if family == "sonnet" and version >= (5, 5):
        return {"type": "between_tools"}
    return {"type": "disabled"}


def may_force_tools(model):
    family, version = version_of(model)
    if version is None or (family and family not in KNOWN):
        return False
    return version < ((5, 1) if family in ("fable", "mythos") else (5, 5)) or family == "haiku"


def prepare_chat(body):
    # The compatibility endpoint rejects temperature + top_p, and newer models reject either.
    for field in ("temperature", "top_p", "top_k", "min_p", "repetition_penalty", "repeat_penalty",
                  "presence_penalty", "frequency_penalty", "seed", "id_slot", "cache_prompt"):
        body.pop(field, None)
    if "max_tokens" in body:
        body.pop("max_completion_tokens", None)
    limit = body.get("max_tokens") or body.get("max_completion_tokens")
    config = body.get("thinking") or {}
    if isinstance(config, dict) and limit and config.get("type") == "enabled" and config.get("budget_tokens", 0) >= limit:
        if limit <= 1024:
            body.pop("thinking")
        else:
            body["thinking"] = {**config, "budget_tokens": limit - 1}
