"""Help of a stronger model (Settings -> Experimental) in the app: when it is offered, asked and refused, how the
advice comes back, and that the ceilings hold (sim_gui/strong_help.py)."""
from __future__ import annotations

import json
from pathlib import Path
import threading

import pytest

from fake_server import Api
from sim_gui.services import strong_model
from test_nothing_lost import chat, rpc  # noqa: F401 (fixture)
from test_qt_bridge import FakeProcess, spin_until
from test_strong_model import bad, reply
from test_turn_facts import edit, run

STUCK = [edit(), bad(), edit(), bad(), edit(), bad()]


class Desk:
    """A chat with its engine, a stronger model and what the test needs of both."""

    def __init__(self, bridge, session, api):
        self.bridge, self.session, self.api, self.sid = bridge, session, api, session["id"]
        self.process = FakeProcess()
        bridge.processes[self.sid] = self.process
        bridge.process_options[self.sid] = bridge.engine_options(session, {})
        self.ended = []
        bridge.channels.attention = lambda session, kind, question=None, detail="": self.ended.append(kind)

    def set(self, **values):
        self.bridge.settings.values.update(values)
        if self.sid in self.bridge.process_options:  # the engine at work has them already
            self.bridge.process_options[self.sid] = self.bridge.engine_options(self.session, {})

    def say(self, text="Fix the parser"):
        self.bridge.send_message({"id": self.sid, "text": text})

    def calls(self, *blocks):
        for block in blocks:
            self.number = getattr(self, "number", 0) + 1
            call = {"name": block["name"], "args": block["args"], "call_id": f"c{self.number}"}
            self.bridge.receive(self.sid, {"type": "tool_call", "payload": call})
            self.bridge.receive(self.sid, {"type": "tool_result", "payload": {**call, "content": block["result"], "failed": block["state"] == "error"}})

    def end(self, text="That is all."):
        self.bridge.receive(self.sid, {"type": "content", "payload": text})
        self.bridge.receive(self.sid, {"type": "turn_files", "payload": {"files": [], "followed": True}})
        self.bridge.receive(self.sid, {"type": "turn_finished"})

    @property
    def help(self):
        return self.session.get("help") or {}

    def offer(self):
        spin_until(self.bridge.app, lambda: self.help.get("offer"), timeout=10)
        return self.help["offer"]

    def settle(self):
        """Whatever was begun in the background has come back."""
        spin_until(self.bridge.app, lambda: not self.bridge.tasks and not self.help.get("asking"), timeout=10)
        for _ in range(3):
            self.bridge.app.processEvents()

    def act(self, action, **args):
        result, error = rpc(self.bridge, "help", id=self.sid, action=action, **args)
        assert error is None, error
        return result

    def ask(self):
        self.act("ask", offer=self.offer()["id"])
        self.settle()

    def sent(self, kind):
        return [row for row in self.process.written if row["type"] == kind]

    def notes(self):
        return [block.get("key") for message in self.session["messages"] for block in message.get("blocks") or [] if block["type"] == "notice"]


@pytest.fixture
def desk(chat, monkeypatch):  # noqa: F811
    bridge, session, _ = chat
    api = Api(lambda request, number: reply("Look at line 3."))
    # A server on this computer stands in for a paid one: 3 and 15 dollars for a million tokens.
    monkeypatch.setattr(strong_model, "own", lambda profile: False)
    monkeypatch.setattr(strong_model, "price", lambda profile: {"ok": True, "prompt": 3.0, "completion": 15.0})
    bridge.settings.values.update(strong_help=True, strong_help_model="big", external_agents=[
        {"id": "big", "name": "Big", "host": api.url, "model": "big-1", "api_provider": "openai", "reasoning": "default", "access": "none"}])
    yield Desk(bridge, session, api)
    api.close()


# -- The offer -------------------------------------------------------------------------------------

def test_the_card_says_whom_why_and_what_it_costs_and_nothing_leaves_before_the_yes(desk):
    desk.say()
    desk.calls(*STUCK[:4])
    assert not desk.help.get("offer")
    desk.calls(*STUCK[4:])
    offer = desk.offer()
    assert offer["sign"] == {"sign": "check", "check": "pytest", "count": 3}
    assert offer["to"] == {"id": "big", "name": "Big", "model": "big-1", "own": False}
    assert 0 < offer["estimate"] < offer["most"] and offer["spent"]["month"] == 0 and offer["limits"]["month"] == 10
    text = desk.act("text", offer=offer["id"])["text"]
    assert "Fix the parser" in text and "pytest" in text and "text" not in offer  # asked for when it is opened
    desk.calls(edit(), bad())
    desk.end()
    desk.settle()
    assert desk.help["offer"]["id"] == offer["id"] and desk.api.requests == []  # one card, and the agent just goes on
    assert not desk.sent("inject") and desk.ended == ["finished"]


