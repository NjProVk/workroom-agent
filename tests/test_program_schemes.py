"""Schemes under a security program: a block gets the program or a part of it and never more, what the
user allowed holds for the whole run and not for the next target, the pace is one for every block and
every round, a target in trouble stops the scheme and is asked about once, and a loop ends for a reason
that is told."""
from __future__ import annotations

import asyncio
import json
import subprocess
import time

from PySide6.QtCore import QCoreApplication
import pytest

from sim_gui.engine.program_gate import ProgramGate
from sim_gui.schemes import clean_scheme
from sim_gui.services.program_desk import Refused
from sim_gui.services.programs import RuleProblem, clean_part
from test_program_desk import place  # noqa: F401 (fixture)
from test_program_gate import Worker, call, chat, decision, mcp_tools  # noqa: F401 (fixtures)
from test_program_hub import app, program, say, started  # noqa: F401 (fixture)
from test_proxies import servers  # noqa: F401 (fixture)
from test_qt_bridge import spin_until

KALI, WEB = {"id": "m-0a1b2c3d", "name": "kali-vps"}, {"id": "m-ffffffff", "name": "web1"}


def seat(place_, chat, run="run-1", block="Check", number=1, **part):
    """A chat of a scheme's block, as program_hub.py seats it."""
    work = {"run": run, "scheme": "Shop audit", "block": block, "round": number} if run else {}
    return place_.desk.seat(chat, place_.row["id"], title=f"{block} · Shop audit", part=clean_part(part) if part else None, work=lambda: work)


def ask(here, who, action, **body):
    return asyncio.run(here.desk.api(who, action, body))


def gate(here, who, *addresses, call="call-1", **more):
    return ask(here, who, "gate", **{"tool": "fetch", "call": call, "use": "mcp", "addresses": [{"text": text} for text in addresses], **more})


def rows(here):
    return here.desk.journal(here.row["id"]).view()["rows"][::-1]


# A block's part of the program ----------------------------------------------------------------------------
def test_a_block_reaches_its_part_of_the_targets_and_no_more(place):  # noqa: F811
    here = place()
    api = seat(here, "chat-2", targets=["api.example.com"])
    assert gate(here, api, "https://api.example.com/orders")["allow"] and gate(here, api, "https://pypi.org/simple")["allow"]
    refused = gate(here, api, "https://www.example.com/")
    assert refused["allow"] is False and "not of this block's part" in refused["reason"] and "api.example.com" in refused["reason"]
    # The same word from all three: the gate, the network server, the relay.
    told = ask(here, api, "check", method="GET", url="https://www.example.com/")
    assert told["allow"] is False and "not of this block's part" in told["reason"]
    with pytest.raises(Refused, match="not of this block's part"):
        asyncio.run(here.desk.admit(api, "console", "www.example.com:443"))
    assert {(row["target"], row["result"], row["note"]) for row in rows(here)} == {
        ("https://www.example.com", "refused", "part"), ("www.example.com:443", "refused", "part")}
    # Any other chat of the program has all of it.
    assert here.gate("https://www.example.com/")["allow"]


def test_a_part_never_makes_the_program_wider(place):  # noqa: F811
    here = place()
    greedy = seat(here, "chat-2", targets=["evil.test", "*.evil.test", "admin.example.com", "example.com"])
    assert "outside the program" in gate(here, greedy, "https://evil.test/")["reason"]
    assert "excluded" in gate(here, greedy, "https://admin.example.com/")["reason"]
    assert gate(here, greedy, "https://example.com/")["allow"]


def test_a_block_without_targets_only_reads_the_helpers(place):  # noqa: F811
    here = place()
    writer = seat(here, "chat-2", targets=[])
    assert gate(here, writer, "https://pypi.org/simple")["allow"]
    refused = gate(here, writer, "https://www.example.com/")
    assert refused["allow"] is False and "this block has none" in refused["reason"]


def test_a_part_may_name_a_page_or_a_port_inside_a_target(place):  # noqa: F811
    here = place()
    page = seat(here, "chat-2", targets=["https://www.example.com/shop/*"])
    assert gate(here, page, "https://www.example.com/shop/cart")["allow"]
    assert "not of this block's part" in gate(here, page, "https://www.example.com/login")["reason"]


def test_a_block_works_from_its_machines_only(place):  # noqa: F811
    here = place(machines=[KALI, WEB])
    kali = seat(here, "chat-2", machines=["kali-vps"])
    assert gate(here, kali, machines=["kali-vps"])["allow"]
    refused = gate(here, kali, machines=["web1"])
    assert refused["allow"] is False and '"web1" is not one of the machines' in refused["reason"] and "kali-vps" in refused["reason"]
    assert gate(here, seat(here, "chat-3"), machines=["web1"])["allow"]
    # One the program does not have is no more there for a block that asks for it.
    other = seat(here, "chat-4", machines=["nas"])
    assert gate(here, other, machines=["nas"])["allow"] is False


def test_targets_are_left_to_the_other_machines_where_this_computer_is_not_ticked(place):  # noqa: F811
    here = place(machines=[KALI], here=False)
    for told in (here.gate("https://www.example.com/"), here.call("check", method="GET", url="https://www.example.com/")):
        assert told["allow"] is False and "not from this computer" in told["reason"] and "kali-vps" in told["reason"]
    with pytest.raises(Refused, match="not from this computer"):
        asyncio.run(here.desk.admit(here.seat, "browser", "www.example.com:443"))
    assert here.gate("https://pypi.org/simple")["allow"]  # what may only be read is read from here
    assert here.gate("https://www.example.com/", machines=["kali-vps"], around=["curl"])["allow"]
    # The same for one block of a program that may be worked from here.
    here.programs.save({**here.programs.get(here.row["id"]), "here": True})
    assert here.gate("https://www.example.com/")["allow"]
    assert "not from this computer" in gate(here, seat(here, "chat-2", here=False), "https://www.example.com/")["reason"]
    # With no other machine named, nothing could be reached at all.
    with pytest.raises(ValueError, match="programNowhere"):
        here.programs.save({**here.programs.get(here.row["id"]), "here": False, "machines": []})


