"""Stop a commit that would carry what never leaves this computer.

    python scripts/check_private.py          the files staged for the next commit (the pre-commit hook)
    python scripts/check_private.py --all    every file in the repository and every new one git would add

The engine's folder (agent_sim/) also holds its owner's private things: skills, MCP tools,
config.ini and mcp_servers.json, chats, RAG bases and old copies. .gitignore keeps them out; this
check is the second lock, for a file added with --force or a new folder under a code folder. It
also stops a text file that names this computer's home folder or the folder the sources live in,
and anything that looks like a real key or token.

The hook: git config core.hooksPath .githooks (setup.bat and setup.sh set it in a checkout).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PRIVATE_PATHS = re.compile(
    r"^agent_sim/(skills|mcp_tools|\.agent_sim|DUMP|chroma_db|RAGS|rag_index_folder[^/]*|_archive|\.test-deps"
    r"|\.RAG_BACKUP|chat_dumps)/"
    r"|^agent_sim/(config\.ini|config\.ini\.txt|mcp_servers\.json|\.runtime_project)$"
    r"|^agent_sim/tools/(old|md_anomaly_kit)/"
    r"|(^|/)\.env$|\.env$",
    re.IGNORECASE)

# Keys and tokens of the services the app talks to; placeholders in tests are shorter than these.
SECRETS = re.compile(
    rb"sk-(or-v1-|proj-)?[A-Za-z0-9_-]{32,}"     # OpenAI, OpenRouter and the like
    rb"|gh[pousr]_[A-Za-z0-9]{30,}"              # GitHub
    rb"|github_pat_[A-Za-z0-9_]{40,}"
    rb"|xox[abprs]-[A-Za-z0-9-]{20,}"            # Slack
    rb"|\b\d{8,10}:AA[A-Za-z0-9_-]{30,}"         # Telegram bot
    rb"|gsk_[A-Za-z0-9]{40,}"                    # Groq
    rb"|AIza[0-9A-Za-z_-]{35}")                  # Google


def needles() -> set[bytes]:
    """This computer's home folder and the folder above the repository, in every spelling a file
    may hold them: with backslashes, doubled backslashes (JSON) or forward slashes."""
    found = set()
    for place in (Path.home(), ROOT.parent):
        text = str(place)
        if len(text) <= 3:  # a drive root names nobody
            continue
        for spelling in (text, text.replace("\\", "/"), text.replace("\\", "\\\\")):
            found.add(spelling.lower().encode("utf-8"))
    return found


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def staged() -> list[tuple[str, bytes]]:
    names = git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split(b"\0")
    return [(name.decode("utf-8"), git("show", f":{name.decode('utf-8')}")) for name in names if name]


def everything() -> list[tuple[str, bytes]]:
    names = git("ls-files", "-co", "--exclude-standard", "-z").split(b"\0")
    rows = []
    for name in names:
        path = ROOT / name.decode("utf-8")
        if name and path.is_file():
            rows.append((name.decode("utf-8"), path.read_bytes()))
    return rows


def problems(files: list[tuple[str, bytes]]) -> list[str]:
    places = needles()
    found = []
    for name, data in files:
        if PRIVATE_PATHS.search(name):
            found.append(f"{name}: private, never in the repository")
            continue
        if b"\0" in data[:8192]:  # an image or another binary file: its text is not read
            continue
        lowered = data.lower()
        if any(place in lowered for place in places):
            found.append(f"{name}: names this computer's folders")
        match = SECRETS.search(data)
        if match:
            found.append(f"{name}: looks like a key or token ({match.group(0)[:6].decode(errors='replace')}...)")
    return found


def main() -> int:
    files = everything() if "--all" in sys.argv[1:] else staged()
    found = problems(files)
    if found:
        print("Not committed: these files would carry what stays on this computer.\n  " + "\n  ".join(found),
              file=sys.stderr)
        print("\nRemove it from the file, or unstage it (git restore --staged <file>).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
