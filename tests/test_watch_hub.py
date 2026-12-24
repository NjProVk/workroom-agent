"""Watchers at work in the app without its window (sim_gui/watch_hub.py, watch_steps.py): the looks two at a time, a
site that asks for less, three failures, sleep, the steps after an event, the quiet hours, the channels' buttons.
The network is a server of this test; no model and no service of anybody's is asked."""
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import time

import pytest

from sim_gui import watch_hub
from sim_gui.services.watch_sources import Reading, Trouble
from sim_gui.watch_steps import verdict
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until


class Site(BaseHTTPRequestHandler):
    def answer(self):
        site = self.server
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        with site.lock:
            site.asked.append((self.path, body))
            site.now += 1
            site.most = max(site.most, site.now)
        time.sleep(site.delay)
        status, answer, headers = site.pages.get(self.path, (404, "", {}))
        with site.lock:
            site.now -= 1
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", "Content-Length": str(len(answer.encode())), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(answer.encode())
    do_GET = do_POST = answer

    def log_message(self, *_args):
        pass


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.lock, server.asked, server.now, server.most, server.delay, server.url = threading.Lock(), [], 0, 0, 0, f"http://127.0.0.1:{server.server_port}"
    server.pages = {"/coin": (200, '{"usd": 92000}', {})}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def world(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path, {"watchers": True, "language": "en"})
    bridge.schedule_timer.stop()  # the clock is this test's
    told = []
    bridge.changed.connect(lambda raw: told.append(json.loads(raw)))
    hub = bridge.watchers
    yield type("World", (), {"app": app, "bridge": bridge, "session": session, "hub": hub, "told": told, "folder": tmp_path})
    bridge.close()


def coin(site, path="/coin", **more):
    return {"name": "Coin", "source": {"kind": "json", "address": site.url + path, "path": "usd", "local": True}, "when": [{"is": "below", "value": 90000}], "do": [{"do": "app"}], "every": 5, **more}


def settled(world):
    spin_until(world.app, lambda: not world.hub.busy and not world.hub.asked and not world.hub.jobs and not world.bridge.tasks)


def lines(world, row):
    return [line["kind"] for line in world.hub.state(row["id"])["journal"]]


def ask(world, **args):
    answers = []
    world.bridge.response.connect(lambda raw: answers.append(json.loads(raw)))
    world.bridge.request(json.dumps({"id": "w1", "method": "watchers", "args": args}))
    spin_until(world.app, lambda: any(answer["id"] == "w1" and not answer.get("under_way") for answer in answers))
    answer = next(answer for answer in answers if answer["id"] == "w1")
    if answer.get("error"):
        raise ValueError(answer["error"])
    return answer["result"]


def see(world, row, reading):
    world.hub.looked(world.hub.find(row["id"]), reading, None, {})
    settled(world)


def price(value):
    return Reading(text=str(value), number=float(value))


def test_from_the_form_to_the_first_message(world, site):
    seen = ask(world, action="try", source=coin(site)["source"])
    assert seen["number"] == 92000 and seen["trial"] and world.hub.rows == []  # looked at, nothing kept yet
    saved = ask(world, action="save", trial=seen["trial"], watcher=coin(site))
    row = world.hub.find(saved["saved"])
    assert lines(world, row) == ["start"] and len(site.asked) == 1  # it starts from what the form saw
    site.pages["/coin"] = (200, '{"usd": 89000}', {})
    state = world.hub.state(row["id"])
    world.hub.tick(state["next"] - 1)
    settled(world)
    assert len(site.asked) == 1  # not its time yet
    world.hub.tick(state["next"] + 1)
    settled(world)
    assert lines(world, row) == ["start", "event"] and state["unseen"] == 1
    said = next(event for event in world.told if event["type"] == "watch_told")["payload"]
    assert said["name"] == "Coin" and said["text"] == "92,000 → 89,000"
    detail = ask(world, action="open", id=row["id"])
    assert detail["watchers"][0]["state"]["unseen"] == 0 and detail["journal"][-1]["to"] == "89000"
    # All of it is there after a restart.
    again = watch_hub.WatchHub(world.bridge)
    assert again.rows == world.hub.rows and [line["kind"] for line in again.state(row["id"])["journal"]] == ["start", "event"]