@pytest.mark.parametrize("values", [{"strong_help": False}, {"strong_help_model": ""}, {"strong_help_model": "gone"}, {"strong_help_mode": "button"}])
def test_no_card_where_none_is_wanted(desk, values):
    desk.set(**values)
    desk.say()
    desk.calls(*STUCK)
    desk.end()
    desk.settle()
    assert not desk.help.get("offer") and desk.api.requests == []


def test_no_means_go_on_and_never_means_never_in_this_chat(desk):
    desk.say()
    desk.calls(*STUCK)
    desk.act("no", offer=desk.offer()["id"])
    assert "offer" not in desk.help
    desk.calls(edit(), bad(), edit(), bad())
    desk.settle()
    assert "offer" not in desk.help  # what was answered with no does not come back with the next failure
    desk.calls(edit(), bad())
    desk.act("mute", offer=desk.offer()["id"])  # three more did
    desk.calls(*STUCK, *STUCK)
    desk.end()
    desk.say("Another task")
    desk.calls(*STUCK)
    desk.settle()
    assert "offer" not in desk.help and desk.help["muted"] is True
    desk.act("prepare", question="What now?")  # the user's own button still works
    assert desk.offer()["sign"] == {"sign": "user", "question": "What now?"}


def test_the_card_goes_when_the_check_passes_or_the_user_writes(desk):
    desk.say()
    desk.calls(*STUCK)
    desk.offer()
    desk.calls(edit(), run())
    assert "offer" not in desk.help
    desk.calls(*STUCK)
    desk.offer()
    desk.end()
    desk.say("Leave it, do something else")
    assert "offer" not in desk.help


# -- The advice ------------------------------------------------------------------------------------

def test_the_text_that_leaves_is_the_text_that_was_shown_and_the_advice_waits_for_the_step(desk):
    desk.say()
    desk.calls(*STUCK)
    shown = desk.act("text", offer=desk.offer()["id"])["text"]
    desk.calls(edit("later.py"))
    desk.ask()
    assert desk.api.requests[0]["messages"] == [{"role": "user", "content": shown}]
    told = desk.sent("inject")
    assert len(told) == 1 and told[0]["wait"] is True and "Look at line 3." in told[0]["text"] and "Advice" in told[0]["text"]
    row = next(message for message in desk.session["messages"] if message.get("advice"))
    assert row["role"] == "steering" and row["automatic"] and row["id"] == told[0]["id"]
    assert row["advice"] == {"name": "Big", "model": "big-1", "text": "Look at line 3.", "cost": pytest.approx(0.006), "read": 1000, "written": 200,
                             "cut": False, "sign": desk_sign(3)}
    assert desk.bridge.help.book.spent(desk.sid)["chat"] == pytest.approx(0.006)


def desk_sign(count):
    return {"sign": "check", "check": "pytest", "count": count}


def test_the_advice_after_the_turn_starts_the_next_one(desk):
    desk.say()
    desk.calls(*STUCK)
    desk.end()
    before = json.dumps(desk.session["messages"])
    desk.ask()
    sent = desk.sent("send")
    assert len(sent) == 2 and "Look at line 3." in sent[-1]["text"] and sent[-1]["system_prompt"] is None
    assert json.dumps(desk.session["messages"][:-1]) == before  # only added at the end
    assert desk.session["messages"][-1]["role"] == "user" and desk.session["messages"][-1]["advice"]["name"] == "Big"


def test_an_answer_cut_off_is_told_as_one(desk):
    desk.api.server.script = lambda request, number: reply("First, open", "length")
    desk.say()
    desk.calls(*STUCK)
    desk.ask()
    assert "cut off" in desk.sent("inject")[0]["text"]
    assert next(message for message in desk.session["messages"] if message.get("advice"))["advice"]["cut"] is True