def test_the_rules_a_block_reads_are_its_own_part(place):  # noqa: F811
    here = place(machines=[KALI, WEB])
    seat(here, "chat-2", targets=["api.example.com"], machines=["kali-vps"])
    told = here.desk.rules("chat-2")
    assert "api.example.com" in told and "*.example.com" not in told.split("Excluded")[0] and "part of the program" in told
    assert "kali-vps" in told and "web1" not in told
    assert "not of this block's part" in here.desk.rules("chat-2", "www.example.com")
    assert "*.example.com" in here.desk.rules("chat-1") and "part of the program" not in here.desk.rules("chat-1")


@pytest.mark.parametrize("part, kept", [
    (None, None), ({}, None), ({"targets": None, "machines": None, "here": True}, None),
    ({"targets": ["  API.example.com ", "api.example.com", ""]}, {"targets": ["API.example.com"], "machines": None, "here": True}),
    ({"targets": [], "here": False}, {"targets": [], "machines": None, "here": False}),
    ({"machines": ["kali-vps", KALI]}, {"targets": None, "machines": [{"id": "", "name": "kali-vps"}], "here": True}),
])
def test_a_part_is_kept_tidy(part, kept):
    assert clean_part(part) == kept


def test_a_part_that_makes_no_sense_is_refused():
    with pytest.raises(RuleProblem) as caught:
        clean_part({"targets": ["api.example.com", "not an address at all"]})
    assert (caught.value.line, caught.value.text) == (1, "not an address at all")
    with pytest.raises(ValueError, match="programBadMachine"):
        clean_part({"machines": ["label:web"]})


# What the user allowed ---------------------------------------------------------------------------------------
def scan(here, who, *targets, call="call-1", line="nmap", machine=None, **more):
    """A command past the relay, to these targets."""
    return gate(here, who, *targets, call=call, tool="machine_run" if machine else "run_command", use="console", around=["nmap"], line=line,
                machines=[machine] if machine else None, **more)


def test_what_was_allowed_in_a_run_is_not_asked_about_again_in_it(place):  # noqa: F811
    here = place(machines=[KALI, WEB])
    first, second = seat(here, "chat-2", block="Check"), seat(here, "chat-3", block="Repeat", number=2)
    assert scan(here, first, "www.example.com", line="nmap -sV www.example.com", machine="kali-vps")["granted"] is False
    ask(here, first, "asked", tool="machine_run", target="www.example.com", note="nmap", yes=True, how="once", call="call-1", machine="kali-vps")
    # The same command, another block and another round: allowed already.
    assert scan(here, second, "www.example.com", line="nmap -sV www.example.com", machine="kali-vps")["granted"] is True
    # Other options, another target, another machine, another run: each is a new question.
    assert scan(here, second, "www.example.com", line="nmap -A www.example.com", machine="kali-vps")["granted"] is False
    assert scan(here, second, "api.example.com", line="nmap -sV api.example.com", machine="kali-vps")["granted"] is False
    assert scan(here, second, "www.example.com", line="nmap -sV www.example.com", machine="web1")["granted"] is False
    assert scan(here, seat(here, "chat-4", run="run-2"), "www.example.com", line="nmap -sV www.example.com", machine="kali-vps")["granted"] is False


def test_allowed_until_the_run_ends_covers_other_options_but_no_other_target(place):  # noqa: F811
    here = place()
    first, second = seat(here, "chat-2"), seat(here, "chat-3")
    scan(here, first, "www.example.com", line="nmap -sV www.example.com")
    ask(here, first, "asked", tool="run_command", target="www.example.com", note="nmap", yes=True, how="session", call="call-1")
    assert scan(here, second, "www.example.com", line="nmap -A www.example.com")["granted"] is True
    assert scan(here, second, "www.example.com", "api.example.com", line="nmap -A")["granted"] is False
    here.desk.forget("run-1")
    assert scan(here, second, "www.example.com", line="nmap -A www.example.com")["granted"] is False


def test_in_a_plain_chat_once_is_once(place):  # noqa: F811
    here = place()
    line = "nmap www.example.com"
    assert scan(here, here.seat, "www.example.com", line=line)["granted"] is False
    ask(here, here.seat, "asked", tool="run_command", target="www.example.com", note="nmap", yes=True, how="once", call="call-1")
    assert scan(here, here.seat, "www.example.com", line=line)["granted"] is False
    ask(here, here.seat, "asked", tool="run_command", target="www.example.com", note="nmap", yes=True, how="session", call="call-1")
    assert scan(here, here.seat, "www.example.com", line=line)["granted"] is True


def test_what_could_not_be_read_is_asked_about_each_time(place):  # noqa: F811
    here = place()
    who = seat(here, "chat-2")
    scan(here, who, line="./scan.sh", blind=True)
    ask(here, who, "asked", tool="run_command", target="?", note="nmap", yes=True, how="session", call="call-1")
    assert scan(here, who, line="./scan.sh", blind=True)["granted"] is False


def test_a_card_open_elsewhere_learns_that_it_was_answered(place):  # noqa: F811
    here = place()
    first, second = seat(here, "chat-2"), seat(here, "chat-3")
    for who in (first, second):
        scan(here, who, "www.example.com", line="nmap www.example.com")
    assert ask(here, second, "granted", call="call-1") == {"granted": False}
    ask(here, first, "asked", tool="run_command", target="www.example.com", note="nmap", yes=True, how="session", call="call-1")
    assert ask(here, second, "granted", call="call-1") == {"granted": True}
    assert ask(here, second, "granted", call="gone") == {"granted": False}


def test_the_journal_tells_a_question_from_a_yes_given_before(place):  # noqa: F811
    here = place()
    who = seat(here, "chat-2", number=2)
    scan(here, who, "www.example.com")
    ask(here, who, "asked", tool="run_command", target="www.example.com", note="nmap", yes=True, how="once", call="call-1")
    scan(here, who, "www.example.com", call="call-2")
    ask(here, who, "asked", tool="run_command", target="www.example.com", note="nmap", yes=True, how="earlier", call="call-2")
    assert [(row["who"], row["scheme"], row["round"], row["run"], row["result"]) for row in rows(here)] == [
        ("scheme: Check", "Shop audit", 2, "run-1", "the user allowed it"), ("scheme: Check", "Shop audit", 2, "run-1", "allowed earlier")]


