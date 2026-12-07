# Changelog

All notable changes to Workroom Agent are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.6.0] - 2026-12-07

### Added

- Research has its own tab in Settings. A profile says what the research is for: its purpose in
  your words, the depth, the form of the answer, where to search, sites to prefer or leave out, and
  whether the project's files come first. Six profiles come with the app (general, technical,
  scientific, comparison, news, OSINT); change them or add your own, and switch the profile in the
  Mode menu.
- Search services. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub and Stack Overflow are built in
  and need no key. Add your own as an address with `{query}` in it: a SearXNG of yours, a paid API
  or a site's search, with ready forms for SearXNG, Brave Search, Tavily, Google, Kagi and Exa and a
  Test button. A key is stored protected and goes only to its own service.
- In research the agent has its own tools: `web_search` runs several queries at once, `read_pages`
  reads several pages as clean text (or only the passages about a question), `research_note` and
  `research_notes` keep findings with quotes outside the context, where compaction cannot lose
  them. The app checks each quote against the page it is said to come from.
- The research brief. Before the first search in a chat the agent shows how it understood the
  question, what it will find out and where it will search. Start it, pick another depth or write
  what to change, in the app, in Telegram or in a channel; the search does not work until you
  answer. A profile can switch the brief off, and runs nobody watches go without it.
- Media in answers. An image, a GIF, a video or a sound the agent names by a path or an address is
  drawn in the chat; pointing at it shows a magnifier, and a click opens it in the middle of the
  window. GIFs can stand still until opened (Settings → Appearance). A file on the web is fetched
  by the app, by default only after your click; the page itself still loads nothing from other
  sites.
- A Sources tab in the side panel of a chat that researched: every page the agent read, whether
  the answer uses it, the notes that cite it and whether their quotes were found on the page;
  below, the notes and the queries. The list copies or saves as Markdown with links.
- A picture a tool returns (a screenshot) opens in the same viewer as media in an answer.
- An Experimental tab in Settings for things that are being tried out. Each has a switch of its
  own, off as it comes, and shows its settings only while it is on.
- Foreign scripts in answers (Settings → Experimental, off). A Chinese or Cyrillic word that a
  local model drops into an answer in another language is cut out as the answer streams, and the
  answer goes on from there: the word reaches neither the chat nor the history. Which scripts are
  yours is taken from what you write in the chat; quotes, translations, code and lines of their
  own are left alone. A call whose file name or command has look-alike letters of another
  alphabet is held back once. The statistics count such words by model.
- A page is opened only if its address appeared in search results, on a page the agent read, in a
  tool's result or in your message, so an address the model made up is refused. Pages cannot send
  the agent into your local network. A link in the answer that appeared nowhere during the research
  is pointed out in the chat.
- A notebook for each project (Settings → Agent, on), next to the one shared by all projects: the
  agent's working notes about the code and the task, which stay when the context is compacted and
  in later chats of the project. The notebook window switches between the two.
- “Answer now” on a running subagent's tab, beside “Stop subagent”: the tool it is running is
  stopped, its further tool calls are refused, and it writes its report from what it has. The task
  is not cancelled, and the main agent gets the report as usual.

### Changed

- Research no longer replaces the system prompt: the agent keeps its usual prompt, tools and MCP
  servers and gets the research rules and tools on top. The switch moved from Settings → Agent to
  Settings → Research.
- Notices in the app no longer cover what you work in: in the chat they appear just above the
  message box, or above a menu open over it, and with Settings or Schemes open, under the window or
  above its footer; with no room there, under the header. A click or their × closes them, they stay
  while the pointer is over them, and a notice of the same kind (research on, then off) takes the
  place of the one before. Switching research in the Mode menu shows no notice: its switch shows it.
- The number on the Mode button counts what is switched on there (research, a system prompt)
  and no longer a plan that is switched off; the button's tip still says so.
- The task list above the message box becomes one line once every task is done, goes away when
  the turn ends and does not come back with the next message.
- A note's edit and delete buttons sit in its title line, so its text has the whole width.
- A tool call in a subagent's messages shows its description in full while the row has room.
- While a visual is still being drawn, the empty button beside “copy” is no longer shown.
- The list of pages in Settings can be made wider or narrower by dragging its edge (or with the
  arrow keys on it; a double-click resets it), and its width is kept. It also grows with the text
  size, and a long page name wraps instead of running out of the list.
