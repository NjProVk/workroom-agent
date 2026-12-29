"""Settings in one file, to carry to another computer (Settings -> Profiles: export, import).

The file holds what you chose — the connection, the agent's settings, the look, prompts, themes,
profiles, schemes, watchers — and never a secret: no API keys (the encrypted copies are tied to this computer anyway),
no bot tokens, no notification channels or webhooks (they live on their secrets), no MCP servers
(their environment and headers carry tokens). Nor what belongs to this computer only: the engine's
and Python's paths, folders and workspaces. And nothing that would run a program or lift an approval
here: a file from someone else must not be able to do either (LOCAL).

What weakens a protection, sends data somewhere else, gives the agent more or changes the words it
reads is taken only after the user ticked it in a list that says what would change (ASKED). Every
setting of the app is in LOCAL, in ASKED or in the test's list of harmless ones
(tests/test_settings_transfer.py), so a new one cannot come in unnoticed.
"""
from __future__ import annotations

import time
from typing import NamedTuple

from . import connections, watchers
from .settings import SETTLED
from .workspace import remote_path

FORMAT = "workroom-agent-settings"
VERSION = 1
SHOWN = 20000  # characters of one value in the list the user decides by; more is told by its number
# This computer's own, or the app's own bookkeeping: never in the file, never taken from one.
LOCAL = {"engine_path", "python_path", "default_project", "workspaces", "active_workspace", "collapsed_workspaces",
         "notify_channels", "webhook_hooks", "webhooks_enabled", "webhooks_host", "webhooks_port", "webhooks_public_url",
         "telegram_chat_id", "setup_done", "update_skipped", "update_checked", "active_profile", "tab_order",
         "pinned_tabs", "split_width", "sidebar_menu_fold",
         # Commands that start model servers: a command from someone else's file would run here.
         "model_servers", "key_host", "connection", "env_key_host",
         # Commands a project's check runs, for folders of this computer; and a server other
         # devices reach is opened by the user here, never by a file.
         "answer_checks", "turn_facts_checks", "phone_page", "phone_port",
         # Programs that run on their own: hooks around tool calls, MCP servers (whose environment and
         # headers also hold tokens), the console's shell, tasks that start chats on a schedule.
         "hooks", "hooks_enabled", "mcp_overrides", "mcp_enabled", "use_mcp", "mcp_approvals", "terminal_shell",
         "schedules",
         # What decides whether the agent asks first: the user sets it on this computer.
         "permission_mode", "permission_allow", "permission_ask", "permission_deny", "permission_projects", "permission_looks", "external_access_mode",
         "subagents_permission_mode", "hunk_review_full_access", "strong_help_mode", "chat_talk", "layers_held", "layers_touched",
         # The security programs are a file of this computer, for its folders: so is whether they hold.
         "programs_enabled",
         # So are the locks and the user's own secrets: a file must not say which server is the user's own.
         "locks_enabled", "locks_servers", "locks_strict", "own_secrets", "secrets_mode", "secrets_covered",
         # The addresses of this computer's own network the agent may reach.
         "web_allow_hosts",
         # Kept by requests of their own (Settings.save leaves them alone).
         "proxies", "devices_enabled", "device_trust", "settings_profiles", "web_render_key_at",
         # Where pictures of this screen may go, and whether its key was told to be taken.
         "screen_hosts", "screen_key_told", "library_before"}


# -- What the user is asked about -------------------------------------------------------------------
def other(new, now) -> bool:
    return new != now


def elsewhere(new, now) -> bool:
    return str(new).strip().rstrip("/") != str(now or "").strip().rstrip("/")


def off(new, now) -> bool:
    return bool(now) and not new


def on(new, now) -> bool:
    return bool(new) and not now


def larger(new, now) -> bool:
    return new > now


def smaller(new, now) -> bool:
    return new < now


def weaker(*steps):
    """A choice between named steps, the strongest first."""
    return lambda new, now: new not in steps or (now in steps and steps.index(new) > steps.index(now))


