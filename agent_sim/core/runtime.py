"""Shared agent construction: schemas, policies, ordered execution and output budgets."""
from __future__ import annotations

from agent_sim.core.i18n import t

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import asyncio
import json
import uuid
from copy import deepcopy

from langchain.agents.middleware.types import AgentMiddleware
from langchain_core.messages import RemoveMessage, SystemMessage, ToolMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from agent_sim.core.observability import session_metrics
from agent_sim.core.orchestration import ToolOrchestrator
from agent_sim.core.tool_meta import assemble_tool_pool, get_tool_meta, register_tool
from agent_sim.core.tool_results import bound_message_batch, bound_result, fit_fresh_results
from agent_sim.core.tool_search import STABLE_TOOLS, USE_TOOL, ToolCatalog

_BOOKKEEPING = {"todo_write", "todo_list", "tool_search", "enter_plan_mode", "exit_plan_mode",
                "delegate_task", "list_subagents", "cancel_subagent", "subagent_output", "continue_subagent", "task_output", "task_wait", "task_stop", "ask_user"}
_LEGACY_CONFIRMATION = {"write_file", "edit_file", "create_directory", "run_command",
                        "ssh_connect", "ssh_run_command", "ssh_disconnect"}
# What the runtime adds to the system prompt of each request. A host that tells the agent about
# the permission mode itself (with the user's message) turns "plan_mode" off: a system prompt
# that changes with the mode makes a server with the conversation in its cache read it all again.
PROMPT_OPTIONS = {"plan_mode": True}
PLAN_MODE_NOTE = ("Permission mode: PLAN. Only inspect and propose. Save the concrete plan with exit_plan_mode "
                  "and obtain human approval before any changes. Plan file: ")
# The planning phase of a turn that plans with the executor's own prompt and tools (so both
# requests share the cache): "read" allows read-only tools, "none" no tools at all.
PLANNING = ContextVar("agent_planning_phase", default=None)
PLANNING_TOOLS_REFUSED = ("This is the planning phase: tools that change anything (files, commands, MCP actions, "
                          "subagents) are refused now. Put this step into your <plan>; it runs in the execution phase.")
PLANNING_NO_TOOLS = ("This is the planning phase: no tools are called now. Write your <plan>; "
                     "the tools run in the execution phase.")
PLANNING_READ_EXTRA = {"tool_search", "recall_past_tools", "load_skill", "mcp_status"}


@contextmanager
def planning_phase(kind="read"):
    token = PLANNING.set(kind)
    try:
        yield
    finally:
        try:
            PLANNING.reset(token)
        except ValueError:  # closed from another context
            PLANNING.set(None)


def planning_refusal(name, meta):
    """Why a call is refused during the planning phase, or "" when it may run."""
    phase = PLANNING.get()
    if phase is None:
        return ""
    if phase != "read":
        return PLANNING_NO_TOOLS
    if name in PLANNING_READ_EXTRA or (meta.read_only and not meta.is_mcp and not meta.destructive):
        return ""
    return PLANNING_TOOLS_REFUSED



def similar_tool_names(name, names, limit=3):
    """Tools the model probably meant: the same name with or without a prefix ("browser_",
    "server__"), in another case or with dashes, or a close spelling."""
    import difflib
    import re

    def bare(value):
        return re.sub(r"[-\s]+", "_", str(value).casefold())

    wanted, known = bare(name), [str(item) for item in names]
    found = [item for item in known if bare(item) == wanted]
    found += [item for item in known if item not in found and (
        bare(item).endswith("_" + wanted) or wanted.endswith("_" + bare(item))) and len(bare(item)) > 3]
    if not found:  # a close spelling only when no name is the same one with a prefix
        found = difflib.get_close_matches(name, known, n=limit, cutoff=0.8)
    return found[:limit]