@pytest.mark.parametrize("plan, cost", [(reply("no", status=500), 0), ({**reply("x" * 9000), "body": [(b'{"choi', 0)], "reset": True}, 1)])
def test_no_advice_came(desk, plan, cost):
    desk.api.server.script = lambda request, number: plan
    desk.say()
    desk.calls(*STUCK)
    desk.ask()
    assert "helpFailed" in desk.notes() and not desk.sent("inject")
    # What broke off halfway may have been charged for: counted at what the question alone costs.
    assert (desk.bridge.help.book.spent(desk.sid)["chat"] > 0) == bool(cost)
    desk.end()
    assert desk.ended == ["finished"]


def test_an_advice_nobody_waits_for_any_more_is_paid_for_but_not_told(desk):
    held = threading.Event()
    desk.api.server.script = lambda request, number: held.wait(10) and reply()
    for stop in ("cancel", "write"):
        held.clear()
        desk.say()
        desk.calls(*STUCK)
        desk.act("ask", offer=desk.offer()["id"])
        assert desk.help["asking"]["name"] == "Big"
        if stop == "cancel":
            rpc(desk.bridge, "cancel", id=desk.sid)
        desk.end()
        if stop == "write":
            desk.say("Never mind")
        assert "asking" not in desk.help
        held.set()
        spin_until(desk.bridge.app, lambda: not desk.bridge.tasks, timeout=10)
        desk.bridge.app.processEvents()
        if stop == "write":
            desk.end()
    assert not desk.sent("inject") and not any(message.get("advice") for message in desk.session["messages"])
    assert desk.bridge.help.book.spent(desk.sid)["chat"] == pytest.approx(0.012)


def test_a_second_advice_for_a_task_and_then_an_honest_word(desk):
    desk.say()
    for number in (1, 2):
        desk.calls(*STUCK)
        desk.ask()
        assert len(desk.api.requests) == number
    assert "did not help" in desk.api.requests[1]["messages"][0]["content"] and "Look at line 3." in desk.api.requests[1]["messages"][0]["content"]
    desk.calls(*STUCK)
    desk.settle()
    assert "offer" not in desk.help and "helpOver" in desk.notes()
    assert "plainly" in desk.sent("inject")[-1]["text"] and len(desk.sent("inject")) == 3
    desk.calls(*STUCK)
    desk.settle()
    assert len(desk.sent("inject")) == 3 and desk.notes().count("helpOver") == 1
    desk.end()
    desk.say("Now the other file")  # a new task
    desk.calls(*STUCK)
    assert desk.offer()


# -- By itself, within the ceilings ----------------------------------------------------------------

def test_by_itself_within_the_ceiling_and_the_turn_is_not_over_before_the_advice(desk):
    desk.set(strong_help_mode="auto")
    desk.say()
    desk.calls(*STUCK)
    desk.end()
    assert desk.ended == []
    desk.settle()
    assert len(desk.api.requests) == 1 and len(desk.sent("send")) == 2 and "offer" not in desk.help
    desk.end("Done now.")
    assert desk.ended == ["finished"]


@pytest.mark.parametrize("limit, over", [("chat", "chat"), ("day", "day"), ("month", "month")])
def test_at_the_ceiling_the_user_is_asked(desk, limit, over):
    desk.set(strong_help_mode="auto", **{f"strong_help_{limit}_limit": 0.01})
    desk.say()
    desk.calls(*STUCK)
    desk.end()
    offer = desk.offer()
    assert offer["over"] == over and desk.api.requests == [] and desk.ended == ["finished"]
    desk.ask()  # the user may
    assert len(desk.api.requests) == 1


def test_a_model_of_unknown_price_is_held_to_a_number_of_calls(desk, monkeypatch):
    monkeypatch.setattr(strong_model, "price", lambda profile: {"ok": False})
    desk.set(strong_help_mode="auto", strong_help_calls=1)
    desk.say()
    desk.calls(*STUCK)
    desk.settle()
    assert len(desk.api.requests) == 1
    desk.calls(*STUCK)
    offer = desk.offer()
    assert (offer["estimate"], offer["over"]) == (None, "calls") and len(desk.api.requests) == 1


def test_a_server_of_the_users_own_costs_nothing_and_has_no_ceiling(desk, monkeypatch):
    monkeypatch.setattr(strong_model, "own", lambda profile: True)
    desk.bridge.help.book.add("help", desk.sid, "x", 100, 1, 1)
    desk.set(strong_help_mode="auto")
    desk.say()
    desk.calls(*STUCK)
    desk.settle()
    assert len(desk.api.requests) == 1
    assert next(message for message in desk.session["messages"] if message.get("advice"))["advice"]["cost"] == 0