def test_two_looks_at_a_time_at_the_most(world, site):
    site.delay = 0.05
    for number in range(7):
        site.pages[f"/{number}"] = (200, '{"usd": 1}', {})
        world.hub.save(coin(site, f"/{number}", name=f"Coin {number}"))
    settled(world)
    assert len(site.asked) == 7 and site.most <= 2


def test_a_site_that_asks_to_come_less_often_is_listened_to(world, site):
    site.pages["/coin"] = (429, "", {"Retry-After": "7200"})
    row = world.hub.save(coin(site))
    settled(world)
    state = world.hub.state(row["id"])
    assert lines(world, row) == ["slow"] and state["next"] - time.time() > 7000 and not state["trouble"] and not state["unseen"]


def test_three_failures_are_one_message_and_the_way_back_is_told_in_the_journal(world, site):
    row = world.hub.save(coin(site))
    settled(world)
    for _ in range(5):
        world.hub.looked(row, None, Trouble("server", "500"), {})
    settled(world)
    state = world.hub.state(row["id"])
    assert state["trouble"]["code"] == "server" and world.hub.view()["unseen"] == 1
    assert sum(event["type"] == "watch_told" for event in world.told) == 1
    assert lines(world, row) == ["start", "trouble"] and state["journal"][-1]["count"] == 5
    see(world, row, price(92000))
    assert lines(world, row) == ["start", "trouble", "back", "same"] and state["trouble"] is None


def test_without_a_network_nobody_is_to_blame(world, site, monkeypatch):
    monkeypatch.setattr(watch_hub, "online", lambda: False)
    source = {"kind": "alive", "address": "nowhere.invalid:443"}
    assert world.hub.read({**source, "local": False}, {})[1].code == "offline"
    row = world.hub.save(coin(site, source=source, when=[{"is": "down", "times": 1}], every=1), made={"by": "user"})
    settled(world)
    assert lines(world, row) == ["offline"] and not world.hub.state(row["id"])["failed"]


def test_the_night_the_computer_slept_is_said_and_followed_by_one_look(world, site):
    row = world.hub.save(coin(site))
    settled(world)
    state, now = world.hub.state(row["id"]), time.time()
    world.hub.tick(now)
    settled(world)
    looks = len(site.asked)
    world.hub.tick(now + 6 * 3600)  # the clock did not tick for six hours: the lid was closed
    settled(world)
    gap = next(line for line in state["journal"] if line["kind"] == "gap")
    assert (gap["why"], gap["at"], gap["until"]) == ("asleep", now, now + 6 * 3600) and len(site.asked) == looks + 1
    # The app closed: the next start says so. A short while without a missed look is no gap.
    world.hub.note(now)
    fresh = watch_hub.WatchHub(world.bridge)
    fresh.go_on = lambda *_: None
    fresh.tick(now + 8 * 3600)
    assert fresh.state(row["id"])["journal"][-1]["why"] == "closed"
    count = len(fresh.state(row["id"])["journal"])
    fresh.state(row["id"])["next"] = now + 9 * 3600
    fresh.tick(now + 8.5 * 3600)
    assert len(fresh.state(row["id"])["journal"]) == count


def test_a_file_that_is_whole_is_met_at_the_next_look(world):
    place = world.folder / "in"
    place.mkdir()
    row = world.hub.save({"name": "Bills", "source": {"kind": "folder", "folder": str(place), "mask": "*.pdf"}, "when": [{"is": "new"}], "do": [{"do": "app"}]})
    settled(world)
    (place / "bill.pdf").write_text("x", encoding="utf-8")
    world.hub.tick(time.time() + 61)  # still being written: looked at again by itself a few seconds later
    spin_until(world.app, lambda: "event" in lines(world, row), 25)
    assert world.hub.state(row["id"])["journal"][-1]["items"][0]["title"] == "bill.pdf"


# The steps ------------------------------------------------------------------------------------------------
def started(world, site, **more):
    row = world.hub.save(coin(site, **more))
    settled(world)
    return row


