"""The memory of a file's lines: what is in the file with any set of requests, and who stands on whom."""
from __future__ import annotations

import json
import random
import re
import time

import pytest

from sim_gui.services import layer_names
from sim_gui.services.weave import Weave


def play(base, *steps):
    """A file as it was, then each (layer, what the file became)."""
    weave = Weave(base)
    for layer, after in steps:
        weave.write(layer, after)
    return weave


def without(weave, *layers):
    return weave.text(weave.on - set(layers))


def standing(weave, layer):
    return set(weave.above(layer))


def test_a_request_leaves_from_the_middle_and_comes_back():
    base = b"one\ntwo\nthree\nfour\nfive\n"
    weave = play(base, ("a", b"one\nTWO\nthree\nfour\nfive\n"), ("b", b"one\nTWO\nthree\nfour\nFIVE\nsix\n"), ("c", b"zero\none\nTWO\nthree\nfour\nFIVE\nsix\n"))
    assert without(weave, "a") == b"zero\none\ntwo\nthree\nfour\nFIVE\nsix\n" and not standing(weave, "a")
    assert without(weave, "b") == b"zero\none\nTWO\nthree\nfour\nfive\n"
    assert without(weave, "a", "b", "c") == base and weave.text() == b"zero\none\nTWO\nthree\nfour\nFIVE\nsix\n"


def test_who_wrote_from_the_words_of_another_stands_on_it():
    weave = play(b"rate = 1\n", ("a", b"rate = 1\nprice = rate * 120\n"), ("b", b"rate = 1\nprice = rate * 120 + 5\n"), ("c", b"rate = 1\nprice = rate * 120 + 5\nend = 1\n"))
    assert standing(weave, "a") == {"b"} and not standing(weave, "c") and not standing(weave, "b")
    # One that wrote a line anew, with none of its words, covers it: under it the earlier version comes back.
    weave = play(b"color: red;\n", ("a", b"border-radius: 999px;\n"), ("b", b"padding: 0;\n"))
    assert not standing(weave, "a") and without(weave, "b") == b"border-radius: 999px;\n" and without(weave, "a") == b"padding: 0;\n"


def test_a_formatter_moves_nobodys_lines():
    base, dirty = b"f( 1,2 )\nend\n", b"f( 1,2 )\ng( 3,4 )\nend\n"
    weave = play(base, ("a", dirty), ("tidy", b"f(1, 2)\ng(3, 4)\nend\n"), ("b", b"f(1, 2)\ng(3, 4)\nh(5)\nend\n"))
    assert without(weave, "a") == b"f(1, 2)\nh(5)\nend\n"  # the formatted line went with the one who wrote it
    assert without(weave, "tidy") == b"f( 1,2 )\ng( 3,4 )\nh(5)\nend\n"


def rows(*pairs):
    return ("{\n" + ",\n".join("  " + pair for pair in pairs) + "\n}\n").encode()


@pytest.mark.parametrize("base, a, b", [
    (rows('"a": "Zug"', '"b": "2"'), rows('"a": "Zug"', '"b": "2"', '"c": "3"'), rows('"a": "Zug"', '"b": "2"', '"c": "3"', '"d": "4"')),
    (rows('"a": "Zug"', '"b": "2"'), rows('"a": "Z"', '"b": "2"', '"c": "3"'), rows('"a": "Z"', '"b": "2"', '"c": "3"', '"d": "4"')),
    (rows('"a": "Zug"', '"b": "2"'), rows('"a": "Zug"', '"b": "2"', '"c": "3"', '"e": "3"'), rows('"a": "Zug"', '"b": "2"', '"c": "3"', '"e": "3"', '"d": "4"')),
    (rows('"a": "Zug"', '"b": "2"'), rows('"a": "Zug"', '"c": "3"', '"e": "3"'), rows('"a": "Zug"', '"c": "3"', '"e": "3"', '"d": "4"')),
    (rows('"a": "1"', '"b": "2"', '"z": "9"'), rows('"z": "9"', '"a": "1"', '"b": "2"', '"c": "3"'), rows('"z": "9"', '"a": "1"', '"b": "2"', '"c": "3"', '"d": "4"')),
    (rows('"a": "Zug"', '"b": "2"'), rows('"a": "Zug"', '"b": "new"'), rows('"a": "Zug"', '"b": "new"', '"d": "4"')),
])
def test_the_comma_of_a_list_goes_with_its_neighbours(base, a, b):
    weave = play(base, ("a", a), ("b", b))
    left = json.loads(without(weave, "a"))
    assert left["d"] == "4" and "c" not in left and json.loads(without(weave, "b")) == json.loads(a) and without(weave, "a", "b") == base


