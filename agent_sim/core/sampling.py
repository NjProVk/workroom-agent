"""Generation parameters (temperature, top_p, ...): checked, and turned into request fields.

An empty value sends nothing, so the server's own default stays in effect. The engine takes them
from its settings (config.ini or AGENT_SIM_*); an app may merge its own into each request.
"""
from __future__ import annotations

import json

# key: (type, lowest, highest)
FIELDS = {
    "temperature": (float, 0.0, 2.0),
    "top_p": (float, 0.0, 1.0),
    "top_k": (int, 0, 1000),
    "min_p": (float, 0.0, 1.0),
    "repetition_penalty": (float, 0.5, 2.0),
    "presence_penalty": (float, -2.0, 2.0),
    "frequency_penalty": (float, -2.0, 2.0),
    "max_tokens": (int, 1, 1_000_000),
    "seed": (int, -1, 2 ** 31 - 1),
}
# The conversation and the request's shape belong to the engine.
RESERVED = {"messages", "model", "stream", "stream_options", "tools", "tool_choice", "functions", "function_call", "n"}
# Server /props names for the same settings.
SERVER_NAMES = {"temperature": "temperature", "top_p": "top_p", "top_k": "top_k", "min_p": "min_p",
                "repetition_penalty": "repeat_penalty", "presence_penalty": "presence_penalty",
                "frequency_penalty": "frequency_penalty", "max_tokens": "n_predict", "seed": "seed"}


def clean(values) -> dict:
    """Checked values; empty ones are dropped. ValueError names the field that is wrong."""
    if not isinstance(values, dict):
        raise ValueError("Generation parameters must be an object")
    result = {}
    for key, value in values.items():
        if key not in FIELDS:
            raise ValueError(f"Unknown generation parameter: {key}")
        if value is None or value == "":
            continue
        kind, low, high = FIELDS[key]
        try:
            number = float(value)
            if kind is int:
                if number != int(number):
                    raise ValueError
                number = int(number)
        except (TypeError, ValueError):
            raise ValueError(f"{key}: enter {'a whole number' if kind is int else 'a number'}") from None
        if not low <= number <= high:
            raise ValueError(f"{key}: expected {low}–{high}")
        result[key] = number
    return result


def extra(text) -> dict:
    """Any other request fields, as a JSON object."""
    text = str(text or "").strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"Own parameters: this is not valid JSON ({exc})") from None
    if not isinstance(value, dict):
        raise ValueError("Own parameters: write a JSON object, like {\"typical_p\": 0.9}")
    blocked = sorted(RESERVED & set(value))
    if blocked:
        raise ValueError("Own parameters cannot change " + ", ".join(blocked))
    return value


def request_fields(values, extra_text="") -> dict:
    """What goes into each request. The repetition penalty is sent under llama.cpp's name too."""
    fields = clean(values)
    if "repetition_penalty" in fields:
        fields["repeat_penalty"] = fields["repetition_penalty"]
    return {**fields, **extra(extra_text)}


def joined(body: dict, own: dict) -> dict:
    """A request's fields with the user's own over them. What they write there of OpenRouter's companies goes over the choice made in
    Settings word by word: "only those who keep nothing" is not lost to a line about something else."""
    ours, theirs = body.get("provider"), own.get("provider")
    both = {"provider": {**ours, **theirs}} if isinstance(ours, dict) and isinstance(theirs, dict) else {}
    return {**body, **own, **both}


def from_settings(settings) -> dict:
    """The request fields the engine's own settings ask for."""
    values = {key: getattr(settings, key, None) for key in FIELDS}
    return request_fields(values, getattr(settings, "sampling_extra", ""))


# What the modes with tools ask for where the user says nothing: steady enough to call tools.
AGENT = {"temperature": 0.6, "top_p": 0.95, "presence_penalty": 0.0}


def for_agent(settings, extra_body: dict) -> dict:
    """The generation parameters of the modes with tools, as arguments of the client: the user's own, the engine's where there are
    none, and nothing for a line of config.ini left empty (the server's own default then)."""
    named, extra = dict(AGENT), dict(extra_body)
    written = getattr(settings, "model_fields_set", set())
    for key in FIELDS:
        if key in written and getattr(settings, key, None) is None:
            named.pop(key, None)
            extra.pop(key, None)
    own = from_settings(settings)
    named.update((key, value) for key, value in own.items() if key in AGENT)
    return {**named, "extra_body": joined(extra, {key: value for key, value in own.items() if key not in AGENT})}


def server_defaults(host, api_key="", timeout=3.0) -> dict:
    """The server's own defaults; llama.cpp and Strata report them in /props."""
    import httpx

    base = str(host or "").rstrip("/")
    root = base[:-3] if base.endswith("/v1") else base
    if not root:
        return {}
    try:
        response = httpx.get(root + "/props", timeout=timeout, follow_redirects=False,
                             headers={"Authorization": "Bearer " + api_key} if api_key else {})
        settings = response.json().get("default_generation_settings") or {} if response.status_code == 200 else {}
    except Exception:
        return {}
    params = settings.get("params") if isinstance(settings.get("params"), dict) else settings
    defaults = {}
    for key, name in SERVER_NAMES.items():
        value = params.get(name, settings.get(name))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if key == "max_tokens" and value <= 0:
                continue
            defaults[key] = round(value, 4) if isinstance(value, float) else value
    return defaults
