"""Why there is no answer, in the reader's words: the model's server, a conversation too long, an empty answer, a wrong setting."""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
import threading

import pytest
from rich.console import Console

from agent_sim.core import config, i18n, sampling
from agent_sim.core.run_control import RunControl
from agent_sim.core.stream import StreamEvent
from agent_sim.tests.console_terminal import PLAN, Played, refusal
from agent_sim.ui import console as classic, notices


@pytest.fixture
def ini(tmp_path, monkeypatch):
    path = tmp_path / "config.ini"
    monkeypatch.setattr(config, "CONFIG_PATHS", [path])
    for name in list(__import__("os").environ):
        if name.upper().startswith("AGENT_SIM_") and name.upper() != "AGENT_SIM_HOME":
            monkeypatch.delenv(name)
    config.get_settings.cache_clear()
    yield path
    config.get_settings.cache_clear()


def told(ini, text, encoding="utf-8"):
    ini.write_bytes(text.encode(encoding))
    config.get_settings.cache_clear()
    with pytest.raises(config.SettingsError) as error:
        config.get_settings()
    return str(error.value)


# config.ini ----------------------------------------------------------------------------------------------
def test_every_wrong_line_is_named_at_once(ini):
    words = told(ini, "[agent_sim]\nollama_host = http://h/v1\nmodle = m\nreasoning_effort = xhigh\ntemperature = warm\n"
                      "use_think = maybe\nmax_tokens = 1.5\n")
    assert str(ini) in words
    assert [line.strip() for line in words.splitlines()[1:]] == [
        "line 3, modle: there is no such setting. Did you mean model?",
        "line 4, reasoning_effort = xhigh: expected low, medium, high",
        "line 5, temperature = warm: expected a number",
        "line 6, use_think = maybe: expected true, false",
        "line 7, max_tokens = 1.5: expected a whole number"]


@pytest.mark.parametrize("text,words", [
    ("[agent-sim]\nmodel = m\n", "has no line [agent_sim]"),
    ("model = m\n[agent_sim]\nmodel = n\n", "has no line [agent_sim]"),
    ("[agent_sim]\nmodel = m\nmodel = n\n", "line 3: model stands there a second time"),
    ("[agent_sim]\nmodel = m\njust words\n", "line 3: this is no “name = value”: just words"),
    ("[agent_sim]\ntemperature = 7\n", "line 2, temperature = 7.0: expected 0.0–2.0"),
    ("[agent_sim]\nsampling_extra = {oops\n", "line 2, sampling_extra = {oops: expected {\"typical_p\": 0.9}"),
])
def test_a_file_that_cannot_be_read_says_where(ini, text, words):
    assert words in told(ini, text)


def test_a_wrong_variable_is_named_as_one(ini, monkeypatch):
    monkeypatch.setenv("AGENT_SIM_REASONING_EFFORT", "xhigh")
    words = told(ini, "[agent_sim]\nmodel = m\n")
    assert "AGENT_SIM_REASONING_EFFORT = xhigh: expected low, medium, high" in words and str(ini) not in words


def test_the_faults_are_told_in_the_files_own_language(ini):
    i18n.set_language(None)  # as in the console: nobody has chosen one yet
    try:
        assert told(ini, "[agent_sim]\nlanguage = de\nreasoning_effort = xhigh\n").splitlines()[0] == \
            i18n.table("de")["settings.bad"].replace("{file}", str(ini))
    finally:
        i18n.set_language("en")


@pytest.mark.parametrize("text,encoding", [
    ("ollama_host = 127.0.0.1:8080/v1\nmodel = m\n", "utf-8"),                          # no [agent_sim]: it is clear what is meant
    ("[agent_sim]\nollama_host = 127.0.0.1:8080/v1\nmodel = m\n", "utf-8-sig"),         # Notepad
    ("[agent_sim]\nollama_host = 127.0.0.1:8080/v1\nmodel = m\n", "utf-16"),            # PowerShell's >
    ("[agent_sim]\napi_provider = auto              ; auto, llamacpp\nollama_host = \"127.0.0.1:8080/v1\"\nmodel = 'm'\n", "utf-8"),
])
def test_what_is_clear_is_taken(ini, text, encoding):
    ini.write_bytes(text.encode(encoding))
    settings = config.get_settings()
    assert (settings.ollama_host, settings.model, settings.api_provider) == ("http://127.0.0.1:8080/v1", "m", "auto")


