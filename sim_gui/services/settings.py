"""GUI overrides never modify the engine's config.ini or MCP configuration."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from .secrets import forget_key, protect, storage, unprotect
from . import connections, external_models, icons, kept_file, own_keys, providers, research, schedules, themes
from .skills import list_skills, test_dir
from agent_sim.core import server_packages
from .mcp import approval_rules, bundled_servers, configured_servers, is_own
from .wrong import Wrong
from sim_gui import i18n
from sim_gui.engine.model_gate import CLOSE_NOTE as THINKING_CLOSE, CUT_NOTE as THINKING_NOTE

ROOT = Path(__file__).resolve().parents[2]
# The engine is part of the repository and of every release: agent_sim/ beside sim_gui/.
DEFAULT_ENGINE = ROOT / "agent_sim"
# Up to 0.3 it was a folder of its own beside the app's; a path saved then means the built-in one.
OLD_ENGINE = ROOT.parent / "agent_sim"


def is_engine(path: Path) -> bool:
    return (path / "core" / "stream.py").is_file()


def built_in_engine() -> Path:
    """agent_sim/ of this repository or build; the sibling folder where only that one exists
    (an install laid out as before, with agent_sim/ beside agent_sim_gui/)."""
    if not is_engine(DEFAULT_ENGINE) and is_engine(OLD_ENGINE):
        return OLD_ENGINE
    return DEFAULT_ENGINE


def saved_engine(saved: str) -> Path:
    """The engine a settings file names: the built-in one when it names none, the old sibling
    folder or a folder that no longer holds an engine."""
    built_in = built_in_engine()
    if not saved:
        return built_in
    path = Path(saved)
    if not is_engine(path) or os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(OLD_ENGINE)):
        return built_in
    return path
DEFAULTS = {
    "engine_path": str(DEFAULT_ENGINE), "python_path": "", "theme": "light", "language": "en",
    "font_size": 15, "ui_scale": 100, "worktree_mode": "off", "default_project": "", "mode": "agent", "permission_mode": "default",
    "use_rag": False, "use_mcp": False, "mcp_enabled": [], "tools_memory": False,
    "persistent_memory": True, "deep_research": False, "visuals": True, "use_think": False,
    # Deep research (Settings -> Research): the profile in use, the user's own profiles and their edits
    # of the built-in ones, and their own search services (the keys are kept protected in each row).
    "research_profile": "general", "research_profiles": [], "research_services": [],
    # A notebook of the agent's own for each project, beside the one shared by all projects.
    "project_notebook": True,
    # Under an answer, a line with the notes it drew on.
    "memory_line": True,
    "skills_enabled": True, "plan_read": True, "context_compression_enabled": False,
    "full_tools_and_skills": True, "external_access_mode": "ask", "vision_enabled": True,
    "ollama_host": "", "model": "", "api_provider": "auto", "reasoning_effort": "medium",
    # With OpenRouter: how it picks the company that serves the model ("" its own balance, or by
    # throughput, price or latency), the companies to try first (their tags), and whether others may
    # take the request when those cannot (the request's `provider` object); zdr: only those who keep nothing of it.
    "openrouter_sort": "", "openrouter_order": [], "openrouter_fallbacks": True, "openrouter_zdr": False, "openrouter_attribution": True,
    "model_context_tokens": 200000, "max_tool_concurrency": 10,
    "embedded_browser": True, "browser_privacy": True, "interface_gpu": True, "composer_markdown": False, "composer_code_blocks": True,
    # A command the agent left running in the background ends after its answer: start the next turn with it.
    "background_auto_continue": True,
    # The user's own themes over the built-in light and dark ones (Settings -> Appearance).
    "custom_themes": [],
    # Following the system (theme "system"): the theme for its light look and for its dark one.
    "theme_light": "light", "theme_dark": "dark",
    "render_fps": 30, "project_instructions": False, "global_notebook": True, "notebook_confirm": False,
    "notebook_auto": False, "carry_tool_results": False, "tool_preamble": False, "context_auto": True,
    "change_card": True, "planning_enabled": True, "project_notes": True,
    # A message waits this long before it leaves, so an accidental Enter can be taken back.
    "send_delay_ms": 1000,
    # Seconds the model may send nothing (a long prompt, slow thinking) before a step gives up.
    "model_silence_timeout": 600,
    # Automatic compaction starts when the context reaches this share of what the model holds.
    "compact_trigger_percent": 80,
    # What every compaction keeps: the user's standing word on what a summary keeps in full and what
    # it shortens ("/compact <words>" says it for one compaction), and the messages a summary
    # replaces saved in full in the chat's folder, where the agent can search them.
    "compact_instructions": "", "compact_archive": True,
    # The user's own prompts and edits of the built-in ones; the built-ins ship with the locales.
    "custom_prompts": [], "hidden_prompts": [], "active_system_prompt": "",
    # The user's own slash commands (Settings -> Commands): a name, a text with places for what is
    # typed after it, and what the app does with the text (see sim_gui/services/commands.py).
    "custom_commands": [],
    # Model servers the app starts itself (Settings -> Model servers): a command, where it runs, the
    # address the server answers at (see sim_gui/services/model_servers.py). Kept by requests of
    # their own, and never carried in a settings file.
    "model_servers": [],
    "engine_ready": True,  # engines started while the message is typed (sim_gui/ready_engines.py)
    "key_host": "",  # the server the API key was entered for: it is sent to no other
    # Saved connections and the one in use (services/connections.py); the server a key in the environment is for.
    "connections": [], "connection": "", "env_key_host": "",
    # Other models the agent may hand a task to, each run as a subagent with its own server.
    "external_agents_enabled": False, "external_agents": [], "external_agents_can_ask": False,
    "external_agents_timeout": 600,
    # Where new skills go; the test folder lets them be checked before they reach a real one.
    "skills_install_target": "user", "skills_custom_path": "",
    # Sent with every model request; empty fields leave the server's defaults.
    "sampling": {}, "sampling_extra": "", "single_model_stream": True,
    "disabled_tools": [], "mcp_overrides": {}, "mcp_approvals": [],
    "permission_allow": [], "permission_ask": [], "permission_deny": [],
    # Allowed for good on cards ("Always"): {a project's folder, or "*" for any of them: [run_command(...), edit_file(...)]}; and whether the
    # commands that only look run without a question (agent_sim/core/only_looks.py).
    "permission_projects": {}, "permission_looks": False,
    # The computer does not fall asleep by itself while an agent works (sim_gui/power.py).
    "keep_awake": True,
    # Addresses on this computer or the local network the agent's internet tools reach without
    # asking: host, host:port, [IPv6]:port or a network such as 192.168.1.0/24.
    "web_allow_hosts": [],
    "workspaces": [], "active_workspace": "", "collapsed_workspaces": [],
    "pinned_panels": [], "shortcuts": {}, "own_shortcuts": [],
    "subagents_enabled": False, "subagents_allow_mcp": False, "subagents_allow_tools": True,
    "subagents_can_ask": False, "subagents_permission_mode": "inherit", "subagents_max_concurrent": 2,
    # Model calls one subagent run may make, and its time in seconds; 0 means no limit.
    "subagents_max_turns": 1000, "subagents_timeout": 0,
    # A subagent's question or approval goes to the main agent first, and to the user only
    # when the main agent cannot decide.
    "subagents_parent_answers": False,
    # Deleted chats stay in the trash this many days; this many daily copies of the database are kept (0: none).
    "trash_days": 30, "backup_keep": 7,
    # A question from the agent (ask_user) left unanswered this many seconds is dropped and the
    # agent goes on by itself; 0 waits for the user. At least a minute when on.
    "ask_user_timeout": 600,
    # An approval in a run nobody watches (a webhook's, a scheme's run without you) is denied after
    # this many seconds; 0 waits for the answer.
    "unattended_approval_timeout": 1800,
    # The send_notification tool: messages to the user's Telegram bot. The bot's token is kept
    # like the API key (protected_telegram_token), never in the page or the chats.
    "notifications_enabled": False, "telegram_chat_id": "",
    # Other notification channels (ntfy, Matrix, e-mail, your own...): Settings -> Notifications
    # edits them through its own requests; their secrets are in protected_channel_secrets.
    "notify_channels": [],
    # Webhooks (Settings -> Webhooks): an HTTP server that starts the agent from outside. Off by
    # default; 127.0.0.1 keeps it to this computer. The webhooks' tokens are in protected_hook_tokens.
    "webhooks_enabled": False, "webhooks_host": "127.0.0.1", "webhooks_port": 8787, "webhooks_public_url": "",
    "webhook_hooks": [],
    # Schemes: workflows of blocks (their own prompts, tools and links), edited in their own window.
    "schemes": [],
    # The app itself notifies when the agent waits for an answer and has not just done so.
    "notify_when_waiting": True,
    # The agent's questions (ask_user) can be answered by replying to them in Telegram.
    "telegram_answers": True,
    # A message sent while the agent works waits for its current step to end instead of
    # cutting its reasoning off.
    "steering_wait": True,
    # Agent mode keeps a finished turn whole (tool calls and results), not only its answer: a model
    # that sees only "done" answers in its history starts to answer "done" without doing the work.
    "keep_turn_tools": True,
    # The changes of these defaults that the saved settings have taken in (Settings.__init__).
    "defaults_seen": 4,
    # The user's blocks from <data folder>/extensions that are switched on (Settings -> Extensions).
    "extensions_enabled": [],
    # The app's own extensions (sim_gui/builtin_extensions) are on; these were switched off.
    "builtin_extensions_off": [],
    "extension_views": {},
    # Approvals (run a command, write a file...) can be given from Telegram with two buttons.
    "telegram_approvals": True,
    # Windows (system) notifications while the window is not in front: a finished turn, a
    # question or an approval; with or without the system sound.
    "desktop_notifications": True, "desktop_notify_finished": True, "desktop_notify_waiting": True,
    "desktop_notification_sound": False,
    # The time of each message and how long the answer took, in the chat.
    "show_message_time": True,
    # Up and Down in an empty message field bring back the messages sent before, like a terminal.
    "composer_history": True,
    # llama.cpp: each chat keeps its own KV cache slot (and subagents use the free ones), so
    # switching chats does not make the server read the whole conversation again.
    "llama_slots": False,
    # A chat whose turn ended while another one was open gets a dot in the list until opened.
    "mark_unread": True,
    # Each answer says what its turn read and wrote, in tokens.
    "show_message_tokens": True,
    # The main agent is asked whether to go on after so many minutes or tool calls; without an
    # answer in time the default applies (continue, stop, or answer now without tools).
    "turn_limit_enabled": False, "turn_limit_minutes": 30, "turn_limit_calls": 100,
    "turn_limit_timeout": 300, "turn_limit_default": "continue",
    # The same tool call with the same arguments in a row: a hint to the agent at the first number,
    # a question to the user at the second; without an answer the agent stops and says it is stuck.
    "loop_guard_enabled": True, "loop_guard_warn": 3, "loop_guard_ask": 5, "loop_guard_timeout": 300,
    # Prompts that start by themselves at set times (Settings -> Schedule), while the app is open.
    "schedules_enabled": True, "schedules": [],
    # A pencil beside a chat in the list while it holds a message not sent yet.
    "show_draft_marks": True,
    # A turn cut off by the network or a server error starts again by itself, a few times.
    "auto_retry_enabled": True, "auto_retry_attempts": 3, "auto_retry_delay": 10,
    # When the model server does not answer (after the retries), the chat goes on with this model
    # of Settings -> Other models until the main server answers again. Empty: off.
    "fallback_model": "",
    # The first-run setup (language, model, folder) was finished or skipped; until then a fresh
    # install opens it. An install that already has a model server never sees it.
    "setup_done": False,
    # Ask GitHub Releases, at most once a day, whether a newer version is out; the version the user
    # chose to skip, and when it was last asked.
    "update_check": True, "update_skipped": "", "update_checked": 0,
    # An icon in the system tray: show the window, new chat, Settings, the user's own items, quit.
    "tray_enabled": True,
    # Closing the window hides the app in the tray: agents, schedules and webhooks go on; Quit in
    # the icon's menu ends it. (Was tray_keep_running, off by default: a new name, so it is on now.)
    "tray_close_to_tray": True,
    # While the window is closed, the tray icon says when an agent finished or waits (and, the
    # first time, that the app is still running). Answers to the tray menu's own items always show.
    "tray_notifications": True,
    "tray_items": [],
    # The user's own SVG icons by name, and the app's logo (window, taskbar, tray).
    "custom_icons": {}, "app_logo": "",
    # Tabs above the chat: the browser and the file changes stay at this side of the row and
    # never scroll away; other tabs (a subagent, an extension) stay put once pinned.
    "browser_tab_side": "left", "changes_tab_side": "left", "files_tab_side": "left", "pinned_tabs": [],
    # The sides of the window (Settings -> Accessibility), by the way the language is read: start is
    # where a line begins. The left-handed mode is all four on the other side.
    "sidebar_side": "start", "tab_close_side": "end", "split_side": "end", "menu_side": "end",
    # How the page reads, looks and moves for whoever sees or reads less easily, and second keys under one
    # hand (Settings -> Accessibility, frontend/access_page.js). Line spacing in per cent of the usual.
    "line_spacing": 100, "reading_font": "", "high_contrast": False, "safe_colors": False, "less_motion": False, "one_hand_keys": "",
    # "View changes" opens the changes in a tab above the chat instead of the side panel.
    "changes_open_in_tab": False,
    # A file named in an answer opens in the tab of files above the chat, not in the side panel.
    "files_open_in_tab": False,
    # The agent may run any MCP tool in the background, as it does a console command.
    "mcp_background": False,
    # Subagents may run in the background (the main agent goes on meanwhile). Off: each one is
    # waited for, as a server with a single slot serves one model at a time anyway.
    "subagents_background": True,
    # A field under a subagent's transcript: what the user writes there joins the subagent's own
    # conversation when its current step ends (sim_gui/bridge.py, subagent_send). Off: no field,
    # for a model that takes a message in the middle of its report badly.
    "subagents_messages": True,
    # A subagent's conversation is compacted as it nears its model's context, as the main agent's is
    # (the same threshold), whatever the main agent's own switch says. Off: results too large for
    # what is left are only shown shorter, and a request that still does not fit ends the run.
    "subagents_compaction": True,
    # "Stop thinking" (the main agent or a subagent): how the answer goes on, and the words the
    # model reads (see sim_gui/engine/model_gate.py, STOP).
    "thinking_stop_mode": "auto", "thinking_stop_note": THINKING_NOTE, "thinking_stop_close": THINKING_CLOSE,
    # Settings -> Generation. Words in a script the reader does not use (see
    # sim_gui/services/scripts.py): "off", "mark" (say what was found) or "fix" (cut the answer
    # before such a word and go on from there); the scripts the user reads besides the ones they
    # write in; words to leave alone, one per line; how a cut answer goes on.
    "script_guard": "off", "script_guard_scripts": [], "script_guard_words": "", "script_guard_way": "auto",
    # Settings -> Agent: a compaction's summary is asked at the end of the chat's own last request.
    "compact_through_cache": False,
    # Cache marks for Claude and Qwen through OpenRouter (agent_sim/core/prompt_cache.py), and for
    # Claude at Anthropic's own address (sim_gui/engine/claude_messages.py).
    "prompt_cache_marks": True,
    "claude_prompt_cache": True,
    # Settings -> Agent: at an answer's end the agent may suggest the user's next message (Tab puts it in
    # the message box) and offer a choice as buttons (sim_gui/services/answer_extras.py).
    "suggest_next": False, "answer_choices": False,
    # The model writes the chat's title at the start of its first answer (sim_gui/services/chat_titles.py).
    "chat_titles": True,
    # Settings -> Proxies: the user's proxies, each with its login in the system's store and a port on
    # this computer the agent uses instead (sim_gui/services/proxies.py, proxy_relay.py).
    "proxies": [],
    # Settings -> Bug bounty: chats of a program's folders are held to its targets. The programs
    # themselves are in a file of their own (sim_gui/program_hub.py, services/programs.py).
    "programs_enabled": False,
    # Settings -> Locks -> Secrets: keys, tokens and passwords are replaced by placeholders in what a model is sent,
    # and put back in what it answers. "off", "cloud" (models outside this computer and its local
    # network) or "all" (local models too); the user's own words to hide, one per line.
    "secret_mask": "off", "secret_mask_words": "",
    # Settings -> Locks -> Secrets (secret_desk.py): the user's own logins, passwords and tokens by name; the
    # values are apart (protected_own_secrets). Kept from "all" models, only "cloud" ones, or "off".
    "own_secrets": [], "secrets_mode": "all", "secrets_covered": True,
    # Settings -> Schedule: Tasks in the sidebar. The queue does tasks one after another, each in a chat of
    # its own (sim_gui/task_queue.py); the board shows the chats by what they are doing.
    "task_queue": True, "task_board": True,
    # Settings -> Agent: a project's commands run before a turn counts as finished, and what fails goes
    # back to the agent to fix: one row per project folder (sim_gui/answer_checks.py).
    "answer_checks": [],
    # Settings -> Agent: a line under an answer with what the app itself recorded of its turn (turn_facts.py);
    # the agent told once that its edits were not checked; the user's own check commands, one per line.
    "turn_facts": True, "turn_facts_return": False, "turn_facts_checks": "",
    # Settings -> Agent: chats that write to each other (sim_gui/chat_talk.py): "ask" the user before two of them begin,
    # "always" or "off"; and how many messages they may write without a word of the user's.
    "chat_talk": "ask", "chat_talk_limit": 10,
    # Settings -> Other models: a stronger model of Other models (its id) asked when the chat's own is stuck
    # (sim_gui/strong_help.py). mode: "ask" the user each time, "auto" within the ceilings, "button" only.
    # The ceilings are in dollars, 0 is none; calls: a day, for a model whose price is not known.
    "strong_help": False, "strong_help_model": "", "strong_help_mode": "ask",
    "strong_help_chat_limit": 0.5, "strong_help_day_limit": 2.0, "strong_help_month_limit": 10.0, "strong_help_calls": 10,
    # Settings -> Research: a project's documents the agent answers from, naming the page. Searched by
    # "words" (no model), by "meaning" (vectors from the embeddings address below) or "both".
    # library_before: it was on in the version before 0.10, whose chats had its tools with nothing in it too (bridge.py).
    "library_before": False,
    "project_library": True, "library_mode": "words", "library_embed_url": "", "library_embed_model": "",
    # Settings -> Phone: a page for a phone on the local network: its port, and whether a phone may only
    # look. The phones let in are kept apart (protected_phone_devices), by requests of their own.
    "phone_page": False, "phone_port": 8765, "phone_view_only": False,
    # Settings -> Devices: the user's other machines, off as it comes. The list and all that belongs to it is the
    # hub's (sim_gui/device_host.py); here is only which machines a chat with full access need not ask about.
    "devices_enabled": False, "device_trust": {},
    # Settings -> Research: the network server's http_request may load a page in a hidden Chrome that runs
    # its scripts (render=True), or through the user's own server with Firecrawl's API at this
    # address; that server's key is kept apart (protected_web_render_key). web_render_key_at: when
    # the key last changed, so that engines start again with the new one (never the key itself).
    "web_render": False, "web_render_url": "", "web_render_key_at": 0,
    # /goal: who checks the goal after each turn ("" is the chat's own model, else a model of
    # Settings -> Other models), at most this many turns (0: no limit), and the turns in a row
    # without a tool call after which the goal waits for the user.
    "goal_judge": "", "goal_max_turns": 30, "goal_stall_turns": 3,
    # Each answer shows how much of its prompt the server took from its cache and how much it read
    # anew; a request that read more than this many tokens anew is marked, with the likely cause.
    "show_cache_stats": True, "cache_warn_tokens": 8000,
    # The notebook's titles in the system prompt (the way before): each new note then made the server
    # read the whole conversation again. Off: the titles come with the user's message when they change.
    "notebook_titles_in_prompt": False,
    # Before a file is written, its changes are shown piece by piece, each to accept or reject.
    "hunk_review": False, "hunk_review_full_access": True,
    # A key written where git would take it is told; a commit or a push that would carry one out asks
    # first, full access or not (engine/secret_guard.py). An MCP tool its server changed since it was
    # allowed is held back until the user accepts the change (agent_sim/mcp_client/tool_prints.py).
    "locks_enabled": False, "locks_servers": {}, "locks_strict": False,
    "secret_guard": True, "mcp_tool_changes": True,
    # Settings -> Permissions: a call that would send something out, from a chat that read outside
    # content and touched private data, asks first, full access or not (engine/rule_of_two.py).
    "rule_of_two": False,
    # Settings -> Permissions: outside content (pages, searches, MCP results, read files) comes to the
    # model between marks that say it is data, not instructions (engine/outside_frame.py).
    "outside_frame": False,
    # Settings -> Model servers: the agent may say which models suit this computer and, asked on a card,
    # download one (sim_gui/own_model_hub.py).
    "own_model_tools": True,
    # Settings -> Schedule: watchers. A page, a feed, a price or a folder looked at by plain code (sim_gui/watch_hub.py).
    "watchers": True,
    # Settings -> Schedule: learning. Courses whose lessons models prepare and code runs (sim_gui/study_hub.py); the next
    # lesson is prepared while nobody waits for it.
    "study": True, "study_ahead": True,
    # Settings -> Browser: "Point" in the browser panel marks places of a page to be changed, all of
    # them sent as one message (sim_gui/services/points.py).
    "point_edit": True,
    # Settings -> Browser: "Record" in the browser panel writes down what the person does there, for the app to
    # do again without a model (sim_gui/shown_hub.py).
    "show_once": True,
    # "Answer again" keeps the earlier answers to page through and pick from.
    "answer_variants": True,
    # Its button asks before it sends: a chance press is another request to the model.
    "confirm_regenerate": True,
    # A second chat, or a subagent, beside the open one.
    "split_view": True, "split_width": 520,
    # How many rows the links under the chats gave up to their Menu button, dragged by the shade's bar.
    "sidebar_menu_fold": 0,
    # The agent's task list (todo_write) above the message field; the chat's outline beside it.
    "show_todo_panel": True, "show_outline": True,
    # Saved sets of settings to switch between (Settings -> Profiles), and their switcher.
    "settings_profiles": [], "profiles_switcher": True, "active_profile": "",
    # The user's own scripts, run before or after the agent's tool calls (Settings -> Hooks).
    "hooks_enabled": False, "hooks": [],
    # Files a console command changes are copied first, so "revert this turn" puts them back too.
    "command_snapshots": True, "command_snapshot_max_files": 20000,
    # Requests that can be switched off one by one (sim_gui/layers.py). When others stand on one: "ask", "out" (the agent
    # takes it out alone) or "together". When the agent changed lines of others on the way: "ask", "keep" or "give_back".
    "layers": True, "layers_held": "ask", "layers_touched": "ask",
    # What keeps the server's prompt cache (Settings -> Agent, "Server cache"): the planner sends the
    # executor's own system prompt and tools; the permission mode and the tools that ask come with the
    # user's message, not in the system prompt; deferred tools are called through one fixed tool.
    "planning_shared_prefix": True, "mode_in_system_prompt": False, "stable_tool_list": True,
    # Settings -> Provider: a chat's KV cache saved on a llama.cpp server's disk while a subagent or
    # another chat has its slot, and loaded back after (the server runs with --slot-save-path).
    "slot_save": False, "slot_save_min_tokens": 8000,
    # In the chat (Settings -> Appearance): "Ask about this" on selected text, file paths in answers
    # as links, keys to move between messages and tabs, the tabs above the chat reordered by dragging.
    # Media an answer names (an image, a GIF, a video, a sound) is drawn in the chat; a GIF plays
    # there or stands still until opened; a file on the web is fetched when the user says so
    # ("ask"), at once ("always") or never.
    "media_inline": True, "media_gif_autoplay": True, "media_remote": "ask",
    "quote_selection": True, "clickable_paths": True, "chat_shortcuts": True, "tab_drag": True, "tab_order": [],
    # Settings -> Statistics: tokens, time and the server's cache over every chat.
    "stats_page": True,
    # Voice input through a local speech recognition server (whisper.cpp's server or an OpenAI-style
    # /v1/audio/transcriptions): the recording goes only to the address given here.
    "voice_enabled": False, "voice_url": "", "voice_api": "whispercpp", "voice_language": "auto",
    "voice_model": "", "voice_auto_send": False,
    # Answers read aloud: by the system's own voices ("system", nothing leaves the computer) or by a
    # speech server the user names ("server", an OpenAI-style /v1/audio/speech); the server's model
    # and voice (or part of a system voice's name), the speed in percent, and whether each answer
    # that ends in the open chat is read at once.
    "speech_enabled": False, "speech_engine": "system", "speech_url": "", "speech_model": "", "speech_voice": "",
    "speech_rate": 100, "speech_auto": False,
    # The chat's console (PowerShell on Windows): the user types into it, the agent sees what was run
    # and what it printed, and may run commands there itself (each asks like run_command).
    "terminal_enabled": True, "terminal_shell": "auto", "terminal_agent": True, "terminal_share": True,
    "terminal_share_chars": 6000, "terminal_timeout": 600, "terminal_tab_side": "left",
    # "Select on the screen and ask" (sim_gui/screen_ask.py): its key in any program ("" for none) and the key the user
    # was told is taken; the model of Settings -> Other models that looks when the chat's own cannot see; the servers a
    # picture of the screen goes to without asking.
    "screen_key": "Ctrl+Alt+S", "screen_key_told": "", "screen_where": "new", "screen_model": "", "screen_hosts": [],
    # The user's own animations (Settings -> Appearance): SVG, GIF, WebP or APNG as data URLs, shown
    # while the model reasons and while a tool works, in place of the spinner; their size in px.
    "anim_thinking": "", "anim_tool": "", "anim_size": 18,
}
HOOK_EVENTS = {"pre_tool_use", "post_tool_use"}
# Lists of the user's own rows, and what each row has at the least: one that has not is left out when the file is read.
ROWS = {"external_agents": {"id": str}, "research_services": {"id": str}, "webhook_hooks": {"id": str}, "schemes": {"id": str},
        "proxies": {"id": str}, "settings_profiles": {"id": str, "name": str, "values": dict}}
# What a settings profile holds: how the chat reaches its model and how the agent works. Not the
# user's own things (workspaces, prompts, themes, schedules, icons), and not other profiles.
PROFILE_KEYS = ("ollama_host", "api_provider", "model", "reasoning_effort", "use_think", "model_context_tokens",
                "context_auto", "single_model_stream", "llama_slots", "model_silence_timeout", "auto_retry_enabled",
                "auto_retry_attempts", "auto_retry_delay", "fallback_model", "sampling", "sampling_extra",
                "mode", "permission_mode", "planning_enabled", "max_tool_concurrency", "keep_turn_tools",
                "carry_tool_results", "steering_wait", "context_compression_enabled", "compact_trigger_percent",
                "compact_instructions", "compact_archive",
                "full_tools_and_skills", "tools_memory", "vision_enabled", "use_mcp", "mcp_enabled", "mcp_background",
                "turn_limit_enabled", "turn_limit_minutes", "turn_limit_calls", "loop_guard_enabled",
                "thinking_stop_mode", "goal_judge", "goal_max_turns", "hunk_review", "command_snapshots",
                "planning_shared_prefix", "mode_in_system_prompt", "stable_tool_list", "slot_save", "slot_save_min_tokens",
                "openrouter_sort", "openrouter_order", "openrouter_fallbacks", "openrouter_zdr", "claude_prompt_cache")
PROFILE_PREFIXES = ("subagents_",)
LASTING_RULE = re.compile(r"(?:run_command|edit_file)\(.+\)", re.S)  # what "Always" on a card keeps (permission_projects)
TRAY_ACTIONS = {"prompt", "task", "url", "folder", "settings", "chat"}
# A local address the agent may reach (Settings -> Permissions): host, host:port, [IPv6]:port, an
# IPv6 address, or a network such as 192.168.1.0/24 (the network server's AGENT_WEB_ALLOW_HOSTS).
LOCAL_ADDRESS = re.compile(r"\[[0-9A-Fa-f:.]{2,45}\](?::\d{1,5})?|[A-Za-z0-9_.-]{1,253}(?::\d{1,5})?"
                           r"|[0-9A-Fa-f:.]{2,45}(?:/\d{1,3})?")
TELEGRAM_CHAT = re.compile(r"-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,63}")
TELEGRAM_TOKEN = re.compile(r"\d{5,20}:[A-Za-z0-9_-]{30,60}")
TELEGRAM_KEYRING = "telegram_token"
RENDER_KEYRING = "web_render_key"
SECRET_KEYS = {"protected_key", "protected_telegram_token", "protected_channel_secrets", "protected_hook_tokens",
               "protected_phone_devices", "protected_web_render_key", "protected_own_secrets"}
# Settings kept by requests of their own: the Settings window's Save never sends them back.
MANAGED_KEYS = {"defaults_seen", "key_host", "library_before", "connections", "connection", "env_key_host",  # the app's own bookkeeping (Settings.__init__)
                "notify_channels", "webhook_hooks", "schemes", "webhooks_enabled", "webhooks_host", "webhooks_port",
                "webhooks_public_url", "model_servers", "web_render_key_at", "proxies", "programs_enabled",
                "locks_enabled", "locks_servers", "own_secrets", "secrets_mode", "secrets_covered", "devices_enabled", "device_trust",
                "screen_hosts", "screen_key_told"}
# Switched on for everybody who had not chosen (defaults_seen 4).
SETTLED = ("task_queue", "task_board", "project_library", "turn_facts", "own_model_tools", "watchers")
# A version before 0.10 throws away at its first save what it does not know. A copy of that waits in a file of its own
# (settings.json.new), so whoever went back to such a version and came again finds it as it was.
SINCE = ("chat_titles", "memory_line", "watchers", "study", "study_ahead", "point_edit", "show_once", "screen_key", "screen_key_told", "screen_where", "screen_model", "screen_hosts",
         "connections", "connection", "env_key_host", "library_before", "schedules_monthly")
PANELS = {"activity", "files", "changes", "subagents", "browser", "extensions", "findings"}
ENGINE_KEYS = {"ollama_host", "model", "api_provider", "reasoning_effort", "model_context_tokens",
               "use_think", "skills_enabled", "plan_read", "vision_enabled",
               "context_compression_enabled", "full_tools_and_skills", "external_access_mode",
               "max_tool_concurrency", "keep_turn_tools"}


def atomic_json(path: Path, value: dict, keep_previous: bool = False) -> None:
    """The file written whole or not at all: a new copy beside it, flushed to the disk, then put in
    its place. keep_previous: the copy it replaces stays as <name>.bak, a way back when the new one
    turns out unreadable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with open(temporary, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2))
        stream.flush()
        os.fsync(stream.fileno())  # on the disk before it replaces the old one, not only in a cache
    if os.name != "nt":
        # Settings may hold a key and chats hold private text: owner only.
        os.chmod(temporary, 0o600)
    if keep_previous and path.exists():
        try:
            json.loads(path.read_text(encoding="utf-8"))  # only a readable copy is worth keeping
            shutil.copyfile(path, path.with_suffix(path.suffix + ".bak"))
        except (OSError, ValueError):
            pass
    for again in range(20):
        try:
            temporary.replace(path)
            return
        except PermissionError:  # Windows: another program looks at the file this very moment
            if os.name != "nt" or again == 19:
                raise
            time.sleep(0.05)