# The pace, and a target in trouble --------------------------------------------------------------------------------
def test_every_block_and_every_chat_share_one_pace(place):  # noqa: F811
    here = place(rate=20, burst=1, parallel=10)
    seats = [seat(here, f"chat-{number}", block=f"Block {number}") for number in range(3)]

    async def reach(who):
        for _ in range(3):
            told = await here.desk.api(who, "check", {"method": "GET", "url": "https://www.example.com/"})
            assert told["allow"]
            await here.desk.api(who, "done", {"id": told["id"], "status": 200})

    async def work():
        began = time.monotonic()
        await asyncio.gather(*map(reach, seats))
        return time.monotonic() - began
    assert asyncio.run(work()) >= 8 / 20 * 0.95  # nine requests; three to a block would be over in 0.1 s


def trouble(here, host="www.example.com"):
    async def work():
        kept = here.desk.pace(here.programs.get(here.row["id"])).place(host)
        kept.asks, kept.errors = True, 6
    asyncio.run(work())


def test_a_target_in_trouble_is_asked_about_once(place):  # noqa: F811
    here = place()
    trouble(here)
    first, second = seat(here, "chat-2"), seat(here, "chat-3")
    assert gate(here, first, "https://www.example.com/")["asks"] == [{"host": "www.example.com", "errors": 6}]
    waiting = gate(here, second, "https://www.example.com/")
    assert waiting["allow"] is False and "the user is being asked" in waiting["reason"]
    assert gate(here, second, "https://api.example.com/")["allow"]  # any other target goes on
    ask(here, first, "asked", tool="fetch", target="www.example.com", note="errors", yes=True, call="call-1")
    ask(here, first, "resume", host="www.example.com")
    assert "asks" not in gate(here, second, "https://www.example.com/")
    # A question whose turn was stopped stands in nobody's way.
    trouble(here)
    assert gate(here, first, "https://www.example.com/")["asks"]
    ask(here, first, "ended", call="call-1", ran=False)
    assert gate(here, second, "https://www.example.com/")["asks"]


def test_a_no_about_a_target_holds_for_the_run(place):  # noqa: F811
    here = place()
    trouble(here)
    first, second = seat(here, "chat-2"), seat(here, "chat-3")
    gate(here, first, "https://www.example.com/")
    ask(here, first, "asked", tool="fetch", target="www.example.com", note="errors", yes=False, call="call-1")
    ask(here, first, "ended", call="call-1", ran=False)
    refused = gate(here, second, "https://www.example.com/")
    assert refused["allow"] is False and "said not to go on" in refused["reason"]
    # In a plain chat the next call asks again.
    assert gate(here, here.seat, "https://www.example.com/")["asks"]


def test_a_pause_of_a_target_is_the_schemes_to_wait_out(place):  # noqa: F811
    here = place()
    assert here.desk.paused(here.row["id"]) is None

    async def work():
        pace = here.desk.pace(here.programs.get(here.row["id"]))
        for _ in range(5):
            pace.answered("www.example.com", 503)
        return here.desk.paused(here.row["id"])
    told = asyncio.run(work())
    assert told["host"] == "www.example.com" and 55 <= told["seconds"] <= 60
    trouble(here)  # after the pause only the user's word helps, and the next call asks for it
    assert here.desk.paused(here.row["id"]) is None


# The gate of a block's chat ------------------------------------------------------------------------------------------
class Block:
    """One more chat of the same run: its seat, its gate, and the user who answers its cards."""

    def __init__(self, here, name, number=1, answer="y", run="run-1", **part):
        work = {"run": run, "scheme": "Shop audit", "block": name, "round": number}
        self.desk, self.row, self.worker = here.desk, here.row, Worker(here.worker.project, answer)
        self.seat = here.desk.seat(f"chat-{name}", here.row["id"], title=f"{name} · Shop audit", part=clean_part(part) if part else None, work=lambda: work)
        ports = here.relay.guard(here.desk, self.seat)
        self.gate = ProgramGate(self.worker, {"url": f"http://127.0.0.1:{ports['network']}/workroom/program/", "token": self.seat.token})


def test_one_yes_is_enough_for_a_command_in_all_blocks_and_rounds(chat):  # noqa: F811
    here = chat(machines=[KALI])
    first, again = Block(here, "Check"), Block(here, "Repeat", number=2)
    scan = {"command": "nmap -sV www.target.test", "on": ["kali-vps"]}
    assert decision(first, "machine_run", scan)["behavior"] == "allow"
    _kind, card = first.worker.asked[0]
    assert "Scheme: Shop audit: Check\n" in card and "not asked about again" in card
    # The next round, another block: no card, and the journal says why.
    assert decision(again, "machine_run", {**scan, "wait": 20})["behavior"] == "allow" and again.worker.asked == []
    assert [(row["who"], row["round"], row["result"]) for row in rows(here)[-2:]] == [
        ("scheme: Check", 1, "the user allowed it"), ("scheme: Repeat", 2, "allowed earlier")]
    # Another target asks again, and so does the same command with other options.
    decision(again, "machine_run", {**scan, "command": "nmap -sV api.target.test"})
    decision(again, "machine_run", {**scan, "command": "nmap -A www.target.test"})
    assert len(again.worker.asked) == 2 and "Scheme: Shop audit: Repeat, round 2\n" in again.worker.asked[0][1]


def test_until_the_run_ends_covers_other_options_too(chat):  # noqa: F811
    here = chat()
    first, second = Block(here, "Check", answer="a"), Block(here, "Repeat")
    decision(first, "run_command", {"cmd_command": "nmap www.target.test"})
    assert decision(second, "run_command", {"cmd_command": "nmap -p 443 www.target.test"})["behavior"] == "allow" and second.worker.asked == []
    # Another chat of the same program was asked nothing and is asked now.
    decision(here, "run_command", {"cmd_command": "nmap www.target.test"})
    assert len(here.worker.asked) == 1 and "Scheme:" not in here.worker.asked[0][1]


