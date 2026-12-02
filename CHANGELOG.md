# Changelog

All notable changes to Workroom Agent are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0] - 2026-12-01

### Added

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
  extensions, the README and the user guide: English, Русский, Українська, Polski, Deutsch,
  Français, Español, Português, 中文, 한국어, Tiếng Việt, العربية, हिन्दी, اردو, বাংলা.
- **Translations for extensions.** An extension ships `locales/<language>.json` and reads its words
  with `Workroom.t(key)`.
- **Update check** against GitHub Releases, and **settings export and import** without secrets.
- Five more themes: Polar Pulse, Signal Orange, Graphite & Ultraviolet, Night Edition, Quiet
  Graphite.

### Changed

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
