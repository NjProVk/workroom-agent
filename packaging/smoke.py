"""Start a built Workroom Agent once, with no window: its own Python, packages, app and engine answer
one message from a model server this script plays. The build runs it before packing, so a release
file never ships with a missing package or an engine that does not start.

    <bundle>/runtime/python/python packaging/smoke.py --root <bundle folder>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ANSWER = "Hello from the smoke test."


class Model(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, kind, body):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if "models" in self.path:
            self.reply("application/json", json.dumps({"data": [{"id": "smoke", "meta": {"n_ctx": 32768}}]}).encode())
        else:
            self.send_error(404)

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if not self.path.rstrip("/").endswith("chat/completions"):
            self.send_error(404)
            return
        usage = {"prompt_tokens": 12, "completion_tokens": 6}
        if request.get("stream"):
            chunk = {"id": "s", "object": "chat.completion.chunk", "model": "smoke", "created": 1, "usage": usage,
                     "choices": [{"index": 0, "delta": {"role": "assistant", "content": ANSWER}, "finish_reason": "stop"}]}
            self.reply("text/event-stream", ("data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n").encode())
        else:
            body = {"id": "s", "object": "chat.completion", "model": "smoke", "created": 1, "usage": usage,
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": ANSWER}, "finish_reason": "stop"}]}
            self.reply("application/json", json.dumps(body).encode())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, required=True, help="the built folder: runtime/, app/ with app/agent_sim/")
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    root = args.root.resolve()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.pop("AGENT_SIM_API_KEY", None)
    sys.path.insert(0, str(root / "app"))
    # Every Qt module the app uses loads (the build leaves parts of Qt out; one it needs would fail here).
    import importlib
    for module in ("QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtWebSockets", "QtWebChannel", "QtSvg",
                   "QtWebEngineCore", "QtWebEngineWidgets"):
        importlib.import_module("PySide6." + module)
    from PySide6.QtCore import QCoreApplication
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import Settings

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app = QCoreApplication.instance() or QCoreApplication([])
    with tempfile.TemporaryDirectory(prefix="workroom-smoke-") as folder:
        base = Path(folder)
        (base / "project").mkdir()
        settings = Settings(base / "data")
        settings.save({"engine_path": str(root / "app" / "agent_sim"), "default_project": str(base / "project"), "mode": "chat",
                       "model": "smoke", "ollama_host": f"http://127.0.0.1:{server.server_port}/v1", "api_provider": "llamacpp",
                       "skills_enabled": False, "persistent_memory": False, "language": "en", "setup_done": True})
        bridge = Bridge(settings)
        try:
            session = bridge.send_message({"text": "Say hello"})
            deadline = time.monotonic() + args.timeout
            while time.monotonic() < deadline and session["status"] != "idle":
                app.processEvents()
                time.sleep(0.02)
            text = json.dumps(session["messages"][-1], ensure_ascii=False)
            if session["status"] != "idle" or ANSWER not in text:
                process = bridge.processes.get(session["id"])
                print("Smoke test failed:", session["status"], text[-800:], file=sys.stderr)
                print((process.diagnostics if process else "")[-3000:], file=sys.stderr)
                return 1
        finally:
            bridge.close()
            server.shutdown()
    # The console without the window starts from the same build (its help lists the engine's options).
    import subprocess
    cli = subprocess.run([sys.executable, str(root / "app" / "main.py"), "--cli", "--help"], capture_output=True,
                         env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=args.timeout)
    if cli.returncode != 0 or b"--context-compression" not in cli.stdout:
        print("Smoke test failed: main.py --cli --help", cli.stderr.decode("utf-8", "replace")[-2000:], file=sys.stderr)
        return 1
    print("Smoke test passed: the engine answered through the app, and its console starts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
