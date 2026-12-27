"""Days with the book of requests that nobody thought up: chats write in a few files, the user edits by hand, switches
requests off and on, takes a press back, goes through the words of one, git puts files back, the app is closed and opened,
news of writes come late or out of turn. Whatever happens: the book is the folder, off and on again is the same byte for
byte, and so is a press taken back; what cannot be done is refused before anything is touched."""
from __future__ import annotations

import random

import pytest

from sim_gui.services import weave
from sim_gui.services.layer_book import Busy, Held, LayerBook, Quarrel

FILES = {"cart.js": "const a = 1;\nfunction total(x) {\n  return x;\n}\n", "page.html": "<main>\n  <b>one</b>\n</main>\n",
         "src/api.py": "def get(x):\n    return x\n\n\ndef put(x):\n    return x\n", "style.css": ".a {\n  color: red;\n}\n"}
ACTS = ["ask"] * 5 + ["late", "reword", "takeout", "hand", "git", "eye", "eye", "eye", "undo", "words", "reopen", "look", "tidy"]


def edited(chance, text, tag):
    rows = text.splitlines()
    at, act = chance.randint(0, len(rows)), chance.choice(["add", "add", "drop", "swap", "build", "tidy", "block", "tail"])
    last = min(at, len(rows) - 1)
    if act == "add" or not rows:
        rows[at:at] = [f"  {tag}();"]
    elif act == "drop":
        del rows[last]
    elif act == "swap":
        rows[last] = f"  {tag} = 0;"
    elif act == "build":
        rows[last] = rows[last].rstrip(";") + f" + {tag};"
    elif act == "tidy":
        rows = [row.replace("  ", "    ") if chance.random() < .5 else row.rstrip(";") for row in rows]
    elif act == "block":
        rows[at:at] = ["", f"function f_{tag}(x) {{", f"  return x + 1; // {tag}", "}"]
    else:
        rows.append(f"last_{tag}")
    return "\n".join(rows) + "\n" if rows else ""


class Day:
    def __init__(self, folder, chance):
        self.chance, self.root, self.data = chance, folder / "p", folder / "data"
        (self.root / "src").mkdir(parents=True)
        self.book, self.asked, self.story = LayerBook(self.data), [], []
        for name, text in FILES.items():
            if chance.random() < .8:
                self.put(name, text.encode())

    def read(self, name):
        return (self.root / name).read_bytes() if (self.root / name).is_file() else None

    def folder(self):
        return {name: self.read(name) for name in FILES}

    def put(self, name, data):
        if data is None:
            return (self.root / name).unlink(missing_ok=True)
        (self.root / name).parent.mkdir(exist_ok=True)  # it went with the last file in it
        (self.root / name).write_bytes(data)

    def write(self, act, number):
        """A turn of an agent: it writes a few times, and the app hears of each."""
        of = self.chance.choice(self.asked) if self.asked and act in ("reword", "takeout") else ""
        info = {"id": f"r{number}", "chat": self.chance.choice("abc"), "root": str(self.root), "title": f"r{number}", "of": of, "kind": act if of else ""}
        news = []
        for _ in range(self.chance.randint(1, 3)):
            name = self.chance.choice(list(FILES))
            before = self.read(name)
            after = None if before is not None and self.chance.random() < .06 else edited(self.chance, (before or b"").decode(), f"r{number}x").encode()
            if after != before:
                self.put(name, after)
                news.append((info, self.root / name, before, after))
        if act == "late":
            self.book.look([self.root / name for name in FILES]) if self.chance.random() < .5 else self.chance.shuffle(news)
        for one in news:
            self.book.wrote(*one)
        if not of:
            self.asked.append(info["id"])

    def press(self, act):
        """The eye, the arrows between the words, Ctrl+Z."""
        chance, book, before = self.chance, self.book, self.folder()
        one = chance.choice(self.asked) if self.asked else ""
        about = book.about(one) if one else None
        if act != "undo" and about is None:
            return
        on, together = act == "eye" and about["state"] in ("off", "out"), chance.random() < .5
        self.story.append((one, on, together))
        try:
            done = book.undo() if act == "undo" else book.switch(one, on, together) if act == "eye" else book.variant(one, chance.randint(1, about["variants"]), together)
        except (Held, Quarrel, Busy):
            assert self.folder() == before, "refused, and yet the folder changed"
            return
        if act == "eye" and done["files"]:
            assert (book.about(one)["state"] in ("off", "out")) is not on
            after = self.folder()
            if chance.random() < .6:
                book.undo()
                assert self.folder() == before, "a press taken back"
                book.switch(one, on, together)
                assert self.folder() == after, "and pressed again"
            elif not on:
                try:
                    book.switch(one, True, True)
                    assert self.folder() == before, "off and on"
                except Quarrel:
                    pass

    def live(self):
        for number in range(self.chance.randint(6, 26)):
            act = self.chance.choice(ACTS)
            self.story.append(act)
            name = self.chance.choice(list(FILES))
            if act in ("ask", "late", "reword", "takeout"):
                self.write(act, number)
            elif act == "hand":
                self.put(name, edited(self.chance, (self.read(name) or b"").decode(), f"me{number}").encode())
            elif act == "git":
                self.put(name, self.chance.choice([FILES[name].encode(), FILES[name].replace("\n", "\r\n").encode(), None]))
                self.book.look([self.root / name])
            elif act in ("eye", "undo", "words"):
                self.press(act)
            elif act == "reopen":
                self.book.close()
                self.book = LayerBook(self.data)
            elif act == "look":
                self.book.look([self.root / one for one in FILES], quick=True)
            else:
                self.book.tidy(most=self.chance.randint(3, 9))
                self.asked = [one for one in self.asked if one in self.book.layers]
            self.book.look([self.root / one for one in FILES])
            for one, data in self.folder().items():
                known = self.book.weave(self.book.key(self.root / one))
                assert known is None or known.text() == data, f"the book is not the folder: {one}"
            self.book.news()
        for one in self.asked:
            if self.book.about(one):
                self.book.standing(one)
                self.book.brief(one)


@pytest.mark.parametrize("seed", range(6))
def test_whatever_a_day_brings(tmp_path, monkeypatch, seed):
    monkeypatch.setattr(weave, "HEAP", 0 if seed % 2 else weave.HEAP)  # unseen lines are swept out at once, or as they are in the app
    for number in range(8):
        day = Day(tmp_path / str(number), random.Random(f"{seed} {number}"))
        try:
            day.live()
        except Exception:
            print(f"seed {seed}, day {number}:", *day.story)
            raise
        finally:
            day.book.close()