@pytest.mark.parametrize("base, a, b", [
    (b"one\r\ntwo\nthree\r\nfour\n", b"one\r\nTWO\nthree\r\nfour\n", b"one\r\nTWO\nthree\r\n4\n"),
    (b"one\ntwo", b"one\ntwo\nthree", b"ONE\ntwo\nthree"),
    ("первая\nвторая\nтретья\n".encode("cp1251"), "первая\nВТОРАЯ\nтретья\n".encode("cp1251"), "первая\nВТОРАЯ\n3\n".encode("cp1251")),
    (None, b"made\n", b"made\nand more\n"), (b"", b"x", b"x\ny\n"), (b"gone\nsoon\n", b"gone\nSOON\n", None),
    (b"\x89PNG\0one", b"\x89PNG\0two", None),
])
def test_bytes_stay_as_they_are(base, a, b):
    weave = play(base, ("a", a), ("b", b))
    assert weave.text() == b and without(weave, "b") == a and without(weave, "a", "b") == base
    assert weave.text(weave.on) == b  # looking changes nothing


def test_a_picture_is_one_piece():
    weave = play(b"\x89PNG\r\n\0old\n", ("a", b"\x89PNG\r\n\0new\nmore\n"), ("b", b"\x89PNG\r\n\0newest\nmore\n"))
    assert without(weave, "b") == b"\x89PNG\r\n\0new\nmore\n" and without(weave, "a", "b") == b"\x89PNG\r\n\0old\n"
    assert weave.text(weave.on - {"a"}) in (b"\x89PNG\r\n\0newest\nmore\n", b"\x89PNG\r\n\0old\n")  # never a mixture


def test_a_function_beside_another_does_not_stand_on_it():
    # A live model put its new function between two of an earlier request, and was said to stand on it.
    base = b"import sys\n\n\ndef main():\n    pass\n"
    a = b"import sys\n\n\ndef first():\n    return 1\n\n\ndef second():\n    return 2\n\n\ndef main():\n    pass\n"
    b = b"import sys\n\n\ndef first():\n    return 1\n\n\ndef between():\n    return 5\n\n\ndef second():\n    return 2\n\n\ndef main():\n    pass\n"
    weave = play(base, ("a", a), ("b", b))
    assert not standing(weave, "a") and b"def between" in without(weave, "a") and b"def first" not in without(weave, "a")
    # A line inside its function does.
    weave = play(base, ("a", a), ("b", a.replace(b"    return 1\n", b"    print(5)\n    return 1\n")))
    assert standing(weave, "a") == {"b"}
    # And so does a tag inside a form that is written without indents.
    weave = play(b"<p>hi</p>\n", ("a", b"<p>hi</p>\n<form>\n<b>1</b>\n</form>\n"), ("b", b"<p>hi</p>\n<form>\n<b>1</b>\n<i>2</i>\n</form>\n"))
    assert standing(weave, "a") == {"b"}
    # A key between two keys of another, in a list that was there before both, does not.
    weave = play(rows('"a": 1', '"z": 9'), ("a", rows('"a": 1', '"b": 2', '"c": 3', '"z": 9')), ("b", rows('"a": 1', '"b": 2', '"x": 7', '"c": 3', '"z": 9')))
    assert not standing(weave, "a") and json.loads(without(weave, "a")) == {"a": 1, "x": 7, "z": 9}


