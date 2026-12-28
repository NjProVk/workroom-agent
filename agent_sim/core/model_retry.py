"""A model server that says "too many requests" or "busy" is waited for and asked again.

The request is repeated as it was, before any of its answer arrived: nothing goes into the
conversation, so the model never reads about it and a server's cache of the conversation still
fits. The OpenAI client's own quick retries are off (chat_client.py): a free model's limit counts
each of them, so every repeat happens here, after a pause the reader is told about.
"""
from __future__ import annotations

import asyncio
from email.utils import parsedate_to_datetime
import re
import time

# Seconds before each repeat, by what the server said.
WAITS = {
    "rate_limit": (5, 10, 20, 30),   # 429: too many requests for now
    "busy": (5, 10, 20, 30),         # 5xx, 408, 409, an error the stream reported
    "unreachable": (2, 5, 10),       # no connection: a local server that is starting again
}
# A server that asks for longer than this has a limit for the hour or the day: asking again
# sooner only spends what is left of it.
LONGEST_WAIT = 120
BUSY_CODES = {408, 409, 500, 502, 503, 504, 520, 522, 524, 529}
SLICE = 0.25


# Refusals of the request as it is: a wrong key, no money, no such model, no access, too large.
FINAL_CODES = {400, 401, 402, 403, 404, 413, 422}
NO_MONEY = re.compile(r"insufficient[_ ](?:quota|balance|credits?|funds)|billing_hard_limit|billing_not_active", re.I)
# A 400 about what the model wrote, not about the request: written anew it may pass (Groq).
WRITTEN_WRONG = re.compile(r"tool_use_failed|failed_generation|failed to (?:call a function|parse)", re.I)


def no_money(exc) -> bool:
    """The account is empty: often told of as 429, which waiting does not cure."""
    body = _error_body(exc) or {}
    return bool(NO_MONEY.search(" ".join(str(body.get(key) or "") for key in ("code", "type", "message")) or str(exc)))


def final(exc: BaseException) -> bool:
    """A model server's refusal that the same request would only get again."""
    from agent_sim.core.tool_errors import is_stream_failure
    if not (is_stream_failure(exc) or any(cls.__name__ == "ModelError" for cls in type(exc).__mro__)):
        return False
    if WRITTEN_WRONG.search(str(exc)):
        return False
    return no_money(exc) or _status(exc) in FINAL_CODES


# What answers is no model server: a page of a router or of a network's sign-in, an address without its /v1.
WEB_PAGE = "answers with a web page, not as a model server"
EMPTY_STREAM = "No generations found in stream"  # LangChain: the answer had nothing a model says


def _final_cause(exc: BaseException | None) -> BaseException | None:
    seen = 0
    while exc is not None and seen < 10:
        if getattr(exc, "final", False) is True:
            return exc
        exc, seen = exc.__cause__ or exc.__context__, seen + 1
    return None


def held_back(exc: BaseException | None) -> bool:
    """The host program itself did not let the request go (Workroom Agent's locks), or knows that asking again is of no use: its
    error is marked "final", and the client's library has wrapped it into one of its own about the connection."""
    return _final_cause(exc) is not None


def words(exc: BaseException) -> str:
    """What went wrong: of an error marked final its own words, not the library's "Connection error."."""
    return str(_final_cause(exc) or exc)


def reason_of(exc: BaseException) -> str | None:
    """rate_limit, busy or unreachable; None for errors a repeat cannot fix."""
    if held_back(exc):
        return None
    names = {cls.__name__ for cls in type(exc).__mro__}
    if names & {"APITimeoutError", "ModelTimeoutError"}:
        return None  # the model is slow, not refusing: the turn's own handling decides
    if final(exc):
        return None
    code = _status(exc)
    if code == 429 or "RateLimitError" in names or "ModelRateLimitError" in names:
        return "rate_limit"
    if code in BUSY_CODES or names & {"InternalServerError", "ModelAPIError"}:
        return "busy"
    if names & {"APIConnectionError", "ModelConnectionError"}:
        return "unreachable"
    return None


def _status(exc) -> int | None:
    for value in (getattr(exc, "status_code", None), getattr(getattr(exc, "response", None), "status_code", None),
                  getattr(exc, "code", None), (_error_body(exc) or {}).get("code")):
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _error_body(exc) -> dict | None:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        inner = body.get("error")
        return inner if isinstance(inner, dict) else body
    return None


def _headers(exc) -> dict:
    """The response's headers, and those a router passes on from the provider (OpenRouter puts
    them in the error's metadata)."""
    found = {}
    response = getattr(exc, "response", None)
    for key, value in (getattr(response, "headers", None) or {}).items():
        found[str(key).lower()] = value
    metadata = (_error_body(exc) or {}).get("metadata")
    if isinstance(metadata, dict) and isinstance(metadata.get("headers"), dict):
        for key, value in metadata["headers"].items():
            found.setdefault(str(key).lower(), value)
    return found


