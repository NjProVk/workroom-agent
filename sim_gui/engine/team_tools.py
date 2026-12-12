"""The tools of a block of a scheme in the team mode (options["scheme_team"]; the app's side is
sim_gui/scheme_team.py). ask_block and a subsession's run_helper wait for the app's answer, which
comes when the other chat's turn ends; a stopped turn ends the wait and tells the app (team_cancel).

The tools' descriptions are the same words for every block and every run: the names of the blocks
and the helpers are in the block's rules, so the tool list of a chat never changes in a run.
"""
from __future__ import annotations

import asyncio

TEAM_WAIT = 604800  # a week: another block may work long; a stopped turn ends the wait at once
NAMES = ("ask_block", "finish_scheme", "run_helper", "helper_result", "stop_helper")
EFFORTS = {"low", "medium", "high"}

ASK_DOC = ("Write to another block of your scheme's team and wait for its answer, which this returns. The block "
           "sees only your message: give it everything it needs. Name a block your rules list.")
FINISH_DOC = ("End the scheme: answer is the final answer for the user. Only the leader has this; call it when the "
              "task is done and nobody works for you any more. The Finish card's checks run after your turn.")
HELPER_DOC = ("Start one of your helpers (your rules list them) on a task. A subagent or a subsession: wait for its "
              "answer, which this returns; instance continues a subsession you started before. A session: it starts "
              "and works on its own while you go on; this returns its instance.")
RESULT_DOC = "A session helper's state and last answer, by its instance; wait=true waits until its turn ends."
STOP_DOC = "Stop a session helper, by its instance."


def subagent_manager(worker):
    """The engine's own subagent manager (the first one: external agents come after it)."""
    managers = getattr(worker, "subagent_managers", None) or []
    return managers[0] if managers else None


def said(reply, fallback: str = "Error: the desktop app did not answer.") -> str:
    if not isinstance(reply, dict):
        return fallback
    return str(reply.get("error") or reply.get("answer") or "")


def team_tools(desktop, StructuredTool) -> list:
    team = desktop.options.get("scheme_team") or {}
    worker = desktop.worker
    tools = []
    if team.get("contacts"):
        def ask_block(block: str, message: str) -> str:
            name, text = str(block or "").strip(), str(message or "").strip()
            if not name or not text:
                return "Error: name the block and write the message."
            reply = worker.ask_app("team_ask", {"block": name, "message": text[:120000]}, TEAM_WAIT, on_cancel="team_cancel")
            if not isinstance(reply, dict):
                return "No answer: your turn was stopped."
            if reply.get("error"):
                return str(reply["error"])
            return f"Answer from {name}:\n{reply.get('answer', '')}"
        tools.append(StructuredTool.from_function(ask_block, name="ask_block", description=ASK_DOC))
    if team.get("role") == "leader":
        def finish_scheme(answer: str) -> str:
            return said(worker.request("team_finish", {"answer": str(answer or "").strip()[:100000]}, timeout=60))
        tools.append(StructuredTool.from_function(finish_scheme, name="finish_scheme", description=FINISH_DOC))
    helpers = team.get("helpers") or []
    if helpers:
        async def run_helper(helper: str, task: str, instance: str = "") -> str:
            payload = {"helper": str(helper or "").strip(), "task": str(task or "").strip()[:120000],
                       "instance": str(instance or "").strip()}
            if not payload["task"]:
                return "Error: give the helper its task."
            row = next((row for row in helpers if row["name"].casefold() == payload["helper"].casefold()), None)
            kind = (row or {}).get("kind", "subsession")  # an unknown name: the app says which helpers there are
            if kind == "subagent":
                reply = await asyncio.to_thread(worker.request, "team_helper", payload, 30)
                if not isinstance(reply, dict) or not reply.get("ok"):
                    return said(reply)
                manager = subagent_manager(worker)
                if manager is None:
                    return "Error: subagents are not available in this engine."
                if payload["instance"]:
                    return await manager.continue_job(payload["instance"], payload["task"], False)
                return await manager.delegate(payload["task"], reply["name"], reply["definition"], False)
            if kind == "session":
                reply = await asyncio.to_thread(worker.request, "team_helper", payload, 60)
                if not isinstance(reply, dict) or reply.get("error"):
                    return said(reply)
                return (f"{row['name']} started and works on its own: instance {reply['instance']}. "
                        "Check on it with helper_result.")
            reply = await asyncio.to_thread(worker.ask_app, "team_helper", payload, TEAM_WAIT, "team_cancel")
            if not isinstance(reply, dict):
                return "No answer: your turn was stopped."
            if reply.get("error"):
                return str(reply["error"])
            return f"Answer from {payload['helper']} (instance {reply.get('instance', '')}):\n{reply.get('answer', '')}"
        tools.append(StructuredTool.from_function(coroutine=run_helper, name="run_helper", description=HELPER_DOC))
        if any(row.get("kind") == "session" for row in helpers):
            def helper_result(instance: str, wait: bool = False) -> str:
                payload = {"instance": str(instance or "").strip(), "wait": bool(wait)}
                reply = (worker.ask_app("team_helper_result", payload, TEAM_WAIT, on_cancel="team_cancel") if wait
                         else worker.request("team_helper_result", payload, timeout=30))
                if not isinstance(reply, dict):
                    return "No answer: your turn was stopped." if wait else "Error: the desktop app did not answer."
                if reply.get("error"):
                    return str(reply["error"])
                return f"{reply.get('status', '')}: {reply.get('answer', '')}".rstrip(": ")

            def stop_helper(instance: str) -> str:
                return said(worker.request("team_helper_stop", {"instance": str(instance or "").strip()}, timeout=30))
            tools.append(StructuredTool.from_function(helper_result, name="helper_result", description=RESULT_DOC))
            tools.append(StructuredTool.from_function(stop_helper, name="stop_helper", description=STOP_DOC))
    return tools


def helper_definitions(team: dict) -> dict:
    """The block's subagent helpers as the engine's agent definitions. The engine gives a definition
    at most what its block has (tools, MCP servers, permissions): it can only narrow."""
    from agent_sim.core.subagents import AgentDefinition
    found = {}
    for helper in team.get("helpers") or []:
        if helper.get("kind") != "subagent":
            continue
        prompt = helper.get("prompt") or f"You are {helper['name']}, a helper of the block {team.get('block', '')}."
        found[helper["definition"]] = AgentDefinition(
            name=helper["definition"], description=helper.get("when") or helper["name"], prompt=prompt,
            tools=tuple(helper.get("tools") or ()), model=helper.get("model") or "inherit",
            permission_mode=helper.get("permission_mode") or "",
            effort=helper.get("reasoning") if helper.get("reasoning") in EFFORTS else None,
            mcp_servers=tuple(helper.get("mcp_servers") or ()))
    return found
