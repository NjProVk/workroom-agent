"""What Settings -> Bug bounty and the chats ask of the app about security programs (sim_gui/program_page.py):
the text of the page made into a program, a mistake told with its line, an address tried against the rules,
the journal read and given out, and nobody left at work without its frames unasked."""
from __future__ import annotations

import json

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QFileDialog
import pytest

from sim_gui.services import scope_import
from test_program_hub import app, program, started  # noqa: F401 (fixture)
from test_qt_bridge import spin_until
from test_scope_import import LISTS


@pytest.fixture
def ask(app):  # noqa: F811
    """A request of the page's and its answer; an error comes back as {"error"}."""
    answers = {}
    app.response.connect(lambda raw: answers.update({(row := json.loads(raw))["id"]: row}))

    def request(method, **args):
        name = f"{method}-{len(answers)}"
        app.request(json.dumps({"id": name, "method": method, "args": args}))
        spin_until(QCoreApplication.instance(), lambda: name in answers, 20)
        return {"error": answers[name]["error"]} if answers[name]["error"] else answers[name]["result"]
    return request


def entry(app, **fields):  # noqa: F811
    return {"name": "Shop", "folders": [str(app.shop)], "targets": "shop.test\n*.shop.test   # every subdomain", "exclusions": "", "helpers": "", **fields}


# Programs ----------------------------------------------------------------------------------------------------
def test_the_page_begins_with_what_a_new_program_starts_with(app, ask):  # noqa: F811
    view = ask("programs")
    assert view["on"] is False and view["unreadable"] == "" and view["programs"] == [] and view["machines"] == []
    assert view["here"]["name"] and view["here"]["system"]
    groups = {row["group"] for row in view["helpers"]}
    assert {"docs", "packages", "cdn"} <= groups and all(row["rule"] for row in view["helpers"])
    usual = {row["rule"] for row in view["fresh"]["helpers"]}
    assert view["fresh"]["rate"] == 5 and "pypi.org" in usual and "accounts.google.com" not in usual and len(usual) == 75


def test_a_program_is_made_of_the_pages_text(app, ask):  # noqa: F811
    told = ask("program_save", entry=entry(app, exclusions="admin.shop.test # asked not to", headers="X-Bug-Bounty: me\n\nX-Team: one: two",
                                           addresses="198.51.100.23 # vps\n192.0.2.0/28", rate="2.5"))
    (row,) = told["programs"]
    assert told["saved"] == row["id"] and row["enabled"] is False and row["trouble"] is None
    assert row["targets"] == [{"rule": "shop.test", "note": ""}, {"rule": "*.shop.test", "note": "every subdomain"}] and row["rate"] == 2.5
    assert row["exclusions"] == [{"rule": "admin.shop.test", "note": "asked not to"}] and row["headers"] == [
        {"name": "X-Bug-Bounty", "value": "me"}, {"name": "X-Team", "value": "one: two"}]
    assert row["addresses"] == [{"rule": "198.51.100.23", "note": "vps"}, {"rule": "192.0.2.0/28", "note": ""}] and row["helpers"] == []
    # A ready helper keeps its group, however it was written; saved again, the program is the same one.
    again = ask("program_save", entry={**entry(app, helpers="pypi.org\nmy.docs.example # ours"), "id": row["id"]})
    assert len(again["programs"]) == 1 and again["programs"][0]["helpers"] == [
        {"rule": "pypi.org", "note": "", "group": "packages"}, {"rule": "my.docs.example", "note": "ours"}]


def test_a_long_user_agent_is_one_line_however_it_was_written(app, ask):  # noqa: F811
    written = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)\n  AppleWebKit/537.36 (KHTML, like Gecko)\nmy-handle (bug bounty)\n"
    row = ask("program_save", entry=entry(app, user_agent=written))["programs"][0]
    assert row["user_agent"] == "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) my-handle (bug bounty)"
    long = "x" * 1000
    assert ask("program_save", entry={**entry(app, user_agent=long), "id": row["id"]})["programs"][0]["user_agent"] == long
    told = ask("program_save", entry={**entry(app, user_agent=long + "x"), "id": row["id"]})
    assert (told["problem"]["key"], told["problem"]["where"]) == ("programTooLong", "user_agent")


