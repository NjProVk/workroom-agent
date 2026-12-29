"""The page for a phone on the local network (Settings -> Phone): a server of the app's own,
a phone let in by a pairing code, the chats and their approvals from the phone."""
from __future__ import annotations

import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading

import pytest

from sim_gui import phone
from sim_gui.services import qr
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until


def mark(rows) -> str:
    return hashlib.sha1("\n".join("".join("1" if cell else "0" for cell in row) for row in rows).encode()).hexdigest()


def test_the_qr_code_of_an_address_is_made_without_a_package():
    rows = qr.matrix("http://192.168.1.20:8765/")
    size = len(rows)
    assert size == 25 and all(len(row) == size for row in rows)  # version 2 holds an address of this length
    # The three corner marks, the timing lines between them and the one module that is always dark.
    finder = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        assert ["".join("1" if rows[top + y][left + x] else "0" for x in range(7)) for y in range(7)] == finder
    assert all(rows[6][x] == (x % 2 == 0) for x in range(8, size - 8)) and all(rows[y][6] == (y % 2 == 0) for y in range(8, size - 8))
    assert rows[size - 8][8] is True
    # Checked module by module against a reference encoder for codes filled to their capacity
    # (versions 1 to 15, every mask); these marks keep that true.
    full3 = "".join(chr(33 + (index * 7 + 3) % 90) for index in range(42))
    full7 = "".join(chr(33 + (index * 7 + 7) % 90) for index in range(122))
    assert (len(qr.matrix(full3)), len(qr.matrix(full7))) == (29, 45)
    assert mark(qr.matrix(full3, 2)) == "ee8aa920177658dd0f503bf84ba368413f49afa6"
    assert mark(qr.matrix(full7, 5)) == "acb24c47d7c1f5500954401b16d23dde2a4ea765"
    full15 = "".join(chr(33 + (index * 7 + 15) % 90) for index in range(412))
    assert mark(qr.matrix(full15, 3)) == "3e6a97b936e307fb5bed2834066eb537b653981c"
    assert mark(rows) == "3dbb01b6acfb1fd7478223024e1782fcf20a2e2f"
    # The eight masks of one text differ, and the one chosen by itself is one of them.
    masks = {mark(qr.matrix("http://10.0.0.5:8765/", mask)) for mask in range(8)}
    assert len(masks) == 8 and mark(qr.matrix("http://10.0.0.5:8765/")) in masks
    assert (len(qr.matrix("x" * 213)), len(qr.matrix("x" * 412))) == (57, 77)
    with pytest.raises(ValueError, match="too long"):
        qr.matrix("x" * 413)
    # Reed-Solomon: the known check bytes of a known block.
    assert qr.correction([32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17], 10) == [196, 35, 39, 119, 235, 215, 231, 226, 93, 23]


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def phone_app(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "ru"})
    port = free_port()
    bridge.update_configuration({"phone_page": True, "phone_port": port})
    assert bridge.phone.httpd is not None, bridge.phone.error

    def call(method, path, body=None, cookie="", headers=None):
        box = {}

        def work():
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            sent = {"X-Workroom": "1", **({"Cookie": cookie} if cookie else {}), **(headers or {})}
            if body is not None:
                sent["Content-Type"] = "application/json"
            connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=sent)
            response = connection.getresponse()
            raw = response.read()
            box.update(status=response.status, headers={name.lower(): value for name, value in response.getheaders()}, raw=raw)
            try:
                box["json"] = json.loads(raw)
            except ValueError:
                box["json"] = None
            connection.close()
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        spin_until(app, lambda: not thread.is_alive(), timeout=40)
        return box

    def pair():
        bridge.phone.tries.clear()
        code = bridge.phone.action({"action": "code"})["code"]
        reply = call("POST", "/api/pair", {"code": code}, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/UQ1A) Chrome/120 Mobile"})
        assert reply["status"] == 200, reply
        return reply["headers"]["set-cookie"].split(";")[0]
    yield app, bridge, session, port, call, pair
    bridge.close()