@pytest.mark.parametrize("written,address", [
    ("openrouter.ai/api/v1", "https://openrouter.ai/api/v1"), ("localhost:11434", "http://localhost:11434"),
    ("my.server.com:8443/v1", "http://my.server.com:8443/v1"), ("https://api.openai.com/v1", "https://api.openai.com/v1")])
def test_an_address_needs_no_scheme(ini, written, address):
    ini.write_text(f"[agent_sim]\nollama_host = {written}\nopenrouter_order = DeepInfra, Together\n", encoding="utf-8")
    settings = config.get_settings()
    assert settings.ollama_host == address and settings.openrouter_order == ["DeepInfra", "Together"]


def test_the_example_can_be_copied_and_names_every_setting(ini):
    text = config.EXAMPLE.read_text(encoding="utf-8")
    ini.write_text(text, encoding="utf-8")
    config.get_settings()
    missing = [name for name in config.Settings.model_fields if not __import__("re").search(rf"\b{name}\b", text)]
    assert missing == ["api_key_host"]  # an app's own word, no setting of the file


# Generation parameters and the wait -----------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["agent", "orchestrator"])
def test_the_parameters_of_the_file_reach_the_modes_with_tools(ini, mode, monkeypatch):
    from agent_sim.models import get_model
    monkeypatch.delenv("LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S", raising=False)
    ini.write_text("[agent_sim]\nollama_host = http://127.0.0.1:9/v1\napi_provider = llamacpp\nmodel = m\ntemperature = 0.2\n"
                   "top_p = 0.5\ntop_k = 7\nmax_tokens = 123\nseed = 5\nmodel_silence_timeout = 900\n", encoding="utf-8")
    model = get_model(mode)(use_skills=False)
    clients = [model._llm] if mode == "agent" else [model._enhancer._llm, model._planner._agent_llm, model._planner._json_llm,
                                                    model._developer._llm, model._reviewer._llm]
    for client in clients:
        assert (client.temperature, client.top_p) == (0.2, 0.5)
        assert {key: client.extra_body[key] for key in ("top_k", "max_tokens", "seed")} == {"top_k": 7, "max_tokens": 123, "seed": 5}
        assert client.stream_chunk_timeout == 900


def test_an_app_with_parameters_of_its_own_is_left_alone(ini, monkeypatch):
    from agent_sim.models import get_model
    ini.write_text("[agent_sim]\nollama_host = http://127.0.0.1:9/v1\napi_provider = llamacpp\ntemperature = 0.2\nseed = 5\n", encoding="utf-8")
    client = get_model("agent")(use_skills=False, own_sampling=False)._llm
    assert (client.temperature, client.top_p, client.presence_penalty) == (0.6, 0.95, 0.0)
    assert client.extra_body["top_k"] == 20 and "seed" not in client.extra_body


def test_an_empty_line_leaves_the_parameter_to_the_server(ini):
    ini.write_text("[agent_sim]\ntemperature =\ntop_p =\ntop_k =\n", encoding="utf-8")
    made = sampling.for_agent(config.get_settings(), {"top_k": 20, "min_p": 0.0})
    assert made == {"presence_penalty": 0.0, "extra_body": {"min_p": 0.0}}
    ini.write_text("[agent_sim]\nmodel = m\n", encoding="utf-8")  # no such lines: the engine's own
    config.get_settings.cache_clear()
    assert sampling.for_agent(config.get_settings(), {"top_k": 20}) == {"temperature": 0.6, "top_p": 0.95, "presence_penalty": 0.0,
                                                                       "extra_body": {"top_k": 20}}


# A turn without an answer ---------------------------------------------------------------------------------
async def _events(*events):
    for event in events:
        yield event


