"""Exercise the real sibling engine through a local, deterministic OpenAI test server.

No production endpoint, credential or real model is contacted by these tests.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE, DEFAULTS, ROOT
from sim_gui.engine.process import worker_python

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


class FixtureAPI(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path.startswith("/health") and getattr(self.server, "health", None):
            self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers()
            self.wfile.write(json.dumps(self.server.health).encode());return
        if self.path.startswith("/page"):
            body=b'''<!doctype html><title>MCP relay fixture</title><body style="margin:0;background:#f7f9fb"><h1>Same MCP browser</h1><input style="position:absolute;left:40px;top:80px;width:250px;height:40px" oninput="document.title=this.value"><p style="margin-top:100px">Local integration page</p></body>'''
            self.send_response(200);self.send_header("Content-Type","text/html");self.end_headers();self.wfile.write(body);return
        if self.path.startswith("/slider"):
            # A slider that only follows a held button, as puzzle sliders do: press, move, release.
            body=b'''<!doctype html><title>slider 0</title><body style="margin:0"><div style="position:absolute;left:40px;top:200px;width:440px;height:40px;background:#ddd"><div id="knob" style="position:absolute;left:0;top:0;width:40px;height:40px;background:#57f"></div></div><script>
let start=null,offset=0;const knob=document.getElementById("knob");
knob.addEventListener("mousedown",e=>{start=e.clientX-offset;});
document.addEventListener("mousemove",e=>{if(start===null||!(e.buttons&1))return;offset=Math.max(0,Math.min(400,e.clientX-start));knob.style.left=offset+"px";document.title="slider "+offset;});
document.addEventListener("mouseup",()=>{if(start!==null)document.title="released "+offset;start=null;});
</script></body>'''
            self.send_response(200);self.send_header("Content-Type","text/html");self.end_headers();self.wfile.write(body);return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"data": [{"id": "desktop-fixture", "meta": {"n_ctx": 32768}}]}).encode())

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.startswith("/tokenize"):
            # llama.cpp's tokenizer, as a stand-in: one token per word.
            body = json.dumps({"tokens": list(range(len(str(request.get("content", "")).split())))}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        self.server.requests.append(request)
        self.server.auth.append(self.headers.get("Authorization"))
        messages = request.get("messages", [])
        is_plan = any("PLANNING PHASE" in str(message.get("content", "")) for message in messages)
        has_tools = bool(request.get("tools"))
        # The scripted model acts on the user's latest message: the tool results it counts are the
        # ones that came after it. Earlier turns stay in the history whole, calls and results (the
        # default); a subagent's conversation is one task, counted whole.
        asked = max((index for index, message in enumerate(messages) if message.get("role") == "user"), default=-1)
        alone = any("You have a separate conversation" in str(message.get("content", "")) for message in messages)
        turn = messages if alone else messages[asked + 1:]
        has_result = any(message.get("role") == "tool" for message in turn)
        results = sum(message.get("role") == "tool" for message in turn)
        # Several tool rounds in one turn, for compaction tests.
        has_result = has_result and results >= getattr(self.server, "tool_rounds", 1)
        if any("handoff summar" in str(message.get("content", "")) for message in messages):
            self.server.summaries.append(request)
            if request.get("tools") and getattr(self.server, "summary_refuses", False):
                # Asked in the chat's own conversation (its tools are there), the model reaches for one
                # instead of writing the summary.
                call = {"index": 0, "id": "summary-call", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}
                body = {"id": "s", "object": "chat.completion.chunk", "model": "desktop-fixture", "created": 1,
                        "choices": [{"index": 0, "delta": {"role": "assistant", "content": "", "tool_calls": [call]},
                                     "finish_reason": "tool_calls"}]}
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(("data: " + json.dumps(body) + "\n\ndata: [DONE]\n\n").encode())
                return
            summary = ("## Task and intent\nRead the project files and report.\n## Progress\nRead several files.\n"
                       "## Current work\nReading the next file.\n## Next step\nRead the remaining files.")
            body = {"id": "s", "object": "chat.completion.chunk", "model": "desktop-fixture", "created": 1,
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": summary}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 99999, "completion_tokens": 50}}
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(("data: " + json.dumps(body) + "\n\ndata: [DONE]\n\n").encode())
            return
        if any("You are the main agent of this chat" in str(message.get("content", "")) for message in messages):
            # The main agent asked, apart from the chat, to settle a subagent's question or approval.
            self.server.consults.append(request)
            reply = getattr(self.server, "parent_reply", "ASK_USER: The chat does not say.")
            body = {"id": "p", "object": "chat.completion.chunk", "model": "desktop-fixture", "created": 1,
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": reply}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 77777, "completion_tokens": 7}}
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(("data: " + json.dumps(body) + "\n\ndata: [DONE]\n\n").encode())
            return
        subagent = any("You have a separate conversation" in str(message.get("content", "")) for message in messages)
        if subagent and getattr(self.server, "child_rounds", 0):
            # A subagent doing long work: one tool call per round until it has this many results.
            has_result = results >= self.server.child_rounds
            # Asked by the user for its answer now (its calls are refused), it stops calling tools.
            if any("asked for your answer now" in str(message.get("content", "")) for message in messages):
                has_result = True
        judge = str(messages[-1].get("content", "")) if messages else ""
        if judge.startswith("[Goal check by the app"):
            # A /goal check: the answer to it, as the model would write it (reasoning first).
            self.server.judged.append(request) if hasattr(self.server, "judged") else None
            reply = getattr(self.server, "judge_reply", '{"verdict": "not_met", "reason": "nothing shown yet"}')
            message = {"role": "assistant", "content": "<think>Looking at the chat.</think>" + reply}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"id": "judge", "object": "chat.completion", "created": 1, "model": "desktop-fixture",
                                         "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}).encode())
            return
        loop = getattr(self.server, "thinking_loop", False)
        if loop and not is_plan and (loop is True or (loop == "subagent" and subagent)):
            # A model stuck in its reasoning, until the app asks it to stop: by a message to it, or
            # by its own answer with the reasoning closed (prefill), which it then continues.
            stopped = any("stopped your reasoning" in str(message.get("content", "")) or
                          "stopped my reasoning" in str(message.get("content", "")) for message in messages)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def chunk(delta, finish=None):
                body = {"id": "fixture", "object": "chat.completion.chunk", "model": "desktop-fixture", "created": 1,
                        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                self.wfile.write(("data: " + json.dumps(body, ensure_ascii=False) + "\n\n").encode())
                self.wfile.flush()
            try:
                if stopped:
                    chunk({"role": "assistant", "content": "Answer after stopping."})
                else:
                    chunk({"role": "assistant", "content": "<think>"})
                    for _ in range(300):
                        chunk({"content": "I keep circling. "})
                        time.sleep(0.05)
                    chunk({"content": "</think>Never reached."})
                chunk({}, "stop")
                self.wfile.write(b"data: [DONE]\n\n")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return
        pieces = getattr(self.server, "content_pieces", None)
        pieces = pieces(messages) if pieces and not is_plan and not subagent else None
        if pieces is not None:
            # An answer streamed piece by piece, as a test wrote it for this conversation.
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            try:
                for index, piece in enumerate(pieces):
                    body = {"id": "fixture", "object": "chat.completion.chunk", "model": "desktop-fixture", "created": 1,
                            "choices": [{"index": 0, "delta": {"role": "assistant", "content": piece} if not index else {"content": piece},
                                         "finish_reason": None}]}
                    self.wfile.write(("data: " + json.dumps(body, ensure_ascii=False) + "\n\n").encode())
                    self.wfile.flush()
                    time.sleep(0.02)
                body = {"id": "fixture", "object": "chat.completion.chunk", "model": "desktop-fixture", "created": 1,
                        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
                self.wfile.write(("data: " + json.dumps(body) + "\n\ndata: [DONE]\n\n").encode())
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return
        reasoning = getattr(self.server, "reasoning_script", None)
        if reasoning and has_tools and not is_plan and not subagent:
            # A model that reasons for a few seconds, then calls a tool or answers.
            action = reasoning(messages)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def piece(delta, finish=None):
                body = {"id": "fixture", "object": "chat.completion.chunk", "model": "desktop-fixture", "created": 1,
                        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                self.wfile.write(("data: " + json.dumps(body, ensure_ascii=False) + "\n\n").encode())
                self.wfile.flush()
            try:
                piece({"role": "assistant", "content": "<think>\n"})
                for index in range(25):
                    piece({"content": f"step {index}. "})
                    time.sleep(0.08)
                if gate := getattr(self.server, "reasoning_gate", None):
                    gate.wait(30)  # it reasons until the check has done what it does meanwhile, however slow the machine is
                piece({"content": "END-OF-REASONING\n</think>\n"})
                if action[0] == "tool":
                    piece({"tool_calls": [{"index": 0, "id": f"reason-{results}", "type": "function",
                                           "function": {"name": action[1], "arguments": json.dumps(action[2])}}]})
                    piece({}, "tool_calls")
                else:
                    piece({"content": action[1]})
                    piece({}, "stop")
                self.wfile.write(b"data: [DONE]\n\n")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return
        if is_plan:
            content = "<plan>1. Write result.txt using write_file. 2. Report the result.</plan>"
        elif has_result:
            content = "The requested action has been handled."
        else:
            content = "Привет из настоящего agent_sim."
        delta = {"role": "assistant", "content": content}
        finish = "stop"
        script, move = getattr(self.server, "main_script", None), None
        if script and has_tools and not is_plan and not subagent:
            # The main agent's moves decided from the whole conversation so far.
            move = script(messages)
            has_result = move is None
            if has_result:
                delta["content"] = getattr(self.server, "final_text", None) or "The requested action has been handled."
        if has_tools and not is_plan and not has_result:
            tool_name, arguments = getattr(self.server, "tool_override", ("write_file", {"path":"result.txt","content":"GUI integration works\n"}))
            if callable(tool_name):
                tool_name, arguments = tool_name(results)
            if getattr(self.server,"subagent_scenario",False):
                if subagent:
                    chosen=getattr(self.server,"child_tool",("read_file",{"path":"input.txt"}))
                    tool_name,arguments=chosen(messages) if callable(chosen) else chosen
                else:
                    tool_name,arguments="delegate_task",{"task":"Inspect input.txt and report","name":"Live worker","agent":"general-purpose"}
            if move and not isinstance(move, list):
                tool_name, arguments = move
            # A list of moves: several tool calls in one answer, as a model asks for things at once.
            calls = move if isinstance(move, list) else [(tool_name, arguments)]
            delta = {"role": "assistant", "content": "", "tool_calls": [
                {"index": index, "id": f"write-fixture-{results}" + (f"-{index}" if index else ""), "type": "function",
                 "function": {"name": name, "arguments": json.dumps(args)}} for index, (name, args) in enumerate(calls)]}
            finish = "tool_calls"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if request.get("stream") else "application/json")
        self.end_headers()
        try:
            if request.get("stream"):
                chunk = {"id": "fixture", "object": "chat.completion.chunk", "model": "desktop-fixture", "created": 1,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
                self.wfile.write(("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n").encode())
                self.wfile.flush()
                if self.server.slow:
                    time.sleep(8)
                elif getattr(self.server, "slow_once", 0):
                    # One answer stalls after its first chunk, as a server reading a long prompt does.
                    self.server.slow_once -= 1
                    time.sleep(6)
                chunk["choices"][0].update(delta={}, finish_reason=finish)
                if getattr(self.server, "usage", None):
                    # A callable counts like a server with a cache: from the request itself.
                    usage = self.server.usage
                    chunk["usage"] = usage(request) if callable(usage) else usage
                self.wfile.write(("data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n").encode())
            else:
                self.wfile.write(json.dumps({"id": "fixture", "object": "chat.completion", "created": 1,
                    "model": "desktop-fixture", "choices": [{"index": 0, "message": delta, "finish_reason": finish}]}).encode())
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


@pytest.fixture
def api():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureAPI)
    server.requests = []
    server.summaries = []
    server.consults = []
    server.auth = []
    server.slow = False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


class Client:
    def __init__(self, tmp_path, api, mode="chat", runtime=None, permission="default", extra_options=None, secrets=None,
                 api_key="", extra_env=None):
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.runtime = runtime or tmp_path / "runtime"
        self.project = tmp_path / "project"
        self.project.mkdir(exist_ok=True)
        self.events = queue.Queue()
        self.seen = []
        self.stderr = []
        # The test's own engine folder stays (conftest.py): without it the engine writes into the real one, ~/.agent_sim.
        env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_SIM_") or k == "AGENT_SIM_HOME"}
        env.update({"PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "AGENT_SIM_GUI_TRACE": "1", **(extra_env or {})})
        self.process = subprocess.Popen([worker_python({}), "-u", "-m", "sim_gui.engine.worker"], cwd=ROOT,
            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")

        def read():
            for line in self.process.stdout:
                try:
                    self.events.put(json.loads(line))
                except ValueError:
                    self.stderr.append(line)
        threading.Thread(target=read, daemon=True).start()
        def read_error():
            for line in self.process.stderr:
                self.stderr.append(line)
        threading.Thread(target=read_error, daemon=True).start()
        options = {**DEFAULTS, "engine_path": str(DEFAULT_ENGINE), "mode": mode, "model": "desktop-fixture",
            "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp",
            "skills_enabled": False, "persistent_memory": False, "plan_read": False, "permission_mode": permission}
        options.update(extra_options or {})
        self.send(type="init", options=options, project=str(self.project), runtime_directory=str(self.runtime),
                  secrets=secrets or {}, **({"api_key": api_key} if api_key else {}))
        try:
            self.until("ready")
        except Exception:
            self.close()
            raise

    def send(self, **command):
        self.process.stdin.write(json.dumps(command, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def until(self, kind, timeout=55):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                event = self.events.get(timeout=min(1, max(.01, deadline-time.monotonic())))
            except queue.Empty:
                if self.process.poll() is not None:
                    raise AssertionError(f"Worker exited: {''.join(self.stderr)[-3000:]}")
                continue
            self.seen.append(event)
            if event["type"] == "error":
                raise AssertionError(f"Worker error: {event['payload']}\n{''.join(self.stderr)[-3000:]}")
            if event["type"] in ({kind} if isinstance(kind, str) else kind):
                return event
        raise AssertionError(f"Timed out waiting for {kind}: {self.seen[-5:]}\n{''.join(self.stderr)[-3000:]}")

    def close(self):
        if self.process.poll() is None:
            self.send(type="shutdown")
            try:
                self.process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


def test_the_agent_is_told_it_works_in_a_temporary_folder(tmp_path, api):
    client = Client(tmp_path, api, extra_options={"temporary_project": True})
    try:
        client.send(type="send", text="Make a scratch file")
        client.until("turn_finished")
        system = str(api.requests[-1]["messages"][0]["content"])
        assert "temporary folder the app created for this chat" in system and str(client.project) in system
    finally:
        client.close()


def test_real_chat_stream_and_memory_restore(tmp_path, api):
    client = Client(tmp_path, api)
    try:
        client.send(type="send", text="First desktop message")
        client.until("turn_finished")
        assert any(event["type"] == "content" and "Привет" in event["payload"] for event in client.seen)
        snapshot = json.loads((client.runtime / "memory.json").read_text(encoding="utf-8"))
        assert any(message.get("content") == "First desktop message" for message in snapshot["messages"])
    finally:
        client.close()
    resumed = Client(tmp_path, api)
    try:
        resumed.send(type="send", text="Second desktop message")
        resumed.until("turn_finished")
        assert any(message.get("content") == "First desktop message" for message in api.requests[-1]["messages"])
    finally:
        resumed.close()


@pytest.mark.parametrize("answer,should_write", [("y", True), ("n", False), ("r", False)])
def test_real_agent_tool_confirmation(tmp_path, api, answer, should_write):
    originals = {name: (DEFAULT_ENGINE / name).read_bytes() if (DEFAULT_ENGINE / name).exists() else None
                 for name in ["config.ini", ".runtime_project"]}
    client = Client(tmp_path, api, mode="agent")
    try:
        client.send(type="send", text="Create result.txt")
        question = client.until("question")["payload"]
        assert not (client.project / "result.txt").exists()
        client.send(type="answer", id=question["id"], value=answer)
        if answer == "r":
            reason = client.until("question")["payload"]
            assert reason["kind"] == "text"
            client.send(type="answer", id=reason["id"], value="Keep the project unchanged")
        client.until("turn_finished")
        assert (client.project / "result.txt").exists() is should_write
        assert any(event["type"] == "tool_result" for event in client.seen)
        if answer == "r":
            assert any("Keep the project unchanged" in str(event["payload"]) for event in client.seen if event["type"] == "tool_result")
    finally:
        client.close()
    for name, original in originals.items():
        path = DEFAULT_ENGINE / name
        assert (path.read_bytes() if path.exists() else None) == original


@pytest.mark.skipif((DEFAULT_ENGINE / "config.ini").exists(), reason="this copy has a config.ini of its own, and it is read first")
def test_a_mistake_in_the_consoles_settings_stops_no_chat(tmp_path, api):
    home = tmp_path / "home"
    (home / ".agent_sim").mkdir(parents=True)
    (home / ".agent_sim" / "config.ini").write_text("[agent_sim]\nmodel = m\nmodle = m\n", encoding="utf-8")
    client = Client(tmp_path, api, extra_env={"HOME": str(home), "USERPROFILE": str(home)}, extra_options={"language": "de"})
    try:
        told = [event["payload"] for event in client.seen if event["type"] == "notice"]
        assert len(told) == 1 and "Zeile 3, modle" in told[0]  # in the chat's language
        client.send(type="send", text="First desktop message")
        client.until("turn_finished")
        assert api.requests[-1]["model"] == "desktop-fixture"
    finally:
        client.close()


def test_cancel_stalled_model_keeps_partial_response(tmp_path, api):
    api.slow = True
    client = Client(tmp_path, api)
    try:
        client.send(type="send", text="A long response")
        client.until("content")
        start = time.monotonic()
        client.send(type="cancel")
        client.until("turn_finished", timeout=5)
        assert time.monotonic() - start < 1.5  # the model is silent for longer than that
        assert any(event["type"] == "cancelled" for event in client.seen)
        snapshot = json.loads((client.runtime / "memory.json").read_text(encoding="utf-8"))
        # The stopped answer stays as it was written, with no mark put inside it.
        answers = [str(message.get("content")) for message in snapshot["messages"] if message.get("role") in {"assistant", "ai"}
                   or message.get("type") == "ai"]
        assert answers and "Interrupted" not in answers[-1]
    finally:
        client.close()


def test_plan_mode_prevents_writes_in_real_engine(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="plan")
    try:
        client.send(type="send", text="Create result.txt")
        client.until("turn_finished")
        assert not (client.project / "result.txt").exists()
        assert not any(event["type"] == "question" for event in client.seen)
        assert any("denied" in str(event["payload"]).lower() for event in client.seen if event["type"] == "tool_result")
    finally:
        client.close()


def test_parallel_sessions_keep_separate_projects(tmp_path, api):
    first = Client(tmp_path / "first", api, mode="agent")
    second = Client(tmp_path / "second", api, mode="agent")
    try:
        first.send(type="send", text="Create result.txt")
        second.send(type="send", text="Create result.txt")
        first_question = first.until("question")["payload"]
        second_question = second.until("question")["payload"]
        first.send(type="answer", id=first_question["id"], value="y")
        second.send(type="answer", id=second_question["id"], value="n")
        first.until("turn_finished")
        second.until("turn_finished")
        assert (first.project / "result.txt").exists()
        assert not (second.project / "result.txt").exists()
        assert (first.runtime / "project.txt").read_text(encoding="utf-8") == str(first.project.resolve())
        assert (second.runtime / "project.txt").read_text(encoding="utf-8") == str(second.project.resolve())
    finally:
        first.close()
        second.close()


def test_full_access_skips_sandbox_prompts_and_next_message_gets_tool_results(tmp_path, api):
    outside = tmp_path / "outside" / "note.txt"
    outside.parent.mkdir(parents=True)
    outside.write_text("заметка снаружи песочницы", encoding="utf-8")
    api.tool_override = ("read_file", {"path": str(outside)})
    # The digest is for a history that keeps only each turn's answer.
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"carry_tool_results": True, "keep_turn_tools": False})
    try:
        ready = next(event for event in client.seen if event["type"] == "ready")["payload"]
        assert ready["ctx_limit"] == 32768 and ready["ctx_source"] == "api"
        client.send(type="send", text="Read the outside note")
        client.until("turn_finished")
        assert not any(event["type"] == "question" for event in client.seen)
        assert any("заметка снаружи" in str(event["payload"]) for event in client.seen if event["type"] == "tool_result")
        client.send(type="send", text="What did it say?")
        client.until("turn_finished")
        sent = json.dumps(api.requests[-1]["messages"], ensure_ascii=False)
        assert "<previous_tool_results>" in sent and "заметка снаружи" in sent
    finally:
        client.close()


def test_default_mode_still_asks_for_paths_outside_the_sandbox(tmp_path, api):
    outside = tmp_path / "outside" / "note.txt"
    outside.parent.mkdir(parents=True)
    outside.write_text("x", encoding="utf-8")
    api.tool_override = ("read_file", {"path": str(outside)})
    client = Client(tmp_path, api, mode="agent", extra_options={"context_auto": False, "model_context_tokens": 50000})
    try:
        assert next(event for event in client.seen if event["type"] == "ready")["payload"]["ctx_limit"] == 50000
        client.send(type="send", text="Read the outside note")
        question = client.until("question")["payload"]
        assert question["view"]["title"] and "/permissions" not in json.dumps(question["view"], ensure_ascii=False)
        client.send(type="answer", id=question["id"], value="n")
        client.until("turn_finished")
    finally:
        client.close()


def test_planning_can_be_switched_per_message_and_shows_as_a_step(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Create result.txt", planning=False)
        client.until("turn_finished")
        assert not any("PLANNING PHASE" in json.dumps(request["messages"]) for request in api.requests)
        assert not any(event["type"] == "tool_call" and event["payload"].get("name") == "planning" for event in client.seen)
        assert (client.project / "result.txt").exists()
        client.seen.clear()
        client.send(type="send", text="Create result.txt again", planning=True)
        client.until("turn_finished")
        calls = [event["payload"] for event in client.seen if event["type"] == "tool_call"]
        assert calls[0]["name"] == "planning"
        plan = next(event["payload"] for event in client.seen if event["type"] == "tool_result"
                    and event["payload"].get("call_id") == calls[0]["call_id"])
        assert "result.txt" in plan["content"]
        assert not any(event["type"] == "thinking" and "result.txt" in str(event["payload"]) for event in client.seen)
    finally:
        client.close()


def test_strata_behind_auto_gets_its_own_reasoning_effort(tmp_path, api):
    api.health = {"status": "ok", "service": "strata"}
    client = Client(tmp_path, api, extra_options={"api_provider": "auto", "use_think": True, "reasoning_effort": "high"})
    try:
        ready = next(event for event in client.seen if event["type"] == "ready")["payload"]
        assert ready["provider"] == "strata" and ready["reasoning"] == "high"
        client.send(type="send", text="Hello")
        client.until("turn_finished")
        request = api.requests[-1]
        assert request["reasoning_effort"] == "high"
        assert "chat_template_kwargs" not in request
    finally:
        client.close()


def test_plain_llama_server_behind_auto_keeps_llama_options(tmp_path, api):
    client = Client(tmp_path, api, extra_options={"api_provider": "auto", "use_think": True, "reasoning_effort": "high"})
    try:
        assert next(event for event in client.seen if event["type"] == "ready")["payload"]["provider"] == "llamacpp"
        client.send(type="send", text="Hello")
        client.until("turn_finished")
        assert "reasoning_effort" not in api.requests[-1]
    finally:
        client.close()


@pytest.mark.parametrize("mode", ["auto", "message", "disable"])
def test_stopping_thinking_keeps_the_turn_going(tmp_path, api, mode):
    api.thinking_loop = True
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"use_think": True})
    try:
        client.send(type="send", text="Solve it", planning=False, thinking_stop={"mode": mode})
        client.until("thinking", timeout=30)
        client.send(type="stop_thinking")
        client.until("turn_finished", timeout=30)
        kinds = [event["type"] for event in client.seen]
        assert "thinking_stopped" in kinds and "cancelled" not in kinds and "error" not in kinds
        answer = "".join(str(event["payload"]) for event in client.seen if event["type"] == "content")
        assert "Answer after stopping." in answer and "Never reached" not in answer
        first, follow = api.requests[-2], api.requests[-1]
        last = follow["messages"][-1]
        same = lambda body: {key: value for key, value in body.items() if key != "messages"}  # noqa: E731
        assert follow["messages"][:-1] == first["messages"]  # nothing before the end changed
        if mode == "auto":
            # Its reasoning came inside the answer (llama.cpp): the answer itself goes on, its
            # reasoning closed, with the request's settings as they were: nothing is read again.
            assert last["role"] == "assistant" and last["content"].startswith("<think>I keep circling")
            assert last["content"].endswith("so I act now on what I have worked out.\n</think>\n\n")
            assert same(follow) == same(first) and follow["chat_template_kwargs"]["enable_thinking"] is True
        else:
            assert last["role"] == "user" and "stopped your reasoning" in last["content"] and "I keep circling" in last["content"]
            assert follow["chat_template_kwargs"]["enable_thinking"] is (mode == "message")
            assert (same(follow) == same(first)) is (mode == "message")
    finally:
        client.close()


@pytest.mark.parametrize("notes", [True, False])
def test_project_notes_and_notebook_rules_reach_the_model(tmp_path, api, notes):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"project_notes": notes})
    try:
        (client.project / "AGENTS.md").write_text("# Notes\nBuild with make.\n", encoding="utf-8")
        client.send(type="send", text="Hello", planning=False)
        client.until("turn_finished")
        system = next(message["content"] for message in api.requests[-1]["messages"] if message["role"] == "system")
        assert "Write a lead, not a result" in system and "an error you got once may not happen next time" in system
        assert ("read it before you start work here" in system) is notes
        assert "Build with make." not in system
    finally:
        client.close()


def test_engine_loads_a_skill_from_the_test_folder(tmp_path, api):
    data = tmp_path / "data"
    skill = data / "skills-test" / "zz-gui-test-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: zz-gui-test-skill\ndescription: Fixture skill for the desktop tests.\n---\n"
                                    "ZZ-MARKER-42\n", encoding="utf-8")
    api.tool_override = ("load_skill", {"skill_name": "zz-gui-test-skill"})
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", runtime=data / "runtime" / "one",
                    extra_options={"skills_enabled": True, "skills_install_target": "test"})
    try:
        client.send(type="send", text="Use the fixture skill", planning=False)
        client.until("turn_finished")
        # Only a flag: the engine's catalog also lists the user's own skills, which this test never prints.
        loaded = any("ZZ-MARKER-42" in str(event["payload"]) for event in client.seen if event["type"] == "tool_result")
        assert loaded
    finally:
        client.close()


def test_generation_parameters_reach_the_model(tmp_path, api):
    client = Client(tmp_path, api)
    try:
        client.send(type="send", text="Hello", sampling={"temperature": 0.25, "top_k": 9, "repeat_penalty": 1.1})
        client.until("turn_finished")
        request = api.requests[-1]
        assert request["temperature"] == 0.25 and request["top_k"] == 9 and request["repeat_penalty"] == 1.1
        client.send(type="send", text="Again")
        client.until("turn_finished")
        assert "temperature" not in api.requests[-1] or api.requests[-1]["temperature"] != 0.25
    finally:
        client.close()


def test_context_comes_from_the_server_count(tmp_path, api):
    api.usage = {"prompt_tokens": 1234, "completion_tokens": 56, "total_tokens": 1290}
    client = Client(tmp_path, api)
    try:
        client.send(type="send", text="Hello")
        client.until("turn_finished")
        reports = [event["payload"] for event in client.seen if event["type"] == "telemetry" and "context_used" in event["payload"]]
        assert reports[-1] == {"context_used": 1290, "context_exact": True}
        # The next message starts from the server's figure, not from a new estimate of the history.
        client.seen.clear()
        client.send(type="send", text="Again")
        client.until("turn_finished")
        start = next(event["payload"] for event in client.seen if event["type"] == "telemetry" and "ctx_limit" in event["payload"])
        # The turn stays in the history whole (the default), so the next one starts where the
        # server counted the last one's end (1290), plus the new message.
        assert 1290 <= start["context_used"] < 1300 and start["context_exact"] is False
    finally:
        client.close()


def test_chosen_system_prompt_reaches_the_model(tmp_path, api):
    client = Client(tmp_path, api)
    try:
        client.send(type="send", text="Hello", system_prompt="Always answer like a security auditor.")
        client.until("turn_finished")
        system = next(message for message in api.requests[-1]["messages"] if message["role"] == "system")
        assert "<user_system_prompt>" in system["content"] and "like a security auditor" in system["content"]
        # A message with no system prompt of its own (a turn the app starts) keeps the chat's.
        client.send(type="send", text="A background command ended")
        client.until("turn_finished")
        system = next(message for message in api.requests[-1]["messages"] if message["role"] == "system")
        assert "like a security auditor" in system["content"]
        client.send(type="send", text="Again", system_prompt="")
        client.until("turn_finished")
        system = next(message for message in api.requests[-1]["messages"] if message["role"] == "system")
        assert "<user_system_prompt>" not in system["content"]
    finally:
        client.close()


@pytest.fixture
def other_api():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureAPI)
    server.requests, server.auth, server.slow = [], [], False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_agent_hands_a_task_to_another_model(tmp_path, api, other_api):
    api.tool_override = ("call_model", {"model": "Helper", "task": "Explain in one sentence why the sky looks blue."})
    profile = {"id": "helper01", "name": "Helper", "host": f"http://127.0.0.1:{other_api.server_port}/v1",
               "model": "helper-model", "api_provider": "strata", "reasoning": "off", "access": "none",
               "description": "Explains physics", "key_tag": "x"}
    client = Client(tmp_path, api, mode="agent", extra_options={"external_agents_enabled": True, "external_agents": [profile]},
                    secrets={"external_keys": {"helper01": "sk-helper-secret"}})
    try:
        catalog = next(event["payload"] for event in reversed(client.seen) if event["type"] == "tool_catalog")
        assert any(tool["name"] == "call_model" for tool in catalog["builtins"])
        client.send(type="send", text="Ask the helper", sampling={"temperature": 0.11}, planning=False)
        while True:
            event = client.until({"question", "turn_finished"}, timeout=90)
            if event["type"] == "turn_finished":
                break
            client.send(type="answer", id=event["payload"]["id"], value="y")
        [request] = other_api.requests
        assert request["model"] == "helper-model" and request["reasoning_effort"] == "none"
        assert request.get("temperature") != 0.11  # the chat's own parameters stay with its model
        assert "Explain in one sentence why the sky looks blue." in json.dumps(request["messages"], ensure_ascii=False)
        assert not request.get("tools")
        assert other_api.auth == ["Bearer sk-helper-secret"]
        assert all(auth != "Bearer sk-helper-secret" for auth in api.auth)
        statuses = [event["payload"] for event in client.seen if event["type"] == "subagent_status"]
        assert statuses[0]["agent"] == "helper-model" and statuses[0]["name"] == "Helper"
        assert statuses[-1]["status"] == "completed"
        result = next(event["payload"] for event in client.seen if event["type"] == "tool_result"
                      and event["payload"].get("name") == "call_model")
        assert "Helper" in str(result.get("content") or result.get("preview") or result)
    finally:
        client.close()


@pytest.mark.parametrize("access, context", [("read", 0), ("read", 32000), ("tools", 0)])
def test_another_model_works_in_the_project_with_its_tools(tmp_path, api, other_api, access, context):
    """One that may read or change files runs as a subagent of its own, with its own context's size."""
    api.tool_override = ("call_model", {"model": "Helper", "task": "Say in one sentence what this project is, by its files."})
    profile = {"id": "helper01", "name": "Helper", "host": f"http://127.0.0.1:{other_api.server_port}/v1", "model": "helper-model",
               "api_provider": "llamacpp", "access": access, "context": context}
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"external_agents_enabled": True, "external_agents": [profile]})
    try:
        client.send(type="send", text="Ask the helper", planning=False)
        client.until("turn_finished", timeout=90)
        result = next(event["payload"] for event in client.seen if event["type"] == "tool_result" and event["payload"].get("name") == "call_model")
        assert "failed" not in result["content"] and "Error" not in result["content"], result["content"]
        statuses = [event["payload"] for event in client.seen if event["type"] == "subagent_status"]
        assert statuses[-1]["status"] == "completed" and (statuses[0]["ctx_limit"] == context or not context)
        assert "read_file" in {tool["function"]["name"] for tool in other_api.requests[0]["tools"]}
    finally:
        client.close()


