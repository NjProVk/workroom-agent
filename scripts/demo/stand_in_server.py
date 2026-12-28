"""A model server's part in a clip: stand_in_server.py PORT says that it has a model, once it has taken its time to load it."""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class Answers(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        body = json.dumps({"object": "list", "data": [{"id": "qwen4-35b-a3b", "object": "model"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


time.sleep(2)
HTTPServer(("127.0.0.1", int(sys.argv[1])), Answers).serve_forever()
