"""A project's folder is known again under another name, and another folder is not taken for it (services/places.py)."""
from __future__ import annotations

import os
from pathlib import Path

from sim_gui.services import places
from sim_gui.services.places import Places


def folder(path, *names):
    path.mkdir(parents=True)
    for name in names:
        (path / name).write_text("x", encoding="utf-8")
    return path


def test_a_renamed_folder_is_found_beside_its_old_place_and_under_a_renamed_one_above(tmp_path):
    shop = folder(tmp_path / "work" / "shop", "a.py", "b.py", "c.py")
    folder(tmp_path / "work" / "blog", "a.py", "b.py", "c.py")
    known = Places(tmp_path)
    known.see([shop, tmp_path / "nowhere", "", "\\\\server\\share"])
    assert len(known.rows) == 1 and known.now(shop) == "" and known.before(shop) == known.inside(tmp_path) == known.before("") == known.inside("") == []
    known = Places(tmp_path)  # after a start
    two = shop.rename(tmp_path / "work" / "shop-2")
    (two / "c.py").unlink()  # and worked in since
    assert known.now(shop) == str(two) and known.before(tmp_path / "work" / "blog") == [] and known.inside(tmp_path / "work" / "blog") == []
    assert known.before(two) == known.before(two / "deep") == known.inside(tmp_path / "work") == [(str(shop), str(two))]
    assert not known.is_closed(shop, two)
    known.closed(shop, two)
    assert known.is_closed(shop, two) and Places(tmp_path).is_closed(shop, two) and not known.is_closed(shop, tmp_path)
    three = (tmp_path / "work").rename(tmp_path / "projects") / "shop-2"
    three.rename(three.with_name("shop"))
    assert known.now(shop) == str(tmp_path / "projects" / "shop")
    known.forget(shop)
    assert known.now(shop) == "" and Places(tmp_path).rows == {}


def test_a_number_given_again_to_another_folder_is_no_rename(tmp_path, monkeypatch):
    """Some disks do so at once: a deleted project and a new one beside it."""
    shop, known = folder(tmp_path / "shop", "a.py", "b.py", "c.py"), Places(tmp_path / "data")
    known.see([shop])
    number = os.stat(shop).st_ino
    for path in shop.iterdir():
        path.unlink()
    shop.rmdir()
    blog = folder(tmp_path / "blog", "a.py", "index.html", "style.css")
    real = places.look
    monkeypatch.setattr(places, "look", lambda path: {**now, "number": str(number)} if (now := real(path)) and Path(path) == blog else now)
    assert known.now(shop) == "" and known.before(blog) == []
    empty = folder(tmp_path / "empty")
    known.see([empty])
    empty.rename(tmp_path / "empty-2")
    assert known.now(empty) == ""  # nothing in it to know it by


def test_another_folder_in_the_place_is_told_apart(tmp_path):
    shop, known = folder(tmp_path / "shop", "a.py", "b.py"), Places(tmp_path / "data")
    known.see([shop])
    two = shop.rename(tmp_path / "shop-2")
    folder(shop, "a.py", "b.py")  # cloned anew
    known.see([shop], again=False)
    assert known.now(shop) == str(two) and known.before(two) == [(str(shop), str(two))]
    known.see([shop])  # the user goes on here
    assert known.now(shop) == "" and known.before(two) == []


def test_what_cannot_be_read_is_as_if_nothing_was_known(tmp_path):
    (tmp_path / "places.json").write_text('{"a": 1}', encoding="utf-8")
    assert Places(tmp_path).rows == {}