def shown(monkeypatch, *events):
    screen = Console(file=StringIO(), width=200)
    monkeypatch.setattr(classic, "console", screen)
    control = RunControl(model_name="played")

    async def run():
        control.reset_for_turn()
        await classic.print_stream(_events(*events), control=control)
    asyncio.run(run())
    return screen.file.getvalue(), control


@pytest.mark.parametrize("payload,words", [
    ({"reason": "too_long", "limit": 8192}, "longer than the model can hold (8192 tokens). Compact it and write again (/compact, /clear)"),
    ({"reason": "empty"}, "The model wrote no answer"), ({"reason": "content_filter"}, "content filter withheld"),
    ({"reason": "length"}, "The answer was cut off")])
def test_a_turn_without_its_answer_says_why(monkeypatch, payload, words):
    text, control = shown(monkeypatch, StreamEvent(type="ended", payload=payload))
    assert words in text and control.outcome == payload["reason"]


def test_an_error_names_the_server_the_model_and_the_file(ini, monkeypatch):
    ini.write_text("[agent_sim]\nollama_host = http://10.0.0.5:8080/v1\nmodel = m\n", encoding="utf-8")
    text, control = shown(monkeypatch, StreamEvent(type="error", payload="Planning failed: Connection error."))
    assert "The model server does not answer" in text and "Planning failed" not in text
    assert "http://10.0.0.5:8080/v1" in text and "played" in text and "config.ini" in text and control.outcome == "error"


def test_without_a_file_the_error_says_what_to_copy_and_where(ini, monkeypatch):
    text, _ = shown(monkeypatch, StreamEvent(type="error", payload="Connection error."))
    assert "http://localhost:11434" in text and "config.ini.example" in text and "nothing is set up yet" in text


def test_a_step_that_broke_off_is_no_tools_result(monkeypatch):
    text, _ = shown(monkeypatch, StreamEvent(type="tool_result", payload={
        "name": "mcp", "content": "Your previous response was cut off (StreamChunkTimeoutError: No streaming chunk received for 600.0s)"}))
    assert "sent nothing for longer than the wait limit" in text and "model_silence_timeout = 600" in text and "Result of" not in text


def test_the_full_screen_view_says_the_same(ini):
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from agent_sim.ui.turn_tui import TurnTUI
    ini.write_text("[agent_sim]\nollama_host = http://10.0.0.5:8080/v1\nmodel = m\n", encoding="utf-8")

    async def run(*events):
        control = RunControl(ui_mode="tui", model_name="played")
        ui = TurnTUI(control)

        async def stream():
            control.on_model_retry({"reason": "rate_limit", "wait": 5, "attempt": 1, "attempts": 4})
            for event in events:
                yield event
        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            await asyncio.wait_for(ui.run_stream(stream()), 5)
        return ui.log_buffer.text.replace("\n", " "), control
    text, control = asyncio.run(run(StreamEvent(type="error", payload="Error code: 401 - Invalid API key")))
    assert "trying again in 5 s" in text and "did not accept the key" in text and "http://10.0.0.5:8080/v1" in text and control.outcome == "error"
    text, control = asyncio.run(run(StreamEvent(type="ended", payload={"reason": "too_long", "limit": 8192})))
    assert "(8192 tokens)" in text and "/compact" in text and control.outcome == "too_long"
    broken = StreamEvent(type="tool_result", payload={"name": "mcp", "content": "StreamChunkTimeoutError: No streaming chunk received"})
    text, _ = asyncio.run(run(broken))
    assert "model_silence_timeout = 600" in text and "Result of" not in text


