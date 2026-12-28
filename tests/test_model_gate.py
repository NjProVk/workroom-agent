from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time

import httpx

from sim_gui.engine.model_gate import Gate, install


def test_a_second_process_waits_for_the_lock(tmp_path):
    first, second = Gate(tmp_path / "gate.lock"), Gate(tmp_path / "gate.lock")
    release = first.acquire()
    assert not second.try_acquire()
    release()
    release()  # a second call is harmless
    assert second.try_acquire()


def test_the_model_never_sees_two_generations_at_once(tmp_path):
    state = {"active": 0, "most": 0}
    lock = threading.Lock()

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            with lock:
                state["active"] += 1
                state["most"] = max(state["most"], state["active"])
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for _ in range(3):
                self.wfile.write(b"data: {}\n\n")
                self.wfile.flush()
                time.sleep(0.05)
            with lock:
                state["active"] -= 1

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    waits = []
    import httpx2
    originals = {module: (module.Client.send, module.AsyncClient.send) for module in (httpx, httpx2)}
    install(Gate(tmp_path / "gate.lock", waits.append))
    url = f"http://127.0.0.1:{server.server_port}"

    def stream(index):
        library = httpx if index % 2 else httpx2
        with library.Client() as client, client.stream("POST", url + "/v1/chat/completions", json={}) as response:
            for _ in response.iter_bytes():
                pass

    try:
        workers = [threading.Thread(target=stream, args=(index,)) for index in range(4)]
        for worker in workers:
            worker.start()
        # Model lists and health checks are not held up by a running generation.
        assert httpx.get(url + "/health", timeout=2).status_code == 200
        for worker in workers:
            worker.join(10)
        assert state["most"] == 1
        assert True in waits and waits[-1] is False
    finally:
        for module, (sync, asynchronous) in originals.items():
            module.Client.send, module.AsyncClient.send = sync, asynchronous
        server.shutdown()


def test_stream_state_knows_when_the_model_is_thinking():
    from sim_gui.engine.model_gate import StreamState, continuation
    import json as js

    def event(delta):
        return b"data: " + js.dumps({"choices": [{"delta": delta}]}).encode()

    llama = StreamState()
    llama.observe(event({"content": "<think>looping"}))
    assert llama.thinking() and llama.think_open() and llama.reasoning_text() == "looping"
    llama.observe(event({"content": "</think>Answer"}))
    assert not llama.thinking()
    strata = StreamState()
    strata.observe(event({"reasoning_content": "hmm"}))
    assert strata.thinking() and not strata.think_open()
    strata.observe(event({"tool_calls": [{"index": 0}]}))
    assert not strata.thinking()
    # Strata's reasoning arrives apart from the answer: a message goes on with it, and the request's
    # reasoning level stays as it was, so the server does not read the whole context again.
    body = continuation({"messages": [{"role": "user", "content": "q"}], "reasoning_effort": "high", "stream": True}, strata)
    assert body["reasoning_effort"] == "high" and body["messages"][-1]["role"] == "user"
    assert "hmm" in body["messages"][-1]["content"] and body["stream"] is True


def test_the_token_counts_of_a_call_are_reported_once(monkeypatch):
    """Strata counts one call in two events: the timings with the answer's last piece, then the
    usage on its own. Reported twice, the second looked like a call that lost the server's cache."""
    from sim_gui.engine import model_gate
    import json as js

    seen = []
    monkeypatch.setattr(model_gate.USAGE, "listener", lambda url, usage: seen.append(usage))

    def line(data):
        return b"data: " + js.dumps(data).encode()

    state = model_gate.StreamState("http://127.0.0.1:1/v1/chat/completions", {"cause": "", "kept": 0})
    state.observe(line({"choices": [{"delta": {"content": "ok"}}]}))
    state.observe(line({"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"cache_n": 100, "prompt_n": 26, "predicted_n": 2}}))
    state.observe(line({"choices": [], "usage": {"prompt_tokens": 126, "completion_tokens": 2, "prompt_tokens_details": {"cached_tokens": 100}}}))
    assert seen == []
    state.observe(b"data: [DONE]")  # handed on here: the client closes the stream right after it
    assert len(seen) == 1
    state.finish()
    assert [(row["prompt"], row["completion"], row["cached"], row["fresh"]) for row in seen] == [(126, 2, 100, 26)]
    # A server that counts in every piece, and a stream that ends without [DONE]: the last figures, at its end.
    seen.clear()
    cut = model_gate.StreamState("http://127.0.0.1:1/v1/chat/completions", {})
    cut.observe(line({"choices": [{"delta": {"content": "a"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 1}}))
    cut.observe(line({"choices": [{"delta": {"content": "b"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 2}}))
    assert seen == []
    cut.finish()
    assert [(row["prompt"], row["completion"]) for row in seen] == [(10, 2)]


def test_a_stop_request_does_not_outlive_the_answer(monkeypatch):
    from sim_gui.engine import model_gate
    stop = model_gate.ThinkingStop()
    stop.request()
    assert stop.take() and not stop.take()
    stop.request()
    stop.at -= stop.FRESH + 1
    assert not stop.take()


def test_an_event_stream_with_crlf_line_ends_is_read_as_it_comes():
    # Events were found only by "\n\n": a server ending its lines with CRLF had its whole answer held
    # back until the end. A CR at the very end of a piece waits for the LF that may follow.
    from sim_gui.engine.model_gate import lf
    first, carry = lf(b'data: {"a": 1}\r\n\r')
    assert first == b'data: {"a": 1}\n' and carry == b"\r"
    second, carry = lf(b'\ndata: [DONE]\r\n\r\n', carry)
    assert first + second == b'data: {"a": 1}\n\ndata: [DONE]\n\n' and carry == b""
    assert lf(b"data: x\n\n") == (b"data: x\n\n", b"")


def test_background_commands_end_with_their_engine():
    import subprocess
    import sys
    import time
    from agent_sim.core.background_tasks import BackgroundTask, BackgroundTaskManager
    tasks = BackgroundTaskManager()
    # The manager's own start needs the console tool's setup; a stand-in task shows the stop.
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        import threading
        task = BackgroundTask.__new__(BackgroundTask)
        task.__dict__.update(id="t1", process=process, done=threading.Event(), status="running", error="")
        tasks.tasks["t1"] = task
        assert tasks.stop_all() == 1
        deadline = time.monotonic() + 10
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        assert process.poll() is not None
    finally:
        if process.poll() is None:
            process.kill()
