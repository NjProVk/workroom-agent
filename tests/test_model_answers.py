"""What the engine does with an answer that went wrong: a broken tool call, an empty, filtered or cut-off
answer, a refusal no repeat can fix, a conversation too long for the server, a field or a second system
message the model does not take. With the real engine, against a scripted model server."""
from __future__ import annotations

import json
import queue
import time

import pytest

from fake_server import DONE, Api, chunk, data, text_plan, tool_plan
from sim_gui.services.settings import DEFAULT_ENGINE
from test_worker_integration import Client

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
OPTIONS = {"api_provider": "openai", "planning_enabled": False}


class Worker(Client):
    def turn(self, text, timeout=60, **more):
        """One turn's events, its errors too."""
        self.send(type="send", text=text, planning=False, **more)
        return self.rest(timeout)

    def rest(self, timeout=60):
        events, deadline = [], time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                events.append(self.events.get(timeout=1))
            except queue.Empty:
                assert self.process.poll() is None, "".join(self.stderr)[-3000:]
                continue
            if events[-1]["type"] == "turn_finished":
                return events
        raise AssertionError(f"The turn did not end: {[event['type'] for event in events[-12:]]}")


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """One engine for the tests that need no settings of their own; `script` answers its requests."""
    api = Api()
    worker = Worker(tmp_path_factory.mktemp("answers"), api, mode="agent", permission="bypassPermissions", extra_options=OPTIONS)
    yield api, worker
    worker.close()
    api.close()


@pytest.fixture
def engine(shared):
    api, worker = shared
    api.requests.clear()

    def run(script, text="Hello", **more):
        api.server.script = script
        return worker.turn(text, **more)
    run.api, run.worker = api, worker
    return run


def said(events):
    return "".join(str(event["payload"] or "") for event in events if event["type"] == "content")


def notices(events):
    return [event["payload"].get("key") for event in events if event["type"] == "notice" and isinstance(event["payload"], dict)]


def errors(events):
    return [event["payload"] for event in events if event["type"] == "error"]


def steps(*plans):
    """The first request of the turn gets the first plan, the next one the second…"""
    left = list(plans)
    return lambda request, number: left.pop(0) if left else text_plan("Done.")


# -- A broken tool call ----------------------------------------------------------------------------

@pytest.mark.parametrize("arguments", ['{"path": "C:\\new\\q.txt"}', '{"path": "a.txt"}}', '{"path": "a.txt",}', "{'path': 'a.txt'}",
                                       '```json\n{"path": "a.txt"}\n```', '["a.txt"]', "a.txt", "null"])
def test_a_broken_call_is_answered_with_an_error_the_model_can_act_on(engine, arguments):
    (engine.worker.project / "a.txt").write_text("the file's text", encoding="utf-8")
    events = engine(steps(tool_plan([("call_bad", "read_file", arguments)], text="Reading it. "),
                          tool_plan([("call_good", "read_file", {"path": "a.txt"})]), text_plan("I have read it.")))
    results = [event["payload"] for event in events if event["type"] == "tool_result"]
    assert [row["call_id"] for row in results] == ["call_bad", "call_good"]
    assert "not a valid JSON object" in results[0]["content"] and "No action was executed" in results[0]["content"]
    assert "the file's text" in results[1]["content"]
    # The model reads the error as that call's result, and its history holds a call any server takes.
    asked = engine.api.requests[1]["messages"]
    call = next(row for row in reversed(asked) if row.get("tool_calls"))["tool_calls"][0]
    assert call["id"] == "call_bad" and json.loads(call["function"]["arguments"]) == {}
    assert asked[-1]["tool_call_id"] == "call_bad" and asked[-1]["content"] == results[0]["content"]
    assert said(events) == "Reading it. \n\nI have read it." or said(events) == "Reading it. I have read it."


def test_a_broken_call_leaves_nothing_in_the_answers_after_it(engine):
    engine(steps(tool_plan([("call_x", "write_file", '{"path": "b.txt", "content": "a "quoted" word"}')], text="Writing. "), text_plan("Later.")))
    events = engine(steps(text_plan("The capital of France is Paris.")), "And the capital of France?")
    assert said(events) == "The capital of France is Paris."
    kept = json.loads((engine.worker.runtime / "memory.json").read_text(encoding="utf-8"))["messages"]
    assert not any(row.get("invalid_tool_calls") for row in kept)


