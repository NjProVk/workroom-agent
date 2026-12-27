"""A change of a file is asked about as it will be written: what the question leaves out would be approved unseen."""
import re

import pytest

from agent_sim.core import confirmation
from agent_sim.tools import file_tools

ROWS = [f"const price{n} = {n};  // row {n} of the cart" for n in range(40)]


@pytest.fixture
def asked(monkeypatch, tmp_path):
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr(confirmation, "CONFIRMATION_INTERACTIVE", True)
    questions = []
    monkeypatch.setattr(confirmation, "confirm_action", lambda message, **_more: questions.append(message) or True)
    (tmp_path / "cart.js").write_text("\n".join(ROWS) + "\n", encoding="utf-8")
    return questions


def new(row):
    return row.replace("const", "let")


CALLS = {
    "write_file": {"path": "cart.js", "content": "\n".join(new(row) for row in ROWS) + "\n"},
    "edit_file": {"path": "cart.js", "old_string": "\n".join(ROWS[:30]), "new_string": "\n".join(new(row) for row in ROWS[:30])},
    "multi_edit": {"path": "cart.js", "edits": [{"old_string": ROWS[n], "new_string": new(ROWS[n])} for n in (1, 20, 38)]},
    "apply_patch": {"patch": "--- a/cart.js\n+++ b/cart.js\n@@ -1,30 +1,30 @@\n" + "".join(f"-{row}\n" for row in ROWS[:30]) + "".join(f"+{new(row)}\n" for row in ROWS[:30])},
}


@pytest.mark.parametrize("tool", CALLS)
def test_every_line_of_a_change_is_in_the_question(asked, tool):
    getattr(file_tools, tool).invoke(CALLS[tool])
    assert len(asked) == 1
    changed = {"write_file": range(40), "edit_file": range(30), "multi_edit": (1, 20, 38), "apply_patch": range(30)}[tool]
    lines = asked[0].splitlines()
    for n in changed:
        assert "-" + ROWS[n] in lines and "+" + new(ROWS[n]) in lines, n


def test_a_very_long_change_ends_at_a_whole_line_and_says_how_many_are_left(asked, monkeypatch):
    monkeypatch.setattr(file_tools, "DIFF_PREVIEW_CHARS", 1000)
    file_tools.write_file.invoke({"path": "new.js", "content": "\n".join(ROWS) + "\n"})
    shown = [line for line in asked[0].splitlines() if line.startswith("+const")]
    assert shown == ["+" + row for row in ROWS[:len(shown)]] and 10 < len(shown) < 30
    assert re.search(rf"\[preview truncated: {40 - len(shown)} more line", asked[0])
    monkeypatch.setattr(file_tools, "DIFF_PREVIEW_CHARS", 4000)
    monkeypatch.setattr(file_tools, "DIFF_PREVIEW_LINES", 13)  # the names of the file, the place and ten lines
    file_tools.write_file.invoke({"path": "other.js", "content": "\n".join(ROWS) + "\n"})
    assert sum(line.startswith("+const") for line in asked[1].splitlines()) == 10 and "truncated: 30 more line" in asked[1]


def test_a_file_of_one_endless_line_shows_where_it_begins(asked):
    file_tools.write_file.invoke({"path": "app.min.js", "content": "x=1;" * 5000})
    line = next(line for line in asked[0].splitlines() if line.startswith("+x=1;"))
    assert 1000 < len(line) <= 4100


def test_another_long_value_is_still_cut(asked):
    @confirmation.require_confirmation("Send {text}?", tool="send_note")
    def send_note(text):
        return "sent"
    assert send_note(text="word " * 500) == "sent"
    assert len(asked[0]) < 600
