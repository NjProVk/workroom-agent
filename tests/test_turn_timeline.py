"""What a turn's time went on, as the engine writes it down: each call once, the waits named, the beginning never lost."""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import random
import threading
import time

import httpx2
import pytest

from sim_gui.engine import model_gate
from sim_gui.engine.turn_timeline import SPANS, TurnTimeline, read_again
from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import bridge_with_chat
from test_waiting_line import PAUSE, WORD, ask, model  # noqa: F401 (fixture)


def line():
    sent = []
    made = TurnTimeline(lambda kind, payload: sent.append(payload))
    made.begin("Fix it")
    return made, sent


def shown(made, sent):
    made.publish(force=True)
    return sent[-1]["spans"]


class Lasting(BaseHTTPRequestHandler):
    """A server that keeps its connection, as clouds and llama.cpp do: the end of its answer comes after its last word."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        time.sleep(PAUSE)
        for part in (*(b"data: " + json.dumps(WORD).encode() + b"\n\n" for _ in range(2)), b"data: [DONE]\n\n", b""):
            self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
            self.wfile.flush()
            time.sleep(0.02)


@pytest.mark.parametrize("sync", [False, True])
def test_an_answer_read_by_the_openai_client_is_one_call(model, sync):  # noqa: F811
    """The client goes over what is left of the stream once more after the answer's end: that was written down as a second
    call, whose reading of the prompt had taken as long as the whole answer."""
    import openai
    server = ThreadingHTTPServer(("127.0.0.1", 0), Lasting)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    asked = {"model": "m", "stream": True, "messages": [{"role": "user", "content": "Hi"}]}
    reach = {"base_url": f"http://127.0.0.1:{server.server_port}/v1", "api_key": "x", "max_retries": 0}

    async def go():
        async with openai.AsyncOpenAI(**reach) as client:
            return [piece async for piece in await client.chat.completions.create(**asked)]
    try:
        if sync:
            with openai.OpenAI(**reach) as client:
                pieces = list(client.chat.completions.create(**asked))
        else:
            pieces = asyncio.run(go())
    finally:
        server.shutdown()
        server.server_close()
    assert len(pieces) == 2
    assert len(model.calls) == 1 and model.calls[0]["write_start"] - model.calls[0]["sent"] > PAUSE * 0.8


@pytest.mark.parametrize("sync", [False, True])
def test_a_refused_request_is_told_with_its_answer(model, sync):  # noqa: F811
    model.status = 429
    ask(model, httpx2, sync=sync)
    assert [call.get("refused") for call in model.calls] == [429]
    made, sent = line()
    made.model_call(model.calls[0])
    [span] = shown(made, sent)
    assert span["kind"] == "retry" and span["label"] == "429" and span["end"] - span["start"] > PAUSE * 0.8


def test_a_request_the_server_refused_is_not_the_last_it_has_read(model):  # noqa: F811
    """Asked again after a refusal, the same request looked like one with nothing changed: a chat's first words had "the
    server lost its cache" for a reason, and a changed system prompt went unnamed."""
    model_gate.CACHE_SEEN.clear()
    for status in (429, 429, 200):
        model.status = status
        ask(model, httpx2)
    assert [(call.get("refused"), call["cause"]) for call in model.calls] == [(429, "first"), (429, "first"), (None, "first")]
    body = {"model": "m", "messages": [{"role": "system", "content": "One."}, {"role": "user", "content": "Hi"}]}
    model_gate.CACHE_SEEN.clear()
    model_gate.cache_facts(body)
    changed = {**body, "messages": [{"role": "system", "content": "Two."}, *body["messages"][1:]]}
    assert model_gate.cache_facts(changed)["cause"] == "system"
    model_gate.refused_unread()
    assert model_gate.cache_facts(changed)["cause"] == "system"


def test_a_server_that_is_not_there_is_a_refusal_too(model):  # noqa: F811
    model.shutdown()
    model.server_close()
    with pytest.raises(httpx2.ConnectError):
        ask(model, httpx2)
    assert [call.get("refused") for call in model.calls] == [0]


