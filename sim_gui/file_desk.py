"""What the page shows of files: the files of a project, and what a chat, a turn or Git has changed in one. A picture, a sound, a
clip or an array is shown as what it is (services/file_look.py), and the version before it beside it."""
from __future__ import annotations

from pathlib import Path

from agent_sim.core.text_files import decode, is_binary
from .services import turns, workspace
from .services.changes import ChangeTracker
from .services.file_look import look

TABLES = (".csv", ".tsv")
FIRST = 20_000  # bytes read for the names of a table's columns


class FileDesk:
    def __init__(self, bridge):
        self.tickets, self.locks = bridge.media_tickets, bridge.lock_desk

    def read(self, project, relative) -> dict:
        """A file of the project, whatever it is: its text, or what it is shown as. Of a long text its beginning."""
        path = workspace.inside(project, relative)
        if not path.is_file():  # a pipe or a device: to read one is to wait for whoever writes into it
            return {"path": relative, "content": "", "size": 0, "binary": True}
        size = path.stat().st_size
        file, seen = {"path": relative, "content": "", "size": size}, look(self.tickets, path, path)
        if seen is not None:
            file["now"] = seen
            if path.suffix.lower() != ".svg":
                return file
        with path.open("rb") as source:
            raw = source.read(workspace.MAX_FILE)
        if is_binary(raw):
            return {**file, "binary": True}
        if size > len(raw):
            return {**file, "content": workspace.beginning(decode(raw)), "cut": True}
        return {**file, "content": decode(raw)}

    def find(self, project, words) -> dict:
        found = workspace.find_files(project, words)
        self.locks.mark_files(project, found["files"])
        return found

    def of_chat(self, session, runtime, relative) -> dict:
        """What a chat has changed in a file since it began."""
        tracker = ChangeTracker(session["project"], runtime)
        change = tracker.diff(relative)
        return self.shown(session, change, Path(session["project"]) / relative, *tracker.sides(relative))

    def of_turn(self, session, write) -> dict:
        """What one turn did to a file: its copy from before the turn, and the file now."""
        path, before = Path(write["path"]), Path(write.get("backup") or "")
        return self.shown(session, turns.diff(write), path, before if write.get("backup") and before.is_file() else None, path if path.is_file() else None)

    def of_git(self, project, relative) -> dict:
        """What is not in Git's last commit yet."""
        change = workspace.diff_file(project, relative)
        path = Path(project) / relative
        was = workspace.git_before(project, relative) if self.not_text(change, path) or self.a_table(change, path) else None
        return self.shown(None, change, path, was, path if path.is_file() else None)

    @staticmethod
    def not_text(change, path) -> bool:
        return bool(change.get("binary") or change.get("large") or path.suffix.lower() == ".svg")

    @staticmethod
    def a_table(change, path) -> bool:
        return bool(change.get("content")) and path.suffix.lower() in TABLES

    def shown(self, session, change, path, was, now) -> dict:
        """A change with what is to be seen of the file before it and after it; was and now: a path, bytes, or None."""
        if session is not None and self.locks.closed_file(session, path):
            return self.locks.only_added(session, change) if change.get("content") else {**change, "closed": True}
        if self.not_text(change, path):
            for side, source in (("was", was), ("now", now)):
                if source is not None and (seen := look(self.tickets, source, path)) is not None:
                    change[side] = seen
        elif self.a_table(change, path) and (source := now or was) is not None:
            change["head"] = first_record(source)
        return change


def first_record(source) -> str:
    """The first record of a table, which names its columns: the lines a change shows are most often others."""
    if isinstance(source, bytes):
        raw = source[:FIRST]
    else:
        with source.open("rb") as file:
            raw = file.read(FIRST)
    lines, taken = decode(raw).splitlines(), []
    for line in lines:
        taken.append(line)
        if "\n".join(taken).count('"') % 2 == 0:  # a name in quotes may go on in the next line
            return "\n".join(taken)
    return lines[0] if lines else ""
