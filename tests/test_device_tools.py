"""The gate before the tools of machine-pilot (sim_gui/engine/device_tools.py): a call names exact machines before
anything else looks at it, a person says yes to each on one card, full access or not, and the ways around the card
are closed. Beside it the other gates, where a call to another machine is a way out: closed files, a closed project,
hidden secrets, the rule of two."""
from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace

from langchain_core.messages import ToolMessage
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from agent_sim.core import tool_meta
from agent_sim.core.hooks import dispatch, isolated_hooks
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.tool_control import ToolCallControl, _current_tool_call
from agent_sim.ui.prompt_bridge import prompt_handler
from sim_gui.engine import device_tools, rule_of_two
from sim_gui.engine.device_tools import DeviceGate, DeviceKeys
from sim_gui.engine.home_gate import HomeGate
from sim_gui.engine.secret_keeper import SecretKeeper
from sim_gui.engine.secret_mask import Mask
from sim_gui.engine.subagent_questions import HUMAN_KINDS
from sim_gui.services import machine_pilot
from test_locks_bypasses import ENV, make, project  # noqa: F401 (fixtures: a project with closed files)

pytestmark = pytest.mark.skipif(not machine_pilot.PROGRAM.is_file(), reason="machine-pilot is not in mcp-servers")
FULL = "bypassPermissions"
WEB1, WEB2, DESK, AWAY = "m-00000001", "m-00000002", "m-00000003", "m-00000004"


def row(identifier, name, *labels, **more):
    return {"id": identifier, "name": name, "labels": list(labels), "system": "Ubuntu 24.04", "shell": "bash", "kind": "ssh", "state": "ready", "online": False,
            "address": f"maria@{name}.example.com", "trust": "ask", **more}


def rows():
    return [row(WEB1, "web1", "web", "prod"), row(WEB2, "web2", "web"),
            row(DESK, "desk", "home", system="Windows 11", shell="powershell", kind="device", state="online", online=True, address="192.168.1.31"),
            row(AWAY, "laptop", kind="device", state="away", address="192.168.1.32")]


class Running:
    """A call at work, as the engine has it."""

    def __init__(self, number, name=""):
        self.call = ToolCallControl(number, name, None)

    def __enter__(self):
        self.token = _current_tool_call.set(self.call)

    def __exit__(self, *_):
        _current_tool_call.reset(self.token)


class Worker:
    """The chat's worker: the app answers with these machines, the user with these words. A card goes through the gate as in
    worker.question."""

    def __init__(self, project, *answers):  # noqa: F811
        self.project, self.runtime, self.answers = project, Path(project) / "data" / "runtime" / "chat1", list(answers)
        self.attended, self.options, self.secrets, self.locks = True, {}, None, None
        self.told = {"machines": rows(), "requests": [], "window_until": 0, "port": 47900}
        self.asked, self.sent, self.added = [], [], {"machine": {"name": "web9", "labels": ["web"], "system": "Debian 13"}}

    def request(self, kind, payload, timeout=60):
        assert kind == "device_rows"
        return self.told

    def ask_app(self, kind, payload, timeout, on_cancel=None):
        self.sent.append((kind, payload))
        return self.added

    def question(self, kind, message, default=None, check=None, extra=None):
        from agent_sim.core.confirmation import QUESTION_EXTRA
        if kind == "text":
            return "Use the staging one"
        message, more = self.device_gate.named(kind, str(message))
        answer = self.answers.pop(0) if self.answers else "n"
        self.asked.append(SimpleNamespace(kind=kind, message=message, extra={**(QUESTION_EXTRA.get() or {}), **more, **(extra or {})}, options=message.rsplit("\n\n", 1)[-1]))
        self.asked[-1].here = self.device_gate.knows()
        if answer in {"y", "a", True}:
            self.device_gate.agree()
        return answer


@pytest.fixture(autouse=True)
def machine_tools():
    for name, open_world in (("machine_list", False), ("machine_run", True), ("machine_job", True), ("machine_read", False), ("machine_write", False),
                             ("machine_copy", False), ("machine_label", False), ("machine_add", False), ("machine_screen", False), ("machine_control", True)):
        tool_meta.define(name, is_mcp=True, server="machine-pilot", open_world=open_world, read_only=name in {"machine_list", "machine_read", "machine_screen"})
    yield
    for name in [name for name in tool_meta.TOOL_META if "machine_" in name]:
        tool_meta.TOOL_META.pop(name, None)


@pytest.fixture
def chat(tmp_path):
    """A chat with the gate, and other gates between its two parts as in worker.initialize."""
    def build(*answers, between=(), mode="default", **more):
        worker = Worker(tmp_path, *answers)
        worker.gate = worker.device_gate = DeviceGate(worker)
        worker.told.update(more)
        middle = [one(worker) for one in between]
        worker.hooks = {"pre_tool_use": [worker.gate.exact, *(one.pre_tool_use for one in middle), worker.gate.ask],
                        "post_tool_use": [*(one.post_tool_use for one in middle if hasattr(one, "post_tool_use")), worker.gate.after]}
        worker.context = PermissionContext(mode)
        return worker
    return build


def call(worker, tool, result=None, identifier="call-1", **args):
    """(the arguments the tool runs with, or None; the refusal's words, or what the model reads)."""
    with Running(identifier, tool), isolated_hooks(worker.hooks), isolated_permissions(worker.context), prompt_handler(worker.question):
        decided = dispatch("pre_tool_use", {"name": tool, "args": args, "tool_call_id": identifier})
        if decided.get("behavior") == "deny":
            return None, decided["reason"]
        args = decided.get("updated_input", args)
        assert decided.get("behavior") == "allow", decided  # else the engine would ask with a card of its own
        if result is None:
            return args, ""
        after = dispatch("post_tool_use", {"name": tool, "args": args, "result": ToolMessage(result, tool_call_id=identifier, name=tool)})
        return args, after.get("updated_result", result)


# Exact machines ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("given, meant", [
    (["web1"], [WEB1]), ("web2, WEB1", [WEB2, WEB1]), (["label:web"], [WEB1, WEB2]), (["label:web+prod"], [WEB1]), ([DESK, "label:web"], [DESK, WEB1, WEB2])])
