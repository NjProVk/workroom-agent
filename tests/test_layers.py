"""Requests that can be switched off, reworded and taken out: the app's side of it (sim_gui/layers.py). The engine is played,
what it tells of files is what engine/layer_events.py tells."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_gui.engine.layer_events import LayerEvents
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until

BASE = "function total(items) {\n  return items.length;\n}\n"
CODE = BASE + "\nfunction withCode(items) {\n  return total(items) * 0.9;\n}\n"


@pytest.fixture
def desk(tmp_path):
    app, bridge, first = bridge_with_chat(tmp_path, {"language": "en", "ollama_host": "http://127.0.0.1:9/v1", "model": "own", "api_provider": "llamacpp", "engine_ready": False, "chat_titles": False})
    bridge.schedule_timer.stop()
    bridge.start_process = lambda chat, options: bridge.processes.setdefault(chat["id"], FakeProcess())
    answers = {}
    bridge.response.connect(lambda raw: answers.update({json.loads(raw)["id"]: json.loads(raw)}))
    root = tmp_path / "shop"
    root.mkdir()

    class Desk:
        qt = app
        count = 0

        def __init__(self):
            self.bridge, self.layers, self.root = bridge, bridge.layers, root

        def chat(self, title, **more):
            chat = bridge.store.create(str(root), {"ollama_host": "http://127.0.0.1:9/v1", "model": "own"})
            chat.update(title=title, status="idle", **more)
            bridge.sessions[chat["id"]] = chat
            return chat

        def begin(self, chat, text, **more):
            """The user's message, and the engine at work on it."""
            bridge.send_message({"id": chat["id"], "text": text, **more})
            chat["status"] = "running"
            chat["messages"].append({"id": f"a{len(chat['messages'])}", "role": "assistant", "blocks": [], "complete": False})
            return next(row["id"] for row in reversed(chat["messages"]) if row["role"] == "user")

        def write(self, chat, name, text, agent="", command="", moved=""):
            """By a tool of the agent's, or by the command it ran: told in the engine's own words."""
            path = root / name
            before, after = path.read_bytes() if path.is_file() else None, None if text is None else text.encode()
            path.unlink() if after is None else path.write_bytes(after)
            rows = [(path, before, after)]
            if moved:
                rows.append((root / moved, (root / moved).read_bytes(), None))
                (root / moved).unlink()
            events = LayerEvents(lambda kind, payload: bridge.receive(chat["id"], {"type": kind, "payload": {**payload, "agent": agent}}), root, tmp_path / "data" / "runtime" / chat["id"])
            events.command(command, rows) if command else events.wrote(*rows[0])

        def end(self, chat):
            bridge.receive(chat["id"], {"type": "turn_finished", "payload": None})
            chat["status"] = "idle"
            self.settle()

        def turn(self, chat, text, files, **more):
            request = self.begin(chat, text, **more)
            for name, body in files.items():
                self.write(chat, name, body)
            self.end(chat)
            return request

        def settle(self):
            """All that was put into the line is done, and shown."""
            done = []
            bridge.layers.put(lambda book: None, lambda value, error: done.append(True))
            spin_until(app, lambda: done)

        def ask(self, method, chat, **args):
            self.count += 1
            key = f"q{self.count}"
            bridge.request(json.dumps({"id": key, "method": method, "args": {"id": chat["id"], **args}}))
            spin_until(app, lambda: key in answers)
            return answers[key]["result"] if answers[key]["error"] is None else answers[key]["error"]

        def read(self, name):
            return (root / name).read_bytes().decode() if (root / name).is_file() else None

        def told(self, chat):
            return next(row["text"] for row in reversed(bridge.processes[chat["id"]].written) if row.get("type") == "send")
    (root / "cart.js").write_bytes(BASE.encode())
    desk = Desk()
    yield desk
    bridge.close()


def test_what_a_turn_changed_is_its_requests_whoever_did_it(desk):
    chat = desk.chat("Cart")
    request = desk.begin(chat, "Add a discount\n\ncode")
    desk.write(chat, "cart.js", CODE)
    desk.bridge.send_message({"id": chat["id"], "text": "and be quick"})  # a word in the middle of the turn begins no request
    desk.write(chat, "codes.js", "export const CODES = {};\n")
    desk.end(chat)
    desk.begin(chat, "[The check failed]", automatic=True)
    desk.write(chat, "cart.js", CODE + "// fixed\n")
    desk.end(chat)
    assert set(chat["layers"]) == {request}
    card = chat["layers"][request]
    assert (card["state"], card["files"], card["title"]) == ("on", 2, "Add a discount code") and card["plus"] == 6


