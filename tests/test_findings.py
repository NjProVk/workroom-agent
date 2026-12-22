"""The findings of a security program (sim_gui/services/findings.py): each kept once, however many blocks,
rounds and chats come upon it; the agent finds, adds and does it again, and only the user confirms."""
from __future__ import annotations

import base64
import hashlib
import json

import pytest

from sim_gui.services.findings import Findings, Unusable

ORDER = {"title": "Somebody else's order opens by its number", "target": "https://api.shop.test", "place": "GET /orders/10481", "kind": "CWE-639",
         "steps": "1. Log in as A. 2. Ask for B's order.", "evidence": "GET /orders/10481 -> 200, name and address of B"}


def by(chat="chat-1", who="scheme: Check", number=1, run="run-1", **more):
    return {"chat": chat, "title": "Check · Audit", "who": who, "run": run, "scheme": "Audit", "round": number, **more}


@pytest.fixture
def findings(tmp_path):
    return Findings(tmp_path)


def test_a_finding_is_kept_with_its_way_and_without_secrets(findings, tmp_path):
    row, what = findings.save({**ORDER, "evidence": "GET /orders/10481\nCookie: session=abcdef123456\n-> 200", "evidence_title": "The answer"}, by())
    assert (row["id"], what, row["state"], row["repeated"]) == ("F1", "found", "draft", None)
    again = Findings(tmp_path)
    kept = again.get("f1")
    assert kept == row and [(line["what"], line["who"], line["round"], line["scheme"]) for line in kept["way"]] == [("found", "scheme: Check", 1, "Audit")]
    (evidence,) = kept["evidence"]
    assert evidence["title"] == "The answer" and "abcdef123456" not in again.text(evidence) and "-> 200" in again.text(evidence)
    assert "abcdef123456" not in (tmp_path / "findings.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("change", [
    {}, {"place": "GET /orders/10482"}, {"place": "/orders/{id}"}, {"place": "https://api.shop.test/orders/7?lang=en"}, {"place": "get /Orders/:id/"},
    {"kind": "IDOR"}, {"kind": "Insecure Direct Object Reference (CWE-639)"}, {"target": "API.shop.test:443"},
    {"place": "GET /orders/6f9619ff-8b86-d011-b42d-00cf4fc964ff"},
])
def test_the_same_place_and_class_is_the_same_finding(findings, change):
    findings.save(ORDER, by())
    row, what = findings.save({**ORDER, **change, "title": "Said in other words", "evidence": "And once more"}, by("chat-2", "scheme: Repeat"))
    assert (row["id"], what, len(findings.rows), row["title"]) == ("F1", "added", 1, ORDER["title"])


@pytest.mark.parametrize("change", [
    {"place": "GET /orders/10481/items"}, {"place": "DELETE /orders/10481"}, {"target": "https://www.shop.test"}, {"target": "https://api.shop.test:8443"},
    {"kind": "CWE-79"}, {"kind": "something of its own"}, {"place": "GET /orders?sort="},
])
def test_another_place_or_class_is_another_finding(findings, change):
    findings.save(ORDER, by())
    row, what = findings.save({**ORDER, **change}, by())
    assert (row["id"], what) == ("F2", "found")


def test_what_comes_later_is_added_and_what_was_said_stays(findings):
    findings.save(ORDER, by())
    row, what = findings.save({**ORDER, "steps": "Shorter", "impact": "Names and addresses of all buyers", "evidence": "A second answer"}, by("chat-2", number=2))
    assert what == "added" and row["steps"] == ORDER["steps"] and row["impact"].startswith("Names") and len(row["evidence"]) == 2
    # The same words bring nothing: no second copy of the evidence, and no line but that it was seen in another run.
    row, what = findings.save({**ORDER, "evidence": "A second answer"}, by("chat-2", number=2))
    assert what == "" and len(row["evidence"]) == 2 and [line["what"] for line in row["way"]] == ["found", "added"]
    row, what = findings.save(ORDER, by("chat-9", run="run-2"))
    assert what == "" and row["way"][-1]["what"] == "seen" and row["way"][-1]["run"] == "run-2"


