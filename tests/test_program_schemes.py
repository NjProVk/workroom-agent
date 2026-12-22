"""Schemes under a security program: a block gets the program or a part of it and never more, what the
user allowed holds for the whole run and not for the next target, the pace is one for every block and
every round, a target in trouble stops the scheme and is asked about once, and a loop ends for a reason
that is told."""
from __future__ import annotations

import asyncio
import time

import pytest

from sim_gui.engine.program_gate import ProgramGate
from sim_gui.services.program_desk import Refused
from sim_gui.services.programs import RuleProblem, clean_part
from test_program_desk import place  # noqa: F401 (fixture)
from test_program_gate import Worker, call, chat, decision, mcp_tools  # noqa: F401 (fixtures)
from test_proxies import servers  # noqa: F401 (fixture)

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