def test_a_card_closes_when_the_same_was_allowed_on_another(chat):  # noqa: F811
    here = chat()
    first, second = Block(here, "Check", answer="a"), Block(here, "Repeat")

    def waits(kind, message, default=None, check=None, extra=None):
        second.worker.asked.append((kind, message))
        assert not check()
        decision(first, "run_command", {"cmd_command": "nmap www.target.test"})
        end = time.monotonic() + 5
        while time.monotonic() < end:
            if check():
                return True
            time.sleep(0.05)
        return "n"
    second.worker.question = waits
    assert decision(second, "run_command", {"cmd_command": "nmap www.target.test"})["behavior"] == "allow"
    assert len(first.worker.asked) == len(second.worker.asked) == 1
    assert [row["result"] for row in rows(here)[-2:]] == ["the user allowed it", "allowed earlier"]


def test_a_command_nobody_can_read_asks_in_every_round(chat):  # noqa: F811
    here = chat(machines=[KALI])
    block = Block(here, "Check", answer="a")
    for _ in range(2):
        decision(block, "machine_run", {"command": "ssh other 'sh scan.sh'", "on": ["kali-vps"]})
    assert len(block.worker.asked) == 2 and "not asked about again" not in block.worker.asked[0][1]


def test_only_one_block_asks_about_a_target_in_trouble(chat):  # noqa: F811
    here = chat()
    first, second = Block(here, "Check", answer="n"), Block(here, "Repeat")

    async def in_trouble():
        kept = here.desk.pace(here.programs.get(here.row["id"])).place("www.target.test")
        kept.asks, kept.errors = True, 6
    here.relay._call(in_trouble())
    page = {"url": "https://www.target.test/"}
    refused, _result = call(first, "fetch", page)
    assert "declined to go on" in refused and len(first.worker.asked) == 1
    refused, _result = call(second, "fetch", page)  # the no holds for the whole run
    assert "said not to go on" in refused and second.worker.asked == []


# Schemes in the app ------------------------------------------------------------------------------------------------------
def turn(bridge, chat, output="done", **handoff):
    """A block's turn, answered at once."""
    bridge.receive(chat, {"type": "content", "payload": "Work.\n<handoff>" + json.dumps({"confident": True, "output": output, **handoff}) + "</handoff>"})
    bridge.receive(chat, {"type": "turn_finished"})


API, FROM_KALI = {"targets": ["api.shop.test"]}, {"targets": ["api.shop.test"], "machines": ["kali-vps"], "here": False}


def audit(bridge, **extra):
    """A scheme with a loop in the program's folder, at work: its run."""
    program(bridge, targets=["shop.test", "*.shop.test"], machines=[KALI])
    saved = bridge.schemes.save({"name": "Shop audit", "project": str(bridge.shop), "blocks": [
        {"id": "look", "name": "Look", "start": True}, {"id": "check", "name": "Check", "program": API}, {"id": "repeat", "name": "Repeat", "program": FROM_KALI},
        {"id": "report", "name": "Report", "program": {"targets": []}}],
        "links": [{"from": "look", "to": "check", "kind": "always"}, {"from": "check", "to": "repeat", "kind": "always"},
                  {"from": "repeat", "to": "report", "kind": "confident"}, {"from": "repeat", "to": "check", "kind": "unsure", "context": "fresh"}], **extra})
    if bridge.schemes.start(saved["id"], "Look at the shop").get("waiting"):  # the copy of the project is made aside
        spin_until(QCoreApplication.instance(), lambda: bridge.schemes.runs)
    return next(iter(bridge.schemes.runs.values()))


def test_a_block_keeps_its_part_of_the_program_in_the_scheme(app):  # noqa: F811
    scheme = audit(app)["scheme"]
    assert {block["name"]: block["program"] for block in scheme["blocks"]} == {
        "Look": None, "Check": {**API, "machines": None, "here": True}, "Repeat": {**FROM_KALI, "machines": [{"id": "", "name": "kali-vps"}]},
        "Report": {"targets": [], "machines": None, "here": True}}
    for part, said in (({"targets": ["not an address"]}, 'Block Look: "not an address"'), ({"machines": ["all"]}, "Block Look: .*machine")):
        with pytest.raises(ValueError, match=said):
            app.schemes.save({"name": "Wrong", "blocks": [{"id": "look", "name": "Look", "program": part}]})


def test_every_chat_of_a_block_is_held_to_its_part_in_every_round(app):  # noqa: F811
    run, desk = audit(app), app.program_hub.desk
    look = run["chats"]["look"]
    assert desk.seats[look].part is None and desk.seats[look].work() == {"run": run["id"], "scheme": "Shop audit", "block": "Look", "round": 1}
    turn(app, look)
    check = run["chats"]["check"]
    assert desk.seats[check].part["targets"] == ["api.shop.test"] and desk.seats[check].work()["block"] == "Check"
    turn(app, check)
    repeat = run["chats"]["repeat"]
    assert desk.seats[repeat].part["machines"] == [{"id": "", "name": "kali-vps"}] and desk.seats[repeat].part["here"] is False
    turn(app, repeat, confident=False)  # another round, in a new conversation
    again = run["chats"]["check"]
    assert again != check and desk.seats[again].part == desk.seats[check].part and desk.seats[again].work()["round"] == 2
    # A session the block's agent opens in another folder, and a copy of the block's chat, have no more than the block.
    child, _engine = started(app, app.other, parent_id=again)
    assert desk.seats[child["id"]].part == desk.seats[again].part and desk.seats[child["id"]].program == desk.seats[again].program
    copied = app.fork_session({"id": check, "message_id": app.sessions[check]["messages"][-1]["id"]})["session"]
    say(app, copied)
    assert desk.seats[copied["id"]].part["targets"] == ["api.shop.test"]
    # The run is over: the chats are still theirs, but what was allowed in it is forgotten.
    desk.group(desk.seats[again], {"id": "p"})
    app.schemes.stop(run["id"])
    assert run["id"] not in {key[1] for key in desk.groups} and desk.seats[again].work() == {}
    app.sessions[again]["status"] = "idle"
    say(app, app.sessions[again])
    assert desk.seats[again].part["targets"] == ["api.shop.test"]


