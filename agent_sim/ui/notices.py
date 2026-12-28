"""What the console says beside the answer, in the reader's words: why there is none, what is being waited for, and which server,
model and settings file it is about."""
from __future__ import annotations

import os
from pathlib import Path
import re

from agent_sim.core.i18n import t

PLANNING = "Planning failed: "  # how the engine begins the error of a turn that did not get past its plan
# Results under these names are no tool's: the engine tells the agent that its step, or its plan, broke off.
BROKEN = ("mcp", "plan_read")


def _short(path: Path) -> str:
    if os.name == "nt":
        return str(path)  # neither cmd nor the Explorer knows ~
    try:
        return str(Path("~") / path.relative_to(Path.home()))
    except (ValueError, RuntimeError):
        return str(path)


def where(model: str = "") -> str:
    """The server, the model and the file they stand in; without a file, where to make one and from what."""
    from agent_sim.core.config import CONFIG_PATHS, EXAMPLE, get_config_path, get_settings
    settings, file = get_settings(), get_config_path()
    if file is not None:
        return t("refused.where", host=settings.ollama_host, model=model or settings.model, file=_short(file))
    return t("refused.noFile", host=settings.ollama_host, model=model or settings.model, file=_short(CONFIG_PATHS[-1]), example=EXAMPLE)


def refused(text, model: str = "") -> list[str]:
    """An error of the model's server: what it means, where it is put right, and the server's own words."""
    from agent_sim.core.refusals import kind_of
    text = str(text or "").removeprefix(PLANNING).strip()
    kind = kind_of(text)
    if not kind:
        return [t("error", error=text)]
    told = t(f"refused.{kind}")
    if kind == "model":
        told += " (--pick-model)"
    return [told, where(model), *([] if kind in ("web_page", "nothing") else [text])]


def ended(info) -> str:
    """The turn has no answer, or not the whole of it."""
    info = info or {}
    reason = str(info.get("reason") or "empty")
    told = t(f"ended.{reason}", limit=info.get("limit") or "?")
    return told + " (/compact, /clear)" if reason == "too_long" else told


def retried(info) -> str:
    """The model's server did not take a request, and it is sent again after a pause (core/model_retry.py)."""
    if info.get("gave_up"):
        return t("retry.gaveUp", attempts=info.get("attempt", 0))
    if info.get("long"):
        return t("retry.long", until=info.get("until", ""))
    return t(f"retry.{info.get('reason')}", **{name: info.get(name, 0) for name in ("wait", "attempt", "attempts")})


def broken_step(content) -> str:
    """A step broke off in the middle of the model's answer, no tool was involved, and the agent begins it again."""
    from agent_sim.core.config import get_settings
    text = str(content or "")
    if "StreamChunkTimeoutError" in text or "No streaming chunk received" in text:
        return t("step.stalled") + f" (model_silence_timeout = {get_settings().model_silence_timeout})"
    return t("step.failed") + ": " + next((row.strip() for row in text.splitlines()[1:] if row.strip()), text)[:300]


class PlanTags:
    """The plan as it is shown: without the tags the model puts around it. They may come in pieces."""

    def __init__(self):
        self.held = ""

    def feed(self, text: str) -> str:
        text = re.sub(r"</?plan>\n?", "", self.held + text)
        at = text.rfind("<")
        self.held = text[at:] if at >= 0 and any(tag.startswith(text[at:]) for tag in ("<plan>", "</plan>")) else ""
        return text[:len(text) - len(self.held)]

    def rest(self) -> str:
        held, self.held = self.held, ""
        return held


def listen(control, show) -> None:
    """The engine's news for the reader during a turn go to show(text)."""
    control.on_model_retry = lambda info: show(retried(info))
    control.on_field_refused = lambda field: show(t("refused.field", field=field))
    control.on_vision_refused = lambda: show(t("refused.images"))
