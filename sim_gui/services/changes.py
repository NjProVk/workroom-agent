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
import threading

from .settings import atomic_json
from .workspace import SKIP, git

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
                names = [name for name in names if name and not any(part in SKIP for part in Path(name).parts)
                         and not any((self.project / name).resolve().is_relative_to(excluded) for excluded in self.excluded)]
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

    def capture(self, relative: str):
        path = (self.project / relative).resolve()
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
            paths, limited = self.paths()
            files = []
            for relative in sorted(set(paths) | set(self.index["files"])):
                path = (self.project / relative).resolve()
                if not path.is_relative_to(self.project):
                    continue
                old = self.index["files"].get(relative)
                exists = path.is_file()
                if not old and not exists:
                    continue
                try:
                    size = path.stat().st_size if exists else 0
                    if not force_hash and old and exists and size == old["bytes"] and path.stat().st_mtime_ns == old.get("mtime_ns"):
                        continue
                    if size > MAX_BYTES or (old and not old.get("blob")):
                        unchanged = old and exists and size == old["bytes"] and path.stat().st_mtime_ns == old.get("mtime_ns")
                        if not unchanged:
                            files.append({"path": relative, "status": "M" if old and exists else "D" if old else "A",
                                          "binary": True, "old_bytes": old["bytes"] if old else 0, "new_bytes": size,
                                          "limited": True, "added": 0, "removed": 0, "chars_added": 0, "chars_removed": 0})
                        continue
                    raw = path.read_bytes() if exists else b""
                    if old and exists and digest(raw) == old.get("hash"):
                        continue
                    previous = (self.root / old["blob"]).read_bytes() if old else b""
                    binary = b"\0" in raw[:8192] or (old and old["binary"])
                    metrics = {"added": 0, "removed": 0, "chars_added": 0, "chars_removed": 0}
                    if not binary:
                        metrics = counts(previous.decode("utf-8", errors="replace"), raw.decode("utf-8", errors="replace"))
                    files.append({"path": relative, "status": "M" if old and exists else "D" if old else "A",
                                  "binary": bool(binary), "old_bytes": len(previous), "new_bytes": len(raw), **metrics})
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