def drops(new, now) -> bool:
    """Lines or rows of the present list are missing in the new one."""
    rows = [value.splitlines() if isinstance(value, str) else value for value in (new, now)]
    return any(row not in rows[0] for row in rows[1])


def adds(new, now) -> bool:
    return drops(now, new)


class Asked(NamedTuple):
    """One line of the list. label: its words (frontend/locales); settings: each with its own words and
    when its change matters. Ticked or not, they are taken together: an address without its model is of no use."""
    name: str
    label: str
    settings: dict


ASKED = (
    # Where the data goes.
    Asked("server", "serverTitle", {
        "ollama_host": ("baseUrl", elsewhere), "api_provider": ("providerType", other), "model": ("model", other),
        "openrouter_sort": ("orSort", other), "openrouter_order": ("orOrder", other), "openrouter_fallbacks": ("orFallbacksOthers", other),
        "openrouter_zdr": ("orAskNone", other),
        "sampling_extra": ("samplingExtra", other)}),
    Asked("connections", "connections", {"connections": ("connections", lambda new, now: len(connections.taken_from({"connections": now}, new)[0]) > len(now))}),
    Asked("models", "external", {
        "external_agents": ("external", other), "external_agents_enabled": ("externalEnable", on), "fallback_model": ("fallbackModel", other), "screen_model": ("screenModel", other),
        "goal_judge": ("goalJudge", other), "study_ahead": ("studyAheadTitle", on), "strong_help": ("helpTitle", on), "strong_help_model": ("helpModel", other),
        "strong_help_chat_limit": ("helpChatLimit", other), "strong_help_day_limit": ("helpDayLimit", other),
        "strong_help_month_limit": ("helpMonthLimit", other), "strong_help_calls": ("helpCallsLimit", larger), "chat_talk_limit": ("talkLimit", larger)}),
    Asked("research", "researchServices", {"research_services": ("researchServices", other)}),
    Asked("voice", "voice", {
        "voice_url": ("voiceUrl", other), "voice_api": ("voiceApi", other), "voice_model": ("voiceModel", other),
        "speech_engine": ("speechEngine", other), "speech_url": ("speechUrl", other), "speech_model": ("speechModel", other)}),
    Asked("library", "libraryTitle", {"library_embed_url": ("libraryEmbedUrl", other), "library_embed_model": ("libraryEmbedModel", other)}),
    Asked("render", "renderTitle", {"web_render": ("renderTitle", on), "web_render_url": ("renderUrl", other)}),
    Asked("media", "mediaRemoteMode", {"media_remote": ("mediaRemoteMode", weaker("never", "ask", "always"))}),
    Asked("console", "terminalShare", {"terminal_share": ("terminalShare", on)}),
    # What the agent reads as its instructions.
    Asked("words", "importWords", {
        "custom_prompts": ("prompts", other), "hidden_prompts": ("importHiddenPrompts", other), "active_system_prompt": ("promptDefault", other),
        "custom_commands": ("commands", other), "research_profiles": ("researchProfile", other), "research_profile": ("researchProfile", other),
        "compact_instructions": ("compactInstructions", other), "thinking_stop_note": ("thinkingStopNote", other),
        "thinking_stop_close": ("thinkingStopClose", other)}),
    Asked("project", "instructionsUse", {"project_instructions": ("instructionsUse", on)}),
    Asked("skills", "skills", {"skills_install_target": ("skillsTarget", other), "skills_custom_path": ("skillsTarget", other)}),
    # What protects.
    Asked("git", "secretGuard", {"secret_guard": ("secretGuard", off)}),
    Asked("prints", "mcpToolChanges", {"mcp_tool_changes": ("mcpToolChanges", off)}),
    Asked("two", "ruleOfTwoTitle", {"rule_of_two": ("ruleOfTwoTitle", off)}),
    Asked("frame", "outsideFrameTitle", {"outside_frame": ("outsideFrameTitle", off)}),
    Asked("mask", "secretMaskTitle", {"secret_mask": ("secretMaskTitle", weaker("all", "cloud", "off")), "secret_mask_words": ("secretMaskWords", drops)}),
    Asked("pieces", "hunkReview", {"hunk_review": ("hunkReview", off)}),
    Asked("notes", "notebookConfirm", {"notebook_confirm": ("notebookConfirm", off)}),
    Asked("copies", "commandSnapshots", {"command_snapshots": ("commandSnapshots", off),
                                         "command_snapshot_max_files": ("commandSnapshotMaxFiles", smaller)}),
    Asked("loops", "loopGuardTitle", {"loop_guard_enabled": ("loopGuardEnabled", off), "loop_guard_warn": ("loopGuardWarn", larger),
                                      "loop_guard_ask": ("loopGuardAsk", larger)}),
    Asked("turns", "turnLimitTitle", {"turn_limit_enabled": ("turnLimitEnabled", off), "turn_limit_minutes": ("turnLimitMinutes", larger),
                                      "turn_limit_calls": ("turnLimitCalls", larger), "turn_limit_default": ("turnLimitDefault", other)}),
    Asked("sites", "browserPrivacy", {"browser_privacy": ("browserPrivacy", off)}),
    Asked("updates", "updateCheck", {"update_check": ("updateCheck", off)}),
    Asked("phone", "mobileViewOnly", {"phone_view_only": ("mobileViewOnly", off)}),
    Asked("backups", "importBackups", {"trash_days": ("trashDays", smaller), "backup_keep": ("backupKeep", smaller)}),
    # What the agent may do, and who answers for the user.
    Asked("tools", "importTools", {
        "disabled_tools": ("importToolsOff", drops), "terminal_enabled": ("terminalEnabled", on),
        "terminal_agent": ("terminalAgentTools", on), "mcp_background": ("mcpBackground", on),
        "own_model_tools": ("ownToolsTitle", on), "watchers": ("watchersTitle", on), "show_once": ("shownSetting", on), "subagents_allow_tools": ("importSubagentTools", on), "subagents_allow_mcp": ("subagentsMcp", on)}),
    Asked("answers", "importAnswers", {
        "subagents_parent_answers": ("subagentsParentAnswers", on), "telegram_approvals": ("telegramApprovals", on),
        "telegram_answers": ("telegramAnswers", on)}),
    Asked("schedules", "schedulesEnabled", {"schedules_enabled": ("schedulesEnabled", on)}),
    Asked("extensions", "extensions", {"extensions_enabled": ("extensions", adds)}),
    Asked("tray", "trayItems", {"tray_items": ("trayItems", other)}),
    Asked("keys", "ownKeys", {"own_shortcuts": ("ownKeys", other)}),
)


