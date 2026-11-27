"""Measure responsiveness in the real Qt window: streaming a long answer, typing, switching chats.

Run outside pytest. Compare the printed JSON between builds, render backends and languages:
    python tests/qt_perf_runner.py --output .test-artifacts/perf --backend software --language ru
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(os.environ.get("PERF_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from sim_gui.app import Window, configure_renderer
from sim_gui.services.settings import Settings
from sim_gui.services.store import Store

PARAGRAPH = {
    "ru": "Проверяю структуру проекта и последовательность вызовов инструментов агента. ",
    "en": "Checking the project structure and the sequence of agent tool invocations now. ",
}
CHUNK = {"ru": "Потоковый текст ответа агента с **выделением** и `кодом`. ", "en": "Streaming agent answer text with **emphasis** and `code` here. "}
INSTRUMENT = r"""(() => {
  window.perf = {frames: [], long: 0, longMs: 0};
  let last = performance.now();
  const tick = now => { window.perf.frames.push(now - last); last = now; if (!window.perf.stop) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  new PerformanceObserver(list => { for (const e of list.getEntries()) { window.perf.long++; window.perf.longMs += e.duration; } })
    .observe({entryTypes: ['longtask']});
})()"""
READ = r"""(() => {
  const f = window.perf.frames.slice(2).sort((a, b) => a - b);
  const at = q => f.length ? +f[Math.min(f.length - 1, Math.floor(f.length * q))].toFixed(1) : 0;
  const result = {frames: f.length, median: at(.5), p95: at(.95), worst: at(1), long_tasks: window.perf.long, long_ms: Math.round(window.perf.longMs)};
  window.perf.frames = []; window.perf.long = 0; window.perf.longMs = 0;
  return JSON.stringify(result);
})()"""
TYPE = r"""(async () => {
  const prompt = document.querySelector('#prompt');
  prompt.focus();
  const times = [];
  for (let i = 0; i < 60; i++) {
    const started = performance.now();
    prompt.setRangeText('x', prompt.value.length, prompt.value.length, 'end');
    prompt.dispatchEvent(new Event('input', {bubbles: true}));
    document.dispatchEvent(new Event('selectionchange'));
    await new Promise(requestAnimationFrame);
    times.push(performance.now() - started);
  }
  prompt.value = ''; prompt.dispatchEvent(new Event('input', {bubbles: true}));
  times.sort((a, b) => a - b);
  window.typeResult = JSON.stringify({median: +times[30].toFixed(1), p95: +times[56].toFixed(1)});
})()"""
SWITCH = r"""(async () => {
  const ids = [...document.querySelectorAll('[data-action=session]')].map(row => row.dataset.id);
  const times = [];
  for (let i = 0; i < 10; i++) {
    const target = ids[(i + 1) % ids.length];
    const started = performance.now();
    document.querySelector(`[data-action=session][data-id="${target}"]`).click();
    while (!document.querySelector(`[data-action=session].active[data-id="${target}"]`)) await new Promise(r => setTimeout(r, 2));
    await new Promise(requestAnimationFrame);
    await new Promise(requestAnimationFrame);
    times.push(performance.now() - started);
  }
  times.sort((a, b) => a - b);
  window.switchResult = JSON.stringify({median: +times[5].toFixed(1), worst: +times[9].toFixed(1)});
})()"""
SETTINGS = r"""(async () => {
  const times = [];
  for (let i = 0; i < 8; i++) {
    const started = performance.now();
    document.querySelector('[data-action=settings]').click();
    while (!document.querySelector('#settings-main')) await new Promise(r => setTimeout(r, 1));
    await new Promise(requestAnimationFrame);
    await new Promise(requestAnimationFrame);
    times.push(performance.now() - started);
    await new Promise(r => setTimeout(r, 320));
    document.querySelector('.modal-header [data-action=close-modal]').click();
    await new Promise(r => setTimeout(r, 60));
  }
  times.sort((a, b) => a - b);
  window.settingsResult = JSON.stringify({median: +times[4].toFixed(1), worst: +times[7].toFixed(1)});
})()"""


def memory_usage():
    """Working set and dedicated video memory of this process and its WebEngine children."""
    try:
        import psutil
        family = [psutil.Process(), *psutil.Process().children(recursive=True)]
    except ImportError:
        return {}
    result = {"ram_mb": round(sum(process.memory_info().rss for process in family) / 2**20)}
    if os.name == "nt":
        import re
        import subprocess
        counters = subprocess.run(["powershell", "-NoProfile", "-Command",
                                   "(Get-Counter '\GPU Process Memory(*)\Dedicated Usage').CounterSamples | "
                                   "ForEach-Object { $_.InstanceName + '=' + $_.CookedValue }"],
                                  capture_output=True, text=True, timeout=30).stdout
        ids = {process.pid for process in family}
        total = 0
        for line in counters.splitlines():
            match = re.match(r"pid_(\d+)_.*=(\d+)", line)
            if match and int(match[1]) in ids:
                total += int(match[2])
        result["vram_mb"] = round(total / 2**20)
    return result


def seed(settings, output, language):
    store = Store(settings.directory)
    first = None
    for number in range(6):
        session = store.create(str(output), dict(settings.public()))
        session["title"] = f"Сессия {number}"
        rows = []
        for turn in range(20):
            rows.append({"id": f"u{number}-{turn}", "role": "user", "text": PARAGRAPH[language] * 2, "attachments": []})
            tools = [{"type": "tool", "name": "read_file", "args": {"path": f"src/{index}.py"}, "state": "done",
                      "result": "результат\n" * 200} for index in range(12)]
            rows.append({"id": f"a{number}-{turn}", "role": "assistant", "complete": True, "blocks": [
                {"type": "thinking", "text": PARAGRAPH[language] * 8}, *tools,
                {"type": "content", "text": ("## Раздел\n\n" + PARAGRAPH[language] * 6 + "\n\n```python\nprint('x')\n```\n\n- пункт\n- пункт\n\n") * 4}]})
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
    parser.add_argument("--language", choices=["ru", "en"], default="ru")
    parser.add_argument("--chunks", type=int, default=420)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    configure_renderer(args.backend)
    app = QApplication([])
    settings = Settings(output / "data")
    settings.values.update(theme="dark", language=args.language, model="local-test", default_project=str(output))
    identifier = seed(settings, output, args.language)
    window = Window(settings, persist_geometry=False)
    window.resize(1440, 940)
    report = {"backend": args.backend, "language": args.language, "build": str(ROOT.name)}
    state = {"step": 0, "main_blocked": 0.0, "last": time.perf_counter(), "started": 0.0}
    stream = QTimer(window)
    stream.setInterval(15)
    pulse = QTimer(window)
    pulse.setInterval(5)

    def heartbeat():
        # A late tick means Python's UI thread was busy; the whole window stalls with it.
        now = time.perf_counter()
        state["main_blocked"] = max(state["main_blocked"], now - state["last"] - .005)
        state["last"] = now

    def receive(kind, payload):
        window.bridge.receive(identifier, {"type": kind, "payload": payload})

    def begin(ok):
        if not ok:
            raise RuntimeError("UI load failed")
        QTimer.singleShot(700, select)

    def select():
        window.page.runJavaScript(f"document.querySelector('[data-action=session][data-id=\"{identifier}\"]').click()")
        QTimer.singleShot(1500, start_stream)

    def start_stream():
        report["memory_chat_open"] = memory_usage()
        window.bridge.sessions[identifier]["messages"].append({"id": "perf-user", "role": "user", "text": "Продолжай", "attachments": []})
        window.bridge.sessions[identifier]["status"] = "running"
        window.bridge.mark(window.bridge.sessions[identifier], True)
        window.page.runJavaScript(os.environ.get("PERF_JS", "") + INSTRUMENT)
        state["started"] = state["last"] = time.perf_counter()
        pulse.start()
        stream.start()

    def tick():
        state["step"] += 1
        step = state["step"]
        receive("content", CHUNK[args.language] + ("\n\n" if step % 12 == 0 else ""))
        if step % 60 == 0:
            receive("tool_call", {"name": "read_file", "args": {"path": "src/app.py"}, "call_id": f"c{step}"})
            receive("tool_result", {"name": "read_file", "content": "ok", "call_id": f"c{step}"})
        if step >= args.chunks:
            stream.stop()
            pulse.stop()
            report["stream_seconds"] = round(time.perf_counter() - state["started"], 2)
            report["main_thread_worst_ms"] = round(state["main_blocked"] * 1000, 1)
            receive("turn_finished", None)
            QTimer.singleShot(600, lambda: window.page.runJavaScript(READ, read_stream))

    def read_stream(value):
        report["stream"] = json.loads(value)
        report["memory_after_stream"] = memory_usage()
        window.page.runJavaScript(TYPE)
        wait_for("typeResult", "typing", run_switch)

    def wait_for(name, key, then):
        def poll():
            window.page.runJavaScript("window." + name, lambda value: finish(value) if value else QTimer.singleShot(60, poll))

        def finish(value):
            report[key] = json.loads(value)
            then()
        poll()

    def run_switch():
        window.page.runJavaScript(SWITCH)
        wait_for("switchResult", "switch_chat", run_settings)

    def run_settings():
        report["memory_after_switch"] = memory_usage()
        window.page.runJavaScript(SETTINGS)
        wait_for("settingsResult", "open_settings", done)

    def done():
        report.update(memory_usage())
        print(json.dumps(report, ensure_ascii=False))
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        window.close()
        app.quit()

    pulse.timeout.connect(heartbeat)
    stream.timeout.connect(tick)
    window.view.loadFinished.connect(begin)
    QTimer.singleShot(120000, lambda: (print("TIMEOUT", report), app.exit(3)))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