def test_the_full_screen_view_names_the_keys_of_its_question_at_once(monkeypatch):
    """Without a key pressed: the line under the question still offered to write a message to the agent."""
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from agent_sim.ui import turn_tui
    monkeypatch.setattr(turn_tui, "QUIET", 0.1)

    async def run():
        ui = turn_tui.TurnTUI(RunControl(ui_mode="tui"))

        async def comes(key):
            """What the reader sees, row by row, has these words (the first of them: a row may be cut at the edge)."""
            words, shown = i18n.t(key)[:40], ""
            while words not in shown:
                await asyncio.sleep(0.02)
                screen, size = ui._app.renderer.last_rendered_screen, ui._app.output.get_size()
                if screen is not None:
                    shown = "\n".join("".join(screen.data_buffer[y][x].char for x in range(size.columns)) for y in range(size.rows))

        async def stream():
            await comes("tui.hintMessage")
            await asyncio.sleep(0.3)  # the view has settled: nothing but the question itself has it drawn anew
            answer = asyncio.create_task(ui._ask("tool_confirm", "Write the file?", True))
            await comes("tui.hintAllow")
            pipe.send_text("n\r")
            assert await answer is False
            await comes("tui.hintMessage")
            yield StreamEvent(type="done", payload="done")
        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            assert await ui.run_stream(stream()) == "done"
    asyncio.run(asyncio.wait_for(run(), 5))


def test_the_tags_of_a_plan_are_not_shown():
    tags = notices.PlanTags()
    assert "".join([tags.feed(piece) for piece in ("<pl", "an>\n1. read <b", "> it\n</pla", "n>", " a <")] + [tags.rest()]) == "1. read <b> it\n a <"


def turn(ini, play, message="hello", **settings):
    """One message to the whole agent in front of a played server; what the reader is told of its waits, and the events."""
    from agent_sim.core.run_control import set_active_control
    from agent_sim.embed import set_shared_plan_prefix
    from agent_sim.models import get_model
    server = Played(play)
    ini.write_text(f"[agent_sim]\nollama_host = {server.url}\napi_provider = llamacpp\nmodel = played\n"
                   + "".join(f"{key} = {value}\n" for key, value in settings.items()), encoding="utf-8")
    config.get_settings.cache_clear()
    model = get_model("agent")(use_skills=False)
    set_shared_plan_prefix(model, True)
    waits, control = [], RunControl()
    notices.listen(control, waits.append)

    async def run():
        control.reset_for_turn()
        set_active_control(control)
        try:
            return [event async for event in model.stream(message)]
        finally:
            set_active_control(None)
    try:
        return asyncio.run(run()), waits, server.requests, model
    finally:
        server.close()