def clean_tray_items(rows):
    """The user's own items of the tray menu: a label and what it does."""
    if not isinstance(rows, list) or len(rows) > 20:
        raise Wrong("At most 20 tray items", "wrongTooMany", tab="tray", most=20)
    result, seen = [], set()
    for number, row in enumerate(rows):
        place = {"tab": "tray", "row": number}
        if not isinstance(row, dict):
            raise ValueError("Invalid tray item")
        item = {"id": str(row.get("id") or ""), "label": " ".join(str(row.get("label") or "").split())[:60],
                "action": row.get("action"), "value": str(row.get("value") or "").strip()[:20000]}
        if not re.fullmatch(r"[a-z0-9-]{3,40}", item["id"]) or item["id"] in seen:
            raise ValueError("Invalid tray item id")
        seen.add(item["id"])
        if item["action"] not in TRAY_ACTIONS:
            raise ValueError("Tray item: unknown action")
        if not item["label"]:
            raise Wrong("Tray item: enter a label", "wrongNoName", **place, field="label")
        if item["action"] == "url" and urlparse(item["value"]).scheme not in {"http", "https"}:
            raise Wrong("Tray item: the link must start with http:// or https://", "", **place, field="value")
        if item["action"] != "settings" and not item["value"]:
            raise Wrong(f"Tray item {item['label']}: fill in what it opens or runs", "wrongTrayEmpty", **place, field="value")
        result.append(item)
    return result