def test_a_rule_of_a_stylesheet_is_no_call_that_goes_on():
    """`.hint {` begins with a dot as `.then(` does: it stands on nothing above it."""
    base = b".muted {\n  color: gray;\n}\n\n.total {\n  margin: 0;\n}\n"
    code = base.replace(b"\n.total", b"\n.sale {\n  color: green;\n}\n\n/* Code */\n.promo,\n.promo-row {\n  margin: 0;\n}\n\n.total")
    weave = play(base, ("code", code), ("ship", code.replace(b"/* Code */", b".hint,\n.hint.empty {\n  margin: 0;\n}\n\n/* Code */")))
    assert not standing(weave, "code") and without(weave, "code") == base.replace(b"\n.total", b"\n.hint,\n.hint.empty {\n  margin: 0;\n}\n\n.total")
    weave = play(b"go()\n", ("a", b"fetch(url)\ngo()\n"), ("b", b"fetch(url)\n  .then(show)\ngo()\n"))
    assert standing(weave, "a") == {"b"}


@pytest.mark.parametrize("shop, code", [
    ("function pay() {\n  say('Thanks');\n}\n\n// Clicks\n", "function pay() {\n  const parts = ['Thanks'];\n  say(parts.join());\n}\n\nfunction cut() {\n  return 0.9;\n}\n\n// Clicks\n"),
    ("on('pay', () => {\n  say('Thanks');\n});\n\n// Clicks\n", "on('pay', () => {\n  const parts = ['Thanks'];\n  say(parts.join());\n});\n\non('cut', () => {\n  return 0.9;\n});\n\n// Clicks\n"),
    ("function pay() {\n  if (paid) {\n    say('Thanks');\n  }\n}\n\n// Clicks\n",
     "function pay() {\n  if (paid) {\n    const parts = ['Thanks'];\n    say(parts.join());\n  }\n}\n\nfunction cut() {\n  if (code) {\n    return 0.9;\n  }\n}\n\n// Clicks\n"),
    ("<section>\n  <p>Thanks</p>\n</section>\n\n<footer>\n", "<section>\n  <p id='parts'>Thanks</p>\n  <p>parts</p>\n</section>\n\n<section>\n  <p>0.9</p>\n</section>\n\n<footer>\n"),
])
def test_a_bracket_goes_with_the_block_it_closes(shop, code):
    """New lines at the end of one block and another block after it, in one go: the last bracket is of the new block."""
    weave = play(None, ("shop", shop.encode()), ("code", code.encode()))
    first, second, _end = code.split("\n\n")
    assert [text.decode() for row, text in weave.shown()[1:] if row.by == {"code"}] == [line for line in first.splitlines(True) if "parts" in line] + ["\n"] + (second + "\n").splitlines(True)
    # An agent takes it out again by its own hands: it touched nothing of the others.
    weave.write("out", shop.replace("Thanks", "Thank you").encode())
    assert not [row.text for row, _new, _alone in weave.touched("out", {"code", "out"}) if b"Thanks" not in row.text]


def test_lines_given_back_come_with_their_brackets_and_no_stray_ones():
    pay, note, cut = "function pay() {\n  go();\n}\n", "function note() {\n  return 'n';\n}\n", "function cut() {\n  return 0.9;\n}\n"
    given = lambda *texts: "\n".join(texts).encode()  # noqa: E731

    def taken_out(after, *steps):
        weave = play(None, *steps)
        weave.write("out", after)
        told = [(row.text.decode().strip(), b"".join(one.text for one in instead).decode().strip()) for row, instead, _alone in weave.touched("out", {"code", "out"})]
        weave.give_back("out", {"code", "out"})
        return told, weave.text()
    steps = ("shop", given(pay)), ("note", given(pay, note)), ("code", given(pay, note, cut))
    # A whole function of another went with the one that was to go: its two lines are told of, and all of it comes back.
    assert taken_out(given(pay), *steps) == ([("function note() {", ""), ("return 'n';", "")], given(pay, note))
    # Written in one line: the same. And a bracket that became something else is told of by itself.
    short = given(pay, "const note = () => 'n';\n")
    told, text = taken_out(short, *steps)
    assert {was for was, _now in told} == {"function note() {", "return 'n';"} and text == given(pay, note)
    wait = "wait(() => {\n  go();\n});\n"
    assert taken_out(given(wait.replace("});", "}, 100);")), ("shop", given(wait)), ("code", given(wait, cut))) == ([("});", "}, 100);")], given(wait))
    # Whoever's bracket it is said to be, one whose block is there and closed does not come back a second time.
    weave = play(None, ("shop", given(pay)), ("code", given(pay, cut)))
    ends = [row for row in weave.rows if row.text == b"}\n"]
    ends[0].need, ends[0].by, ends[1].need, ends[1].by = ends[1].need, ends[1].by, ends[0].need, ends[0].by
    weave.write("out", given(pay))
    assert not weave.touched("out", {"code", "out"})
    weave.give_back("out", {"code", "out"})
    assert weave.text() == given(pay)