def test_a_request_stopped_before_the_answer_was_still_being_read(model):  # noqa: F811
    async def go():
        task = asyncio.create_task(asyncio.to_thread(lambda: None))
        await task
        async with httpx2.AsyncClient(trust_env=False) as client:
            asked = asyncio.create_task(client.post(f"http://127.0.0.1:{model.server_port}/v1/chat/completions", json={"model": "m", "messages": []}))
            await asyncio.sleep(PAUSE * 0.4)
            asked.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asked
    asyncio.run(go())
    assert len(model.calls) == 1 and "refused" not in model.calls[0]
    made, sent = line()
    made.model_call(model.calls[0])
    assert [span["kind"] for span in shown(made, sent)] == ["prompt"]


def test_the_pause_before_asking_again_is_named_and_ends_with_the_turn():
    from sim_gui.engine.turn_support import retry_notice
    made, sent = line()
    made.retry(retry_notice({"reason": "rate_limit", "wait": 20, "attempt": 1, "attempts": 4}))
    made.retry(retry_notice({"reason": "busy", "wait": 5, "attempt": 1, "attempts": 4, "detail": "Error code: 503 - overloaded, 512 waiting"}), agent="a1")
    made.retry(retry_notice({"reason": "unreachable", "wait": 2, "attempt": 1, "attempts": 3, "detail": "All connection attempts failed"}), agent="a2")
    made.retry(retry_notice({"reason": "rate_limit", "long": True, "until": "13:00"}))  # no pause: the turn ends here
    first, second, third = shown(made, sent)
    assert (first["lane"], first["kind"], first["label"], round(first["end"] - first["start"])) == ("model", "retry", "429", 20)
    assert first["pause"] is True  # the refusal before it is a span of its own: the two are one try
    assert (second["lane"], second["label"], round(second["end"] - second["start"])) == ("agent:a1", "503", 5) and third["label"] == ""
    made.end()  # stopped by the user in the middle of the pause
    assert all(span["end"] <= sent[-1]["ended"] for span in sent[-1]["spans"])


def busy(made, calls, start, lane=None, seed=1):
    """A subagent's or the agent's work as it comes: short calls to the model and short tools."""
    pick, at = random.Random(seed), start
    for number in range(calls):
        read, think, write = pick.uniform(0.2, 2), pick.uniform(0, 3), pick.uniform(0.1, 1)
        made.model_call({"agent": lane, "sent": at, "first": at + read, "think_start": at + read, "think_end": at + read + think,
                         "write_start": at + read + think, "write_end": at + read + think + write, "end": at + read + think + write,
                         "cached": 1000, "fresh": 10, "prompt": 1010})
        at += read + think + write
        made.add({"lane": "tools" if lane is None else made.lane(lane), "kind": "tool", "start": at, "end": at + 0.5, "label": "grep",
                  **({"failed": True} if number % 50 == 0 else {})})
        at += 0.5
    return at


def sums(spans):
    told = {}
    for span in spans:
        for kind, seconds in (span["sums"] if span["kind"] == "steps" else {span["kind"]: span["end"] - span["start"]}).items():
            told[kind] = told.get(kind, 0) + seconds
    return told


