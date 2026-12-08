"""What keeps the server's prompt cache: planning with the executor's own request, the permission
mode told with the user's message, a fixed tool list for deferred tools, and a chat's slot saved to
the server's disk while a subagent or another chat uses it."""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
if DEFAULT_ENGINE.exists() and str(DEFAULT_ENGINE.parent) not in sys.path:
    sys.path.insert(0, str(DEFAULT_ENGINE.parent))


def planning_and_execution(requests):
    plan = next(index for index, request in enumerate(requests)
                if "PLANNING PHASE" in json.dumps(request["messages"], ensure_ascii=False))
    return requests[plan], requests[plan + 1]


def last_user(request):
    return next(str(message.get("content")) for message in reversed(request["messages"]) if message["role"] == "user")


# -- Planning ------------------------------------------------------------------------------------
@ENGINE
def test_the_plan_is_made_with_the_executors_own_request(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Hello there", planning=False)
        client.until("turn_finished")
        client.send(type="send", text="Create result.txt", planning=True)
        client.until("turn_finished")
        plan, execution = planning_and_execution(api.requests)
        # Everything before the user's message is the same, so the server's cache serves both.
        assert plan["messages"][0] == execution["messages"][0]
        assert plan["tools"] == execution["tools"] and plan["tools"]
        assert plan["messages"][:-1] == execution["messages"][:-1]
        assert last_user(plan).startswith("Create result.txt") and last_user(execution).startswith("Create result.txt")
        assert "<plan>" in last_user(execution) and "PLANNING PHASE" not in last_user(execution)
        assert "## EXECUTION PHASE" in plan["messages"][0]["content"]
        # The plan still shows as its own step.
        assert any(event["type"] == "tool_call" and event["payload"].get("name") == "planning" for event in client.seen)
    finally:
        client.close()


@ENGINE
@pytest.mark.parametrize("planning", [True, False])
def test_each_turn_starts_with_the_request_of_the_turn_before(tmp_path, api, planning):
    """A model server holds a conversation's states where earlier requests ended (Strata, llama.cpp
    on hybrid models): a request that rewrites anything before that is read again in full. So the
    history keeps the user's message as it was sent, with its plan and working memory, and each
    turn's requests begin with the first working request of the turn before."""
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"persistent_memory": True})
    try:
        for text in ("Create result.txt", "Create result.txt again", "And once more"):
            client.send(type="send", text=text, planning=planning)
            client.until("turn_finished")
        turns, current = [], None
        for request in api.requests:
            if not request.get("tools"):
                continue  # the app's own requests beside the chat (a title)
            asked = next(str(message.get("content")) for message in request["messages"] if message["role"] == "user"
                         and message is [row for row in request["messages"] if row["role"] == "user"][-1])
            if current is None or not asked.startswith(current["asked"]):
                current = {"asked": asked.split("\n\n## EXECUTION PHASE")[0].split("\n\n[SYSTEM: PLANNING PHASE")[0], "requests": []}
                turns.append(current)
            current["requests"].append(request)
        assert len(turns) == 3, [turn["asked"][:40] for turn in turns]
        for before, after in zip(turns, turns[1:]):
            # The first request that works (not the plan): it carries the plan and the working memory.
            working = next(request for request in before["requests"]
                           if "PLANNING PHASE" not in str(request["messages"][-1].get("content")))
            for request in after["requests"]:
                assert request["messages"][:len(working["messages"])] == working["messages"]
        kept = [str(message.get("content")) for message in turns[-1]["requests"][0]["messages"] if message["role"] == "user"]
        assert ("<plan>" in kept[0]) is planning and "PERSISTENT WORKING MEMORY" in kept[1]
    finally:
        client.close()


@ENGINE
def test_the_planner_of_before_has_its_own_prompt_when_switched_off(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"planning_shared_prefix": False})
    try:
        client.send(type="send", text="Create result.txt", planning=True)
        client.until("turn_finished")
        plan, execution = planning_and_execution(api.requests)
        assert "CRITICAL RULES FOR PLANNING" in plan["messages"][0]["content"]
        assert plan["messages"][0] != execution["messages"][0] and not plan.get("tools")
    finally:
        client.close()


@ENGINE
def test_the_planning_phase_refuses_writes_and_runs_reads():
    from agent_sim.core.runtime import PLANNING, planning_phase, planning_refusal
    from agent_sim.core.tool_meta import get_tool_meta
    with planning_phase("read"):
        assert planning_refusal("write_file", get_tool_meta("write_file"))
        assert planning_refusal("run_command", get_tool_meta("run_command"))
        assert not planning_refusal("read_file", get_tool_meta("read_file"))
        assert not planning_refusal("tool_search", get_tool_meta("tool_search"))
    with planning_phase("none"):
        assert planning_refusal("read_file", get_tool_meta("read_file"))
    assert PLANNING.get() is None and not planning_refusal("write_file", get_tool_meta("write_file"))


