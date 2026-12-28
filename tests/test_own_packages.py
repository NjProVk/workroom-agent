"""A build with Python inside takes its packages from itself, whatever the user's own Python has (sim_gui/own_packages.py)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

from sim_gui import own_packages

ROOT = Path(__file__).resolve().parents[1]


def folders(tmp_path, *names):
    return [str(tmp_path / name) for name in names]


def test_what_is_the_users_goes_and_the_order_of_the_rest_stays(tmp_path):
    app, theirs, more, lib, users, added, own, plugin = folders(
        tmp_path, "app", "theirs", "more", "python/Lib", "roaming/site-packages", "editable/src", "python/Lib/site-packages", "python/Lib/site-packages/win32")
    home = str(tmp_path / "python")
    assert own_packages.kept([app, theirs, more, lib, users, added, own, plugin], [theirs, more], users, home) == [app, lib, own, plugin]
    # Without either, nothing changes; the folder a program starts in is written as "".
    assert own_packages.kept(["", lib, own], [], "", home) == ["", lib, own]
    # This Python's own library stays where somebody has named it in PYTHONPATH: it is there once only.
    assert own_packages.kept([app, lib, own], [lib], "", home) == [app, lib, own]
    assert own_packages.kept([app, lib, users, added], [], users, home) == [app, lib]


SHOWS = "import json, sys\nsys.path.insert(0, sys.argv[1])\nfrom sim_gui import own_packages\nown_packages.alone(sys.argv[2])\nprint(json.dumps(sys.path))"


def test_a_build_forgets_pythonpath_and_a_checkout_does_not(tmp_path):
    named = tmp_path / "their packages"
    named.mkdir()
    environment = {**os.environ, "PYTHONPATH": str(named)}
    for build in (False, True):
        if build:
            (tmp_path / "BUNDLE.json").write_text("{}", encoding="utf-8")
        done = subprocess.run([sys.executable, "-c", SHOWS, str(ROOT), str(tmp_path)], env=environment, capture_output=True, text=True, timeout=60, check=True)
        assert (str(named) in json.loads(done.stdout)) is not build


def test_it_needs_nothing_that_a_package_could_stand_for():
    """It runs before the path is clean, so whatever it imports might be somebody else's."""
    done = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); before = set(sys.modules); import sim_gui.own_packages; "
                           "print(sorted(set(sys.modules) - before))"], capture_output=True, text=True, timeout=60, check=True)
    assert done.stdout.strip() == "['sim_gui', 'sim_gui.own_packages']"