def of_its_kind(key, value) -> bool:
    """Whether a value read from the disk is of the kind the setting is."""
    usual = DEFAULTS[key] if key in DEFAULTS else {"protected_channel_secrets": {}, "protected_hook_tokens": {}, "protected_own_secrets": {}, "protected_phone_devices": []}.get(key, "")
    if usual is None:
        return True
    if isinstance(usual, bool) or isinstance(value, bool):
        return isinstance(usual, bool) and isinstance(value, bool)
    return isinstance(value, (int, float) if isinstance(usual, (int, float)) else type(usual))


def clean_hooks(rows):
    """Settings -> Hooks: a command run before or after the agent's tool calls that match."""
    if not isinstance(rows, list) or len(rows) > 30:
        raise Wrong("At most 30 hooks", "wrongTooMany", tab="hooks", most=30)
    result, seen = [], set()
    for number, row in enumerate(rows):
        place = {"tab": "hooks", "row": number}
        if not isinstance(row, dict):
            raise ValueError("Invalid hook")
        item = {"id": str(row.get("id") or ""), "event": row.get("event"), "match": str(row.get("match") or "").strip()[:200],
                "command": str(row.get("command") or "").strip()[:2000], "timeout": row.get("timeout", 30),
                "enabled": row.get("enabled", True)}
        if not re.fullmatch(r"[a-z0-9-]{3,40}", item["id"]) or item["id"] in seen:
            raise ValueError("Invalid hook id")
        seen.add(item["id"])
        if item["event"] not in HOOK_EVENTS:
            raise ValueError("Hook: choose before or after the tool")
        if not item["command"]:
            raise Wrong("Hook: enter the command to run", "wrongHookCommand", **place, field="command")
        try:
            re.compile(item["match"])
        except re.error as exc:
            raise Wrong(f"Hook: the tool pattern is not a valid expression ({exc})", "wrongHookRule", **place, field="match") from None
        try:
            item["timeout"] = int(item["timeout"])
        except (TypeError, ValueError):
            raise Wrong("Hook: the time limit is a number of seconds", "wrongNumber", **place, field="timeout", low=1, high=600) from None
        if not 1 <= item["timeout"] <= 600:
            raise Wrong("Hook: the time limit is 1–600 seconds", "wrongNumber", **place, field="timeout", low=1, high=600)
        if not isinstance(item["enabled"], bool):
            raise ValueError("Hook: enabled must be true or false")
        result.append(item)
    return result


