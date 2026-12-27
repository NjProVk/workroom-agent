"""Session-relative changes, including pre-existing Git changes and non-Git projects.

The baseline is captured once, before the first agent turn, and never written to
the working tree. Counts describe the diff against that baseline, not against HEAD.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
from pathlib import Path
import stat
import threading

from .settings import atomic_json
from .workspace import SKIP as FOLDERS, git

SKIP = FOLDERS | {".agent_sim"}  # what the agent deleted lies there, in the project itself
MAX_BYTES = 2 * 1024 * 1024
MAX_TOTAL = 48 * 1024 * 1024
MAX_FILES = 6000


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def counts(before: str, after: str) -> dict:
    old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
    result = {"added": 0, "removed": 0, "chars_added": 0, "chars_removed": 0,
              "old_chars": len(before), "new_chars": len(after)}
    for tag, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        result["removed"] += b - a
        result["added"] += d - c
        left, right = "".join(old[a:b]), "".join(new[c:d])
        for operation, i, j, k, l in difflib.SequenceMatcher(None, left, right, autojunk=True).get_opcodes():
            if operation != "equal":
                result["chars_removed"] += j - i
                result["chars_added"] += l - k
    return result


class ChangeTracker:
    def __init__(self, project: str | Path, runtime: str | Path):
        self.project = Path(project).resolve()
        self.root = Path(runtime).resolve() / "baseline"
        self.index_path = self.root / "index.json"
        self.excluded = [self.root.parent]
        if self.root.parent.parent.name == "runtime":
            self.excluded.append(self.root.parent.parent)
            data_root = self.root.parent.parent.parent
            if data_root != self.project:
                self.excluded.append(data_root)
        self.has_git = any((parent / ".git").exists() for parent in (self.project, *self.project.parents))
        self.lock = threading.RLock()
        self.folders = {}  # the project's folders as they are on the disk (place); asked anew each look
        # The app's own data is left out, where it lies inside the project.
        self.excluded = [path for path in self.excluded if path.is_relative_to(self.project)]
        self.counted = {}  # file -> (its size and time, its hash, what changed in it), so nothing is counted twice
        self.root.mkdir(parents=True, exist_ok=True)
        if self.index_path.exists():
            self.index = json.loads(self.index_path.read_text(encoding="utf-8"))
        else:
            self.index = {"files": {}, "limited": False, "bytes": 0}
            paths, limited = self.paths()
            self.index["limited"] = limited
            for path in paths:
                self.capture(path)
            atomic_json(self.index_path, self.index)

    def paths(self):
        try:
            result = git(str(self.project), "ls-files", "-z", "--cached", "--others", "--exclude-standard") if self.has_git else None
            if result is not None and result.returncode == 0:
                names = list(dict.fromkeys(result.stdout.decode("utf-8", errors="replace").split("\0")))
                names = [name for name in names if name and SKIP.isdisjoint(name.split("/")) and not self.left_out(name)]
                return names[:MAX_FILES], len(names) > MAX_FILES
        except (OSError, __import__("subprocess").TimeoutExpired):
            pass
        names = []
        for directory, folders, files in os.walk(self.project, followlinks=False):
            if any(Path(directory).resolve().is_relative_to(excluded) for excluded in self.excluded):
                folders[:] = []
                continue
            folders[:] = [name for name in folders if name not in SKIP and not name.startswith(".test") and not (Path(directory) / name).is_symlink()]
            for name in files:
                names.append((Path(directory) / name).relative_to(self.project).as_posix())
                if len(names) >= MAX_FILES:
                    return names, True
        return names, False

    def place(self, relative: str) -> Path:
        """Where a file of the project really is. Its folder is resolved once for all its files:
        asking the system about each of thousands of files took most of every look at the changes."""
        folder, _, name = relative.rpartition("/")
        if folder not in self.folders:
            self.folders[folder] = (self.project / folder).resolve()
        path = self.folders[folder] / name
        return path.resolve() if path.is_symlink() else path

    def left_out(self, relative: str) -> bool:
        return bool(self.excluded) and any(self.place(relative).is_relative_to(excluded) for excluded in self.excluded)

    def capture(self, relative: str):
        path = self.place(relative)
        if not path.is_relative_to(self.project) or path.is_symlink() or not path.is_file():
            return
        try:
            size = path.stat().st_size
            record = {"bytes": size, "hash": None, "binary": True, "mtime_ns": path.stat().st_mtime_ns}
            if size <= MAX_BYTES and self.index["bytes"] + size <= MAX_TOTAL:
                raw = path.read_bytes()
                record["hash"] = digest(raw)
                record["binary"] = b"\0" in raw[:8192]
                blob = record["hash"] + ".blob"
                (self.root / blob).write_bytes(raw)
                record["blob"] = blob
                self.index["bytes"] += size
            else:
                self.index["limited"] = True
                record["mtime_ns"] = path.stat().st_mtime_ns
            self.index["files"][relative] = record
        except OSError:
            self.index["limited"] = True

    def before_tool(self, payload):
        # Files created after the session starts are deliberately absent from the baseline.
        # Capturing them here would incorrectly erase their "new file" status.
        return None

    def summary(self, force_hash=False):
        with self.lock:
            self.folders.clear()
            paths, limited = self.paths()
            files = []
            for relative in sorted(set(paths) | set(self.index["files"])):
                path = self.place(relative)
                if not path.is_relative_to(self.project):
                    continue
                old = self.index["files"].get(relative)
                try:
                    found = path.stat()
                    exists = stat.S_ISREG(found.st_mode)
                except OSError:
                    found, exists = None, False
                if not old and not exists:
                    continue
                try:
                    size = found.st_size if exists else 0
                    if not force_hash and old and exists and size == old["bytes"] and found.st_mtime_ns == old.get("mtime_ns"):
                        continue
                    seen = (size, found.st_mtime_ns) if exists else None
                    known = self.counted.get(relative)
                    if known and seen and known[0] == seen and not force_hash:
                        if known[2]:
                            files.append(known[2])
                        continue
                    if size > MAX_BYTES or (old and not old.get("blob")):
                        unchanged = old and exists and size == old["bytes"] and found.st_mtime_ns == old.get("mtime_ns")
                        if not unchanged:
                            files.append({"path": relative, "status": "M" if old and exists else "D" if old else "A",
                                          "binary": True, "old_bytes": old["bytes"] if old else 0, "new_bytes": size,
                                          "limited": True, "added": 0, "removed": 0, "chars_added": 0, "chars_removed": 0})
                        continue
                    raw = path.read_bytes() if exists else b""
                    mark = digest(raw) if exists else None
                    if old and exists and mark == old.get("hash"):
                        self.counted[relative] = (seen, mark, None)
                        continue
                    if known and exists and known[1] == mark:
                        self.counted[relative] = (seen, mark, known[2])
                        if known[2]:
                            files.append(known[2])
                        continue
                    previous = (self.root / old["blob"]).read_bytes() if old else b""
                    binary = b"\0" in raw[:8192] or (old and old["binary"])
                    metrics = {"added": 0, "removed": 0, "chars_added": 0, "chars_removed": 0}
                    if not binary:
                        metrics = counts(previous.decode("utf-8", errors="replace"), raw.decode("utf-8", errors="replace"))
                    files.append({"path": relative, "status": "M" if old and exists else "D" if old else "A", "mark": (mark or "")[:12],
                                  "binary": bool(binary), "old_bytes": len(previous), "new_bytes": len(raw), **metrics})
                    if seen:
                        self.counted[relative] = (seen, mark, files[-1])
                except OSError:
                    limited = True
            totals = {key: sum(file.get(key, 0) for file in files) for key in ("added", "removed", "chars_added", "chars_removed", "old_bytes", "new_bytes")}
            return {"files": files, "count": len(files), "limited": limited or self.index["limited"], "scope": "session", **totals}

    def diff(self, relative):
        with self.lock:
            path = (self.project / relative).resolve()
            if not path.is_relative_to(self.project):
                raise ValueError("Path outside project")
            old = self.index["files"].get(relative)
            if path.exists() and path.stat().st_size > MAX_BYTES:
                raise ValueError("File exceeds the 2 MB diff limit")
            previous = (self.root / old["blob"]).read_bytes() if old and old.get("blob") else b""
            raw = path.read_bytes() if path.is_file() else b""
            if b"\0" in previous[:8192] or b"\0" in raw[:8192] or (old and not old.get("blob")):
                return {"path": relative, "content": "", "binary": True, "old_bytes": len(previous), "new_bytes": len(raw)}
            before, after = previous.decode("utf-8", errors="replace"), raw.decode("utf-8", errors="replace")
            content = "".join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                                  fromfile="a/" + relative if old else "/dev/null",
                                                  tofile="b/" + relative if path.is_file() else "/dev/null", n=4))
            return {"path": relative, "content": content, "scope": "session", **counts(before, after)}
