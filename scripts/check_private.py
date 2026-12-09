"""Stop a commit that would carry what never leaves this computer.

    python scripts/check_private.py          the files staged for the next commit (the pre-commit hook)
    python scripts/check_private.py --all    every file in the repository and every new one git would add

The engine's folder (agent_sim/) also holds its owner's private things: skills, MCP tools,
config.ini and mcp_servers.json, chats, RAG bases, notes and old copies. .gitignore keeps them out;
this check is the second lock, for a file added with --force or a new folder under a code folder:
in agent_sim/ only what .gitignore lets back in may go, and nowhere may key files (.env and the
like), private folders, scratch notes, databases or old copies. It also stops a text file (UTF-8,
or UTF-16 as PowerShell 5.1 writes it) that names this computer's home folder or the folder the
sources live in or holds anything that looks like a real key or token, and a binary file that is
not a picture or a font (what it holds cannot be read here). packaging/build_bundle.py runs the
same check on every file a release carries.

The hook: git config core.hooksPath .githooks (setup.bat and setup.sh set it in a checkout).
"""
from __future__ import annotations

import codecs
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
    # Files that hold keys: .env, .env.local, prod.env, .envrc (a .env.example template may go in).
    r"|(^|/)\.env(\.(?!(example|sample|template)$)[^/]+)?$|\.env$|(^|/)\.envrc$|(^|/)\.(netrc|pypirc)$"
    r"|\.(pem|key|p12|pfx|jks|keystore)$|(^|/)id_(rsa|dsa|ecdsa|ed25519)$"
    # The owner's private folders, scratch notes and data, wherever they are.
    r"|(^|/)sicret/|^\.local-data/|(^|/)New Text Document( \(\d+\))?\.txt$|\.(db|sqlite|sqlite3)(-wal|-shm|-journal)?$"
    # Old copies Windows makes beside the original: "name - Copy.py", "name - Copy (2).py", "folder - Copy/".
    r"| - Copy( \(\d+\))?(\.[^/]*)?(/|$)",
    re.IGNORECASE)

# Keys and tokens of the services the app talks to (model providers, notification channels and
# their webhooks) and of the places code is published; placeholders in tests are shorter than these.
SECRETS = re.compile(
    rb"sk-(or-v1-|proj-|ant-)?[A-Za-z0-9_-]{32,}"  # API keys of the cloud providers (sk-, sk-or-v1-, sk-proj-, sk-ant-)
    rb"|gh[pousr]_[A-Za-z0-9]{30,}"                # GitHub
    rb"|github_pat_[A-Za-z0-9_]{40,}"
    rb"|\bglpat-[A-Za-z0-9_-]{20,}"               # GitLab
    rb"|\bnpm_[A-Za-z0-9]{36}\b"                   # npm
    rb"|\bpypi-AgE[A-Za-z0-9_-]{50,}"              # PyPI
    rb"|\b(AKIA|ASIA)[0-9A-Z]{16}\b"               # AWS
    rb"|-----BEGIN ([A-Z0-9]+ )*PRIVATE KEY-----"  # PEM and OpenSSH private keys
    rb"|xox[abeprs]-[A-Za-z0-9-]{20,}"             # Slack
    rb"|hooks\.slack\.com/(services|workflows|triggers)/T[A-Z0-9]{6,}/[A-Za-z0-9/]{6,}/[A-Za-z0-9]{20,}"
    rb"|discord(app)?\.com/api/webhooks/\d{15,}/[A-Za-z0-9_-]{50,}"
    rb"|open\.(feishu\.cn|larksuite\.com)/open-apis/bot/v2/hook/[0-9a-f]{8}-[0-9a-f]{4}-"  # Lark
    rb"|/hooks/(?=[a-z]*[0-9])(?=[0-9]*[a-z])[a-z0-9]{26}\b"  # Mattermost
    rb"|\b\d{8,10}:AA[A-Za-z0-9_-]{30,}"           # Telegram bot
    rb"|\btk_[A-Za-z0-9]{29}\b"                    # ntfy
    rb"|\bsyt_[A-Za-z0-9_+/=-]{30,}"               # Matrix (Synapse)
    rb"|\bm(at|ar|ct|cr)_[A-Za-z0-9]{20,}_[A-Za-z0-9]{6}\b"  # Matrix (authentication service)
    rb"|\bMDAx[A-Za-z0-9+/=_-]{80,}"               # Matrix (older Synapse)
    rb"|gsk_[A-Za-z0-9]{40,}"                      # Groq
    rb"|AIza[0-9A-Za-z_-]{35}"                     # Google
    rb"|\bhf_[A-Za-z0-9]{30,}"                     # Hugging Face
    rb"|\bxai-[A-Za-z0-9]{40,}"                    # xAI
    rb"|\bfw_[A-Za-z0-9]{20,}"                     # Fireworks
    rb"|\btgp_v1_[A-Za-z0-9_-]{30,}")              # Together