def test_by_its_number_a_draft_is_changed_and_a_confirmed_one_is_not(findings):
    findings.save(ORDER, by())
    row, what = findings.save({"id": "F1", "title": "Orders of others", "cvss": "CVSS:4.0/AV:N"}, by())
    assert (row["title"], row["cvss"], what) == ("Orders of others", "CVSS:4.0/AV:N", "added")
    findings.mark("F1", "confirmed")
    row, _what = findings.save({"id": "F1", "title": "Changed after all", "evidence": "One more"}, by())
    assert row["title"] == "Orders of others" and row["state"] == "confirmed" and len(row["evidence"]) == 2
    with pytest.raises(Unusable, match="no finding F7"):
        findings.save({"id": "F7", "title": "x"}, by())
    with pytest.raises(ValueError):
        findings.mark("F1", "great")


@pytest.mark.parametrize("missing", ["title", "target", "kind"])
def test_a_finding_says_what_and_where(findings, missing):
    with pytest.raises(Unusable, match=missing):
        findings.save({**ORDER, missing: " "}, by())


def test_doing_it_again_is_for_another_conversation(findings):
    # Not with the first word of it, and in a scheme not by the one that found it.
    row, what = findings.save({**ORDER, "repeated": True}, by())
    assert (row["repeated"], what) == (None, "found")
    row, what = findings.save({"id": "F1", "repeated": True}, by())
    assert row["repeated"] is None and what == ""
    row, what = findings.save({"id": "F1", "repeated": False, "note": "The answer was 403"}, by("chat-2", "scheme: Repeat"))
    assert (row["repeated"], what) == (False, "not repeated") and row["way"][-1]["note"] == "The answer was 403"
    row, what = findings.save({"id": "F1", "repeated": True, "machine": "kali-vps"}, by("chat-3", "scheme: Repeat", 2))
    assert (row["repeated"], what, row["way"][-1]["machine"]) == (True, "repeated", "kali-vps") and row["state"] == "draft"
    # In a chat of its own the agent may do it again itself.
    findings.save({**ORDER, "place": "/cart"}, by("chat-5", "agent", run=""))
    row, what = findings.save({"id": "F2", "repeated": True}, by("chat-5", "agent", run=""))
    assert (row["repeated"], what) == (True, "repeated")


def test_what_a_run_has_brought_so_far(findings):
    assert findings.progress("run-1") == {"found": 0, "repeated": 0, "news": {}}
    findings.save(ORDER, by())
    findings.save({**ORDER, "place": "/cart"}, by())
    findings.save({"id": "F1", "repeated": True}, by("chat-2", number=1))
    assert findings.progress("run-1") == {"found": 2, "repeated": 1, "news": {1: 3}}
    findings.save(ORDER, by(number=2))  # nothing new in the second round
    findings.save({"id": "F2", "repeated": False}, by("chat-2", number=2))
    assert findings.progress("run-1") == {"found": 2, "repeated": 1, "news": {1: 3}}
    findings.save({"id": "F2", "repeated": True}, by("chat-2", number=3))
    assert findings.progress("run-1") == {"found": 2, "repeated": 2, "news": {1: 3, 3: 1}}
    # What an earlier run found counts for this one when it comes upon it, and has to be done again in it.
    findings.save(ORDER, by("chat-8", run="run-2"))
    assert findings.progress("run-2") == {"found": 1, "repeated": 0, "news": {}}


def test_a_file_that_cannot_be_read_is_never_written_over(tmp_path):
    (tmp_path / "findings.json").write_text('{"findings": [', encoding="utf-8")
    broken = Findings(tmp_path)
    with pytest.raises(Unusable, match="cannot be read"):
        broken.save(ORDER, by())
    assert (tmp_path / "findings.json").read_text(encoding="utf-8") == '{"findings": ['


