"""What stands near: a folder of this computer, whether an address or a port answers, what a command says."""
from __future__ import annotations

from fnmatch import fnmatch
import os
from pathlib import Path
import re
import socket
import time

from .base import Context, Reading, Trouble
from .web import fetch, stands

FILES = 5000            # a folder with more needs a mask or a narrower place
WALKED = 100_000        # and one with so much in it, whatever the mask, is not gone through every minute
SETTLED = 3.0           # seconds a file must be left alone: a download is news when it is whole
HALF = re.compile(r"(?i)\.(crdownload|part|partial|tmp|download|opdownload|!ut)$|^~\$|^\.~lock|^\.ds_store$|^desktop\.ini$|^thumbs\.db$")
COMMAND_TIME = 60
ANSWER_TIME = 10


def folder(source, _address, context: Context) -> Reading:
    """The files of a folder, newest first. A file that was changed is a new entry: its time is a part of its id."""
    root = Path(source["folder"]).expanduser()
    if not root.is_dir():
        raise Trouble("noFolder", root)
    if context.closed(root):
        raise Trouble("closed", root)
    masks = [mask.strip().casefold() for mask in re.split(r"[;,]", source.get("mask") or "") if mask.strip()]
    found, writing, left, now, walked = [], False, [root], time.time(), 0
    while left and not context.stop.is_set():
        try:
            with os.scandir(left.pop()) as rows:
                for row in rows:
                    walked += 1
                    if row.is_dir(follow_symlinks=False):
                        if source.get("deep") and row.name != ".git":
                            left.append(row.path)
                        continue
                    if HALF.search(row.name) or masks and not any(fnmatch(row.name.casefold(), mask) for mask in masks):
                        continue
                    told = row.stat()
                    if 0 <= now - told.st_mtime < SETTLED:
                        writing = True
                        continue
                    found.append((told.st_mtime, row.path, row.name))
        except OSError as exc:
            if not found and not left:
                raise Trouble("noFolder", f"{root} ({exc.strerror})") from None
        if len(found) > FILES or walked > WALKED:
            raise Trouble("largeFolder", FILES if len(found) > FILES else WALKED)
    found.sort(reverse=True)
    items = [{"id": f"{path}\n{int(at)}", "title": name, "link": "", "text": path} for at, path, name in found if not context.closed(path)]
    return Reading(items=items, leaves=True, title=root.name, again=SETTLED + 2 if writing else 0)


def alive(source, address, context: Context) -> Reading:
    """Whether something answers: any answer of a site but its own failure (5xx), or an open port."""
    began = time.monotonic()
    took = lambda: f"{round((time.monotonic() - began) * 1000)} ms"  # noqa: E731
    if address.startswith(("http://", "https://")):
        try:
            answer = fetch(address, "*/*", source, context, remember=False)
        except Trouble as trouble:
            if trouble.code in {"refused", "missing"} or trouble.code == "slow" and trouble.detail == "429":
                return Reading(up=True, text=f"HTTP {trouble.detail} · {took()}")
            if trouble.code in {"server", "slow"}:
                return Reading(up=False, text=f"HTTP {trouble.detail}")
            if trouble.code == "away":
                return Reading(up=False, text=trouble.detail)
            raise
        return Reading(up=True, text=f"HTTP {answer['status']} · {took()}")
    host, _, port = address.rpartition(":")
    host = host.strip("[]")
    if not source.get("local") and stands(host) == "near":
        raise Trouble("local", address)
    try:
        with socket.create_connection((host, int(port)), timeout=ANSWER_TIME):
            return Reading(up=True, text=took())
    except OSError as exc:
        return Reading(up=False, text=type(exc).__name__)


def command(source, _address, context: Context) -> Reading:
    from ..watchers import number
    from ...answer_checks import run_command
    cwd = source.get("cwd") or str(Path.home())
    if not Path(cwd).is_dir():
        raise Trouble("noFolder", cwd)
    done = run_command(cwd, source["command"], COMMAND_TIME, context.stop)
    if not done["ok"]:
        raise Trouble("command", f"{done['code']}: {(done['output'].splitlines() or [''])[-1]}")
    return Reading(text=done["output"], number=number(done["output"]) if len(done["output"]) < 200 else None, title=source["command"][:60])
