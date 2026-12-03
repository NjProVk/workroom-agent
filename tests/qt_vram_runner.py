"""Report video memory per painted frame on a bare QWebEngineView. Run outside pytest.

GPU composition stays disabled while this fails. On PySide6 6.10.3 with D3D11 it loses one
frame-sized texture per frame and never releases it:
    python tests/qt_vram_runner.py --backend auto       -> about 12.7 MB per frame at 2160x1410
    python tests/qt_vram_runner.py --backend software   -> 0 MB
Use it to decide whether a newer Qt makes AGENT_SIM_GPU=1 safe to offer again.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6 import __version__
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtWebEngineWidgets import QWebEngineView
from sim_gui.app import configure_renderer

COUNTERS = r"""(Get-Counter '\GPU Process Memory(*)\Dedicated Usage').CounterSamples | ForEach-Object { $_.InstanceName + '=' + [long]$_.CookedValue }"""
PAGE = """<!doctype html><body style="margin:0;background:#0f1521;color:#eee;font:20px sans-serif"><div id=b></div><script>
window.frames_drawn=0;function step(){document.getElementById('b').textContent='frame '+(++window.frames_drawn);requestAnimationFrame(step)}
requestAnimationFrame(step)</script>"""


def video_memory() -> float:
    family = {process.pid for process in [psutil.Process(), *psutil.Process().children(recursive=True)]}
    samples = subprocess.run(["powershell", "-NoProfile", "-Command", COUNTERS], capture_output=True, text=True, timeout=40).stdout
    total = 0
    for line in samples.splitlines():
        match = re.match(r"pid_(\d+)_.*=(\d+)", line)
        if match and int(match[1]) in family:
            total += int(match[2])
    return total / 2**20


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["software", "auto"], default="software")
    parser.add_argument("--seconds", type=int, default=8)
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Video memory counters are only read on Windows")
    configure_renderer(args.backend)
    app = QApplication([])
    window = QMainWindow()
    view = QWebEngineView(window)
    window.setCentralWidget(view)
    window.resize(1440, 940)
    view.setHtml(PAGE)
    start = {}
    result = {"qt": __version__, "backend": args.backend}

    def begin():
        view.page().runJavaScript("window.frames_drawn", first)

    def first(frames):
        start.update(frames=frames or 0, memory=video_memory())
        QTimer.singleShot(args.seconds * 1000, lambda: view.page().runJavaScript("window.frames_drawn", last))

    def last(frames):
        drawn = (frames or 0) - start["frames"]
        grown = video_memory() - start["memory"]
        result.update(frames=drawn, grown_mb=round(grown, 1), mb_per_frame=round(grown / max(1, drawn), 3))
        print(json.dumps(result))
        app.exit(1 if result["mb_per_frame"] > .1 else 0)

    QTimer.singleShot(2500, begin)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