def test_the_helpers_of_a_team_have_no_more_than_their_block(app):  # noqa: F811
    program(app, targets=["*.shop.test"])
    helpers = [{"id": kind, "name": kind.title(), "kind": kind} for kind in ("subsession", "session")]
    saved = app.schemes.save({"name": "Team", "mode": "team", "project": str(app.shop), "blocks": [
        {"id": "lead", "name": "Lead", "start": True}, {"id": "check", "name": "Check", "program": API, "helpers": helpers}],
        "links": [{"from": "lead", "to": "check"}]})
    run, desk = app.schemes.runs[app.schemes.start(saved["id"], "Look")["run"]], app.program_hub.desk
    lead = run["team"]["blocks"]["lead"]["chat"]
    app.receive(lead, {"type": "team_ask", "payload": {"id": "q1", "block": "Check", "message": "Look at the API"}})
    check = run["team"]["blocks"]["check"]["chat"]
    for kind in ("subsession", "session"):
        app.receive(check, {"type": "team_helper", "payload": {"id": kind, "helper": kind, "task": "One page"}})
    chats = [row["chat"] for row in run["team"]["helpers"].values()]
    assert len(chats) == 2 and all(desk.seats[chat].part["targets"] == ["api.shop.test"] for chat in (check, *chats))
    assert [desk.seats[chat].work()["block"] for chat in (lead, check, *chats)] == ["Lead", "Check", "Subsession #1 · Check", "Session #1 · Check"]
    assert {desk.seats[chat].work()["run"] for chat in (lead, check, *chats)} == {run["id"]} and desk.seats[lead].part is None
    # Written to a second time, a block is in its second round.
    turn(app, check)
    app.receive(lead, {"type": "team_ask", "payload": {"id": "q2", "block": "Check", "message": "Once more"}})
    assert desk.seats[check].work()["round"] == 2


def test_a_run_on_a_branch_of_its_own_stays_under_the_program(app):  # noqa: F811
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.org"], ["config", "user.name", "T"], ["commit", "-q", "--allow-empty", "-m", "first"]):
        subprocess.run(["git", *args], cwd=app.shop, check=True)
    run = audit(app, worktree=True)
    assert run["project"] != str(app.shop) and app.program_hub.desk.seats[run["chats"]["look"]].program


def resting(bridge, host="api.shop.test", pause=0.5):
    """The target answers with errors until it is left alone for a while."""
    row = bridge.program_hub.programs.rows[0]
    pace = bridge.program_hub.desk.pace(row)
    pace.pause = pause
    for _ in range(5):
        pace.answered(host, 503)


def test_the_whole_scheme_waits_while_a_target_is_left_alone(app):  # noqa: F811
    run = audit(app)
    resting(app)
    turn(app, run["chats"]["look"])
    view = app.schemes.run_view(run)
    assert "check" not in run["chats"] and view["hold"]["host"] == "api.shop.test" and (view["status"], view["current_block"]) == ("running", "Check")
    turn(app, run["chats"]["look"])  # the user wrote in the chat of the block before: no second start
    spin_until(QCoreApplication.instance(), lambda: "check" in run["chats"], 10)
    assert app.schemes.run_view(run)["hold"] is None and [step["name"] for step in run["steps"]] == ["Look", "Check"]
    # A block that has no targets has nothing to wait for; stopped while it waits, a run starts nothing more.
    turn(app, run["chats"]["check"])
    resting(app, pause=60)
    turn(app, run["chats"]["repeat"])
    assert "report" in run["chats"] and app.schemes.run_view(run)["hold"] is None


def test_a_run_stopped_in_a_pause_starts_nothing_more(app):  # noqa: F811
    run = audit(app)
    resting(app, pause=0.3)
    turn(app, run["chats"]["look"])
    app.schemes.stop(run["id"])
    end = time.monotonic() + 1.6
    spin_until(QCoreApplication.instance(), lambda: time.monotonic() > end, 5)
    assert "check" not in run["chats"] and run["status"] == "stopped"


def test_a_message_of_a_team_waits_for_the_target_too(app):  # noqa: F811
    program(app, targets=["*.shop.test"])
    saved = app.schemes.save({"name": "Team", "mode": "team", "project": str(app.shop), "blocks": [
        {"id": "lead", "name": "Lead", "start": True}, {"id": "check", "name": "Check"}], "links": [{"from": "lead", "to": "check"}]})
    run = app.schemes.runs[app.schemes.start(saved["id"], "Look")["run"]]
    resting(app)
    app.receive(run["team"]["blocks"]["lead"]["chat"], {"type": "team_ask", "payload": {"id": "q1", "block": "Check", "message": "Look at the API"}})
    assert run["team"]["blocks"]["check"]["chat"] == "" and app.schemes.run_view(run)["hold"]["host"] == "api.shop.test"
    spin_until(QCoreApplication.instance(), lambda: run["team"]["blocks"]["check"]["chat"], 10)
    assert app.schemes.run_view(run)["hold"] is None


def test_a_card_of_the_program_waits_for_the_user_however_long(app, monkeypatch):  # noqa: F811
    """Nobody watches the run: any other approval is denied after a while, this one waits and says so."""
    told = []
    monkeypatch.setattr(app.channels, "attention", lambda session, kind, question, detail: told.append((session["id"], kind, question["kind"])))
    app.settings.values["unattended_approval_timeout"] = 60
    run = audit(app, unattended=True)
    chat = run["chats"]["look"]
    app.receive(chat, {"type": "question", "payload": {"id": "q1", "kind": "program", "message": "This goes past the checks"}})
    assert "deadline" not in app.sessions[chat]["question"] and told == [(chat, "approval", "program")]
    assert app.schemes.run_view(run)["waits"] == {"block": "Look", "chat": chat, "kind": "program", "what": "This goes past the checks"}
    app.receive(chat, {"type": "question_resolved", "payload": {"id": "q1"}})
    app.receive(chat, {"type": "question", "payload": {"id": "q2", "kind": "tool_confirm", "message": "Run it?"}})
    assert app.sessions[chat]["question"]["deadline"]


