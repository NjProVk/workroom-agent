"""Bounded, read-only file browsing and Git inspection outside the GUI thread."""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import subprocess
import sys
import urllib.request
import urllib.error

from agent_sim.core.text_files import decode

SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", "dist", "build", ".idea"}
MAX_FILE = 512000

# A repository's own configuration can name programs git starts by itself: a file-system monitor run
# on every status and listing (core.fsmonitor), text conversions and external programs for diffs. The
# app runs git on its own (the changes list, a file's diff, the files of a turn, a run's commit), and a
# .git/config the agent wrote, or one that came with a copied folder, must not start a program that way
# with no approval. Hooks still run where the user asked for a commit or a push.
SAFE_GIT = ("-c", "core.fsmonitor=false")
SAFE_DIFF = ("--no-ext-diff", "--no-textconv")


def remote_path(text) -> bool:
    """A path that names another computer: \\\\host\\share, //host/share, \\\\?\\UNC\\host\\share, or the
    \\\\.\\ device space. Even looking at one (exists, resolve) makes Windows contact the host and offer
    the user's login (NTLM), so such paths are refused before anything touches them."""
    drive = PureWindowsPath(str(text)).drive
    return drive.startswith(("\\\\", "//")) and not re.fullmatch(r"[\\/]{2}[?.][\\/][A-Za-z]:", drive)


def inside(project: str, relative: str = "") -> Path:
    if remote_path(project) or remote_path(relative):
        raise ValueError("This path is outside the selected project")
    root = Path(project).resolve(strict=True)
    path = (root / relative).resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError("This path is outside the selected project")
    return path


def reveal_command(path: Path, system: str = "") -> str | list[str] | None:
    """How the system's file manager shows a file selected in its folder; None: only the folder opens."""
    system = system or sys.platform
    if system.startswith("win"):
        return f'explorer /select,"{path}"'  # explorer reads its own command line, not a quoted argument
    if system == "darwin":
        return ["open", "-R", str(path)]
    if shutil.which("dbus-send"):  # the file managers of Linux desktops
        return ["dbus-send", "--session", "--dest=org.freedesktop.FileManager1", "--type=method_call",
                "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
                f"array:string:{PurePosixPath(path).as_uri()}", "string:"]
    return None


def reveal(path: Path) -> bool:
    """The file shown selected in the system's file manager; False when only its folder can be."""
    command = reveal_command(path)
    if command is None:
        return False
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def existing(project: str, paths: list[str]) -> dict[str, bool]:
    """Which of these paths are files in the project (the chat's file links: a name an answer only
    mentions, such as a file on another server, is no link). A path outside it is not one."""
    found = {}
    for path in paths[:200]:
        try:
            found[path] = inside(project, str(path)).is_file()
        except (OSError, ValueError, RuntimeError):
            found[path] = False
    return found


def list_directory(project: str, relative: str = "") -> list[dict]:
    root = Path(project).resolve(strict=True)
    directory = inside(project, relative)
    entries = []
    for path in sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.casefold())):
        if path.name in SKIP or path.is_symlink():
            continue
        entries.append({"name": path.name, "path": path.relative_to(root).as_posix(), "directory": path.is_dir()})
        if len(entries) >= 500:
            break
    return entries


def read_file(project: str, relative: str) -> dict:
    path = inside(project, relative)
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        raise ValueError("Choose a text file smaller than 500 KB")
    raw = path.read_bytes()
    if b"\x00" in raw[:8192]:
        raise ValueError("Binary file: open it in its associated application")
    return {"path": relative, "content": decode(raw), "size": len(raw)}


def git(project: str, *args: str, timeout: int = 12, input: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", project, *SAFE_GIT, *args], capture_output=True, timeout=timeout,
                          **({"stdin": subprocess.DEVNULL} if input is None else {"input": input}), env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"},
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)


def git_status(project: str) -> dict:
    try:
        branch = git(project, "branch", "--show-current")
        if branch.returncode:
            return {"available": False, "files": [], "branch": ""}
        status = git(project, "status", "--porcelain=v1", "-z", "--untracked-files=normal")
        items = status.stdout.decode("utf-8", errors="replace").split("\x00")
        files, index = [], 0
        while index < len(items):
            item = items[index]
            index += 1
            if len(item) < 4:
                continue
            state, path = item[:2], item[3:]
            if "R" in state or "C" in state:
                index += 1  # -z puts the old name in the next record
            files.append({"path": path, "status": state.strip()})
        counts = git(project, "diff", "HEAD", "--numstat", *SAFE_DIFF).stdout.decode("utf-8", errors="replace")
        for line in counts.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3:
                for file in files:
                    if file["path"] == parts[2]:
                        file.update(added=int(parts[0]) if parts[0].isdigit() else 0,
                                    removed=int(parts[1]) if parts[1].isdigit() else 0)
        return {"available": True, "branch": branch.stdout.decode().strip() or "detached HEAD", "files": files[:500]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "files": [], "branch": "", "error": str(exc)}


def diff_file(project: str, relative: str) -> dict:
    # Resolve existing paths and symlinks; deleted paths must still be lexically in root.
    root = Path(project).resolve(strict=True)
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Path outside project")
    if path.exists() and path.stat().st_size > MAX_FILE:
        raise ValueError("File is too large for the diff viewer")
    result = git(project, "diff", "HEAD", *SAFE_DIFF, "--no-color", "--", relative)
    content = result.stdout.decode("utf-8", errors="replace")
    if not content:
        content = git(project, "diff", *SAFE_DIFF, "--no-color", "--", relative).stdout.decode("utf-8", errors="replace")
    if not content and path.is_file():
        lines = read_file(project, relative)["content"].splitlines()
        content = f"--- /dev/null\n+++ b/{relative}\n@@ -0,0 +1,{len(lines)} @@\n" + "\n".join("+" + line for line in lines)
    return {"path": relative, "content": content[:300000]}


def discover_models(settings: dict, key: str = "") -> dict:
    from .providers import list_models
    result = list_models(settings.get("ollama_host") or "http://localhost:11434", key)
    return {"connected": result.pop("ok"), **result}
