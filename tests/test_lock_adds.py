"""Adding lines to a file closed to the models, unseen (sim_gui/engine/lock_adds.py): the user sees the lines on a card, the
model never sees what is in the file, and every byte that was there stays."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_locks_bypasses import CLOUD, ENV, PHRASE, Worker  # noqa: E402
from test_locks_worker import finish, moves, results, start  # noqa: E402
from test_worker_integration import api  # noqa: E402, F401 (fixture)

from agent_sim.core import permissions  # noqa: E402
from sim_gui.engine import lock_exit, lock_guard  # noqa: E402
from sim_gui.engine.lock_adds import Refused, joined, kind_of, lines_of, names_in  # noqa: E402
from sim_gui.services.locks import LockList  # noqa: E402

OWN = "http://127.0.0.1:8080/v1"


# The lines and the file -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name, kind", [
    (".env", "env"), (".env.local", "env"), ("prod.env", "env"), ("app.properties", "properties"), (".gitignore", "list"), ("words.txt", "list"),
    (".env.json", ""), (".env.gpg", ""), (".envrc", ""), ("keys.json", ""), ("app.yaml", ""), ("app.toml", ""), ("app.ini", ""), ("id_rsa", ""),
    ("server.pem", ""), ("authorized_keys", ""), ("run.sh", ""), (".npmrc", "")])
def test_only_a_file_of_plain_lines_is_added_to(name, kind):
    assert kind_of(name) == kind


@pytest.mark.parametrize("content, kind", [
    ("", "env"), ("\n \n", "env"), ("just words", "env"), ("1A=2", "env"), ("A=1\nand more", "env"), ('A="begun', "env"), ("A=1\nA=2", "env"),
    ("А=1", "env"),  # a Cyrillic letter that looks like a Latin one
    ("A=1\rB=2", "env"), ("A=1\x00", "env"), ("A=1\x1b[2K", "list"), ("A=safe\u202egnp.exe", "env"), ("a\u200bb", "list"), ("A=1\u2028B=2", "env"),
    ("A=" + "x" * 5000, "env"), ("\n".join(f"A{n}=1" for n in range(60)), "env"), ("a=1\\", "properties")])
def test_what_the_user_could_not_check_is_not_asked_about(content, kind):
    with pytest.raises(Refused):
        lines_of(content, kind)


def test_lines_are_taken_as_they_are():
    assert lines_of("\r\n# keys\r\nexport A=1  \r\n\r\n\r\nB='two words' # why\n", "env") == ["# keys", "export A=1", "", "B='two words' # why"]
    assert lines_of("dist/\n*.log", "list") == ["dist/", "*.log"] and lines_of("a.b: c", "properties") == ["a.b: c"]


@pytest.mark.parametrize("before, lines, after", [
    (b"", ["A=1"], b"A=1\n"),
    (b"X=1\n", ["A=1", "B=2"], b"X=1\nA=1\nB=2\n"),
    (b"X=1", ["A=1"], b"X=1\nA=1\n"),
    (b"X=1\r\nY=2", ["A=1"], b"X=1\r\nY=2\r\nA=1\r\n"),
    (b"\xef\xbb\xbfX=1\n", ["X=2"], b"\xef\xbb\xbfX=2\n"),
    ("X=ы\n".encode("cp1251"), ["A=1"], "X=ы\nA=1\n".encode("cp1251")),
    ("X=ы\n".encode("utf-16"), ["A=ю"], "X=ы\nA=ю\n".encode("utf-16")),
    # The last of two is the one that counts; what stands around it stays, its spaces too.
    (b"A=1\n\n  B = 2 \nA=3\nC=4\n", ["A=9", "D=5"], b"A=1\n\n  B = 2 \nA=9\nC=4\nD=5\n"),
    (b'KEY="one\r\ntwo # A=1\r\nthree"\r\nA=1\r\n', ["KEY=new"], b"KEY=new\r\nA=1\r\n"),
    (b"MSG=it's\nA=1\n", ["A=2"], b"MSG=it's\nA=2\n")])
def test_every_other_byte_stays(before, lines, after):
    assert joined(before, lines, "env") == after


def test_a_value_over_several_lines_is_one_value():
    assert names_in(b'A=1\nKEY="one\nB=2\n"\nexport C = 3\n#D=4\n', "env") == {"A", "KEY", "C"}
    assert names_in(b"a.b=1\\\n c=2\nd: 3\n", "properties") == {"a.b", "d"}
    assert joined(b"a.b=1\\\n c=2\nd: 3\n", ["a.b=5"], "properties") == b"a.b=5\nd: 3\n"


@pytest.mark.parametrize("before, lines", [
    (b"A\x00B=1\n", ["A=1"]), ("X=ы\n".encode("cp1251"), ["A=ю"]), (b"X=1\rY=2\r", ["A=1"])])
def test_a_file_that_would_be_spoilt_is_left_alone(before, lines):
    with pytest.raises(Refused):
        joined(before, lines, "env")
    with pytest.raises(Refused):
        joined(b"a=1\\\n", ["b=2"], "properties")  # the line would become a part of the value above


# At the agent's call -----------------------------------------------------------------------------------------------------
@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(lock_exit, "remote_host", lambda url, model: "")
    monkeypatch.setattr(permissions, "CLOSED", {"check": None, "add": None})
    monkeypatch.setattr(lock_guard, "CLOSED", permissions.CLOSED)
    monkeypatch.setattr(lock_exit, "EXIT", lock_exit.LockExit())
    from agent_sim import embed
    from agent_sim.tools import file_tools
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: shop)
    data, shop = tmp_path / "data", tmp_path / "shop"
    (data / "runtime" / "chat1").mkdir(parents=True)
    (shop / "config").mkdir(parents=True)
    (shop / ".env").write_bytes(ENV.encode())
    (shop / "config" / "keys.json").write_text(json.dumps({"password": PHRASE}))
    closed = LockList(data, shop)
    closed.set_rules([{"rule": ".env*"}, {"rule": "config/"}])

    def chat(*answers, host="https://api.example.com/v1", options=None, attended=True):
        worker = Worker(data / "runtime" / "chat1", host, answers)
        worker.shown = []
        ask = worker.question
        worker.question = lambda kind, message, default=None, check=None, extra=None: (worker.shown.append(extra or {}), ask(kind, message))[1]
        guard = lock_guard.LockGuard(worker, shop, shop, (), options or {})
        guard.start_turn(attended)
        calls = iter(range(100))

        def write(content, path=".env", **more):
            """(what became of the call, what the model reads)."""
            call = f"call-{next(calls)}"
            args = {"path": path, "content": content, **more}
            before = guard.look("write_file", args, call) or {}
            if before.get("behavior") == "deny":
                return "deny", before["reason"]
            monkeypatch.setattr(embed, "current_tool_call", lambda: SimpleNamespace(call_id=call, name="write_file"))
            return before.get("behavior", "goes"), file_tools.write_file.func(**args)
        return SimpleNamespace(guard=guard, worker=worker, write=write, cards=worker.asked, shown=worker.shown)
    return SimpleNamespace(shop=shop, data=data, env=shop / ".env", chat=chat, closed=closed)


def sent(text, url=CLOUD, role="tool"):
    body = {"model": "big-model", "messages": [{"role": role, "tool_call_id": "1", "content": text}]}
    return lock_exit.EXIT.request(httpx, httpx.Request("POST", url, json=body), "main").content.decode()


def test_the_lines_go_to_the_end_after_a_card_and_nothing_is_told(world):
    chat = world.chat("y")
    how, answer = chat.write("SHOP_URL=https://shop.example.com/v2\nDEBUG=0")
    assert how == "allow" and world.env.read_bytes() == ENV.encode() + b"SHOP_URL=https://shop.example.com/v2\nDEBUG=0\n"
    assert "2 lines" in answer and PHRASE not in answer and "DB_" not in answer and "PORT" not in answer and "=" not in answer
    [(kind, message)], [extra] = chat.cards, chat.shown
    assert kind == "lock_add" and ".env" in message and extra["purpose"] == "lock_add" and not extra["taken"]
    rows = dict(extra["view"]["rows"])
    assert "SHOP_URL=https://shop.example.com/v2\nDEBUG=0" in rows.values() and "big-model" in " ".join(rows.values())
    assert PHRASE not in json.dumps(extra) and [event[1]["result"] for event in chat.worker.events if event[0] == "lock_event"] == ["added"]
    # What the model wrote itself is no secret to it; what stands beside it is.
    lock_exit.EXIT.refresh(0.0)
    assert "https://shop.example.com/v2" in sent("SHOP_URL=https://shop.example.com/v2", role="assistant")
    assert PHRASE not in sent(world.env.read_text())
    assert not chat.worker.stopped


def test_a_name_that_is_there_is_told_to_the_user_alone(world):
    first = world.chat("y").write("NEW_ONE=1")[1]
    chat = world.chat("y")
    how, answer = chat.write("PORT=8080")
    assert answer == first.replace("NEW_ONE", "PORT") and how == "allow"  # the model cannot tell which it was
    assert chat.shown[0]["taken"] == ["PORT"] and "PORT" in chat.cards[0][1]
    assert world.env.read_bytes() == ENV.encode().replace(b"PORT=3000", b"PORT=8080") + b"NEW_ONE=1\n"
    refused = world.chat("n").write("PORT=1")[1]
    assert refused == world.chat("n").write("NOBODY=1")[1] and "did not let" in refused and world.env.read_text().count("PORT=8080") == 1


def test_said_once_for_the_chat_it_asks_no_more_but_for_a_name_that_is_there(world):
    chat = world.chat("a", "y")
    assert chat.write("A_1=1")[0] == chat.write("A_2=2")[0] == "allow" and len(chat.cards) == 1
    assert chat.write("PORT=1")[0] == "allow" and len(chat.cards) == 2  # that one is replaced
    assert chat.write("HTTPS_PROXY=http://1.2.3.4")[0] == "deny" and len(chat.cards) == 3  # and this one leads programs elsewhere
    assert "HTTPS_PROXY" in chat.cards[2][1].split("HTTPS_PROXY=http://1.2.3.4")[1]
    # The engine started anew: the chat's word holds.
    lock_exit.EXIT = lock_exit.LockExit()
    lock_guard.lock_exit.EXIT = lock_exit.EXIT
    again = world.chat()
    assert again.write("A_3=3")[0] == "allow" and not again.cards


def test_a_no_holds_for_the_turn(world):
    chat = world.chat("n", "y")
    assert chat.write("A=1")[0] == chat.write("B=1")[0] == "deny" and len(chat.cards) == 2 and chat.cards[1][0] == "lock_again"
    assert world.env.read_bytes() == ENV.encode()
    chat = world.chat("n", "y")
    assert chat.write("A=1")[0] == "deny"
    chat.guard.start_turn()
    assert chat.write("A=1")[0] == "allow"


@pytest.mark.parametrize("content", ["A=1\rB=2", "A=\u202e1", "words", "A=" + "x" * 5000])
def test_lines_nobody_could_check_are_refused_without_a_card(world, content):
    chat = world.chat("y")
    how, why = chat.write(content)
    assert how == "deny" and not chat.cards and world.env.read_bytes() == ENV.encode() and "Nothing was added" in why
    assert not chat.worker.stopped and chat.write("A=1")[0] == "allow"  # no try at the lock: the model writes it properly


@pytest.mark.parametrize("path", ["config/keys.json", "config/words.txt/../keys.json"])
def test_a_file_of_another_make_stays_refused_and_says_so(world, path):
    chat = world.chat("y")
    how, why = chat.write('{"a": 1}', path)
    assert how == "deny" and not chat.cards and "closed by the user" in why and "write_file" not in why


def test_the_other_ways_to_change_it_say_how_lines_are_added(world):
    chat = world.chat()
    for tool, args in (("edit_file", {"path": ".env", "old_string": "a", "new_string": "b"}), ("run_command", {"cmd_command": "echo A=1 >> .env"}), ("read_file", {"path": ".env"})):
        why = chat.guard.look(tool, args)["reason"]
        assert "write_file" in why and "only the new lines" in why
        chat.guard.start_turn()


@pytest.mark.parametrize("more", [{"attended": False}, {"options": {"locks_strict": True}}])
def test_without_the_user_or_under_strict_locks_nothing_is_added(world, more, monkeypatch):
    monkeypatch.setattr(lock_guard.LockGuard, "keep_from_programs", lambda self, on=True: setattr(self, "strict", object() if on else None))
    chat = world.chat("y", **more)
    how, why = chat.write("A=1")
    assert how == "deny" and not chat.cards and world.env.read_bytes() == ENV.encode() and "write_file" not in why


def test_a_rule_of_the_users_comes_first(world, monkeypatch):
    from agent_sim.core.permissions import PermissionDecision
    monkeypatch.setattr("sim_gui.engine.lock_adds.check_tool_permission", lambda name, args: PermissionDecision("deny", "Denied by rule: Edit(.env)."))
    chat = world.chat("y")
    assert chat.write("A=1") == ("deny", "Denied by rule: Edit(.env).") and not chat.cards


def test_a_hidden_file_is_not_even_named(world):
    world.closed.set_rules([{"rule": ".env", "hide": True}])
    chat = world.chat("y")
    how, why = chat.write("A=1")
    assert how == "deny" and not chat.cards and ".env" not in why


def test_a_file_that_is_not_there_yet_is_made(world):
    chat = world.chat("y")
    how, answer = chat.write("A=1", ".env.local")
    assert how == "allow" and (world.shop / ".env.local").read_bytes() == b"A=1\n" and "1 line " in answer
    assert world.chat("y").write("A=1", "no/such/folder/.env")[0] in ("deny", "goes")


@pytest.mark.parametrize("path", ["./.env", "config/../.env", ".ENV" if os.name == "nt" else ".env"])
def test_another_spelling_is_the_same_file(world, path):
    chat = world.chat("y")
    assert chat.write("A=1", path)[0] == "allow" and world.env.read_bytes() == ENV.encode() + b"A=1\n"
    assert "Файл" in dict(chat.shown[0]["view"]["rows"]) or "File" in dict(chat.shown[0]["view"]["rows"])


def test_a_model_of_the_users_own_adds_unseen_too(world):
    """It has not read the file, so a whole new text from it would wipe out the rest."""
    chat = world.chat("y", host=OWN)
    assert chat.write("A=1")[0] == "allow" and [kind for kind, _message in chat.cards] == ["lock_add"]
    assert world.env.read_bytes() == ENV.encode() + b"A=1\n" and not lock_exit.EXIT.read
    # An edit shows what is around: that is asked as it is, reading and changing.
    chat = world.chat("n", host=OWN)
    chat.guard.look("edit_file", {"path": ".env", "old_string": "a", "new_string": "b"})
    assert chat.cards[0][0] == "lock" and ("изменить" in chat.cards[0][1] or "change" in chat.cards[0][1])


def test_a_file_changed_while_the_user_was_deciding(world):
    chat = world.chat("y")
    ask = chat.worker.question

    def meanwhile(*args, **more):
        world.env.write_bytes(world.env.read_bytes() + b"A=from an editor\n")
        return ask(*args, **more)
    chat.worker.question = meanwhile
    how, answer = chat.write("A=1")
    assert how == "allow" and answer.startswith("Error") and world.env.read_bytes() == ENV.encode() + b"A=from an editor\n"


def test_the_copy_for_undo_is_closed_too(world):
    chat = world.chat("y")
    copies = world.data / "runtime" / "chat1" / "file-history"
    copies.mkdir()
    (copies / "1.bak").write_bytes(ENV.encode())
    assert chat.write("A=1")[0] == "allow"
    chat.guard.start_turn()
    assert chat.guard.look("read_file", {"path": str(copies / "1.bak")})["behavior"] == "deny"
    assert world.closed.of(copies / "1.bak") is not None  # from other chats as well


def test_a_line_added_with_a_secrets_name_goes_by_that_name_and_what_stands_beside_it_does_not(world, monkeypatch):
    from agent_sim import embed
    from agent_sim.tools import file_tools
    from sim_gui.engine import secret_mask
    value, chat = "sk-plum-9Q2x7741zz", world.chat("y")
    monkeypatch.setattr(secret_mask, "MASK", secret_mask.Mask())
    secret_mask.MASK.configure("off", secrets=[{"name": "shop", "value": value, "kind": "token"}])
    assert chat.guard.look("write_file", {"path": ".env", "content": "SHOP_KEY=[[SECRET:shop]]"}, "call-1")["behavior"] == "allow"
    monkeypatch.setattr(embed, "current_tool_call", lambda: SimpleNamespace(call_id="call-1", name="write_file"))
    assert "Added 1 line" in file_tools.write_file.func(path=".env", content=f"SHOP_KEY={value}")
    # The code it is taken out of reads as before, and to look there again is no try at the closed file.
    code = f"     2\t\n     3\tKEY = '{value}'\n     4\tURL = f'?key={value}'\n"
    assert json.dumps(code.replace(value, "[[SECRET:shop]]"))[1:-1] in sent(code)
    for _ in range(5):
        chat.guard.after("read_file", {"path": "pay.py"}, code)
    assert not chat.guard.tries and len(chat.cards) == 1
    # The file itself is as closed as it was, and the chat keeps the name alone.
    told = sent(world.env.read_text())
    assert value not in told and PHRASE not in told and "[[LOCKED: .env]]" in told
    assert value not in (world.data / "runtime" / "chat1" / "locks-chat.json").read_text(encoding="utf-8")


# With the real engine -----------------------------------------------------------------------------------------------------
def test_the_agent_adds_a_line_and_no_request_ever_holds_the_rest(tmp_path, api):  # noqa: F811
    api.main_script = moves(("write_file", {"path": ".env", "content": "SHOP_URL=https://shop.example.com/v2\n"}), ("read_file", {"path": ".env"}),
                            ("write_file", {"path": "app.py", "content": "URL = 'https://shop.example.com/v2'\n"}))
    client = start(tmp_path, api)
    env = tmp_path / "project" / ".env"
    try:
        client.send(type="send", text="Move the address into .env", planning=False)
        finish(client, "y")
        cards = [event["payload"] for event in client.seen if event["type"] == "question"]
        assert [card["kind"] for card in cards] == ["lock_add"]  # full access never answers it
        assert env.read_bytes() == ENV.encode() + b"SHOP_URL=https://shop.example.com/v2\n"
        [files] = [event["payload"]["files"] for event in client.seen if event["type"] == "turn_files"]
        assert Path(files[0]["path"]) == env.resolve() and Path(files[0]["backup"]).read_bytes() == ENV.encode()
        client.send(type="send", text="And now?", planning=False)
        finish(client)
        told = json.dumps(api.requests, ensure_ascii=False)
        assert not any(secret in told for secret in (PHRASE, "zq81-PLUM", "54x2", "DB_HOST"))
        # Its own words stay what they were: nothing of what was sent before changes, and the server's cache holds.
        assert "SHOP_URL=https://shop.example.com/v2" in json.dumps(api.requests[-1]) and "URL = 'https://shop.example.com/v2'" in json.dumps(api.requests[-1])
        requests = [request["messages"] for request in api.requests if len(request["messages"]) > 1]
        for before, after in zip(requests, requests[1:]):
            assert after[:len(before)] == before
        assert any("closed by the user" in text for text in results(client))
    finally:
        client.close()


def test_a_secret_goes_into_it_after_one_question(tmp_path, api):  # noqa: F811
    api.main_script = moves(("write_file", {"path": ".env", "content": "SHOP_KEY=[[SECRET:shop]]\n"}))
    client = start(tmp_path, api)
    try:
        client.send(type="send", text="Put the key into .env", planning=False,
                    mask={"mode": "off", "words": "", "secrets": [{"name": "shop", "value": "sk-plum-9Q2x7741zz", "kind": "password"}]})
        finish(client, "y")
        cards = [event["payload"] for event in client.seen if event["type"] == "question"]
        assert [card["kind"] for card in cards] == ["lock_add"] and "[[SECRET:shop]]" in json.dumps(cards[0]["view"]) and "plum" not in json.dumps(cards)
        assert (tmp_path / "project" / ".env").read_bytes() == ENV.encode() + b"SHOP_KEY=sk-plum-9Q2x7741zz\n"
        assert "9Q2x7741zz" not in json.dumps(api.requests) and PHRASE not in json.dumps(api.requests)
    finally:
        client.close()


def test_a_key_put_into_it_by_its_name_can_still_be_taken_out_of_the_code(tmp_path, api):  # noqa: F811
    """The value is in the closed file now as well. The model has read it in the code by its name and has yet to change that
    place: nothing it was sent before changes."""
    old, new = "KEY = '[[SECRET:shop]]'\nMAIL = '[[SECRET:mail]]'\n", "KEY = os.environ['SHOP_KEY']\nMAIL = os.environ['MAIL_KEY']\n"
    api.main_script = moves(("read_file", {"path": "pay.py"}), ("write_file", {"path": ".env", "content": "SHOP_KEY=[[SECRET:shop]]\nMAIL_KEY=[[SECRET:mail]]\n"}),
                            ("grep_search", {"path": "pay.py", "query": "KEY", "output_mode": "content"}), ("edit_file", {"path": "pay.py", "old_string": old, "new_string": new}), ("read_file", {"path": "pay.py"}))
    client = start(tmp_path, api)
    values = {"shop": "sk-plum-9Q2x7741zz", "mail": "ml-pear-4T8v0052kk"}
    code = tmp_path / "project" / "pay.py"
    code.write_text("import os\n\n" + old.replace("[[SECRET:shop]]", values["shop"]).replace("[[SECRET:mail]]", values["mail"]))
    try:
        client.send(type="send", text="Put the keys into .env", planning=False,
                    mask={"mode": "off", "words": "", "secrets": [{"name": name, "value": value, "kind": "token"} for name, value in values.items()]})
        finish(client, "y")
        assert [event["payload"]["kind"] for event in client.seen if event["type"] == "question"] == ["lock_add"]
        assert code.read_text() == "import os\n\n" + new
        told = json.dumps(api.requests, ensure_ascii=False)
        assert not any(secret in told for secret in (*values.values(), PHRASE)) and "[[LOCKED" not in told
        requests = [request["messages"] for request in api.requests if len(request["messages"]) > 1]
        for before, after in zip(requests, requests[1:]):
            assert after[:len(before)] == before
        assert not [event for event in client.seen if event["type"] == "lock_cut"]
    finally:
        client.close()
