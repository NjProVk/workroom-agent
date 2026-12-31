"""Small allowlisted RPC boundary between the local UI and Python services."""
from __future__ import annotations

import base64
from contextlib import contextmanager
import json
import os
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QRunnable, QThreadPool, QTimer, Signal, Slot, QUrl

from agent_sim.core import own_files
from .qt_parts import QDesktopServices, QFileDialog, QGuiApplication, QImage
from .engine.process import AgentProcess
from .engine.subagent_questions import at_computer
from .ready_engines import NEXT_SPARE, SPOKEN, ReadyEngines
from .terminal_host import DRAFT, TerminalHost
from .channel_hub import ChannelHub
from .console import place as console_place
from .console.surroundings import Terminals
from .page_view import to_json
from .viewers import OF_ONE, Asked, Viewer, of_the_viewer
from . import lock_desk
from .file_desk import FileDesk
from .own_servers import OwnServers
from .secret_desk import without_secrets
from .webhooks import WebhookServer
from .scheme_team import EVENTS as TEAM_EVENTS
from .schemes import GOING, SchemeRunner
from agent_sim.core import agent_trash, folders, hosts, only_looks, text_files
from .services.programs import PROGRAM_TOOLS
from .services.settings import DEFAULTS, Settings, atomic_json
from .services.store import BEGAN, Store, agents_at_work, now, apply_event, backup_sessions, mend_continuation
from .services import answer_extras, chat_titles, proxies, whose, workspace, worktrees
from .services import export as chat_export, extensions, notifications, search as chat_search
from .services.outputs import Outputs
from .power import Power, serves
from .server_wait import ServerWait, near, place
from .task_queue import wants
from .services.changes import ChangeTracker
from .services.channels.base import ALWAYS
from .services.browser import relay_request
from .services import cli_import, external_models, goals, icons as icon_files, points as page_points, research, sampling, schedules, skills, themes, transfers, turns
from .services import stats as chat_stats_service, turn_facts, voice
from . import answer_checks, i18n, task_queue
from .services import connections, kept_base, openrouter_privacy, providers, settings_transfer, updates as app_updates
from datetime import datetime
from .services.mcp import NAME, bundled_servers, configured_servers, import_servers, names_of_own, server_config
from .services.mcp_rename import RULE_LISTS, Rename, without_permits
from .services.instructions import read_instructions, write_instructions
from .services.wrong import Wrong, said

from sim_gui.version import VERSION
IMAGE_KINDS = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg", b"GIF87a": ".gif", b"GIF89a": ".gif"}
THUMB = re.compile(r"data:image/jpeg;base64,[A-Za-z0-9+/=]{1,400000}")


def decode_images(rows, limit=6, largest=15 * 2 ** 20):
    """Pictures pasted or dropped into the composer: (name, extension, bytes, thumbnail).
    The kind comes from the bytes, not the name; the thumbnail is shown in the chat."""
    pictures = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        data_url = str(row.get("data", ""))
        try:
            data = base64.b64decode(data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url, validate=True)
        except (ValueError, IndexError):
            raise ValueError("An attached image could not be read") from None
        if len(data) > largest:
            raise ValueError("An attached image is larger than 15 MB")
        extension = next((suffix for magic, suffix in IMAGE_KINDS.items() if data.startswith(magic)), None)
        if extension is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            extension = ".webp"
        if extension is None:
            raise ValueError("Attach PNG, JPEG, GIF or WebP images")
        thumb = str(row.get("thumb", ""))
        pictures.append((str(row.get("name") or "image")[:120], extension, data, thumb if THUMB.fullmatch(thumb) else ""))
    return pictures


# A dropped text file this size or smaller goes into the message itself; a larger one is a path.
INLINE_FILE_CHARS = 200_000


def decode_files(rows, limit=8, largest=20 * 2 ** 20):
    """Files dragged into the composer from any folder: (name, bytes). The browser never says
    where a dropped file lives, so its contents come with the message."""
    files = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        data_url = str(row.get("data", ""))
        try:
            data = base64.b64decode(data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url, validate=True)
        except (ValueError, IndexError):
            raise ValueError("An attached file could not be read") from None
        if len(data) > largest:
            raise ValueError("An attached file is larger than 20 MB")
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", Path(str(row.get("name") or "file")).name).strip(" .")[:120] or "file"
        files.append((name, data))
    return files


def file_text(data):
    """The text of a file, or None for a binary one."""
    encoding = text_files.encoding_of(data)
    if encoding == "latin-1" or (b"\x00" in data[:8192] and not encoding.startswith("utf-16")):
        return None
    return text_files.decode(data, encoding)
# Changed without restarting a chat's engine: approvals are pushed, planning rides on each message.
LIVE_OPTIONS = {"mcp_approvals", "planning_enabled", "sampling", "sampling_extra",
                # The engine's texts follow the interface's language with each message.
                "language",
                # Permission rules are pushed to running engines ("deny always" on a card, Settings),
                # and so are the local addresses the agent may reach.
                "permission_allow", "permission_ask", "permission_deny", "web_allow_hosts",
                # The security programs' files, closed to every chat's tools (program_hub.py).
                "program_files"}
# What the composer's Mode menu chooses for one chat (its "mode"), over Settings: a chat that chose
# nothing follows them, and another chat never sees it.
CHAT_MODE = {"planning_enabled": bool, "deep_research": bool, "research_profile": str, "active_system_prompt": str}
# What push_permissions sends to running engines when it changes.
PUSHED_RULES = ("permission_allow", "permission_ask", "permission_deny", "permission_projects", "permission_looks", "web_allow_hosts")
# The tools a rule "edit_file(src/*)" of a card's "Always" is for: a change is a change, whichever of them makes it.
CHANGES = ("edit_file", "write_file", "multi_edit", "apply_patch")
# A turn ended by these is the network's or the model server's fault: it may be tried again.
NETWORK_ERROR = re.compile(
    r"connect(ion)?[ _]?(error|refused|reset|aborted|closed)|APIConnectionError|ConnectError|ConnectTimeout|"
    r"RemoteProtocolError|ReadError|ReadTimeout|timed? ?out|Server disconnected|peer closed|incomplete chunked|"
    r"No connection could be made|actively refused|Service Unavailable|Bad Gateway|Gateway Time-?out|"
    r"Internal Server Error|InternalServerError|APITimeoutError|Error code: 5\d\d|\b50[0234]\b", re.I)
# Fields the sidebar and search need. Everything else stays out of frequent messages.
SUMMARY_KEYS = ("id", "title", "description", "project", "workspace_id", "pinned", "archived",
                "status", "created", "updated", "source", "parent_id", "temporary", "background_running", "unread",
                "holds")  # which chat waits for whose word (chat_talk.py)
# What a background command looks like to the page: no more than this many per chat.
BACKGROUND_SHOWN = 30
# The agent's answer when the user lets a question go unanswered (Settings -> Agent).
QUESTION_TIMEOUT = ("SYSTEM EVENT: The user did not answer within {minutes} min and may be away from the computer. "
                    "Do not wait for them and do not ask this question again now. Choose the most reasonable option "
                    "yourself from what you know, continue the task, and say in your final answer which assumption you made.")
# An automatic notification is skipped when the agent sent one this recently.
NOTIFIED_RECENTLY = 90
# What a proxy is checked with (Settings -> Proxies): a small page that says the address it saw.
PROXY_CHECK_URL = "https://www.cloudflare.com/cdn-cgi/trace"
# How long OpenRouter's list of a model's companies and prices is used before it is asked again (s).
PRICE_LIST_AGE = 1800
# Several chats at once from the sidebar: what can be done to them.
BULK_ACTIONS = {"archive", "unarchive", "pin", "unpin", "move", "trash"}
# Engine events that add to the newest message (and may begin it).
MESSAGE_EVENTS = {"content", "thinking", "thinking_done", "tool_args", "tool_call", "tool_result", "error", "cancelled",
                  "done", "notice", "thinking_stopped"}
# With the app's window in front, an approval reaches the phone only if it is still open after this long.
APPROVAL_GRACE = 30
# Settings the turn guard reads; they ride on each message, so changing them needs no new engine.
GUARD_KEYS = ("turn_limit_enabled", "turn_limit_minutes", "turn_limit_calls", "turn_limit_timeout", "turn_limit_default",
              "loop_guard_enabled", "loop_guard_warn", "loop_guard_ask", "loop_guard_timeout", "language")
# How often the schedule is looked at, in milliseconds.
SCHEDULE_TICK = 20000


def stamp(owner):
    """When the newest message of a chat (or a subagent) began, for the time shown beside it.
    Only live events are stamped: an imported chat keeps no made-up times."""
    messages = owner.get("messages") or []
    if not messages:
        return
    messages[-1].setdefault("at", now())
    for block in reversed(messages[-1].get("blocks") or []):
        # A call's own times: made, and its result in.
        if block.get("type") == "tool" and "ended" not in block:
            if "started" not in block and (block.get("state") == "running" or block is messages[-1]["blocks"][-1]):
                block["started"] = round(time.time(), 2)
            if "started" in block and block.get("state") != "running":
                block["ended"] = round(time.time(), 2)


def stamp_end(owner, writing):
    """The answer that was being written (writing: its id) is finished now, and so are its calls."""
    message = (owner.get("messages") or [None])[-1]
    if not message or message.get("id") != writing or not message.get("complete"):
        return
    message["ended"] = now()
    for block in message.get("blocks") or []:
        if "started" in block:
            block.setdefault("ended", round(time.time(), 2))


def being_written(owner):
    """The id of the answer a chat (or a subagent) is writing, or None."""
    message = (owner.get("messages") or [None])[-1]
    return message.get("id") if message and message.get("role") == "assistant" and not message.get("complete") else None


def kept_model(options, host, connection="") -> str:
    """The model a chat goes on with: its own, while it works with the server it was chosen on.
    One the fallback put in for a while is not its own."""
    from agent_sim.core.hosts import same_server
    model, before = str(options.get("model") or ""), options.get("ollama_host")
    if connection and options.get("connection") and options["connection"] != connection:
        return ""
    return "" if options.get("fallback_profile") or (before and before != host and not same_server(before, host)) else model


def stale_background(session):
    """Background commands die with their engine: none of them is running any more."""
    tasks = session.get("background_tasks") or []
    for task in tasks:
        if task.get("status") == "running":
            task["status"] = "closed"
    session["background_running"] = 0


def channel_docs() -> str:
    """How to write a notification channel of your own (docs/CHANNELS.en.md), for an AI to read."""
    return (own_files.beside("docs") / "CHANNELS.en.md").read_text(encoding="utf-8")


def temporary_folder() -> str:
    """A folder of its own in the system's Temp, for a chat started without a project."""
    root = Path(tempfile.gettempdir()) / "AgentSim"
    folder = root / f"chat-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True, exist_ok=False)
    return str(folder.resolve())


def is_temporary(folder) -> bool:
    """Whether it is a folder made so: one chat's own, with a name for the app alone (the page knows it too: folderName, app.js)."""
    path = Path(str(folder or ""))
    return path.parent.name == "AgentSim" and bool(re.fullmatch(r"chat-\d{8}-\d{6}-[0-9a-f]{6}", path.name))
# Sent on demand: these can be large and do not change with every streamed token.
# What a chat of its own may set over the app's settings (a scheme's block: its tools, MCP,
# subagents, and in its advanced settings its model, reasoning, generation parameters and more).
OVERRIDABLE = {"disabled_tools", "use_mcp", "mcp_enabled", "subagents_enabled", "permission_allow", "permission_deny",
               "plan_read", "ollama_host", "api_provider", "model", "model_profile", "use_think", "reasoning_effort",
               "openrouter_order", "openrouter_sort", "openrouter_fallbacks", "openrouter_zdr",
               "sampling", "model_context_tokens", "context_auto", "max_tool_concurrency", "model_silence_timeout",
               "subagents_max_concurrent", "subagents_max_turns", "subagents_timeout", "subagents_allow_tools",
               "subagents_allow_mcp", "skills_enabled", "persistent_memory", "vision_enabled", "scheme_block",
               # A team block's role, links and helpers (sim_gui/scheme_team.py), and its turns unlimited.
                "scheme_team", "turn_limit_enabled", "devices_enabled",
                # The saved connection its model was chosen with (services/connections.py).
                "connection"}
STREAM_EXCLUDED = {"messages", "tool_catalog", "subagents", "options", "timeline", "cut_answers"}
LONG_WORK = 15_000  # ms of work after which the page is told that its request is alive (it gives one 30 s)
# Python removes these keys; a delta must say so explicitly, or the UI keeps the old value.
VOLATILE_KEYS = ("question", "pause", "activity", "goal", "retry", "server", "help", "picked")
# Large values that are replaced whole when they change, never written to: they go to the page then
# and not with every piece of an answer.
RARELY_CHANGED = ("changes", "context_breakdown", "options", "layers", "question")
# Events of a turn, dropped while the engine ends one whose message was cancelled (Bridge.undo).
OF_A_TURN = SPOKEN | {"question", "telemetry", "stats", "status", "pause", "turn_usage", "turn_timeline", "turn_finished", "turn_files",
                      "steering_left", "context_breakdown", "chat_title"}
# How much of a chat being answered is written to the disk, in bytes a second (Bridge.flush).
SAVED_A_SECOND = 150_000
# After the page's own time to cancel a message (send_delay_ms) its last click is still on its way.
UNDO_GRACE = 250


# Of what a terminal allows beforehand (console/run.py): a rule about a tool, and no command.
COMMANDS = ("run_command", "terminal_run")  # the tools that run a command line
WHOLE_RULE = re.compile(r"mcp__\S+$|[a-z_]+\(.*\)$", re.S)


class WorkRunning(Exception):
    """What the user asked for ends the chat's engine, and with it what the agent left running in the
    background: the page asks first (Bridge.end_work)."""
    def __init__(self, question):
        super().__init__("Work is running in the background")
        self.question = question


# What the page asks for that may end the chat's engine: it can put the question.
ENGINE_ENDS = {"send", "continue", "message_edit", "regenerate", "variant", "turn_revert"}


class TaskSignals(QObject):
    done = Signal(object, object)


class Task(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = TaskSignals()

    def run(self):
        try:
            self.signals.done.emit(self.function(), None)
        except Exception as exc:
            self.signals.done.emit(None, said(exc))


# Settings the app keeps for itself (the page, the trash, notifications, schemes...): never sent to
# an engine, so changing one never restarts it. An engine reads every other setting from its
# options (tests/test_settings_reach.py checks that no setting the engine reads is in here).
# Messages of one chat that compaction keeps word for word, and how long one may be.
PIN_LIMIT, PIN_CHARS = 30, 20000
# What the MCP editor shows in place of a stored environment value or header (a token).
MCP_MASK = "********"
PAGE_ONLY = frozenset({"keep_awake", "permission_projects", "permission_looks", "protected_key", "protected_own_secrets", "own_secrets", "secrets_mode", "secrets_covered", "theme", "theme_light", "theme_dark", "scheme_team_mode", "font_size", "ui_scale", "worktree_mode", "render_fps",
    "workspaces", "active_workspace", "default_project", "pinned_panels", "shortcuts", "own_shortcuts",
    "collapsed_workspaces", "interface_gpu", "composer_markdown", "composer_code_blocks", "change_card", "send_delay_ms", "background_auto_continue",
    "custom_prompts", "hidden_prompts", "active_system_prompt", "custom_themes", "custom_commands", "model_servers", "key_host", "connections", "connection", "env_key_host", "engine_ready",
    # The app's own business: the trash, copies, question timer and the Telegram details.
    "trash_days", "backup_keep", "ask_user_timeout", "unattended_approval_timeout", "notifications_enabled", "telegram_chat_id",
    "notify_when_waiting", "protected_telegram_token", "telegram_answers", "steering_wait",
    "extensions_enabled", "builtin_extensions_off", "extension_views", "telegram_approvals", "desktop_notifications", "desktop_notify_finished",
    "desktop_notify_waiting", "desktop_notification_sound", "show_message_time", "composer_history",
    # Slots ride on each message, so switching them needs no new engine.
    "llama_slots", "mark_unread", "show_message_tokens", "schedules_enabled", "schedules", *GUARD_KEYS,
    "show_draft_marks", "auto_retry_enabled", "auto_retry_attempts", "auto_retry_delay", "fallback_model",
    "tray_enabled", "tray_close_to_tray", "tray_notifications", "tray_items", "custom_icons", "app_logo",
    "setup_done", "update_check", "update_skipped", "update_checked",
    "browser_tab_side", "changes_tab_side", "files_tab_side", "pinned_tabs", "changes_open_in_tab", "files_open_in_tab",
    "sidebar_side", "tab_close_side", "split_side", "menu_side",
    "line_spacing", "reading_font", "high_contrast", "safe_colors", "less_motion", "one_hand_keys",
    # Sent with each message, or the app's own: none of them needs a new engine.
    "chat_titles", "thinking_stop_mode", "thinking_stop_note", "thinking_stop_close",
    "script_guard", "script_guard_scripts", "script_guard_words", "script_guard_way", "compact_through_cache", "prompt_cache_marks",
    "compact_instructions", "compact_archive", "secret_mask", "secret_mask_words", "subagents_messages",
    "task_queue", "task_board", "answer_check", "answer_checks", "turn_facts", "turn_facts_return", "turn_facts_checks",
    "strong_help_chat_limit", "strong_help_day_limit", "strong_help_month_limit", "strong_help_calls", "library_mode", "library_embed_url", "library_embed_model",
    "chat_talk", "chat_talk_limit", "layers_held", "layers_touched", "own_model_tools", "watchers", "study", "study_ahead", "device_trust", "point_edit", "show_once", "memory_line", "screen_key", "screen_key_told", "screen_where", "screen_model", "screen_hosts", "library_before",
    "phone_page", "phone_port", "phone_view_only",
    "goal_judge", "goal_max_turns", "goal_stall_turns",
    "show_cache_stats", "cache_warn_tokens", "answer_variants", "confirm_regenerate", "split_view", "split_width", "sidebar_menu_fold",
    "show_todo_panel", "show_outline", "settings_profiles", "profiles_switcher", "active_profile",
    # The page's own: quoting, links, keys, tab order, statistics, voice input; and the
    # console, which the app runs (the engine knows whether its tools are there, and how long a
    # command may run: terminal_timeout is the engine's too).
    "media_inline", "media_gif_autoplay", "media_remote", "quote_selection", "clickable_paths", "chat_shortcuts", "tab_drag", "tab_order", "stats_page",
    "voice_enabled", "voice_url", "voice_api", "voice_language", "voice_model", "voice_auto_send",
    "speech_enabled", "speech_engine", "speech_url", "speech_model", "speech_voice", "speech_rate", "speech_auto",
    "terminal_shell", "terminal_share", "terminal_share_chars", "terminal_tab_side",
    "anim_thinking", "anim_tool", "anim_size",
    # Notification channels, webhooks and schemes are the app's: their secrets never reach an engine.
    "notify_channels", "protected_channel_secrets", "webhooks_enabled", "webhooks_host", "webhooks_port",
    "webhooks_public_url", "webhook_hooks", "protected_hook_tokens", "schemes",
    # A chat under a security program is told so by program_hub.place, any other chat nothing.
    "programs_enabled"})


class Bridge(QObject):
    response = Signal(str)
    changed = Signal(str)
    # A message to the user's Telegram bot, heard on the watcher's thread and handled on this one.
    telegram_event = Signal(object)
    # A model server the app started answered, ended or was stopped: heard on its watcher's thread.
    servers_event = Signal()
    # A security program refused a chat something, or the chat works from another machine now: heard on the
    # thread of the connection or the call it was about.
    program_event = Signal(str, object)

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.untold, self.page_there = [], False  # what the user is to hear once there is a page (tell)
        self.terminals = Terminals()
        self.page = Viewer(lambda channel, raw: (self.response if channel == "r" else self.changed).emit(raw))
        self.viewers, self.viewer = [self.page], self.page  # who looks at the chats, and who of them is being served now
        self.page.draws_page = True
        self.served, self.serving_for = None, []  # the page for a browser far away, and the consoles that hold it open (workroom serve)
        self.store = Store(settings.directory)
        self.sessions = {s["id"]: s for s in self.store.list()}
        if self.store.mended:
            self.tell_of_base("phoneChats", self.store.mended, "sessions")
        for session in self.sessions.values():
            session.setdefault("began", 0 if session.get("messages") else BEGAN)
            # The time since the app closed was not spent working.
            started = session.get("stats", {}).pop("turn_started", None)
            if session.get("goal"):  # a check under way when the app closed is asked again
                session["goal"].update(checking="", waiting=False)
            if (session.get("check") or {}).get("status") == "running":
                # The project's check was running when the app closed: nobody waits for it now.
                session.pop("check", None)
                session["check_fixes"] = 0
                self.store.save(session)
            waited = (session.pop("server", None) or {})
            if waited.get("held"):
                ServerWait.never_sent(session, waited)
            cut = session.get("status") != "idle" or waited.get("held")
            if cut or agents_at_work(session):  # an answered chat's subagents went with their engine too
                apply_event(session, {"type": "worker_exit"})
                if cut:
                    self.lost_turn(session, started, begun=not waited.get("held"))
                self.store.save(session)
            if session.get("background_running") or any(row.get("status") == "running" for row in session.get("background_tasks") or []):
                stale_background(session)
                self.store.save(session)
            session.pop("retry", None)  # its timer went with the app
            if is_temporary(session.get("project")):
                session["temporary"] = True
        # Until 0.11.2 a new chat begun from a temporary one took its folder for a project, and so did all the chats after it.
        if is_temporary(was := settings.values.get("default_project")):
            settings.values["default_project"], drafts = "", self.store.drafts()
            if f"new:{was}" in drafts and not (drafts.get("new:") or {}).get("text"):
                self.store.save_draft("new:", drafts[f"new:{was}"])  # what was being typed there
        self.last_notified = {}  # chat id -> when a notification about it last went out
        # The pictures and clips answers show: the local server gives each out by its ticket.
        from sim_gui.services.media import Tickets
        self.media_tickets = Tickets()
        self.folder_ahead = ""  # the temporary folder of the next chat that begins without a project (next_folder)
        # Questions sent to Telegram to be answered there: message id -> (chat id, question id).
        self.telegram_questions = {}
        # Buttons under those messages: token -> {sid, qid, choices, message_id}. A token is made
        # for one card, so an old button can never answer a newer question.
        self.telegram_buttons = {}
        self.telegram_error = ""
        # llama.cpp KV-cache slots: chat id -> slot, the chats in the order they were last used,
        # and how many slots the server has (0 until an engine has asked it).
        self.slots, self.slot_recent, self.llama_total = {}, [], 0
        self.llama_totals, self.slot_servers = {}, {}  # by server: chats may work with several (Settings -> Connection)
        # Scheduled tasks: only times after this start count (none is caught up), each task's last
        # run is kept in schedule-state.json, and a task for a busy chat waits for it to be free.
        self.schedule_since, self.schedule_seen = datetime.now(), None
        self.schedule_state = self.load_schedule_state()
        self.pending_schedules = {}
        self.replies = notifications.ReplyWatcher(self.telegram_event.emit)
        # ntfy, Matrix, e-mail and the other channels of Settings -> Notifications.
        self.channels = ChannelHub(self)
        # Settings -> Webhooks: the agent started from outside (off unless switched on).
        self.webhooks = WebhookServer(self)
        self.webhooks.apply()
        # Schemes: blocks with their own prompts and tools, linked into a chain (Schemes in the sidebar).
        self.schemes = SchemeRunner(self)
        self.telegram_event.connect(self.telegram_received)
        # Tasks in the sidebar: tasks done one after another, each in a chat of its own.
        from .task_queue import TaskQueue
        self.queue = TaskQueue(self)
        # Settings -> Agent, Research, Phone: a project's check before the answer, its library, the phone page.
        from .answer_checks import AnswerChecks
        self.checks = AnswerChecks(self)
        from .strong_help import StrongHelp
        self.help = StrongHelp(self)
        from .library_hub import LibraryHub
        from .services.places import Places
        self.library = LibraryHub(self)
        self.places, self.taken = Places(settings.directory), set()  # taken: projects whose folder's name another folder has now
        from .watch_hub import WatchHub
        self.watchers = WatchHub(self)
        from .memory_hub import MemoryHub
        self.memory = MemoryHub(self)
        from .notes_hub import NotesHub
        self.notes = NotesHub(self)  # the user's own, which no model is given
        from .shown_hub import ShownHub
        self.shown = ShownHub(self)  # what the person showed once in the browser
        from .study_hub import StudyHub
        self.study = StudyHub(self)
        self.lock_desk = lock_desk.LockDesk(self)
        self.help.exit.locks = lock_desk.HelpLocks(self.lock_desk)
        self.lock_desk.guard_own_requests()
        self.file_desk = FileDesk(self)  # what the page shows of files: a project's, and their changes
        self.own_servers = OwnServers(self)  # those that come with the app, where their packages have yet to come
        from .chat_talk import ChatTalk
        self.talk = ChatTalk(self)  # chats that write to each other
        self.talk.load()
        from .layers import LayerDesk
        self.layers = LayerDesk(self)  # requests that can be switched off one by one
        threading.Thread(target=self.lock_desk.secret_desk.warm, daemon=True).start()
        # One's own model: the engine and the model fetched, started and tried (the setup, Settings -> Model servers).
        from .own_model_hub import OwnModelHub
        self.own_model = OwnModelHub(self)
        # Engines on their way out (chat id -> process), and those started before they are needed.
        self.leaving = {}
        self.ready = ReadyEngines(self)
        from .phone import PhoneServer
        self.phone = PhoneServer(self)
        self.phone.apply()
        from .device_host import DeviceHost
        self.devices = DeviceHost(self)  # Settings -> Devices
        self.devices.apply()
        from .screen_ask import ScreenAsk
        self.screen = ScreenAsk(self)  # a piece of the screen selected in any program, and a question about it
        self.processes = {}
        self.fresh_sessions = set()  # chats created by a message that has not reached the engine yet
        self.pending_background = {}  # chat id -> background results waiting for the chat to be free
        self.agents_awaited = set()  # chats that have answered while their subagents still work (turn_done)
        self.pending_steering = {}  # chat id -> the user's mid-turn messages its last turn did not take ({id, text})
        self.takes = {}  # message id -> (rpc id, chat id): a message being taken back from the engine
        self.subagent_takes = {}  # the same for a message to a subagent: (rpc id, chat id, subagent id)
        self.steering_files = {}  # message id -> the pictures and dropped files it was sent with, while it waits
        self.network_failed = {}  # chat id -> the network or server error that ended its turn
        self.retries = {}  # chat id -> automatic retries made since the last turn that went through
        self.aside = {}  # chat id -> the chat before its end was cut off, until the model is asked (set_aside)
        self.sent = {}  # chat id -> the chat before the message just sent, while that can be cancelled (hold_sent)
        self.undoing = {}  # chat id -> the cancelled message whose turn the engine is ending
        # OpenRouter's companies for a model, with their prices and quantization: model -> (when, list).
        # The chat's figures (an answer's precision, the next message's price) ask often; the list
        # changes slowly.
        self.price_lists = {}
        # Settings -> Bug bounty: the security programs and whose chats they hold.
        from .finding_page import FindingPage
        from .program_hub import ProgramHub
        from .program_page import ProgramPage
        self.program_hub = ProgramHub(self)
        self.program_event.connect(self.program_heard)
        self.program_page = ProgramPage(self.program_hub)
        self.finding_page = FindingPage(self.program_hub, self.program_page)
        self.proxy_error = ""
        # The user's proxies on 127.0.0.1 (Settings -> Proxies): listening from the start, so a chat's
        # engine and the browser find them.
        self.start_proxies()
        self.fallback_chats = set()  # chats on the fallback model until the main server answers again
        # Commands for the page (from the tray) while no window is open: they wait for it.
        self.page_queue = []
        self.page_connected = lambda: True
        self.has_window = lambda: True  # or a tray icon that opens one; an app without either says so (console_host.py, app.run_server)
        # This process has no screen, though a window of the app may be open on one: it was started from an SSH line, and somebody has opened
        # the app at the computer since. No dialog of the system's can open then, and the clipboard is the window's program's.
        self.blind = lambda: False
        self.on_that_screen = dict  # what a program needs to open there: DISPLAY and its like (console_host.py)
        self.last_diagnostics = {}
        self.servers_told = {}  # MCP server -> why it did not start, as a chat has been told
        self.process_options = {}
        self.dirty = set()
        self.tasks = set()
        self.configuration_revision = 0
        self.dialog_owner = None
        self.make_way = lambda: None  # the page in a window of another program: see web_host.DialogOwner
        self.door = None  # where consoles come in, once the app has opened it (console_door.py)
        self.told_of_command = False  # a newer version is out, and it comes by a command in a terminal (own_files.upgrade)
        # Shows a notification as the app's own (the tray's notify); None: the page shows it.
        self.notifier = None
        self.page.page_view.cover = self.lock_desk.secret_desk.cover
        self.asked = None  # the request being answered
        # Each chat's console (Settings -> Console), shared by the user and the chat's agent.
        self.terminal_host = TerminalHost(self)
        # Model servers the app starts itself (Settings -> Model servers); the ones marked so start with it.
        from .services import model_servers
        self.servers = model_servers.Runner(settings.directory / "servers", self.servers_event.emit)
        self.unnamed = {}  # a server taken for the chats while it starts -> (its connection, its address): server_use
        self.servers_event.connect(self.servers_changed)
        self.server_wait = ServerWait(self)  # the chats whose server does not answer
        self.servers.recall(settings.values.get("model_servers") or [])
        for profile in settings.values.get("model_servers") or []:
            if profile.get("autostart"):
                try:
                    self.servers.start(profile)
                except ValueError:
                    pass  # its card on the settings page says what is wrong when started by hand
        self.power = Power(self)  # the computer's sleep
        self.tool_cache = self.load_tool_cache()
        self.probe = None
        self.probe_queue = []
        self.pool = QThreadPool(self)
        self.flush_timer = QTimer(self)
        self.saved_size, self.saved_at = {}, {}  # each chat's last write: its size, and when
        self.flush_timer.timeout.connect(lambda: self.flush(force=False))
        self.flush_timer.start(2000)
        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self.publish_dirty)
        self.ui_timer.start(self.render_interval())
        self.base_told = False  # that the database is damaged, which only the next start puts right
        # The trash forgets old chats and the database gets its daily copy: now and every hour.
        self.maintain_storage()
        self.storage_timer = QTimer(self)
        self.storage_timer.timeout.connect(self.maintain_storage)
        self.storage_timer.start(3600 * 1000)
        self.schedule_timer = QTimer(self)
        self.schedule_timer.timeout.connect(self.run_schedules)
        self.schedule_timer.timeout.connect(self.slow_tick)
        self.schedule_timer.start(SCHEDULE_TICK)
        # While a chat is on the fallback model, the main server is asked now and then.
        self.fallback_timer = QTimer(self)
        self.fallback_timer.timeout.connect(self.check_main_server)

    # Who looks at the chats (sim_gui/viewers.py) ----------------------------------------------------
    visible, split, incremental, page_languages, page_view = map(of_the_viewer, ("visible", "split", "incremental", "page_languages", "page_view"))
    ui_dirty, dirty_agents, published, published_agents, published_summaries = map(of_the_viewer, (
        "ui_dirty", "dirty_agents", "published", "published_agents", "published_summaries"))
    published_catalogs, published_parts, published_timelines = map(of_the_viewer, ("published_catalogs", "published_parts", "published_timelines"))

    def join(self, send, full=lambda: False) -> Viewer:
        """Somebody else looks at the chats from now on: a console. send and full as Viewer has them."""
        viewer = Viewer(send, self.lock_desk.secret_desk.cover, full)
        self.viewers.append(viewer)
        return viewer

    def leave(self, viewer):
        viewer.send = lambda channel, raw: None  # an answer may still be on its way to them
        if viewer in self.viewers:
            self.viewers.remove(viewer)
        if viewer in self.serving_for:
            self.serve_page(viewer, "close")
        self.forget_terminals()

    def serve_page(self, viewer, action, folder="") -> dict:
        """workroom serve: the page at 127.0.0.1 for a browser at the other end of an SSH line, for as long as a console holds it open. What else
        works without a screen is told with it. folder: where the command was typed."""
        from .served_page import Served, no_project
        if action == "open" and viewer not in self.serving_for:
            if self.served is None:
                from .app import FRONTEND
                try:
                    from .app import app_icon
                    from .tray import logo_icon
                    from .web_host import icon_png
                    icon = icon_png(logo_icon(self.settings.values.get("app_logo") or "", app_icon()))
                except ImportError:  # a server without the libraries of a desktop
                    icon = b""
                self.served = Served(self, FRONTEND, favicon=icon)
                self.served.changed.connect(lambda: [one.send("c", to_json({"type": "served", "payload": None})) for one in self.serving_for])
            self.serving_for.append(viewer)
        if action == "open":  # as every other command, it works in the folder it was typed in, and with what that terminal has
            self.served.folder, self.served.terminal = folder if folder and not no_project(folder) else None, viewer.terminal
        elif action == "close" and viewer in self.serving_for:
            self.serving_for.remove(viewer)
            if not self.serving_for:
                self.served, served = None, self.served
                served.close()
        if self.served is None:
            return {"page": None}
        hooks = [row for row in self.webhooks.rows() if row.get("enabled", True)]
        host = self.webhooks.httpd.server_address[0] if self.webhooks.httpd is not None else ""
        tasks = self.schedules_view()
        soon = min(((row["next"], one["name"]) for one in self.settings.values.get("schedules") or [] if (row := tasks["tasks"].get(one["id"]) or {}).get("next")), default=("", "")) if tasks["enabled"] else ("", "")
        phone = self.phone.view() if self.settings.values.get("phone_page") else {}
        return {"page": self.served.state(),
                "webhooks": {"on": self.webhooks.httpd is not None, "url": self.webhooks.base_url(), "count": len(hooks), "error": self.webhooks.error or "", "open": bool(host) and not hosts.is_loopback(f"http://{host}")},
                "schedule": {"on": tasks["enabled"], "next": soon[0], "name": soon[1]}, "phone": str(phone.get("url") or "") if phone.get("running", True) else "",
                "channels": [row["name"] for row in self.settings.values.get("notify_channels") or [] if row.get("enabled")]}

    def forget_terminals(self):
        """The environments no console and no engine has any more."""
        self.terminals.keep([*(viewer.terminal for viewer in self.viewers), *(options.get("terminal") for options in self.process_options.values())])

    def terminal_of(self, session, args) -> str:
        """The environment the chat's engine works in, by its name: that of the terminal the message is written in. An engine that is there takes
        what comes from elsewhere as it is, and goes on as it is while something it left running needs it."""
        engine = self.process_options.get(session["id"]) if session else None
        if engine is not None and (not self.viewer.terminal or args.get("automatic") or args.get("scheduled") or self.running_work(session)):
            return engine.get("terminal") or ""
        return self.viewer.terminal or (self.terminals.of_chat(session["id"], session.get("parent_id")) if session else "")

    @contextmanager
    def serving(self, viewer, paths=None, over=False):
        """What is done meanwhile is done for this one. paths: those that came with their request, in place of the system's dialogs. over: the user
        has said that a file which is there may be written over."""
        held, given, let = self.viewer, QFileDialog.given, QFileDialog.over
        self.viewer, QFileDialog.given = viewer, None if viewer is self.page and paths is None and not self.blind() else paths or []
        QFileDialog.over = bool(over)
        try:
            yield
        finally:
            self.viewer, QFileDialog.given, QFileDialog.over = held, given, let

    @property
    def window_focused(self) -> bool:
        """Whether somebody is in front of the app, as the page and the consoles last said (approvals to the phone wait)."""
        return any(viewer.focused for viewer in self.viewers)

    @window_focused.setter
    def window_focused(self, focused):
        self.viewer.focused = focused

    def new_folder(self) -> str:
        """Where a new chat begins: the folder a console was opened in, or the one chosen in the window; "": none."""
        return self.settings.values.get("default_project", "") if self.viewer.folder is None else self.viewer.folder

    def own_folder(self, folder) -> str:
        """A console works in the folder it was opened in, whatever is chosen in the window; and that choice stays the window's."""
        if not Path(folder).is_dir():
            raise ValueError("Choose an existing project folder first")
        self.follow(folder)
        self.viewer.folder, self.viewer.space = folder, None
        self.viewer.chose()
        return folder

    def own_choice(self, updates) -> dict:
        """The folder of the next new chat and its workspace are settings of the window. Whoever looks from elsewhere has their own; the rest of the
        updates is for everybody."""
        viewer = self.viewer
        if folder := updates.get("default_project"):
            self.own_folder(folder)
        elif "default_project" in updates:
            viewer.folder = ""
        viewer.space = updates.get("active_workspace", viewer.space)
        viewer.chose()
        return {key: value for key, value in updates.items() if key not in {"default_project", "active_workspace"}}

    def as_seen(self, result):
        """The settings as a page elsewhere has them: with the folder and the workspace that are chosen there."""
        if self.viewer.folder is None or not self.viewer.draws_page or not isinstance(result, dict):
            return result
        own = {"default_project": self.viewer.folder, "active_workspace": self.new_space()}
        if "default_project" in result:
            return {**result, **own}
        inner = result.get("settings")
        return {**result, "settings": {**inner, **own}} if isinstance(inner, dict) and "default_project" in inner else result

    def new_space(self) -> str:
        """The workspace it begins in."""
        if self.viewer.folder is None:
            return self.settings.values["active_workspace"]
        return (self.workspace_of(project=self.viewer.folder) or {}).get("id") or "" if self.viewer.space is None else self.viewer.space

    def looked_at(self, identifier) -> bool:
        return any(identifier in (viewer.visible, viewer.split) for viewer in self.viewers)

    def anew(self, identifier):
        """Everybody gets the chat whole with its next news: something changed in it that they have already."""
        for viewer in self.viewers:
            viewer.anew(identifier)

    def agent_news(self, identifier, agent):
        for viewer in self.viewers:
            viewer.dirty_agents.setdefault(identifier, set()).add(agent)

    def tell(self, text, stay=True, good=False):
        """Said once there is a page to hear it. stay: until the user closes it. good: it is no trouble."""
        self.untold.append({"good": text} if good else {"text": text} if stay else text)
        if self.page_there:
            self.say_untold()

    def say_untold(self):
        while self.untold:
            self.notify("toast", self.untold.pop(0))

    def tell_of_file(self, what, how):
        """A file of the app's own was damaged, or another program holds it."""
        self.tell(self.settings.text("keptFile_" + how).replace("{what}", self.settings.text(what)), stay=how != "held")

    def tell_of_base(self, what, report, table=""):
        """A database of the app's own was damaged and has been put right (services/kept_base.py)."""
        kept, copied = (rows.get(table, 0) if table else sum(rows.values()) for rows in (report["kept"], report["copied"]))
        if not kept and not report["copy"]:
            return self.tell_of_file(what, "lost")
        date = re.search(r"\d{4}-\d\d-\d\d", str(report["copy"])) if copied else None
        words = self.settings.text("baseMended" if date else "baseMendedAlone").replace("{date}", date[0] if date else "")
        words = words.replace("{what}", self.settings.text(what)).replace("{kept}", str(kept)).replace("{copied}", str(copied))
        whole = report["all"] >= ({table} if table else {*report["kept"], *report["copied"]})
        self.tell(" ".join([words, *([self.settings.text("baseMayLack")] if date and not whole else []),
                            *([self.settings.text("baseAside")] if report["aside"] else [])]))

    def slow_tick(self):
        """Every few seconds: a queue set to start at a time, a library page due to be fetched again, the watchers, an action's hour."""
        self.queue.tick()
        self.library.tick()
        self.watchers.tick()
        self.shown.tick()

    @property
    def trash_directory(self):
        return self.settings.directory / "trash"

    @property
    def backup_directory(self):
        return self.settings.directory / "backups"

    def maintain_storage(self):
        self.gone_for_good(self.store.purge(older_than_days=int(self.settings.values.get("trash_days", 30))))
        self.clear_strays()
        self.look_at_places()
        self.run_task(lambda projects={str(chat.get("project") or "") for chat in self.sessions.values()}: self.clear_projects(projects))
        keep = int(self.settings.values.get("backup_keep", 7))
        store, folder, data = self.store, self.backup_directory, self.settings.directory

        def copies():
            store.backup(folder, keep)
            mended = kept_base.mend_others(data, folder)
            kept_base.copy_others(data, folder, keep)
            return mended

        def copied(mended, error):
            if error:
                print("Database copy: " + error)
            for path, report in mended or []:
                self.tell_of_base("study" if path.name.startswith("progress") else "memoryPage", report)
            self.memory.settle()  # once its notebooks can be read
            if store.suspected.exists() and not self.base_told:
                self.base_told = True
                self.tell(self.settings.text("baseDamaged"))
        self.run_task(copies, copied)

    @staticmethod
    def remove_folder(folder, root):
        if folder.is_dir() and folder.resolve().is_relative_to(root.resolve()):
            folders.remove(folder)

    @staticmethod
    def clear_projects(projects, of=""):
        """What the agents deleted there and nobody wanted back within a month, or what one of a deleted chat did."""
        for project in projects:
            if project and not workspace.remote_path(project):
                try:
                    agent_trash.clear(project, of=of)
                except OSError:
                    pass

    def working_copy(self, chat) -> str:
        """The worktree the chat works in: its own, or that of the chat it was made of; "" in the project itself."""
        return (chat.get("worktree") or {}).get("root") or worktrees.holder(self.settings.directory, chat.get("project"))

    def worked_in(self, without=()) -> set[str]:
        """The worktrees chats work in. A chat in the trash may come back to its own."""
        chats = [*self.sessions.values(), *(chat for sid, chat in self.store.trash_places().items() if sid not in without)]
        return {self.working_copy(chat).casefold() for chat in chats}

    def vacated(self, chats) -> dict[str, dict]:
        """{worktree: a chat that worked there} of those nobody works in once these chats are gone."""
        taken, left = self.worked_in(chats), {}
        for chat in chats.values():
            root = self.working_copy(chat)
            if root and root.casefold() not in taken and not (left.get(root) or {}).get("worktree"):
                left[root] = chat
        return left

    def trash_work(self, identifier, chosen):
        """Before chats go for good (one, or "" for all): the work that is on their branches and nowhere else."""
        left = self.vacated({sid: chat for sid, chat in self.store.trash_places().items() if chosen in ("", sid)})

        def look(item):
            root, chat = item
            info = chat["worktree"] or (worktrees.read(root) if Path(root).is_dir() else None)
            found = info and worktrees.unmerged(info)
            return {**found, "project": Path(info["repo"]).name} if found else None

        def work():
            with ThreadPoolExecutor(max_workers=6) as pool:
                return [row for row in pool.map(look, left.items()) if row]
        self.background(identifier, work)

    def clear_copies(self, left, drop=False, unasked=False) -> list[str]:
        """The worktrees nobody works in any more. Returns a sentence for each that could not go. unasked: nobody asked for it now,
        so what would be lost with a folder keeps it, and it is not looked at again for another month."""
        held = []
        for root, chat in left.items():
            why, detail = worktrees.retire(root, chat["worktree"], chat["title"] or self.settings.text("untitled"), drop, unasked)
            if why:
                held.append(self.settings.text("trashHeld_" + why).replace("{path}", root).replace("{detail}", detail))
                if unasked and why != "open":
                    os.utime(root)
        return held

    def clear_strays(self):
        """Worktrees left without a chat: versions before 0.11.2 forgot them, and one that was held open goes later."""
        directory, days = self.settings.directory, int(self.settings.values.get("trash_days", 30))
        if (directory / "worktrees").is_dir():
            taken = self.worked_in()
            self.run_task(lambda: self.clear_copies({root: {"title": "", "worktree": None} for root in worktrees.strays(directory, taken, days)}, unasked=True),
                          lambda held, _error: held and print("Worktrees: " + " ".join(held)))

    def gone_for_good(self, chats, drop=False, say=False):
        """Chats deleted for good: nothing of them stays on the disk, above all not the copies of the project's files (.env).
        With them goes what an earlier time left in the trash: a program held it open then. drop: the work on their branches
        too, that is nowhere else. say: the user has just asked for it, and hears what could not go."""
        self.layers.forget(chats)
        kept, runtime = self.store.in_trash(), self.settings.directory / "runtime"
        left = [folder for folder in self.trash_directory.glob("*/") if folder.name not in kept]
        places = [*left, *(folder for folder in (runtime / sid for sid in chats) if folder.is_dir())]
        copies = self.vacated(chats) if chats else {}

        def clear():
            for sid, chat in chats.items():
                self.clear_projects([chat["project"]], agent_trash.owner(sid))
            held = [str(folder) for folder in places if not folders.remove(folder)]
            return held, self.clear_copies(copies, drop, unasked=not say)

        def cleared(result, _error):
            held, sentences = result or ([], [])
            if held:
                print("Trash: held open, goes next time: " + ", ".join(held))
            if sentences and not say:
                more = self.settings.text("watchMore").replace("{n}", str(len(sentences) - 3))
                self.tell(" ".join(sentences[:3]) + (f" ({more})" if len(sentences) > 3 else ""))
            for sentence in sentences if say else ():
                self.notify("toast", sentence)
        if places or chats:  # thousands of files: aside, the window goes on meanwhile
            self.run_task(clear, cleared)

    def forget_session(self, sid):
        """Drop a chat from memory and from every cache the page is fed from."""
        self.sessions.pop(sid, None)
        self.dirty.discard(sid)
        self.last_diagnostics.pop(sid, None)
        self.pending_background.pop(sid, None)
        self.agents_awaited.discard(sid)
        self.aside.pop(sid, None)
        self.sent.pop(sid, None)
        self.undoing.pop(sid, None)
        self.slots.pop(sid, None)
        self.terminal_host.forget(sid)
        self.program_hub.forget(sid)
        self.lock_desk.forget(sid)
        self.checks.forget(sid)
        self.help.forget(sid)
        self.talk.gone(sid)
        self.queue.chat_gone(sid)
        if sid in self.slot_recent:
            self.slot_recent.remove(sid)
        for viewer in self.viewers:
            viewer.forget(sid)
            if viewer is not self.viewer:  # who asked for it has the list in the answer
                viewer.send("c", to_json({"type": "session_gone", "payload": sid}))

    def trash_session(self, session):
        """Delete from the list, not for good: the chat and its engine folder wait in the trash."""
        sid = session["id"]
        self.shown.chat_gone(sid)
        self.stop_process(sid)
        self.store.trash(sid)
        self.forget_session(sid)
        runtime = self.settings.directory / "runtime" / sid
        if runtime.is_dir() and runtime.resolve().is_relative_to(self.settings.directory / "runtime"):
            target = self.trash_directory / sid
            self.remove_folder(target, self.trash_directory)
            try:
                folders.carry(runtime, target)
            except OSError as exc:
                print(f"Trash: the engine folder of {sid} stays in runtime: {exc}")

    def restore_session(self, sid):
        source, runtime = self.trash_directory / sid, self.settings.directory / "runtime" / sid
        if source.is_dir() and sid in self.store.in_trash():
            # Before the chat itself: should it fail, the chat is still in the trash with all it has. A part of the folder may
            # have stayed behind when it was deleted, held open by a program.
            (folders.join if runtime.exists() else folders.carry)(source, runtime)
        session = self.store.restore(sid)
        stale_background(session)
        self.sessions[sid] = session
        self.mark(session, True)
        return session

    def layout(self):
        try:
            data = json.loads((self.settings.directory / "ui-layout.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_layout(self, key, value):
        # The settings window (with the width of its list of pages), the schemes window (with the
        # width of its block panel) and the tabs above the chat that the user opened.
        if key not in {"settings", "schemes", "tabs"} or not isinstance(value, dict):
            raise ValueError("Unknown layout")
        if key == "tabs":
            layout = {**self.layout(), "tabs": {name: value.get(name) is True for name in ("browser", "changes", "files", "terminal", "study")}}
            atomic_json(self.settings.directory / "ui-layout.json", layout)
            return layout
        try:
            width, height = int(value.get("width") or 0), int(value.get("height") or 0)
            panel = int(value.get("inspector") or 0)
            pages = int(value.get("nav") or 0)
        except (TypeError, ValueError):
            raise ValueError("Unknown layout") from None
        layout = self.layout()
        layout[key] = {"width": max(0, min(10000, width)), "height": max(0, min(10000, height)),
                       "maximized": bool(value.get("maximized"))}
        if key == "schemes":
            layout[key]["inspector"] = max(0, min(3000, panel))
            if value.get("intro_read"):
                layout[key]["intro_read"] = True  # the line that says what a scheme is was closed
        else:
            # The width the user dragged the list of pages to; 0: as wide as the text size asks.
            layout[key]["nav"] = max(0, min(3000, pages))
        atomic_json(self.settings.directory / "ui-layout.json", layout)
        return layout

    def extensions_view(self):
        return {"extensions": extensions.list_extensions(self.settings.directory, self.settings.values.get("extensions_enabled", []),
                                                         self.settings.values.get("builtin_extensions_off", []),
                                                         self.settings.values.get("extension_views", {})),
                "examples": extensions.examples(), "folder": str(extensions.folder_of(self.settings.directory))}

    def trash_view(self):
        backups = sorted(self.backup_directory.glob("sessions-????-??-??.sqlite3"), reverse=True) if self.backup_directory.is_dir() else []
        return {"chats": self.store.trashed(), "days": int(self.settings.values.get("trash_days", 30)),
                "backups": [{"name": path.name, "date": path.stem.removeprefix("sessions-"), "size": path.stat().st_size}
                            for path in backups]}

    def backup_path(self, name):
        path = (self.backup_directory / str(name)).resolve()
        if not re.fullmatch(r"sessions-\d{4}-\d{2}-\d{2}\.sqlite3", str(name)) or not path.is_file():
            raise ValueError("This database copy no longer exists")
        return path

    def backup_missing(self, path, present):
        """Chats in a database copy that are neither in the list nor in the trash now.
        Runs away from the UI thread: present is gathered before, on the thread owning the store."""
        return [{"id": row["id"], "title": row.get("title", ""), "project": row.get("project", ""),
                 "updated": row.get("updated", ""), "messages": len(row.get("messages") or [])}
                for row in sorted(backup_sessions(path), key=lambda row: str(row.get("updated", "")), reverse=True)
                if row["id"] not in present]

    @staticmethod
    def back_to_project(session):
        """A chat whose own branch is gone with its folder (deleted from another chat on it, or before a copy brought the chat back)
        works in the project again."""
        if session.get("worktree") and not Path(session["project"]).is_dir():
            session["project"] = session.pop("worktree")["project"]

    def restore_from_backup(self, name, sid):
        if sid in self.sessions:
            raise ValueError("This chat is already in the list")
        session = next((row for row in backup_sessions(self.backup_path(name)) if row["id"] == sid), None)
        if session is None:
            raise ValueError("This chat is not in the copy")
        session["status"] = "idle"
        session.pop("question", None)
        stale_background(session)
        self.back_to_project(session)
        self.store.purge(sid)
        self.store.save(session)
        # The engine's own memory of the chat is not in the copy: it is rebuilt from the messages.
        memory = self.settings.directory / "runtime" / sid / "memory.json"
        if not memory.exists():
            atomic_json(memory, transfers.edited_memory(session["messages"]))
        self.sessions[sid] = session
        self.mark(session, True)
        return session

    def dialog_parent(self):
        """The window a dialog of the system's belongs to. Whoever asks is about to open one."""
        if QFileDialog.given is not None:
            return None  # none will open (qt_parts.py)
        self.under_way(self.asked)
        return self.dialog_owner() if self.dialog_owner else self.parent()

    def open_outside(self, target):
        """A folder or a link in the system's own program, in front of the app's window."""
        self.for_the_screen(target.toString() if isinstance(target, QUrl) else target)
        if self.blind():
            opener = shutil.which("xdg-open")
            if opener is None:
                raise Wrong(f"This cannot be opened from here: {target}", "servedOpensNothing", what=target.toString() if isinstance(target, QUrl) else str(target))
            subprocess.Popen([opener, target.toString() if isinstance(target, QUrl) else str(target)], env={**os.environ, **self.on_that_screen()}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        self.make_way()
        QDesktopServices.openUrl(target if isinstance(target, QUrl) else QUrl.fromLocalFile(str(target)))

    def for_the_screen(self, what):
        """Whoever asks from a terminal may be at the other end of an SSH line: nothing is opened on this computer's screen for them."""
        if self.viewer is not self.page:
            key = "servedOpensNothing" if self.viewer.draws_page else "consoleOpensNothing"
            raise Wrong(f"Nothing is opened on the screen of this computer for somebody elsewhere: {what}", key, what=str(what))

    def open_own(self, action, value) -> str:
        """What the user has set up to be opened or started with one press: an item of the tray's menu, a key of their
        own. The name of a task that was started."""
        if action == "url" and value.startswith(("http://", "https://")):
            self.open_outside(QUrl(value))
        elif action == "folder":
            if not Path(value).is_dir():
                raise ValueError(self.settings.text("trayNoFolder").format(path=value))
            self.open_outside(value)
        elif action == "task":
            row = next((row for row in self.settings.values.get("schedules") or [] if row["id"] == value), None)
            if row is None:
                raise ValueError(self.settings.text("trayNoTask"))
            self.start_schedule(row, manual=True)
            return row["name"]
        else:
            raise ValueError("Nothing to open")
        return ""

    def reveal(self, path):
        """A file shown selected in the system's file manager; where that cannot be, its folder."""
        self.for_the_screen(path)
        if self.blind():
            return self.open_outside(path.parent)
        self.make_way()
        if not workspace.reveal(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

    def under_way(self, identifier):
        """The page gives a request half a minute. This one waits for the user, or for long work: its answer will come."""
        if isinstance(identifier, Asked):
            with self.serving(identifier.viewer):
                self.notify("under_way", {"id": identifier.number})
        elif identifier is not None:
            self.notify("under_way", {"id": identifier})

    def render_interval(self):
        return round(1000 / max(5, min(60, int(self.settings.values["render_fps"]))))

    def worker_options(self):
        # No stored secret goes to the engine, nor into the options every chat saves and exports
        # (paired phones, channel and webhook tokens): the engine needs none of them. Nor the phone
        # page's own settings, whose change would restart every idle engine with its background work.
        options = {key: value for key, value in self.settings.values.items()
                   if key not in PAGE_ONLY and not key.startswith(("protected_", "phone_"))}
        # The turn's timeline is kept while its tab (a built-in extension) is on.
        options["turn_timeline"] = "turn-timeline" not in (self.settings.values.get("builtin_extensions_off") or [])
        # The engine only learns whether it may offer send_notification; the app sends the messages,
        # to Telegram and to every notification channel that takes the agent's own ("agent").
        options["notifications_ready"] = self.settings.notifications_ready() or any(
            row.get("enabled") and "agent" in (row.get("events") or []) for row in self.channels.rows())
        # Keys of other models travel apart from the options, which chats save.
        options["external_agents"] = external_models.for_worker(options.get("external_agents"))
        options["research_services"] = research.services_for_worker(options.get("research_services"))
        # The proxies by name and address on this computer: their logins stay with the app.
        options["proxies"] = proxies.for_engine(self.settings.values.get("proxies") or [])
        return options

    def restart_options(self):
        """Options that require a new engine process. Approval rules are pushed to live ones."""
        return {key: value for key, value in self.worker_options().items() if key not in LIVE_OPTIONS}

    def stop_process(self, identifier):
        """End a chat's engine and wait for it: its folder is about to be moved or deleted."""
        self.ready.forget(identifier)
        process = self.processes.pop(identifier, None)
        self.process_options.pop(identifier, None)
        for engine in (self.leaving.pop(identifier, None), process):
            if engine:
                engine.shutdown()

    def replace_process(self, identifier, then=None, patience=1500):
        """End a chat's engine without keeping the window waiting; the chat's next one starts when
        this one is gone. then: what is done to the chat's files in between. patience: how long it
        may take to close its MCP servers, in milliseconds."""
        self.ready.forget(identifier)
        if identifier in self.sessions:
            self.work_ended(self.sessions[identifier])
        process = self.processes.pop(identifier, None)
        self.process_options.pop(identifier, None)
        before = self.leaving.get(identifier)
        if process and not process.alive():  # it never started
            process.stop_later()
            process = None
        if process:
            self.leaving[identifier] = process
            process.exited.connect(lambda sid=identifier, gone=process: self.leaving.get(sid) is gone and self.leaving.pop(sid))
            process.stop_later(patience)
        if then is not None:
            # Connected before the next engine's start is, so done before it.
            (process or before).exited.connect(then) if process or before else then()

    # What the agent left running when its engine has to end ----------------------------------------
    def running_work(self, session) -> list:
        """The commands and subagents the agent left running in the background, by name."""
        process = self.processes.get(session["id"])
        if process is None or not process.alive():
            return []
        return [str(row.get("description") or row.get("label") or row.get("id") or "")[:200]
                for row in session.get("background_tasks") or [] if row.get("status") == "running"] + \
               [str(agent.get("name") or agent.get("id") or "")[:200]
                for agent in (session.get("subagents") or {}).values() if agent.get("status") == "running"]

    def end_work(self, session, args, running=None) -> bool:
        """Before something that ends the chat's engine. The page is asked to ask the user; "stop":
        the work ends, and the agent will hear of it. running: the options of the engine that could go
        on instead, with what it was started with (True: it does; the default of what the app sends by itself)."""
        work, choice = self.running_work(session), args.get("background")
        if not work:
            return False
        if choice == "stop":
            self.work_ended(session)
            return False
        if running is not None and choice != "ask":
            return True
        if choice == "ask":
            raise WorkRunning({"ask": "background", "running": work, "stay": running is not None, "model": (running or {}).get("model") or ""})
        raise ValueError(self.settings.text("backgroundStillRunning").replace("{list}", ", ".join(work)))

    def work_ended(self, session):
        """The engine goes, and its commands and subagents with it: marked so, and told to the agent
        with the next message."""
        work = self.running_work(session)
        if not work:
            return
        stale_background(session)
        for agent in (session.get("subagents") or {}).values():
            if agent.get("status") == "running":
                apply_event(agent, {"type": "turn_finished"})
                agent["status"] = "interrupted"
                self.agent_news(session["id"], agent["id"])
        note = ("[The app started your engine again (the user changed the model, a setting or an earlier message). What you had "
                "left running in the background was stopped and has no result: " + "; ".join(work) + ". Start it again if it is still needed.]")
        session["pending_note"] = "\n\n".join(part for part in (session.get("pending_note"), note) if part)
        self.mark(session, True)

    def lost_turn(self, session, started=None, begun=True):
        """The engine went in the middle of a turn, before it saved its memory: the next one has to know of it. begun: whether any engine had it at all."""
        try:
            transfers.add_lost_turn(self.settings.directory / "runtime" / session["id"] / "memory.json", session["messages"], started, begun)
        except OSError as exc:
            print(f"The interrupted turn of {session['id']} is not in its memory: {exc}")

    def process_ready(self, identifier) -> bool:
        process = self.processes.get(identifier)
        return bool(process and process.ready)

    def forget_process(self, identifier):
        """An engine started ahead of its message that failed or ended: the message starts another."""
        process = self.processes.pop(identifier, None)
        self.process_options.pop(identifier, None)
        if process:
            process.stop_later()

    @staticmethod
    def new_temporary_folder() -> str:
        return temporary_folder()

    def next_folder(self) -> str:
        """The temporary folder of the next chat that begins without a project. Its console and its engine may be at work before the
        first message: they are where the chat will be."""
        if not self.folder_ahead or not Path(self.folder_ahead).is_dir():
            self.folder_ahead = temporary_folder()
        return self.folder_ahead

    def leave_folder(self, folder) -> None:
        """The engine that waited there has ended, or the chat was taken back. The folder stays when a chat has begun in it since,
        or the next one will: its console or another engine is there already."""
        if any(session["project"] == folder for session in self.sessions.values()):
            return
        if folder == self.folder_ahead:
            if DRAFT in self.terminal_host.terminals or self.ready.draft and self.ready.draft["session"]["project"] == folder:
                return
            self.folder_ahead = ""
        self.drop_empty(folder)

    @staticmethod
    def drop_empty(folder) -> None:
        """A temporary folder that no chat has taken and nothing was put into."""
        if is_temporary(folder):
            try:
                os.rmdir(folder)  # only when it is empty
            except OSError:
                pass

    def cancel(self, args) -> dict:
        """Stop, on the page or on the card over another program."""
        session = self.session(args["id"])
        process = self.processes.get(args["id"])
        self.help.stopped(session)
        if session["status"] == "idle" and session.get("retry"):
            self.cancel_retry(session)
        elif session["status"] == "idle" and session.get("server"):
            return self.server_wait.drop(session)
        elif args.get("undo") and args["id"] in self.sent:
            return self.undo(session, process)
        elif session["status"] == "starting" and (process is None or not process.ready):
            return self.withdraw(session, process)
        else:
            if process:
                process.stop_turn()
            self.settle(args["id"])
        return {"withdrawn": False}

    def withdraw(self, session, process):
        """Stop pressed while the engine was still starting or connecting: the message never
        reached the model, so it is taken back instead of waiting for the connection first. Also a
        message cancelled right after it went (undo), when it began its chat."""
        sid = session["id"]
        self.sent.pop(sid, None)
        options = self.process_options.get(sid)
        # The engine goes on starting for the corrected message, which usually follows at once. One
        # that started from a memory cut for another answer cannot, nor one that has the message.
        kept = process is not None and process.alive() and self.ready.on() and not session.get("worktree") \
            and not (self.aside.get(sid) or {}).get("cut") and not process.ready
        if process is not None:
            # The message goes back; the mode chosen with it stays told, as the page shows it.
            process.outbox[:] = [command for command in process.outbox if command["type"] == "permission"]
            if not kept:
                self.processes.pop(sid, None)
                self.process_options.pop(sid, None)
                process.stopping = True
                process.kill_tree()
        session["status"] = "idle"
        session["stats"].pop("turn_started", None)
        session.pop("question", None)
        self.terminal_host.untell(sid)
        aside = self.put_back(session)
        messages = session["messages"]
        if aside is None and messages and messages[-1]["role"] == "user":
            messages.pop()
        self.queue.chat_finished(sid, stopped=True)
        if sid in self.webhooks.runs:
            self.webhooks.finished(sid, failed=True)
        fresh = sid in self.fresh_sessions
        self.fresh_sessions.discard(sid)
        if not messages and fresh:
            # A chat made for this very message disappears with it. Any other chat stays, with
            # its folder, even when nothing is left in it: deleting it lost a user's chat.
            # Its folder, console and engine are the next chat's, unless that one has begun in another temporary folder meanwhile.
            following = not (session.get("temporary") and self.folder_ahead)
            self.store.delete(sid)
            if following:
                self.terminal_host.give_back(sid)
            self.forget_session(sid)
            self.layers.forget([sid])
            if following and session.get("temporary"):
                self.folder_ahead = session["project"]
            if kept:
                self.processes.pop(sid, None)
                self.process_options.pop(sid, None)
                if following:
                    self.ready.back_to_draft(session, options, process)
                else:
                    self.ready.leave({"process": process, "session": session})
                return {"withdrawn": True, "deleted": True, "sessions": self.summaries()}
            self.leave_folder(session["project"])
            self.remove_folder(self.settings.directory / "runtime" / sid, self.settings.directory / "runtime")
            self.drop_branch(session.get("worktree"))
            return {"withdrawn": True, "deleted": True, "sessions": self.summaries()}
        if kept:
            self.ready.keep(sid)
        if aside is None:
            session["updated"] = now()
        self.mark(session, True)
        self.schemes.withdrawn(sid)  # a team chat's turn ends here: its message never reached the model
        return {"withdrawn": True, "deleted": False, **({"restored": aside["kind"], "text": aside["text"]} if aside else {})}

    # A message just sent, while it can be cancelled ---------------------------------------------------
    def hold_sent(self, session):
        """The chat as it is before a message (fresh: the message made it)."""
        fresh = session["id"] in self.fresh_sessions and not session["messages"]
        chat = {key: deepcopy(session[key]) for key in self.ASIDE_KEYS if key in session and key != "messages"}
        chat["messages"] = [*session["messages"][:-1], *deepcopy(session["messages"][-1:])]
        return {"id": uuid.uuid4().hex, "fresh": fresh, "chat": chat, "offer": self.help.kept(session), "events": []}

    def settle(self, sid, message=None):
        """The message can no longer be cancelled: its tools may run, and what its end brings (the
        project's check, the goal's next turn, a notification) goes on."""
        if sid not in self.sent or message not in {None, self.sent[sid]["id"]}:
            return
        held = self.sent.pop(sid)
        process = self.processes.get(sid)
        if process:
            process.send({"type": "settle"})
        for event in held["events"]:
            self.receive(sid, event)

    def undo(self, session, process):
        """"Cancel" on a message just sent: its request is cut off, and the chat is as it was."""
        sid = session["id"]
        held = self.sent.pop(sid)
        if held["fresh"]:
            self.fresh_sessions.add(sid)
            session["messages"] = []
            return self.withdraw(session, process)
        if process is None or not process.ready:
            result = self.withdraw(session, process)
        else:
            self.undoing[sid] = held["id"]
            process.write({"type": "undo", "id": held["id"]})
            # An engine that does not end the turn is ended itself: its saved memory has no word of it.
            QTimer.singleShot(6000, self, lambda: self.undoing.get(sid) == held["id"] and (self.undoing.pop(sid), self.replace_process(sid)))
            self.queue.chat_finished(sid, stopped=True)
            self.schemes.withdrawn(sid)
            result = {"withdrawn": True, "deleted": False}
        for key in (*self.ASIDE_KEYS, "question", "activity", "pause"):
            session.pop(key, None)
        session.update(held["chat"], status="idle")
        self.help.returned(session, held["offer"])
        if (session.get("check") or {}).get("status") == "running":
            session.pop("check")  # the message ended it
        self.mark(session, True)
        for event in held["events"]:
            if event["type"] not in OF_A_TURN:
                self.receive(sid, event)  # what an earlier turn left at work ended meanwhile
        return result

    # A chat cut for another answer -----------------------------------------------------------------
    ASIDE_KEYS = ("messages", "layers", "layer_switches", "title", "title_by", "title_asks", "updated", "stats", "options", "goal", "check", "check_fixes", "pending_note", "regenerating",
                  "cut_answers", "facts_sent", "help", "program_told")

    @contextmanager
    def set_aside(self, session, kind, text="", cut=True):
        """Around what "answer again" (again), "edit and send again" (edit) and "continue" do to a chat:
        until its engine is there to ask the model, the chat is kept as it was, and comes back when
        the turn is stopped or fails before that. text: the user's new words, given back to them.
        cut: the engine's memory is cut too (rewind_memory)."""
        self.drop_retry(session)
        sid, messages = session["id"], session["messages"]
        chat = {key: deepcopy(session[key]) for key in self.ASIDE_KEYS if key in session and key != "messages"}
        # Only the last message is written to while an engine starts; copying a long chat whole takes long.
        chat["messages"] = [*messages[:-1], *deepcopy(messages[-1:])]
        self.aside[sid] = {"kind": kind, "text": text, "cut": cut, "chat": chat, "files": {}}
        try:
            yield
        except Exception:
            self.put_back(session)
            raise
        if self.process_ready(sid):
            self.aside.pop(sid, None)

    def put_back(self, session):
        """The chat as set_aside kept it, or None when its end was not cut off."""
        sid = session["id"]
        aside = self.aside.pop(sid, None)
        if aside is None:
            return None
        for key in self.ASIDE_KEYS:
            session.pop(key, None)
        session.update(aside["chat"], status="idle")
        self.help.returned(session)
        if aside["cut"]:
            def write():
                for path, data in aside["files"].items():
                    if data is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(data)
            self.replace_process(sid, write)
        self.mark(session, True)
        return aside

    def sent_with(self, session, row):
        """What went with a message, for sending it again: the project's files by path, the chat's own copies
        of its pictures and dropped files, and the marks on pages. ValueError names a file that is gone."""
        runtime = self.settings.directory / "runtime" / session["id"]
        attachments, images, files = [], [], []
        older = None
        for index, image in enumerate(row.get("images") or []):
            copy = image.get("copy")
            if not copy:  # sent before the chat kept the place: the engine's memory names it
                older = transfers.attached_images(runtime / "memory.json", row.get("text")) if older is None else older
                copy = older[index] if index < len(older) else ""
            images.append({"name": image.get("name") or "image", "thumb": image.get("thumb") or "", "copy": copy})
        for file in row.get("attachments") or []:
            if file.get("copy"):
                files.append(dict(file))
            else:
                attachments.append(file["path"])
                self.require_file(Path(session["project"]) / file["path"], file["path"])
        for item in images:
            self.require_file(item["copy"], item["name"])
        for item in files:
            self.require_file(item["copy"], item["path"])
        return {"attachments": attachments, "again": {"images": images, "files": files, "points": deepcopy(row.get("points") or [])}}

    def require_file(self, path, name):
        if not path or not Path(path).is_file():
            raise ValueError(self.settings.text("attachedFileGone").replace("{name}", str(name)))

    def require_idle(self, session):
        if session["status"] != "idle" or agents_at_work(session):
            raise ValueError("Stop the current run and its subagents first")

    def for_everyone(self):
        """The options that hold for every chat, whichever connection it works with: what a connection holds, its key too,
        each chat compares for itself (chosen_options), so that a switch leaves the engines of the others alone."""
        return {key: value for key, value in self.restart_options().items() if key not in connections.KEYS}

    def update_configuration(self, updates, how="match"):
        """how: whose a new address is (connections.aimed)."""
        if self.viewer.folder is not None and not (updates := self.own_choice(updates)):
            result = self.settings.public()
            self.viewer.send("c", to_json({"type": "settings", "payload": self.as_seen(result)}))
            return result
        if updates.get("default_project") and updates["default_project"] != self.settings.values["default_project"]:
            self.follow(updates["default_project"])
        before = self.for_everyone()
        rules, covered = self.settings.values["mcp_approvals"], self.lock_desk.secret_desk.cover.state()
        permissions = [deepcopy(self.settings.values[key]) for key in PUSHED_RULES]
        self.settings.save(updates, how)
        self.ready.settings_changed()
        if before != self.for_everyone():
            self.configuration_revision += 1
        if rules != self.settings.values["mcp_approvals"]:
            self.push_approvals()
        if permissions != [self.settings.values[key] for key in PUSHED_RULES]:
            self.push_permissions()
        self.ui_timer.setInterval(self.render_interval())
        self.phone.apply()  # switched on or off, or moved to another port
        result = self.settings.public()
        self.notify("settings", result)
        self.own_servers.begin()
        if covered != self.lock_desk.secret_desk.cover.state():
            self.show_anew()
        self.server_wait.changed()
        return result

    def question_to_user(self, session, payload):
        """An approval or the agent's question for the user: the tray, the channels, Telegram."""
        identifier = session["id"]
        if self.runs_alone(identifier):
            return  # it is answered or given up at once
        self.attention(session, "question" if payload.get("kind") == "text" else "approval", payload)
        if payload.get("kind") == "text" and self.settings.telegram_answers_ready() and not at_computer(payload):
            self.ask_by_telegram(session, payload)  # the message to reply to is the notification
        elif payload.get("kind") != "text" and self.settings.telegram_approvals_ready():
            # At the computer the card is usually answered at once: the phone hears of it only
            # when the window is in the background, or after a while.
            delay = 0 if not self.window_focused else APPROVAL_GRACE
            QTimer.singleShot(delay * 1000, lambda sid=identifier, qid=payload.get("id"): self.approval_later(sid, qid))
        else:
            self.notify_waiting(session, payload)

    # The first-run setup ---------------------------------------------------------------------
    def finish_setup(self, args):
        """The setup's choices, saved as the Settings window saves them. Skipped, it saves only
        that it ran, and what the user picked before skipping (the language, the theme)."""
        updates = {"setup_done": True}
        for key in ("language", "theme"):
            if args.get(key):
                updates[key] = str(args[key])
        if "update_check" in args:
            updates["update_check"] = bool(args["update_check"])
        # How large the interface and its text are, tried on in the first step.
        for key in ("ui_scale", "font_size"):
            if args.get(key) is not None:
                updates[key] = int(args[key])
        url = str(args.get("url") or "").strip()
        if url:
            provider = str(args.get("provider") or "auto")
            updates.update(ollama_host=url, api_provider=provider if provider in providers.PROVIDERS else "auto",
                           model=str(args.get("model") or "")[:200])
        if str(args.get("key") or "").strip():
            updates["api_key"] = str(args["key"]).strip()
        # The MCP servers that come with the app, chosen here or in Settings: network (the internet)
        # is on unless unticked; the browser is off until ticked, as its tools add about 5,000
        # tokens to every request.
        for server in ("network", "browser"):
            if server not in args:
                continue
            names = self.names_of_own(server)
            enabled = [name for name in updates.get("mcp_enabled", self.settings.values.get("mcp_enabled", []))
                       if name not in names]
            if args[server]:
                updates.update(use_mcp=True, mcp_enabled=[*enabled, names[0]])
            else:
                updates["mcp_enabled"] = enabled
        return self.update_configuration(updates)

    def names_of_own(self, server):
        return names_of_own(server, configured_servers(self.settings.values["engine_path"], self.settings.values["mcp_overrides"], bundled_servers(coming=True)))

    def setup_server(self, server):
        """Whether the setup offers a server that comes with the app (it came with its packages)
        and whether it is on. The network is on at first: an agent without the internet guesses."""
        values = self.settings.values
        chosen = bool(values.get("use_mcp")) and any(name in values.get("mcp_enabled", []) for name in self.names_of_own(server))
        return {"available": server in bundled_servers(coming=True) and server not in self.own_servers.idle(),
                "enabled": chosen or (server == "network" and not values.get("setup_done"))}

    # Settings in one file, for another computer (Settings -> Profiles) -------------------------
    def export_settings(self):
        path, _ = QFileDialog.getSaveFileName(self.dialog_parent(), self.settings.text("settingsExport"),
                                              str(Path.home() / "workroom-agent-settings.json"), "JSON (*.json)")
        if not path:
            return None
        data = settings_transfer.export(self.settings.values, DEFAULTS, VERSION, self.watchers.rows)
        atomic_json(Path(path), data)
        return {"path": path, "count": len(data["settings"])}

    settings_file = None  # one read and waiting for the user's word

    def import_settings(self):
        path, _ = QFileDialog.getOpenFileName(self.dialog_parent(), self.settings.text("settingsImport"), str(Path.home()),
                                              "JSON (*.json);;All files (*)")
        if not path:
            return None
        if Path(path).stat().st_size > 20_000_000:
            raise ValueError("The file is too large for settings")
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except ValueError:
            raise ValueError("This is not a Workroom Agent settings file") from None
        asked = settings_transfer.asked(data, DEFAULTS, self.settings.values)
        if asked:
            self.settings_file = data  # what the user is shown is what is taken, whatever becomes of the file meanwhile
            return {"asked": asked}
        return self.take_settings(data)

    def take_settings(self, data, agreed=()):
        """agreed: the names the user ticked in the list of what the file would change (settings_transfer.asked)."""
        if data is None:
            raise ValueError("Choose the settings file again")
        self.settings_file = None
        updates, schemes = settings_transfer.read(data, DEFAULTS, self.settings.values, agreed)
        before, left = self.settings.values["connections"], []
        if rows := updates.pop("connections", None):
            self.settings.values["connections"], left = connections.taken_from(self.settings.values, rows)
        try:
            self.update_configuration(updates)
        except Exception:
            self.settings.values["connections"] = before
            raise
        taken = 0
        theirs = data["settings"].get("connections")
        for row in connections.carried_over(schemes, theirs, self.settings.values):
            # A folder of the other computer: the scheme then works in the default one.
            if row.get("project") and not Path(str(row["project"])).expanduser().is_dir():
                row = {**row, "project": ""}
            try:
                self.schemes.save(row)
                taken += 1
            except ValueError:
                continue
        return {"settings": self.settings.public(), "count": len(updates), "schemes": taken, "skipped": left, "watchers": self.watchers.arrive(connections.carried_over(data.get("watchers"), theirs, self.settings.values))}

    # Updates from GitHub Releases --------------------------------------------------------------
    def start_update_checks(self):
        """The window's app: the first check a little after start, then every few hours (each one
        asks GitHub only when a day has passed since the last)."""
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.auto_update_check)
        self.update_timer.start(6 * 3600 * 1000)
        QTimer.singleShot(20000, self.auto_update_check)

    def auto_update_check(self):
        values = self.settings.values
        if not values.get("update_check", True) or time.time() - float(values.get("update_checked") or 0) < 86400:
            return
        task = Task(self.check_update)
        self.tasks.add(task)

        def done(found, error):
            self.tasks.discard(task)
            if error is not None:
                return  # offline, or GitHub did not answer: the next check tries again
            self.update_checked(found)
            if found.get("available") and found["version"] != values.get("update_skipped"):
                self.notify("update", found)
        task.signals.done.connect(done)
        self.pool.start(task)

    def check_update(self, manual=False):
        """In a worker thread: what GitHub has (kept for "install"), against this version."""
        release = app_updates.latest()
        self.update_release = release
        return {"available": bool(release["version"]) and app_updates.newer(release["version"], VERSION),
                "version": release["version"], "current": VERSION, "page": release["page"], "notes": release["notes"],
                "install": app_updates.installer_for(release) is not None, "command": own_files.upgrade(), "manual": manual}

    def update_checked(self, found):
        """Back on the app's thread: when it was asked, so the next check waits a day."""
        self.settings.values["update_checked"] = time.time()
        self.settings.keep()
        self.told_of_command = bool(found["available"] and found["command"])
        return found

    def install_update(self, identifier):
        """The Windows installer: downloaded, checked, started; the app quits so it can replace it.
        Anywhere else the release's page opens, where the user takes the right file."""
        release = getattr(self, "update_release", None)
        asset = app_updates.installer_for(release) if release else None
        if asset is None:
            if release and release.get("page", "").startswith("https://github.com/"):
                self.open_outside(QUrl(release["page"]))
            self.reply(identifier, {"opened": True})
            return
        folder = self.settings.directory / "updates"

        def started(path):
            begun, number = QProcess.startDetached(str(path), [])
            if not begun:
                raise ValueError("The installer did not start")
            console_place.is_being_updated(self.settings.directory, number)
            if self.door is not None:
                self.door.let_go(lambda: self.quit_app())
            else:
                QTimer.singleShot(1500, lambda: self.quit_app())
            return {"started": True}
        self.background(identifier, lambda: app_updates.download(asset, folder), started)

    @staticmethod
    def quit_app():
        QCoreApplication.instance().quit()

    def profile_action(self, method, args):
        """Settings -> Profiles. Applying one is a change of settings like any other: chats take it
        with their next message (a new engine where the connection or the agent changed)."""
        identifier = str(args.get("id") or "")
        if method == "profile_apply":
            before = self.for_everyone()
            permissions = [deepcopy(self.settings.values[name]) for name in PUSHED_RULES]
            self.settings.apply_profile(identifier)
            if before != self.for_everyone():
                self.configuration_revision += 1
            if permissions != [self.settings.values[name] for name in PUSHED_RULES]:
                self.push_permissions()
        elif method == "profile_save":
            self.settings.save_profile(args.get("name"), identifier)
        elif method == "profile_rename":
            self.settings.rename_profile(identifier, args.get("name"))
        else:
            self.settings.delete_profile(identifier)
        result = self.settings.public()
        self.notify("settings", result)
        return result

    # Saved connections (Settings -> Connection, services/connections.py) --------------------------
    def connection_action(self, method, args):
        """A connection used, made of what the page's fields hold, renamed or deleted. A chat takes the new one with its
        next message, unless it has one of its own."""
        identifier = str(args.get("connection") or "")
        if method == "connection_users":
            return connections.users(self.settings.values, identifier, self.queue.tasks, self.watchers.rows, self.study.load().values())
        if method == "connection_use":
            self.settings.use_connection(identifier)
        elif method == "connection_save":
            self.settings.save_connection(args.get("name"), args.get("values") if isinstance(args.get("values"), dict) else {})
        elif method == "connection_key_take":
            self.settings.take_key(identifier)
        elif method == "connection_rename":
            self.settings.rename_connection(identifier, args.get("name"))
        else:
            gone = connections.find(self.settings.values, identifier)
            self.settings.delete_connection(identifier)
            now_used = connections.active(self.settings.values)["name"]
            for session in self.sessions.values():
                if (session.get("picked") or {}).get("connection") == identifier:
                    session.pop("picked")
                    session["connection_gone"] = gone["values"].get("model") or gone["name"]  # what the app sends by itself waits for the user's word
                    apply_event(session, {"type": "notice", "payload": {"key": "connectionGone", "detail": f"{gone['name']} \u2192 {now_used}"}})
                    if session["status"] == "idle":
                        apply_event(session, {"type": "turn_finished"})
                    self.mark(session, True)
        self.ready.settings_changed()
        result = self.settings.public()
        self.notify("settings", result)
        return result

    def its_connection(self, work, name=""):
        """Work that names a model of a saved connection goes there or does not begin: another server, a cloud perhaps, is
        never its place unless the user says so."""
        if work.get("model") and work.get("connection") and connections.find(self.settings.values, work["connection"]) is None:
            text = self.settings.text("connectionWorkGone").replace("{model}", str(work["model"]))
            raise ValueError(f"{name}: {text}" if name else text)

    def pick_model(self, args):
        """The model menu under the message: this chat, and no other, goes on with that model of that connection. Refused as
        its message would be when the locks keep the chat from a model that is not the user's own."""
        session, row = self.session(args["id"]), connections.find(self.settings.values, args.get("connection"))
        if row is None:
            raise ValueError("This connection no longer exists")
        picked = {"connection": row["id"], "model": str(args.get("model") or row["values"].get("model") or "")[:200]}
        self.lock_desk.check_message(session, session["project"], self.chosen_options({**session, "picked": picked}, {}), [], False)
        session["picked"] = picked
        session.pop("connection_gone", None)
        self.mark(session, True)
        self.server_wait.changed()
        return picked

    def note_window(self, session):
        """How much a connection's model holds, as its server says: the model menu tells it of a chat that is longer."""
        used, limit = session.get("options") or {}, int((session.get("stats") or {}).get("ctx_limit") or 0)
        row = connections.find(self.settings.values, used.get("connection"))
        if limit and row and row["values"].get("model") == used.get("model") and row.get("window") != limit and not used.get("fallback_profile"):
            self.settings.values["connections"] = [{**one, "window": limit} if one is row else one for one in self.settings.values["connections"]]
            self.settings.keep()

    def server_of(self, session) -> tuple[str, str]:
        """(address, key) of the server a chat works with, the fallback model aside; without a chat, of the one in use."""
        current = self.chosen_options(session, {}) if session else self.settings.values
        profile = current.get("model_profile") if session else None
        if profile:
            return current.get("ollama_host") or "", external_models.keys(self.settings.values["external_agents"]).get(profile, "")
        return current.get("ollama_host") or "", self.settings.connection_key(current.get("connection")) or self.settings.environment_key(current.get("ollama_host"))

    def push_permissions(self):
        values = self.settings.values
        for identifier, process in self.processes.items():
            rules = {**self.chat_rules(self.sessions.get(identifier) or {}), "web_allow_hosts": values["web_allow_hosts"]}
            process.write({"type": "permission_rules", **{key.removeprefix("permission_"): rows for key, rows in rules.items()}})
            if identifier in self.process_options:
                self.process_options[identifier].update(rules)

    def push_approvals(self):
        rules = self.settings.values["mcp_approvals"]
        for identifier, process in self.processes.items():
            process.write({"type": "mcp_rules", "rules": rules})
            if identifier in self.process_options:
                self.process_options[identifier]["mcp_approvals"] = rules

    def workspace_action(self, args):
        spaces = deepcopy(self.settings.values["workspaces"])
        identifier = args.get("id")
        space = next((row for row in spaces if row["id"] == identifier), None)
        action = args["action"]
        if action == "save":
            name = str(args["name"]).strip()[:120]
            folders = list(dict.fromkeys(str(Path(folder).resolve(strict=True)) for folder in args["folders"][:32]))
            if not name or not folders or not all(Path(folder).is_dir() for folder in folders):
                raise ValueError("Enter a workspace name and select at least one folder")
            if not space:
                space = {"id": uuid.uuid4().hex}
                spaces.append(space)
            space.update(name=name, folders=folders)
        elif action == "delete":
            if not space:
                raise ValueError("Unknown workspace")
            spaces.remove(space)
            for session in self.sessions.values():
                if session.get("workspace_id") == identifier:
                    session["workspace_id"] = ""
                    self.mark(session)
            active = "" if self.new_space() == identifier else self.new_space()
            return self.update_configuration({"workspaces": spaces, "active_workspace": active})
        elif action == "select" and not identifier:
            return self.update_configuration({"active_workspace": ""})
        elif action != "select" or not space:
            raise ValueError("Unknown workspace")
        folder = args.get("folder") or space["folders"][0]
        if folder not in space["folders"]:
            raise ValueError("Choose a folder in this workspace")
        return self.update_configuration({"workspaces": spaces, "active_workspace": space["id"], "default_project": folder})

    def workspace_of(self, session=None, project=""):
        spaces = self.settings.values["workspaces"]
        if session is not None:
            return next((row for row in spaces if row["id"] == session.get("workspace_id")), None)
        target = str(Path(project).resolve()).casefold() if project else ""
        return next((row for row in spaces if target in (folder.casefold() for folder in row["folders"])), None)

    def skill_request(self, identifier, method, args):
        """Skills page: list, install from a folder, a ZIP or GitHub, read, open and remove."""
        engine, data = self.settings.values["engine_path"], self.settings.directory
        target = args.get("target") or self.settings.values["skills_install_target"]
        custom = str(args.get("custom", self.settings.values["skills_custom_path"]) or "")
        if target not in skills.TARGETS:
            raise ValueError("Unknown skills folder")

        def listing():
            return skills.list_skills(engine, data, target, custom)

        if method == "skill_choose":
            self.reply(identifier, QFileDialog.getExistingDirectory(self.dialog_parent(), "Skills folder", custom or str(Path.home())) or None)
            return
        if method == "skills":
            self.background(identifier, listing)
            return
        if method in {"skill_text", "skill_open"}:
            known = {row["path"] for row in listing()}
            if method == "skill_open" and args.get("folder"):
                # The destination folder itself, shown after an install.
                known.add(str(skills.target_dir(engine, data, target, custom)))
            if args.get("path") not in known:
                raise ValueError("That skill is not installed in a known folder")
            if method == "skill_open":
                self.open_outside(args["path"])
                self.reply(identifier, True)
            else:
                self.reply(identifier, (Path(args["path"]) / "SKILL.md").read_text(encoding="utf-8", errors="replace")[:200000])
            return

        def changed(value):
            # Engines build their skill catalog at start: the next message restarts them.
            self.configuration_revision += 1
            value = value if isinstance(value, dict) else {}
            return {**value, "skills": listing(), "folder": str(skills.target_dir(engine, data, target, custom))}

        if method == "skill_remove":
            path = str(args.get("path", ""))
            self.background(identifier, lambda: skills.remove(path, engine, data, target, custom) or {}, changed)
            return
        destination = skills.target_dir(engine, data, target, custom)
        replace = bool(args.get("replace"))
        kind = args.get("kind")
        if kind == "github":
            url = str(args.get("url", ""))
            skills.parse_github(url)
            self.background(identifier, lambda: skills.install_github(url, destination, replace), changed)
            return
        source = args.get("path") or (
            QFileDialog.getExistingDirectory(self.dialog_parent(), "Skill folder") if kind == "folder"
            else QFileDialog.getOpenFileName(self.dialog_parent(), "Skill archive", "", "ZIP (*.zip)")[0])
        if not source:
            self.reply(identifier, None)
            return
        work = (lambda: skills.install_from(Path(source), destination, replace)) if kind == "folder" else \
            (lambda: skills.install_zip(Path(source), destination, replace))
        self.background(identifier, lambda: {**work(), "path": source}, changed)

    def agent_request(self, parent, event):
        """The agent's start_session, session_status and proxy_list tools, and those of a security program;
        the answer goes straight back."""
        payload = event.get("payload") or {}
        try:
            if event["type"] == "proxy_list":  # the proxies as they are now, switched on or off a moment ago
                value = {"proxies": self.program_hub.told_proxies(parent)}
            elif event["type"] == "program_rules":
                value = {"text": self.program_hub.desk.rules(parent["id"], payload.get("query") or "")}
            elif event["type"] == "finding_save":
                value = {"text": self.program_hub.finding_save(parent, payload)}
            elif event["type"] == "finding_list":
                value = {"text": self.program_hub.finding_list(parent, payload)}
            elif event["type"] == "spawn_session":
                value = self.spawn_session(parent, payload)
            else:
                value = self.child_status(parent, payload)
        except Exception as exc:
            value = {"error": str(exc)}
        process = self.processes.get(parent["id"])
        if process:
            process.write({"type": "answer", "id": payload.get("id"), "value": value})

    def spawn_session(self, parent, payload):
        task = str(payload.get("task", "")).strip()
        if not task:
            raise ValueError("The session needs a task")
        if task.startswith("/"):
            # A slash command is the user's to type (/permissions, /mcp allow ...), never a task
            # the agent hands over: the new chat gets it as words, not as a command.
            task = "Task: " + task
        roots = [Path(parent["project"]).resolve(), *(Path(folder).resolve() for folder in self.extra_folders(parent))]
        folder = str(payload.get("folder") or "").strip()
        target = Path(folder).expanduser() if folder else roots[0]
        target = (target if target.is_absolute() else roots[0] / target).resolve()
        if not target.is_dir() or not any(target == root or target.is_relative_to(root) for root in roots):
            raise ValueError("Use this chat's folder, one of its workspace folders, or a folder inside them")
        options = parent.get("options", {})
        child = self.store.create(str(target), self.settings.public())
        rules, known = payload.get("rules") or {}, self.settings.values
        before = parent.get("inherited") or {}
        switched_off = set(known.get("disabled_tools") or [])
        # What was refused to the chat that starts it is refused to this one, by the paths as they are from there. The
        # rules of Settings come to every chat by themselves; those of that chat alone go along.
        child["inherited"] = {"roots": self.rule_roots(parent) + [str(roots[0])], **{
            kind: list(dict.fromkeys([*(before.get(kind) or []), *(str(rule)[:400] for rule in rules.get(kind) or []
                                                                 if rule not in known["permission_" + kind] and rule not in switched_off)]))[:500]
            for kind in ("deny", "ask")}}
        child.update(title=(str(payload.get("title") or "").strip() or task.splitlines()[0])[:75], parent_id=parent["id"],
                     workspace_id=parent.get("workspace_id", ""), description=("\u21b3 " + (parent.get("title") or ""))[:120])
        self.sessions[child["id"]] = child
        visible = self.visible
        try:
            if parent.get("picked"):
                child["picked"] = dict(parent["picked"])
            self.send_message({"id": child["id"], "text": task, "model": options.get("model"),
                               "permission_mode": options.get("permission_mode")})
        finally:
            # The chat the user is looking at keeps streaming in full.
            self.visible = visible
        return {"session_id": child["id"], "title": child["title"], "folder": str(target)}

    def permits_without(self, names, args) -> tuple[dict, dict]:
        """(the settings, what the page holds and did not save yet) with no permission left that was given to servers
        of these names before; empty where nothing changes."""
        out = []
        for values in (self.settings.values, args.get("draft") if isinstance(args.get("draft"), dict) else {}):
            held = {key: values[key] for key in ("mcp_approvals", "permission_allow") if key in values}
            new = dict(held)
            for name in names:
                new.update(without_permits(new, name))
            out.append({key: rows for key, rows in new.items() if rows != held[key]})
        return out[0], out[1]

    def rule_roots(self, session) -> list[str]:
        """The folders of the chats this one was started from by an agent: the user's rules are read from there too."""
        if session.get("inherited"):
            return list(session["inherited"].get("roots") or [])
        roots, seen = [], {session["id"]}
        while session is not None and session.get("parent_id") and session["parent_id"] not in seen:  # started by an earlier version
            seen.add(session["parent_id"])
            session = self.sessions.get(session["parent_id"])
            if session is not None:
                roots.append(session["project"])
        return roots

    def chat_rules(self, session) -> dict:
        """The permission rules of one chat: those of Settings, or a scheme's block's own, and what it inherited."""
        own, inherited = session.get("overrides") or {}, session.get("inherited") or {}
        rules = {key: list(dict.fromkeys([*(own.get(key, self.settings.values[key]) if key in OVERRIDABLE else self.settings.values[key]),
                                          *(inherited.get(key.removeprefix("permission_")) or [])]))
                 for key in ("permission_allow", "permission_ask", "permission_deny")}
        for one in session.get("permits") or []:  # a command's pattern, or a rule as Settings have it
            rules["permission_allow"] += [one] if WHOLE_RULE.match(one) else [f"run_command({pattern})" for pattern in dict.fromkeys((one, one.removesuffix(" *")))]
        if "permission_allow" not in own:  # a scheme's block has rules of its own
            rules["permission_allow"] += self.lasting_rules(session)
        return rules

    @staticmethod
    def project_of(session) -> str:
        """The folder of the user's project a chat works in, on a branch of its own too. "": a folder made for one chat."""
        folder = str((session.get("worktree") or {}).get("project") or session.get("project") or "")
        return "" if is_temporary(folder) else folder

    def lasting_rules(self, session) -> list[str]:
        """What was allowed for good on cards: everywhere, in this chat's project, and the commands that only look."""
        values, rules = self.settings.values, []
        here = os.path.normcase(os.path.normpath(folder)) if (folder := self.project_of(session)) else None
        for project, rows in values["permission_projects"].items():
            if project != "*" and (here is None or os.path.normcase(os.path.normpath(project)) != here):
                continue
            for row in rows:
                tool, pattern = row[:-1].split("(", 1)
                rules += [f"{one}({pattern})" for one in CHANGES] if tool == "edit_file" else \
                    [f"{tool}({said})" for said in dict.fromkeys((pattern, pattern.removesuffix(" *")))]
        return rules + ([only_looks.RULE] if values["permission_looks"] else [])

    def child_status(self, parent, payload):
        child = self.sessions.get(str(payload.get("session_id", "")).strip())
        if not child or child.get("parent_id") != parent["id"]:
            raise ValueError("No session with that id was started from this chat")
        answer = next((row for row in reversed(child["messages"]) if row["role"] == "assistant"), {})
        blocks = answer.get("blocks", [])
        return {"title": child["title"], "status": child["status"], "folder": child["project"],
                "waiting_for_user": bool(child.get("question")),
                "latest_answer": "\n\n".join(block["text"] for block in blocks if block["type"] == "content")[-8000:],
                "tool_calls_in_latest_answer": sum(block["type"] == "tool" and block.get("name") not in transfers.SHOWN_STEPS for block in blocks)}

    def extra_folders(self, session):
        """Every folder of the chat's workspace is reachable; one of them is the working directory.
        A chat on a branch of its own never reaches the project's own working copy (its repository)."""
        space = self.workspace_of(session)
        current = str(Path(session["project"]).resolve()).casefold()
        repo = str((session.get("worktree") or {}).get("repo") or "").casefold()
        kept = lambda folder: not repo or not (folder == repo or folder.startswith(repo.rstrip("\\/") + os.sep.casefold()))  # noqa: E731
        return [folder for folder in (space or {}).get("folders", [])
                if folder.casefold() != current and kept(str(Path(folder).resolve()).casefold()) and Path(folder).is_dir()]

    def branch_first(self, args):
        """A new chat in a git project may work on a branch of its own (Settings -> Agent), and the copy of a large project
        takes seconds, on a slow disk minutes. What makes it, for a thread of its own (begin_chat takes what it returns); None
        when this chat needs none."""
        values = self.settings.values
        mode, project = values.get("worktree_mode", "off"), self.new_folder()
        if args.get("id") or mode == "off" or not project or not Path(project).is_dir():
            return None
        made = {"chat": uuid.uuid4().hex, "project": project, "workspace": self.new_space(), "seen": self.visible}
        return lambda: {**made, "branch": self.make_worktree(project, mode, made["chat"], made["workspace"])}

    def drop_branch(self, branch):
        """The branch made for a chat or a run that did not begin after all: nobody has worked on it."""
        if branch and not branch.get("shared"):
            self.run_task(lambda: worktrees.remove(branch))

    def make_worktree(self, project, mode, chat_id, workspace_id) -> dict | None:
        """The branch a new chat works on: its own ("chat"), or the one its workspace's chats share
        ("shared"), each in a worktree in the app's data folder. None: the project is in no repository."""
        if not worktrees.top(project):
            return None
        if mode == "chat":
            name = "chat-" + chat_id[:8]
            branch = worktrees.PREFIX + name
        else:
            space = next((row for row in self.settings.values["workspaces"] if row["id"] == workspace_id), None)
            key = (workspace_id or "default")[:8]
            name = "shared-" + key
            branch = worktrees.PREFIX + worktrees.slug(space["name"] if space else Path(project).name) + "-" + key
        return {**worktrees.create(self.settings.directory, project, name, branch), "shared": mode == "shared"}

    def worktree_action(self, identifier, method, args):
        """The chat's branch merged into the project, or deleted with its folder (the chat's menu)."""
        session = self.session(args["id"])
        info = session.get("worktree")
        if not info:
            raise ValueError("This chat works in the project folder")
        sharing = [row for row in self.sessions.values() if (row.get("worktree") or {}).get("root") == info["root"]]
        for row in sharing:
            self.require_idle(row)
        if method == "worktree_merge":
            message = session.get("title") or self.settings.text("untitled")

            def work():
                result = worktrees.merge(info, message)
                if not result["ok"]:
                    raise ValueError(result["error"])
                return result

            def merged(result):
                apply_event(session, {"type": "notice", "payload": {"key": "worktreeMerged", "detail": f"{info['branch']} → {result['target']}"}})
                self.mark(session, True)
            self.background(identifier, work, merged)
            return
        # Deleted: every chat on that branch works in the project's folder again; their engines and
        # consoles stop first, so nothing holds the folder.
        for row in sharing:
            self.stop_process(row["id"])
            self.terminal_host.forget(row["id"])
            row["project"] = info["project"]
            row.pop("worktree", None)
            apply_event(row, {"type": "notice", "payload": {"key": "worktreeRemoved", "detail": info["branch"]}})
            self.mark(row, True)
        self.background(identifier, lambda: worktrees.remove(info), lambda _done: self.summaries())

    def folder_there(self, identifier, args):
        """The project folder of a chat when it is not where it was (renamed, moved, its disk unplugged), with the place it is in
        now if that is to be seen; taken: another folder has its name. None: it is where it was."""
        session = self.session(args["id"])
        home = "" if session.get("temporary") else answer_checks.home(session)

        def work():
            if not home or workspace.remote_path(home):  # that of another computer is not asked about: it may take long
                return None
            there, now = Path(home).is_dir(), self.places.now(home)
            return {"path": home, "now": now, "taken": there} if now or not there else None

        def told(found):
            if found and found["taken"]:
                self.taken.add(home)  # until the user writes on: then it stays where it is
            return found
        self.background(identifier, work, told)

    def follow(self, folder):
        """An engine is to work in this folder, and it may be one the app knows by another name. What is closed in it stays closed,
        and all else goes on in it too, unless another folder has taken the name, and the chats with it."""
        from .services import moved
        for old, new in self.places.before(folder):
            try:
                if Path(old).is_dir():
                    raise ValueError("Another folder has its name")
                carry, there = self.taking(old, new)
                carry()
                done = there(None)
                self.tell(self.settings.text("folderMovedDone").replace("{path}", done["folder"]).replace("{count}", str(done["chats"])), good=True)
            except ValueError:  # or a chat of it is at work
                self.keep_closed([(old, new)])
                self.forget_stores(new)
        renamed = self.places.inside(folder)
        if now := self.places.now(folder):  # this is another folder with the name of the one that was here
            renamed.append((folder, now))
        if renamed:
            self.keep_closed(renamed)
            self.forget_stores(folder, *(new for _old, new in renamed))
        self.places.see([folder])

    def keep_closed(self, renamed):
        """The locks hold in the new places of these folders before anybody says that the projects are there."""
        from .services import moved
        for old, new in renamed:
            if not self.places.is_closed(old, new):
                moved.close(self.settings.directory, old, new, True)
                self.places.closed(old, new)

    def forget_stores(self, *folders):
        """What is held in memory of these projects' locks and libraries is read from the disk again."""
        from .services import library, locks
        with self.lock_desk.lock:
            self.lock_desk.chats.clear()  # one in another folder may look at these lists too
        for one in folders:
            for kept in (self.lock_desk.lists, self.lock_desk.journals):
                kept.pop(locks.project_key(one), None)
            self.library.shelves.pop(library.folder_key(one), None)
            self.library.used.discard(one)

    def look_at_places(self):
        """The folders of the projects at hand, as the disk knows them: so one is known again under another name (services/places.py)."""
        from .services import moved
        values = self.settings.values
        homes = {answer_checks.home(row) for row in self.sessions.values() if not row.get("temporary")}
        homes |= {values.get("default_project") or "", *(folder for space in values.get("workspaces") or [] for folder in space.get("folders") or [])}

        def work():
            known = (homes | moved.known(self.settings.directory)) - {""}
            renamed = [(home, now) for home in known if (now := self.places.now(home))]
            self.keep_closed(renamed)
            self.places.see(known, again=False)
            return [new for _old, new in renamed]
        self.run_task(work, lambda renamed, error: print("Places: " + error) if error else self.forget_stores(*renamed))

    def folder_moved(self, identifier, args):
        """The user shows where the folder is now: the chats of the project, and all else the app keeps of it, go on there."""
        session = self.session(args["id"])
        old = answer_checks.home(session)
        if session.get("temporary") or not old:
            raise ValueError("The chat has no project folder")
        new = str(args.get("folder") or "")
        if not new:
            start = next((str(path) for path in Path(old).parents if path.is_dir()), "")
            new = QFileDialog.getExistingDirectory(self.dialog_parent(), str(args.get("title") or "Project folder"), start)
            if not new:
                return self.reply(identifier, None)
        new = str(Path(new).resolve(strict=True))
        if new == str(Path(old).resolve()):
            raise ValueError("The project's folder is where it was")
        self.background(identifier, *self.taking(old, new, session))

    def taking(self, old, new, session=None):
        """(what is done aside, and then on the window's thread) for a project to go on in another folder. session: the chat the
        user said it in. Raises ValueError while a chat of the project is at work."""
        from .services import moved
        chats = [row for row in self.sessions.values() if not row.get("temporary") and moved.within(answer_checks.home(row), old) is not None]
        for row in chats:
            self.require_idle(row)
        for row in chats:
            self.stop_process(row["id"])
            self.terminal_host.forget(row["id"])
        data = self.settings.directory
        stores = {place for place in moved.places(data, old, [answer_checks.home(row) for row in chats]) if moved.carried(place, old, new) != place}
        alive = set()

        def work():  # first what must not be left behind: the chats go on only once the locks are there
            for place in sorted(stores, key=len):
                moved.project_stores(data, place, moved.carried(place, old, new))
            alive.update(moved.alive(chats))

        def there(_done):
            self.forget_stores(*stores, *(moved.carried(place, old, new) for place in stores))
            self.places.forget(old)
            self.places.see([new])
            for row in chats:
                branch = row.get("worktree") or {}
                repo = branch.get("repo") if branch.get("root") in alive else None  # its branch is in the old place still
                if not moved.chat(row, old, new):
                    continue
                if repo:
                    row["worktree"]["repo"] = repo
                if row.get("messages"):
                    row["folder_moved"] = {"from": old, "to": new}  # said to the agent with the next message
                self.mark(row, True)
            if session:
                apply_event(session, {"type": "notice", "payload": {"key": "folderMoved", "detail": new}})
            values = self.settings.values
            values.update({key: other for key, value in values.items() if (other := moved.carried(value, old, new)) != value})
            values["permission_projects"] = {folder if folder == "*" else moved.carried(folder, old, new): rows for folder, rows in values["permission_projects"].items()}
            for space in values["workspaces"]:  # the new one may have been in it already
                space["folders"] = list(dict.fromkeys(space["folders"]))
            self.settings.keep()
            for rows, keep in ((self.queue.tasks, self.queue.save), (self.watchers.rows, self.watchers.keep), (self.shown.rows, self.shown.keep),
                               (self.program_hub.programs.rows, self.program_hub.programs.keep)):
                if (others := moved.carried(rows, old, new)) != rows:
                    rows[:] = others
                    keep()
            for note in self.store.notes():
                if moved.carried(note.get("project"), old, new) != note.get("project"):
                    self.store.keep_note({**note, "project": moved.carried(note["project"], old, new)})
            self.layers.put(lambda book: book.moved(lambda path: moved.carried(path, old, new)))
            self.run_task(lambda: moved.branches(chats))
            self.ready.settings_changed()
            self.notify("settings", self.settings.public())
            self.publish_dirty()
            return {"folder": new, "chats": len(chats), "sessions": self.summaries()}
        return work, there

    def tell_words(self):
        """The page starts with its language and English (Settings.page_translations): the words of another
        one go ahead of the first message after it was chosen, so the page is never without them."""
        language = self.settings.values.get("language") or "en"
        if self.page_languages is not None and language not in self.page_languages:
            self.page_languages.add(language)
            self.viewer.send("c", json.dumps({"type": "words", "payload": {"language": language, "words": i18n.strings(language)}}, ensure_ascii=False))

    def notify(self, kind, payload):
        """News for everybody, or for the one who is being served when they were worked out for them (OF_ONE)."""
        raw = to_json({"type": kind, "payload": self.page_view.chat(payload) if kind == "session" else payload})
        for viewer in [self.viewer] if kind in OF_ONE else list(self.viewers):
            with self.serving(viewer):
                self.tell_words()
                own = kind == "settings" and viewer.folder is not None and viewer.draws_page
                viewer.send("c", to_json({"type": kind, "payload": self.as_seen(payload)}) if own else raw)

    @Slot(str, object)
    def program_heard(self, chat, refusal):
        self.program_hub.hear(chat, refusal)

    def reply(self, identifier, result=None, error=None):
        viewer, number = (identifier.viewer, identifier.number) if isinstance(identifier, Asked) else (self.page, identifier)
        with self.serving(viewer):
            self.tell_words()
            answer = {"id": number, "result": self.page_view.shown(self.as_seen(result), self.sessions), "error": error}
            if told := getattr(error, "told", None):
                answer["wrong"] = told  # the page's own sentence for it, and where to show it
            viewer.send("r", to_json(answer))

    def background(self, identifier, function, on_success=None):
        task, viewer = Task(function), self.viewer
        self.tasks.add(task)

        def completed(value, error):
            self.tasks.discard(task)
            if error is None and on_success is not None:
                try:
                    with self.serving(viewer):
                        replacement = on_success(value)
                    value = value if replacement is None else replacement
                except Exception as exc:
                    value, error = None, said(exc)
            self.reply(identifier, value, error)

        task.signals.done.connect(completed)
        self.pool.start(task)
        QTimer.singleShot(LONG_WORK, lambda: self.under_way(identifier) if task in self.tasks else None)

    @staticmethod
    def summary(session):
        """A chat's row in the list. A subagent goes on, and may ask for the user's word, after the main agent has answered: the
        chat's own status is "idle" then, so both are told apart from it."""
        return {**{key: session[key] for key in SUMMARY_KEYS if key in session}, "agents_running": agents_at_work(session), "asks": bool(session.get("question")), "wants": wants(session),
                "worktree": session.get("worktree")}  # said when there is none any more, too

    def summaries(self):
        return sorted((self.summary(s) for s in self.sessions.values()), key=lambda s: s["updated"], reverse=True)

    def session(self, identifier):
        if identifier not in self.sessions:
            raise ValueError("Session not found")
        return self.sessions[identifier]

    def mark(self, session, immediate=False, full=None):
        self.dirty.add(session["id"])
        for viewer in self.viewers:
            viewer.ui_dirty.add(session["id"])
        if immediate if full is None else full:
            self.anew(session["id"])
        if immediate:
            self.publish_dirty()
            self.flush()

    @staticmethod
    def tail_delta(owner, previous):
        """Describe the last message relative to what the page already has."""
        messages = owner["messages"]
        tail = messages[-1] if messages else None
        delta = {"message_count": len(messages)}
        if tail is None:
            return delta, None
        blocks = tail.get("blocks")
        if blocks is None:
            delta["tail"] = tail
            return delta, None
        count = len(blocks)
        if previous and previous["id"] == tail["id"] and previous["count"] <= count:
            # Only the newest block and still-running tools can change, and a block that another has taken the place of.
            replaced = {index for index, (was, block) in enumerate(zip(previous["seen"], blocks)) if was is not block}
            candidates = sorted(previous["watch"] | replaced | set(range(max(0, previous["count"] - 1), count)))
            changed = []
            for index in candidates:
                block, old = blocks[index], previous["blocks"].get(index)
                if old == block:
                    continue
                text, known = block.get("text"), (old or {}).get("text")
                # Only the text grew: the rest of the block is as it was (a notice rewritten in place
                # can keep its text and change its numbers).
                same_rest = {k: v for k, v in block.items() if k != "text"} == {k: v for k, v in (old or {}).items() if k != "text"}
                if isinstance(text, str) and isinstance(known, str) and same_rest and text.startswith(known):
                    changed.append((index, {"append": text[len(known):]}))
                else:
                    changed.append((index, block))
            delta.update(tail={key: value for key, value in tail.items() if key != "blocks"},
                         block_count=count, blocks=changed)
        else:
            delta["tail"] = tail
            candidates = range(count)
        watch = {index for index in candidates if blocks[index].get("state") == "running"}
        keep = watch | ({count - 1} if count else set())
        return delta, {"id": tail["id"], "count": count, "watch": watch, "seen": list(blocks),
                       "blocks": {index: dict(blocks[index]) for index in keep}}

    def agent_deltas(self, session):
        identifier = session["id"]
        agents = session.get("subagents") or {}
        known = self.published_agents.setdefault(identifier, {})
        changed = self.dirty_agents.pop(identifier, set()) | (set(agents) - set(known))
        result = {}
        for key in changed:
            agent = agents.get(key)
            if agent is None:
                continue
            if not self.page_view.watches(session, key):
                known[key], result[key] = None, {name: value for name, value in agent.items() if name != "messages"}
                continue
            delta, state = self.tail_delta(agent, known.get(key))
            known[key] = state
            result[key] = {**{name: value for name, value in agent.items() if name != "messages"}, **self.page_view.change(session, delta)}
        return result

    def timeline_delta(self, session):
        """The turns' timeline since the last delta: the running turn changes every second, the others lie still."""
        turns = {turn["id"]: turn for turn in session.get("timeline") or []}
        known = self.published_timelines.get(session["id"]) or {}
        changed = [turn for name, turn in turns.items() if known.get(name) is not turn]
        if not changed and len(turns) == len(known):
            return {}
        self.published_timelines[session["id"]] = turns
        return {"timeline_turns": changed, "timeline_ids": list(turns)}

    def publish_dirty(self, full=False):
        for viewer in list(self.viewers):
            if viewer.ui_dirty and not viewer.full():
                with self.serving(viewer):
                    self.publish(full)

    def publish(self, full=False):
        """The chats' news for the one who is being served."""
        empty = {"id": "", "count": 0, "watch": set(), "seen": [], "blocks": {}}
        for identifier in list(self.ui_dirty):
            session = self.sessions.get(identifier)
            if session is None:
                continue
            summary = self.summary(session)
            if identifier != self.visible and identifier != self.split:
                # Nothing renders a hidden chat, so only its sidebar row is worth sending.
                if self.published_summaries.get(identifier) != summary:
                    self.published_summaries[identifier] = summary
                    self.notify("session_summary", summary)
                self.published.pop(identifier, None)
                self.published_agents.pop(identifier, None)
                continue
            self.published_summaries[identifier] = summary
            counted = {key: summary[key] for key in ("agents_running", "asks", "wants")}
            previous = self.published.get(identifier)
            if self.incremental and not full and previous is not None and session["messages"]:
                delta = {**{key: value for key, value in session.items() if key not in STREAM_EXCLUDED}, **counted}
                parts = self.published_parts.setdefault(identifier, {})
                for key in RARELY_CHANGED:
                    if key in session and parts.get(key) is not session[key]:
                        delta[key] = parts[key] = session[key]
                    else:
                        delta.pop(key, None)
                delta.update({key: None for key in VOLATILE_KEYS if key not in session})
                tail, state = self.tail_delta(session, previous)
                delta.update(self.page_view.change(session, tail))
                agents = self.agent_deltas(session)
                if agents:
                    delta["agents"] = agents
                catalog = session.get("tool_catalog")
                if catalog is not self.published_catalogs.get(identifier):
                    self.published_catalogs[identifier] = catalog
                    delta["tool_catalog"] = catalog
                delta.update(self.timeline_delta(session))
                self.published[identifier] = state or empty
                self.notify("session_delta", delta)
            else:
                self.notify("session", {**session, **counted})
                self.published[identifier] = self.tail_delta(session, None)[1] or empty
                self.published_agents[identifier] = {key: self.tail_delta(agent, None)[1]
                                                     for key, agent in (session.get("subagents") or {}).items()}
                self.published_catalogs[identifier] = session.get("tool_catalog")
                self.published_timelines[identifier] = {turn["id"]: turn for turn in session.get("timeline") or []}
                self.dirty_agents.pop(identifier, None)
        self.ui_dirty.clear()

    def flush(self, force=True):
        """Dirty chats to the database. The timer's flush (force False) spares a large chat that is
        still streaming: written whole every two seconds, a chat of two megabytes comes to gigabytes an
        hour. The larger it is the longer it waits, fifteen seconds at most, and it is saved in full
        when its turn ends."""
        moment = time.monotonic()
        for identifier in list(self.dirty):
            session = self.sessions.get(identifier)
            if session is None:
                self.dirty.discard(identifier)
                continue
            if not force and session.get("status") == "running" and \
                    moment - self.saved_at.get(identifier, 0) < min(15, self.saved_size.get(identifier, 0) / SAVED_A_SECOND):
                continue
            self.saved_size[identifier] = self.store.save_later(session) or 0
            self.saved_at[identifier] = moment
            self.dirty.discard(identifier)

    @Slot(str)
    def request(self, raw):
        """What the page asks for."""
        self.serve(self.page, raw)

    def serve(self, viewer, raw):
        """A request of the page's or a console's, answered to whoever asked."""
        identifier = None
        try:
            message = json.loads(raw)
            identifier = message["id"] if viewer is self.page else Asked(viewer, message["id"])
            args = message.get("args", {})
            with self.serving(viewer, message.get("paths"), args.get("write_over")):
                self.handle(identifier, message["method"], args)
        except Exception as exc:  # the answer itself could not be given
            self.reply(identifier, error=said(exc))

    def handle(self, identifier, method, args):
        try:
            self.asked = identifier
            if method in ENGINE_ENDS:
                args.setdefault("background", "ask")
            if method == "bootstrap":
                self.incremental = args.get("incremental") is True
                self.page_view.opens()
                own = args.get("own_language") is True
                self.page_languages = {"en", self.settings.values.get("language") or "en"} if own else None
                page = {"translations": self.settings.page_translations() if own else self.settings.translations(), "commands": self.take_page_queue() if self.viewer is self.page else [], "screenless": self.blind()} \
                    if self.viewer.draws_page else {}  # a console reads the words from their files itself (console/words.py)
                self.reply(identifier, {"settings": self.settings.public(), "sessions": self.summaries(), "drafts": self.store.drafts(), "version": VERSION,
                                        "layout": self.layout(), "defaults": self.settings.defaults(), "began": BEGAN, **page})
                self.ready.page_ready()
                self.page_there = True
                self.own_servers.page |= self.viewer.draws_page
                QTimer.singleShot(1500, self, self.say_untold)  # once it is drawn
                QTimer.singleShot(0, self, self.own_servers.begin)
            elif method == "words":
                self.reply(identifier, i18n.strings(str(args.get("language") or "")))
            elif method == "layout":
                # Sizes of the app's own windows (the settings dialog), kept apart from the settings
                # being edited, so a resize never mixes with an unsaved draft.
                self.reply(identifier, self.save_layout(str(args.get("key", "")), args.get("value")))
            elif method == "save_draft":
                text = str(args.get("text", ""))
                if len(text) > 250000:
                    raise ValueError("Draft is too long")
                attachments = [{"path": str(file["path"]), "size": int(file.get("size", 0))}
                               for file in args.get("attachments", [])[:8] if isinstance(file, dict) and "path" in file]
                # Its ``` that are words and no block of code (code_blocks.js).
                words = [one for one in args.get("words") or [] if isinstance(one, str) and one in text][:50]
                self.store.save_draft(str(args["id"])[:2000], {"text": text, "attachments": attachments, **({"words": words} if words else {})})
                self.reply(identifier, True)
            elif method == "catalog":
                self.background(identifier, self.catalog)
            elif method == "own_servers_again":
                self.own_servers.begin()
                self.reply(identifier, self.own_servers.state())
            elif method == "get_session":
                session = self.session(args["id"])
                if not args.get("beside"):  # shown beside the open chat, which stays the one in front
                    if self.visible != session["id"]:
                        self.page_view.opens(session["id"])
                    self.visible = session["id"]
                if session.pop("unread", None):
                    self.dirty.add(session["id"])  # opened: the new answer has been seen
                self.ui_dirty.discard(session["id"])
                self.published[session["id"]] = self.tail_delta(session, None)[1] or {"id": "", "count": 0, "watch": set(), "seen": [], "blocks": {}}
                self.published_agents[session["id"]] = {key: self.tail_delta(agent, None)[1]
                                                        for key, agent in (session.get("subagents") or {}).items()}
                self.published_catalogs[session["id"]] = session.get("tool_catalog")
                self.dirty_agents.pop(session["id"], None)
                self.reply(identifier, session)
            elif method == "chat_step":  # a step's words, once it is opened (sim_gui/page_view.py)
                self.reply(identifier, self.page_view.step(self.session(args["id"]), args["message_id"], int(args["index"]), args.get("subagent_id")))
            elif method == "subagent_messages":
                session, agent = self.session(args["id"]), args["subagent_id"]
                rows = self.page_view.agent(session, agent)
                self.published_agents.setdefault(session["id"], {})[agent] = self.tail_delta(session["subagents"][agent], None)[1]
                self.reply(identifier, rows)
            elif method == "turn_files":
                self.reply(identifier, turns.files_of(self.page_view.find(self.session(args["id"]), args["message_id"])))
            elif method == "show_session":
                self.visible = args.get("id")
                self.reply(identifier, True)
                self.layers.opened(self.sessions.get(self.visible))
            elif method == "send":
                if first := self.branch_first(args):
                    self.background(identifier, first, lambda made: self.sent_message(args, made))
                else:
                    self.reply(identifier, self.sent_message(args))
            elif method == "continue":
                self.reply(identifier, self.continue_answer(args))
            elif method == "message_edit":
                self.reply(identifier, self.edit_message(args))
            elif method == "workspace":
                self.reply(identifier, self.workspace_action(args))
            elif method == "workspace_folder":
                start = self.lock_project(args) if args.get("near") else ""  # opens in the chat's project
                self.reply(identifier, QFileDialog.getExistingDirectory(self.dialog_parent(), args.get("title", "Workspace folder"), start) or None)
            elif method == "project_file":
                # One file (or folder), picked in the system's own dialog that opens in the project; "inside" is its
                # path from there, "full" the whole one with links followed.
                project, title = self.lock_project(args), str(args.get("title") or "")
                path = QFileDialog.getExistingDirectory(self.dialog_parent(), title, project) if args.get("folder") \
                    else QFileDialog.getOpenFileName(self.dialog_parent(), title, project)[0]
                # A chat in a branch of its own works in a copy: a file of either is the same file to it.
                roots = [project, self.session(args["id"])["project"] if args.get("id") else ""]
                full = Path(path).resolve() if path else None
                inside = next((full.relative_to(Path(root).resolve()).as_posix() for root in roots
                               if full and root and full.is_relative_to(Path(root).resolve())), "")
                self.reply(identifier, {"path": path, "full": full.as_posix(), "inside": inside} if path else None)
            elif method == "hook_try":
                from .engine import user_hooks
                row, folder = dict(args.get("row") or {}), self.lock_project(args) or str(Path.home())
                self.background(identifier, lambda: user_hooks.try_out(row, folder, str(args.get("tool") or "")))
            elif method == "instructions":
                project = self.session(args["id"])["project"] if args.get("id") else self.new_folder()
                if not project or not Path(project).is_dir():
                    raise ValueError("Choose a project folder first")
                if "text" in args:
                    write_instructions(project, str(args["text"]), args.get("state"))
                self.reply(identifier, read_instructions(project))
            elif method == "research_test":
                # Settings -> Research -> Test: one query to a service, as the agent would send it.
                row = dict(args.get("service") or {})
                builtin = next((item for item in research.BUILTIN_SERVICES if item["id"] == row.get("builtin")), None)
                service = builtin or research.normal_service(row)
                stored = next((item for item in self.settings.values["research_services"] if item.get("id") == service["id"]), {})
                # The stored key goes only to the address it was saved with.
                key = str(row.get("api_key") or "").strip() or (research.service_keys(
                    self.settings.values["research_services"]).get(service["id"], "")
                    if builtin or providers.same_origin(service.get("url"), stored.get("url")) else "")
                query = str(args.get("query") or "").strip()[:200] or "open source"
                self.background(identifier, lambda: research.try_service(service, query, key, proxy=self.http_proxy()))
            elif method == "mcp_import":
                servers = import_servers(args.get("text", ""))
                there = configured_servers(self.settings.values["engine_path"], self.settings.values["mcp_overrides"])
                overrides = {**self.settings.values["mcp_overrides"], **servers}
                enabled = list(dict.fromkeys([*self.settings.values["mcp_enabled"], *servers]))
                permits, draft = self.permits_without([name for name in servers if name not in there], args)
                self.update_configuration({"mcp_overrides": overrides, "mcp_enabled": enabled, **permits})
                self.background(identifier, lambda: {**self.catalog(), "permits": draft})
            elif method == "mcp_config":
                name = str(args["name"])
                if not NAME.fullmatch(name):
                    raise Wrong("Invalid MCP server name", "wrongMcpName", field="name")
                overrides = {**self.settings.values["mcp_overrides"]}
                action = args.get("action")
                was = str(args.get("was") or name)  # the name the editor opened the server by
                servers = configured_servers(self.settings.values["engine_path"], overrides)
                if action == "get":
                    # The editor gets the names of the environment variables and headers, never their
                    # values (tokens): a value left as the mask keeps what is stored.
                    found = servers.get(name)
                    if isinstance(found, dict):
                        found = {**found, **{part: {key: MCP_MASK for key in (found.get(part) or {})}
                                             for part in ("env", "headers") if isinstance(found.get(part), dict)}}
                    self.reply(identifier, found)
                    return
                if action == "restore":
                    overrides.pop(name, None)
                elif action == "remove":
                    # One from the engine's file or the app's own is hidden, and Restore brings it
                    # back; one only Settings added goes for good (it had nothing to restore).
                    if name in configured_servers(self.settings.values["engine_path"], {}):
                        overrides[name] = None
                    else:
                        overrides.pop(name, None)
                else:
                    if was != name and name in servers:
                        raise Wrong("There is a server with this name already", "wrongMcpTaken", field="name")
                    config = server_config(args["config"])
                    stored = servers.get(was) or {}
                    for part in ("env", "headers"):
                        for key, value in list((config.get(part) or {}).items()):
                            if value == MCP_MASK:
                                kept = (stored.get(part) or {}).get(key)
                                if kept is None:
                                    del config[part][key]
                                else:
                                    config[part][key] = kept
                    overrides[name] = config
                enabled, rename, page = self.settings.values["mcp_enabled"], None, {}
                # A name that is given anew, or goes for good, takes no permission along from who had it.
                gone = action == "remove" and name not in configured_servers(self.settings.values["engine_path"], {})
                more, permits = self.permits_without([name] if gone or action == "save" and was == name and name not in servers else [], args)
                if action == "remove":
                    enabled = [server for server in enabled if server != name]
                elif action == "save" and was != name:
                    # The same server under another name: on or off as it was, with the rules about it.
                    if was in configured_servers(self.settings.values["engine_path"], {}):
                        overrides[was] = None
                    else:
                        overrides.pop(was, None)
                    rename = Rename(was, name, servers, {
                        server: [tool.get("name") if isinstance(tool, dict) else str(tool) for tool in (row or {}).get("tools") or []]
                        for server, row in self.tool_cache["mcp"].items()}, [tool.get("name") for tool in self.tool_cache["builtins"]])
                    kept = (*RULE_LISTS, "mcp_approvals", "mcp_enabled", "hooks")
                    more, look = rename.settings({key: self.settings.values[key] for key in kept})
                    enabled = more.pop("mcp_enabled")
                    page = {"look": look}
                    if isinstance(args.get("draft"), dict):  # what the page holds and did not save yet
                        page["draft"], page["look"] = rename.settings({key: args["draft"][key] for key in kept if key in args["draft"]})
                elif action == "save" and name not in servers and name not in enabled:  # a new one is on; one changed stays as it was
                    enabled = [*enabled, name]
                self.update_configuration({"mcp_overrides": overrides, "mcp_enabled": enabled, **more})
                if rename:
                    self.server_renamed(rename)
                self.background(identifier, lambda: {**self.catalog(), **({"renamed": page} if rename else {"permits": permits})})
            elif method == "mcp_live":
                self.reply(identifier, self.live_tools(args))
            elif method in {"skills", "skill_install", "skill_remove", "skill_text", "skill_open", "skill_choose"}:
                self.skill_request(identifier, method, args)
            elif method == "sampling_defaults":
                host, key = self.settings.values["ollama_host"], self.settings.api_key()
                self.background(identifier, lambda: sampling.server_defaults(host, key))
            elif method == "external_test":
                profile = dict(args.get("profile") or {})
                # A key typed on the page and not saved yet, else the stored one.
                stored = next((item for item in self.settings.values["external_agents"] if item.get("id") == profile.get("id")), {})
                # The stored key goes only to the server it was saved for.
                key = str(profile.pop("api_key", "") or "").strip() or (external_models.keys(
                    self.settings.values["external_agents"]).get(str(profile.get("id")), "")
                    if providers.same_origin(profile.get("host"), stored.get("host")) else "")
                self.background(identifier, lambda: external_models.test(profile, key))
            elif method == "server_metrics":
                from .services.server_metrics import fetch
                host, key = self.server_of(self.sessions.get(str(args.get("id") or "")))
                self.background(identifier, lambda: fetch(host, key))
            elif method == "allow_local_address":
                # "Always" on a local address card: kept in Settings -> Permissions, and every
                # running chat may reach it at once.
                address = str(args.get("address") or "").strip().lower()
                listed = list(self.settings.values["web_allow_hosts"])
                if address and address not in listed:
                    self.update_configuration({"web_allow_hosts": [*listed, address]})
                self.reply(identifier, True)
            elif method == "mcp_allow":
                rule = {"server": str(args["server"]), "tool": str(args["tool"]), "args": args.get("args")}
                # Allowing a tool from the card also lifts its exception from the server's allow-all.
                rules = [row for row in self.settings.values["mcp_approvals"] if not (
                    row.get("ask") and row["server"] == rule["server"] and row["tool"] == rule["tool"] and rule["args"] is None)]
                if rule not in rules:
                    rules.append(rule)
                self.update_configuration({"mcp_approvals": rules})
                self.reply(identifier, True)
            elif method == "warm":
                self.reply(identifier, self.ready.warm(args))
            elif method == "chat_states":
                wanted = args.get("ids")
                self.reply(identifier, {sid: self.phone.state_of(self.sessions[sid]) for sid in (self.sessions if wanted is None else wanted) if sid in self.sessions})
            elif method == "serve_page":
                if self.viewer.draws_page:
                    raise ValueError("Only a terminal holds the page open")
                self.reply(identifier, self.serve_page(self.viewer, args.get("action"), str(args.get("folder") or "")))
            elif method == "step_aside":
                self.reply(identifier, self.step_aside())
            elif method == "chat_glance":
                self.reply(identifier, self.chat_glance(args))
            elif method == "model_place":
                self.reply(identifier, self.model_place(args))
            elif method == "cancel":
                self.reply(identifier, self.cancel(args))
            elif method == "retry_cancel":
                self.cancel_retry(self.session(args["id"]))
                self.reply(identifier, True)
            elif method in {"stop_tool", "tool_background", "end_pause", "stop_thinking"}:
                process = self.processes.get(args["id"])
                if process:
                    # A subagent's reasoning is stopped from its own tab.
                    subagent = str(args.get("subagent_id") or "") if method == "stop_thinking" else ""
                    process.write({"type": method, **({"subagent": subagent} if subagent else {})})
                self.reply(identifier, True)
            elif method == "goal":
                self.reply(identifier, self.goal_action(args))
            elif method == "help":
                self.reply(identifier, self.help.action(args))
            elif method == "chat_talk":
                self.reply(identifier, self.talk.action(args))
            elif method in {"layer_switch", "layer_variant", "layer_undo", "layer_standing", "layer_touched", "layer_settle", "layer_agent"}:
                self.layers.call(identifier, method, args)
            elif method == "regenerate":
                self.reply(identifier, self.regenerate(args))
            elif method == "variant":
                self.reply(identifier, self.choose_variant(args))
            elif method in {"terminal_open", "terminal_run", "terminal_stop", "terminal_clear"}:
                self.reply(identifier, self.terminal_host.rpc(method, args))
            elif method == "chat_stats":
                self.reply(identifier, self.chat_stats(args))
            elif method == "what_if":
                self.reply(identifier, self.what_if(args))
            elif method == "model_price":
                # What a model costs where it is not OpenRouter's: by OpenRouter's public list.
                self.background(identifier, lambda: providers.model_price(str(args.get("model") or "")))
            elif method == "model_names":
                self.background(identifier, providers.model_names)
            elif method == "speech_synthesize":
                from .services import speech
                values, spoken = self.voice_values(args, "speech_"), str(args.get("text") or "")
                self.background(identifier, lambda: speech.synthesize(values, spoken))
            elif method == "voice_transcribe":
                values = self.voice_values(args, "voice_")
                audio = str(args.get("audio") or "")
                self.background(identifier, lambda: voice.transcribe(values, audio))
            elif method == "split_watch":
                # A chat beside the open one: it gets its live updates too.
                self.split = str(args.get("id") or "") or None
                if self.split:
                    self.published.pop(self.split, None)
                    self.mark(self.session(self.split), True)
                self.reply(identifier, True)
            elif method in {"profile_save", "profile_apply", "profile_rename", "profile_delete"}:
                self.reply(identifier, self.profile_action(method, args))
            elif method in {"connection_use", "connection_save", "connection_rename", "connection_delete", "connection_users", "connection_key_take"}:
                self.reply(identifier, self.connection_action(method, args))
            elif method == "pick_model":
                self.reply(identifier, self.pick_model(args))
            elif method == "subagent_cancel":
                process = self.processes.get(args["id"])
                if process:
                    process.write({"type": "subagent_cancel", "id": args["subagent_id"]})
                self.reply(identifier, True)
            elif method == "extensions":
                self.reply(identifier, self.extensions_view())
            elif method == "extensions_folder":
                folder = extensions.folder_of(self.settings.directory)
                folder.mkdir(parents=True, exist_ok=True)
                self.open_outside(folder)
                self.reply(identifier, True)
            elif method == "extension_example":
                extensions.install_example(self.settings.directory, str(args.get("name", "")))
                self.reply(identifier, self.extensions_view())
            elif method == "extension_docs":
                self.reply(identifier, extensions.docs(self.settings.values.get("language", "en")))
            elif method == "context_breakdown":
                # Counted by the chat's engine; the answer arrives as the chat's context_breakdown.
                process = self.processes.get(args["id"])
                if process is None or not process.ready:
                    raise ValueError("The chat's engine is not running; send a message to start it")
                process.write({"type": "context_breakdown", "exact": bool(args.get("exact"))})
                self.reply(identifier, True)
            elif method == "subagent_stop_tool":
                # Only the tool the subagent runs now; the subagent hears why and goes on.
                process = self.processes.get(args["id"])
                if process:
                    process.write({"type": "subagent_stop_tool", "id": str(args["subagent_id"]),
                                   "reason": str(args.get("reason") or "")[:2000]})
                self.reply(identifier, True)
            elif method == "subagent_answer_now":
                # Not a cancellation: the subagent stops calling tools and writes its report now.
                process = self.processes.get(args["id"])
                if process:
                    process.write({"type": "subagent_answer_now", "id": str(args["subagent_id"])})
                self.reply(identifier, True)
            elif method == "subagent_send":
                self.reply(identifier, self.subagent_send(args))
            elif method == "subagent_take":
                self.subagent_take(identifier, args)
                return
            elif method in {"research_sources", "research_export"}:
                # The Sources tab of a chat that researched: what it read, noted and asked.
                session = self.session(args["id"])
                if method == "research_sources":
                    self.background(identifier, lambda: self.research_sources(session))
                else:
                    self.reply(identifier, self.research_export(session))
            elif method == "media_open":
                # A picture, a GIF, a video or a sound an answer shows by its path or address.
                session = self.session(args["id"])
                self.background(identifier, lambda: self.media_open(session, args))
            elif method in {"tool_output", "tool_media", "session_diff", "session_changes", "browser"}:
                session = self.session(args["id"])
                runtime = self.settings.directory / "runtime" / session["id"]
                if method == "tool_output":
                    cover = self.lock_desk.secret_desk.cover
                    self.background(identifier, lambda: cover.page(session, Outputs(runtime), args["output_id"], args.get("offset", 0), args.get("limit", 24000), str(args.get("path") or "")))
                elif method == "tool_media":
                    self.background(identifier, lambda: Outputs(runtime).media(args["media_id"]))
                elif method == "session_diff":
                    self.background(identifier, lambda: self.file_desk.of_chat(session, runtime, args["path"]))
                elif method == "session_changes":
                    self.background(identifier, lambda: ChangeTracker(session["project"], runtime).summary(), lambda changes: self.whose(session, changes))
                else:
                    def browser_updated(value):
                        connected = bool(value.get("connected"))
                        if self.sessions.get(session["id"]) is session and session.get("browser_connected") != connected:
                            session["browser_connected"] = connected
                            self.mark(session)
                    self.background(identifier, lambda: relay_request(runtime, args.get("action", "frame"), args.get("args", {})), browser_updated)
            elif method == "browser_start":
                if not self.settings.values.get("use_mcp") or not self.settings.values.get("mcp_enabled"):
                    raise ValueError("Enable MCP and select browser in Settings")
                session = self.session(args["id"]) if args.get("id") else None
                if first := self.branch_first(args):
                    self.background(identifier, first, lambda made: self.start_browser(args, None, made))
                else:
                    self.reply(identifier, self.start_browser(args, session))
            elif method == "shown":
                if args.get("action") == "bring":  # another person's action, from a file
                    row = self.shown.bring()
                    self.reply(identifier, {**self.shown.listing(), "brought": row["id"] if row else ""})
                elif args.get("action") == "command":
                    self.reply(identifier, self.shown.command(args.get("text"), str(args.get("chat") or "")))
                else:
                    self.shown.request(identifier, args)
            elif method == "answer":
                session = self.session(args["id"])
                question = session.get("question")
                if not question or question["id"] != args["question_id"]:
                    raise ValueError("This question is no longer active")
                process = self.processes.get(args["id"])
                if process is None:
                    raise ValueError("This question is no longer active")
                if args.get("value") == "t":
                    if not question.get("devices"):
                        raise ValueError("This card has no such answer")
                    self.devices.trust_shown(question["devices"])
                    args = {**args, "value": "y"}
                taken = self.shown.answered(question["id"], args.get("value"), args.get("points"))
                if taken is False:
                    raise ValueError(self.settings.text("shownPickButton"))
                if taken is None:
                    process.write({"type": "answer", "id": question["id"], "value": self.shown_places(session, args) or args.get("value")})
                    if args.get("value") == "a" and question.get("kind") == "tool_confirm" and (question.get("call") or {}).get("name") in COMMANDS:
                        process.any_commands = True
                self.reply(identifier, True)
            elif method == "chat_mode":
                session = self.session(args["id"])
                session["mode"] = {**(session.get("mode") or {}), **self.chat_mode(args.get("mode"))}
                self.mark(session, True)
                self.reply(identifier, session["mode"])
            elif method == "permission":
                session = self.session(args["id"])
                if args.get("mode") not in {"default", "plan", "acceptEdits", "bypassPermissions"}:
                    raise ValueError("Invalid permission mode")
                session["options"]["permission_mode"] = args["mode"]
                process = self.processes.get(session["id"])
                if process:
                    process.write({"type": "permission", "mode": args["mode"]})
                if session["id"] in self.process_options:
                    self.process_options[session["id"]]["permission_mode"] = args["mode"]
                self.mark(session, True)
                self.reply(identifier, True)
            elif method in {"worktree_merge", "worktree_remove"}:
                self.worktree_action(identifier, method, args)
                return
            elif method == "session_action":
                session = self.session(args["id"])
                action = args["action"]
                if action == "rename":
                    if "title" in args:
                        chat_titles.rename(session, str(args["title"]).strip()[:180])
                    if "description" in args:
                        session["description"] = str(args["description"])[:3000]
                elif action == "delete":
                    self.require_idle(session)
                    if session.get("background_running"):
                        raise ValueError("Stop this chat's background commands first")
                    self.store.save(session)  # the newest state goes to the trash, not the last flushed one
                    self.trash_session(session)
                    self.reply(identifier, self.summaries())
                    return
                elif action in {"pinned", "archived"}:
                    session[action] = bool(args["value"])
                elif action == "move":
                    target = str(args.get("workspace", ""))
                    if target and not any(row["id"] == target for row in self.settings.values["workspaces"]):
                        raise ValueError("Unknown workspace")
                    session["workspace_id"] = target
                else:
                    raise ValueError("Unknown session action")
                self.mark(session, True)
                self.reply(identifier, self.summaries())
            elif method == "steering_take":
                self.take_steering(identifier, args)
                return
            elif method == "steering_now":
                # A message waiting for the agent's step to end goes in now (its reasoning is cut).
                process = self.processes.get(str(args.get("id") or ""))
                if process is None:
                    raise ValueError("No active engine process")
                process.write({"type": "inject_now", "id": str(args.get("message_id") or "")})
                self.reply(identifier, True)
            elif method == "turn_revert":
                result = self.revert_turn(args)
                session = self.session(args["id"])
                runtime = self.settings.directory / "runtime" / session["id"]

                def counted(changes):
                    # The revert stopped the engine, which counts the changes otherwise: the
                    # "Files changed" card and the Changes panel count the files as they are now.
                    apply_event(session, {"type": "file_changes", "payload": self.whose(session, changes)})
                    self.mark(session, True)
                    self.layers.opened(session)
                    return result
                self.background(identifier, lambda: ChangeTracker(session["project"], runtime).summary(True), counted)
            elif method == "turn_diff":
                session = self.session(args["id"])
                message = next((row for row in session["messages"] if row["id"] == args.get("message_id")), {})
                write = next((row for row in turns.files_of(message) if row["path"] == args.get("path")), None)
                if write is None:
                    raise ValueError("This turn did not change that file")
                self.background(identifier, lambda: self.file_desk.of_turn(session, write))
            elif method == "deny_always":
                self.reply(identifier, self.deny_always(args))
            elif method == "allow_here":
                self.reply(identifier, self.allow_here(args))
            elif method == "allow_lasting":
                self.reply(identifier, self.allow_lasting(args))
            elif method == "chat_permits":
                self.reply(identifier, self.chat_permits(args))
            elif method == "make_shortcut":
                self.reply(identifier, {"paths": self.make_shortcut()})
            elif method == "terminal_command":
                self.background(identifier, lambda: self.terminal_command(args.get("what")))
            elif method == "open_svg":
                path, _ = QFileDialog.getOpenFileName(self.dialog_parent(), "SVG", str(Path.home()), "SVG (*.svg)")
                if not path:
                    self.reply(identifier, None)
                elif Path(path).stat().st_size > icon_files.LIMIT:
                    raise ValueError("The SVG is larger than 64 KB")
                else:
                    self.reply(identifier, icon_files.clean_svg(Path(path).read_text(encoding="utf-8-sig", errors="replace")))
            elif method == "bookmark":
                self.reply(identifier, self.set_bookmark(args))
            elif method == "bookmarks":
                project = self.notes.home(self.sessions.get(str(args.get("chat") or ""))) if args.get("project") else ""
                self.reply(identifier, self.bookmarks(str(args.get("id") or ""), project))
            elif method == "notes":
                self.reply(identifier, self.notes.do(args))
            elif method == "pin_message":
                self.reply(identifier, self.set_pin(args))
            elif method == "command_expand":
                self.reply(identifier, self.command_expand(args))
            elif method == "schedules_state":
                self.reply(identifier, self.schedules_view())
            elif method == "own_key":  # the page runs the rest by itself (frontend/own_keys.js)
                row = next((row for row in self.settings.values["own_shortcuts"] if row["id"] == args.get("id")), {})
                self.reply(identifier, self.open_own(row.get("action"), row.get("value") or ""))
            elif method == "schedule_run":
                row = next((row for row in self.settings.values.get("schedules") or [] if row["id"] == args.get("id")), None)
                if row is None:
                    raise ValueError("Save this task first")
                self.start_schedule(row, manual=True)
                self.reply(identifier, self.schedules_view())
            elif method == "session_bulk":
                self.reply(identifier, self.bulk_action(args))
            elif method == "fork_session":
                self.reply(identifier, self.fork_session(args))
            elif method == "save_settings":
                keys = {"mcp_overrides", "workspaces", "active_workspace", "default_project", "new_address"}
                how = args.get("new_address") if args.get("new_address") in {"new", "change"} else "match"
                self.reply(identifier, self.update_configuration({k: v for k, v in args.items() if k not in keys}, how))
            elif method == "terminal":  # a console's environment, for the engines of the chats it writes in. It is kept in no file and told to nobody
                if self.viewer.draws_page:
                    raise ValueError("Only a terminal has one")
                self.viewer.terminal = self.terminals.take(args.get("values"))
                self.reply(identifier, True)
            elif method == "use_temporary":
                # No project: the next chat gets a temporary folder of its own when it starts.
                if not self.viewer.draws_page:
                    self.viewer.folder = ""
                    self.reply(identifier, {"folder": ""})
                else:
                    self.reply(identifier, self.update_configuration({"default_project": "", "active_workspace": ""}))
            elif method == "folder_there":
                self.folder_there(identifier, args)
            elif method == "folder_moved":
                self.folder_moved(identifier, args)
            elif method == "use_folder":
                project = str(Path(args["folder"]).resolve(strict=True))
                if not self.viewer.draws_page:
                    self.reply(identifier, {"folder": self.own_folder(project)})
                else:
                    space = self.workspace_of(project=project)
                    self.reply(identifier, self.update_configuration({"default_project": project,
                                                                      "active_workspace": space["id"] if space else ""}))
            elif method == "choose_project":
                path = QFileDialog.getExistingDirectory(self.dialog_parent(), args.get("title", "Project folder"), self.new_folder() or str(Path.home()))
                if path and (self.viewer.folder is not None or not self.viewer.draws_page):
                    self.own_folder(path)
                elif path:
                    self.follow(path)
                    space = self.workspace_of(project=path)
                    self.settings.save({"default_project": path, "active_workspace": space["id"] if space else ""})
                self.reply(identifier, path or None)
            elif method == "servers_state":
                self.background(identifier, lambda: self.servers_view(True))
            elif method == "server_save":
                self.reply(identifier, self.server_save(args))
            elif method == "server_delete":
                gone = str(args.get("id") or "")
                self.settings.values["model_servers"] = [row for row in self.settings.values["model_servers"] if row["id"] != gone]
                self.settings.keep()
                self.reply(identifier, self.servers_view(False))
                self.background(None, lambda: self.servers.stop(gone))  # its own stop command may take half a minute
            elif method == "server_start":
                self.servers.start(self.server_profile(args))
                self.reply(identifier, self.servers_view(False))
            elif method == "server_stop":
                profile = self.server_profile(args)
                self.background(identifier, lambda: self.servers.stop(profile["id"]) and self.servers_view(False))
            elif method == "server_log":
                self.reply(identifier, {"text": self.servers.log(self.server_profile(args)["id"])})
            elif method == "screen":
                if args.get("action") in {"pick", "answer"}:
                    self.for_the_screen(self.settings.text("screenShot"))
                self.screen.request(identifier, args)
            elif method == "own_model":
                self.own_model.request(identifier, args)
            elif method == "own_model_file":
                # A model's file, an engine's program or a folder, picked in the system's own dialog.
                kind, title = str(args.get("kind") or "model"), str(args.get("title") or "")
                path = QFileDialog.getExistingDirectory(self.dialog_parent(), title, str(args.get("folder") or "")) if kind == "folder" else \
                    QFileDialog.getOpenFileName(self.dialog_parent(), title, "", "GGUF (*.gguf)" if kind == "model" else "All files (*)")[0]
                self.reply(identifier, path or None)
            elif method == "server_use":
                self.reply(identifier, self.server_use(args))
            elif method == "power":
                if args and self.viewer is not self.page:
                    raise ValueError("Only at the computer itself")
                self.reply(identifier, self.power.action(args))
            elif method == "server_wait":
                self.reply(identifier, self.server_wait.action(args))
            elif method == "server_on_demand":
                self.server_wait.set_on_demand(self.server_profile(args)["id"], bool(args.get("on")))
                self.reply(identifier, self.servers_view(False))
            elif method == "model_there":
                self.model_there(identifier, args)
            elif method == "server_there":
                from .services import model_servers
                url = self.server_profile(args)["url"]
                self.background(identifier, lambda: model_servers.listens(url))
            elif method == "queue":
                self.reply(identifier, self.queue.action(args))
            elif method == "board":
                from .task_queue import board
                self.reply(identifier, board(self))
            elif method == "check":
                # A project's check before the answer: what it is, kept, run now, or not waited for.
                session = self.session(args["id"]) if args.get("id") else None
                action = args.get("action")
                if action == "save":
                    self.reply(identifier, self.checks.save(args))
                elif action == "run":
                    if session is None or session["status"] != "idle":
                        raise ValueError("Wait for the turn to end first")
                    if not self.checks.begin(session, manual=True):
                        raise ValueError(self.settings.text("checkNothingToRun"))
                    self.reply(identifier, True)
                elif action == "skip":
                    self.checks.skip(str(args.get("id") or ""))
                    self.reply(identifier, True)
                else:
                    self.reply(identifier, self.checks.view(session, str(args.get("folder") or self.new_folder() or "")))
            elif method == "library":
                # A project's library: its documents, files picked in the system's dialog or dropped on the page.
                action = args.get("action")
                if action in {"choose_files", "choose_folder"}:
                    title = self.settings.text("libraryAdd")
                    paths = (QFileDialog.getOpenFileNames(self.dialog_parent(), title, "", "Documents (*.pdf *.docx *.md *.txt *.html *.htm);;All files (*)")[0]
                             if action == "choose_files" else [QFileDialog.getExistingDirectory(self.dialog_parent(), title) or ""])
                    paths = [path for path in paths if path]
                    args = {**args, "action": "add" if paths else "state", "paths": paths}
                if action == "search":
                    # The window's own search field; a search by meaning asks the embeddings address.
                    self.background(identifier, lambda: {"results": self.library.try_search(args)})
                else:
                    self.reply(identifier, self.library.action(args))
            elif method == "watchers":
                self.watchers.request(identifier, args)
            elif method == "memory":
                self.memory.request(identifier, args)
            elif method == "study":
                self.study.request(identifier, args)
            elif method == "phone":
                self.reply(identifier, self.phone.action(args))
            elif method == "devices":
                self.devices.request(identifier, args)
            elif method == "server_file":
                # The program a profile starts, its model or the model's vision part, picked in the
                # system's own dialog.
                kind = str(args.get("kind") or "program")
                title = {"model": "launchModelFile", "vision": "launchVision"}.get(kind, "launchProgram")
                kinds = "All files (*)" if kind == "program" else "GGUF (*.gguf);;All files (*)"
                self.reply(identifier, QFileDialog.getOpenFileName(self.dialog_parent(), self.settings.text(title), "", kinds)[0] or None)
            elif method == "server_vision":
                from .services import model_servers
                self.reply(identifier, model_servers.vision_beside(str(args.get("model") or "")))
            elif method == "server_catalog":
                # What the engine has on this computer: its program (where the profile says, on PATH,
                # where its installer puts it) and its models; the folders the profiles use are looked in too.
                from .services import model_catalog
                folders = [str((row.get("fields") or {}).get("model") or "") for row in self.settings.values.get("model_servers") or []]
                engine, program = str(args.get("engine") or ""), str(args.get("program") or "")
                self.background(identifier, lambda: model_catalog.catalog(engine, program, folders + [str(args.get("model") or "")],
                                                                         bool(args.get("fresh"))))
            elif method == "server_strata":
                # Strata's own name (family and build) for a model it set up, or for model files: asked
                # with its commands that change nothing.
                from .services import model_catalog
                program = model_catalog.strata_program(str(args.get("program") or ""))
                if args.get("id"):
                    self.background(identifier, lambda: model_catalog.strata_pick(program, str(args["id"])))
                else:
                    self.background(identifier, lambda: model_catalog.strata_resolve(program, str(args.get("path") or "")))
            elif method == "choose_engine":
                self.reply(identifier, QFileDialog.getExistingDirectory(self.dialog_parent(), "agent_sim", self.settings.values["engine_path"]) or None)
            elif method == "choose_python":
                self.reply(identifier, QFileDialog.getOpenFileName(self.dialog_parent(), "Python", "", ("Python (python.exe pythonw.exe)" if os.name == "nt" else "Python (python python3 python3.*)") + ";;All files (*)")[0] or None)
            elif method == "attach":
                paths, _ = QFileDialog.getOpenFileNames(self.dialog_parent(), args.get("title", "Attach files"), args.get("project") or str(Path.home()))
                root = Path(args["project"]).resolve()
                results = []
                for raw_path in paths[:8]:
                    path = Path(raw_path).resolve()
                    if not path.is_relative_to(root):
                        raise ValueError("Choose attachments inside the selected project")
                    relative = path.relative_to(root).as_posix()
                    results.append({"path": relative, "size": path.stat().st_size})
                self.reply(identifier, results)
            elif method == "paths_exist":
                # Inline code in an answer that names a file is a link only when the file is there.
                project = self.session(args["id"])["project"]
                paths = [str(path)[:300] for path in (args.get("paths") or [])[:200]]
                self.background(identifier, lambda: workspace.existing(project, paths))
            elif method in {"files", "find_files", "read_file", "diff", "git_status"}:
                project = self.session(args["id"])["project"] if args.get("id") else args["project"]
                if not args.get("id") and str(Path(project).resolve()) != str(Path(self.new_folder()).resolve()):
                    raise ValueError("Choose this project using the folder selector first")
                # Settings -> Locks: a closed file or folder is marked in the list.
                functions = {"files": lambda path: self.lock_desk.mark_files(project, workspace.list_directory(project, path, max(1, min(50_000, int(args.get("rows") or workspace.MAX_ROWS))))),
                             "find_files": lambda _path: self.file_desk.find(project, args.get("words", "")),
                             "read_file": lambda path: self.file_desk.read(project, path), "diff": lambda path: self.file_desk.of_git(project, path),
                             "git_status": lambda _path: workspace.git_status(project)}

                def asked():
                    if not Path(project).is_dir():
                        raise Wrong("Choose an existing project folder first", "folderGone", path=project)
                    return functions[method](args.get("path", ""))
                self.background(identifier, asked)
            elif method == "models":
                # This task receives the credential only in Python, never through the WebChannel.
                row = connections.find(self.settings.values, args.get("connection"))
                options = connections.options(row) if row else dict(self.settings.values)
                key = self.main_key(options.get("ollama_host"))
                self.background(identifier, lambda: workspace.discover_models(options, key))
            # The first-run setup: known servers, the local ones that answer, a server checked
            # with the key typed for it (which goes no further than Python), the choices saved.
            elif method == "setup_presets":
                self.reply(identifier, {"presets": providers.PRESETS, "has_api_key": self.settings.public().get("has_api_key"),
                                        "host": self.settings.values.get("ollama_host", ""),
                                        "network": self.setup_server("network"), "browser": self.setup_server("browser")})
            elif method == "openrouter_endpoints":
                # Who serves the model on OpenRouter. The saved key goes along only when the saved
                # address is OpenRouter's (with it OpenRouter adds each company's speed).
                profile = args.get("profile") if isinstance(args.get("profile"), dict) else None
                if profile:
                    # One of the Other models: its own address, key and model, as in external_test.
                    host = str(profile.get("host") or "")
                    stored = next((row for row in self.settings.values["external_agents"]
                                   if row.get("id") == profile.get("id")), {})
                    key = str(profile.get("api_key") or "").strip() or (external_models.keys(
                        self.settings.values["external_agents"]).get(str(profile.get("id")), "")
                        if providers.same_origin(host, stored.get("host")) else "")
                    key = key if providers.same_origin(host, providers.OPENROUTER) else ""
                    model = str(args.get("model") or profile.get("model") or "")
                else:
                    key = self.settings.key_for(providers.OPENROUTER)
                    model = str(args.get("model") or self.settings.values.get("model") or "")
                kept = self.price_lists.get((model, bool(key)))
                if kept and not args.get("fresh") and time.time() - kept[0] < PRICE_LIST_AGE:
                    self.reply(identifier, kept[1])
                else:
                    self.background(identifier, lambda: providers.openrouter_endpoints(model, key),
                                    lambda found: self.keep_price_list((model, bool(key)), found))
            elif method == "openrouter_privacy":
                # What the companies of that table do with a request: asked after it, without a key.
                tags = [tag[:120] for tag in args.get("tags") or [] if isinstance(tag, str)][:500]
                self.background(identifier, lambda: openrouter_privacy.rules(str(args.get("model") or "")[:200], tags, bool(args.get("fresh"))))
            elif method == "proxy_save":
                self.reply(identifier, self.proxy_save(args))
            elif method == "proxy_remove":
                self.reply(identifier, self.proxy_remove(args))
            elif method.startswith("secrets_"):
                self.secret_request(identifier, method, args)
            elif method.startswith("locks_"):
                self.lock_request(identifier, method, args)
            elif method == "proxy_switch":
                self.reply(identifier, self.proxy_switch(args))
            elif method == "proxy_check":
                self.background(identifier, lambda: self.proxy_check(args))
            elif method == "setup_detect":
                self.background(identifier, providers.detect_local)
            elif method == "setup_check":
                self.setup_check(identifier, args)
            elif method == "model_check":
                self.model_check(identifier, args)
            elif method == "setup_finish":
                self.reply(identifier, self.finish_setup(args))
            elif method == "settings_export":
                self.reply(identifier, self.export_settings())
            elif method == "settings_import":
                self.reply(identifier, self.import_settings())
            elif method == "settings_import_take":
                self.reply(identifier, self.take_settings(self.settings_file, {str(name) for name in args.get("agreed") or []}))
            elif method == "update_check":
                self.background(identifier, lambda: self.check_update(manual=True), self.update_checked)
            elif method == "update_skip":
                self.reply(identifier, self.update_configuration({"update_skipped": str(args.get("version") or "")[:40]}))
            elif method == "update_install":
                self.install_update(identifier)
            elif method == "diagnostics":
                process = self.processes.get(args["id"])
                self.reply(identifier, process.diagnostics if process else self.last_diagnostics.get(args["id"], ""))
            elif method == "export":
                self.export_session(identifier, self.session(args["id"]))
            elif method == "trash":
                self.reply(identifier, self.trash_view())
            elif method == "trash_restore":
                session = self.restore_session(str(args["id"]))
                self.reply(identifier, {"session": self.summary(session), "sessions": self.summaries(), **self.trash_view()})
            elif method == "trash_work":
                self.trash_work(identifier, str(args.get("id") or ""))
            elif method == "trash_purge":
                self.gone_for_good(self.store.purge(str(args.get("id") or "")), args.get("work") == "drop", say=True)
                self.reply(identifier, self.trash_view())
            elif method == "backup_chats":
                path = self.backup_path(str(args.get("name", "")))
                present = set(self.sessions) | {row["id"] for row in self.store.trashed()}
                self.background(identifier, lambda: self.backup_missing(path, present))
            elif method == "backup_restore":
                session = self.restore_from_backup(str(args.get("name", "")), str(args.get("id", "")))
                self.reply(identifier, {"session": self.summary(session), "sessions": self.summaries()})
            elif method == "open_backups":
                self.backup_directory.mkdir(parents=True, exist_ok=True)
                self.open_outside(self.backup_directory)
                self.reply(identifier, True)
            elif method == "search":
                query, sessions = str(args.get("query", ""))[:200], list(self.sessions.values())
                raw = args.get("filters") if isinstance(args.get("filters"), dict) else {}
                filters = {"bookmarks": bool(raw.get("bookmarks")), "errors": bool(raw.get("errors")),
                           "since": str(raw.get("since") or "")[:40], "folder": str(raw.get("folder") or "")[:1000]}
                self.background(identifier, lambda: chat_search.search(sessions, query, filters=filters))
            elif method == "background_output":
                self.reply(identifier, self.background_output(self.session(args["id"]), str(args.get("task_id", ""))))
            elif method == "background_stop":
                self.stop_background(self.session(args["id"]), str(args.get("task_id", "")))
                self.reply(identifier, True)
            elif method == "window_focus":
                self.window_focused = focused = bool(args.get("focused"))
                if focused:
                    self.layers.opened(self.sessions.get(self.visible))
                self.reply(identifier, True)
            elif method == "desktop_notify":
                # Settings -> Notifications: shown by the app (its tray), not by the browser.
                shown = self.viewer is self.page and bool(self.notifier and self.notifier(str(args.get("title") or "Workroom Agent"),
                                                                                          str(args.get("body") or ""), str(args.get("id") or "")))
                self.reply(identifier, {"shown": shown})
            elif method == "window_state":
                # Where the interface window is and how large: it opens the same way next time.
                from .web_host import save_window_state
                save_window_state(self.settings.directory, args)
                self.reply(identifier, True)
            elif method == "schemes":
                self.reply(identifier, self.schemes.public())
            elif method == "scheme_save":
                self.reply(identifier, self.schemes.save(args))
            elif method == "scheme_delete":
                self.reply(identifier, self.schemes.delete(str(args.get("id") or "")))
            elif method == "scheme_run":
                self.reply(identifier, self.schemes.start(str(args.get("id") or ""), str(args.get("task") or "")))
            elif method == "scheme_stop":
                self.reply(identifier, self.schemes.stop(str(args.get("run") or "")))
            elif method == "webhooks":
                self.reply(identifier, self.webhooks.public())
            elif method == "webhooks_configure":
                self.reply(identifier, self.webhooks.configure(args))
            elif method == "webhook_save":
                self.reply(identifier, self.webhooks.save(args))
            elif method == "webhook_delete":
                self.reply(identifier, self.webhooks.delete(str(args.get("id") or "")))
            elif method == "channels":
                self.reply(identifier, self.channels.public())
            elif method == "channel_save":
                self.reply(identifier, self.channels.save(args))
            elif method == "channel_delete":
                self.reply(identifier, self.channels.delete(str(args.get("id") or "")))
            elif method == "channel_test":
                self.background(identifier, self.channels.test(str(args.get("id") or "")))
            elif method == "channel_folder":
                folder = self.channels.folder()
                folder.mkdir(parents=True, exist_ok=True)
                self.open_outside(folder)
                self.reply(identifier, True)
            elif method == "channel_docs":
                self.reply(identifier, channel_docs())
            elif method == "notify_test":
                token = str(args.get("token") or "").strip() or self.settings.telegram_token()
                chat = str(args.get("chat_id") or "").strip() or self.settings.values.get("telegram_chat_id", "")
                text = self.settings.text("notifyTestMessage")
                self.background(identifier, lambda: notifications.send(token, chat, text))
            elif method == "telegram_find":
                token = str(args.get("token") or "").strip() or self.settings.telegram_token()
                self.background(identifier, lambda: notifications.private_chats(token))
            elif method == "cli_sessions":
                imported = {s["source"]["id"]: s["id"] for s in self.sessions.values() if s.get("source", {}).get("kind") == "cli"}
                engine = self.settings.values["engine_path"]
                self.background(identifier, lambda: [{**row, "imported": imported.get(row["id"], "")}
                                                     for row in cli_import.list_sessions(engine)])
            elif method == "import_cli":
                self.import_cli(identifier, str(args["session"]))
            elif method == "import":
                self.import_file(identifier)
            elif method == "reveal_project":
                project = self.session(args["id"])["project"] if args.get("id") else self.new_folder()
                if project:
                    self.open_outside(project)
                self.reply(identifier, True)
            elif method == "reveal_path":
                # A file an answer names, shown selected in the system's file manager: one of the
                # chat's project only (workspace.inside refuses any other).
                target = workspace.inside(self.session(args["id"])["project"], str(args.get("path") or ""))
                if not target.is_file():
                    raise ValueError("No such file in the project")
                self.reveal(target)
                self.reply(identifier, True)
            elif method == "open_data":
                self.open_outside(self.settings.directory)
                self.reply(identifier, True)
            elif method == "copy":
                QGuiApplication.clipboard().setText(str(args.get("text", "")))
                self.reply(identifier, True)
            elif method == "copy_image":
                # A PNG the page drew (the theme preview with its key labels), into the clipboard.
                data = base64.b64decode(str(args.get("data", "")), validate=True)
                if data[:4] != bytes([0x89, 0x50, 0x4E, 0x47]) or len(data) > 20_000_000:
                    raise ValueError("Not a PNG picture")
                image = QImage.fromData(data, "PNG")
                if image.isNull():
                    raise ValueError("The picture could not be read")
                QGuiApplication.clipboard().setImage(image)
                self.reply(identifier, True)
            elif method == "theme_check":
                # The same check as saving: an imported theme is refused here, with the reason.
                theme, warnings = themes.check_theme(args.get("theme"))
                self.reply(identifier, {"theme": theme, "warnings": warnings})
            elif method == "save_text_file":
                # A file the user names in a save dialog: theme JSON or the theme documentation.
                kinds = {"md": "Markdown (*.md)", "json": "JSON (*.json)"}
                kind = args.get("kind") if args.get("kind") in kinds else "json"
                name = Path(str(args.get("name") or "file." + kind)).name
                path, _ = QFileDialog.getSaveFileName(self.dialog_parent(), name, str(Path.home() / name), kinds[kind])
                if path:
                    Path(path).write_text(str(args.get("text", ""))[:2000000], encoding="utf-8")
                self.reply(identifier, bool(path))
            elif method == "open_text_file":
                path, _ = QFileDialog.getOpenFileName(self.dialog_parent(), "JSON", str(Path.home()), "JSON (*.json);;All files (*)")
                if not path:
                    self.reply(identifier, None)
                elif Path(path).stat().st_size > 500000:
                    raise ValueError("The file is too large for a theme")
                else:
                    self.reply(identifier, Path(path).read_text(encoding="utf-8-sig"))
            elif method == "paste":
                self.reply(identifier, QGuiApplication.clipboard().text())
            elif method == "open_url":
                url = QUrl(str(args.get("url", "")))
                if url.scheme() not in {"http", "https"}:
                    raise ValueError("Only web links can be opened")
                self.open_outside(url)
                self.reply(identifier, True)
            elif method in self.program_page.METHODS:
                self.program_page.request(identifier, method, args)
            elif method in self.finding_page.METHODS:
                self.finding_page.request(identifier, method, args)
            elif method == "active_sessions":
                self.reply(identifier, sum(s["status"] in {"running", "starting", "waiting"} for s in self.sessions.values()))
            else:
                raise ValueError("Unknown Desktop method")
        except WorkRunning as question:
            self.reply(identifier, question.question)
        except Exception as exc:
            if kept_base.damaged(exc) and not kept_base.whole(self.store.path):
                self.store.suspect()  # and the words for it tell to start the app again
            self.reply(identifier, error=said(exc))

    def chat_mode(self, mode):
        """A chat's own choice in the Mode menu, checked: what is not one is refused."""
        if not isinstance(mode, dict) or not mode or not set(mode) <= set(CHAT_MODE):
            raise ValueError("Invalid chat mode")
        for key, value in mode.items():
            if not isinstance(value, CHAT_MODE[key]) or (CHAT_MODE[key] is str and len(value) > 80):
                raise ValueError(f"Invalid {key}")
        own = {row.get("id") for row in self.settings.values.get("research_profiles") or [] if isinstance(row, dict)}
        if "research_profile" in mode and mode["research_profile"] not in research.PROFILE_IDS | own:
            raise ValueError("Unknown research profile")
        return dict(mode)

    def chosen_options(self, session, args):
        """What an engine is started with, before the chat's own place is added (place_options): the
        settings, what the message or the chat chose, and a scheme's block's own."""
        current = self.worker_options()
        current["configuration_revision"] = self.configuration_revision
        # A message the app sends by itself (a background command's end, a retry, a goal's next step,
        # a check's fix, a phone's or a schedule's message) names no mode or model: the chat keeps its
        # own, never the app-wide ones, which could be laxer than what the user chose for this chat.
        chosen = (session or {}).get("options") or {}
        # The connection: a scheme's block has the one its model was named with, a chat the one the user picked in it, a
        # message of the app's (a webhook's, a task's) the one that goes with its model; every other the one in use.
        values, picked = self.settings.values, (session or {}).get("picked") or {}
        wanted = ((session or {}).get("overrides") or {}).get("connection") or args.get("connection") or picked.get("connection")
        row = connections.find(values, wanted) or connections.active(values)
        gone = bool(wanted) and (row is None or row["id"] != wanted)  # deleted since: the model named with it is not this one's
        if row is not None:
            current.update({} if row["id"] == values["connection"] else connections.options(row), connection=row["id"], connection_key=connections.key_tag(row))
        # The chat's own planning and deep research; a chat not made yet brings what was chosen for it.
        own = {**((session or {}).get("mode") or {}), **(self.chat_mode(args["mode"]) if args.get("mode") else {})}
        current.update({key: value for key, value in own.items() if key not in PAGE_ONLY})
        if args.get("model") and not gone:
            current["model"] = str(args["model"])
        elif picked.get("model") and row is not None and picked.get("connection") == row["id"]:
            current["model"] = picked["model"]
        else:
            current["model"] = kept_model(chosen, current.get("ollama_host"), current.get("connection")) or current.get("model") or ""
        if args.get("permission_mode") in {"default", "plan", "acceptEdits", "bypassPermissions"}:
            current["permission_mode"] = args["permission_mode"]
        elif chosen.get("permission_mode") in {"default", "plan", "acceptEdits", "bypassPermissions"}:
            current["permission_mode"] = chosen["permission_mode"]
        # A scheme's block keeps its own tools, MCP and subagents, whoever writes to its chat.
        for key, value in ((session or {}).get("overrides") or {}).items():
            if key in OVERRIDABLE and key != "connection":
                # Its generation parameters go over the app's, one by one.
                current[key] = {**(current.get("sampling") or {}), **value} if key == "sampling" else value
        current.update(self.screen.limits(session))
        if not current.get("model_profile") and current.get("model") != (row["values"] if row else values).get("model"):
            # The companies on OpenRouter were chosen among those that serve the model in Settings; that
            # only those are asked who keep nothing (openrouter_zdr) is said of any model.
            current.update(openrouter_order=[], openrouter_fallbacks=True)
        if terminal := self.terminal_of(session, args):
            current["terminal"] = terminal
        return current

    def options_now(self, session) -> dict:
        """What a message of this chat would be sent with now."""
        current = self.chosen_options(session, {})
        self.place_options(current, session)
        return current

    def place_options(self, current, session):
        current["workspace_folders"] = self.extra_folders(session)
        roots = [folder for folder in self.rule_roots(session) if folder != session["project"]]
        if roots:
            current["rule_roots"] = roots
        current.update(self.chat_rules(session))
        current.update(self.own_servers.mark())
        # A chat's tools do not change under it (services/store.py, BEGAN): what is switched on in Settings when it begins
        # is what it has. One from before has its tools of then, and none of those that came since.
        began = session.setdefault("began", BEGAN)
        for tools, there in (("own_model_tools", bool(self.settings.values.get("own_model_tools"))),  # Settings -> Model servers
                             ("watch_tools", bool(self.settings.values.get("watchers"))),
                             ("memory_terms", True),  # the terms of its notes (engine/memory_use.py)
                             ("talk_tool", began >= 2),  # writes to other chats (chat_talk.py), since the version after 0.10.1
                             ("shown_tool", self.shown.enabled() and bool(self.shown.rows))):  # the actions shown once, when there are any
            if tools not in session:
                session[tools] = bool(began) and there
        current.update(chat_began=began, chat_model_tools=session["own_model_tools"], chat_watch_tools=session["watch_tools"],
                       memory_terms=session["memory_terms"], chat_shown_tool=session["shown_tool"], chat_talk_tool=session["talk_tool"])
        # The library's tools came then with an empty library too.
        current["library_tools"] = not began and bool(self.settings.values.get("library_before"))
        # The main model server did not answer: this chat goes on with the fallback model for now.
        profile = self.fallback_profile() if session["id"] in self.fallback_chats else None
        if profile and (session.get("locks_read") or self.lock_desk.closed(session)) and not self.lock_desk.own(external_models.as_chat_model(profile)):
            profile = None  # a closed project, or a chat that read closed files: no cloud model takes over
        if profile:
            kept_nowhere = current.get("openrouter_zdr")
            current.update(external_models.as_chat_model(profile), fallback_profile=profile["id"])
            # The chat's own rule for the companies on OpenRouter is not lifted by a server that fell away.
            current["openrouter_zdr"] = bool(kept_nowhere or current["openrouter_zdr"])
        # Settings -> Research: the project's library, by its documents' names (None: no library), for the model that answers.
        current["library"] = self.library.listed(session, current)
        # The agent is told it works in a throwaway folder, not in a user's project.
        current["temporary_project"] = bool(session.get("temporary"))
        return self.lock_desk.place(self.program_hub.place(current, session), session)

    def step_aside(self) -> bool:
        """A console of another version asks the app to make room for its own. One that has a window or a tray icon, other consoles or something at
        work stays: what goes on there would be lost, or somebody would wonder where it went."""
        if self.has_window() or self.at_work() or self.door is None or len(self.door.lines) > 1:
            return False

        def leave():
            self.door.close("moved")
            self.quit_app()
        QTimer.singleShot(0, leave)
        return True

    def chat_glance(self, args) -> dict:
        """What stands last in a chat, for a list of chats (console/chat_list.py): it is not opened by that, and stays as new as it was."""
        session = self.session(args["id"])
        blocks = [self.viewer.page_view.whole(session, block) for block in task_queue.last_answer(session).get("blocks") or [] if block.get("type") in {"content", "error"}]
        asked = next((row for row in reversed(session["messages"]) if row["role"] in {"user", "steering"} and not row.get("automatic")), {})
        said = [str(block.get("text") or "") for block in blocks if block["type"] == "content" and str(block.get("text") or "").strip()]
        return {"id": session["id"], "project": session["project"], "question": session.get("question"), "answer": said[-1][:2000] if said else "",
                "error": str(blocks[-1].get("text") or "")[:400] if blocks and blocks[-1]["type"] == "error" else "", "asked": str(asked.get("text") or "")[:600]}

    def model_place(self, args) -> dict:
        """Whether the model the next message goes to is the user's own, by the locks' rule: for the page to say it."""
        session = self.session(args["id"]) if args.get("id") else None
        profile = self.fallback_profile() if session and session["id"] in self.fallback_chats else None
        options = external_models.as_chat_model(profile) if profile else self.chosen_options(session, {key: args.get(key) for key in ("model", "connection")})
        if session and session["status"] in {"running", "starting", "waiting"}:
            options = self.process_options.get(session["id"]) or options  # what is written meanwhile is read by the model that answers
        return {"own": self.lock_desk.own(options)}

    def hearer(self, session, current, args) -> tuple[dict, bool]:
        """(the options of the engine a message really goes to, whether that one is kept though others were chosen).
        The engine that answers now takes what is written meanwhile, whatever model was picked since; one whose
        subagents still work goes on as it is; and a server that does not answer has the fallback model in its place."""
        if session is None:
            return current, False
        engine = self.process_options.get(session["id"]) or {}
        if session["status"] in {"running", "starting", "waiting"}:
            return engine or current, False
        wanted = self.place_options(dict(current), session)
        if args.get("background") != "stop" and self.needs_restart({**engine, "permission_mode": current.get("permission_mode")}, wanted) \
                and self.end_work(session, args, engine):
            return {**engine, "permission_mode": current.get("permission_mode")}, True
        return wanted, False

    def engine_options(self, session, args):
        """The options the next message would start this chat's engine with (sim_gui/ready_engines.py)."""
        return self.place_options(self.chosen_options(session, args), session)

    def open_browser(self, session, args=None):
        """The chat's engine with its browser: started for it alone when the chat is not at work. It is started as the
        next message would start it (args: what the page has chosen for that one), or the message would replace it and
        close what was opened in the browser."""
        session["browser_connected"] = True
        if session["id"] in self.processes and self.process_options.get(session["id"], {}).get("configuration_revision") != self.configuration_revision:
            self.require_idle(session)
            self.replace_process(session["id"])
        if session["id"] not in self.processes:
            options = self.engine_options(session, args or {})
            session["engine_only"] = True
            session["status"] = "starting"
            self.start_process(session, options)
        self.mark(session, True)

    def chat_folder(self, session, draft=None) -> tuple[str, bool]:
        """Where the chat works, and whether that is an empty folder of its own in Temp: a new chat gets one when no project is
        chosen. draft: the engine that waits for this chat has made it already."""
        if session is None and (chosen := self.new_folder()):
            return chosen, False
        folder = session["project"] if session else draft["session"]["project"] if draft else self.next_folder()
        temporary = session is None or bool(session.get("temporary"))
        if temporary:
            Path(folder).mkdir(parents=True, exist_ok=True)  # the system may have cleared Temp since
        return folder, temporary

    def start_browser(self, args, session, made=None) -> dict:
        """The browser of a chat; before the chat's first message, of one that begins with it (made: begin_chat)."""
        project, temporary = (made["project"], False) if made else self.chat_folder(session)
        if not Path(project).is_dir():
            raise ValueError("Choose a project folder first")
        if not session:
            session = self.begin_chat(args, project, temporary, made=made)
            if self.viewer is self.page:
                self.terminal_host.adopt(DRAFT + ("" if temporary else self.new_folder()), session["id"])
            # Until the first message says what the chat is about (services/chat_titles.py).
            session.update(title=f"{self.settings.text('browser')} · {self.settings.text('temporaryFolder') if temporary else Path(project).name}", title_by="words")
            if args.get("connection"):  # chosen on the new chat's page, as its first message would have it
                session["picked"] = {"connection": args["connection"], "model": str(args.get("model") or "")}
            if not made or self.visible == made["seen"]:
                self.visible = session["id"]  # the page opens it
        self.open_browser(session, args)
        return session

    def begin_chat(self, args, project, temporary, draft=None, made=None) -> dict:
        """A new chat in this folder, as its page has it chosen (args): for its first message, or for the browser before it.
        made: with its branch, which was made ahead (branch_first)."""
        if not temporary:
            self.follow(project)
        space = made["workspace"] if made else "" if temporary else self.new_space()
        mode = self.settings.values.get("worktree_mode", "off")
        fresh = made["chat"] if made else draft["session"]["id"] if draft else uuid.uuid4().hex  # its engine may wait for it already
        branch = made["branch"] if made else self.make_worktree(project, mode, fresh, space) if mode != "off" and not temporary else None
        session = self.store.create(branch["path"] if branch else project, self.settings.public(), fresh)
        if args.get("mode"):
            session["mode"] = self.chat_mode(args["mode"])
        if branch:
            if left := branch.pop("aside", ""):  # of the chats that shared this branch before
                self.tell(self.settings.text("trashHeld_git").replace("{path}", left).replace("{detail}", "not a git repository"))
            session["worktree"] = branch
        session["workspace_id"] = space
        if temporary:
            session["temporary"] = True
            self.folder_ahead = ""  # taken: the next one gets its own
        if (run := args.get("run")) and self.viewer is not self.page:  # one task of a terminal's, with what it may do unasked
            session["permits"] = [one for one in (str(one).strip()[:300] for one in (run.get("allow") or [])[:100]) if one]
        self.sessions[session["id"]] = session
        return session

    def sent_message(self, args, made=None) -> dict:
        """The page's message sent, and the chat as the page gets it in answer. made: the branch of the chat it begins."""
        try:
            session = self.send_message(args, made=made)
        finally:
            if made and made["chat"] not in self.sessions:
                self.drop_branch(made["branch"])
        if args.get("lean") and session["id"] == args.get("id") and session["id"] in self.published and not self.viewer.full():
            # The page has the chat; what is new in it went ahead of this answer.
            session = {**{key: value for key, value in session.items() if key not in STREAM_EXCLUDED},
                       "options": session["options"], "lean": True}
        return session

    def send_message(self, args, again=None, made=None):
        """again: pictures, files and marks of a message sent before, by the chat's copies of them (sent_with). made: begin_chat."""
        text = str(args.get("text", "")).strip()
        if not text or len(text) > 250000:
            raise ValueError("Enter a message shorter than 250,000 characters")
        if self.taken and args.get("id") and (home := answer_checks.home(self.session(args["id"]))) in self.taken:
            self.taken.discard(home)
            self.follow(home)  # the user goes on with the folder that is there now
        # /goal (the app's own command, not the engine's): status and clear need no turn.
        goal = goals.parse(text) if not args.get("automatic") else None
        if goal is not None and goal[0] != "set":
            return self.goal_action({"id": args.get("id") or "", "action": goal[0]})
        # /skill-name task (or /skill use name task): the skill's instructions go with the message,
        # and the turn starts at once; a slash command of the app or the engine keeps its name.
        # /name of the user's own (Settings -> Commands): its text with the places filled goes with the
        # message. It wins over a skill of the same name.
        from sim_gui.services import commands
        own = (commands.invocation(text, self.settings.values["custom_commands"])
               if goal is None and not args.get("automatic") else None)
        skill, call = None, (skills.invocation(text) if goal is None and own is None and not args.get("automatic") else None)
        if call is not None:
            values = self.settings.values
            skill = skills.find_skill(call[0], values["engine_path"], self.settings.directory,
                                      values["skills_install_target"], values.get("skills_custom_path") or "")
            if skill is None and call[2]:
                raise ValueError(f"No skill is named {call[0]}; installed skills are in Settings -> Skills")
        pictures = decode_images(args.get("images") or [])
        dropped = decode_files(args.get("files") or [])
        points = page_points.read(args.get("points"))
        again = again or {"images": [], "files": [], "points": []}
        if not args.get("automatic") and not args.get("scheduled"):
            self.power.user_is_here()
        session = self.session(args["id"]) if args.get("id") else None
        if session is not None:
            if not any(args.get(key) for key in ("automatic", "scheduled", "continuation", "from_card")):
                self.screen.written(session)
            self.settle(session["id"])
            if args.get("lean") and session["id"] in self.ui_dirty:
                self.publish_dirty()  # what the last answer still had to tell: the news below are of the new message alone
        if session is not None:
            self.back_to_project(session)
        draft = self.ready.waiting_draft(self.new_folder()) if session is None and made is None else None
        project, temporary = (made["project"], False) if made else self.chat_folder(session, draft)
        if not Path(project).is_dir():
            if session is not None:
                raise Wrong("Choose an existing project folder first", "folderGone", path=project)
            raise ValueError("Choose an existing project folder first")
        if session is not None:
            self.its_connection({"connection": (session.get("overrides") or {}).get("connection"), "model": args.get("model") or (session.get("options") or {}).get("model") or "?"})
        if args.get("automatic") or args.get("scheduled"):
            self.its_connection(args)
            if gone := (session or {}).get("connection_gone"):
                self.its_connection({"model": gone, "connection": "gone"})
        current = self.chosen_options(session, args)
        if (pictures or again["images"]) and not current.get("vision_enabled"):
            # The model sees pictures through the engine's view_image tool, which needs vision on.
            self.settings.save({"vision_enabled": True})
            current["vision_enabled"] = True
        attachments = []
        # A goal is set by its condition, and the condition is the task the agent starts on.
        prompt = goals.directive(goal[1]) if goal else skills.skill_prompt(skill, call[1]) if skill else text
        if own:
            prompt = commands.prompt(own[0], own[1], text, self.command_context(args, project))
        # Settings -> Locks: a closed file goes to a cloud model only at the user's word, once. One given to a model of
        # their own needs no word, and the chat stays with such models from then on.
        hears, stays = self.hearer(session, current, args)
        locks_sent, locks_given = self.lock_desk.check_message(session, project, hears, args.get("attachments", [])[:8], args.get("locks_agreed")), []
        if self.lock_desk.own(hears):
            locks_sent, locks_given = [], locks_sent
        by_path = []
        for relative in args.get("attachments", [])[:8]:
            self.require_file(Path(project) / str(relative), relative)
            file = workspace.attached(project, str(relative))
            attachments.append({"path": file["path"], "size": file["size"]})
            if file["content"] is None:
                by_path.append(f"- {file['path']} ({file['size']:,} bytes, {file['why']})")
            else:
                prompt += f"\n\n<attached_file path={json.dumps(file['path'])}>\n{file['content']}\n</attached_file>"
        if by_path:
            prompt += ("\n\n<attached_files>\nThe user attached these files of the project to this message. Open them with your file "
                       "tools as needed:\n" + "\n".join(by_path) + "\n</attached_files>")
        if len(prompt) > 700000:
            raise ValueError("Attachments exceed 700,000 characters; attach fewer files")
        staying = None
        if stays:
            current = staying = hears  # the engine at work goes on as it is
        elif session is not None and session["status"] == "idle" and args.get("background") == "stop":
            engine = self.process_options.get(session["id"]) or {}
            if self.needs_restart({**engine, "permission_mode": current.get("permission_mode")}, hears):
                self.end_work(session, args, engine)
        if session is None:
            draft = self.ready.take_draft() if draft else None
            session = self.begin_chat(args, project, temporary, draft, made)
            # Made for this message: taking the message back may take the chat with it.
            self.fresh_sessions.add(session["id"])
            if draft:
                self.take_process(session, draft["options"], draft["process"])
            # A console opened in the new chat before this message is now this chat's own.
            self.terminal_host.adopt(str(args.get("terminal_draft") or ""), session["id"])
        if not args.get("automatic") and not args.get("scheduled") and not args.get("split") and \
                (not made or self.visible == made["seen"]):  # another chat may have been opened while its branch was made
            self.visible = session["id"]
        if args.get("run") and self.viewer is not self.page:
            self.viewer.run, self.viewer.alone = session["id"], bool(args["run"].get("alone"))
        session.pop("connection_gone", None)
        self.settings.connection_works(current.get("connection"))
        if args.get("connection") and args.get("connection") == current.get("connection"):
            session["picked"] = {"connection": current["connection"], "model": current["model"]}  # chosen before the chat was made, or with the model of a webhook or a task
        elif session.get("picked") and args.get("model") and session["picked"].get("connection") == current.get("connection"):
            session["picked"] = {**session["picked"], "model": current["model"]}
        if locks_given:
            self.lock_desk.given(session, locks_given)
        self.place_options(current, session)
        if staying:
            current = staying
        images = []
        sent_with = {"images": [], "files": []}  # where the copies are, should the message be taken back
        # Inside the engine's session folder, which the agent may read without an approval.
        folder = self.settings.directory / "runtime" / session["id"] / "core" / "attachments"

        def own_copy(path):
            """A copy made for a message of this chat, as it is; another chat's (this one is a branch
            of it) is copied here."""
            if Path(path).resolve().is_relative_to(folder.resolve()):
                return Path(path)
            folder.mkdir(parents=True, exist_ok=True)
            return Path(shutil.copy2(path, folder / f"{uuid.uuid4().hex[:8]}-{Path(path).name}"))
        if pictures or again["images"]:
            folder.mkdir(parents=True, exist_ok=True)
            paths = []
            for name, extension, data, thumb in pictures:
                path = folder / f"{uuid.uuid4().hex[:12]}{extension}"
                path.write_bytes(data)
                paths.append(str(path))
                images.append({"name": name, "thumb": thumb, "copy": str(path)})
                sent_with["images"].append({"name": name, "thumb": thumb, "path": str(path)})
            for row in again["images"]:
                paths.append(str(own_copy(row["copy"])))
                images.append({**row, "copy": paths[-1]})
            prompt += ("\n\n<attached_images>\nThe user attached these images to this message. Look at each one "
                       "with the view_image tool before you answer:\n" + "\n".join(f"- {path}" for path in paths)
                       + "\n</attached_images>")
        if dropped or again["files"]:
            # A copy in the chat's engine folder; the user's own file stays where it is.
            folder.mkdir(parents=True, exist_ok=True)
            listed, copies = [], []
            for name, data in dropped:
                path = folder / f"{uuid.uuid4().hex[:8]}-{name}"
                path.write_bytes(data)
                copies.append((name, data, path))
            for row in again["files"]:
                path = own_copy(row["copy"])
                copies.append((row["path"], path.read_bytes(), path))
            for name, data, path in copies:
                attachments.append({"path": name, "size": len(data), "copy": str(path)})
                sent_with["files"].append({"name": name, "size": len(data), "path": str(path)})
                text_body = file_text(data)
                if text_body is not None and len(text_body) <= INLINE_FILE_CHARS and len(prompt) + len(text_body) < 650000:
                    prompt += f"\n\n<attached_file name={json.dumps(name)} saved={json.dumps(str(path))}>\n{text_body}\n</attached_file>"
                else:
                    kind = "text, too long to include" if text_body is not None else "binary"
                    listed.append(f"- {name} ({len(data):,} bytes, {kind}): {path}")
            if listed:
                prompt += ("\n\n<attached_files>\nThe user attached these files to this message; copies are saved at "
                           "these paths. Open them with your file tools as needed:\n" + "\n".join(listed) + "\n</attached_files>")
        points = page_points.store([*points, *again["points"]], folder, own_copy)
        prompt += page_points.block(points, see=bool(current.get("vision_enabled")))
        marked = {"points": points} if points else {}
        if session["status"] in {"running", "starting", "waiting"}:
            process = self.processes.get(session["id"])
            if not process:
                raise ValueError("No active engine process")
            if text.startswith("/") and not skill and not own:
                raise ValueError("Stop the current turn before running a slash command")
            # By default it waits for the agent's current step to end instead of cutting it off; until
            # then the user can take it back.
            wait = bool(args.get("from_chat") or self.settings.values.get("steering_wait", True))
            if not args.get("automatic"):
                self.talk.user_wrote(session)
            message_id = uuid.uuid4().hex
            process.write({"type": "inject", "text": prompt, "wait": wait, "id": message_id, "locks_sent": locks_sent, "locks_given": locks_given,
                           **({"from_chat": args["from_chat"]["title"]} if args.get("from_chat") else {})})
            if wait and (sent_with["images"] or sent_with["files"]):
                self.steering_files[message_id] = sent_with
            session["messages"].append({"id": message_id, "role": "steering", "text": text, "attachments": attachments,
                                        "images": images, **marked, "at": now(), **({"pending": True} if wait else {}),
                                        **({"automatic": True, "advice": args["advice"]} if args.get("advice") else {}),
                                        **({"automatic": True, "chat": args["from_chat"]} if args.get("from_chat") else {})})
            # Keep the running assistant as the final message so stream events append to its blocks.
            if len(session["messages"]) >= 2 and session["messages"][-2]["role"] == "assistant":
                session["messages"][-2], session["messages"][-1] = session["messages"][-1], session["messages"][-2]
            self.mark(session, True)
            return session
        earlier = self.server_wait.earlier(session)
        waits = not args.get("continuation") and self.server_wait.must_wait({**current, "chat": session["id"]}, bool(args.get("automatic") or args.get("scheduled") or self.unattended(session["id"])))
        held = self.hold_sent(session) if args.get("undo") or waits else None
        rewritten = self.drop_retry(session)  # something in the messages before this one changed
        if not args.get("automatic") and not args.get("continuation"):
            self.retries.pop(session["id"], None)
            # The user's word: a project's check under way is not waited for, and its fixes start anew.
            self.checks.forget(session["id"])
            session["check_fixes"] = 0
            session.pop("facts_sent", None)
            self.help.user_wrote(session)
            self.talk.user_wrote(session)
            if (session.get("check") or {}).get("status") == "running":
                session.pop("check", None)
            if goal:
                session["goal"] = goals.new(goal[1])  # replaces the goal there was
            elif (session.get("goal") or {}).get("paused"):
                # The user's word: a goal that waited for it goes on, with its turn limit anew.
                session["goal"].update(paused="", quiet=0, turns=0, unknown=0)
                apply_event(session, {"type": "notice", "payload": {"key": "goalResumed", "detail": session["goal"]["condition"][:300]}})
                rewritten = True
        note = session.pop("pending_note", None)
        if note:
            prompt = note + "\n\n" + prompt
        typed = text.startswith("/") and not goal and not skill and not own  # a command of the engine's
        program_note = "" if typed else self.program_hub.note(session)
        if program_note:
            prompt = program_note + "\n\n" + prompt
        talk_note, heard_from = ("", "") if typed else self.talk.note(session, about=(args.get("from_chat") or {}).get("id") or "")
        heard_from = (args.get("from_chat") or {}).get("title") or heard_from
        if talk_note:
            prompt = talk_note + "\n\n" + prompt
        # Before the words of the message: which requests are off now, and where the lines are of the one that is reworded.
        for words in (args.get("layer_words"), "" if typed else self.layers.note(session)):
            if words:
                prompt = words + "\n\n" + prompt
        prompt = earlier + prompt
        session["options"] = {k: v for k, v in current.items() if k != "mcp_overrides"}
        session["updated"] = now()
        if not session["title"] and not args.get("from_chat"):
            session["title"] = chat_titles.beginning(goal[1] if goal else text if not args.get("continuation") else "")
            if session["title"] and not goal:
                session["title_by"] = "words"
        if not args.get("continuation"):
            session["messages"].append({"id": uuid.uuid4().hex, "role": "user", "text": text, "attachments": attachments, "images": images,
                                        **marked, "at": now(), **({"automatic": True} if args.get("automatic") else {}),
                                        **({"goal": True} if args.get("goal") or goal else {}),
                                        **({"check": True} if args.get("check") else {}),
                                        **({"facts": True} if args.get("facts") else {}),
                                        **({"advice": args["advice"]} if args.get("advice") else {}),
                                        **({"chat": args["from_chat"]} if args.get("from_chat") else {}),
                                        **({"layer": args["layer"]} if args.get("layer") else {}),
                                        **({"skill": skill["name"]} if skill else {}),
                                        **({"command": own[0]["name"]} if own else {}),
                                        **({"scheduled": str(args["scheduled"])[:120]} if args.get("scheduled") else {})})

        def begin(current=current):
            """current: other than now when the message has waited for its server, and the chat was given another one meanwhile."""
            for row in session["messages"]:
                self.steering_files.pop(row["id"], None)
            session["options"] = {k: v for k, v in current.items() if k != "mcp_overrides"}
            # The roles of the orchestrator write for each other: none of them begins the answer.
            name_chat = self.settings.values["chat_titles"] and current.get("mode") != "orchestrator" and chat_titles.wanted(session)
            # Wall-clock start, so the work timer keeps running while tools or approvals hold the model.
            session["stats"].update(elapsed=0, tps=0, out_tok=0, turn_started=time.time())
            session.pop("activity", None)
            session["status"] = "starting"
            self.mark(session, True, full=rewritten or not args.get("lean"))
            process = self.processes.get(session["id"])
            said = draft["events"] if draft else self.ready.message_for(session["id"])
            running = self.process_options.get(session["id"]) if process else None
            if running and running.get("permission_mode") != current.get("permission_mode") and self.same_engine(running, current):
                # Started while the message was typed, before its mode was chosen: told, not started anew.
                process.send({"type": "permission", "mode": current["permission_mode"]})
                running["permission_mode"] = current["permission_mode"]
            if process and self.needs_restart(self.process_options.get(session["id"]), current):
                self.replace_process(session["id"])
                process, said = None, []
            if process is None:
                process = self.start_process(session, current)
            elif process.ready:
                session["status"] = "running"
            self.schemes.turn_started(session["id"])  # a team run waiting for the user goes on
            values = self.settings.values
            if held and not waits:
                self.sent[session["id"]] = held
                QTimer.singleShot(max(0, min(5000, int(args["undo"]))) + UNDO_GRACE, self, lambda: self.settle(session["id"], held["id"]))
            shown = text if not args.get("continuation") else next((row["text"] for row in reversed(session["messages"]) if row["role"] in {"user", "steering"}), text)
            shown = args["from_chat"]["text"] if args.get("from_chat") else shown
            process.send({"type": "command" if typed else "send", "text": prompt,
                          # For the turn's timeline: the words the chat shows (the engine reads more), and since when the user waits.
                          "title": shown[:1000], "asked": session["stats"]["turn_started"],
                          "undo": held["id"] if held and not waits else "",
                          # Whose agent's words are in it: another chat's (chat_talk.py), for the rule of two.
                          **({"from_chat": heard_from} if heard_from else {}),
                          "thinking_stop": {"mode": values.get("thinking_stop_mode", "auto"), "note": values.get("thinking_stop_note", ""),
                                            "close": values.get("thinking_stop_close", "")},
                          "planning": bool(current.get("planning_enabled", True)),
                          "name_chat": name_chat,
                          # None: a turn the app starts itself keeps the system prompt the chat has.
                          "system_prompt": str(args["system_prompt"] or "")[:20000] if "system_prompt" in args else None,
                          "steering_wait": bool(self.settings.values.get("steering_wait", True)),
                          "slots": self.slot_plan(session["id"]),
                          # What the user ran in the chat's console since the agent was last told.
                          "terminal": self.terminal_host.unseen(session["id"]),
                          "brief": self.brief_texts(session, args),
                          # What came to the project's library since the list in the system prompt was made, and what left it.
                          "library": self.library.news(session, current.get("library"), current),
                          # That the project's folder is elsewhere now: the paths said before lead nowhere.
                          "folder_moved": session.pop("folder_moved", None),
                          # Settings -> Generation: foreign scripts in the answer and look-alike letters in calls.
                          "scripts": {"mode": values.get("script_guard", "off"), "scripts": values.get("script_guard_scripts") or [],
                                      "words": str(values.get("script_guard_words") or "").split("\n"),
                                      "way": values.get("script_guard_way", "auto")},
                          # Settings -> Agent: a compaction's summary asked in the chat's own conversation.
                          "compact_cache": bool(values.get("compact_through_cache", False)),
                          # Settings -> Connection: cache marks for Claude and Qwen through OpenRouter.
                          "cache_marks": bool(values.get("prompt_cache_marks", True)),
                          # What a compaction keeps: standing instructions, pinned messages, the archive.
                          "keep": self.compaction_keep(session),
                          # Settings -> Locks -> Secrets: secrets kept from a model on someone else's server.
                          "mask": self.mask_of(session),
                          "guard": {key: self.settings.values.get(key) for key in GUARD_KEYS},
                          "locks_sent": locks_sent, "locks_given": locks_given, "attended": not (args.get("scheduled") or self.unattended(session["id"])),
                          "sampling": sampling.request_fields(current.get("sampling") or {}, current.get("sampling_extra") or "")})
            for event in said:  # what its engine, started ahead, had to say
                self.receive(session["id"], event)
        if waits:
            self.steering_files[session["messages"][-1]["id"]] = sent_with
            self.server_wait.hold(session, current, begin, prompt, held)
        else:
            self.server_wait.held.pop(session["id"], None)
            begin()
        return session

    def research_sources(self, session):
        """The chat's sources with the same list as Markdown, for the panel's Copy button."""
        runtime = self.settings.directory / "runtime" / session["id"]
        answers = [str(block.get("text") or "") for message in session["messages"] if message.get("role") == "assistant"
                   for block in message.get("blocks") or [] if block.get("type") == "content"]
        view = research.sources_view(runtime, answers)
        words = {key: self.settings.text(key) for key in research.SOURCE_WORDS}
        return {**view, "markdown": research.sources_markdown(view, session.get("title") or "", words)}

    def research_export(self, session):
        """The sources as a Markdown file the user chose a place for; None when they did not."""
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", session.get("title") or "").strip()[:60] or session["id"][:8]
        title = self.settings.text("researchSources")
        path, _ = QFileDialog.getSaveFileName(self.dialog_parent(), title, f"{name} - {title}.md", "Markdown (*.md)")
        if not path:
            return None
        path = path if Path(path).suffix else path + ".md"
        Path(path).write_text(self.research_sources(session)["markdown"], encoding="utf-8")
        return path

    def media_file(self, ticket):
        """The file and type the local server gives out for a ticket, or None."""
        return self.media_tickets.file(ticket)

    def media_open(self, session, args):
        """What the page needs to show a media file named in an answer: {ok, url, kind, name, size},
        or {ok: False, error} with a short reason. A file on the web is fetched into the app's
        cache, and only when the settings or the user's click allow it: the page itself loads
        nothing from other sites."""
        from urllib.parse import quote
        from sim_gui.services import media
        source = str(args.get("src") or "").strip()[:4000]
        try:
            if re.match(r"https?://", source, re.I):
                mode = self.settings.values.get("media_remote", "ask")
                if mode == "never" or (mode == "ask" and not args.get("confirmed")):
                    raise media.Refused("remote")
                if self.lock_desk.quiet(session, "picture"):
                    raise media.Refused("fetch")  # the project is closed (Settings -> Locks)
                path = media.fetch(source, self.settings.directory / "media-cache", self.program_hub.pictures(session) or self.http_proxy())
            else:
                path = media.local_path(source, session["project"])
            found = media.describe(path)
        except media.Refused as exc:
            return {"ok": False, "error": str(exc)}
        ticket = self.media_tickets.give(path, found["mime"])
        return {"ok": True, "url": f"/media/{ticket}/{quote(found['name'])}", "kind": found["kind"],
                "name": found["name"], "size": found["size"]}

    def brief_texts(self, session, args):
        """Deep research shows its brief only to a user who is there to answer it: the brief's
        texts for their own message; None for the app's messages, a schedule, a webhook, a scheme's
        block and the task a chat was started with by an agent."""
        from sim_gui.services.research import BRIEF_TEXTS
        delegated = session.get("parent_id") and sum(1 for row in session["messages"] if row.get("role") == "user") <= 1
        if args.get("automatic") or args.get("scheduled") or delegated or self.unattended(session["id"]):
            return None
        return {key: self.settings.text(key) for key in BRIEF_TEXTS}

    def slot_plan(self, sid):
        """Settings -> Provider: each chat keeps its own KV-cache slot on a llama.cpp server, so
        coming back to it does not make the server read the whole conversation again. With
        every slot taken, the chat used longest ago gives its slot up. Subagents get the slots
        no chat holds, then those of the chats used longest ago."""
        options = (self.sessions.get(sid) or {}).get("options") or self.settings.values
        if not options.get("llama_slots", True):
            return None
        host = options.get("ollama_host") or ""
        if sid in self.slots and self.slot_servers.get(sid) != host:  # the chat went to another server
            self.slots.pop(sid)
            self.slot_recent.remove(sid)
        self.slot_servers[sid] = host
        total, here = self.llama_totals.get(host, 0), {owner for owner in self.slots if self.slot_servers.get(owner) == host}
        if total:
            # The server was restarted with fewer slots: those chats get new ones.
            for owner in [owner for owner in here if self.slots[owner] >= total]:
                self.slots.pop(owner)
                self.slot_recent.remove(owner)
                here.discard(owner)
        if sid in self.slots:
            self.slot_recent.remove(sid)
        else:
            used = {self.slots[owner] for owner in here}
            free = [index for index in range(total or len(used) + 1) if index not in used]
            if free:
                self.slots[sid] = free[0]
            else:
                longest = next(owner for owner in self.slot_recent if owner in here)
                self.slot_recent.remove(longest)
                self.slots[sid] = self.slots.pop(longest)
                here.discard(longest)
        self.slot_recent.append(sid)
        here.add(sid)
        held = {self.slots[owner] for owner in here}
        spare = [index for index in range(total) if index not in held] + \
                [self.slots[owner] for owner in self.slot_recent if owner != sid and owner in here]
        return {"main": self.slots[sid], "spare": spare}

    # Taking back a message sent while the agent works ---------------------------------------------
    def take_steering(self, rpc, args):
        """A message the agent has not taken yet goes back to the user: out of the chat, never
        delivered. Too late once the agent has it."""
        session = self.session(args["id"])
        identifier = str(args.get("message_id") or "")
        message = next((row for row in session["messages"] if row["id"] == identifier and row["role"] == "steering"), None)
        if message is None or not message.get("pending"):
            self.reply(rpc, {"ok": False})
            return
        rows = self.pending_steering.get(session["id"]) or []
        row = next((row for row in rows if row.get("id") == identifier), None)
        if row is not None:
            rows.remove(row)
            if not rows:
                self.pending_steering.pop(session["id"], None)
            self.takes[identifier] = (rpc, session["id"])
            self.finish_take(identifier, True)
            return
        process = self.processes.get(session["id"])
        if process is None:
            self.reply(rpc, {"ok": False})
            return
        self.takes[identifier] = (rpc, session["id"])
        process.write({"type": "inject_cancel", "id": identifier})
        QTimer.singleShot(3000, lambda: self.finish_take(identifier, False))

    def finish_take(self, identifier, ok):
        rpc, sid = self.takes.pop(identifier, (None, None))
        if rpc is None:
            return
        session = self.sessions.get(sid)
        message = next((row for row in (session or {}).get("messages") or [] if row["id"] == identifier), None)
        if not ok or session is None or message is None:
            self.reply(rpc, {"ok": False})
            return
        session["messages"].remove(message)
        self.mark(session, True)
        self.reply(rpc, {"ok": True, **self.as_written(message)})

    def as_written(self, message) -> dict:
        """A message no model has read, back into its field as it was written: the project's files by path, the pictures and the dropped
        files by their contents (the page keeps those itself until a message is sent)."""
        sent_with = self.steering_files.pop(message["id"], None) or {}
        images, files = [], []
        for row in sent_with.get("images") or []:
            data = self.data_url(row["path"])
            if data:
                images.append({"name": row["name"], "thumb": row["thumb"], "data": data})
        for row in sent_with.get("files") or []:
            data = self.data_url(row["path"], "application/octet-stream")
            if data:
                files.append({"name": row["name"], "size": row["size"], "data": data})
        return {"text": message.get("text", ""), "images": images, "files": files, "points": page_points.returned(message.get("points")),
                "attachments": [row for row in message.get("attachments") or [] if not row.get("copy")]}

    def give_back(self, session, held) -> dict:
        """The messages that waited for their server come back to the field, together; a chat they began goes with them."""
        sid, new = session["id"], [row for row in session["messages"][len(held["chat"]["messages"]):] if row["role"] == "user"]
        rows = [self.as_written(row) for row in new]
        written = {"text": "\n\n".join(row["text"] for row in rows if row["text"]), **{key: [one for row in rows for one in row[key] or []] for key in ("images", "files", "points", "attachments")}}
        if held["fresh"]:
            self.fresh_sessions.add(sid)
            session["messages"] = []
            return {**self.withdraw(session, self.processes.get(sid)), "written": written}
        session.update(held["chat"], status="idle")
        self.help.returned(session, held["offer"])
        self.mark(session, True)
        # Whoever began it goes on without an answer.
        self.queue.chat_finished(sid, stopped=True)
        if sid in self.webhooks.runs:
            self.webhooks.finished(sid, failed=True)
        if session.get("scheme_block") or session.get("scheme_helper"):
            self.schemes.finished(sid, failed=True)
        self.watchers.steps.chat_finished(sid)
        return {"withdrawn": True, "deleted": False, "written": written}

    # Writing to a subagent while it works (Settings -> Subagents) ---------------------------------
    def subagent_send(self, args):
        """The user's message to a running subagent. It is shown in the subagent's transcript as
        waiting and handed to the chat's engine, which adds it to the subagent's own conversation
        when the subagent's current step ends. A subagent that has finished takes none."""
        if not self.settings.values.get("subagents_messages"):
            raise ValueError("Writing to subagents is off (Settings -> Subagents)")
        session = self.session(args["id"])
        text = str(args.get("text") or "").strip()
        if not text:
            raise ValueError("Message is empty")
        if len(text) > 100000:
            raise ValueError("Message is too long")
        agent = (session.get("subagents") or {}).get(str(args.get("subagent_id") or ""))
        process = self.processes.get(session["id"])
        if agent is None or agent.get("status") != "running" or process is None:
            return {"ok": False}
        message_id = uuid.uuid4().hex
        process.write({"type": "subagent_inject", "id": agent["id"], "text": text, "message": message_id})
        messages = agent["messages"]
        messages.append({"id": message_id, "role": "steering", "text": text, "attachments": [], "images": [],
                         "at": now(), "pending": True})
        # The answer being written stays the last message, so the stream's events go on joining it
        # (the page shows a waiting message under it all the same).
        if len(messages) >= 2 and messages[-2]["role"] == "assistant" and not messages[-2].get("complete"):
            messages[-2], messages[-1] = messages[-1], messages[-2]
        self.mark(session, True)
        return {"ok": True}

    def subagent_take(self, rpc, args):
        """A message the subagent has not read goes back to the user: out of its transcript, never
        delivered. One its run left behind comes back the same way, with no engine to ask."""
        session = self.session(args["id"])
        agent = (session.get("subagents") or {}).get(str(args.get("subagent_id") or "")) or {}
        identifier = str(args.get("message_id") or "")
        message = next((row for row in agent.get("messages") or [] if row["id"] == identifier and row["role"] == "steering"), None)
        process = self.processes.get(session["id"])
        if message is None or not (message.get("pending") or message.get("left")) or (message.get("pending") and process is None):
            self.reply(rpc, {"ok": False})
            return
        self.subagent_takes[identifier] = (rpc, session["id"], agent["id"])
        if message.get("left"):
            self.finish_subagent_take(identifier, True)
            return
        process.write({"type": "subagent_inject_cancel", "id": agent["id"], "message": identifier})
        QTimer.singleShot(3000, lambda: self.finish_subagent_take(identifier, False))

    def finish_subagent_take(self, identifier, ok):
        rpc, sid, agent_id = self.subagent_takes.pop(identifier, (None, None, None))
        if rpc is None:
            return
        session = self.sessions.get(sid)
        messages = (((session or {}).get("subagents") or {}).get(agent_id) or {}).get("messages") or []
        message = next((row for row in messages if row["id"] == identifier), None)
        if not ok or message is None:
            self.reply(rpc, {"ok": False})
            return
        messages.remove(message)
        self.mark(session, True)
        self.reply(rpc, {"ok": True, "text": message.get("text", "")})

    def subagent_steering(self, session, payload):
        """What became of the user's messages to a subagent, as its engine tells: "delivered" (the
        subagent reads them now), "left" (its run ended before it could) or "taken" (back by the user)."""
        ids = [str(identifier) for identifier in payload.get("ids") or []]
        kind = payload.get("kind")
        if kind == "taken":
            for identifier in ids:
                self.finish_subagent_take(identifier, bool(payload.get("ok")))
            return
        agent = (session.get("subagents") or {}).get(str(payload.get("id") or ""))
        messages = (agent or {}).get("messages") or []
        rows = [row for row in messages if row["id"] in ids and row.get("role") == "steering" and row.get("pending")]
        if not rows:
            return
        for row in rows:
            row.pop("pending", None)
            if kind == "left":
                row["left"] = True
        writing = messages[-1] if messages[-1]["role"] == "assistant" and not messages[-1].get("complete") else None
        if kind == "delivered" and writing is not None:
            # The subagent's answer so far ends here and goes on under the message, so its
            # transcript reads in the order things happened.
            writing["complete"] = True
        if kind == "delivered" or writing is None:
            for row in rows:
                messages.remove(row)
                messages.append(row)
        self.mark(session, True)

    @staticmethod
    def data_url(path, kind=None):
        """A file of the chat's own folder as the page holds an attachment; None when it is gone."""
        try:
            data = Path(path).read_bytes()
        except OSError:
            return None
        kinds = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
        return f"data:{kind or kinds.get(Path(path).suffix.lower(), 'image/png')};base64," + base64.b64encode(data).decode("ascii")

    # A turn's files: put back ------------------------------------------------------------------
    def revert_turn(self, args):
        """Put back the files the turn changed, and every later turn's: the engine starts again so
        it reads them fresh, and the agent hears of it with the next message."""
        session = self.session(args["id"])
        self.require_idle(session)
        index = next((i for i, row in enumerate(session["messages"]) if row["id"] == args.get("message_id")), None)
        if index is None:
            raise ValueError("Message no longer exists")
        self.end_work(session, args)
        runtime = self.settings.directory / "runtime" / session["id"]
        restored = turns.revert(session["messages"], index, runtime)
        self.replace_process(session["id"])
        names = [Path(path).name for path in restored]
        apply_event(session, {"type": "notice", "payload": {"key": "turnReverted", "detail": ", ".join(names)[:300]}})
        apply_event(session, {"type": "turn_finished"})
        note = ("[The user reverted the file changes the agent made in an earlier turn and in every turn "
                "after it. These files are back to how they were before that turn (a file it created is "
                "gone): " + ", ".join(restored)[:4000] + ". Read them again before relying on them.]")
        session["pending_note"] = "\n\n".join(part for part in (session.get("pending_note"), note) if part)
        self.mark(session, True)
        return {"restored": restored}

    # "Deny always" from an approval card ---------------------------------------------------------
    def deny_always(self, args):
        session = self.session(args["id"])
        question = session.get("question") or {}
        if question.get("id") != args.get("question_id") or question.get("kind") == "text":
            raise ValueError("This question is no longer active")
        rule = " ".join(str(args.get("rule") or "").split())[:400]
        if not re.fullmatch(r"[\w.*\-]{1,120}(\(.{1,280}\))?", rule):
            raise ValueError("Invalid permission rule")
        deny = list(self.settings.values["permission_deny"])
        if rule not in deny:
            deny.append(rule)
            self.update_configuration({"permission_deny": deny})
        process = self.processes.get(session["id"])
        if process is not None:
            process.write({"type": "answer", "id": question["id"], "value": "n"})
        return {"rule": rule}

    def allow_here(self, args):
        """"Allow such until the end of the chat" on a command's card: this program with any arguments, or this very command where no pattern
        can hold for it, in this chat alone (chat_rules), and a yes to what the card asks. Which ones they are the engine says (allow_patterns,
        same_command), not whoever answers."""
        session = self.session(args["id"])
        question, process = session.get("question") or {}, self.processes.get(session["id"])
        call = question.get("call") or {}
        patterns = call.get("allow") or ([call["same"]] if call.get("same") else [])
        if question.get("id") != args.get("question_id") or not patterns or process is None:
            raise ValueError("This question is no longer active")
        session["permits"] = list(dict.fromkeys([*(session.get("permits") or []), *patterns]))
        if not call.get("allow"):  # a checksum says nothing to who reads the list of what is allowed
            line = str((call.get("args") or {}).get("cmd_command") or (call.get("args") or {}).get("command") or "")
            session["permits_said"] = {**(session.get("permits_said") or {}), patterns[0]: " ".join(line.split())[:200]}
        self.push_permissions()
        process.write({"type": "answer", "id": question["id"], "value": "y"})
        self.mark(session)
        return {"permits": session["permits"]}

    def always_here(self, session, question) -> str:
        """The command "Always" would allow in this chat's project, in words, for a messenger's third button. "": there is no such answer."""
        always = (question.get("call") or {}).get("always") if question.get("kind") == "tool_confirm" else None
        return ", ".join(always) if always and self.project_of(session) else ""

    def whose(self, session, changes):
        return whose.told_apart(session, changes, list(self.sessions.values()))

    def tell_whose(self, session):
        """A chat has written something: whose the files are is told anew, in the chat that is looked at too."""
        for row in {session["id"]: session, **({self.visible: self.sessions[self.visible]} if self.visible in self.sessions else {})}.values():
            if row.get("changes") and (now := self.whose(row, row["changes"])) != row["changes"]:
                row["changes"] = now
                self.mark(row)

    def allow_lasting(self, args):
        """"Always" on a card, and a yes to what it asks. where: "project" and "everywhere" (such a command), "file" and "folder" (changes, in this
        project), "looks" (every command that only looks). What each of them is, the engine said with the card."""
        session, where = self.session(args["id"]), args.get("where")
        question, process = session.get("question") or {}, self.processes.get(session["id"])
        call, project = question.get("call") or {}, self.project_of(session)
        files = [one for one in call.get("files") or [] if one.endswith("/*") == (where == "folder")]
        rules = [f"run_command({one})" for one in call.get("always") or []] if where in ("project", "everywhere") else \
            [f"edit_file({files[0]})"] if where in ("file", "folder") and files else []
        if question.get("id") != args.get("question_id") or process is None or not (rules or where == "looks" and call.get("looks")) or where != "everywhere" and rules and not project:
            raise ValueError("This question is no longer active")
        if rules:
            kept = self.settings.values["permission_projects"]
            same = os.path.normcase(os.path.normpath(project)) if where != "everywhere" else ""
            place = "*" if where == "everywhere" else next((one for one in kept if one != "*" and os.path.normcase(os.path.normpath(one)) == same), project)
            self.update_configuration({"permission_projects": {**kept, place: list(dict.fromkeys([*(kept.get(place) or []), *rules]))}})
        else:
            self.update_configuration({"permission_looks": True})
        process.write({"type": "answer", "id": question["id"], "value": "y"})
        return {"rules": rules, "project": project if where != "everywhere" else ""}

    def chat_permits(self, args):
        """What this chat runs without asking: the commands allowed here "until the end of the chat", and whether any command is, which its
        engine alone remembers and forgets when it ends. drop: one of them ("*": any command) is asked about again."""
        session, drop = self.session(args["id"]), args.get("drop")
        process = self.processes.get(session["id"])
        if drop == "*":
            if process is not None:
                process.any_commands = False
                process.write({"type": "ask_again", "tools": list(COMMANDS)})
        elif drop:
            session["permits"] = [one for one in session.get("permits") or [] if one != drop]
            self.push_permissions()
            self.mark(session)
        said = session.get("permits_said") or {}
        return {"rules": [{"rule": one, "said": said.get(one) or one} for one in session.get("permits") or []], "any": bool(getattr(process, "any_commands", False))}

    # /goal: the chat works toward a condition, turn after turn ----------------------------------
    def goal_action(self, args):
        """The goal bar's buttons and /goal without a condition: status, clear, resume."""
        session = self.session(args["id"]) if args.get("id") else None
        action = args.get("action")
        if session is None:
            raise ValueError("No goal is set in this chat")
        goal = session.get("goal")
        if action == "clear":
            if goal is None:
                raise ValueError("No goal is set in this chat")
            self.goal_end(session, goal, "cleared", "")
        elif action == "resume" and goal and goal.get("paused"):
            goal.update(paused="", quiet=0, turns=0, unknown=0)
            self.note_on_answer(session, "goalResumed", goal["condition"][:300])
            self.mark(session, True)
            if session["status"] == "idle":
                self.send_message({"id": session["id"], "text": goals.continuation(goal["condition"], goal.get("reason") or ""),
                                   "automatic": True, "goal": True})
        elif action not in {"status", "resume"}:
            raise ValueError("Unknown goal action")
        return session

    def goal_continues(self, session):
        goal = session.get("goal")
        return bool(goal and not goal.get("paused"))

    def goal_end(self, session, goal, outcome, reason):
        """Reached, impossible, or dropped by the user: the goal is over."""
        session.pop("goal", None)
        session["goal_last"] = {"condition": goal["condition"], "status": outcome, "reason": reason,
                                "elapsed": round(time.time() - goal["started"]), "turns": goal.get("turns", 0),
                                "checks": goal.get("checks", 0)}
        key = {"achieved": "goalAchieved", "failed": "goalFailed", "cleared": "goalCleared"}[outcome]
        self.note_on_answer(session, key, goal["condition"][:300] + (" — " + reason if reason else ""))
        if outcome != "cleared":
            self.attention(session, "finished")
        self.mark(session, True)

    def goal_pause(self, session, why, detail=""):
        """The goal stays, but waits for the user's next message (or Continue on the goal bar)."""
        goal = session.get("goal")
        if not goal or goal.get("paused"):
            return
        goal["paused"] = why
        self.note_on_answer(session, "goalPaused_" + why, detail or goal["condition"][:300])
        self.attention(session, "finished")
        self.mark(session, True)

    def goal_after_turn(self, sid):
        """A turn ended: unless more work is on its way, ask whether the goal is met."""
        session = self.sessions.get(sid)
        goal = (session or {}).get("goal")
        if not goal or goal.get("paused") or goal.get("checking") or session["status"] != "idle":
            return
        if self.pending_steering.get(sid) or self.pending_background.get(sid):
            return  # the next turn starts anyway; the check comes when that one ends
        if self.help.hold(session, lambda: self.goal_after_turn(sid)):
            return  # advice of a stronger model starts the next turn
        if agents_at_work(session):
            # A subagent at work: its report starts a turn; the check waits for a turn after it. A command
            # in the background does not hold it: a server never ends, and the judge is told it runs.
            goal["waiting"] = True
            self.mark(session, True)
            return
        goal["waiting"] = False
        last = session["messages"][-1] if session["messages"] else {}
        if last.get("role") != "assistant":
            return
        if last.get("cancelled"):
            self.goal_pause(session, "stopped")
            return
        if last.get("interrupted"):
            self.goal_pause(session, "error")
            return
        goal["turns"] = goal.get("turns", 0) + 1
        acted = any(block.get("type") == "tool" for block in last.get("blocks") or [])
        goal["quiet"] = 0 if acted else goal.get("quiet", 0) + 1
        self.goal_check(session)

    def mask_of(self, session):
        """What a model of the chat is not to see: the user's secrets, and the hosts of a security program that keeps them."""
        hosts = self.program_hub.hidden(session)
        return {**self.lock_desk.secret_desk.request_mask(), **({"hosts": hosts} if hosts else {})}

    def goal_check(self, session):
        goal, sid = session["goal"], session["id"]
        check = uuid.uuid4().hex[:10]
        goal["checking"] = check
        self.mark(session, True)
        running = [str(row.get("label") or row.get("id") or "")[:200] for row in session.get("background_tasks") or [] if row.get("status") == "running"]
        chosen = self.settings.values.get("goal_judge") or ""
        profile = next((row for row in self.settings.values.get("external_agents") or [] if row.get("id") == chosen), None)
        if profile is None:
            process = self.processes.get(sid)
            if process is None:
                self.goal_verdict(sid, check, "", "", "the chat's engine is not running")
            else:
                process.write({"type": "goal_check", "id": check, "condition": goal["condition"], "running": running})
            return
        key = external_models.keys([profile]).get(profile["id"], "")
        condition, copy = goal["condition"], json.loads(json.dumps(session))
        mask = self.mask_of(session)
        task = Task(lambda: goals.ask_other_model(profile, key, condition, copy, mask=mask, running=running))
        self.tasks.add(task)

        def answered(result, error):
            self.tasks.discard(task)
            verdict, reason = result if error is None else ("", "")
            self.goal_verdict(sid, check, verdict, reason, str(error)[:300] if error is not None else "")
        task.signals.done.connect(answered)
        self.pool.start(task)

    def goal_verdict(self, sid, check, verdict, reason, error=""):
        session = self.sessions.get(sid)
        goal = (session or {}).get("goal")
        if not goal or goal.get("checking") != check:
            return  # cleared or replaced while it was being checked
        goal["checking"] = ""
        if error:
            verdict, reason = "unknown", "the check failed: " + error
        goal["checks"] = goal.get("checks", 0) + 1
        goal["verdict"], goal["reason"] = verdict, reason
        if verdict == "met":
            self.goal_end(session, goal, "achieved", reason)
            return
        if verdict == "impossible":
            self.goal_end(session, goal, "failed", reason)
            return
        goal["unknown"] = goal.get("unknown", 0) + 1 if verdict == "unknown" else 0
        self.note_on_answer(session, "goalNotYet" if verdict != "unknown" else "goalUnclear", reason)
        if verdict == "not_met" and session["status"] == "idle" \
                and self.help.goal_missed(session, goal, reason, lambda: self.goal_next(session, goal, reason)):
            self.mark(session, True)
            return
        self.goal_next(session, goal, reason)

    def goal_next(self, session, goal, reason):
        """The goal is not met yet: another turn toward it, unless it stands still or its turns are spent."""
        sid = session["id"]
        if session.get("goal") is not goal or goal.get("paused"):
            return
        values = self.settings.values
        limit = int(values.get("goal_max_turns", 30) or 0)
        if session["status"] != "idle":
            self.mark(session, True)  # the user wrote meanwhile: that turn is checked when it ends
        elif goal["unknown"] >= 3:
            self.goal_pause(session, "unclear")
        elif goal.get("quiet", 0) >= int(values.get("goal_stall_turns", 3)):
            self.goal_pause(session, "stalled")
        elif limit and goal["turns"] >= limit:
            self.goal_pause(session, "limit", str(limit))
        else:
            self.mark(session, True)
            try:
                self.send_message({"id": sid, "text": goals.continuation(goal["condition"], reason),
                                   "automatic": True, "goal": True})
            except Exception as exc:
                self.goal_pause(session, "error", str(exc)[:300])

    def make_shortcut(self, folders=None):
        """Settings -> About: a shortcut that opens the app with no console window (Windows),
        Workroom Agent.app in ~/Applications (macOS), or its place in the applications menu (Linux)."""
        from sim_gui.app import app_icon
        from sim_gui.services import shortcut
        from sim_gui.tray import logo_icon
        logo = logo_icon(self.settings.values.get("app_logo") or "", app_icon())
        if os.name != "nt":
            return (shortcut.make_mac_app if sys.platform == "darwin" else shortcut.make_menu_entry)(logo, folders[0] if folders else None)
        icon = shortcut.save_icon(logo, self.settings.directory / "agent-sim.ico")
        return shortcut.make(icon, folders)

    @staticmethod
    def terminal_command(what) -> dict:
        """Settings -> About: the command workroom among the programs of the user's terminals."""
        from sim_gui.services import terminal_command as command
        try:
            return {"add": command.add, "remove": command.remove}.get(what, command.state)()
        except command.Taken as taken:
            raise Wrong(str(taken), "terminalCommandTaken", path=taken.path) from None

    # Network trouble: try again, then the fallback model ----------------------------------------
    def fallback_profile(self):
        chosen = self.settings.values.get("fallback_model")
        return next((row for row in self.settings.values.get("external_agents") or [] if row.get("id") == chosen), None) \
            if chosen else None

    def after_network_failure(self, session, failure):
        """True when the turn starts again by itself (its server comes back, a retry, or the fallback model)."""
        if self.server_wait.fell(session, failure):
            return True
        values, sid = self.settings.values, session["id"]
        made = self.retries.get(sid, 0)
        if values.get("auto_retry_enabled", True) and made < int(values.get("auto_retry_attempts", 3)):
            self.retries[sid] = made + 1
            delay = int(values.get("auto_retry_delay", 10))
            self.note_on_answer(session, "retryScheduled",
                                f"{made + 1}/{values.get('auto_retry_attempts', 3)} · {delay} s · {failure[:160]}")
            self.plan_retry(session, delay * 1000)
            return True
        profile = self.fallback_profile()
        if profile and sid not in self.fallback_chats and (not session.get("screen") or self.screen.may_go(external_models.as_chat_model(profile))):
            self.fallback_chats.add(sid)
            self.retries.pop(sid, None)
            self.note_on_answer(session, "fallbackStarted", profile.get("name") or profile.get("model") or "")
            if not self.fallback_timer.isActive():
                self.fallback_timer.start(60000)
            self.plan_retry(session, 300, fallback=True)
            return True
        self.retries.pop(sid, None)
        return False

    def plan_retry(self, session, delay, fallback=False):
        """The answer that has just failed goes on by itself after delay milliseconds, unless the user
        stops that or writes something first."""
        planned = {"message": session["messages"][-1]["id"], "at": time.time() + delay / 1000, **({"fallback": True} if fallback else {})}
        session["retry"] = planned
        QTimer.singleShot(delay, self, lambda: self.retry_turn(session["id"], planned))

    @staticmethod
    def drop_retry(session) -> bool:
        """The planned retry does not happen, and the answer says so."""
        planned = session.pop("retry", None)
        if planned is None:
            return False
        answer = next((row for row in session["messages"] if row["id"] == planned["message"]), {})
        for block in answer.get("blocks") or []:
            if block.get("key") == "retryScheduled":
                block["key"] = "retryDropped"
        return True

    def cancel_retry(self, session):
        """Stop pressed while a retry is planned: the turn is over as it is."""
        sid = session["id"]
        if not self.drop_retry(session):
            return
        self.retries.pop(sid, None)
        self.mark(session, True)
        self.turn_done(sid)
        QTimer.singleShot(0, self, lambda: self.goal_after_turn(sid))

    # The user's proxies -------------------------------------------------------------------------
    def http_proxy(self) -> str:
        """The proxy chosen for HTTP tools, for what the app itself reads on the web ("" without one)."""
        return proxies.url_for(proxies.for_engine(self.settings.values.get("proxies") or []), "http")

    def start_proxies(self):
        """Each saved proxy listens on its port of 127.0.0.1; a port that was taken meanwhile is
        replaced, and the new one kept (the engines then start again with it)."""
        from sim_gui.services.proxy_relay import RELAY
        from sim_gui.services import terminal
        rows = self.settings.values.get("proxies") or []
        try:
            ports = RELAY.apply(proxies.relay_rows(rows)) if rows or RELAY.loop is not None else {}
        except Exception as exc:
            self.proxy_error = str(exc)[:300]
            ports = {}
        changed = False
        for entry in rows:
            port = ports.get(entry["id"], 0)
            if port and port != entry.get("local_port"):
                entry["local_port"], changed = port, True
        if changed:
            self.settings.keep()
        # The app's own console follows the proxy chosen for commands, as the agent's commands do.
        proxies.set_console(terminal, proxies.for_engine(rows))

    def proxy_change(self, change):
        before = self.restart_options()
        rows = [dict(row) for row in self.settings.values.get("proxies") or []]
        result = change(rows)
        self.settings.values["proxies"] = rows
        self.settings.keep()
        self.start_proxies()
        if before != self.restart_options():
            self.configuration_revision += 1  # engines start again with the new addresses
        public = self.settings.public()
        self.notify("settings", public)
        return {**(result or {}), "proxies": public["proxies"]}

    def model_check(self, identifier, args):
        """A short question to the model in use, or to one that is typed (url, key, model, provider). A server of the user's own that answers in a
        chat just now is left to it: it takes one after another, and the question would wait or break in."""
        from .services import model_check
        values, url = self.settings.values, str(args.get("url") or "").strip()
        host = url or values.get("ollama_host") or connections.USUAL
        model = str(args.get("model") or ("" if url else values.get("model")) or "")[:200]
        key = str(args.get("key") or "").strip()
        about = {"host": host, "model": model, "saved_key": not key and bool(self.main_key(host))}
        if not (url or values.get("ollama_host") or model):  # nothing was chosen yet
            self.reply(identifier, {**about, "ok": False, "why": "consoleNoModel", "detail": "", "models": [], "local": True})
            return
        busy = any(session["status"] in {"running", "starting"} and connections.same((self.process_options.get(sid) or {}).get("ollama_host"), host) for sid, session in self.sessions.items())
        if busy and hosts.is_local(host):
            self.reply(identifier, {**about, "ok": True, "busy": True, "local": True})
            return
        key, provider = key or self.main_key(host), str(args.get("provider") or ("auto" if url else values.get("api_provider")) or "auto")
        routing = {} if url else external_models.routing_of(values, model)
        self.background(identifier, lambda: {**about, **model_check.check(host, key, model, provider, routing=routing)})

    def setup_check(self, identifier, args):
        """The models of the server at an address, with the key typed for it, else the saved one: the chat's own or,
        with profile, that of one of the Other models. A saved key goes only to the server it was saved for, whatever
        address the page names."""
        url, key = str(args.get("url") or "").strip(), str(args.get("key") or "").strip()
        if not key and args.get("saved_key"):
            if profile := args.get("profile"):
                stored = next((row for row in self.settings.values["external_agents"] if row.get("id") == profile), {})
                if providers.same_origin(url, stored.get("host")):
                    key = external_models.keys([stored]).get(str(stored["id"]), "")
            else:
                key = self.main_key(url)
        self.background(identifier, lambda: providers.list_models(url, key))

    def main_key(self, url):
        """The key for a server of the chats: the one saved with its connection, else the environment's or the engine's
        config.ini, each for the server it is for."""
        from .services.settings import console_text, engine_key
        return self.settings.key_for(url) or self.settings.environment_key(url) or \
            engine_key(console_text(Path(self.settings.values["engine_path"]) / "config.ini"), url)

    def voice_values(self, args, prefix):
        """The settings of the voice, or those typed in Settings -> Voice and tried there before they are saved."""
        tried = args.get("try")
        if not isinstance(tried, dict):
            return self.settings.values
        return {**self.settings.values, **{key: value for key, value in tried.items() if str(key).startswith(prefix)}, prefix + "enabled": True}

    def proxy_save(self, args):
        """A proxy added or changed (Settings -> Proxies). A line pasted whole fills its parts; a
        login left empty keeps the saved one."""
        entry = dict(args.get("proxy") or {})
        pasted = proxies.parse(args.get("paste") or "")
        username, password = args.get("username"), args.get("password")
        if pasted:
            entry.update({key: pasted[key] for key in ("kind", "host", "port") if pasted.get(key)})
            if pasted.get("username") or pasted.get("password"):
                username, password = pasted["username"], pasted["password"]

        def change(rows):
            from sim_gui.services.proxy_relay import RELAY
            kept = proxies.clean(entry, rows, RELAY.ports.values())
            proxies.set_login(kept, username, password, bool(args.get("clear_login")))
            index = next((i for i, row in enumerate(rows) if row["id"] == kept["id"]), None)
            if index is None:
                rows.append(kept)
            else:
                rows[index] = kept
            for row in rows:  # one default for each use
                if row is not kept:
                    row["defaults"] = [use for use in row.get("defaults") or [] if use not in kept["defaults"]]
            return {"id": kept["id"]}
        return self.proxy_change(change)

    def proxy_remove(self, args):
        def change(rows):
            gone = next((row for row in rows if row["id"] == args.get("id")), None)
            if gone is not None:
                proxies.forget(gone)
                rows.remove(gone)
        return self.proxy_change(change)

    def proxy_switch(self, args):
        """A proxy on or off from its row (Settings -> Proxies): off, its port is closed and the
        agent, the browser and commands stop using it; on, it listens at its old address again."""
        def change(rows):
            for row in rows:
                if row["id"] == args.get("id"):
                    row["enabled"] = bool(args.get("on"))
        return self.proxy_change(change)

    def lock_setting(self, key, value):
        """At once, and to every engine with its chat's next message; the settings window's Cancel does
        not take it back."""
        before = self.restart_options()
        self.settings.values[key] = value
        self.settings.keep()
        if before != self.restart_options():
            self.configuration_revision += 1
        self.notify("settings", self.settings.public())

    def lock_project(self, args) -> str:
        """The open chat's project, or the one chosen for a new chat."""
        session = self.session(args["id"]) if args.get("id") else None
        project = self.lock_desk.home(session) if session else str(args.get("project") or self.new_folder() or "")
        if session is None and project and str(Path(project).resolve()) != str(Path(self.new_folder() or ".").resolve()):
            raise ValueError("Choose this project using the folder selector first")
        return project if project and Path(project).is_dir() else ""

    def secret_request(self, identifier, method, args):
        """Settings -> Locks -> Secrets. A change counts from the next request on, in the chats at work too."""
        project, desk = self.lock_project(args), self.lock_desk.secret_desk
        quiet = method in {"secrets_view", "secrets_reveal", "secrets_peek", "secrets_find", "secrets_files", "secrets_look", "secrets_advice"}

        def tell(found):
            if not quiet:
                for sid, process in list(self.processes.items()):
                    if sid in self.sessions:  # each chat's own: a security program's hosts are among it
                        process.send({"type": "mask", "mask": self.mask_of(self.sessions[sid])})
                self.notify("settings", self.settings.public())
                self.show_anew()
        self.background(identifier, lambda: desk.call(method, args, project), tell)

    def show_anew(self):
        """The open chats once more: what is covered in their steps has changed."""
        for identifier in {one for viewer in self.viewers for one in (viewer.visible, viewer.split)} & set(self.sessions):
            self.mark(self.sessions[identifier], True)

    def lock_request(self, identifier, method, args):
        """Settings -> Locks, a file's menu and the marks of the panels: for the open chat's project, or
        the one chosen for a new chat."""
        session = self.session(args["id"]) if args.get("id") else None
        project = self.lock_desk.home(session) if session else str(args.get("project") or self.new_folder() or "")
        if session is None and project and str(Path(project).resolve()) != str(Path(self.new_folder() or ".").resolve()):
            raise ValueError("Choose this project using the folder selector first")
        if method == "locks_switch":
            self.lock_setting("locks_enabled", bool(args.get("on")))
            method = "locks_view"
        elif method == "locks_server":
            servers = {**self.settings.values.get("locks_servers", {}), str(args.get("host") or "")[:300]: args.get("word")}
            self.lock_setting("locks_servers", {host: word for host, word in servers.items() if host and word in {"own", "cloud"}})
            method = "locks_view"
        if not project or not Path(project).is_dir():
            self.reply(identifier, {"enabled": self.lock_desk.enabled(), "project": "", "name": "", "count": 0, "files": []})
            return
        if method == "locks_export":
            title = self.settings.text("locksJournal")
            path, _ = QFileDialog.getSaveFileName(self.dialog_parent(), title, f"{Path(project).name} - {title}.csv", "CSV (*.csv);;JSON Lines (*.jsonl)")
            if path:
                Path(path).write_text(self.lock_desk.export(project, {"kind": "jsonl" if path.lower().endswith(".jsonl") else "csv"}), encoding="utf-8")
            self.reply(identifier, path or None)
            return
        self.background(identifier, lambda: self.lock_desk.call(method, args, project))

    def proxy_check(self, args):
        """Whether a proxy works: a request through its relay, and the address the sites see."""
        import urllib.request
        entry = next((row for row in self.settings.values.get("proxies") or [] if row["id"] == args.get("id")), None)
        if entry is not None and not proxies.enabled(entry):
            return {"ok": False, "error": "proxyIsOff"}
        if entry is None or not entry.get("local_port"):
            return {"ok": False, "error": "proxyNotRunning"}
        url = proxies.local_url(entry)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": url, "https": url}))
        try:
            with opener.open(urllib.request.Request(PROXY_CHECK_URL, headers={"User-Agent": "WorkroomAgent"}), timeout=20) as answer:
                text = answer.read(4096).decode("utf-8", "replace")
        except Exception as exc:
            reason = getattr(exc, "read", None)
            detail = (reason().decode("utf-8", "replace") if callable(reason) else str(getattr(exc, "reason", exc)))
            return {"ok": False, "error": "proxyFailed", "detail": detail.strip()[:300]}
        found = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
        return {"ok": True, "ip": found.get("ip", ""), "country": found.get("loc", "")}

    def keep_price_list(self, kept_as, found):
        """kept_as: (model, whether the key went along: with it the list has each company's speed)."""
        if isinstance(found, dict) and found.get("ok"):
            self.price_lists[kept_as] = (time.time(), found)

    def add_precision(self, session, answer):
        """The quantization the company that served an answer runs the model at ("fp8"), from
        OpenRouter's list of its companies: kept on the answer, as the company and the price are."""
        model = str(answer.get("model_id") or answer.get("model") or "")
        provider = str(answer["usage"].get("provider") or "")

        def put(found):
            rows = (found or {}).get("endpoints") or []
            row = next((row for row in rows if str(row.get("name") or "").casefold() == provider.casefold()), None)
            precision = str((row or {}).get("quantization") or "").strip()
            if precision and precision.lower() != "unknown":
                answer["usage"]["quantization"] = precision[:20]
                self.mark(session)

        key = self.settings.key_for(providers.OPENROUTER)
        kept = self.price_lists.get((model, bool(key)))
        if kept and time.time() - kept[0] < PRICE_LIST_AGE:
            put(kept[1])
            return
        if not providers.OPENROUTER_MODEL.fullmatch(model):
            return
        task = Task(lambda: providers.openrouter_endpoints(model, key))
        self.tasks.add(task)

        def done(found, error):
            self.tasks.discard(task)
            if error is None:
                self.keep_price_list((model, bool(key)), found)
                put(found)

        task.signals.done.connect(done)
        self.pool.start(task)

    @staticmethod
    def note_on_answer(session, key, detail):
        """A note in the answer that was cut off, not a new message: that answer is the one that
        goes on, and a message after it would hide it."""
        last = session["messages"][-1] if session["messages"] else None
        if last is not None and last["role"] == "assistant":
            last["blocks"].append({"type": "notice", "text": detail, "key": key, "detail": detail})
        else:
            apply_event(session, {"type": "notice", "payload": {"key": key, "detail": detail}})
            apply_event(session, {"type": "turn_finished"})

    def retry_turn(self, sid, planned):
        session = self.sessions.get(sid)
        if not session or session.get("retry") is not planned:
            return  # stopped, or the user wrote meanwhile
        session.pop("retry")
        last = session["messages"][-1] if session["messages"] else {}
        if session["status"] != "idle" or last.get("id") != planned["message"] or not last.get("interrupted"):
            return
        try:
            # Another model needs another engine, whatever this one still runs.
            self.continue_answer({"id": sid, "automatic": True, **({"background": "stop"} if planned.get("fallback") else {})})
        except Exception as exc:
            apply_event(session, {"type": "notice", "payload": f"Retry failed: {exc}"})
            apply_event(session, {"type": "turn_finished"})
            self.mark(session, True)

    def check_main_server(self):
        """A chat's own model server answers again: the chats on the fallback go back to it with their next message."""
        if not self.fallback_chats:
            self.fallback_timer.stop()
            return
        chats = {}
        for sid in self.fallback_chats:
            chats.setdefault(self.server_of(self.sessions.get(sid)), []).append(sid)
        for (host, key), waiting in chats.items():
            self.check_server(host, key, waiting)

    def check_server(self, host, key, waiting):

        def ask():
            import httpx
            if not host:
                return False
            headers = {"Authorization": "Bearer " + key} if key else {}
            try:
                return httpx.get(host.rstrip("/") + "/models", headers=headers, timeout=4, follow_redirects=False).status_code < 500
            except Exception:
                return False

        def answered(ok, error):
            self.tasks.discard(task)
            if error is None and ok:
                for sid in [sid for sid in waiting if sid in self.fallback_chats]:
                    session = self.sessions.get(sid)
                    if session is not None:
                        apply_event(session, {"type": "notice", "payload": {"key": "fallbackEnded", "detail": host}})
                        if session["status"] == "idle":
                            apply_event(session, {"type": "turn_finished"})
                        self.mark(session, True)
                self.fallback_chats.difference_update(waiting)
                if not self.fallback_chats:
                    self.fallback_timer.stop()

        task = Task(ask)
        self.tasks.add(task)
        task.signals.done.connect(answered)
        self.pool.start(task)

    # Commands from the tray for the page ---------------------------------------------------------
    def page_command(self, command):
        if self.page_connected():
            self.notify("page_command", command)
        else:
            self.page_queue.append(command)

    def take_page_queue(self):
        queued, self.page_queue = self.page_queue[-10:], []
        return queued

    def activity_counts(self, servers=True):
        counts = {"running": 0, "waiting": 0, "background": 0}
        for row in list(self.sessions.values()):
            if left := int(row.get("background_running") or 0):
                counts["background"] += left if servers else max(0, left - sum(map(serves, row.get("background_tasks") or [])))
            server = (row.get("server") or {}).get("state")  # its model server does not answer (server_wait.py)
            if row["status"] == "waiting" or row.get("question") or server and server != "starting":
                counts["waiting"] += 1
            elif row["status"] in {"running", "starting"} or server or agents_at_work(row):
                counts["running"] += 1
        return counts

    def at_work(self, waiting=True, servers=True) -> bool:
        """Whether something goes on that would be lost with the app: a chat or what it left running, a project's check, a turn that
        will be tried again, the queue, a scheme, an action shown once, the download of a model. waiting: a chat that waits for the user counts too; servers: and a server an
        agent has left running, which has no end of its own."""
        return any(count for name, count in self.activity_counts(servers).items() if waiting or name != "waiting") \
            or bool(self.checks.running or self.shown.runs or self.pending_background or self.pending_steering) \
            or any(row.get("retry") for row in self.sessions.values()) or self.queue.run["state"] == "running" \
            or any(run["status"] in GOING for run in self.schemes.runs.values()) or (self.own_model.job() or {}).get("state") == "running"

    def set_bookmark(self, args):
        """A message the user wants to find again; the list is in "Bookmarks"."""
        session = self.session(args["id"])
        message = next((row for row in session["messages"] if row["id"] == args.get("message_id")), None)
        if message is None:
            raise ValueError("Message no longer exists")
        if args.get("value"):
            message["bookmark"] = now()
        else:
            message.pop("bookmark", None)
        self.mark(session, True)
        return bool(args.get("value"))

    def servers_changed(self):
        """A server answered, ended or was stopped: the page's cards follow."""
        self.notify("servers", self.servers_view(False))
        self.server_wait.look()
        for identifier in [row for row in self.unnamed if self.servers.state(row)["state"] == "ready"]:
            self.name_model(*self.unnamed.pop(identifier))

    def model_there(self, identifier, args):
        """Whether anybody is at the address of the model the chat works with; only the user's own servers are asked. None: it is not one of them."""
        from .services import model_servers
        url, _key = self.server_of(self.sessions.get(str(args.get("id") or "")))
        if not near(url):
            return self.reply(identifier, None)
        self.background(identifier, lambda: {"there": model_servers.listens(url), "address": "{}:{}".format(*place(url))})

    def server_profile(self, args):
        profile = next((row for row in self.settings.values["model_servers"] if row["id"] == args.get("id")), None)
        if profile is None:
            raise ValueError("No such model server")
        return profile

    def servers_view(self, gpu=True):
        """The profiles with what became of each; with gpu, the graphics cards' memory too (it takes
        a moment to ask, so the page asks for it and events come without)."""
        from .services import model_servers
        rows = [{**row, **self.servers.state(row["id"]), "engine_name": model_servers.ENGINES[row["engine"]][0]}
                for row in self.settings.values["model_servers"]]
        return {"servers": rows, **({"gpu": model_servers.gpu_memory()} if gpu else {})}

    def server_save(self, args):
        """A profile made or changed on the settings page: kept at once, as the page shows it."""
        from .services import model_servers
        profile = args.get("profile") if isinstance(args.get("profile"), dict) else {}
        profile = {**profile, "id": str(profile.get("id") or "") or "server-" + uuid.uuid4().hex[:10]}
        rows = [row for row in self.settings.values["model_servers"] if row["id"] != profile["id"]]
        position = next((index for index, row in enumerate(self.settings.values["model_servers"]) if row["id"] == profile["id"]), len(rows))
        rows.insert(position, profile)
        self.settings.values["model_servers"] = model_servers.clean(rows)
        self.settings.keep()
        return {"id": profile["id"], **self.servers_view(False)}

    def server_use(self, args):
        """The chats' model server becomes this profile's: its address and how the app talks to it."""
        from .services import model_servers
        profile = self.server_profile(args)
        known = {row["id"] for row in self.settings.values["connections"]}
        result = self.update_configuration({"ollama_host": profile["url"], "api_provider": model_servers.ENGINES[profile["engine"]][2]})
        fresh = self.settings.values["connection"]
        if fresh not in known:
            if self.servers.state(profile["id"])["state"] == "starting":
                self.unnamed[profile["id"]] = (fresh, profile["url"])  # it has no answer yet: servers_changed
            else:
                self.name_model(fresh, profile["url"])
        return result

    def name_model(self, connection, url):
        """A connection made for a server has the name of the last server's model: its only model takes that place."""
        def named(found, error):
            self.tasks.discard(task)
            models = found["models"] if error is None and found.get("ok") else []
            if self.settings.values["connection"] == connection and len(models) == 1 and self.settings.values["model"] not in models:
                self.update_configuration({"model": models[0]})
        task = Task(lambda: providers.list_models(url, ""))
        self.tasks.add(task)
        task.signals.done.connect(named)
        self.pool.start(task)

    def command_context(self, args, project=""):
        """What a command of the user's own may name besides what is typed after it."""
        return {"project": project, "file": str(args.get("open_file") or "")[:1000]}

    def command_expand(self, args):
        """A command of the user's own with its places filled, for the message field."""
        from sim_gui.services import commands
        own = commands.invocation(str(args.get("text") or ""), self.settings.values["custom_commands"])
        if own is None:
            raise ValueError("No such command; your commands are in Settings -> Commands")
        session = self.sessions.get(str(args.get("id") or ""))
        project = session["project"] if session else self.new_folder()
        return {"name": own[0]["name"], "text": commands.expand(own[0], own[1], self.command_context(args, project))}

    def set_pin(self, args):
        """A message every compaction of its chat keeps word for word."""
        session = self.session(args["id"])
        message = next((row for row in session["messages"] if row["id"] == args.get("message_id")), None)
        if message is None:
            raise ValueError("Message no longer exists")
        if args.get("value"):
            if sum(bool(row.get("pinned")) for row in session["messages"]) >= PIN_LIMIT:
                raise ValueError(f"At most {PIN_LIMIT} messages of a chat can be kept this way")
            message["pinned"] = now()
        else:
            message.pop("pinned", None)
        self.mark(session, True)
        process = self.processes.get(session["id"])
        if process:
            # An engine that is working learns at once: its next compaction may come before a message.
            process.write({"type": "keep", "keep": self.compaction_keep(session)})
        return bool(args.get("value"))

    def compaction_keep(self, session):
        """What the chat's compactions keep whatever the model writes: the user's standing
        instructions, the pinned messages word for word, and the replaced messages in a file."""
        values = self.settings.values

        def text(row):
            if row["role"] != "assistant":
                return page_points.labelled(row)
            return "\n\n".join(block.get("text", "") for block in row.get("blocks") or [] if block.get("type") == "content")
        pinned = [{"role": "assistant" if row["role"] == "assistant" else "user", "text": text(row)[:PIN_CHARS]}
                  for row in session["messages"] if row.get("pinned")]
        return {"instructions": str(values.get("compact_instructions") or ""),
                "archive": bool(values.get("compact_archive", True)), "pinned": [row for row in pinned if row["text"].strip()]}

    def bookmarks(self, sid="", project=""):
        """Bookmarked messages of one chat, of a project's chats, or of every chat, newest bookmark first."""
        from .services.locks import project_key
        rows, key = [], project_key(project) if project else ""
        for session in ([self.session(sid)] if sid else self.sessions.values()):
            if key and project_key(self.notes.home(session)) != key:
                continue
            for message in session["messages"]:
                if not message.get("bookmark"):
                    continue
                if message["role"] == "assistant":
                    text = "\n\n".join(block.get("text", "") for block in message.get("blocks") or [] if block["type"] == "content")
                else:
                    text = page_points.said(message)
                rows.append({"session_id": session["id"], "title": session.get("title") or "", "message_id": message["id"],
                             "role": message["role"], "at": message.get("at") or "", "marked": message["bookmark"],
                             "archived": bool(session.get("archived")), "snippet": chat_search.bare(text, 240)})
        return sorted(rows, key=lambda row: str(row["marked"]), reverse=True)

    # Scheduled tasks ----------------------------------------------------------------------------
    def load_schedule_state(self):
        try:
            data = json.loads((self.settings.directory / "schedule-state.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_schedule_state(self):
        known = {row["id"] for row in self.settings.values.get("schedules") or []}
        self.schedule_state = {key: value for key, value in self.schedule_state.items() if key in known}
        atomic_json(self.settings.directory / "schedule-state.json", self.schedule_state)

    def schedules_view(self):
        """Each task's last and next start, and why the last one did not happen, for Settings."""
        current = datetime.now()
        rows = {}
        for row in self.settings.values.get("schedules") or []:
            state = self.schedule_state.get(row["id"]) or {}
            upcoming = schedules.next_due(row, current) if row.get("enabled") else None
            rows[row["id"]] = {"last": state.get("last", ""), "error": state.get("error", ""), "chat": state.get("chat", ""),
                               "next": upcoming.isoformat() if upcoming else "",
                               "waiting": any(row["id"] in ids for ids in self.pending_schedules.values())}
        return {"enabled": bool(self.settings.values.get("schedules_enabled", True)), "tasks": rows}

    def run_schedules(self, current=None):
        current = current or datetime.now()
        if not self.settings.values.get("schedules_enabled", True):
            self.schedule_since = self.schedule_seen = current  # nothing is missed meanwhile
            return
        self.schedule_since, self.schedule_seen = schedules.counted_from(self.schedule_since, self.schedule_seen, current), current
        for row in self.settings.values.get("schedules") or []:
            state = self.schedule_state.get(row["id"]) or {}
            if schedules.due(row, current, self.schedule_since, schedules.moment(state.get("last"))):
                self.start_schedule(row, current=current)

    def start_schedule(self, row, manual=False, current=None):
        """Start a task now: in its own new chat, or in its chat once that chat is free."""
        state = self.schedule_state.setdefault(row["id"], {})
        state.update(last=(current or datetime.now()).replace(microsecond=0).isoformat(), error="")
        try:
            if row["target"] == "chat":
                session = self.sessions.get(row["session_id"])
                if session is None:
                    raise ValueError("The chat of this task is gone")
                if session["status"] != "idle":
                    queued = self.pending_schedules.setdefault(session["id"], [])
                    if row["id"] not in queued:
                        queued.append(row["id"])
                    return
                self.send_message({"id": session["id"], "text": row["prompt"], "scheduled": row["name"]})
                state["chat"] = session["id"]
            else:
                state["chat"] = self.schedule_chat(row)
        except Exception as exc:
            state["error"] = str(exc)[:300]
            if manual:
                raise
        finally:
            self.save_schedule_state()
            self.notify("schedules", self.schedules_view())

    def schedule_chat(self, row, **chosen):
        """A new chat for a task nobody typed just now (a schedule's, a watcher's); chosen: its model and permissions."""
        folder = str(row.get("folder") or "")
        temporary = not folder
        if folder and not Path(folder).is_dir():
            raise ValueError("The folder of this task is gone: " + folder)
        self.its_connection(chosen)
        project = temporary_folder() if temporary else folder
        session = self.store.create(project, self.settings.public())
        space = None if temporary else self.workspace_of(project=project)
        session.update(title=f"{row['name']} · {datetime.now():%Y-%m-%d %H:%M}", workspace_id=space["id"] if space else "")
        if temporary:
            session["temporary"] = True
        self.sessions[session["id"]] = session
        self.send_message({"id": session["id"], "text": row["prompt"], "scheduled": row["name"], **chosen})
        return session["id"]

    def flush_schedules(self, sid):
        """Tasks that waited for this chat start now, one per finished turn."""
        queued = self.pending_schedules.get(sid)
        session = self.sessions.get(sid)
        if not queued or not session or session["status"] != "idle":
            return
        identifier = queued.pop(0)
        if not queued:
            self.pending_schedules.pop(sid, None)
        row = next((row for row in self.settings.values.get("schedules") or [] if row["id"] == identifier), None)
        if row is not None and row.get("enabled", True):  # switched off while it waited: not started after all
            self.start_schedule(row)

    def bulk_action(self, args):
        """Several chats chosen in the sidebar: archived, pinned, moved or put in the trash at
        once. A chat that is busy is left as it is and named in the answer."""
        action = str(args.get("action", ""))
        if action not in BULK_ACTIONS:
            raise ValueError("Unknown action")
        identifiers = [str(row) for row in (args.get("ids") or [])[:500] if str(row) in self.sessions]
        target = str(args.get("workspace", ""))
        if action == "move" and target and not any(row["id"] == target for row in self.settings.values["workspaces"]):
            raise ValueError("Unknown workspace")
        done, skipped = [], []
        for sid in identifiers:
            session = self.sessions[sid]
            if action == "trash":
                try:
                    self.require_idle(session)
                    if session.get("background_running"):
                        raise ValueError("background")
                except ValueError:
                    skipped.append(sid)
                    continue
                self.store.save(session)
                self.trash_session(session)
                done.append(sid)
                continue
            if action in {"archive", "unarchive"}:
                session["archived"] = action == "archive"
            elif action in {"pin", "unpin"}:
                session["pinned"] = action == "pin"
            else:
                session["workspace_id"] = target
            self.mark(session)
            done.append(sid)
        self.publish_dirty()
        self.flush()
        return {"sessions": self.summaries(), "done": done, "skipped": skipped}

    def fork_session(self, args):
        """A new chat from one message: the history up to it, with the engine's memory of it.
        From an answer, everything up to that answer; from one of the user's own messages, what
        came before it, with that message waiting in the new chat's field to be changed and
        sent. The original chat stays as it is."""
        source = self.session(args["id"])
        messages = source["messages"]
        index = next((i for i, row in enumerate(messages) if row["id"] == args.get("message_id")), None)
        if index is None:
            raise ValueError("Message no longer exists")
        row = messages[index]
        if row["role"] == "assistant" and not row.get("complete"):
            raise ValueError("Wait for this answer to finish")
        if row["role"] == "assistant":
            kept, draft = deepcopy(messages[:index + 1]), None
        else:
            kept = deepcopy(messages[:index])
            draft = {"text": row.get("text", ""), "attachments": row.get("attachments") or []}
        # Nothing in the copy is still running, even when the original chat is.
        for message in kept:
            for block in message.get("blocks") or []:
                if block.get("state") == "running":
                    block["state"] = "interrupted"
            if message["role"] == "assistant":
                message["complete"] = True
        child = self.store.create(source["project"], deepcopy(source.get("options") or {}))
        title = source.get("title") or self.settings.text("untitled")
        child.update(title=self.settings.text("forkTitle").replace("{title}", title)[:180], messages=kept,
                     workspace_id=source.get("workspace_id", ""), forked_from={"id": source["id"], "message_id": row["id"]},
                     description=self.settings.text("forkDescription").replace("{title}", title)[:120])
        if source.get("temporary"):
            child["temporary"] = True
        if source.get("worktree"):
            child["worktree"] = dict(source["worktree"])  # it works where that one does
        for key in ("mode", "picked"):
            if source.get(key):
                child[key] = dict(source[key])
        child.update({key: source[key] for key in ("program", "program_tools", "program_part") if key in source})
        if source.get("layers"):
            child["layers"] = {row["id"]: source["layers"][row["id"]] for row in kept if row["id"] in source["layers"]}
        # The copy goes on from the same requests: with the same tools the model server has them in its cache.
        child.update({key: source[key] for key in ("began", "own_model_tools", "watch_tools", "memory_terms", "shown_tool", "talk_tool") if key in source})
        child["stats"] = {key: source["stats"][key] for key in ("ctx_limit", "ctx_source", "model", "provider", "reasoning")
                          if key in (source.get("stats") or {})}
        runtime, origin = self.settings.directory / "runtime" / child["id"], self.settings.directory / "runtime" / source["id"]
        # Full tool outputs the copied steps point to, so they still open.
        wanted = set()
        for message in kept:
            for block in message.get("blocks") or []:
                files = [block.get("output")] + list(block.get("media") or [])
                wanted.update(str(row.get("id")) for row in files if isinstance(row, dict) and row.get("id"))
        for name in wanted:
            path = origin / "outputs" / name
            if re.fullmatch(r"[a-f0-9]{32}\.(txt|png|jpg|webp|gif)", name) and path.is_file():
                (runtime / "outputs").mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, runtime / "outputs" / name)
        whole = index == len(messages) - 1 and row["role"] == "assistant" and (origin / "memory.json").is_file()
        if whole:
            # The branch starts from the newest answer: the engine's own memory, as it is.
            runtime.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin / "memory.json", runtime / "memory.json")
        else:
            atomic_json(runtime / "memory.json", transfers.edited_memory(kept))
        child["updated"] = now()
        self.sessions[child["id"]] = child
        self.store.save(child)
        if draft:
            self.store.save_draft(child["id"], draft)
            draft = {**draft, "points": page_points.returned(row.get("points"))}  # the page keeps them, as it does pasted pictures
        self.mark(child, True)
        return {"session": child, "sessions": self.summaries(), "draft": draft}

    @staticmethod
    def needs_restart(running, wanted):
        def stable(options):
            return {key: value for key, value in (options or {}).items() if key not in LIVE_OPTIONS}
        return stable(running) != stable(wanted)

    @classmethod
    def same_engine(cls, running, wanted) -> bool:
        """Whether a running engine does for these options, told at most another permission mode."""
        return not cls.needs_restart({**(running or {}), "permission_mode": wanted.get("permission_mode")}, wanted)

    def continue_answer(self, args):
        session = self.session(args["id"])
        self.require_idle(session)
        last = session["messages"][-1] if session["messages"] else {}
        if not (last.get("interrupted") or last.get("cancelled") or last.get("ended_as") == "length"):
            raise ValueError("The latest answer was not interrupted")
        with self.set_aside(session, "continue", cut=False):
            return self.continue_last(session, args)

    def continue_last(self, session, args):
        last = session["messages"][-1]
        asked = next((row for row in reversed(session["messages"]) if row["role"] == "user"), {})
        request = page_points.content(asked)
        partial = "\n\n".join(block["text"] for block in last.get("blocks", []) if block["type"] == "content")
        # The answer resumes in place, so the reader sees one reply instead of two fragments.
        last["blocks"] = [block for block in last.get("blocks", [])
                          if block["type"] != "error" and block.get("key") not in {"answerCut", "contextTooLong", "serverNotSent"}]
        for key in ("interrupted", "cancelled", "ended_as"):
            last.pop(key, None)
        last["complete"] = False
        prompt = transfers.request(asked)
        if partial:
            # Where the answer stood: what the continuation repeats at the seam is taken out at its end.
            written = [index for index, block in enumerate(last["blocks"]) if block["type"] == "content"]
            last["continued"] = {"block": written[-1], "length": len(last["blocks"][written[-1]]["text"])}
            # The answer so far is in the conversation already; its last lines only show the place.
            prompt = ("Your previous answer was stopped before it was finished. Continue it from the exact place where "
                      "it stops: your first words are the ones that come next, even in the middle of a sentence. Begin "
                      "with a whole word: if the answer stops in the middle of a word, write that word in full. Do "
                      "not repeat what is already written, do not start again from the beginning, and add no heading, "
                      "note or mark about the interruption: write only the continuation.\n\n"
                      f"The request was:\n{request[:4000]}\n\nThe answer so far ends with:\n{partial[-600:]}")
        return self.send_message({**args, "text": prompt or "Continue.", "continuation": True})

    def live_tools(self, args):
        """Refresh tool data from a running chat, or from a hidden engine when there is none."""
        session = self.sessions.get(args.get("id"))
        process = self.processes.get(session["id"]) if session else None
        server = str(args.get("server", ""))
        if process is None or self.process_options[session["id"]].get("configuration_revision") != self.configuration_revision:
            self.start_probe([server] if server else None)
            return {"probe": True}
        process.send({"type": "mcp_control", "server": server})
        return {"probe": False}

    def server_renamed(self, rename):
        """Where else a server of tools is kept by its name: the profiles, the schemes with their chats, the
        tools it was seen with, and what the user let those tools be."""
        for row in self.settings.values["settings_profiles"]:
            if row["values"].get("mcp_enabled"):
                row["values"]["mcp_enabled"] = rename.enabled(row["values"]["mcp_enabled"])
        self.schemes.renamed(rename)
        if rename.was in self.tool_cache["mcp"]:
            self.tool_cache["mcp"][rename.name] = self.tool_cache["mcp"].pop(rename.was)
            atomic_json(self.settings.directory / "tool_catalog.json", self.tool_cache)
        from agent_sim.mcp_client import tool_prints
        try:
            tool_prints.renamed(rename.was, rename.name)
        except OSError:
            pass  # kept anew when the server starts
        self.notify("schemes", self.schemes.public())
        self.notify("mcp_renamed", {"was": rename.was, "name": rename.name})

    def load_tool_cache(self):
        try:
            data = json.loads((self.settings.directory / "tool_catalog.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        return {"builtins": data.get("builtins", []), "mcp": data.get("mcp", {})}

    def remember_tools(self, catalog, replace_builtins=True):
        """The tool list is global, so Settings can show it before any chat has started."""
        if replace_builtins and catalog.get("builtins"):
            self.tool_cache["builtins"] = catalog["builtins"]
        for row in catalog.get("mcp", []):
            # One that a chat has only begun to start stays what it last was.
            if not row.get("owned") and row.get("status") not in {"starting", "restarting"}:
                self.tool_cache["mcp"][row["name"]] = {key: row.get(key) for key in ("status", "error", "tools")}
        atomic_json(self.settings.directory / "tool_catalog.json", self.tool_cache)
        self.notify("tools", self.tool_cache)
        if self.tool_cache.get("builtins") and self.schemes.waiting:
            QTimer.singleShot(0, self.schemes.tools_known)

    def catalog(self):
        found, own, idle = self.settings.catalog(), self.own_servers.state(), self.own_servers.idle()
        found["mcp"] = [{**row, "coming": row["bundled"] and row["name"] in own["coming"]}  # what it runs on is being installed
                        for row in found["mcp"] if not row["bundled"] or row["name"] not in idle]
        return {**found, "tools": self.tool_cache, "probing": self.probe is not None, "own_servers": own}

    def start_probe(self, servers=None):
        """A short-lived engine with no chat attached; it only reports what tools exist."""
        if self.probe is not None:
            if servers:
                self.probe_queue.append(servers)
            return
        options = self.worker_options()
        project = self.settings.values.get("default_project")
        if not project or not Path(project).is_dir():
            project = str(self.settings.directory)
        options["mcp_ask_all"] = True  # what they offer now, not what they offered last time
        if servers:
            options.update(use_mcp=True, mcp_enabled=servers)
        runtime = self.settings.directory / "runtime" / "probe"
        folders.remove(runtime)
        process = AgentProcess({"project": project}, options, runtime, self.settings.api_key(), self)
        self.probe = process
        self.notify("probe", True)

        def received(event):
            if event["type"] == "tool_catalog" and isinstance(event.get("payload"), dict):
                self.remember_tools(event["payload"], replace_builtins=not servers)
                process.stop_later()
            elif event["type"] == "error":
                self.notify("probe_error", str(event.get("payload", "")))

        def finished():
            process.deleteLater()
            self.probe = None
            self.notify("probe", False)
            if self.probe_queue:
                self.start_probe(self.probe_queue.pop(0))

        process.event.connect(received)
        process.exited.connect(finished)

    def edit_message(self, args):
        session = self.session(args["id"])
        self.require_idle(session)
        messages = deepcopy(session["messages"])
        index = next((i for i, row in enumerate(messages) if row["id"] == args["message_id"]), None)
        if index is None:
            raise ValueError("Message no longer exists")
        resend = cut = again = None
        gone = []  # what leaves the chat was paid for all the same
        if args.get("delete"):
            gone = [messages[index]]
            del messages[index]
        else:
            text = str(args["text"]).strip()
            if not text or len(text) > 250000:
                raise ValueError("Enter a message shorter than 250,000 characters")
            row = messages[index]
            if args.get("resend"):
                if row["role"] == "assistant":
                    raise ValueError("Only your own messages can be sent again")
                again = self.sent_with(session, row)
                # The engine's own memory is cut at this message, not rebuilt from the chat.
                same = sum(1 for other in messages[index + 1:] if other["role"] == "user" and other.get("text") == row.get("text"))
                cut = (row.get("text"), same)
                # What followed answered the old text, so it no longer belongs to this chat.
                gone = messages[index:]
                del messages[index:]
                resend = text
            elif row["role"] == "assistant":
                blocks = row["blocks"]
                insert_at = next((i for i, block in enumerate(blocks) if block["type"] == "content"), len(blocks))
                row["blocks"] = [block for block in blocks if block["type"] != "content"]
                row["blocks"].insert(insert_at, {"type": "content", "text": text})
            else:
                row["text"] = text
                row["attachments"] = []
        self.end_work(session, args)
        if resend is None:
            self.drop_retry(session)
            self.rewind_memory(session, messages)
            self.keep_figures(session, gone)
            session["messages"] = messages
            session["updated"] = now()
            self.mark(session, True)
            self.layers.said({args["message_id"]: "" if args.get("delete") else text})
            return session
        with self.set_aside(session, "edit", resend):
            self.rewind_memory(session, messages, cut)
            self.keep_figures(session, gone)
            session["messages"] = messages
            sent = self.send_message({"id": session["id"], "text": resend, "attachments": again["attachments"], "model": args.get("model"),
                                      "permission_mode": args.get("permission_mode"), "layer": gone[0].get("layer")}, again["again"])
        self.layers.said({row["id"]: "" for row in gone if row["role"] == "user"})
        return sent

    @staticmethod
    def keep_figures(session, gone):
        """The tokens, time and price of answers that leave the chat stay in its sums."""
        rows = chat_stats_service.cut_rows(gone)
        if rows:
            session["cut_answers"] = [*(session.get("cut_answers") or []), *rows][-1000:]

    # Answers written again, and their variants --------------------------------------------------
    VARIANT_KEYS = ("blocks", "at", "ended", "elapsed", "usage", "turn_files", "turn_files_partial", "interrupted", "cancelled", "complete",
                    "reverted", "ended_as", "model", "model_id", "facts", "memory", "commands_followed", "turn_beyond", "points_after")

    @classmethod
    def variant_of(cls, answer):
        return {key: deepcopy(answer[key]) for key in cls.VARIANT_KEYS if key in answer}

    def rewind_memory(self, session, messages, cut=None):
        """The engine goes on from these messages. cut: (text, how many later messages say the
        same) of the user's message the chat is cut at, to be sent again; the engine's own memory is
        then cut there, and what came before stays as the model server has it in its cache. Without
        it, or when the engine holds no such message, the memory is rebuilt from the chat."""
        memory = self.settings.directory / "runtime" / session["id"] / "memory.json"
        edited = transfers.edited_memory(messages)
        # The old engine archive must not silently reintroduce edited text.
        archive = [memory.parent / "core" / name for name in ("conversation.json", "history.jsonl")]
        aside = self.aside.get(session["id"])

        def write():
            if aside is not None:
                aside["files"] = {path: path.read_bytes() if path.is_file() else None for path in (memory, *archive)}
            kept = transfers.cut_memory(memory, *cut) if cut else None
            atomic_json(memory, kept or edited)
            for path in archive:
                path.unlink(missing_ok=True)
        self.replace_process(session["id"], write)

    def regenerate(self, args):
        """The last answer, written again from the same request. With "keep earlier answers" on
        (Settings -> Appearance) the old one stays as a variant to come back to."""
        session = self.session(args["id"])
        self.require_idle(session)
        messages = session["messages"]
        if not messages or messages[-1]["role"] != "assistant":
            raise ValueError("Only the last answer can be written again")
        asked = next((index for index in range(len(messages) - 2, -1, -1) if messages[index]["role"] == "user"), None)
        if asked is None:
            raise ValueError("There is no message this answer replied to")
        old, request = messages[-1], messages[asked]
        again = self.sent_with(session, request)
        variants = []
        if self.settings.values.get("answer_variants", True):
            variants = deepcopy(old.get("variants") or [])
            variants.insert(min(len(variants), old.get("variant_index", len(variants))), self.variant_of(old))
        self.end_work(session, args)
        with self.set_aside(session, "again"):
            self.rewind_memory(session, messages[:asked], (request.get("text"), 0))
            if not variants:
                self.keep_figures(session, [old])
            session["messages"] = messages[:asked + 1]
            session["regenerating"] = {"after": request["id"], "variants": variants}
            return self.send_message({"id": session["id"], "text": request.get("text") or "", "continuation": True,
                                      "attachments": again["attachments"], "model": args.get("model"),
                                      "permission_mode": args.get("permission_mode")}, again["again"])

    def keep_variants(self, session):
        """The new answer of "answer again" holds the earlier ones."""
        pending = session.pop("regenerating", None)
        if not pending or not pending.get("variants"):
            return
        ids = [row["id"] for row in session["messages"]]
        if pending["after"] not in ids:
            return
        answer = next((row for row in session["messages"][ids.index(pending["after"]) + 1:] if row["role"] == "assistant"), None)
        if answer is not None:
            answer["variants"] = pending["variants"]
            answer["variant_index"] = len(pending["variants"])

    def choose_variant(self, args):
        """Another variant of the last answer becomes the answer the chat goes on from."""
        session = self.session(args["id"])
        self.require_idle(session)
        answer = session["messages"][-1] if session["messages"] else {}
        if answer.get("id") != args.get("message_id") or not answer.get("variants"):
            raise ValueError("Only the last answer's variants can be chosen")
        everyone = deepcopy(answer["variants"])
        everyone.insert(min(len(everyone), answer.get("variant_index", len(everyone))), self.variant_of(answer))
        index = int(args.get("index", -1))
        if not 0 <= index < len(everyone):
            raise ValueError("No such variant")
        self.end_work(session, args)
        chosen = everyone.pop(index)
        for key in self.VARIANT_KEYS:
            if key in chosen:
                answer[key] = chosen[key]
            else:
                answer.pop(key, None)
        answer["variants"], answer["variant_index"] = everyone, index
        self.rewind_memory(session, deepcopy(session["messages"]))
        session["updated"] = now()
        self.mark(session, True)
        return session

    def make_process(self, session, options, after=None):
        if not session.get("temporary"):
            self.follow(answer_checks.home(session))  # whichever way the chat began
        # On the fallback model, or a scheme block's own one, the engine gets that model's key,
        # not the main server's.
        chosen = options.get("fallback_profile") or options.get("model_profile")
        key = external_models.keys(self.settings.values["external_agents"]).get(chosen, "") \
            if chosen else self.settings.connection_key(options.get("connection"))
        env_key = not chosen and bool(self.settings.environment_key(options.get("ollama_host")))
        process = AgentProcess(session, options, self.settings.directory / "runtime" / session["id"], key, self,
                               secrets={"env_key": env_key, "external_keys": external_models.keys(self.settings.values["external_agents"]),
                                        "search_keys": research.service_keys(self.settings.values["research_services"]),
                                        "render_key": self.settings.web_render_key(),
                                        **self.program_hub.secrets(options, session), **self.lock_desk.secrets(options, session)},
                               spare=self.ready.take_spare, after=after, terminal=self.terminals.of(options.get("terminal")))
        self.ready.prepare(NEXT_SPARE)  # the next chat's, once this one is up
        return process

    def start_process(self, session, options):
        options = self.lock_desk.place(self.program_hub.place(options, session), session)  # also where no message starts it (the browser's tab)
        return self.take_process(session, options, self.make_process(session, options, self.leaving.get(session["id"])))

    def take_process(self, session, options, process):
        self.processes[session["id"]] = process
        (session.get("stats") or {}).pop("mcp_wait", None)  # what an engine before it waited for
        self.undoing.pop(session["id"], None)
        self.process_options[session["id"]] = dict(options)
        self.terminals.chats[session["id"]] = options.get("terminal") or ""
        process.event.connect(lambda event, sid=session["id"], proc=process:
                              self.receive(sid, event) if self.processes.get(sid) is proc else None)
        process.exited.connect(lambda sid=session["id"], proc=process: self.process_exited(sid, proc))
        return process

    def background_done(self, session, payload):
        """A command the agent left running in the background ended after its answer: the next
        turn starts with the result (unless the user turned that off), once the chat is free."""
        text = str(payload.get("text") or "").strip()
        if not text:
            return
        if not self.settings.values.get("background_auto_continue", True):
            key = "backgroundSubagentDone" if payload.get("key") == "backgroundSubagentDone" else "backgroundDone"
            apply_event(session, {"type": "notice", "payload": {"key": key, "detail": payload.get("detail") or ""}})
            if session["status"] == "idle":
                apply_event(session, {"type": "turn_finished"})
            self.mark(session, True)
            return
        self.pending_background.setdefault(session["id"], []).append(text)
        self.flush_background(session["id"])

    def flush_steering(self, identifier):
        """The user's words the last turn did not take: they start the next one. They are in the
        chat already, so no second copy of the message is added."""
        session = self.sessions.get(identifier)
        rows = self.pending_steering.get(identifier)
        if not session or not rows or session["status"] != "idle":
            return
        self.pending_steering.pop(identifier, None)
        rows = [row if isinstance(row, dict) else {"id": None, "text": str(row)} for row in rows]
        delivered = {row["id"] for row in rows if row.get("id")}
        for message in session["messages"]:
            if message["id"] in delivered:
                message.pop("pending", None)  # on its way now: no longer taken back
                self.steering_files.pop(message["id"], None)
        try:
            self.send_message({"id": identifier, "text": "\n\n".join(row["text"] for row in rows), "continuation": True, "automatic": True})
        except Exception as exc:
            apply_event(session, {"type": "notice", "payload": f"Message not delivered: {exc}"})
            apply_event(session, {"type": "turn_finished"})
            self.mark(session, True)

    def flush_background(self, identifier):
        session = self.sessions.get(identifier)
        texts = self.pending_background.get(identifier)
        if not session or not texts or session["status"] != "idle":
            return
        self.pending_background.pop(identifier, None)
        try:
            self.send_message({"id": identifier, "text": "\n\n".join(texts), "automatic": True})
        except Exception as exc:
            apply_event(session, {"type": "notice", "payload": f"Background result not delivered: {exc}"})
            apply_event(session, {"type": "turn_finished"})
            self.mark(session, True)

    def background_task(self, session, task_id):
        task = next((row for row in session.get("background_tasks") or [] if row.get("id") == task_id), None)
        if task is None:
            raise ValueError("This background command is no longer listed")
        return task

    def background_output(self, session, task_id, limit=60000):
        """The end of a background command's output, read from its file in the chat's engine folder."""
        task = self.background_task(session, task_id)
        runtime = (self.settings.directory / "runtime" / session["id"]).resolve()
        path = Path(str(task.get("output") or ""))
        if not path.is_absolute() or not path.resolve().is_relative_to(runtime) or not path.is_file():
            return {"text": "", "size": 0, "missing": True}
        with path.open("rb") as source:
            source.seek(0, 2)
            size = source.tell()
            source.seek(max(0, size - limit * 4))
            text = source.read().decode("utf-8", errors="replace")[-limit:]
        return {"text": self.lock_desk.secret_desk.cover.part(session, text)[0], "size": size, "truncated": size > len(text.encode("utf-8"))}

    def stop_background(self, session, task_id):
        task = self.background_task(session, task_id)
        process = self.processes.get(session["id"])
        if task.get("status") != "running" or process is None:
            raise ValueError("This command is not running")
        process.write({"type": "background_stop", "task_id": task_id})
        apply_event(session, {"type": "notice", "payload": {"key": "backgroundStopped", "detail": task.get("label") or task_id}})
        if session["status"] == "idle":
            apply_event(session, {"type": "turn_finished"})
        self.mark(session, True)

    def notification_request(self, session, payload):
        """The agent's send_notification tool: the app sends it, so the bot token stays here."""
        process = self.processes.get(session["id"])

        def answer(value):
            if process is not None and self.processes.get(session["id"]) is process:
                process.write({"type": "answer", "id": payload.get("id"), "value": value})

        if self.lock_desk.quiet(session, "send_notification"):
            answer({"ok": False, "error": "The user closed this project: nothing of it goes out."})
            return
        text, fmt, silent = str(payload.get("text") or ""), str(payload.get("format") or "text"), bool(payload.get("silent"))
        title = f"Workroom Agent · {session.get('title') or self.settings.text('untitled')}"
        channels_told = self.channels.notify("agent", title, text, session, "low" if silent else "normal")
        if not self.settings.notifications_ready():
            if channels_told:
                self.last_notified[session["id"]] = time.time()
                answer({"ok": True, "channels": channels_told})
            else:
                answer({"ok": False, "error": "Notifications are turned off in Settings -> Notifications."})
            return
        self.last_notified[session["id"]] = time.time()
        token, chat = self.settings.telegram_token(), self.settings.values["telegram_chat_id"]
        task = Task(lambda: notifications.send(token, chat, text, fmt, silent))
        self.tasks.add(task)

        def done(value, error, task=task):
            self.tasks.discard(task)
            answer(value if error is None else {"ok": False, "error": error})

        task.signals.done.connect(done)
        self.pool.start(task)

    def notify_waiting(self, session, question):
        """The agent waits for the user and did not just say so itself: the app tells the phone."""
        values = self.settings.values
        if not (self.settings.notifications_ready() and values.get("notify_when_waiting", True)) or self.lock_desk.quiet(session, "Telegram"):
            return
        if time.time() - self.last_notified.get(session["id"], 0) < NOTIFIED_RECENTLY:
            return
        self.last_notified[session["id"]] = time.time()
        asking = question.get("kind") == "text"
        view = question.get("view") or {}
        detail = str(question.get("message") or "") if asking else str(view.get("title") or question.get("message") or "")
        lines = [self.settings.text("notifyAsked" if asking else "notifyApproval"),
                 f"{self.settings.text('notifyChat')}: {session.get('title') or self.settings.text('untitled')}"]
        if question.get("subagent_name"):
            lines.append(f"{self.settings.text('notifySubagent')}: {question['subagent_name']}")
        lines += ["", detail.strip()[:700]]
        if question.get("deadline"):
            lines += ["", self.settings.text("notifyDeadline").format(minutes=round(int(values.get("ask_user_timeout", 0)) / 60))]
        token, chat, text = self.settings.telegram_token(), values["telegram_chat_id"], "\n".join(lines)
        task = Task(lambda: notifications.send(token, chat, text))
        self.tasks.add(task)
        task.signals.done.connect(lambda _value, _error, task=task: self.tasks.discard(task))
        self.pool.start(task)

    def attention(self, session, kind, question=None):
        """The page shows a Windows notification for this when its window is not in front
        (Settings -> Notifications); a hidden chat's turn ending counts too."""
        if not question and self.screen.shows(session):
            return  # the answer is before the user, on the card over another program
        last = next((row for row in reversed(session["messages"]) if row["role"] == "assistant"), {})
        detail = ""
        if question:
            view = question.get("view") or {}
            detail = str(view.get("title") or question.get("message") or "") if kind == "approval" else str(question.get("message") or "")
        else:
            detail = next((block["text"] for block in reversed(last.get("blocks") or []) if block["type"] == "content"), "")
        failed = bool(not question and (last.get("interrupted") or last.get("cancelled")))
        self.notify("attention", {"kind": kind, "id": session["id"], "title": session.get("title") or "",
                                  "detail": " ".join(detail.split())[:300], "elapsed": last.get("elapsed") if not question else None,
                                  "failed": failed, "subagent": (question or {}).get("subagent_name") or ""})
        try:
            facts = "\n\n" + self.facts_line(last)["text"] if not question and last.get("facts") else ""
            self.channels.attention(session, "failed" if failed else kind, question, " ".join(detail.split())[:1500] + facts)
        except Exception as exc:  # a broken channel never stops the chat
            print("Channels: " + str(exc))

    def answer_url(self) -> str:
        """Where a channel's own server posts answers (the generic webhook): the app's webhook
        server, when it is on."""
        server = getattr(self, "webhooks", None)
        return server.answer_url() if server is not None else ""

    def run_task(self, function, done=None):
        """function on a pool thread; done(value, error) back on this one."""
        self.telegram_task(function, done)

    def telegram_task(self, function, done=None):
        task = Task(function)
        self.tasks.add(task)

        def finished(value, error, task=task):
            self.tasks.discard(task)
            if done is not None:
                done(value, error)

        task.signals.done.connect(finished)
        self.pool.start(task)

    def telegram_card(self, sid, qid, message, markup, key=None, label="question", photo=b""):
        """Send a question or an approval to the phone and remember which card it answers."""
        if self.lock_desk.quiet(self.sessions.get(sid), "Telegram"):
            return
        token, chat = self.settings.telegram_token(), self.settings.values["telegram_chat_id"]
        self.last_notified[sid] = time.time()
        self.replies.watch(token, chat)

        def done(value, error):
            if error is None and value.get("ok") and value.get("message_id"):
                self.telegram_questions[value["message_id"]] = (sid, qid)
                self.replies.watch(token, chat)  # another card closing meanwhile may have paused it
                if key in self.telegram_buttons:
                    self.telegram_buttons[key]["message_id"] = value["message_id"]
                if not self.question_open(sid, qid):
                    self.forget_telegram_question(qid)  # answered in the app meanwhile
            else:
                self.telegram_buttons.pop(key, None)
                self.telegram_error = str(error or value.get("error") or "")
                print(f"Telegram {label}: " + self.telegram_error)

        self.telegram_task(lambda: notifications.send(token, chat, message, reply_markup=markup, **({"photo": photo} if photo else {})), done)

    def card_heading(self, session, question, title_key):
        text = self.settings.text
        # An action shown once asks under its own name, not as the chat's agent.
        first = text("shownAsks").format(name=question["shown_name"]) if question.get("shown_name") else text(title_key)
        lines = [first, f"{text('notifyChat')}: {session.get('title') or text('untitled')}"]
        if question.get("subagent_name"):
            lines.append(f"{text('notifySubagent')}: {question['subagent_name']}")
        return lines

    def ask_by_telegram(self, session, question):
        """The agent's question goes to the phone as a message to reply to; the reply is the answer.
        Answers the agent offered come as buttons under it: one tap answers."""
        values, text = self.settings.values, self.settings.text
        options = [str(row) for row in question.get("options") or []][:8]
        lines = self.card_heading(session, question, "telegramQuestion")
        lines += ["", str(question.get("message") or "").strip()[:3000], "", text("telegramOptionsHint" if options else "telegramReplyHint")]
        if question.get("deadline"):
            lines.append(text("notifyDeadline").format(minutes=round(int(values.get("ask_user_timeout", 0)) / 60)))
        sid, qid, key = session["id"], question.get("id"), None
        if question.get("shown") and self.telegram_group():
            lines[-1], markup = text("telegramGroupNoAnswer"), None
        elif options:
            key = secrets.token_urlsafe(6)
            self.telegram_buttons[key] = {"sid": sid, "qid": qid, "choices": options, "message_id": None}
            markup = notifications.buttons([[(option, f"q:{key}:{index}")] for index, option in enumerate(options)])
        else:
            markup = {"force_reply": True, "input_field_placeholder": text("telegramReplyPlaceholder")[:64]}
        self.telegram_card(sid, qid, "\n".join(lines), markup, key, photo=notifications.photo(question.get("picture")))

    def approval_later(self, sid, qid):
        session = self.sessions.get(sid)
        if session and self.question_open(sid, qid) and self.settings.telegram_approvals_ready():
            self.approve_by_telegram(session, session["question"])

    def approve_by_telegram(self, session, question):
        """An approval goes to the phone with two buttons. Only this card's buttons answer it,
        only from the user's own chat, and only while the card is open. One that is for the computer
        goes without buttons: the phone only hears of it."""
        text = self.settings.text
        view = question.get("view") or {}
        lines = self.card_heading(session, question, "telegramApproval") + ["", str(view.get("title") or "").strip()]
        rows = [row for row in view.get("rows") or [] if isinstance(row, (list, tuple)) and len(row) == 2][:10]
        lines += [f"{key}: {str(value)[:2500 if key == '$' else 400]}" for key, value in rows]
        if not rows:
            lines.append(str(question.get("message") or "").strip()[:2000])
        from .task_queue import change_lines, plan_text
        if change := change_lines(question, text=text):
            lines += ["", *change]
        if plan_text(question):
            lines += ["", plan_text(question)]  # a plan is approved as written, never unseen
        if at_computer(question):
            if not self.lock_desk.quiet(session, "Telegram"):
                token, chat = self.settings.telegram_token(), self.settings.values["telegram_chat_id"]
                message = "\n".join([*(line for line in lines if line is not None), "", text("phoneAnswerAtComputer")])
                self.last_notified[session["id"]] = time.time()
                self.telegram_task(lambda: notifications.send(token, chat, message))
            return
        sid, qid, key = session["id"], question.get("id"), secrets.token_urlsafe(6)
        self.telegram_buttons[key] = {"sid": sid, "qid": qid, "choices": None, "message_id": None}
        rule = self.always_here(session, question)
        if rule:
            lines += ["", text("channelAlwaysMeans").replace("{rule}", rule)]
        markup = notifications.buttons([[(text("telegramApprove"), f"a:{key}:y"), (text("telegramDeny"), f"a:{key}:n")],
                                        *([[(text("channelAlways"), f"a:{key}:{ALWAYS}")]] if rule else [])])
        self.telegram_card(sid, qid, "\n".join(line for line in lines if line is not None), markup, key, "approval")

    def question_open(self, sid, question_id):
        session = self.sessions.get(sid)
        return bool(session and (session.get("question") or {}).get("id") == question_id and sid in self.processes)

    def forget_telegram_question(self, question_id=None, sid=None):
        """One question, the questions of one chat, or (with neither) all of them. Their buttons
        leave the phone too, so a closed card cannot be answered there."""
        everything = question_id is None and sid is None
        self.telegram_questions = {message: (chat, qid) for message, (chat, qid) in self.telegram_questions.items()
                                   if not everything and qid != question_id and chat != sid}
        gone = [key for key, row in self.telegram_buttons.items()
                if everything or row["qid"] == question_id or row["sid"] == sid]
        token, chat = self.settings.telegram_token(), self.settings.values.get("telegram_chat_id", "")
        for key in gone:
            message = self.telegram_buttons.pop(key)["message_id"]
            if message and token and chat:
                self.telegram_task(lambda message=message: notifications.clear_buttons(token, chat, message))
        if not self.telegram_questions and not self.watchers.steps.waits_for_telegram():
            self.replies.pause()

    def telegram_reply(self, text, reply_to=None):
        token, chat = self.settings.telegram_token(), self.settings.values.get("telegram_chat_id", "")
        task = Task(lambda: notifications.send(token, chat, text, silent=True, reply_to=reply_to))
        self.tasks.add(task)
        task.signals.done.connect(lambda _value, _error, task=task: self.tasks.discard(task))
        self.pool.start(task)

    def telegram_status(self):
        """/status: the questions that wait for an answer now, one line each."""
        waiting = list(dict.fromkeys(self.telegram_questions.values()))
        if not waiting:
            return self.settings.text("telegramNoQuestion")
        lines = [self.settings.text("telegramStatus").format(count=len(waiting))]
        for sid, _qid in waiting:
            session = self.sessions[sid]
            card = session.get("question") or {}
            shown = str((card.get("view") or {}).get("title") or "") if card.get("kind") != "text" else ""
            question = (shown or str(card.get("message") or "")).strip().splitlines() or [""]
            lines.append(f"• {session.get('title') or self.settings.text('untitled')}: {question[-1][:150]}")
        return "\n".join(lines)

    def telegram_button(self, event):
        """A button under one of the app's messages: an answer the agent offered, or approve/deny."""
        text = self.settings.text
        kind, _, rest = str(event.get("button") or "").partition(":")
        if kind == "w":
            self.watchers.steps.telegram_button(rest, event)
            return
        key, _, choice = rest.partition(":")
        entry = self.telegram_buttons.get(key)
        token, callback = self.settings.telegram_token(), event.get("callback_id")
        value = label = None
        refusal = "telegramAnswerClosed"  # an old button, or its card was answered in the app
        if entry is not None and self.question_open(entry["sid"], entry["qid"]):
            question = self.sessions[entry["sid"]].get("question") or {}
            if at_computer(question):
                refusal = "phoneAnswerAtComputer"
            elif kind == "q" and entry["choices"] and question.get("kind") == "text" and choice.isdigit() \
                    and int(choice) < len(entry["choices"]):
                value = label = entry["choices"][int(choice)]
            elif kind == "a" and entry["choices"] is None and question.get("kind") != "text" and choice in {"y", "n"}:
                value, label = choice, text("telegramApproved" if choice == "y" else "telegramDenied")
            elif kind == "a" and choice == ALWAYS and (rule := self.always_here(self.sessions[entry["sid"]], question)):
                value, label = choice, text("alwaysSaved").replace("{rule}", rule)
        if value is None:
            self.telegram_task(lambda: notifications.answer_button(token, callback, text(refusal)))
            if entry is not None and not self.question_open(entry["sid"], entry["qid"]):
                self.forget_telegram_question(entry["qid"])
            return
        sid, qid = entry["sid"], entry["qid"]
        session = self.sessions[sid]
        said = text("shownAnswered" if question.get("shown") else "telegramAnswerSent")
        self.answer_from_afar(session, qid, value)
        notice = "telegramAnswered" if kind == "q" else ("telegramDeniedNotice" if value == "n" else "telegramApprovedNotice")
        apply_event(session, {"type": "notice", "payload": {"key": notice, "detail": label[:300]}})
        self.mark(session, True)
        self.forget_telegram_question(qid)
        self.telegram_task(lambda: notifications.answer_button(token, callback, said))
        self.telegram_reply("✓ " + label, event.get("message_id"))

    def telegram_received(self, event):
        """A message to the bot while a question waits: it answers that question. A button
        press answers the card it was sent with."""
        if event.get("error"):
            self.telegram_error = str(event["error"])
            print("Telegram replies: " + self.telegram_error)
            return
        self.telegram_error = ""
        if not (self.settings.telegram_answers_ready() or self.settings.telegram_approvals_ready()):
            self.forget_telegram_question()
            return
        self.telegram_questions = {message: pair for message, pair in self.telegram_questions.items() if self.question_open(*pair)}
        if event.get("button") is not None:
            self.telegram_button(event)
            return
        text = str(event.get("text") or "").strip()
        command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        if command and command != "/skip":
            # A command is never an answer: Telegram itself sends /start when the bot is first opened.
            self.telegram_reply(self.telegram_status() if command == "/status" else self.settings.text("telegramHelp"),
                                event.get("message_id"))
            return
        target = self.telegram_questions.get(event.get("reply_to"))
        if target is None and event.get("reply_to") is None and len(set(self.telegram_questions.values())) == 1:
            target = next(iter(self.telegram_questions.values()))
        if target is None:
            key = ("telegramWhichQuestion" if len(set(self.telegram_questions.values())) > 1
                   else "telegramAnswerClosed" if event.get("reply_to") else "telegramNoQuestion")
            self.telegram_reply(self.settings.text(key), event.get("message_id"))
            if not self.telegram_questions and not self.watchers.steps.waits_for_telegram():
                self.replies.pause()
            return
        sid, qid = target
        session = self.sessions[sid]
        if (session.get("question") or {}).get("kind") != "text":
            # Words are never an approval: only its two buttons are.
            self.telegram_reply(self.settings.text("telegramUseButtons"), event.get("message_id"))
            return
        question = session["question"]
        if question.get("shown") and (event.get("stranger") or self.telegram_group()):
            self.telegram_reply(self.settings.text("telegramGroupNoAnswer"), event.get("message_id"))
            return
        if question.get("shown") and question.get("options"):
            # An action asks to be let go on: a button says so, words do not, and the question goes on waiting.
            self.telegram_reply(self.settings.text("shownPickButton"), event.get("message_id"))
            return
        answer = text
        if command == "/skip" or answer == "-":
            answer = ""  # the agent hears that the user chose not to answer
        kept = self.unsaid(session, answer)
        self.answer_from_afar(session, qid, answer)
        apply_event(session, {"type": "notice", "payload": {"key": "telegramAnswered", "detail": kept[:300]}})
        self.mark(session, True)
        self.forget_telegram_question(qid)
        self.telegram_reply(self.settings.text("shownAnswered" if question.get("shown") else "telegramAnswerSent"), event.get("message_id"))

    def telegram_group(self) -> bool:
        """A group's ID: nobody in it can be told for the person, so nobody lets an action go on there."""
        return str(self.settings.values.get("telegram_chat_id") or "").startswith("-")

    def answer_from_afar(self, session, question_id, value) -> bool:
        """An answer from Telegram, a channel or the phone: to the chat's agent, or to an action that asked in its place.
        False: it is not one of that question's answers, and the question stays."""
        taken = self.shown.answered(question_id, value)
        if taken is None and value == ALWAYS and self.always_here(session, session.get("question") or {}):
            self.allow_lasting({"id": session["id"], "question_id": question_id, "where": "project"})
        elif taken is None:
            self.processes[session["id"]].write({"type": "answer", "id": question_id, "value": value})
        return taken is not False

    @staticmethod
    def unsaid(session, value) -> str:
        """What the chat keeps of an answer: of a one-time code and of what an action writes into a page, nothing."""
        question = session.get("question") or {}
        return "•••" if question.get("secret") or question.get("shown") and not question.get("options") else str(value)

    def say_everywhere(self, kind, title, text, session=None):
        """The end of something nobody watches: to the channels and to Telegram, where they want to hear of it."""
        self.channels.notify(kind, title, text, session)
        if self.settings.notifications_ready() and not self.lock_desk.quiet(session, "Telegram"):
            token, chat = self.settings.telegram_token(), self.settings.values["telegram_chat_id"]
            self.telegram_task(lambda: notifications.send(token, chat, f"{title}\n\n{text}"))

    def expire_question(self, sid, question_id):
        """Nobody answered the agent's question in time: it goes on by itself (Settings -> Agent)."""
        session = self.sessions.get(sid)
        question = (session or {}).get("question") or {}
        process = self.processes.get(sid)
        if question.get("id") != question_id or question.get("kind") != "text" or process is None:
            return
        minutes = max(1, round(int(self.settings.values.get("ask_user_timeout", 0) or 60) / 60))
        process.write({"type": "answer", "id": question_id, "value": QUESTION_TIMEOUT.format(minutes=minutes)})
        apply_event(session, {"type": "notice", "payload": {"key": "questionTimedOut", "detail": f"{minutes} min"}})
        self.mark(session, True)

    def unattended(self, sid) -> bool:
        """A chat nobody watches: a webhook's run, a block of a scheme run without the user, or a script's task."""
        return sid in self.webhooks.runs or self.schemes.unattended(sid) or self.runs_alone(sid)

    def runs_alone(self, sid) -> bool:
        return any(viewer.run == sid and viewer.alone for viewer in self.viewers)

    def expire_approval(self, sid, question_id):
        """Nobody approved in time, in a run nobody watches: the action is denied and the run goes on;
        the chat and the channels say why."""
        session = self.sessions.get(sid)
        question = (session or {}).get("question") or {}
        process = self.processes.get(sid)
        if question.get("id") != question_id or question.get("kind") == "text" or process is None:
            return
        minutes = max(1, round(int(self.settings.values.get("unattended_approval_timeout", 0) or 60) / 60))
        process.write({"type": "answer", "id": question_id, "value": "n"})
        apply_event(session, {"type": "notice", "payload": {"key": "approvalTimedOut", "detail": f"{minutes} min"}})
        self.mark(session, True)
        title = f"Workroom Agent · {session.get('title') or self.settings.text('untitled')}"
        self.channels.notify("approval", title, self.settings.text("approvalTimedOut") + f" ({minutes} min)", session)

    def receive(self, identifier, event):
        session = self.session(identifier)
        if self.ready.holds(identifier, event):
            return
        if event["type"] == "turn_undone" or event["type"] == "worker_exit":
            self.undoing.pop(identifier, None)
        if event["type"] == "turn_undone":
            self.flush_background(identifier)  # what ended meanwhile
            return
        if identifier in self.undoing and event["type"] in OF_A_TURN:
            return
        if event["type"] == "worker_exit":
            self.settle(identifier)
        elif identifier in self.sent and (event["type"] == "turn_finished" or self.sent[identifier]["events"]):
            self.sent[identifier]["events"].append(event)  # an answer done before its message is settled
            return
        if self.terminal_host.request(identifier, event) or self.devices.engine(identifier, event):
            return
        if event["type"] == "mcp_forget":  # the agent made a server of its own: one of that name was another program
            permits, _draft = self.permits_without([str((event.get("payload") or {}).get("server") or "")], {})
            if permits:
                self.update_configuration(permits)
            return
        if event["type"] in {"spawn_session", "session_status", "proxy_list", *PROGRAM_TOOLS}:
            self.agent_request(session, event)
            return
        if event["type"] in TEAM_EVENTS:
            # A team block's ask_block, finish_scheme or helper (sim_gui/scheme_team.py).
            self.schemes.team_event(identifier, event)
            return
        if event["type"] == "scheme_ask":
            # A scheme block's ask_previous_block: the block before it answers, or the tool asks the user.
            payload = event.get("payload") or {}
            if not self.schemes.ask(identifier, {"id": payload.get("id"), "message": payload.get("question")}, tool=True):
                process = self.processes.get(identifier)
                alone = self.schemes.alone(identifier)  # nobody at the computer: the block decides itself
                if process:
                    process.write({"type": "answer", "id": payload.get("id"),
                                   "value": {"answer": alone} if alone else {"ask_user": True}})
            return
        if event["type"] == "notify_send":
            self.notification_request(session, event.get("payload") or {})
            return
        if event["type"] == "vision_refused":
            self.screen.refused(session)
            return
        if event["type"] in {"strong_help", "model_budget", "model_spent"}:
            self.help.request(session, event)
            return
        if event["type"] in {"library_search", "library_read", "library_list"}:
            self.library.request(session, event)
            return
        if event["type"] == "watch":
            self.watchers.agent(session, event)
            return
        if event["type"] in {"chat_talk", "chat_talk_cancel"}:
            self.talk.agent(session, event)
            return
        if event["type"] == "layer_write":
            self.layers.heard(session, event.get("payload") or {})
            return
        if event["type"] == "memory_used":
            self.memory.heard(session, event.get("payload") or [])
            return
        if event["type"] in lock_desk.EVENTS:
            self.lock_desk.event(session, event)
            return
        if event["type"] == "shown":
            self.shown.agent(session, event.get("payload") or {})
            return
        if event["type"] in {"own_models", "own_model_download"}:
            self.own_model.agent(session, event)
            return
        if event["type"] == "background_done":
            self.background_done(session, event.get("payload") or {})
            return
        if event["type"] == "context_breakdown":
            session["context_breakdown"] = event.get("payload") or {}
            self.mark(session)
            return
        if event["type"] == "chat_title":
            if self.settings.values["chat_titles"] and chat_titles.take(session, event.get("payload")):
                self.mark(session, True, full=False)
            return
        if event["type"] == "chat_named":  # by the agent, at the user's word: it stays as a title of the user's own
            if title := chat_titles.clean(event.get("payload")):
                chat_titles.rename(session, title)
                self.mark(session, True, full=False)
            return
        if event["type"] == "research_sources":
            # What the chat's research has read, noted and asked so far (the Sources tab).
            payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
            session["research"] = {**{key: max(0, int(payload.get(key) or 0)) for key in ("pages", "notes", "queries")},
                                   "version": int((session.get("research") or {}).get("version") or 0) + 1}
            self.mark(session)
            return
        if event["type"] == "permission_mode":
            # The engine changed the mode itself (a plan approved, the agent entered plan mode): the
            # chat's own mode follows, for its picker and for the messages the app sends by itself.
            mode = event.get("payload")
            if mode in {"default", "plan", "acceptEdits", "bypassPermissions"} and session["options"].get("permission_mode") != mode:
                session["options"]["permission_mode"] = mode
                if identifier in self.process_options:
                    self.process_options[identifier]["permission_mode"] = mode
                self.mark(session, True)
            return
        if event["type"] == "extra_cost":
            # A model call that ended after its turn (a subagent still at work): its price joins the
            # last answer's.
            answer = next((row for row in reversed(session["messages"]) if row["role"] == "assistant"), None)
            usd = (event.get("payload") or {}).get("usd")
            if answer is not None and isinstance(usd, (int, float)):
                usage = answer.setdefault("usage", {})
                usage["cost"] = round(float(usage.get("cost") or 0) + float(usd), 8)
                self.mark(session, full=answer is not session["messages"][-1])
            return
        if event["type"] == "extra_tokens":
            # The same for its tokens: in the last answer's sums, by who used them.
            answer = next((row for row in reversed(session["messages"]) if row["role"] == "assistant"), None)
            payload = event.get("payload") or {}
            if answer is not None and payload.get("who") in {"main", "helpers", "summaries"}:
                total = answer.setdefault("usage", {}).setdefault("all", {}).setdefault(payload["who"], {})
                for key in ("calls", "cached", "fresh", "written"):
                    total[key] = int(total.get(key) or 0) + int(payload.get(key) or 0)
                self.mark(session, full=answer is not session["messages"][-1])
            return
        if event["type"] == "turn_usage":
            # What this turn read and wrote: shown beside its answer.
            payload = event.get("payload") or {}
            answer = next((row for row in reversed(session["messages"]) if row["role"] == "assistant"), None)
            if answer is not None:
                answer["usage"] = {key: payload.get(key) for key in ("read", "written", "calls", "exact", "cache", "slips",
                                                                     "cost", "provider", "all", "switches")
                                   if key in ("read", "written", "calls", "exact") or payload.get(key) is not None}
                if isinstance(payload.get("tools"), int):
                    answer["usage"]["tools"] = payload["tools"]  # 0: the answer came without one tool call
                # The model that wrote it, for the statistics by model.
                model = (session.get("stats") or {}).get("model")
                if model:
                    answer["model"] = str(model)[:200]
                # The model's full id as the chat asked for it ("meta/muse-ember-1.1:free"); the name
                # above is the engine's short one, which OpenRouter's lists do not know.
                model_id = (session.get("options") or {}).get("model") or self.settings.values.get("model")
                if model_id:
                    answer["model_id"] = str(model_id)[:200]
                if answer["usage"].get("provider"):
                    self.add_precision(session, answer)
                self.mark(session)
            return
        if event["type"] == "steering_left":
            # Sent while the agent worked, but its turn ended first: the next turn starts with it.
            payload = event.get("payload") or {}
            texts, ids = payload.get("texts") or [], payload.get("ids") or []
            rows = [{"id": ids[index] if index < len(ids) else None, "text": str(text)}
                    for index, text in enumerate(texts) if str(text).strip()]
            if rows:
                self.pending_steering.setdefault(identifier, []).extend(rows)
            return
        if event["type"] == "steering_delivered":
            ids = set((event.get("payload") or {}).get("ids") or [])
            for message in session["messages"]:
                if message["id"] in ids:
                    message.pop("pending", None)
                    self.steering_files.pop(message["id"], None)
            self.mark(session, True)
            return
        if event["type"] == "steering_taken":
            payload = event.get("payload") or {}
            self.finish_take(str(payload.get("id") or ""), bool(payload.get("ok")))
            return
        if event["type"] == "subagent_steering":
            self.subagent_steering(session, event.get("payload") or {})
            return
        if event["type"] == "turn_files":
            # The files this turn changed with the file tools, with the engine's copies of them before.
            runtime = (self.settings.directory / "runtime" / identifier).resolve()
            files = []
            for row in (event.get("payload") or {}).get("files") or []:
                backup, moved = str(row.get("backup") or ""), str(row.get("moved") or "")
                if (backup and not Path(backup).resolve().is_relative_to(runtime)) or (moved and not agent_trash.is_in(moved)):
                    continue
                # No hash after: the turn deleted the file (a console command may), so putting it back
                # starts from no file at all.
                files.append({"path": str(row.get("path") or ""), "backup": backup,
                              "after_hash": str(row["after_hash"]) if row.get("after_hash") else None,
                              **({"command": True, "by": str(row.get("by") or "")[:2000]} if row.get("command") else {}),
                              **({"ignored": True} if row.get("ignored") else {}), **({"moved": moved} if moved else {}),
                              **({"folder": str(row["folder"])} if row.get("folder") else {})})
            answer = next((row for row in reversed(session["messages"]) if row["role"] == "assistant"), None)
            if answer is not None and (event.get("payload") or {}).get("followed"):
                answer["commands_followed"] = True
            beyond = [{"path": str(row.get("path") or "")[:1000], "why": str(row.get("why") or "")[:20]}
                      for row in (event.get("payload") or {}).get("beyond") or [] if isinstance(row, dict)]
            if answer is not None and beyond:
                answer["turn_beyond"] = beyond[:50]
            if answer is not None and files:
                answer["turn_files"] = files[-500:]
                # Copies missing for the turn's start, or more files than are kept: not revertible whole.
                answer["turn_files_partial"] = len(files) > 500 or (event.get("payload") or {}).get("complete") is False
                self.mark(session)
            self.tell_whose(session)
            return
        if event["type"] == "background_state":
            # Commands still running in the background keep this chat's engine alive.
            payload = event.get("payload") or {}
            session["background_running"] = int(payload.get("running") or 0)
            if isinstance(payload.get("tasks"), list):
                session["background_tasks"] = [
                    {"id": str(row.get("id", ""))[:40], "label": str(row.get("label") or "")[:500],
                     "description": str(row.get("description") or "")[:120],
                     "status": str(row.get("status") or "")[:20], "started": row.get("started"), "ended": row.get("ended"),
                     "exit_code": row.get("exit_code"), "output": str(row.get("output") or "")[:1000], **({"serves": True} if row.get("serves") else {})}
                    for row in payload["tasks"][-BACKGROUND_SHOWN:] if isinstance(row, dict)]
            for message in session["messages"][-60:]:  # a check left in the background may have ended
                facts = message.get("facts") if message.get("role") == "assistant" else None
                if facts and (facts["running"] or any(check["result"] == "running" for check in facts["checks"])):
                    self.tell_facts(session, message)
            self.mark(session)
            return
        if event["type"] == "worker_exit":
            stale_background(session)
            self.program_hub.engine_gone(identifier)
        if event["type"] == "error" and NETWORK_ERROR.search(str(event.get("payload") or "")):
            self.network_failed[identifier] = str(event.get("payload") or "")[:300]
        elif event["type"] == "error":
            self.server_wait.said[identifier] = str(event.get("payload") or "")[:1000]
        if event["type"] == "question" and isinstance(event.get("payload"), dict):
            event["payload"].setdefault("asked", time.time())
            timeout = int(self.settings.values.get("ask_user_timeout", 0) or 0)
            if event["payload"].get("timeout"):
                event["payload"]["deadline"] = time.time() + int(event["payload"]["timeout"])
            elif event["payload"].get("kind") == "text" and timeout >= 60:
                event["payload"]["deadline"] = time.time() + timeout
                QTimer.singleShot(timeout * 1000, lambda sid=identifier, qid=event["payload"].get("id"): self.expire_question(sid, qid))
            elif event["payload"].get("kind") not in {"text", "program"} and self.unattended(identifier):
                # An approval in a run nobody watches: denied after a while, so the run never hangs. What
                # goes past a security program's checks waits for the user, however long.
                wait = int(self.settings.values.get("unattended_approval_timeout", 0) or 0)
                if wait >= 60:
                    event["payload"]["deadline"] = time.time() + wait
                    QTimer.singleShot(wait * 1000, lambda sid=identifier, qid=event["payload"].get("id"): self.expire_approval(sid, qid))
        if event["type"] == "ready":
            session["status"] = "idle" if session.pop("engine_only", False) or self.ready.is_warming(identifier) else "running"
        if event["type"] in {"ready", "turn_finished"}:
            self.aside.pop(identifier, None)  # the model is asked now
        elif identifier in self.aside and event["type"] == "error":
            self.aside[identifier]["error"] = str(event.get("payload") or "")
        elif identifier in self.aside and event["type"] == "worker_exit":
            # The engine did not start: nothing was asked, so nothing is lost for it.
            aside = self.put_back(session)
            self.network_failed.pop(identifier, None)
            self.notify("toast", aside.get("error") or self.settings.text("engineNotStarted"))
        if event["type"] in {"ready", "turn_finished", "worker_exit"}:
            self.fresh_sessions.discard(identifier)  # its first message reached the engine
        if event["type"] == "worker_exit" and session["status"] != "idle":
            self.queue.chat_gone(identifier)  # the engine ended in the middle of a queue's task
        writing = {"": being_written(session), **{key: being_written(row) for key, row in (session.get("subagents") or {}).items()}} \
            if event["type"] in {"turn_finished", "worker_exit", "subagent_status"} else {}
        started = (session.get("stats") or {}).get("turn_started")
        died = event["type"] == "worker_exit" and session["status"] in {"running", "waiting", "starting"}
        apply_event(session, event)
        if event["type"] == "tool_result" and session["messages"]:
            self.help.tool_done(session, next((block for block in reversed(session["messages"][-1].get("blocks") or []) if block["type"] == "tool"), {}))
        if event["type"] == "question" and (event.get("payload") or {}).get("source") == "loop_guard":
            self.help.loop(session)
        if died:
            self.lost_turn(session, started)
        if event["type"] == "subagent_status" and (session.get("goal") or {}).get("waiting"):
            # A subagent that was stopped starts no turn: the goal is not left waiting for one.
            QTimer.singleShot(1500, self, lambda sid=identifier: self.goal_after_turn(sid))
        for key, answer in writing.items():
            if answer:
                stamp_end(session if not key else session["subagents"][key], answer)
        if event["type"] in MESSAGE_EVENTS:
            stamp(session)
        elif event["type"] == "subagent_event" and isinstance((event["payload"].get("event") or {}), dict) \
                and event["payload"]["event"].get("type") in MESSAGE_EVENTS:
            stamp((session.get("subagents") or {}).get(event["payload"]["id"]) or {})
        if event["type"] == "telemetry" and isinstance(event.get("payload"), dict) and "llama_slots" in event["payload"]:
            self.llama_total = max(0, int(event["payload"]["llama_slots"] or 0))
            self.llama_totals[(self.process_options.get(identifier) or session.get("options") or {}).get("ollama_host") or ""] = self.llama_total
        if event["type"] == "question" and isinstance(event.get("payload"), dict):
            # A scheme block's question may go to the block that handed it the work first.
            text = event["payload"].get("kind") == "text"
            if not (text and self.schemes.ask(identifier, event["payload"])):
                alone = self.schemes.alone(identifier) if text else ""
                if alone and self.processes.get(identifier):
                    self.processes[identifier].write({"type": "answer", "id": event["payload"].get("id"), "value": alone})
                else:
                    self.question_to_user(session, event["payload"])
                    self.queue.chat_asked(identifier, event["payload"])
        if event["type"] == "turn_timeline":
            # What the turn's time went on (the "Turn timeline" tab): the last 20 turns.
            turn = event.get("payload") or {}
            rows = session.setdefault("timeline", [])
            index = next((i for i, row in enumerate(rows) if row.get("id") == turn.get("id")), None)
            if index is None:
                rows.append(turn)
            else:
                rows[index] = turn
            del rows[:-20]
            session.pop("timeline_version", None)  # chats of earlier versions
            self.mark(session)
            return
        if event["type"] == "goal_verdict":
            payload = event.get("payload") or {}
            self.goal_verdict(identifier, payload.get("id"), str(payload.get("verdict") or ""),
                              str(payload.get("reason") or ""), str(payload.get("error") or ""))
            return
        retrying = False
        if event["type"] == "turn_finished":
            self.tell_whose(session)
            self.note_window(session)
            continued = next((row for row in reversed(session["messages"]) if row.get("continued")), None)
            if continued is not None and mend_continuation(continued):
                self.anew(identifier)
            # What the agent added for the user at the answer's end (a suggested next message, a
            # choice): taken out of the text, kept on the answer (Settings -> Agent).
            answer = session["messages"][-1] if session["messages"] and session["messages"][-1]["role"] == "assistant" else None
            if answer is not None and answer_extras.apply(answer):
                self.anew(identifier)
        if event["type"] in {"turn_finished", "worker_exit"} and session["messages"] and session["messages"][-1]["role"] == "assistant":
            self.tell_facts(session, session["messages"][-1])
        if event["type"] == "turn_finished":
            failure = self.network_failed.pop(identifier, None)
            if failure:
                retrying = self.after_network_failure(session, failure)
            elif not session["messages"] or not session["messages"][-1].get("interrupted"):
                self.retries.pop(identifier, None)  # it went through
            refusal = self.server_wait.said.pop(identifier, "")
            if refusal and not failure:
                self.server_wait.refused(session, refusal)
        if event["type"] == "worker_exit":
            self.talk.engine_gone(identifier)
        if event["type"] == "turn_finished" and not retrying or event["type"] == "worker_exit":
            self.talk.turn_ended(session)
            self.layers.turn_ended(session)
        if event["type"] == "turn_finished" and not retrying and not self.pending_steering.get(identifier) \
                and not self.pending_background.get(identifier) and not self.goal_continues(session):
            # The project's check runs first (Settings -> Agent): the turn is over when it
            # passes, or when the fixes it allows are spent. Not on work its subagents are in the middle of.
            if self.agents_go_on(session) or not self.checks.begin(session) and not self.facts_back(session) and not self.help.turn_ends(session):
                self.turn_done(identifier)
        if event["type"] in {"question", "question_resolved", "worker_exit"}:
            self.schemes.asked(identifier, event["type"] == "question")  # a run's time is without what it waited
        if event["type"] == "question_resolved":
            self.queue.chat_resolved(identifier)
        if event["type"] == "question_resolved" and self.telegram_questions:
            self.forget_telegram_question((event.get("payload") or {}).get("id"))
        if event["type"] == "worker_exit" and self.telegram_questions:
            self.forget_telegram_question(sid=identifier)
        if event["type"] == "question_resolved" and self.channels.cards:
            self.channels.forget((event.get("payload") or {}).get("id"))
        if event["type"] == "worker_exit" and self.channels.cards:
            self.channels.forget(sid=identifier)
        if event["type"] == "worker_exit" and identifier in self.webhooks.runs:
            self.webhooks.finished(identifier, failed=True)
        if event["type"] == "worker_exit" and (session.get("scheme_block") or session.get("scheme_helper")):
            self.schemes.finished(identifier, failed=True)
        if event["type"] == "worker_exit" and identifier in self.agents_awaited:
            self.run_done(identifier, failed=True)
        if event["type"] == "subagent_status" and identifier in self.agents_awaited:
            QTimer.singleShot(1500, self, lambda sid=identifier: self.agents_gone(sid))
        if event["type"] == "subagent_status":
            self.layers.agent_began(session, event["payload"])
        if event["type"] in {"subagent_status", "subagent_event"}:
            self.agent_news(identifier, event["payload"]["id"])
        if event["type"] == "tool_catalog" and isinstance(event.get("payload"), dict):
            self.remember_tools(event["payload"])
        if event["type"] in {"tool_catalog", "telemetry"} and session["status"] == "running":
            self.tell_servers(session)
        if event["type"] == "turn_finished":
            self.shown.put_again()  # an action's question the turn's end has cleared, before the page sees its card go
        self.mark(session, event["type"] in {"question", "question_resolved", "turn_finished", "worker_exit",
                                            "tool_catalog", "mcp_state"}, full=False)
        if event["type"] in {"turn_finished", "worker_exit"}:
            self.shown.turn_ended(identifier)
        if event["type"] == "worker_exit":
            self.shown.engine_gone(identifier)
        if event["type"] == "turn_finished":
            QTimer.singleShot(0, self.trim_idle_processes)
            self.keep_variants(session)
            QTimer.singleShot(0, lambda sid=identifier: self.flush_background(sid))
            QTimer.singleShot(0, lambda sid=identifier: self.flush_steering(sid))
            QTimer.singleShot(0, lambda sid=identifier: self.flush_schedules(sid))
            if not retrying:  # a retried turn is checked when it ends
                QTimer.singleShot(0, lambda sid=identifier: self.goal_after_turn(sid))

    def tell_servers(self, session):
        """An answer names the MCP servers that did not start, since the agent works without their tools: each of them
        once while the app runs, and again when it breaks after it had come up or for another reason."""
        for row in (session.get("tool_catalog") or {}).get("mcp") or []:
            why = re.sub(r"\d+", "", row.get("error") or "")
            if row["status"] == "ready":
                self.servers_told.pop(row["name"], None)
            elif row["status"] == "failed" and not row.get("owned") and self.servers_told.get(row["name"]) != why:
                self.servers_told[row["name"]] = why
                apply_event(session, {"type": "notice", "payload": {"key": "mcpServerFailed", "detail": row["error"][:400], "params": {"name": row["name"]}}})

    # What a turn really did (Settings -> Agent, services/turn_facts.py) ----------------------
    def tell_facts(self, session, answer):
        """The facts of a finished answer, kept on it: the page, the channels, webhooks and schemes show them."""
        values = self.settings.values
        if not values.get("turn_facts") or not answer.get("complete"):
            return
        found = turn_facts.kept(session, answer, turn_facts.patterns_for(values.get("turn_facts_checks"), answer_checks.home(session)))
        if found == answer.get("facts"):
            return
        if found:
            answer["facts"] = found
        else:
            answer.pop("facts", None)
        self.mark(session, full=answer is not session["messages"][-1])

    def facts_line(self, answer) -> dict:
        return turn_facts.said(answer["facts"], self.settings.values.get("language"))

    def facts_back(self, session) -> bool:
        """The agent is told that its edits were not checked: once for each message of the user's."""
        values, answer = self.settings.values, session["messages"][-1] if session["messages"] else {}
        facts = answer.get("facts") or {}
        if not (values.get("turn_facts") and values.get("turn_facts_return") and facts) or session.get("facts_sent") \
                or answer.get("cancelled") or answer.get("interrupted") or (session.get("options") or {}).get("permission_mode") == "plan" \
                or not {"unchecked", "stale"} & {facts["state"], *facts["also"]}:
            return False
        session["facts_sent"] = True
        sid, text = session["id"], turn_facts.reminder(facts)

        def send():
            if self.sessions.get(sid) is not session or session["status"] != "idle":
                return  # the user wrote first
            try:
                self.send_message({"id": sid, "text": text, "automatic": True, "facts": True})
            except Exception as exc:  # the engine would not start: the turn is over as it is
                print(f"The agent was not told of its unchecked edits: {exc}")
                self.turn_done(sid)
        QTimer.singleShot(0, self, send)  # once this turn's end has been told to everyone
        return True

    def turn_done(self, identifier):
        """A turn is over with nothing more on its way (no retry, no message waiting, no goal going on,
        its project's check passed or given up): the user and whoever started the run are told."""
        session = self.sessions.get(identifier)
        if session is None:
            return
        self.see_points_again(session)
        self.attention(session, "finished")
        # A new answer in a chat the user is not looking at: a dot in the list until it is opened.
        if not self.looked_at(identifier) and not self.screen.shows(session) and self.settings.values.get("mark_unread", True):
            session["unread"] = True
        if self.agents_go_on(session):
            self.agents_awaited.add(identifier)
        else:
            last = session["messages"][-1] if session["messages"] else {}
            self.run_done(identifier, bool(last.get("interrupted") or last.get("cancelled")))
        self.mark(session)

    @staticmethod
    def agents_go_on(session) -> bool:
        """The agent has answered and its subagents still work: a report of theirs starts its next turn."""
        last = session["messages"][-1] if session["messages"] else {}
        return bool(agents_at_work(session)) and not last.get("interrupted") and not last.get("cancelled")

    def run_done(self, identifier, failed=False):
        """What a chat was started for is done: whoever started it is told, and may close its engine or go on with what it
        found. While subagents of it are at work it is not: they live in that engine, and a report of theirs starts a turn."""
        session = self.sessions[identifier]
        self.agents_awaited.discard(identifier)
        if identifier in self.webhooks.runs:
            self.webhooks.finished(identifier, failed)
        if session.get("scheme_block") or session.get("scheme_helper"):
            self.schemes.finished(identifier)
        self.queue.chat_finished(identifier)
        self.watchers.steps.chat_finished(identifier)
        for viewer in self.viewers:
            if viewer.run == identifier:
                viewer.run = None
                QTimer.singleShot(0, self, lambda viewer=viewer: viewer.send("c", to_json({"type": "run_done", "payload": {"id": identifier, "failed": failed}})))

    def agents_gone(self, identifier):
        """A subagent that was stopped starts no turn: nobody is left waiting for its report."""
        session = self.sessions.get(identifier)
        if identifier in self.agents_awaited and session and session["status"] == "idle" and not agents_at_work(session) \
                and not self.pending_background.get(identifier) and not self.pending_steering.get(identifier):
            if not self.checks.begin(session):
                self.run_done(identifier)

    def shown_places(self, session, args) -> str:
        """The answer to "show it on the page": the user's words with the places they marked."""
        marks = page_points.store(page_points.read(args.get("points")), self.settings.directory / "runtime" / session["id"] / "core" / "attachments", Path)
        see = bool((self.process_options.get(session["id"]) or {}).get("vision_enabled"))
        return str(args.get("value") or "")[:20000] + page_points.block(marks, see, asked=True) if marks else ""

    def see_points_again(self, session):
        """The places the user marked on a page, as they look once a turn has changed files (services/points.py)."""
        waiting, answer = page_points.unanswered(session["messages"]), session["messages"][-1] if session["messages"] else {}
        if not waiting or answer.get("role") != "assistant":
            return

        def seen(rows, error):
            if error is None and isinstance(rows, list) and any(row is answer for row in session["messages"]):
                answer["points_after"] = page_points.after(waiting, rows)
                self.mark(session, full=answer is not session["messages"][-1])
        runtime, pages = self.settings.directory / "runtime" / session["id"], page_points.pages(waiting)
        self.run_task(lambda: relay_request(runtime, "point_again", {"pages": pages}), seen)

    def trim_idle_processes(self):
        kept = self.schemes.team.busy_chats()  # a team run's chats keep their engines while it goes on
        idle = sorted((s for s in self.sessions.values() if s["status"] == "idle" and s["id"] in self.processes
                       and s["id"] not in kept
                       and not s.get("browser_connected") and not s.get("background_running")
                       and not agents_at_work(s)),
                      key=lambda s: s["updated"], reverse=True)
        for session in idle[2:]:
            self.replace_process(session["id"], patience=4000)  # a message sent meanwhile starts another engine

    def process_exited(self, identifier, process):
        if identifier in self.sessions:
            self.last_diagnostics[identifier] = process.diagnostics
            if self.processes.get(identifier) is process and self.sessions[identifier].get("background_running"):
                stale_background(self.sessions[identifier])
                self.mark(self.sessions[identifier], True)
        if self.processes.get(identifier) is process:
            self.processes.pop(identifier, None)
            self.process_options.pop(identifier, None)
            self.forget_terminals()
        process.deleteLater()

    def export_session(self, rpc, session):
        """Markdown or HTML to read and send; JSON to import into Workroom Agent again."""
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", session.get("title") or "").strip()[:60] or session["id"][:8]
        filters = {"markdown": self.settings.text("exportMarkdownFilter") + " (*.md)",
                   "html": self.settings.text("exportHtmlFilter") + " (*.html)",
                   "json": self.settings.text("exportJsonFilter") + " (*.json)"}
        path, chosen = QFileDialog.getSaveFileName(self.dialog_parent(), self.settings.text("exportSession"),
                                                   name + ".md", ";;".join(filters.values()), filters["markdown"])
        if not path:
            self.reply(rpc, None)
            return
        suffix = Path(path).suffix.lower()
        kind = {".md": "markdown", ".markdown": "markdown", ".html": "html", ".htm": "html", ".json": "json"}.get(suffix) \
            or next((key for key, label in filters.items() if label == chosen), "markdown")
        if not suffix:
            path += {"markdown": ".md", "html": ".html", "json": ".json"}[kind]
        session = deepcopy(session)  # it is read aside, and an agent may be writing in it
        self.background(rpc, lambda: self.write_export(session, Path(path), kind))

    def write_export(self, session, path, kind):
        """The file is read elsewhere, by others too: in place of the secrets it has the marks a model sees."""
        runtime = self.settings.directory / "runtime" / session["id"]
        mask = self.lock_desk.secret_desk.for_a_file(runtime, [self.settings.connection_key(session["options"].get("connection")),
                                                               *external_models.keys(self.settings.values["external_agents"]).values()])
        shown = without_secrets(session, mask)
        if kind == "json":
            memory = runtime / "memory.json"
            options = {key: value for key, value in shown["options"].items() if key not in {"mcp_overrides", "protected_key", "telegram_chat_id"}}
            atomic_json(path, {"format": "agent-sim-desktop", "version": 2, "session": {**shown, "options": options},
                               "outputs": transfers.export_outputs(session, Outputs(runtime), mask.text),
                               "memory": without_secrets(json.loads(memory.read_text(encoding="utf-8")), mask) if memory.exists() else None})
        else:
            labels = chat_export.labels_from(self.settings.text)
            path.write_text(chat_export.to_markdown(shown, labels) if kind == "markdown" else
                            chat_export.to_html(shown, labels, self.settings.values.get("language", "en")), encoding="utf-8")
        return {"path": str(path), "hidden": len(mask.take())}

    def import_project(self, suggestion=""):
        for candidate in (suggestion, self.new_folder()):
            if candidate and Path(candidate).is_dir():
                return candidate
        return QFileDialog.getExistingDirectory(self.dialog_parent(), "Project folder") or None

    def begin_import(self, rpc, project, loader):
        """Parsing and output files run off the UI thread; only the result touches SQLite."""
        if not project:
            self.reply(rpc, None)
            return
        identifier = uuid.uuid4().hex
        runtime = self.settings.directory / "runtime" / identifier

        def work():
            try:
                value = loader(Outputs(runtime))
                atomic_json(runtime / "memory.json", value.pop("memory"))
                return value
            except Exception:
                folders.remove(runtime)
                raise

        def finish(value):
            session = self.store.create(project, dict(self.settings.public()), identifier)
            stats = value.pop("stats", {})
            session.update(value)
            session["stats"].update(stats, ctx_limit=self.settings.values["model_context_tokens"])
            space = self.workspace_of(project=project)
            session["workspace_id"] = space["id"] if space else ""
            self.sessions[identifier] = session
            self.mark(session, True)
            return session

        self.background(rpc, work, finish)

    def import_cli(self, rpc, identifier):
        engine = self.settings.values["engine_path"]
        directory = cli_import.session_directory(engine, identifier)
        try:
            project = json.loads((directory / "session.json").read_text(encoding="utf-8")).get("project", "")
        except (OSError, ValueError):
            project = ""
        self.begin_import(rpc, self.import_project(project), lambda outputs: {
            **cli_import.load(directory, outputs), "source": {"kind": "cli", "id": identifier}})

    def import_file(self, rpc):
        path, _ = QFileDialog.getOpenFileName(self.dialog_parent(), "Import", "", "Workroom Agent (*.json *.jsonl);;All files (*)")
        if not path:
            self.reply(rpc, None)
            return
        source = Path(path)
        if source.stat().st_size > 96 * 1024 * 1024:
            raise ValueError("Import is limited to 96 MiB")
        engine = self.settings.values["engine_path"]
        archive = source.parent if (source.parent / "history.jsonl").is_file() else None
        if source.suffix.lower() == ".jsonl":
            if archive is None or source.name != "history.jsonl":
                raise ValueError("Choose history.jsonl from an agent_sim session folder")
            self.begin_import(rpc, self.import_project(), lambda outputs: {
                **cli_import.load(archive, outputs), "source": {"kind": "cli", "id": archive.name}})
            return
        data = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("The session export must be a JSON object")
        desktop = data.get("format") == "agent-sim-desktop"
        if not desktop and not isinstance(data.get("messages", data.get("history")), list):
            raise ValueError("Import requires an agent_sim memory dump")

        def load(outputs):
            if desktop:
                value = transfers.desktop_transcript(data, outputs)
                memory = data.get("memory")
                if not isinstance(memory, dict):
                    memory = transfers.edited_memory(value["messages"])
                value["memory"] = {**memory, "messages": transfers.saved_rows(memory)}
                return value
            # A dump is only compact memory. Its full log usually still exists on disk.
            directory = archive or cli_import.find_archive(data, engine)
            if directory is not None:
                return {**cli_import.load(directory, outputs, data), "source": {"kind": "cli", "id": directory.name}}
            messages = transfers.cli_transcript(data, outputs)
            return {"messages": messages, "title": source.stem, "memory": {**data, "messages": transfers.saved_rows(data)}}

        self.begin_import(rpc, self.import_project(), load)

    def chat_stats(self, args):
        """Settings -> Statistics: tokens, time and the server's cache over every chat."""
        if not self.settings.values.get("stats_page", True):
            raise ValueError("Statistics are switched off in Settings")
        return chat_stats_service.compute(list(self.sessions.values()), int(args.get("days") or 30),
                                          day=str(args.get("day") or "")[:10] or None,
                                          others=self.help.book.rows)

    def what_if(self, args):
        """The requests of a chat, of a project's chats or of all of them, counted for other prices
        (Settings -> Connection); without a choice, what there is to choose from."""
        from sim_gui.services import what_if
        scope = str(args.get("scope") or "")
        rows = list(self.sessions.values())
        if not scope:
            return what_if.choices(rows)
        if scope == "chat":
            rows = [self.session(args["id"])]
        elif scope == "project":
            rows = [row for row in rows if row.get("project") == args.get("project") and not row.get("temporary")]
        offers = [row for row in (args.get("offers") or [])[:300] if isinstance(row, dict)]
        return what_if.compute(rows, offers, int(self.settings.values.get("compact_trigger_percent") or 80) / 100)

    def close(self):
        self.power.close()
        self.own_servers.close()
        from sim_gui.services.proxy_relay import RELAY
        if self.door is not None:
            self.door.close()  # first of all: the engines take their time to end, and the consoles say at once what happens
        if self.served is not None:
            self.served.close()
        for sid in list(self.aside):
            self.put_back(self.sessions[sid])
        RELAY.close()
        self.flush_timer.stop()
        self.ui_timer.stop()
        self.storage_timer.stop()
        self.schedule_timer.stop()
        self.fallback_timer.stop()
        self.replies.close()
        self.channels.close()
        self.webhooks.close()
        self.schemes.close()
        self.terminal_host.close()
        self.shown.close()
        self.own_model.close()
        self.screen.close()
        self.servers.close()
        self.phone.close()
        self.library.close()
        self.watchers.close()
        self.study.close()
        for sid in list(self.checks.running):
            self.checks.forget(sid)
        self.probe_queue.clear()
        if self.probe is not None:
            self.probe.shutdown()
        self.ready.close()
        for process in [*self.leaving.values(), *self.processes.values()]:
            process.shutdown()
        self.devices.close()  # after the engines, whose tools use the same hub
        self.program_hub.close()
        self.layers.close()
        self.flush()
        self.pool.waitForDone(10000)
        self.drop_empty(self.folder_ahead)
        self.store.close()