def asked_wait(exc, now: float | None = None) -> float | None:
    """How long the server asked to wait, in seconds, when it said."""
    now = time.time() if now is None else now
    headers = _headers(exc)
    try:
        if headers.get("retry-after-ms") is not None:
            return max(0.0, float(headers["retry-after-ms"]) / 1000)
    except (TypeError, ValueError):
        pass
    value = headers.get("retry-after")
    if value is not None:
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            try:
                return max(0.0, parsedate_to_datetime(str(value)).timestamp() - now)
            except (TypeError, ValueError, IndexError, OverflowError):
                pass
    value = headers.get("x-ratelimit-reset")
    if value is not None:
        try:
            reset = float(value)
        except (TypeError, ValueError):
            return None
        if reset > 1e12:  # milliseconds since 1970
            return max(0.0, reset / 1000 - now)
        if reset > 1e9:  # seconds since 1970
            return max(0.0, reset - now)
        return max(0.0, reset)
    return None


def detail_of(exc) -> str:
    """One short line: the code, the server's words and the provider behind a router."""
    body = _error_body(exc) or {}
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
    parts = [str(part) for part in (_status(exc), body.get("message"), metadata.get("provider_name")) if part]
    if len(parts) > 1 or body.get("message"):
        return " · ".join(parts)[:200]
    first = (str(exc).splitlines() or [""])[0]
    return f"{type(exc).__name__}: {first}"[:200]


def plan(exc, attempt: int, now: float | None = None) -> dict | None:
    """What to do about a failed request before any answer arrived: None to give it up as it is,
    or {"wait": seconds} and what the reader is told."""
    reason = reason_of(exc)
    if reason is None:
        return None
    waits = WAITS[reason]
    info = {"reason": reason, "attempt": attempt + 1, "attempts": len(waits), "detail": detail_of(exc)}
    if attempt >= len(waits):
        return {**info, "attempt": attempt, "gave_up": True}
    asked = asked_wait(exc, now)
    if asked is not None and asked > LONGEST_WAIT:
        now = time.time() if now is None else now
        until = time.localtime(now + asked)
        today = until[:3] == time.localtime(now)[:3]
        return {**info, "long": True, "until": time.strftime("%H:%M" if today else "%Y-%m-%d %H:%M", until), "until_at": now + asked,
                "seconds": round(asked)}
    wait = waits[attempt] if asked is None else min(max(asked, 1.0), LONGEST_WAIT)
    return {**info, "wait": round(wait)}


def _tell(info: dict) -> None:
    from agent_sim.core.run_control import get_active_control
    from agent_sim.core.debug import debug

    debug(f"Model request: {info}")
    control = get_active_control()
    listener = getattr(control, "on_model_retry", None)
    if listener is not None:
        try:
            listener(dict(info))
        except Exception as error:
            debug(f"Model retry notice failed: {error}")


def _stopped() -> bool:
    from agent_sim.core.run_control import get_active_control

    control = get_active_control()
    return bool(control is not None and (control.cancelled or control.cancel.is_set()))


def _give_up(exc, info) -> None:
    try:
        exc.agent_sim_gave_up = info  # the turn's loop does not start the step again
    except AttributeError:
        pass
    raise exc


async def apause(exc, attempt: int) -> None:
    """Wait before the next try, or raise exc when there is none."""
    info = plan(exc, attempt)
    if info is None:
        raise exc
    if "wait" not in info:
        _tell(info)
        _give_up(exc, info)
    _tell(info)
    deadline = time.monotonic() + info["wait"]
    while time.monotonic() < deadline:
        if _stopped():
            _give_up(exc, {**info, "cancelled": True})
        await asyncio.sleep(min(SLICE, max(0.0, deadline - time.monotonic())))


def pause(exc, attempt: int) -> None:
    info = plan(exc, attempt)
    if info is None:
        raise exc
    if "wait" not in info:
        _tell(info)
        _give_up(exc, info)
    _tell(info)
    deadline = time.monotonic() + info["wait"]
    while time.monotonic() < deadline:
        if _stopped():
            _give_up(exc, {**info, "cancelled": True})
        time.sleep(min(SLICE, max(0.0, deadline - time.monotonic())))


def gave_up(exc: BaseException) -> bool:
    if getattr(exc, "agent_sim_gave_up", None) is not None or final(exc) or held_back(exc):
        return True
    # A rejected Claude history is not a failed tool. The HTTP adapter already
    # had its one chance to repair the request before the graph saw this error.
    # Nor does asking once more help when the model declined the request.
    from agent_sim.core.claude import BINDING_ERROR, DECLINED
    return DECLINED in str(exc) or bool(BINDING_ERROR.search(str(exc)))