def test_the_page_is_served_with_its_own_rules_and_asks_for_a_paired_phone(phone_app):
    app, bridge, session, port, call, pair = phone_app
    page = call("GET", "/")
    assert page["status"] == 200 and b"phone.js" in page["raw"] and page["headers"]["content-type"].startswith("text/html")
    policy = page["headers"]["content-security-policy"]
    assert "default-src 'none'" in policy and "script-src 'self'" in policy and "unsafe" not in policy
    assert page["headers"]["x-frame-options"] == "DENY" and page["headers"]["cache-control"] == "no-store"
    assert call("GET", "/phone.js")["status"] == 200 and call("GET", "/phone.css")["headers"]["content-type"].startswith("text/css")
    assert call("GET", "/styles.css")["status"] == 404 and call("GET", "/../settings.json")["status"] == 404
    # The app's logo for the tab and the home screen: a phone that asks for its icon finds one.
    icon = call("GET", "/icon.png")
    assert icon["status"] == 200 and icon["headers"]["content-type"] == "image/png" and icon["raw"].startswith(b"\x89PNG")
    assert b'rel="icon" href="icon.png"' in page["raw"] and b'rel="apple-touch-icon"' in page["raw"]
    # Before pairing the page gets its words, in the app's language, and nothing of the chats.
    state = call("GET", "/api/state")["json"]
    assert state["paired"] is False and state["language"] == "ru" and state["texts"]["phoneChats"] == "Чаты" and state["texts"]["changes"] == "Изменения"
    assert not [key for key in state["texts"] if key.startswith(("mobile", "queue", "secret"))]
    for path in ("/api/chats", "/api/chat?id=" + session["id"], "/api/changes?id=" + session["id"]):
        assert call("GET", path)["status"] == 401
    assert call("POST", "/api/send", {"id": session["id"], "text": "hello"})["status"] == 401
    assert session["messages"][-1]["text"] == "fix the parser"
    # A request that names another site's address, or a form of another site, is refused.
    assert call("GET", "/api/state", headers={"Host": "evil.example"})["status"] == 403
    assert call("GET", "/", headers={"Host": "evil.example:%d" % port})["status"] == 403
    assert call("POST", "/api/pair", {"code": "000000"}, headers={"X-Workroom": "0"})["status"] == 403
    assert call("GET", "/api/state", headers={"Host": "localhost:%d" % port})["status"] == 200
    # What Settings shows: the address, its QR code, no code until one is asked for.
    view = bridge.phone.action({"action": "state"})
    assert view["running"] is True and view["port"] == port and view["code"] == "" and view["devices"] == []
    if view["url"]:
        assert view["url"].endswith(f":{port}/") and len(view["qr"]) == len(view["qr"][0]) >= 21 and set("".join(view["qr"])) == {"0", "1"}