def test_other_models_stay_off_until_enabled(tmp_path, api):
    profile = {"id": "helper01", "name": "Helper", "host": "http://127.0.0.1:9/v1", "model": "m", "access": "none"}
    client = Client(tmp_path, api, mode="agent", extra_options={"external_agents": [profile]})
    try:
        catalog = next(event["payload"] for event in reversed(client.seen) if event["type"] == "tool_catalog")
        assert not any(tool["name"] == "call_model" for tool in catalog["builtins"])
    finally:
        client.close()


def test_a_silent_model_is_a_step_failure_not_an_mcp_tool(tmp_path, api):
    api.slow_once = 1
    api.tool_override = ("list_directory", {"path": "."})
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"model_silence_timeout": 2})
    try:
        client.send(type="send", text="Look around", planning=False)
        client.until("turn_finished", timeout=90)
        notices = [event["payload"] for event in client.seen if event["type"] == "notice" and isinstance(event["payload"], dict)]
        assert notices and notices[0]["key"] == "stepStalled" and "StreamChunkTimeoutError" in notices[0]["detail"]
        assert not any(event["type"] in {"tool_call", "tool_result"} and event["payload"].get("name") == "mcp"
                       for event in client.seen)
        retried = json.dumps(api.requests[1]["messages"], ensure_ascii=False)
        assert "model_stream" in retried and "not a tool failure" in retried and '"mcp"' not in retried
    finally:
        client.close()


