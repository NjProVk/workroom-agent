"""The app's own folders go and move whole, whatever is read-only in them or held open by another program."""
from __future__ import annotations

import os
from pathlib import Path
import stat

import pytest

from sim_gui.services import folders

held = pytest.mark.skipif(os.name != "nt", reason="only Windows holds back a file that is open")


def filled(folder: Path) -> Path:
    """As a chat's folder is: some files, and a git whose objects are read-only."""
    (folder / "core" / "shadow.git" / "objects" / "aa").mkdir(parents=True)
    (folder / "memory.json").write_text("{}", encoding="utf-8")
    for name in ("one", "two"):
        path = folder / "core" / "shadow.git" / "objects" / "aa" / name
        path.write_bytes(b"SHOP_API_KEY=" + name.encode())
        path.chmod(stat.S_IREAD)
    return folder


def files(folder: Path) -> set:
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


ALL = {"memory.json", "core/shadow.git/objects/aa/one", "core/shadow.git/objects/aa/two"}


def test_a_folder_goes_with_what_is_read_only_in_it(tmp_path):
    assert folders.remove(filled(tmp_path / "chat")) and not (tmp_path / "chat").exists()
    assert folders.remove(tmp_path / "chat")  # gone already


@held
def test_only_what_is_held_open_stays_and_goes_the_next_time(tmp_path):
    chat = filled(tmp_path / "chat")
    with open(chat / "memory.json", "rb"):
        assert folders.remove(chat) is False
        assert files(chat) == {"memory.json"}
    assert folders.remove(chat)


def test_a_folder_is_moved_whole(tmp_path):
    folders.carry(filled(tmp_path / "runtime" / "chat"), tmp_path / "trash" / "chat")
    assert files(tmp_path / "trash" / "chat") == ALL and not (tmp_path / "runtime" / "chat").exists()


@held
def test_a_folder_that_cannot_be_renamed_is_copied_whole(tmp_path):
    chat, target = filled(tmp_path / "runtime" / "chat"), tmp_path / "trash" / "chat"
    with open(chat / "memory.json", "rb"):
        folders.carry(chat, target)
        assert files(target) == ALL and files(chat) == {"memory.json"}
    assert {path.name for path in (tmp_path / "trash").iterdir()} == {"chat"}


def test_a_copy_that_broke_off_has_no_name_and_the_folder_stays(tmp_path, monkeypatch):
    chat, target = filled(tmp_path / "runtime" / "chat"), tmp_path / "trash" / "chat"
    monkeypatch.setattr(folders.os, "rename", lambda *_paths: (_ for _ in ()).throw(PermissionError("held")))
    real = folders.shutil.copytree

    def full(source, to, *inner, **named):
        real(source, to, *inner, **named)
        if not inner:  # not for a folder inside, which copytree copies by itself
            raise OSError(28, "No space left on device")
    monkeypatch.setattr(folders.shutil, "copytree", full)
    with pytest.raises(OSError):
        folders.carry(chat, target)
    assert files(chat) == ALL and not list((tmp_path / "trash").iterdir())


def test_two_halves_become_one(tmp_path):
    whole, scraps = filled(tmp_path / "trash" / "chat"), tmp_path / "runtime" / "chat"
    (scraps / "core").mkdir(parents=True)
    (scraps / "memory.json").write_text("{\"newer\": 1}", encoding="utf-8")
    folders.join(whole, scraps)
    assert files(scraps) == ALL and not whole.exists()
    assert (scraps / "memory.json").read_text(encoding="utf-8") == "{\"newer\": 1}"