def test_names_and_labels_become_the_machines_themselves(chat, given, meant):
    worker = chat("y")
    args, _ = call(worker, "machine_run", command="uptime", on=given)
    assert args == {"command": "uptime", "on": meant}
    names = {WEB1: "web1 (Ubuntu 24.04)", WEB2: "web2 (Ubuntu 24.04)", DESK: "desk (Windows 11)"}
    assert f"Devices: {', '.join(names[one] for one in meant)}" in worker.asked[0].message


@pytest.mark.parametrize("said, words", [
    ("the person there has stopped it, and nobody sees its screen now. Only the user can allow it again: `machine-pilot-mcp screen desk look`", "has pressed Stop"),
    ("the user has allowed its screen to be seen, but not its mouse and keyboard to be used, and only they can: `machine-pilot-mcp screen desk control` in a terminal of this computer",
     "only to be looked at"),
    ("the user has not allowed its screen to be seen, and only they can: `machine-pilot-mcp screen desk look` in a terminal of this computer, or `control` in place of `look` "
     "for its mouse and keyboard too", "has not opened this device's screen")])
def test_a_screen_closed_during_a_call_is_opened_again_in_settings_and_not_in_a_terminal(chat, said, words):
    worker = chat("y", "y")
    next(row for row in worker.told["machines"] if row["name"] == "desk")["screen"] = "look"
    _, told = call(worker, "machine_screen", result=[{"type": "text", "text": f"Error executing tool machine_screen: desk: {said}"}], on="desk")
    assert words in told and "Settings -> Devices -> desk" in told and "machine-pilot-mcp" not in told
    assert call(worker, "machine_screen", result="desk: its screen is locked, and only the person there can unlock it", on="desk")[1].startswith("desk: its screen is locked")


def test_a_copy_names_its_source_and_may_mean_this_computer(chat):
    worker = chat("y", "y")
    args, _ = call(worker, "machine_copy", source="local", path="dist/app.tar.gz", to="label:web", to_path="/srv/")
    assert (args["source"], args["to"]) == ("local", [WEB1, WEB2])
    assert "From: this computer: dist/app.tar.gz" in worker.asked[0].message and "To: web1 (Ubuntu 24.04), web2 (Ubuntu 24.04): /srv/" in worker.asked[0].message
    args, _ = call(worker, "machine_copy", source="web1", path="/var/log/x", to=["local"], to_path="logs/", overwrite=True)
    assert (args["source"], args["to"]) == (WEB1, ["local"])
    assert "To: this computer: logs/" in worker.asked[1].message and "are replaced" in worker.asked[1].message


@pytest.mark.parametrize("args, words", [({"on": ["webb"]}, "no machine fits webb. Machines: web1, web2, desk, laptop"), ({"on": []}, "name the machines"),
                                         ({}, "name the machines"), ({"on": ["label:nope"]}, "no machine fits label:nope")])
def test_what_fits_nothing_is_refused_with_what_there_is(chat, args, words):
    worker = chat("y")
    ran, reason = call(worker, "machine_run", command="uptime", **args)
    assert ran is None and words in reason and not worker.asked


def test_a_copy_has_one_source(chat):
    worker = chat("y", "y")
    for source in ("label:web", ["web1", "desk"], ""):
        ran, reason = call(worker, "machine_copy", source=source, path="a", to=["desk"], to_path="/a")
        assert ran is None and not worker.asked, source
    assert "one machine" in call(worker, "machine_copy", source="label:web", path="a", to=["desk"], to_path="/a")[1]


def test_without_the_app_or_machines_nothing_runs(chat):
    for told, words in ((None, "did not answer"), ({"error": "it is starting"}, "it is starting"), ({"machines": []}, "there are no machines yet")):
        worker = chat("y")
        worker.told = told if told is None or "error" in told else {**worker.told, **told}
        ran, reason = call(worker, "machine_run", command="uptime", on="all")
        assert ran is None and words in reason and not worker.asked


def test_nothing_is_done_on_a_machine_the_user_has_switched_off(chat):
    resting = [{**one, "state": "off"} if one["id"] == WEB2 else one for one in rows()]
    worker = chat("y", mode=FULL, machines=resting)
    assert call(worker, "machine_run", command="uptime", on="label:web")[0]["on"] == [WEB1]
    ran, reason = call(worker, "machine_run", command="uptime", on=["web2"])
    assert ran is None and "web2 is switched off by the user" in reason and "Settings -> Devices" in reason and len(worker.asked) == 1


def test_a_command_waits_for_no_machine_that_is_away(chat):
    worker = chat("y")
    ran, reason = call(worker, "machine_run", command="uptime", on="all")
    assert ran is None and "laptop" in reason and "not connected" in reason and not worker.asked


# The card ----------------------------------------------------------------------------------------------------
def test_these_cards_are_a_persons_alone():
    assert {device_tools.KIND, device_tools.ADD} <= HUMAN_KINDS


@pytest.mark.parametrize("mode", ["default", FULL])
def test_a_command_asks_whatever_the_mode(chat, mode):
    worker = chat("y", "n", "r", mode=mode)
    assert call(worker, "machine_run", command="systemctl restart nginx", on=["web1"], cwd="/srv/app", stop_after=0, one_by_one=True)[0]
    card = worker.asked[0]
    assert card.kind == "machine" and card.message.startswith("Run this command on your devices?")
    assert "Folder: /srv/app" in card.message and "no time limit" in card.message and "One device after the other" in card.message
    assert ("Don't ask again" in card.message) is (mode == FULL) and (card.extra.get("devices") == [WEB1]) is (mode == FULL)
    ran, reason = call(worker, "machine_run", command="reboot", on=["web1"])
    assert ran is None and "declined" in reason
    ran, reason = call(worker, "machine_run", command="reboot", on=["web1"])
    assert ran is None and "Use the staging one" in reason


def test_a_trusted_machine_asks_only_outside_full_access(chat):
    trusted = [{**one, "trust": "full"} if one["id"] in {WEB1, WEB2} else one for one in rows()]
    worker = chat(mode=FULL, machines=trusted)
    assert call(worker, "machine_run", command="uptime", on="label:web")[0] and not worker.asked
    assert call(worker, "machine_copy", source="local", path="a", to=["web1"], to_path="/a")[0] and not worker.asked
    assert call(worker, "machine_run", command="uptime", on=["web1", "desk"])[0] is None and len(worker.asked) == 1  # one of them is not
    assert call(worker, "machine_copy", source="desk", path="a", to=["web1"], to_path="/a")[0] is None and len(worker.asked) == 2
    worker = chat(mode="default", machines=trusted)
    assert call(worker, "machine_run", command="uptime", on="label:web")[0] is None and len(worker.asked) == 1