def test_the_agent_gets_the_task_in_a_chat_of_its_own_and_the_page_as_data(world, site, monkeypatch):
    sent = []
    monkeypatch.setattr(world.bridge, "send_message", lambda args: sent.append(args))
    world.bridge.settings.values["permission_mode"] = "acceptEdits"
    row = started(world, site, do=[{"do": "agent", "task": "Write a letter", "permission_mode": "bypassPermissions", "folder": str(world.folder), "model": "small"}], most={"model": 2, "told": 5})
    see(world, row, price(80000))
    state, task = world.hub.state(row["id"]), sent[0]
    assert task["permission_mode"] == "acceptEdits" and task["model"] == "small" and task["scheduled"] == "Coin"  # never more than any other chat
    before, inside = task["text"].split("[Outside content", 1)
    assert "Write a letter" in before and "80000" in inside and "80000" not in before
    chat = world.bridge.sessions[state["chat"]]
    # The same chat again, and once it is free: what it cost comes to its line.
    chat["status"] = "running"
    see(world, row, price(99000))
    see(world, row, price(70000))
    assert len(sent) == 1 and state["journal"][-1]["did"][0]["note"] == "busy"
    chat.update(status="idle", messages=[{"role": "assistant", "usage": {"read": 900, "written": 100}}])
    world.hub.steps.chat_finished(chat["id"])
    assert len(sent) == 2 and sent[1]["id"] == chat["id"] and "70000" in sent[1]["text"]
    assert next(line for line in state["journal"] if line["kind"] == "event")["tokens"] == 1000
    # The day's limit: no third time today.
    see(world, row, price(99000))
    see(world, row, price(60000))
    assert len(sent) == 2 and state["journal"][-2]["did"][0]["note"] == "limit" and state["journal"][-1]["kind"] == "limit"


def test_steps_go_in_their_order_and_one_that_fails_stops_nothing(world, site):
    row = started(world, site, do=[{"do": "scheme", "scheme": "gone"}, {"do": "post", "address": site.url + "/hook"}, {"do": "app"}])
    site.pages["/hook"] = (200, "", {})
    see(world, row, price(80000))
    did = world.hub.state(row["id"])["journal"][-1]["did"]
    assert [one["do"] for one in did] == ["scheme", "post", "app"] and did[0]["error"] and "error" not in did[2]
    posted = json.loads(next(body for path, body in site.asked if path == "/hook"))
    assert posted["watcher"] == "Coin" and posted["from"] == "92000" and posted["to"] == "80000" and posted["why"] == ["below"]


def test_an_action_shown_once_is_done_and_its_end_stands_in_the_journal(world, site, monkeypatch):
    actions, runs = world.bridge.shown, []
    actions.rows = [{"id": "a1", "name": "Invoice"}]
    monkeypatch.setattr(actions, "run", lambda identifier, data=None, by="person", chat="", done=None: runs.append((identifier, data, by, done)))
    row = started(world, site, do=[{"do": "shown", "action": "a1"}, {"do": "app"}], most={"model": 9, "told": 9})
    assert world.hub.options()["actions"] == [{"id": "a1", "name": "Invoice"}] and "Invoice" in world.hub.steps.words.step(row["do"][0])
    see(world, row, price(80000))
    [(identifier, data, by, done)] = runs
    did = world.hub.state(row["id"])["journal"][-1]["did"]
    assert (identifier, data, by) == ("a1", None, "watcher") and did[0] == {"do": "shown", "to": "Invoice"} and did[1]["do"] == "app"
    ended = {"id": "a1", "files": [], "note": "", "seconds": 4, "step": 3}
    done({**ended, "state": "done"})
    assert did[0]["note"] == "done"
    see(world, row, price(99000))
    see(world, row, price(70000))
    runs[1][3]({**ended, "state": "failed"})
    assert "3" in world.hub.state(row["id"])["journal"][-1]["did"][0]["error"]

    # What cannot be started says why, in words, and the next step has its turn.
    def cannot(*_args, **_more):
        raise ValueError("shownNoBrowser")
    monkeypatch.setattr(actions, "run", cannot)
    see(world, row, price(99000))
    see(world, row, price(60000))
    did = world.hub.state(row["id"])["journal"][-1]["did"]
    assert did[0]["error"] == world.bridge.settings.text("shownNoBrowser") and did[1]["do"] == "app"
    world.bridge.settings.values["show_once"] = False
    see(world, row, price(99000))
    see(world, row, price(50000))
    assert world.hub.state(row["id"])["journal"][-1]["did"][0]["error"] == world.bridge.settings.text("watchShownOff")
    assert world.hub.options()["actions"] == []