@pytest.mark.parametrize("mode, asked", [("ask", 0), ("auto", 1)])
def test_with_nobody_there_only_by_itself(desk, mode, asked, monkeypatch):
    monkeypatch.setattr(desk.bridge, "unattended", lambda sid: True)
    desk.set(strong_help_mode=mode)
    desk.say()
    desk.calls(*STUCK)
    desk.end()
    desk.settle()
    assert len(desk.api.requests) == asked and "offer" not in desk.help
    desk.set(strong_help_chat_limit=0.0001)
    if asked:
        desk.calls(*STUCK)
        desk.end()
        desk.settle()  # over the ceiling with nobody to ask: the run ends as it is
        assert len(desk.api.requests) == 1 and "offer" not in desk.help
    assert desk.ended == ["finished"]


# -- The other signs -------------------------------------------------------------------------------

def test_five_failed_calls_and_the_loop_guard(desk):
    desk.say()
    desk.calls(*[{**edit(f"{index}.py"), "state": "error", "result": "Error: no match"} for index in range(5)])
    assert desk.offer()["sign"] == {"sign": "errors", "count": 5}
    desk.act("no", offer=desk.offer()["id"])
    desk.calls(edit())
    question = {"id": "q", "kind": "text", "source": "loop_guard", "message": "Again and again", "options": ["a"], "timeout": 300}
    desk.bridge.receive(desk.sid, {"type": "question", "payload": question})
    assert desk.offer()["sign"] == {"sign": "loop", "name": "edit_file"}
    desk.ask()
    # The guard waits for the user; the advice is the answer to what it asks.
    assert desk.sent("inject") and desk.sent("answer") == [{"type": "answer", "id": "q", "value": desk.bridge.settings.text("turnLimit_continue")}]


def test_the_projects_check_after_its_last_fix(desk):
    desk.set(answer_check=True, answer_checks=[{"folder": desk.session["project"], "commands": ["exit 3"], "when": "always", "attempts": 0,
                                                "timeout": 60, "enabled": True, "id": "x"}])
    desk.say()
    desk.calls(edit())
    desk.end()
    offer = desk.offer()
    assert offer["sign"] == {"sign": "attempts", "check": "exit 3", "count": 0} and desk.ended == ["finished"]
    desk.set(strong_help_mode="auto")
    desk.act("no", offer=offer["id"])
    desk.say("Again")
    desk.calls(edit())
    desk.end()
    spin_until(desk.bridge.app, lambda: desk.api.requests, timeout=20)
    desk.settle()
    assert desk.ended == ["finished"] and len(desk.sent("send")) == 3  # the second run is not over: the advice went in


def test_a_goal_judged_not_met_three_times_with_nothing_changed(desk):
    desk.set(strong_help_mode="auto", goal_judge="")
    desk.say("/goal all tests pass")

    def turn(*blocks):
        desk.calls(*blocks)
        desk.end()
        spin_until(desk.bridge.app, lambda: desk.session["goal"].get("checking"), timeout=10)
        desk.bridge.goal_verdict(desk.sid, desk.session["goal"]["checking"], "not_met", "two tests fail")
        desk.settle()
    read = {"name": "read_file", "args": {"path": "a"}, "state": "done", "result": "x"}
    for blocks in ([read], [read], [edit()], [read], [read]):
        turn(*blocks)
        assert desk.api.requests == []
    turn(read)
    assert len(desk.api.requests) == 1 and "two tests fail" in desk.api.requests[0]["messages"][0]["content"]
    last = desk.session["messages"][-1]
    assert last["advice"]["sign"]["sign"] == "goal" and last["goal"] and desk.session["goal"] and not desk.session["goal"]["paused"]


def test_the_agent_asks_for_it_itself(desk):
    desk.say()
    desk.bridge.receive(desk.sid, {"type": "strong_help", "payload": {"id": "t1", "question": "Why is the lock never freed?"}})
    assert desk.offer()["sign"] == {"sign": "asked", "question": "Why is the lock never freed?"}
    answer = desk.sent("answer")[0]
    assert answer["id"] == "t1" and answer["value"]["state"] == "offered"
    desk.bridge.receive(desk.sid, {"type": "strong_help", "payload": {"id": "t2", "question": "Why?"}})
    assert desk.sent("answer")[1]["value"]["state"] == "offered"  # the card is there already
    desk.act("mute", offer=desk.offer()["id"])
    desk.bridge.receive(desk.sid, {"type": "strong_help", "payload": {"id": "t3", "question": "Why?"}})
    assert desk.sent("answer")[2]["value"]["state"] == "no"


