<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**A desktop workroom for AI agents that run on your own GPU.**

A coding agent for local models and cloud APIs, from one chat to multi-agent schemes.<br>
It reads your code, edits it with your approval and runs commands.<br>
It keeps the prompt cache warm, so long chats stay fast on your GPU and cheap in the cloud.

**Ready presets:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — or any OpenAI-compatible address.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-13%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

**English** · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · [Polski](README.pl.md) · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[Download](#download) · [What it does](#what-it-does) · [See it work](#see-it-work) · [All features](#all-features) · [FAQ](#faq)

</div>

<br>

![One message: the agent plans, edits with approval, runs the tests and reports](docs/media/hero.webp)

<sub>One message: a plan from the real code, a task list, an edit approved for the session, each command
shown before it runs, the tests passing, and every change in a tab of its own. Recorded from the app itself; only the model's replies are scripted, to keep
the clip short ([scripts/demo](scripts/demo)).</sub>

## What it does

- **Local.** Chats, settings and API keys are stored on your disk. The app connects only to the model server you choose (llama.cpp, Ollama, Strata or any OpenAI-compatible API) and to services you turn on yourself, such as notifications. If you ask for a model of your own, the app also downloads an engine from GitHub and a model from Hugging Face, and only after you press the button that names their size.
- **Fast on one GPU.** Agents often make the model server read the whole conversation again. Workroom Agent keeps the start of the prompt the same from request to request: the planning step shares it, the tool list does not change, and the history keeps each message as the server read it. llama.cpp and Strata reuse their cache, and each answer shows how many tokens came from it.
- **99% from the cache, measured on OpenRouter.** Checked on 16 December 2026: of the 617M input tokens sent in one day, 611M came from the cache and only 6.13M were read anew. The reason is the same as with local models: the history keeps each message as the provider read it, and the system prompt stays the same. Each chat also sends OpenRouter a `session_id` of its own, which keeps the chat with the provider that holds its cache. Claude, and Qwen served by Alibaba, cache only when the request asks for it; the app asks by itself.
- **99.4% from the cache on Anthropic's own API too.** Measured with Claude Fable 5.2 in an hour of work on 15 December 2026: of 32.6M input tokens, 32.4M (99.4%) were read from the cache, 0.2M (0.6%) were new and were written into it for the next request, and only 118 tokens (0.0004%) were read without the cache. The app marks the end of each request for Claude's cache, so the next one finds everything before it there.
- **Approvals and undo.** Edits and commands can wait for your approval. You can review changes hunk by hunk, undo a whole turn (including what its commands changed), or switch off a single request and keep everything you asked for after it. Rules per tool say what is allowed, asked about or denied.
- **In a window or in a terminal.** `workroom` opens the same chats in your terminal, over SSH as well, and `workroom run` does one task for a script. A chat begun in one goes on in the other.
- **Closed means closed.** Files, folders and whole projects can be closed to AI models. A password or a token has a name, and the model sees the name, never the value ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- **Your other computers too, screens included.** A server over SSH, a laptop after six digits are compared, a phone: the agent runs commands on one of them or on a whole group at once and moves files. Open a computer's screen to it, and it sees that screen and uses its mouse and keyboard, while a sign with a stop button stands there.
- **Customizable.** Themes, icons, extensions with their own tabs and panels, and hooks before and after tool calls. The interface is translated into 15 languages.
- **Notifications.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, e-mail, Lark, Feishu, Mattermost or a webhook. Approvals and questions can be answered from ntfy, Matrix, Zulip, Telegram or your own server. Adding another service takes one Python file.
- **Automation.** Webhooks start the agent from CI, cron or any script. Schemes connect several agents into one workflow, for example a developer and a reviewer on another model. A webhook can run a whole scheme: a server's error report becomes a fix that is reviewed, checked, pushed and deployed while you sleep. Watchers tell you when a page, a folder or a server changes, and what you showed once in the browser is done again without a model. `--server` runs everything without a window.

## See it work

### Ready in half a minute

The first run asks three things: the language and the look, the model, and the folder to work in. For the
model it offers one picked for your computer, downloaded and started with one button; or it finds
llama.cpp, Strata, Ollama, LM Studio, vLLM or Jan already running here; or it takes a cloud (OpenRouter,
Claude, OpenAI, DeepSeek, Groq, Mistral and more) with your key, which it checks before saving.

![The first run: the language, the size, a model picked for this computer, the server found on it, the first task](docs/media/setup.webp)

### Your model server, started by the app

Pick the engine and a ready setting: one chat with the whole context, several chats and subagents,
little video memory or the processor only. The app finds the program, lists the models already on
your computer (Strata's own, Ollama's, GGUF files from LM Studio, Hugging Face and your folders, each
with its vision file) and writes the command it will run. It starts the server, watches until it
answers and stops it when the app closes.

![A model server: a ready setting, a model found on this computer, Strata's own name for it, started](docs/media/servers.webp)

### Your own model and a cloud, one press apart

Save each connection under a name: the model on your computer, OpenRouter, Claude. One press switches the
app to another, or you take a model of another connection for one chat alone: the menu says how much of that
chat it has to read first, and the other chats stay with theirs. Each connection keeps its own model, context
size and generation settings, and a key goes to its own server only.

![Three saved connections, switched with one press; then a cloud model taken for one chat while the others stay](docs/media/connections.webp)

### A console you share with the agent

Every chat has its own shell (PowerShell on Windows, bash on Linux) — even a new chat before its first
message. Run something yourself and the agent sees it with your next message; it runs its commands
in the same shell, and you watch them land.

![You run a command, the agent goes on from it in the same console](docs/media/console.webp)

### The same chats in your terminal

Type `workroom` in the folder of a project, or `workroom "what you want"`. It is the same app without its window: the
same chats, models, tools, permissions and memory. A chat begun in a terminal stands in the window too, and what you
write in one shows up in the other at once. The agent asks before it changes anything, and only a digit answers: the
words you are typing at that moment do not allow a command by accident.

`/` opens the commands. A few words find one by what it does, or a setting: the settings are all there, and one changed in
the terminal is changed in the window too.

Over SSH it is no different. When the line breaks in the middle of a task, the agent goes on, and `workroom continue`
brings you back to it. `workroom serve` shows the full window of a server in your own browser, and `workroom run "..."`
does one task for a script: the answer goes to stdout, and the exit code says how it ended.

![A request typed after the command workroom; the agent reads, edits, asks before it runs the tests and answers. Then the same chat in the window, and a message written there that shows up in the terminal](docs/media/terminal.webp)

### Ask about anything on the screen

Press `Ctrl+Alt+S` in any program. The screen darkens a little: click a window or draw around a piece of the
screen, ask, and the answer is written on a small card beside it. **Continue in the chat** makes a chat of
it. The screen is looked at only then, and before a picture goes to a server for the first time, the card
asks.

![An error message clicked on the darkened screen, a question typed on the card beside it, the answer written there, and the same talk opened as a chat](docs/media/screen.webp)

### Works on your other computers, screen included

Add a server over SSH, or a laptop in the next room: one command on it, six digits to compare. The agent then
runs commands there, on one computer or on a whole group at once, and moves files both ways. Open a device's
screen to it, and it sees that screen and uses its mouse and keyboard, as it can on this computer: it reads what
a program says there and presses the button that no command can press. It works over SSH too, where Python is all
that computer needs. Windows and Linux with X11 work in full. For Wayland
(only to look, with `grim` installed) and macOS it is written, but not tried on a real computer yet.

- **Closed until you open it**, for each device by itself: only to look, or to control as well. The card that
  asks shows on the picture where the mouse is going to click, until you allow more.
- **Whoever sits there comes first.** While the agent looks, a sign stands on that screen with a button that stops
  it at once; while somebody uses the mouse or the keyboard, the agent waits.
- **You see what it sees.** The picture stands in the answer. It goes to the model of the chat and stays in the chat
  on your computer, not on the other one.

![An invoice program on a laptop does not open: the agent looks at its screen, starts the stopped database with a command and presses Retry there](docs/media/devices.webp)

### It draws what words cannot say

Ask for options and the agent draws them right in its answer: a mockup, variants side by side, a
diagram or a small chart, in your theme's colours. A button in the drawing puts your choice into the
message box, for you to send. The drawing runs in a sandbox that reaches neither the app nor the
internet, and its code is one click away.

![Two layouts of a table drawn in the answer; a click on one puts the choice in the message box](docs/media/visuals.webp)

### Point at what should change

Open your site in the agent's browser, press **Point** and click what you want different: a button, a heading,
a gap. Say what to change at each place, on one page or several, and send them all as one message. The agent
knows which element each one is and where its style is written. Under its answer you see every place before and
after, and one button puts it all back.

![Two places of a page pointed at with a few words each; the agent edits the code, and each place is shown before and after](docs/media/point.webp)

### Show it once, and it is done again

Press **Record** in the agent's browser and do something the way you always do: sign in, choose the month,
download the invoice. The app writes it down as steps in plain words, leaves out the wrong clicks, and takes the
password from its Secrets instead of recording it. From then on it does it by itself, without a model: by a
button, on a schedule, or when a watcher says so. Before a step that pays, sends or deletes, and when the site
has changed, it asks.

![A download recorded once on a site, its steps in words, then done again by the app with the invoice in the project](docs/media/actions.webp)

### Research that shows you its plan first

Switch research on and ask a question that needs sources. Before it searches, the agent shows a
brief: how it understood the question, what it will find out and where it will search. Start it,
pick another depth or write what to change. Then it runs several queries at once, on the built-in
services or on your own SearXNG or paid API, reads the pages as text, notes findings with quotes the
app checks against the page, and answers with the pages it read.

![A question, the research brief, several queries at once, pages read, and an answer with its sources](docs/media/research.webp)

### What it remembers, in the open

The agent's notes are a page you can read and change. Each one says where it came from, how long it holds and
how often it was of use. What is out of date goes to Past, and two notes that disagree are put side by side for
you to choose. Under an answer, one folded line names the notes it really drew on.

![An answer with a line naming the two notes behind it, then the Memory page: two notes that disagree, one of them chosen, and the outdated ones in Past](docs/media/memory.webp)

### Subagents, each in a tab of its own

Hand parts of a task to subagents. Each one gets its own conversation in its own tab — watch it read
and think while the main agent waits, or let it run in the background — and the main agent gathers
what they found. With llama.cpp's slots switched on, a subagent takes a free slot (or the chat's cache
is saved to the server's disk meanwhile), so the chat does not have to be read again after it.

A subagent that is stuck asks the main agent first, which answers from the chat; only what it cannot
settle comes to you. A subagent can also run on another model of **Settings → Other models** — another
server, another provider — in a tab of its own like the rest.

![Two reviewers: one asks the main agent and is answered, the other runs on another provider's model](docs/media/agents.webp)

### Chats that write to each other

Two projects share one computer, and one chat is about to get in the other's way. Tell it “ask the
game's chat to start no new builds, I'm updating the graphics driver”: it writes to the agent there and
shows you the answer. The request stands in both chats until you press **All done**, even after a
restart of the computer. Ask the waiting chat for a build all the same, and it reminds you first; once
the driver is in, it goes on by itself. To the other chat it is an agent's request, never your
permission, and you are asked before the first message.

![One chat asks another to start no new builds while the graphics driver is updated: the answer, a reminder, and the build that starts by itself after “All done”](docs/media/chats.webp)

### Schemes: a team of agents you draw

Draw blocks — a planner, a coder, a reviewer — each with its own system prompt, its own tools (all,
read-only, chosen or none), MCP and subagents; open a block's advanced settings and it gets its own
model and provider, reasoning, temperature and the rest, its own MCP servers and tools, as many
subagents as you allow. Link them, and say in your own words when the work
goes along each line ("the tests fail", "the layout changed") — the block reads it and picks its
route — or take a ready template: always, when sure, when not sure, when it mentions something. The
main block checks the work against what counts as done and sends it back for another round —
continuing the block's conversation or starting it over — until it is. The Finish card on the canvas
says what counts as done, can run checks first (the tests: a failure goes back to the block you
choose, with its output), and what happens then: notify, commit, push, deploy.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![A scheme: a link's condition in your own words, the reviewer on its own model, a run sent back once and done](docs/media/schemes.webp)

### Each agent gets only what it needs

In a scheme, every block has its own tools, MCP servers, model and permissions. Here the researcher
has the internet — the network server, and of its tools only `http_request` — and reads the
service's current docs; the coder has no internet and no MCP, only the file tools it was given.
When it needs something from the web, it asks the researcher, who looks it up and answers. In the
same way, the one block that may send data out can be the one that checks it is safe to send.

![A researcher with the internet and a coder without: the coder asks, the researcher reads the current docs and answers](docs/media/access.webp)

<sub>The docs page is served on this computer for the clip; the request to it goes through the
network server that comes with the app.</sub>

### Webhooks: the agent on call

A webhook has its own address and token, a folder, and instructions. Post a message and files to
it — `curl`, CI, a script's error handler — and the agent gets to work; when it is done the app can
commit and push, run a command and tell your phone. Approvals during the run go to your two-way
channels. On a server, `main.py --server` runs without a window. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![A failed nightly job calls the webhook; the agent fixes the code and asks your phone (ntfy) before editing and pushing](docs/media/automation.webp)

<sub>The phone is drawn over the clip; what it shows is what the app sent to a local ntfy server, and its
buttons answer through it, as ntfy's app does.</sub>

### A server that fixes itself: a webhook runs a scheme

A webhook can start a scheme instead of one agent. The parser on your server breaks at 3 a.m., and its
error handler posts the log to the webhook. The scheme takes it from there, in its own folder: the
fixer finds the cause in the log and fixes the code, the main block reviews the fix, and the parser
runs as the check — a failure goes back to the fixer with its output. Then the scheme pushes the fix,
puts the parser back on the server and tells your phone what broke and what it did. Nobody has to be
awake. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![The parser on a server crashes and posts its log; a scheme fixes it, reviews it, runs it, pushes, deploys and tells the phone](docs/media/oncall.webp)

<sub>The server's terminal and the phone are drawn over the clip; what they show happened: the
parser's own output before and after the fix, and what the app sent to a local ntfy server.</sub>

### It keeps an eye on things for you

Give the app a page, a feed, a folder, a server or a command to look at, and say when it matters: the price
falls below a line, something new appears, the server is silent. Plain code looks and compares; a model is asked
only where you want one. When it happens, the app tells you, there or on your phone, and the agent can have the
next step ready. Every watcher keeps a journal. ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))

![A watcher set up on a page's price, the price falling below the line, and the agent's draft ready](docs/media/watchers.webp)

### Learn something new

Write what you want to learn, “maths for an exam” or “guitar from scratch”, and by what date. One model draws up
the plan, another explains and answers your questions, a third writes the tasks, a fourth solves them without
seeing the answers; what does not pass never reaches you. The app itself runs the course: it works out anew
whatever can be calculated, remembers what you mixed up, and brings each thing back before it is forgotten.

Know some of it already? Up to ten short tasks find out how much, and the plan begins where you stand. You choose
how deep to go, briefly or thoroughly, for the whole course or for a single topic. Add your own textbook, and the
lessons follow it and name the page. All of it works on a model of your own as well as on one in the cloud.

Some of the courses it has been tried on, and what you do in them:

- **A language:** “English for a trip: the hotel, the café, the road”. You put a talk at the reception in order,
  build phrases out of pieces and write what you would say; the explanations stay in your own language.
- **A programming language:** “Small programs in Python”, “JavaScript for a web page”. You say what a program
  prints, fill in what is missing, put its lines in order and write one of your own.
- **Cyber defence:** “From scratch: how things are broken into, and how to protect them”. You find what gives a
  phishing letter away and choose what is safe to do; then links, passwords, two-factor sign-in and the first
  steps after a break-in.
- **A job interview:** “Getting ready for a tester's interview”. You find the wrong step in a test case, write a
  bug report and tell the kinds of testing apart.
- **School and hobbies:** chemistry for the 8th grade, the capitals of Europe, good photos with a phone, the
  guitar from scratch.

![A goal typed, its plan by weeks, a phrase built with a mistake that is explained, and a question to the Teacher](docs/media/learning.webp)

### Keys stay out of the model's sight

Close `.env` once, and no cloud model ever sees what is in it, whatever tool or command it tries; a model of
your own does only if you allow it. The agent can still move a key out of your code into it: a card shows the
line it wants to add, the rest of the file stays closed, and nothing is written before your yes.
([docs/LOCKS.en.md](docs/LOCKS.en.md))

![A key moved out of the code into a closed .env: the card with the line to add, then the code reading it from there](docs/media/envline.webp)

### Changed your mind? Take the whole turn back

Every turn keeps copies of the files it touched. Look at what it changed, then put all of it back with
two clicks — later turns included, and the agent is told the files are as they were.

![A turn's files, its diff, and the turn reverted](docs/media/undo.webp)

### Or close the eye on one request

Under every answer that changed files stands your request, with an eye. Close it, and the lines of that request
leave the code, while everything you asked for since stays. Open it, and they are back. Neither needs a model or
Git, and what you changed yourself in an editor is left alone.

An old request can be said in other words, too: the agent changes only what that request made, and nothing after
it is lost. When later requests are built on one, because they use a function it added, the app says which and
why, and you choose: the agent takes out only this one, or they go together.

![Three requests to one page. The second is switched off and only its line leaves the page; it comes back, and then it is said in other words](docs/media/layers.webp)

### Every change in front of you

Files changed in a turn, line by line, against the start of the chat or against Git. Approve edits one by
one, hunk by hunk, or for the whole session. Pictures stand side by side, before and after, and a `.csv` is
a table with its changed cells marked.

![The session's changes and a file's diff](docs/media/changes.png)

### Where did the time go?

The turn timeline says it in words first: what the turn waited for the longest, and which step took the
most. Then it lists the turn's steps, each with its length and its place in time; short steps and subagents
open with a click. The detailed view, picked in the settings, has more figures: a strip for the agent and
for each subagent, zoom down to a single step, and the server's cache for each of them.

![The turn timeline: the longest wait in words, the shares of the time, and the turn's steps, each at its place in time](docs/media/timeline.png)

### Make it look like yours

Switch themes in one click and see the chat change behind the settings. Add your own SVG, GIF or WebP
animation for the moments the model reasons and a tool works.

![Themes tried on one by one, then a custom thinking animation](docs/media/customize.webp)

### Speaks your language

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский,
Українська, اردو, Tiếng Việt and 中文.

![The interface in all fifteen languages, one after another](docs/media/languages.webp)

### No stray Chinese characters in your answers

A small model writing in English, German or Ukrainian now and then drops in a Chinese word, a Cyrillic one
or a wide comma. Switch on **Settings → Generation → Remove stray foreign letters from answers** and choose
“Take out”: the answer is cut right before such a word and the model goes on from there, so the word reaches
neither the chat nor its history. The scripts you write in stay, and so do quotes, translations and code.
A command or a file name with a letter that only looks like the right one (`соnfig.py` with a Cyrillic “о”)
is held back once.

![An English answer has a Chinese word in it; after one switch in the settings the same answer comes without it](docs/media/letters.webp)

## Download

One line in a terminal takes the file for your system from the **[Releases page](https://github.com/NjProVk/workroom-agent/releases/latest)**, checks it and installs it for your
user. Typed again later, it brings the newer version.

Windows, in PowerShell:

```powershell
irm https://github.com/NjProVk/workroom-agent/releases/latest/download/install.ps1 | iex
```

macOS and Linux:

```sh
curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh
```

With Python 3.11 or newer, by [uv](https://docs.astral.sh/uv/) or pipx. Then `workroom-agent` opens the window, and `workroom` the same chats in the
terminal:

```sh
uv tool install workroom
```

In a container. Of your computer the agent has the folder you give it, and nothing else ([more](docs/GUIDE.en.md#in-a-container)):

```sh
docker run -it --rm -v "${PWD}:/work" -v workroom:/data ghcr.io/njprovk/workroom-agent
```

Or take a file. Python and everything the app needs are inside:

| System | File | How |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Install for your user (no administrator rights); Start menu entry, the command `workroom` in your terminals, updates in place |
| Windows, no install | `WorkroomAgent-<version>-windows-x64-portable.zip` | Unpack anywhere, run `Workroom Agent.exe` |
| macOS 13+ (Apple silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | Drag *Workroom Agent* to Applications |
| Debian 12+, Ubuntu 22.04+ | `WorkroomAgent-<version>-linux-x64.deb` | `sudo apt install ./WorkroomAgent-<version>-linux-x64.deb`; adds the app to the menu and `workroom` to the terminal |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | `chmod +x` it and run |
| Linux x64, a folder | `WorkroomAgent-<version>-linux-x64.tar.xz` | Unpack, run `./workroom-agent`; `./install-desktop-entry.sh` adds it to the menu and `workroom` to your terminal |
| Any system, light | `WorkroomAgent-<version>-source.zip` | About 7 MB; needs Python 3.11+. Unpack it, then run `setup` and `start` in its `app/` folder |

`SHA256SUMS.txt` beside them lists every file's checksum. The builds are not signed yet: Windows may
say *Windows protected your PC* (**More info → Run anyway**), and macOS asks once — right-click the app,
**Open**.

Each file also carries GitHub's build provenance: `gh attestation verify <FILE> --repo NjProVk/workroom-agent` confirms it was built from this repository by its release workflow.

The command `workroom` for your terminal comes with these lines, the Windows installer and the `.deb`; with any other file press
**Settings → About → Add to the terminal**.

**You also need** Google Chrome or Microsoft Edge (the window opens as an app window of either; without
them a built-in window is used) and a model: [llama.cpp](https://github.com/ggml-org/llama.cpp)'s
`llama-server`, Ollama, LM Studio, or any OpenAI-compatible API.

**On first run** the setup asks for the language and the look, finds a model server on your computer
or takes a cloud with your key, and the folder to work in. It is in **Settings → Connection** again
whenever you want it. The app checks GitHub Releases for a newer version once a day (Settings → About,
where it can be switched off); the Windows installer updates in place, keeping your chats and settings.
**Settings → Profiles** exports your settings to one file — without keys — for another computer.

<details>
<summary><b>From the source</b></summary>

The engine is part of this repository (`agent_sim/`), so one clone has everything.

On Windows:

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # creates .venv, installs the app's and the engine's dependencies
.\start.bat      # opens Workroom Agent
```

On macOS or Linux:

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # creates .venv with Python 3.11+ (on a Mac: brew install python@3.12 first)
./start.sh       # opens Workroom Agent
```

On a Mac, **Settings → About → Create shortcut** puts *Workroom Agent.app* in your Applications
folder (Launchpad and Spotlight find it), and ⌘ does what Ctrl does in the shortcuts. On Windows the
same button puts it in the Start menu.

```powershell
.\start-console.bat    # with a console window, to see what the app prints
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # the built-in Qt window instead of Chrome/Edge
```

The release files are made by `python packaging/build_bundle.py full` on each system (and `source`
for the light archive); `.github/workflows/release.yml` builds them all on a version tag.

</details>

<details>
<summary><b>In a terminal, without the window</b></summary>

`setup` adds the command `workroom` to your terminals. The first time it asks which model to work with; after that it works
in the folder you type it in:

```sh
workroom                            # a new chat in this folder
workroom "fix the failing test"     # ... with its first message
workroom continue                   # the last chat of this folder
workroom chats                      # all of them; one that waits can be answered right in the list
workroom run "..." --allow "npm *"  # one task for a script, with an exit code
workroom check                      # what is wrong with the model, the key, the folder or the network
workroom serve                      # the full window in your browser, from a server over SSH
workroom help
```

For a server or a small machine, install the terminal alone: `./setup.sh --console` (`setup.bat --console`) takes about
750 MB instead of 1.6 GB, without the window and without the libraries of a desktop.

The engine also has a plain console of its own, which needs no Qt and works where Qt has no packages: `start-cli.bat`
(`./start-cli.sh`), `workroom-cli.cmd` in the Windows builds, and `--cli` after the app's launcher in the macOS and
Linux ones. It has settings of its own in `~/.agent_sim/config.ini`. All of it is in
[the guide](docs/GUIDE.en.md#the-same-chats-in-a-terminal).

</details>

## All features

<details>
<summary><b>Chats and workspaces</b></summary>

- Workspaces: a name, one or more folders and their chats, shown as a tree.
- Many chats at once, each with its own engine process, permissions, memory and MCP connections. The list says
  what goes on in each: the agent works, three subagents are busy, it waits for your answer.
- The model names a new chat itself, in the first line of its first answer; a name of your own is never touched.
- Two chats side by side; an outline of a long chat; bookmarks and notes of your own; search across every chat with filters.
- Edit, delete or resend a message; branch a new chat from any message; write an answer again and keep
  the earlier ones as variants.
- "Ask about this": select text in an answer to quote it in your next message.
- Visuals in answers: mockups, diagrams and small charts drawn in your theme, with buttons that put
  a reply into the message box.
- Media in answers: an image, a GIF, a video or a sound the agent names by a path or a link is drawn
  in the chat and opens larger on a click. GIFs can stand still until opened; a file on the web is
  fetched only when you allow it.
- The files of the project in a tab above the chat: folders on the left, the open file beside them, and a
  search by a part of the name. Pictures, sounds, clips, tables (`.csv`) and NumPy arrays are shown for what
  they are, and a changed picture stands beside what it was.
- Code in a message stands in a block of its own with numbered lines: type three backticks and a space, or
  paste code. A list you begin goes on by itself.
- The chats that wait for you stand above the list, each with what it wants; `F8` goes to the next one.
- A message waits while your model server is off or still loading, and goes by itself once it answers; the
  server can be started right from the chat.
- File paths in answers are links: they open the file at the line, or its changes.
- Images and files by drag and drop or paste.
- Ask about anything on the screen: `Ctrl+Alt+S` in any program, then a window or a piece of the screen, and a
  small card answers beside it. “Continue in the chat” makes a chat of it.
- Import sessions from the engine's command line; export a chat as Markdown or HTML.
- Deleted chats wait in the trash; the database is copied every day.

</details>

<details>
<summary><b>The agent at work</b></summary>

- Permission modes (ask before changes, accept edits, plan only, full access) and allow / ask / deny rules.
- Fewer questions: a kind of command (`npm run build *`) is allowed until the chat ends, or for good in this
  project, right on its card, and taken back with a press.
- A few words from the agent on what each command is for, above the command in the chat, the list of
  background commands and the approval card.
- A planning step before each turn that may read the project, switchable per message.
- The agent's task list, live, above the message field.
- `/goal <condition>` — the chat keeps working turn after turn until a check says the condition is met.
- Subagents in the background or one at a time, each in its own tab with its own conversation. A
  field under a subagent's transcript lets you write to it while it works; it reads the message when
  its current step ends.
- Messages sent while the agent works wait for its current step — or go in at once with **Send now**.
- "Stop thinking" for a model that reasons too long; it then acts on what it has worked out.
- Skills: `/skill-name task` runs an installed skill with your message; `/skills` lists them.
- Your own slash commands (Settings → Commands): a name and a text with places for what you type
  after it; a command sends the text, puts it in the message field, starts a new chat or hands it to
  a subagent.
- MCP servers, including internet access (web pages as clean text, APIs, DNS) and a browser the
  agent drives, which you can watch and take over.
- Hooks: your scripts before or after tool calls — check, refuse, change arguments, run a linter.
- Undo a turn: files the agent wrote and files its console commands changed (a hidden Git repository
  per chat keeps the copies; your project's own `.git` is never touched).
- Requests that can be switched off one by one: an eye under the answer takes the lines of one request out of the
  files and brings them back, whatever came after it. An old request can be reworded, and the agent changes only
  its own lines.
- Memory: the notes the agent keeps across all chats and for each project, each with where it came from,
  how long it holds and how often it was of use. A line under an answer names the ones it drew on; project
  instructions are in `AGENTS.md`.
- Show it once: record what you do on a site in the browser panel, and the app does it again by itself, with
  no model, by a button, on a schedule or for a watcher. Passwords are not recorded, and before it pays, sends
  or deletes it asks.
- Watchers: the app keeps an eye on a page, a feed, a value, a folder, a server or a command, and when it
  changes the way you said, it tells you or gives the agent a task
  ([docs/WATCHERS.en.md](docs/WATCHERS.en.md)).
- Chats write to each other: the agent of one asks another to wait, asks it something or passes on what it
  found. You are asked before the first message, and a request to wait survives a restart of the computer.
- Learning: a course for any goal. The models you choose draw up a plan, explain and write the tasks;
  the app finds out what you know already, checks every task before you see it, keeps the pace and brings
  back what is being forgotten. Each topic is gone into as briefly or as thoroughly as you like.
- Help of a stronger model: when the app's own record says the chat's model is stuck, a card offers to ask
  another one, with what it would cost and the exact text that would leave.
- Your other computers, servers and phones (Settings → Devices): the agent runs commands and moves files
  there, sees a screen you have opened to it and uses its mouse and keyboard; each call asks with the
  exact devices on its card.
- Research: the agent searches with several queries at once, reads the pages, keeps notes with
  quotes the app checks, and cites what it read. Profiles for technical, scientific, news and other
  questions; built-in search (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) and
  your own services, such as a SearXNG of yours or a paid API. Before the first search the agent
  shows a brief of what it understood and will find out, and waits for your answer.
- Foreign scripts taken out of answers as they stream: a Chinese or Cyrillic word a local model drops into
  another language. A call whose file name or command has look-alike letters of another alphabet is held
  back once.
- A task queue the agent works through one task after another, with a digest, and a board of the chats by
  what they are doing.
- Your project's own check (a linter, tests, a build) run when a turn ends, with what fails sent back to the
  agent.
- A line under the answer: what was checked after the last edit, what did not pass and what was not done,
  from the app's own record and with no model asked.
- A project library: PDF, Word, Markdown and web pages the agent searches and cites.
- Sites that need JavaScript are read through a hidden Chrome, and every request of the page is checked like
  the agent's own.
- A page for a phone on your network.
- Scheduled tasks and desktop notifications.
- The computer stays awake while an agent works, and can go to sleep or turn off by itself when everything
  is done.

</details>

<details>
<summary><b>What stays yours</b></summary>

- Locks: files, folders, patterns and whole projects closed to AI models. Their content is cut out of every
  request right before it leaves; models of your own may read what you allow
  ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- Secrets by name: a password or a token is written down once, and a model sees `[[SECRET:name]]` in its
  place. The value goes in only when a tool runs, after a question that names the secret and where it goes.
- The agent can add a line to a closed `.env` without seeing the file.
- Keys and passwords the agent comes across, named or not, are hidden from models outside your computer.
- A commit or a push that would carry a key asks first, with the files and lines on its card.
- An MCP tool its server has changed since you first saw it is held back until you have seen what changed.
- The rule of two: a chat that read outside content and touched private data asks before it sends anything out.
- Security programs: limits for authorised security testing, with targets, rates and a journal of every
  request ([docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md)).
- OpenRouter: a shield beside each company says what it does with your requests, and one switch leaves only
  those that keep nothing.

</details>

<details>
<summary><b>Notifications, webhooks and schemes</b></summary>

- Notification channels: Telegram, ntfy, Gotify, Pushover, Slack, Discord, e-mail (SMTP), Lark,
  Feishu, Mattermost, Matrix, Zulip and a generic JSON webhook with your own body template. Each
  chooses what it hears of: a turn finished or failed, an approval, a question, the agent's own
  messages, webhook tasks, schemes.
- Two-way channels answer the agent: ntfy (buttons), Matrix (words or 👍 / 👎), Zulip (words),
  Telegram (buttons and replies), your server (through the generic webhook). One-way ones only
  receive. The first answer wins, wherever it comes from.
- Your own channel: a Python file in the channels folder — the form in Settings is drawn from its
  fields ([docs/CHANNELS.en.md](docs/CHANNELS.en.md)); "Copy the guide for an AI" writes it for you.
- Webhooks with their own token, folder, instructions and permission mode; Git commit or push, a
  command and a notification after the run; a status address; `--server` for a machine without a
  screen ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)).
- Schemes: blocks with their own prompts, tools, MCP and subagents, linked by conditions; a main
  block that checks the result and sends work back; a step limit; actions after a finished run
  ([docs/SCHEMES.en.md](docs/SCHEMES.en.md)).

</details>

<details>
<summary><b>Local models</b></summary>

- Your own model in one press: the app picks an engine build and a model for this computer's graphics
  card and memory, downloads them (a break or a pause loses nothing), checks their SHA-256, starts the
  model and asks it for an answer and a tool call. The engine, the build, the model, the folders and a
  mirror of Hugging Face can all be changed.
- Saved connections: a model on your computer and a cloud side by side, one press between them, and every
  chat keeps its own.
- Model servers the app starts (Settings → Model servers): llama.cpp, Strata, Ollama, LM Studio,
  KoboldCpp, vLLM or a command of your own, with ready settings. The program and the models are found
  on this computer, a model's vision file with it, and the server is watched until it answers.
- The planning request repeats the working request, so both share the server's cache.
- The history keeps each message as the server read it, with its plan and working notes, so the next
  request starts with the last one. Servers that keep their cache only where a request ended (Strata,
  llama.cpp with hybrid models) read only what is new.
- The permission mode and the tools that ask for approval travel with your message, not in the system
  prompt; deferred tools are called through one fixed tool, so the tool list never changes.
- llama.cpp slots: each chat keeps its own slot and subagents take free ones. With `--slot-save-path`, a
  chat's cache is saved to the server's disk while something else uses its slot, and loaded back.
- The context meter counts what the server reports; automatic compaction; a model that falls silent is
  given up; a turn cut off by the network is tried again, then on a fallback model.
- Compaction you can steer: your standing word on what a summary keeps, messages pinned to stay word
  for word, and the replaced messages saved in full in the chat's folder for the agent to look up. The
  summary itself is written in the chat's own cached request.
- Statistics across all chats: tokens, time and cache use by day and by model, the longest turns.

</details>

<details>
<summary><b>Interface</b></summary>

- 15 languages, with the whole window turned round for Arabic and Urdu; light, dark and your own themes — paste
  JSON an AI wrote from the built-in format guide.
- Accessibility: the interface scale and text size, easier fonts, high contrast, colours for colour blindness,
  a left-handed layout, keys for one hand, screen readers ([docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md)).
- Your own icons, logo and animations (SVG, GIF, WebP or PNG while the model reasons or a tool works).
- Extensions: small sandboxed blocks with a tab, a panel or a line under the message field
  ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Voice input through a speech recognition server of your own (whisper.cpp or OpenAI-style).
- Answers read aloud with the system's voices or a speech server of your own; code, links and tables
  are skipped.
- Keyboard shortcuts for everything, a command palette, a tray icon.
- Keys of your own: any command of the palette, a setting, a chat, a folder, a link, a scheme, a scheduled task or
  a text of yours. A key that is taken says by what and offers free ones nearby.

Each feature that changes how the agent works can be switched off in Settings.

</details>

## FAQ

**Which models work?** Anything behind an OpenAI-compatible API. The app is tuned for llama.cpp's
`llama-server` (prompt cache, slots, its token counts); Ollama, OpenRouter and other compatible servers
work too. Models that call tools well do best — the agent edits files and runs commands through tools.

**Does my code go anywhere?** Only to the model server you configure. If that is a local llama.cpp,
nothing leaves your computer.

**Why is the agent a separate engine?** The engine (`agent_sim/` in this repository) also runs on its
own, as a console agent (`--cli`). The desktop app runs one engine process per chat and never changes
the engine's configuration.

**Where is my data?** In the app's data folder (**Settings → About** opens it): chats in SQLite,
settings, the notebook, attachments. The API key is protected with Windows DPAPI, or the system
keyring on Linux. `scripts/recover_chats.py` finds chats deleted from the database in a copy of the folder.

**macOS?** Yes, 13 or newer, with Apple silicon and with Intel: the app goes to Applications like any other,
and a copy of the sources runs with `./setup.sh` and `./start.sh`. Every release is installed and opened on
both kinds of Mac before it comes out, on GitHub's machines. Nobody has worked in it there for long yet, so
reports are welcome.

**Can I answer the agent from my phone?** Yes: with Telegram, ntfy, Matrix or Zulip set up in
Settings → Notifications, approvals and the agent's questions arrive there and can be answered. A
phone on your network can also open a page of its own (Settings → Phone): the chats, approvals, a message to the agent and the changed files; it is let in by a code
shown on the computer.

**Has it been tested with real models?** Yes, twice in December 2026, on Windows, with 23 scenarios
each time: from plain chat to coding tasks with approvals, subagents, MCP servers, schemes and
research. First with a local Qwen4 35B-A3B (Q6, served by Strata on one GPU): nothing crashed, but
the run found 13 bugs. Then with DeepSeek V4.1 Flash in the cloud, through OpenRouter, with a
webhook and the built-in browser added: four more. All of them are fixed, and the whole second set
then passed on the fixed code; the results were checked on the disk, not taken from the model's
words. That last pass cost $0.09. Not tried with a model yet: Linux (the automated tests run there),
macOS, notification channels, the phone page and voice. The author uses Workroom Agent every day,
with local and cloud models.

## Known limits

- Saving a chat's cache to disk needs llama.cpp started with `--slot-save-path`; the files are large
  (hundreds of MB to a few GB for a long conversation).
- File views and diffs are read-only: editing is the agent's work.
- A scheme runs one block at a time (no parallel branches yet).
- On a Mac every release is installed and opened automatically, but nobody has worked in it there for long.

## Development

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # only where Chrome is not installed
.\.venv\Scripts\python.exe -m pytest -q tests
```

The tests use the real engine (`agent_sim/`) and a local scripted OpenAI-compatible server — no
real model is called. `scripts/demo/record.py` records the GIFs above the same way (it needs ffmpeg).
The engine's own tests: `.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`.
A run with a real model is described in the [FAQ](#faq).

Every commit is checked first by `scripts/check_private.py` (`setup` turns the hook on; by hand:
`git config core.hooksPath .githooks`): no skills, MCP tools, `config.ini`, chats or keys from the
engine's folder, and no file that names your home folder.

```text
workroom-agent/
├── main.py                 # entry point: the window, or --cli for the console (sim_gui/launch.py)
├── agent_sim/              # the engine: the agent, its tools, MCP, skills, subagents, its console
├── sim_gui/
│   ├── app.py              # start-up, the fallback Qt window
│   ├── web_host.py         # the Chrome/Edge window, local WebSocket and pages
│   ├── bridge.py           # the page's requests, chats, streaming
│   ├── channel_hub.py      # notification channels at work: cards, answers
│   ├── webhooks.py         # the webhook server and its runs
│   ├── schemes.py          # schemes: blocks, links, the main block
│   ├── terminal_host.py    # the chats' consoles
│   ├── engine/             # the engine process: worker, model gate, slots, hooks, review…
│   ├── services/           # settings, storage, search, skills, statistics, voice, console, channels…
│   ├── frontend/           # HTML, CSS and JavaScript of the interface, locales
│   └── builtin_extensions/ # the turn timeline
├── scripts/                # translations, chat recovery, demo recording, the private-files check
├── docs/                   # guide, extension and theme formats, architecture, media
├── packaging/              # release builds for Windows, macOS and Linux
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

A detailed guide to every part of the app is in [docs/GUIDE.en.md](docs/GUIDE.en.md).

## License

[Apache License 2.0](LICENSE). Use it, change it and share it, also in commercial work; keep the copyright and license notices.
