"""Files and folders removed and moved whole. Windows does not delete a read-only file, and all that git keeps is read-only
(the copies before a command lie in a git of their own); nor does it rename a folder while a program holds a file in it."""
from __future__ import annotations

import errno
import os
from pathlib import Path
import shutil
import stat


def remove(path) -> bool:
    """The file, or the folder with all that is in it. True when nothing of it is left: what a program holds open stays, and
    only that."""
    def once_more(function, inside, _error):
        try:
            os.chmod(os.path.dirname(inside), stat.S_IRWXU)  # elsewhere it is the folder that must allow it
            os.chmod(inside, stat.S_IRWXU)
            function(inside)
        except OSError:
            pass
    path = Path(path)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, onerror=once_more)
    elif os.path.lexists(path):
        try:
            os.unlink(path)
        except OSError:
            once_more(os.unlink, path, None)
    return not os.path.lexists(path)


def carry(source, target, copy=True) -> None:
    """source becomes target. When it cannot be renamed it is copied, and the copy gets its name only once it is whole;
    what is held open of the old one stays behind. copy=False: only when they lie on different disks, a folder in use is refused."""
    source, target = Path(source), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(source, target)
        return
    except OSError as refused:
        if not copy and refused.errno != errno.EXDEV:
            raise
    part = target.with_name(target.name + ".part")
    remove(part)
    try:
        if source.is_dir():
            shutil.copytree(source, part, symlinks=True)
        else:
            shutil.copy2(source, part)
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
