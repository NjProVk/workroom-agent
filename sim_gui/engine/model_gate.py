"""One generation request to the model at a time, across every chat, subagent and engine
process of this app. A server with a single slot then never sees two requests at once.

The gate is a lock file in the data folder, so separate engine processes share it and the
operating system frees it if a process dies. Only POST requests to generation endpoints wait;
model lists, health checks and embeddings pass straight through.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
import weakref

GENERATION_PATHS = ("/chat/completions", "/completions", "/responses", "/messages")
# A request that waited this long goes ahead anyway; the server still queues it.
MAX_WAIT = 600

if os.name == "nt":
    import msvcrt

    def lock(handle):
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

    def unlock(handle):
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def lock(handle):
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def unlock(handle):
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class Gate:
    def __init__(self, path, on_wait=None):
        self.path = path
        self.local = threading.Lock()
        self.handle = None
        self.on_wait = on_wait or (lambda waiting: None)

    def try_acquire(self):
        # The file lock separates processes; the thread lock separates requests in one process.
        if not self.local.acquire(blocking=False):
            return False
        try:
            if self.handle is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.handle = open(self.path, "a+b")
            lock(self.handle)
            return True
        except OSError:
            self.local.release()
            return False

    def releaser(self):
        """Release exactly once, whichever of close, error or garbage collection comes first."""
        done = threading.Lock()

        def release():
            if done.acquire(blocking=False):
                try:
                    unlock(self.handle)
                finally:
                    self.local.release()
        return release

    def acquire(self):
        started = time.monotonic()
        waited = False
        while not self.try_acquire():
            if time.monotonic() - started > MAX_WAIT:
                break
            if not waited:
                waited = True
                self.on_wait(True)
            time.sleep(0.1)
        else:
            if waited:
                self.on_wait(False)
            return self.releaser()
        self.on_wait(False)
        return lambda: None

    async def acquire_async(self):
        started = time.monotonic()
        waited = False
        while not self.try_acquire():
            if time.monotonic() - started > MAX_WAIT:
                break
            if not waited:
                waited = True
                self.on_wait(True)
            await asyncio.sleep(0.1)
        else:
            if waited:
                self.on_wait(False)
            return self.releaser()
        self.on_wait(False)
        return lambda: None


def generation(request):
    return request.method == "POST" and request.url.path.rstrip("/").endswith(GENERATION_PATHS)


CUT_NOTE = ("[The user stopped your reasoning because it was taking too long or going in circles. "
            "What you had worked out so far:\n\n{reasoning}\n\nDo not think any further. Continue right away "
            "from where you are: call the next tool, or write your answer.]")
# Closes the reasoning in the model's own words when its answer is continued (prefill).
CLOSE_NOTE = "The user stopped my reasoning here, so I act now on what I have worked out."
REASONING_KEPT = 8000
# How a stopped reasoning goes on (Settings -> Agent). None of the ways but "disable" changes the
# request's settings: a server whose chat template puts the reasoning level at the start of the
# prompt (Strata, gpt-oss) would otherwise read the whole context again.
#   auto     prefill when the reasoning streams inside the answer as <think> (llama.cpp), else message
#   prefill  the model's own answer goes on right after its reasoning is closed: nothing is read again
#   message  a short message to the model with what it worked out; the context before it stays cached
#   disable  the message, with thinking switched off (the way before; may re-read the whole context)
STOP = {"mode": "auto", "note": CUT_NOTE, "close": CLOSE_NOTE}


def set_thinking_stop(values):
    values = values if isinstance(values, dict) else {}
    STOP["mode"] = values.get("mode") if values.get("mode") in {"auto", "prefill", "message", "disable"} else "auto"
    STOP["note"] = str(values.get("note") or "").strip() or CUT_NOTE
    STOP["close"] = str(values.get("close") or "").strip() or CLOSE_NOTE


def agent_key():
    """Whose request this is: None for the chat's own agent, a subagent's id for a subagent."""
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    agent = CURRENT_SUBAGENT.get()
    if agent is None:
        return None
    return str(agent.get("id") if isinstance(agent, dict) else agent)


class ThinkingStop:
    """Lets the user cut a model's reasoning short without ending the turn: the chat's own agent
    or one subagent. The streamed answer is cut at an event boundary and continued by a second
    request (see STOP); the engine reads one unbroken answer."""

    FRESH = 3.0

    def __init__(self):
        self.at = 0.0
        self.target = None
        self.on_cut = lambda owner=None: None

    def request(self, target=None):
        """target: None for the chat's own agent, or a subagent's id."""
        self.at = time.monotonic()
        self.target = target

    def take(self, owner=None):
        """A request applies to that agent's answer streaming now, never to a later one, and
        never to another agent's."""
        if not self.at or self.target != owner:
            return False
        wanted = time.monotonic() - self.at < self.FRESH
        self.at = 0.0
        return wanted


THINKING = ThinkingStop()
# The chat's own agent's last request and its answer: a /goal check asks the same conversation.
LAST_MAIN = {}
GOAL_CHECK = __import__("contextvars").ContextVar("desktop_goal_check", default=False)


def remember(request, body, answer=None):
    """Keep the chat's own agent's request (not a subagent's, not a goal check's, not the
    compactor's: a goal check or a summary asked later must go on from the chat's conversation)."""
    if GOAL_CHECK.get() or agent_key() is not None or not isinstance(body, dict) or summarizing():
        return
    LAST_MAIN.clear()
    LAST_MAIN.update(url=str(request.url), body=body, answer=answer or "",
                     headers={key: value for key, value in request.headers.items() if key.lower() != "content-length"})
# Generation parameters from the app's settings, merged into every model request.
OVERRIDES = {}


