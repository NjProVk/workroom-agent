"""Bounded in-process delegation, disabled until the operator enables it in chat."""
from __future__ import annotations

from agent_sim.core.i18n import t

import asyncio
import json
import re
import threading
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

import yaml
from agent_sim.core.debug import ignored as _ignored

DELEGATION_TOOLS = {"delegate_task", "list_subagents", "cancel_subagent", "subagent_output", "continue_subagent"}
ALL_AGENT_DISALLOWED_TOOLS = DELEGATION_TOOLS | {
    "ask_user", "enter_plan_mode", "exit_plan_mode", "task_stop", "task_output", "task_wait",
}
_definition: ContextVar = ContextVar("subagent_definition", default=None)
# The OpenRouter conversation id of the subagent run going on (see with_session).
_job_session: ContextVar = ContextVar("subagent_session_id", default="")
# Model calls a subagent may make before it is stopped. A subagent does real work (dozens or
# hundreds of tool calls), so the default is generous; 0 in SubagentManager.max_turns means none.
DEFAULT_MAX_TURNS = 1000
UNLIMITED_RECURSION = 10 ** 9
# What a subagent reads before the operator's own words: its task came from another agent.
OPERATOR_NOTE = ("This message is from the human user, who is watching your work; it is not from the agent that "
                 "gave you the task. Where the two differ, follow the user.")


def with_session(llm, session_id: str):
    """The client for one subagent conversation: its own OpenRouter id (session_id, prompt_cache_key
    and the X-Session-Id header) in place of its parent's, so the provider keeps each conversation's
    cache apart. A client that sends no such id (another server) is returned as it is."""
    body = dict(getattr(llm, "extra_body", None) or {})
    headers = dict(getattr(llm, "default_headers", None) or {})
    if not session_id or not (body.get("session_id") or headers.get("X-Session-Id")):
        return llm
    for key in ("session_id", "prompt_cache_key"):
        if key in body:
            body[key] = session_id
    if "X-Session-Id" in headers:
        headers["X-Session-Id"] = session_id
    own = llm.model_copy(update={"extra_body": body, "default_headers": headers or None})
    if "X-Session-Id" in headers and hasattr(own, "validate_environment"):
        # The OpenAI clients keep the headers they were made with: new ones carry the new id.
        for name in ("client", "async_client", "root_client", "root_async_client"):
            if hasattr(own, name):
                setattr(own, name, None)
        own.validate_environment()
    return own


def recursion_limit_for(graph, turns: int) -> int:
    """LangGraph counts graph steps, not model calls: one round goes through the model node,
    the tools node and every middleware node, so the limit is turns times the nodes per round."""
    if not turns or turns <= 0:
        return UNLIMITED_RECURSION
    nodes = [name for name in getattr(graph, "nodes", {}) if not str(name).startswith("__")]
    # Two rounds of slack: the run itself stops at its last allowed model call.
    return (turns + 2) * max(2, len(nodes)) + 5


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content).strip()
    return json.dumps(content, ensure_ascii=False)


# A request the server refused for being longer than the model's context, in the words servers use.
TOO_LONG = ("context length", "context_length", "maximum context", "context window", "prompt is too long",
            "input is too long", "too many tokens", "reduce the length", "context size", "context_size",
            "maximum number of tokens allowed")
# The limit such a refusal names, in the words servers use.
LIMITS = [re.compile(words, re.I) for words in (
    r"maximum context length (?:is|of) (\d[\d,._]*)", r"(?:available )?context (?:size|window|length)\D{0,40}?(\d[\d,._]*)",
    r"tokens? > (\d[\d,._]*)", r"maximum number of tokens allowed\D{0,10}(\d[\d,._]*)", r"[\"']n_ctx[\"']: ?(\d+)",
    r"(?:limit|maximum)(?: is| of|:)? (\d[\d,._]*) tokens")]


def named_limit(error) -> int | None:
    """The number of tokens the server says it holds, from its refusal of a longer request."""
    for words in LIMITS:
        found = words.search(str(error))
        if found:
            limit = int(re.sub(r"\D", "", found[1]))
            if limit >= 512:
                return limit
    return None