def test_manual_compact_lets_the_model_write_the_summary(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        for text in ("Remember: the parser must keep UTF-8.", "Now look at the tests.", "And the docs."):
            client.send(type="send", text=text, planning=False)
            client.until("turn_finished", timeout=90)
        client.seen.clear()
        client.send(type="command", text="/compact keep the parser details")
        client.until("turn_finished", timeout=90)
        [request] = api.summaries
        assert "keep the parser details" in json.dumps(request["messages"], ensure_ascii=False)
        assert request.get("max_tokens") and request.get("temperature") == 0.2
        assert request["chat_template_kwargs"]["enable_thinking"] is False and not request.get("tools")
        started = next(event["payload"] for event in client.seen if event["type"] == "tool_call")
        assert started["name"] == "compact_context" and started["args"]["trigger"] == "manual"
        finished = next(event["payload"] for event in client.seen if event["type"] == "tool_result")
        assert "→" in finished["content"] and "Read the project files and report." in finished["content"]
        notice = next(event["payload"] for event in client.seen if event["type"] == "notice")
        assert "Context compacted" in notice and "the model wrote a summary" in notice  # the interface's language
        # The summary request's own size is not the chat's context.
        assert not any(event["type"] == "telemetry" and event["payload"].get("context_used") == 100049 for event in client.seen)
        # The next turn carries the summary and the user's first message word for word.
        client.send(type="send", text="Continue.", planning=False)
        client.until("turn_finished", timeout=90)
        system = "\n".join(str(m.get("content")) for m in api.requests[-1]["messages"] if m["role"] == "system")
        assert "Context compacted at the user's request" in system and "parser must keep UTF-8" in system
    finally:
        client.close()


def test_a_full_context_is_compacted_on_its_own_and_the_agent_is_told(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"context_compression_enabled": True, "context_auto": False,
                                   "model_context_tokens": 30000, "compact_trigger_percent": 50})
    long_text = " ".join(f"Requirement {index}: the parser keeps UTF-8 in module_{index}." for index in range(600))
    try:
        client.send(type="send", text="First part of the spec. " + long_text, planning=False)
        client.until("turn_finished", timeout=120)
        # A context of only system prompt, tools and one message has nothing to compact.
        assert not any(event["type"] == "tool_call" and event["payload"]["name"] == "compact_context" for event in client.seen)
        client.seen.clear()
        client.send(type="send", text="Second part of the spec. " + long_text, planning=False)
        client.until("turn_finished", timeout=120)
        calls = [event["payload"] for event in client.seen if event["type"] == "tool_call" and event["payload"]["name"] == "compact_context"]
        results = [event["payload"] for event in client.seen if event["type"] == "tool_result" and event["payload"]["name"] == "compact_context"]
        assert len(calls) == len(results) == 1 and calls[0]["args"]["trigger"] == "auto"
        assert calls[0]["args"]["limit"] == 30000 and calls[0]["args"]["before"] >= 15000
        assert "→" in results[0]["content"] and "Read the project files and report." in results[0]["content"]
        system = "\n".join(str(m.get("content")) for m in api.requests[-1]["messages"] if m["role"] == "system")
        assert "Context compacted automatically" in system and "First part of the spec." in system
        # The request being answered is still there word for word, and the answer came.
        assert any(m["role"] == "user" and "Second part of the spec." in str(m["content"]) for m in api.requests[-1]["messages"])
        assert any(event["type"] == "content" for event in client.seen)
    finally:
        client.close()