def scrub(value):
    """Any secret inside (an "Other models" key, a profile's key): out, at any depth."""
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items() if not str(key).startswith("protected_")}
    if isinstance(value, list):
        return [scrub(item) for item in value]
    return value


def export(values: dict, defaults: dict, version: str, watched: list | None = None) -> dict:
    """watched: the watchers, which are kept beside the settings (services/watchers.py)."""
    settings = {key: scrub(value) for key, value in values.items()
                if key in defaults and key not in LOCAL and not key.startswith("protected_")}
    return {"format": FORMAT, "version": VERSION, "app": version, "exported": int(time.time()), "settings": settings,
            **({"watchers": watchers.carried(watched)} if watched else {})}


def opened(data) -> dict:
    """The file's settings without any secret; ValueError for anything that is not such a file."""
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("settings"), dict):
        raise ValueError("This is not a Workroom Agent settings file")
    if int(data.get("version") or 0) > VERSION:
        raise ValueError("This settings file comes from a newer Workroom Agent; update the app first")
    return scrub(data["settings"])


def brought(raw: dict, defaults: dict) -> dict:
    """The settings a file may bring at all."""
    updates = {key: value for key, value in raw.items()
               if key in defaults and key not in LOCAL and key != "schemes" and not key.startswith("protected_")
               and (defaults[key] is None or isinstance(value, type(defaults[key]))
                    or (isinstance(defaults[key], float) and isinstance(value, int)))}
    # A file written before a default changed holds the old default, not a choice of the user's
    # (see Settings.__init__): 1, a finished turn is kept whole; 2, cache marks on OpenRouter; 3, new skills go into the main folder; 4, what left the Experimental page is on. The mark itself is this app's own.
    try:
        seen = int(raw.get("defaults_seen") or 0)
    except (TypeError, ValueError):
        seen = 0
    updates.pop("defaults_seen", None)
    if seen < 1:
        updates.pop("keep_turn_tools", None)
    if seen < 2:
        updates.pop("prompt_cache_marks", None)
    if seen < 3 and updates.get("skills_install_target") == "test":
        updates.pop("skills_install_target")
    if seen < 4:
        for key in SETTLED:
            if updates.get(key) is False:
                updates.pop(key)
    # A folder on another computer: Windows would call that computer, and offer it the user's login, just by looking.
    if remote_path(updates.get("skills_custom_path", "").strip()):
        updates.pop("skills_custom_path")
        updates.pop("skills_install_target", None)
    for key in {"tray_items", "own_shortcuts"} & set(updates):
        updates[key] = [row for row in updates[key]
                        if not (isinstance(row, dict) and row.get("action") == "folder" and remote_path(str(row.get("value")).strip()))]
    return updates