@pytest.mark.parametrize("change, problem", [
    ({"targets": "shop.test\n\n# a remark\nnot an address"}, {"key": "programRuleBad", "where": "targets", "line": 4, "text": "not an address"}),
    ({"exclusions": "*.com"}, {"key": "programRuleWide", "where": "exclusions", "line": 1, "text": "*.com"}),
    ({"headers": "X-One: 1\nno colon here"}, {"key": "programBadHeader", "where": "headers", "line": 2, "text": "no colon here"}),
    ({"addresses": "my.vps.example"}, {"key": "programBadAddress", "where": "addresses", "line": 1, "text": "my.vps.example"}),
    ({"name": " "}, {"key": "programNoName"}), ({"folders": []}, {"key": "programNoFolder"}), ({"rate": "quick"}, {"key": "programBadNumber"}),
    ({"here": False}, {"key": "programNowhere"}),
])
def test_a_mistake_is_told_with_its_place_and_nothing_is_kept(app, ask, change, problem):  # noqa: F811
    told = ask("program_save", entry=entry(app, **change))
    assert {key: value for key, value in told["problem"].items() if value} == problem and app.program_hub.programs.rows == []


def test_it_is_switched_on_with_the_users_word_and_asked_for_it_once(app, ask):  # noqa: F811
    row = ask("program_save", entry=entry(app))["programs"][0]
    assert ask("program_switch", id=row["id"], on=True)["problem"]["key"] == "programConfirm"
    assert ask("program_switch", id=row["id"], on=True, confirmed=True)["programs"][0]["enabled"] is True
    assert ask("program_switch", id=row["id"], on=False)["programs"][0]["enabled"] is False
    assert ask("program_switch", id=row["id"], on=True)["programs"][0]["enabled"] is True
    empty = ask("program_save", entry=entry(app, name="Empty", folders=[str(app.other)], targets=""))["saved"]
    assert ask("program_switch", id=empty, on=True, confirmed=True)["problem"]["key"] == "programNoTargets"


def test_a_change_over_a_chat_at_work_says_which(app, ask):  # noqa: F811
    session, _engine = started(app, app.shop, title="Parser")
    session["status"] = "running"
    row = ask("program_save", entry=entry(app))["programs"][0]
    app.program_hub.set_mode(True)
    told = ask("program_switch", id=row["id"], on=True, confirmed=True)
    assert told["problem"]["key"] == "programChatsBusy" and told["problem"]["titles"] == ["Parser"]


@pytest.mark.parametrize("method", ["program_switch", "program_mode"])
def test_frames_are_not_taken_from_a_chat_at_work_unasked(app, ask, method):  # noqa: F811
    """Switched off, a program holds nobody: whoever works under it would go on without it."""
    row = program(app)
    session, engine = started(app, app.shop, title="Parser")
    session["status"], engine.stops = "running", 0
    engine.stop_turn = lambda: setattr(engine, "stops", engine.stops + 1)
    args = {"id": row["id"], "on": False} if method == "program_switch" else {"on": False}
    told = ask(method, **args)
    assert told["problem"] == {"key": "programOffBusy", "titles": ["Parser"]} and app.program_hub.on() and engine.stops == 0
    told = ask(method, **args, running="stop")
    assert "problem" not in told and engine.stops == 1 and app.program_hub.program_of(session) is None


def test_a_program_goes_and_its_journal_stays(app, ask):  # noqa: F811
    row = program(app)
    app.program_hub.desk.journal(row["id"]).add(target="https://shop.test", tool="fetch", result="200")
    app.program_hub.desk.journal(row["id"]).flush()
    told = ask("program_remove", id=row["id"])
    assert told["programs"] == [] and (app.program_hub.programs.folder / row["id"] / "journal.jsonl").exists()


# An address tried ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("address, expected", [
    ("https://www.shop.test/a", {"kind": "target", "rule": "*.shop.test", "over": ""}),
    ("https://admin.shop.test/login", {"kind": "excluded", "rule": "admin.shop.test", "over": "*.shop.test"}),
    ("pypi.org", {"kind": "helper", "rule": "pypi.org", "over": ""}), ("https://evil.example/", {"kind": "outside", "rule": "", "over": ""}),
    ("http://localhost:3000", {"kind": "own", "rule": "", "over": ""}), ("https://shop.test@evil.example", {"kind": "outside", "rule": "", "shown": "https://evil.example"}),
    ("two words", {"kind": "unreadable", "rule": "", "over": ""}),
])
def test_an_address_is_tried_against_the_rules(app, ask, monkeypatch, address, expected):  # noqa: F811
    async def nowhere(_host):
        return []
    row = program(app, targets=["shop.test", "*.shop.test"], exclusions=["admin.shop.test"], helpers=["pypi.org"])
    monkeypatch.setattr(app.program_hub.desk, "resolve", nowhere)
    told = ask("program_check", id=row["id"], address=address)
    assert {key: told[key] for key in expected} == expected
    assert app.program_hub.desk.journal(row["id"]).view()["rows"] == []  # trying is no action of a chat's


