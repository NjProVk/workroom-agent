"""Bounded, read-only file browsing and Git inspection outside the GUI thread."""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.error

from agent_sim.core.text_files import decode, is_binary
from .wrong import Wrong

SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", "dist", "build", ".idea"}
MAX_FILE = 512000
MAX_DIFF = 3 * MAX_FILE  # so that a new file that can be read is shown whole; what was taken away may be of any length
MAX_BEFORE = 32 * 1024 * 1024  # a version from Git larger than this is not shown
MAX_READ = 20 * 1024 * 1024  # what is read of the files Git does not know yet, to count their lines
MAX_ROWS = 500  # of a folder at once; the rest at the user's word
SEARCH_SECONDS = 2.5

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
        raise Wrong("This path is outside the selected project", "pathOutside")
    root = Path(project).resolve(strict=True)
    path = (root / relative).resolve(strict=True)
    if not path.is_relative_to(root):
        raise Wrong("This path is outside the selected project", "pathOutside")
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


def by_number(name: str) -> list:
    """The order a person expects: 2.jpg before 10.jpg."""
    return [int(part) if at % 2 else part for at, part in enumerate(re.split(r"([0-9]+)", name.casefold()))]


def list_directory(project: str, relative: str = "", most: int = MAX_ROWS) -> list[dict]:
    """What lies in a folder of the project, folders first. Of a long one so many rows, and a last one that says how many more."""
    root = Path(project).resolve(strict=True)
    folder = inside(project, relative).relative_to(root).as_posix()
    with os.scandir(root / folder) as found:
        rows = [(not entry.is_dir(), by_number(entry.name), entry) for entry in found if entry.name not in SKIP and not entry.is_symlink()]
    rows.sort(key=lambda row: row[:2])
    entries = []
    for not_folder, _order, entry in rows[:most]:
        one = {"name": entry.name, "path": entry.name if folder == "." else f"{folder}/{entry.name}", "directory": not not_folder}
        if not_folder:
            try:
                one["size"] = entry.stat().st_size
            except OSError:
                pass  # gone meanwhile
        entries.append(one)
    if len(rows) > len(entries):
        entries.append({"more": len(rows) - len(entries)})
    return entries


def junction(path) -> bool:
    """A link to a folder as Windows has them besides the symbolic ones, which os.walk itself leaves alone."""
    return getattr(os.path, "isjunction", lambda _path: False)(path)


def find_files(project: str, words: str, limit: int = 200) -> dict:
    """The files whose path has all of these words in it: {files, more}. Those whose name begins so come first."""
    wanted = str(words).casefold().replace("\\", "/").split()
    root, until = Path(project).resolve(strict=True), time.monotonic() + SEARCH_SECONDS
    found, more = [], False
    for directory, folders, files in os.walk(root) if wanted else ():
        folders[:] = [name for name in folders if name not in SKIP and not junction(os.path.join(directory, name))]
        folder = os.path.relpath(directory, root).replace(os.sep, "/")
        for name in files:
            path = name if folder == "." else f"{folder}/{name}"
            if all(word in path.casefold() for word in wanted):
                found.append(path)
        if time.monotonic() > until:
            more = True
            break
    last = wanted[-1].rpartition("/")[2] if wanted else ""

    def order(path):
        name = path.rpartition("/")[2].casefold()
        return not name.startswith(last), last not in name, by_number(path)
    found.sort(key=order)
    rows = []
    for path in found[:limit]:
        try:
            rows.append({"name": path.rpartition("/")[2], "path": path, "directory": False, "size": (root / path).stat().st_size})
        except OSError:
            pass  # gone meanwhile
    return {"files": rows, "more": more or len(found) > limit}


def attached(project: str, relative: str) -> dict:
    """A file of the project that goes with a message: {path, size, content}. No content: `why` says what keeps it from going along."""
    path = inside(project, relative)
    size = path.stat().st_size
    raw = path.read_bytes() if size <= MAX_FILE else None
    if raw is None or is_binary(raw):
        return {"path": relative, "size": size, "content": None, "why": "binary" if raw is not None else "too long to include"}
    return {"path": relative, "size": size, "content": decode(raw)}


def git(project: str, *args: str, timeout: int = 12, input: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", project, *SAFE_GIT, *args], capture_output=True, timeout=timeout,
                          **({"stdin": subprocess.DEVNULL} if input is None else {"input": input}), env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"},
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)


