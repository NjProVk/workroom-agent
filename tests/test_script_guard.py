"""Settings -> Experimental: a word in a script the reader does not use is cut out of the answer as
it streams, and the answer goes on; look-alike letters of another alphabet hold a call back once."""
from __future__ import annotations

import json

import pytest

from sim_gui.engine.script_guard import CallCheck, Cleaner, Guard
from sim_gui.services.settings import DEFAULT_ENGINE, Settings
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def guard(mode="fix", texts=("Почини тест в parser.py",), **values):
    one = Guard()
    one.found = []
    one.report = lambda owner, kind, text: one.found.append((kind, text))
    one.configure({"mode": mode, **values}, texts, values.pop("provider", "") if "provider" in values else "")
    return one


def piece(content=None, finish=None, **delta):
    body = {"id": "x", "object": "chat.completion.chunk", "model": "m", "created": 1,
            "choices": [{"index": 0, "delta": {**({"content": content} if content is not None else {}), **delta}, "finish_reason": finish}]}
    return b"data: " + json.dumps(body, ensure_ascii=False).encode("utf-8")


def passed(cleaner, *events):
    """The events through the cleaner: (the text that came out, the slip it stopped at)."""
    text = []
    for event in events:
        out, slip = cleaner.event(event)
        for one in out:
            if one.strip() != b"data: [DONE]":
                text.append(json.loads(one[5:])["choices"][0]["delta"].get("content") or "")
        if slip:
            return "".join(text), slip
    return "".join(text), None


# The stream ----------------------------------------------------------------------------------
def test_the_answer_is_cut_before_a_foreign_word():
    body = {"model": "m", "stream": True, "messages": [{"role": "user", "content": "Насколько это важно? В логе было 然后."}]}
    one = guard()
    cleaner = one.cleaner(body)
    untouched = piece("Это ")
    assert cleaner.event(untouched) == ([untouched], None)  # an event with nothing to change goes on as it came
    # The run is held back whole, then the answer stops before it.
    assert passed(cleaner, piece("очень "), piece("重"), piece("要"), piece(" для проекта.")) == ("очень ", "重要")
    assert cleaner.answer() == "Это очень " and cleaner.cuts == 1 and one.found == []
    # By a message, on any server: the answer so far, then a note with the word.
    follow = cleaner.follow("重要", "message")
    assert follow["messages"][:-2] == body["messages"] and follow["messages"][-2] == {"role": "assistant", "content": "Это очень"}
    assert follow["messages"][-1]["role"] == "user" and "“重要”" in follow["messages"][-1]["content"]
    assert {key: value for key, value in follow.items() if key != "messages"} == {"model": "m", "stream": True}
    # By the answer itself, where the server goes on with a started one.
    assert cleaner.follow("重要", "prefill")["messages"][-1] == {"role": "assistant", "content": "Это очень"}
    cleaner.went_on("重要")
    assert one.found == [("fixed", "重要")]
    # The request that goes on may begin with the space the answer already ends in.
    assert passed(cleaner, piece(" важно", role="assistant"), piece(" для проекта."), piece(finish="stop"), b"data: [DONE]") == (
        "важно для проекта.", None)
    assert cleaner.answer() == "Это очень важно для проекта."
    # What the conversation already has is a quote and stays.
    assert passed(one.cleaner(body), piece("Потом, то есть 然后, идёт запуск."), piece(finish="stop")) == (
        "Потом, то есть 然后, идёт запуск.", None)


def test_a_word_the_model_insists_on_stays():
    one = guard()
    cleaner = one.cleaner({"messages": []})
    assert passed(cleaner, piece("Это очень "), piece("重要"), piece(" для")) == ("Это очень ", "重要")
    assert cleaner.ways() == ["message"]  # "auto" on a server the app does not know: by a message
    cleaner.went_on("重要")
    assert passed(cleaner, piece("重要"), piece(" для")) == ("", "重要")
    assert cleaner.ways() == ["message"]
    cleaner.went_on("重要")
    # The third time at the same place it is let through and said so.
    assert passed(cleaner, piece("重要"), piece(" для проекта.")) == ("重要 для проекта.", None)
    assert one.found == [("fixed", "重要"), ("fixed", "重要"), ("kept", "重要")]
    # llama.cpp goes on with the answer itself first, and by a message when it slips there again.
    known = guard(provider="llamacpp").cleaner({"messages": []})
    assert passed(known, piece("Это очень "), piece("重要 ")) == ("Это очень ", "重要")
    assert known.ways() == ["prefill", "message"]
    known.went_on("重要")
    assert passed(known, piece("重要 ")) == ("", "重要") and known.ways() == ["message"]
    assert guard(way="prefill").cleaner({}).ways() == ["prefill", "message"]