def test_work_that_lies_under_another_is_not_taken_back_with_the_rest():
    """It took away the one line of its own that is seen; the other is there, under what was built on it."""
    weave = play(b"sum = 1\n", ("a", b"sum = 1 + tax\n"), ("b", b"sum = 1 + tax + tip\n"), ("a", b"sum = 1 + tax + tip\nend\n"), ("a", b"sum = 1 + tax + tip\n"))
    assert without(weave, "b") == b"sum = 1 + tax\n" and standing(weave, "a") == {"b"}


def test_a_file_one_request_made_holds_what_others_wrote_in_it():
    weave = play(None, ("a", b"one\n"), ("b", b"one\ntwo\n"))
    assert standing(weave, "a") == {"b"} and without(weave, "a") is None and without(weave, "b") == b"one\n"


def test_two_that_wrote_the_same_place_without_seeing_each_other_are_told_apart():
    weave = play(b"line: grey\nrest\n", ("a", b"line: dark\nrest\n"))
    weave.on -= {"a"}
    weave.write("b", b"line: blue\nrest\n")
    assert weave.quarrels(weave.on | {"a"}) == {frozenset({"a", "b"})} and not weave.quarrels(weave.on)


def test_what_changed_past_the_app_is_a_layer_of_its_own_and_an_old_state_is_known_again():
    weave = play(b"one\ntwo\nthree\n", ("a", b"one\nTWO\nthree\n"))
    weave.seen_as(b"one\nTWO\nthree\nmine\n", "hand:1")  # the user's editor
    assert weave.on == {"a", "hand:1"} and without(weave, "a") == b"one\ntwo\nthree\nmine\n"
    # `git stash`, another branch, an editor's undo: a state the file was in before, and whose it was.
    weave.seen_as(b"one\nTWO\nthree\n", "hand:2")
    assert weave.on == {"a"} and weave.text() == b"one\nTWO\nthree\n"
    weave.seen_as(b"one\ntwo\nthree\n", "hand:3")
    assert weave.on == set()
    weave.seen_as(b"one\nTWO\nthree\nmine\n", "hand:4")
    assert weave.on == {"a", "hand:1"}
    weave.seen_as(None, "hand:5")  # the file was deleted by somebody
    assert weave.text() is None
    weave.seen_as(b"one\nTWO\nthree\nmine\n", "hand:6")
    assert weave.on == {"a", "hand:1"}


def test_the_memory_comes_back_from_the_disk_as_it_was():
    weave = play(b"f( 1 )\nend\n", ("a", b"f( 1 )\ng( 2 )\nend\n"), ("tidy", b"f(1)\ng(2)\nend\n"), ("b", b"f(1)\ng(2) + 1\nend\nlast\n"), ("c", "f(1)\ng(2) + 1\nend\nпоследняя\n".encode("cp1251")))
    again = Weave.load(json.loads(json.dumps(weave.dump())))
    everyone = sorted(weave.on)
    for mask in range(1 << len(everyone)):
        on = {name for index, name in enumerate(everyone) if mask >> index & 1}
        assert again.text(on) == weave.text(on), on
    assert again.on == weave.on and all(set(again.above(name)) == set(weave.above(name)) for name in everyone)
    again.write("d", b"other\n")
    assert again.text() == b"other\n" and without(again, "d") == weave.text()


def test_an_old_request_becomes_part_of_what_was_there():
    weave = play(b"one\ntwo\nthree\n", ("a", b"one\nTWO\nthree\n"), ("b", b"one\nTWO!\nthree\n"), ("c", b"one\nTWO!\nthree\nfour\n"))
    text = weave.text()
    weave.fold({"a", "b"})
    assert weave.text() == text and without(weave, "c") == b"one\nTWO!\nthree\n" and weave.layers() == {"c"}


