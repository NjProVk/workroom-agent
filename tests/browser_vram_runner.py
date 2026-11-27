"""Does the Edge window hold steady under load? Run outside pytest.

Streams and scrolls for a while, sampling video memory, to catch the kind of per-frame
growth that ruled out Qt's GPU mode.
    python tests/browser_vram_runner.py --output .test-artifacts/browser-vram --seconds 40
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import threading
import time

import psutil
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from browser_latency_runner import video_memory
from qt_latency_runner import seed
from sim_gui.app import FRONTEND, app_icon
from sim_gui.bridge import Bridge
from sim_gui.services.settings import Settings
from sim_gui.web_host import WebHost, find_browser


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seconds", type=int, default=40)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    settings = Settings(output / "data")
    settings.values.update(theme="dark", language="ru", default_project=str(output), model="m")
    identifier = seed(settings, output)
    bridge = Bridge(settings)
    host = WebHost(bridge, FRONTEND, app_icon(), "dark", settings.directory)
    host.idle.timeout.disconnect()
    host.launch(find_browser(), ["--remote-debugging-port=9334", "--window-size=2560,1400"])
    samples = []
    finished = threading.Event()
    streaming = threading.Event()

    def family():
        marker = "--user-data-dir=" + str(host.profile)
        return {row.pid for row in psutil.process_iter(["cmdline"]) if marker in (row.info["cmdline"] or [])}

    def stream():
        if streaming.is_set():
            bridge.receive(identifier, {"type": "content", "payload": "Потоковый текст ответа агента. "})

    def drive():
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp("http://127.0.0.1:9334")
            page = next(p for context in browser.contexts for p in context.pages if "index.html" in p.url)
            page.wait_for_function("window.agentSimReady === true")
            page.locator(f'[data-action="session"][data-id="{identifier}"]').click()
            page.wait_for_selector("#messages .message.assistant")
            page.mouse.move(900, 500)
            streaming.set()
            started = time.time()
            step = 0
            while time.time() - started < args.seconds:
                for _ in range(40):
                    page.mouse.wheel(0, -300 if (step // 20) % 2 else 300)
                    step += 1
                    time.sleep(.02)
                samples.append({"t": round(time.time() - started), "vram_mb": video_memory(family())})
                print(samples[-1], flush=True)
            streaming.clear()
            browser.close()
        for pid in family():
            if psutil.pid_exists(pid):
                psutil.Process(pid).terminate()
        finished.set()

    feed = QTimer()
    feed.timeout.connect(stream)
    feed.start(20)
    QTimer.singleShot(2500, lambda: threading.Thread(target=drive, daemon=True).start())
    watcher = QTimer()
    watcher.timeout.connect(lambda: finished.is_set() and app.quit())
    watcher.start(100)
    QTimer.singleShot((args.seconds + 40) * 1000, app.quit)
    app.exec()
    host.close()
    bridge.close()
    grown = samples[-1]["vram_mb"] - samples[0]["vram_mb"] if samples else None
    print(json.dumps({"samples": len(samples), "grown_mb": grown}))
    return int(grown is None or grown > 200)


if __name__ == "__main__":
    raise SystemExit(main())