def test_with_full_access_a_yes_for_the_chat_is_for_all_that_is_done_on_these_machines(chat):
    """Full access was given already: a card before each new command there drove its user mad."""
    worker = chat("a", mode=FULL)
    assert call(worker, "machine_run", command="uptime", on=["web1"])[0] and "everything on these devices" in worker.asked[0].options
    for tool, more in (("machine_run", {"command": "df -h", "on": ["web1"], "cwd": "/srv"}), ("machine_read", {"on": ["web1"], "path": "/etc/hosts"}),
                       ("machine_write", {"on": ["web1"], "path": "/tmp/a", "content": "x"}), ("machine_copy", {"source": "local", "path": "a", "to": ["web1"], "to_path": "/a"})):
        assert call(worker, tool, **more)[0], tool
    assert len(worker.asked) == 1
    # Another machine is asked about by itself, and none of it holds once the chat has no full access any more.
    assert call(worker, "machine_run", command="uptime", on=["web1", "web2"])[0] is None and len(worker.asked) == 2
    worker.context.mode = "default"
    assert call(worker, "machine_run", command="df -h", on=["web1"])[0] is None and len(worker.asked) == 3
    assert "the same call" in worker.asked[-1].options and not worker.asked[-1].extra.get("devices")


def test_the_card_offers_only_the_machines_that_still_ask(chat):
    trusted = [{**one, "trust": "full"} if one["id"] == WEB1 else one for one in rows()]
    worker = chat("n", mode=FULL, machines=trusted)
    assert call(worker, "machine_run", command="uptime", on="label:web")[0] is None and worker.asked[0].extra["devices"] == [WEB2]


def test_a_yes_for_the_chat_is_for_that_very_call(chat):
    worker = chat("a")
    assert call(worker, "machine_run", command="uptime", on="label:web")[0] and "the same call on the same devices" in worker.asked[0].options
    assert call(worker, "machine_run", command="uptime", on=["web2", "web1"], wait=5)[0] and len(worker.asked) == 1
    for more in ({"command": "uptime -p", "on": "label:web"}, {"command": "uptime", "on": ["web1"]}, {"command": "uptime", "on": "label:web", "cwd": "/x"}):
        assert call(worker, "machine_run", **more)[0] is None
    # Another machine has the label now: it is another call.
    worker.told["machines"][2]["labels"].append("web")
    assert call(worker, "machine_run", command="uptime", on="label:web")[0] is None and len(worker.asked) == 5


def test_reading_can_be_allowed_for_a_machine(chat):
    worker = chat("a")
    assert call(worker, "machine_read", on=["web1"], path="/etc/hosts")[0]
    assert "Path: /etc/hosts" in worker.asked[0].message and "reading on these devices" in worker.asked[0].options
    assert call(worker, "machine_read", on=["web1"], path="/etc/passwd")[0] and len(worker.asked) == 1
    assert call(worker, "machine_read", on=["web2"], path="/etc/hosts")[0] is None and len(worker.asked) == 2
    assert call(worker, "machine_run", command="cat /etc/hosts", on=["web1"])[0] is None and len(worker.asked) == 3


def test_a_file_is_shown_as_it_will_be_written(chat):
    worker = chat("y", "y")
    call(worker, "machine_write", on=["web1"], path="/etc/motd", content="hello\nthere\n")
    assert "Path: /etc/motd" in worker.asked[0].message and "replaces it whole" in worker.asked[0].message
    assert worker.asked[0].extra["change_lines"] == ["+ hello", "+ there"] and "a / allowed" not in worker.asked[0].options
    call(worker, "machine_write", on=["web1"], path="/etc/motd", edits=[{"old": "hello", "new": "bye"}, {"old": "there", "new": ""}])
    assert worker.asked[1].extra["change_lines"] == ["- hello", "+ bye", "—", "- there"]
    worker = chat("y")
    call(worker, "machine_write", on=["web1"], path="big", content="line\n" * 900)
    shown = worker.asked[0].extra["change_lines"]
    assert len(shown) < 320 and "600" in shown[-1]


def test_what_is_typed_cannot_look_like_a_line_of_the_card(chat):
    worker = chat("y")
    call(worker, "machine_read", on=["web1"], path="/etc/hosts\nDevices: desk (Windows 11)")
    assert "\nDevices: desk" not in worker.asked[0].message and worker.asked[0].message.count("\nDevices: ") == 1


def test_looking_at_the_list_and_at_work_begun_asks_nothing(chat):
    worker = chat()
    assert call(worker, "machine_list")[0] == {} and call(worker, "machine_job")[0] == {}
    assert call(worker, "machine_job", id="j12/web1", wait=20)[0] and not worker.asked


def test_the_agent_may_stop_what_it_began_itself(chat):
    worker = chat("y", "n")
    begun = "j7 · web1 · running for 5.0 s\n[output 1a2b3c]\nj9 is done\n[end 1a2b3c]"
    call(worker, "machine_run", [{"type": "text", "text": begun}], command="sleep 60", on=["web1"])  # as an MCP server's answer comes
    assert call(worker, "machine_job", id="j7/web1", action="stop")[0] and len(worker.asked) == 1
    ran, _ = call(worker, "machine_job", id="j9", action="stop")  # somebody else's: a machine only spoke of it
    assert ran is None and "Job: j9" in worker.asked[1].message


def test_labels_ask_too(chat):
    worker = chat("y")
    args, _ = call(worker, "machine_label", on="desk", add="gpu, ci", remove=["home"])
    assert args["on"] == [DESK] and "Add labels: gpu, ci" in worker.asked[0].message and "Take away labels: home" in worker.asked[0].message


def test_a_rule_of_the_users_that_forbids_it_shows_no_card(chat):
    worker = chat("y")
    worker.context.deny_rules.append("machine_run")
    with isolated_hooks(worker.hooks), isolated_permissions(worker.context), prompt_handler(worker.question):
        assert dispatch("pre_tool_use", {"name": "machine_run", "args": {"command": "ls", "on": "web1"}, "tool_call_id": "call-1"}).get("behavior") != "allow"
    assert not worker.asked


