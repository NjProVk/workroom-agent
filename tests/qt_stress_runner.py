"""Native Qt streaming paint regression. Run separately from headless UI tests."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from sim_gui.app import Window, configure_renderer
from sim_gui.services.settings import Settings
from sim_gui.services.store import Store


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--backend",choices=["software","auto"],default="software")
    parser.add_argument("--language",choices=["ru","en"],default="ru")
    args=parser.parse_args()
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=True)
    configure_renderer(args.backend)
    app=QApplication([])
    settings=Settings(output/"data")
    settings.values.update(theme="dark", language=args.language, model="local-test", default_project=str(output))
    store=Store(settings.directory)
    session=store.create(str(output),dict(settings.public()))
    session["title"]="Проверка потокового интерфейса"
    session["messages"]=[{"id":"stress-user","role":"user","text":"Проверь интерфейс и исправь ошибки.","attachments":[]},
        {"id":"stress-assistant","role":"assistant","complete":False,"blocks":[
            {"type":"thinking","text":"Проверяю структуру и последовательность вызовов."},
            {"type":"tool","name":"read_file","args":{"path":"src/app.py"},"state":"done","result":"Контекст инструмента\n"*3000},
            {"type":"tool","name":"edit_file","args":{"path":"src/app.py"},"state":"done","result":"Файл обновлён."},
            {"type":"content","text":"Устранил повторное создание блоков.\n\n"}]}]
    store.save(session);store.close()
    window=Window(settings,persist_geometry=False);window.resize(1440,940)
    timer=QTimer(window);timer.setInterval(40)
    state={"step":0}

    def begin(ok):
        if not ok:raise RuntimeError("UI load failed")
        QTimer.singleShot(600,select)
    def select():
        window.page.runJavaScript(f"document.querySelector('[data-action=session][data-id=\"{session['id']}\"]').click()")
        QTimer.singleShot(300,instrument)
    def instrument():
        # Rows of a group are built on its first open, in the toggle event.
        window.page.runJavaScript("document.querySelector('.tool-sequence').open=true")
        QTimer.singleShot(150,instrument_open)
    def instrument_open():
        window.page.runJavaScript("""document.querySelector('.tool-block').open=true;window.nativeArticle=document.querySelector('.message.assistant');window.nativeSequence=document.querySelector('.tool-sequence');window.nativeTool=document.querySelector('.tool-block');""")
        window.bridge.sessions[session["id"]]["status"]="running"
        window.page.runJavaScript("""(() => {
            window.nativeFrameTimes = [];
            let previous = performance.now();
            const sample = time => {
                if (window.nativeStopFrames) return;
                if (time > previous) window.nativeFrameTimes.push(time - previous);
                previous = time;
                requestAnimationFrame(sample);
            };
            requestAnimationFrame(sample);
        })()""")
        timer.start()
    def receive(kind,payload):window.bridge.receive(session["id"],{"type":kind,"payload":payload})
    def tick():
        state["step"]+=1;step=state["step"]
        receive("content","Потоковый текст. ")
        if step==20:
            receive("subagent_status",{"id":"stress-worker","name":"Проверка тестов","agent":"verification","task":"Проверить исправления интерфейса.","status":"running"})
        if 20<=step<=170:
            receive("subagent_event",{"id":"stress-worker","event":{"type":"content","payload":"Проверяю тесты. "}})
        if step==50:
            receive("file_changes",{"scope":"session","count":2,"added":94,"removed":16,"chars_added":2110,"chars_removed":387,
                "files":[{"path":"src/app.py","status":"M","added":70,"removed":16,"chars_added":1780,"chars_removed":387,"old_bytes":4000,"new_bytes":5393},
                         {"path":"tests/test_ui.py","status":"A","added":24,"removed":0,"chars_added":330,"chars_removed":0,"old_bytes":0,"new_bytes":330}]})
        if step==100:
            receive("tool_call",{"name":"run_command","args":{"cmd_command":"pytest -q"}})
            receive("tool_result",{"name":"run_command","content":"34 tests passed\n"})
            receive("thinking","Проверка закончена.")
        if step in {40,80,120,160,200}:
            window.view.grab().save(str(output/f"frame-{step}.png"))
        if step==200:
            timer.stop();receive("subagent_status",{"id":"stress-worker","status":"completed"});receive("turn_finished",None)
            QTimer.singleShot(300,finish)
    def finish():
        window.view.grab().save(str(output/"native-stream.png"))
        window.page.runJavaScript("JSON.stringify({ready:!!window.agentSimReady,errors:window.uiErrors||[],sameArticle:window.nativeArticle===document.querySelector('.message.assistant'),sameSequence:window.nativeSequence===document.querySelector('.tool-sequence'),sequenceOpen:window.nativeSequence.open,sameTool:window.nativeTool===document.querySelector('.tool-block'),toolOpen:window.nativeTool.open,sequences:document.querySelectorAll('#messages .tool-sequence').length,agentVisible:!!document.querySelector('#agent-tabs .agent-tab'),summaryVisible:!document.querySelector('#change-card').classList.contains('hidden')})",save)
    def save(value):
        report=json.loads(value)
        report.update(updates=200, backend=args.backend, language=args.language)
        window.page.runJavaScript("""(() => {
            window.nativeStopFrames = true;
            const frames = window.nativeFrameTimes.sort((a,b)=>a-b);
            document.querySelector('[data-action=settings]').click();
            return JSON.stringify({count:frames.length, median:frames[Math.floor(frames.length/2)],
                p95:frames[Math.floor(frames.length*.95)]});
        })()""", lambda value: begin_menu(report, value))
    def begin_menu(report, value):
        report["frame_ms"] = json.loads(value)
        QTimer.singleShot(350, lambda: exercise_menu(report, 0))
    def exercise_menu(report, step):
        if step == 30:
            window.page.runJavaScript("""JSON.stringify({
                options:document.querySelectorAll('.inline-select-menu [role=option]').length,
                popupCount:document.querySelectorAll('.inline-select-menu').length,
                errors:window.uiErrors
            })""", lambda value: verify_context_menu(report, value))
            return
        window.page.runJavaScript("""(() => {
            const trigger=document.querySelector('#setting-mode + .inline-select-trigger');
            if (!trigger) throw new Error('Missing rendered mode selector');
            if (trigger.getAttribute('aria-expanded') === 'true') trigger.click();
            trigger.click();
        })()""")
        QTimer.singleShot(15, lambda: exercise_menu(report, step + 1))
    def verify_context_menu(report, value):
        report["dropdown"] = json.loads(value)
        window.view.grab().save(str(output/"native-dropdown.png"))
        window.page.runJavaScript("""(() => {
            document.querySelector('.modal-header [data-action=close-modal]').click();
            const row = document.querySelector('.session-row.active').getBoundingClientRect();
            return JSON.stringify([row.left + 20, row.top + row.height / 2]);
        })()""", lambda value: right_click(report, value))
    def right_click(report, value):
        x, y = json.loads(value)
        QTest.mouseClick(window.view.focusProxy() or window.view, Qt.MouseButton.RightButton,
                         pos=QPoint(round(x), round(y)))
        QTimer.singleShot(150, lambda: window.page.runJavaScript(
            "!!document.querySelector('#popover:not(.hidden) [data-action=session-delete]')",
            lambda value: finish_report(report, value)))
    def finish_report(report, context_menu):
        report["sessionContextMenu"] = bool(context_menu)
        (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        ok = report["ready"] and not report["errors"] and report["sameArticle"] and report["sameSequence"] and report["sameTool"]
        ok = ok and report["dropdown"]["options"] > 1 and report["dropdown"]["popupCount"] == 1 and not report["dropdown"]["errors"]
        ok = ok and report["sessionContextMenu"]
        window.close()
        app.exit(0 if ok else 1)
    timer.timeout.connect(tick);window.view.loadFinished.connect(begin);window.show()
    return app.exec()


if __name__=="__main__":raise SystemExit(main())
