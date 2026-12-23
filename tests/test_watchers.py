"""Watchers: what counts as an event, when it is time to look, the quiet hours, the day's limits and the journal.
No network and no window here (sim_gui/services/watchers.py)."""
from datetime import datetime, timedelta

import pytest

from sim_gui.services import watchers
from sim_gui.services.watch_sources import Reading
from sim_gui.services.wrong import Wrong


def row(**more):
    return watchers.clean({"name": "Coin", "source": {"kind": "json", "address": "https://api.example.com/coin", "path": "usd"},
                           "when": [{"is": "below", "value": "90 000"}], "do": [{"do": "app"}], "every": 5, **more})


def walk(watcher, readings):
    """The events, one place for each reading: None where nothing happened."""
    state, told = watchers.fresh(), []
    for reading in readings:
        told.append(watchers.look(watcher, state, reading))
    return told


def price(value):
    return Reading(text=str(value), number=value)


def happened(watcher, values):
    return [bool(event) for event in walk(watcher, [price(value) for value in values])]


@pytest.mark.parametrize("text, number", [
    ("92 000 ₽", 92000), ("92\u00a0000", 92000), ("$1,234.56", 1234.56), ("1.234,56 €", 1234.56), ("0,5 %", 0.5), ("-3.25", -3.25), ("−4", -4),
    ("price: 12", 12), ("1,234", 1234), ("0.00001234 BTC", 0.00001234), ("1.234.567", 1234567), ("7e-05", 7e-05), ("no digits", None), ("", None)])
def test_a_number_is_read_as_people_write_it(text, number):
    assert watchers.number(text) == number


def test_a_border_is_crossed_once_until_the_value_comes_back():
    watcher = row()
    assert happened(watcher, [92000, 89000, 88000, 95000, 89999]) == [False, True, False, False, True]
    # A shiver at the border is one event: the value has come back only once it is clearly past it.
    assert happened(watcher, [92000, 89999, 90001, 89998, 90010, 89990]) == [False, True, False, False, False, False]
    # What is true at the first look is where it starts from, not news.
    assert happened(watcher, [85000, 84000, 91000, 89000]) == [False, False, False, True]
    assert happened(row(when=[{"is": "above", "value": "10"}]), [9, 11, 12, 9.99, 10.5, 9, 10.5]) == [False, True, False, False, False, False, True]


def test_percents_count_from_the_last_event_and_a_fall_from_the_top():
    moved = row(when=[{"is": "moved", "value": "5"}])
    assert happened(moved, [100, 104, 105, 109, 111, 105]) == [False, False, True, False, True, True]
    fell = row(when=[{"is": "fell", "value": "10"}])
    assert happened(fell, [100, 150, 140, 134, 130, 120]) == [False, False, False, True, False, True]
    assert happened(row(when=[{"is": "rose", "value": "10"}]), [100, 80, 87, 88.5]) == [False, False, False, True]


def test_a_word_appears_and_goes_with_any_letters_and_spaces():
    page = [Reading(text=text) for text in ("Sold out", "Sold out!", "In\n STOCK now", "in stock", "Sold out")]
    assert [bool(event) for event in walk(row(when=[{"is": "appears", "value": "in stock"}]), page)] == [False, False, True, False, False]
    assert [bool(event) for event in walk(row(when=[{"is": "gone", "value": "sold out"}]), page)] == [False, False, True, False, False]


def test_a_change_says_what_was_and_what_is():
    first, second = Reading(text="Two rooms\n96 000\nFloor 3"), Reading(text="Two  rooms\n92 000\nFloor 3")
    event = walk(row(when=[{"is": "change"}]), [first, first, second, second])
    assert [bool(one) for one in event] == [False, False, True, False]
    assert event[2]["from"] == "96 000" and event[2]["to"] == "92 000"  # only the lines that differ


def entries(*names):
    return Reading(items=[{"id": name, "title": name, "link": f"https://e.example/{name}", "text": ""} for name in names])