# The engine runs commands in the system's shell: PowerShell on Windows, sh elsewhere.
BUILD = ("Start-Sleep -Milliseconds 1500; Write-Output 'build finished'" if os.name == "nt"
         else "sleep 1.5; echo 'build finished'")
LONG = "Start-Sleep -Seconds 60" if os.name == "nt" else "sleep 60"


def test_a_background_command_tells_the_agent_when_it_ends(tmp_path, api):
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "run_command", {"cmd_command": BUILD, "background": True}
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Start the build in the background")
        client.until("turn_finished", timeout=60)
        started = next(event["payload"]["content"] for event in client.seen
                       if event["type"] == "tool_result" and event["payload"].get("name") == "run_command")
        assert '"task_id"' in started and "told automatically" in started
        # The agent has answered; when the build ends the app hears it, to start the next turn.
        done = client.until("background_done", timeout=30)["payload"]
        assert "has finished: completed" in done["text"] and "build finished" in done["text"]
        assert client.until("background_state", timeout=10)["payload"]["running"] == 0
    finally:
        client.close()


# Every variable of the command's environment, one per line.
PRINT_ENV = "Get-ChildItem Env: | ForEach-Object { $_.Name + '=' + $_.Value }" if os.name == "nt" else "env"


def test_the_agents_commands_never_see_the_api_key(tmp_path, api):
    """The key reaches the model, never the environment of the agent's commands: the app's key and
    one the user put in the environment themselves alike."""
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "run_command", {"cmd_command": PRINT_ENV}
        return None
    api.main_script = main
    # Strata: a server that takes the key (llama.cpp gets a stand-in one).
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", api_key="sk-app-secret",
                    extra_env={"AGENT_SIM_API_KEY": "sk-env-secret"}, extra_options={"api_provider": "strata"})
    try:
        client.send(type="send", text="Print the environment")
        client.until("turn_finished", timeout=60)
        printed = next(event["payload"]["content"] for event in client.seen
                       if event["type"] == "tool_result" and event["payload"].get("name") == "run_command")
        assert "PATH" in printed.upper()  # the environment was printed
        assert "sk-app-secret" not in printed and "sk-env-secret" not in printed and "AGENT_SIM_API_KEY" not in printed
        assert "Bearer sk-app-secret" in api.auth  # and the model got it
    finally:
        client.close()