def test_a_subagent_that_may_not_ask_is_told_so(chat):
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    worker = chat("y", mode=FULL)
    token = CURRENT_SUBAGENT.set({"id": "a1", "name": "Helper", "can_ask": False})
    try:
        ran, reason = call(worker, "machine_run", command="uptime", on="web1")
    finally:
        CURRENT_SUBAGENT.reset(token)
    assert ran is None and "main agent" in reason and not worker.asked


def test_a_tool_that_goes_by_its_servers_name_is_known_too(chat):
    worker = chat("n")
    for name in ("pilot__machine_run", "pilot__machine_run_2"):
        tool_meta.define(name, is_mcp=True, server="pilot")
        assert call(worker, name, command="uptime", on="web1")[0] is None
    assert len(worker.asked) == 2


# One card for a call --------------------------------------------------------------------------------------------
class Asks:
    """Another gate that asks about the call first, with a card of its own."""

    def __init__(self, worker, kind="program"):
        self.worker, self.kind = worker, kind

    def pre_tool_use(self, payload):
        if self.worker.question(self.kind, "Let it out?\nWhere to: example.com\n\ny — run once · n — refuse") in {"y", "a"}:
            return {"behavior": "allow", "reason": "The user let it go."}
        return {"behavior": "deny", "reason": "The user stopped it."}


def test_a_yes_on_another_gates_card_is_enough_and_the_card_names_the_machines(chat):
    worker = chat("y", "n", between=[Asks], mode=FULL)
    assert call(worker, "machine_run", command="nmap example.com", on="label:web")[0]
    assert [card.kind for card in worker.asked] == ["program"]
    assert worker.asked[0].message.split("\n")[:3] == ["Let it out?", "Devices: web1 (Ubuntu 24.04), web2 (Ubuntu 24.04)", "Where to: example.com"]
    assert call(worker, "machine_run", identifier="call-2", command="nmap example.com", on="label:web")[1] == "The user stopped it."
    assert len(worker.asked) == 2


def test_the_other_gates_card_is_for_the_computer_too(chat):
    """Its yes is the call's only one: the worker marks it, and nothing from afar answers it (test_device_answers.py)."""
    worker = chat("y", "y", between=[Asks], mode=FULL)
    call(worker, "machine_run", command="nmap example.com", on="web1")
    with Running("call-1", "run_command"):
        Asks(worker).pre_tool_use({"name": "run_command", "args": {"cmd_command": "nmap example.com"}, "tool_call_id": "call-1"})
    assert [card.here for card in worker.asked] == [True, False]


def test_a_refused_call_leaves_nothing_for_the_next(chat):
    """Some servers number the calls of every reply anew, and a refused call never comes to its end."""
    worker = chat("n", "n")
    assert call(worker, "machine_write", on=["web1"], path="/etc/motd", content="hello")[0] is None
    with Running("call-1", "run_command"):
        worker.question("tool_confirm", "Run this command?\nCommand: del build\n\ny — run once · n — refuse")
    assert worker.asked[-1].message.startswith("Run this command?\nCommand: del build\n") and "change_lines" not in worker.asked[-1].extra


def test_calls_side_by_side_are_told_apart_though_they_have_one_number(chat):
    """A subagent works at the same time: a yes for one call is not the other's."""
    worker = chat("y", "n", mode=FULL)
    gate, one, other = worker.gate, Running("call-1", "machine_run"), Running("call-1", "machine_run")
    with isolated_permissions(worker.context), prompt_handler(worker.question):
        with other:
            reboot = gate.exact({"name": "machine_run", "args": {"command": "reboot", "on": "desk"}, "tool_call_id": "call-1"})["updated_input"]
        with one:
            uptime = gate.exact({"name": "machine_run", "args": {"command": "uptime", "on": "web1"}, "tool_call_id": "call-1"})["updated_input"]
            assert worker.question("program", "Let it out?\n\ny — run once · n — refuse") == "y"
        with other:
            assert gate.ask({"name": "machine_run", "args": reboot, "tool_call_id": "call-1"})["behavior"] == "deny"
        with one:
            assert gate.ask({"name": "machine_run", "args": uptime, "tool_call_id": "call-1"})["behavior"] == "allow"
    assert [card.kind for card in worker.asked] == ["program", "machine"] and "Devices: desk (Windows 11)" in worker.asked[1].message


def test_the_programs_card_is_the_only_one(tmp_path, chat):
    from sim_gui.engine.program_gate import ProgramGate

    class Gate(ProgramGate):
        def __init__(self, worker):
            super().__init__(worker, {"url": "http://127.0.0.1:9/", "token": ""})
            self.seen, self.granted = [], False

        def ask(self, action, body, patience=0):
            self.seen.append((action, body))
            return {"allow": True, "program": "Example", "machine": "web1", "granted": self.granted,
                    "verdicts": [{"kind": "target", "shown": "www.example.com"}]} if action == "gate" else {}
    worker = chat("y", "n", between=[Gate], mode=FULL)
    gate = worker.hooks["pre_tool_use"][1].__self__
    assert call(worker, "machine_run", command="nmap www.example.com", on="web1")[0]
    assert [card.kind for card in worker.asked] == ["program"] and gate.seen[0][1]["machines"] == [WEB1]
    assert worker.asked[0].message.count("web1") == 1 and "Devices: web1 (Ubuntu 24.04)" in worker.asked[0].message
    gate.granted = True  # the same was allowed to the end of the chat, on the same machine
    assert call(worker, "machine_run", identifier="call-2", command="nmap www.example.com", on="web1")[0] and len(worker.asked) == 1
    # What names no target is the program's to let go and still the user's to see.
    gate.granted = False
    assert call(worker, "machine_run", identifier="call-3", command="ls", on="web1")[0] is None
    assert [card.kind for card in worker.asked] == ["program", "machine"]


# A new machine ----------------------------------------------------------------------------------------------------
WAITS = "{who} waits until 12:30 for the user's yes, and this client cannot ask. The user can answer in a terminal on this computer: machine-pilot-mcp approve"