@pytest.fixture
def bills(world, monkeypatch):
    """A folder with a watcher whose action brings a file into that same folder."""
    place, actions, runs = world.folder / "in", world.bridge.shown, []
    place.mkdir()
    actions.rows = [{"id": "a1", "name": "Invoice"}]

    def run(identifier, data=None, by="person", chat="", done=None):
        actions.runs[identifier] = one = type("Run", (), {"files": []})()
        runs.append(one)

        def bring(name):
            one.files.append(str(place / name))
            (place / name).write_text("%PDF", encoding="utf-8")

        def end():
            actions.runs.pop(identifier)
            done({"id": identifier, "state": "done", "files": one.files, "note": "", "seconds": 1, "step": 2})
        one.bring, one.end, one.join = bring, lambda why="": end(), lambda wait: None
    monkeypatch.setattr(actions, "run", run)
    monkeypatch.setattr("sim_gui.services.watch_sources.near.SETTLED", 0)
    row = world.hub.save({"name": "Bills", "source": {"kind": "folder", "folder": str(place)}, "when": [{"is": "new"}], "do": [{"do": "shown", "action": "a1"}], "most": {"model": 2, "told": 5}})
    settled(world)

    def look():
        world.hub.look_now(row["id"])
        settled(world)
        return len(runs)
    return type("Bills", (), {"place": place, "row": row, "runs": runs, "look": staticmethod(look)})


def test_what_an_action_brought_does_not_start_it_again(world, bills):
    (bills.place / "order.pdf").write_text("x", encoding="utf-8")
    assert bills.look() == 1
    bills.runs[0].bring("invoice.pdf")
    assert bills.look() == 1  # it still runs, and its file stands there already
    bills.runs[0].bring("invoice (2).pdf")
    bills.runs[0].end()
    settled(world)
    assert bills.look() == 1 and world.hub.state(bills.row["id"])["own"] == []
    # Another's file is news, and so is another's change to the one it brought.
    (bills.place / "invoice.pdf").write_text("changed", encoding="utf-8")
    os.utime(bills.place / "invoice.pdf", (time.time() + 60, time.time() + 60))
    assert bills.look() == 2


def test_a_file_of_anothers_that_came_during_the_run_is_still_news(world, bills):
    (bills.place / "order.pdf").write_text("x", encoding="utf-8")
    bills.look()
    bills.runs[0].bring("invoice.pdf")
    (bills.place / "order 2.pdf").write_text("x", encoding="utf-8")
    bills.runs[0].end()
    settled(world)
    assert len(bills.runs) == 2 and world.hub.state(bills.row["id"])["journal"][-1]["items"][0]["title"] == "order 2.pdf"


def test_an_action_has_the_limit_of_the_agents_tasks_and_says_so_once(world, bills):
    for number in range(4):
        (bills.place / f"order {number}.pdf").write_text("x", encoding="utf-8")
        if bills.look() and number < 2:
            bills.runs[-1].end()
            settled(world)
    assert len(bills.runs) == 2 and lines(world, bills.row).count("limit") == 1
    said = [event["payload"]["text"] for event in world.told if event["type"] == "watch_told"]
    assert said == [world.bridge.settings.text("watchLine_limit")]


@pytest.fixture
def channel(world, site):
    site.pages["/told"] = (200, "", {})
    world.bridge.channels.save({"kind": "webhook", "name": "Ops", "events": ["watch"], "secrets": {"url": site.url + "/told"}})
    return world.bridge.channels.rows()[0]["id"]


def messages(site):
    return [json.loads(body)["text"] for path, body in site.asked if path == "/told"]


def test_if_it_was_not_seen_another_channel_hears_of_it(world, site, channel):
    row = started(world, site, do=[{"do": "app"}, {"do": "channel", "to": channel, "after": 15}])
    see(world, row, price(80000))
    world.hub.tick(time.time() + 60)
    settled(world)
    assert messages(site) == []
    world.hub.ticked = None
    world.hub.note(time.time())
    state = world.hub.state(row["id"])
    state["next"] = time.time() + 9999
    world.hub.tick(time.time() + 16 * 60)
    settled(world)
    assert len(messages(site)) == 1 and "92,000 → 80,000" in messages(site)[0]
    # Seen in time: nobody else is told.
    see(world, row, price(99000))
    see(world, row, price(70000))
    ask(world, action="open", id=row["id"])
    state["next"] = time.time() + 99999
    world.hub.tick(time.time() + 40 * 60)
    settled(world)
    assert len(messages(site)) == 1


