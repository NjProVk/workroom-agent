"""Pieces of a turn that need no engine: speed, approval text, context size, carried tool results."""
from __future__ import annotations

import json
import re


class Speed:
    """Tokens per second while the model streams. Tool runs, approvals and prompt reading
    between two model calls are left out, so a long tool call no longer drags the figure down."""

    GAP = 5.0

    def __init__(self):
        self.chars = 0
        self.active = 0.0
        self.last = None
        self.arguments = {}

    def token(self, now, chars):
        if self.last is not None and now - self.last < self.GAP:
            self.active += now - self.last
        self.last = now
        self.chars += chars

    def event(self, now, kind, payload):
        if kind in {"content", "thinking"}:
            self.token(now, len(str(payload or "")))
        elif kind == "tool_args" and isinstance(payload, dict):
            # Arguments arrive as the text so far; count only what was added.
            key = (payload.get("index"), payload.get("name"))
            length = len(str(payload.get("args_partial") or ""))
            self.token(now, max(0, length - self.arguments.get(key, 0)))
            self.arguments[key] = max(length, self.arguments.get(key, 0))
        elif kind not in {"stats", "status", "telemetry"}:
            self.last = None
            self.arguments = {}

    def rate(self, tokens=None):
        if self.active < 0.5:
            return 0
        return round((self.chars / 4 if tokens is None else tokens) / self.active, 1)


class ContextMeter:
    """How much of the context the chat holds, live. Between two model calls it grows by what
    the model writes and what tools return; each time the server counts (usage at the end of
    a call) the figure is set to the server's number."""

    def __init__(self, start):
        self.base = max(0, int(start or 0))
        self.added = 0.0
        self.synced = False

    def grow(self, tokens):
        self.added += max(0.0, tokens)

    def sync(self, total):
        self.base, self.added, self.synced = int(total), 0.0, True

    @property
    def used(self):
        return round(self.base + self.added)


# Errors of the model's answer stream itself, not of any tool.
STREAM_ERRORS = {"StreamChunkTimeoutError", "APITimeoutError", "APIConnectionError", "ReadTimeout",
                 "ReadError", "RemoteProtocolError", "ConnectError", "InternalServerError", "APIError"}


def is_stream_failure(exc):
    return type(exc).__name__ in STREAM_ERRORS or type(exc).__module__.split(".")[0] in {"openai", "httpx", "httpx2"}


def leaked_error(exc, messages, trace):
    """The engine reports any error that escapes its tool loop as a result of a tool named
    "mcp", even when the model's own answer stream broke. That name sent models looking for
    an "mcp" tool. A stream failure is told as what it is."""
    from agent_sim.core.run_control import apply_tool_error
    from agent_sim.core.tool_errors import format_tool_error, is_fatal_tool_error

    if is_fatal_tool_error(exc):
        raise exc
    if not is_stream_failure(exc):
        err = format_tool_error("mcp", exc)
        trace.append({"name": "mcp", "content": err})
        return err, apply_tool_error(messages, err)
    err = (f"Your previous response was cut off because the model server stopped sending data "
           f"({type(exc).__name__}: {str(exc).splitlines()[0][:300]}). This is not a tool failure and "
           "no tool named model_stream exists. Nothing from the cut-off response was executed. Continue "
           "the task from where you were; if you were writing something very long, split it into smaller steps.")
    trace.append({"name": "model_stream", "content": err})
    return err, apply_tool_error(messages, err, tool_name="model_stream")


def step_notice(content):
    """What the reader sees instead of a fake tool: what broke, in one line."""
    text = str(content or "")
    stalled = "StreamChunkTimeoutError" in text or "No streaming chunk received" in text
    match = re.search(r"\(([A-Za-z]+(?:Error|Timeout|Exception)[^)]*)", text) or re.search(r"\n([^\n]+)\n", text)
    detail = (match.group(1) if match else text).strip()[:300]
    if detail.count("(") > detail.count(")"):
        detail += ")"
    return {"key": "stepStalled" if stalled else "stepFailed", "detail": detail}