def test_a_long_file_with_the_same_line_over_and_over_does_not_hold_anybody_up():
    import time
    base = b"    pass\n" * 9000
    lines = base.splitlines(keepends=True)
    lines[100:100] = [b"    first()\n"]
    lines[8000:8000] = [b"    second()\n"]
    began = time.monotonic()
    weave = play(base, ("a", b"".join(lines)))
    assert weave.text() == b"".join(lines) and without(weave, "a") == base and time.monotonic() - began < 6


NAME = re.compile(r"[a-z]+\d+_\d+")


@pytest.mark.parametrize("seed", range(4))
def test_random_evenings_lose_nothing_of_anybody(seed):
    """Several layers write into one file in turns. Each one nobody stands on is then switched off: nothing of it may stay
    and nothing of the others may go. (The machine that broke the first drafts of this memory in every third evening.)"""
    chance = random.Random(seed)
    for evening in range(260):
        base = [f"  'base0_{i}'," if chance.random() < .5 else f"base0_{i} = {i};" for i in range(chance.randint(2, 9))]
        weave, names, count = Weave(("\n".join(base) + "\n").encode()), ["ann", "bob", "cid", "dan"][:chance.randint(2, 4)], 0
        for _step in range(chance.randint(2, 9)):
            who, lines, act = chance.choice(names), (weave.text() or b"").decode().splitlines(), chance.choice(["add", "add", "tail", "drop", "swap", "build", "tidy"])
            count += 1
            fresh, at, new = f"{who}{evening % 7}_{count}", chance.randint(0, len(lines)), list(lines)
            row = min(at, len(lines) - 1)
            if act == "add":
                new[at:at] = [f"  {fresh}();"] + ([f"  {fresh}9();"] if chance.random() < .3 else [])
            elif act == "tail" and lines:
                new[-1] = lines[-1].rstrip(",") + ","
                new.append(f"  '{fresh}'")
            elif act == "drop" and lines:
                del new[row]
            elif act == "swap" and lines:
                new[row] = f"{fresh} = 0;"
            elif act == "build" and lines:
                new[row] = lines[row].rstrip(",;") + f" + {fresh};"
            elif act == "tidy":
                new = [line.replace("'", '"') for line in lines]
            if new == lines:
                continue
            after = ("\n".join(new) + "\n").encode() if new else b""
            weave.write(who, after)
            assert weave.text() == after
        full = weave.text().decode()
        there = set(NAME.findall(full))
        for one in sorted(weave.on):
            if weave.above(one):
                continue
            left = set(NAME.findall(without(weave, one).decode()))
            mine = {name for name in there if name.startswith(one)}
            assert not left & mine, (evening, one)
            assert not {name for name in there - mine - left if not name.startswith("base")}, (evening, one)
        assert weave.text().decode() == full


