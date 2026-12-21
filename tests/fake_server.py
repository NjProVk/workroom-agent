"""A model server in the test's own hands: each request is answered with a plan (its status, headers and
the pieces of its body with the pauses between them), so an answer can come broken in any way."""
from __future__ import annotations
import json, threading, time, socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def chunk(delta=None, finish=None, **extra):
    body = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "desktop-fixture",
            "choices": [{"index": 0, "delta": {} if delta is None else delta, "finish_reason": finish}]}
    body.update(extra)
    return body


def data(obj):
    return ("data: " + (obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)) + "\n\n").encode("utf-8")


DONE = b"data: [DONE]\n\n"


def text_plan(text, usage=None, pieces=1, delay=0.0, finish="stop", role=True):
    size = max(1, len(text) // pieces + (1 if len(text) % pieces else 0))
    rows = []
    parts = [text[i:i + size] for i in range(0, len(text), size)] or [""]
    for index, part in enumerate(parts):
        rows.append((data(chunk({**({"role": "assistant"} if role and not index else {}), "content": part})), delay))
    last = chunk({}, finish)
    if usage:
        last["usage"] = usage
    rows.append((data(last), 0))
    rows.append((DONE, 0))
    return {"body": rows}


def tool_plan(calls, text="", usage=None):
    """calls: [(id, name, args-as-dict-or-string), ...]"""
    rows = []
    if text:
        rows.append((data(chunk({"role": "assistant", "content": text})), 0))
    rows.append((data(chunk({"role": "assistant", "tool_calls": [
        {"index": i, "id": cid, "type": "function", "function": {"name": name, "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)}}
        for i, (cid, name, args) in enumerate(calls)]})), 0))
    last = chunk({}, "tool_calls")
    if usage:
        last["usage"] = usage
    rows.append((data(last), 0))
    rows.append((DONE, 0))
    return {"body": rows}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.server.gets.append(self.path)
        get = getattr(self.server, "on_get", None)
        got = get(self.path) if get else None
        if got is not None:
            status, headers, body = got
        else:
            status, headers, body = 200, {"Content-Type": "application/json"}, json.dumps(
                {"data": [{"id": "desktop-fixture", "meta": {"n_ctx": self.server.n_ctx}}]}).encode()
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            request = json.loads(raw)
        except ValueError:
            request = {}
        if self.path.startswith("/tokenize"):
            body = json.dumps({"tokens": list(range(len(str(request.get("content", "")).split())))}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
            return
        with self.server.lock:
            number = len(self.server.requests)
            self.server.requests.append(request)
            self.server.headers.append(dict(self.headers.items()))
            self.server.paths.append(self.path)
            self.server.times.append(time.monotonic())
        plan = self.server.script(request, number)
        if plan is None:
            plan = text_plan("ok")
        self.send_response(plan.get("status", 200))
        headers = {"Content-Type": "text/event-stream", **plan.get("headers", {})}
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            for piece, delay in plan.get("body", []):
                self.wfile.write(piece)
                self.wfile.flush()
                if callable(delay):
                    delay()
                elif delay:
                    time.sleep(delay)
            if plan.get("reset"):
                # A cut connection: RST instead of a clean close.
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
                self.connection.close()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.server.broken.append(number)


class Api:
    def __init__(self, script=None, n_ctx=32768):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.lock = threading.Lock()
        self.server.n_ctx = n_ctx
        for name in ("requests", "headers", "paths", "times", "gets", "broken"):
            setattr(self.server, name, [])
        self.server.script = script or (lambda request, number: text_plan("Hello from the fake server."))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.server_port = self.server.server_port

    def __getattr__(self, name):
        return getattr(self.server, name)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}/v1"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