def test_task_wait_blocks_like_a_normal_call(tmp_path, api):
    import re as regex

    def main(messages):
        results = [str(message.get("content")) for message in messages if message.get("role") == "tool"]
        if not results:
            return "run_command", {"cmd_command": BUILD, "background": True}
        if len(results) == 1:
            return "task_wait", {"task_id": regex.search(r'"task_id": "(\w+)"', results[0]).group(1)}
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Build and wait for it")
        client.until("turn_finished", timeout=60)
        waited = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "task_wait")
        assert '"status": "completed"' in waited and "build finished" in waited
        # It already has the result: no second notice comes.
        with pytest.raises(AssertionError, match="Timed out"):
            client.until("background_done", timeout=3)
    finally:
        client.close()


def background_state(client, check, timeout=20):
    """The newest background_state the app has heard (or hears next) that passes check."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for event in reversed(client.seen):
            if event["type"] == "background_state" and check(event["payload"]):
                return event["payload"]
        try:
            client.until("background_state", timeout=1)
        except AssertionError:
            pass
    raise AssertionError("No matching background_state")


def test_the_user_stops_a_background_command_and_the_agent_hears_of_it(tmp_path, api):
    def main(messages):
        users = [str(message.get("content")) for message in messages if message.get("role") == "user"]
        if "Start the server" in users[-1] and not any(message.get("role") == "tool" for message in messages):
            return "run_command", {"cmd_command": LONG, "background": True}
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Start the server in the background")
        client.until("turn_finished", timeout=60)
        running = background_state(client, lambda state: state["running"] == 1)
        task = running["tasks"][0]
        assert task["status"] == "running" and LONG in task["label"] and task["output"].endswith(task["id"] + ".txt")
        client.send(type="background_stop", task_id=task["id"])
        stopped = background_state(client, lambda state: state["tasks"] and state["tasks"][0]["status"] == "stopped")
        assert stopped["running"] == 0
        # The agent was idle: it hears of it with the next message.
        client.send(type="send", text="What happened?", planning=False)
        client.until("turn_finished", timeout=60)
        last = [str(message.get("content")) for message in api.requests[-1]["messages"] if message.get("role") == "user"][-1]
        assert "The user stopped your background command " + task["id"] in last and "What happened?" in last
    finally:
        client.close()


def test_a_command_the_user_sends_to_the_background_lets_the_turn_go_on(tmp_path, api):
    def main(messages):
        replies = [str(message.get("content")) for message in messages if message.get("role") == "tool"]
        return ("run_command", {"cmd_command": LONG}) if not replies else None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Start the server", planning=False)
        client.until("tool_call", timeout=60)
        time.sleep(1.5)
        client.send(type="tool_background")
        client.until("turn_finished", timeout=30)  # and not after the minutes the command would have held it
        told = [str(message.get("content")) for message in api.requests[-1]["messages"] if message.get("role") == "tool"][-1]
        assert "The user moved this command to the background" in told and "task_wait" in told
        running = background_state(client, lambda state: state["running"] == 1)
        task = running["tasks"][0]
        assert task["id"] in told and LONG in task["label"] and task["status"] == "running"
        client.send(type="background_stop", task_id=task["id"])
        assert background_state(client, lambda state: state["tasks"] and state["tasks"][0]["status"] == "stopped")["running"] == 0
    finally:
        client.close()


def test_send_notification_is_offered_and_sent_through_the_app(tmp_path, api):
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "send_notification", {"text": "*Build* waits for your approval", "format": "markdown"}
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="default", extra_options={"notifications_ready": True})
    try:
        client.send(type="send", text="Let me know when you need me", planning=False)
        request = client.until("notify_send", timeout=60)["payload"]
        assert request["text"] == "*Build* waits for your approval" and request["format"] == "markdown" and not request["silent"]
        client.send(type="answer", id=request["id"], value={"ok": True, "plain": True, "error": "can't parse entities"})
        client.until("turn_finished", timeout=60)
        result = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "send_notification")
        assert result.startswith("Sent as plain text")
        first = api.requests[0]
        assert any(tool["function"]["name"] == "send_notification" for tool in first.get("tools") or [])
        system = "\n".join(str(message.get("content")) for message in first["messages"] if message["role"] == "system")
        assert "Notifications to the user's phone" in system and "Before ask_user" in system
        # In the default mode the agent is told which of its tools wait for an approval: with the
        # user's message, so the system prompt stays the same when the mode changes.
        assert "Right now these tools ask" not in system and "comes with the user's messages" in system
        user = "\n".join(str(message.get("content")) for message in first["messages"] if message["role"] == "user")
        assert "<permission_state>" in user
        asking = user.split("Right now these tools ask for approval: ", 1)[1].split(".", 1)[0].split(", ")
        assert {"write_file", "run_command"} <= set(asking) and "read_file" not in asking
    finally:
        client.close()


STEER = "Use port 8080"


def steered(messages):
    return any(STEER in str(message.get("content")) for message in messages)


def before_first_call(seen):
    """The reasoning shown before the first tool call, and that call's name."""
    thinking = []
    for event in seen:
        if event["type"] == "tool_call":
            return "".join(thinking), event["payload"]["name"]
        if event["type"] == "thinking":
            thinking.append(str(event["payload"]))
    return "".join(thinking), None


