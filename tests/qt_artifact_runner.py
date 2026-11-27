"""Catch rendering artifacts in the real window. Run outside pytest, with the window visible.

Fast clicks run through chats, panels, menus and the settings dialog while real screen pixels
are sampled for white runs, which no element of the dark theme draws. After each round the
screen must match itself after a forced full repaint; any difference is a stale pixel.
    python tests/qt_artifact_runner.py --output .test-artifacts/artifacts
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from sim_gui.app import Window, configure_renderer
from sim_gui.services.settings import Settings
from sim_gui.services.store import Store

RAPID = r"""(() => {
  const q = selector => document.querySelector(selector);
  document.getElementById('toasts').style.display = 'none';
  window.rapidDone = false;
  let n = 0;
  const rows = () => [...document.querySelectorAll('[data-action=session]')];
  const operations = [
    () => { const all = rows(); all[n % all.length]?.click(); },
    () => q('[data-action=toggle-details]').click(),
    () => q('[data-action=permission-menu]').click(),
    () => document.body.click(),
    () => { const tabs = document.querySelectorAll('[data-action=details-tab]'); tabs[n % tabs.length]?.click(); },
    () => q('[data-action=model-menu]').click(),
    () => document.body.click(),
    () => { const scroll = q('#conversation-scroll'); scroll.scrollTop = (n * 397) % Math.max(1, scroll.scrollHeight); },
    () => q('[data-action=settings]').click(),
    () => q('[data-action=settings-tab][data-tab=appearance]')?.click(),
    () => q('.inline-select-trigger')?.click(),
    () => document.body.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})),
    () => q('.modal-header [data-action=close-modal]')?.click(),
    () => document.querySelectorAll('.tool-sequence').forEach((node, index) => { if ((index + n) % 3 === 0) node.open = !node.open; }),
  ];
  const timer = setInterval(() => {
    try { operations[n % operations.length](); } catch (error) { window.uiErrors.push(String(error)); }
    if (++n > 170) {
      clearInterval(timer);
      q('.modal-header [data-action=close-modal]')?.click();
      document.body.click();
      document.activeElement?.blur();
      window.rapidDone = true;
    }
  }, 22);
})()"""


def seed(settings, output):
    store = Store(settings.directory)
    for number in range(6):
        session = store.create(str(output), dict(settings.public()))
        session["title"] = f"Сессия {number}"
        rows = []
        for turn in range(14):
            rows.append({"id": f"u{number}-{turn}", "role": "user", "text": "Вопрос пользователя " * 8, "attachments": []})
            rows.append({"id": f"a{number}-{turn}", "role": "assistant", "complete": True, "blocks": [
                {"type": "thinking", "text": "Размышление " * 30},
                {"type": "tool", "name": "read_file", "args": {"path": "src/app.py"}, "state": "done", "result": "результат\n" * 40},
                {"type": "content", "text": "## Заголовок\n\nТекст **ответа** с `кодом`.\n\n```python\nprint('x')\n```\n\n" + "Абзац текста. " * 40}]})
        session["messages"] = rows
        session["stats"] = {"in_tok": 53000, "ctx_limit": 200000, "tps": 42.5}
        store.save(session)
    store.close()


def pixels(pixmap):
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGB32)
    buffer = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine() // 4, 4)
    return buffer[:, :image.width(), :3].copy(), image


def longest_white_run(frame):
    white = frame.min(axis=2) >= 235
    best = 0
    for row in np.where(white.sum(axis=1) > 60)[0][:400]:
        edges = np.diff(np.concatenate(([0], white[row].astype(np.int8), [0])))
        starts, ends = np.where(edges == 1)[0], np.where(edges == -1)[0]
        if len(starts):
            best = max(best, int((ends - starts).max()))
    return best


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    configure_renderer("software")
    app = QApplication([])
    settings = Settings(output / "data")
    settings.values.update(theme="dark", language="ru", default_project=str(output), model="m")
    seed(settings, output)
    window = Window(settings, persist_geometry=False)
    window.resize(1300, 860)
    window.move(40, 40)
    report = {"rounds": [], "frames": 0, "white_frames": 0, "longest_white_run": 0}

    def screen():
        corner = window.view.mapToGlobal(window.view.rect().topLeft())
        return window.screen().grabWindow(0, corner.x(), corner.y(), window.view.width(), window.view.height())

    def scan():
        frame, image = pixels(screen())
        run = longest_white_run(frame)
        report["frames"] += 1
        report["longest_white_run"] = max(report["longest_white_run"], run)
        if run > 60:
            report["white_frames"] += 1
            image.save(str(output / f"white-{report['white_frames']}.png"))

    scanner = QTimer(window)
    scanner.setInterval(30)
    scanner.timeout.connect(scan)

    def run_round(index):
        window.raise_()
        window.activateWindow()
        window.page.runJavaScript(RAPID)
        scanner.start()

        def poll():
            window.page.runJavaScript("window.rapidDone", lambda done: QTimer.singleShot(900, settled) if done else QTimer.singleShot(150, poll))

        def settled():
            scanner.stop()
            before, image = pixels(screen())
            window.resize(window.width() + 3, window.height())
            QTimer.singleShot(500, lambda: (window.resize(window.width() - 3, window.height()), QTimer.singleShot(1100, compare)))

            def compare():
                after, repainted = pixels(screen())
                height, width = min(before.shape[0], after.shape[0]), min(before.shape[1], after.shape[1])
                stale = np.abs(before[:height, :width].astype(int) - after[:height, :width].astype(int)).sum(axis=2) > 24
                report["rounds"].append({"round": index, "stale_pixels": int(stale.sum())})
                if stale.any():
                    image.save(str(output / f"round{index}-before.png"))
                    repainted.save(str(output / f"round{index}-after.png"))
                if index + 1 < args.rounds:
                    QTimer.singleShot(200, lambda: run_round(index + 1))
                else:
                    finish()
        QTimer.singleShot(1000, poll)

    def finish():
        window.page.runJavaScript("JSON.stringify(window.uiErrors||[])", finished)

    def finished(errors):
        report["errors"] = json.loads(errors or "[]")
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
        failed = report["errors"] or report["white_frames"] or any(row["stale_pixels"] for row in report["rounds"])
        window.close()
        app.exit(1 if failed else 0)

    window.view.loadFinished.connect(lambda ok: QTimer.singleShot(1200, lambda: run_round(0)))
    QTimer.singleShot(90000, lambda: (print("Timed out", report), app.exit(3)))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