def test_a_long_turn_keeps_its_beginning_folded_and_every_second_of_it():
    made, sent = line()
    start = made.turn["started"] = time.time() - 9000
    made.subagent({"id": "a1", "name": "Competitors", "status": "running"})
    made.turn["spans"][0]["start"] = start + 5
    made.waiting("tool", start + 1, start + 4, "run_command")
    whole, plain = [], made.add

    def add(span):
        whole.append(dict(span))
        return plain(span)
    made.add = add
    busy(made, 500, busy(made, 300, start + 6, "a1"))
    spans = shown(made, sent)
    assert len(spans) <= SPANS and len(whole) == 3200
    # The first step is still where it was, and nothing between the steps is missing.
    assert abs(min(span["start"] for span in spans if span["kind"] != "approval") - (start + 5)) < 0.01
    told, was = sums(span for span in spans if span["kind"] not in {"run", "approval"}), sums(whole)
    assert all(abs(told[kind] - was[kind]) < 0.5 for kind in was), (told, was)
    folded = [span for span in spans if span["kind"] == "steps"]
    assert sum(span["calls"] for span in folded) + sum(span["kind"] == "prompt" for span in spans) == 800
    assert sum(span["cached"] for span in folded) + sum(span.get("cached", 0) for span in spans if span["kind"] == "prompt") == 800_000
    assert sum(span["failed"] for span in folded if "failed" in span) + sum(bool(span.get("failed")) for span in spans if span["kind"] == "tool") == 16
    # Each lane's own: folding never mixes a subagent's work with the agent's. A name and a wait for the user stay.
    assert {span["lane"] for span in folded} >= {"agent:a1", "model"}
    assert any(span["kind"] == "run" and span["label"] == "Competitors" for span in spans) and any(span["kind"] == "approval" for span in spans)
    # What happens now is not folded, nor is a step that took long.
    assert spans[-1]["kind"] == "tool" and spans[-1]["label"] == "grep"


def test_a_long_step_is_never_folded_away():
    made, sent = line()
    start = made.turn["started"] = time.time() - 4000
    at = busy(made, 20, start)
    made.add({"lane": "tools", "kind": "tool", "start": at, "end": at + 600, "label": "run_command"})
    busy(made, 400, at + 600)
    assert any(span["kind"] == "tool" and span["label"] == "run_command" and round(span["end"] - span["start"]) == 600 for span in shown(made, sent))


def test_a_tool_that_still_runs_is_closed_even_after_folding():
    made, sent = line()
    start = made.turn["started"] = time.time() - 3000
    made.tool_start("c1", "run_command")
    made.turn["spans"][-1]["start"] = start
    busy(made, 400, start + 1)
    assert any(span["end"] is None for span in shown(made, sent))
    made.tool_end("c1")
    assert not any(span["end"] is None for span in shown(made, sent))


def test_the_gate_reports_a_refusal_nowhere_but_there():
    """A refused request has no figures and no words: the count of calls and the cache leave it out."""
    made, sent = line()
    made.model_call({"sent": 10.0, "end": 12.0, "refused": 503})
    made.model_call({"sent": 12.0, "end": 12.5, "refused": 0})
    assert [(span["kind"], span["label"]) for span in shown(made, sent)] == [("retry", "503"), ("retry", "")]
    assert model_gate.TIMELINE is not None


def told(made, calls):
    """Calls as the gate hands them on: (body, cached, fresh), or None for the body of a compaction's own request."""
    for number, (body, cached, fresh) in enumerate(calls):
        meta = {"agent": None, "summary": True} if body is None else model_gate.call_facts(body)
        at, usage = made.turn["started"] + number, {"prompt": cached + fresh, "completion": 10, "cached": cached, "fresh": fresh}
        model_gate.USAGE.report("http://x", usage, meta)
        made.model_call({**meta, "sent": at, "first": at + 0.4, "write_start": at + 0.4, "end": at + 0.8, **usage})


