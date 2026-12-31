# Workroom Agent

An app where AI agents work in your folders with the model you choose: one on your own computer (llama.cpp, Ollama, LM Studio),
or one in the cloud with your key. They read your code, change it with your approval and run commands. It has a window, and the
same chats open in your terminal, over SSH as well.

![One message: the agent plans, edits with approval, runs the tests and reports](https://raw.githubusercontent.com/NjProVk/workroom-agent/main/docs/media/hero.webp)

## Install

With [uv](https://docs.astral.sh/uv/), which brings a Python of its own if yours is too old:

```
uv tool install workroom
```

or with pipx:

```
pipx install workroom
```

Then, in the folder of your project:

```
workroom               the chats in this terminal
workroom-agent         the window
workroom run "..."     one task for a script
workroom check         what is set up, and what is missing
```

To try it without installing: `uvx workroom`.

- **Python** 3.11 or newer, on Windows, macOS 14 or newer, and Linux: Ubuntu 22.04, Debian 12, Fedora 35 and newer (on ARM
  Ubuntu 24.04, Debian 13).
- **The window** opens in Google Chrome, Chromium or Microsoft Edge. Without any of them take the app's own:
  `uv tool install "workroom[window]"`.
- **A document base** the agent searches: `uv tool install "workroom[rag]"`.
- At the first start it downloads what its own servers run on: for the terminal the one for the internet, for the window those for the
  browser and your other computers too, some 100 MB together.
- **To update:** `uv tool upgrade workroom`. **To remove:** `uv tool uninstall workroom`; your chats and settings stay.

The versions of the packages it needs are exact, the ones it was tested with. So install it as a tool, not into the Python of a
project of yours.

There are also ready files with everything inside for Windows, macOS and Linux:
[Releases](https://github.com/NjProVk/workroom-agent/releases/latest).

## More

- [What it does, with clips](https://github.com/NjProVk/workroom-agent#readme)
- [The guide](https://github.com/NjProVk/workroom-agent/blob/main/docs/GUIDE.en.md)
- [What has changed](https://github.com/NjProVk/workroom-agent/blob/main/CHANGELOG.md)
- [Tell of a fault](https://github.com/NjProVk/workroom-agent/issues)

Apache-2.0.
