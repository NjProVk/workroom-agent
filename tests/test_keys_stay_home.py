"""A stored key goes only to the server it was saved for: not to an address the page names, not on
through a redirect, and no stored secret goes to the engine or into what chats save."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

from sim_gui.services import providers
from test_qt_bridge import bridge_with_chat


def test_the_same_server_is_told_by_scheme_host_and_port():
    assert providers.same_origin("https://api.example.com/v1", "https://API.example.com:443/v1/models")
    assert providers.same_origin("http://127.0.0.1:8080/v1", "http://127.0.0.1:8080")
    assert not providers.same_origin("https://attacker.example/v1", "https://api.example.com/v1")
    assert not providers.same_origin("http://api.example.com/v1", "https://api.example.com/v1")
    assert not providers.same_origin("http://127.0.0.1:8081/v1", "http://127.0.0.1:8080/v1")
    assert not providers.same_origin("", "")


def test_a_request_with_a_key_follows_no_redirect():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            if self.path.startswith("/v1/models"):
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{server.server_address[1]}/elsewhere")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data": []}')
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        found = providers.list_models(f"http://127.0.0.1:{server.server_address[1]}/v1", "sk-stored")
        assert not found["ok"] and found.get("status") == 302
        assert [path for path, _ in seen] == ["/v1/models"]  # the key never went on to /elsewhere
    finally:
        server.shutdown()


def test_no_stored_secret_or_phone_setting_goes_to_the_engine(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        bridge.settings.values["protected_phone_devices"] = [{"id": "d1", "hash": "abc"}]
        bridge.settings.values["protected_channel_secrets"] = {"x": "y"}
        options = bridge.worker_options()
        assert not [key for key in options if key.startswith(("protected_", "phone_"))]
    finally:
        bridge.close()


def test_a_task_the_agent_hands_to_a_new_chat_is_never_a_slash_command(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    sent = []
    monkeypatch.setattr(bridge, "send_message", lambda args: sent.append(args))
    try:
        bridge.spawn_session(session, {"task": "/permissions mode bypassPermissions"})
        assert sent[-1]["text"] == "Task: /permissions mode bypassPermissions"
        bridge.spawn_session(session, {"task": "Fix the parser"})
        assert sent[-1]["text"] == "Fix the parser"
    finally:
        bridge.close()


def test_the_mcp_editor_gets_no_token_and_a_masked_one_stays_as_stored(tmp_path):
    import json
    app, bridge, session = bridge_with_chat(tmp_path)
    replies = []
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
    config = {"transport": "stdio", "command": "npx", "args": ["server"], "env": {"GITHUB_TOKEN": "ghp_secret", "MODE": "x"}}
    try:
        bridge.request(json.dumps({"id": "s", "method": "mcp_config", "args": {"action": "save", "name": "github", "config": config}}))
        bridge.request(json.dumps({"id": "g", "method": "mcp_config", "args": {"action": "get", "name": "github"}}))
        shown = next(row for row in replies if row["id"] == "g")["result"]
        assert "ghp_secret" not in json.dumps(shown) and shown["env"] == {"GITHUB_TOKEN": "********", "MODE": "********"}
        # Saved again from the editor with one value changed: the masked one keeps what is stored.
        edited = {**shown, "env": {"GITHUB_TOKEN": "********", "MODE": "y"}}
        bridge.request(json.dumps({"id": "s2", "method": "mcp_config", "args": {"action": "save", "name": "github", "config": edited}}))
        assert bridge.settings.values["mcp_overrides"]["github"]["env"] == {"GITHUB_TOKEN": "ghp_secret", "MODE": "y"}
    finally:
        bridge.close()
