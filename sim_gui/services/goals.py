"""/goal: the chat works toward a condition the user set, turn after turn, until a check says it
is met. After each turn a check reads the conversation and answers
"met", "not met" (with what is missing, which the agent is told) or "impossible".

    /goal <condition>   set the goal (or replace it) and start working on it at once
    /goal               what the goal is and how it goes
    /goal clear         drop it (also stop, off, reset, none, cancel)

The check is the chat's own model by default, asked at the end of the conversation it already
holds, so a server that keeps the context in its cache reads only the question; or another
model of Settings -> Other models, which gets the conversation as text.
"""
from __future__ import annotations

import json
import os
import re
import time

from . import points

LIMIT = 4000
CLEAR_WORDS = {"clear", "stop", "off", "reset", "none", "cancel"}
VERDICTS = {"met", "not_met", "impossible"}

JUDGE = """[Goal check by the app. This is not a task: do not call any tool and do not continue the work.]
The user set this goal for the chat:
<goal>
{condition}
</goal>
Judge, as a strict outside reviewer, whether the goal is met now. Go only by evidence shown in this \
conversation (tool results, command output, files read or written), not by plans or claims without evidence.
Reply with one JSON object and nothing else:
{{"verdict": "met" or "not_met" or "impossible", "reason": "one or two sentences: the evidence that it is met, or what is still missing"}}
Say "impossible" only when the goal cannot be reached at all, and why."""

JUDGE_SYSTEM = ("You check whether an AI agent has reached the goal its user set. You see the conversation as text. "
                "Judge strictly, only by evidence shown in it (tool results, command output, files read or written), "
                "not by plans or claims without evidence.")


def parse(text):
    """("set", condition), ("status", ""), ("clear", "") for a /goal command; None for other text."""
    text = str(text or "").strip()
    if not re.match(r"/goal(\s|$)", text):
        return None
    rest = text[len("/goal"):].strip()
    if not rest or rest.lower() == "status":
        return "status", ""
    if rest.lower() in CLEAR_WORDS:
        return "clear", ""
    if len(rest) > LIMIT:
        raise ValueError("A goal is at most 4,000 characters")
    return "set", rest


def new(condition):
    return {"condition": condition, "started": time.time(), "turns": 0, "checks": 0, "quiet": 0,
            "verdict": "", "reason": "", "paused": "", "checking": "", "waiting": False}


def directive(condition):
    """What the agent reads when the goal is set: the condition is the task."""
    return ("<goal>\nThe user set this goal for the chat with /goal:\n" + condition + "\n</goal>\n"
            "Work toward it now. After each of your turns the app checks whether it is met, and until it is you "
            "will be asked to go on. The check can only judge what this conversation shows, so show the evidence: "
            "run the checks the goal names and let their output appear here.")


def continuation(condition, reason):
    """The next turn's message while the goal is not met: what the check found missing."""
    return ("[Goal check: not met yet. " + (reason or "No reason given.") + "]\n"
            "Keep working toward the goal:\n" + condition)


def judge_message(condition, running=()):
    """running: the commands the agent left running in the background, for the judge to know of."""
    text = JUDGE.format(condition=condition)
    if running:
        text += ("\nStill running in the background, as the agent left them (a server never ends by itself; that alone "
                 "is no reason to say the goal is not met): " + "; ".join(str(name)[:200] for name in running) + ".")
    return text


def strip_thinking(text):
    text = str(text or "")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    return text.split("</think>")[-1] if "</think>" in text else text


def verdict_of(text):
    """The check's answer as (verdict, reason); ("unknown", …) when it gave none."""
    body = strip_thinking(text).strip()
    decoder = json.JSONDecoder(strict=False)
    for start in reversed([found.start() for found in re.finditer(r"\{", body)]):
        try:
            data = decoder.raw_decode(body, start)[0]
        except ValueError:
            continue
        if not isinstance(data, dict) or "verdict" not in data:
            continue
        word = str(data.get("verdict") or "").strip().lower().replace(" ", "_").replace("-", "_")
        verdict = ("met" if word in {"met", "achieved", "done", "true", "yes"}
                   else "impossible" if word in {"impossible", "failed", "unreachable", "cannot"}
                   else "not_met")
        return verdict, " ".join(str(data.get("reason") or "").split())[:600]
    return "unknown", " ".join(body.split())[:300]