# Rounds, and the end of a loop ------------------------------------------------------------------------------------------------
def rounds(bridge, run, count, block="repeat", before=("check",)):
    """So many rounds of the loop, each ending unsure."""
    for _ in range(count):
        for name in before:
            turn(bridge, run["chats"][name])
        turn(bridge, run["chats"][block], confident=False)


def test_a_loop_ends_at_its_last_round_and_the_work_goes_on(app):  # noqa: F811
    run = audit(app, loop={"rounds": 2})
    turn(app, run["chats"]["look"])
    rounds(app, run, 1)
    going = lambda: {key: app.schemes.run_view(run)["loop"][key] for key in ("round", "rounds", "why")}  # noqa: E731
    assert going() == {"round": 2, "rounds": 2, "why": ""} and "report" not in run["chats"]
    rounds(app, run, 1)  # unsure again, and there is no third round: the report gets what there is
    sent = app.processes[run["chats"]["report"]].sent()
    assert "The loop before you ended after round 2: all 2 rounds are used" in sent and '<input from="Repeat">' in sent
    assert [step["name"] for step in run["steps"]] == ["Look", "Check", "Repeat", "Check", "Repeat", "Report"]
    turn(app, run["chats"]["report"], "The report")
    assert (run["status"], run["result"]) == ("done", "The report") and "all 2 rounds are used" in run["reason"]
    assert going() == {"round": 2, "rounds": 2, "why": "rounds"}


def looped(bridge, blocks, links, **extra):
    program(bridge)
    saved = bridge.schemes.save({"name": "Loop", "project": str(bridge.shop), "blocks": blocks, "links": links, **extra})
    return bridge.schemes.runs[bridge.schemes.start(saved["id"], "Go")["run"]]


A, B, C = ({"id": letter, "name": letter.upper(), "start": letter == "a"} for letter in "abc")


def test_a_loop_with_no_way_on_ends_the_run_with_the_reason(app):  # noqa: F811
    run = looped(app, [A, B], [{"from": "a", "to": "b", "kind": "always"}, {"from": "b", "to": "a", "kind": "unsure"}], loop={"rounds": 3})
    rounds(app, run, 3, "b", ("a",))
    assert (run["status"], len(run["steps"])) == ("failed", 6) and "all 3 rounds are used" in run["reason"]


def test_the_main_block_sends_work_back_only_while_there_are_rounds(app):  # noqa: F811
    run = looped(app, [A, {**B, "main": True}], [{"from": "a", "to": "b", "kind": "always"}], loop={"rounds": 2})
    for _ in range(2):
        turn(app, run["chats"]["a"])
        turn(app, run["chats"]["b"], done=False, back_to="A", feedback="Once more")
    assert run["status"] == "failed" and "all 2 rounds are used" in run["reason"] and len(run["steps"]) == 4


def test_a_round_is_one_pass_however_many_blocks_it_has(app):  # noqa: F811
    links = [{"from": "a", "to": "b", "kind": "always"}, {"from": "b", "to": "c", "kind": "always"}, {"from": "c", "to": "a", "kind": "unsure"}]
    run = looped(app, [A, B, C], links, loop={"rounds": 12}, max_steps=60)
    rounds(app, run, 11, "c", ("a", "b"))  # more passes than the plain limit on one block's turns
    assert app.schemes.run_view(run)["loop"]["round"] == 12 and run["status"] == "running"


def progress(bridge, monkeypatch, **told):
    monkeypatch.setattr(bridge.program_hub, "progress", lambda session, run: {"found": 0, "repeated": 0, "news": {}, **told}, raising=False)


def test_a_loop_ends_when_every_finding_was_reproduced(app, monkeypatch):  # noqa: F811
    run = audit(app, loop={"repeated": True})
    progress(app, monkeypatch, found=2, repeated=1, news={1: 2})
    turn(app, run["chats"]["look"])
    rounds(app, run, 1)
    assert "report" not in run["chats"]
    progress(app, monkeypatch, found=2, repeated=2, news={1: 2, 2: 1})
    rounds(app, run, 1)
    assert "report" in run["chats"] and run["loop_end"]["why"] == "repeated"


def test_a_loop_ends_after_rounds_that_brought_nothing_new(app, monkeypatch):  # noqa: F811
    run = audit(app, loop={"quiet": 2})
    progress(app, monkeypatch, found=1, news={1: 1})
    turn(app, run["chats"]["look"])
    rounds(app, run, 2)
    assert "report" not in run["chats"]
    rounds(app, run, 1)
    assert "report" in run["chats"] and (run["loop_end"]["why"], run["loop_end"]["round"]) == ("quiet", 3)
    assert "2 rounds in a row brought nothing new" in app.processes[run["chats"]["report"]].sent()


def test_a_scheme_that_says_nothing_of_findings_goes_round_as_before(app, monkeypatch):  # noqa: F811
    run = audit(app)
    progress(app, monkeypatch, found=1, repeated=1)
    turn(app, run["chats"]["look"])
    rounds(app, run, 4)
    assert "report" not in run["chats"] and app.schemes.run_view(run)["loop"]["round"] == 5


def test_time_and_money_end_a_loop_and_waiting_for_the_user_is_no_time(app):  # noqa: F811
    run = audit(app, loop={"minutes": 30})
    turn(app, run["chats"]["look"])
    chat, run["started"] = run["chats"]["check"], run["started"] - 3600
    app.receive(chat, {"type": "question", "payload": {"id": "q", "kind": "program", "message": "?"}})
    run["idle"]["since"] -= 3500  # the card stood open most of that time
    app.receive(chat, {"type": "question_resolved", "payload": {"id": "q"}})
    rounds(app, run, 1)
    assert "report" not in run["chats"]
    run["started"] -= 1800
    rounds(app, run, 1)
    assert run["loop_end"]["why"] == "minutes" and "report" in run["chats"]