- A picture opened in the middle of the window closes on a click on it, as on a click beside it:
  it no longer shows a second magnifier. Full size is a button above a picture larger than the
  window.
- Project instructions added to the context are the file's text as it was when the chat began;
  when the file changes later, the agent gets what changed with the next message.

### Fixed

- A message that waits for the agent's step to end had its “take back” and “send now” buttons
  hidden: they were never shown, pointed at or not. They are plain buttons on the message now. A
  message taken back brings its pictures and dropped files with it; they used to be lost.
- The model server read the whole conversation again where nothing called for it:
  - the note about the project's notes file is the same whether the file exists or not, so the
    agent creating the file no longer changes the system prompt;
  - with project instructions in the context, an edit of the file (the agent's own included) no
    longer changes the system prompt;
  - a turn the app starts itself (a background command ended, a waiting message, a goal, a
    schedule, an answer written again) keeps the system prompt chosen for the chat; it used to
    drop it for that turn and bring it back with the next message;
  - “Answer again” and a message edited and sent again cut the engine's memory at that message
    instead of rebuilding it from the chat, so everything before it stays in the server's cache.

## [0.5.5] - 2026-12-06

### Added

- Visuals in answers (Settings → Agent, on): the agent can draw a mockup, a diagram, options side
  by side or a small chart right in its answer, in your theme's colours and with the app's icons.
  Buttons in a visual put a reply into the message box, after what you have typed; you send it. A
  visual runs in a sandbox that reaches neither the app nor the internet, and its code is one click
  away. Every request carries about 130 tokens for it; the rules for drawing come only when the
  agent draws.
- The agent can say in a few words what a console command is for ("Dev server for the site"). Those
  words head the command in the chat and in the list of background commands, and are a line above
  it on the approval card; the command itself is always shown too.

### Fixed

- A command's approval card read "timeout None s" when the agent gave no time limit; it now says the
  limit the command really gets.

## [0.5.4] - 2026-12-06

### Changed

- Under the prompt, "Plan", "Research" and "Prompts" are one **Mode** button. Its menu switches
  planning and deep research on and off (it stays open while you do) and chooses the system prompt;
  the number on the button counts what differs from the usual.
- The chat column and the prompt box grow with the text size, so a larger text keeps the same
  layout: the model and the send button no longer drop to a second line.

## [0.5.3] - 2026-12-05

### Fixed

- In Settings a field, a button or a note right under a switch sat on the switch's line (the update
  check, the console's fields, the time limit of other models, the compaction threshold and more).
- The switches under the prompt (research, the chosen prompt and the others) ran under the model and
  the send button in a narrow window, at a large interface scale or with large text; they now go on
  to the next line.
- At a large interface scale the layout for a narrow window did not apply, and the right panel went
  past the window's edge. Where the chat and the panel do not fit side by side, the panel now opens
  over the chat.
- A long folder name in the top bar ran under the tabs in a narrow window; it is cut short, and in a
  very narrow window only the folder's icon stays.

## [0.5.2] - 2026-12-05

### Added

- Branches of their own (Settings → Agent → Where new chats in a git project work): each new chat
  on its own branch, or a workspace's chats on one shared branch, in a separate folder (a git
  worktree in the app's data folder). Parallel chats never mix and the project's working copy
  stays as you left it. The chat's header shows the branch; its menu merges it into the project
  (a conflict is taken back) or deletes it with its folder. Schemes and webhooks have the same
  switch for each run, and their Git step then commits and pushes that branch.
- An approval nobody answers in a run nobody watches (a webhook's, a scheme's without you or from
  a webhook) is denied after a time set in Settings → Agent (30 minutes unless changed), so the run
  goes on instead of hanging; the chat and the notification channels say so.

### Changed

- The agent's prompts match the engine: tools are called natively (no XML in text), independent
  calls may go together, the agent finds out what it can before asking and asks when the choice is
  yours, and it verifies what the result depends on instead of always looking things up online.
- The sidebar keeps its chats in sight in a short window or at a large interface scale: the links
  below them turn into a row of icons.

### Fixed

- The cloud API key could be read by the agent's commands and hooks from their environment.
- The Git step after a webhook or a scheme committed and pushed everything changed in the folder,
  your own uncommitted work and files never meant for git too; it now commits only what the run
  changed and says what it left out.
- A scheme read "false" or "no" written as a string in a block's handoff as yes.
- A webhook call with `"wait": true` and a timeout that is not a number started the run and then
  dropped the connection; it is now refused before anything starts.
- Approvals through ntfy: each button carries its card's one-time token, a guessed card key
  approves nothing, the channel's answers switch is respected, and on ntfy.sh answers need an
  access token.
- The agent's notification tool was offered only with Telegram set up, not with a notification
  channel that takes the agent's messages.

## [0.5.1] - 2026-12-04

### Added

- Interface scale (Settings → Appearance): everything larger or smaller, from 70 % to 200 %, as a
  browser's zoom does. The first-run setup's first step tries the scale and the text size on, with
  a sample of how a chat reads.
- A scheme's panel says how the scheme starts (by hand, or from another program by webhook) and
  makes the webhook for it in one click, switching the webhook server on, with its address, its
  token and a ready Python and curl example. It also says what the Finish card will do, one click
  from it. The start block shows when a webhook starts the scheme.
- The Settings and Schemes windows resize from any edge or corner, not only the bottom-right one.

### Changed

- Text size goes from 10 to 24 (was 12 to 20).
- A click beside the Schemes window, or a key for another window, no longer closes it; closing it
  with changes not saved asks first (keep editing, close without saving, save and close).

### Fixed

- Text size did nothing while a theme of your own was on: the theme's own size won.
- The console's time limit for the agent's commands stayed at 600 seconds whatever was set.
- Some fields kept the browser's own look (the hook's time limit, the skill address, check boxes
  in channels, webhooks and schemes), and the scheme panel's switches were larger than its fields.
