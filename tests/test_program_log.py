"""The journal of a security program (sim_gui/services/program_log.py): a line for every network action
and every refusal, each carrying the print of the one before, no secrets in it, CSV and JSONL to keep."""
from __future__ import annotations

import csv
import io
import json
import time

import pytest

from sim_gui.services.program_log import Journal

TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"


@pytest.fixture
def journal(tmp_path):
    journal = Journal(tmp_path / "p1")
    yield journal
    journal.close()


def add(journal, **more):
    journal.add(**{"chat": "c1", "who": "agent", "tool": "http_request", "target": "https://example.com/", "method": "GET",
                   "result": "200", "rule": "*.example.com", **more})


def rows(journal):
    journal.flush()
    return [json.loads(line) for line in journal.path.read_text(encoding="utf-8").splitlines()]


def test_every_line_carries_the_print_of_the_one_before(journal):
    for number in range(3):
        add(journal, target=f"https://example.com/{number}")
    first, second, third = rows(journal)
    assert (first["n"], second["n"], third["n"]) == (1, 2, 3)
    assert first["before"] == "" and second["before"] == first["print"] and third["before"] == second["print"]
    assert first["at"].endswith("+00:00") and first["target"] == "https://example.com/0"
    assert journal.check() == {"ok": True, "lines": 3, "line": 0}


@pytest.mark.parametrize("harm, line", [
    (lambda lines: lines[:1] + [lines[1].replace('"200"', '"500"')] + lines[2:], 2),   # a line changed
    (lambda lines: lines[:1] + lines[2:], 2),                                          # a line taken out
    (lambda lines: [lines[1], lines[0], *lines[2:]], 1),                               # two lines swapped
    (lambda lines: lines[:3], 4),                                                      # the end cut off
    (lambda lines: lines + [lines[3]], 5),                                             # a line put in
    (lambda lines: lines[:2] + ["not json", *lines[2:]], 3),
])
def test_a_change_made_later_shows_and_where(tmp_path, harm, line):
    journal = Journal(tmp_path / "p1")
    for _ in range(4):
        add(journal)
    journal.close()
    lines = journal.path.read_text(encoding="utf-8").splitlines()
    journal.path.write_text("\n".join(harm(lines)) + "\n", encoding="utf-8")
    again = Journal(tmp_path / "p1")
    try:
        assert again.check() == {"ok": False, "lines": len(harm(lines)), "line": line}
    finally:
        again.close()


def test_the_journal_goes_on_after_a_restart(tmp_path):
    first = Journal(tmp_path / "p1")
    add(first)
    first.close()
    second = Journal(tmp_path / "p1")
    add(second, tool="run_command")
    second.close()
    kept = [json.loads(line) for line in second.path.read_text(encoding="utf-8").splitlines()]
    assert [row["n"] for row in kept] == [1, 2] and kept[1]["before"] == kept[0]["print"]
    third = Journal(tmp_path / "p1")
    assert third.check()["ok"]
    third.close()


def test_no_secret_is_written_down(journal):
    add(journal, target=f"https://example.com/?token={TOKEN}&q=shoes", note=f"Authorization: Bearer abcdef0123456789abcdef0123456789")
    add(journal, target="https://me:hunter2secret@example.com/", note="Cookie: session=abc123; theme=dark")
    text = "\n".join(json.dumps(row) for row in rows(journal))
    assert TOKEN not in text and "abcdef0123456789" not in text and "hunter2secret" not in text and "abc123" not in text
    assert "q=shoes" in text


def test_the_page_reads_it_newest_first_and_by_filters(journal):
    add(journal, chat="c1", target="https://example.com/a")
    add(journal, chat="c2", who="subagent: Scout", tool="run_command", target="evil.test:443", result="refused", rule="")
    add(journal, chat="c2", target="https://api.example.com/b", result="500")
    assert [row["target"] for row in journal.view()["rows"]] == ["https://api.example.com/b", "evil.test:443", "https://example.com/a"]
    assert [row["n"] for row in journal.view(chat="c2")["rows"]] == [3, 2]
    assert [row["n"] for row in journal.view(result="refused")["rows"]] == [2]
    assert [row["n"] for row in journal.view(text="API.example")["rows"]] == [3]
    assert [row["n"] for row in journal.view(tool="run_command")["rows"]] == [2]
    page = journal.view(limit=2)
    assert [row["n"] for row in page["rows"]] == [3, 2] and page["more"] is True
    assert [row["n"] for row in journal.view(limit=2, before=2)["rows"]] == [1]


def test_it_is_given_out_as_jsonl_and_as_a_table(journal):
    add(journal, target="https://example.com/a")
    add(journal, target="=cmd|' /C calc'!A0", result="refused")
    lines = journal.export("jsonl").splitlines()
    assert [json.loads(line)["n"] for line in lines] == [1, 2]
    table = list(csv.DictReader(io.StringIO(journal.export("csv").lstrip("\ufeff"))))
    assert table[0]["target"] == "https://example.com/a" and table[0]["print"]
    assert table[1]["target"].startswith("'=")  # a spreadsheet runs no formula out of an address


def test_an_address_of_any_length_holds_nobody_up(journal):
    began = time.monotonic()
    journal.add(target="https://shop.test/?q=1&" + "token" * 50_000, note="a" * 200_000, tool="http_request")
    assert time.monotonic() - began < 0.5 and len(journal.view()["rows"][0]["target"]) == 2000