def test_a_long_new_message_and_a_summary_are_no_loss_of_the_cache():
    """Lost is what the server held after this agent's last request, in the turn before too, and did not find now."""
    model_gate.CACHE_SEEN.clear()
    system, ask, answer = {"role": "system", "content": "s" * 4000}, {"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}
    first, second = [system, ask], [system, ask, answer, {"role": "user", "content": "d" * 120000}]
    third = [*second, answer, ask]
    made, sent = line()
    told(made, [({"model": "m", "messages": first}, 0, 1100)])
    made.begin("A document pasted")
    told(made, [({"model": "m", "messages": second}, 1100, 30000), ({"model": "m", "messages": third}, 31100, 300), (None, 0, 30000),
                ({"model": "m", "messages": [system, ask]}, 1000, 1500)])
    prompts = [span for span in shown(made, sent) if span["kind"] == "prompt"]
    assert [span.get("again", 0) for span in prompts] == [0, 0, 0, 0] and [bool(span.get("summary")) for span in prompts] == [False, False, True, False]
    # The first request of a turn that finds nothing of what was there is one, by the server's own count of the last.
    told(made, [({"model": "m", "messages": third}, 2400, 29000)])
    made.begin("Again")
    told(made, [({"model": "m", "messages": [*third, ask]}, 0, 31500)])
    [span] = [span for span in shown(made, sent) if span["kind"] == "prompt"]
    assert (span["again"], span["cause"]) == (31400, "")
    assert read_again({"cached": 28000, "fresh": 3000, "held": 30900}) == 0  # what a turn's end costs


def test_a_loss_of_the_cache_is_not_folded_away():
    made, sent = line()
    start = made.turn["started"] = time.time() - 9000
    for number in range(400):
        at, lost = start + number * 20, number in {10, 11}
        made.model_call({"agent": None, "sent": at, "first": at + 1, "write_start": at + 1, "end": at + 6, "cause": "system" if number == 11 else "",
                         "cached": 0 if lost else 40000, "fresh": 40300 if lost else 300, "held": 40000 if number else 0})
        made.add({"lane": "tools", "kind": "tool", "start": at + 6, "end": at + 19, "label": "grep"})
    packs = [span for span in shown(made, sent) if span["kind"] == "steps"]
    assert packs and sum(span["losses"] for span in packs) == 2 and sum(span["again"] for span in packs) == 80000
    causes = [cause for span in packs for cause in span["causes"].items()]
    assert sorted(causes) == [("", 40000), ("system", 40000)]


@pytest.fixture
def clock(monkeypatch):
    """The timeline's own time, moved by hand."""
    now = [time.time() - 600]
    monkeypatch.setattr("sim_gui.engine.turn_timeline.time", type("Clock", (), {"time": staticmethod(lambda: now[0]), "monotonic": staticmethod(lambda: now[0])}))
    return now


def test_a_subagent_that_works_on_after_the_answer_writes_nothing_into_the_turn(clock):
    """Begun in the background, it worked through a short turn and beyond: its later steps lay after that turn's end, and
    the detailed view could show none of the chat's turns."""
    kept, now = {}, clock
    made = TurnTimeline(lambda kind, turn: kept.__setitem__(turn["id"], turn))
    call = lambda agent=None: made.model_call({"agent": agent, "sent": now[0], "first": now[0] + 1, "write_start": now[0] + 1, "write_end": now[0] + 3, "end": now[0] + 3, "cached": 10, "fresh": 5})
    made.begin("Check it in the background")
    made.subagent({"id": "w1", "name": "Reviewer", "status": "running"})
    now[0] += 5
    made.tool_start("t1", "run_command", agent="w1")
    made.end()
    now[0] += 20
    made.begin("What time is it?")
    call()
    now[0] += 3
    made.end()
    now[0] += 15
    made.tool_end("t1")
    call("w1")
    now[0] += 3
    made.subagent({"id": "w1", "name": "Reviewer", "status": "completed"})
    made.publish(force=True)
    first, second = kept.values()
    for turn in (first, second):
        assert all(turn["started"] <= span["start"] <= span["end"] <= turn["ended"] for span in turn["spans"]), turn
    # It is seen at work through the second turn, and each says that it went on.
    assert [(span["lane"], span["kind"], span["label"]) for span in second["spans"] if span["lane"] == "agent:w1"] == [("agent:w1", "run", "Reviewer")]
    assert first["after"] == {"agent:w1": {"label": "Reviewer", "until": None}}
    assert second["after"]["agent:w1"]["label"] == "Reviewer" and round(second["after"]["agent:w1"]["until"] - second["ended"]) == 18
    # A step that began before the end stays, as far as the end.
    made.begin("Third")
    made.model_call({"agent": "w2", "sent": now[0], "write_start": now[0] + 1, "end": now[0] + 9})
    now[0] += 4
    made.end()
    made.model_call({"agent": "w2", "sent": now[0] - 1, "write_start": now[0] + 1, "end": now[0] + 9})
    third = list(kept.values())[-1] if made.publish(force=True) is None else None
    assert [span["kind"] for span in third["spans"]] == ["prompt", "write", "prompt"] and max(span["end"] for span in third["spans"]) <= third["ended"]


def test_what_goes_on_now_is_in_the_record(model, clock):  # noqa: F811
    """A call to the model was written down when it was over and a card when it was answered: until then the turn "had
    nothing in it yet", and a wait for the user was the tool's time."""
    made, sent = line()
    kinds = lambda: [(span["kind"], span["end"] is None) for span in shown(made, sent)]
    start = clock[0]
    made.model_call({"agent": None, "sent": start})
    assert kinds() == [("prompt", True)]
    made.model_call({"agent": None, "sent": start, "think_start": start + 2})
    assert kinds() == [("prompt", False), ("think", True)]
    made.model_call({"agent": None, "sent": start, "think_start": start + 2, "write_start": start + 5})
    assert kinds() == [("prompt", False), ("think", False), ("write", True)]
    made.model_call({"agent": None, "sent": start, "first": start + 2, "think_start": start + 2, "think_end": start + 5, "write_start": start + 5, "write_end": start + 6, "end": start + 6})
    assert kinds() == [("prompt", False), ("think", False), ("write", False)]
    clock[0] += 6
    made.tool_start("c1", "run_command")
    card = made.waiting("tool", clock[0], label="run_command")
    assert kinds()[-2:] == [("tool", True), ("approval", True)]
    clock[0] += 9
    made.answered(card)
    assert shown(made, sent)[-1]["end"] - shown(made, sent)[-1]["start"] == 9 and kinds()[-2:] == [("tool", True), ("approval", False)]
    made.model_call({"agent": None, "sent": clock[0]})
    made.end()
    assert all(span["end"] for span in sent[-1]["spans"])


@pytest.mark.parametrize("sync", [False, True])
def test_the_gate_tells_of_a_call_at_each_of_its_steps(model, monkeypatch, sync):  # noqa: F811
    told = []
    monkeypatch.setattr(model_gate.TIMELINE, "going", told.append)
    ask(model, httpx2, sync=sync)
    assert [[key for key in ("waits", "sent", "write_start") if key in row] for row in told] == [["waits"], ["sent"], ["sent", "write_start"]]
    assert not any("end" in row for row in told) and len(model.calls) == 1


def test_a_turn_keeps_when_it_was_asked_for(clock):
    """The chat counts from the moment the message was sent. With the engine's start told nowhere, its 27 seconds were 11 here."""
    kept = []
    made = TurnTimeline(lambda kind, turn: kept.append(turn))

    def asked(value):
        made.begin("Fix it", value)
        made.end()
        return kept[-1].get("asked")
    assert asked(clock[0] - 16) == clock[0] - 16
    assert [asked(value) for value in (None, "soon", True, float("nan"), clock[0] - .4, clock[0] + 5)] == [None] * 6


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_a_turn_goes_by_the_words_the_chat_shows(tmp_path, monkeypatch):
    """The engine is given more than was typed: what a command stands for, the app's own notes, the files. The list of
    turns named a turn by all of that."""
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path, {"custom_commands": [{"name": "greet", "action": "send", "text": "Say hello to {{args}}"}]})

    def sent(**args):
        session["status"], before = "idle", time.time()
        bridge.send_message({"id": session["id"], **args})
        row = bridge.processes[session["id"]].outbox[-1]
        assert before <= row["asked"] <= time.time()
        return row
    try:
        row = sent(text="/greet Sam")
        assert row["title"] == "/greet Sam" and "Say hello to Sam" in row["text"]
        session["pending_note"] = "Added by the desktop app: a note."
        assert sent(text="And Kim")["title"] == "And Kim"
        # What goes on with the last answer is no message of its own.
        row = sent(text="Your previous answer was stopped before it was finished.", continuation=True)
        assert row["title"] == "And Kim" and row["text"].startswith("Your previous answer")
    finally:
        bridge.close()