def test_the_same_model_is_not_offered_as_its_own_help(desk):
    """The chat runs on the very model that is chosen as the stronger one."""
    desk.session["options"].update(ollama_host=desk.api.url.replace("127.0.0.1", "localhost"), model="Big-1")
    desk.say()
    desk.session["options"].update(ollama_host=desk.api.url.replace("127.0.0.1", "localhost"), model="Big-1")
    for mode in ("ask", "auto"):
        desk.set(strong_help_mode=mode)
        desk.calls(*STUCK)
        desk.settle()
        assert "offer" not in desk.help and desk.api.requests == []
    desk.bridge.receive(desk.sid, {"type": "strong_help", "payload": {"id": "t1", "question": "Why is the lock never freed?"}})
    assert desk.sent("answer")[-1]["value"]["state"] == "no"
    desk.act("prepare")  # the user's own button still works
    assert desk.offer()
    desk.act("no", offer=desk.offer()["id"])
    desk.set(strong_help_mode="ask")
    desk.session["options"]["model"] = "another"
    desk.calls(*STUCK)
    assert desk.offer()


def test_five_refusals_cost_nothing(desk):
    desk.set(strong_help_mode="auto")
    desk.say()
    desk.calls(*[{**edit(f"{index}.py"), "state": "error", "result": "The user declined this edit.\nThis is the user's decision, not an error."} for index in range(6)])
    desk.end()
    desk.settle()
    assert "offer" not in desk.help and desk.api.requests == [] and desk.ended == ["finished"]


def test_an_answer_that_was_all_thinking_is_told_in_words(desk):
    desk.set(language="ru")
    desk.api.server.script = lambda request, number: reply("", "length", usage={"prompt_tokens": 1000, "completion_tokens": 16000})
    desk.say()
    desk.calls(*STUCK)
    desk.ask()
    note = next(block for message in desk.session["messages"] for block in message.get("blocks") or [] if block.get("key") == "helpFailed")
    assert note["detail"] == "всё ушло на размышления"
    assert desk.bridge.help.book.spent(desk.sid)["chat"] == pytest.approx(0.243)  # and paid for


def test_a_long_command_and_a_long_question_are_short_on_the_card_and_whole_for_the_brief(desk):
    key = "sk-" + "Zz9" * 9
    desk.say()
    desk.bridge.receive(desk.sid, {"type": "strong_help", "payload": {"id": "t1", "question": "q " * 1995 + key + " and more" * 900}})
    offer = desk.offer()
    assert len(offer["sign"]["question"]) <= 1001 and key[:8] not in desk.act("text", offer=offer["id"])["text"]
    desk.act("no", offer=offer["id"])
    desk.bridge.help.check_failed(desk.session, {"command": "make " + "x" * 145 + f" {key}"}, 2)
    offer = desk.offer()
    assert len(offer["sign"]["check"]) <= 160 and key[:8] not in desk.act("text", offer=offer["id"])["text"]


# -- What does not leave ---------------------------------------------------------------------------

def test_secrets_stay_here_and_come_back_in_the_advice(desk):
    key = "sk-" + "Zz9" * 9
    desk.set(secret_mask="off")
    desk.api.server.script = lambda request, number: reply("Use " + request["messages"][0]["content"].split("the key ")[1].split("\n")[0])
    desk.say(f"Fix it with the key {key}")
    desk.calls(*STUCK)
    desk.ask()
    assert key not in json.dumps(desk.api.requests) and "[[SECRET_" in json.dumps(desk.api.requests)
    assert f"Use {key}" in desk.sent("inject")[0]["text"]
    # The next brief tells this advice too, as it came.
    desk.calls(*STUCK)
    desk.ask()
    assert key not in json.dumps(desk.api.requests) and len(desk.api.requests) == 2 and "did not help" in json.dumps(desk.api.requests[1])


def test_a_closed_chat_gets_no_offer_and_no_button(desk):
    class Locks:
        def closed(self, session, profile):
            return "This project is closed"

        def clean(self, session, profile, text):
            return text
    desk.bridge.help.exit.locks = Locks()
    desk.say()
    desk.calls(*STUCK)
    desk.settle()
    assert "offer" not in desk.help
    _, error = rpc(desk.bridge, "help", id=desk.sid, action="prepare")
    assert "This project is closed" in error
    assert desk.act("view")["closed"] == "This project is closed"


