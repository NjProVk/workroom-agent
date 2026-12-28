"""Every file the agents' requests changed: a request goes from the folder and comes back, whoever else writes there."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from sim_gui.services.layer_book import Busy, Half, Damaged, Held, LayerBook, Quarrel


class Work:
    """A project folder with chats that write in it, as the app hears of it."""
    def __init__(self, folder):
        self.root = folder / "shop"
        self.root.mkdir()
        self.data = folder / "data"
        self.book = LayerBook(self.data)

    def put(self, **files):
        for name, text in files.items():
            (self.root / name.replace("_", ".")).write_bytes(text.encode())

    def read(self, name):
        path = self.root / name
        return path.read_bytes().decode() if path.is_file() else None

    def ask(self, request, name, text, chat="cart", of="", kind=""):
        """A request of a chat writes a file with a tool."""
        path = self.root / name
        before, after = path.read_bytes() if path.is_file() else None, None if text is None else text.encode()
        if after is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(after)
        self.book.wrote({"id": request, "chat": chat, "root": str(self.root), "title": request, "of": of, "kind": kind}, path, before, after)

    def reopen(self):
        self.book.close()
        self.book = LayerBook(self.data)


@pytest.fixture
def work(tmp_path):
    work = Work(tmp_path)
    yield work
    work.book.close()


CART = "import { rub } from './money.js';\n\nexport function total(items) {\n  return items.length;\n}\n"
CODE = CART + "\nexport function withCode(items) {\n  return total(items) * 0.9;\n}\n"
NOTE = CODE + "\n// 14 days\nexport const NOTE = 'No fee';\n"


def test_a_request_goes_from_several_files_at_once_and_comes_back(work):
    work.put(cart_js=CART, page_html="<b>Pay</b>\n")
    work.ask("code", "cart.js", CODE)
    work.ask("code", "page.html", "<input id='code'>\n<b>Pay</b>\n")
    work.ask("code", "codes.js", "export const CODES = {};\n")
    work.ask("note", "cart.js", NOTE)
    assert work.book.about("code")["state"] == "on" and work.book.about("code")["files"] == 3
    done = work.book.switch("code", False)
    assert work.read("cart.js") == NOTE.replace(CODE, CART) and work.read("page.html") == "<b>Pay</b>\n" and work.read("codes.js") is None
    assert work.book.about("code")["state"] == "off" and work.book.about("note")["state"] == "on" and len(done["files"]) == 3
    work.book.switch("code", True)
    assert work.read("cart.js") == NOTE and work.read("codes.js") == "export const CODES = {};\n" and work.book.about("code")["state"] == "on"


def test_who_stands_on_it_is_asked_about_before_anything_is_touched(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("show", "show.js", "import { withCode } from './cart.js';\nconsole.log(withCode([1]));\n", chat="other")
    work.ask("more", "show.js", "import { withCode } from './cart.js';\nconsole.log('x', withCode([1]));\n", chat="other")
    with pytest.raises(Held) as held:
        work.book.switch("code", False)
    assert [row["id"] for row in held.value.rows] == ["show", "more"] and held.value.rows[0]["names"] == ["withCode"] and work.read("cart.js") == CODE
    work.book.switch("code", False, together=True)
    assert work.read("cart.js") == CART and work.read("show.js") is None and work.book.about("show")["state"] == work.book.about("more")["state"] == "off"
    # Back again in one press, all that went with it.
    work.book.undo()
    assert work.read("cart.js") == CODE and work.read("show.js").startswith("import") and work.book.about("more")["state"] == "on"


def test_one_that_stands_on_what_is_off_brings_it_along(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("show", "show.js", "withCode([1]);\n")
    work.book.switch("code", False, together=True)
    with pytest.raises(Held) as held:
        work.book.switch("show", True)
    assert [row["id"] for row in held.value.rows] == ["code"] and work.read("show.js") is None
    work.book.switch("show", True, together=True)
    assert work.read("cart.js") == CODE and work.read("show.js") == "withCode([1]);\n"


def test_the_users_own_edits_stay_and_are_told_of_when_they_stand_on_it(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    (work.root / "cart.js").write_bytes(("// mine\n" + CODE).encode())  # in an editor
    work.book.switch("code", False)
    assert work.read("cart.js") == "// mine\n" + CART
    work.book.switch("code", True)
    (work.root / "cart.js").write_bytes(("// mine\n" + CODE.replace("0.9", "0.85")).encode())
    with pytest.raises(Held) as held:
        work.book.switch("code", False)
    assert held.value.rows[0]["kind"] == "hand"


def test_git_took_the_change_away_and_brought_it_back(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    (work.root / "cart.js").write_bytes(CART.encode())  # git stash
    work.book.look([work.root / "cart.js"])
    assert work.book.about("code")["state"] == "off"
    (work.root / "cart.js").write_bytes(CODE.encode())  # git stash pop
    work.book.look([work.root / "cart.js"])
    assert work.book.about("code")["state"] == "on"
    work.book.switch("code", False)
    assert work.read("cart.js") == CART


def test_somebody_writes_while_the_button_is_pressed(work, monkeypatch):
    work.put(cart_js=CART, page_html="<b>Pay</b>\n")
    work.ask("code", "cart.js", CODE)
    work.ask("code", "page.html", "<i></i>\n<b>Pay</b>\n")
    planned = work.book._planned

    def late(*args):
        plan = planned(*args)
        (work.root / "page.html").write_bytes(b"<i></i>\n<b>Pay</b>\n<u>new</u>\n")
        return plan
    monkeypatch.setattr(work.book, "_planned", late)
    with pytest.raises(Busy):
        work.book.switch("code", False)
    assert work.read("cart.js") == CODE and "new" in work.read("page.html")
    monkeypatch.undo()
    work.book.switch("code", False)  # pressed again: the new line is known now, and stays
    assert work.read("cart.js") == CART and work.read("page.html") == "<b>Pay</b>\n<u>new</u>\n"


def test_a_file_that_cannot_be_written_leaves_all_as_it_was(work, monkeypatch):
    work.put(a_txt="1\n", b_txt="1\n")
    work.ask("both", "a.txt", "1\n2\n")
    work.ask("both", "b.txt", "1\n2\n")
    put = work.book._write

    def refuse(path, data):
        if Path(path).name == "b.txt" and data == b"1\n":
            raise PermissionError(13, "denied", str(path))
        put(path, data)
    monkeypatch.setattr(work.book, "_write", refuse)
    with pytest.raises(OSError):
        work.book.switch("both", False)
    assert work.read("a.txt") == work.read("b.txt") == "1\n2\n" and work.book.about("both")["state"] == "on"


def test_what_could_not_return_either_is_named_and_returns_later(work, monkeypatch):
    """b.txt cannot be written, and then a.txt, written already, cannot go back: nobody is told that nothing changed."""
    work.put(a_txt="1\n", b_txt="1\n", c_txt="1\n")
    for name in ("a.txt", "b.txt", "c.txt"):
        work.ask("all", name, "1\n2\n")
    put, held = work.book._write, set()

    def refuse(path, data):
        name = Path(path).name
        if name in held or name == "c.txt" and data == b"1\n":
            raise PermissionError(13, "denied", str(path))
        put(path, data)
        if name == "a.txt" and data == b"1\n":
            held.add(name)  # another program opened it this very moment
    monkeypatch.setattr(work.book, "_write", refuse)
    with pytest.raises(Half) as told:
        work.book.switch("all", False)
    assert [Path(path).name for path in told.value.files] == ["a.txt"] and Path(told.value.filename).name == "c.txt"
    assert work.read("a.txt") == "1\n" and work.read("b.txt") == work.read("c.txt") == "1\n2\n"  # the others did return
    assert work.book.about("all")["state"] == "on"
    held.clear()  # it lets go: the file is as it was with the next look, and the request still has its lines
    work.book.look([work.root / "a.txt"])
    assert work.read("a.txt") == "1\n2\n" and work.book.about("all")["state"] == "on"
    monkeypatch.undo()
    work.book.switch("all", False)
    assert work.read("a.txt") == work.read("b.txt") == work.read("c.txt") == "1\n"


def test_a_file_changed_meanwhile_is_not_returned(work, monkeypatch):
    work.put(a_txt="1\n", c_txt="1\n")
    for name in ("a.txt", "c.txt"):
        work.ask("all", name, "1\n2\n")
    put, held = work.book._write, set()

    def refuse(path, data):
        name = Path(path).name
        if name in held or name == "c.txt" and data == b"1\n":
            raise PermissionError(13, "denied", str(path))
        put(path, data)
        if name == "a.txt" and data == b"1\n":
            held.add(name)
    monkeypatch.setattr(work.book, "_write", refuse)
    with pytest.raises(Half):
        work.book.switch("all", False)
    held.clear()
    (work.root / "a.txt").write_bytes(b"1\nmine\n")  # the user went on in it
    work.book.look([work.root / "a.txt"])
    assert work.read("a.txt") == "1\nmine\n"


def test_a_file_that_cannot_be_read_is_not_a_file_that_is_gone(work, monkeypatch):
    work.put(a_txt="1\n")
    work.ask("one", "a.txt", "1\n2\n")

    def refuse(_path):
        raise PermissionError(13, "denied", "a.txt")
    monkeypatch.setattr(work.book, "_disk", refuse)
    with pytest.raises(OSError):
        work.book.switch("one", False)
    monkeypatch.undo()
    assert work.book.about("one")["state"] == "on" and work.read("a.txt") == "1\n2\n"


def test_a_request_and_its_rewordings_are_one(work):
    work.put(cart_js=CART)
    work.ask("ship", "cart.js", CART + "const SHIP = 120;\n")
    work.ask("code", "cart.js", CART + "const SHIP = 120;\nconst CODE = 1;\n")
    work.ask("ship2", "cart.js", CART + "const SHIP = 90;\nconst CODE = 1;\n", of="ship", kind="reword")
    about = work.book.about("ship")
    assert (about["variant"], about["variants"], about["state"]) == (2, 2, "on") and not work.book.standing("ship")
    work.book.variant("ship", 1)
    assert work.read("cart.js") == CART + "const SHIP = 120;\nconst CODE = 1;\n" and work.book.about("ship")["variant"] == 1
    work.book.switch("ship", False)
    assert work.read("cart.js") == CART + "const CODE = 1;\n"
    work.book.switch("ship", True)  # as it was before it was switched off
    assert "SHIP = 120" in work.read("cart.js")
    work.book.variant("ship", 2)
    assert "SHIP = 90" in work.read("cart.js")


def test_a_request_the_agent_took_out_can_be_put_back(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("more", "cart.js", CODE.replace("* 0.9", "* 0.9 - 1"))
    assert [row["id"] for row in work.book.standing("code")] == ["more"]
    work.ask("out", "cart.js", CART + "\nexport function less(items) {\n  return total(items) - 1;\n}\n", of="code", kind="takeout")
    assert work.book.about("code")["state"] == "out" and work.book.about("more")["state"] in ("on", "covered")
    work.book.switch("code", True)
    assert work.read("cart.js") == CODE.replace("* 0.9", "* 0.9 - 1") and work.book.about("code")["state"] == "on"
    work.book.switch("code", False)  # and out again, for nothing: it was worked out already
    assert "less(items)" in work.read("cart.js") and work.book.about("code")["state"] == "out"


def test_others_lines_the_agent_changed_are_told_and_can_be_given_back(work):
    work.put(help_txt="usage:\n  add\n")
    work.ask("find", "help.txt", "usage:\n  add\n  find\n")
    work.ask("order", "help.txt", "usage:\n  add\n  find\nThe order is that of add, find and list.\n")
    work.ask("out", "help.txt", "usage:\n  add\nThe order is that of add and list.\n", of="find", kind="takeout")
    rows = work.book.touched("out")
    assert [(row["owner"], row["was"], row["now"], row["alone"]) for row in rows] == [("order", "The order is that of add, find and list.", "The order is that of add and list.", True)]
    work.book.give_back("out")
    assert work.read("help.txt") == "usage:\n  add\nThe order is that of add, find and list.\n" and not work.book.touched("out")


def test_all_is_there_after_a_restart(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("note", "cart.js", NOTE)
    work.book.switch("code", False)
    work.reopen()
    assert work.book.about("code")["state"] == "off" and work.book.about("code")["title"] == "code"
    work.book.switch("code", True)
    assert work.read("cart.js") == NOTE
    work.reopen()
    work.book.undo()  # the last press of an earlier run is not taken back
    assert work.read("cart.js") == NOTE


def test_a_chat_that_is_gone_leaves_its_work_and_no_words(work):
    work.put(cart_js=CART)
    work.ask("secret words", "cart.js", CODE, chat="gone")
    work.ask("note", "cart.js", NOTE)
    work.book.forget("gone")
    assert work.read("cart.js") == NOTE and work.book.about("secret words") is None
    work.book.switch("note", False)
    assert work.read("cart.js") == CODE
    work.book.close()
    assert b"secret words" not in b"".join(path.read_bytes() for path in work.data.glob("layers.sqlite3*"))
    work.book = LayerBook(work.data)


def test_two_that_do_not_go_together_are_not_shown_together(work):
    work.put(style_css="a { color: grey; }\n")
    work.ask("dark", "style.css", "a { color: #111; }\n")
    work.book.switch("dark", False)
    work.ask("blue", "style.css", "a { color: #00f; }\n")
    with pytest.raises(Quarrel) as quarrel:
        work.book.switch("dark", True)
    assert [row["id"] for row in quarrel.value.rows] == ["blue"] and "#00f" in work.read("style.css")


def test_writes_heard_out_of_turn_find_their_place(work):
    # Two chats write one file a moment apart, and the app hears of the second first.
    path = work.root / "cart.js"
    work.put(cart_js=CART)
    one, two = CART + "// one\n", CART + "// one\n// two\n"
    path.write_bytes(two.encode())
    info = lambda name: {"id": name, "chat": name, "root": str(work.root), "title": name}
    work.book.wrote(info("two"), path, one.encode(), two.encode())
    work.book.wrote(info("one"), path, CART.encode(), one.encode())
    work.book.switch("one", False)
    assert work.read("cart.js") == CART + "// two\n" and work.book.about("two")["state"] == "on"
    # Heard twice (a command in another chat saw the same change): the first one keeps it.
    work.book.switch("one", True)
    work.book.wrote(info("three"), path, one.encode(), two.encode())
    assert work.book.about("three") is None


def test_a_renamed_file_keeps_whose_lines_it_has(work):
    work.put(old_py="a = 1\nb = 2\nc = 3\n")
    work.ask("edit", "old.py", "a = 1\nb = 22\nc = 3\n")
    text = (work.root / "old.py").read_bytes()
    (work.root / "old.py").rename(work.root / "new.py")
    info = {"id": "name", "chat": "cart", "root": str(work.root), "title": "name"}
    work.book.renamed(info, work.root / "old.py", work.root / "new.py", text)
    work.book.switch("edit", False)
    assert work.read("new.py") == "a = 1\nb = 2\nc = 3\n" and work.read("old.py") is None
    work.book.switch("name", False)
    assert work.read("old.py") == "a = 1\nb = 2\nc = 3\n" and work.read("new.py") is None


def test_an_empty_folder_a_request_made_goes_with_it_and_a_file_can_take_its_place(work):
    work.ask("folder", "x/one.txt", "1\n")
    work.book.switch("folder", False)
    assert not (work.root / "x").exists() and work.root.exists()
    work.book.switch("folder", True)
    assert work.read("x/one.txt") == "1\n"


@pytest.mark.skipif(os.name == "nt", reason="modes of files are POSIX")
def test_a_private_file_stays_private_and_a_program_can_be_run(work):
    work.put(run_sh="#!/bin/sh\n")
    (work.root / "run.sh").chmod(0o700)
    work.ask("more", "run.sh", "#!/bin/sh\necho 1\n")
    work.book.switch("more", False)
    assert (work.root / "run.sh").stat().st_mode & 0o777 == 0o700


def test_what_went_along_comes_back_along(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("show", "show.js", "withCode([1]);\n")
    (work.root / "cart.js").write_bytes(CODE.replace("0.9", "0.85").encode())  # the user's own, in an editor
    work.book.switch("code", False, together=True)
    assert work.read("cart.js") == CART and work.read("show.js") is None
    work.reopen()
    work.book.switch("code", True)
    assert work.read("cart.js") == CODE.replace("0.9", "0.85") and work.read("show.js") == "withCode([1]);\n"
    # One that the user switched off by itself stays off.
    work.book.switch("show", False)
    work.book.switch("code", False, together=True)
    work.book.switch("code", True)
    assert work.read("show.js") is None and work.book.about("show")["state"] == "off"


def test_the_agents_notes_tie_nobody(work):
    work.put(AGENTS_md="# Notes\n\n- run: npm start\n")
    work.ask("find", "AGENTS.md", "# Notes\n\n- run: npm start\n- commands: add, find\n")
    work.ask("pin", "AGENTS.md", "# Notes\n\n- run: npm start\n- commands: add, find, pin\n")
    assert not work.book.standing("find")
    work.put(README_md="# Notes\n")
    work.ask("find", "README.md", "# Notes\n\nCommands: add, find\n")
    work.ask("pin", "README.md", "# Notes\n\nCommands: add, find, pin\n")
    assert work.book.standing("find")  # in a text for people it may be the point


def test_what_a_program_writes_as_it_runs_ties_nobody(work):
    """An agent's check leaves the program's data in the project, the check of the next request writes over it."""
    def ran(request, name, text):
        path = work.root / name
        before = path.read_bytes() if path.is_file() else None
        path.write_bytes(text.encode())
        work.book.wrote({"id": request, "chat": "cart", "root": str(work.root), "title": request}, path, before, text.encode(), command=True)
    work.ask("add", "cart.py", "def add(row):\n    row['cat'] = 1\n")
    ran("add", "cart.json", '[\n  {"sum": 1}\n]\n')
    ran("cat", "cart.json", '[\n  {"sum": 1, "cat": 2}\n]\n')
    ran("ship", "cart.json", '[\n  {"sum": 1, "cat": 2, "ship": 3}\n]\n')
    assert not work.book.standing("cat")
    # Nor does it give anybody a name: whoever reads the key stands on the one who writes it.
    work.ask("show", "show.py", "def show(row):\n    return row['cat']\n")
    assert [(row["id"], row["names"]) for row in work.book.standing("add")] == [("show", ["cat"])]
    work.reopen()
    assert not work.book.standing("cat")
    # A list of libraries is another matter, though a command writes that as well.
    ran("start", "package.json", '{"dependencies": {\n}}\n')
    ran("lib", "package.json", '{"dependencies": {\n  "lodash": "4"\n}}\n')
    work.ask("use", "use.js", 'import _ from "lodash";\n')
    assert [(row["id"], row["names"]) for row in work.book.standing("lib")] == [("use", ["lodash"])]


def test_the_page_hears_of_the_requests_whose_files_changed(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("page", "page.html", "<b></b>\n")
    assert {name: row["state"] for name, row in work.book.news()["cart"].items()} == {"code": "on", "page": "on"}
    assert not work.book.news()
    work.ask("mine", "cart.js", CODE + "// other\n", chat="other")
    news = work.book.news()
    assert set(news) == {"cart", "other"} and set(news["cart"]) == {"code"}  # the page's own request has no news
    work.book.switch("mine", False)
    assert work.book.news()["other"]["mine"]["state"] == "off"


def test_an_editor_at_work_all_day_is_one_hand(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    for step in range(5):
        (work.root / "cart.js").write_bytes((CODE + f"// mine {step}\n").encode())
        assert work.book.look([work.root / "cart.js"], quick=True)
        assert not work.book.look([work.root / "cart.js"], quick=True)
    assert sum(row["kind"] == "hand" for row in work.book.layers.values()) == 1
    work.ask("note", "cart.js", CODE + "// mine 4\n// note\n")
    (work.root / "cart.js").write_bytes((CODE + "// mine 5\n// note\n").encode())
    work.book.look([work.root / "cart.js"])
    assert sum(row["kind"] == "hand" for row in work.book.layers.values()) == 2


def test_what_the_agent_is_told_of_the_lines(work):
    work.put(cart_js=CART, secret_env="KEY=1\n")
    work.ask("ship", "cart.js", CART + "\nconst SHIP = 120;\nfunction ship(sum) {\n  return SHIP;\n}\n")
    work.ask("ship", "secret.env", "KEY=1\nSHIP=2\n")
    work.ask("free", "cart.js", CART + "\nconst SHIP = 120;\nfunction ship(sum) {\n  return sum > 2000 ? 0 : SHIP;\n}\nconst FREE = ship(3000);\n")
    work.ask("note", "cart.js", work.read("cart.js") + "\n// a note\n")
    brief = work.book.brief("ship", closed=lambda path: path.endswith(".env"))
    assert brief["mine"] == [("cart.js", "lines 6-8, 10")] and brief["closed"] == 1
    assert brief["met"] == [("cart.js line 9", "free")] and brief["names"] == ["SHIP", "ship", "sum"]
    assert brief["others"] == [("free", "cart.js line 11"), ("note", "cart.js lines 12-13")]


def test_old_requests_become_part_of_the_project(work):
    work.put(log_txt="start\n")
    for step in range(12):
        work.ask(f"r{step}", "log.txt", work.read("log.txt") + f"line {step}\n")
    work.book.switch("r1", False)
    before = work.read("log.txt")
    work.book.news()
    work.book.tidy(most=6)
    assert work.read("log.txt") == before and work.book.about("r0") is None and work.book.about("r1")["state"] == "off" and work.book.about("r11")["state"] == "on"
    assert work.book.news()["cart"]["r0"] is None  # its card goes
    work.book.switch("r1", True)
    assert work.read("log.txt") == "start\n" + "".join(f"line {step}\n" for step in range(12))


def test_what_is_not_followed_is_said(work):
    work.ask("film", "a.txt", "1\n")
    work.book.skipped({"id": "film", "chat": "cart", "root": str(work.root), "title": "film"}, [str(work.root / "film.mp4")], 1)
    assert work.book.about("film")["skipped"] == ["film.mp4"]
    done = work.book.switch("film", False)
    assert done["skipped"] == ["film.mp4"]


def test_a_look_that_comes_before_the_news_of_a_write_takes_nobodys_work(work):
    # Another chat's agent has written, and the app looks at the folder a moment before it hears of that.
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    path, info = work.root / "cart.js", {"id": "note", "chat": "other", "root": str(work.root), "title": "note"}
    one, two = CODE + "// one\n", CODE + "// one\n// two\n"
    path.write_bytes(two.encode())
    work.book.look([path])
    work.book.wrote(info, path, CODE.encode(), one.encode())
    work.book.wrote(info, path, one.encode(), two.encode())
    assert not [row for row in work.book.layers.values() if row["kind"] == "hand"] and work.book.about("note")["plus"] == 2
    # The user's own line stays theirs when the look saw both at once.
    three, four = "// mine\n" + two, "// mine\n" + two + "// three\n"
    path.write_bytes(four.encode())
    work.book.look([path])
    work.book.wrote(info, path, three.encode(), four.encode())
    assert work.book.about("note")["plus"] == 3 and sum(row["kind"] == "hand" for row in work.book.layers.values()) == 1
    work.book.switch("note", False)
    assert work.read("cart.js") == "// mine\n" + CODE


def test_a_file_that_is_made_anew_all_the_time_is_let_go(work):
    # A bundle a build writes on every save: its old states would fill the disk, and the request keeps its eye without it.
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("code", "bundle.js", "x" * 1000 + "\n")
    for step in range(30):
        work.ask(f"r{step}", "bundle.js", f"{step}" * 900 + "\n")
    work.book.tidy(heavy=10_000)
    assert work.book.about("code")["skipped"] == ["bundle.js"] and work.book.about("code")["files"] == 1 and work.book.about("r3") is None
    size = work.read("bundle.js")
    work.book.switch("code", False)
    assert work.read("cart.js") == CART and work.read("bundle.js") == size
    work.reopen()
    assert [path.name for path, _root in work.book.where.values()] == ["cart.js"]


def test_an_editor_that_saves_all_day_leaves_no_heap(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    for step in range(200):
        (work.root / "cart.js").write_bytes((CODE + f"// mine {step}\n").encode())
        work.book.look([work.root / "cart.js"])
    weave = work.book.weave(work.book.key(work.root / "cart.js"))
    assert len(weave.rows) < 30
    work.book.switch("code", False)
    assert work.read("cart.js") == CART + "// mine 199\n"


def test_nothing_of_a_file_is_kept_when_no_request_is_left_in_it(work):
    work.put(secret_txt="a word of the user's\n")
    work.ask("one", "secret.txt", "a word of the user's\nmore\n", chat="gone")
    (work.root / "secret.txt").write_bytes(b"a word of the user's\nmore\nand more\n")
    work.book.look([work.root / "secret.txt"])
    work.book.forget("gone")
    assert not work.book.where and not work.book.layers
    work.book.close()
    assert b"word of the user" not in b"".join(path.read_bytes() for path in work.data.glob("layers.sqlite3*"))
    work.book = LayerBook(work.data)


def test_a_damaged_book_begins_anew(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.book.base.execute("UPDATE files SET data = ?", (b"rubbish",))
    work.book.base.commit()
    work.reopen()
    with pytest.raises(Damaged):
        work.book.about("code")
    assert work.book.about("code") is None and work.book.weave(work.book.key(work.root / "cart.js")) is None
    work.ask("more", "cart.js", CODE + "// more\n")
    assert work.book.about("more")["state"] == "on"
    work.book.close()
    (work.data / "layers.sqlite3").write_bytes(b"no database at all " * 100)
    work.book = LayerBook(work.data)
    assert not work.book.layers and list(work.data.glob("layers.damaged-*.sqlite3"))


def test_of_a_book_that_is_damaged_in_part_the_rest_goes_on(work):
    """What a switched-off request took out of a file is nowhere else."""
    work.put(cart_js=CART, page_html="<b>Pay</b>\n")
    work.ask("code", "cart.js", CODE)
    work.ask("bold", "page.html", "<b>Pay now</b>\n")
    work.book.switch("bold", False)
    work.book.base.execute("UPDATE files SET data = ? WHERE key = ?", (b"rubbish", work.book.key(work.root / "cart.js")))
    work.book.base.commit()
    work.book.close()
    path = work.data / "layers.sqlite3"
    raw = path.read_bytes()
    path.write_bytes(raw + b"\0" * 100)  # and its last page is cut
    header = bytearray(path.read_bytes())
    header[28:32] = (len(raw) // 4096 + 3).to_bytes(4, "big")  # more pages than the file has
    path.write_bytes(header)
    work.book = LayerBook(work.data)
    assert list(work.data.glob("layers.damaged-*.sqlite3")) and work.book.about("bold")["state"] == "off"
    work.book.switch("bold", True)
    assert work.read("page.html") == "<b>Pay now</b>\n"


def test_a_file_made_again_is_another_one(work):
    work.put(cart_js=CART)
    work.ask("note", "cart.js", CART + "// note\n")
    work.ask("gone", "cart.js", None)
    work.ask("anew", "cart.js", "let x = 1;\n")
    assert not work.book.standing("gone")
    work.book.switch("gone", False)  # nothing of the first file comes up in the second
    assert work.read("cart.js") == "let x = 1;\n"
    work.book.switch("anew", False)
    assert work.read("cart.js") == CART + "// note\n"


def test_what_git_put_back_in_one_file_stays_so(work):
    work.put(cart_js=CART, page_html="<b>Pay</b>\n")
    work.ask("code", "cart.js", CODE)
    work.ask("code", "page.html", "<i></i>\n<b>Pay</b>\n")
    (work.root / "page.html").write_bytes(b"<b>Pay</b>\n")  # git checkout -- page.html
    work.book.look([work.root / "page.html"])
    work.book.switch("code", False)
    assert work.read("cart.js") == CART
    work.book.switch("code", True)
    assert work.read("cart.js") == CODE and work.read("page.html") == "<b>Pay</b>\n"
    work.book.switch("code", False)
    work.book.undo()
    assert work.read("cart.js") == CODE and work.read("page.html") == "<b>Pay</b>\n"


def test_a_request_that_took_back_its_own_work_has_no_card(work):
    work.put(cart_js=CART)
    work.ask("try", "cart.js", CODE)
    work.ask("try", "cart.js", CART)
    assert work.book.about("try") is None
    work.ask("try", "x.txt", "1\n")
    work.ask("try", "x.txt", None)
    assert work.book.about("try") is None and not work.book.news().get("cart", {}).get("try")


def test_a_file_made_for_a_check_and_put_away_is_not_counted(work):
    work.put(cart_js=CART, old_js="1\n")
    work.ask("code", "cart.js", CODE)
    work.ask("code", "try.js", "withCode([]);\n")
    work.ask("code", "try.js", None)
    assert work.book.about("code")["files"] == 1
    work.ask("code", "old.js", None)
    assert work.book.about("code")["files"] == 2 and work.book.about("code")["minus"] == 1


def test_a_press_is_not_taken_back_from_under_what_was_built_since(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.book.switch("code", False)
    work.book.switch("code", True)
    work.ask("show", "show.js", "withCode([1]);\n")
    with pytest.raises(Held) as held:
        work.book.undo()
    assert [row["id"] for row in held.value.rows] == ["show"] and work.read("cart.js") == CODE


def test_who_stands_on_it_only_through_another_is_told_so(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("show", "show.js", "import { withCode } from './cart.js';\nexport const shown = () => withCode([1]);\n")
    work.ask("page", "page.js", "import { shown } from './show.js';\nshown();\n")
    work.ask("both", "both.js", "import { withCode } from './cart.js';\nimport { shown } from './show.js';\nshown(withCode([2]));\n")
    rows = {row["id"]: (row["names"], (row["through"] or {}).get("title")) for row in work.book.standing("code")}
    assert rows == {"show": (["withCode"], None), "both": (["withCode"], None), "page": (["show.js", "shown"], "show")}
    work.book.switch("code", False, together=True)
    assert [work.read(name) for name in ("cart.js", "show.js", "page.js", "both.js")] == [CART, None, None, None]
    # Coming back: the page needs what it stands on, and that needs the first one.
    with pytest.raises(Held) as held:
        work.book.switch("page", True)
    assert held.value.below and {row["id"]: (row["names"], (row["through"] or {}).get("title")) for row in held.value.rows} == {"show": (["show.js", "shown"], None), "code": (["withCode"], "show")}


def test_off_and_on_again_at_once_brings_nobody_else(work):
    """One that others need had been switched off by the user before: pressing twice is no reason for it to come back."""
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("show", "show.js", "withCode([1]);\n")
    work.book.switch("code", False, together=True)
    work.ask("show2", "show.js", "withCode([1]);\n", of="show", kind="reword")
    work.ask("note", "show.js", "withCode([1]);\n// a note\n")
    before = {name: work.read(name) for name in ("cart.js", "show.js")}
    assert before["cart.js"] == CART and work.book.about("code")["state"] == "off"
    work.book.switch("show", False, together=True)
    work.book.switch("show", True, together=True)
    assert {name: work.read(name) for name in ("cart.js", "show.js")} == before and work.book.about("code")["state"] == "off"


def test_a_file_that_falls_apart_half_way_drags_nobody_else_along(work):
    """Of three that go together the second is taken out before the third: what is between is not judged. A live model's day."""
    work.put(page_html="<p>shop</p>\n")
    work.ask("cart", "cart.js", "function sum() {\n  return 1;\n}\n\nshow(sum());\n")
    work.ask("cart", "page.html", "<p>shop</p>\n<script src=\"cart.js\"></script>\n")
    work.ask("dark", "dark.css", ":root { --edge: #263247; }\n")
    code = "function sum() {\n  return 1;\n}\n\nfunction all() {\n  return sum() - cut;\n}\n\nshow(all());\n"
    work.ask("code", "code.css", ".code { color: var(--edge); }\n")
    work.ask("code", "cart.js", code)
    work.ask("ship", "cart.js", code.replace("  return sum() - cut;\n}\n", "  return left() + 200;\n}\n\nfunction left() {\n  return sum() - cut;\n}\n"))
    assert {row["id"]: (row["through"] or {}).get("title") for row in work.book.standing("dark")} == {"code": None, "ship": "code"}