NAMES = [  # what it is, the file and the lines that give a name, the file and the lines that need it, the name
    ("Python: def", "a.py", "def delivery(w): return w * 120", "a.py", "print(delivery(3))", "delivery"),
    ("Python: from x import name", "a.py", "from codes import percent_of", "a.py", "print(percent_of('NEW10'))", "percent_of"),
    ("Python: from x import one, two", "a.py", "from codes import first_one, percent_of", "a.py", "print(percent_of('NEW10'))", "percent_of"),
    ("Python: import x as np", "a.py", "import numpy as np", "a.py", "print(np.mean([1, 2]))", "np"),
    ("Python: low, high = 1, 2", "a.py", "low, high = 1, 2", "a.py", "print(low)", "low"),
    ("Python: a function of another file", "codes.py", "def percent_of(code): return 10", "a.py", "from codes import percent_of\nprint(percent_of('NEW10'))", "percent_of"),
    ("Python: a function called through its file", "codes.py", "def percent_of(code): return 10", "a.py", "import codes\nprint(codes.percent_of('NEW10'))", "percent_of"),
    ("Python: an argument", "codes.py", "def total(rows, code=''): return 10", "a.py", "import codes\nprint(codes.total([], code='NEW10'))", "code"),
    ("Python: self.name =", "a.py", "class Rate:\n    def __init__(self):\n        self.rate = 120", "b.py", "def cost(cart, w):\n    return cart.rate * w", "rate"),
    ("Python: a key", "a.py", "row = {'kilos': 3}", "b.py", "def cost(row):\n    return row['kilos'] * 120", "kilos"),
    ("Python: import sys", "a.py", "import sys", "a.py", "sys.exit(1)", "sys"),
    ("JS: import name from", "a.js", 'import percentOf from "./codes.js";', "a.js", "show(percentOf(code));", "percentOf"),
    ("JS: import { name } from", "a.js", 'import { percentOf } from "./codes.js";', "a.js", "show(percentOf(code));", "percentOf"),
    ("JS: a function of another file", "codes.js", "export function percentOf(code) { return 10; }", "a.js", 'import { percentOf } from "./codes.js";\nshow(percentOf(code));', "percentOf"),
    ("JS: a function of another script of the page", "codes.js", "function percentOf(code) { return 10; }", "a.js", "show(percentOf(code));", "percentOf"),
    ("JS: const { name } = require", "a.js", 'const { percentOf } = require("./codes.js");', "a.js", "show(percentOf(code));", "percentOf"),
    ("JS: import * as", "a.js", 'import * as fs from "node:fs";', "a.js", "fs.readFileSync(name);", "fs"),
    ("React: const [open, setOpen]", "a.jsx", "const [open, setOpen] = useState(false);", "a.jsx", "button.onclick = () => setOpen(true);", "setOpen"),
    ("TypeScript: a method with a type", "a.ts", "class Cart {\n  delivery(w: number): number { return w * 120; }\n}", "b.ts", "show(cart.delivery(3));", "delivery"),
    ("C#: the brace on a new line", "a.cs", "public decimal DeliveryFor(Order order)\n{ return 120; }", "a.cs", "Show(DeliveryFor(order));", "DeliveryFor"),
    ("Go: a method", "a.go", "func (s *Store) Delivery(w int) int { return w * 120 }", "a.go", "show(store.Delivery(3))", "Delivery"),
    ("Kotlin: fun", "a.kt", "fun deliveryFor(w: Int): Int = w * 120", "a.kt", "show(deliveryFor(3))", "deliveryFor"),
    ("C++: a method", "a.cpp", "int Cart::delivery(int w) { return w * 120; }", "a.cpp", "show(cart.delivery(3));", "delivery"),
    ("PHP: $rate = 5", "a.php", "$rate = 5;", "a.php", "echo $total * $rate;", "rate"),
    ("CSS: --edge", "a.css", ":root { --edge: #263247; }", "b.css", ".box { border: 1px solid var(--edge); }", "edge"),
    ("CSS: a class", "a.css", ".pay { color: red; }", "b.html", '<b class="big pay">x</b>', "pay"),
    ("CSS: a class set by a script", "a.css", ".pay.sold { color: red; }", "b.js", 'button.classList.add("sold");', "sold"),
    ("CSS: @keyframes", "a.css", "@keyframes fade-in { from { opacity: 0; } }", "b.css", ".box { animation: fade-in .2s ease; }", "@fade-in"),
    ("JSON: a translation's key", "ru.json", '{\n  "homeTitle": "Home"\n}', "b.js", 'show(t("homeTitle"));', "homeTitle"),
    ("package.json: a library", "package.json", '{"dependencies": {\n  "lodash": "^4.17.0"\n}}', "b.js", 'import _ from "lodash";', "lodash"),
    ("SQL: CREATE TABLE", "a.sql", "CREATE TABLE orders (id INT);", "b.sql", "SELECT * FROM orders;", "orders"),
    ("SQL in a program", "a.py", "db.execute('CREATE TABLE IF NOT EXISTS orders (id INT)')", "b.py", "db.execute('SELECT * FROM orders')", "orders"),
    ("Rust: pub fn", "a.rs", "pub fn delivery(w: u32) -> u32 { w * 120 }", "a.rs", "show(delivery(3));", "delivery"),
    ("Ruby: def self.", "a.rb", "def self.delivery(w) = w * 120", "a.rb", "puts Cart.delivery(3)", "delivery"),
    ("HTML: id", "a.html", '<p id="total"></p>', "b.js", 'document.querySelector("#total").remove();', "total"),
    ("HTML: id made by a script", "a.js", "box.innerHTML = `<p id=\"cart-total\">${sum}</p>`;", "b.js", 'document.getElementById("cart-total").remove();', "cart-total"),
    ("HTML: a function of a script", "a.js", "function payNow() { go(); }", "b.html", '<button onclick="payNow()">Pay</button>', "payNow"),
    ("A picture", "img/logo.svg", "<svg></svg>", "b.html", '<img src="img/logo.svg">', "logo.svg"),
    ("An address of a server", "app.py", "@app.get('/api/cart/<id>')\ndef cart(id): return {}", "b.js", "const row = await fetch(`/api/cart/${id}`);", "/api/cart"),
    ("An address of a server in JS", "server.js", "app.post('/api/pay', (req, res) => { res.end(); });", "b.html", '<form action="/api/pay"></form>', "/api/pay"),
]


