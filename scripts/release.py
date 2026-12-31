"""Versions and release notes.

    python scripts/release.py bump 0.5.0       the new version in sim_gui/version.py, and CHANGELOG.md's
                                               "Unreleased" becomes "0.5.0 - <today>"
    python scripts/release.py check v0.5.0     the tag matches the version and CHANGELOG.md has its section
    python scripts/release.py notes v0.5.0     the GitHub release text: what changed, which file to download,
                                               how to check it and how to start it

The release workflow runs `check` before anything is built and `notes` for the release's text.
"""
from __future__ import annotations

import datetime
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "NjProVk/workroom-agent"
SEMVER = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?")


def current(root: Path = ROOT) -> str:
    found = re.search(r'^VERSION = "([^"]+)"', (root / "sim_gui" / "version.py").read_text(encoding="utf-8"), re.M)
    if not found:
        raise SystemExit("sim_gui/version.py has no VERSION")
    return found.group(1)


def section(version: str, root: Path = ROOT) -> str:
    """CHANGELOG.md's text for one version, without its heading; empty when there is none."""
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    found = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", text, re.M | re.S)
    return found.group(1).strip() if found else ""


def check(tag: str, root: Path = ROOT) -> list[str]:
    """What stops this tag from being released; empty when nothing does."""
    problems = []
    version = tag[1:] if tag.startswith("v") else tag
    if not tag.startswith("v") or not SEMVER.fullmatch(version):
        problems.append(f"The tag {tag!r} is not v<major>.<minor>.<patch>, such as v0.4.0 or v0.5.0-rc1.")
    if version != current(root):
        problems.append(f"The tag says {version}, but sim_gui/version.py says {current(root)}. "
                        f"Run: python scripts/release.py bump {version}")
    if not section(version, root):
        problems.append(f"CHANGELOG.md has no section for {version} (## [{version}] - <date>, with its changes).")
    return problems


def bump(version: str, root: Path = ROOT, today: datetime.date | None = None) -> None:
    if not SEMVER.fullmatch(version):
        raise SystemExit(f"{version!r} is not <major>.<minor>.<patch>")
    previous = current(root)
    path = root / "sim_gui" / "version.py"
    path.write_text(path.read_text(encoding="utf-8").replace(f'VERSION = "{previous}"', f'VERSION = "{version}"'),
                    encoding="utf-8")
    changelog = root / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    if f"## [{version}]" not in text:
        date = (today or datetime.date.today()).isoformat()
        text = text.replace("## [Unreleased]\n", f"## [Unreleased]\n\n## [{version}] - {date}\n", 1)
        text = re.sub(r"^\[Unreleased\]: .*$",
                      f"[Unreleased]: https://github.com/{REPOSITORY}/compare/v{version}...HEAD\n"
                      f"[{version}]: https://github.com/{REPOSITORY}/compare/v{previous}...v{version}", text, count=1, flags=re.M)
        changelog.write_text(text, encoding="utf-8")


def flowing(text: str) -> str:
    """The text with each paragraph and list entry on one line: GitHub breaks a release's lines where the text does."""
    rows, code = [], False
    for line in text.split("\n"):
        if line.startswith("```"):
            code = not code
        goes_on = rows and rows[-1] and not code and line.strip() and not re.match(r"```|#|\||\s*- |\s*\d+\. ", line) and not re.match(r"```|#|\|", rows[-1])
        if goes_on:
            rows[-1] += " " + line.strip()
        else:
            rows.append(line)
    return "\n".join(rows)