def git_status(project: str) -> dict:
    try:
        branch = git(project, "branch", "--show-current")
        if branch.returncode:
            return {"available": False, "files": [], "branch": ""}
        # Git tells the paths from the repository's own folder, and the project may be one inside it.
        above = git(project, "rev-parse", "--show-prefix").stdout.decode("utf-8", errors="replace").strip()
        status = git(project, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", ".")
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
            files.append({"path": path.removeprefix(above), "status": state.strip()})
        left, files = len(files) - MAX_ROWS, files[:MAX_ROWS]
        count_changes(project, files)
        return {"available": True, "branch": branch.stdout.decode().strip() or "detached HEAD", "files": files, **({"more": left} if left > 0 else {})}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "files": [], "branch": "", "error": str(exc)}


def count_changes(project: str, files: list[dict]) -> None:
    """How much has changed in each of these files: lines, or the size of what has none."""
    asked = ["--numstat", "-z", "--relative", "--no-renames", *SAFE_DIFF]
    told = git(project, "diff", "HEAD", *asked)
    if told.returncode:  # no commit yet
        told = git(project, "diff", "--cached", *asked)
    counted = {}
    for row in told.stdout.decode("utf-8", errors="replace").split("\0"):
        added, _, rest = row.partition("\t")
        removed, _, path = rest.partition("\t")
        counted[path] = (added, removed)
    left, sized = MAX_READ, []
    for file in files:
        path = Path(project) / file["path"]
        size = path.stat().st_size if path.is_file() else 0
        added, removed = counted.get(file["path"], ("", ""))
        if added.isdigit():
            file.update(added=int(added), removed=int(removed))
        elif added == "-":
            file.update(binary=True, old_bytes=0, new_bytes=size)
            sized.append(file)
        elif file["status"] == "??" and path.is_file():
            raw = path.read_bytes() if size <= min(MAX_FILE, left) else None
            left -= len(raw or b"")
            if raw is None or is_binary(raw):
                file.update({"large" if raw is None else "binary": True, "old_bytes": 0, "new_bytes": size})
            else:
                file.update(added=len(decode(raw).splitlines()), removed=0)
    names = "".join(f"HEAD:./{file['path']}\n" for file in sized).encode("utf-8")
    sizes = git(project, "cat-file", "--batch-check=%(objectsize)", input=names).stdout.split(b"\n") if sized else []
    for file, size in zip(sized, sizes):
        file["old_bytes"] = int(size) if size.isdigit() else 0


def diff_file(project: str, relative: str) -> dict:
    # Resolve existing paths and symlinks; deleted paths must still be lexically in root.
    root = Path(project).resolve(strict=True)
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Path outside project")
    size = path.stat().st_size if path.is_file() else 0
    if size > MAX_FILE:
        return {"path": relative, "content": "", "large": True, "old_bytes": size_in_git(project, relative), "new_bytes": size}
    result = git(project, "--literal-pathspecs", "diff", "HEAD", *SAFE_DIFF, "--no-color", "--", relative)
    content = result.stdout.decode("utf-8", errors="replace")
    if not content:
        content = git(project, "--literal-pathspecs", "diff", *SAFE_DIFF, "--no-color", "--", relative).stdout.decode("utf-8", errors="replace")
    raw = path.read_bytes() if not content and path.is_file() else b""
    if is_binary(raw) or "\n@@ " not in content and re.search(r"^Binary files .* differ$", content, re.M):
        return {"path": relative, "content": "", "binary": True, "old_bytes": size_in_git(project, relative), "new_bytes": size}
    if raw:
        lines = decode(raw).splitlines()
        content = f"--- /dev/null\n+++ b/{relative}\n@@ -0,0 +1,{len(lines)} @@\n" + "\n".join("+" + line for line in lines)
    if len(content) > MAX_DIFF:
        return {"path": relative, "content": beginning(content[:MAX_DIFF]), "cut": True, "size": len(content.encode("utf-8", "replace"))}
    return {"path": relative, "content": content}


def beginning(text: str) -> str:
    """A text that was cut somewhere, without its last line, which is not whole; of one very long line without its last letter."""
    return text[:text.rfind("\n", len(text) // 2) + 1 or -1]


def size_in_git(project: str, relative: str) -> int:
    told = git(project, "cat-file", "-s", f"HEAD:./{relative}").stdout.strip()
    return int(told) if told.isdigit() else 0


def git_before(project: str, relative: str) -> bytes | None:
    """A file as it is in the last commit; None: it is not there, or is too large to show."""
    if not 0 < size_in_git(project, relative) <= MAX_BEFORE:
        return None
    told = git(project, "cat-file", "blob", f"HEAD:./{relative}")
    return told.stdout if told.returncode == 0 else None


def discover_models(settings: dict, key: str = "") -> dict:
    from .providers import list_models
    result = list_models(settings.get("ollama_host") or "http://localhost:11434", key)
    return {"connected": result.pop("ok"), **result}
