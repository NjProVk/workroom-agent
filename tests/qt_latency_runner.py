"""Measure what the user feels: real input event to changed pixels on the screen.

Frame counters inside the page stay at 60 while the window lags, so this sends native
mouse and wheel events and watches the pixels Qt receives.
    python tests/qt_latency_runner.py --output .test-artifacts/latency --backend software
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6 import __version__
from PySide6.QtCore import QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from sim_gui.app import Window, configure_renderer
from sim_gui.services.settings import Settings
from sim_gui.services.store import Store

TEXT = "Проверяю структуру проекта и последовательность вызовов инструментов агента. "


def seed(settings, output):
    store = Store(settings.directory)
    first = None
    for number in range(4):
        session = store.create(str(output), dict(settings.public()))
        session["title"] = f"Сессия {number}"
        rows = []
        for turn in range(25):
            rows.append({"id": f"u{number}-{turn}", "role": "user", "text": TEXT * 2, "attachments": []})
            rows.append({"id": f"a{number}-{turn}", "role": "assistant", "complete": True, "blocks": [
                {"type": "tool", "name": "read_file", "args": {"path": "src/app.py"}, "state": "done", "result": "результат\n" * 40},
                {"type": "content", "text": ("## Раздел\n\n" + TEXT * 6 + "\n\n```python\nprint('x')\n```\n\n- пункт\n- пункт\n\n") * 3}]})
        session["messages"] = rows
        session["stats"] = {"in_tok": 53000, "ctx_limit": 200000, "tps": 42.5}
        store.save(session)
        first = first or session["id"]
    store.close()
    return first


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--backend", choices=["software", "auto"], default="software")
    parser.add_argument("--size", default="1440x940", help="Window size in logical pixels, or max")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    configure_renderer(args.backend)
    app = QApplication([])
    settings = Settings(output / "data")
    settings.values.update(theme="dark", language="ru", default_project=str(output), model="m")
    identifier = seed(settings, output)
    window = Window(settings, persist_geometry=False)
    if args.size != "max":
        window.resize(*map(int, args.size.split("x")))
        window.move(30, 30)
    report = {"qt": __version__, "backend": args.backend, "dpr": None}

    def frame(region=None):
        # The widget, not the desktop: other windows may cover this one during the run.
        x, y, w, h = region or (0, 0, window.view.width(), window.view.height())
        image = window.view.grab(QRect(x, y, w, h)).toImage().convertToFormat(QImage.Format.Format_RGB32)
        return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine() // 4, 4).copy()

    def changed(before, region, started, done, limit=3.0):
        """Poll the screen without leaving the event loop, so the app keeps running."""
        def poll():
            if not np.array_equal(before, frame(region)):
                done((time.perf_counter() - started) * 1000)
            elif time.perf_counter() - started > limit:
                done(None)
            else:
                QTimer.singleShot(1, poll)
        poll()

    def stats(values):
        values = sorted(value for value in values if value is not None)
        return {"count": len(values), "median": round(values[len(values) // 2], 1) if values else None,
                "worst": round(values[-1], 1) if values else None}

    def target():
        return window.view.focusProxy() or window.view

    def click_series(key, selector, undo, count, then):
        results = []

        def locate(step):
            if step == count:
                report[key] = stats(results)
                then()
                return
            window.page.runJavaScript(
                f"(()=>{{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();return JSON.stringify([r.left+r.width/2,r.top+r.height/2])}})()",
                lambda point: press(step, json.loads(point)))

        def press(step, point):
            before = frame()
            started = time.perf_counter()
            QTest.mouseClick(target(), Qt.MouseButton.LeftButton, pos=QPoint(round(point[0]), round(point[1])))

            def finished(ms):
                results.append(ms)
                window.page.runJavaScript(undo)
                QTimer.singleShot(350, lambda: locate(step + 1))
            changed(before, None, started, finished)
        locate(0)

    def wheel_series(then):
        results = []
        region = (420, 200, 700, 500)

        def step(index):
            if index == 14:
                report["wheel_to_screen"] = stats(results)
                then()
                return
            before = frame(region)
            started = time.perf_counter()
            position = QPointF(760, 450)
            event = QWheelEvent(position, QPointF(target().mapToGlobal(position.toPoint())), QPoint(0, 0), QPoint(0, 120 if index % 2 else -120),
                                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
            QApplication.sendEvent(target(), event)

            def finished(ms):
                results.append(ms)
                QTimer.singleShot(220, lambda: step(index + 1))
            changed(before, region, started, finished)
        step(0)

    def begin(ok):
        report["dpr"] = window.devicePixelRatioF()
        report["size"] = f"{window.view.width()}x{window.view.height()}"
        QTimer.singleShot(1000, lambda: window.page.runJavaScript(
            f"document.querySelector('[data-action=session][data-id=\"{identifier}\"]').click()"))
        QTimer.singleShot(2500, run_settings)

    def run_settings():
        window.raise_()
        window.activateWindow()
        QTimer.singleShot(300, lambda: click_series(
            "click_settings", "[data-action=settings]", "document.querySelector('.modal-header [data-action=close-modal]')?.click()", 6, run_panel))

    def run_panel():
        click_series("click_panel", "[data-action=toggle-details]", "document.querySelector('[data-action=toggle-details]').click()", 6, run_menu)

    def run_menu():
        click_series("click_menu", "[data-action=permission-menu]", "document.body.click()", 6, run_wheel)

    def run_wheel():
        wheel_series(done)

    def done():
        print(json.dumps(report, ensure_ascii=False))
        window.close()
        app.quit()

    window.view.loadFinished.connect(begin)
    QTimer.singleShot(60000, lambda: (print("TIMEOUT", report), app.exit(3)))
    window.showMaximized() if args.size == "max" else window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