OPTION = re.compile(r"^\s*([ynar])(?:\s*/\s*\w+)?\s*(?::|—|–|-)\s*(.{6,})$", re.IGNORECASE)
CALL_ID = re.compile(r"\s*·\s*(?:вызов|call)\s*#\S+", re.IGNORECASE)


def question_view(message):
    """The engine writes approvals for a console: key legends, reset commands, call ids.
    The card keeps the facts; what each key does becomes the matching button's tooltip."""
    title, lines, options = "", [], {}
    for raw in str(message or "").splitlines():
        line = CALL_ID.sub("", raw).strip()
        if not line or "/permissions" in line:
            continue
        pieces = [piece.strip() for piece in line.split(" · ")]
        if all(OPTION.match(piece) for piece in pieces):
            for piece in pieces:
                key, text = OPTION.match(piece).groups()
                key, text = key.lower(), text.strip().rstrip(".")
                if len(text) > len(options.get(key, "")):
                    options[key] = text[:1].upper() + text[1:]
            continue
        if not title:
            title = line
        elif line not in lines and line != title:
            lines.append(line)
    rows, notes = [], []
    for line in lines:
        key, separator, value = line.partition(": ")
        if separator and value and 0 < len(key) <= 32:
            rows.append([key, value])
        else:
            notes.append(line)
    return {"title": title, "rows": rows, "notes": notes, "options": options}


def number(*values):
    for value in values:
        try:
            if value is not None and int(value) > 0:
                return int(value)
        except (TypeError, ValueError):
            continue
    return 0


# Names servers use for the context a model runs with; the training maximum is a last resort.
CONTEXT_KEYS = ("n_ctx", "n_ctx_slot", "ctx_size", "context_size", "context_length", "context_window",
                "loaded_context_length", "max_context_length", "max_model_len", "max_seq_len")


def find_number(data, keys, depth=4):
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


def detect_context(base_url, api_key="", model="", timeout=3.0):
    """The context the server actually runs with. llama.cpp and Strata report it in /props
    and /slots; their /v1/models has only the training maximum (n_ctx_train). Returns 0 when unknown."""
    import httpx

    base = str(base_url or "").rstrip("/")
    if not base:
        return 0
    root = base[:-3] if base.endswith("/v1") else base
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=headers) as client:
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


def detect_slots(base_url, api_key="", timeout=3.0):
    """How many requests a llama.cpp server keeps a KV cache for at once (its -np / --parallel):
    /props reports total_slots, /slots lists them. Returns 0 when the server says neither."""
    import httpx

    base = str(base_url or "").rstrip("/")
    root = base[:-3] if base.endswith("/v1") else base
    if not root:
        return 0
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=headers) as client:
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


def detect_provider(base_url, api_key="", timeout=2.0):
    """Strata shares llama.cpp's address and /v1 path, so the address alone cannot tell them
    apart; its /health names the service. Returns "strata" or ""."""
    import httpx

    base = str(base_url or "").rstrip("/")
    root = base[:-3] if base.endswith("/v1") else base
    if not root:
        return ""
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    try:
        data = httpx.get(root + "/health", headers=headers, timeout=timeout, follow_redirects=False).json()
    except Exception:
        return ""
    return "strata" if isinstance(data, dict) and str(data.get("service", "")).lower() == "strata" else ""


def tool_digest(calls, budget):
    """The previous turn's tool calls and results, cut to fit the budget evenly."""
    if not calls or budget < 500:
        return ""
    share = max(400, budget // len(calls))
    parts = []
    for call in calls:
        arguments = json.dumps(call.get("args") or {}, ensure_ascii=False, default=str)
        if len(arguments) > 600:
            arguments = arguments[:600] + "…"
        result = str(call.get("result") or "")
        if len(result) > share:
            result = result[:share] + f"\n… ({len(result) - share} more characters)"
        parts.append(f"### {call.get('name', 'tool')} {arguments}\n{result or '(no result)'}")
    text = "\n\n".join(parts)
    return text if len(text) <= budget else text[:budget] + "\n… (cut)"
