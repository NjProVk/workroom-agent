"""Start a built Workroom Agent once, with no window: its own Python, packages, app and engine answer
one message from a model server this script plays. The build runs it before packing, so a release
file never ships with a missing package or an engine that does not start.

    <bundle>/runtime/python/python packaging/smoke.py --root <bundle folder>

The same of a copy that uv, pipx or pip has installed, by its own Python, with what the app brings in at its first start:

    <its folder>/bin/python packaging/smoke.py --installed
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


def lay_traps(folder: Path) -> str:
    """Packages of a Python the user has besides, broken: the app and its engine have to go past them (sim_gui/own_packages.py)."""
    import subprocess
    os.environ.pop("PYTHONNOUSERSITE", None)
    os.environ.update(PYTHONUSERBASE=str(folder / "users"), PYTHONPATH=str(folder / "named"))
    asked = subprocess.run([sys.executable, "-c", "import site; print(site.getusersitepackages())"], capture_output=True, text=True)
    for place, name in ((asked.stdout.strip(), "pydantic"), (folder / "named", "httpx")):
        package = Path(place) / name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(f"raise SystemExit('{name} of another Python was taken')\n", encoding="utf-8")
        plain = subprocess.run([sys.executable, "-c", f"import {name}"], capture_output=True, text=True)
        if "of another Python was taken" not in plain.stderr:
            return f"the trap for {name} stands in nobody's way: {plain.stderr[-500:]}"
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--root", type=Path, help="the built folder: runtime/, app/ with app/agent_sim/")
    which.add_argument("--installed", action="store_true", help="the package workroom of this Python")
    parser.add_argument("--no-screen", action="store_true", help="where the libraries of a desktop are not: a container, a server")
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.pop("AGENT_SIM_API_KEY", None)
    # The built-in window is an extra of the package: the app opens in Chrome or Edge without it.
    drawn = [] if args.no_screen else ["QtGui", "QtWidgets", "QtWebChannel", "QtSvg", *([] if args.installed else ["QtWebEngineCore", "QtWebEngineWidgets"])]
    if args.root:
        sys.path.insert(0, str(args.root.resolve() / "app"))
    else:
        from agent_sim.core import own_files, server_packages
        if not own_files.installer() or not own_files.beside("docs").is_relative_to(sys.prefix):
            print("Smoke test failed: this is no installed package:", own_files.ROOT, file=sys.stderr)
            return 1
        server_packages.main(["network", "machine-pilot"] if args.no_screen else [])
    # Every Qt module the app uses loads (the build leaves parts of Qt out; one it needs would fail here).
    import importlib
    for module in ("QtCore", "QtNetwork", "QtWebSockets", *drawn):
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
        # A build keeps to its own packages (sim_gui/own_packages.py); one of a Python's is that Python's to look after.
        if args.root and (problem := lay_traps(base)):
            print("Smoke test failed:", problem, file=sys.stderr)
            return 1
        settings = Settings(base / "data")
        engine = {"engine_path": str(args.root.resolve() / "app" / "agent_sim")} if args.root else {}
        settings.save({**engine, "default_project": str(base / "project"), "mode": "chat",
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
            problem = guides_problem(bridge)
            if problem:
                print("Smoke test failed:", problem, file=sys.stderr)
                return 1
        finally:
            bridge.close()
            server.shutdown()
        # The console without the window starts from the same build (its help lists the engine's options).
        import subprocess
        from agent_sim.core import own_files
        cli = subprocess.run([sys.executable, *own_files.start(), "--cli", "--help"], capture_output=True,
                             env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=args.timeout)
    os.environ.pop("PYTHONPATH", None)
    os.environ.pop("PYTHONUSERBASE", None)
    if cli.returncode != 0 or b"--context-compression" not in cli.stdout:
        print("Smoke test failed: main.py --cli --help", cli.stderr.decode("utf-8", "replace")[-2000:], file=sys.stderr)
        return 1
    problem = bundled_servers_problem(args.timeout, args.no_screen)
    if problem:
        print("Smoke test failed:", problem, file=sys.stderr)
        return 1
    print("Smoke test passed: the engine answered through the app, its console starts, the guides it copies "
          "for an AI and the MCP servers that come with it are there")
    return 0


def guides_problem(bridge) -> str:
    """The format guides the app copies for an AI (Channels and Extensions) are in the build: asked
    for over the bridge, as the page asks for them."""
    replies = []
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
    for method in ("channel_docs", "extension_docs"):
        bridge.request(json.dumps({"id": method, "method": method, "args": {}}))
        reply = next((row for row in reversed(replies) if row.get("id") == method), {})
        if reply.get("error") or not str(reply.get("result") or "").startswith("# "):
            return f"{method} gives no guide: {reply.get('error') or reply.get('result')!r}"[:2000]
    return ""


def bundled_servers_problem(timeout: float, no_screen: bool) -> str:
    """The MCP servers that come with the app are in the build with their own packages: network (the
    agent's internet) and the browser everywhere, desktop-pilot on Windows and Linux. The network
    server's code loads on those packages, so a release never ships without the internet; and so does
    machine-pilot's, which Settings -> Devices starts."""
    import subprocess
    from sim_gui.services import machine_pilot
    from sim_gui.services.mcp import bundled_servers
    servers = bundled_servers()
    wanted = {"network"} | (set() if no_screen else {"browser"} | ({"desktop-pilot"} if sys.platform != "darwin" else set()))
    if wanted - set(servers):
        return f"the build lacks MCP servers that come with the app: {sorted(wanted - set(servers))}"
    network = servers["network"]
    probe = subprocess.run([network["command"], "-c", "import runpy, sys; runpy.run_path(sys.argv[1], run_name='probe')",
                            network["args"][0]], capture_output=True, timeout=timeout,
                           env={**os.environ, **network["env"], "PYTHONIOENCODING": "utf-8"})
    if probe.returncode != 0:
        return "the network server does not load: " + probe.stderr.decode("utf-8", "replace")[-2000:]
    if not machine_pilot.available():
        return "the build lacks machine-pilot or its packages (Settings -> Devices)"
    pilot = machine_pilot.server(".")
    probe = subprocess.run([pilot["command"], *pilot["args"][:pilot["args"].index("--local-files")], "--version"], capture_output=True, timeout=timeout,
                           env={**os.environ, **pilot["env"], "PYTHONIOENCODING": "utf-8"})
    if probe.returncode != 0:
        return "machine-pilot does not load: " + probe.stderr.decode("utf-8", "replace")[-2000:]
    return ""


if __name__ == "__main__":
    sys.exit(main())