def too_long(error) -> bool:
    from agent_sim.core.model_retry import _status
    return _status(error) in (None, 400, 413) and any(words in str(error).lower() for words in TOO_LONG)


def stopped_report(state, turns: int, earlier: int = 0, why: str = "") -> str:
    """What a subagent did before its step limit (or why) stopped it, so the parent can carry on.
    earlier: messages from before a follow-up, which this run did not do."""
    messages = list((state or {}).get("messages") or [])
    messages = messages[earlier:] if len(messages) > earlier else messages
    # Calls that ran: the last call's request for more tools is stopped before they run. A message
    # from the operator arrives in a tool result's place and is no call of the subagent's.
    calls = [getattr(message, "name", None) or "tool" for message in messages
             if getattr(message, "type", "") == "tool" and getattr(message, "name", None) != "user_steering"]
    last = next((_text_of(message.content) for message in reversed(messages)
                 if getattr(message, "type", "") == "ai" and _text_of(message.content).strip()), "")
    lines = [f"[The subagent {why or f'used all {turns} model calls allowed'} and stopped before finishing. "
             "Its task may be incomplete: check what is done before relying on it, and delegate the rest "
             "as a narrower task or finish it yourself.]"]
    if calls:
        counts = {}
        for name in calls:
            counts[name] = counts.get(name, 0) + 1
        lines.append("Tool calls that ran: " + ", ".join(f"{name} ×{count}" for name, count in counts.items()))
    if last:
        lines.append("Its last message:\n" + last[-6000:])
    return "\n\n".join(lines)


@dataclass(frozen=True)
class AgentDefinition:
    name: str
    description: str
    prompt: str
    tools: tuple[str, ...] = ()
    disallowed_tools: tuple[str, ...] = ()
    model: str = "inherit"
    max_turns: int = DEFAULT_MAX_TURNS
    permission_mode: str = "inherit"  # the agent's own, or a stricter one
    effort: str | int | None = None
    mcp_servers: tuple[str, ...] = ()
    hooks: dict = field(default_factory=dict)
    skills: tuple[str, ...] = ()
    initial_prompt: str = ""
    background: bool = False


