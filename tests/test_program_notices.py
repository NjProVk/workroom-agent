"""What a chat shows by itself when the app refused something of it (sim_gui/program_hub.py): one notice in
the answer for all of the turn's refusals, with the address each was about; and where the chat works from."""
from __future__ import annotations

import asyncio
import json
import threading

from PySide6.QtCore import QCoreApplication
import pytest

from test_program_hub import app, program, started  # noqa: F401 (fixture)
from test_program_page import ask  # noqa: F401 (fixture)
from test_qt_bridge import spin_until


@pytest.fixture
def work(app):  # noqa: F811
    """A chat of the program's folder in the middle of an answer; `tries` asks for addresses the way its tools do."""
    program(app, targets=["shop.test", "*.shop.test"], exclusions=["admin.shop.test"], automation="forbidden")
    session, _engine = started(app, app.shop)
    session["status"] = "running"
    session["messages"].append({"id": "b", "role": "assistant", "complete": False, "blocks": [
        {"type": "tool", "id": "t1", "name": "http_request", "args": {}, "state": "running", "result": ""}]})
    return session


def tries(app, session, *urls, method="GET", tool="http_request"):  # noqa: F811
    desk = app.program_hub.desk
    return [asyncio.run(desk.check(desk.seats[session["id"]], {"method": method, "url": url, "tool": tool})) for url in urls]


def notices(session):
    return [block for block in session["messages"][-1]["blocks"] if block.get("key") == "programRefused"]


def shown(app, session, count=1):  # noqa: F811
    """The rows of the answer's notice once it has that many."""
    spin_until(QCoreApplication.instance(), lambda: notices(session) and len(notices(session)[0]["params"]["rows"]) >= count, 5)
    (notice,) = notices(session)
    return notice["params"]["rows"]


def test_an_address_outside_the_program_is_told_in_the_answer(app, work):  # noqa: F811
    tries(app, work, "https://cdn.partner.test/lib.js?token=abc")
    (row,) = shown(app, work)
    assert (row["address"], row["kind"], row["tool"], row["who"], row["count"]) == ("cdn.partner.test", "outside", "http_request", "agent", 1)
    (notice,) = notices(work)
    assert notice["params"]["program"] == app.program_hub.programs.rows[0]["id"] and "token" not in json.dumps(notice)
    assert notice["detail"] == "cdn.partner.test"  # where only words are shown: an export, the phone's page


def test_the_refusals_of_an_answer_are_one_notice(app, work):  # noqa: F811
    tries(app, work, "https://a.test/", "https://a.test/again", "http://b.test:8080/")
    assert [(row["address"], row["count"]) for row in shown(app, work, 2)] == [("a.test", 2), ("b.test:8080", 1)]
    # More of them later, with other blocks after the notice: it stays one, where it was.
    work["messages"][-1]["blocks"].append({"type": "content", "text": "Going on."})
    tries(app, work, "https://admin.shop.test/x", "https://a.test/")
    rows = shown(app, work, 3)
    assert [(row["address"], row["kind"], row["count"]) for row in rows] == [("a.test", "outside", 3), ("b.test:8080", "outside", 1), ("admin.shop.test", "excluded", 1)]
    assert rows[2]["rule"] == "admin.shop.test" and [block["type"] for block in work["messages"][-1]["blocks"]] == ["tool", "notice", "content"]


def test_a_notice_does_not_cut_a_text_that_is_being_written(app, work):  # noqa: F811
    work["messages"][-1]["blocks"].append({"type": "content", "text": "While a subagent works, I wri"})
    tries(app, work, "https://a.test/")
    shown(app, work)
    assert [block["type"] for block in work["messages"][-1]["blocks"]] == ["tool", "notice", "content"]


def test_what_only_the_agent_needs_to_know_makes_no_notice(app, work):  # noqa: F811
    desk = app.program_hub.desk
    seat = desk.seats[work["id"]]
    for kind in ("wait", "errors", "browser", "proxy", "unreadable"):
        desk.refuse(seat, app.program_hub.programs.rows[0], "agent", "http_request", "shop.test", note=kind)
    tries(app, work, "https://shop.test/")
    tries(app, work, "https://a.test/")
    assert [row["address"] for row in shown(app, work)] == ["a.test"]