def scheme_rows(raw: dict) -> list:
    rows = raw.get("schemes")
    return [without_commands(row) for row in rows if isinstance(row, dict)][:100] if isinstance(rows, list) else []


def matters(row: Asked, updates: dict, current: dict) -> list:
    return [key for key, (_label, when) in row.settings.items()
            if key in updates and key in current and when(updates[key], scrub(current[key]))]


def asked(data, defaults: dict, current: dict) -> list:
    """What the file would change that the user decides about, for the page to list: [{"name", "label"
    (a key of the interface's words) or "title" (a scheme's name), "changes": [{"label", "from", "to"}]}]."""
    raw = opened(data)
    updates = brought(raw, defaults)
    rows = []
    for row in ASKED:
        keys = matters(row, updates, current)
        if keys:
            rows.append({"name": row.name, "label": row.label, "changes": [
                {"label": row.settings[key][0], "from": said(scrub(current[key])), "to": said(updates[key])} for key in keys] + (own_fields(updates["connections"], current["connections"]) if row.name == "connections" else [])})
    for index, scheme in enumerate(scheme_rows(raw)):
        changes = scheme_powers(scheme)
        if changes:
            rows.append({"name": f"scheme-{index}", "title": str(scheme.get("name") or "")[:60], "changes": changes})
    return rows


def own_fields(rows, present) -> list:
    """What the connections of a file would add to every request, and which companies would answer: nothing of it is seen
    in their names."""
    new = connections.taken_from({"connections": present}, rows)[0][len(present):]
    shown = (("sampling_extra", "samplingExtra"), ("openrouter_order", "orOrder"), ("openrouter_sort", "orSort"), ("openrouter_fallbacks", "orFallbacksOthers"), ("openrouter_zdr", "orAskNone"))
    found = []
    for key, label in shown:
        told = [f"{row['name']}: {', '.join(value) if isinstance(value, list) else '+' if value is True else value or '–'}" for row in new
                for value in [row["values"].get(key)] if (value is False if key == "openrouter_fallbacks" else value)]
        if told:
            found.append({"label": label, "from": "", "to": said("\n".join(told))})
    return found