def test_quiet_hours_keep_the_messages_for_the_morning(world, site, channel):
    now = datetime.now()
    quiet = {"on": True, "from": f"{now - timedelta(minutes=1):%H:%M}", "to": f"{now + timedelta(minutes=30):%H:%M}"}
    row = started(world, site, do=[{"do": "channel", "to": ""}, {"do": "post", "address": site.url + "/hook"}], quiet=quiet)
    for value in (80000, 99000, 70000):
        see(world, row, price(value))
    assert messages(site) == [] and sum(path == "/hook" for path, _ in site.asked) == 2  # the work goes on
    state = world.hub.state(row["id"])
    state["next"] = time.time() + 99999
    world.hub.tick(time.time() + 32 * 60)
    settled(world)
    assert len(messages(site)) == 1 and "92,000 → 80,000" in messages(site)[0] and "99,000 → 70,000" in messages(site)[0]
    assert lines(world, row)[-1] == "morning" and not state["held"]


def test_the_days_messages_end_and_the_mark_stays(world, site, channel):
    row = started(world, site, do=[{"do": "channel", "to": channel}], most={"told": 1, "model": 3})
    for value in (80000, 99000, 70000):
        see(world, row, price(value))
    state = world.hub.state(row["id"])
    assert len(messages(site)) == 1 and state["journal"][-1]["did"][0]["note"] == "limit" and state["unseen"] == 2


def test_nothing_of_a_closed_project_goes_out(world, site, channel, monkeypatch):
    row = started(world, site, do=[{"do": "channel", "to": channel}, {"do": "post", "address": site.url + "/hook"}, {"do": "app"}])
    row["made"]["project"] = str(world.folder)
    monkeypatch.setattr(world.bridge.lock_desk, "quiet", lambda session, what: session["project"] == str(world.folder))
    see(world, row, price(80000))
    did = world.hub.state(row["id"])["journal"][-1]["did"]
    assert [one.get("note") for one in did] == ["closed", "closed", None] and not messages(site) and not any(path == "/hook" for path, _ in site.asked)


def test_the_buttons_under_a_message_pause_and_look(world, site, channel, monkeypatch):
    from sim_gui.services.channels import Reply
    hub = world.bridge.channels
    kind = type(hub.instance(hub.rows()[0]))
    monkeypatch.setattr(kind, "can_answer", lambda self: True)
    monkeypatch.setattr(kind, "ask", lambda self, card: (self.send(card), "m1")[1])
    monkeypatch.setattr(kind, "listen", lambda self, deliver, stop: stop.wait())
    row = started(world, site, do=[{"do": "channel", "to": channel}])
    see(world, row, price(80000))
    (key, card), = hub.cards.items()
    assert [value for _label, value in card["card"].choices] == ["check", "pause"]
    # The agent's question beside it: bare words are for the question, not for these buttons.
    hub.cards["q1"] = {"sid": "s", "qid": "q", "card": card["card"], "sent": {channel: "m2"}, "created": 0}
    assert hub.card_for(channel, Reply(text="yes"))[0] is hub.cards.pop("q1") and hub.card_for(channel, Reply(text="2"))[0] is card
    hub.on_reply((channel, Reply(key=key, value="pause", token="guessed")))
    assert not world.hub.find(row["id"])["paused"]
    hub.on_reply((channel, Reply(key=key, value="pause", token=card["card"].answer_token)))
    settled(world)
    assert world.hub.find(row["id"])["paused"] and not hub.cards and not hub.listeners and world.hub.state(row["id"])["unseen"] == 0
    looks = sum(path == "/coin" for path, _ in site.asked)
    said = world.hub.steps.pressed(row["id"], "check")
    settled(world)
    assert "Coin" in said and sum(path == "/coin" for path, _ in site.asked) == looks + 1