def set_overrides(values):
    from agent_sim.core import refused_fields
    OVERRIDES.clear()
    OVERRIDES.update(values if isinstance(values, dict) else {})
    refused_fields.ADDED.clear()
    refused_fields.ADDED.update(OVERRIDES)


# KV-cache slots of a llama.cpp server (Settings -> Provider): the chat's own, the ones its
# subagents may take, and which subagent has which.
SLOTS = {"main": None, "spare": [], "agents": {}}


def set_slots(main=None, spare=()):
    SLOTS["main"] = main
    SLOTS["spare"] = list(spare or [])
    SLOTS["agents"] = {key: value for key, value in SLOTS["agents"].items() if value in SLOTS["spare"]}


def slot_fields():
    """id_slot for this request: the chat's slot, or a subagent's own spare one, so a subagent
    working in between does not throw the chat's cache away."""
    main = SLOTS["main"]
    if main is None:
        return {}
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    agent = CURRENT_SUBAGENT.get()
    if agent is None:
        return {"id_slot": main, "cache_prompt": True}
    key = str(agent.get("id") if isinstance(agent, dict) else agent)
    agents, spare = SLOTS["agents"], SLOTS["spare"] or [main]
    if key not in agents:
        agents[key] = spare[len(agents) % len(spare)]
    return {"id_slot": agents[key], "cache_prompt": True}


def with_overrides(httpx, request, body):
    """The request with the user's parameters in its body; anything the engine set is replaced."""
    extra = slot_fields() if isinstance(body, dict) else {}
    if not (OVERRIDES or extra) or not isinstance(body, dict):
        return request, body
    from agent_sim.core import claude, refused_fields, sampling
    from agent_sim.core.chat_client import refused_by as fields_refused_by
    body = {**sampling.joined(body, OVERRIDES), **extra}
    # What the model has refused stays out, also when it is the user's own.
    refused_fields.drop(body, fields_refused_by(request.url, body.get("model")))
    if claude.is_anthropic(request.url):
        claude.prepare_chat(body)
    headers = {key: value for key, value in request.headers.items() if key.lower() != "content-length"}
    return httpx.Request(request.method, request.url, headers=headers, json=body, extensions=request.extensions), body


# Settings -> Connection: the engine's requests to OpenRouter name the app, so OpenRouter counts them as
# Workroom Agent's (its app page and rankings); nothing about the chat is in them. Off: none is named.
APP_HEADERS = {"HTTP-Referer": "https://github.com/NjProVk/workroom-agent", "X-OpenRouter-Title": "Workroom Agent",
               "X-OpenRouter-Categories": "personal-agent"}
ATTRIBUTION = {"on": True}


def set_attribution(on):
    ATTRIBUTION["on"] = bool(on)


def openrouter(request):
    return (request.url.host or "").lower() in {"openrouter.ai", "www.openrouter.ai"}


def sign(request):
    """The app's name on a request to OpenRouter; a header the request has already stays."""
    if ATTRIBUTION["on"] and openrouter(request):
        for name, value in APP_HEADERS.items():
            if name not in request.headers:
                request.headers[name] = value


def ask_route(request):
    """OpenRouter tells which companies refused a request before the one that answered only when asked to."""
    if openrouter(request):
        request.headers["X-OpenRouter-Metadata"] = "enabled"


def refused_by(data):
    """The companies OpenRouter tried before the one that answered, with their HTTP status (429: too
    many requests)."""
    routed = data.get("openrouter_metadata") if isinstance(data, dict) else None
    rows = routed.get("attempts") if isinstance(routed, dict) else None
    return [{"provider": str(row.get("provider") or "")[:80], "status": row["status"]} for row in (rows if isinstance(rows, list) else [])
            if isinstance(row, dict) and isinstance(row.get("status"), int) and row["status"] >= 400][:5]


def usage_of(data):
    """Tokens the server says it holds for one answer: the prompt it read and what it wrote, and,
    where it says so, how much of the prompt came from its cache ("cached") and how much it read
    anew ("fresh"). llama.cpp sends timings (cache_n, prompt_n); OpenAI-style servers may send
    usage.prompt_tokens_details.cached_tokens."""
    if not isinstance(data, dict):
        return None
    timings = data.get("timings")
    if isinstance(timings, dict) and isinstance(timings.get("prompt_n"), int):
        cached = timings.get("cache_n") if isinstance(timings.get("cache_n"), int) else None
        prompt = timings["prompt_n"] + (cached or 0)
        completion = timings.get("predicted_n")
        if prompt > 0:
            speed = timings.get("predicted_per_second")
            return {"prompt": prompt, "completion": completion if isinstance(completion, int) else 0,
                    "cached": cached, "fresh": timings["prompt_n"] if cached is not None else None,
                    # The server's own speed of writing: the only figure there is for a short answer.
                    **({"speed": round(float(speed), 1)} if isinstance(speed, (int, float)) and speed > 0 else {})}
    usage = data.get("usage")
    if isinstance(usage, dict) and isinstance(usage.get("prompt_tokens"), int) and usage["prompt_tokens"] > 0:
        completion = usage.get("completion_tokens")
        details = usage.get("prompt_tokens_details")
        cached = details.get("cached_tokens") if isinstance(details, dict) and isinstance(details.get("cached_tokens"), int) else None
        found = {"prompt": usage["prompt_tokens"], "completion": completion if isinstance(completion, int) else 0,
                 "cached": cached, "fresh": usage["prompt_tokens"] - cached if cached is not None else None}
        # OpenRouter: what the call cost (in dollars, its cache and the provider's price counted),
        # what it wrote into the cache, and the company that served it.
        if isinstance(usage.get("cost"), (int, float)) and not isinstance(usage.get("cost"), bool):
            found["cost"] = float(usage["cost"])
        written = details.get("cache_write_tokens") if isinstance(details, dict) else None
        if "cache_creation_input_tokens" in usage:
            found["claude_cache"] = True
        if isinstance(written, int) and written > 0:
            found["cache_write"] = written
        if isinstance(data.get("provider"), str) and data["provider"].strip():
            found["provider"] = data["provider"].strip()[:80]
        refused = refused_by(data)
        if refused:
            found["refused"] = refused
        return found
    return None