def test_the_agent_reads_them_shortly_and_one_whole(findings):
    findings.save(ORDER, by())
    findings.save({**ORDER, "place": "/cart", "title": "The cart too"}, by(run="run-0"))
    findings.save({"id": "F1", "repeated": True}, by("chat-2", "scheme: Repeat", 2))
    told = findings.told(run="run-1")
    assert "F1" in told and "F2" in told and "reproduced" in told.splitlines()[1] and "draft" in told and len(told.splitlines()) == 3
    assert "F2" not in findings.told(which="run", run="run-1") and "F1" not in findings.told(which="to_repeat", run="")
    whole = findings.told("F1")
    assert ORDER["steps"] in whole and "name and address of B" in whole and "round 2" in whole and "confirm" in whole
    assert "No finding" in findings.told("nothing like it")


def test_there_is_an_end_to_what_is_kept(findings):
    row, _what = findings.save({**ORDER, "title": "x" * 999, "steps": "y" * 99999, "evidence": "z" * 99999}, by())
    assert len(row["title"]) == 200 and len(row["steps"]) == 8000 and len(findings.text(row["evidence"][0])) == 20000
    for number in range(60):
        row, _what = findings.save({"id": "F1", "evidence": f"answer {number}"}, by())
    assert len(row["evidence"]) == 40


def test_the_file_is_plain_to_read(findings, tmp_path):
    findings.save(ORDER, by())
    kept = json.loads((tmp_path / "findings.json").read_text(encoding="utf-8"))
    assert kept["version"] == 1 and kept["next"] == 2 and kept["findings"][0]["id"] == "F1"


# Files as evidence ---------------------------------------------------------------------------------------------
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(64))


def test_a_picture_is_kept_as_it_is_with_its_print(findings, tmp_path):
    row, _what = findings.save({**ORDER, "evidence": ""}, by())
    shot = tmp_path / "order.png"
    shot.write_bytes(PNG)
    evidence = findings.attach(row, shot, "The order's page", by(), machine="kali-vps")
    assert (evidence["kind"], evidence["title"], evidence["machine"], evidence["size"]) == ("image", "The order's page", "kali-vps", len(PNG))
    assert evidence["print"] == hashlib.sha256(PNG).hexdigest() and findings.file(evidence).read_bytes() == PNG and findings.file(evidence).suffix == ".png"
    assert findings.attach(row, shot, "Once more", by()) is None and len(row["evidence"]) == 1  # the same picture brings nothing
    assert Findings(tmp_path).get("F1")["evidence"] == [evidence]


def test_a_recording_of_requests_loses_its_cookies_and_tokens(findings, tmp_path):
    entry = {"request": {"method": "GET", "url": "https://api.shop.test/orders/7?token=abc123secret", "headers": [{"name": "Cookie", "value": "sid=topsecret1"}, {"name": "Accept", "value": "*/*"}],
                         "cookies": [{"name": "sid", "value": "topsecret2"}], "postData": {"params": [{"name": "password", "value": "topsecret3"}, {"name": "city", "value": "Oslo"}]}},
             "response": {"status": 200, "headers": [{"name": "Set-Cookie", "value": "sid=topsecret4"}], "content": {"text": "Authorization: Bearer topsecret5topsecret5topsecret5"}}}
    file = tmp_path / "order.har"
    file.write_text(json.dumps({"log": {"version": "1.2", "entries": [entry]}}), encoding="utf-8")
    row, _what = findings.save({**ORDER, "evidence": ""}, by())
    evidence = findings.attach(row, file, "", by())
    text = findings.text(evidence)
    assert evidence["kind"] == "har" and evidence["title"] == "order.har"
    assert "topsecret" not in text and "abc123secret" not in text and "Oslo" in text and json.loads(text)["log"]["entries"][0]["response"]["status"] == 200


