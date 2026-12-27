"""The trash and daily copies, search through chats, Markdown/HTML export and Telegram notifications."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

import pytest

from sim_gui.services import export, notifications, search
from sim_gui.services.settings import Settings
from sim_gui.services.store import Store, backup_sessions

TOKEN = "123456789:" + "A" * 35


def chat(identifier, title, messages, **extra):
    return {"id": identifier, "title": title, "project": "F:/work/atlas", "created": "2026-11-20T10:00:00+00:00",
            "updated": "2026-11-21T10:00:00+00:00", "messages": messages, "status": "idle", "stats": {}, "options": {}, **extra}


def test_a_deleted_chat_waits_in_the_trash_and_comes_back_with_its_draft(tmp_path):
    store = Store(tmp_path)
    store.save(chat("a", "Parser", [{"id": "m1", "role": "user", "text": "fix the parser"}]))
    store.save(chat("b", "Other", []))
    store.save_draft("a", {"text": "unsent words", "attachments": []})
    store.trash("a")
    assert [row["id"] for row in store.list()] == ["b"] and "a" not in store.drafts()
    assert [(row["id"], row["title"], row["messages"]) for row in store.trashed()] == [("a", "Parser", 1)]
    session = store.restore("a")
    assert session["messages"][0]["text"] == "fix the parser" and session["status"] == "idle"
    assert {row["id"] for row in store.list()} == {"a", "b"} and store.drafts()["a"]["text"] == "unsent words"
    assert store.trashed() == []
    with pytest.raises(ValueError):
        store.restore("a")
    store.close()


def test_the_trash_forgets_only_what_is_old_enough(tmp_path):
    store = Store(tmp_path)
    for identifier in ("old", "new"):
        store.save(chat(identifier, identifier, []))
        store.trash(identifier)
    old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    store.connection.execute("UPDATE trash SET deleted=? WHERE id='old'", (old,))
    store.connection.commit()
    assert list(store.purge(older_than_days=30)) == ["old"]
    assert [row["id"] for row in store.trashed()] == ["new"]
    assert list(store.purge("new")) == ["new"] and store.trashed() == []
    store.close()


def test_one_copy_a_day_is_kept_and_its_chats_can_be_read(tmp_path):
    store = Store(tmp_path)
    store.save(chat("a", "Kept", [{"id": "m1", "role": "user", "text": "hello"}]))
    store.save(chat("gone", "Deleted later", []))
    store.trash("gone")
    folder = tmp_path / "backups"
    for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
        (folder / f"sessions-{day}.sqlite3").parent.mkdir(exist_ok=True)
        (folder / f"sessions-{day}.sqlite3").write_bytes(b"old")
    made = store.backup(folder, keep=2)
    assert made is not None and made.name == f"sessions-{datetime.now():%Y-%m-%d}.sqlite3"
    assert store.backup(folder, keep=2) is None  # once a day
    assert sorted(path.name for path in folder.iterdir()) == ["sessions-2026-01-03.sqlite3", made.name]
    assert {row["id"] for row in backup_sessions(made)} == {"a", "gone"}  # trashed chats are in the copy too
    assert store.backup(folder, keep=0) is None
    store.close()


def test_search_finds_words_in_messages_tool_calls_and_subagents():
    sessions = [
        chat("one", "Build", [
            {"id": "u1", "role": "user", "text": "Почини сборку парсера, пожалуйста"},
            {"id": "a1", "role": "assistant", "blocks": [
                {"type": "tool", "name": "run_command", "args": {"cmd_command": "pytest -q tests/test_parser.py"},
                 "result": "3 failed: ParserError in module_7", "state": "error"},
                {"type": "content", "text": "Нашёл ошибку в module_7."}]}],
             subagents={"sa1": {"name": "Reviewer", "messages": [
                 {"id": "s1", "role": "assistant", "blocks": [{"type": "content", "text": "module_7 looks fine now"}]}]}}),
        chat("two", "Docs", [{"id": "u2", "role": "user", "text": "write the README"}], updated="2026-11-22T10:00:00+00:00"),
    ]
    found = search.search(sessions, "MODULE_7")
    kinds = [(row["session_id"], row["message_id"], row["kind"], row["agent_id"]) for row in found["results"]]
    assert kinds == [("one", "a1", "tool", ""), ("one", "s1", "assistant", "sa1")]
    assert found["results"][0]["tool"] == "run_command" and "module_7" in found["results"][0]["snippet"]
    # Every word must be in the same piece; case does not matter.
    assert [row["message_id"] for row in search.search(sessions, "сборку ПАРСЕРА")["results"]] == ["u1"]
    assert search.search(sessions, "сборку README")["results"] == []
    assert search.search(sessions, "x")["results"] == []  # too short to search
    many = [chat(f"c{index}", "", [{"id": f"m{n}", "role": "user", "text": "needle"} for n in range(10)]) for index in range(3)]
    result = search.search(many, "needle")
    assert len(result["results"]) == 3 * search.PER_CHAT and result["more"] and result["chats"] == 3


LABELS = export.labels_from(lambda key: {"exportCut": "(cut {count})", "exportUser": "User", "exportAgent": "Agent",
                                         "exportSteering": "User (while it worked)", "exportTool": "Tool"}.get(key, key))


def sample():
    return chat("x", "Fix <parser>", [
        {"id": "u1", "role": "user", "text": "Fix the parser", "attachments": [{"path": "src/parser.py"}], "images": []},
        {"id": "a1", "role": "assistant", "elapsed": 12, "blocks": [
            {"type": "thinking", "text": "Look at the tests first"},
            {"type": "tool", "name": "read_file", "args": {"path": "src/parser.py"}, "result": "code with ``` fence and <script>", "state": "done"},
            {"type": "content", "text": "**Fixed** the `parser`."},
            {"type": "notice", "key": "backgroundDone", "detail": "build · completed"}]},
        {"id": "s1", "role": "steering", "text": "also add a test"},
        {"id": "u2", "role": "user", "text": "[Background task done]", "automatic": True}])


def test_markdown_export_says_who_speaks_and_keeps_tool_output_inside_its_fence():
    text = export.to_markdown(sample(), LABELS)
    assert text.startswith("# Fix <parser>")
    assert "## 👤 User" in text and "## 🤖 Agent · 12" in text and "## 🗣 User (while it worked)" in text
    assert "## ⚙ exportAutomatic" in text and "`src/parser.py`" in text
    assert "<code>read_file</code>" in text and "````text\ncode with ``` fence and <script>\n````" in text
    assert "**Fixed** the `parser`." in text and '"path": "src/parser.py"' in text
    long = chat("y", "Long", [{"id": "a", "role": "assistant", "blocks": [{"type": "tool", "name": "t", "result": "z" * 25000}]}])
    assert f"(cut {25000 - export.TOOL_LIMIT})" in export.to_markdown(long, LABELS)


def test_html_export_escapes_everything_and_renders_markdown_offline():
    page = export.to_html(sample(), LABELS, "en")
    assert page.startswith("<!doctype html>") and '<html lang="en" dir="ltr">' in page
    assert "<title>Fix &lt;parser&gt;</title>" in page and "&lt;script&gt;" in page
    assert '<section class="msg user">' in page and '<section class="msg steering">' in page and '<section class="msg automatic">' in page
    assert '<div class="md text">**Fixed** the `parser`.</div>' in page  # raw until the bundled renderer runs
    assert "DOMPurify.sanitize(marked.parse(" in page and "marked" in page.split("<script>")[1][:2000]
    assert page.count("</script>") == 3  # the bundled libraries cannot close their tag early


class Telegram(BaseHTTPRequestHandler):
    calls = []
    reject_markup = False
    updates = []  # what getUpdates has to give

    def do_GET(self):
        from urllib.parse import parse_qs, urlsplit
        query = parse_qs(urlsplit(self.path).query)
        offset = int(query["offset"][0])
        Telegram.calls.append((self.path.split("?")[0], {"offset": offset}))
        if offset < 0:
            result = Telegram.updates[offset:]
        else:
            result = [row for row in Telegram.updates if row["update_id"] >= offset]
            if not result:
                import time as clock
                clock.sleep(0.1)  # a short stand-in for the long poll
        data = json.dumps({"ok": True, "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Telegram.calls.append((self.path, body))
        if Telegram.reject_markup and body.get("parse_mode"):
            answer = {"ok": False, "description": "Bad Request: can't parse entities: unclosed bold"}
        else:
            answer = {"ok": True, "result": {"message_id": 1}}
        data = json.dumps(answer).encode()
        self.send_response(200 if answer["ok"] else 400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


@pytest.fixture
def telegram():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Telegram)
    Telegram.calls, Telegram.reject_markup, Telegram.updates = [], False, []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_a_notification_goes_with_its_formatting_or_falls_back_to_plain_text(telegram):
    assert notifications.send(TOKEN, "42", "<b>Build</b> waits", "html", silent=True, api=telegram) == {"ok": True, "message_id": 1}
    path, body = Telegram.calls[-1]
    assert path == f"/bot{TOKEN}/sendMessage" and body["parse_mode"] == "HTML" and body["disable_notification"] is True
    assert body["chat_id"] == "42" and body["text"] == "<b>Build</b> waits"
    Telegram.reject_markup = True
    sent = notifications.send(TOKEN, "42", "*unclosed", "markdown", api=telegram)
    assert sent["ok"] and sent["plain"] and "parse" in sent["error"]
    assert "parse_mode" not in Telegram.calls[-1][1]
    assert notifications.send(TOKEN, "42", "x" * 5000, api=telegram)["ok"]
    assert len(Telegram.calls[-1][1]["text"]) <= notifications.LIMIT
    assert notifications.send(TOKEN, "42", "hi", "bbcode", api=telegram)["ok"] is False
    assert notifications.send("", "42", "hi", api=telegram)["ok"] is False


def update(number, chat, text, reply_to=None, by=None):
    message = {"message_id": 100 + number, "chat": {"id": chat}, "from": {"id": by or chat}, "text": text}
    if reply_to:
        message["reply_to_message"] = {"message_id": reply_to}
    return {"update_id": number, "message": message}


def test_replies_from_the_phone_are_heard_only_from_the_users_chat(telegram):
    import time as clock
    heard = []
    Telegram.updates = [update(1, 42, "old message, not an answer")]
    watcher = notifications.ReplyWatcher(heard.append, api=telegram, timeout=0)
    watcher.watch(TOKEN, "42")
    deadline = clock.monotonic() + 5
    while not any(call[1]["offset"] == 2 for call in Telegram.calls) and clock.monotonic() < deadline:
        clock.sleep(0.05)
    Telegram.updates += [update(2, 777, "a stranger"), update(3, 42, "PostgreSQL", reply_to=55),
                         {"update_id": 4, "message": {"chat": {"id": 42}, "photo": []}}, update(5, 42, "MySQL", reply_to=55, by=99)]
    while len(heard) < 2 and clock.monotonic() < deadline:
        clock.sleep(0.05)
    watcher.close()
    # In a group another member writes too: heard, and marked as not the user's own.
    assert heard == [{"text": "PostgreSQL", "message_id": 103, "reply_to": 55}, {"text": "MySQL", "message_id": 105, "reply_to": 55, "stranger": True}]
    assert Telegram.calls[0] == (f"/bot{TOKEN}/getUpdates", {"offset": -1})  # what came before is skipped


def test_the_bot_token_never_appears_in_an_error():
    failed = notifications.send(TOKEN, "42", "hello", api="http://127.0.0.1:9", timeout=2)
    assert failed["ok"] is False and TOKEN not in failed["error"] and "Telegram" in failed["error"]


def test_notification_settings_keep_the_token_out_of_sight(tmp_path):
    settings = Settings(tmp_path)
    settings.save({"telegram_token": TOKEN, "telegram_chat_id": "123456789", "notifications_enabled": True})
    public = settings.public()
    assert public["has_telegram_token"] and "protected_telegram_token" not in public and TOKEN not in json.dumps(public)
    assert TOKEN not in (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert settings.telegram_token() == TOKEN and settings.notifications_ready()
    assert Settings(tmp_path).telegram_token() == TOKEN  # survives a restart
    for bad in ({"telegram_chat_id": "my chat"}, {"telegram_token": "not-a-token"}, {"ask_user_timeout": 30},
                {"trash_days": 0}, {"backup_keep": 91}):
        with pytest.raises(ValueError):
            settings.save(bad)
    settings.save({"ask_user_timeout": 0})
    settings.save({"ask_user_timeout": 60, "telegram_chat_id": "@my_channel"})
    settings.save({"clear_telegram_token": True})
    assert not settings.public()["has_telegram_token"] and not settings.notifications_ready()


@pytest.mark.parametrize("text, line", [
    ("### What changed\n\n- **12 tests passed**\n- [x] the *parser* reads `old_files`", "What changed 12 tests passed the parser reads old_files"),
    ("See [the guide](docs/GUIDE.md) and ![a plan](x.png \"y\").", "See the guide and a plan."),
    ("> quoted\n>> twice\n\n---\n1. first\n2. second", "quoted twice 1. first 2. second"),
    ("| Name | Size |\n|---|---:|\n| a_b | 2 |", "Name · Size a_b · 2"),
    ("```python\ndef __init__(self, **options): return 2 * 3 * 4\n```", "def __init__(self, **options): return 2 * 3 * 4"),
    ("2 * 3 * 4, snake_case_name, __init__ and `**kwargs`", "2 * 3 * 4, snake_case_name, __init__ and **kwargs"),
    ("~~old~~ __new__ words", "old __new__ words"),
    ("", ""),
])
def test_a_bookmark_is_told_in_plain_words(text, line):
    from sim_gui.services.search import bare
    assert bare(text) == line
    assert bare(text, 10) == line[:10]
