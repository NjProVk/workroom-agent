"""Settings in one file, to carry to another computer (Settings -> Profiles: export, import).

The file holds what you chose — the connection, the agent's settings, the look, prompts, themes,
profiles, schemes — and never a secret: no API keys (the encrypted copies are tied to this
computer anyway), no bot tokens, no notification channels or webhooks (they live on their secrets).
Nor what belongs to this computer only: the engine's and Python's paths, folders and workspaces.
"""
from __future__ import annotations

import time

FORMAT = "workroom-agent-settings"
VERSION = 1
# This computer's own, or the app's own bookkeeping: never in the file, never taken from one.
LOCAL = {"engine_path", "python_path", "default_project", "workspaces", "active_workspace", "collapsed_workspaces",
         "notify_channels", "webhook_hooks", "webhooks_enabled", "webhooks_host", "webhooks_port", "webhooks_public_url",
         "telegram_chat_id", "setup_done", "update_skipped", "update_checked", "active_profile", "tab_order",
         "pinned_tabs", "split_width",
         # Commands that start model servers: a command from someone else's file would run here.
         "model_servers",
         # Commands a project's check runs, for folders of this computer; and a server other
         # devices reach is opened by the user here, never by a file.
         "answer_checks", "phone_page", "phone_port"}


def scrub(value):
    """Any secret inside (an "Other models" key, a profile's key): out, at any depth."""
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items() if not str(key).startswith("protected_")}
    if isinstance(value, list):
        return [scrub(item) for item in value]
    return value


def export(values: dict, defaults: dict, version: str) -> dict:
    settings = {key: scrub(value) for key, value in values.items()
                if key in defaults and key not in LOCAL and not key.startswith("protected_")}
    return {"format": FORMAT, "version": VERSION, "app": version, "exported": int(time.time()), "settings": settings}


def read(data, defaults: dict) -> tuple[dict, list]:
    """The settings to apply from a file, and its schemes (saved one by one, checked each).
    Raises ValueError for anything that is not such a file."""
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
    return updates, schemes if isinstance(schemes, list) else []