def test_the_eye_and_what_the_agent_hears_of_it(desk):
    chat = desk.chat("Cart")
    code = desk.turn(chat, "Add a code", {"cart.js": CODE})
    note = desk.turn(chat, "Add a note", {"cart.js": CODE + "\n// 14 days\n"})
    assert desk.ask("layer_switch", chat, request=code, on=False)["done"]["files"] == [str(desk.root / "cart.js")]
    assert desk.read("cart.js") == BASE + "\n// 14 days\n"
    assert chat["layers"][code]["state"] == "off" and chat["layers"][note]["state"] == "on"
    desk.begin(chat, "Now a header")
    assert "Add a code" in desk.told(chat) and "Add a note" not in desk.told(chat) and desk.told(chat).endswith("Now a header")
    desk.end(chat)
    desk.ask("layer_switch", chat, request=code, on=True)
    desk.ask("layer_switch", chat, request=code, on=False)  # there and back: nothing to tell
    desk.begin(chat, "Next")
    assert "Add a code" not in desk.told(chat)
    desk.end(chat)
    desk.ask("layer_undo", chat)
    assert chat["layers"][code]["state"] == "on" and desk.read("cart.js") == CODE + "\n// 14 days\n"
    desk.begin(chat, "Next again")
    assert "switched on again" in desk.told(chat) and "Add a code" in desk.told(chat)


def test_others_that_stand_on_it_are_told_of_and_go_along(desk):
    cart, page = desk.chat("Cart"), desk.chat("Page")
    code = desk.turn(cart, "Add a code", {"cart.js": CODE})
    show = desk.turn(page, "Show the code", {"page.js": "withCode([1]);\n"})
    held = desk.ask("layer_switch", cart, request=code, on=False)["held"]
    assert [(row["id"], row["title"], row["names"], row["chat"]) for row in held] == [(show, "Show the code", ["withCode"], page["id"])] and desk.read("cart.js") == CODE
    done = desk.ask("layer_switch", cart, request=code, on=False, together=True)["done"]
    assert [row["id"] for row in done["with"]] == [show] and desk.read("page.js") is None and desk.read("cart.js") == BASE
    assert page["layers"][show]["state"] == "off"
    desk.begin(page, "More")
    assert "Show the code" in desk.told(page)  # its own agent hears of it, in its own chat
    # The user's choice for good: no question.
    desk.ask("layer_switch", cart, request=code, on=True)
    desk.bridge.settings.save({"layers_held": "together"})
    assert "done" in desk.ask("layer_switch", cart, request=code, on=False)


def test_a_subagent_that_works_on_belongs_to_the_request_it_was_started_for(desk):
    chat = desk.chat("Cart")
    first = desk.begin(chat, "Search the code")
    desk.bridge.receive(chat["id"], {"type": "subagent_status", "payload": {"id": "sub1", "status": "running", "name": "scout", "agent": "general-purpose", "task": "x"}})
    desk.end(chat)
    second = desk.begin(chat, "Something else")
    desk.write(chat, "found.txt", "1\n", agent="sub1")
    desk.write(chat, "else.txt", "2\n")
    desk.end(chat)
    assert chat["layers"][first]["files"] == 1 and chat["layers"][second]["files"] == 1


def test_a_schemes_block_works_for_the_request_of_its_scheme(desk):
    main = desk.chat("Shop")
    task = desk.begin(main, "Build the shop")
    block = desk.chat("Coder", parent_id=main["id"], scheme_block="b1")
    desk.turn(block, "[Scheme] step 1", {"shop.js": "1\n"})
    assert main["layers"][task]["files"] == 1 and not block.get("layers")


