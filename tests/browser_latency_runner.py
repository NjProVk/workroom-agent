"""Measure the real window: input to next paint, scroll smoothness and video memory in Edge.

    python tests/browser_latency_runner.py --output .test-artifacts/browser-latency
Reports Event Timing durations, which end at the next presented frame.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

import psutil
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from sim_gui.app import FRONTEND, app_icon
from sim_gui.bridge import Bridge
from sim_gui.services.settings import Settings
from sim_gui.web_host import WebHost, find_browser
from qt_latency_runner import seed

COUNTERS = r"""(Get-Counter '\GPU Process Memory(*)\Dedicated Usage').CounterSamples | ForEach-Object { $_.InstanceName + '=' + [long]$_.CookedValue }"""
OBSERVE = """() => {
  window.eventDurations = [];
  new PerformanceObserver(list => { for (const e of list.getEntries()) if (e.name === 'click' || e.name === 'pointerup') window.eventDurations.push(e.duration); })
    .observe({type: 'event', durationThreshold: 16, buffered: false});
}"""
SCROLL = """async () => {
  const scroll = document.querySelector('#conversation-scroll');
  const gaps = []; let last = performance.now(); let running = true;
  const tick = now => { gaps.push(now - last); last = now; if (running) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  await new Promise(resolve => setTimeout(resolve, 2400));
  running = false;
  gaps.sort((a, b) => a - b);
  return {frames: gaps.length, median: +gaps[gaps.length >> 1].toFixed(1), p95: +gaps[Math.floor(gaps.length * .95)].toFixed(1), worst: +gaps.at(-1).toFixed(1)};
}"""


def video_memory(pids):
    samples = subprocess.run(["powershell", "-NoProfile", "-Command", COUNTERS], capture_output=True, text=True, timeout=40).stdout
    total = 0
    for line in samples.splitlines():
        match = re.match(r"pid_(\d+)_.*=(\d+)", line)
        if match and int(match[1]) in pids:
            total += int(match[2])
    return round(total / 2**20)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--gpu", default="on", choices=["on", "off"])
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
    extra = ["--remote-debugging-port=9333", "--window-size=2560,1400"] + (["--disable-gpu"] if args.gpu == "off" else [])
    host.launch(find_browser(), extra)
    report = {"gpu": args.gpu}

    def measure():
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp("http://127.0.0.1:9333")
            page = next(p for context in browser.contexts for p in context.pages if "index.html" in p.url)
            page.wait_for_function("window.agentSimReady === true")
            report["viewport"] = page.evaluate("[innerWidth, innerHeight, devicePixelRatio]")
            page.locator(f'[data-action="session"][data-id="{identifier}"]').click()
            page.wait_for_selector("#messages .message.assistant")
            page.wait_for_timeout(900)
            report["messages"] = page.locator("#messages .message").count()
            page.evaluate(OBSERVE)

            def series(key, action, undo, count=6):
                durations = []
                for _ in range(count):
                    page.evaluate("window.eventDurations.length = 0")
                    action()
                    page.wait_for_timeout(320)
                    durations.append(max(page.evaluate("window.eventDurations") or [0]))
                    undo()
                    page.wait_for_timeout(200)
                durations.sort()
                report[key] = {"median": round(durations[len(durations) // 2], 1), "worst": round(durations[-1], 1)}

            series("click_settings", lambda: page.locator('[data-action="settings"]').click(),
                   lambda: page.locator('.modal-header [data-action="close-modal"]').click())
            series("click_panel", lambda: page.locator('[data-action="toggle-details"]').click(),
                   lambda: page.locator('[data-action="toggle-details"]').click())
            series("click_menu", lambda: page.locator('[data-action="permission-menu"]').click(),
                   lambda: page.mouse.click(700, 300))
            page.mouse.move(900, 500)
            scrolling = page.evaluate_handle(SCROLL)
            for index in range(70):
                page.mouse.wheel(0, 240 if index % 28 < 14 else -240)
                time.sleep(.03)
            report["scroll_frames"] = scrolling.json_value()
            # The launcher exits after handing over, so find the window's processes by profile.
            marker = "--user-data-dir=" + str(host.profile)
            family = {row.pid for row in psutil.process_iter(["cmdline"]) if marker in (row.info["cmdline"] or [])}
            report["vram_mb"] = video_memory(family)
            report["ram_mb"] = round(sum(psutil.Process(pid).memory_info().rss for pid in family if psutil.pid_exists(pid)) / 2**20)
            browser.close()
        print(json.dumps(report, ensure_ascii=False))
        for pid in family:
            if psutil.pid_exists(pid):
                psutil.Process(pid).terminate()
        finished.set()

    # Playwright must not block this thread: Python answers the page from the Qt event loop.
    finished = threading.Event()
    QTimer.singleShot(2500, lambda: threading.Thread(target=measure, daemon=True).start())
    watcher = QTimer()
    watcher.timeout.connect(lambda: finished.is_set() and app.quit())
    watcher.start(100)
    QTimer.singleShot(70000, app.quit)
    code = app.exec()
    host.close()
    bridge.close()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
