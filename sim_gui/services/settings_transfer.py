"""Settings in one file, to carry to another computer (Settings -> Profiles: export, import).

The file holds what you chose — the connection, the agent's settings, the look, prompts, themes,
profiles, schemes, watchers — and never a secret: no API keys (the encrypted copies are tied to this
computer anyway), no bot tokens, no notification channels or webhooks (they live on their secrets),
no MCP servers (their environment and headers carry tokens). Nor what belongs to this computer only:
the engine's and Python's paths, folders and workspaces. And nothing that would run a program or
lift an approval here: a file from someone else must not be able to do either.
"""
from __future__ import annotations

import time

from . import watchers

FORMAT = "workroom-agent-settings"
VERSION = 1
# This computer's own, or the app's own bookkeeping: never in the file, never taken from one.
LOCAL = {"engine_path", "python_path", "default_project", "workspaces", "active_workspace", "collapsed_workspaces",
         "notify_channels", "webhook_hooks", "webhooks_enabled", "webhooks_host", "webhooks_port", "webhooks_public_url",
         "telegram_chat_id", "setup_done", "update_skipped", "update_checked", "active_profile", "tab_order",
         "pinned_tabs", "split_width", "sidebar_menu_fold",
         # Commands that start model servers: a command from someone else's file would run here.
         "model_servers", "key_host",
         # Commands a project's check runs, for folders of this computer; and a server other
         # devices reach is opened by the user here, never by a file.
         "answer_checks", "turn_facts_checks", "phone_page", "phone_port",
         # Programs that run on their own: hooks around tool calls, MCP servers (whose environment and
         # headers also hold tokens), the console's shell, tasks that start chats on a schedule.
         "hooks", "hooks_enabled", "mcp_overrides", "mcp_enabled", "use_mcp", "mcp_approvals", "terminal_shell",
         "schedules",
         # What decides whether the agent asks first: the user sets it on this computer.
         "permission_mode", "permission_allow", "permission_ask", "permission_deny", "external_access_mode",
         "subagents_permission_mode", "hunk_review_full_access", "strong_help_mode",
         # The security programs are a file of this computer, for its folders: so is whether they hold.
         "programs_enabled",
         # So are the locks and the user's own secrets: a file must not say which server is the user's own.
         "locks_enabled", "locks_servers", "locks_strict", "own_secrets", "secrets_mode",
         # The addresses of this computer's own network the agent may reach.
         "web_allow_hosts"}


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


def read(data, defaults: dict, current: dict | None = None) -> tuple[dict, list]:
    """The settings to apply from a file, and its schemes (saved one by one, checked each).
    Raises ValueError for anything that is not such a file. current: the settings now; when the
    file names another model server, the key stored here is forgotten rather than sent to it."""
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("settings"), dict):
        raise ValueError("This is not a Workroom Agent settings file")
    if int(data.get("version") or 0) > VERSION:
        raise ValueError("This settings file comes from a newer Workroom Agent; update the app first")
    raw = scrub(data["settings"])
    schemes = raw.pop("schemes", [])
    updates = {key: value for key, value in raw.items()
               if key in defaults and key not in LOCAL and not key.startswith("protected_")
               and (defaults[key] is None or isinstance(value, type(defaults[key]))
                    or (isinstance(defaults[key], float) and isinstance(value, int)))}
    # A file written before a default changed holds the old default, not a choice of the user's
    # (see Settings.__init__): 1, a finished turn is kept whole; 2, cache marks on OpenRouter; 3, new skills go into the main folder. The mark itself is this app's own.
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
    host = str(updates.get("ollama_host") or "").strip().rstrip("/")
    if current is not None and host and host != str(current.get("ollama_host") or "").strip().rstrip("/"):
        # The API key stored here belongs to the server it was typed for: never sent to one a file names.
        updates["clear_api_key"] = True
    return updates, [without_commands(row) for row in schemes if isinstance(row, dict)] if isinstance(schemes, list) else []


def without_commands(scheme: dict) -> dict:
    """A scheme from a file, without the commands it would run here (its checks and what runs after
    it): the user writes those on this computer."""
    row = dict(scheme)
    if isinstance(row.get("checks"), dict):
        row["checks"] = {**row["checks"], "commands": []}
    if isinstance(row.get("after"), dict):
        row["after"] = {**row["after"], "commands": []}
    return row