@pytest.mark.parametrize("wait", [True, False])
def test_a_message_sent_while_the_agent_reasons_waits_for_its_step(tmp_path, api, wait):
    def script(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "tool", "list_directory", {"path": "."}
        return "answer", "Got it: 8080." if steered(messages) else "Done."
    api.reasoning_script, api.reasoning_gate = script, threading.Event()
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Set the server up", planning=False, steering_wait=wait)
        client.until("thinking", timeout=60)
        client.send(type="inject", text=STEER, wait=wait)
        time.sleep(1)  # the engine has it
        api.reasoning_gate.set()
        client.until("turn_finished", timeout=90)
        thinking, first_call = before_first_call(client.seen)
        names = [event["payload"].get("name") for event in client.seen if event["type"] in {"tool_call", "tool_result"}]
        if wait:
            # The reasoning ran to its end and the tool ran; the message came right after it.
            assert "END-OF-REASONING" in thinking and first_call == "list_directory"
            assert names.index("user_steering") > names.index("list_directory")
        else:
            # As before: the message cuts the reasoning off at once.
            assert "END-OF-REASONING" not in thinking and first_call == "user_steering"
        assert any(steered(request["messages"]) for request in api.requests)
        assert any(event["type"] == "content" and "8080" in str(event["payload"]) for event in client.seen)
        assert not any(event["type"] == "steering_left" for event in client.seen)
    finally:
        client.close()


def test_a_message_waits_for_every_call_of_its_step(tmp_path, api):
    """Several calls made at once: it came with the first result, and what the others returned was lost and asked for again."""
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return [("run_command", {"cmd_command": f'{"& " if sys.platform == "win32" else ""}"{sys.executable}" slow.py'}), ("read_file", {"path": "notes.txt"}), ("read_file", {"path": "more.txt"})]
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    (client.project / "slow.py").write_text("import time\ntime.sleep(3)\nprint('BUILT')\n", encoding="utf-8")
    (client.project / "notes.txt").write_text("FIRST-NOTE\n", encoding="utf-8")
    (client.project / "more.txt").write_text("SECOND-NOTE\n", encoding="utf-8")
    try:
        client.send(type="send", text="Build and read", planning=False, steering_wait=True)
        client.until("tool_call", timeout=60)
        time.sleep(1)
        client.send(type="inject", text=STEER, wait=True, id="m1")
        client.until("turn_finished", timeout=60)
        results = [str(message["content"]) for message in api.requests[-1]["messages"] if message.get("role") == "tool"]
        assert len(results) == 4 and "8080" in results[-1] and not any("Interrupted by a message" in result for result in results)
        assert all(any(word in result for result in results[:3]) for word in ("BUILT", "FIRST-NOTE", "SECOND-NOTE"))
    finally:
        client.close()


def test_a_message_the_turn_did_not_take_goes_back_to_the_app(tmp_path, api):
    api.reasoning_script = lambda messages: ("answer", "All done.")
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Answer at once", planning=False, steering_wait=True)
        client.until("thinking", timeout=60)
        client.send(type="inject", text=STEER, wait=True)
        left = client.until("steering_left", timeout=90)["payload"]
        client.until("turn_finished", timeout=30)
        # The reasoning and the answer were not cut; the app starts the next turn with the message.
        assert left["texts"] == [STEER]
        assert "END-OF-REASONING" in "".join(str(event["payload"]) for event in client.seen if event["type"] == "thinking")
        assert not any(event["type"] == "tool_call" and event["payload"].get("name") == "user_steering" for event in client.seen)
    finally:
        client.close()


MARKER = "UNIQUE-MARKER-4242"


def previous_turn(request):
    """What a request carries from earlier turns: tool results and calls."""
    messages = request["messages"]
    return ([m for m in messages if m.get("role") == "tool"],
            [m for m in messages if m.get("role") == "assistant" and m.get("tool_calls")])


@pytest.mark.parametrize("keep", [True, False])
def test_the_whole_turn_stays_in_the_history_when_asked(tmp_path, api, keep):
    def main(messages):
        users = [index for index, message in enumerate(messages) if message.get("role") == "user"]
        since = messages[users[-1]:]
        if "Read notes.txt" in str(messages[users[-1]].get("content")) and not any(m.get("role") == "tool" for m in since):
            return "read_file", {"path": "notes.txt"}
        return None
    api.main_script = main
    options = {"keep_turn_tools": keep}
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options=options)
    (client.project / "notes.txt").write_text(MARKER + "\n", encoding="utf-8")
    try:
        client.send(type="send", text="Read notes.txt", planning=False)
        client.until("turn_finished", timeout=60)
        count = len(api.requests)
        client.send(type="send", text="What did it say?", planning=False)
        client.until("turn_finished", timeout=60)
        results, calls = previous_turn(api.requests[count])
        if keep:
            # The next turn sees the call and what it returned, with every call answered.
            assert any(MARKER in str(message.get("content")) for message in results)
            ids = {call["id"] for message in calls for call in message["tool_calls"]}
            assert ids and ids <= {message.get("tool_call_id") for message in results}
        else:
            assert results == [] and calls == []
    finally:
        client.close()
    if keep:
        # Kept across a restart of the engine as well.
        again = Client(tmp_path, api, mode="agent", permission="bypassPermissions", runtime=client.runtime, extra_options=options)
        try:
            count = len(api.requests)
            again.send(type="send", text="And once more?", planning=False)
            again.until("turn_finished", timeout=60)
            results, _calls = previous_turn(api.requests[count])
            assert any(MARKER in str(message.get("content")) for message in results)
        finally:
            again.close()


