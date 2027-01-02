"""An edit changes what it names and nothing else. Models quote a file a little wrong: a line break too many, another
indentation, a neighbouring line from memory. Such an edit goes where it was meant, or is refused; it took letters and
lines of the file with it and reported success."""
from __future__ import annotations

import random

import pytest

from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.tools import file_tools

CART = "class Cart:\n    def total(self):\n        s = 0\n        for i in self.items:\n            s += i.price\n        return s\n"
TABS = "def f():\n\tif x:\n\t\ty = 1\n\treturn y\n"
SETTINGS = ["host = 'db'", "port = 5432", "user = 'shop'", "retries = 7", "timeout = 30", "pool = 4", "ssl = True", "schema = 'main'",
            "debug = False", "name = 'shop'"]


@pytest.fixture(autouse=True)
def folder(monkeypatch, tmp_path):
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr("agent_sim.core.confirmation.CONFIRMATION_INTERACTIVE", False)
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        yield tmp_path


def put(folder, text):
    (folder / "a.py").write_text(text, encoding="utf-8", newline="\n")
    file_tools.clear_read_cache()
    file_tools.forget_files()


def text(folder):
    return (folder / "a.py").read_bytes().decode("utf-8")


def edit(**args):
    return file_tools.edit_file.invoke({"path": "a.py", **args})


def patch(*hunks, old="a/a.py"):
    return file_tools.apply_patch.invoke({"patch": "".join(f"--- {old}\n+++ b/a.py\n{hunk}" for hunk in hunks)})


def piece(lines, header="@@ -1,10 +1,10 @@"):
    return header + "\n" + "".join(line + "\n" for line in lines)


def lines(*rows):
    return "\n".join(rows) + "\n"


@pytest.mark.parametrize("was, old, new, now", [
    ("a = 1\nb = 2\n", "a = 1\n\n", "a = 5\n\n", "a = 5\nb = 2\n"),
    ("x = 1\ndef pay(s):\n    return s\n", "x = 1\n\n\n", "x = 2\n\n\n", "x = 2\ndef pay(s):\n    return s\n"),
    ("total = 0\nfor i in cart:\n    total += i\n", "\ntotal = 0\n", "\ntotal = 1\n", "total = 1\nfor i in cart:\n    total += i\n"),
    ("x\n\na = 1\nb = 2\n", "\na = 1\n\n", "a = 5\n\n", "x\na = 5\nb = 2\n"),  # the break in front is the file's, and goes as asked
    ("a = 1\nb = 2", "b = 2\n", "b = 3\n", "a = 1\nb = 3"),
    ("a = 1  \nb = 2\n", "a = 1\n", "a = 5\n", "a = 5  \nb = 2\n"),
    ("a = 1\nb = 2\nc = 3\n", "b = 2\n\n", "", "a = 1\nc = 3\n"),
    ("a = 1\nb = 2", "b = 2\n", "", "a = 1\n"),
    ("a = 1  # old\nb = 2\n", "  # old\n\n", "", "a = 1\nb = 2\n"),
    ("a = 1\nb = 2\n\nc = 3\n", "\n\nb = 2\n", "", "a = 1\n\nc = 3\n"),  # its own break is quoted: the empty line after it stays
    ("a = 1\n\nb = 2\n", "a = 1\n\n", "a = 5\n", "a = 5\nb = 2\n"),  # quoted as it is: every break of it was meant
])
def test_a_break_too_many_takes_nothing_with_it(folder, was, old, new, now):
    put(folder, was)
    assert "1 replacement(s)" in edit(old_string=old, new_string=new)
    assert text(folder) == now


@pytest.mark.parametrize("was, old, why", [
    ("x = 0\n\ny = 1\nx = 0\nz = 1\n", "x = 0\n\n\n", "not unique (found 2 times)"),
    ("aa = 10\nb = 2\n", "a = 1\n\n", "not found"),
    ("a = 1\n\nx = 0\nb = 2\nx = 0\nc = 3\n", "\nx = 0\n\n", "not unique (found 2 times)"),  # a break in front of one of them
    ("[0, 0],\n[0, 0],\n[0, 0],\n", "[0, 0],\n[0, 0],\n", "not unique (found 2 times)"),  # quoted as it is: the first two or the last two?
])
def test_what_a_break_told_apart_is_not_guessed(folder, was, old, why):
    put(folder, was)
    assert why in edit(old_string=old, new_string="x = 9\n")
    assert text(folder) == was


