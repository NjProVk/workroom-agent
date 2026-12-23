"""The agent's one tool for what the person showed the app once in the browser ("show it once"). The app keeps the actions
and runs them (sim_gui/shown_hub.py); the engine only asks. Reading them is free; starting one goes through the chat's
permissions like any call that changes something, and what cannot be undone the app asks about itself, in every mode."""
from __future__ import annotations

from typing import Literal

DOC = """Actions the user showed the app once in its browser. The app repeats them by itself, step by step, without a model: starting one is faster and surer than doing the same in the browser yourself.
action:
- "list": the actions, what each needs at its start and how its last run ended.
- "steps": the steps of one in plain words, with lasting marks of each place (selector, name, row) and what came of each step. Use it when the user wants their actions described, written down in a file, or turned into a script or a program: write it in whatever way and language they ask for. Passwords are not in it.
- "run": start one, with data ({name: text}) for what it needs. Returns when it is over, with the files that came. The app asks the user by itself when the site has changed and before a step that pays, sends or deletes.
- "repair": when a step no longer finds its place because the site changed, offer what the place is called now: step (its number) and called (the words on it). The user decides.
name: the action's name or id."""
WAIT = 1800  # a run may wait for the user's answer


def shown_tool(tools, StructuredTool):
    worker = tools.worker

    def ask(action, seconds=30, **payload):
        reply = worker.ask_app("shown", {"action": action, **payload}, seconds, on_cancel=lambda identifier: worker.request("shown", {"action": "stop", **payload}, timeout=5) if action == "run" else None)
        return reply if isinstance(reply, dict) else {"error": "the app did not answer"}

    def allowed(call, title) -> str:
        """"" once the run may begin: by the rules and the mode of the chat, or by the user's yes."""
        from agent_sim.core.confirmation import confirm_action, denial_message
        from agent_sim.core.permissions import check_tool_permission, get_permission_context, isolated_permissions
        with isolated_permissions(get_permission_context()):  # it was let in as a call that only reads
            decision = check_tool_permission("recorded_actions", call, read_only=False)
        if decision.behavior == "deny":
            return f"Error: {decision.reason}"
        if decision.behavior == "ask":
            said = confirm_action(title, default=False)
            if not said:
                return denial_message(said, "The user did not let the action start.")
        return ""

    def recorded_actions(action: Literal["list", "steps", "run", "repair"], name: str = "", data: dict | None = None, step: int = 0, called: str = "") -> str:
        from agent_sim import embed
        if embed.running_subagent() is not None and action != "steps":
            return "Error: only the main agent has the user's actions."
        if action == "list":
            return ask("list").get("text") or "The user has shown no actions yet: \"Record\" in the browser panel does it."
        found = ask("steps", name=name)
        if found.get("error"):
            return f"Error: {found['error']}"
        if action == "steps":
            return found["text"]
        if action == "repair":
            done = ask("repair", name=name, step=step, called=called)
            return f"Error: {done['error']}" if done.get("error") else f"Offered to the user: step {step} of \"{done['name']}\" is called \"{called}\" now. They see it in the Actions window and decide."
        given = {str(key): str(value) for key, value in (data or {}).items()}
        refused = allowed({"action": "run", "name": found["name"]}, "\n".join([found["name"], *(f"{key}: {value}" for key, value in given.items()), *found["sites"]]))
        if refused:
            return refused
        done = ask("run", WAIT, name=name, data=given)
        return f"Error: {done['error']}" if done.get("error") else done["text"]

    return StructuredTool.from_function(recorded_actions, name="recorded_actions", description=DOC)