def load_agent_definitions(directory: str | Path | None = None) -> dict[str, AgentDefinition]:
    """Load project-owned YAML metadata and prompts without importing agent code."""
    from agent_sim.core.permissions import MODES

    root = (Path(directory) if directory else Path(__file__).resolve().parent.parent / "models" / "agents").resolve()
    definitions = {}
    if not root.is_dir():
        return definitions
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or not folder.resolve().is_relative_to(root):
            continue
        metadata, prompt_path = folder / "meta.yaml", folder / "prompt.md"
        if not metadata.is_file() or not prompt_path.is_file():
            continue
        if not metadata.resolve().is_relative_to(root) or not prompt_path.resolve().is_relative_to(root):
            raise ValueError(f"Agent definition must remain inside {root}: {folder.name}")
        raw = yaml.safe_load(metadata.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError(f"Agent metadata must be a mapping: {folder.name}")
        description = str(raw.get("description", "")).strip()
        prompt = prompt_path.read_text(encoding="utf-8").strip()
        if not description or not prompt:
            raise ValueError(f"Agent requires description and nonempty prompt: {folder.name}")
        turns = raw.get("max_turns", raw.get("maxTurns", DEFAULT_MAX_TURNS))
        if isinstance(turns, bool) or not isinstance(turns, int) or turns <= 0:
            raise ValueError(f"max_turns must be a positive integer: {folder.name}")
        mode = raw.get("permission_mode", raw.get("permissionMode", "inherit"))
        if mode not in MODES | {"inherit"}:
            raise ValueError(f"Unknown permission mode for {folder.name}: {mode}")
        if raw.get("isolation") not in (None, "", "none"):
            raise ValueError("Worktree isolation requires an explicit workspace adapter; it is not silently emulated.")

        def sequence(key, alias=""):
            value = raw.get(key, raw.get(alias, [])) or []
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise ValueError(f"{key} must be a list of names: {folder.name}")
            return tuple(value)

        hooks = raw.get("hooks") or {}
        if not isinstance(hooks, dict):
            raise ValueError(f"hooks must be a mapping: {folder.name}")
        background = raw.get("background", False)
        if not isinstance(background, bool):
            raise ValueError(f"background must be boolean: {folder.name}")
        definitions[folder.name] = AgentDefinition(
            folder.name, description, prompt, sequence("tools"), sequence("disallowed_tools", "disallowedTools"),
            str(raw.get("model") or "inherit"), turns, mode, raw.get("effort"),
            sequence("mcp_servers", "mcpServers"), hooks, sequence("skills"),
            str(raw.get("initial_prompt", raw.get("initialPrompt", ""))), background)
    return definitions


def select_agent_tools(tools, definition: AgentDefinition | None):
    from agent_sim.core.permissions import filter_denied_tools

    selected = []
    for tool in tools:
        if tool.name in ALL_AGENT_DISALLOWED_TOOLS:
            continue
        if definition:
            if definition.tools and not any(fnmatchcase(tool.name, pattern) for pattern in definition.tools):
                continue
            if any(fnmatchcase(tool.name, pattern) for pattern in definition.disallowed_tools):
                continue
            server = (getattr(tool, "metadata", None) or {}).get("mcp_server")
            if server and definition.mcp_servers and server not in definition.mcp_servers:
                continue
        selected.append(tool)
    return filter_denied_tools(selected)


class SubagentManager:
    def __init__(self, llm, tools, max_concurrent=2, timeout=3600, max_steps=DEFAULT_MAX_TURNS):
        self.llm = llm
        self.tools = [tool for tool in tools if tool.name not in ALL_AGENT_DISALLOWED_TOOLS]
        self.definitions = load_agent_definitions()
        self.enabled = False
        # timeout: seconds, 0 or None for none. max_steps: model calls of a run without a definition.
        self.max_concurrent, self.timeout, self.max_steps = max_concurrent, timeout, max_steps
        # Set by the operator for every subagent, over the definitions' own max_turns; 0 means no limit.
        self.max_turns = None
        # Tools every subagent gets whatever its definition lists, such as a way to ask the parent.
        self.extra_tools = []
        self.extra_prompt = ""  # what the subagent is told about those tools
        # The parent's skill catalogue: a subagent with load_skill must know which skills exist.
        self.skills_catalog = ""
        # Called with (control, setup) once a run is built: its prompt, tools and limits.
        self.on_setup = None
        # Called with (job, "delivered" or "left", rows, steering, call_id) when the operator's
        # messages to a running subagent (steer) join its conversation, or its run ends before they
        # could. rows are {"key", "text"}; steering is the text the subagent reads and call_id the
        # id of the tool result that carries it (both empty for messages that were left).
        self.on_steering = None
        # A run's conversation is kept within its model's context as the main agent's is: compacted
        # as it nears the limit (compaction None: as the main agent's, by Settings), or results too
        # large for what is left shown shorter. context_limit: its model's context in tokens, or a
        # callable; none: the main model's.
        self.compaction = None
        self.context_limit = None
        # Finished conversations are kept under the session folder, so a parent can continue one.
        self.store_name = "subagents"
        self.continue_hint = 'continue_subagent(subagent_id="{id}", message=...)'
        self.jobs = {}
        self._lock = threading.RLock()

    def context_tokens(self) -> int:
        """The subagent model's context in tokens: as the operator says, else the main model's."""
        from agent_sim.core.config import get_settings
        limit = self.context_limit() if callable(self.context_limit) else self.context_limit
        return int(limit or getattr(get_settings(), "model_context_tokens", 0) or 200_000)

    def turns_for(self, definition) -> int:
        if self.max_turns is not None:
            return int(self.max_turns)
        return definition.max_turns if definition else int(self.max_steps or 0)

    def set_enabled(self, enabled):
        with self._lock:
            self.enabled = enabled
            jobs = list(self.jobs.values())
        if not enabled:
            for job in jobs:
                if job["status"] == "running":
                    job["control"].request_cancel()
                    if not job["loop"].is_closed():
                        job["loop"].call_soon_threadsafe(job["task"].cancel)

    def status(self):
        with self._lock:
            return [{"id": job["id"], "name": job["name"], "status": job["status"], "run": job.get("run", 1)}
                    for job in self.jobs.values()]

    # -- a finished subagent's conversation, kept so the parent can continue it ---------------

    def _conversation_path(self, identifier):
        from agent_sim.core.tool_results import get_session_dir
        if not identifier or not all(c.isalnum() for c in identifier):
            return None
        return get_session_dir() / "subagent-conversations" / self.store_name / f"{identifier}.json"

    def _job_for(self, control):
        with self._lock:
            return next((job for job in self.jobs.values() if job.get("control") is control), None)

    def _remember(self, control, messages):
        """Keep the run's whole conversation: in memory, and on disk for a later engine."""
        job = self._job_for(control)
        if job is None or not messages:
            return
        job["messages"] = list(messages)
        path = self._conversation_path(job["id"])
        if path is None:
            return
        try:
            from langchain_core.messages import messages_to_dict
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"id": job["id"], "name": job["name"], "agent": job.get("agent", ""),
                                             "brief": job.get("brief", ""), "run": job.get("run", 1),
                                             "session_id": job.get("session_id", ""),
                                             "messages": messages_to_dict(job["messages"])}, ensure_ascii=False, default=str),
                                 encoding="utf-8")
            temporary.replace(path)
        except (OSError, TypeError, ValueError):
            pass

    def _recall(self, identifier):
        path = self._conversation_path(identifier)
        if path is None or not path.is_file():
            return None
        try:
            from langchain_core.messages import messages_from_dict
            saved = json.loads(path.read_text(encoding="utf-8"))
            saved["messages"] = messages_from_dict(saved.get("messages") or [])
            return saved
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def can_continue(self, identifier):
        with self._lock:
            job = self.jobs.get(identifier)
        return bool(job and job.get("messages")) or self._recall(identifier) is not None

    # -- the operator writes to a subagent while it works --------------------------------------

    def steer(self, identifier, text, key=""):
        """A message from the operator for a running subagent. It waits for the run's next step
        boundary (its tools returned, the model not asked again yet) and joins the conversation
        there the way steering joins the main agent's: as a tool result at the end, nothing before
        it rewritten. False when no run of that subagent takes messages now. key names the
        message: to take it back (take_back) and to tell which ones on_steering speaks of."""
        text = str(text or "").strip()
        with self._lock:
            job = self.jobs.get(str(identifier or ""))
            if not text or job is None or job.get("status") != "running" or not job.get("inbox_open"):
                return False
            job["inbox"].append({"key": str(key or ""), "text": text})
        return True

    def take_back(self, identifier, key):
        """The operator took a waiting message back: True when it had not reached the subagent."""
        with self._lock:
            job = self.jobs.get(str(identifier or "")) or {}
            row = next((row for row in job.get("inbox") or [] if row["key"] == str(key or "")), None)
            if row is not None:
                job["inbox"].remove(row)
        return row is not None

    def _waiting(self, control, closing=False):
        """The operator's messages waiting for this run, taken for its conversation. closing: the
        run is about to end; with none waiting it takes no more, so none arrives unnoticed."""
        with self._lock:
            job = self._job_for(control)
            if job is None:
                return []
            rows, job["inbox"] = job.get("inbox") or [], []
            if closing and not rows:
                job["inbox_open"] = False
        return rows

    def _tell_steering(self, job, kind, rows, steering="", call_id=""):
        if self.on_steering is not None:
            try:
                self.on_steering(job, kind, rows, steering, call_id)
            except Exception as error:
                _ignored("core/subagents.py:steering", error)

    def _steered(self, control, rows, steering, call_id=""):
        """These messages are in the run's conversation now: kept for the parent's result, and the
        host is told."""
        job = self._job_for(control)
        if job is not None:
            job.setdefault("steered", []).extend(row["text"] for row in rows)
            self._tell_steering(job, "delivered", rows, steering, call_id)

    def _join_steering(self, control, messages, rows):
        """The run's conversation with the operator's messages at its end, and how many assistant
        messages that added (they are not model calls of the run)."""
        from agent_sim.core.run_control import apply_user_steering, format_user_steering

        def answers(items):
            return sum(getattr(message, "type", "") == "ai" for message in items)
        steering = format_user_steering([OPERATOR_NOTE + "\n\n" + "\n\n".join(row["text"] for row in rows)])
        conversation = apply_user_steering(list(messages), steering)
        self._steered(control, rows, _text_of(conversation[-1].content), str(conversation[-1].tool_call_id))
        return conversation, answers(conversation) - answers(messages)

    def _end_steering(self, job):
        """The run is over: it takes no more messages, and those still waiting never reached it."""
        with self._lock:
            job["inbox_open"] = False
            rows, job["inbox"] = job.get("inbox") or [], []
        if rows:
            self._tell_steering(job, "left", rows)

    async def _execute(self, task, control, history=None):
        from agent_sim.core.runtime import create_runtime_agent as create_agent
        from langchain_core.messages import HumanMessage
        from agent_sim.core.run_control import isolated_run_control
        from agent_sim.core.tool_errors import catch_tool_errors_middleware

        worker = with_session(self.llm.model_copy(), _job_session.get())
        worker._subagent_policy = None
        definition = _definition.get()
        if definition and definition.model != "inherit":
            worker = worker.model_copy(update={"model_name": definition.model})
        if definition and definition.effort is not None and "reasoning_effort" in type(worker).model_fields:
            worker = worker.model_copy(update={"reasoning_effort": definition.effort})
        prompt = (definition.prompt if definition else
                  "You are a subagent handling only the delegated task. Return findings, changes, validation and remaining limitations.")
        prompt += ("\nDo not create subagents or prompt the user. Obey inherited permission rules. "
                   "You have a separate conversation; report missing context to the parent.")
        if definition:
            prompt += "\n" + definition.initial_prompt
            if definition.skills:
                from agent_sim.core.skills import get_skill, load_skill_body
                for name in definition.skills:
                    skill = get_skill(name)
                    if skill is None:
                        raise ValueError(f"Unknown preload skill: {name}")
                    prompt += "\n\n" + load_skill_body(name)
        from agent_sim.core.permissions import filter_denied_tools
        tools = [tool for tool in select_agent_tools(self.tools, definition) if tool.name != "tool_search"]
        names = {tool.name for tool in tools}
        extra = [tool for tool in filter_denied_tools(self.extra_tools) if tool.name not in names]
        tools += extra
        if extra and self.extra_prompt:
            prompt += "\n" + self.extra_prompt
        skills = bool(self.skills_catalog) and any(tool.name == "load_skill" for tool in tools)
        if skills:
            prompt += "\n\n" + self.skills_catalog
        limit = self.context_tokens()
        control.ctx_limit = limit  # what a tool's result may take of it (tool_results.in_hand_limit)
        # Kept within its own model's context as the main agent's is (runtime.create_runtime_agent).
        graph = create_agent(
            model=worker, tools=tools,
            system_prompt=prompt,
            middleware=[catch_tool_errors_middleware()],
            ctx_limit=limit, compaction=self.compaction,
        )
        turns = self.turns_for(definition)
        limit = recursion_limit_for(graph, turns)
        # A continued subagent picks up its own conversation: everything it read and did.
        history = list(history or [])
        if self.on_setup is not None:
            try:
                from agent_sim.core.summarize import estimate_tokens
                self.on_setup(control, {"prompt": prompt, "tools": [tool.name for tool in tools], "skills": skills,
                                        "turns": turns, "recursion_limit": limit, "timeout": self.timeout or 0,
                                        "model": getattr(worker, "model_name", "") or getattr(worker, "model", ""),
                                        "continued": bool(history), "history": history,
                                        "history_tokens": estimate_tokens(history) if history else 0})
            except Exception as error:
                _ignored("core/subagents.py:304", error)
        earlier = sum(getattr(message, "type", "") == "ai" for message in history)
        control.reset_for_turn()
        state, made = None, 0
        conversation = [*history, HumanMessage(content=task)]
        try:
            from langgraph.errors import GraphRecursionError
            with isolated_run_control(control):
                # Run until the final answer. A message from the operator (steer) ends the stream at
                # a step boundary and the graph goes on from the same conversation with it at the end.
                while True:
                    rows = []
                    # The last state is kept, so a run stopped by its limit still reports its progress.
                    stream = graph.astream({"messages": conversation},
                                           config={"recursion_limit": limit}, stream_mode="values")
                    try:
                        async for state in stream:
                            messages = state.get("messages") or []
                            # The limit counts this run's model calls, not the ones before a follow-up
                            # (nor the operator's messages: earlier grows with each).
                            made = sum(getattr(message, "type", "") == "ai" for message in messages) - earlier
                            if turns > 0 and made >= turns and messages and getattr(messages[-1], "tool_calls", None):
                                # Its last allowed call asked for more tools: stop before they run.
                                return stopped_report(state, turns, len(history))
                            if messages and getattr(messages[-1], "type", "") != "ai":
                                # A step boundary: the tools returned (or the run only begins) and
                                # the model is not asked yet. Nothing is cut off by a message here.
                                rows = self._waiting(control)
                                if rows:
                                    break
                    except GraphRecursionError:
                        return stopped_report(state, turns, len(history))
                    finally:
                        await stream.aclose()
                    if not rows:
                        # The final answer. A message that came while it was written is answered
                        # before the run ends; one that finds no model call left is not delivered.
                        if turns > 0 and made >= turns:
                            break
                        rows = self._waiting(control, closing=True)
                        if not rows:
                            break
                    conversation, added = self._join_steering(control, state["messages"], rows)
                    earlier += added
                    state = {**state, "messages": conversation}
            content = state["messages"][-1].content
            text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
            from agent_sim.core.config import get_settings
            if len(text) > 20000 and getattr(get_settings(), "context_compression_enabled", False):
                from agent_sim.core.tool_results import get_session_dir
                path = get_session_dir() / "subagent-results" / f"{uuid.uuid4().hex}.txt"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                return text[:2000] + f"\n[Full subagent result: {path}]"
            return text
        except Exception as error:
            if not too_long(error):
                raise
            # A request still longer than the model's context: the parent gets what was done.
            return stopped_report(state, turns, len(history), why="'s conversation no longer fit its model's context")
        finally:
            if state:
                self._remember(control, state.get("messages"))
            control.finish()

    def _start(self, job, task, definition, history=None):
        """Run the job's next task, with its earlier conversation when it is a follow-up."""
        from agent_sim.core.run_control import RunControl, get_active_control
        from agent_sim.core.permissions import get_permission_context, isolated_permissions
        from agent_sim.core.hooks import isolated_hooks

        mode = definition.permission_mode if definition else "inherit"
        policy = get_permission_context().for_worker(None if mode == "inherit" else mode)
        control = RunControl()
        control.on_model_retry = getattr(get_active_control(), "on_model_retry", None)  # its waits are told where the parent's are
        if not job.get("session_id"):
            # Its own conversation id, made at random (never from the parent's); a follow-up keeps it.
            job["session_id"] = f"agent-sim-{uuid.uuid4().hex}"

        async def execute():
            token = _definition.set(definition)
            session_token = _job_session.set(job["session_id"])
            try:
                with isolated_permissions(policy), isolated_hooks(definition.hooks if definition else {}):
                    if history:
                        return await self._execute(task, control, history)
                    return await self._execute(task, control)
            finally:
                _job_session.reset(session_token)
                _definition.reset(token)
                self._end_steering(job)

        job.pop("user_cancelled", None)
        job.update(status="running", control=control, loop=asyncio.get_running_loop(), followup=task if history else "",
                   inbox=[], inbox_open=True, steered=[])
        operation = asyncio.create_task(execute())
        job["task"] = operation
        return operation

    async def _wait(self, job, operation, background):
        if background:
            async def monitor():
                return await self._finish_job(job, operation)
            job["monitor"] = asyncio.create_task(monitor())
            return f"Subagent {job['name']} started in background. task_id: {job['id']}. Use subagent_output to retrieve its result."
        return await self._finish_job(job, operation)

    async def delegate(self, task: str, name: str = "", agent: str = "", background: bool = False) -> str:
        definition = self.definitions.get(agent) if agent else None
        if agent and definition is None:
            return f"Unknown agent '{agent}'. Available definitions: {', '.join(self.definitions)}"
        with self._lock:
            if not self.enabled:
                return "Subagents are disabled. Only the human operator can enable them with /subagents True. Continue the task yourself."
            if not task.strip():
                return "Delegated task must not be empty."
            if sum(job["status"] == "running" for job in self.jobs.values()) >= self.max_concurrent:
                return "Subagent concurrency limit reached. Wait for an existing delegated call to finish."
            identifier = uuid.uuid4().hex[:12]
            job = {"id": identifier, "name": name[:80] or identifier, "agent": agent, "brief": task, "run": 1}
            self.jobs[identifier] = job
            operation = self._start(job, task, definition)
        return await self._wait(job, operation, background or bool(definition and definition.background))

    async def continue_job(self, identifier: str, message: str, background: bool = False) -> str:
        """The same subagent takes a follow-up: it keeps everything it read and did before."""
        identifier, message = str(identifier or "").strip(), str(message or "").strip()
        with self._lock:
            if not self.enabled:
                return "Subagents are disabled. Only the human operator can enable them with /subagents True. Continue the task yourself."
            if not message:
                return "The follow-up message must not be empty."
            job = self.jobs.get(identifier)
            if job is not None and job["status"] == "running":
                return f"Subagent {identifier} is still working. Wait for its result (subagent_output) before continuing it."
            history = (job or {}).get("messages")
            if not history:
                saved = self._recall(identifier)
                if saved is None or not saved["messages"]:
                    return (f"No kept conversation for subagent {identifier!r}. Start a new one with delegate_task "
                            "and give it the context it needs.")
                history = saved["messages"]
                if job is None:
                    job = {"id": identifier, "name": saved.get("name") or identifier, "agent": saved.get("agent", ""),
                           "brief": saved.get("brief", ""), "run": saved.get("run", 1), "status": "completed",
                           "session_id": saved.get("session_id", "")}
                    self.jobs[identifier] = job
            if sum(item["status"] == "running" for item in self.jobs.values()) >= self.max_concurrent:
                return "Subagent concurrency limit reached. Wait for an existing delegated call to finish."
            definition = self.definitions.get(job.get("agent")) if job.get("agent") else None
            job["run"] = job.get("run", 1) + 1
            operation = self._start(job, message, definition, history)
        return await self._wait(job, operation, background)

    async def _finish_job(self, job, operation):
        identifier = job["id"]
        try:
            result = await asyncio.wait_for(operation, self.timeout or None)
            job["status"] = "completed"
            if job.get("steered"):
                # The parent gave the task and did not see this: the report may differ from it.
                result += ("\n\n[While this subagent worked, the user wrote to it directly: "
                           + " | ".join(json.dumps(text[:1000], ensure_ascii=False) for text in job["steered"][-10:]) + "]")
            job["result"] = result
            hint = ("\n\n[This subagent keeps its conversation: to ask it more or give it the next step, call "
                    + self.continue_hint.format(id=identifier) + ".]") if job.get("messages") else ""
            return f"Subagent {job['name']} ({identifier}) completed:\n{result}{hint}"
        except asyncio.TimeoutError:
            job["status"] = "timeout"
            job["result"] = f"Subagent {identifier} stopped after {self.timeout} seconds. Do not assume its task completed."
            return job["result"]
        except asyncio.CancelledError:
            job["status"] = "cancelled"
            job["result"] = f"Subagent {identifier} was cancelled."
            if not self.enabled or job.get("user_cancelled"):
                return f"Subagent {identifier} was cancelled by the operator. Continue without repeating this delegation."
            raise
        except Exception as exc:
            job["status"] = "error"
            job["result"] = f"Subagent {identifier} failed: {type(exc).__name__}: {exc}"
            return job["result"]
        finally:
            with self._lock:
                finished = [key for key, item in self.jobs.items() if item["status"] != "running"]
                for key in finished[:-50]:
                    self.jobs.pop(key, None)

    def output(self, identifier):
        with self._lock:
            job = self.jobs.get(identifier)
            if not job:
                return "No subagent with that ID."
            return json.dumps({"id": identifier, "status": job["status"], "result": job.get("result", ""),
                               "can_continue": bool(job.get("messages"))}, ensure_ascii=False)

    def cancel(self, identifier):
        with self._lock:
            job = self.jobs.get(identifier)
            if not job or job["status"] != "running":
                return "No running subagent with that ID."
            job["user_cancelled"] = True
            job["control"].request_cancel()
            job["loop"].call_soon_threadsafe(job["task"].cancel)
        return f"Cancellation requested for subagent {identifier}."