def test_a_recording_loses_what_its_bodies_hold(findings, tmp_path):
    answer = base64.b64encode(json.dumps({"access_token": "topsecret1", "city": "Oslo"}).encode()).decode()
    picture = base64.b64encode(PNG).decode()
    entry = {"request": {"method": "POST", "url": "https://api.shop.test/login", "headers": [{"name": "Authorization", "value": "Bearer topsecret2"}, {"name": "X-Session-Id", "value": "topsecret3"}],
                         "queryString": [{"name": "code", "value": "topsecret4"}, {"name": "page", "value": "2"}], "postData": {"mimeType": "application/json", "text": json.dumps({"login": "anna", "password": "topsecret5", "pin": 98765})}},
             "response": {"status": 200, "headers": [{"name": "Set-Cookie", "value": "sid=topsecret6; Path=/; HttpOnly"}], "content": {"mimeType": "application/json", "text": answer, "encoding": "base64"}},
             "_webSocketMessages": [{"type": "send", "data": "token=topsecret7&room=1"}]}
    image = {"request": {"method": "GET", "url": "https://shop.test/a.png"}, "response": {"content": {"mimeType": "image/png", "text": picture, "encoding": "base64"}}}
    file = tmp_path / "login.har"
    file.write_text(json.dumps({"log": {"version": "1.2", "entries": [entry, image]}}), encoding="utf-8")
    row, _what = findings.save({**ORDER, "evidence": ""}, by())
    text = findings.text(findings.attach(row, file, "", by()))
    first, second = json.loads(text)["log"]["entries"]
    assert "topsecret" not in text and "98765" not in text and answer not in text
    assert json.loads(first["request"]["postData"]["text"]) == {"login": "anna", "password": "***", "pin": "***"} and first["request"]["queryString"][1]["value"] == "2"
    # An answer kept as base64 is told as the text it is; a picture stays as it was.
    assert json.loads(first["response"]["content"]["text"]) == {"access_token": "***", "city": "Oslo"} and "encoding" not in first["response"]["content"]
    assert first["response"]["headers"][0]["value"] == "sid=***; Path=/; HttpOnly" and second["response"]["content"] == image["response"]["content"]


def test_the_words_of_a_finding_stay_whole(findings):
    said = {**ORDER, "title": "Missing authorization: any user reads the orders of others", "steps": "1. Log in as anna, password: Zq1zq2.\n2. curl -H \"Authorization: Bearer zq3\" https://api.shop.test/orders/7", "impact": "Session: never ends."}
    row, _what = findings.save(said, by())
    assert row["title"] == said["title"] and row["impact"] == said["impact"]
    assert row["steps"] == "1. Log in as anna, password: ***.\n2. curl -H \"Authorization: Bearer ***\" https://api.shop.test/orders/7"
    # The user's own words go the same way, and a second time changes nothing.
    assert findings.edit("F1", {"steps": row["steps"], "title": "SQL injection: password=' OR '1'='1"})["steps"] == row["steps"] and findings.get("F1")["title"] == "SQL injection: password=' OR '1'='1"


def test_half_a_sign_does_not_stop_the_file(findings, tmp_path):
    row, _what = findings.save({**ORDER, "title": "Cut \ud83d", "steps": "\ud83d\ude00 whole", "evidence": "x \udcff"}, by(title="Chat \ud83d"))
    assert row["title"] == "Cut \ufffd" and row["steps"] == "\U0001f600 whole" and Findings(tmp_path).get("F1") == row and findings.text(row["evidence"][0]) == "x \ufffd"