@pytest.mark.parametrize("text", ["const " * 30_000, "(" * 15_000 + "a" + ") => a" * 15_000, "`${" * 20_000, "a=>" * 40_000, "{a:" * 30_000], ids=["const", "arguments", "texts", "arrows", "keys"])
def test_a_tangled_script_holds_nobody_up(text):
    began = time.perf_counter()
    layer_names.read("a.js", text + "\n" * 1500, list(range(1501)))
    assert time.perf_counter() - began < 10  # it took 78 s


def lost(one, gives, other, needs):
    """The names the second one's lines are left without when the first one's lines go from the files."""
    page = lambda path, *texts: layer_names.read(path, "".join(text + "\n" for _who, text in texts), [(who, at) for who, text in texts for at in range(text.count("\n") + 1)])  # noqa: E731
    if one == other:
        now, then = {one: page(one, ("a", gives), ("b", needs))}, {one: page(one, ("b", needs))}
    else:
        now, then = {one: page(one, ("a", gives)), other: page(other, ("b", needs))}, {one: None}
    return {word for (who, _at), words in layer_names.missing(now, then).items() if who == "b" for word in words}


@pytest.mark.parametrize("what, one, gives, other, needs, name", NAMES, ids=[row[0] for row in NAMES])
def test_a_name_one_request_gives_and_another_needs_is_noticed(what, one, gives, other, needs, name):
    assert name in lost(one, gives, other, needs)
    assert not lost(other, needs, one, gives) - {name}  # and not the other way round


@pytest.mark.parametrize("what, one, gives, other, needs", [
    # A live model's program and the history of real projects: each of these was asked about in vain.
    ("a name within one function", "a.py", "def remove(rows):\n    for spend in rows:\n        print(spend)", "a.py", "def export(rows):\n    for spend in rows:\n        print(spend)"),
    ("a call at the end of a line", "a.py", "def one(rows):\n    rows.append(1)", "a.py", "def two(rows):\n    rows.append(2)"),
    ("in (...):", "a.py", "def one(sub):\n    if sub in ('-c', '--cat'):\n        return 1", "a.py", "def two(rows):\n    if 5 in rows:\n        return 2"),
    ("except ... as exc", "a.py", "try:\n    go = 1\nexcept ValueError as exc:\n    print(exc)", "a.py", "try:\n    stop = 1\nexcept OSError as exc:\n    print(exc)"),
    ("each file has its own import", "a.py", "import json\nprint(json)", "b.py", "import json\nprint(json)"),
    ("each script has its own function", "a.js", "import x from './x.js';\nfunction render() {}\nrender();", "b.js", "import x from './x.js';\nfunction render() {}\nrender();"),
    ("a name within one function of a script", "a.js", "function a(list) { const row = list[0]; return row; }", "a.js", "function b(list) { const row = list[1]; return row; }"),
    ("a script calls none of Python's methods", "a.py", "class Hub:\n    def adopt(self): pass", "b.js", "terminal.adopt(chat);"),
    ("a figure is no name", "a.py", "KEYS = {'0': 29, '8': 28}", "b.py", "VERSION = '2.0'"),
    ("the words of the language", "a.py", "def one(value):\n    return value * 2", "a.py", "def two(value):\n    return round(value)"),
    ("words of a remark", "a.js", "// delivery of the rows\nlet a = 1;", "a.js", "// the rows of delivery\nlet b = 2;"),
    ("prose", "README.md", "- `find` finds notes", "README.md", "- the numbers of find and remove"),
    ("values of a stylesheet", "a.css", ".note { padding: 12px 1em; color: #24553f; }", "a.css", ".box { padding: 12px 1em; color: #24553f; }"),
    ("the page's own events", "a.js", 'one.addEventListener("click", go);\nfunction go() {}', "b.js", 'two.addEventListener("click", () => {});'),
    ("another language: a word of its own", "a.go", "func One() int { total := 5; return total }", "a.go", "func Two() int { total := 6; return total }"),
])
def test_a_word_two_requests_have_in_common_holds_nobody(what, one, gives, other, needs):
    assert not lost(one, gives, other, needs) and not lost(other, needs, one, gives)


