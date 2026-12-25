"""Session commands shared by idle chat and the live input footer."""
from __future__ import annotations

from agent_sim.core.i18n import t


def _vision_clients(mode):
    pending, seen, clients = [mode], set(), []
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if callable(getattr(item, "set_vision_mode", None)):
            clients.append(item)
        for attr in ("_llm", "_agent_llm", "_json_llm", "_enhancer", "_planner", "_developer", "_reviewer"):
            child = getattr(item, attr, None)
            if child is not None:
                pending.append(child)
    return clients


def system(text: str) -> str:
    """A line from the console itself, not from the agent."""
    return f"{t('system')} {text}"


def compact_report(result) -> str:
    if not result.compacted:
        return system(result.reason or t("compact.notYet"))
    method_keys = {"model": "compact.byModel", "cleared": "compact.cleared", "thoughts": "compact.thoughts",
                   "extractive": "compact.extractive", "cut": "compact.cut"}
    how = t(method_keys.get(getattr(result, "method", ""), "compact.done"))
    cleared = t("compact.clearedCount", count=result.cleared) if getattr(result, "cleared", 0) else ""
    return system(t("compact.report", before=result.before_tokens, after=result.after_tokens, how=how + cleared))


def handle_chat_control(text: str, mode, control) -> str | None:
    parts = text.strip().split(maxsplit=1)
    if not parts:
        return None
    command, arg = parts[0].lower(), parts[1].strip() if len(parts) > 1 else ""
    if command in ("/recall-session", "/recall-all"):
        from agent_sim.core.session_history import recall_sessions
        try:
            return recall_sessions(mode, "all" if command == "/recall-all" else arg)
        except (OSError, ValueError) as exc:
            return system(t("recall.failed", error=exc))
    if command == "/compact":
        memory = getattr(mode, "memory", None)
        if memory is None:
            return system(t("compact.noMemory"))
        # "/compact <focus>" tells the summary what to keep in most detail.
        model = getattr(mode, "_llm", None)
        if model is not None and hasattr(memory, "acompact"):
            from agent_sim.core.summarize import run_compaction
            result = run_compaction(memory.acompact(model, force=True, instructions=arg, trigger="manual"))
        else:
            result = memory.compact(force=True)
        return compact_report(result)
    if command == "/rewind":
        from agent_sim.core.file_history import rewind
        try:
            return system(rewind(int(arg or "1")))
        except (ValueError, OSError, PermissionError, RuntimeError) as exc:
            return system(t("rewind.failed", error=exc))
    if command == "/permissions":
        from agent_sim.core.permissions import permissions_command
        try:
            return permissions_command(arg)
        except ValueError as exc:
            return system(str(exc))
    if command == "/plan":
        from agent_sim.core.plan_mode import plan_command
        return plan_command(arg)
    if command in ("/cost", "/stats"):
        from agent_sim.core.observability import session_metrics
        import json
        return system(json.dumps(session_metrics.snapshot(), ensure_ascii=False))
    if command == "/stop-tool":
        # The reason reaches the model with the cancelled call: English.
        return control.request_tool_cancel(arg or "The user stopped the current tool call.")
    if command == "/mcp":
        from agent_sim.mcp_client.allow_list import session_mcp_command

        def restarted(message):
            print("\n" + message, flush=True)
            control.push_inject(message)

        return session_mcp_command(arg, on_restart=restarted if getattr(control, "running", False) else None)
    if command == "/ui":
        if arg.lower() in ("tui", "classic"):
            control.ui_mode = arg.lower()
        elif arg and arg.lower() != "status":
            return system("/ui tui|classic|status")
        return system(t("ui.mode", mode=control.ui_mode))
    if command == "/subagents":
        from agent_sim.core.subagents import subagents_command

        return subagents_command(mode, arg)
    if command != "/vision":
        return None
    arg = arg.lower() or "status"
    if arg not in ("on", "off", "auto", "status", "toggle"):
        return system(t("vision.usage"))
    clients = _vision_clients(mode)
    if not clients:
        return system(t("vision.noClient"))
    if arg == "toggle":
        arg = "off" if any(client.vision_available for client in clients) else "on"
    if arg != "status":
        for client in clients:
            client.set_vision_mode(arg)
    statuses = list(dict.fromkeys(client.vision_status() for client in clients))
    return system(t("vision.status", status="; ".join(statuses)))