def test_new_entries_come_once_and_only_those_with_the_word_when_both_are_asked():
    feed = row(source={"kind": "feed", "address": "https://e.example/rss"}, when=[{"is": "new"}])
    told = walk(feed, [entries("a", "b"), entries("c", "a", "b"), entries("c", "a"), entries("b", "a"), entries()])
    assert [[item["id"] for item in (event or {}).get("items", [])] for event in told] == [[], ["c"], [], [], []]
    named = row(source=feed["source"], when=[{"is": "new"}, {"is": "appears", "value": "model"}], match="all")
    told = walk(named, [entries("a"), entries("a", "a review"), entries("New Model 5", "a poem", "a")])
    assert [[item["id"] for item in (event or {}).get("items", [])] for event in told] == [[], [], ["New Model 5"]]


def test_silence_counts_only_so_many_times_in_a_row_and_the_answer_after_it():
    alive = row(source={"kind": "alive", "address": "192.168.1.10:22"}, when=[{"is": "down", "times": 3}, {"is": "up"}])
    seen = walk(alive, [Reading(up=up) for up in (True, False, False, True, False, False, False, False, True, True)])
    assert [(event or {}).get("why") for event in seen] == [None, None, None, None, None, None, ["down"], None, ["up"], None]


def test_and_waits_for_both_and_or_takes_either():
    both = [{"is": "below", "value": "100"}, {"is": "appears", "value": "sale"}]
    readings = [Reading(text="120", number=120), Reading(text="90", number=90), Reading(text="90 sale", number=90), Reading(text="80 sale", number=80),
                Reading(text="130 sale", number=130), Reading(text="90 sale", number=90)]
    assert [bool(event) for event in walk(row(when=both, match="all"), readings)] == [False, False, True, False, False, True]
    assert [bool(event) for event in walk(row(when=both, match="any"), readings)] == [False, True, True, False, False, True]


def test_the_first_look_says_when_the_condition_holds_already():
    state = watchers.fresh()
    watchers.look(row(), state, price(85000))
    assert watchers.holds_now(row(), state) == ["below"]


def test_quiet_hours_go_over_midnight():
    quiet = {"on": True, "from": "23:00", "to": "08:00"}
    assert [watchers.quiet(quiet, datetime(2026, 12, 23, hour, 30)) for hour in (22, 23, 3, 7, 8)] == [False, True, True, True, False]
    assert not watchers.quiet({**quiet, "on": False}, datetime(2026, 12, 23, 23, 30))
    assert watchers.quiet({"on": True, "from": "12:00", "to": "13:00"}, datetime(2026, 12, 23, 12, 0))


def test_the_days_limits_start_again_at_midnight():
    watcher, state, now = row(most={"model": 2, "told": 1}), watchers.fresh(), datetime(2026, 12, 23, 12)
    assert [watchers.may(watcher, state, "model", now) for _ in range(3)] == [True, True, False]
    assert [watchers.may(watcher, state, "told", now) for _ in range(2)] == [True, False]
    assert watchers.may(watcher, state, "model", now + timedelta(days=1))


def test_the_next_look_and_a_site_that_asks_to_come_less_often():
    watcher, state = row(every=10), watchers.fresh()
    watchers.plan(watcher, state, 1000.0)
    assert state["next"] == 1600
    watchers.plan(watcher, state, 1000.0, slow=True)
    assert state["next"] == 1000 + 1200  # twice as long
    watchers.plan(watcher, state, 1000.0, slow=True, wait=7200)
    assert state["next"] == 1000 + 7200  # or as long as it said
    for _ in range(12):
        watchers.plan(watcher, state, 1000.0, slow=True)
    assert state["next"] <= 1000 + 86400
    for _ in range(12):
        watchers.plan(watcher, state, 1000.0)
    assert state["next"] == 1600


def test_the_journal_folds_what_did_not_change_and_keeps_its_length():
    state = watchers.fresh()
    for at in range(5):
        watchers.write(state, "same", at * 60.0, to="92 000")
    watchers.write(state, "event", 400.0, **{"from": "96 000", "to": "92 000"})
    watchers.write(state, "same", 460.0, to="92 000")
    assert [(line["kind"], line.get("count", 1)) for line in state["journal"]] == [("same", 5), ("event", 1), ("same", 1)]
    assert (state["journal"][0]["at"], state["journal"][0]["until"]) == (0.0, 240.0)
    for at in range(watchers.LINES + 50):
        watchers.write(state, "event", 1000.0 + at)
    assert len(state["journal"]) == watchers.LINES