def test_what_older_lines_need_as_well_holds_nobody():
    """They did without it before, so it is not what the later ones stand on."""
    page = lambda path, text, who: layer_names.read(path, text, [who])  # noqa: E731
    now = {"a.js": page("a.js", "const ALSO = { show_once: 1 };\n", 5), "old.js": page("old.js", "read(settings.show_once);\n", 0), "new.js": page("new.js", "write(settings.show_once);\n", 7)}
    assert layer_names.missing(now, {"a.js": None}, born=lambda line, word="": line) == {}
    del now["old.js"]
    assert layer_names.missing(now, {"a.js": None}, born=lambda line, word="": line) == {7: {"show_once": {5}}}


@pytest.mark.parametrize("path, whole, broken", [
    ("a.py", "def one():\n    return 1\n", "def one():\nreturn 1\n"), ("a.json", '{\n  "a": 1,\n  "b": 2\n}\n', '{\n  "a": 1,\n}\n'),
    ("a.js", "if (a) {\n  go(`${{ b: 1 }.b} }`);\n}\n", "if (a) {\n  go();\n"), ("a.css", ".a {\n  color: red;\n}\n", ".a {\n  color: red;\n}\n}\n"),
])
def test_a_file_that_falls_apart_is_told_from_a_whole_one(path, whole, broken):
    lines = lambda text: list(range(text.count("\n")))  # noqa: E731
    assert layer_names.read(path, whole, lines(whole)).fault is None and layer_names.read(path, broken, lines(broken)).fault is not None


# Git on Windows writes files with other line ends than they had (core.autocrlf) ----------------------------------------------
def test_a_state_is_known_again_with_other_line_ends():
    weave = Weave(b"a\nb\n")
    weave.write("one", b"a\nb\nc\n")
    weave.write("two", b"a\nb2\nc\n")
    weave.seen_as(b"a\r\nb\r\n", "hand")  # git stash
    assert weave.on == set() and weave.text() == b"a\r\nb\r\n" and weave.layers() == {"one", "two"}
    weave.seen_as(b"a\r\nb2\r\nc\r\n", "hand")  # git stash pop
    assert weave.on == {"one", "two"} and weave.text() == b"a\r\nb2\r\nc\r\n" and weave.layers() == {"one", "two"}
    assert weave.text({"one"}) == b"a\r\nb\r\nc\r\n" and weave.text(set()) == b"a\r\nb\r\n"


def test_only_the_line_ends_changed_and_that_is_nobodys_work():
    weave = Weave(b"a\nb\n")
    weave.write("one", b"a\nb\nc\n")
    weave.seen_as(b"a\r\nb\r\nc\r\n", "hand")
    assert weave.on == weave.layers() == {"one"} and weave.text() == b"a\r\nb\r\nc\r\n"
    weave.write("two", b"a\r\nb\r\nc\r\nd\r\n")
    assert weave.text({"two"}) == b"a\r\nb\r\nd\r\n"


def test_line_ends_of_both_kinds_are_kept_byte_for_byte():
    weave = Weave(b"a\nb\r\nc")
    weave.write("one", b"a\nb\r\nc\nd\n")
    weave.seen_as(b"a\r\nb\nc\nd\n", "hand")
    assert weave.text() == b"a\r\nb\nc\nd\n"
    weave.seen_as(b"a\nb\r\nc", "hand2")
    assert weave.text() == b"a\nb\r\nc"
    picture = Weave(b"\0\n\n")
    picture.write("one", b"\0\r\n\n")  # no line ends at all: bytes
    picture.seen_as(b"\0\n\r\n", "hand")
    assert picture.text() == b"\0\n\r\n" and "hand" in picture.on
