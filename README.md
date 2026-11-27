<div align="center">

<img src="packaging/linux/agent-sim.svg" width="88" alt="">

# Workroom Agent

**A desktop workroom for AI agents that run on your own GPU.**

Your model, your files, your machine — and an agent that reads the code, edits it with your approval,<br>
runs the commands and keeps llama.cpp's prompt cache warm, so a long chat stays fast.

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-c46c4b)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[Why](#why-workroom-agent) · [See it work](#see-it-work) · [Quick start](#quick-start) · [All features](#all-features) · [FAQ](#faq)

</div>

<br>

![One message: the agent plans, edits with approval, runs the tests and reports](docs/media/hero.gif)

<sub>One message: a plan from the real code, a task list, an edit approved for the session, the tests run with
your OK, every change one click away. Recorded from the app itself; only the model's replies are scripted, to keep
the clip short ([scripts/demo](scripts/demo)).</sub>

## Why Workroom Agent

<table>
<tr>
<td width="50%" valign="top">

### 🏠 Nothing leaves your computer

Chats, settings, keys and code stay on your disk. The app talks to the model server **you** point it at
— llama.cpp on your GPU, Ollama, or any OpenAI-compatible API — and to nothing else unless you switch
it on (Telegram notifications, your own speech server).

</td>
<td width="50%" valign="top">

### ⚡ Built for one GPU

An agent easily makes llama.cpp read the whole conversation again: a planner with its own prompt, a
tool list that changes, a mode written into the system prompt. Here the planning request shares the
working request's prefix, the tools never change, and the mode travels with your message — so the
server finds the prompt in its cache. **Every answer shows how much came from the
cache, and why anything was lost.**

</td>
</tr>
<tr>
<td valign="top">

### 🛡️ You stay in charge

Each edit and command can wait for your OK, right above the message field. Review changes hunk by
hunk, **undo a whole turn** — including what console commands changed — and set rules: always allow,
always ask, never.

</td>
<td valign="top">

### 🎨 Yours to shape

Themes (or let an AI write one for you), your own icons, logo and "thinking" animations, extensions
that add tabs and panels, hooks before and after tool calls, and an interface in **15 languages**.

</td>
</tr>
</table>

## See it work

### A console you share with the agent

Every chat has its own shell (PowerShell on Windows, bash on Linux) — even a new chat before its first
message. Run something yourself and the agent sees it with your next message; it runs its commands
in the same shell, and you watch them land.

![You run a command, the agent goes on from it in the same console](docs/media/console.gif)

### Subagents, each in a tab of its own

Hand parts of a task to subagents. Each one gets its own conversation in its own tab — watch it read
and think while the main agent waits, or let it run in the background — and the main agent gathers
what they found. With llama.cpp's slots switched on, a subagent takes a free slot (or the chat's cache
is saved to the server's disk meanwhile), so the chat does not have to be read again after it.

![The main agent sends two reviewers; each works in its own tab](docs/media/agents.gif)

### Changed your mind? Take the whole turn back

Every turn keeps copies of the files it touched. Look at what it changed, then put all of it back with
two clicks — later turns included, and the agent is told the files are as they were.

![A turn's files, its diff, and the turn reverted](docs/media/undo.gif)

### Every change in front of you

Files changed in a turn, line by line, against the start of the chat or against Git. Approve edits one by
one, hunk by hunk, or for the whole session.

![The session's changes and a file's diff](docs/media/changes.png)

### Where did the time go?

The turn timeline lays one turn out on a time axis: reading the prompt, reasoning, writing, each tool,
the time it waited for you, and each subagent on its own lane — with the share of the prompt the server
took from its cache.

![The turn timeline: prompt reading, reasoning, tools and approvals on one axis](docs/media/timeline.png)

### Make it look like yours

Switch themes in one click and see the chat change behind the settings. Add your own SVG, GIF or WebP
animation for the moments the model reasons and a tool works.

![Themes tried on one by one, then a custom thinking animation](docs/media/customize.gif)

### Speaks your language

English, Русский, Українська, Polski, Deutsch, Français, Español, Português, 中文, 한국어, Tiếng Việt,
हिन्दी, বাংলা, العربية and اردو.

![The interface in all fifteen languages, one after another](docs/media/languages.gif)

## Quick start

**You need:** Windows 10/11 or Linux · Python 3.11+ · Google Chrome or Microsoft Edge (the window
opens as an app window of either) · a model server: [llama.cpp](https://github.com/ggml-org/llama.cpp)'s
`llama-server`, Ollama, or any OpenAI-compatible API.

```text
your-folder/
├── agent_sim/          ← the engine (the agent, its tools, MCP, skills)
└── agent_sim_gui/      ← this application
```

On Windows:

```powershell
cd agent_sim_gui
.\setup.bat      # creates .venv, installs the app's and the engine's dependencies
.\start.bat      # opens Workroom Agent
```

Then:

1. **Settings → Connection** — the server's address (for example `http://localhost:8080/v1`) and the model.
2. **Add a workspace** with the folder button in the sidebar, or pick a folder under the message field.
3. **Choose how much the agent may do** — ask before changes, accept edits, plan only, full access — and describe the task.

Approvals and the agent's questions appear right above the message field. **Settings → About → Create
shortcut** puts it in the Start menu.

<details>
<summary><b>More ways to start it</b></summary>

```powershell
.\start-console.bat    # with a console window, to see what the app prints
.\.venv\Scripts\python.exe main.py --engine-path "D:\agent_sim" --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # the built-in Qt window instead of Chrome/Edge
```

On Linux, `./build.sh` (or `build.bat` on Windows) packs the app and the engine into one archive with
an installer and an updater that keeps your own changes; see
[packaging/linux/README-LINUX.md](packaging/linux/README-LINUX.md).

</details>

## All features

<details>
<summary><b>Chats and workspaces</b></summary>

- Workspaces: a name, one or more folders and their chats, shown as a tree.
- Many chats at once, each with its own engine process, permissions, memory and MCP connections.
- Two chats side by side; an outline of a long chat; bookmarks; search across every chat with filters.
- Edit, delete or resend a message; branch a new chat from any message; write an answer again and keep
  the earlier ones as variants.
- "Ask about this": select text in an answer to quote it in your next message.
- File paths in answers are links: they open the file at the line, or its changes.
- Images and files by drag and drop or paste.
- Import sessions from the engine's command line; export a chat as Markdown or HTML.
- Deleted chats wait in the trash; the database is copied every day.

</details>

<details>
<summary><b>The agent at work</b></summary>

- Permission modes (ask before changes, accept edits, plan only, full access) and allow / ask / deny rules.
- A planning step before each turn that may read the project, switchable per message.
- The agent's task list, live, above the message field.
- `/goal <condition>` — the chat keeps working turn after turn until a check says the condition is met.
- Subagents in the background or one at a time, each in its own tab with its own conversation.
- Messages sent while the agent works wait for its current step — or go in at once with **Send now**.
- "Stop thinking" for a model that reasons too long; it then acts on what it has worked out.
- Skills: `/skill-name task` runs an installed skill with your message; `/skills` lists them.
- MCP servers, including a browser the agent drives, which you can watch and take over.
- Hooks: your scripts before or after tool calls — check, refuse, change arguments, run a linter.
- Undo a turn: files the agent wrote and files its console commands changed (a hidden Git repository
  per chat keeps the copies; your project's own `.git` is never touched).
- A notebook the agent keeps across all chats; project instructions in `AGENTS.md`.
- Scheduled tasks, desktop and Telegram notifications — with approvals from your phone if you want them.

</details>

<details>
<summary><b>Local models</b></summary>

- The planning request repeats the working request, so both share the server's cache.
- The permission mode and the tools that ask for approval travel with your message, not in the system
  prompt; deferred tools are called through one fixed tool, so the tool list never changes.
- llama.cpp slots: each chat keeps its own slot and subagents take free ones. With `--slot-save-path`, a
  chat's cache is saved to the server's disk while something else uses its slot, and loaded back.
- The context meter counts what the server reports; automatic compaction; a model that falls silent is
  given up; a turn cut off by the network is tried again, then on a fallback model.
- Statistics across all chats: tokens, time and cache use by day and by model, the longest turns.

</details>

<details>
<summary><b>Interface</b></summary>

- 15 languages; light, dark and your own themes — paste JSON an AI wrote from the built-in format guide.
- Your own icons, logo and animations (SVG, GIF, WebP or PNG while the model reasons or a tool works).
- Extensions: small sandboxed blocks with a tab, a panel or a line under the message field
  ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Voice input through a speech recognition server of your own (whisper.cpp or OpenAI-style).
- Keyboard shortcuts for everything, a command palette, a tray icon.

Each feature that changes how the agent works can be switched off in Settings.

</details>

## FAQ

**Which models work?** Anything behind an OpenAI-compatible API. The app is tuned for llama.cpp's
`llama-server` (prompt cache, slots, its token counts); Ollama, OpenRouter and other compatible servers
work too. Models that call tools well do best — the agent edits files and runs commands through tools.

**Does my code go anywhere?** Only to the model server you configure. If that is a local llama.cpp,
nothing leaves your computer.

**Why is the agent a separate engine?** The engine (`agent_sim`) also runs on its own from the command
line. The desktop app runs one engine process per chat and never changes the engine's configuration or
sources. Its repository will be linked here when it is published.

**Where is my data?** In the app's data folder (**Settings → About** opens it): chats in SQLite,
settings, the notebook, attachments. The API key is protected with Windows DPAPI, or the system
keyring on Linux. `scripts/recover_chats.py` finds chats deleted from the database in a copy of the folder.

**macOS?** Not tested yet.

## Known limits

- The engine writes its approval messages in Russian; in other languages the app builds the approval card
  from the call itself and keeps the engine's text one click away.
- The layout is not mirrored for Arabic and Urdu yet (text in messages reads right to left).
- Saving a chat's cache to disk needs llama.cpp started with `--slot-save-path`; the files are large
  (hundreds of MB to a few GB for a long conversation).
- File views and diffs are read-only: editing is the agent's work.

## Development

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # only where Chrome is not installed
.\.venv\Scripts\python.exe -m pytest -q tests
```

The tests use the real engine next to this folder and a local scripted OpenAI-compatible server — no
real model is called. `scripts/demo/record.py` records the GIFs above the same way (it needs ffmpeg).

```text
agent_sim_gui/
├── main.py                 # entry point
├── sim_gui/
│   ├── app.py              # start-up, the fallback Qt window
│   ├── web_host.py         # the Chrome/Edge window, local WebSocket and pages
│   ├── bridge.py           # the page's requests, chats, streaming
│   ├── terminal_host.py    # the chats' consoles
│   ├── engine/             # the engine process: worker, model gate, slots, hooks, review…
│   ├── services/           # settings, storage, search, skills, statistics, voice, console…
│   ├── frontend/           # HTML, CSS and JavaScript of the interface, locales
│   └── builtin_extensions/ # the turn timeline
├── scripts/                # translations, chat recovery, demo recording
├── docs/                   # guide, extension and theme formats, architecture, media
├── packaging/              # Linux build
└── tests/
```

HTML, CSS and JavaScript only draw the interface; processes, permissions, files, settings, keys and
storage are Python. No Node.js and no frontend build.

## Translations

Interface texts live in [sim_gui/frontend/locales](sim_gui/frontend/locales), with `en.json` as the
source. To add a language, copy `en.json`, name it by the language code (`pt-BR.json`), translate the
values and set `languageName`. [scripts/locales.py](scripts/locales.py) keeps every language complete:

```powershell
python scripts/locales.py check            # every language has every string and the same {placeholders}
python scripts/locales.py missing todo     # what each language lacks, in English, one file per language
python scripts/locales.py merge todo       # the translated files back in
```

A detailed guide to every part of the app is in [docs/GUIDE.ru.md](docs/GUIDE.ru.md) (Russian for now).

## License

Not decided yet; it will be added before the first public release.