class ToolResultRoom(AgentMiddleware):
    """Without context compaction nothing makes a conversation shorter. So before each model call
    the tool results that came since the last one are fitted into what is left of the context: the
    largest are shown shorter, with their whole text in files (tool_results.fit_fresh_results)."""

    def __init__(self, ctx_limit: int | None = None, overhead: int = 0):
        self.ctx_limit, self.overhead = ctx_limit, overhead

    def before_model(self, state, runtime):
        fitted = fit_fresh_results(list(state["messages"]), ctx_limit=self.ctx_limit, overhead=self.overhead)
        if fitted is None:
            return None
        return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *fitted]}

    async def abefore_model(self, state, runtime):
        return self.before_model(state, runtime)


class ToolRuntimeMiddleware(AgentMiddleware):
    def __init__(self, catalog: ToolCatalog, max_concurrency=10, deferred=True):
        self.catalog = catalog
        self.orchestrator = ToolOrchestrator(max_concurrency, catalog.tools)
        self.read_scope = uuid.uuid4().hex
        self.deferred = deferred

    def _model_request(self, request):
        self._refresh_mcp_tools()
        if self.deferred:
            tools = self.catalog.exposed(request.messages)
            names = self.catalog.deferred_names()
        else:
            from agent_sim.core.permissions import filter_denied_tools
            tools, names = filter_denied_tools(list(self.catalog.tools.values())), []
        system = request.system_message
        if names and STABLE_TOOLS["enabled"]:
            suffix = ("\n\nDeferred tools (names only): load a schema with tool_search, then call the tool through "
                      f"{USE_TOOL}(name, arguments):\n" + ", ".join(names))
        else:
            suffix = ("\n\nDeferred tools (names only; discover full schemas with tool_search):\n" + ", ".join(names)) if names else ""
        from agent_sim.core.permissions import get_permission_context
        if get_permission_context().mode == "plan" and PROMPT_OPTIONS["plan_mode"]:
            from agent_sim.core.plan_mode import get_plan_state
            suffix += "\n\n" + PLAN_MODE_NOTE + str(get_plan_state().path)
        return request.override(tools=tools, messages=bound_message_batch(request.messages),
                                system_message=SystemMessage(content=(system.content if system else "") + suffix))

    def _refresh_mcp_tools(self):
        from agent_sim.mcp_client.client import get_mcp_manager
        manager = get_mcp_manager()
        marker = self.catalog.tools.get("mcp_restart")
        if manager is None or marker is None or (marker.metadata or {}).get("mcp_manager") != manager.identifier:
            return
        from agent_sim.core.subagents import _definition, select_agent_tools
        from agent_sim.core.permissions import filter_denied_tools
        tools = manager.tools()
        definition = _definition.get()
        if definition is not None:
            tools = select_agent_tools(tools, definition)
        current = {name: tool for name, tool in self.catalog.tools.items()
                   if not ((tool.metadata or {}).get("mcp_manager") == manager.identifier
                           and (tool.metadata or {}).get("is_mcp"))}
        for tool in filter_denied_tools(tools):
            current[tool.name] = tool
        self.catalog.tools = current
        self.orchestrator.known_tools = set(current)

    def _resolve_tool_request(self, request):
        self._refresh_mcp_tools()
        name = request.tool_call["name"]
        wrong = self.__dict__.get("broken_calls", {}).get(request.tool_call.get("id"))
        if wrong and request.tool_call.get("id") not in self.__dict__.get("cut_calls", ()):
            result = ToolMessage(name=name, tool_call_id=request.tool_call["id"], status="error", content=wrong)
            from agent_sim.core.session_history import record_tool_result
            record_tool_result(result, name, {})
            return request, result
        if request.tool_call.get("id") in self.__dict__.get("cut_calls", ()):
            # The model's reply ended at its output limit: this call's arguments may be cut short (a
            # file's first half), so it does not run.
            result = ToolMessage(name=name, tool_call_id=request.tool_call["id"], status="error",
                                 content="Error: your reply reached the output limit before this call was complete, so its "
                                         "arguments may be cut short. No action was executed. Make the change in smaller "
                                         "parts (edit_file, or several shorter writes) and try again.")
            from agent_sim.core.session_history import record_tool_result
            record_tool_result(result, name, request.tool_call.get("args", {}))
            return request, result
        if name == USE_TOOL:
            # A deferred tool called through the fixed dispatcher: from here on (permissions,
            # hooks, the result) it is that tool's own call.
            args = request.tool_call.get("args") or {}
            inner, inner_args = str(args.get("name") or "").strip(), args.get("arguments")
            if isinstance(inner_args, str):
                try:
                    inner_args = json.loads(inner_args) if inner_args.strip() else {}
                except ValueError:
                    inner_args = None
            if inner and inner != USE_TOOL and inner in self.catalog.tools and isinstance(inner_args, (dict, type(None))):
                request = request.override(tool_call={**request.tool_call, "name": inner, "args": inner_args or {}})
                name = inner
            elif inner in self.catalog.tools and inner != USE_TOOL:
                result = ToolMessage(name=inner, tool_call_id=request.tool_call["id"], status="error",
                                     content=f"Error: {USE_TOOL} needs arguments as a JSON object. No action was executed.")
                from agent_sim.core.session_history import record_tool_result
                record_tool_result(result, inner, args)
                return request, result
        tool = self.catalog.tools.get(name)
        if tool is not None:
            return request.override(tool=tool), None
        from agent_sim.mcp_client.client import get_mcp_manager
        manager = get_mcp_manager()
        detail = manager.status() if manager is not None else "MCP is not enabled in this session."
        near = similar_tool_names(name, self.catalog.tools)
        hint = f"Did you mean: {', '.join(near)}? " if near else ""
        result = ToolMessage(name=name, tool_call_id=request.tool_call["id"], status="error",
            content=f"Error: tool '{name}' is unknown or unavailable in this agent. No action was executed.\n"
                    f"{hint}{detail}\nUse tool_search to find available tools; if a selected MCP failed, use mcp_restart(server_name).")
        from agent_sim.core.session_history import record_tool_result
        record_tool_result(result, name, request.tool_call.get("args", {}))
        return request, result

    def _rightly_named(self, response):
        """The answer with the arguments of its calls under their right names, before anyone sees a call: its card, the
        permission rules and the history have what runs."""
        from agent_sim.core.tool_call_parsing import rightly_named
        if isinstance(getattr(response, "result", None), list):
            response.result = [rightly_named(message, self.catalog.tools.values()) for message in response.result]
        return response

    def wrap_model_call(self, request, handler):
        return self._rightly_named(handler(self._model_request(request)))

    async def awrap_model_call(self, request, handler):
        return self._rightly_named(await handler(self._model_request(request)))

    def after_model(self, state, runtime):
        if state.get("messages"):
            self._refresh_mcp_tools()
            from agent_sim.core.tool_call_parsing import broken_calls_as_calls, recover_message_tool_calls
            original = state["messages"][-1]
            message = recover_message_tool_calls(original, self.catalog.tools.values())
            message, wrong = broken_calls_as_calls(message)
            # Of this reply only: some servers number the calls of every reply anew ("call_0").
            self.__dict__.update(broken_calls=wrong, cut_calls=set())
            # A reply the server cut at the output limit: its tool calls are not run (see above).
            if (getattr(message, "response_metadata", None) or {}).get("finish_reason") == "length":
                self.__dict__["cut_calls"].update(
                    call.get("id") for call in getattr(message, "tool_calls", None) or [] if call.get("id"))
            session_metrics.record_usage(message)
            from agent_sim.core.session_history import record_message
            record_message(message, planning=PLANNING.get() is not None)
            if message is not original:
                return {"messages": [message]}

    async def aafter_model(self, state, runtime):
        return self.after_model(state, runtime)

    @staticmethod
    def _prepare(request, hook):
        from agent_sim.core.permissions import UsersWord, check_tool_permission, get_permission_context

        call = dict(request.tool_call)
        args = deepcopy(hook.get("updated_input", call.get("args", {})))
        call["args"] = args
        request = request.override(tool_call=call)
        name, meta = call["name"], get_tool_meta(call["name"])
        refusal = planning_refusal(name, meta)
        if refusal:
            return request, "deny", refusal, False
        if meta.validate_input:
            validation = meta.validate_input(args)
            if validation is False or isinstance(validation, str) and validation:
                return request, "deny", str(validation or "Invalid tool input"), False
        decision = check_tool_permission(name, args, read_only=meta.read_only or name in _BOOKKEEPING)
        # Neither hooks nor an old session allow may override a policy denial.
        if decision.behavior == "deny":
            return request, "deny", decision.reason, False
        behavior = hook.get("behavior", decision.behavior)
        # Session-local recovery was explicitly enabled by selecting MCP. Still
        # honor plan mode, background restrictions and explicit ask/deny rules.
        if name == "mcp_restart" and not decision.explicit and "behavior" not in hook:
            behavior = "allow"
        reason = hook.get("reason", decision.reason)
        if hook.get("behavior") == "ask":
            reason = UsersWord(reason or "")  # a hook of theirs wants them to look
        if decision.explicit and decision.behavior == "ask" and behavior == "allow":
            behavior, reason = "ask", decision.reason
        if behavior == "ask" and get_permission_context().avoid_permission_prompts:
            return request, "deny", "Background agents cannot request permission.", False
        legacy = (not decision.explicit and "behavior" not in hook and
                  (name in _LEGACY_CONFIRMATION or meta.is_mcp))
        return request, behavior, reason, legacy

    @staticmethod
    def _denial(request, reason):
        from agent_sim.core.permissions import get_permission_context

        get_permission_context().denial_count += 1
        result = ToolMessage(content=f"Tool call denied: {reason}", name=request.tool_call["name"],
                             tool_call_id=request.tool_call["id"], status="error")
        from agent_sim.core.session_history import record_tool_result
        record_tool_result(result, request.tool_call["name"], request.tool_call.get("args", {}))
        return result

    @staticmethod
    def _declined(decision):
        """What the model reads when the user said no at the runtime's own card."""
        from agent_sim.core.confirmation import DENIED, denial_message

        return denial_message(decision, DENIED)

    @staticmethod
    def _ask(request, reason):
        """The runtime's own card, for a tool that has none: the tool, each argument on its own
        lines, and why it is asked when that says more than "it needs your approval"."""
        from agent_sim.core.confirmation import QUESTION_EXTRA, confirm_action
        from agent_sim.core.permissions import NEEDS_CONFIRMATION, UsersWord

        name, args = request.tool_call["name"], request.tool_call.get("args") or {}
        lines = [name]
        for key, value in (args.items() if isinstance(args, dict) else [("arguments", args)]):
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2, default=str)
            if len(text) > 6000:
                text = text[:6000] + f"\n… (+{len(text) - 6000})"
            lines.append(f"{key}: {text}" if "\n" not in text else f"{key}:\n" + "\n".join("  " + row for row in text.split("\n")))
        said = reason if reason and reason != NEEDS_CONFIRMATION else ""
        if said:
            lines.append(said)
        # A host program draws its own card from the call; it hears what kind of card this is.
        token = QUESTION_EXTRA.set({**(QUESTION_EXTRA.get() or {}), "purpose": "tool_permission", "reason": said,
                                    **({"users_word": True} if isinstance(reason, UsersWord) else {})})
        try:
            return confirm_action("\n".join(lines), default=False, title=t("confirm.toolPermission"))
        finally:
            QUESTION_EXTRA.reset(token)

    @staticmethod
    def _after(hook, result):
        """A post_tool_use hook may give the text the model reads in place of the result's own, and a
        note under it."""
        text, note = (hook or {}).get("updated_result"), "\n".join((hook or {}).get("notes") or [])
        if not isinstance(result, ToolMessage):
            return result
        if isinstance(text, str):
            result = result.model_copy(update={"content": text})
        if note:
            content = result.content
            result = result.model_copy(update={"content": f"{content}\n\n{note}" if isinstance(content, str)
                                               else [*content, {"type": "text", "text": note}]})
        return result

    @staticmethod
    def _finish(result, name, args, started, warning):
        text = str(getattr(result, "content", ""))
        import re
        error = text if getattr(result, "status", None) == "error" or re.match(r"(?is)\s*(?:error\b|ошибка\b|tool .{1,120} failed|tool call denied)", text) else ""
        repeat_warning = session_metrics.end(name, args, started, error)
        if isinstance(result, ToolMessage) and (warning or repeat_warning):
            note = "[SYSTEM: " + " ".join(filter(None, (warning, repeat_warning))) + "]"
            # An MCP tool's result is a list of blocks, a picture among them: as text it would be lost.
            content = [*result.content, {"type": "text", "text": note}] if isinstance(result.content, list) else f"{result.content}\n{note}"
            result = result.model_copy(update={"content": content})
        result = bound_result(result)
        from agent_sim.core.session_history import record_tool_result
        record_tool_result(result, name, args)
        return result

    def wrap_tool_call(self, request, handler):
        from agent_sim.core.hooks import dispatch
        from agent_sim.core.permissions import permission_granted
        from agent_sim.tools.file_tools import scoped_read_cache

        request, unavailable = self._resolve_tool_request(request)
        if unavailable is not None:
            return unavailable
        refusal = planning_refusal(request.tool_call["name"], get_tool_meta(request.tool_call["name"]))
        if refusal:
            return self._denial(request, refusal)
        with self.orchestrator.sync_gate(request):
            call = request.tool_call
            hook = dispatch("pre_tool_use", {"name": call["name"], "args": deepcopy(call["args"]), "tool_call_id": call["id"]})
            request, behavior, reason, legacy = self._prepare(request, hook)
            if behavior == "deny":
                return self._denial(request, reason)
            if behavior == "ask" and not legacy:
                decision = self._ask(request, reason)
                if not decision:
                    return self._denial(request, self._declined(decision))
            name, args = request.tool_call["name"], request.tool_call["args"]
            started, warning = session_metrics.begin(name, args)
            try:
                with scoped_read_cache(self.read_scope), (nullcontext() if legacy else permission_granted(name, args)):
                    result = handler(request)
                result = self._after(dispatch("post_tool_use", {"name": name, "args": deepcopy(args), "result": result}), result)
            except BaseException as exc:
                from agent_sim.core.tool_errors import is_fatal_tool_error, error_tool_message
                if is_fatal_tool_error(exc):
                    session_metrics.end(name, args, started, f"{type(exc).__name__}: {exc}")
                    raise
                result = error_tool_message(request, exc)
            return self._finish(result, name, args, started, warning)

    async def awrap_tool_call(self, request, handler):
        from agent_sim.core.hooks import adispatch
        from agent_sim.core.permissions import permission_granted
        from agent_sim.tools.file_tools import scoped_read_cache

        request, unavailable = self._resolve_tool_request(request)
        if unavailable is not None:
            return unavailable
        refusal = planning_refusal(request.tool_call["name"], get_tool_meta(request.tool_call["name"]))
        if refusal:
            return self._denial(request, refusal)
        async with self.orchestrator.gate(request):
            call = request.tool_call
            hook = await adispatch("pre_tool_use", {"name": call["name"], "args": deepcopy(call["args"]), "tool_call_id": call["id"]})
            request, behavior, reason, legacy = self._prepare(request, hook)
            if behavior == "deny":
                return self._denial(request, reason)
            if behavior == "ask" and not legacy:
                decision = await asyncio.to_thread(self._ask, request, reason)
                if not decision:
                    return self._denial(request, self._declined(decision))
            name, args = request.tool_call["name"], request.tool_call["args"]
            started, warning = session_metrics.begin(name, args)
            try:
                with scoped_read_cache(self.read_scope), (nullcontext() if legacy else permission_granted(name, args)):
                    result = await handler(request)
                result = self._after(await adispatch("post_tool_use", {"name": name, "args": deepcopy(args), "result": result}), result)
            except BaseException as exc:
                from agent_sim.core.tool_errors import is_fatal_tool_error, error_tool_message
                if is_fatal_tool_error(exc):
                    session_metrics.end(name, args, started, f"{type(exc).__name__}: {exc}")
                    raise
                result = error_tool_message(request, exc)
            return self._finish(result, name, args, started, warning)


