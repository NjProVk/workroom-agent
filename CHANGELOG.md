# Changelog

All notable changes to Workroom Agent are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0] - 2026-12-03

### Added

- **Apache License 2.0.** Use it, change it and share it, also in commercial work.
- **The agent can always ask you.** `ask_user` is part of the engine now; no MCP server is needed
  for questions with one-tap answers.
- **Deep research at hand**: a switch beside "Plan" under the prompt, no trip to Settings.
- **Statistics you can point at.** A card over each day's bar with all its figures; a click shows
  that day alone in the cards below.
- **A new logo**: two crossing ribbons, on the app's icon, the installers, the window and the README.
  On the welcome screen it moves, and stands still when the system asks for less motion.
- **One download per system.** Windows installer and portable zip, macOS disk images for Apple
  silicon and Intel, Linux AppImage and tar.gz — each with its own Python inside, so nothing else
  needs installing. A light source archive for those who run it on their own Python.
- **First-run setup.** Pick the language, find a model server on this computer or a cloud provider,
  choose a project folder and start the first task.
- **Notification channels.** ntfy, Gotify, Pushover, Slack, Discord, Mattermost, e-mail, Lark,
  Feishu, Matrix, Zulip and a generic webhook. Two-way channels answer approvals and the agent's
  questions from your phone. Your own channel is one Python file.
- **Webhooks.** Outside services start the agent with a call; `main.py --server` runs without a
  window.
- **Schemes.** Several agents in one flow — a reviewer on its own model, conditions in plain words,
  a run sent back for another pass.
- **Console mode.** `main.py --cli` (and `start-cli`, `workroom-cli.cmd` in the Windows builds) runs
  the engine in a terminal, without the window.
- **Fifteen languages** across the interface, the engine's messages and approvals, the built-in
  extensions, the README and the user guide: English, العربية, বাংলা, Deutsch, Español,
  Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt, 中文.
- **Translations for extensions.** An extension ships `locales/<language>.json` and reads its words
  with `Workroom.t(key)`.
- **Update check** against GitHub Releases, and **settings export and import** without secrets.
- Five more themes: Polar Pulse, Signal Orange, Graphite & Ultraviolet, Night Edition, Quiet
  Graphite.

### Changed

- **Notifications come from the app itself**, with its name and logo, and a click opens the app on
  that chat. They were the browser's, and a click opened a browser page.
- **The built-in light and dark themes take the logo's colours**: slate and navy with its
  teal-green.
- **"Context breakdown" adds up with the model server's count**, and shows apart what the last turn's
  tool calls and results took: they stay in the chat to read but leave the context when the turn
  ends (unless "Do not shrink the context between messages" is on).
- Deleting a theme asks first.
- The engine lives in this repository (`agent_sim/`); one checkout runs the app, the console and
  the tests.
- The engine speaks the interface's language: approval cards, questions and notices arrive
  translated, on every channel.
- English is the language when nothing else is chosen; the setup picks the system's language.
- Voice input detects the spoken language by default.
- Guides written for another AI (extensions, channels, webhooks, schemes, themes) are English in
  every interface language.
- Engine: LangChain 1.5; the server's real context size is read from llama.cpp; sampling settings
  come from the app's settings.

### Fixed

- The taskbar icon on Windows is sharp (it was the page's 16-pixel favicon, blown up), and a pinned
  button starts Workroom Agent rather than the browser.
- The two text boxes of "Stop thinking" in Settings have the app's style.
- The chat no longer follows the mouse pointer after its scrollbar is released over an extension's
  block or the browser tab.
- Text typed while a chat is still opening is kept, not replaced by the chat's saved draft.
- "Accept edits" mode now really approves file edits without asking.
- Stopping a command waits for all its child processes.

## [0.3.0] - 2026-11-27

### Added

- First version in this repository: the desktop workspace for agents on your own GPU, with
  approvals, the turn timeline, changes and undo per turn, themes, extensions and the browser tab.

[Unreleased]: https://github.com/NjProVk/workroom-agent/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/NjProVk/workroom-agent/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/NjProVk/workroom-agent/releases/tag/v0.3.0