def test_closed_meanwhile(desk):
    """The lock was put on after the card came: the yes sends nothing."""
    desk.say()
    desk.calls(*STUCK)
    offer = desk.offer()

    class Locks:
        def closed(self, session, profile):
            return "closed now"
    desk.bridge.help.exit.locks = Locks()
    _, error = rpc(desk.bridge, "help", id=desk.sid, action="ask", offer=offer["id"])
    assert "closed now" in error and desk.api.requests == []


def test_the_users_own_secrets_their_list_and_a_programs_hosts_go_by_name(desk, monkeypatch):
    key = "sk-" + "Zz9" * 9
    desk.bridge.lock_desk.secret_desk.save({"name": "shop password", "value": "Tr0ub4dor&3xyz", "kind": "password"})
    monkeypatch.setattr(desk.bridge.program_hub, "hidden", lambda session: {"names": ["shop.test"], "nets": []})
    desk.set(secret_mask="off", secret_mask_words="Project Falcon")
    desk.api.server.script = lambda request, number: reply(
        "Open " + request["messages"][-1]["content"].split("log in at ")[1].split(",")[0] + " with [[SECRET:shop_password]]")
    desk.say(f'Project Falcon cannot log in at shop.test, password = "Tr0ub4dor&3xyz", the key {key}')
    desk.calls(*STUCK)
    shown = desk.act("text", offer=desk.offer()["id"])["text"]
    assert not [value for value in ("shop.test", "Tr0ub4dor", "Falcon", key) if value in shown]
    assert "[[SECRET:shop_password]]" in shown and "stand in for secrets" in shown
    desk.ask()
    # What was shown is what left, and the advice names the real host; a secret of the user's own keeps its name.
    assert desk.api.requests[0]["messages"][-1]["content"] == shown
    assert "Open shop.test with [[SECRET:shop_password]]" in desk.sent("inject")[0]["text"]
    # A model of the user's own is not kept from the hosts.
    monkeypatch.setattr(strong_model, "own", lambda profile: True)
    desk.calls(*STUCK)
    shown = desk.act("text", offer=desk.offer()["id"])["text"]
    assert "log in at shop.test" in shown and "Tr0ub4dor" not in shown


def test_a_closed_file_is_cut_before_the_card_shows_the_text(desk):
    # A folder of its own: the app's data beside it holds the chat, and what an open file says is not closed.
    bridge, project = desk.bridge, Path(desk.session["project"], "work")
    project.mkdir()
    desk.session["project"] = project = str(project)
    secret = "The merger with Northwind closes on the ninth of March, and nobody outside the board may hear of it."
    Path(project, "board.txt").write_text(secret + "\n" + secret[::-1] + "\n", encoding="utf-8")
    desk.set(locks_enabled=True, locks_servers={desk.api.url.split("/")[2]: "cloud"})
    bridge.lock_desk.call("locks_add", {"paths": ["board.txt"]}, project)
    desk.say("Fix the letter that says: " + secret)
    desk.calls(*STUCK)
    shown = desk.act("text", offer=desk.offer()["id"])["text"]
    assert "Northwind" not in shown and "Fix the letter that says" in shown
    desk.ask()
    assert desk.api.requests[0]["messages"][-1]["content"] == shown
    # A chat that has read closed files sends nothing to a cloud model at all, and says why.
    desk.session["locks_read"] = True
    assert desk.act("view")["closed"] == bridge.settings.text("lockedChatError")
    desk.set(locks_servers={desk.api.url.split("/")[2]: "own"})
    assert desk.act("view")["closed"] == ""


# -- Around it -------------------------------------------------------------------------------------

def test_the_users_own_button_says_that_the_summary_is_being_written(desk):
    desk.say()
    desk.act("prepare")
    assert desk.help["preparing"] is True
    desk.offer()
    assert "preparing" not in desk.help
    desk.act("prepare")
    desk.act("stop")
    desk.settle()
    assert not {"preparing", "offer"} & set(desk.help)


