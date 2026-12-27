"""Folders of the app's own, removed and moved whole. Windows does not delete a read-only file, and all that git keeps is
read-only (the copies before a command lie in a git of their own); nor does it rename a folder while a program holds a file in it."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat


def remove(folder) -> bool:
    """The folder with all that is in it. True when nothing of it is left: what a program holds open stays, and only that."""
    def once_more(function, path, _error):
        try:
            os.chmod(os.path.dirname(path), stat.S_IRWXU)  # elsewhere it is the folder that must allow it
            os.chmod(path, stat.S_IRWXU)
            function(path)
        except OSError:
            pass
    folder = Path(folder)
    if folder.exists():
        shutil.rmtree(folder, onerror=once_more)
    return not folder.exists()


def carry(source, target) -> None:
    """source becomes target. When it cannot be renamed it is copied, and the copy gets its name only once it is whole;
    what is held open of the old one stays behind."""
    source, target = Path(source), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(source, target)
        return
    except OSError:
        part = target.with_name(target.name + ".part")
    remove(part)
    try:
        shutil.copytree(source, part, symlinks=True)
        os.rename(part, target)
    except OSError:
        remove(part)
        raise
    remove(source)


def join(source, target) -> None:
    """What target lacks comes from source, and source goes."""
    source, target = Path(source), Path(target)
    for folder, _folders, files in os.walk(source):
        here = target / Path(folder).relative_to(source)
        here.mkdir(parents=True, exist_ok=True)
        for name in files:
            if not os.path.lexists(here / name):
                shutil.move(os.path.join(folder, name), here / name)
    remove(source)
