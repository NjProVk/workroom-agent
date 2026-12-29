"""The console in a real terminal (a pseudo-terminal: Linux and macOS) in front of a played model server.

    with Console(tmp_path, play) as console:
        console.send("write a file\r")
        assert console.shows("Run it?")

play(request, words, planning, last) answers a request by the words of the last message a person wrote: with text, or with
(tool, arguments); after(seconds, answer) is a pause before it, slowly(words) an answer word by word, refusal(...) none.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
# The new process takes the pseudo-terminal for its own, as a shell's child has it, and becomes the console.
OWN_TERMINAL = "import fcntl, os, sys, termios; fcntl.ioctl(0, termios.TIOCSCTTY, 0); os.execv(sys.executable, sys.argv[1:])"
CODES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[=>]|\r")
PLAN = "<plan>\nNo tools required.\n</plan>"


def after(seconds, answer):
    return {"after": seconds, "answer": answer}


def slowly(words, pause=0.1):
    return {"pieces": words, "pause": pause}


def refusal(status, message, **headers):
    return {"status": status, "message": message, "headers": headers}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def _json(self, value, status=200, headers=()):
        body = json.dumps(value).encode()
        self.send_response(status)
        for name, text in dict(headers).items():
            self.send_header(name.replace("_", "-"), text)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._json({"data": [{"id": "played", "meta": {"n_ctx": 32768}}]})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        self.server.requests.append(request)
        messages = request["messages"]
        text = next((str(message.get("content")) for message in reversed(messages) if message["role"] == "user"), "")
        planning = "PLANNING PHASE" in text or "PLANNING PHASE" in str(messages[-1].get("content"))
        answer = self.server.play(request, text, planning, messages[-1]["role"])
        if isinstance(answer, dict) and "after" in answer:
            time.sleep(answer["after"])
            answer = answer["answer"]
        if isinstance(answer, dict) and "status" in answer:
            self._json({"error": {"message": answer["message"], "code": answer["status"]}}, answer["status"], answer["headers"])
            return
        pause, finish = 0, "stop"
        if isinstance(answer, tuple):
            finish = "tool_calls"
            deltas = [{"role": "assistant", "tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                       "function": {"name": answer[0], "arguments": json.dumps(answer[1])}}]}]
        elif isinstance(answer, dict):
            pause, deltas = answer["pause"], [{"content": piece + " "} for piece in answer["pieces"]]
        else:
            deltas = [{"role": "assistant", "content": answer}]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            for delta, reason in [*((delta, None) for delta in deltas), ({}, finish)]:
                row = {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "played",
                       "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
                self.wfile.write(f"data: {json.dumps(row)}\n\n".encode())
                self.wfile.flush()
                time.sleep(pause)
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            pass


class Played:
    """The model server alone."""

    def __init__(self, play):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.daemon_threads = True
        self.server.play, self.server.requests = play, []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"

    @property
    def requests(self):
        return self.server.requests

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def surroundings(folder: Path, url: str | None, ini: str = "") -> dict:
    """The environment of a console with a home of its own; its config.ini names the server."""
    home = folder / "home"
    settings = home / ".agent_sim" / "config.ini"
    settings.parent.mkdir(parents=True, exist_ok=True)
    if url is not None:
        settings.write_text(f"[agent_sim]\nollama_host = {url}\nmodel = played\nlanguage = en\n{ini}", encoding="utf-8")
    kept = {name: value for name, value in os.environ.items() if not name.startswith(("AGENT_SIM", "MCP_FILES", "LANGCHAIN"))}
    return {**kept, "HOME": str(home), "USERPROFILE": str(home), "TERM": "xterm-256color", "PYTHONDONTWRITEBYTECODE": "1",
            "AGENT_SIM_HOME": str(home / ".agent_sim"), "AGENT_SIM_LANGUAGE": "en", "PYTHONUTF8": "1"}


class Console:
    def __init__(self, folder: Path, play, *arguments, ini="", work: Path | None = None):
        self.model = Played(play)
        self.work = work or folder / "work"
        self.work.mkdir(parents=True, exist_ok=True)
        self.environment = surroundings(folder, self.model.url, ini)
        self.arguments = arguments
        self.output = ""
        self.code = None

    def __enter__(self):
        import fcntl
        import pty
        import struct
        import termios
        self.terminal, side = pty.openpty()
        fcntl.ioctl(self.terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 110, 0, 0))
        self.process = subprocess.Popen(
            [sys.executable, "-c", OWN_TERMINAL, sys.executable, str(ROOT / "main.py"), "--cli", *self.arguments],
            stdin=side, stdout=side, stderr=side, cwd=self.work, env=self.environment, start_new_session=True)
        os.close(side)
        threading.Thread(target=self._read, daemon=True).start()
        return self

    def _read(self):
        import codecs
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        while True:
            try:
                data = os.read(self.terminal, 65536)
            except OSError:
                return
            if not data:
                return
            self.output += decoder.decode(data)
            for _ in range(data.count(b"\x1b[6n")):  # "where is the cursor?" is the terminal's to answer
                self.send("\x1b[1;1R")

    def send(self, keys: str) -> None:
        try:
            os.write(self.terminal, keys.encode("utf-8"))
        except OSError:  # macOS, when the program has ended: nobody is there any more to take a key
            if self.exit_code(5) is None:
                raise

    @property
    def text(self) -> str:
        return CODES.sub("", self.output)

    def shows(self, words: str, seconds: float = 30, since: int = 0) -> bool:
        """Whether the words come (within the text printed after the first `since` characters)."""
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if words in self.text[since:]:
                return True
            if self.ended():
                time.sleep(0.2)
                return words in self.text[since:]
            time.sleep(0.05)
        return False

    def ready(self) -> int:
        """Waits for the message line; returns how much had been printed by then."""
        assert self.shows("You:"), self.text[-3000:]
        time.sleep(0.3)
        return len(self.text)

    def ended(self) -> bool:
        self.code = self.process.poll()
        return self.code is not None

    def exit_code(self, seconds: float = 15):
        until = time.monotonic() + seconds
        while time.monotonic() < until and not self.ended():
            time.sleep(0.05)
        return self.code

    def __exit__(self, *_):
        if not self.ended():
            self.process.kill()
        self.process.wait()
        os.close(self.terminal)
        self.model.close()