def test_what_every_round_cost_counts(app):  # noqa: F811
    run = audit(app, loop={"cost": 1.5})
    turn(app, run["chats"]["look"])
    for _ in range(2):  # the check starts a new conversation each round: the one before cost money too
        app.sessions[run["chats"]["check"]]["messages"].append({"id": "x", "role": "assistant", "blocks": [], "complete": True, "usage": {"cost": 0.8}})
        rounds(app, run, 1)
    assert run["loop_end"]["why"] == "cost" and "report" in run["chats"]


@pytest.mark.parametrize("given, kept", [
    (None, {"rounds": 0, "repeated": False, "quiet": 0, "minutes": 0, "cost": 0.0}),
    ({"rounds": "7", "repeated": 1, "quiet": 0, "minutes": 1e9, "cost": "2.505"}, {"rounds": 7, "repeated": True, "quiet": 0, "minutes": 10080, "cost": 2.5}),
    ({"rounds": -3, "quiet": 99, "minutes": "x", "cost": None}, {"rounds": 0, "repeated": False, "quiet": 20, "minutes": 0, "cost": 0.0}),
])
def test_the_loops_settings_are_kept_within_reason(given, kept):
    assert clean_scheme({"name": "One", "blocks": [{"name": "Solo"}], "loop": given})["loop"] == kept


# One finding over all rounds ---------------------------------------------------------------------------------------------------
ORDER = {"title": "Somebody else's order opens by its number", "target": "https://api.shop.test", "place": "GET /orders/10481", "kind": "CWE-639", "steps": "Log in, ask."}


def tool(bridge, chat, name, **payload):
    """A tool of the agent's that asks the app: what it is told."""
    bridge.receive(chat, {"type": name, "payload": {"id": "t1", **payload}})
    value = [row for row in bridge.processes[chat].written if row.get("id") == "t1"][-1]["value"]
    return value.get("text") or "Error: " + value["error"]


def test_a_finding_of_two_rounds_is_one_and_ends_the_loop(app):  # noqa: F811
    run = audit(app, loop={"repeated": True, "quiet": 2})
    turn(app, run["chats"]["look"])
    check = run["chats"]["check"]
    assert "Saved as F1" in tool(app, check, "finding_save", **ORDER)
    # The one that found it cannot say that it holds.
    assert "another block" in tool(app, check, "finding_save", finding="F1", repeated="yes")
    turn(app, check)
    repeat = run["chats"]["repeat"]
    assert "F1" in tool(app, repeat, "finding_list", which="to_repeat")
    assert "not reproduced" in tool(app, repeat, "finding_save", finding="F1", repeated="no", note="403 this time")
    turn(app, repeat, confident=False)
    # The second round: found again, in other words and with another number, it is the same one.
    check = run["chats"]["check"]
    assert "F1 was there already" in tool(app, check, "finding_save", **{**ORDER, "place": "/orders/{id}", "evidence": "As buyer B: 200, all of A's order"})
    turn(app, check)
    assert "reproduced" in tool(app, run["chats"]["repeat"], "finding_save", finding="F1", repeated="yes", machine="kali-vps")
    turn(app, run["chats"]["repeat"], confident=False)  # unsure of the rest, but there is nothing left to do again
    assert "report" in run["chats"] and run["loop_end"]["why"] == "repeated"
    (kept,) = app.program_hub.findings(app.program_hub.programs.rows[0]["id"]).rows
    assert [(line["what"], line["who"], line["round"], line["machine"]) for line in kept["way"]] == [
        ("found", "scheme: Check", 1, ""), ("not repeated", "scheme: Repeat", 1, ""), ("added", "scheme: Check", 2, ""), ("repeated", "scheme: Repeat", 2, "kali-vps")]
    assert kept["state"] == "draft"  # confirmed it is by the user alone


def test_a_loop_that_finds_nothing_more_ends_by_itself(app):  # noqa: F811
    run = audit(app, loop={"repeated": True, "quiet": 2})
    turn(app, run["chats"]["look"])
    tool(app, run["chats"]["check"], "finding_save", **ORDER)
    rounds(app, run, 2)
    tool(app, run["chats"]["check"], "finding_save", **ORDER)  # the same once more is nothing new
    rounds(app, run, 1)
    assert run["loop_end"] == {"why": "quiet", "limit": "2", "round": 3, "told": True} and "report" in run["chats"]


def test_a_finding_is_of_the_program_and_never_of_somebody_else(app):  # noqa: F811
    program(app, targets=["*.shop.test"], exclusions=["admin.shop.test"])
    session, _engine = started(app, app.shop)
    chat = session["id"]
    assert "outside the program" in tool(app, chat, "finding_save", **{**ORDER, "target": "https://evil.test"})
    assert "excluded" in tool(app, chat, "finding_save", **{**ORDER, "target": "https://admin.shop.test"})
    assert "outside the program" in tool(app, chat, "finding_save", **{**ORDER, "target": "https://pypi.org"})  # a helper is no target
    assert "needs its kind" in tool(app, chat, "finding_save", **{**ORDER, "kind": ""})
    assert "No finding is kept yet" in tool(app, chat, "finding_list")
    assert "Saved as F1" in tool(app, chat, "finding_save", **ORDER, agent="Scout")
    assert "found: subagent: Scout" in tool(app, chat, "finding_list", query="F1")
    other, _engine = started(app, app.other)
    assert "no security program" in tool(app, other["id"], "finding_save", **ORDER)
    assert app.program_hub.progress(session, "run-1") == {"found": 0, "repeated": 0, "news": {}} and app.program_hub.progress(other, "run-1") == {}


