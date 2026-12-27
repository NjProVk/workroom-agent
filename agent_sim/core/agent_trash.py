"""Where the file tools put what they delete, so that it can be had back.

A little of it leaves the project: it goes into the session's own folder, which git, a build and an upload of the project never
see, and goes with the session. What is too much to copy stays on its disk, in the project's folder but out of git's sight, and
is cleared after a while. The place has the same name in both (the tools' descriptions tell the model of it)."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import re
import time
import uuid

from agent_sim.core import folders

PLACE = Path(".agent_sim") / "trash"
DAYS = 30
STAMP = re.compile(r"(\d{8}-\d{6})(?:-([0-9a-zA-Z]{8}))?-[0-9a-f]{6}")


def owner(session) -> str:
    """The session in the name of what it puts aside: the app clears after a chat (<chat>/core is the engine's part of its folder)."""
    session = Path(session)
    return re.sub(r"\W", "", (session.parent if session.name == "core" else session).name)[:8].rjust(8, "0")


def place(home, path, root, session) -> Path:
    """Where path (of the project folder root) is to lie; home is the session's folder or root itself."""
    trash = Path(home) / PLACE
    for one in {Path(home), Path(root)}:  # an older version put everything into the project, and nobody cleared it
        clear(one)
    hide(trash)
    inside = Path(path).relative_to(root) if Path(path).is_relative_to(root) else Path(path).name
    return trash / f"{time.strftime('%Y%m%d-%H%M%S')}-{owner(session)}-{uuid.uuid4().hex[:6]}" / inside


def is_in(path) -> bool:
    return was(Path(path).resolve()) is not None


def was(path) -> Path | None:
    """Where in its project that lay which lies at path now; None when it is in no trash."""
    parts = Path(path).parts
    at = next((at for at in range(len(parts) - 3) if tuple(part.casefold() for part in parts[at:at + 2]) == PLACE.parts), None)
    return Path(*parts[at + 3:]) if at is not None else None


def hide(trash) -> None:
    """A key that .gitignore names at its old place is not named here: `git add -A` would take it."""
    trash = Path(trash)
    trash.mkdir(parents=True, exist_ok=True)
    note = trash / ".gitignore"
    if not note.exists():
        note.write_bytes(b"*\n")


def clear(root, days=DAYS, of="") -> None:
    """What has lain in the project's trash for longer than days goes, and what the session called `of` has put there."""
    trash = Path(root) / PLACE
    if not trash.is_dir():
        return
    hide(trash)  # an older version did not
    now, left = datetime.now(), False
    for one in trash.iterdir():
        stamp = STAMP.fullmatch(one.name)
        if not stamp:
            left = left or one.name != ".gitignore"
            continue
        try:
            old = now - datetime.strptime(stamp[1], "%Y%m%d-%H%M%S") > timedelta(days=days)
        except ValueError:
            old = False
        left = not ((old or (of and stamp[2] == of)) and folders.remove(one)) or left
    if not left:
        folders.remove(trash)
        _drop_empty(trash.parent)


def taken(place) -> None:
    """What lay at place is back where it was: nothing is left of its folders here."""
    place = Path(place)
    trash = next((one for one in place.parents if one.parts[-2:] == PLACE.parts), None)
    if trash is None:
        return
    for one in place.parents:
        if one == trash or not _drop_empty(one):
            break
    if not [one for one in trash.iterdir() if one.name != ".gitignore"]:
        folders.remove(trash)
        _drop_empty(trash.parent)


def _drop_empty(folder: Path) -> bool:
    try:
        folder.rmdir()
        return True
    except OSError:  # something else is in it
        return False