@pytest.mark.parametrize("target, place", [("https://api.shop.test", "https://[target]/orders/7"), ("https://api.shop.test", "GET http://[::1/x?a=1"), ("[shop", "//[x]:y/z"), ("https://[target]", "/a")])
def test_a_place_no_program_reads_is_still_a_place(findings, target, place):
    findings.save({**ORDER, "target": target, "place": place}, by())
    row, what = findings.save({**ORDER, "target": target, "place": place, "evidence": "Once more"}, by("chat-2"))
    assert (row["id"], what, len(findings.rows)) == ("F1", "added", 1)


def test_a_text_file_is_evidence_without_its_secrets(findings, tmp_path):
    file = tmp_path / "scan.txt"
    file.write_text("443/tcp open\nAuthorization: Basic dG9wc2VjcmV0OnRvcHNlY3JldA==\n", encoding="utf-8")
    row, _what = findings.save({**ORDER, "evidence": ""}, by())
    evidence = findings.attach(row, file, "", by())
    assert evidence["kind"] == "text" and "443/tcp open" in findings.text(evidence) and "dG9wc2Vj" not in findings.text(evidence)


@pytest.mark.parametrize("name, data, said", [
    ("tool.exe", b"MZ....", "picture"), ("fake.png", b"not a picture", "picture"), ("empty.txt", b"", "empty"), ("broken.har", b"{", "HAR"), ("other.har", b"{}", "HAR"),
])
def test_what_shows_nothing_is_no_evidence(findings, tmp_path, name, data, said):
    file = tmp_path / name
    file.write_bytes(data)
    row, _what = findings.save({**ORDER, "evidence": ""}, by())
    with pytest.raises(Unusable, match=said):
        findings.attach(row, file, "", by())
    assert row["evidence"] == []


# The user's own part ---------------------------------------------------------------------------------------------------
def test_the_user_writes_a_finding_and_changes_any(findings, tmp_path):
    row = findings.edit("", {"title": " My  own ", "target": "https://shop.test", "kind": "CWE-601", "steps": "1. Open the link\nCookie: a=bbbbbbbbbbbb"})
    assert (row["id"], row["title"], row["state"]) == ("F1", "My own", "draft") and [line["who"] for line in row["way"]] == ["user"] and "bbbbbbbbbbbb" not in row["steps"]
    findings.save(ORDER, by())
    findings.mark("F2", "confirmed")
    # What the user confirmed the agent does not touch; the user may.
    changed = findings.edit("F2", {"title": "Better said", "impact": "Names and addresses"})
    assert changed["title"] == "Better said" and changed["steps"] == ORDER["steps"] and changed["state"] == "confirmed"
    assert Findings(tmp_path).get("F2")["impact"] == "Names and addresses"
    for wrong in ({"title": ""}, {"target": " "}, {"kind": ""}):
        with pytest.raises(ValueError, match="findingEmpty"):
            findings.edit("F2", wrong)
    with pytest.raises(ValueError, match="findingUnknown"):
        findings.edit("F9", {"title": "No such"})


def test_what_the_user_decides_is_on_its_way(findings):
    findings.save(ORDER, by())
    findings.mark("F1", "confirmed")
    findings.mark("F1", "confirmed")
    findings.mark("F1", "sent")
    assert [(line["what"], line["who"]) for line in findings.get("F1")["way"]] == [("found", "scheme: Check"), ("confirmed", "user"), ("sent", "user")]


def test_a_finding_goes_with_its_evidence_but_not_with_anothers(findings, tmp_path):
    findings.save(ORDER, by())
    findings.save({**ORDER, "place": "GET /carts/1"}, by())  # the same words as evidence
    (first,), (second,) = findings.get("F1")["evidence"], findings.get("F2")["evidence"]
    assert first["print"] == second["print"]
    findings.remove("F1")
    assert findings.get("F1") is None and findings.text(second) == ORDER["evidence"]
    findings.drop("F2", second["print"])
    assert findings.get("F2")["evidence"] == [] and list((tmp_path / "findings").iterdir()) == []
    # A number is not given twice: a report somewhere may name it.
    assert findings.save(ORDER, by())[0]["id"] == "F3"