def test_places_one_over_another_are_told_apart_only_when_it_matters(folder):
    put(folder, "a\n\n\n\nb\n")
    assert "1 replacement(s)" in edit(old_string="\n\n\n", new_string="\n\n")
    assert text(folder) == "a\n\n\nb\n"
    put(folder, "aaaaa\n")
    assert "2 replacement(s)" in edit(old_string="aa", new_string="b", replace_all=True)
    assert text(folder) == "bba\n"


def test_every_place_is_changed_when_all_were_asked_for(folder):
    put(folder, "a = 1\nb = 2\na = 1\n")
    assert "2 replacement(s)" in edit(old_string="a = 1\n\n", new_string="a = 5\n\n", replace_all=True)
    assert text(folder) == "a = 5\nb = 2\na = 5\n"


@pytest.mark.parametrize("was, hunk, now", [
    pytest.param(CART, piece([" s = 0", " for i in self.items:", "-    s += i.price", "+    s += i.price * i.count", " return s"], "@@ -3,4 +3,4 @@"),
                 CART.replace("i.price", "i.price * i.count"), id="less indentation than in the file"),
    pytest.param("a = 1\nb = 2\n", piece(["     a = 1", "+    c = 3", "     b = 2"], "@@ -1,2 +1,3 @@"), "a = 1\nc = 3\nb = 2\n", id="more of it"),
    pytest.param(TABS, piece(["     if x:", "         y = 1", "+        z = 2", "     return y"], "@@ -2,3 +2,4 @@"),
                 TABS.replace("\t\ty = 1\n", "\t\ty = 1\n\t\tz = 2\n"), id="blanks for tabs"),
    pytest.param(lines(*SETTINGS), piece([" " + row.replace("7", "3") for row in SETTINGS[:-1]] + ["-name = 'shop'", "+name = 'store'"]),
                 lines(*SETTINGS[:-1], "name = 'store'"), id="a neighbour from memory"),
    pytest.param(lines(*SETTINGS[:3], "new = 1", *SETTINGS[3:]), piece([" " + row for row in SETTINGS[:-1]] + ["-name = 'shop'", "+name = 'store'"]),
                 lines(*SETTINGS[:3], "new = 1", *SETTINGS[3:-1], "name = 'store'"), id="a line the patch does not know of"),
    pytest.param(lines(*SETTINGS, "last = 1"), piece(["-host = 'db'", "+host = 'web'"] + [" " + row for row in SETTINGS[1:]] + [""]),
                 lines("host = 'web'", *SETTINGS[1:], "last = 1"), id="an empty line after the piece"),
    pytest.param("1\n2\n3\n4\n", piece(["+new"], "@@ -2,0 +3,1 @@"), "1\n2\nnew\n3\n4\n", id="no neighbours: after the line named, as git has it"),
])
def test_a_patch_changes_only_its_own_lines(folder, was, hunk, now):
    put(folder, was)
    assert patch(hunk).startswith("Patch applied")
    assert text(folder) == now


def test_a_piece_is_moved_only_by_those_before_it_in_the_file(folder):
    put(folder, lines(*"123456789abcdef"))
    answer = patch(piece([f"-{n}" for n in range(3, 9)], "@@ -3,6 +3,0 @@") + piece(["+new"], "@@ -1,0 +1,1 @@"))
    assert answer.startswith("Patch applied") and text(folder) == lines("1", "new", "2", *"9abcdef")