@pytest.mark.parametrize("tools", ["read", "chosen", "none"])
def test_a_block_with_few_tools_still_reads_the_rules_and_keeps_its_findings(app, tools):  # noqa: F811
    names = ["program_rules", "finding_save", "finding_list", "write_file", "read_file"]
    app.tool_cache["builtins"] = [{"name": name, "read_only": name != "write_file"} for name in names]  # as a chat of the program told them
    program(app)
    saved = app.schemes.save({"name": "One", "project": str(app.shop), "blocks": [{"id": "a", "name": "A", "tools": tools, "tool_list": []}]})
    run = app.schemes.runs[app.schemes.start(saved["id"], "Go")["run"]]
    off = app.sessions[run["chats"]["a"]]["overrides"]["disabled_tools"]
    assert not {"program_rules", "finding_save", "finding_list"} & set(off) and "write_file" in off
    assert [row["name"] for row in app.schemes.public()["tools"]] == ["write_file", "read_file"]  # no choice of the editor's


# A part that the program does not have --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("line, fine", [
    ("api.shop.test", True), ("*.shop.test", True), ("*.api.shop.test", True), ("https://www.shop.test/cart/*", True), ("www.shop.test:8443", True),
    ("10.0.0.0/28", True), ("10.0.0.7", True), ("pay.test:8443", True),
    ("evil.test", False), ("*.test.shop", False), ("*.pay.test", False), ("10.0.0.0/8", False), ("pay.test", False), ("admin.shop.test", False),
    ("*.admin.shop.test", False), ("https://pay.test/", False), ("shop.test.evil.example", False),
])
def test_a_line_of_a_part_is_inside_the_program_or_it_is_not(app, line, fine):  # noqa: F811
    row = program(app, targets=["shop.test", "*.shop.test", "10.0.0.0/24", "pay.test:8443"], exclusions=["admin.shop.test"])
    assert app.program_hub.programs.beyond(row["id"], clean_part({"targets": ["shop.test", line]})) == ("" if fine else line)


def test_a_run_does_not_start_with_a_part_the_program_does_not_have(app):  # noqa: F811
    program(app, targets=["*.shop.test"], machines=[KALI])

    def start(part):
        saved = app.schemes.save({"id": "s", "name": "One", "project": str(app.shop), "blocks": [{"id": "a", "name": "Check", "program": part}]})
        return app.schemes.start(saved["id"], "Go")
    with pytest.raises(ValueError, match='Block Check: "shop.test" is not in the program "Shop"'):
        start({"targets": ["api.shop.test", "shop.test"]})
    with pytest.raises(ValueError, match='Block Check: "nas" is not in the program "Shop"'):
        start({"machines": ["kali-vps", "nas"]})
    assert app.schemes.runs == {}
    assert start({"targets": ["api.shop.test"], "machines": ["kali-vps"]})["run"]
    # Where no program is in force, a block's part says nothing.
    app.program_hub.set_mode(False)
    assert start({"targets": ["shop.test"]})["run"]


# What the page shows of a run -----------------------------------------------------------------------------------------------------
def test_a_run_that_goes_on_is_never_cut_from_the_list(app):  # noqa: F811
    old = audit(app)
    # Many a later run is over: the old one still goes on, and with it its Stop.
    for number in range(40):
        app.schemes.runs[f"later-{number}"] = {**old, "id": f"later-{number}", "status": "done", "chats": {}}
    runs = app.schemes.public()["runs"]
    assert runs[0]["id"] == old["id"] and runs[0]["status"] == "running"
    assert [run["id"] for run in runs[1:]] == [f"later-{number}" for number in range(20, 40)]


def test_a_run_says_whose_card_it_waits_for_and_what_is_asked(app):  # noqa: F811
    run = audit(app)
    chat = app.sessions[run["chats"]["look"]]
    assert app.schemes.run_view(run)["waits"] is None
    chat.update(status="waiting", question={"id": "q", "kind": "program", "message": "run_command", "view": {
        "title": "This goes around the program's checks", "rows": [["$", "curl -s https://shop.test/orders/1\n  -H 'X: 1'"], ["Targets", "shop.test"]]}})
    waits = app.schemes.run_view(run)["waits"]
    assert waits["block"] == "Look" and waits["chat"] == chat["id"] and waits["what"] == "curl -s https://shop.test/orders/1 -H 'X: 1'"
    chat["question"] = {"id": "q2", "kind": "text", "message": "Which of the two accounts may be changed? " * 20}
    waits = app.schemes.run_view(run)["waits"]
    assert waits["what"].startswith("Which of the two accounts") and len(waits["what"]) <= 200


def test_a_run_says_how_far_its_loop_is_and_what_it_brought(app):  # noqa: F811
    run = audit(app, loop={"rounds": 2, "repeated": True, "quiet": 2})
    assert app.schemes.run_view(run)["loop"] == {"round": 1, "rounds": 2, "why": "", "limit": "", "found": 0, "repeated": 0, "news": 0}
    turn(app, run["chats"]["look"])
    app.program_hub.finding_save(app.sessions[run["chats"]["check"]], {"title": "Orders of others", "target": "api.shop.test", "kind": "CWE-639"})
    loop = app.schemes.run_view(run)["loop"]
    assert (loop["found"], loop["repeated"], loop["news"]) == (1, 0, 1)
    turn(app, run["chats"]["check"])
    turn(app, run["chats"]["repeat"], confident=False)
    loop = app.schemes.run_view(run)["loop"]
    assert (loop["round"], loop["found"], loop["news"]) == (2, 1, 0)
    turn(app, run["chats"]["check"])
    turn(app, run["chats"]["repeat"], confident=False)
    loop = app.schemes.run_view(run)["loop"]
    assert (loop["why"], loop["limit"], loop["round"]) == ("rounds", "2", 2)


def test_a_loop_outside_a_program_has_no_findings_to_tell_of(app):  # noqa: F811
    saved = app.schemes.save({"name": "Text", "project": str(app.other), "blocks": [{"id": "a", "name": "Write", "start": True}, {"id": "b", "name": "Edit"}],
                              "links": [{"from": "a", "to": "b"}, {"from": "b", "to": "a", "kind": "unsure"}]})
    run = app.schemes.runs[app.schemes.start(saved["id"], "Go")["run"]]
    assert app.schemes.run_view(run)["loop"] == {"round": 1, "rounds": 0, "why": "", "limit": "", "found": None, "repeated": None, "news": None}