# -- The permission mode -----------------------------------------------------------------------------
@ENGINE
def test_the_mode_comes_with_the_message_and_the_system_prompt_stays(tmp_path, api):
    api.tool_override = ("list_directory", {"path": "."})  # reads only: no approval in any mode
    client = Client(tmp_path, api, mode="agent", permission="plan", extra_options={"notifications_ready": True})
    try:
        client.send(type="send", text="Look around", planning=False)
        client.until("turn_finished")
        first = api.requests[-1]
        assert "Permission mode: PLAN" not in first["messages"][0]["content"]
        assert "Permission mode: PLAN" in last_user(first) and "<permission_state>" in last_user(first)
        assert "Planning is off for this turn" in last_user(first)
        count = len(api.requests)
        client.send(type="send", text="And now?", planning=False)
        client.until("turn_finished")
        second = api.requests[count]
        assert "<permission_state>" not in last_user(second)  # told once, until it changes
        client.send(type="permission", mode="acceptEdits")  # writes go ahead; commands still ask
        count = len(api.requests)
        client.send(type="send", text="Go ahead", planning=False)
        client.until("turn_finished", timeout=90)
        third = api.requests[count]
        assert "no longer PLAN" in last_user(third) and "Right now these tools ask for approval" in last_user(third)
        # The same system prompt in every mode: the server keeps the conversation in its cache.
        assert first["messages"][0] == second["messages"][0] == third["messages"][0]
    finally:
        client.close()


@ENGINE
def test_the_mode_in_the_system_prompt_is_the_way_before(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="plan", extra_options={"mode_in_system_prompt": True})
    try:
        client.send(type="send", text="Look around", planning=False)
        client.until("turn_finished")
        request = api.requests[-1]
        assert "Permission mode: PLAN" in request["messages"][0]["content"]
        assert "<permission_state>" not in last_user(request)
        assert "Planning is off for this turn" in request["messages"][0]["content"]
    finally:
        client.close()


# -- Deferred tools ------------------------------------------------------------------------------------
@ENGINE
def test_deferred_tools_are_called_through_a_fixed_tool(tmp_path, api):
    api.tool_rounds = 2
    api.tool_override = (lambda results: ("tool_search", {"query": "select:todo_list"}) if results == 0
                         else ("use_tool", {"name": "todo_list", "arguments": {}}), None)
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"full_tools_and_skills": False})
    try:
        client.send(type="send", text="What is on the list?", planning=False)
        client.until("turn_finished")
        rounds = [request for request in api.requests if request.get("tools")]
        assert len(rounds) >= 3
        names = [tool["function"]["name"] for tool in rounds[0]["tools"]]
        assert "use_tool" in names and "tool_search" in names and "todo_list" not in names
        # Loading a schema changes neither the tools nor the system prompt.
        assert all(request["tools"] == rounds[0]["tools"] for request in rounds)
        assert all(request["messages"][0] == rounds[0]["messages"][0] for request in rounds)
        assert "use_tool(name, arguments)" in rounds[0]["messages"][0]["content"]
        found = json.dumps(rounds[1]["messages"], ensure_ascii=False)
        assert "todo_list" in found and "Call these through use_tool" in found
        # The call shows, and runs, as the tool's own.
        calls = [event["payload"]["name"] for event in client.seen if event["type"] == "tool_call"]
        results = [event["payload"] for event in client.seen if event["type"] == "tool_result"]
        assert "todo_list" in calls and "use_tool" not in calls
        assert any(result.get("name") == "todo_list" and "Error" not in str(result.get("content")) for result in results)
    finally:
        client.close()


@ENGINE
def test_the_fixed_list_and_the_old_one():
    from langchain_core.tools import StructuredTool
    from agent_sim.core.tool_search import STABLE_TOOLS, ToolCatalog

    def make(name):
        return StructuredTool.from_function(lambda: name, name=name, description=name + " tool")
    catalog = ToolCatalog([make("read_file"), make("todo_list"), make("task_output")])
    catalog.tools["tool_search"] = make("tool_search")
    before = STABLE_TOOLS["enabled"]
    try:
        STABLE_TOOLS["enabled"] = True
        catalog.tools["use_tool"] = catalog.make_use_tool()
        exposed = [tool.name for tool in catalog.exposed()]
        deferred = catalog.deferred_names()
        catalog.search("select:todo_list")
        assert [tool.name for tool in catalog.exposed()] == exposed and catalog.deferred_names() == deferred
        assert "todo_list" in deferred and "use_tool" in exposed
        assert "No action was executed" in catalog.tools["use_tool"].invoke({"name": "nothing"})
        STABLE_TOOLS["enabled"] = False
        catalog.search("select:todo_list")
        assert "todo_list" in [tool.name for tool in catalog.exposed()]  # the way before
    finally:
        STABLE_TOOLS["enabled"] = before


