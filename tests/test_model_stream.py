"""An answer gathered piece by piece (services/external_models.py): what a server may send meanwhile, and that the model's
work ends at once when nobody waits for it any more."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time

import httpx
import pytest

from sim_gui.services import external_models


def piece(**delta):
    return {"choices": [{"delta": delta, "finish_reason": None}]}


@pytest.fixture
def server():
    """Streams what `rows` says; a number is a pause, a text goes as it is."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            made.asked.append(body)
            if made.refuses and made.refuses in body:
                return self.whole(400, {"error": {"message": f"Unrecognized request argument supplied: {made.refuses}"}})
            if made.whole or not body.get("stream"):
                return self.whole(*(made.whole or (200, {"choices": [{"message": {"content": "at once"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1}})))
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            try:
                for row in made.rows:
                    if isinstance(row, (int, float)):
                        time.sleep(row)
                        continue
                    self.wfile.write((row if isinstance(row, str) else "data: " + json.dumps(row, ensure_ascii=False) + "\n\n").encode())
                    self.wfile.flush()
                    made.sent += 1
            except OSError:
                made.gone.set()

        def whole(self, status, data):
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    made = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    made.rows, made.asked, made.whole, made.refuses, made.sent, made.gone = [], [], None, "", 0, threading.Event()
    threading.Thread(target=made.serve_forever, daemon=True).start()
    yield made
    made.shutdown()
    made.server_close()


def ask(server, stop=None, **body):
    profile = {"host": f"http://127.0.0.1:{server.server_port}/v1", "model": "m"}
    return external_models.ask(profile, "", {"model": "m", "stream": True, "messages": [], **body}, httpx.Timeout(5), stop=stop)


def test_the_pieces_are_one_answer(server):
    server.rows = [": waiting\n\n", piece(role="assistant", content=None), piece(reasoning_content="думаю"), piece(content="Здрав"), 0.05, piece(content="ствуй"), {"choices": [{"delta": {}, "finish_reason": "length"}]},
                   {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3, "cost": 0.001}}, "data: [DONE]\n\n", piece(content="лишнее")]
    answer = ask(server)
    told = answer.json()
    assert answer.status_code == 200 and told["choices"][0]["message"]["content"] == "Здравствуй" and told["choices"][0]["finish_reason"] == "length" and told["usage"]["completion_tokens"] == 3
    assert server.asked[0]["stream_options"] == {"include_usage": True}


def test_who_does_not_stream_is_understood_too(server):
    server.whole = (200, {"choices": [{"message": {"content": "at once"}, "finish_reason": "stop"}], "usage": {}})
    assert ask(server).json()["choices"][0]["message"]["content"] == "at once"
    server.whole = (402, {"error": {"message": "no money"}})
    answer = ask(server)
    assert answer.status_code == 402 and "no money" in answer.text


def test_a_field_the_server_refuses_is_left_out(server):
    server.refuses, server.rows = "stream_options", [piece(content="ok"), "data: [DONE]\n\n"]
    assert ask(server).json()["choices"][0]["message"]["content"] == "ok"
    assert [("stream_options" in body) for body in server.asked] == [True, False]


@pytest.mark.parametrize("row, status", [({"error": {"code": 429, "message": "too many"}}, 429), ({"error": {"message": "the model fell over"}}, 502)])
def test_what_breaks_on_the_way_is_no_answer(server, row, status):
    server.rows = [piece(content="Полов"), row]
    answer = ask(server)
    assert answer.status_code == status and answer.text


def test_an_answer_that_breaks_off_is_none(server):
    server.rows = [piece(content="Полов")]
    assert ask(server).status_code == 502


def test_nobody_waits_any_more_and_the_model_stops(server):
    server.rows = [one for n in range(400) for one in (piece(content=str(n)), 0.01)]

    class Enough(Exception):
        pass

    def stop():
        if server.sent > 5:
            raise Enough
    with pytest.raises(Enough):
        ask(server, stop)
    assert server.gone.wait(3) and server.sent < 100