def test_rewording_an_old_request_keeps_all_that_followed(desk):
    chat = desk.chat("Cart")
    ship = desk.turn(chat, "Delivery costs 120", {"cart.js": BASE + "const SHIP = 120;\n"})
    desk.turn(chat, "Add a code", {"cart.js": BASE + "const SHIP = 120;\nconst CODE = 1;\n"})
    before = [row["id"] for row in chat["messages"]]
    desk.ask("layer_agent", chat, request=ship, kind="reword", text="Delivery costs 90")
    assert [row["id"] for row in chat["messages"]][:len(before)] == before  # nothing is cut off
    mine = chat["messages"][len(before)]
    assert mine["text"] == "Delivery costs 90" and mine["layer"] == {"kind": "reword", "of": ship}
    told = desk.told(chat)
    assert "The request was: Delivery costs 120" in told and "- cart.js: line 4" in told and "Add a code" in told and told.endswith("Delivery costs 90")
    chat["status"] = "running"
    chat["messages"].append({"id": "new", "role": "assistant", "blocks": [], "complete": False})
    desk.write(chat, "cart.js", BASE + "const SHIP = 90;\nconst CODE = 1;\n")
    desk.write(chat, "left.json", "[]\n", command="node check.js")  # what its check left behind is no part of the request
    desk.end(chat)
    card = chat["layers"][ship]
    assert (card["title"], card["words"]) == ("Delivery costs 90", mine["id"])
    assert (card["variant"], card["variants"], card["files"], card["touched"]) == (2, 2, 1, {}) and set(chat["layers"]) == {ship, desk_last(chat, "Add a code")}
    assert desk.ask("layer_variant", chat, request=ship, number=1)["done"] and "SHIP = 120" in desk.read("cart.js")
    assert chat["layers"][ship]["title"] == "Delivery costs 120"
    desk.ask("layer_switch", chat, request=ship, on=False)
    assert desk.read("cart.js") == BASE + "const CODE = 1;\n"
    # An off one comes back before the agent rewords it.
    desk.ask("layer_agent", chat, request=ship, kind="reword", text="Delivery is free")
    assert "SHIP = 120" in desk.read("cart.js") and "Delivery costs 120" in desk.told(chat)


def desk_last(chat, text):
    return next(row["id"] for row in reversed(chat["messages"]) if row.get("text") == text)


def test_what_the_agents_check_leaves_behind_is_no_part_of_a_rework(desk):
    chat = desk.chat("List")
    add = desk.turn(chat, "Add tasks", {"todo.py": "SAVED = 'a.json'\n", "names.py": "ONE = 1\nTWO = 2\n"})

    def reworded(text, work):
        desk.ask("layer_agent", chat, request=add, kind="reword", text=text)
        chat["status"] = "running"
        chat["messages"].append({"id": text, "role": "assistant", "blocks": [], "complete": False})
        work()
        desk.end(chat)
        return chat["layers"][add]

    def checks():
        desk.write(chat, "todo.py", "SAVED = 'b.json'\n")
        desk.write(chat, "b.json", "[1]\n", command="python todo.py add")
        desk.write(chat, "b.json", "[1, 2]\n", command="python todo.py add")  # and the next one goes on in it
        desk.write(chat, "c.json", "[1]\n", command="python todo.py add")
        desk.write(chat, "c.json", None)  # put away with a tool
    assert reworded("Save elsewhere", checks)["files"] == 2 and desk.read("b.json") == "[1, 2]\n"
    desk.ask("layer_switch", chat, request=add, on=False)
    assert (desk.read("todo.py"), desk.read("b.json"), desk.read("c.json")) == (None, "[1, 2]\n", None)
    desk.ask("layer_switch", chat, request=add, on=True)
    # What a command made and the agent then writes in is its work, and so is a file a command gave another name.

    def works():
        desk.write(chat, "copy.py", "ONE = 1\n", command="cp names.py copy.py")
        desk.write(chat, "copy.py", "ONE = 11\n")
        desk.write(chat, "numbers.py", "ONE = 1\nTWO = 2\n", command="mv names.py numbers.py", moved="names.py")
    assert reworded("Call it numbers", works)["files"] == 4  # todo.py, copy.py and both names of the moved one
    desk.ask("layer_switch", chat, request=add, on=False)
    assert [desk.read(name) for name in ("todo.py", "copy.py", "names.py", "numbers.py")] == [None] * 4


