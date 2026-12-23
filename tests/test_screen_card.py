"""The layer a piece of the screen is selected on and the card beside it: tests/screen_windows.py in a process whose
two screens are not there, each with a scale of its own."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCREENS = [{"name": "One", "x": 0, "y": 0, "width": 1920, "height": 1080, "logicalDpi": 120, "logicalBaseDpi": 96, "dpr": 1},
           {"name": "Two", "x": 1920, "y": -200, "width": 2560, "height": 1440, "logicalDpi": 144, "logicalBaseDpi": 96, "dpr": 1}]


def without_a_screen(folder: Path) -> dict:
    """The environment of a Qt that draws into memory on those two screens, with the system's fonts."""
    (folder / "screens.json").write_text(json.dumps({"synchronousWindowSystemEvents": True, "screens": SCREENS}), encoding="utf-8")
    fonts = {"QT_QPA_FONTDIR": os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")} if os.name == "nt" else {}
    return {**os.environ, **fonts, "QT_QPA_PLATFORM": "offscreen:configfile=screens.json", "PYTHONIOENCODING": "utf-8",
            "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "tests")])}


def test_the_layer_and_the_card_on_two_screens(tmp_path):
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "--tb=short", "--rootdir", str(ROOT),
                          "-c", str(ROOT / "pyproject.toml"), str(ROOT / "tests" / "screen_windows.py")],
                         cwd=tmp_path, env=without_a_screen(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert run.returncode == 0, run.stdout[-6000:] + run.stderr[-2000:]
