"""Check idle checkbox animations and native paint delivery without a second input."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6 import __version__
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication
from sim_gui.app import Window, configure_renderer
from sim_gui.services.settings import Settings


class Paints(QObject):
    count = 0

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    configure_renderer()
    app = QApplication([])
    window = Window(Settings(args.output / 'data'), persist_geometry=False)
    paints = Paints()
    app.installEventFilter(paints)
    report = {'qt': __version__, 'toggles': []}
    initial_paints = 0
    exit_code = 1

    def js(code, callback=None):
        window.page.runJavaScript(code, callback or (lambda _value: None))

    def loaded(ok):
        if not ok:
            return finish('UI did not load')
        QTimer.singleShot(700, lambda: js("document.querySelector('[data-action=settings]').click()"))
        QTimer.singleShot(1300, lambda: js("document.querySelector('[data-action=settings-tab][data-tab=agent]').click()"))
        QTimer.singleShot(1800, toggle)

    def toggle():
        nonlocal initial_paints
        initial_paints = paints.count
        js("""(() => {
          const input=document.querySelector('[data-setting=use_think]');
          if(!input)throw new Error('Missing thinking checkbox');
          input.click();
          window.repaintStarted=performance.now();window.repaintFrames=0;
          const count=()=>{window.repaintFrames++;if(performance.now()-window.repaintStarted<220)requestAnimationFrame(count)};
          requestAnimationFrame(count);
        })()""")
        QTimer.singleShot(350, inspect)

    def inspect():
        # No QWidget.grab(), update(), repaint(), pointer move or second input.
        js("""JSON.stringify((()=>{
          const input=document.querySelector('[data-setting=use_think]');
          return {checked:input.checked,left:getComputedStyle(input,'::before').left,frames:window.repaintFrames,errors:window.uiErrors};
        })())""", received)

    def received(value):
        item = json.loads(value or '{}')
        item['nativePaints'] = paints.count - initial_paints
        report['toggles'].append(item)
        if item.get('left') != ('16px' if item.get('checked') else '2px') or item.get('frames', 0) < 2 or not item['nativePaints'] or item.get('errors'):
            return finish('Checkbox did not complete its idle repaint')
        if len(report['toggles']) < 6:
            QTimer.singleShot(100, toggle)
        else:
            finish()

    def finish(error=None):
        nonlocal exit_code
        report['error'] = error
        exit_code = int(error is not None)
        (args.output / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        window.close()
        app.quit()

    QTimer.singleShot(15000, lambda: finish('Test timed out'))
    window.view.loadFinished.connect(loaded)
    window.show()
    app.exec()
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