def test_a_file_that_would_fall_apart_is_asked_about(work, monkeypatch):
    """The lines stand on nothing by all that is known, and yet the file would not be a program any more."""
    work.put(a_py="def one():\n    return 1\n")
    two = "def one():\n    return 1\n\n\ndef two(rows):\n    for row in rows:\n        print(1)\n"
    work.ask("two", "a.py", two)
    work.ask("three", "a.py", two + "        print(2)\n")
    monkeypatch.setattr(type(work.book.weave(work.book.key(work.root / "a.py"))), "above", lambda self, layer, on=None: {})
    with pytest.raises(Held) as held:
        work.book.switch("two", False)
    assert [(row["id"], row["files"]) for row in held.value.rows] == [("three", ["a.py"])]
    assert work.book.switch("two", False, together=True) and work.read("a.py") == "def one():\n    return 1\n"


def test_a_press_can_be_taken_back_at_once_whatever_the_files_are_like(work, monkeypatch):
    """Nobody wrote since: it is what was there a moment ago, and nothing is asked. Two presses go back one by one."""
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("note", "cart.js", NOTE)
    work.ask("other", "other.js", "1\n")
    for request, on in (("note", False), ("code", False), ("code", True), ("note", True)):
        work.book.switch(request, on)
    monkeypatch.setattr(work.book, "_above", lambda off: {"other": {"lines": 1}} if off else {})
    work.book.undo()
    assert work.read("cart.js") == CODE
    work.book.undo()
    assert work.read("cart.js") == CART
    # Once somebody has written, it is looked at again.
    work.ask("other", "other.js", "2\n")
    work.book.undo()
    with pytest.raises(Held):
        work.book.switch("code", False)


