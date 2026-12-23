"""Other models as subagents: the agent hands a task to a model on another server or API,
for example a local model asking a large API model, or an API model giving bulk work to a
local one. Each model is a subagent of its own, with its own conversation, shown in the
Subagents panel and stopped with the chat."""
from __future__ import annotations

import asyncio
import json

# Desktop tools that belong to the main chat only; a delegated model gets none of them.
MAIN_ONLY = {"start_session", "session_status", "agent_pause", "session_mcp", "call_model", "model_result",
             "continue_model", "ask_stronger_model", "notebook_save", "notebook_edit", "notebook_delete", "machine_add", "machine_label", "watch"}
ACCESS_NOTES = {
    "none": "You have no tools: work only from the information in this message.",
    "read": "You may read and search the project's files, but change nothing.",
    "tools": "You may use the tools you have, under the same permission rules as the main chat.",
    "all": "You may use the tools you have, MCP servers included, under the same permission rules as the main chat.",
}
ACCESS_LABELS = {"none": "answers only, no tools", "read": "can read files", "tools": "can use tools",
                 "all": "can use tools and MCP"}


PLAIN_PROMPT = ("You are an AI model another AI agent consulted about one task. You have no tools and no access "
                "to files: answer from the information in the message. Give the result itself, what it rests on, "
                "and what you could not check or would need to know.")
# What a model without tools reads before the words the user wrote to it while it answered.
PLAIN_STEERING = ("This message is from the human user, who is watching your work; it is not from the agent that "
                  "consulted you. It arrived while you were writing your answer. Take it into account and give your "
                  "answer again, complete.")


def plain_manager():
    """Without tools the agent loop has nothing to do (and the runtime would still add a tool
    search), so a model that only answers gets one plain request."""
    from agent_sim.core.subagents import SubagentManager

    class PlainManager(SubagentManager):
        async def _execute(self, task, control, history=None):
            from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
            from agent_sim.core.run_control import isolated_run_control
            history = list(history or [])
            if self.on_setup is not None:
                from agent_sim.core.summarize import estimate_tokens
                self.on_setup(control, {"prompt": PLAIN_PROMPT, "tools": [], "skills": False, "turns": 1,
                                        "timeout": self.timeout or 0, "model": getattr(self.llm, "model_name", ""),
                                        "continued": bool(history), "history": history,
                                        "history_tokens": estimate_tokens(history) if history else 0})
            control.reset_for_turn()
            try:
                with isolated_run_control(control):
                    while True:
                        message = await self.llm.ainvoke([SystemMessage(content=PLAIN_PROMPT), *history, HumanMessage(content=task)])
                        content = message.content
                        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
                        text = text.strip() or str(message.additional_kwargs.get("reasoning_content") or "").strip() or "(empty answer)"
                        history = [*history, HumanMessage(content=task), AIMessage(content=text)]
                        # One request has no step to wait for: what the user wrote to this model
                        # meanwhile is asked next, in the same conversation, before the run ends.
                        rows = self._waiting(control, closing=True)
                        if not rows:
                            break
                        task = PLAIN_STEERING + "\n\n" + "\n\n".join(row["text"] for row in rows)
                        self._steered(control, rows, task)
                # Kept, so the agent can ask this model a follow-up in the same conversation.
                self._remember(control, history)
                return text
            finally:
                control.finish()
    return PlainManager