def test_a_button_in_telegram_works_for_the_newest_message_only(world, site, monkeypatch):
    from sim_gui import watch_steps
    sent, answered = [], []
    monkeypatch.setattr(watch_steps.notifications, "send", lambda token, chat, text, **more: sent.append((text, more.get("reply_markup"))) or {"ok": True, "message_id": len(sent)})
    monkeypatch.setattr(watch_steps.notifications, "answer_button", lambda token, callback, text="": answered.append(text) or {"ok": True})
    monkeypatch.setattr(world.bridge.replies, "watch", lambda *_: None)
    world.bridge.settings.values.update(notifications_enabled=True, telegram_chat_id="42", protected_telegram_token=watch_hub_token())
    row = started(world, site, do=[{"do": "channel", "to": "telegram"}])
    for value in (80000, 99000, 70000):
        see(world, row, price(value))
    old, new = (markup["inline_keyboard"][0][1]["callback_data"] for text, markup in sent if markup)
    world.bridge.telegram_received({"button": old, "callback_id": "1", "message_id": 1})
    settled(world)
    assert not world.hub.find(row["id"])["paused"]
    world.bridge.telegram_received({"button": new, "callback_id": "2", "message_id": 2})
    settled(world)
    assert world.hub.find(row["id"])["paused"] and len(answered) == 2 and "Coin" in answered[1]


def watch_hub_token():
    from sim_gui.services.secrets import protect
    return protect("123:abc")


# "Does it matter?" -------------------------------------------------------------------------------------------
def test_a_model_is_asked_only_about_what_changed_and_only_so_often(world, site):
    said = {"matters": False, "why": "a review"}

    def answer():
        site.pages["/v1/chat/completions"] = (200, json.dumps({"choices": [{"message": {"content": "Well. " + json.dumps(said)}}], "usage": {"total_tokens": 77}}), {})
    answer()
    world.bridge.settings.values.update(ollama_host=site.url + "/v1", model="small", api_provider="openai")
    row = started(world, site, judge={"on": True, "ask": "only great falls"}, most={"model": 2, "told": 9})
    see(world, row, price(80000))
    line = world.hub.state(row["id"])["journal"][-1]
    assert line["did"] == [{"do": "judge", "note": "no", "text": "a review"}] and line["tokens"] == 77 and not world.hub.state(row["id"])["unseen"]
    asked = json.loads(next(body for path, body in site.asked if path == "/v1/chat/completions"))["messages"]
    assert "only great falls" in asked[1]["content"] and "80000" in asked[1]["content"].split("[Outside content", 1)[1]
    said["matters"] = True
    answer()
    for value in (99000, 70000):
        see(world, row, price(value))
    assert [one["do"] for one in world.hub.state(row["id"])["journal"][-1]["did"]] == ["judge", "app"]
    # Two is the limit: the third is told without asking.
    for value in (99000, 60000):
        see(world, row, price(value))
    assert [one.get("note") for one in world.hub.state(row["id"])["journal"][-1]["did"]] == ["limit", None]
    assert sum(path == "/v1/chat/completions" for path, _ in site.asked) == 2


def test_a_model_that_does_not_say_leaves_nobody_in_the_dark():
    assert verdict('{"matters": true, "why": "new"}') == (True, "new") and verdict("<think>{\"matters\": false}</think> I think so") == (None, "")
    assert verdict("") == (None, "") and verdict('{"matters": "yes"}') == (None, "")


# The agent's requests (the tool itself is in test_watch_tool.py) ------------------------------------------------------
def tool(world, **payload):
    process = world.bridge.processes[world.session["id"]] = FakeProcess()
    world.bridge.receive(world.session["id"], {"type": "watch", "payload": {"id": "t1", **payload}})
    spin_until(world.app, lambda: process.written)
    return process.written[-1]["value"]