# The journal ---------------------------------------------------------------------------------------------------
@pytest.fixture
def journal(app):  # noqa: F811
    row = program(app)
    kept = app.program_hub.desk.journal(row["id"])
    for number in range(5):
        kept.add(chat="c1", title="First", tool="fetch", target=f"https://shop.test/{number}", result="200")
    kept.add(chat="c2", title="Check · Audit", run="r1", scheme="Audit", round=2, tool="run_command", target="https://evil.test", result="refused", note="part")
    kept.add(chat="c2", title="Check · Audit", run="r1", scheme="Audit", round=1, tool="run_command", target="shop.test", result="the user allowed it", note="nmap")
    return row["id"]


def test_the_journal_is_read_by_pages_and_filters(app, ask, journal):  # noqa: F811
    told = ask("program_journal", id=journal, limit=3)
    assert [row["n"] for row in told["rows"]] == [7, 6, 5] and told["more"] is True
    assert [row["n"] for row in ask("program_journal", id=journal, limit=3, before=5)["rows"]] == [4, 3, 2]
    assert [row["n"] for row in ask("program_journal", id=journal, only="refused")["rows"]] == [6]
    assert [row["n"] for row in ask("program_journal", id=journal, only="asked")["rows"]] == [7]
    assert [row["n"] for row in ask("program_journal", id=journal, run="r1", round=2)["rows"]] == [6]
    assert len(ask("program_journal", id=journal, chat="c1")["rows"]) == 5 and [row["n"] for row in ask("program_journal", id=journal, text="audit")["rows"]] == [7, 6]
    about = ask("program_journal_about", id=journal)
    assert about["chats"] == [{"id": "c2", "title": "Check · Audit"}, {"id": "c1", "title": "First"}]
    assert about["runs"] == [{"id": "r1", "scheme": "Audit", "rounds": 2}] and about["check"] == {"ok": True, "lines": 7, "line": 0}


@pytest.mark.parametrize("kind, first", [("csv", "\ufeffn,at,"), ("jsonl", '{"n": 1,')])
def test_the_journal_is_given_out_as_a_file(app, ask, journal, tmp_path, monkeypatch, kind, first):  # noqa: F811
    target = tmp_path / f"out.{kind}"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    assert ask("program_journal_export", id=journal, kind=kind) == {"file": target.name}
    assert target.read_text(encoding="utf-8").startswith(first)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: ("", ""))
    assert ask("program_journal_export", id=journal, kind=kind) == {"file": ""}


# From a chat ------------------------------------------------------------------------------------------------------
def test_a_chat_shows_its_program_and_where_the_work_goes_from(app, ask):  # noqa: F811
    row = program(app, targets=["shop.test", "*.shop.test"], machines=[{"id": "", "name": "kali-vps"}], link="https://hackerone.com/shop")
    session, _engine = started(app, app.shop)
    other, _engine = started(app, app.other)
    assert ask("program_chat", id=other["id"]) is None and ask("program_chat", id="gone") is None
    told = ask("program_chat", id=session["id"])
    assert (told["id"], told["name"], told["link"], told["targets"], told["machine"]) == (row["id"], "Shop", "https://hackerone.com/shop", 2, "")
    assert told["machines"] == ["kali-vps"] and told["here"] is True and told["resting"] == [] and told["part"] is None
    app.program_hub.desk.seats[session["id"]].machine = "kali-vps"
    assert ask("program_chat", id=session["id"])["machine"] == "kali-vps"
    # A folder with no chat yet says whose rules a chat there would have.
    assert ask("program_chat", project=str(app.shop))["name"] == "Shop"


def test_a_helper_is_added_from_the_chat_that_missed_it(app, ask):  # noqa: F811
    row = program(app, helpers=[])
    session, _engine = started(app, app.shop)
    ask("program_helper", chat=session["id"], address="https://cdn.partner.example/lib.js?v=1")
    ask("program_helper", chat=session["id"], address="cdn.partner.example:443")
    ask("program_helper", chat=session["id"], address="static.example:8443")
    assert [line["rule"] for line in app.program_hub.programs.get(row["id"])["helpers"]] == ["cdn.partner.example", "static.example:8443"]
    assert ask("program_helper", chat=session["id"], address="two words")["problem"]["key"] == "programRuleBad"


