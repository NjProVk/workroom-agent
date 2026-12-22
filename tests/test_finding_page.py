"""What the findings panel asks of the app (sim_gui/finding_page.py): the findings of the chat's program with their
scores and classes, the user's own words and decisions, evidence from a file, and nothing outside the chat's folder."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from PySide6.QtWidgets import QFileDialog
import pytest

from test_program_hub import app, program, started  # noqa: F401 (fixture)
from test_program_page import ask  # noqa: F401 (fixture)

ORDER = {"title": "Somebody else's order opens by its number", "target": "https://api.shop.test", "place": "GET /orders/{id}", "kind": "CWE-639", "steps": "1. Log in",
         "cvss": "CVSS:4.0/AV:N/AC:L/AT:N/PR:L/UI:N/VC:H/VI:N/VA:N/SC:N/SI:N/SA:N", "evidence": "GET /orders/7 -> 200"}
PICTURE = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


@pytest.fixture
def chat(app):  # noqa: F811
    program(app, targets=["*.shop.test"])
    session, _engine = started(app, app.shop, title="Orders")
    return session


def test_the_panel_shows_the_findings_of_the_chats_program(app, ask, chat):  # noqa: F811
    assert ask("findings", id=chat["id"])["rows"] == []
    app.program_hub.finding_save(chat, ORDER)
    app.program_hub.finding_save(chat, {**ORDER, "place": "GET /login", "kind": "something of its own", "cvss": "I would say high"})
    told = ask("findings", id=chat["id"])
    first, second = told["rows"]
    assert told["program"]["name"] == "Shop" and told["problem"] == "" and first["id"] == "F1"
    assert (first["score"]["score"], first["score"]["level"], first["score"]["version"]) == (7.1, "high", "4.0")
    assert (first["class"]["cwe"], first["class"]["vrt_name"], first["class"]["wstg"]) == ("CWE-639", "Broken Access Control (BAC) > Insecure Direct Object References (IDOR)", "WSTG-ATHZ-04")
    assert second["score"] is None and second["class"] is None
    # Where no program is in force there is nothing to show, and the badge of the chat knows how many there are.
    other, _engine = started(app, app.other)
    assert ask("findings", id=other["id"]) is None and ask("program_chat", id=chat["id"])["findings"] == 2


def test_the_page_hears_of_a_finding_at_once(app, chat):  # noqa: F811
    heard = []
    app.changed.connect(lambda raw: heard.append(json.loads(raw)))
    app.program_hub.finding_save(chat, ORDER)
    assert [row["payload"] for row in heard if row["type"] == "findings"] == [{"program": app.program_hub.programs.rows[0]["id"], "count": 1}]


def test_a_vector_is_scored_as_it_is_put_together(app, ask):  # noqa: F811
    told = ask("finding_score", vector=ORDER["cvss"])
    assert told["score"] == 7.1 and told["metrics"]["PR"] == "L"
    assert ask("finding_score", vector="CVSS:4.0/AV:N") is None
    choices = ask("finding_choices")
    assert choices["cvss"]["3.1"][0] == ["AV", ["N", "A", "L", "P"]] and {"cwe": "CWE-639"}.items() <= choices["classes"][0].items()


def test_the_user_writes_decides_and_deletes(app, ask, chat):  # noqa: F811
    here = app.program_hub.programs.rows[0]["id"]
    told = ask("finding_edit", program=here, id="", fields={"title": "Mine", "target": "https://shop.test", "kind": "CWE-601"})
    assert told["saved"] == "F1" and told["rows"][0]["title"] == "Mine"
    assert ask("finding_edit", program=here, id="F1", fields={"title": ""})["problem"] == "findingEmpty"
    assert ask("finding_state", program=here, id="F1", state="confirmed")["rows"][0]["state"] == "confirmed"
    assert ask("finding_remove", program=here, id="F1")["rows"] == []
    assert "error" in ask("finding_edit", program="nobody", id="F1", fields={})


def test_evidence_comes_from_a_text_or_a_file_and_is_shown(app, ask, chat, tmp_path, monkeypatch):  # noqa: F811
    here = app.program_hub.programs.rows[0]["id"]
    app.program_hub.finding_save(chat, {**ORDER, "evidence": ""})
    told = ask("finding_evidence_add", program=here, id="F1", title="The answer", text="200 OK\nSet-Cookie: sid=abcdefgh")
    entry = told["rows"][0]["evidence"][0]
    shown = ask("finding_evidence", program=here, id="F1", print=entry["print"])
    assert shown["kind"] == "text" and "200 OK" in shown["text"] and "abcdefgh" not in shown["text"]
    shot = tmp_path / "order.png"
    shot.write_bytes(PICTURE)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(shot), ""))
    entry = ask("finding_evidence_add", program=here, id="F1", choose=True)["rows"][0]["evidence"][1]
    assert entry["kind"] == "image" and ask("finding_evidence", program=here, id="F1", print=entry["print"])["image"].startswith("data:image/png;base64,")
    wrong = tmp_path / "tool.exe"
    wrong.write_bytes(b"MZ")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(wrong), ""))
    assert ask("finding_evidence_add", program=here, id="F1", choose=True)["problem"] == "findingNoEvidence"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: ("", ""))
    assert len(ask("finding_evidence_add", program=here, id="F1", choose=True)["rows"][0]["evidence"]) == 2  # thought better of it
    assert len(ask("finding_evidence_drop", program=here, id="F1", print=entry["print"])["rows"][0]["evidence"]) == 1


def test_the_agent_gives_a_picture_from_its_folder_and_from_nowhere_else(app, chat, tmp_path):  # noqa: F811
    (app.shop / "shots").mkdir()
    (app.shop / "shots" / "order.png").write_bytes(PICTURE)
    said = app.program_hub.finding_save(chat, {**ORDER, "evidence": "", "evidence_file": "shots/order.png", "evidence_title": "The page"})
    (row,) = app.program_hub.findings(app.program_hub.programs.rows[0]["id"]).rows
    assert "Saved as F1" in said and [(entry["kind"], entry["title"]) for entry in row["evidence"]] == [("image", "The page")]
    outside = tmp_path / "key.txt"
    outside.write_text("private", encoding="utf-8")
    for path in (str(outside), "../key.txt", "shots/none.png", "C:/Windows/win.ini"):
        said = app.program_hub.finding_save(chat, {**ORDER, "evidence": "", "evidence_file": path})
        assert "evidence_file" in said and len(row["evidence"]) == 1, path


# Given out ------------------------------------------------------------------------------------------------------------
def test_a_report_is_copied_and_the_findings_are_saved_to_a_file(app, ask, chat, tmp_path, monkeypatch):  # noqa: F811
    here = app.program_hub.programs.rows[0]["id"]
    app.program_hub.finding_save(chat, ORDER)
    app.program_hub.finding_save(chat, {**ORDER, "place": "GET /carts/{id}", "title": "And her cart"})
    text = ask("finding_report", program=here, ids=["F2"], kind="bugcrowd")["text"]
    assert text.startswith("# And her cart") and "**VRT:**" in text and "Somebody else" not in text
    asked = []

    def choose(_parent, _title, name, _filter):
        asked.append(Path(name).name)
        return str(tmp_path / Path(name).name), ""
    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    assert [ask("findings_export", program=here, kind=kind)["file"] for kind in ("hackerone", "json", "sarif", "archive")] == asked
    assert asked == ["Shop-hackerone.md", "Shop-findings.json", "Shop-findings.sarif", "Shop-findings.zip"]
    assert json.loads((tmp_path / asked[1]).read_text(encoding="utf-8"))["findings"][0]["id"] == "F1" and (tmp_path / asked[3]).read_bytes().startswith(b"PK")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: ("", ""))
    assert ask("findings_export", program=here, kind="json") == {"file": ""}
    assert "error" in ask("findings_export", program=here, kind="exe")