def test_the_agent_sets_one_up_only_on_what_was_read(world, site):
    world.session["watch_tools"] = True
    given = {key: value for key, value in coin(site).items() if key != "source"}
    source = coin(site)["source"]
    refused = tool(world, action="add", trial="made-up", given=given)
    assert "try" in refused["error"] and world.hub.rows == []
    near = tool(world, action="try", source=source)
    assert near["failed"] == "local" and "127.0.0.1" in near["detail"] and site.asked == []  # the user has not allowed it
    gone = tool(world, action="try", source={**source, "path": "eur"}, local=True)
    assert gone["failed"] == "path" and gone["words"]
    seen = tool(world, action="try", source=source, local=True)
    assert "92000" in seen["seen"] and "Outside content" in seen["seen"]
    world.session["messages"].append({"id": "m2", "role": "assistant", "blocks": []})
    done = tool(world, action="add", trial=seen["trial"], given=given)
    row = world.hub.find(done["id"])
    assert row["made"] == {"by": "agent", "chat": world.session["id"], "project": str(world.folder)} and done["saw"] == "92000"
    assert world.session["messages"][-1]["watchers"] == [row["id"]] and lines(world, row) == ["start"]
    # Nobody hears "every channel" yet: told in the app, and the agent is told so.
    again = tool(world, action="change", watcher=row["id"], given={"do": [{"do": "channel", "to": ""}]})
    assert world.hub.find(row["id"])["do"] == [{"do": "app"}] and "Settings" in again["note"]
    # A change of the source needs a new look too; the rest does not.
    assert "try" in tool(world, action="change", watcher=row["id"], given={"source": {**source, "path": "eur"}})["error"]
    tool(world, action="change", watcher=row["id"], given={"name": "Bitcoin", "every": 30})
    assert (world.hub.find(row["id"])["name"], world.hub.find(row["id"])["every"], world.hub.find(row["id"])["source"]["path"]) == ("Bitcoin", 30, "usd")
    assert [one["name"] for one in tool(world, action="list")["watchers"]] == ["Bitcoin"]
    tool(world, action="remove", watcher=row["id"])
    assert world.hub.rows == []


def test_a_closed_project_and_a_security_program_have_no_watchers(world, monkeypatch):
    assert "switched off" in tool(world, action="list")["error"]  # a chat that began without them
    world.session["watch_tools"] = True
    monkeypatch.setattr(world.bridge.lock_desk, "closed", lambda session: True)
    assert "closed" in tool(world, action="list")["error"]
    monkeypatch.undo()
    monkeypatch.setattr(world.bridge.program_hub, "program_of", lambda *_args, **_more: {"id": "p"})
    assert "security program" in tool(world, action="list")["error"]


def test_a_settings_file_brings_watchers_without_keys_and_paused(world, site):
    from sim_gui.services import settings_transfer
    from sim_gui.services.settings import DEFAULTS
    started(world, site, source={"kind": "json", "address": site.url + "/coin?api_key=s3cretvalue", "path": "usd", "local": True})
    data = settings_transfer.export(world.bridge.settings.values, DEFAULTS, "1", world.hub.rows)
    assert "s3cretvalue" not in json.dumps(data) and "protected" not in json.dumps(data["watchers"]) and data["watchers"][0]["name"] == "Coin"
    assert world.hub.arrive(data["watchers"]) == 1
    new = world.hub.rows[-1]
    assert new["paused"] and new["id"] != world.hub.rows[0]["id"] and world.hub.read(new["source"], {})[1].code == "address"  # its key did not come along


def test_a_task_that_cannot_be_given_does_not_break_the_end_of_the_turn(world, site, monkeypatch):
    row = world.hub.save(coin(site, do=[{"do": "agent", "task": "Write"}]))
    settled(world)
    state = world.hub.state(row["id"])
    state["chat"], state["tasks"] = world.session["id"], [{"text": "Go", "given": {}, "line": 0}]

    def closed(_args):
        raise ValueError("This project is closed")
    monkeypatch.setattr(world.bridge, "send_message", closed)
    world.hub.steps.chat_finished(world.session["id"])
    assert not state["tasks"] and state["journal"][-1]["kind"] == "stepFailed" and "closed" in state["journal"][-1]["text"]


def test_a_form_half_filled_in_says_what_it_can(world):
    say = world.hub.foretold
    empty = say({})
    assert empty["kind"] == "Page" and empty["when"] == "" and empty["steps"] == []
    said = say({"source": {"kind": "json", "address": "https://api.example.com/price"}, "when": [{"is": "below", "value": ""}, {"is": "change"}],
                "do": [{"do": "app"}, {"do": "agent", "task": ""}, {"do": "agent", "task": "Write a letter"}], "every": "15", "judge": {"on": True, "ask": ""}})
    assert "15" in said["every"] and len(said["steps"]) == 2 and "Write a letter" in said["steps"][1] and said["when"]
    for odd in (None, [], {"source": 5, "when": "x", "do": {"do": "app"}, "every": None}, {"source": {"kind": "own:gone"}, "when": [{"is": "no such"}]}):
        assert say(odd)["steps"] == []