def test_a_program_lists_its_schemes_and_how_they_go(app, ask):  # noqa: F811
    program(app)
    blocks = [{"id": "a", "name": "Look", "start": True}, {"id": "b", "name": "Check"}]
    app.schemes.save({"id": "s1", "name": "Audit", "project": str(app.shop), "blocks": blocks, "loop": {"rounds": 5},
                      "links": [{"from": "a", "to": "b", "kind": "always"}, {"from": "b", "to": "a", "kind": "unsure"}]})
    app.schemes.save({"id": "s2", "name": "Elsewhere", "project": str(app.other), "blocks": blocks})
    (scheme,) = ask("programs")["programs"][0]["schemes"]
    assert (scheme["id"], scheme["name"], scheme["run"]) == ("s1", "Audit", None) and scheme["flow"] == ["Look", "Check"] and scheme["loop"] == ["Look", "Check"]
    app.schemes.start("s1", "Go")
    run = ask("programs")["programs"][0]["schemes"][0]["run"]
    assert run["status"] == "running" and run["loop"]["rounds"] == 5


def test_the_users_own_addresses_are_told_to_the_agent(app, ask):  # noqa: F811
    row = program(app, addresses=[{"rule": "198.51.100.23", "note": "vps"}])
    session, _engine = started(app, app.shop)
    assert "198.51.100.23 (vps)" in app.program_hub.desk.rules(session["id"]) and row["addresses"][0]["note"] == "vps"


def test_a_broken_file_is_said_and_the_copy_before_comes_back(app, ask):  # noqa: F811
    row = program(app)
    app.program_hub.save({**row, "name": "Shop two"})
    app.program_hub.programs.path.write_text("{", encoding="utf-8")
    app.program_hub.programs.load()
    view = ask("programs")
    assert view["unreadable"] and view["programs"] == []
    session, _engine = started(app, app.other)
    assert ask("program_chat", id=session["id"])["unreadable"]
    assert [row["name"] for row in ask("program_restore")["programs"]] == ["Shop"]


def test_a_program_changed_by_hand_is_shown_whole_with_its_mistake(app, ask):  # noqa: F811
    row = program(app)
    programs = app.program_hub.programs
    kept = json.loads(programs.path.read_text(encoding="utf-8"))
    line = kept["programs"][0]
    line["targets"].append({"rule": "not an address"})
    line.update(helpers="pypi.org", rate="quick", exclusions=[7, {"rule": "admin.shop.test"}])
    del line["machines"], line["name"]
    programs.path.write_text(json.dumps(kept), encoding="utf-8")
    programs.load()
    (told,) = ask("programs")["programs"]
    # What the page draws is there and of its kind, and what was written by hand is not thrown away unseen.
    assert told["id"] == row["id"] and told["trouble"]["key"] == "programNoName" and told["folders"] == row["folders"]
    assert told["machines"] == [] and told["helpers"] == [] and told["name"] == "" and told["rate"] == 5
    assert told["targets"] == [{"rule": "shop.test", "note": ""}, {"rule": "not an address", "note": ""}] and told["exclusions"] == [{"rule": "admin.shop.test", "note": ""}]


def test_how_much_the_journal_says_of_a_chat(app, ask):  # noqa: F811
    row = program(app)
    session, _engine = started(app, app.shop)
    kept = app.program_hub.desk.journal(row["id"])
    for result in ("200", "refused", "200"):
        kept.add(chat=session["id"], target="https://shop.test", result=result)
    kept.add(chat="another", target="https://shop.test", result="refused")
    assert ask("program_chat_lines", id=session["id"]) == {"lines": 3, "refused": 1}


