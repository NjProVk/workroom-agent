"""Notification channels: what each service is sent, answers from the two-way ones, your own
channel files, and secrets that never leak."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from sim_gui.services import channels
from sim_gui.services.channels import Card, ChannelError, Context, Note, Reply, choice_of, render_template
from sim_gui.services.channels import services
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until


class Recorder(BaseHTTPRequestHandler):
    """Answers like each service does and keeps what it was sent."""

    def log_message(self, *_args):
        pass

    def answer(self, body, status=200):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def keep(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        self.server.seen.append({"method": method, "path": self.path, "headers": dict(self.headers), "raw": raw})
        return raw

    def do_POST(self):
        self.keep("POST")
        path = urlparse(self.path).path
        if path.endswith("/register"):
            return self.answer({"result": "success", "queue_id": "q1", "last_event_id": -1})
        if path.endswith("/messages") and "/api/v1/" in path:
            return self.answer({"result": "success", "id": 77})
        if path == "/fail":
            return self.answer({"error": "no"}, 500)
        self.answer(self.server.reply)

    def do_PUT(self):
        self.keep("PUT")
        self.answer({"event_id": "$event1"})

    def do_GET(self):
        self.keep("GET")
        path, query = urlparse(self.path).path, parse_qs(urlparse(self.path).query)
        if path.endswith("/sync"):
            if "since" not in query:
                return self.answer({"next_batch": "s1"})
            events = self.server.matrix.pop(0) if self.server.matrix else []
            return self.answer({"next_batch": "s2", "rooms": {"join": {"!room:example.org": {"timeline": {"events": events}}}}})
        if path.endswith("/events"):
            events = self.server.zulip.pop(0) if self.server.zulip else []
            return self.answer({"result": "success", "events": events})
        if path.endswith("/json"):
            rows = self.server.ntfy.pop(0) if self.server.ntfy else []
            body = "\n".join(json.dumps(row) for row in rows).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)
            return
        self.answer({})


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Recorder)
    httpd.seen, httpd.reply, httpd.matrix, httpd.zulip, httpd.ntfy = [], {"ok": True}, [], [], []
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    httpd.url = f"http://127.0.0.1:{httpd.server_port}"
    yield httpd
    httpd.shutdown()
    httpd.server_close()


NOTE = Note("finished", "Workroom Agent · Parser fix", "The parser works again.", chat="Parser fix", chat_id="c1")


def body(row):
    return json.loads(row["raw"]) if row["raw"].startswith(b"{") else parse_qs(row["raw"].decode())


def test_every_service_gets_its_own_request(server, monkeypatch):
    url = server.url
    sent = [
        (services.WebhookChannel({"method": "POST"}, {"url": url + "/hook", "headers": "Authorization: Bearer s3cret"}), "/hook"),
        (services.NtfyChannel({"server": url, "topic": "agent-x"}, {"token": "tk_1234"}), "/"),
        (services.GotifyChannel({"server": url}, {"token": "gotify-app"}), "/message"),
        (services.SlackChannel({}, {"url": url + "/slack"}), "/slack"),
        (services.DiscordChannel({"username": "Workroom Agent"}, {"url": url + "/discord"}), "/discord"),
        (services.MattermostChannel({"username": "bot", "channel": "dev"}, {"url": url + "/mm"}), "/mm"),
        (services.LarkChannel({}, {"url": url + "/lark", "secret": "sign-me"}), "/lark"),
        (services.FeishuChannel({}, {"url": url + "/feishu"}), "/feishu"),
    ]
    monkeypatch.setattr(services.PushoverChannel, "api", url + "/pushover")
    sent.append((services.PushoverChannel({"priority": "high"}, {"user": "u-key", "token": "a-token"}), "/pushover"))
    for channel, path in sent:
        channel.send(NOTE)
        assert urlparse(server.seen[-1]["path"]).path == path, channel.kind
    rows = {urlparse(row["path"]).path: row for row in server.seen}
    hook = body(rows["/hook"])
    assert hook["event"] == "finished" and hook["chat"] == "Parser fix" and rows["/hook"]["headers"]["Authorization"] == "Bearer s3cret"
    ntfy = body(rows["/"])
    assert ntfy["topic"] == "agent-x" and ntfy["title"].startswith("Workroom Agent") and rows["/"]["headers"]["Authorization"] == "Bearer tk_1234"
    assert rows["/message"]["headers"]["X-Gotify-Key"] == "gotify-app" and body(rows["/message"])["priority"] == 5
    assert body(rows["/slack"])["text"].startswith("*Workroom Agent")
    assert body(rows["/discord"]) == {"username": "Workroom Agent", "content": "**Workroom Agent · Parser fix**\nThe parser works again."}
    assert body(rows["/mm"])["channel"] == "dev"
    lark = body(rows["/lark"])
    assert lark["msg_type"] == "text" and lark["timestamp"] and lark["sign"] and "Parser fix" in lark["content"]["text"]
    assert "sign" not in body(rows["/feishu"])
    pushover = body(rows["/pushover"])
    assert pushover["user"] == ["u-key"] and pushover["priority"] == ["1"]


def test_matrix_and_zulip_send_to_their_room(server):
    matrix = services.MatrixChannel({"homeserver": server.url, "room": "!room:example.org"}, {"token": "mx-token"})
    assert matrix.ask(Card("approval", "T", "Run tests?", key="ab12", choices=[("Approve", "y"), ("Deny", "n")])) == "$event1"
    put = server.seen[-1]
    assert put["method"] == "PUT" and "/rooms/%21room%3Aexample.org/send/m.room.message/" in put["path"]
    assert put["headers"]["Authorization"] == "Bearer mx-token" and "Run tests?" in body(put)["body"]
    zulip = services.ZulipChannel({"site": server.url, "email": "bot@example.org", "target": "stream", "stream": "dev",
                                   "topic": "agent"}, {"key": "zkey"})
    zulip.send(NOTE)
    sent = body(server.seen[-1])
    assert sent["to"] == ["dev"] and sent["topic"] == ["agent"] and sent["content"][0].startswith("**Workroom Agent")
    assert server.seen[-1]["headers"]["Authorization"].startswith("Basic ")


def test_email_goes_through_the_smtp_server(monkeypatch):
    letters = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host, self.port = host, port

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def starttls(self, context=None):
            letters.append("tls")

        def login(self, user, password):
            letters.append(("login", user, password))

        def send_message(self, message):
            letters.append(message)

    monkeypatch.setattr(services.smtplib, "SMTP", FakeSMTP)
    channel = services.EmailChannel({"host": "smtp.example.org", "port": 587, "security": "starttls", "username": "me",
                                     "sender": "agent@example.org", "to": "me@example.org; team@example.org"}, {"password": "pw"})
    channel.send(NOTE)
    assert letters[0] == "tls" and letters[1] == ("login", "me", "pw")
    assert letters[2]["To"] == "me@example.org, team@example.org" and letters[2]["Subject"] == NOTE.title


def test_secrets_never_reach_an_error_text(server):
    channel = services.SlackChannel({}, {"url": server.url + "/fail?token=hush-hush-123"})
    with pytest.raises(ChannelError) as failure:
        channel.send(NOTE)
    assert "hush-hush-123" not in str(failure.value) and "500" in str(failure.value)
    gone = services.DiscordChannel({}, {"url": "http://127.0.0.1:1/api/webhooks/1/very-secret-token"})
    with pytest.raises(ChannelError) as failure:
        gone.send(NOTE)
    assert "very-secret-token" not in str(failure.value)


def test_templates_and_typed_answers():
    filled = render_template('{"text": "{{title}}: {{text}}", "all": "{{json}}"}',
                             {"title": 'A "quoted" title', "text": "line\nnext", "json": {"a": 1}})
    assert filled == {"text": 'A "quoted" title: line\nnext', "all": {"a": 1}}
    with pytest.raises(ChannelError):
        render_template('{"text": {{title}}}', {"title": "x"})
    approval = Card("approval", "T", "x", key="k", choices=[("Approve", "y"), ("Deny", "n")])
    assert [choice_of(approval, word) for word in ("yes", "Да", "👍", "n", "нет", "maybe", "approve it")] == ["y", "y", "y", "n", "n", None, None]
    question = Card("question", "T", "x", key="k", choices=[("Postgres", "Postgres"), ("SQLite", "SQLite")], free_text=True)
    assert choice_of(question, "2") == "SQLite" and choice_of(question, "sqlite") == "SQLite"
    assert choice_of(question, "either works") == "either works"


def listen_once(channel, server_queue, wanted=1, timeout=10):
    got, stop = [], threading.Event()

    def deliver(reply):
        got.append(reply)
        if len([row for row in got if not row.error]) >= wanted:
            stop.set()
    thread = threading.Thread(target=channel.listen, args=(deliver, stop), daemon=True)
    thread.start()
    thread.join(timeout)
    stop.set()
    return got


def test_answers_come_back_from_ntfy_matrix_and_zulip(server):
    # A button publishes key:token:value; a bare key:value (guessable) is not an answer.
    server.ntfy = [[{"event": "open"}, {"event": "message", "id": "m1", "message": "ab12:y"},
                    {"event": "message", "id": "m2", "message": "ab12:Tk-9_x:y"}]]
    ntfy = services.NtfyChannel({"server": server.url, "topic": "agent-x"}, {})
    assert [(row.key, row.token, row.value) for row in listen_once(ntfy, server.ntfy)] == [("ab12", "Tk-9_x", "y")]
    assert "/agent-x-answers/json" in server.seen[-1]["path"]

    server.matrix = [[
        {"type": "m.room.message", "sender": "@stranger:example.org", "content": {"body": "yes"}},
        {"type": "m.room.message", "sender": "@me:example.org", "content": {
            "body": "> <@bot:example.org> Run tests?\n\nyes", "m.relates_to": {"m.in_reply_to": {"event_id": "$event1"}}}},
        {"type": "m.reaction", "sender": "@me:example.org", "content": {
            "m.relates_to": {"rel_type": "m.annotation", "event_id": "$event1", "key": "👎"}}},
    ]]
    matrix = services.MatrixChannel({"homeserver": server.url, "room": "!room:example.org", "answers": True,
                                     "allowed": "@me:example.org"}, {"token": "t"})
    assert matrix.can_answer()
    replies = listen_once(matrix, server.matrix, wanted=2)
    assert [(row.text, row.ref) for row in replies] == [("yes", "$event1"), ("👎", "$event1")]

    server.zulip = [[
        {"id": 1, "type": "message", "message": {"sender_email": "bot@example.org", "content": "echo"}},
        {"id": 2, "type": "message", "message": {"sender_email": "Me@Example.org", "content": "2"}},
    ]]
    zulip = services.ZulipChannel({"site": server.url, "email": "bot@example.org", "stream": "dev", "topic": "agent",
                                   "answers": True, "allowed": "me@example.org"}, {"key": "k"})
    assert [row.text for row in listen_once(zulip, server.zulip)] == ["2"]
    assert not services.ZulipChannel({"answers": True}, {}).can_answer()  # nobody may answer: one-way


def test_your_own_channel_file_is_loaded_and_checked(tmp_path):
    folder = tmp_path / "channels"
    folder.mkdir()
    (folder / "home.py").write_text(
        "from sim_gui.services.channels import Channel, Field\n"
        "class Home(Channel):\n"
        "    kind = 'home-assistant'\n"
        "    title = 'Home Assistant'\n"
        "    fields = [Field('server', 'Server', 'url', required=True), Field('token', 'Token', 'secret', required=True)]\n"
        "    def send(self, note):\n"
        "        pass\n", encoding="utf-8")
    (folder / "broken.py").write_text("import nothing_like_this\n", encoding="utf-8")
    (folder / "taken.py").write_text(
        "from sim_gui.services.channels import Channel\nclass Again(Channel):\n    kind = 'slack'\n", encoding="utf-8")
    kinds, errors = channels.kinds(folder)
    assert "home-assistant" in kinds and kinds["slack"] is services.SlackChannel
    assert any(row.startswith("broken.py: ModuleNotFoundError") for row in errors)
    assert any("taken" in row and "'slack' is taken" in row for row in errors)
    schema = channels.schema(kinds["home-assistant"])
    assert schema["plugin"] == "home.py" and [row["name"] for row in schema["fields"]] == ["server", "token"]
    with pytest.raises(ValueError, match="Token is required"):
        channels.clean_config(kinds["home-assistant"], {"server": "http://ha.local:8123"}, lambda name: False)
    with pytest.raises(ValueError, match="without a password"):
        channels.clean_config(kinds["home-assistant"], {"server": "http://u:p@ha.local"}, lambda name: True)


def test_a_channel_is_saved_with_its_secrets_kept_from_the_page(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        saved = bridge.channels.save({"kind": "slack", "name": "Team", "events": ["finished", "agent"],
                                      "secrets": {"url": "https://hooks.slack.com/services/T/B/very-secret"}})
        row = saved["channels"][0]
        assert row["saved_secrets"] == ["url"] and "very-secret" not in json.dumps(saved)
        assert "very-secret" not in json.dumps(bridge.settings.public())
        assert bridge.channels.secrets_of(row["id"]) == {"url": "https://hooks.slack.com/services/T/B/very-secret"}
        # The Settings window's Save sends its old copy of the list: it is not taken.
        bridge.settings.save({"notify_channels": []})
        assert len(bridge.settings.values["notify_channels"]) == 1
        # An empty secret keeps the saved one; a channel without its required secret is refused.
        bridge.channels.save({"id": row["id"], "kind": "slack", "name": "Team", "events": ["finished"], "secrets": {"url": ""}})
        assert bridge.channels.secrets_of(row["id"])["url"].endswith("very-secret")
        with pytest.raises(ValueError, match="Webhook URL is required"):
            bridge.channels.save({"kind": "discord", "name": "D", "events": ["finished"], "secrets": {}})
        bridge.channels.delete(row["id"])
        assert bridge.settings.values["notify_channels"] == [] and bridge.settings.values["protected_channel_secrets"] == {}
    finally:
        bridge.close()


def test_an_approval_is_answered_from_ntfy_once(tmp_path, server):
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    sid = session["id"]
    bridge.processes[sid] = process = FakeProcess()
    try:
        bridge.channels.save({"kind": "ntfy", "name": "Phone", "events": ["approval", "finished"],
                              "config": {"server": server.url, "topic": "agent-x", "answers": True}})
        bridge.window_focused = False
        question = {"id": "q1", "kind": "tool_confirm", "message": "run_command",
                    "view": {"title": "Run a command", "rows": [["Command", "pytest -q"]]}}
        bridge.receive(sid, {"type": "question", "payload": question})
        spin_until(app, lambda: any(body(row).get("actions") for row in server.seen if row["method"] == "POST"), timeout=10)
        card = next(body(row) for row in server.seen if row["method"] == "POST" and body(row).get("actions"))
        assert [action["label"] for action in card["actions"]] == ["✅ Approve", "❌ Deny"]
        key, token, _value = card["actions"][0]["body"].split(":", 2)
        assert card["actions"][0]["url"].endswith("/agent-x-answers") and "pytest -q" in card["message"]
        # A plan to approve travels with its card: it is never approved unseen.
        from sim_gui.task_queue import plan_text
        assert plan_text({"plan": "1. Read data.csv\n2. Write count.py"}) == "1. Read data.csv\n2. Write count.py"
        assert plan_text({"plan": "x" * 3000}).endswith("… (+200)") and plan_text({}) == ""
        channel_id = bridge.settings.values["notify_channels"][0]["id"]
        bridge.channels.received.emit((channel_id, Reply(key=key, token=token, value="maybe")))  # not one of its answers
        # The key alone, or with a wrong token, approves nothing: it could be guessed.
        bridge.channels.received.emit((channel_id, Reply(key=key, value="y")))
        bridge.channels.received.emit((channel_id, Reply(key=key, token="guess", value="y")))
        assert not [row for row in process.written if row.get("type") == "answer"]
        bridge.channels.received.emit((channel_id, Reply(key=key, token=token, value="y")))
        assert [row for row in process.written if row.get("type") == "answer"] == [{"type": "answer", "id": "q1", "value": "y"}]
        assert session["messages"][-1]["blocks"][-1]["key"] == "channelApprovedNotice"
        # A second press, once the card is answered, is never applied.
        bridge.channels.received.emit((channel_id, Reply(key=key, token=token, value="n")))
        assert len([row for row in process.written if row.get("type") == "answer"]) == 1
        assert not bridge.channels.cards and not bridge.channels.listeners
    finally:
        bridge.close()


def test_words_answer_the_agents_question_from_matrix(tmp_path, server):
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    sid = session["id"]
    bridge.processes[sid] = process = FakeProcess()
    try:
        bridge.channels.save({"kind": "matrix", "name": "Element", "events": ["question"],
                              "config": {"homeserver": server.url, "room": "!room:example.org", "answers": True,
                                         "allowed": "@me:example.org"}, "secrets": {"token": "mx"}})
        bridge.window_focused = False
        bridge.receive(sid, {"type": "question", "payload": {"id": "q2", "kind": "text", "message": "Which database?",
                                                             "options": ["Postgres", "SQLite"]}})
        spin_until(app, lambda: bridge.channels.refs, timeout=10)
        channel_id = bridge.settings.values["notify_channels"][0]["id"]
        sent = next(body(row) for row in server.seen if row["method"] == "PUT")
        assert "1. Postgres" in sent["body"] and "2. SQLite" in sent["body"]
        bridge.channels.received.emit((channel_id, Reply(text="2", ref="$event1", sender="@me:example.org")))
        assert {"type": "answer", "id": "q2", "value": "SQLite"} in process.written
        assert session["messages"][-1]["blocks"][-1]["key"] == "channelAnswered"
    finally:
        bridge.close()


def test_the_agents_message_and_a_finished_turn_reach_the_channels(tmp_path, server):
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    sid = session["id"]
    bridge.processes[sid] = process = FakeProcess()
    try:
        bridge.channels.save({"kind": "webhook", "name": "Mine", "events": ["agent", "finished"],
                              "secrets": {"url": server.url + "/hook"}})
        bridge.receive(sid, {"type": "notify_send", "payload": {"id": "n1", "text": "Deployed."}})
        assert process.written[-1]["value"] == {"ok": True, "channels": 1}
        bridge.window_focused = False
        bridge.receive(sid, {"type": "content", "payload": "All 12 tests pass."})
        bridge.receive(sid, {"type": "turn_finished"})
        spin_until(app, lambda: len([row for row in server.seen if row["path"] == "/hook"]) >= 2, timeout=10)
        # Each post goes out on its own thread: they may arrive in either order.
        hooks = {hook["event"]: hook for hook in (body(row) for row in server.seen if row["path"] == "/hook")}
        assert hooks["agent"]["text"] == "Deployed."
        assert "All 12 tests pass." in hooks["finished"]["text"]
    finally:
        bridge.close()


def test_a_channel_is_added_from_the_settings_page():
    """Settings -> Notifications: the service's own fields, its secret sent once, two-way marked."""
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page
    from test_console_stats_page import wait_call

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="settings"]').first.click()
            page.locator('[data-action="settings-tab"][data-tab="notifications"]').click()
            root = page.locator("#channels-root")
            expect(root).to_contain_text("Каналов пока нет")
            root.locator('[data-action="channel-add"]').click()
            root.locator("[data-channel-kind]").select_option("ntfy")
            expect(root.locator('[data-channel-field="server"]')).to_have_value("https://ntfy.sh")
            root.locator('[data-channel-field="topic"]').fill("agent-x7k2")
            root.locator('[data-channel-secret="token"]').fill("tk_secret")
            root.locator('[data-channel-event="failed"]').check()
            root.locator('[data-action="channel-save"]').click()
            saved = wait_call(page, "channel_save")
            assert saved["kind"] == "ntfy" and saved["config"]["topic"] == "agent-x7k2" and saved["config"]["answers"] is True
            assert saved["secrets"] == {"token": "tk_secret"} and "failed" in saved["events"]
            row = root.locator(".channel-row")
            expect(row).to_contain_text("ntfy")
            expect(row.locator(".channel-badge.two-way")).to_be_visible()
            # The secret never comes back into the form: only that it is saved.
            row.locator('[data-action="channel-edit"]').click()
            expect(root.locator('[data-channel-secret="token"]')).to_have_value("")
            expect(root.locator('[data-channel-clear="token"]')).to_have_count(1)
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_no_channel_or_webhook_secret_reaches_an_engine(tmp_path):
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        bridge.channels.save({"kind": "slack", "name": "Team", "events": ["finished"],
                              "secrets": {"url": "https://hooks.slack.com/services/T/B/engine-must-not-see"}})
        made = bridge.webhooks.save({"name": "Hook", "project": str(tmp_path)})
        options = bridge.worker_options()
        text = json.dumps(options)
        assert "engine-must-not-see" not in text and made["token"] not in text
        assert not {key for key in options if key.startswith("protected_")}
        assert not {"notify_channels", "webhook_hooks", "schemes", "webhooks_host"} & set(options)
    finally:
        bridge.close()