def profile_values(values):
    return {key: value for key, value in values.items()
            if key in PROFILE_KEYS or any(key.startswith(prefix) for prefix in PROFILE_PREFIXES)}


ANIMATION = re.compile(r"data:image/(?:svg\+xml|gif|webp|png|apng);base64,[A-Za-z0-9+/]+={0,2}")
ANIMATION_MAX = 1_200_000  # characters of the data URL: about 900 KB of picture


def clean_animation(value):
    """An animation of the user's own: a picture as a data URL, shown as an image (an SVG's scripts
    never run there); "" for the built-in spinner."""
    value = str(value or "").strip()
    if not value:
        return ""
    if len(value) > ANIMATION_MAX:
        raise ValueError("The animation is larger than 900 KB")
    if not ANIMATION.fullmatch(value):
        raise ValueError("The animation must be an SVG, GIF, WebP or PNG picture")
    return value


def clean_tab_order(rows):
    """The order of the tabs above the chat, by their keys (dragged with the mouse)."""
    if not isinstance(rows, list):
        return []
    order = []
    for row in rows[:200]:
        key = str(row or "")[:160]
        if key and key not in order:
            order.append(key)
    return order


def clean_pinned_tabs(rows):
    """Tabs above the chat the user pinned: a subagent by its name, an extension by its id."""
    if not isinstance(rows, list) or len(rows) > 40:
        raise ValueError("At most 40 pinned tabs")
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid pinned tab")
        key = str(row.get("key") or "")
        if not re.fullmatch(r"(agent|ext):[^\x00-\x1f]{1,100}", key) or row.get("side") not in {"left", "right"}:
            raise ValueError("Invalid pinned tab")
        if key not in seen:
            seen.add(key)
            result.append({"key": key, "side": row["side"], "label": " ".join(str(row.get("label") or "").split())[:80]})
    return result


def clean_prompts(rows):
    """The user's prompts: system prompts ride on every message, task prompts fill the composer."""
    if not isinstance(rows, list) or len(rows) > 200:
        raise Wrong("Too many prompts", "wrongTooMany", tab="prompts", most=200)
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid prompt")
        item = {"id": str(row.get("id") or ""), "kind": row.get("kind"),
                "name": str(row.get("name") or "").strip()[:120], "description": str(row.get("description") or "").strip()[:300],
                "text": str(row.get("text") or "").strip()[:20000], "icon": str(row.get("icon") or "quote"),
                "home": bool(row.get("home"))}
        if not re.fullmatch(r"[a-z0-9-]{3,80}", item["id"]) or item["id"] in seen:
            raise ValueError("Invalid prompt id")
        if item["kind"] not in {"system", "task"} or not item["name"] or not item["text"]:
            raise Wrong("A prompt needs a name and text", "promptNeedsText", tab="prompts")
        if not re.fullmatch(r"[a-z-]{1,30}", item["icon"]):
            item["icon"] = "quote"
        seen.add(item["id"])
        result.append(item)
    return result


def console_text(path: Path) -> str:
    """The console's config.ini; "" when there is none, or it cannot be read."""
    from agent_sim.core.config_file import SettingsError, text_of
    try:
        return text_of(path) if path.is_file() else ""
    except (SettingsError, OSError):
        return ""


def console_values(ini: str) -> dict:
    """What stands in it. The console itself says what is wrong with its file; the window opens without it."""
    from agent_sim.core.config_file import SettingsError, values_of, with_a_scheme
    try:
        values = values_of(ini) if ini.strip() else {}
    except SettingsError:
        return {}
    return {**values, "ollama_host": with_a_scheme(values["ollama_host"])} if "ollama_host" in values else values


def engine_defaults(engine: Path) -> dict:
    raw = console_values(console_text(engine / "config.ini"))
    values = {}
    for key in ENGINE_KEYS:
        value = os.environ.get("AGENT_SIM_" + key.upper(), raw.get(key))
        if value is None:
            continue
        if isinstance(DEFAULTS.get(key), bool):
            value = str(value).lower() in {"1", "true", "yes", "on"}
        elif isinstance(DEFAULTS.get(key), int):
            try:
                value = int(value)
            except ValueError:
                continue
        values[key] = value
    return values