def test_taking_one_out_leaves_the_rest_and_says_whose_lines_were_touched(desk):
    chat = desk.chat("Notes")
    desk.turn(chat, "Make a help text", {"help.txt": "usage:\n  add\n"})
    find = desk.turn(chat, "Add find", {"help.txt": "usage:\n  add\n  find\n"})
    order = desk.turn(chat, "Tell the order", {"help.txt": "usage:\n  add\n  find\nThe order is that of add, find and list.\n"})
    assert desk.ask("layer_agent", chat, request=find, kind="takeout") is not None
    row = chat["messages"][-1]
    assert row["layer"] == {"kind": "takeout", "of": find} and "Add find" in row["text"] and "The request that goes: Add find" in desk.told(chat)
    chat["status"] = "running"
    chat["messages"].append({"id": "new", "role": "assistant", "blocks": [], "complete": False})
    desk.write(chat, "help.txt", "usage:\n  add\nThe order is that of add and list.\n")
    desk.end(chat)
    assert chat["layers"][find]["state"] == "out" and chat["layers"][find]["touched"] == {row["id"]: 1}
    rows = desk.ask("layer_touched", chat, request=row["id"])["rows"]
    assert [(one["owner"], one["was"], one["now"]) for one in rows] == [(order, "The order is that of add, find and list.", "The order is that of add and list.")]
    desk.ask("layer_settle", chat, request=row["id"], give_back=True)
    assert desk.read("help.txt") == "usage:\n  add\nThe order is that of add, find and list.\n" and not chat["layers"][find]["touched"]


@pytest.mark.parametrize("way", ["keep", "give_back"])
def test_the_users_lasting_answer_about_others_lines(desk, way):
    desk.bridge.settings.save({"layers_touched": way})
    chat = desk.chat("Notes")
    find = desk.turn(chat, "Add find", {"help.txt": "usage:\n  find\n"})
    desk.turn(chat, "Tell the order", {"help.txt": "usage:\n  find\nThe order is that of add, find and list.\n"})
    desk.ask("layer_agent", chat, request=find, kind="reword", text="Add search")
    chat["status"] = "running"
    desk.write(chat, "help.txt", "usage:\n  search\nThe order is that of add, search and list.\n")
    desk.end(chat)
    desk.settle()
    assert not chat["layers"][find]["touched"] and ("add, find and list" in desk.read("help.txt")) is (way == "give_back")


def test_what_git_does_is_seen_and_a_database_is_nobodys(desk):
    chat = desk.chat("Cart")
    code = desk.turn(chat, "Add a code", {"cart.js": CODE})
    desk.begin(chat, "Put it aside for a moment")
    (desk.root / "cart.js").write_bytes(BASE.encode())
    desk.bridge.receive(chat["id"], {"type": "layer_write", "payload": {"look": [str(desk.root / "cart.js")], "agent": ""}})
    desk.end(chat)
    assert chat["layers"][code]["state"] == "off"
    desk.begin(chat, "Run it")
    (desk.root / "app.db").write_bytes(b"\0one")
    desk.write(chat, "app.db", "\0two", command="python app.py")
    desk.end(chat)
    assert set(chat["layers"]) == {code}


def test_what_changed_in_an_editor_is_seen_when_the_chat_is_opened(desk):
    chat = desk.chat("Cart")
    code = desk.turn(chat, "Add a code", {"cart.js": CODE})
    (desk.root / "cart.js").write_bytes(BASE.encode())
    desk.ask("show_session", chat)
    desk.settle()
    assert chat["layers"][code]["state"] == "off"


def test_a_closed_file_is_named_to_no_model_of_others(desk, monkeypatch):
    chat = desk.chat("Cart")
    keys = desk.turn(chat, "Add the key", {"cart.js": CODE, "pay.env": "KEY=1\n"})
    monkeypatch.setattr(type(desk.bridge.lock_desk), "enabled", lambda self: True)
    monkeypatch.setattr(type(desk.bridge.lock_desk), "own", lambda self, options: False)
    monkeypatch.setattr(desk.layers, "closed", lambda session: lambda path: path.endswith(".env"))
    desk.ask("layer_agent", chat, request=keys, kind="reword", text="Another key")
    assert "pay.env" not in desk.told(chat) and "cart.js" in desk.told(chat) and "closed" in desk.told(chat)


def test_a_chat_deleted_for_good_leaves_its_work_and_none_of_its_words(desk):
    chat = desk.chat("Cart")
    desk.turn(chat, "Something private", {"cart.js": CODE})
    desk.bridge.trash_session(chat)
    desk.settle()
    seen = []
    desk.layers.put(lambda book: seen.append([row["title"] for row in book.layers.values()]))
    desk.settle()
    assert seen == [["Something private"]]  # in the trash it can still come back
    desk.ask("trash_purge", chat)
    desk.layers.put(lambda book: seen.append(list(book.layers)))
    desk.settle()
    assert seen[-1] == [] and desk.read("cart.js") == CODE