def test_the_context_is_broken_down_into_its_parts(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"context_compression_enabled": True, "compact_trigger_percent": 80})
    (client.project / "AGENTS.md").write_text("Run the tests with pytest -q.\n", encoding="utf-8")
    try:
        first = client.until("context_breakdown", timeout=30)["payload"]
        parts = {part["key"]: part["tokens"] for part in first["parts"]}
        assert set(parts) == {"messages", "system_tools", "mcp_tools", "system_prompt", "skills", "memory_files"}
        assert parts["system_tools"] > 500 and parts["system_prompt"] > 50 and parts["messages"] == 0
        assert first["method"] == "estimate" and first["used"] == sum(parts.values())
        assert first["buffer"] == round(first["limit"] * 0.2) and first["free"] == first["limit"] - first["used"] - first["buffer"]
        names = [row["name"] for row in first["tools"]["system_tools"]]
        assert "run_command" in names and "read_file" in names
        assert any(row["key"] == "notebook" for row in first["memory"])
        # After a turn the conversation is counted; each turn ends with a fresh count.
        client.send(type="send", text="Write the result file", planning=False)
        client.until("turn_finished", timeout=60)
        after = client.until("context_breakdown", timeout=30)["payload"]
        assert {part["key"]: part["tokens"] for part in after["parts"]}["messages"] > 0 and after["message_count"] >= 2
        # Exact: the server's own tokenizer counts every part.
        client.send(type="context_breakdown", exact=True)
        exact = client.until("context_breakdown", timeout=30)["payload"]
        assert exact["method"] == "exact" and exact["exact_requested"]
        assert {part["key"]: part["tokens"] for part in exact["parts"]}["messages"] > 0
    finally:
        client.close()


def test_without_notifications_there_is_no_such_tool(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Hello", planning=False)
        client.until("turn_finished", timeout=60)
        assert not any(tool["function"]["name"] == "send_notification" for tool in api.requests[0].get("tools") or [])
        system = "\n".join(str(message.get("content")) for message in api.requests[0]["messages"] if message["role"] == "system")
        assert "Notifications to the user's phone" not in system
    finally:
        client.close()


def test_the_visual_guide_is_offered_and_gives_the_rules_when_the_agent_draws(tmp_path, api):
    """Visuals in answers (Settings -> Agent, on): every request carries only the tool's short
    description; the rules come back when the agent calls it, with no approval asked."""
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "visual_guide", {}
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="default")
    try:
        client.send(type="send", text="Show me two layouts side by side", planning=False)
        client.until("turn_finished", timeout=60)
        result = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "visual_guide")
        assert "```visual" in result and "var(--accent)" in result and "sendPrompt" in result
        assert not any(event["type"] == "question" for event in client.seen)
        assert any(tool["function"]["name"] == "visual_guide" for tool in api.requests[0].get("tools") or [])
    finally:
        client.close()


def test_proxies_are_a_tool_that_asks_the_app_and_never_words_in_the_system_prompt(tmp_path, api):
    """Settings -> Proxies: nothing about them in the system prompt (a proxy switched on or off would
    make the model read the whole chat anew); proxy_list asks the app for them as they are now."""
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "proxy_list", {}
        return None
    api.main_script = main
    rows = [{"name": "us-1", "kind": "socks5", "note": "США", "url": "http://127.0.0.1:47920", "defaults": ["browser"], "enabled": True}]
    client = Client(tmp_path, api, mode="agent", permission="default", extra_options={"proxies": rows})
    try:
        client.send(type="send", text="Open the site through us-1", planning=False)
        asked = client.until("proxy_list", timeout=60)
        client.send(type="answer", id=asked["payload"]["id"], value={"proxies": [{**rows[0], "enabled": False}]})
        client.until("turn_finished", timeout=60)
        result = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "proxy_list")
        assert "us-1 (США): switched off by the user" in result
        assert not any(event["type"] == "question" for event in client.seen)
        for request in api.requests:
            system = "\n".join(str(message.get("content")) for message in request["messages"] if message["role"] == "system")
            assert "47920" not in system and "us-1" not in system
        assert any(tool["function"]["name"] == "proxy_list" for tool in api.requests[0].get("tools") or [])
    finally:
        client.close()


def test_a_team_block_asks_another_block_and_the_leader_can_finish(tmp_path, api):
    """A scheme in the team mode: ask_block waits for the app's answer (another block's), and only the
    leader has finish_scheme; nothing of it asks the user for an approval."""
    def main(messages):
        calls = sum(message.get("role") == "tool" for message in messages)
        if calls == 0:
            return "ask_block", {"block": "Dev", "message": "Build the page"}
        if calls == 1:
            return "finish_scheme", {"answer": "The page is ready"}
        return None
    api.main_script = main
    team = {"role": "leader", "block": "Lead", "contacts": [{"name": "Dev", "about": "the code"}], "helpers": []}
    client = Client(tmp_path, api, mode="agent", permission="default", extra_options={"scheme_team": team})
    try:
        client.send(type="send", text="Build a landing page", planning=False)
        asked = client.until("team_ask", timeout=60)
        assert asked["payload"]["block"] == "Dev" and asked["payload"]["message"] == "Build the page"
        client.send(type="answer", id=asked["payload"]["id"], value={"answer": "index.html is done"})
        finish = client.until("team_finish", timeout=60)
        assert finish["payload"]["answer"] == "The page is ready"
        client.send(type="answer", id=finish["payload"]["id"], value={"answer": "Accepted."})
        client.until("turn_finished", timeout=60)
        result = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "ask_block")
        assert "Answer from Dev" in result and "index.html is done" in result
        names = {tool["function"]["name"] for tool in api.requests[0].get("tools") or []}
        assert {"ask_block", "finish_scheme"} <= names
        assert not names & {"ask_previous_block", "run_helper", "helper_result", "stop_helper"}
        assert not any(event["type"] == "question" for event in client.seen)
    finally:
        client.close()