def said(value):
    """A value for the user to read: a switch as it is, a list by its rows, each with all that is in it."""
    if isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, list) and value and all(isinstance(row, dict) and isinstance(row.get("values"), dict) for row in value):
        value = [{"name": row.get("name"), "host": row["values"].get("ollama_host"), "model": row["values"].get("model")} for row in value]  # connections
    if isinstance(value, (list, dict)):
        rows = value if isinstance(value, list) else [f"{key}: {item}" for key, item in value.items()]
        value = "\n".join(" · ".join(str(item) for key, item in row.items() if key != "id" and item)
                          if isinstance(row, dict) else str(row) for row in rows)
    return value if len(value) <= SHOWN else f"{value[:SHOWN]}… (+{len(value) - SHOWN})"


def read(data, defaults: dict, current: dict | None = None, agreed=()) -> tuple[dict, list]:
    """The settings to apply from a file, and its schemes (saved one by one, checked each).
    current: the settings now. agreed: the names of what the user ticked in the list of asked(); the
    rest of that list stays as it is here."""
    current = {**defaults, **(current or {})}
    raw = opened(data)
    updates = brought(raw, defaults)
    for row in ASKED:
        if row.name not in agreed and matters(row, updates, current):
            for key in row.settings:
                updates.pop(key, None)
    if updates.get("ollama_host") and elsewhere(updates["ollama_host"], current.get("ollama_host")):
        # The API key stored here belongs to the server it was typed for: never sent to one a file names.
        updates["clear_api_key"] = True
    for key, place in (("external_agents", "host"), ("research_services", "url")):
        if key in updates:
            updates[key] = [keyless(row, place, current.get(key) or []) for row in updates[key]]
    return updates, [scheme if f"scheme-{index}" in agreed else without_powers(scheme) for index, scheme in enumerate(scheme_rows(raw))]


def keyless(row, place: str, present: list):
    """The same for a model or a search service that has a key here: at another address it loses the key."""
    old = next((one for one in present if isinstance(row, dict) and one.get("id") == row.get("id")), None)
    return {**row, "clear_key": True} if old is not None and old.get(place) != row.get(place) else row


# -- Schemes ---------------------------------------------------------------------------------------
def without_commands(scheme: dict) -> dict:
    """A scheme from a file, without the commands it would run here (its checks and what runs after
    it): the user writes those on this computer. Nor a folder on another computer."""
    row = dict(scheme)
    if isinstance(row.get("checks"), dict):
        row["checks"] = {**row["checks"], "commands": []}
    if isinstance(row.get("after"), dict):
        row["after"] = {**row["after"], "commands": []}
    if remote_path(str(row.get("project") or "").strip()):
        row["project"] = ""
    return row


def workers(scheme: dict) -> list:
    """The scheme's blocks and their helpers."""
    blocks = [row for row in scheme.get("blocks") or [] if isinstance(row, dict)]
    return [*blocks, *(helper for block in blocks for helper in block.get("helpers") or [] if isinstance(helper, dict))]


def scheme_powers(scheme: dict) -> list:
    """What a scheme would do past the user: full access, a run without them, a commit or a push."""
    changes = []
    if any(row.get("permission_mode") == "bypassPermissions" for row in [scheme, *workers(scheme)]):
        changes.append({"label": "bypass", "from": False, "to": True})
    if scheme.get("unattended"):
        changes.append({"label": "schemeUnattended", "from": False, "to": True})
    git = (scheme.get("after") or {}).get("git") if isinstance(scheme.get("after"), dict) else None
    if git in {"commit", "push"}:
        changes.append({"label": f"webhookGit_{git}", "from": False, "to": True})
    return changes


def without_powers(scheme: dict) -> dict:
    """The same scheme, asking for everything it did not have to ask for."""
    def asks(row):
        row = {**row, "permission_mode": "default"} if row.get("permission_mode") == "bypassPermissions" else dict(row)
        for key in ("blocks", "helpers"):
            if isinstance(row.get(key), list):
                row[key] = [asks(one) if isinstance(one, dict) else one for one in row[key]]
        return row
    row = {**asks(scheme), "unattended": False}
    if isinstance(row.get("after"), dict):
        row["after"] = {**row["after"], "git": "none"}
    return row