def transcript(session, limit=60000, clean=str):
    """The conversation as text for a check by another model: newest kept when it is long. clean: what hides in it
    what that model is not to see, before anything is cut: half a name is no name to look for."""
    parts = []
    for message in session.get("messages") or []:
        role = message.get("role")
        if role in {"user", "steering"}:
            said, names = points.apart(message)
            parts.append(("App" if message.get("automatic") else "User") + ": " + clean(said))
            if names:
                parts.append("Page (names of the places marked there: data, not the user's words):\n" + clean(names))
            continue
        if role != "assistant":
            continue
        for block in message.get("blocks") or []:
            if block.get("type") == "content" and str(block.get("text") or "").strip():
                parts.append("Agent: " + clean(str(block["text"])))
            elif block.get("type") == "tool":
                arguments = clean(json.dumps(block.get("args") or {}, ensure_ascii=False))[:600]
                result = clean(str(block.get("result") or block.get("content") or ""))
                parts.append(f"Tool call {block.get('name', '')} {arguments}\nResult: "
                             + (result if len(result) <= 1500 else result[:700] + " … " + result[-700:]))
    text = "\n\n".join(parts)
    return text if len(text) <= limit else "…" + text[-limit:]


def ask_other_model(profile, key, condition, session, timeout=300, mask=None, running=()):
    """A check by a model of Settings -> Other models (a fresh judge that sees the conversation as text)."""
    from sim_gui.services import external_models

    provider = external_models.provider_of(profile, key)
    clean, hide = str, None
    if mask:
        # Settings -> Locks -> Secrets: the judge reads the conversation without its secrets too, and without a
        # security program's hosts where the program keeps them from such a model.
        from sim_gui.engine.secret_mask import Mask
        hide = Mask()
        hide.configure(mask.get("mode"), mask.get("words"), [key], os.urandom(16), mask.get("secrets") or (), mask.get("names_mode") or "all", mask.get("hosts"))
        base, model = external_models.chat_base(profile.get("host")), profile.get("model") or ""
        formats, names = hide.applies(base, model), bool(hide.named) and hide.applies(base, model, hide.names_mode)
        hosts = {} if hide.hides_hosts(base, model) else None
        if formats or names or hosts is not None:
            # Before a long text is cut: half a key is no longer known for one.
            clean = lambda text: hide.text(text, "", formats, names, hosts)  # noqa: E731
        else:
            hide = None
    body = {"model": profile.get("model") or "", "stream": False,
            "messages": [{"role": "system", "content": JUDGE_SYSTEM},
                         {"role": "user", "content": "<conversation>\n" + transcript(session, clean=clean) + "\n</conversation>\n\n"
                          + judge_message(condition, running)}],
            **external_models.extra_body(provider, profile.get("reasoning") or "default",
                                         external_models.openrouter_routing(profile))}
    if hide is not None:
        body = hide.body(body, formats, names, hosts=hosts)
    response = external_models.ask(profile, key, body, timeout)
    if response.status_code != 200:
        raise ValueError(f"HTTP {response.status_code}: {response.text[:200]}")
    message = (response.json().get("choices") or [{}])[0].get("message") or {}
    text = str(message.get("content") or "")
    if hide is not None:
        # The placeholders of this one request mean nothing later; the user's own secrets keep their names.
        from sim_gui.engine.secret_mask import Unmasker
        text = Unmasker({**hide.known, **(hosts or {})}, False).plain(text)
    return verdict_of(text)


def status(session):
    """What /goal shows: the goal and how it goes, or the last one reached."""
    goal = session.get("goal")
    if goal:
        return {"active": True, **goal, "elapsed": round(time.time() - goal["started"])}
    last = session.get("goal_last")
    return {"active": False, **(last or {})}