def test_a_phone_is_let_in_by_a_code_good_for_one_phone_and_a_few_tries(phone_app):
    app, bridge, session, port, call, pair = phone_app
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    assert call("POST", "/api/pair", {"code": "123456"})["status"] == 403  # no code was shown yet
    view = bridge.phone.action({"action": "code"})
    code = view["code"]
    assert len(code) == 6 and code.isdigit() and 290 < view["code_until"] - __import__("time").time() <= 300
    wrong = f"{(int(code) + 1) % 10 ** 6:06d}"
    for _ in range(phone.CODE_TRIES):
        reply = call("POST", "/api/pair", {"code": wrong})
        assert reply["status"] == 403 and "set-cookie" not in reply["headers"]
    # Five wrong tries: the code is dead, even when typed right.
    assert call("POST", "/api/pair", {"code": code})["status"] == 403 and bridge.phone.action({"action": "state"})["code"] == ""
    # More tries than a minute allows are not even looked at.
    for _ in range(3):
        call("POST", "/api/pair", {"code": wrong})
    assert call("POST", "/api/pair", {"code": wrong})["status"] == 429
    bridge.phone.tries.clear()
    code = bridge.phone.action({"action": "code"})["code"]
    agent = "Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/UQ1A.240205) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
    reply = call("POST", "/api/pair", {"code": f"{code[:3]} {code[3:]}"}, headers={"User-Agent": agent})  # typed with a space, as it is shown
    assert reply["status"] == 200 and reply["json"] == {"ok": True, "device": "Pixel 8"}
    cookie = reply["headers"]["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and cookie.startswith(phone.COOKIE + "=")
    key = cookie.split(";")[0]
    # The app keeps the key's hash, never the key; Settings shows the phone, and hears of it at once.
    kept = bridge.settings.values["protected_phone_devices"]
    secret = key.split("=", 1)[1].split(".", 1)[1]
    assert len(kept) == 1 and kept[0]["name"] == "Pixel 8" and kept[0]["hash"] == hashlib.sha256(secret.encode()).hexdigest() and secret not in json.dumps(kept)
    assert "protected_phone_devices" not in bridge.settings.public() and "phone_devices" not in bridge.settings.public()
    assert [row["payload"]["devices"][0]["name"] for row in events if row["type"] == "phone"] == ["Pixel 8"]
    assert set(bridge.phone.action({"action": "state"})["devices"][0]) == {"id", "name", "added", "seen"}
    # One phone per code: a second phone needs a code of its own.
    assert call("POST", "/api/pair", {"code": code})["status"] == 403
    assert call("GET", "/api/state", cookie=key)["json"]["paired"] is True
    assert call("GET", "/api/chats", cookie=key)["status"] == 200
    assert call("GET", "/api/chats", cookie=key[:-2] + "xx")["status"] == 401  # a key that is not the phone's
    # Access taken back on the computer: the phone's key opens nothing any more.
    assert bridge.phone.action({"action": "revoke", "id": kept[0]["id"]})["devices"] == []
    assert call("GET", "/api/chats", cookie=key)["status"] == 401
    # A phone can leave by itself too.
    key = pair()
    left = call("POST", "/api/forget", {}, cookie=key)
    assert left["status"] == 200 and "Max-Age=0" in left["headers"]["set-cookie"] and bridge.settings.values["protected_phone_devices"] == []
    assert phone.device_name("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)") == "iPhone"
    assert phone.device_name("Mozilla/5.0 (Windows NT 10.0; Win64; x64)") == "Windows" and phone.device_name("") == "Browser"
    assert isinstance(phone.addresses(), list) and "127.0.0.1" not in phone.addresses()


def test_a_phone_sees_the_chats_answers_an_approval_writes_and_stops(phone_app):
    app, bridge, session, port, call, pair = phone_app
    key, sid = pair(), session["id"]

    class Engine(FakeProcess):
        stopped = 0

        def stop_turn(self):
            self.stopped += 1
    process = Engine()
    bridge.processes[sid] = process
    session["status"] = "running"
    bridge.receive(sid, {"type": "tool_call", "payload": {"name": "read_file", "args": {"path": str(bridge.settings.directory / "parser.py")}, "call_id": "a"}})
    bridge.receive(sid, {"type": "tool_result", "payload": {"name": "read_file", "call_id": "a", "content": "ok"}})
    bridge.receive(sid, {"type": "tool_call", "payload": {"name": "run_command", "args": {"command": "git push origin review"}, "call_id": "b"}})
    bridge.receive(sid, {"type": "question", "payload": {"id": "q1", "kind": "confirm", "message": "Run?", "view": {
        "title": "Разрешить команду?", "rows": [["Команда", "git push origin review"]], "notes": ["Отправит ветку."], "options": {}}}})
    listed = call("GET", "/api/chats", cookie=key)["json"]
    assert listed["view_only"] is False and [(row["title"], row["state"], row["question"]) for row in listed["chats"]] == [("Parser fix", "waiting", "Разрешить команду?")]
    chat = call("GET", "/api/chat?id=" + sid, cookie=key)["json"]
    assert chat["state"] == "waiting" and chat["asked"] == "fix the parser"
    assert chat["steps"] == [{"name": "read_file", "target": "parser.py", "state": "done"}, {"name": "run_command", "target": "git push origin review", "state": "running"}]
    assert chat["question"]["kind"] == "approval" and chat["question"]["rows"] == [["Команда", "git push origin review"]] and chat["question"]["notes"] == ["Отправит ветку."]
    assert chat["question"]["plan"] == ""
    # A plan to approve comes as it is written, not as facts of the card.
    session["question"] = {**session["question"], "plan": "1. Читать `data.csv`\n2. Написать count.py"}
    assert call("GET", "/api/chat?id=" + sid, cookie=key)["json"]["question"]["plan"] == "1. Читать `data.csv`\n2. Написать count.py"
    session["question"].pop("plan")
    # So does the change of an edit.
    session["question"]["view"]["diff"] = ["@@ -1 +1 @@", "-a: 1", "+a: 2"]
    assert call("GET", "/api/chat?id=" + sid, cookie=key)["json"]["question"]["diff"] == ["@@ -1 +1 @@", "-a: 1", "+a: 2"]
    session["question"]["view"].pop("diff")
    # The approval, answered from the phone: yes or no and nothing else; an old card answers nothing.
    assert call("POST", "/api/answer", {"id": sid, "question": "q1", "value": "always"}, cookie=key)["status"] == 400
    assert call("POST", "/api/answer", {"id": sid, "question": "old", "value": "y"}, cookie=key)["json"]["error"] == "Этот вопрос уже закрыт."
    assert call("POST", "/api/answer", {"id": sid, "question": "q1", "value": "y"}, cookie=key)["status"] == 200
    assert process.written[-1] == {"type": "answer", "id": "q1", "value": "y"}
    bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q1"}})
    # A message from the phone reaches the working agent like one typed at the computer.
    visible = bridge.visible
    assert call("POST", "/api/send", {"id": sid, "text": "и запусти тесты"}, cookie=key)["status"] == 200
    assert process.written[-1]["type"] == "inject" and process.written[-1]["text"] == "и запусти тесты" and bridge.visible == visible
    assert call("POST", "/api/send", {"id": sid, "text": "/compact"}, cookie=key)["status"] == 400
    assert call("POST", "/api/send", {"id": sid, "text": " "}, cookie=key)["status"] == 400
    assert call("POST", "/api/send", {"id": "nope", "text": "x"}, cookie=key)["json"]["error"] == "Этого чата больше нет."
    assert call("POST", "/api/stop", {"id": sid}, cookie=key)["status"] == 200 and process.stopped == 1
    # The answer, once written: its end, and the turn's state.
    bridge.receive(sid, {"type": "tool_result", "payload": {"name": "run_command", "call_id": "b", "content": "pushed"}})
    bridge.receive(sid, {"type": "content", "payload": "Ветка отправлена."})
    bridge.receive(sid, {"type": "turn_finished"})
    chat = call("GET", "/api/chat?id=" + sid, cookie=key)["json"]
    assert chat["state"] == "done" and chat["answer"] == "Ветка отправлена." and chat["question"] is None and chat["can_revert"] is False
    # Set to look only: every change from a phone is refused, and the page is told so.
    bridge.update_configuration({"phone_view_only": True})
    assert call("GET", "/api/chat?id=" + sid, cookie=key)["json"]["view_only"] is True
    count = len(session["messages"])
    for name, body in (("send", {"id": sid, "text": "x"}), ("stop", {"id": sid}), ("answer", {"id": sid, "question": "q", "value": "y"}), ("revert", {"id": sid})):
        refused = call("POST", "/api/" + name, body, cookie=key)
        assert refused["status"] == 403 and "только просмотр" in refused["json"]["error"]
    assert len(session["messages"]) == count and process.stopped == 1
    assert call("POST", "/api/forget", {}, cookie=key)["status"] == 200  # leaving is still the phone's own


def test_a_stopped_turn_reads_as_stopped_and_its_steps_by_their_names(phone_app):
    """A turn the user stopped is not "done", and its answer is not the engine's note for its
    memory; the planning step is named as the window names it."""
    app, bridge, session, port, call, pair = phone_app
    key, sid = pair(), session["id"]
    bridge.processes[sid] = FakeProcess()
    session["status"] = "running"
    bridge.receive(sid, {"type": "tool_call", "payload": {"name": "planning", "args": {}, "call_id": "plan-1"}})
    bridge.receive(sid, {"type": "tool_result", "payload": {"name": "planning", "call_id": "plan-1", "content": "<plan>write it</plan>"}})
    bridge.receive(sid, {"type": "thinking", "payload": "A long story: the keeper, the storm"})
    note = "Task completed.\n\n[Interrupted by user — partial results kept in memory.]"
    bridge.receive(sid, {"type": "cancelled", "payload": note})
    bridge.receive(sid, {"type": "done", "payload": note})
    bridge.receive(sid, {"type": "turn_finished"})
    answer = session["messages"][-1]
    assert answer["cancelled"] and not [block for block in answer["blocks"] if block["type"] == "content"]
    chat = call("GET", "/api/chat?id=" + sid, cookie=key)["json"]
    assert chat["state"] == "stopped" and chat["answer"] == "" and chat["steps"] == [{"name": "Планирование", "target": "", "state": "done"}]
    assert [row["state"] for row in call("GET", "/api/chats", cookie=key)["json"]["chats"]] == ["stopped"]
    assert call("GET", "/api/state", cookie=key)["json"]["texts"]["phoneState_stopped"] == "остановлено"


def test_a_phone_sees_the_changes_and_puts_a_turns_files_back(phone_app):
    app, bridge, session, port, call, pair = phone_app
    key, sid = pair(), session["id"]
    project = bridge.sessions[sid]["project"]
    from pathlib import Path
    from sim_gui.services.changes import ChangeTracker
    from sim_gui.services.turns import digest
    cart = Path(project) / "cart.py"
    cart.write_text("def total(p):\n    return sum(p)\n", encoding="utf-8")
    runtime = bridge.settings.directory / "runtime" / sid
    ChangeTracker(project, runtime)  # the chat's baseline: what the project was when it began
    backup = runtime / "core" / "file-history" / "cart.py.1"
    backup.parent.mkdir(parents=True)
    backup.write_bytes(cart.read_bytes())
    cart.write_text("def total(p, d=0):\n    return sum(p) - d\n", encoding="utf-8")
    (Path(project) / "test_cart.py").write_text("def test_discount():\n    assert True\n", encoding="utf-8")
    session["messages"].append({"id": "a1", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Done."}],
                                "turn_files": [{"path": str(cart), "backup": str(backup), "after_hash": digest(cart.read_bytes())}]})
    changes = call("GET", "/api/changes?id=" + sid, cookie=key)["json"]
    by_path = {row["path"]: row for row in changes["files"]}
    assert changes["count"] == 2 and set(by_path) == {"cart.py", "test_cart.py"}
    assert (by_path["cart.py"]["status"], by_path["test_cart.py"]["status"]) == ("M", "A")
    assert "-def total(p):" in by_path["cart.py"]["lines"] and "+def total(p, d=0):" in by_path["cart.py"]["lines"]
    assert not [line for line in by_path["cart.py"]["lines"] if line.startswith(("---", "+++"))]
    chat = call("GET", "/api/chat?id=" + sid, cookie=key)["json"]
    assert chat["files"] == 1 and chat["can_revert"] is True and chat["answer_id"] == "a1"
    # The phone showed another turn than the last one (a turn ended meanwhile): nothing is undone unseen.
    stale = call("POST", "/api/revert", {"id": sid, "turn": "a0"}, cookie=key)
    assert stale["status"] == 400 and cart.read_text(encoding="utf-8") == "def total(p, d=0):\n    return sum(p) - d\n"
    # Put back from the phone: the file is as it was before the turn; a second time there is nothing left.
    assert call("POST", "/api/revert", {"id": sid, "turn": "a1"}, cookie=key)["status"] == 200
    assert cart.read_text(encoding="utf-8") == "def total(p):\n    return sum(p)\n"
    # The chat says which files went back; there is nothing more to put back.
    chat = call("GET", "/api/chat?id=" + sid, cookie=key)["json"]
    assert chat["reverted"] == "cart.py" and chat["can_revert"] is False and chat["state"] == "done"
    again = call("POST", "/api/revert", {"id": sid}, cookie=key)
    assert again["status"] == 400 and again["json"]["error"] == "Последний ход не менял файлов."
    assert call("GET", "/api/changes?id=nope", cookie=key)["status"] == 400


def test_the_server_follows_the_settings_and_stops_with_them(phone_app):
    app, bridge, session, port, call, pair = phone_app
    key = pair()
    other = free_port()
    bridge.update_configuration({"phone_port": other})  # moved to another port
    assert bridge.phone.httpd.server_address[1] == other
    with pytest.raises(OSError):
        http.client.HTTPConnection("127.0.0.1", port, timeout=3).request("GET", "/")
    # Switched off: nothing listens, the code is gone, the phones let in are remembered for the next time.
    bridge.phone.action({"action": "code"})
    bridge.update_configuration({"phone_page": False})
    assert bridge.phone.httpd is None and bridge.phone.code is None and len(bridge.settings.values["protected_phone_devices"]) == 1
    with pytest.raises(OSError):
        http.client.HTTPConnection("127.0.0.1", other, timeout=3).request("GET", "/")
    with pytest.raises(ValueError):
        bridge.phone.action({"action": "code"})
    # The switch and the port travel in no settings file: a server other devices reach is opened here by hand.
    from sim_gui.services import settings_transfer
    exported = settings_transfer.export(bridge.settings.values, bridge.settings.defaults(), "1")["settings"]
    assert not [name for name in exported if "phone" in name and name != "phone_view_only"]


@pytest.mark.parametrize("which", ["phone", "webhooks"])
def test_a_port_another_program_answers_at_is_not_taken_for_ones_own(tmp_path, monkeypatch, which):
    """Windows gives one port to two programs that ask for it as Python's own servers do: the app said "it works", and the
    other one answered at its address."""
    monkeypatch.setattr(phone, "HOST", "127.0.0.1")
    _app, bridge, _chat = bridge_with_chat(tmp_path, {"language": "ru"})
    stranger = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = stranger.server_address[1]
    server = getattr(bridge, which)
    state = lambda: bridge.phone.view() if which == "phone" else bridge.webhooks.public()
    try:
        if which == "phone":
            bridge.update_configuration({"phone_page": True, "phone_port": port})
        else:
            server.configure({"enabled": True, "port": port})
        assert server.httpd is None and state()["running"] is False
        assert state()["error"] == f"Порт {port} уже занят. Выбери другой номер порта"
        stranger.server_close()  # it has ended: the same port is the app's now, and nobody else's
        server.apply()
        assert state()["running"] is True and state()["error"] == ""
        with pytest.raises(OSError):
            ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)
    finally:
        stranger.server_close()
        bridge.close()