def create_runtime_agent(*, model, tools, system_prompt=None, middleware=None, ctx_limit=None, compaction=None, **kwargs):
    """Use the same runtime in executor, planner, orchestrator and delegated graphs. compaction: True or
    False over the main agent's setting (a subagent's own switch)."""
    from langchain.agents import create_agent
    from agent_sim.core.config import get_settings, use_full_tool_schemas
    from agent_sim.core.permissions import filter_denied_tools, tool_is_denied
    from agent_sim.core.summarize import ContextCompactionMiddleware
    from agent_sim.core.tool_errors import catch_tool_errors_middleware

    native, mcp = [], []
    for tool in tools:
        register_tool(tool)
        metadata = getattr(tool, "metadata", None) or {}
        (mcp if metadata.get("is_mcp") or metadata.get("mcp_server") or get_tool_meta(tool.name).is_mcp else native).append(tool)
    pool = filter_denied_tools(assemble_tool_pool(native, mcp))
    catalog = ToolCatalog(pool)
    if "tool_search" not in catalog.tools and not tool_is_denied("tool_search"):
        search = register_tool(catalog.make_search_tool())
        catalog.tools[search.name] = search
        catalog.active.add(search.name)
        extra = [search]
        if STABLE_TOOLS["enabled"] and not use_full_tool_schemas(get_settings()):
            # Deferred tools are called through one fixed tool, so loading a schema never changes
            # the request's tool list (and the server's cache of everything after it).
            dispatcher = register_tool(catalog.make_use_tool())
            catalog.active.add(dispatcher.name)
            extra.append(dispatcher)
        pool = assemble_tool_pool([*native, *extra], mcp)
        pool = filter_denied_tools(pool)
        catalog.tools = {tool.name: tool for tool in pool}
    supplied = list(middleware or [])
    catchers = [m for m in supplied if type(m).__name__ == "CatchToolErrorsMiddleware"]
    rest = [m for m in supplied if type(m).__name__ != "CatchToolErrorsMiddleware"]
    settings = get_settings()
    from agent_sim.core.run_control import get_active_control
    control = get_active_control()
    limit = ctx_limit or getattr(control, "ctx_limit", 0) or getattr(settings, "model_context_tokens", 200_000)
    from agent_sim.core.summarize import overhead_of
    # The system prompt and tool schemas travel with every request but are not messages.
    overhead = overhead_of(system_prompt, pool)
    if getattr(settings, "context_compression_enabled", False) if compaction is None else compaction:
        compression = [ContextCompactionMiddleware(model=model, ctx_limit=limit, overhead=overhead)]
    else:
        # Not compacted: results too large for what is left of the context are still shown shorter.
        compression = [ToolResultRoom(ctx_limit=limit, overhead=overhead)]
    return create_agent(model=model, tools=pool, system_prompt=system_prompt,
                        middleware=[*(catchers or [catch_tool_errors_middleware()]),
                                    ToolRuntimeMiddleware(catalog, getattr(settings, "max_tool_concurrency", 10),
                                                          not use_full_tool_schemas(settings)),
                                    *compression, *rest], **kwargs)