def test_an_approval_card_is_the_engines_own_in_the_interface_language(tmp_path):
    """The engine writes approvals in the interface's language; a phone gets its card and the diff."""
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        sent = []
        bridge.channels.wanting = lambda event: [{"id": "phone"}]
        bridge.channels.send = lambda row, note, card=False: sent.append(note)
        bridge.channels.start_listener = lambda row: None
        question = {"id": "q1", "kind": "tool_confirm", "call": {"name": "edit_file", "args": {"path": "x.py"}},
                    "view": {"title": "Change a file (diff)", "rows": [["Tool", "edit_file"]],
                             "notes": ["Change the file: x.py", "--- a/x.py", "+++ b/x.py", "+fixed"]}}
        bridge.channels.ask(session, question)
        lines = sent[0].text.splitlines()
        assert "Change a file (diff)" in lines and "Tool: edit_file" in lines
        assert {"--- a/x.py", "+++ b/x.py", "+fixed"} <= set(lines) and "Change the file: x.py" not in lines
    finally:
        bridge.close()


def test_a_card_about_another_device_is_only_told_of(tmp_path):
    """A command on the user's other devices is allowed at the computer alone: no buttons, and no reply counts."""
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        sent = []
        bridge.channels.wanting = lambda event: [{"id": "phone"}]
        bridge.channels.send = lambda row, note, card=False: sent.append((note, card))
        bridge.channels.ask(session, {"id": "q1", "kind": "machine", "view": {"title": "Run this command on your devices?", "rows": [["$", "reboot"], ["Devices", "web1"]]}})
        (note, card), = sent
        assert card is False and "$: reboot" in note.text and "Devices: web1" in note.text and "at the computer" in note.text
        assert not bridge.channels.cards
    finally:
        bridge.close()