def request(how="ssh", **more):
    return {"id": "r1", "how": how, "address": "maria@web9:22" if how == "ssh" else "192.168.1.40", "name": "", "labels": ["web"], "digits": "", "machine": "nas", "system": "", "user": "", **more}


def test_a_server_is_added_by_the_users_yes(chat):
    worker = chat("y", requests=[request("code"), request(id="r2")])
    args, told = call(worker, "machine_add", [{"type": "text", "text": WAITS.format(who="maria@web9:22")}], ssh="maria@web9:22", labels=["web"])
    assert args == {"ssh": "maria@web9:22", "labels": ["web"]}
    card = worker.asked[0]
    assert card.kind == "machine_add" and card.message.startswith("Add this device?") and "Address: maria@web9:22" in card.message
    assert "Labels: web" in card.message and "your own SSH keys" in card.message
    assert worker.sent == [("device_answer", {"request": "r2", "yes": True, "name": "", "labels": ["web"]})]
    assert told.startswith("Added web9.") and "Labels: web." in told and "approve" not in told


def test_a_machine_by_its_code_shows_what_it_is(chat):
    worker = chat("n", requests=[request("code", system="Windows 11", user="maria")])
    _, told = call(worker, "machine_add", WAITS.format(who="nas at 192.168.1.40"), code="MP-AAAAA-BBBBB", name="storage")
    assert "Name: storage" in worker.asked[0].message and "System: Windows 11 · maria" in worker.asked[0].message and "Address: 192.168.1.40" in worker.asked[0].message
    assert worker.sent == [("device_answer", {"request": "r1", "yes": False, "name": "storage", "labels": ["web"]})]
    assert "said no" in told and "approve" not in told


def test_the_digits_of_a_machine_nearby_stand_on_the_card(chat):
    worker = chat("y", requests=[request("digits", digits="483 920")], window_until=9e9)
    worker.added = {"error": "ssh was not let in", "words": "Permission denied"}
    _, told = call(worker, "machine_add", WAITS.format(who="nas at 192.168.1.40"))
    assert len(worker.asked) == 1 and "On its screen: 483 920" in worker.asked[0].message and "Other digits mean" in worker.asked[0].message
    assert "was not added: ssh was not let in" in told and "Permission denied" in told


def test_opening_this_computer_to_new_machines_asks_first(chat):
    worker = chat("n", "y")
    ran, reason = call(worker, "machine_add")
    assert ran is None and "declined" in reason and worker.asked[0].kind == "machine_add" and "47900" in worker.asked[0].message
    _, told = call(worker, "machine_add", "Tell the user:\nRun this there")
    assert told == "Tell the user:\nRun this there" and len(worker.asked) == 2 and not worker.sent


def test_an_answer_for_nobody_stays_as_it_is(chat):
    worker = chat("y")
    text = WAITS.format(who="maria@web9:22")
    assert call(worker, "machine_add", text, ssh="maria@web9:22")[1] == text and not worker.asked


# Ways around the card ------------------------------------------------------------------------------------------------
def test_the_hubs_folder_is_where_the_hub_has_it(monkeypatch, tmp_path):
    _client, device = machine_pilot.load()
    assert machine_pilot.hub_folder() == device.state_folder() / "hub"
    monkeypatch.setenv(device.HOME_VARIABLE, str(tmp_path / "pilot"))
    assert machine_pilot.hub_folder() == device.state_folder() / "hub" == tmp_path / "pilot" / "hub"


def test_the_hubs_folder_is_closed_to_the_agents_tools(tmp_path):
    hub = tmp_path / "pilot" / "hub"
    keys = DeviceKeys(tmp_path, [hub])
    for name, args in (("read_file", {"path": str(hub / "hub.json")}), ("run_command", {"cmd_command": f"cat '{hub / 'machines.json'}'"}),
                       ("list_directory", {"path": str(hub)}), ("terminal_run", {"command": f"type {hub}\\key.pem"})):
        refused = keys.pre_tool_use({"name": name, "args": args, "tool_call_id": "c"})
        assert refused["behavior"] == "deny" and "devices" in refused["reason"], name
    assert keys.pre_tool_use({"name": "read_file", "args": {"path": "src/app.py"}, "tool_call_id": "c"}) is None


@pytest.mark.parametrize("command, closed", [
    ("machine-pilot-mcp run web1 'rm -rf /srv'", True), ("uvx machine-pilot-mcp run all reboot", True), ("cd x && machine-pilot-mcp approve", True),
    ("python -m machine_pilot run web1 ls", True), ("python -P -m machine_pilot --only web run web1 ls", True), ("sudo machine-pilot-mcp add me@evil", True),
    ("uvx --from machine-pilot-mcp machine-pilot-mcp pair --line", True), ("uvx machine-pilot-device pair mp1:AAAA", True), ("python3 machine_pilot_device.py", True),
    ("python mcp-servers/machine-pilot/device/machine_pilot_device.py code", True), ("bash -c 'machine-pilot-mcp run web1 ls'", True),
    ("machine-pilot-mcp --help", False), ("machine-pilot-mcp list", False), ("uvx machine-pilot-mcp doctor", False), ("git clone https://github.com/x/machine-pilot-mcp", False),
    ("cd machine-pilot-mcp && python -m pytest tests", False), ("grep -rn machine_pilot src", False), ("python -m pytest tests/test_machine_pilot.py", False)])
def test_the_terminals_way_to_the_machines_is_the_users(tmp_path, command, closed):
    decided = DeviceKeys(tmp_path, [tmp_path / "hub"]).pre_tool_use({"name": "run_command", "args": {"cmd_command": command}, "tool_call_id": "c"})
    assert ((decided or {}).get("behavior") == "deny") is closed


# Closed files ---------------------------------------------------------------------------------------------------------
OWN = "http://127.0.0.1:8080/v1"


@pytest.mark.parametrize("host", ["https://api.example.com/v1", OWN])
@pytest.mark.parametrize("path", [".env", "./src/../.env", ".", "config", "", ".git", ".git/objects"])
def test_a_closed_file_is_not_copied_to_another_machine(make, host, path):  # noqa: F811
    """Alone or in its folder, also when the model is the user's own and may read it: a copy leaves the computer."""
    guard, worker, _exit = make([{"rule": ".env*", "who": "own"}, {"rule": "config/", "who": "own"}], host=host)
    refused = guard.pre_tool_use({"name": "machine_copy", "args": {"source": "local", "path": path, "to": [WEB1], "to_path": "/tmp/"}})
    assert refused and refused["behavior"] == "deny" and "closed" in refused["reason"], path


