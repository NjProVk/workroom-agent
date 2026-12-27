"""Files of the app's own that it reads once, at its start, and writes whole afterwards: the queue, the watchers, the actions.

One that cannot be read must not become an empty one: the first change would write over everything that was in it. A program
that holds it for a moment (an antivirus, a backup, a synchronised folder) is waited for; if it holds on, the file is read later
and nothing is written until then. A damaged one is put aside, and the copy from before the last change takes its place."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import shutil
import time

WAIT = 2.0
DAMAGED = (ValueError, KeyError, TypeError, AttributeError)


class Held(OSError):
    """What is in the file is whole, only not to be read now."""


def text(path, wait: float = WAIT) -> str:
    until = time.monotonic() + wait
    while True:
        try:
            return Path(path).read_text(encoding="utf-8")
        except FileNotFoundError:
            raise
        except OSError as exc:
            if time.monotonic() >= until:
                raise Held(exc.errno, exc.strerror, str(path)) from exc
            time.sleep(0.05)


def read(path, take, wait: float = WAIT):
    """(take(what is in the file), how it went): "read"; "new", there is none; "restored" from the copy before it; "lost", no copy
    is there either. take raises when it is not what it should be. Held: another program does not let go of it."""
    path = Path(path)
    try:
        return take(json.loads(text(path, wait))), "read"
    except FileNotFoundError:
        return None, "new"
    except DAMAGED:
        pass
    try:
        found, how = take(json.loads(text(path.with_name(path.name + ".bak"), wait))), "restored"
    except (OSError, *DAMAGED):
        found, how = None, "lost"
    aside = path.with_name(f"{path.stem}.damaged-{datetime.now():%Y-%m-%d-%H%M%S}{path.suffix}")
    try:
        path.replace(aside)
    except OSError:
        try:
            shutil.copyfile(path, aside)
        except OSError:
            pass
    return found, how