def test_a_chat_at_rest_is_not_written_in(app, work):  # noqa: F811
    # The user's own command in the chat's console, say: the console shows its refusal itself.
    work["status"] = "idle"
    tries(app, work, "https://a.test/")
    QCoreApplication.instance().processEvents()
    work["status"] = "running"
    tries(app, work, "https://b.test/")
    assert [row["address"] for row in shown(app, work)] == ["b.test"]


def test_a_refusal_at_the_very_end_of_a_turn_is_told_too(app, work):  # noqa: F811
    tries(app, work, "https://a.test/")
    QCoreApplication.instance().processEvents()
    work["messages"][-1]["blocks"].append({"type": "content", "text": "Done."})
    work["status"] = "idle"
    work["messages"][-1]["complete"] = True
    before = len(work["messages"])
    assert [row["address"] for row in shown(app, work)] == ["a.test"]
    # In the answer it is about, over its last words, and no message of its own after it.
    assert len(work["messages"]) == before and [block["type"] for block in work["messages"][-1]["blocks"]] == ["tool", "notice", "content"]


def test_a_refusal_on_the_relays_thread_is_written_on_the_apps_own(app, work, monkeypatch):  # noqa: F811
    written = []
    show = app.program_hub.show
    monkeypatch.setattr(app.program_hub, "show", lambda: (written.append(threading.get_ident()), show()))
    thread = threading.Thread(target=tries, args=(app, work, "https://a.test/"))
    thread.start()
    thread.join()
    assert [row["address"] for row in shown(app, work)] == ["a.test"] and written == [threading.get_ident()]


def test_a_scanner_and_a_strange_machine_are_named(app, work):  # noqa: F811
    desk = app.program_hub.desk
    seat = desk.seats[work["id"]]
    asyncio.run(desk.gate(seat, {"tool": "run_command", "call": "c1", "use": "console", "addresses": [{"text": "shop.test"}], "scanners": ["sqlmap"], "around": []}))
    asyncio.run(desk.gate(seat, {"tool": "machine_run", "call": "c2", "use": "console", "addresses": [{"text": "shop.test"}], "machines": ["nas"], "around": ["ping"]}))
    rows = shown(app, work, 2)
    assert [(row["kind"], row["address"], row["machine"]) for row in rows] == [("automation", "sqlmap", ""), ("machine", "", "nas")]


def test_a_helper_added_from_the_notice_is_marked_there(app, ask, work):  # noqa: F811
    tries(app, work, "https://a.test/", "https://b.test:8443/")
    shown(app, work, 2)
    ask("program_helper", chat=work["id"], address="b.test:8443")
    assert [(row["address"], bool(row.get("added"))) for row in shown(app, work, 2)] == [("a.test", False), ("b.test:8443", True)]
    assert "b.test:8443" in [row["rule"] for row in app.program_hub.programs.rows[0]["helpers"]]
    assert tries(app, work, "https://b.test:8443/")[0]["allow"] is True


def test_the_page_hears_that_a_chat_works_from_another_machine_now(app, work):  # noqa: F811
    hub, heard = app.program_hub, []
    hub.save({**hub.programs.rows[0], "machines": [{"id": "", "name": "kali-vps"}]})
    app.changed.connect(lambda raw: heard.append(json.loads(raw)))
    seat = hub.desk.seats[work["id"]]
    call = {"tool": "machine_run", "use": "console", "addresses": [{"text": "shop.test"}], "machines": ["kali-vps"], "around": ["nmap"]}
    asyncio.run(hub.desk.gate(seat, {**call, "call": "c1"}))
    asyncio.run(hub.desk.gate(seat, {**call, "call": "c2"}))
    told = lambda: [row["payload"] for row in heard if row["type"] == "programs" and row["payload"].get("chat")]  # noqa: E731
    spin_until(QCoreApplication.instance(), told, 5)
    assert told() == [{"on": True, "chat": work["id"]}] and seat.machine == "kali-vps"