# Keys with no prefix of their own (Zulip, Pushover, Mistral and others of 20 characters or more)
# are found by the name they are given: NAME=value as in .env files and shell exports,
# "name": "value" and name = "value" in code and settings. The value must also look like a key
# (long, letters and digits, varied), so code, prose, file paths and placeholders pass.
_SECRET_NAME = rb"[\w.-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)[\w.-]*"
NAMED = re.compile(
    rb"(?im)^[ \t]*(?:export[ \t]+|set[ \t]+)?(?P<name>" + _SECRET_NAME + rb")[ \t]*[:=][ \t]*"
    rb"(?P<bare>[A-Za-z0-9_\-.+/=]{20,200})[ \t]*(?:#[^\r\n]*)?\r?$"
    rb"|(?P<qname>" + _SECRET_NAME + rb")[\"']?[ \t]*[:=][ \t]*(?P<quote>[\"'])(?P<quoted>[A-Za-z0-9_\-.+/=]{20,200})(?P=quote)")
PLACEHOLDER = re.compile(rb"(?i)example|changeme|change_me|your|placeholder|xxxx|dummy|fake|sample|test|redacted|0000|1234")

# Binary files that may go in: pictures, fonts and media (the documentation's screenshots and demos).
MEDIA = {".png", ".gif", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".icns", ".woff", ".woff2", ".ttf", ".otf",
         ".mp3", ".ogg", ".wav", ".mp4", ".webm"}
BYTE_ORDER_MARKS = ((codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"),
                    (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"))


def needles(*also: Path) -> set[bytes]:
    """This computer's home folder and the folder above the repository (and any other folder given),
    in every spelling a file may hold them: with backslashes, doubled backslashes (JSON) or forward
    slashes."""
    found = set()
    for place in (Path.home(), ROOT.parent, *also):
        text = str(place)
        if len(text) <= 3:  # a drive root names nobody
            continue
        for spelling in (text, text.replace("\\", "/"), text.replace("\\", "\\\\")):
            found.add(spelling.lower().encode("utf-8"))
    return found


def engine_code() -> tuple[str, ...]:
    """What of agent_sim/ may be in the repository: the lines of .gitignore that let it back in
    (!/agent_sim/core/ and the like); empty when there is no .gitignore to read."""
    try:
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ()
    return tuple(line.strip()[2:] for line in lines if line.strip().startswith("!/agent_sim/"))


def outside_engine_code(name: str, allowed: tuple[str, ...]) -> bool:
    if not allowed or not name.startswith("agent_sim/"):
        return False
    return not any(name == entry or (entry.endswith("/") and name.startswith(entry)) for entry in allowed)


def readable(data: bytes) -> bytes | None:
    """A file's text as UTF-8 to search: UTF-16 and UTF-32 by their byte order mark; None when the
    bytes are not text."""
    for mark, codec in BYTE_ORDER_MARKS:
        if data.startswith(mark):
            return data[len(mark):].decode(codec, errors="replace").encode("utf-8")
    return None if b"\0" in data[:8192] else data


def looks_like_a_key(value: bytes) -> bool:
    return (re.search(rb"[0-9]", value) is not None and re.search(rb"[A-Za-z]", value) is not None
            and len(set(value)) >= 10 and not PLACEHOLDER.search(value)
            and not (b"/" in value and b"." in value))  # a file path, not a key


def key_in(text: bytes) -> str:
    """What looks like a real key or token in the text, shortened to say which; empty if nothing."""
    match = SECRETS.search(text)
    if match:
        return match.group(0)[:6].decode(errors="replace") + "..."
    for match in NAMED.finditer(text):
        value = match.group("bare") or match.group("quoted")
        if looks_like_a_key(value):
            return (match.group("name") or match.group("qname")).decode(errors="replace") + "=..."
    return ""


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


def problems(files: list[tuple[str, bytes]], places: set[bytes] | None = None) -> list[str]:
    """files are (path relative to the repository, contents); places are the folders no file may
    name (needles() when not given)."""
    places = needles() if places is None else places
    allowed = engine_code()
    found = []
    for name, data in files:
        if PRIVATE_PATHS.search(name) or outside_engine_code(name, allowed):
            found.append(f"{name}: private, never in the repository")
            continue
        text = readable(data)
        if text is None:
            if Path(name).suffix.lower() not in MEDIA:
                found.append(f"{name}: a binary file that is not a picture or a font: what it holds cannot be checked")
            continue
        lowered = text.lower()
        if any(place in lowered for place in places):
            found.append(f"{name}: names this computer's folders")
        key = key_in(text)
        if key:
            found.append(f"{name}: looks like a key or token ({key})")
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