def test_reasoning_and_calls_are_left_alone():
    cleaner = guard().cleaner({"messages": []})
    # Reasoning inside the answer is nobody's reading; the answer after it is.
    think = [piece("<think>"), piece("用户想知道 это 重要 или нет"), piece("</think>\n\n")]
    for event in think:
        assert cleaner.event(event) == ([event], None)
    assert passed(cleaner, piece("Это очень "), piece("重要"), piece(" для")) == ("Это очень ", "重要")
    # The server goes on from the reasoning and the answer so far.
    assert cleaner.follow("重要", "prefill")["messages"][-1]["content"] == "<think>用户想知道 это 重要 или нет</think>\n\nЭто очень"
    assert cleaner.follow("重要", "message")["messages"][-2]["content"] == "Это очень"
    # Reasoning sent apart from the answer is put back as the server would have it.
    apart = guard().cleaner({"messages": []})
    passed(apart, piece(reasoning_content="думаю 重要"), piece("Это очень "), piece("重要"), piece("!"))
    assert apart.follow("重要", "prefill")["messages"][-1]["content"] == "<think>\nдумаю 重要\n</think>\n\nЭто очень"
    # A run still held when the model goes on to a tool call is judged before the call passes.
    calling = guard().cleaner({"messages": []})
    call = piece(tool_calls=[{"index": 0, "id": "c", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}])
    assert passed(calling, piece("Сейчас открою "), piece("文件"), call) == ("Сейчас открою ", "文件")
    meant = guard().cleaner({"messages": []})
    out, slip = meant.event(piece("Перевод: 谢谢"))
    assert out == [piece("Перевод: ")] and slip is None
    out, slip = meant.event(call)
    assert slip is None and json.loads(out[0][5:])["choices"][0]["delta"]["content"] == "谢谢"
    assert json.loads(out[0][5:])["choices"][0]["delta"]["tool_calls"][0]["id"] == "c"
    # Events the app does not read as one piece of an answer pass as they are.
    for raw in (b": keep-alive", b"event: x\ndata: {}\ndata: {}", b"data: not json", b"data: {\"choices\": []}"):
        assert meant.event(raw) == ([raw], None)


def test_only_looking_changes_nothing():
    one = guard("mark")
    cleaner = one.cleaner({"messages": []})
    events = [piece("Привет，это очень "), piece("重要"), piece(" для проекта."), piece(finish="stop"), b"data: [DONE]"]
    for event in events:
        out, slip = cleaner.event(event)
        assert slip is None and b"".join(out) == event  # the bytes as the server sent them
    assert one.found == [("found", "重要")]
    assert Guard().cleaner({"messages": []}) is None  # off: the stream is not read at all
    # In "fix" the wide comma becomes a plain one in place.
    assert passed(guard().cleaner({}), piece("Привет，"), piece("это так。"), piece(finish="stop")) == ("Привет, это так.", None)
    # A server that cannot go on with a cut answer: the answer ends there, and nothing is cut again.
    broken = guard()
    cleaner = broken.cleaner({"messages": []})
    passed(cleaner, piece("Это очень "), piece("重要"), piece("!"))
    end = cleaner.failed("重要")
    assert json.loads(end[0][5:])["choices"][0] == {"index": 0, "delta": {}, "finish_reason": "stop"} and end[1] == b"data: [DONE]"
    assert broken.broken and broken.found == [("failed", "重要")]
    assert passed(broken.cleaner({"messages": []}), piece("Это очень "), piece("重要"), piece("!")) == ("Это очень 重要!", None)


def test_the_readers_scripts_come_with_each_message():
    one = guard(texts=["帮我修一下这个测试"])
    assert passed(one.cleaner({}), piece("这个问题很重要，"), piece("需要 срочно 处理")) == ("这个问题很重要，需要 ", "срочно")
    # A script named in the settings is the user's own in every chat; so is a word they listed.
    one = guard(texts=["fix the parser"], scripts=["cyrillic"], words=[" 重要 ", ""])
    assert passed(one.cleaner({}), piece("It is важно and 重要 and 然后 more")) == ("It is важно and 重要 and ", "然后")
    one.configure({"mode": "off"})
    assert one.cleaner({}) is None