def test_two_ask_block_calls_in_one_step_work_at_once(tmp_path, api):
    """The leader asks two blocks in one step: both messages leave at once, before either answers
    (the engine runs the two calls side by side, not one after the other)."""
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return [("ask_block", {"block": "Dev", "message": "Code it"}), ("ask_block", {"block": "Test", "message": "Plan the tests"})]
        return None
    api.main_script = main
    team = {"role": "leader", "block": "Lead", "contacts": [{"name": "Dev", "about": ""}, {"name": "Test", "about": ""}], "helpers": []}
    client = Client(tmp_path, api, mode="agent", permission="default", extra_options={"scheme_team": team})
    try:
        client.send(type="send", text="Build a landing page", planning=False)
        first = client.until("team_ask", timeout=60)
        second = client.until("team_ask", timeout=20)  # while the first still waits for its answer
        assert {first["payload"]["block"], second["payload"]["block"]} == {"Dev", "Test"}
        for asked in (first, second):
            client.send(type="answer", id=asked["payload"]["id"], value={"answer": asked["payload"]["block"] + " is done"})
        client.until("turn_finished", timeout=60)
        results = [event["payload"]["content"] for event in client.seen
                   if event["type"] == "tool_result" and event["payload"].get("name") == "ask_block"]
        assert any("Dev is done" in row for row in results) and any("Test is done" in row for row in results)
    finally:
        client.close()


def test_a_member_with_helpers_gets_their_tools_and_its_subagent_definitions(tmp_path, api):
    """A member has no finish_scheme; its helpers come with run_helper (and helper_result and stop_helper
    for a session), and a subagent helper is one of its engine's agent definitions."""
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "run_helper", {"helper": "Search", "task": "Find three icon sets"}
        return None
    api.main_script = main
    api.tool_override = ("read_file", {"path": "notes.txt"})  # the subagent reads one file, then answers
    team = {"role": "member", "block": "Dev", "contacts": [{"name": "Lead", "about": ""}],
            "helpers": [{"name": "Search", "kind": "subagent", "when": "to look things up", "max_parallel": 1,
                         "definition": "helper-srch", "prompt": "You look things up.", "tools": [], "mcp_servers": ["__none__"],
                         "model": "", "reasoning": "", "permission_mode": ""},
                        {"name": "Reviews", "kind": "session", "when": "", "max_parallel": 1, "definition": "helper-rev"}]}
    # As the app sets a block with subagent helpers (sim_gui/scheme_team.py, TeamRunner.overrides).
    client = Client(tmp_path, api, mode="agent", permission="default",
                    extra_options={"scheme_team": team, "subagents_enabled": True})
    try:
        client.send(type="send", text="Code the page", planning=False)
        asked = client.until("team_helper", timeout=60)
        assert asked["payload"]["helper"] == "Search"
        client.send(type="answer", id=asked["payload"]["id"], value={"ok": True, "name": "Search #1", "definition": "helper-srch"})
        status = client.until("subagent_status", timeout=60)
        assert status["payload"]["agent"] == "helper-srch" and status["payload"]["name"] == "Search #1"
        client.until("turn_finished", timeout=90)
        names = {tool["function"]["name"] for tool in api.requests[0].get("tools") or []}
        assert {"ask_block", "run_helper", "helper_result", "stop_helper"} <= names and "finish_scheme" not in names
    finally:
        client.close()


def test_without_visuals_there_is_no_visual_guide(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"visuals": False})
    try:
        client.send(type="send", text="Hello", planning=False)
        client.until("turn_finished", timeout=60)
        assert not any(tool["function"]["name"] == "visual_guide" for tool in api.requests[0].get("tools") or [])
    finally:
        client.close()


def test_loading_numpy_does_not_wait_for_the_apps_next_command():
    """Windows: loading numpy looks at the standard input, and whatever looks at it waits while
    the reader of the app's commands waits for a line on the same pipe. The engine stood at
    "Loading engine configuration" once langchain 1.6 imported numpy with its agents."""
    pytest.importorskip("numpy")
    code = ("import sys, threading, time\n"
            "from sim_gui.engine.worker import command_stream\n"
            "commands, got = command_stream(), []\n"
            "reader = threading.Thread(target=lambda: got.extend(commands), daemon=True)\n"
            "reader.start()\n"
            "time.sleep(.5)\n"  # the reader waits for a line now, as the engine's does
            "assert 'numpy' not in sys.modules\n"
            "import numpy\n"
            "print('loaded', flush=True, file=sys.__stdout__)\n"
            "reader.join(30)\n"
            "print(repr(got), repr(sys.stdin.read()), flush=True, file=sys.__stdout__)\n")
    process = subprocess.Popen([sys.executable, "-u", "-c", code], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line) for line in process.stdout], daemon=True).start()
    try:
        try:
            assert lines.get(timeout=30).strip() == "loaded"
        except queue.Empty:
            process.kill()
            raise AssertionError(f"numpy was not loaded while the reader waited: {process.stderr.read()[-2000:]}")
        process.stdin.write('{"type": "shutdown"}\n')  # the commands still arrive, from the copy
        process.stdin.close()
        # ... and the standard input itself is empty: nothing else can take a command from it.
        assert lines.get(timeout=30).strip() == repr(['{"type": "shutdown"}\n']) + " ''"
        assert process.wait(timeout=30) == 0
    finally:
        if process.poll() is None:
            process.kill()


def test_what_changed_since_yesterday_is_not_written_over_and_lost_keys_come_back(tmp_path, api):
    """The whole way through the engine. A file read in one turn, changed by the user since, is not written over
    from memory, not even after the chat was opened again; and `.env`, which git ignores, is back after a command took it."""
    from sim_gui.services import turns
    old, theirs = "PORT = 8123\nHOST = 'a'\n", "PORT = 8123\nHOST = 'a'\nTIMEOUT = 30\n"
    take = "del .env" if os.name == "nt" else "rm .env"

    def main(messages):
        asked = max(index for index, message in enumerate(messages) if message.get("role") == "user")
        done = sum(message.get("role") == "tool" for message in messages[asked:])
        steps = ([("read_file", {"path": "config.py"})] if "Look at" in str(messages[asked]["content"]) else
                 [("write_file", {"path": "config.py", "content": old.replace("8123", "9000")}), ("run_command", {"cmd_command": take})])
        return steps[done] if done < len(steps) else None
    api.main_script = main
    options = {"mode": "agent", "permission": "bypassPermissions"}
    client = Client(tmp_path, api, **options)
    try:
        (client.project / "config.py").write_text(old, encoding="utf-8")
        (client.project / ".gitignore").write_text(".env\n", encoding="utf-8")
        (client.project / ".env").write_text("KEY=the-only-copy\n", encoding="utf-8")
        client.send(type="send", text="Look at the settings")
        client.until("turn_finished", timeout=60)
    finally:
        client.close()
    (client.project / "config.py").write_text(theirs, encoding="utf-8")
    client = Client(tmp_path, api, runtime=client.runtime, **options)
    try:
        client.send(type="send", text="Set the port to 9000 and clean up")
        client.until("turn_finished", timeout=60)
        written = next(event["payload"]["content"] for event in client.seen
                       if event["type"] == "tool_result" and event["payload"].get("name") == "write_file")
        assert "nothing was written" in written and (client.project / "config.py").read_text(encoding="utf-8") == theirs
        assert not (client.project / ".env").exists()
        files = next(event["payload"] for event in client.seen if event["type"] == "turn_files")
        assert files["followed"] and [Path(row["path"]).name for row in files["files"]] == [".env"] and files["files"][0]["ignored"]
        turns.revert([{"role": "assistant", "turn_files": files["files"]}], 0, client.runtime)
        assert (client.project / ".env").read_text(encoding="utf-8") == "KEY=the-only-copy\n"
    finally:
        client.close()