@pytest.mark.parametrize("name, now, then", [
    ("a.py", "def get(x): + 1;\n    return x + spare\n", "def get(x):\n    return x + spare\n"),  # an agent left it broken, and it is whole again
    ("a.js", "function get(x) {{\n  return x + spare;\n}\n", "function get(x) {\n  return x + spare;\n}\n"),
])
def test_a_file_that_was_broken_and_is_whole_without_it_holds_nobody(work, name, now, then):
    work.put(**{name.replace(".", "_"): then.replace(" + spare", "")})
    work.ask("spare", name, then)
    work.ask("slip", name, now)
    assert not work.book.standing("slip")
    work.book.switch("slip", False)
    assert work.read(name) == then


def test_a_name_stays_with_its_request_when_the_line_is_written_anew(work):
    work.put(cart_js=CART)
    ship = lambda rate: CART + f"const SHIP = {rate};\n"  # noqa: E731
    work.ask("ship", "cart.js", ship(100))
    work.ask("ship", "cart.js", ship(120))  # once more in the same turn
    work.ask("show", "show.js", "console.log(SHIP);\n")
    assert [(row["id"], row["names"]) for row in work.book.standing("ship")] == [("show", ["SHIP"])]
    work.ask("ship2", "cart.js", ship(90), of="ship", kind="reword")
    assert [(row["id"], row["names"]) for row in work.book.standing("ship")] == [("show", ["SHIP"])]
    # Another request changed the figure: it can go by itself, the name is there without it.
    work.ask("dear", "cart.js", ship(150))
    assert not work.book.standing("dear")
    # The first one takes it along, and with both the name goes: the third is told of.
    assert [row["id"] for row in work.book.standing("ship")] == ["show", "dear"]
    work.book.switch("ship", False, together=True)
    assert work.read("cart.js") == CART and work.read("show.js") is None


def test_a_file_that_is_being_read_this_moment_is_written_a_moment_later(work, monkeypatch):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    replace, refused = os.replace, []

    def busy(source, target):
        if len(refused) < 2:
            refused.append(target)
            raise PermissionError(13, "in use", str(target))
        replace(source, target)
    monkeypatch.setattr(os, "replace", busy)
    work.book.switch("code", False)
    assert work.read("cart.js") == CART and len(refused) == 2 and sorted(path.name for path in work.root.iterdir()) == ["cart.js"]


def test_one_who_used_it_and_is_gone_from_the_folder_holds_nobody(work):
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    work.ask("show", "show.js", "withCode([1]);\n", chat="other")
    (work.root / "show.js").unlink()  # by hand, and the app was not told
    work.book.switch("code", False)
    assert work.read("cart.js") == CART and work.book.about("show")["state"] == "off"