def test_the_pages_desktop_notifications_go_out_as_the_apps_own(tmp_path):
    """Settings -> Notifications: the app shows them (its tray, with its name and logo), not the
    browser; without a tray the page falls back to the browser's own."""
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    responses, shown = [], []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        request = {"method": "desktop_notify", "args": {"title": "Finished: Parser", "body": "All tests pass.", "id": session["id"]}}
        bridge.request(json.dumps({"id": "n0", **request}))
        assert responses[-1]["result"] == {"shown": False}
        bridge.notifier = lambda title, body, chat: shown.append((title, body, chat)) or True
        bridge.request(json.dumps({"id": "n1", **request}))
        assert responses[-1]["result"] == {"shown": True}
        assert shown == [("Finished: Parser", "All tests pass.", session["id"])]
    finally:
        bridge.close()


def test_ntfy_takes_answers_only_when_switched_on_and_on_ntfy_sh_only_with_a_token():
    """On the public ntfy.sh anyone who knows a topic can publish to it: approvals from there need an
    access token. The answers switch is the channel's own say."""
    def channel(secret=None, **config):
        return services.NtfyChannel({"topic": "agent-x", "answers": True, **config}, {"token": secret} if secret else {})
    assert not channel(server="https://ntfy.sh").can_answer()
    assert channel("tk_1", server="https://ntfy.sh").can_answer()
    assert channel(server="https://push.example.org").can_answer()  # a server of one's own
    assert not channel(server="https://push.example.org", answers=False).can_answer()