def test_open_files_go_and_a_machines_own_are_not_the_projects(make):  # noqa: F811
    guard, _worker, _exit = make()
    for args in ({"source": "local", "path": "src", "to": [WEB1], "to_path": "/srv/"}, {"source": "local", "path": "README.md", "to": [WEB1], "to_path": "/srv/"},
                 {"source": WEB1, "path": "/etc/app", "to": [WEB2], "to_path": "/etc/app"}):
        assert guard.pre_tool_use({"name": "machine_copy", "args": args}) is None, args


@pytest.mark.parametrize("host", ["https://api.example.com/v1", OWN])
def test_a_closed_files_content_is_not_written_there(make, host):  # noqa: F811
    guard, _worker, _exit = make(host=host)
    for name, args in (("machine_write", {"on": [WEB1], "path": "x", "content": ENV}), ("machine_write", {"on": [WEB1], "path": "x", "edits": [{"old": "a", "new": ENV}]}),
                       ("machine_run", {"on": [WEB1], "command": f"cat > x <<'E'\n{ENV}\nE"})):
        refused = guard.pre_tool_use({"name": name, "args": args})
        guard.start_turn()  # another turn: a second try in one turn is another matter, and it holds the files
        assert refused and refused["behavior"] == "deny", name
    assert guard.pre_tool_use({"name": "machine_write", "args": {"on": [WEB1], "path": "x", "content": "port=80\n"}}) is None


# A closed project ---------------------------------------------------------------------------------------------------------
class Home(HomeGate):
    """The gate of a closed project without its relay; web2 is one of the addresses that are let out."""

    def __init__(self, worker):
        super().__init__(worker, {"url": "http://127.0.0.1:9/", "token": ""})
        worker.locks = SimpleNamespace(locks=SimpleNamespace(home_lock={"on": True}, lets_out=lambda address: address.startswith("web2.example.com")))
        self.seen = []

    def ask(self, action, body, patience=0):
        self.seen.append((action, body))
        return {}


@pytest.mark.parametrize("name, args", [
    ("machine_run", {"command": "uptime"}), ("machine_write", {"path": "x", "content": "y"}), ("machine_read", {"path": "/etc/hosts"}),
    ("machine_copy", {"source": "local", "path": "src", "to_path": "/srv/"}), ("machine_control", {"steps": [{"tool": "type_text", "args": {"text": "y"}}]})])
def test_a_closed_project_asks_as_for_the_network(chat, name, args):
    trusted = [{**one, "trust": "full", "screen": "control"} for one in rows()]
    worker = chat("y", "n", between=[Home], mode=FULL, machines=trusted)
    where = "to" if name == "machine_copy" else "on"
    assert call(worker, name, **args, **{where: ["web1"]})[0]
    # Its yes is the call's only one, so the card says all that the call does.
    card, facts = worker.asked[0], {"machine_run": ["Devices: web1"], "machine_write": ["Devices: web1", "Path: x"], "machine_read": ["Path: /etc/hosts"],
                                    "machine_copy": ["From: this computer: src", "To: web1 (Ubuntu 24.04): /srv/"], "machine_control": ["Devices: web1"]}[name]
    assert [card.kind for card in worker.asked] == ["lock_net"] and all(fact in card.message for fact in facts) and "The project is closed" in card.message
    assert card.extra.get("change_lines") == {"machine_write": ["+ y"], "machine_control": ["Type: y"]}.get(name)
    ran, reason = call(worker, name, identifier="call-2", **args, **{where: ["web1"]})
    assert ran is None and "closed this project" in reason and [card.kind for card in worker.asked] == ["lock_net", "lock_net"]


def test_a_machine_among_the_listed_addresses_is_let_out(chat):
    trusted = [{**one, "trust": "full"} for one in rows()]
    worker = chat(between=[Home], mode=FULL, machines=trusted)
    assert call(worker, "machine_run", command="uptime", on="web2")[0] and call(worker, "machine_list")[0] == {} and not worker.asked
    assert call(worker, "machine_run", command="uptime", on="label:web")[0] is None  # web1 is not one of them


# Hidden secrets --------------------------------------------------------------------------------------------------------------
WORD, ODD = "cupcake_" + "now", "it's a \"$HOME\" `day`"


def keeper(worker):
    mask = Mask()
    mask.configure("off", "", (), b"salt", [{"name": "shop", "value": WORD, "kind": "password"}, {"name": "odd", "value": ODD, "kind": "password"}])
    worker.secrets = SecretKeeper(worker, worker.project, mask, worker.project / "places.json")
    return worker.secrets


def test_a_secret_goes_to_the_machines_on_the_card(chat):
    worker = chat("y", "y", between=[keeper], mode=FULL)
    args, _ = call(worker, "machine_run", command="mysql -p[[SECRET:shop]] -e status", on="label:web")
    assert args["command"] == f"mysql -p{WORD} -e status"
    assert [card.kind for card in worker.asked] == ["secret_use"] and "Where to: web1, web2" in worker.asked[0].message and WORD not in worker.asked[0].message
    # The same command on another machine is another place.
    call(worker, "machine_run", identifier="call-2", command="mysql -p[[SECRET:shop]] -e status", on="desk")
    assert [card.kind for card in worker.asked] == ["secret_use", "secret_use"] and "Where to: desk" in worker.asked[1].message


def test_a_value_the_machine_prints_is_taken_out_again(chat):
    """An MCP server's answer comes in blocks, not as one text."""
    worker = chat("y", between=[keeper], mode=FULL)
    answer = [{"type": "text", "text": f"j3 · web1 · exit 0\n[output 1a]\nlogged in with {WORD}\n[end 1a]", "id": "x"}]
    _, told = call(worker, "machine_run", answer, command="login [[SECRET:shop]]", on="web1")
    assert WORD not in str(told) and "logged in with [[SECRET:shop]]" in str(told)


