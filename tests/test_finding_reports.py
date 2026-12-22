"""A program's findings given out (sim_gui/services/finding_reports.py): a report laid out as each platform asks for it,
JSON, SARIF and an archive with the evidence; without cookies, without the app's own numbers, and said to be a
draft where nobody has confirmed it."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile

import pytest

from sim_gui.services import finding_reports
from sim_gui.services.findings import Findings

PROGRAM = {"id": "p1", "name": "Example Shop", "platform": "hackerone", "link": "https://hackerone.com/example", "headers": [{"name": "X-Bug-Bounty", "value": "me"}], "user_agent": "me (bug bounty)",
           "addresses": [{"rule": "198.51.100.23", "note": "kali-vps"}], "safe_harbor": "full", "disclosure": "coordinated", "contacts": "security@shop.test"}
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(64))


@pytest.fixture
def findings(tmp_path):
    kept, by = Findings(tmp_path / "p1"), {"chat": "chat-secret-id", "title": "Check · Audit", "who": "scheme: Check", "run": "run-9", "scheme": "Audit", "round": 1}
    row, _what = kept.save({"title": "Somebody else's order opens by its number", "target": "https://api.shop.test", "place": "GET /orders/{id}?full=1", "kind": "CWE-639", "steps": "1. Log in as A.\n2. Ask for `B`'s order.",
                            "impact": "Names and addresses.", "fix": "Check the owner.", "cvss": "CVSS:4.0/AV:N/AC:L/AT:N/PR:L/UI:N/VC:H/VI:N/VA:N/SC:N/SI:N/SA:N",
                            "evidence": "GET /orders/7\nCookie: sid=abcdefgh\n\n200 ```json {}``` end", "evidence_title": "The answer", "machine": "kali-vps"}, by)
    shot = tmp_path / "Заказ №7.png"
    shot.write_bytes(PNG)
    kept.attach(row, shot, "", {"who": "user"})
    kept.save({"title": "return_to leads away", "target": "https://shop.test", "place": "GET /login?return_to=", "kind": "Open redirect"}, by)
    kept.save({"title": "Not a finding after all", "target": "https://shop.test", "kind": "CWE-200"}, by)
    kept.mark("F1", "confirmed")
    kept.mark("F3", "closed")
    return kept


def test_the_report_for_hackerone_has_its_parts_in_its_order(findings):
    text = finding_reports.markdown(PROGRAM, findings, "hackerone", ["F1"])
    heads = [line for line in text.splitlines() if line.startswith("#")]
    assert heads == ["# Somebody else's order opens by its number", "## Summary:", "## Steps To Reproduce:", "## Supporting Material/References:", "## Impact"]
    assert "CWE-639" in text and "7.1" in text and "CVSS:4.0/AV:N" in text and "GET https://api.shop.test/orders/{id}?full=1" in text and "198.51.100.23" in text and "X-Bug-Bounty: me" in text
    assert "abcdefgh" not in text and "chat-secret-id" not in text and "Check the owner." in text
    # What is in the evidence cannot end its frame.
    assert "````" in text and text.count("````") == 2


def test_the_other_platforms_have_their_own_fields(findings):
    bugcrowd = finding_reports.markdown(PROGRAM, findings, "bugcrowd", ["F1"])
    assert "**VRT:** Broken Access Control (BAC) > Insecure Direct Object References (IDOR)" in bugcrowd and "## Demonstrated Impact" in bugcrowd and "**Target:** https://api.shop.test" in bugcrowd
    intigriti = finding_reports.markdown(PROGRAM, findings, "intigriti", ["F1"])
    assert "**Endpoint / vulnerable component:**" in intigriti and "## Recommended solution" in intigriti and "**Severity:** CVSS:4.0/" in intigriti


def test_a_draft_says_that_nobody_confirmed_it_and_a_closed_one_stays_home(findings):
    text = finding_reports.markdown(PROGRAM, findings, "hackerone")
    assert "Not a finding after all" not in text and text.count("nobody has confirmed") == 1
    assert text.index("Somebody else's order") < text.index("return_to leads away")  # the gravest first
    # Asked for by its number, any is given.
    assert "Not a finding after all" in finding_reports.markdown(PROGRAM, findings, "hackerone", ["F3"])


def test_json_tells_everything_but_the_apps_own_numbers(findings):
    data = json.loads(finding_reports.as_json(PROGRAM, findings))
    first = data["findings"][0]
    assert data["program"]["name"] == "Example Shop" and data["program"]["safe_harbor"] == "full" and [row["id"] for row in data["findings"]] == ["F1", "F2", "F3"]
    assert first["cvss"] == {"version": "4.0", "vector": "CVSS:4.0/AV:N/AC:L/AT:N/PR:L/UI:N/VC:H/VI:N/VA:N/SC:N/SI:N/SA:N", "score": 7.1, "severity": "high"}
    assert first["class"]["wstg"] == "WSTG-ATHZ-04" and first["evidence"][1]["sha256"] == hashlib.sha256(PNG).hexdigest() and first["history"][0] == {**first["history"][0], "what": "found", "round": 1, "scheme": "Audit"}
    assert "chat-secret-id" not in json.dumps(data) and "run-9" not in json.dumps(data)


def test_sarif_names_the_rule_the_place_and_how_grave_it_is(findings):
    data = json.loads(finding_reports.sarif(PROGRAM, findings))
    (run,) = data["runs"]
    assert data["version"] == "2.1.0" and data["$schema"].endswith("sarif-2.1.0.json") and run["tool"]["driver"]["name"] == "Workroom Agent"
    rules = {rule["id"]: rule for rule in run["tool"]["driver"]["rules"]}
    first, second = run["results"]  # a closed one is no result
    assert first["ruleId"] == "CWE-639" and rules["CWE-639"]["helpUri"] == "https://cwe.mitre.org/data/definitions/639.html" and first["level"] == "error"
    assert first["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "https://api.shop.test/orders/%7Bid%7D?full=1" and first["webRequest"]["method"] == "GET"
    assert first["properties"]["security-severity"] == "7.1" and first["kind"] == "fail" and second["kind"] == "open" and second["ruleId"] == "CWE-601"
    assert first["partialFingerprints"] and first["partialFingerprints"] != second["partialFingerprints"]


def test_the_archive_holds_the_reports_and_the_evidence_with_its_prints(findings):
    with zipfile.ZipFile(io.BytesIO(finding_reports.archive(PROGRAM, findings))) as packed:
        names = packed.namelist()
        assert {"report.md", "findings.json", "findings.sarif", "SHA256SUMS.txt"} <= set(names)
        evidence = [name for name in names if name.startswith("evidence/")]
        assert len(evidence) == 2 and all(name.isascii() or "Заказ" in name for name in evidence)
        sums = dict(reversed(line.split("  ", 1)) for line in packed.read("SHA256SUMS.txt").decode().splitlines())
        for name in evidence:
            assert sums[name] == hashlib.sha256(packed.read(name)).hexdigest()
        told = json.loads(packed.read("findings.json"))["findings"][0]["evidence"]
        assert [entry["file"] for entry in told] == evidence and packed.read(told[1]["file"]) == PNG
        assert told[1]["file"] in packed.read("report.md").decode()


def test_what_a_name_may_not_be_in_an_archive(tmp_path):
    kept = Findings(tmp_path / "p2")
    row, _what = kept.save({"title": "x", "target": "https://shop.test", "kind": "CWE-79", "evidence": "a", "evidence_title": "../../..\\evil:name*?<b>"}, {"who": "agent"})
    with zipfile.ZipFile(io.BytesIO(finding_reports.archive(PROGRAM, kept))) as packed:
        (name,) = [name for name in packed.namelist() if name.startswith("evidence/")]
    assert ".." not in name and not set(name.split("/", 1)[1]) & set('\\:*?<>|"/') and name.endswith(".txt")


HOSTILE = {"title": "Open `redirect` <b>\ud83d", "target": "https://shop.test", "place": "GET /go?next=https://evil.example/`x`\n# Not a heading", "kind": "CWE-601", "steps": "1. Open it.", "evidence": "a \udcff b", "evidence_title": "The\nanswer `1`"}


def spoiled(tmp_path, **more):
    kept = Findings(tmp_path / "p3")
    kept.save({**HOSTILE, **more}, {"who": "agent"})
    return kept


def test_an_address_inside_an_address_does_not_replace_its_host(tmp_path):
    kept = spoiled(tmp_path, place="GET /go?next=https://evil.example/")
    text = finding_reports.markdown(PROGRAM, kept, "hackerone")
    assert "GET https://shop.test/go?next=https://evil.example/" in text
    (result,) = json.loads(finding_reports.sarif(PROGRAM, kept))["runs"][0]["results"]
    assert result["webRequest"]["target"] == "https://shop.test/go?next=https://evil.example/"
    whole = spoiled(tmp_path / "2", place="GET https://api.shop.test/orders/7")
    assert "GET https://api.shop.test/orders/7" in finding_reports.markdown(PROGRAM, whole, "hackerone")


@pytest.mark.parametrize("platform", ["hackerone", "bugcrowd", "intigriti"])
def test_a_place_cannot_break_out_of_its_frame(tmp_path, platform):
    text = finding_reports.markdown(PROGRAM, spoiled(tmp_path), platform)
    (line,) = [line for line in text.splitlines() if "/go?next=" in line]
    assert "``GET https://shop.test/go?next=https://evil.example/`x` # Not a heading``" in line and "\n# Not a heading" not in text
    assert [line for line in text.splitlines() if line.startswith("# ")] == ["# Open `redirect` <b>\ufffd"]
    assert "The answer `1`" in text


@pytest.mark.parametrize("target, place", [("https://shop.test", "GET http://[::1/x"), ("https://[target]", "/a"), ("shop.test", ""), ("[", "?a={b}"), ("https://shop.test:port", "/x y"), ("\ud83d", "/\udcff")])
def test_whatever_stands_there_every_report_is_made(tmp_path, target, place):
    kept = spoiled(tmp_path, target=target, place=place)
    for text in (finding_reports.markdown(PROGRAM, kept, "hackerone"), finding_reports.as_json(PROGRAM, kept), finding_reports.sarif(PROGRAM, kept)):
        text.encode("utf-8")
    uri = json.loads(finding_reports.sarif(PROGRAM, kept))["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert re.fullmatch(r"[a-z]+://[A-Za-z0-9/%:@!$&'()*+,;=~._?\[\]-]*", uri), uri
    with zipfile.ZipFile(io.BytesIO(finding_reports.archive(PROGRAM, kept))) as packed:
        assert packed.testzip() is None and {"report.md", "findings.json", "findings.sarif"} <= set(packed.namelist())


def test_the_headers_of_a_program_are_told_without_their_secrets(findings):
    program = {**PROGRAM, "headers": [{"name": "X-Bug-Bounty", "value": "me"}, {"name": "Cookie", "value": "beta=zq1"}, {"name": "X-Api-Key", "value": "zq2"}, {"name": "Authorization", "value": "Basic zq3"}, {"name": "X-Research", "value": "a`b"}]}
    text = finding_reports.markdown(program, findings, "hackerone", ["F1"])
    assert "zq" not in text and "`X-Bug-Bounty: me`" in text and "`Cookie: beta=***`" in text and "`X-Api-Key: ***`" in text and "`Authorization: Basic ***`" in text and "``X-Research: a`b``" in text
