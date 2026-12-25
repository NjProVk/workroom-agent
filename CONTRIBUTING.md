# Contributing to Workroom Agent

Thanks for helping. Bug reports, translations, fixes and ideas are all welcome.

Questions, ideas and what you built with the app go to
[Discussions](https://github.com/NjProVk/workroom-agent/discussions); bugs, with the steps to see them,
go to [Issues](https://github.com/NjProVk/workroom-agent/issues/new/choose).

## Run it from source

```bash
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
setup.bat          # Windows; ./setup.sh on macOS and Linux
start.bat          # or ./start.sh; main.py --cli for the console without the window
```

`setup` makes `.venv`, installs the packages and switches on the repository's commit check
(`git config core.hooksPath .githooks`).

## Layout

| Folder | What it is |
|---|---|
| `sim_gui/` | The desktop app: Qt window, local web page (`frontend/`), the bridge to the engine |
| `agent_sim/` | The agent engine: models, tools, MCP client, permissions, skills (`core/skills/`) |
| `tests/` | The app's tests (Qt without a screen, the page in Chrome through Playwright) |
| `agent_sim/tests/` | The engine's tests |
| `packaging/` | Release builds for Windows, macOS and Linux |
| `docs/` | User guide (15 languages) and formats for extensions, themes, channels, webhooks, schemes |

## Tests

```bash
python -m pytest agent_sim/tests     # the engine, about 2 minutes
python -m pytest tests               # the app, over an hour: run the files your change touches
python -m pytest tests -k frontend   # only the page
```

Every pull request runs both on Windows and Linux, the app's in five parts side by side
(`.github/workflows/tests.yml`); a release runs the engine's on macOS too.

## Translations

The interface, the engine and the built-in extensions speak 15 languages; English (`en.json`) is the
source. A new text goes into every language in the same change:

```bash
python scripts/locales.py check              # the interface: missing keys, placeholders, plural forms
python scripts/locales.py check --engine     # the engine's messages
python scripts/locales.py missing todo       # what each language lacks, one file per language
python scripts/locales.py merge todo         # translated files back in
```

Model-facing text (prompts, tool descriptions) stays English.

## Private files

The engine's folder also holds things that never go into git: personal skills
(`agent_sim/skills/`), MCP tools (`agent_sim/mcp_tools/`), `config.ini`, `mcp_servers.json`, chat
sessions. `.gitignore` lets in only the engine's code, and `scripts/check_private.py` stops a commit
that holds a private file or a key.

## Pull requests

- One change per pull request, with a short note on what and why.
- Tests pass, and new behaviour has a test.
- User-visible changes go under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md).

## Releases

```bash
python packaging/lock.py                # newer versions in the builds' package locks (needs uv)
python scripts/release.py bump 0.5.0    # sim_gui/version.py and CHANGELOG.md
git add -A && git commit -m "Workroom Agent 0.5.0"
git tag v0.5.0 && git push origin main v0.5.0
```

The tag starts `.github/workflows/release.yml`: version check, every test, the builds for every
system, then a draft release with its notes, checksums and GitHub's signed build provenance for
every file. The builds install exactly the versions in `packaging/locks/`, each file checked
against its sha256; after a requirements file changes, `python packaging/lock.py` writes the locks
again (a test fails until it does).