# Calls ---------------------------------------------------------------------------------------
def test_lookalike_letters_hold_a_call_back_once(tmp_path):
    (tmp_path / "config.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "сache").mkdir()  # a folder that really has a Cyrillic letter in its name
    one = guard()
    check = CallCheck(one, tmp_path)
    call = {"name": "write_file", "args": {"path": "соnfig.py", "content": "x = 2\n"}}
    held = check.pre_tool_use(call)
    assert held["behavior"] == "deny" and "“соnfig”" in held["reason"] and "“config”, which exists" in held["reason"]
    assert "Cyrillic letters (с, о)" in held["reason"] and one.found == [("held", "соnfig")]
    assert check.pre_tool_use(call) is None  # the same call again runs
    # A name that is really there, and plain names, run at once.
    for args in ({"path": "сache/data.txt"}, {"path": "config.py"}, {"path": "отчёт.md", "content": "Привет, API"},
                 {"command": 'git commit -m "Обновил APIшку и PDF-файл"'}, {"path": ""}, {"path": 5}):
        assert check.pre_tool_use({"name": "write_file", "args": args}) is None, args
    held = check.pre_tool_use({"name": "run_command", "args": {"cmd_command": "python src/mаin.py --fast", "description": "Run it"}})
    assert held["behavior"] == "deny" and "“main”" in held["reason"] and "which exists" not in held["reason"]
    # Only looking: the call runs, and the name is told.
    look = guard("mark")
    assert CallCheck(look, tmp_path).pre_tool_use(call) is None and look.found == [("name", "соnfig")]
    assert CallCheck(Guard(), tmp_path).pre_tool_use(call) is None


# The settings --------------------------------------------------------------------------------
def test_the_guard_is_off_until_switched_on(tmp_path):
    settings = Settings(tmp_path)
    assert settings.values["script_guard"] == "off" and settings.values["script_guard_way"] == "auto"
    saved = settings.save({"script_guard": "fix", "script_guard_scripts": ["kana", "klingon", "cyrillic"],
                           "script_guard_words": " 重要 \n\n重要\nДао "})
    assert saved["script_guard_scripts"] == ["cyrillic", "kana"] and saved["script_guard_words"] == "重要\nДао"
    for values in ({"script_guard": "always"}, {"script_guard_way": "magic"}):
        with pytest.raises(ValueError):
            settings.save(values)


# The engine ----------------------------------------------------------------------------------
def slipping(messages):
    """A model that drops a Chinese word into a Russian answer until it is told about it."""
    last = messages[-1]
    if last["role"] == "assistant":
        return [" важно", " для проекта."]
    if "cut right before a word" in str(last["content"]):
        return ["важно для", " проекта."]
    if "Спасибо" in str(last["content"]):
        return ["Пожалуйста."]
    return ["Это", " очень ", "重", "要", " для проекта."]


@ENGINE
@pytest.mark.parametrize("way", ["message", "prefill"])
def test_a_foreign_word_never_reaches_the_chat(tmp_path, api, way):  # noqa: F811
    api.content_pieces = slipping
    client = Client(tmp_path, api, mode="chat")
    try:
        client.send(type="send", text="Насколько это важно?", planning=False, scripts={"mode": "fix", "way": way})
        client.until("turn_finished", timeout=60)
        kinds = [event["type"] for event in client.seen]
        assert "error" not in kinds and "cancelled" not in kinds
        assert "".join(str(event["payload"]) for event in client.seen if event["type"] == "content") == "Это очень важно для проекта."
        notices = [event["payload"] for event in client.seen if event["type"] == "notice" and isinstance(event["payload"], dict)]
        assert notices == [{"key": "scriptFixed", "detail": "重要"}]
        assert [event["payload"] for event in client.seen if event["type"] == "turn_usage"][-1]["slips"] == 1
        first, follow = api.requests[-2]["messages"], api.requests[-1]["messages"]
        if way == "prefill":
            assert follow[:-1] == first and follow[-1] == {"role": "assistant", "content": "Это очень"}
        else:
            assert follow[:-2] == first and follow[-2] == {"role": "assistant", "content": "Это очень"}
            assert follow[-1]["role"] == "user" and "“重要”" in follow[-1]["content"]
        # The history has the answer as the chat shows it: the word is not there to be copied again.
        client.seen.clear()
        client.send(type="send", text="Спасибо", planning=False, scripts={"mode": "fix", "way": way})
        client.until("turn_finished", timeout=60)
        history = api.requests[-1]["messages"]
        assert [row["content"] for row in history if row["role"] == "assistant"] == ["Это очень важно для проекта."]
        assert "重" not in json.dumps(history, ensure_ascii=False)
        assert not [event for event in client.seen if event["type"] == "notice"]
    finally:
        client.close()


@ENGINE
def test_only_looking_tells_what_was_found(tmp_path, api):  # noqa: F811
    api.content_pieces = slipping
    client = Client(tmp_path, api, mode="chat")
    try:
        before = len(api.requests)
        client.send(type="send", text="Насколько это важно?", planning=False, scripts={"mode": "mark"})
        client.until("turn_finished", timeout=60)
        assert "".join(str(event["payload"]) for event in client.seen if event["type"] == "content") == "Это очень 重要 для проекта."
        assert [event["payload"] for event in client.seen if event["type"] == "notice"] == [{"key": "scriptFound", "detail": "重要"}]
        assert len(api.requests) == before + 1  # nothing was asked a second time
        # Off, as it comes: the stream is the server's own.
        client.seen.clear()
        client.send(type="send", text="Насколько это важно?", planning=False)
        client.until("turn_finished", timeout=60)
        assert not [event for event in client.seen if event["type"] == "notice"]
    finally:
        client.close()