def test_the_ceiling_is_named_in_words(desk, monkeypatch):
    monkeypatch.setattr(desk.bridge, "unattended", lambda sid: True)
    desk.set(strong_help_mode="auto", strong_help_month_limit=0.0001, language="ru")
    desk.say()
    desk.calls(*STUCK)
    desk.settle()
    note = next(block for message in desk.session["messages"] for block in message.get("blocks") or [] if block.get("key") == "helpCeiling")
    assert note["detail"] == "на месяц"
    monkeypatch.setattr(desk.bridge, "unattended", lambda sid: False)
    desk.bridge.help.book.add("help", desk.sid, "Big", 1, 1, 1)
    desk.bridge.receive(desk.sid, {"type": "model_budget", "payload": {"id": "b", "profile": "big"}})
    assert desk.sent("answer")[-1]["value"]["question"] == "Агент хочет позвать платную модель Big. Достигнут потолок: на этот чат. Разрешить этот вызов?"


def test_an_offer_does_not_outlive_the_app(desk):
    desk.say()
    desk.calls(*STUCK)
    desk.offer()
    from sim_gui.strong_help import StrongHelp
    desk.session["help"]["asking"] = {"id": "x"}
    StrongHelp(desk.bridge)
    assert set(desk.session["help"]) == {"from"} or "offer" not in desk.help and "asking" not in desk.help


def test_the_page_hears_of_the_card_and_of_its_end(desk):
    desk.bridge.visible = desk.sid
    desk.say()
    desk.bridge.publish_dirty()
    desk.calls(*STUCK)
    desk.offer()
    desk.bridge.told.clear()
    desk.bridge.mark(desk.session, True)
    desk.bridge.publish_dirty()
    assert any((row["payload"].get("help") or {}).get("offer") for row in desk.bridge.told if row["type"].startswith("session"))


def test_the_statistics_count_the_advice_in_a_line_of_its_own(desk):
    desk.say()
    desk.calls(*STUCK)
    desk.ask()
    call = {"type": "model_spent", "payload": {"profile": "big", "run": "r", "read": 5, "written": 5, "cost": 0.1}}
    desk.bridge.receive(desk.sid, call)
    desk.set(ollama_host=desk.api.url)  # the chat's own server: its price is in the answer's already
    desk.bridge.receive(desk.sid, call)
    total = desk.bridge.chat_stats({"days": 30})["total"]
    assert total["others"] == {"calls": 2, "read": 1005, "written": 205, "cost": pytest.approx(0.106)} and total["cost"] == pytest.approx(0.106)
    assert desk.session["others_cost"] == pytest.approx(0.106) and desk.bridge.help.book.spent(desk.sid)["chat"] == pytest.approx(0.206)


# -- call_model under the same ceilings ------------------------------------------------------------

def test_the_agents_own_calls_of_paid_models_have_the_same_ceilings(desk, monkeypatch):
    def budget(**more):
        desk.bridge.receive(desk.sid, {"type": "model_budget", "payload": {"id": "b", "profile": "big", **more}})
        return desk.sent("answer")[-1]["value"]
    desk.say()
    assert budget() == {"ok": True}
    desk.bridge.receive(desk.sid, {"type": "model_spent", "payload": {"profile": "big", "run": "r", "read": 100000, "written": 10000, "cost": 0.6}})
    assert desk.bridge.help.book.spent(desk.sid)["chat"] == 0.6
    refused = budget()
    assert refused["over"] == "chat" and refused["question"] and not refused.get("ok")
    monkeypatch.setattr(desk.bridge, "unattended", lambda sid: True)
    assert "question" not in budget()  # nobody to ask
    desk.set(strong_help=False)
    assert budget() == {"ok": True}
    monkeypatch.setattr(strong_model, "own", lambda profile: True)
    desk.set(strong_help=True)
    assert budget() == {"ok": True}


def test_a_long_run_of_a_called_model_is_wound_up_at_the_ceiling(desk):
    desk.say()
    for number in range(4):
        desk.bridge.receive(desk.sid, {"type": "model_spent", "payload": {"profile": "big", "run": "r", "read": 1, "written": 1, "cost": 0.2}})
    assert desk.sent("subagent_answer_now") == [{"type": "subagent_answer_now", "id": "r"}]  # once, when it went over
    # Not priced by its server: by the list.
    desk.bridge.receive(desk.sid, {"type": "model_spent", "payload": {"profile": "big", "run": "r2", "read": 100000, "written": 0, "cost": None}})
    desk.settle()
    assert desk.bridge.help.book.spent(desk.sid)["chat"] == pytest.approx(1.1)
