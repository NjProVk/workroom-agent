"""Moving and deleting the files the app brought, one by one, and no others.

The folder for downloads is the user's to choose, and may hold anything: another program's models,
photos, notes. So nothing here takes a folder whole. Each file is named by a record made when it was
downloaded; a folder goes only when it is empty, and a file is never written over."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from .downloads import SPARE, Trouble, settle
from .hardware import free_space


def same(one, two) -> bool:
    return os.path.normcase(str(one)) == os.path.normcase(str(two))


def standing(path) -> Path:
    """The nearest folder above that is there already."""
    path = Path(path).absolute()
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def same_disk(one, two) -> bool:
    return standing(one).stat().st_dev == standing(two).stat().st_dev


def intact(path, size: int) -> bool:
    """Whether a recorded file is still the one the app put there: another of its name is the user's."""
    try:
        return os.lstat(path).st_size == size
    except OSError:
        return False


def prune(folder, stop) -> None:
    """The folder and the ones above it while they are empty, up to stop, which stays."""
    folder, stop = Path(folder), Path(stop)
    while stop in folder.parents:
        try:
            folder.rmdir()  # refuses one that holds anything
        except OSError:
            return
        folder = folder.parent


def drop(paths, stop) -> int:
    """These files deleted, and the folders left empty by it. The first one is the file a running program
    would hold: when it cannot go, nothing has gone yet. Returns the bytes freed."""
    freed = 0
    for path in map(Path, paths):
        try:
            size = os.lstat(path).st_size
            path.unlink()
        except FileNotFoundError:
            continue
        except PermissionError as error:
            raise Trouble("in_use", path.name) from error
        freed += size
        prune(path.parent, stop)
    return freed


def half_of(path: Path) -> Path:
    return path.with_name(path.name + ".moving")


def check(pairs) -> None:
    """Before a move of [(from, to)]: every name free there, and room for what is copied."""
    taken = next((new for _old, new in pairs if os.path.lexists(new)), None)
    if taken is not None:
        raise Trouble("taken", str(taken))
    size = sum(os.lstat(old).st_size for old, new in pairs if not same_disk(old, new))
    if size and (free := free_space(pairs[0][1])) < size + SPARE:
        raise Trouble("space", f"{pairs[0][1]}|{size + SPARE - free}")


def carry(pairs, stop) -> list[Path]:
    """The files at their new places, or, when one of them fails, all back at the old ones. To another disk
    they are copied: the ones to delete afterwards are returned, once the caller has kept the new names."""
    copied = []
    try:
        for old, new in pairs:
            new.parent.mkdir(parents=True, exist_ok=True)
            if same_disk(old, new):
                settle(old, new)
                continue
            shutil.copy2(old, half_of(new), follow_symlinks=False)
            if os.lstat(half_of(new)).st_size != os.lstat(old).st_size:
                raise OSError("the copy is not whole")
            settle(half_of(new), new)
            copied.append(old)
    except Exception as error:
        put_back(pairs, stop)
        raise error if isinstance(error, Trouble) else Trouble("write", str(error)) from error
    return copied


def put_back(pairs, stop) -> None:
    """A move given up, or cut off by the app's end: what had gone returns, the copies made are deleted.
    None of the new names was taken when it began (check()), so what bears one now came with it."""
    for old, new in pairs:
        try:
            half_of(new).unlink(missing_ok=True)
            if os.path.lexists(new):
                if not os.path.lexists(old):
                    old.parent.mkdir(parents=True, exist_ok=True)
                    settle(new, old)
                elif os.lstat(new).st_size == os.lstat(old).st_size:
                    new.unlink()
        except (OSError, Trouble):
            continue  # the others still return
        prune(new.parent, stop)