@pytest.mark.parametrize("was, hunk", [
    pytest.param(lines(*SETTINGS), piece([" " + row for row in SETTINGS[:3]] + ["-retries = 3", "+retries = 5"] + [" " + row for row in SETTINGS[4:]]),
                 id="the line it takes away is another one"),
    pytest.param(CART, piece([" for i in self.items:", "+print(i)", " s += i.price"], "@@ -4,2 +4,3 @@"), id="an indentation nobody can tell"),
    pytest.param(lines(*SETTINGS[:3], "new = 1", *SETTINGS[3:]), piece([" " + row for row in SETTINGS[:3]] + ["+mine = 1"] + [" " + row for row in SETTINGS[3:]]),
                 id="before or after the line it does not know of"),
    pytest.param("1\n2\n3\n4\n", piece(["+new"], "@@ -2,3 +2,4 @@"), id="no neighbours though the header counts them"),
])
def test_a_patch_that_cannot_be_laid_is_refused(folder, was, hunk):
    put(folder, was)
    answer = patch(hunk)
    assert answer.startswith("Error") and "hunk #1" in answer
    assert text(folder) == was


@pytest.mark.parametrize("tail", ["", "\n"])
def test_a_new_file_is_as_the_patch_has_it(folder, tail):
    assert "created" in patch(piece(["+a = 1", "+b = 2"], "@@ -0,0 +1,2 @@") + tail, old="/dev/null")
    assert text(folder) == "a = 1\nb = 2\n"


def test_a_file_named_twice_in_a_patch_gets_both_changes(folder):
    put(folder, "a = 1\nb = 2\nc = 3\nd = 4\n")
    answer = patch(piece(["-a = 1", "+a = 5", " b = 2"], "@@ -1,2 +1,2 @@"), piece([" c = 3", "-d = 4", "+d = 8"], "@@ -3,2 +3,2 @@"))
    assert answer.startswith("Patch applied") and answer.count("patched: ") == 1
    assert text(folder) == "a = 5\nb = 2\nc = 3\nd = 8\n"


def test_whatever_is_a_little_off_the_rest_of_the_file_stays(folder):
    """Changes of a made-up file, each quoted wrong in one way. Every line has a name of its own, so what was lost, doubled or put elsewhere is seen."""
    dice, done = random.Random(7), {}
    for number in range(400):
        rows = [" " * 4 * dice.randrange(3) + f"line_{n} = {n}" for n in range(40)]
        start, taken, before, after = dice.randrange(8, 24), dice.randrange(3), dice.randrange(1, 8), dice.randrange(1, 8)
        lead = rows[start][:len(rows[start]) - len(rows[start].lstrip())]
        gone, added = rows[start:start + taken], [f"{lead}added_{n} = {n}" for n in range(dice.randrange(1, 4))]
        quoted = [(" ", row) for row in rows[start - before:start]] + [("-", row) for row in gone] + [("+", row) for row in added] + \
                 [(" ", row) for row in rows[start + taken:start + taken + after]]
        kind = dice.choice(["as it is", "a neighbour", "less indentation", "a new line", "a wrong number", "an empty line"])
        place, file = start - before + 1, list(rows)
        if kind == "a neighbour":
            at = dice.choice([n for n, (sign, _row) in enumerate(quoted) if sign == " "])
            quoted[at] = (" ", quoted[at][1].replace("=", "= 1 +"))
        elif kind == "less indentation":
            file = ["    " + row for row in rows]
        elif kind == "a new line":
            file.insert(dice.randrange(start - before, start + taken + after), "stranger = 1")
        elif kind == "a wrong number":
            place = dice.randrange(1, 40)
        count = len([1 for sign, _row in quoted if sign != "+"])
        put(folder, lines(*file))
        answer = patch(piece([sign + row for sign, row in quoted] + [""] * (kind == "an empty line"), f"@@ -{place},{count} +{place},{count} @@"))
        now = text(folder)
        refused = answer.startswith("Error")
        done.setdefault(kind, []).append(not refused)
        if refused:
            assert now == lines(*file), (number, kind)
            continue
        shift = "    " if kind == "less indentation" else ""
        assert [row for row in now.splitlines() if "added_" not in row] == [row for row in file if row[len(shift):] not in gone], (number, kind, answer)
        assert [row for row in now.splitlines() if "added_" in row] == [shift + row for row in added], (number, kind, answer)
        if kind != "a new line":
            assert now.splitlines().index(shift + added[0]) == start, (number, kind, answer)
    for kind in ("as it is", "less indentation", "a wrong number", "an empty line"):
        assert all(done[kind]), kind  # these are laid every time, not refused
    assert any(done["a neighbour"]) and any(done["a new line"])
