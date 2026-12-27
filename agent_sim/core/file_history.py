"""Bounded, session-local backups for file tools and safe user-requested rewind."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import shutil
from pathlib import Path
import threading
import uuid


# Called with (path, content before, content after) for every change the file tools make; None: there is no such file.
listeners: list = []


def changed(path: Path, before: bytes | None, after: bytes | None) -> None:
    for listener in list(listeners):
        try:
            listener(Path(path), before, after)
        except Exception as exc:  # the file is written: whoever only listens must not turn that into an error
            print(f"File listener: {exc}")


def _digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


@dataclass(frozen=True)
class FileSnapshot:
    path: Path
    backup: Path | None
    after_hash: str | None  # None: the file was deleted
    moved: Path | None = None  # deleted, and too much to copy: here it lies as it was
    folder: Path | None = None  # made for this file


class FileHistory:
    """Each entry undoes one actual change; new files are removed when rewound."""

    def __init__(self, directory: Path, max_snapshots: int = 100):
        self.directory = Path(directory)
        self.max_snapshots = max(1, int(max_snapshots))
        self.snapshots: list[FileSnapshot] = []
        self.missed = 0  # deletions no copy was kept of: for good by the user's word, or the disk was full
        self._lock = threading.RLock()

    def write(self, path: Path, data: bytes, *, expected: bytes | None = None) -> bool:
        path = Path(path).resolve()
        with self._lock:
            before = path.read_bytes() if path.exists() else None
            if expected is not None and before != expected:
                raise RuntimeError("File changed since it was read; read it again before editing.")
            if before == data:
                return False
            self.directory.mkdir(parents=True, exist_ok=True)
            backup = None
            if before is not None:
                backup = self.directory / (uuid.uuid4().hex + ".bak")
                backup.write_bytes(before)
            folder = next((one for one in reversed(path.parents) if not one.exists()), None)
            path.parent.mkdir(parents=True, exist_ok=True)
            # Written whole or not at all: a crash or a full disk mid-write leaves the old file.
            temporary = path.with_name(path.name + f".tmp-{uuid.uuid4().hex[:6]}")
            try:
                temporary.write_bytes(data)
                if before is not None:
                    shutil.copymode(path, temporary)  # a private file stays private, a program can be run as before
                os.replace(temporary, path)
            except BaseException:
                temporary.unlink(missing_ok=True)
                if backup is not None:
                    backup.unlink(missing_ok=True)
                raise
            self._keep(FileSnapshot(path, backup, _digest(data), folder=folder))
            self._save_index()
            changed(path, before, data)
            return True

    def _keep(self, snapshot: FileSnapshot) -> None:
        self.snapshots.append(snapshot)
        while len(self.snapshots) > self.max_snapshots:
            expired = self.snapshots.pop(0)
            if expired.backup is not None:
                expired.backup.unlink(missing_ok=True)

    def removed(self, contents: dict[Path, tuple[bytes, int]], *, for_good: bool = False) -> None:
        """What the file tools deleted, {file: (its content, its mode)}: undoing the turn brings it back. Of a file that was
        to go for good a copy is kept only when the agent itself had written all of it here."""
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            for path, (data, mode) in contents.items():
                path = Path(path).resolve()
                last = next((item for item in reversed(self.snapshots) if item.path == path), None)
                first = next((item for item in self.snapshots if item.path == path), None)
                if for_good and not (last and last.after_hash == _digest(data) and first.backup is None):
                    self.missed += 1
                    continue
                backup = self.directory / (uuid.uuid4().hex + ".bak")
                backup.write_bytes(data)
                backup.chmod(mode)
                self._keep(FileSnapshot(path, backup, None))
            self._save_index()

    def put_aside(self, path: Path, moved: Path) -> None:
        """A file tool deleted a folder of very many files, or a very large file: undoing the turn puts it back from where it lies."""
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            self._keep(FileSnapshot(Path(path), None, None, Path(moved)))
            self._save_index()

    def _save_index(self) -> None:
        payload = [{"path": str(item.path), "backup": str(item.backup) if item.backup else None,
                    "after_hash": item.after_hash, **({"moved": str(item.moved)} if item.moved else {})} for item in self.snapshots]
        (self.directory / "index.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def rewind(self, count: int = 1) -> str:
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            return "Error: rewind count must be a positive integer."
        with self._lock:
            if count > len(self.snapshots):
                return f"Error: only {len(self.snapshots)} file checkpoint(s) available."
            selected = list(reversed(self.snapshots[-count:]))
            from agent_sim.core import folders
            from agent_sim.core.permissions import resolve_file_path
            from agent_sim.core.taking_back import Changed, TakingBack, Unfinished
            taking = TakingBack()
            for item in selected:
                resolve_file_path(str(item.path), operation="write")
                held = taking.add(item.path, item.after_hash, item.backup, item.moved, item.folder)
                if held:
                    return "Error: " + {"changed": f"{item.path} changed outside file tools; rewind refused to overwrite it.",
                                        "gone": f"what was deleted as {item.path} is no longer kept.",
                                        "way": f"{item.path} is there again; putting back the deleted one would overwrite it."}[held]
            keep = self.directory / ("rewind-" + uuid.uuid4().hex[:6])
            try:
                taking.run(keep)
            except Unfinished as exc:
                if not exc.whole:
                    return f"Error: {exc}; the files as they were before /rewind are in {keep}"
                folders.remove(keep)
                return f"Error: {exc}; nothing was changed"
            except Changed as exc:
                folders.remove(keep)
                return f"Error: {exc}"
            folders.remove(keep)
            restored = []
            for item in selected:
                if item.backup is not None:
                    item.backup.unlink(missing_ok=True)
                self.snapshots.pop()
                restored.append(str(item.path))
            self._save_index()
        from agent_sim.tools.file_tools import clear_read_cache
        clear_read_cache()
        return f"Restored {count} file checkpoint(s):\n" + "\n".join(restored)


_histories: dict[str, FileHistory] = {}
_histories_lock = threading.RLock()


def get_file_history() -> FileHistory:
    from agent_sim.core.config import get_settings
    from agent_sim.core.tool_results import get_session_dir

    directory = get_session_dir() / "file-history"
    with _histories_lock:
        key = str(directory)
        if key not in _histories:
            _histories[key] = FileHistory(directory, getattr(get_settings(), "file_checkpoint_limit", 100))
        return _histories[key]


def write_with_checkpoint(path: Path, content: str, *, expected: bytes | None = None) -> bool:
    return write_bytes_with_checkpoint(path, content.encode("utf-8"), expected=expected)


def write_bytes_with_checkpoint(path: Path, data: bytes, *, expected: bytes | None = None) -> bool:
    """A write of the exact bytes (a file kept in its own encoding and line endings) with the same
    copy before it as any other: "revert this turn" and /rewind cover it too."""
    from agent_sim.core.config import get_settings

    if getattr(get_settings(), "file_checkpointing_enabled", True):
        return get_file_history().write(path, data, expected=expected)
    current = path.read_bytes() if path.exists() else None
    if expected is not None and current != expected:
        raise RuntimeError("File changed since it was read; read it again before editing.")
    if current == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    changed(path, current, data)
    return True


def removed(contents: dict[Path, tuple[bytes, int]] | None, *, for_good: bool = False) -> None:
    """Files were deleted by a file tool. None: too many of them to keep and gone for good, so the turn cannot be undone as a whole."""
    from agent_sim.core.config import get_settings

    if getattr(get_settings(), "file_checkpointing_enabled", True):
        try:
            if contents is None:
                get_file_history().missed += 1
            elif contents:
                get_file_history().removed(contents, for_good=for_good)
        except OSError as exc:  # they are deleted: a full disk must not turn that into an error
            get_file_history().missed += 1
            print(f"File history: {exc}")
    for path, (data, _mode) in (contents or {}).items():
        changed(path, data, None)


def put_aside(path: Path, moved: Path) -> None:
    """A file tool has moved path to moved, whole, instead of deleting it: there is too much of it to copy."""
    from agent_sim.core.config import get_settings

    if getattr(get_settings(), "file_checkpointing_enabled", True):
        try:
            get_file_history().put_aside(path, moved)
        except OSError as exc:
            get_file_history().missed += 1
            print(f"File history: {exc}")


def rewind(count: int = 1) -> str:
    """Undo the last count changes made by the file tools in this session."""
    return get_file_history().rewind(count)