def install_subagent_tools(mode):
    from langchain_core.tools import StructuredTool

    manager = SubagentManager(mode._llm, mode._tools)
    manager.skills_catalog = getattr(mode, "_skills_catalog", "") or ""
    mode._subagent_manager = manager
    mode._llm._subagent_policy = manager

    async def delegate_task(task: str, name: str = "", agent: str = "", background: bool = False) -> str:
        return await manager.delegate(task, name, agent, background)

    def list_subagents() -> str:
        return json.dumps({"enabled": manager.enabled, "jobs": manager.status(),
                           "definitions": {name: item.description for name, item in manager.definitions.items()}}, ensure_ascii=False)

    def cancel_subagent(subagent_id: str) -> str:
        return manager.cancel(subagent_id)

    def subagent_output(subagent_id: str) -> str:
        return manager.output(subagent_id)

    async def continue_subagent(subagent_id: str, message: str, background: bool = False) -> str:
        return await manager.continue_job(subagent_id, message, background)

    mode._tools.extend([
        StructuredTool.from_function(coroutine=delegate_task, name="delegate_task",
            description="Delegate a self-contained task to an agent definition (explore, plan, verification or general-purpose); optional background returns task_id immediately. Requires operator /subagents True. No recursive delegation or permission prompts. The subagent keeps its conversation afterwards: continue it with continue_subagent instead of delegating the same context again."),
        StructuredTool.from_function(coroutine=continue_subagent, name="continue_subagent",
            description="Send a follow-up to a subagent that finished (its ID is in the delegate_task result): a question about its result, a correction, or the next step. It continues its own conversation with everything it already read and did, so write only what is new. background=true returns at once; read the answer with subagent_output."),
        StructuredTool.from_function(list_subagents, description="List delegated subagents, their IDs and status."),
        StructuredTool.from_function(cancel_subagent, description="Cancel one delegated subagent by ID."),
        StructuredTool.from_function(subagent_output, description="Retrieve a background subagent's current status and completed result."),
    ])


def subagents_command(mode, argument):
    pending, seen, managers = [mode], set(), []
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        manager = getattr(item, "_subagent_manager", None)
        if manager is not None:
            managers.append(manager)
        developer = getattr(item, "_developer", None)
        if developer is not None:
            pending.append(developer)
    if not managers:
        return f"{t('system')} {t('subagents.modes')}"
    arg = argument.strip().lower() or "status"
    if arg in ("true", "on", "false", "off"):
        enabled = arg in ("true", "on")
        for manager in managers:
            manager.set_enabled(enabled)
    elif arg != "status":
        return f"{t('system')} {t('subagents.usage')}"
    active = sum(job["status"] == "running" for manager in managers for job in manager.status())
    return f"{t('system')} " + t("subagents.status", state=t("subagents.allowed" if all(m.enabled for m in managers)
                                                              else "subagents.forbidden"), active=active)