- The skill address and the skill search ran together on the Skills page.
- The chat's bookmark button sat in the middle of its header, and the header's buttons moved when
  the changes button came and went.

## [0.5.0] - 2026-12-04

### Added

- A webhook can run a scheme instead of the agent (Settings → Webhooks → What a call runs). The
  scheme works in its own folder with its own blocks, checks and steps after the work; the call's
  message, files and data, with the webhook's instructions, become its task, and the status address
  follows the scheme. For example, a parser on a server that breaks posts its log, a scheme fixes
  it, checks it by running it, pushes the fix, puts it back on the server and tells your phone.
- Internet access for the agent comes with the app: the `network` MCP server (`http_request` turns
  pages into clean text and pretty-prints JSON, with redirects, retries, proxies and cookie
  sessions; `dns_lookup`; `check_internet`). Cloud metadata addresses are always blocked. It is on
  after the first-run setup unless unticked there, and in Settings → MCP servers; its tools add
  about 2,000 tokens to every request.
- Strata among the first-run setup's servers. It answers on llama.cpp's address; the setup tells
  the two apart by the server's `/health` and picks Strata's own settings.

### Changed

- The prompts no longer take one tool for granted: deep research opens pages with whichever web
  tool the agent has (`http_request` or the browser) and says so when it has none.

### Removed

- The engine's old wrappers over an outside network server (`agent_sim/tools/internet.py`), which
  worked only where that server's code sat beside the engine.

### Fixed

- An open schemes window shows a run that a webhook started at once, without being opened again.
- A block that answers another block's question keeps its own system prompt: it knows its place in
  the scheme, and the model server can reuse the start of the conversation.
- The cache badge names the real reason a request was read again: the last turn's tool calls left
  the history (as Settings → Agent describes), its reasoning was dropped, or the server gave its
  cache to another chat, instead of "compaction or an edited message".
- A scheme block's chat shows what the block handed on, as a quote, instead of the handoff's JSON.
- The push after a webhook or scheme run works on a branch that was never pushed: it goes to origin
  and tracks it.
- The list of chosen tools in a scheme block's settings is no longer squeezed flat when the panel is
  short.

## [0.4.0] - 2026-12-03

### Added

- Release builds for Windows (installer and portable zip), macOS (Apple silicon and Intel) and
  Linux (AppImage and tar.gz). Each one includes Python, so nothing else has to be installed. A
  source archive is available for running on your own Python.
- First-run setup: language, model server (found on this computer or a cloud provider), project
  folder and a first task.
- Notification channels: ntfy, Gotify, Pushover, Slack, Discord, Mattermost, e-mail, Lark, Feishu,
  Matrix, Zulip and a generic webhook. Two-way channels can answer approvals and the agent's
  questions. A new channel is one Python file.
- Webhooks that start the agent from other services. `main.py --server` runs the app without a
  window.