def test_a_history_saved_with_a_broken_call_is_mended(tmp_path):
    from langchain_core.messages import AIMessage, HumanMessage
    from agent_sim.core.memory import ChatMemory
    from agent_sim.models.agent.run import AgentModel

    memory, broken = ChatMemory(), [{"id": "c1", "name": "write_file", "args": "{bad", "error": None}]
    memory.restore([HumanMessage(content="write it"), AIMessage(content="Writing.", invalid_tool_calls=broken),
                    HumanMessage(content="and?"), AIMessage(content="", invalid_tool_calls=broken)])
    kept = AgentModel._messages_to_langgraph(type("Model", (), {"memory": memory})())
    assert [str(message.content) for message in kept] == ["write it", "Writing.", "and?"]
    assert not any(getattr(message, "invalid_tool_calls", None) for message in kept)


def raw_call(*deltas):
    rows = [(data(chunk({"role": "assistant", "tool_calls": [delta]})), 0) for delta in deltas]
    return {"body": [*rows, (data(chunk({}, "tool_calls")), 0), (DONE, 0)]}


@pytest.mark.parametrize("deltas", [
    [{"index": 0, "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'}}],  # no id
    [{"index": 0, "function": {"name": "read_file", "arguments": '{"path":'}}, {"index": 0, "function": {"arguments": ' "a.txt"}'}}],
    [{"index": 0, "id": "c1", "function": {"name": "read_file", "arguments": '{"path":'}},  # the name in every piece
     {"index": 0, "id": "c1", "function": {"name": "read_file", "arguments": ' "a.txt"}'}}],
    [{"index": 0, "id": "c1", "function": {"name": "read_file", "arguments": {"path": "a.txt"}}}],  # an object, not a string
    [{"index": 0, "id": "c1", "function": {"name": "read_", "arguments": ""}}, {"index": 0, "function": {"name": "file", "arguments": '{"path": "a.txt"}'}}],
])
def test_calls_of_less_common_shapes_run(engine, deltas):
    (engine.worker.project / "a.txt").write_text("the file's text", encoding="utf-8")
    events = engine(steps(raw_call(*deltas), text_plan("Read.")))
    results = [event["payload"] for event in events if event["type"] == "tool_result"]
    assert [row["name"] for row in results] == ["read_file"] and "the file's text" in results[0]["content"]
    assert said(events) == "Read." and not errors(events)
    asked = engine.api.requests[1]["messages"]
    call = next(row for row in reversed(asked) if row.get("tool_calls"))["tool_calls"][0]
    assert call["id"] and asked[-1]["tool_call_id"] == call["id"]


# -- An answer that is not one ---------------------------------------------------------------------

THOUGHT = (data(chunk({"role": "assistant", "reasoning_content": "Let me think about it at length"})), 0)


@pytest.mark.parametrize("plan,key,note", [
    (text_plan(""), "answerEmpty", "empty"),
    ({"body": [THOUGHT, (data(chunk({}, "stop")), 0), (DONE, 0)]}, "answerEmpty", "empty"),
    ({"body": [(data(chunk({"role": "assistant", "content": ""}, "content_filter")), 0), (DONE, 0)]}, "answerFiltered", "filter"),
    ({"body": [THOUGHT, (data(chunk({}, "length")), 0), (DONE, 0)]}, "answerCut", "output limit"),
])
def test_an_answer_without_text_says_what_happened(engine, plan, key, note):
    events = engine(steps(plan))
    assert notices(events) == [key] and said(events) == ""
    assert not [event for event in events if event["type"] == "done" and "Task completed" in str(event["payload"])]
    # What the model reads of it later is in English and says the same.
    engine(steps(text_plan("ok")), "And now?")
    history = json.dumps(engine.api.requests[-1]["messages"], ensure_ascii=False)
    assert "Task completed" not in history and note in history


def test_an_answer_cut_at_the_output_limit_says_so(engine):
    events = engine(steps(text_plan("The beginning of a long answer", finish="length")))
    assert said(events) == "The beginning of a long answer" and notices(events) == ["answerCut"]


def test_tools_without_a_closing_word_are_not_called_a_completed_task(engine):
    (engine.worker.project / "a.txt").write_text("x", encoding="utf-8")
    events = engine(steps(tool_plan([("c1", "read_file", {"path": "a.txt"})]), text_plan("")))
    assert notices(events) == ["answerEmpty"]
    engine(steps(text_plan("ok")), "And now?")
    assert "Task completed" not in json.dumps(engine.api.requests[-1]["messages"])


# -- Refusals --------------------------------------------------------------------------------------

def refusal(status, message="no", **error):
    return {"status": status, "headers": {"Content-Type": "application/json"},
            "body": [(json.dumps({"error": {"message": message, **error}}).encode(), 0)]}


@pytest.mark.parametrize("plan", [*(refusal(status, f"Refused with {status}") for status in (400, 401, 402, 403, 404, 413, 422)),
                                  refusal(429, "Refused: you have no money left", code="insufficient_quota"),
                                  {"body": [(data(chunk({"role": "assistant", "content": ""})), 0),
                                            (data({"error": {"code": 401, "message": "Refused in the stream"}}), 0)]}])
def test_a_refusal_no_repeat_can_fix_is_one_request_and_one_message(engine, plan):
    events = engine(lambda request, number: plan)
    assert len(engine.api.requests) == 1
    assert len(errors(events)) == 1 and "Refused" in errors(events)[0] and notices(events) == []


def test_trouble_told_of_in_the_stream_before_any_text_is_waited_out(engine):
    broken = {"body": [(data(chunk({"role": "assistant", "content": ""})), 0), (data({"error": {"code": 502, "message": "Bad gateway"}}), 0)]}
    started = time.monotonic()
    events = engine(steps(broken, text_plan("Here it is.")))
    assert said(events) == "Here it is." and not errors(events) and len(engine.api.requests) == 2
    assert notices(events) == ["modelRetryBusy"] and time.monotonic() - started > 4


def test_a_connection_lost_in_the_middle_of_the_answer_is_not_asked_nine_times_at_once(engine):
    # A reset takes with it what was not read yet: on a busy computer the first half was gone before it was read.
    lost = {"body": [(data(chunk({"role": "assistant", "content": "The first half "})), 1)], "reset": True}
    started = time.monotonic()
    events = engine(steps(lost, text_plan("and the second.")))
    assert said(events).split() == ["The", "first", "half", "and", "the", "second."] and not errors(events)
    assert len(engine.api.requests) == 2 and "modelRetryOffline" in notices(events) and time.monotonic() - started > 1.5


def test_a_server_busy_after_stopped_thinking_is_asked_again(engine):
    api, worker = engine.api, engine.worker
    thinking = {"body": [(data(chunk({"role": "assistant", "reasoning_content": f"thought {i} "})), 0.1) for i in range(200)]}
    refuse = refusal(429, "Too many requests")
    refuse["headers"]["Retry-After"] = "1"
    api.server.script = steps(thinking, refuse, text_plan("The answer after all."))
    worker.send(type="send", text="Think", planning=False)
    worker.until("thinking")
    worker.send(type="stop_thinking")
    events = worker.rest()
    assert said(events) == "The answer after all." and not errors(events)
    assert "modelRetryLimit" in notices(events)


def test_a_refusal_after_stopped_thinking_is_told_of(engine):
    api, worker = engine.api, engine.worker
    thinking = {"body": [(data(chunk({"role": "assistant", "reasoning_content": f"thought {i} "})), 0.1) for i in range(200)]}
    api.server.script = steps(thinking, refusal(401, "Refused: a wrong key"))
    worker.send(type="send", text="Think", planning=False)
    worker.until("thinking")
    worker.send(type="stop_thinking")
    events = worker.rest()
    assert len(errors(events)) == 1 and "a wrong key" in errors(events)[0]


# -- A conversation too long for the server --------------------------------------------------------

def limited(limit):
    """A server that holds `limit` tokens (its characters / 4), whatever its list of models says."""
    def script(request, number):
        size = len(json.dumps(request["messages"], ensure_ascii=False)) // 4 + len(json.dumps(request.get("tools") or [])) // 4
        script.sizes.append(size)
        if size > limit:
            return refusal(400, f"This model's maximum context length is {limit} tokens. However, your messages resulted in {size} tokens. "
                                "Please reduce the length of the messages.", code="context_length_exceeded")
        if any("handoff summar" in str(row.get("content")) for row in request["messages"]):
            return text_plan("## Task and intent\nTalk about words.\n## Progress\nMany words were read.\n## Next step\nGo on.")
        return text_plan("Noted.")
    script.sizes = []
    return script


def grown(tmp_path, compaction):
    probe = Api()
    worker = Worker(tmp_path, probe, mode="agent", permission="bypassPermissions",
                    extra_options={**OPTIONS, "context_compression_enabled": compaction, "model_context_tokens": 200000})
    worker.turn("Hello")
    base = len(json.dumps(probe.requests[-1]["messages"])) // 4 + len(json.dumps(probe.requests[-1].get("tools") or [])) // 4
    return probe, worker, base


def test_a_chat_too_long_for_the_server_is_compacted_once_and_goes_on(tmp_path):
    api, worker, base = grown(tmp_path, True)
    try:
        api.server.script = script = limited(base + 5000)
        for number in range(5):
            events = worker.turn(f"Part {number}: " + "some words to remember " * 220)
            assert said(events) == "Noted." and not errors(events), number
        assert len([size for size in script.sizes if size > base + 5000]) == 1  # refused once; the limit is known since
        limits = [event["payload"]["ctx_limit"] for event in worker.turn("And now?") if event["type"] == "telemetry" and "ctx_limit" in event["payload"]]
        assert set(limits) == {base + 5000}
    finally:
        worker.close()
        api.close()


def test_with_compaction_off_a_chat_too_long_says_so_and_can_be_compacted(tmp_path):
    api, worker, base = grown(tmp_path, False)
    try:
        api.server.script = script = limited(base + 3000)
        for number in range(6):
            script.sizes.clear()
            events = worker.turn(f"Part {number}: " + "some words to remember " * 220)
            if script.sizes[0] > base + 3000:
                break
        assert len(script.sizes) == 1 and notices(events) == ["contextTooLong"]
        told = next(event["payload"] for event in events if event["type"] == "notice")
        assert told["params"] == {"limit": base + 3000} and told["ended"] == "too_long" and not errors(events)
        worker.send(type="command", text="/compact")
        worker.rest()
        assert said(worker.turn("And now?")) == "Noted."
    finally:
        worker.close()
        api.close()


# -- What a model does not take ---------------------------------------------------------------------

def test_a_refused_field_of_the_users_own_stays_out_and_is_told_of_once(tmp_path):
    def script(request, number):
        if "temperature" in request:
            return refusal(400, "Unsupported parameter: 'temperature' is not supported with this model.", param="temperature")
        return text_plan("An answer.")
    api = Api(script)
    worker = Worker(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={**OPTIONS, "sampling": {"temperature": 0.7}})
    try:
        first = worker.turn("Hello", sampling={"temperature": 0.7})
        assert said(first) == "An answer." and not errors(first) and len(api.requests) == 2
        assert notices(first) == ["fieldRefused"]
        assert next(event["payload"]["detail"] for event in first if event["type"] == "notice") == "temperature"
        second = worker.turn("Again", sampling={"temperature": 0.7})
        assert said(second) == "An answer." and notices(second) == [] and len(api.requests) == 3
    finally:
        worker.close()
        api.close()


def test_a_server_that_wants_one_system_message_gets_the_summary_in_it(tmp_path):
    strict = {"on": True}

    def script(request, number):
        roles = [row["role"] for row in request["messages"]]
        if any("handoff summar" in str(row.get("content")) for row in request["messages"]):
            return text_plan("## Task and intent\nTalk about ZEBRAS.\n## Progress\nMany words were read.\n## Next step\nGo on.")
        if strict["on"] and "system" in roles[1:]:  # Qwen3.5's own template
            return refusal(500, "System message must be at the beginning.")
        return text_plan("An answer.")
    api = Api(script)
    worker = Worker(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options=OPTIONS)
    try:
        for text in ("One", "Two", "Three"):
            worker.turn(text + " word" * 400)
        worker.send(type="command", text="/compact")
        worker.rest()
        api.requests.clear()
        events = worker.turn("Go on")
        assert said(events) == "An answer." and not errors(events) and len(api.requests) == 2
        refused, taken = ([row["role"] for row in request["messages"]] for request in api.requests)
        # Only a server that refused gets another beginning: the others keep their cache.
        assert refused[:2] == ["system", "system"] and taken.count("system") == 1
        assert "ZEBRAS" in str(api.requests[1]["messages"][0]["content"])
        api.requests.clear()
        worker.turn("And on")
        assert len(api.requests) == 1
    finally:
        worker.close()
        api.close()


def test_a_server_that_turns_a_picture_away_is_told_of_once(tmp_path):
    """The app hands a question about the screen to a model that sees (sim_gui/screen_ask.py)."""
    path = tmp_path / "runtime" / "core" / "attachments" / "screen.png"  # where the app puts what comes with a message
    path.parent.mkdir(parents=True)

    def script(request, number):
        if "image_url" in json.dumps(request["messages"]):
            return refusal(400, "This model does not support image input.")
        return tool_plan([("c1", "view_image", {"file_path": str(path)})]) if number == 0 else text_plan("I cannot see it.")
    api = Api(script)
    worker = Worker(tmp_path, api, mode="agent", permission="default", extra_options={**OPTIONS, "disabled_tools": ["run_command", "write_file"]})
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 60)
    try:
        events = worker.turn(f"What is this? {path}")
        assert said(events) == "I cannot see it." and [event["type"] for event in events].count("vision_refused") == 1
        offered = {tool["function"]["name"] for tool in api.requests[0]["tools"]}
        assert "view_image" in offered and not {"run_command", "write_file"} & offered
    finally:
        worker.close()
        api.close()