@pytest.fixture
def listing():
    """A server's list of models; status: it refuses even that."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"data": [{"id": "llama3.2:latest"}, {"id": "qwen4"}]}).encode()
            self.send_response(self.server.status if self.path.endswith("/models") else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.status, server.url = 200, f"http://127.0.0.1:{server.server_port}/v1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown(), server.server_close()


@pytest.mark.parametrize("provider,model,status,problem", [
    ("ollama", "llama3.2", 200, ""), ("ollama", "mistral", 200, "model"),
    ("llamacpp", "any name", 200, ""),  # such a server answers to every name with the model it holds
    ("openai", "m", 401, "key"), ("openai", "m", 403, "access"), ("openai", "m", 500, "")])
def test_what_is_wrong_with_the_server_is_known_before_the_first_message(ini, listing, provider, model, status, problem):
    from agent_sim.core.model_info import fetch_model_info
    listing.status = status
    ini.write_text(f"[agent_sim]\nollama_host = {listing.url}\napi_provider = {provider}\nmodel = {model}\n", encoding="utf-8")
    info = fetch_model_info()
    assert info.problem == problem and (problem != "model" or info.display_name == "mistral")


def test_a_server_that_is_not_there_is_known_too(ini):
    from agent_sim.core.model_info import fetch_model_info
    ini.write_text("[agent_sim]\nollama_host = http://127.0.0.1:9/v1\n", encoding="utf-8")
    assert fetch_model_info().problem == "offline"


@pytest.mark.parametrize("pieces,then,kept,event", [
    (["Half of ", "it"], "stop", "Half of it", "cancelled"), ([], "stop", "[Interrupted by user", "cancelled"),
    (["Half of it"], RuntimeError("gone"), "Half of it", "error"), ([], RuntimeError("gone"), "[Error: gone]", "error"),
    (["All of it"], None, "All of it", "done"), ([], None, "[The answer is empty", "done")])
def test_an_answer_without_tools_is_kept_as_it_was_written(pieces, then, kept, event):
    """A note stands in the history only where nothing came: what the model wrote stays its own words."""
    from types import SimpleNamespace
    from langchain_core.messages import AIMessageChunk
    from agent_sim.core.plain_answer import plain_answer
    from agent_sim.core.run_control import set_active_control
    history, control = [], RunControl()

    async def answer(messages):
        for piece in pieces:
            yield AIMessageChunk(content=piece)
        if then == "stop":
            control.request_cancel()
            await asyncio.sleep(30)
        elif then is not None:
            raise then
    mode = SimpleNamespace(_llm=SimpleNamespace(astream=answer), memory=SimpleNamespace(add_assistant=history.append))

    async def run():
        control.reset_for_turn()
        set_active_control(control)
        try:
            return [event.type async for event in plain_answer(mode, [], lambda chunk: "")]
        finally:
            set_active_control(None)
    assert asyncio.run(asyncio.wait_for(run(), 5))[-1] == event
    assert len(history) == 1 and (history[0] == kept or not pieces and history[0].startswith(kept))


def test_a_busy_server_is_told_of_while_it_is_waited_for(ini):
    refusals = iter([refusal(429, "Rate limit exceeded", retry_after="1")])
    events, waits, requests, _ = turn(ini, lambda request, words, planning, last: next(refusals, PLAN if planning else "Here I am."))
    assert waits == ["The provider's request limit was reached (429): trying again in 1 s, attempt 1 of 4"]
    assert "".join(event.payload for event in events if event.type == "content") == "Here I am."


def test_a_refusal_at_the_plan_ends_the_turn_and_is_no_plan(ini):
    events, _, requests, model = turn(ini, lambda *_: refusal(401, "Invalid API key provided"))
    assert len(requests) == 1  # the work would only be refused the same way
    assert [event.type for event in events if event.type in ("error", "tool_result")] == ["error"]
    assert "Do not retry the exact same call" not in json.dumps([str(m.content) for m in model.memory.get_all()])


def test_planning_and_working_begin_with_the_same_words(ini):
    from agent_sim.core import session_history
    begun = session_history.archive_size()
    _, _, (plan, work), _ = turn(ini, lambda request, words, planning, last: PLAN if planning else "Done.")
    assert plan["tools"] == work["tools"] and plan["messages"][:-1] == work["messages"][:-1]
    assert plan["messages"][-1]["content"].startswith("hello") and work["messages"][-1]["content"].startswith("hello")
    # The plan is no part of the answer in the log of the steps, which the recall of a session and the app's import read.
    log = (session_history._directory() / "history.jsonl").read_bytes()[begun:].decode("utf-8")
    steps = [json.loads(line) for line in log.splitlines()]
    assert [(row["kind"], row["message"]["data"]["content"]) for row in steps] == [("message", "hello"), ("plan", PLAN), ("message", "Done.")]


@pytest.mark.parametrize("mode", ["agent", "chat"])
def test_a_field_of_the_file_the_server_refuses_is_told_of(ini, mode):
    from agent_sim.core.run_control import set_active_control
    from agent_sim.models import get_model

    def play(request, words, planning, last):
        return refusal(400, "Unrecognized request argument supplied: top_k") if "top_k" in request else PLAN if planning else "Here I am."
    server, told, control = Played(play), [], RunControl()
    ini.write_text(f"[agent_sim]\nollama_host = {server.url}\napi_provider = llamacpp\nmodel = {mode}-played\ntop_k = 7\n", encoding="utf-8")
    model = get_model(mode)(use_skills=False)
    notices.listen(control, told.append)

    async def run():
        control.reset_for_turn()
        set_active_control(control)
        try:
            return "".join([event.payload async for event in model.stream("hello") if event.type == "content"])
        finally:
            set_active_control(None)
    try:
        assert asyncio.run(run()) == "Here I am." and told == ["The model does not take top_k; requests go without it."]
    finally:
        server.close()