- Schemes: several agents in one workflow, each block with its own model, prompt and tools, and
  conditions between blocks.
- Console mode: `main.py --cli` (`start-cli`, or `workroom-cli.cmd` in the Windows builds) runs the
  engine in a terminal.
- Interface, engine messages, built-in extensions, README and user guide in 15 languages: English,
  العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська,
  اردو, Tiếng Việt, 中文.
- Extensions can ship their own translations (`locales/<language>.json`, read with
  `Workroom.t(key)`).
- `ask_user` is now built into the engine, so the agent can ask questions (with one-tap answers)
  without a separate MCP server.
- A browser MCP server, [browser-mcp](https://github.com/NjProVk/browser-mcp), comes with the app.
  The agent drives the installed Chrome, Edge or Chromium (pages, forms, frames, screenshots, the
  network log, downloads) on Windows, macOS and Linux, and the browser tab shows the same pages.
  Fingerprint protection is on by default; Settings → Browser can switch it off. The browser itself
  is off until you switch it on, on the last page of the first-run setup or in Settings → MCP
  servers: its tools add about 5,000 tokens to every request.
- [desktop-pilot](https://github.com/NjProVk/desktop-pilot-mcp), an MCP server that lets the agent see
  and use the desktop (screenshots, accessibility trees, mouse, keyboard and windows), comes with the
  app on Windows and Linux. It is off until you switch it on in Settings → MCP servers.
- A deep research switch next to "Plan" under the prompt.
- Statistics: hovering over a day's bar shows its numbers, and clicking it limits the cards below
  to that day.
- Update check against GitHub Releases, and settings export and import (secrets are left out).
- New logo, used for the app icon, the installers, the window and the README. The welcome screen
  shows an animated version unless the system asks for reduced motion.
- Five more themes: Polar Pulse, Signal Orange, Graphite & Ultraviolet, Night Edition and Quiet
  Graphite.
- Apache License 2.0.

### Changed

- Desktop notifications are shown by the app itself, with its name and icon. Clicking one opens
  the chat in the app. Before, they came from the browser, and a click opened a browser page.
- The built-in light and dark themes use the colours of the new logo.
- "Context breakdown" now matches the model server's token count. It also shows how much the last
  turn's tool calls and results took: they stay visible in the chat but are removed from the
  context when the turn ends, unless "Do not shrink the context between messages" is on.
- Deleting a theme asks for confirmation.
- The engine is now part of this repository (`agent_sim/`).
- Approval cards, questions and notices from the engine use the interface language.
- English is the default language; the first-run setup picks the system language.
- Voice input detects the spoken language by default.
- Guides meant for other AI tools (extensions, channels, webhooks, schemes, themes) are in English
  only.
- Engine: LangChain 1.5. The context size is read from llama.cpp, and sampling settings come from
  the app's settings.
- The browser tab works with any copy of browser-mcp, whatever its folder is called, and the guide
  and Settings call the browser server by its name in Settings, `browser`.

### Removed

- The separate Linux transfer archive (`build.bat`, `packaging/linux`): every release has Linux
  builds, an AppImage and a folder with `install-desktop-entry.sh` for the applications menu.

### Fixed

- The taskbar icon on Windows was blurry: it was the page's 16-pixel favicon scaled up. A pinned
  taskbar button now starts Workroom Agent instead of the browser.
- The two text boxes in Settings → "Stop thinking" were unstyled.
- After dragging the chat's scrollbar and releasing it over an extension block or the browser tab,
  the chat kept scrolling with the mouse.
- Text typed while a chat was still loading was replaced by the chat's saved draft.
- "Accept edits" mode still asked before file edits.
- Stopping a command did not wait for its child processes.

## [0.3.0] - 2026-11-27

### Added

- First version in this repository: the desktop workspace for agents on your own GPU, with
  approvals, the turn timeline, changes and undo per turn, themes, extensions and the browser tab.

[Unreleased]: https://github.com/NjProVk/workroom-agent/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/NjProVk/workroom-agent/compare/v0.5.5...v0.6.0
[0.5.5]: https://github.com/NjProVk/workroom-agent/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/NjProVk/workroom-agent/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/NjProVk/workroom-agent/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/NjProVk/workroom-agent/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/NjProVk/workroom-agent/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/NjProVk/workroom-agent/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/NjProVk/workroom-agent/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/NjProVk/workroom-agent/releases/tag/v0.3.0