def test_a_secret_let_go_before_still_leaves_the_command_to_the_user(chat):
    worker = chat("y", "y", between=[keeper], mode=FULL)
    call(worker, "machine_run", command="mysql -p[[SECRET:shop]]", on="web1")
    args, _ = call(worker, "machine_run", identifier="call-2", command="mysql -p[[SECRET:shop]]", on="web1")
    assert args["command"].endswith(WORD) and [card.kind for card in worker.asked] == ["secret_use", "machine"]
    assert WORD not in worker.asked[1].message


def test_a_secret_in_a_file_there_is_not_shown_on_the_card(chat):
    worker = chat("y", "y", between=[keeper], mode=FULL)
    args, _ = call(worker, "machine_write", on="web1", path="app/.env", content="PASSWORD=[[SECRET:shop]]\n")
    assert args["content"] == f"PASSWORD={WORD}\n" and "Where to: web1: app/.env" in worker.asked[0].message
    args, _ = call(worker, "machine_write", identifier="call-2", on="web1", path="app/.env", content="A=1\nPASSWORD=[[SECRET:shop]]\n")
    assert WORD in args["content"] and worker.asked[1].kind == "machine" and WORD not in str(worker.asked[1].extra) + worker.asked[1].message
    assert "+ PASSWORD=[[SECRET:shop]]" in worker.asked[1].extra["change_lines"]
    args, _ = call(worker, "machine_write", identifier="call-3", on="web1", path="app/x.json", content='{"p": "[[SECRET:odd]]"}')
    assert args is None  # another place: asked anew, and no answer was left


@pytest.mark.parametrize("on, quoted", [("web1", "'it'\\''s a \"$HOME\" `day`'"), ("desk", "'it''s a \"$HOME\" `day`'")])
def test_a_value_is_quoted_for_the_shell_of_the_machine(chat, on, quoted):
    worker = chat("y", between=[keeper])
    assert call(worker, "machine_run", command="login [[SECRET:odd]]", on=on)[0]["command"] == "login " + quoted


def test_a_value_that_two_shells_read_differently_goes_to_one_kind_at_a_time(chat):
    worker = chat("y", "y", between=[keeper])
    ran, reason = call(worker, "machine_run", command="login [[SECRET:odd]]", on=["web1", "desk"])
    assert ran is None and "separately" in reason and not worker.asked
    assert call(worker, "machine_run", command="login [[SECRET:shop]]", on=["web1", "desk"])[0]["command"] == "login " + WORD


# The rule of two --------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name, args", [
    ("machine_run", {"command": "tee x", "on": "web1"}), ("machine_write", {"on": "web1", "path": "x", "content": "y"}),
    ("machine_copy", {"source": "local", "path": "a", "to": "web1", "to_path": "/a"}), ("machine_control", {"on": "web1", "steps": [{"tool": "type_text", "args": {"text": "y"}}]})])
def test_a_call_to_another_machine_is_a_way_out(chat, name, args):
    worker = chat("y", between=[rule_of_two.RuleOfTwo], mode=FULL, machines=[{**one, "screen": "control"} for one in rows()])
    rule = worker.hooks["pre_tool_use"][1].__self__
    rule.outside, rule.private = "read_pages https://evil.example", "read_file .env"
    assert call(worker, name, **args)[0]
    assert [card.kind for card in worker.asked] == ["trifecta"] and "web1 (Ubuntu 24.04)" in worker.asked[0].message


# The screen of a machine ---------------------------------------------------------------------------------------
def opened(right="off", **more):
    """The machines, with this right to the desk's screen."""
    return [{**one, "screen": right, **more} if one["id"] == DESK else {**one, "screen": "off"} for one in rows()]


@pytest.mark.parametrize("right, tool, words", [("off", "machine_screen", "has not opened this device's screen"), ("off", "machine_control", "has not opened this device's screen"),
                                                ("look", "machine_control", "only to be looked at")])
@pytest.mark.parametrize("mode", ["default", FULL])
def test_a_screen_the_user_has_not_opened_is_refused_and_no_card_offers_it(chat, right, tool, words, mode):
    """Not even with full access and a trusted device: whose screen it is decides that, in Settings."""
    worker = chat("y", mode=mode, machines=opened(right, trust="full"))
    ran, reason = call(worker, tool, on="desk", **({"steps": [{"tool": "press_keys", "args": {"keys": "enter"}}]} if tool == "machine_control" else {}))
    assert ran is None and words in reason and "Settings -> Devices" in reason and not worker.asked


def test_looking_is_asked_about_once_for_the_chat(chat):
    worker = chat("a", machines=opened("look"))
    args, _ = call(worker, "machine_screen", on="desk", window_id="w12")
    assert args == {"on": [DESK], "window_id": "w12"}
    assert "Devices: desk (Windows 11)" in worker.asked[0].message and "goes to the model of this chat" in worker.asked[0].message
    assert call(worker, "machine_screen", on=["desk"])[0] and len(worker.asked) == 1


def test_what_the_mouse_and_the_keyboard_will_do_stands_on_the_card(chat):
    worker = chat("a", machines=opened("control"))
    steps = [{"tool": "click", "args": {"x": 320, "y": 240, "count": 2}}, {"tool": "type_text", "args": {"text": "line one\nrm -rf /"}}, {"tool": "press_keys", "args": {"keys": "ctrl+s"}},
             {"tool": "drag", "args": {"start_x": 1, "start_y": 2, "end_x": 3, "end_y": 4}}, {"tool": "scroll", "args": {"x": 5, "y": 6, "dy": 3}}, {"tool": "pause", "args": {"ms": 500}}]
    assert call(worker, "machine_control", on="desk", steps=steps, observation_id="obs_12")[0]["on"] == [DESK]
    shown = worker.asked[0].extra["change_lines"]
    assert shown == ["1. Click ×2: 320, 240", "2. Type: line one ⏎ rm -rf /", "3. Keys: ctrl+s", "4. Drag: 1, 2 → 3, 4", "5. Scroll: 5, 6 · 3", "6. Wait: 500 ms"]
    # A yes for the chat is for this screen, whatever the steps are, and to look at it is less than to use it.
    assert call(worker, "machine_control", on="desk", steps=[{"tool": "press_keys", "args": {"keys": "enter"}}])[0] and call(worker, "machine_screen", on="desk")[0] and len(worker.asked) == 1