def test_switched_off_in_the_settings_nothing_is_followed(desk):
    desk.bridge.settings.save({"layers": False})
    chat = desk.chat("Cart")
    desk.begin(chat, "Add a code")
    desk.write(chat, "cart.js", CODE)
    desk.bridge.receive(chat["id"], {"type": "turn_finished", "payload": None})
    desk.bridge.request(json.dumps({"id": "x", "method": "show_session", "args": {"id": chat["id"]}}))
    assert not chat.get("layers") and desk.layers.thread is None and not (Path(desk.bridge.settings.directory) / "layers.sqlite3").exists()


def test_putting_a_turn_back_shows_on_its_card(desk, monkeypatch):
    chat = desk.chat("Cart")
    code = desk.turn(chat, "Add a code", {"cart.js": CODE})
    answer = next(row for row in reversed(chat["messages"]) if row["role"] == "assistant")
    copy = Path(desk.bridge.settings.directory) / "runtime" / chat["id"] / "before.bak"
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(BASE.encode())
    from sim_gui.services.turns import digest
    answer.update(complete=True, turn_files=[{"path": str(desk.root / "cart.js"), "backup": str(copy), "after_hash": digest(CODE.encode())}])
    monkeypatch.setattr(desk.bridge, "replace_process", lambda *_a, **_k: None)
    desk.ask("turn_revert", chat, message_id=answer["id"])
    desk.settle()
    assert desk.read("cart.js") == BASE and chat["layers"][code]["state"] == "off" and answer["reverted"]
    desk.ask("layer_switch", chat, request=code, on=True)
    assert desk.read("cart.js") == CODE and not answer.get("reverted")  # it is there again: the answer does not say otherwise


def test_a_copy_of_a_chat_has_the_same_cards(desk):
    chat = desk.chat("Cart")
    code = desk.turn(chat, "Add a code", {"cart.js": CODE})
    desk.turn(chat, "Add a note", {"cart.js": CODE + "// note\n"})
    for row in chat["messages"]:
        if row["role"] == "assistant":
            row["complete"] = True
    copy = desk.bridge.sessions[desk.bridge.fork_session({"id": chat["id"], "message_id": chat["messages"][1]["id"]})["session"]["id"]]
    assert set(copy["layers"]) == {code}
    desk.ask("layer_switch", copy, request=code, on=False)
    assert copy["layers"][code]["state"] == chat["layers"][code]["state"] == "off"


def test_a_message_taken_back_is_as_if_it_was_not_sent(desk):
    chat = desk.chat("Cart")
    code = desk.turn(chat, "Add a code", {"cart.js": CODE})
    desk.ask("layer_switch", chat, request=code, on=False)
    kept = {key: chat.get(key) for key in ("layers", "layer_switches")}
    assert kept["layer_switches"] and {"layers", "layer_switches"} <= set(desk.bridge.ASIDE_KEYS)


def test_words_taken_out_of_the_chat_go_from_the_book_too(desk):
    chat = desk.chat("Cart")
    first = desk.turn(chat, "Something private", {"cart.js": CODE})
    second = desk.turn(chat, "Add a note", {"cart.js": CODE + "// note\n"})
    titles = []
    desk.ask("message_edit", chat, message_id=second, text="Add a longer note")
    desk.ask("message_edit", chat, message_id=first, delete=True)
    desk.layers.put(lambda book: titles.append({name: row["title"] for name, row in book.layers.items()}))
    desk.settle()
    assert titles == [{first: "", second: "Add a longer note"}]
    # The card of an edited message says what stands there now, and an unnamed one can still be told of.
    desk.ask("layer_switch", chat, request=second, on=False)
    assert chat["layers"][second]["title"] == "Add a longer note" and first not in chat["layers"]


def test_a_rewording_sent_again_is_still_one(desk, monkeypatch):
    chat = desk.chat("Cart")
    ship = desk.turn(chat, "Delivery costs 120", {"cart.js": BASE + "const SHIP = 120;\n"})
    desk.ask("layer_agent", chat, request=ship, kind="reword", text="Delivery costs 90")
    chat["status"] = "idle"
    monkeypatch.setattr(desk.bridge, "rewind_memory", lambda *_a, **_k: None)
    desk.ask("message_edit", chat, message_id=chat["messages"][-1]["id"], text="Delivery costs 80", resend=True)
    assert chat["messages"][-1]["text"] == "Delivery costs 80" and chat["messages"][-1]["layer"] == {"kind": "reword", "of": ship}
