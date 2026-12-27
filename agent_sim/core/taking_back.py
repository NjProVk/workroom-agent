"""Changes of files taken back one after another, the newest first: all of them or none (the console's /rewind, and the app's
"revert this turn").

First every change is looked through without touching anything: a file must be as that change left it, or somebody else's work
would be overwritten. A folder that was moved aside whole (too much to copy) comes back whole, and what was changed in it
before is then looked for where it lies now."""
from __future__ import annotations

from dataclasses import dataclass
import errno
import hashlib
import os
from pathlib import Path
import shutil
import uuid

from agent_sim.core import agent_trash, folders


LINK = b"\0link\0"  # before the text of a symbolic link, where the content of a file is kept


def digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def content(path: Path) -> bytes | None:
    """What is at path; None: no file. Of a link where it leads, never what is there: a link put back must not be written through."""
    if path.is_symlink():
        return LINK + os.fsencode(os.readlink(path))
    return path.read_bytes() if path.is_file() else None


@dataclass(frozen=True)
class Step:
    path: Path
    copy: Path | None  # what the file goes back to; None: it was not there
    moved: Path | None  # what was deleted there lies here
    was: Path | None  # what the file is before this step: a copy, or the file itself where it lies now (fresh); None: nothing
    fresh: bool
    after: str | None
    folder: Path | None = None  # made for this file: it goes as well once it is empty


class Changed(ValueError):
    def __init__(self, path: Path):
        super().__init__(f"{path} was changed after the agent wrote it; reverting would overwrite that")
        self.path = path


class Unfinished(OSError):
    """A step failed. whole: everything done before it is as it was again."""

    def __init__(self, exc: OSError, whole: bool):
        super().__init__(exc.errno, exc.strerror or str(exc), exc.filename)
        self.whole = whole


class TakingBack:
    def __init__(self):
        self.steps: list[Step] = []
        self.now: dict[Path, Path | None] = {}  # by the last step so far: {file: the copy it is by then, None: gone}
        self.back: list[tuple[Path, Path]] = []  # what comes back whole, and where it lies now

    def lies(self, path: Path) -> Path:
        """Where the disk has now what will be at path by then."""
        return next((moved / path.relative_to(folder) for folder, moved in reversed(self.back) if path.is_relative_to(folder)), path)

    def add(self, path, after, copy=None, moved=None, folder=None) -> str:
        """The next older change of path. after: the digest of what it left there. What stands against it, or "":
        "changed" since, "gone": what was moved aside is no longer there, "way": something else is in its place."""
        path = Path(path)
        if moved is not None:
            if not Path(moved).exists():
                return "gone"
            here = self.lies(path)
            found = [here] if here.is_file() else [one for one in here.rglob("*") if not one.is_dir()] if here.is_dir() else []
            there = {path / one.relative_to(here) for one in found if (path / one.relative_to(here)) not in self.now}
            if there or any(source is not None and one.is_relative_to(path) for one, source in self.now.items()):
                return "way"
            self.now = {one: source for one, source in self.now.items() if not one.is_relative_to(path)}
            self.back.append((path, Path(moved)))
            self.steps.append(Step(path, None, Path(moved), None, False, None))
            return ""
        fresh = path not in self.now
        source = self.lies(path) if fresh else self.now[path]
        now = content(source) if source is not None else None
        if digest(now) != after:
            return "changed"
        self.steps.append(Step(path, copy and Path(copy), None, source if now is not None else None, fresh, after, folder and Path(folder)))
        self.now[path] = copy and Path(copy)
        return ""

    def run(self, keep: Path) -> bool:
        """Do it. The files as they are now are copied into keep before anything is touched (True: there were any)."""
        kept: dict[Path, Path] = {}
        for step in self.steps:
            if step.fresh and step.was is not None:
                keep.mkdir(parents=True, exist_ok=True)
                kept[step.was], now = keep / (uuid.uuid4().hex + ".bak"), content(step.was)
                if digest(now) != step.after:  # by another chat, since it was looked through
                    raise Changed(step.path)
                kept[step.was].write_bytes(now)
                if not step.was.is_symlink():
                    shutil.copymode(step.was, kept[step.was])
        begun = []
        try:
            for step in self.steps:
                begun.append(step)
                if step.moved is not None:
                    self._bring(step.path, step.moved)
                else:
                    self._put(step.path, step.copy)
        except OSError as exc:
            whole = True
            for step in reversed(begun):
                try:
                    if step.moved is None:
                        was = kept[step.was] if step.fresh and step.was is not None else step.was
                        if self._same(step.path, was):
                            continue
                        self._put(step.path, was)
                    elif step.path.exists() and not step.moved.exists():
                        folders.carry(step.path, step.moved, copy=False)
                except OSError:
                    whole = False
            raise Unfinished(exc, whole) from exc
        for made in sorted({step.folder for step in self.steps if step.folder is not None}, reverse=True):
            for folder, _folders, _files in os.walk(made, topdown=False):
                try:
                    os.rmdir(folder)
                except OSError:  # something of somebody else's is in it
                    pass
        return bool(kept)

    @staticmethod
    def _same(path: Path, copy: Path | None) -> bool:
        return content(path) == (copy.read_bytes() if copy is not None else None)

    @staticmethod
    def _put(path: Path, copy: Path | None) -> None:
        if copy is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        data = copy.read_bytes()
        if data.startswith(LINK) or path.is_symlink():
            path.unlink(missing_ok=True)
        if data.startswith(LINK):
            os.symlink(os.fsdecode(data[len(LINK):]), path)
            return
        absent = not path.exists()
        path.write_bytes(data)
        if absent:  # it was deleted: a private file comes back private
            shutil.copymode(copy, path)

    @staticmethod
    def _bring(path: Path, moved: Path) -> None:
        if path.is_dir():
            for folder, _folders, _files in os.walk(path, topdown=False):
                os.rmdir(folder)  # empty by now; a file somebody made there this moment stops it
        elif os.path.lexists(path):
            raise FileExistsError(errno.EEXIST, "it is there again", str(path))
        folders.carry(moved, path, copy=False)
        agent_trash.taken(moved)