# -- A chat's slot saved and loaded back ------------------------------------------------------------------
class SlotServer(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
        self.server.calls.append((self.path, body.get("filename"), self.headers.get("Authorization")))
        if self.server.refuse:
            self.send_response(501)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": {"code": 501, "message": "This server does not support slots action"}}).encode())
            return
        action = "save" if "action=save" in self.path else "restore"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"id_slot": 0, "filename": body.get("filename"),
                                     ("n_saved" if action == "save" else "n_restored"): 20000}).encode())


@pytest.fixture
def slots():
    server = ThreadingHTTPServer(("127.0.0.1", 0), SlotServer)
    server.calls, server.refuse = [], False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def as_subagent(identifier, call):
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    token = CURRENT_SUBAGENT.set({"id": identifier})
    try:
        return call()
    finally:
        CURRENT_SUBAGENT.reset(token)


def test_the_chats_cache_is_saved_before_a_subagent_and_loaded_back(tmp_path, slots):
    from sim_gui.engine.slot_keeper import SlotKeeper, server_root
    url = f"http://127.0.0.1:{slots.server_port}/v1/chat/completions"
    assert server_root(url) == f"http://127.0.0.1:{slots.server_port}"
    notes = []
    keeper = SlotKeeper(tmp_path / "slot-cache.json", "chatA", min_tokens=8000, notify=lambda *args: notes.append(args))
    keeper.enabled, keeper.default_slot = True, 0
    headers = {"Authorization": "Bearer local", "Content-Type": "application/json"}
    first = keeper.before(url, {"messages": []}, headers)
    assert slots.calls == [] and first["owner"] == "chatA"
    keeper.after(first, {"prompt": 30000, "completion": 500})
    # A subagent takes the slot: the chat's cache goes to the server's disk first.
    done = as_subagent("s1", lambda: keeper.before(url, {"messages": []}, headers))
    assert slots.calls[0][0].startswith("/slots/0?action=save") and slots.calls[0][1] == "agentsim-chatA.bin"
    assert slots.calls[0][2] == "Bearer local" and done["saved"] == 20000
    as_subagent("s1", lambda: keeper.after(done, {"prompt": 3000, "completion": 100}))
    # The chat comes back: its cache is loaded back; the subagent's is not saved.
    back = keeper.before(url, {"messages": []}, headers)
    assert [call[0].split("?")[1] for call in slots.calls] == ["action=save", "action=restore"]
    assert slots.calls[1][1] == "agentsim-chatA.bin" and back["restored"] == 20000
    # Its own slot again: nothing to do.
    keeper.after(back, {"prompt": 31000, "completion": 300})
    keeper.before(url, {"messages": []}, headers)
    assert len(slots.calls) == 2 and not notes
    # Another chat in another engine process shares the record: chat A is saved for it.
    other = SlotKeeper(tmp_path / "slot-cache.json", "chatB", min_tokens=8000)
    other.enabled, other.default_slot = True, 0
    other.before(url, {"messages": []}, headers)
    assert slots.calls[-1][0].startswith("/slots/0?action=save") and slots.calls[-1][1] == "agentsim-chatA.bin"


def test_a_short_cache_is_not_saved_and_a_refusing_server_is_left_alone(tmp_path, slots):
    from sim_gui.engine.slot_keeper import SlotKeeper
    url = f"http://127.0.0.1:{slots.server_port}/v1/chat/completions"
    notes = []
    keeper = SlotKeeper(tmp_path / "slot-cache.json", "chatA", min_tokens=8000, notify=lambda *args: notes.append(args))
    keeper.enabled = True
    assert keeper.before(url, {"messages": []}, {}) is None  # the slot is unknown: nothing done
    keeper.default_slot = 0
    keeper.after(keeper.before(url, {"messages": []}, {}), {"prompt": 900, "completion": 10})
    as_subagent("s1", lambda: keeper.before(url, {"messages": []}, {}))
    assert slots.calls == []  # 910 tokens: the server reads them faster than a file
    keeper.after(keeper.before(url, {"messages": []}, {}), {"prompt": 40000, "completion": 10})
    slots.refuse = True
    assert as_subagent("s2", lambda: keeper.before(url, {"messages": []}, {})) is None
    assert notes and notes[0][0] == "slotSaveRefused" and len(slots.calls) == 1
    keeper.before(url, {"id_slot": 0, "messages": []}, {})
    assert len(slots.calls) == 1 and len(notes) == 1  # not asked again


def test_the_timeline_shows_the_cache_on_the_servers_disk():
    from sim_gui.engine.turn_timeline import TurnTimeline
    sent = []
    line = TurnTimeline(lambda kind, payload: sent.append(payload))
    line.begin("x")
    line.model_call({"agent": None, "queued": [1.0, 2.0], "slot_at": [2.0, 4.5], "slot_cache": {"restored": 20000},
                     "sent": 4.5, "first": 5.0, "write_start": 5.0, "write_end": 6.0, "end": 6.0})
    spans = line.turn["spans"]
    slot = next(span for span in spans if span["kind"] == "slot")
    assert slot["start"] == 2.0 and slot["end"] == 4.5 and slot["restored"] == 20000
