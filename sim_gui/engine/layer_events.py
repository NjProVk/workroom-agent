"""Every change of a file as it happens, for the app's book of requests (sim_gui/layers.py): which file, what it was and
what it is now. The file tools tell of theirs at once (agent_sim/core/file_history.py), those of a console command are
told when it ends (command_snapshots.py).

What puts whole states of files back (git, /rewind) is nobody's new work: the app is only told where to look.
"""
from __future__ import annotations

import base64
from pathlib import Path
import re
import zlib

LARGEST, MANY = 5_000_000, 300  # bytes of a file, files a command may change: beyond that only names are told
GIT = re.compile(r"""(?<![\w.-])git(?:\.exe)?["']?(?:\s+(?:-[Cc]\s+(?:"[^"]*"|'[^']*'|\S+)|--?[\w-]+(?:=\S+)?))*\s+"""
                 r"(?:checkout|switch|stash|reset|restore|pull|merge|rebase|cherry-pick|revert|bisect|clean|am)\b")


def packed(data):
    return None if data is None else base64.b64encode(zlib.compress(data, 1)).decode("ascii")


def unpacked(text):
    return None if text is None else zlib.decompress(base64.b64decode(text))


class LayerEvents:
    def __init__(self, emit, project, runtime):
        self.emit, self.project, self.runtime = emit, Path(project).resolve(), Path(runtime).resolve()

    def tell(self, **payload):
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        self.emit("layer_write", {**payload, "agent": str((CURRENT_SUBAGENT.get() or {}).get("id") or "")})

    def ours(self, path):
        """The app's own files (plans, notes, copies) and what was thrown away."""
        data = self.runtime.parent.parent
        return path.is_relative_to(self.runtime) or (path.is_relative_to(data) and not path.is_relative_to(self.project)) or ".agent_sim" in path.parts

    def wrote(self, path, before, after, **more):
        path = Path(path)
        if before == after or self.ours(path):
            return
        if max(len(before or b""), len(after or b"")) > LARGEST:
            self.tell(skipped=[str(path)])
        else:
            self.tell(path=str(path), before=packed(before), after=packed(after), **more)

    def command(self, line, rows):
        """rows: (path, its content before the command, after it) of each file it changed."""
        rows = [row for row in rows if not self.ours(row[0])]
        if not rows:
            return
        if GIT.search(line):
            self.tell(look=[str(path) for path, _before, _after in rows])
        elif len(rows) > MANY or sum(len(before or b"") + len(after or b"") for _path, before, after in rows) > 4 * LARGEST:
            self.tell(skipped=[str(path) for path, _before, _after in rows][:MANY], count=len(rows))
        else:
            gone = {}
            for path, before, after in rows:
                if after is None and before:
                    gone.setdefault(before, []).append(path)
            made = [after for _path, before, after in rows if before is None]
            moved = {data: paths[0] for data, paths in gone.items() if len(paths) == 1 and made.count(data) == 1}
            for path, before, after in rows:
                if before is None and after in moved:
                    self.wrote(path, None, after, old=str(moved[after]), command=True)
                elif not (after is None and moved.get(before) == path):
                    self.wrote(path, before, after, command=True)