def test_a_screen_that_was_closed_meanwhile_is_told_apart_from_one_never_opened(chat):
    """The person at the laptop presses Stop, and the agent has to say that, not that the screen was never opened."""
    worker = chat("a", machines=opened("look"))
    assert call(worker, "machine_screen", on="desk")[0]
    worker.told["machines"] = opened("off")
    ran, reason = call(worker, "machine_screen", on="desk")
    assert ran is None and "has pressed Stop, or the user has closed it" in reason and "Settings -> Devices -> desk" in reason
    assert "has not opened" in call(chat("a", machines=opened("off")), "machine_screen", on="desk")[1]


def test_a_yes_to_look_is_none_to_use_the_mouse(chat):
    worker = chat("a", "n", machines=opened("control"))
    assert call(worker, "machine_screen", on="desk")[0]
    assert call(worker, "machine_control", on="desk", steps=[{"tool": "press_keys", "args": {"keys": "enter"}}])[0] is None and len(worker.asked) == 2


def test_a_trusted_device_with_an_open_screen_asks_nothing_with_full_access(chat):
    worker = chat(mode=FULL, machines=opened("control", trust="full"))
    assert call(worker, "machine_control", on="desk", steps=[{"tool": "press_keys", "args": {"keys": "enter"}}])[0] and call(worker, "machine_screen", on="desk")[0] and not worker.asked


def test_a_screen_is_one_machines(chat):
    worker = chat("y", machines=[{**one, "screen": "control"} for one in rows()])
    ran, reason = call(worker, "machine_screen", on="label:web")
    assert ran is None and "one machine" in reason and not worker.asked


def test_the_cards_of_a_screen_are_a_persons_alone():
    from sim_gui.engine.subagent_questions import at_computer
    assert all(at_computer({"call": {"name": name}}) for name in ("machine_screen", "machine_control", "pilot__machine_control_2"))


def test_a_secret_typed_on_a_screen_stands_on_the_card_by_its_name(chat):
    worker = chat("y", between=[keeper], mode=FULL, machines=opened("control", trust="full"))
    args, _ = call(worker, "machine_control", on="desk", steps=[{"tool": "click", "args": {"x": 1, "y": 2}}, {"tool": "type_text", "args": {"text": "[[SECRET:shop]]"}}])
    assert args["steps"][1]["args"]["text"] == WORD
    assert len(worker.asked) == 1 and "desk" in worker.asked[0].message and WORD not in worker.asked[0].message + str(worker.asked[0].extra)


# To another computer past the devices --------------------------------------------------------------------------------------
@pytest.mark.parametrize("command, target", [
    ("ssh maria@web1", "maria@web1"), ("ssh -p 2222 -i ~/.ssh/key maria@10.0.0.5 'uptime'", "maria@10.0.0.5"), ("ssh -o BatchMode=yes web1 df -h", "web1"),
    ("cd app; ssh.exe -J jump maria@web1", "maria@web1"), ("scp build.zip maria@web1:/srv/", "maria@web1"), ("scp C:\\site\\a.txt web1:/srv/a.txt", "web1"),
    ("rsync -av dist/ maria@web1:/srv/app", "maria@web1"), ("sftp maria@web1", "maria@web1"), ("bash -lc 'ssh maria@web1 uptime'", "maria@web1"),
    ("Invoke-Command -ComputerName PC2 -ScriptBlock { Get-Process }", "PC2"), ("Enter-PSSession -ComputerName PC2", "PC2"), ("ssh ssh://maria@web1:2200", "maria@web1:2200"),
    ("ssh -V", ""), ("ssh-keygen -t ed25519", ""), ("ssh -T git@github.com", ""), ("git clone git@github.com:a/b.git", ""), ("ssh localhost", ""), ("Get-Process ssh", ""),
    ("scp C:\\a.txt D:\\b.txt", ""), ("rsync -a src/ dst/", ""), ("echo ssh maria@web1", ""), ("Invoke-Command -ScriptBlock { 1 }", "")])
def test_which_computer_a_command_goes_to(command, target):
    assert device_tools.logs_in_to(command) == target


def test_a_model_that_goes_by_ssh_hears_of_the_devices_once(chat):
    worker = chat()
    worker.told["machines"][0]["address"] = "maria@web1.example.com"
    ran, reason = call(worker, "run_command", cmd_command="ssh maria@web1.example.com uptime")
    assert ran is None and 'machine_run(on="web1"' in reason and "once more" in reason and not worker.asked
    # Whoever means it does it again, and is not told a second time.
    assert device_tools.DeviceGate.exact(worker.device_gate, {"name": "run_command", "args": {"cmd_command": "ssh maria@web1.example.com uptime"}}) is None


@pytest.mark.parametrize("tool, args, target", [
    ("ssh_connect", {"hostname": "10.0.0.9", "username": "root"}, "root@10.0.0.9"), ("ssh_connect", {"hostname": "10.0.0.9", "username": "root", "port": 2222}, "root@10.0.0.9:2222"),
    ("terminal_run", {"command": "ssh pi@raspberrypi"}, "pi@raspberrypi")])
def test_a_computer_that_is_no_device_yet_can_become_one(chat, tool, args, target):
    ran, reason = call(chat(), tool, **args)
    assert ran is None and f'machine_add(ssh="{target}")' in reason and "not on it" in reason


def test_nobody_is_sent_away_who_has_no_other_way(chat):
    gate = chat().device_gate
    for tool, args in (("ssh_connect", {"hostname": "h", "username": "u", "password": "p"}), ("run_command", {"cmd_command": "git push"}), ("read_file", {"path": "ssh"})):
        assert gate.exact({"name": tool, "args": args}) is None
    # In a security program's chat the other computers are its targets, not the user's own.
    worker = chat()
    worker.program = {"url": "x"}
    assert worker.device_gate.exact({"name": "run_command", "args": {"cmd_command": "ssh root@10.0.0.5"}}) is None


def test_the_engines_own_ways_name_the_better_one(chat):
    tools = [SimpleNamespace(name=name, description="As it was.") for name in ("ssh_connect", "ssh_run_command", "run_command", "terminal_run", "read_file")]
    once = [tool.description for tool in device_tools.reworded(tools)]
    assert once == [tool.description for tool in device_tools.reworded(tools)]  # said once, however often a list is gathered
    assert all("machine_run" in text and "As it was." in text for text in once[:4]) and once[4] == "As it was."