def test_a_phone_starts_the_server_a_message_waits_for(phone_app, monkeypatch):
    app, bridge, session, port, call, pair = phone_app
    key, sid, did = pair(), session["id"], []
    session.update(status="idle", server={"state": "off", "id": "qwen", "name": "Qwen", "address": "127.0.0.1:8080", "url": "http://127.0.0.1:8080/v1", "since": 5.0, "held": True})
    monkeypatch.setattr(bridge.server_wait, "action", lambda args: did.append(args) or {"ok": True})
    assert [(row["state"], row["question"]) for row in call("GET", "/api/chats", cookie=key)["json"]["chats"]] == [("waiting", "Сервер «Qwen» не запущен")]
    card = call("GET", "/api/chat?id=" + sid, cookie=key)["json"]["question"]
    assert card["kind"] == "choice" and card["options"] == ["Запустить и отправить", "Не отправлять"] and "уйдёт само" in card["notes"][0]
    assert call("POST", "/api/answer", {"id": sid, "question": card["id"], "value": "anything else"}, cookie=key)["status"] != 200 and did == []
    assert call("POST", "/api/answer", {"id": sid, "question": card["id"], "value": card["options"][0]}, cookie=key)["status"] == 200
    assert did == [{"id": sid, "action": "start"}]
    session["server"]["state"] = "starting"
    assert call("GET", "/api/chats", cookie=key)["json"]["chats"][0]["state"] == "working"