# A scheme in the program's folder ----------------------------------------------------------------------------------
def test_a_scheme_learns_what_the_program_of_its_folder_has(app, ask):  # noqa: F811
    assert ask("program_folder", project=str(app.shop)) is None
    row = program(app, targets=[{"rule": "*.shop.test", "note": "every subdomain"}, "10.0.0.0/24"], exclusions=["admin.shop.test"], machines=[{"id": "", "name": "kali-vps"}], rate=3)
    told = ask("program_folder", project=str(app.shop))
    assert told["id"] == row["id"] and told["name"] == "Shop" and told["rate"] == 3 and told["here"] is True and told["trouble"] is None
    assert told["targets"] == ["*.shop.test", "10.0.0.0/24"] and told["exclusions"] == 1 and told["machines"] == ["kali-vps"]
    assert ask("program_folder", project=str(app.other)) is None
    # A scheme with no folder of its own works in the usual one.
    app.settings.values["default_project"] = str(app.shop)
    assert ask("program_folder", project="")["id"] == row["id"]
    app.program_hub.set_mode(False)
    assert ask("program_folder", project=str(app.shop)) is None


def test_a_narrower_line_of_a_part_is_found_a_place_inside_the_program(app, ask):  # noqa: F811
    program(app, targets=["shop.test", "*.shop.test", "10.0.0.0/24"], exclusions=["admin.shop.test"])
    told = ask("program_part", project=str(app.shop), lines=["api.shop.test", "https://shop.test/cart/*", "10.0.0.7", "*.shop.test", "evil.test", "admin.shop.test", "not an address"])
    assert told == [{"rule": "api.shop.test", "inside": "*.shop.test", "key": ""}, {"rule": "https://shop.test/cart/*", "inside": "shop.test", "key": ""},
                    {"rule": "10.0.0.7", "inside": "10.0.0.0/24", "key": ""}, {"rule": "*.shop.test", "inside": "*.shop.test", "key": ""},
                    {"rule": "evil.test", "inside": "", "key": "programPartOutside"}, {"rule": "admin.shop.test", "inside": "", "key": "programPartOutside"},
                    {"rule": "not an address", "inside": "", "key": "programRuleBad"}]


# Targets taken from what a platform gives ------------------------------------------------------------------------------
def test_targets_are_taken_from_a_text_and_beside_what_the_form_has(app, ask):  # noqa: F811
    found = ask("program_import", text="*.shop.test\nOut of scope\nshop.test\nold.shop.test", targets="*.SHOP.test   # mine\nnot an address", exclusions="old.shop.test")["found"]
    assert found["targets"] == [] and [row["rule"] for row in found["exclusions"]] == ["https://shop.test/"]
    assert app.program_hub.programs.rows == []  # only shown: the form keeps them


@pytest.mark.parametrize("code", ["utf-8", "utf-8-sig", "utf-16"])
def test_targets_are_taken_from_a_chosen_file(app, ask, tmp_path, monkeypatch, code):  # noqa: F811
    file = tmp_path / "scope.csv"
    file.write_bytes("identifier,asset_type,instruction,eligible_for_submission\nshop.test,URL,Магазин,true\n".encode(code))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(file), ""))
    assert ask("program_import", choose=True)["found"]["targets"] == [{"rule": "shop.test", "note": "Магазин"}]
    monkeypatch.setattr(scope_import, "MOST_TEXT", 10)
    assert ask("program_import", choose=True)["problem"]["key"] == "programImportLarge"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: ("", ""))
    assert ask("program_import", choose=True) == {}


def test_a_program_of_a_public_list_is_found_and_taken(app, ask, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(scope_import, "listing", lambda platform, folder: asked.append((platform, folder)) or LISTS[platform])
    told = ask("program_import", platform="hackerone", name="shop")
    assert [row["name"] for row in told["programs"]] == ["Example Shop", "Tools"] and asked == [("hackerone", app.program_hub.programs.folder / "lists")]
    found = ask("program_import", platform="hackerone", pick=told["programs"][0]["key"])["found"]
    assert found["name"] == "Example Shop" and [row["rule"] for row in found["targets"]] == ["*.shop.example"]
    assert ask("program_import", platform="hackerone", pick="gone")["problem"]["key"] == "programListAnswer"
    assert "error" in ask("program_import", platform="own", name="shop")

    def away(*_args):
        raise ValueError("programListAway")
    monkeypatch.setattr(scope_import, "listing", away)
    assert ask("program_import", platform="hackerone", name="shop") == {"problem": {"key": "programListAway"}}


def test_the_chat_says_that_its_targets_are_hidden(app, ask):  # noqa: F811
    row = program(app)
    session, _engine = started(app, app.shop)
    assert ask("program_chat", id=session["id"])["hidden"] is False
    ask("program_save", entry={**entry(app), "id": row["id"], "hide_targets": True})
    assert ask("program_chat", id=session["id"])["hidden"] is True