def notes(tag: str, root: Path = ROOT) -> str:
    version = tag[1:] if tag.startswith("v") else tag
    name = f"WorkroomAgent-{version}"
    files = [
        ("Windows 10 and 11", f"{name}-windows-x64-setup.exe", "installer, no administrator rights needed"),
        ("Windows, no install", f"{name}-windows-x64-portable.zip", "unpack anywhere and run `Workroom Agent.exe`"),
        ("macOS 13 and later, Apple silicon", f"{name}-macos-arm64.dmg", "drag the app into Applications"),
        ("macOS 13 and later, Intel", f"{name}-macos-x64.dmg", "drag the app into Applications"),
        ("Debian 12, Ubuntu 22.04 and later", f"{name}-linux-x64.deb", f"`sudo apt install ./{name}-linux-x64.deb`"),
        ("Linux x64", f"{name}-linux-x64.AppImage", "`chmod +x` it and run it"),
        ("Linux x64, archive", f"{name}-linux-x64.tar.xz", "unpack and run `./workroom-agent`"),
        ("Any system, your own Python 3.11+", f"{name}-source.zip", "unpack, run `setup`, then `start`"),
    ]
    base = f"https://github.com/{REPOSITORY}/releases/download/{tag}"
    # A link to a file of the repository leads nowhere from a release's page: to that file at this tag.
    changes = re.sub(r"(?<!`)(\[[^\]`]+\])\((?!https?://|#)([^)\s]+)\)", rf"\1(https://github.com/{REPOSITORY}/blob/{tag}/\2)", section(version, root))
    rows = "\n".join(f"| {system} | [`{file}`]({base}/{file}) | {how} |" for system, file, how in files)
    # A few words of its own lead a version with a long list, and the files come before that list.
    lead, heading, rest = changes.partition("### ")
    first, last = (lead.strip(), f"## All the changes\n\n### {rest}\n\n") if lead.strip() and heading else (changes, "")
    return flowing(f"""{first}

## Download

One line in a terminal takes the file for your system, checks it and installs it. Typed again later, it brings the newer version.

```powershell
irm https://github.com/{REPOSITORY}/releases/latest/download/install.ps1 | iex   # Windows, in PowerShell
```

```sh
curl -fsSL https://github.com/{REPOSITORY}/releases/latest/download/install.sh | sh   # macOS and Linux
```

With Python 3.11 or newer: `uv tool install workroom`, or the same with pipx. In a container: [how](https://github.com/{REPOSITORY}#download).

Or pick the one file for your system. Each full build has Python inside: nothing else to install.

| System | File | |
|---|---|---|
{rows}

The same chats open in a terminal with the command `workroom`. The line above, the Windows installer and the `.deb` bring it
along; with any other file press **Settings → About → Add to the terminal**.

## First start

The builds are not signed yet, so the system asks once about a file that a browser has downloaded:

- **Windows**: "Windows protected your PC" → **More info** → **Run anyway**.
- **macOS**: open the app with right-click → **Open**, or **System Settings → Privacy & Security → Open Anyway**.

## Check the files

`SHA256SUMS.txt` lists every file's SHA-256:

```bash
sha256sum --check --ignore-missing SHA256SUMS.txt      # Linux
shasum -a 256 --check --ignore-missing SHA256SUMS.txt  # macOS
```

```powershell
Get-FileHash .\\{name}-windows-x64-setup.exe -Algorithm SHA256   # Windows: compare with SHA256SUMS.txt
```

Each file also carries GitHub's signed statement that this repository's release workflow built it.
With the [GitHub CLI](https://cli.github.com/):

```bash
gh attestation verify {name}-windows-x64-setup.exe --repo {REPOSITORY}
```

{last}**Full changes:** [CHANGELOG.md](https://github.com/{REPOSITORY}/blob/{tag}/CHANGELOG.md)
""")


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in {"bump", "check", "notes"}:
        print(__doc__)
        return 2
    command, value = argv
    if command == "bump":
        bump(value)
        print(f"Version {value}: sim_gui/version.py and CHANGELOG.md. Fill in the changes, commit, then tag v{value}.")
        return 0
    if command == "check":
        problems = check(value)
        for line in problems:
            print("::error::" + line if "GITHUB_ACTIONS" in __import__("os").environ else line)
        if not problems:
            print(f"{value}: the version and CHANGELOG.md agree.")
        return 1 if problems else 0
    sys.stdout.write(notes(value))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