def install_external(worker, options, keys, emit, outputs):
    """Adds call_model and model_result when the user turned other models on; returns the
    managers, so the Subagents panel can stop their runs."""
    profiles = [row for row in options.get("external_agents") or [] if row.get("name") and row.get("model")]
    if not options.get("external_agents_enabled") or not profiles:
        return []
    model = worker.model
    from agent_sim import embed
    pools = embed.tool_pools(model)
    disabled = set(options.get("disabled_tools", []))
    if not pools or "call_model" in disabled:
        return []
    from langchain_core.tools import StructuredTool
    from agent_sim.core.subagents import SubagentManager
    from sim_gui.engine.subagents import CURRENT_SUBAGENT, observe, split_tools

    native, mcp = split_tools([tool for tool in pools[0] if tool.name not in MAIN_ONLY])
    can_ask, parent_answers = bool(options.get("external_agents_can_ask")), bool(options.get("subagents_parent_answers"))
    desk = getattr(worker, "desk", None)
    entries = []
    for profile in profiles:
        access = profile.get("access", "none")
        kind = plain_manager() if access == "none" else SubagentManager
        tools = [] if access == "none" else native + (mcp if access == "all" else [])
        manager = kind(None, tools, max_concurrent=2, timeout=int(options.get("external_agents_timeout", 600)))
        if "subagents_max_turns" in options:
            manager.max_turns = max(0, int(options.get("subagents_max_turns") or 0))
        if access != "none":
            # The same skills as the main agent, and a way to ask it, as for its own subagents.
            manager.skills_catalog = getattr(model, "_skills_catalog", "") or ""
            if desk is not None and (can_ask or parent_answers):
                from sim_gui.engine.subagent_questions import ASK_NOTE
                manager.extra_tools, manager.extra_prompt = [desk.tool()], ASK_NOTE
        manager.context_tokens = int(profile.get("context") or 0)
        # Its conversation kept within this model's own context, not the chat's model's.
        manager.compaction = bool(options.get("subagents_compaction", True))
        manager.context_limit = lambda manager=manager: manager.context_tokens
        # Each model keeps its finished conversations apart, for continue_model.
        manager.store_name = "model-" + "".join(c for c in str(profile.get("id") or profile["name"]) if c.isalnum())[:40]
        manager.continue_hint = 'continue_model(task_id="{id}", message=...)'
        manager.set_enabled(True)
        observe(manager, emit, outputs, "plan" if access == "read" else "inherit", can_ask, label=profile["model"],
                context_limit=lambda manager=manager: manager.context_tokens, parent_answers=parent_answers)
        entries.append({"profile": profile, "manager": manager, "key": keys.get(profile["id"], "")})

    # Settings -> Experimental, the help of a stronger model: its ceilings hold for these calls too.
    for entry in entries if options.get("strong_help") else []:
        entry["manager"].on_spent = lambda run, read, written, cost, profile=entry["profile"]["id"]: emit(
            "model_spent", {"profile": profile, "run": run, "read": read, "written": written, "cost": cost})

    async def refused(entry):
        """Why this model may not be called now, or ""."""
        if not options.get("strong_help"):
            return ""
        told = await asyncio.to_thread(worker.request, "model_budget", {"profile": entry["profile"]["id"]})
        if isinstance(told, dict) and told.get("ok"):
            return ""
        if isinstance(told, dict) and told.get("question"):
            answer = await asyncio.to_thread(worker.ask_choice, told["question"], [told["yes"], told["no"]], 300, "model_budget")
            if answer == told["yes"]:
                return ""
        return ("Error: not called: the user's spending ceiling for paid models is reached"
                + (f" ({told['over']})" if isinstance(told, dict) and told.get("over") else "") + ". Go on without this model.")

    def find(name):
        wanted = str(name or "").strip().lower()
        return next((entry for entry in entries if entry["profile"]["name"].lower() == wanted), None) or next(
            (entry for entry in entries if entry["profile"]["model"].lower() == wanted), None)

    async def client(entry):
        """Built on first use: telling Strata from llama.cpp takes a request to the server."""
        manager = entry["manager"]
        if manager.llm is None:
            from agent_sim.core.chat_client import ChatOpenAI
            from sim_gui.services.external_models import chat_base, extra_body, openrouter_routing, provider_of
            profile = entry["profile"]
            provider = await asyncio.to_thread(provider_of, profile, entry["key"])
            manager.llm = ChatOpenAI(model=profile["model"], base_url=chat_base(profile["host"]),
                                     api_key=entry["key"] or "sk-no-key-required", streaming=True, stream_usage=True,
                                     extra_body=extra_body(provider, profile.get("reasoning", "default"),
                                                           openrouter_routing(profile)),
                                     max_retries=1, timeout=manager.timeout or None)
            if not manager.context_tokens:
                # Its panel shows how full its context is; the server says how much it holds.
                from sim_gui.engine.turn_support import detect_context
                try:
                    manager.context_tokens = int(await asyncio.to_thread(detect_context, chat_base(profile["host"]),
                                                                         entry["key"], profile["model"]) or 0)
                except Exception:
                    manager.context_tokens = 0
        return manager

    async def call_model(model: str, task: str, background: bool = False) -> str:
        if CURRENT_SUBAGENT.get() is not None:
            return "Error: only the main agent can call other models."
        entry = find(model)
        if entry is None:
            return f"Error: no model is named {model!r}. Available: " + ", ".join(row["profile"]["name"] for row in entries)
        if len(task.strip()) < 30:
            return ("Error: the task is too short. The model sees nothing of this chat: write the goal, the context "
                    "it needs (paths, findings, constraints) and what it should return.")
        no = await refused(entry)
        if no:
            return no
        try:
            manager = await client(entry)
        except Exception as exc:
            return f"Error: cannot connect to {entry['profile']['name']}: {type(exc).__name__}: {exc}"
        profile = entry["profile"]
        brief = (f"{task.strip()}\n\n---\nYou were called by another AI agent working in the project {worker.project}. "
                 f"{ACCESS_NOTES[profile.get('access', 'none')]} Answer for that agent: give the result itself, "
                 "what it is based on, and anything you could not check.")
        return await manager.delegate(brief, profile["name"], "", bool(background))

    def model_result(task_id: str) -> str:
        for entry in entries:
            if task_id.strip() in entry["manager"].jobs:
                return entry["manager"].output(task_id.strip())
        return "No task with that id."

    async def continue_model(task_id: str, message: str, background: bool = False) -> str:
        if CURRENT_SUBAGENT.get() is not None:
            return "Error: only the main agent can call other models."
        identifier = task_id.strip()
        entry = next((entry for entry in entries if entry["manager"].can_continue(identifier)), None)
        if entry is None:
            return f"Error: no kept conversation with task id {identifier!r}. Start one with call_model."
        no = await refused(entry)
        if no:
            return no
        try:
            manager = await client(entry)
        except Exception as exc:
            return f"Error: cannot connect to {entry['profile']['name']}: {type(exc).__name__}: {exc}"
        return await manager.continue_job(identifier, message, bool(background))

    listing = "\n".join(f"- {row['name']} ({row['model']}; {ACCESS_LABELS[row.get('access', 'none')]})"
                        + (f": {row['description']}" if row.get("description") else "") for row in profiles)
    call_model.__doc__ = (
        "Hand a self-contained task to another AI model the user connected in Settings. It runs as a "
        "subagent on its own server, in a separate conversation that sees nothing of this chat, so task "
        "must be a complete brief: the goal, the context it needs (file paths, findings, constraints) and "
        "what to return. Use it when a task suits one of these models better than you, or for an "
        "independent second opinion; not for trivial steps you can do yourself. model is one of these names:\n"
        f"{listing}\nbackground=true returns a task id at once; read the result later with model_result.")
    model_result.__doc__ = "Status and result of a task started with call_model and background=true."
    continue_model.__doc__ = (
        "Send a follow-up to a model you called before (task_id is in the call_model result): a question about "
        "its answer, a correction or the next step. It continues the same conversation with everything it already "
        "read and did, so write only what is new. background=true returns at once; read it with model_result.")
    additions = [StructuredTool.from_function(coroutine=call_model, name="call_model"),
                 StructuredTool.from_function(model_result, name="model_result"),
                 StructuredTool.from_function(coroutine=continue_model, name="continue_model")]
    for pool in pools:
        pool.extend(additions)
    tools = getattr(worker, "desktop_tools", None)
    if tools is not None:
        tools.builtins.extend(additions)
        tools.publish()
    return [entry["manager"] for entry in entries]
