from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

import httpx
import pytest

from sim_gui.engine import model_gate
from sim_gui.services import sampling
from sim_gui.services.settings import Settings


def test_values_are_checked_and_empty_ones_dropped():
    assert sampling.clean({"temperature": "0.7", "top_k": 40.0, "top_p": "", "seed": None}) == {"temperature": 0.7, "top_k": 40}
    for bad in ({"temperature": 3}, {"top_k": 2.5}, {"top_p": "x"}, {"mirostat": 1}):
        with pytest.raises(ValueError):
            sampling.clean(bad)
    assert sampling.request_fields({"repetition_penalty": 1.1}, '{"typical_p": 0.9}') == {
        "repetition_penalty": 1.1, "repeat_penalty": 1.1, "typical_p": 0.9}
    for bad in ('{"messages": []}', "[1]", "{oops"):
        with pytest.raises(ValueError):
            sampling.extra(bad)


def test_settings_keep_clean_values(tmp_path):
    settings = Settings(tmp_path / "data")
    saved = settings.save({"sampling": {"temperature": "0.3", "top_k": "", "min_p": 0.05}, "sampling_extra": '{"typical_p": 0.9}'})
    assert saved["sampling"] == {"temperature": 0.3, "min_p": 0.05}
    with pytest.raises(ValueError):
        settings.save({"sampling_extra": '{"model": "other"}'})


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_server_defaults_come_from_props():
    class Props(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = {"default_generation_settings": {"n_ctx": 4096, "params": {"temperature": 1.0, "top_p": 0.95, "top_k": 20,
                                                                              "repeat_penalty": 1.0, "n_predict": -1, "seed": -1}}}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

    server = serve(Props)
    try:
        defaults = sampling.server_defaults(f"http://127.0.0.1:{server.server_port}/v1")
    finally:
        server.shutdown()
    assert defaults == {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "repetition_penalty": 1.0, "seed": -1}
    assert sampling.server_defaults("http://127.0.0.1:9/v1", timeout=0.5) == {}


def test_overrides_reach_every_request_body():
    import httpx2
    seen = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

    server = serve(Model)
    originals = {module: (module.Client.send, module.AsyncClient.send) for module in (httpx, httpx2)}
    model_gate.install(None)
    url = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
    try:
        model_gate.set_overrides({"temperature": 0.2, "top_k": 7})
        for library in (httpx, httpx2):
            library.post(url, json={"messages": [], "top_k": 20, "stream": False})
        model_gate.set_overrides({})
        httpx.post(url, json={"messages": [], "top_k": 20})
    finally:
        model_gate.set_overrides({})
        for module, (sync, asynchronous) in originals.items():
            module.Client.send, module.AsyncClient.send = sync, asynchronous
        server.shutdown()
    assert seen[0] == seen[1] == {"messages": [], "top_k": 7, "stream": False, "temperature": 0.2}
    assert seen[2] == {"messages": [], "top_k": 20}
