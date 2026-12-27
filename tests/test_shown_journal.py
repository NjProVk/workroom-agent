"""What an action leaves behind when nobody saw its end: the app closed in the middle of it, an hour that passed with the
app closed, a start that came to nothing (sim_gui/services/shown_journal.py)."""
from __future__ import annotations

from datetime import datetime, timedelta
import json

import pytest

from sim_gui.shown_hub import ShownHub
from test_shown_hub import asked, changed, desk, go, keep, label, until  # noqa: F401 (fixture)


@pytest.fixture
def said(desk, monkeypatch):  # noqa: F811
    """What went to the channels and Telegram, and what the page was told."""
    told = {"everywhere": [], "page": []}
    monkeypatch.setattr(desk.bridge, "say_everywhere", lambda kind, title, text, session=None: told["everywhere"].append((kind, title, text)))
    desk.bridge.changed.connect(lambda raw: told["page"].append(json.loads(raw)["payload"]) if json.loads(raw)["type"] == "shown_done" else None)
    return told


def later(desk):  # noqa: F811
    """The app started again: the same folder, another hub."""
    desk.bridge.shown = again = ShownHub(desk.bridge)
    return again


def test_closed_in_the_middle_it_says_where(desk, said):  # noqa: F811
    desk.browser.finds[8] = changed
    row, by_hand = keep(desk), keep(desk)
    go(desk, row, by="schedule")
    asked(desk)
    go(desk, by_hand)
    until(desk, lambda: desk.runs[by_hand["id"]].at == 8)
    desk.close()
    desk.app.processEvents()  # what the runs say at their end comes when there is nobody to hear it
    again = later(desk)
    for one, by in ((row, "schedule"), (by_hand, "person")):
        [run] = again.find(one["id"])["runs"]
        assert (run["state"], run["step"], run["by"]) == ("cut", 8, by), run
        assert abs(datetime.fromisoformat(run["at"]) - datetime.now()) < timedelta(minutes=2)
    again.tick()
    words = label(desk, "shownEnd_cut").format(n=8)
    assert [told["words"] for told in said["page"]] == [words, words]
    assert said["everywhere"] == [("failed", "Invoice", words)]  # by hand: the person knows whom they closed the app on
    # Said and written once.
    again.close()
    third = later(desk)
    third.tick()
    assert len(third.find(row["id"])["runs"]) == 1 and len(said["page"]) == 2
    third.close()


def test_a_run_that_ended_is_no_longer_under_way(desk):  # noqa: F811
    row = keep(desk)
    done = go(desk, row)
    until(desk, lambda: done)
    desk.close()
    again = later(desk)
    assert [run["state"] for run in again.find(row["id"])["runs"]] == ["done"]
    again.close()


def planned(desk, when, **more):  # noqa: F811
    row = keep(desk, schedule={"repeat": "once", "date": f"{when:%Y-%m-%d}", "time": f"{when:%H:%M}", "enabled": True, "created": (when - timedelta(days=2)).isoformat()}, **more)
    desk.find(row["id"])["schedule"]["since"] = ""  # saved two days before
    desk.keep()
    desk.since = when - timedelta(days=1)
    return row


@pytest.mark.parametrize("ahead", [False, True])
def test_a_clock_that_ran_ahead_hides_nothing_missed(desk, ahead):  # noqa: F811
    when = datetime.now().replace(second=0, microsecond=0) - timedelta(minutes=10)
    row = planned(desk, when)
    desk.journal.tick(when + timedelta(days=60), False)
    if not ahead:
        desk.journal.tick(when - timedelta(minutes=30), False)  # put right, and the app was killed half an hour before
    runs = later(desk).find(row["id"])["runs"]
    assert [run["state"] for run in runs] == ([] if ahead else ["missed"])  # still wrong when it ended: nobody can say


def test_an_hour_that_passed_with_the_app_closed_is_said(desk, said):  # noqa: F811
    when = datetime.now().replace(second=0, microsecond=0) - timedelta(minutes=10)
    row = planned(desk, when)
    desk.tick(when - timedelta(minutes=30))  # the app was there until half an hour before
    desk.close()
    again = later(desk)
    [run] = again.find(row["id"])["runs"]
    assert (run["state"], run["at"], run["by"]) == ("missed", when.isoformat(), "schedule")
    again.tick()
    [(kind, title, text)] = said["everywhere"]
    assert (kind, title) == ("failed", "Invoice") and label(desk, "shownEnd_missed") in text and f"{when.minute:02}" in text
    assert said["page"][0]["words"] == text and not again.runs  # nothing is made up for
    again.close()
    third = later(desk)
    third.tick()
    assert len(third.find(row["id"])["runs"]) == 1 and len(said["everywhere"]) == 1
    third.close()


def test_what_the_person_switched_off_is_not_missed(desk, said):  # noqa: F811
    when = datetime.now().replace(second=0, microsecond=0) - timedelta(minutes=10)
    row = planned(desk, when)
    desk.tick(when - timedelta(minutes=40))
    desk.bridge.settings.save({"schedules_enabled": False})
    desk.tick(when - timedelta(minutes=30))
    desk.close()
    desk.bridge.settings.save({"schedules_enabled": True})
    again = later(desk)
    assert again.find(row["id"])["runs"] == []
    again.close()
    # An hour that came while the app was open is no missed one either.
    done = planned(desk, when)
    first = later(desk)
    first.since = when - timedelta(days=1)
    first.find(done["id"])["last"] = when.isoformat()
    first.keep()
    first.tick(when - timedelta(minutes=1))
    first.close()
    second = later(desk)
    assert second.find(done["id"])["runs"] == []
    second.close()


def test_a_schedule_without_a_browser_is_said_where_the_person_listens(desk, said):  # noqa: F811
    when = datetime(2026, 12, 28, 10)
    row = planned(desk, when)
    desk.session["browser_connected"] = False
    desk.bridge.settings.save({"use_mcp": True, "mcp_enabled": []})
    desk.tick(when + timedelta(seconds=5))
    [run] = desk.find(row["id"])["runs"]
    assert (run["state"], run["note"]) == ("failed", "shownNoBrowser")
    text = f"{label(desk, 'shownEnd_failed_0')} {label(desk, 'shownNoBrowser')}"
    assert said["everywhere"] == [("failed", "Invoice", text)] and [told["words"] for told in said["page"]] == [text]