@pytest.mark.parametrize("change, key", [
    ({"name": " "}, "watchWrongName"), ({"source": {"kind": "json", "address": "ftp://x"}}, "watchWrongAddress"), ({"source": {"kind": "folder", "folder": ""}}, "watchWrongFolder"),
    ({"source": {"kind": "command", "command": ""}}, "watchWrongCommand"), ({"when": []}, "watchWrongWhen"), ({"when": [{"is": "below", "value": "cheap"}]}, "watchWrongNumber"),
    ({"when": [{"is": "appears", "value": ""}]}, "watchWrongWord"), ({"do": [{"do": "agent", "task": ""}]}, "watchWrongTask"), ({"do": [{"do": "post", "address": "x"}]}, "watchWrongAddress"),
    ({"do": [{"do": "scheme", "scheme": ""}]}, "watchWrongScheme"), ({"do": [{"do": "shown"}]}, "watchWrongShown"), ({"judge": {"on": True, "ask": ""}}, "watchWrongJudge")])
def test_what_is_wrong_is_said_at_its_field(change, key):
    with pytest.raises(Wrong) as caught:
        row(**change)
    assert caught.value.told["key"] == key and caught.value.told["field"]


def test_no_source_is_asked_more_often_than_it_should_be():
    assert row(every=1)["every"] == 5
    assert row(source={"kind": "alive", "address": "example.com:443"}, when=[{"is": "down"}], every=0)["every"] == 1
    assert row(every=10**9)["every"] == watchers.LONGEST


def test_a_condition_belongs_to_what_is_watched():
    # An address either answers or not: a price has no place there, and the other way round.
    with pytest.raises(Wrong):
        row(source={"kind": "alive", "address": "example.com:443"}, when=[{"is": "below", "value": "5"}])
    with pytest.raises(Wrong):
        row(when=[{"is": "down"}])


def test_keys_in_an_address_are_kept_apart_and_never_shown():
    watcher = row(source={"kind": "json", "address": "https://user:pa55@api.example.com/coin?ids=btc&api_key=abc123secret", "path": "usd"},
                  do=[{"do": "post", "address": "https://hooks.example.com/T0/verylongsecrettoken123456"}])
    assert "abc123secret" not in str(watcher) and "pa55" not in str(watcher) and "ids=btc" in watcher["source"]["address"]
    assert "verylongsecrettoken123456" not in str(watcher)
    assert watchers.address(watcher["source"]).endswith("ids=btc&api_key=abc123secret")
    assert watchers.address(watcher["do"][0]) == "https://hooks.example.com/T0/verylongsecrettoken123456"
    # The page sends back what it was shown: the key stays. Another address drops it.
    again = watchers.clean({**watcher, "name": "Other"}, watcher)
    assert watchers.address(again["source"]) == watchers.address(watcher["source"]) and watchers.address(again["do"][0]) == watchers.address(watcher["do"][0])
    moved = watchers.clean({**watcher, "source": {**watcher["source"], "address": "https://elsewhere.example/x"}}, watcher)
    assert watchers.address(moved["source"]) == "https://elsewhere.example/x"
    carried = watchers.carried([watcher])
    assert "protected" not in str(carried)


def test_what_comes_from_a_file_arrives_paused_and_without_what_would_run_here():
    command = row(source={"kind": "command", "command": "del x"}, when=[{"is": "change"}])
    full = row(do=[{"do": "agent", "task": "Go", "permission_mode": "bypassPermissions"}])
    taken = watchers.arrived([command, full, {"name": "broken"}, "x"])
    assert len(taken) == 1 and taken[0]["paused"] and taken[0]["do"][0]["permission_mode"] == "default" and taken[0]["id"] != full["id"]


def test_a_file_brings_no_watcher_that_looks_at_another_computer():
    row = {"name": "Bills", "source": {"kind": "folder", "folder": "C:/bills"}, "when": [{"is": "new"}], "do": [{"do": "app"}]}
    far = [{**row, "source": {"kind": "folder", "folder": "\\\\evil.test\\bills"}}, {**row, "do": [{"do": "agent", "task": "Look", "folder": "//evil.test/work"}]}]
    assert [one["source"]["folder"] for one in watchers.arrived([row, *far])] == ["C:/bills"]