def refusal(response):
    """A model server's refusal as the error its client would have raised."""
    import openai
    try:
        body = response.json()
    except ValueError:
        body = None
    kind = openai.RateLimitError if response.status_code == 429 else \
        openai.InternalServerError if response.status_code >= 500 else openai.APIStatusError
    body = body.get("error", body) if isinstance(body, dict) else body
    return kind(f"Error code: {response.status_code} - {body or response.text[:300]}", response=response, body=body)


# What each agent's last request looked like, to say what made the server read anew: a request
# that keeps everything before its new part finds that part in the server's cache.
CACHE_SEEN = {}
CACHE_BEFORE = {}  # and the one before it, for a last one the server refused


def fingerprint(value):
    import hashlib
    return hashlib.sha1(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


THINK = re.compile(r"<think>.*?</think>\s*", re.S | re.I)


def without_reasoning(row):
    """A message as a finished turn keeps it: an answer without its reasoning."""
    if not isinstance(row, dict) or row.get("role") != "assistant":
        return row
    row = {key: value for key, value in row.items() if key not in {"reasoning_content", "reasoning", "thinking"}}
    content = row.get("content")
    row["content"] = (THINK.sub("", content).strip() if isinstance(content, str) else content) or ""
    return row


def size(value):
    """About the tokens a part of a request takes: four characters each."""
    return len(json.dumps(value, ensure_ascii=False, default=str)) // 4


def cache_facts(body):
    """Why this request may not find the server's cache, compared with the same agent's last one
    ("cause"), and about how many of its tokens are the same as there ("kept"), which the server
    should still have. The causes: "first" (a new engine or chat), "model", "tools", "system" (the
    system prompt), "slot", "turn" (the last turn's tool calls and results gave way to its answer
    when it ended), "reasoning" (the last turn's reasoning was left out when it ended), "history"
    (an earlier message changed: compaction, an edit), or "" when nothing before the new part
    changed (then a large re-read means the server lost the cache: another chat, a subagent or a
    restart took its place). "held" is the last request's size by the server's own count, once it is known."""
    if not isinstance(body, dict):
        return {"cause": "", "kept": 0}
    messages = list(body.get("messages") or [])
    system = [row for row in messages[:1] if isinstance(row, dict) and row.get("role") == "system"]
    rest = messages[len(system):]
    now = {"model": body.get("model"), "tools": fingerprint(body.get("tools") or []),
           "system": fingerprint(system), "slot": body.get("id_slot"),
           "messages": [fingerprint(row) for row in rest],
           "plain": [fingerprint(without_reasoning(row)) for row in rest],
           "shape": [(row.get("role"), bool(row.get("tool_calls"))) if isinstance(row, dict) else (None, False)
                     for row in rest]}
    key = agent_key() or "main"
    before = CACHE_SEEN.get(key)
    CACHE_SEEN[key], CACHE_BEFORE[key] = now, before
    if before is None:
        return {"cause": "first", "kept": 0}
    return {**compared(before, now, body, system, rest), **({"held": before["held"]} if before.get("held") else {})}


def compared(before, now, body, system, rest):
    for name in ("model", "tools", "system", "slot"):
        if before[name] != now[name]:
            return {"cause": name, "kept": 0}
    old = before["messages"]
    same = next((index for index, (a, b) in enumerate(zip(old, now["messages"])) if a != b), min(len(old), len(rest)))
    kept = size(body.get("tools") or []) + size(system) + sum(size(row) for row in rest[:same])
    if same == len(old):
        return {"cause": "", "kept": kept}
    # The last request was the turn's last step: its tool calls and results from here on. The
    # turn ended with an answer, and only that answer stays in its place.
    tail = before["shape"][same:]
    if tail[0] == ("assistant", True) and all(role in {"assistant", "tool"} for role, _calls in tail) \
            and same < len(rest) and now["shape"][same] == ("assistant", False):
        return {"cause": "turn", "kept": kept}
    if now["plain"][:len(old)] == before["plain"]:
        return {"cause": "reasoning", "kept": kept}
    return {"cause": "history", "kept": kept}


def refused_unread():
    """The server refused this agent's last request without reading it: what it may hold is the one before."""
    key = agent_key() or "main"
    before = CACHE_BEFORE.pop(key, None)
    if before is None:
        CACHE_SEEN.pop(key, None)
    else:
        CACHE_SEEN[key] = before


def cache_cause(body):
    """Why this request may not find the server's cache (see cache_facts)."""
    return cache_facts(body)["cause"]


def call_facts(body):
    """Whose call this is and why its cache may be gone; the goal check is the app's own."""
    if GOAL_CHECK.get():
        return {"agent": agent_key(), "check": True}
    if summarizing():
        # A compaction's summary is a request of its own (no tools, its own system prompt). Taken
        # for the agent's last request, it made the next one say "the tool list changed".
        return {"agent": agent_key(), "summary": True}
    return {"agent": agent_key(), **cache_facts(body)}


def settled_cause(cause, kept, cached):
    """The cause once the server's figure is in: when it found less than half of what stayed the
    same in its cache, it lost the cache (""), whatever else changed."""
    if cached is None or not kept:
        return cause
    return "" if cached < kept / 2 else cause


class Timeline:
    """When each model call of a turn was sent, began, reasoned and wrote: the turn's timeline
    (a built-in extension's tab). A broken listener never breaks a request."""

    def __init__(self):
        self.listener = None
        self.going = None  # hears of a call that goes on, at each of its steps

    def report(self, record, over=True):
        listener = self.listener if over else self.going
        if listener is not None:
            try:
                listener(record)
            except Exception:
                pass


TIMELINE = Timeline()


class Waiting:
    """Where a request of the chat's own agent is until the model's first word, for the line above the message box:
    "sending"; "sent", its last byte has left; "heard", the server has it and the model is silent yet; "", a word came or
    none will. The moments are the HTTP library's own. A broken listener never breaks a request."""

    def __init__(self):
        self.listener, self.state = None, ""

    def tell(self, state=""):
        if self.listener is None or state == self.state:
            return
        self.state = state
        try:
            self.listener(state, time.time())
        except Exception:
            pass

    def leaves(self, name, _info=None):
        if name.endswith("send_request_body.complete"):
            self.tell("sent")

    async def aleaves(self, name, info=None):
        self.leaves(name, info)

    def follow(self, request, trace):
        """The request is about to leave. False for one that is not the chat's own agent's: a subagent has a line of its own."""
        if self.listener is None or agent_key() is not None or GOAL_CHECK.get() or summarizing():
            return False
        request.extensions = {**request.extensions, "trace": trace}
        self.tell("sending")
        return True


WAITING = Waiting()


class UsageReport:
    """Hands the server's token counts to whoever shows them; a broken listener never breaks a request."""

    def __init__(self):
        self.listener = None

    def report(self, url, usage, meta=None):
        if usage and isinstance(meta, dict) and "cause" in meta:
            # The server's figure is in: the answer and the turn's timeline give the settled cause.
            meta["cause"] = settled_cause(meta["cause"], meta.get("kept"), usage.get("cached"))
            seen = CACHE_SEEN.get(meta.get("agent") or "main")
            if seen is not None:
                seen["held"] = usage.get("prompt") or 0
        if usage and self.listener is not None:
            try:
                self.listener(str(url), {**usage, **{key: value for key, value in (meta or {}).items()
                                                     if key in {"cause", "agent", "slot_cache"}}})
            except Exception:
                pass


USAGE = UsageReport()
# The chat's own model server. Requests to other servers (another model the agent consults)
# neither wait at the gate nor take the user's generation parameters.
MAIN_HOSTS = set()


def host_key(url):
    from urllib.parse import urlsplit
    parts = urlsplit(str(url))
    port = parts.port or {"http": 80, "https": 443}.get(parts.scheme, 0)
    return f"{(parts.hostname or '').lower()}:{port}"


def set_main_host(url):
    MAIN_HOSTS.clear()
    if url:
        MAIN_HOSTS.add(host_key(url))


def is_main(request):
    return not MAIN_HOSTS or host_key(request.url) in MAIN_HOSTS


def summarizing():
    """The engine is writing the summary of a conversation it compacts."""
    try:
        from agent_sim.core.summarize import SUMMARIZING
        return bool(SUMMARIZING.get())
    except Exception:
        return False


def side_request():
    """The main agent answering a subagent: a short request that must not wait at the gate,
    where a stream it is blocking could hold the turn, nor take the chat's own parameters."""
    from sim_gui.engine.subagents import SIDE_REQUEST
    return SIDE_REQUEST.get()


class StreamState:
    """Follows a chat-completions SSE stream far enough to know whether the model is still thinking."""

    def __init__(self, url=None, meta=None):
        self.reasoning = []
        self.content = ""
        self.acting = False
        self.usage = None
        self.refused = []
        self.url = url
        # Whose call, why its cache may be gone, and when it was sent; then when its first byte,
        # its reasoning and its answer came (the turn's timeline).
        self.meta = dict(meta or {})
        self.marks = {}
        self.done = False
        self.reported = False
        self.on_word = None  # called once, with the model's first word

    def report(self):
        """The call's token counts, handed on once. reasoned: the answer began with reasoning, which
        the next turn does not send back, so the server finds nothing of this answer in its cache."""
        if self.usage and self.url is not None and not self.reported:
            self.reported = True
            reasoned = bool(self.reasoning) or self.content.lstrip().startswith("<think>")
            USAGE.report(self.url, {**self.usage, "reasoned": reasoned, **({"refused": self.refused} if self.refused else {})}, self.meta)

    def mark(self, name, now):
        if self.on_word is not None:
            told, self.on_word = self.on_word, None
            told()
        begun = name + "_start" not in self.marks
        self.marks.setdefault(name + "_start", now)
        self.marks[name + "_end"] = now
        if begun and "sent" in self.meta:
            TIMELINE.report({**self.meta, **self.marks}, over=False)

    def observe(self, event):
        now = time.time()
        for line in event.split(b"\n"):
            if not line.startswith(b"data:") or not line[5:].strip():
                continue  # a comment (": OPENROUTER PROCESSING") says that the server lives, not that it answers
            self.marks.setdefault("first", now)
            if line[5:].strip() == b"[DONE]":
                self.report()  # at once: the client closes the stream right after [DONE]
                continue
            try:
                data = json.loads(line[5:])
                usage = usage_of(data)
                self.refused = refused_by(data) or self.refused  # may come in a piece after the usage
                if usage:
                    # A server may count one call in two events (Strata: the timings with the
                    # answer's last piece, then the usage on its own) or in every piece as it
                    # grows: the last figures are the call's, and they are handed on once.
                    self.usage = {**(self.usage or {}), **{key: value for key, value in usage.items() if value is not None}}
                choice = (data.get("choices") or [{}])[0]
            except (ValueError, AttributeError, IndexError):
                continue
            delta = choice.get("delta") or {}
            reasoning = delta.get("reasoning_content") or delta.get("reasoning")
            if isinstance(reasoning, str) and reasoning:
                self.reasoning.append(reasoning)
                self.mark("think", now)
            if isinstance(delta.get("content"), str) and delta["content"]:
                self.content += delta["content"]
                self.mark("think" if self.think_open() else "write", now)
            if delta.get("tool_calls") or delta.get("function_call"):
                self.acting = True
                self.mark("write", now)

    def finish(self):
        """The call is over: its place on the turn's timeline."""
        self.report()  # a stream that ended without [DONE]
        if self.done or "sent" not in self.meta:
            return
        self.done = True
        keep_slot(self.meta, self.usage)
        TIMELINE.report({**self.meta, **self.marks, "end": time.time(),
                         **({"cached": self.usage.get("cached"), "fresh": self.usage.get("fresh"),
                             "prompt": self.usage.get("prompt")} if self.usage else {})})

    def think_open(self):
        # llama.cpp with reasoning_format "none" streams the reasoning inside <think> in content.
        text = self.content.lstrip()
        return text.startswith("<think>") and "</think>" not in text

    def thinking(self):
        return not self.acting and (self.think_open() or (bool(self.reasoning) and not self.content.strip()))

    def reasoning_text(self):
        text = "".join(self.reasoning) if self.reasoning else self.content.lstrip()[len("<think>"):]
        return text if len(text) <= REASONING_KEPT else "…" + text[-REASONING_KEPT:]


def continuation(body, state):
    """The request that goes on after a stopped reasoning, as STOP says."""
    mode = STOP["mode"]
    if mode == "auto":
        mode = "prefill" if state.think_open() else "message"
    messages = list(body.get("messages") or [])
    if mode == "prefill":
        # The model's answer so far, its reasoning closed: the server holds all of it in its cache
        # already and continues the same answer (llama.cpp does, unless --no-prefill-assistant).
        so_far = state.content.rstrip() if state.think_open() else "<think>\n" + "".join(state.reasoning).rstrip()
        return {**body, "messages": [*messages, {"role": "assistant", "content": so_far + "\n\n" + STOP["close"] + "\n</think>\n\n"}]}
    note = STOP["note"].replace("{reasoning}", state.reasoning_text())
    body = {**body, "messages": [*messages, {"role": "user", "content": note}]}
    return body if mode == "message" else thinking_off(body)


def thinking_off(body):
    """Thinking off in each server's dialect (the "disable" way)."""
    body = dict(body)
    if "reasoning_effort" in body:
        body["reasoning_effort"] = "none"
    if isinstance(body.get("chat_template_kwargs"), dict):
        body["chat_template_kwargs"] = {**body["chat_template_kwargs"], "enable_thinking": False}
    if body.get("reasoning") is True:
        body.pop("reasoning")
    elif isinstance(body.get("reasoning"), dict):
        body["reasoning"] = {"enabled": False}
    return body


def slot_cache(request, body, meta):
    """At the gate, before the request leaves: the chat's cache saved or loaded back on the
    server's disk (sim_gui.engine.slot_keeper). Its time is the timeline's own span."""
    from sim_gui.engine.slot_keeper import KEEPER
    if not KEEPER.enabled:
        return
    started = time.time()
    try:
        done = KEEPER.before(request.url, body, dict(request.headers))
    except Exception:
        done = None
    if done:
        meta["keeper"] = done
        if "saved" in done or "restored" in done:
            meta["slot_cache"] = {key: done[key] for key in ("saved", "restored", "ms") if key in done}
            meta["slot_at"] = [started, time.time()]


def keep_slot(meta, usage):
    """The answer is in: the slot now holds this request's prompt and answer."""
    if meta and meta.get("keeper") and usage:
        from sim_gui.engine.slot_keeper import KEEPER
        try:
            KEEPER.after(meta["keeper"], usage)
        except Exception:
            pass


def lf(chunk, carry=b""):
    """A piece of an event stream with its line ends as LF, and what waits for the next piece. SSE
    lets a server end lines with CRLF (or CR): events are found by the blank line between them, so
    without this a CRLF server's whole answer would wait until its end. A CR at the very end of a
    piece waits, since the LF of the same line end may start the next one."""
    data = carry + chunk
    carry = b"\r" if data.endswith(b"\r") else b""
    if carry:
        data = data[:-1]
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n"), carry


def closing_think():
    chunk = {"id": "thinking-stop", "object": "chat.completion.chunk", "created": 0, "model": "",
             "choices": [{"index": 0, "delta": {"content": "\n</think>\n"}, "finish_reason": None}]}
    return b"data: " + json.dumps(chunk).encode() + b"\n\n"


class Redirected(ConnectionError):
    """The model's server sent a request on to another one. final: asking again changes nothing (model_retry.py)."""
    final = True


class NotAModel(ConnectionError):
    """A web page came where a model's answer was expected: a router, a network's sign-in, an address without its /v1. final:
    it was asked nine times over, and the chat said "No generations found in stream"."""
    final = True


def page_instead(request, response) -> bool:
    return response.status_code == 200 and to_a_model(request) and response.headers.get("content-type", "").lower().startswith("text/html")


def not_a_model(request) -> NotAModel:
    from agent_sim.core.model_retry import WEB_PAGE
    return NotAModel(f"{request.url.copy_with(query=None, fragment=None, username=None, password=None)} {WEB_PAGE}")


REDIRECTED = {"told": lambda detail: None}  # the chat hears where its words did not go


def to_a_model(request) -> bool:
    return request.method == "POST" and request.url.path.rstrip("/").endswith((*GENERATION_PATHS, "/embeddings", "/api/chat", "/api/generate"))


def next_there(request, response):
    """The request a server asks to repeat at another path of its own; None when it answered. The user chose a server, and
    the locks look at its address: to another one nothing goes on."""
    following = getattr(response, "next_request", None)
    if following is None:
        return None

    def origin(url):
        return url.scheme, url.host.lower(), url.port or {"http": 80, "https": 443}.get(url.scheme)
    first, then = origin(request.url), origin(following.url)
    if first == then:
        return following
    detail = " → ".join(f"{scheme}://{host}:{port}" for scheme, host, port in (first, then))
    REDIRECTED["told"](detail)
    raise Redirected(f"The model server sent the request on to another address ({detail}). It was not sent there. If the server has "
                     "moved, change its address in Settings -> Connection.")


def install(gate=None, *, claude_cache=True):
    """Wrap the HTTP clients that model requests go through: httpx, and httpx2, the fork the
    OpenAI client 3.x uses. claude_cache: cache marks in the requests to Anthropic. With a gate, a streamed answer holds it until its response is
    closed. Streamed answers can have their thinking cut."""
    import importlib

    rejected = set()  # one worker per chat, shared by both HTTP libraries
    for name in ("httpx", "httpx2"):
        try:
            module = importlib.import_module(name)
        except ImportError:
            continue
        patch(module, gate, claude_cache=claude_cache, rejected=rejected)


def patch(httpx, gate, *, claude_cache=True, rejected=None):
    """httpx is the module to wrap; httpx2 has the same API."""
    if rejected is None:
        rejected = set()
    if getattr(httpx.Client.send, "_model_gate", None) is not None:
        return
    plain_sync, plain_async = httpx.Client.send, httpx.AsyncClient.send
    from sim_gui.engine.secret_mask import MASK
    from sim_gui.engine import claude_messages
    from sim_gui.engine.lock_exit import EXIT

    # Every request below goes out through these two: a model that is not to see the secrets gets
    # placeholders in their place (secret_mask.py). So does one that is not to see the hosts of a
    # security program, and its answer has those back before anything here reads it.
    # Before that, the content of closed files is taken out (Settings -> Locks), of every request.
    def sync_send(self, request, *args, **kwargs):
        sign(request)
        request = EXIT.request(httpx, request, agent_key())
        request, hosts = MASK.masked(httpx, request)
        target = claude_messages.request_for(httpx, request, rejected, cache=claude_cache)
        if model := target is not request or to_a_model(target):
            kwargs["follow_redirects"] = False
        response = plain_sync(self, target, *args, **kwargs)
        for _step in range(5 if model else 0):
            try:
                following = next_there(target, response)
            except Redirected:
                response.close()
                raise
            if following is None:
                break
            response.close()
            response = plain_sync(self, following, *args, **kwargs)
        if page_instead(target, response):
            response.close()
            raise not_a_model(target)
        if target is not request and response.status_code == 400:
            response.read()
            retry = claude_messages.retry_for_binding(httpx, target, response, rejected)
            if retry is not None:
                response.close()
                response = plain_sync(self, retry, *args, **kwargs)
        if target is not request:
            response = claude_messages.response_for(httpx, response, kwargs.get("stream"))
        return MASK.response(httpx, response, hosts, kwargs.get("stream")) if hosts else response

    async def async_send(self, request, *args, **kwargs):
        sign(request)
        if EXIT.on:
            request = await asyncio.to_thread(EXIT.request, httpx, request, agent_key())
        request, hosts = MASK.masked(httpx, request)
        target = claude_messages.request_for(httpx, request, rejected, cache=claude_cache)
        if model := target is not request or to_a_model(target):
            kwargs["follow_redirects"] = False
        response = await plain_async(self, target, *args, **kwargs)
        for _step in range(5 if model else 0):
            try:
                following = next_there(target, response)
            except Redirected:
                await response.aclose()
                raise
            if following is None:
                break
            await response.aclose()
            response = await plain_async(self, following, *args, **kwargs)
        if page_instead(target, response):
            await response.aclose()
            raise not_a_model(target)
        if target is not request and response.status_code == 400:
            await response.aread()
            retry = claude_messages.retry_for_binding(httpx, target, response, rejected)
            if retry is not None:
                await response.aclose()
                response = await plain_async(self, retry, *args, **kwargs)
        if target is not request:
            response = claude_messages.response_for(httpx, response, kwargs.get("stream"))
        return MASK.response(httpx, response, hosts, kwargs.get("stream")) if hosts else response

    class Spliced(httpx.AsyncByteStream):
        def __init__(self, client, request, body, upstream, meta=None, on_word=None):
            self.client, self.request, self.body, self.upstream, self.on_word = client, request, body, upstream, on_word
            self.extra = None
            self.owner = agent_key()  # whose answer this is: a stop is meant for one agent
            self.main = self.owner is None and not GOAL_CHECK.get() and not summarizing()
            self.meta = meta or {}
            self.follows, self.reading, self.read = [], None, False
            # Foreign scripts in the answer (Settings -> Generation); a goal check and a summary
            # of the conversation are the app's own reading, not the user's.
            from sim_gui.engine.script_guard import GUARD
            self.cleaner = None if GOAL_CHECK.get() or summarizing() else GUARD.cleaner(body, self.owner)

        async def __aiter__(self):
            if self.read:
                # The OpenAI client goes over what is left of a stream once more after the answer's end: no second call.
                async for chunk in self.upstream:
                    yield chunk
                return
            self.read = True
            state, buffer, pending = StreamState(self.request.url, self.meta), b"", None
            state.on_word = self.on_word
            source = self.flow(state, buffer, pending)
            try:
                async for chunk in (self.clean(source) if self.cleaner else source):
                    yield chunk
            finally:
                state.finish()
                if self.on_word is not None:
                    self.on_word()
                if self.main:
                    LAST_MAIN["answer"] = (self.cleaner.answer() if self.cleaner and self.cleaner.cuts
                                           else state.content + getattr(self, "rest_content", ""))

        async def clean(self, source):
            """The answer without the words of a script its reader does not use: cut right before
            one, it goes on by a second request, and the engine reads one unbroken answer."""
            cleaner, stream, buffer, rest_state, slip = self.cleaner, source, b"", None, None
            carry = b""
            try:
                while True:
                    async for chunk in stream:
                        chunk, carry = lf(chunk, carry)
                        buffer += chunk
                        while slip is None and b"\n\n" in buffer:
                            event, buffer = buffer.split(b"\n\n", 1)
                            if rest_state is not None:
                                rest_state.observe(event)
                            events, slip = cleaner.event(event)
                            for one in events:
                                yield one + b"\n\n"
                        if slip is not None:
                            break
                    if slip is None:
                        if buffer:
                            yield buffer
                        return
                    # Cut: what was being read is closed, and a request goes on from what was let through.
                    if stream is source:
                        await source.aclose()
                        await self.upstream.aclose()
                        if self.extra is not None:
                            await self.extra.aclose()
                    else:
                        await self.follows[-1].aclose()
                    if rest_state is not None:
                        rest_state.finish()
                    headers = {key: value for key, value in self.request.headers.items() if key.lower() != "content-length"}
                    response = None
                    for way in cleaner.ways():
                        follow = httpx.Request("POST", self.request.url, headers=headers, json=cleaner.follow(slip, way))
                        response = await async_send(self.client, follow, stream=True)
                        if response.status_code == 200:
                            break
                        await response.aclose()
                        response = None
                    if response is None:
                        for one in cleaner.failed(slip):
                            yield one + b"\n\n"
                        return
                    cleaner.went_on(slip)
                    self.follows.append(response)
                    rest_state = StreamState(self.request.url, {**self.meta, "cause": "", "sent": time.time()})
                    stream, buffer, slip = response.stream, b"", None
            finally:
                if rest_state is not None:
                    rest_state.finish()

        async def flow(self, state, buffer, pending):
            chunks = self.upstream.__aiter__()
            inner = self.flowing(state, buffer, pending, chunks)
            try:
                async for chunk in inner:
                    yield chunk
            finally:
                # Closed before its end (the answer was cut): no read of the stream is left behind.
                if self.reading is not None and not self.reading.done():
                    self.reading.cancel()
                await inner.aclose()

        async def flowing(self, state, buffer, pending, chunks):
            carry = b""
            while True:
                if pending is None:
                    pending = self.reading = asyncio.ensure_future(chunks.__anext__())
                # Waiting in short steps lets a stop apply even while the model is slow.
                done, _ = await asyncio.wait({pending}, timeout=0.2)
                if done:
                    try:
                        chunk = pending.result()
                    except StopAsyncIteration:
                        break
                    pending = None
                    chunk, carry = lf(chunk, carry)
                    buffer += chunk
                    while b"\n\n" in buffer:
                        event, buffer = buffer.split(b"\n\n", 1)
                        state.observe(event)
                        yield event + b"\n\n"
                if not (THINKING.at and state.thinking() and THINKING.take(self.owner)):
                    continue
                state.marks["stopped"] = time.time()  # the reasoning the user stopped ends here
                if pending is not None:
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                await self.upstream.aclose()
                if state.think_open():
                    yield closing_think()
                headers = {key: value for key, value in self.request.headers.items() if key.lower() != "content-length"}
                self.extra = await self.go_on(httpx.Request("POST", self.request.url, headers=headers, json=continuation(self.body, state)))
                THINKING.on_cut(self.owner)
                rest_state, rest_buffer = StreamState(self.request.url, {**self.meta, "cause": "", "stopped": True,
                                                                         "sent": time.time()}), b""
                rest_carry = b""
                async for rest in self.extra.stream:
                    piece, rest_carry = lf(rest, rest_carry)
                    rest_buffer += piece
                    while b"\n\n" in rest_buffer:
                        event, rest_buffer = rest_buffer.split(b"\n\n", 1)
                        rest_state.observe(event)
                    self.rest_content = "\n</think>\n" + rest_state.content
                    yield rest
                rest_state.finish()  # the answer that went on after the stop
                return
            if buffer:
                state.observe(buffer)
                yield buffer

        async def go_on(self, request):
            """The answer after the stopped reasoning. A server with too many requests or too busy is
            asked again after a pause, as for any request; any other refusal is the turn's error."""
            from agent_sim.core import model_retry
            tries = 0
            while True:
                response = await async_send(self.client, request, stream=True)
                if getattr(response, "status_code", 200) < 400:
                    return response
                await response.aread()
                await response.aclose()
                await model_retry.apause(refusal(response), tries)
                tries += 1

        async def aclose(self):
            await self.upstream.aclose()
            if self.extra is not None:
                await self.extra.aclose()
            for response in self.follows:
                await response.aclose()

    class Watched(httpx.SyncByteStream):
        """A streamed answer read in a thread: passed through unchanged, its usage reported."""

        def __init__(self, request, upstream, meta=None, on_word=None):
            self.request, self.upstream, self.meta, self.on_word = request, upstream, meta or {}, on_word
            self.read = False

        def __iter__(self):
            if self.read:  # as above: what is left, not a second call
                yield from self.upstream
                return
            self.read = True
            state, buffer, carry = StreamState(self.request.url, self.meta), b"", b""
            state.on_word = self.on_word
            try:
                for chunk in self.upstream:
                    piece, carry = lf(chunk, carry)
                    buffer += piece
                    while b"\n\n" in buffer:
                        event, buffer = buffer.split(b"\n\n", 1)
                        state.observe(event)
                    yield chunk
                if buffer:
                    state.observe(buffer)
            finally:
                state.finish()
                if self.on_word is not None:
                    self.on_word()

        def close(self):
            self.upstream.close()

    def answered(request, response, meta=None):
        """A whole (unstreamed) answer carries its usage in the body."""
        try:
            if response.status_code == 200:
                usage = usage_of(response.json())
                USAGE.report(request.url, usage, meta)
                keep_slot(meta, usage)
                if meta and "sent" in meta:
                    TIMELINE.report({**meta, "first": time.time(), "write_start": meta["sent"], "write_end": time.time(),
                                     "end": time.time(), **({"cached": usage.get("cached"), "fresh": usage.get("fresh"),
                                                              "prompt": usage.get("prompt")} if usage else {})})
        except Exception:
            pass

    def unanswered(meta, status=None):
        """A request without an answer on the turn's timeline: refused (0: the server is not there), or, with no status,
        stopped by the user while the server was still reading it."""
        if status is not None and "cause" in meta:
            refused_unread()
        TIMELINE.report({**meta, **({} if status is None else {"refused": status}), "end": time.time()})

    facts = call_facts

    def send(self, request, *args, **kwargs):
        if not generation(request) or not is_main(request) or side_request():
            return sync_send(self, request, *args, **kwargs)
        body = None
        try:
            request, body = with_overrides(httpx, request, json.loads(request.content) if request.content else None)
        except ValueError:
            pass
        ask_route(request)
        meta = facts(body)
        queued = time.time()
        TIMELINE.report({**meta, "waits": queued}, over=False)
        release = gate.acquire() if gate else (lambda: None)
        slot_cache(request, body, meta)
        meta["sent"] = time.time()
        waited = meta["slot_at"][0] if meta.get("slot_at") else meta["sent"]
        if waited - queued > 0.05:
            # Waited for another request to the model (the cache saved or loaded back has its own span).
            meta["queued"] = [queued, waited]
        TIMELINE.report(meta, over=False)
        told = WAITING.tell if WAITING.follow(request, WAITING.leaves) else None
        try:
            response = sync_send(self, request, *args, **kwargs)
        except BaseException as error:
            if told:
                told()
            unanswered(meta, 0 if isinstance(error, httpx.TransportError) else None)
            release()
            raise
        if response.status_code >= 400:
            unanswered(meta, response.status_code)
        watched = kwargs.get("stream") and response.status_code == 200 and isinstance(response.stream, httpx.SyncByteStream)
        if told:
            told("heard" if watched else "")
        if not kwargs.get("stream"):
            release()
            answered(request, response, meta)
            return response
        if watched:
            response.stream = Watched(request, response.stream, meta, told)
        close = response.close

        def closing():
            try:
                close()
            finally:
                release()
        response.close = closing
        weakref.finalize(response, release)
        return response

    async def asend(self, request, *args, **kwargs):
        # Another model's server (one the agent consults) neither waits at the gate nor takes
        # the parameters meant for the chat's own model.
        if not generation(request) or not is_main(request) or side_request():
            return await async_send(self, request, *args, **kwargs)
        try:
            body = json.loads(request.content) if request.content else None
        except ValueError:
            body = None
        request, body = with_overrides(httpx, request, body)
        streamed = kwargs.get("stream") and isinstance(body, dict) and body.get("stream")
        if streamed:
            # Raw bytes are spliced, so the body must arrive uncompressed.
            request.headers["Accept-Encoding"] = "identity"
        ask_route(request)
        remember(request, body)
        meta = facts(body)
        queued = time.time()
        TIMELINE.report({**meta, "waits": queued}, over=False)
        release = await gate.acquire_async() if gate else (lambda: None)
        from sim_gui.engine.slot_keeper import KEEPER
        if KEEPER.enabled:
            try:
                await asyncio.to_thread(slot_cache, request, body, meta)
            except BaseException:
                release()
                raise
        meta["sent"] = time.time()
        waited = meta["slot_at"][0] if meta.get("slot_at") else meta["sent"]
        if waited - queued > 0.05:
            # Waited for another request to the model (the cache saved or loaded back has its own span).
            meta["queued"] = [queued, waited]
        TIMELINE.report(meta, over=False)
        told = WAITING.tell if WAITING.follow(request, WAITING.aleaves) else None
        try:
            response = await async_send(self, request, *args, **kwargs)
        except BaseException as error:
            if told:
                told()
            unanswered(meta, 0 if isinstance(error, httpx.TransportError) else None)
            release()
            raise
        if response.status_code >= 400:
            unanswered(meta, response.status_code)
        spliced = streamed and response.status_code == 200 and isinstance(response.stream, httpx.AsyncByteStream)
        if told:
            told("heard" if spliced else "")
        if not kwargs.get("stream"):
            release()
            answered(request, response, meta)
            if not GOAL_CHECK.get() and agent_key() is None and LAST_MAIN.get("body") is body:
                try:  # an answer that was not streamed was read whole already
                    message = (response.json().get("choices") or [{}])[0].get("message") or {}
                    LAST_MAIN["answer"] = str(message.get("content") or "")
                except Exception:
                    pass
            return response
        if spliced:
            response.stream = Spliced(self, request, body, response.stream, meta, told)
        aclose = response.aclose

        async def closing():
            try:
                await aclose()
            finally:
                release()
        response.aclose = closing
        weakref.finalize(response, release)
        return response

    send._model_gate = asend._model_gate = gate
    httpx.Client.send = send
    httpx.AsyncClient.send = asend