def engine_key(ini, host) -> str:
    """The key in the engine's config.ini when the chat's server is the one that file names, else ""."""
    values = console_values(ini)
    named = values.get("ollama_host") or "http://localhost:11434"
    return values.get("api_key", "") if providers.same_origin(named, host or named) else ""


def with_monthly(rows, monthly) -> list:
    """The scheduled tasks whole: those of every month are kept apart in the file (Settings.write)."""
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    there = {row.get("id") for row in rows}
    for row in monthly if isinstance(monthly, list) else []:
        if isinstance(row, dict) and row.get("id") not in there:
            rows.insert(row.get("at") if isinstance(row.get("at"), int) else len(rows), {key: value for key, value in row.items() if key != "at"})
    return rows


class Settings:
    def __init__(self, directory: Path, engine_path: str = ""):
        self.directory = directory.resolve()
        self.path = self.directory / "settings.json"
        self.values = dict(DEFAULTS)
        saved, whole = {}, True
        if self.path.exists():
            try:
                saved = json.loads(kept_file.text(self.path, 5))
                if not isinstance(saved, dict):
                    raise ValueError("settings.json must contain an object")
            except (ValueError, OSError) as exc:
                # A damaged file (a crash or a full disk while it was written) does not stop the app:
                # the copy kept before the last write takes its place, and the damaged one is kept.
                backup = self.path.with_suffix(".json.bak")
                try:
                    saved = json.loads(backup.read_text(encoding="utf-8"))
                    if not isinstance(saved, dict):
                        raise ValueError("not an object")
                except (ValueError, OSError):
                    raise ValueError(f"Cannot read {self.path}: {exc}") from exc
                shutil.copyfile(self.path, self.path.with_suffix(".json.damaged"))
        since = self.read_since() if saved else None
        back = since is not None and "connections" not in saved  # from a version that has none
        for key, value in (since or {}).items():
            saved.setdefault(key, value)
        engine = Path(engine_path) if engine_path else saved_engine(str(saved.get("engine_path") or ""))
        self.values.update(engine_defaults(engine))
        usual = dict(self.values)
        kept = {k: v for k, v in saved.items() if k in DEFAULTS or k in SECRET_KEYS}
        # A value of another kind than the setting's (a file edited by hand, or written half) gives way to the usual one.
        for key in [key for key, value in kept.items() if not of_its_kind(key, value)]:
            kept.pop(key)
            whole = False
        for key, needed in ROWS.items():
            if any(not all(isinstance(row, dict) and isinstance(row.get(name), kind) for name, kind in needed.items()) for row in kept.get(key) or []):
                kept[key] = [row for row in kept[key] if isinstance(row, dict) and all(isinstance(row.get(name), kind) for name, kind in needed.items())]
                whole = False
        self.values.update(kept)
        held, wrong = connections.mended(self.values, usual)
        self.values.update(held)
        if self.values.get("protected_key") and not self.values["key_host"]:
            # Saved before the app kept this; one kept empty was typed while there was no address.
            self.values["key_host"] = ("" if "key_host" in saved else self.values["ollama_host"]) or connections.USUAL
        self.values["schedules"] = with_monthly(self.values["schedules"], saved.get("schedules_monthly"))
        self.values["connections"], bad = connections.clean(self.values["connections"], usual)
        if (wrong or bad or not whole) and self.path.exists():
            shutil.copyfile(self.path, self.path.with_suffix(".json.damaged"))
        if connections.active(self.values) is None and self.values["connections"]:
            self.values["connection"] = self.values["connections"][0]["id"]
        if back:
            connections.returned(self.values)
        first = not self.values["connections"]
        connections.sync(self.values)
        if first and self.values["connections"]:
            connections.bind(self.values, self.values["connection"])
        if os.environ.get("AGENT_SIM_API_KEY") and not self.values["env_key_host"]:
            self.values["env_key_host"] = os.environ.get("AGENT_SIM_OLLAMA_HOST") or self.values["ollama_host"] or connections.USUAL
        # A default that changed reaches the settings saved before it, once; what the user
        # chooses after that stays. 1: a finished turn is kept whole; 2: cache marks on OpenRouter; 4: what left
        # the Experimental page and is on now.
        try:
            seen = int(saved.get("defaults_seen") or 0) if saved else DEFAULTS["defaults_seen"]
        except (TypeError, ValueError):
            seen = 0
        if seen < 1 and "keep_turn_tools" not in engine_defaults(engine):
            self.values["keep_turn_tools"] = True
            for row in self.values["settings_profiles"] if isinstance(self.values["settings_profiles"], list) else []:
                if isinstance(row, dict) and isinstance(row.get("values"), dict) and "keep_turn_tools" in row["values"]:
                    row["values"]["keep_turn_tools"] = True
        if seen < 2:
            self.values["prompt_cache_marks"] = True
        if seen < 4:
            self.settle(saved, back)
        self.values["defaults_seen"] = DEFAULTS["defaults_seen"]
        # The test folder was the default once and stands in every file written then. With skills in it, it stays: the
        # agent sees them only while it is chosen. Empty, it was nobody's choice: 3.
        there = any(test_dir(self.directory).glob("*/SKILL.md"))
        if "skills_install_target" not in saved and there:
            self.values["skills_install_target"] = "test"
        elif seen < 3 and self.values["skills_install_target"] == "test" and not there:
            self.values["skills_install_target"] = DEFAULTS["skills_install_target"]
        if saved.get("pinned_panel") in PANELS and not saved.get("pinned_panels"):
            self.values["pinned_panels"] = [{"tab": saved["pinned_panel"], "side": "right"}]
        self.values["engine_path"] = str(engine.resolve())
        if saved and seen < DEFAULTS["defaults_seen"]:
            # Written at once: with the old steps in the file the next start would take what was used meanwhile for
            # something the user had switched off.
            try:
                self.write(self.values)
            except OSError:
                pass  # a folder that cannot be written to says so at the first save

    def read_since(self) -> dict | None:
        """What this version keeps and the ones before it do not; None where it has not run yet."""
        try:
            kept = json.loads(self.path.with_suffix(".json.new").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return {key: value for key, value in kept.items() if key in SINCE} if isinstance(kept, dict) else None

    def write(self, values):
        """The file, so that a version before 0.10 can work with it: a task of every month would keep it from saving
        anything, and it looks for two switches that are gone."""
        monthly = [{**row, "at": at} for at, row in enumerate(values["schedules"]) if row.get("repeat") == "monthly"]
        kept = {**values, "schedules": [row for row in values["schedules"] if row.get("repeat") != "monthly"], "schedules_monthly": monthly,
                "scheme_team_mode": True, "answer_check": True}
        atomic_json(self.path, kept, keep_previous=True)
        since = {key: kept[key] for key in SINCE if key in kept}
        if since != self.read_since():
            atomic_json(self.path.with_suffix(".json.new"), since)

    def settle(self, saved, back):
        """On by default since they left the Experimental page. A file keeps every value, touched or not, so an "off" in
        it is the old default, unless something shows that the feature was in use: then the user switched it off.
        back: they had this version already and went to the one before for a while, so each value is their own."""
        self.values["library_before"] = bool(saved.get("project_library"))
        library, queue = self.directory / "library", self.directory / "task-queue.json"
        used = {"project_library": library.is_dir() and any(library.iterdir()), "task_queue": queue.is_file(),
                "task_board": queue.is_file() and not saved.get("task_queue"),  # both halves of Tasks were put away
                "turn_facts": bool(saved.get("turn_facts_return") or saved.get("turn_facts_checks")),
                "watchers": (self.directory / "watchers.json").is_file()}
        for key in SETTLED if not back else ():
            if not self.values[key] and not used.get(key):
                self.values[key] = True
        # The check had a switch of its own over every project's: what did not run then does not begin to now.
        if not saved.get("answer_check"):
            self.values["answer_checks"] = [{**row, "enabled": False} for row in self.values["answer_checks"] or [] if isinstance(row, dict)]

    def public(self) -> dict:
        values = {k: v for k, v in self.values.items() if k not in SECRET_KEYS | {"mcp_overrides"}}
        values.pop("own_secrets", None)  # Settings -> Locks -> Secrets asks for its list itself (secret_desk.py)
        values["external_agents"] = external_models.public(self.values["external_agents"])
        values["switchable"] = sorted(own_keys.switchable(DEFAULTS))  # which settings a key of the user's own may turn on and off
        values.update(connections=connections.public(self.values), connection_keys=list(connections.KEYS), key_offer=connections.offer(self.values))
        values["research_services"] = research.public_services(self.values["research_services"])
        values["research_catalog"] = research.catalog()
        # A profile's key never reaches the page: only whether it has one, and whether the
        # settings still match it (the switcher marks a changed profile).
        current = profile_values(self.values)
        values["settings_profiles"] = [{"id": row["id"], "name": row["name"], "saved": row.get("saved", 0),
                                        "has_key": bool(row.get("protected_key")),
                                        "changed": any(current.get(key) != value for key, value in row["values"].items())}
                                       for row in self.values["settings_profiles"]]
        from sim_gui.services import proxies
        values["proxies"] = proxies.public(self.values.get("proxies") or [])
        values["has_telegram_token"] = bool(self.values.get("protected_telegram_token"))
        values["has_web_render_key"] = bool(self.values.get("protected_web_render_key"))
        inherited = engine_key(console_text(Path(values["engine_path"]) / "config.ini"), self.values.get("ollama_host"))
        values["has_api_key"] = bool(self.key_fits() or self.environment_key(self.values.get("ollama_host")) or inherited)
        # Where the key is kept, for the page to say so: a key saved without a keyring stays in
        # settings.json even once a keyring is there, until it is entered again.
        values["key_storage"] = "file" if str(self.values.get("protected_key") or "").startswith("plain:") else storage()
        values["data_directory"] = str(self.directory)
        # Settings -> About: a shortcut without a console (Windows), an app in ~/Applications (macOS), or a place in the menu (Linux),
        # where the package of the system has put one there already.
        from sim_gui.services import terminal_command, updates
        values["can_make_shortcut"] = "" if updates.bundle().get("kind") == "deb" else {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")
        values["has_terminal_command"] = terminal_command.program() is not None
        # What a bug report needs besides the app's version.
        system = "Windows %d.%d.%d" % sys.getwindowsversion()[:3] if os.name == "nt" else " ".join((os.uname().sysname, os.uname().release))
        values["about_system"] = f"{system}, Python {sys.version.split()[0]}"
        return values

    def defaults(self) -> dict:
        """What each simple setting is when nobody changed it: the app's own value, or the
        engine's config.ini where it sets one. Settings marks the fields that differ."""
        values = {**DEFAULTS, **engine_defaults(Path(self.values["engine_path"]))}
        values["engine_path"] = str(built_in_engine().resolve())
        return {key: value for key, value in values.items()
                if isinstance(value, (bool, int, float, str)) and key not in SECRET_KEYS}

    def api_key(self) -> str:
        # Empty leaves the core's original config/environment credentials in effect.
        return unprotect(self.values.get("protected_key", "")) if self.key_fits() else ""

    def key_fits(self) -> bool:
        """The stored key is the current server's: the one it was entered for."""
        return connections.key_fits(self.values, self.values.get("ollama_host"))

    def environment_key(self, host) -> str:
        """The key given in the environment, for the server it was given for and for no other."""
        from agent_sim.core.hosts import same_server
        key, kept = os.environ.get("AGENT_SIM_API_KEY") or "", self.values.get("env_key_host") or connections.USUAL
        return key if key and same_server(kept, host or connections.USUAL) else ""

    def key_for(self, url) -> str:
        """The key kept for the server at this address, whichever connection has it; "" for a server nobody gave one."""
        if connections.same(self.values.get("ollama_host"), url) and (key := self.api_key()):
            return key
        rows = self.values["connections"]
        return next((key for row in rows if connections.same(row["values"].get("ollama_host"), url) and (key := connections.key_of(row))), "")

    def zdr_for(self, url) -> bool:
        """Whether only those of OpenRouter's companies are asked that keep nothing, for what goes to this address beside the chats: any
        connection or other model there may say so; with none of them, what stands in Settings."""
        there = [row for row in (self.values, *(row["values"] for row in self.values["connections"])) if connections.same(row.get("ollama_host"), url)]
        there += [row for row in self.values.get("external_agents") or [] if connections.same(row.get("host"), url)]
        return any(row.get("openrouter_zdr") for row in there or [self.values])

    def connection_key(self, identifier) -> str:
        row = connections.find(self.values, identifier)
        return connections.key_of(row) if row else ""

    def telegram_token(self) -> str:
        return unprotect(self.values.get("protected_telegram_token", ""), TELEGRAM_KEYRING)

    def web_render_key(self) -> str:
        """The key of the user's own rendering server (Settings -> Research), or ""."""
        return unprotect(self.values.get("protected_web_render_key", ""), RENDER_KEYRING)

    def notifications_ready(self) -> bool:
        return bool(self.values.get("notifications_enabled") and self.values.get("protected_telegram_token")
                    and self.values.get("telegram_chat_id"))

    def telegram_answers_ready(self) -> bool:
        """Answers come from a person's chat with the bot, which has a numeric ID (not @channel)."""
        return bool(self.notifications_ready() and self.values.get("telegram_answers", True)
                    and re.fullmatch(r"-?\d{1,20}", str(self.values.get("telegram_chat_id", ""))))

    def telegram_approvals_ready(self) -> bool:
        """Approve or deny from the phone: the same private chat, and its own switch."""
        return bool(self.notifications_ready() and self.values.get("telegram_approvals", True)
                    and re.fullmatch(r"-?\d{1,20}", str(self.values.get("telegram_chat_id", ""))))

    def save(self, updates: dict, how: str = "match") -> dict:
        """how: whose the new address is, when there is one (connections.aimed)."""
        values, moved = connections.aimed(self.values, updates, how)
        if moved:  # the key of the connection left behind stays with it
            updates = {key: value for key, value in updates.items() if key != "clear_api_key"}
        elif how == "change" and "ollama_host" in updates and self.environment_key(values["ollama_host"]):
            values["env_key_host"] = updates["ollama_host"] or connections.USUAL
        if moved and not values.get("protected_key") and not str(updates.get("api_key") or "").strip():
            updates = {**updates, "api_key": self.key_for(updates["ollama_host"])}  # kept with another connection to that server
        before = values.get("protected_key", "")
        candidate = {**values, **{k: v for k, v in updates.items() if k in DEFAULTS and k not in MANAGED_KEYS}}
        # Checked first: the theme setting may name one of them.
        candidate["custom_themes"] = themes.clean_themes(candidate["custom_themes"])
        for key, choices in {
            "theme": {"light", "dark", "system", *("custom:" + row["id"] for row in candidate["custom_themes"])},
            "theme_light": {"light", "dark", *("custom:" + row["id"] for row in candidate["custom_themes"])},
            "theme_dark": {"light", "dark", *("custom:" + row["id"] for row in candidate["custom_themes"])},
            "language": set(i18n.names()),
            "permission_mode": {"default", "acceptEdits", "plan", "bypassPermissions"},
            "worktree_mode": {"off", "chat", "shared"},
            "external_access_mode": {"ask", "allow", "deny"},
            "skills_install_target": {"test", "user", "engine", "custom"},
            "subagents_permission_mode": {"inherit", "plan", "default", "acceptEdits", "bypassPermissions"},
            "turn_limit_default": {"continue", "stop", "answer"},
            "browser_tab_side": {"left", "right"}, "changes_tab_side": {"left", "right"}, "files_tab_side": {"left", "right"}, "terminal_tab_side": {"left", "right"},
            **dict.fromkeys(("sidebar_side", "tab_close_side", "split_side", "menu_side"), {"start", "end"}),
            "reading_font": {"", "hyperlegible", "andika", "dyslexic"}, "one_hand_keys": {"", "left", "right"},
            "thinking_stop_mode": {"auto", "prefill", "message", "disable"},
            "script_guard": {"off", "mark", "fix"}, "script_guard_way": {"auto", "prefill", "message"},
            "secret_mask": {"off", "cloud", "all"}, "library_mode": {"words", "meaning", "both"},
            "media_remote": {"ask", "always", "never"},
            "voice_api": {"whispercpp", "openai"}, "terminal_shell": {"auto", "powershell", "pwsh", "bash"},
            "speech_engine": {"system", "server"},
        }.items():
            if candidate[key] not in choices:
                raise ValueError(f"Invalid {key}")
        for key, low, high in [("font_size", 10, 24), ("ui_scale", 70, 200), ("line_spacing", 80, 200), ("max_tool_concurrency", 1, 64), ("subagents_max_concurrent", 1, 8), ("render_fps", 5, 60), ("send_delay_ms", 0, 5000), ("external_agents_timeout", 30, 3600),
                                ("compact_trigger_percent", 50, 95),
                                ("subagents_max_turns", 0, 1000000), ("subagents_timeout", 0, 604800),
                                ("trash_days", 1, 365), ("backup_keep", 0, 90), ("ask_user_timeout", 0, 86400), ("unattended_approval_timeout", 0, 86400),
                                ("turn_limit_minutes", 1, 1440), ("turn_limit_calls", 5, 10000), ("turn_limit_timeout", 30, 86400),
                                ("loop_guard_warn", 2, 50), ("loop_guard_ask", 3, 100), ("loop_guard_timeout", 30, 86400),
                                ("auto_retry_attempts", 0, 10), ("auto_retry_delay", 2, 600),
                                ("goal_max_turns", 0, 1000), ("goal_stall_turns", 2, 20),
                                ("cache_warn_tokens", 500, 1000000), ("split_width", 320, 1600), ("sidebar_menu_fold", 0, 20),
                                ("command_snapshot_max_files", 100, 500000),
                                ("terminal_share_chars", 500, 100000), ("terminal_timeout", 5, 86400),
                                ("anim_size", 10, 96), ("speech_rate", 50, 200), ("phone_port", 1024, 65535)]:
            candidate[key] = int(candidate[key])
            if not low <= candidate[key] <= high:
                raise Wrong(f"{key}: expected {low}–{high}", "wrongNumber", field=key, low=low, high=high)
        if candidate["loop_guard_ask"] <= candidate["loop_guard_warn"]:
            raise Wrong("Loop guard: the question must come after the hint (a larger number)", "wrongLoopGuard", field="loop_guard_ask")
        candidate["schedules"] = schedules.clean(candidate["schedules"], was=self.values["schedules"])
        candidate["tray_items"] = clean_tray_items(candidate["tray_items"])
        candidate["own_shortcuts"] = own_keys.clean(candidate["own_shortcuts"], DEFAULTS)
        candidate["pinned_tabs"] = clean_pinned_tabs(candidate["pinned_tabs"])
        candidate["hooks"] = clean_hooks(candidate["hooks"])
        candidate["tab_order"] = clean_tab_order(candidate["tab_order"])
        for key in ("anim_thinking", "anim_tool"):
            candidate[key] = clean_animation(candidate[key])
        candidate["voice_url"] = str(candidate["voice_url"] or "").strip()
        if candidate["voice_url"] and (urlparse(candidate["voice_url"]).scheme not in {"http", "https"}
                                       or not urlparse(candidate["voice_url"]).netloc):
            raise Wrong("Voice input: the server address must start with http:// or https://", "wrongAddress", field="voice_url")
        candidate["voice_language"] = re.sub(r"[^A-Za-z-]", "", str(candidate["voice_language"] or ""))[:12]
        candidate["voice_model"] = str(candidate["voice_model"] or "").strip()[:200]
        candidate["speech_url"] = str(candidate["speech_url"] or "").strip()
        if candidate["speech_url"] and (urlparse(candidate["speech_url"]).scheme not in {"http", "https"}
                                        or not urlparse(candidate["speech_url"]).netloc):
            raise Wrong("Reading aloud: the server address must start with http:// or https://", "wrongAddress", field="speech_url")
        for key in ("speech_model", "speech_voice"):
            candidate[key] = str(candidate[key] or "").strip()[:200]
        from sim_gui import answer_checks
        candidate["answer_checks"] = answer_checks.clean(candidate["answer_checks"])
        candidate["turn_facts_checks"] = str(candidate["turn_facts_checks"] or "")[:10000]
        if candidate["layers_held"] not in {"ask", "out", "together"} or candidate["layers_touched"] not in {"ask", "keep", "give_back"}:
            raise ValueError("Unknown answer to a question about requests")
        if candidate["chat_talk"] not in {"ask", "always", "off"}:
            raise ValueError("Messages between chats: unknown mode")
        try:
            candidate["chat_talk_limit"] = int(candidate["chat_talk_limit"] or 0)
        except (TypeError, ValueError):
            candidate["chat_talk_limit"] = 0
        if not 1 <= candidate["chat_talk_limit"] <= 200:
            raise Wrong("Messages between chats: the limit is a number from 1 to 200", "wrongNumber", field="chat_talk_limit", low=1, high=200)
        if candidate["strong_help_mode"] not in {"ask", "auto", "button"}:
            raise ValueError("Help of a stronger model: unknown mode")
        for key, most in (("strong_help_chat_limit", 10000), ("strong_help_day_limit", 10000), ("strong_help_month_limit", 10000),
                          ("strong_help_calls", 1000)):
            try:
                value = float(candidate[key] or 0)
            except (TypeError, ValueError):
                value = -1
            if not 0 <= value <= most:
                raise Wrong(f"Help of a stronger model: a ceiling is a number from 0 to {most}", "wrongNumber", field=key, low=0, high=most)
            candidate[key] = int(value) if key == "strong_help_calls" else value
        candidate["library_embed_url"] = str(candidate["library_embed_url"] or "").strip()
        if candidate["library_embed_url"] and (urlparse(candidate["library_embed_url"]).scheme not in {"http", "https"}
                                               or not urlparse(candidate["library_embed_url"]).netloc):
            raise Wrong("Library: the embeddings address must start with http:// or https://", "wrongAddress", field="library_embed_url")
        candidate["library_embed_model"] = str(candidate["library_embed_model"] or "").strip()[:200]
        candidate["web_render"] = bool(candidate["web_render"])
        candidate["web_render_url"] = str(candidate["web_render_url"] or "").strip()
        render = urlparse(candidate["web_render_url"])
        if candidate["web_render_url"] and (render.scheme not in {"http", "https"} or not render.netloc
                                            or render.username or render.password):
            raise Wrong("Rendering pages: the server address starts with http:// or https://, without a login in it", "wrongAddress", field="web_render_url")
        # Profiles change only through their own commands (they may hold an encrypted key).
        candidate["settings_profiles"] = self.values["settings_profiles"]
        for key, default in (("thinking_stop_note", THINKING_NOTE), ("thinking_stop_close", THINKING_CLOSE)):
            text = str(candidate[key] or "").strip()
            if len(text) > 4000:
                raise Wrong("The text for a stopped reasoning is at most 4,000 characters", "wrongTooLong", field=key, most=4000)
            candidate[key] = text or default  # emptied: the standard words again
        from sim_gui.services.scripts import CHOICES as SCRIPT_CHOICES
        chosen = candidate["script_guard_scripts"] if isinstance(candidate["script_guard_scripts"], list) else []
        candidate["script_guard_scripts"] = [name for name in SCRIPT_CHOICES if name in chosen]
        candidate["script_guard_words"] = "\n".join(
            dict.fromkeys(line.strip()[:80] for line in str(candidate["script_guard_words"] or "").splitlines() if line.strip()))
        if len(candidate["script_guard_words"]) > 8000:
            raise Wrong("The list of words to leave alone is at most 8,000 characters", "wrongTooLong", field="script_guard_words", most=8000)
        candidate["secret_mask_words"] = "\n".join(
            dict.fromkeys(line.strip()[:400] for line in str(candidate["secret_mask_words"] or "").splitlines() if line.strip()))
        if len(candidate["secret_mask_words"]) > 8000:
            raise Wrong("The list of words to hide is at most 8,000 characters", "wrongTooLong", field="secret_mask_words", most=8000)
        candidate["compact_instructions"] = str(candidate["compact_instructions"] or "").strip()
        if len(candidate["compact_instructions"]) > 4000:
            raise Wrong("Compaction: the instructions are at most 4,000 characters", "wrongTooLong", field="compact_instructions", most=4000)
        candidate["custom_icons"] = icons.clean_icons(candidate["custom_icons"])
        candidate["app_logo"] = icons.clean_svg(candidate["app_logo"]) if candidate["app_logo"] else ""
        if 0 < candidate["ask_user_timeout"] < 60:
            raise Wrong("ask_user_timeout: at least a minute (60 seconds), or 0 to wait for the answer", "", field="ask_user_timeout")
        candidate["telegram_chat_id"] = str(candidate["telegram_chat_id"] or "").strip()
        if candidate["telegram_chat_id"] and not TELEGRAM_CHAT.fullmatch(candidate["telegram_chat_id"]):
            raise Wrong("Telegram chat ID: a number (such as 123456789 or -100…) or @channel_name", "", field="telegram_chat_id")
        for key, default in DEFAULTS.items():
            if isinstance(default, bool) and not isinstance(candidate[key], bool):
                raise ValueError(f"{key} must be a boolean")
        if not isinstance(candidate["mcp_enabled"], list) or not all(isinstance(n, str) for n in candidate["mcp_enabled"]):
            raise ValueError("mcp_enabled must contain server names")
        panels = candidate["pinned_panels"]
        if not isinstance(panels, list) or not all(isinstance(row, dict) and row.get("tab") in PANELS and row.get("side") in {"left", "right"}
                                                   for row in panels) or len({row["tab"] for row in panels}) != len(panels):
            raise ValueError("Invalid pinned panels")
        extensions = candidate["extensions_enabled"]
        if not isinstance(extensions, list) or len(extensions) > 100 or not all(
                isinstance(row, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{1,59}", row) for row in extensions):
            raise ValueError("Invalid extension list")
        candidate["extensions_enabled"] = list(dict.fromkeys(extensions))
        off = candidate["builtin_extensions_off"]
        if not isinstance(off, list) or len(off) > 100 or not all(
                isinstance(row, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{1,59}", row) for row in off):
            raise ValueError("Invalid extension list")
        candidate["builtin_extensions_off"] = list(dict.fromkeys(off))
        views = candidate["extension_views"]
        if not isinstance(views, dict) or len(views) > 100 or not all(
                re.fullmatch(r"[a-z0-9][a-z0-9-]{1,59}", str(name)) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,29}", str(view))
                for name, view in views.items()):
            raise ValueError("Invalid extension views")
        for key in ("permission_allow", "permission_ask", "permission_deny", "collapsed_workspaces"):
            if not isinstance(candidate[key], list) or not all(isinstance(row, str) and len(row) <= 400 for row in candidate[key]):
                raise ValueError(f"Invalid {key}")
        lasting = candidate["permission_projects"]
        if not isinstance(lasting, dict) or len(lasting) > 300 or not all(
                isinstance(folder, str) and 0 < len(folder) <= 1000 and isinstance(rows, list) and len(rows) <= 300
                and all(isinstance(row, str) and len(row) <= 400 and LASTING_RULE.fullmatch(row) for row in rows) for folder, rows in lasting.items()):
            raise ValueError("Invalid rules of a project")
        candidate["permission_projects"] = {folder: list(dict.fromkeys(rows)) for folder, rows in lasting.items() if rows}
        hosts = candidate["web_allow_hosts"]
        if not isinstance(hosts, list) or len(hosts) > 200 or not all(
                isinstance(row, str) and LOCAL_ADDRESS.fullmatch(row.strip()) for row in hosts):
            raise Wrong("Invalid local addresses", "localAddressInvalid", tab="permissions")
        candidate["web_allow_hosts"] = list(dict.fromkeys(row.strip().lower() for row in hosts))
        approval_rules(candidate["mcp_approvals"])
        candidate["custom_prompts"] = clean_prompts(candidate["custom_prompts"])
        from sim_gui.services import commands
        candidate["custom_commands"] = commands.clean(candidate["custom_commands"])
        hidden = candidate["hidden_prompts"]
        if not isinstance(hidden, list) or len(hidden) > 200 or not all(isinstance(row, str) and len(row) <= 80 for row in hidden):
            raise ValueError("Invalid hidden prompts")
        if not isinstance(candidate["active_system_prompt"], str) or len(candidate["active_system_prompt"]) > 80:
            raise ValueError("Invalid system prompt choice")
        candidate["external_agents"] = external_models.clean(candidate["external_agents"], self.values["external_agents"])
        candidate["research_services"] = research.clean_services(candidate["research_services"], self.values["research_services"])
        candidate["research_profiles"] = research.clean_profiles(candidate["research_profiles"])
        if candidate["research_profile"] not in research.PROFILE_IDS | {row["id"] for row in candidate["research_profiles"]}:
            # A profile that was just removed leaves the general one; a name nobody has is refused.
            if candidate["research_profile"] != self.values["research_profile"]:
                raise ValueError("Unknown research profile")
            candidate["research_profile"] = "general"
        if candidate["fallback_model"] and candidate["fallback_model"] not in {row["id"] for row in candidate["external_agents"]}:
            raise Wrong("The fallback model is not among Other models", "", field="fallback_model")
        if candidate["goal_judge"] and candidate["goal_judge"] not in {row["id"] for row in candidate["external_agents"]}:
            raise Wrong("The model that checks goals is not among Other models", "wrongGoalJudge", field="goal_judge")
        if candidate["screen_where"] not in {"new", "open"}:
            raise ValueError("screen_where: new or open")
        if candidate["screen_model"] not in {"", *(row["id"] for row in candidate["external_agents"])}:
            if candidate["screen_model"] != self.values["screen_model"]:
                raise Wrong("The model that looks at the screen is not among Other models", "", field="screen_model")
            candidate["screen_model"] = ""  # it was just taken out of them
        if candidate["screen_key"]:
            from .screen_key import parse
            if parse(candidate["screen_key"]) is None:
                raise Wrong("The key for asking about the screen needs Ctrl or Alt", "shortcutNeedsModifier", field="screen_key")
        candidate.update(connections.checked(candidate))
        if not isinstance(candidate["disabled_tools"], list) or not all(isinstance(n, str) and n.isidentifier() for n in candidate["disabled_tools"]):
            raise ValueError("Invalid tool selection")
        if not isinstance(candidate["shortcuts"], dict) or not all(isinstance(v, str) and len(v) <= 40 for v in candidate["shortcuts"].values()):
            raise ValueError("Invalid keyboard shortcut")
        engine = Path(candidate["engine_path"]).expanduser().resolve()
        if not is_engine(engine) or engine.name != "agent_sim":
            raise Wrong("Choose the agent_sim directory containing core/stream.py", "", field="engine_path")
        candidate["engine_path"] = str(engine)
        if candidate["mode"] not in self.modes(engine):
            raise ValueError("Unknown agent mode")
        if updates.get("clear_api_key"):
            candidate.pop("protected_key", "")
        if updates.get("api_key", "").strip():
            candidate["protected_key"] = protect(updates["api_key"].strip())
            candidate["key_host"] = candidate["ollama_host"] or "http://localhost:11434"
        if updates.get("clear_telegram_token"):
            forget_key(candidate.pop("protected_telegram_token", ""), TELEGRAM_KEYRING)
        token = str(updates.get("telegram_token") or "").strip()
        if token:
            if not TELEGRAM_TOKEN.fullmatch(token):
                raise Wrong("Telegram bot token: the 123456789:ABC… line from @BotFather", "", field="telegram_token")
            candidate["protected_telegram_token"] = protect(token, TELEGRAM_KEYRING)
        render_key = str(updates.get("web_render_key") or "").strip()
        if render_key and (len(render_key) > 4096 or any(ord(ch) < 33 or ord(ch) == 127 for ch in render_key)):
            raise Wrong("Rendering pages: the key is one line without spaces", "", field="web_render_key")
        if updates.get("clear_web_render_key") and candidate.get("protected_web_render_key"):
            forget_key(candidate.pop("protected_web_render_key", ""), RENDER_KEYRING)
            candidate["web_render_key_at"] = int(time.time())
        if render_key:
            candidate["protected_web_render_key"] = protect(render_key, RENDER_KEYRING)
            candidate["web_render_key_at"] = int(time.time())
        connections.sync(candidate)
        self.write(candidate)
        self.values = candidate
        connections.let_go(candidate, before)
        return self.public()

    # Saved connections: a server, its key and what goes with it ---------------------------------
    def use_connection(self, identifier):
        self.values = connections.used(self.values, identifier)
        return self.keep()

    def save_connection(self, name, updates):
        """What the page's fields hold as a connection of its own, which is the one in use then. Its key: the one typed, or
        a copy of the present one for the same server."""
        old, updates = self.values, {key: value for key, value in updates.items() if key in connections.KEYS or key == "api_key"}
        name = connections.clean_name(old, name)
        key = self.api_key() if connections.same(updates.get("ollama_host", old["ollama_host"]), old["ollama_host"]) else ""
        self.values = connections.begun(old, name)
        try:
            return self.save({**updates, "api_key": str(updates.get("api_key") or "").strip() or key}, "change")
        except Exception:
            self.values = old
            raise

    def take_key(self, identifier):
        """The key offered for the connection in use (connections.offer), at the user's word."""
        offered = connections.offer(self.values)
        if not offered or offered["connection"] != identifier:
            raise ValueError("This key is not for this server")
        return self.save({"api_key": unprotect(connections.find(self.values, identifier)["protected_key"])})

    def connection_works(self, identifier):
        """A message goes to it: it is the user's from now on, whatever file it came with."""
        row = connections.find(self.values, identifier)
        if row and row.get("imported"):
            self.values["connections"] = [{key: value for key, value in one.items() if key != "imported"} if one is row else one for one in self.values["connections"]]
            self.keep()

    def rename_connection(self, identifier, name):
        name = connections.clean_name(self.values, name, identifier)
        if connections.find(self.values, identifier) is None:
            raise ValueError("This connection no longer exists")
        self.values["connections"] = [{**row, "name": name} if row["id"] == identifier else row for row in self.values["connections"]]
        return self.keep()

    def delete_connection(self, identifier):
        row = connections.find(self.values, identifier)
        if row is None:
            raise ValueError("This connection no longer exists")
        others = [one for one in self.values["connections"] if one["id"] != identifier]
        if not others:
            raise ValueError("The only connection cannot be deleted")
        if self.values["connection"] == identifier:
            self.values = connections.used(self.values, others[0]["id"])
        self.values["connections"] = [one for one in self.values["connections"] if one["id"] != identifier]
        connections.let_go(self.values, row.get("protected_key", ""))
        return self.keep()

    # Settings profiles: saved sets of settings to switch between -------------------------------
    def keep(self):
        connections.sync(self.values)
        self.write(self.values)
        return self.public()

    def save_profile(self, name, identifier=""):
        """The connection and the agent's settings as they are now, under a name. The API key goes
        with them (encrypted, its own copy), so a profile can point at another server."""
        import time
        import uuid
        name = " ".join(str(name or "").split())[:60]
        if not name:
            raise ValueError("Name the profile")
        profiles = [dict(row) for row in self.values["settings_profiles"]]
        old = next((row for row in profiles if (identifier and row["id"] == identifier)
                    or (not identifier and row["name"].casefold() == name.casefold())), None)
        if old is None and len(profiles) >= 20:
            raise ValueError("At most 20 profiles")
        row = {"id": old["id"] if old else uuid.uuid4().hex[:12], "name": name,
               "values": profile_values(self.values), "saved": round(time.time())}
        key = self.api_key()
        if key:
            row["protected_key"] = protect(key)
        if old is not None:
            forget_key(old.get("protected_key", ""))
            profiles[profiles.index(old)] = row
        else:
            profiles.append(row)
        self.values["settings_profiles"] = profiles
        self.values["active_profile"] = row["id"]
        return self.keep()

    def apply_profile(self, identifier):
        row = next((row for row in self.values["settings_profiles"] if row["id"] == identifier), None)
        if row is None:
            raise ValueError("No such profile")
        self.save(dict(row["values"]))  # checked like any change of settings
        if row.get("protected_key"):
            key, before = unprotect(row["protected_key"]), self.values.get("protected_key", "")
            if key != self.api_key():
                self.values["protected_key"] = protect(key)
                self.values["key_host"] = self.values["ollama_host"] or connections.USUAL
                connections.sync(self.values)
                connections.let_go(self.values, before)
        self.values["active_profile"] = identifier
        return self.keep()

    def rename_profile(self, identifier, name):
        name = " ".join(str(name or "").split())[:60]
        if not name:
            raise ValueError("Name the profile")
        for row in self.values["settings_profiles"]:
            if row["id"] == identifier:
                row["name"] = name
                return self.keep()
        raise ValueError("No such profile")

    def delete_profile(self, identifier):
        profiles = self.values["settings_profiles"]
        row = next((row for row in profiles if row["id"] == identifier), None)
        if row is None:
            raise ValueError("No such profile")
        forget_key(row.get("protected_key", ""))
        self.values["settings_profiles"] = [item for item in profiles if item["id"] != identifier]
        if self.values.get("active_profile") == identifier:
            self.values["active_profile"] = ""
        return self.keep()

    @staticmethod
    def modes(engine: Path) -> list[str]:
        return sorted(p.parent.name for p in (engine / "models").glob("*/run.py"))

    def catalog(self) -> dict:
        engine = Path(self.values["engine_path"])
        bundled, coming = bundled_servers(coming=True), server_packages.missing()
        mcp = configured_servers(engine, self.values["mcp_overrides"], bundled)
        # What the engine's file or the app itself has: hidden, it can be brought back (removed_mcp).
        base = configured_servers(engine, {}, bundled)
        # "bundled": the app's own server, as it comes (not replaced by a configuration of the same name);
        # "own": added in Settings only, so taking it out is for good; "browser": runs the app's own browser;
        # "coming": what it runs on is being installed.
        servers = [{"name": name, "transport": conf.get("transport", "stdio"),
                    "overridden": name in self.values["mcp_overrides"],
                    "enabled": name in self.values["mcp_enabled"], "bundled": bundled.get(name) == conf, "own": name not in base,
                    "browser": is_own(conf, "browser"), "coming": name in coming and bundled.get(name) == conf}
                   for name, conf in mcp.items() if isinstance(conf, dict)] if isinstance(mcp, dict) else []
        skills = list_skills(engine, self.directory, self.values["skills_install_target"], self.values["skills_custom_path"])
        return {"modes": self.modes(engine), "mcp": servers, "skills": skills,
                "removed_mcp": [name for name, conf in self.values["mcp_overrides"].items() if conf is None and name in base]}

    def text(self, key: str) -> str:
        """A native dialog's text in the interface language."""
        from sim_gui.i18n import text
        return text(self.values.get("language"), key)

    def page_translations(self) -> dict:
        """What the page starts with: its language and English whole, the others by their names. Another
        language comes when it is chosen (Bridge.tell_words)."""
        whole = {"en", self.values.get("language")}
        return {code: i18n.strings(code) if code in whole else {"languageName": name} for code, name in i18n.names().items()}

    @staticmethod
    def translations() -> dict:
        result = {}
        for path in (ROOT / "sim_gui" / "frontend" / "locales").glob("*.json"):
            if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", path.stem):
                continue
            try:
                dictionary = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(dictionary, dict):
                    result[path.stem] = dictionary
            except (OSError, ValueError):
                continue
        return result
