"""What a chat says when the model's server refuses, is no model server, or breaks off its answer."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

from sim_gui.bridge import Bridge
from sim_gui.services import refusals
from sim_gui.services.store import apply_event
from fake_server import Api
from test_cache_hooks_snapshots import ENGINE
from test_frontend import page  # noqa: F401 (fixture)
from test_interface_round_nine import open_chat
from test_worker_integration import Client

PAGE = b"<!doctype html><html><head><title>Router login</title></head><body>Login</body></html>"


@pytest.mark.parametrize("text, key", [
    ("Error code: 401 - Incorrect API key provided: sk-***", "modelKeyRefused"),
    ("Error code: 402 - Insufficient credits", "modelNoMoney"),
    ("Error code: 429 - {'code': 'insufficient_quota', 'message': 'You exceeded your current quota'}", "modelNoMoney"),
    ("Error code: 403 - Country not supported", "modelAccessRefused"),
    ("Error code: 404 - The model `qwen` does not exist", "modelUnknown"),
    ("Error code: 404 - {'detail': 'Not Found'}", "modelWrongPath"),
    ("http://192.168.1.1/chat/completions answers with a web page, not as a model server", "modelNotAServer"),
    ("No generations found in stream.", "modelNothingCame"),
    ("Error code: 429 - Rate limit reached for requests", ""), ("Error code: 500 - oops", ""), ("Connection error.", "")])
def test_a_refusal_is_known_by_the_servers_words(text, key):
    assert refusals.key_of(text) == key


def test_beside_the_words_stands_what_helps():
    page = "http://192.168.1.1/chat/completions answers with a web page, not as a model server"
    assert refusals.block_of(page)["detail"] == "http://192.168.1.1/chat/completions"
    assert refusals.block_of("No generations found in stream.")["detail"] == ""
    assert refusals.block_of("Error code: 402 - Insufficient credits")["detail"] == "Error code: 402 - Insufficient credits"
    assert refusals.block_of("Connection error.") == {"type": "error", "text": "Connection error."}


def answer(*events):
    session = {"messages": [{"id": "u", "role": "user", "text": "go"}], "status": "running", "stats": {}}
    for kind, payload in events:
        apply_event(session, {"type": kind, "payload": payload})
    return session["messages"][-1]["blocks"]


def broken(detail="ConnectionError"):
    return "notice", {"key": "stepFailed", "detail": detail}


def test_an_answer_that_broke_off_is_kept_once_and_apart():
    # As many copies of its beginning as there were tries, each with two lines of trouble, and all of them in the answer
    # that a scheme or a webhook passed on.
    call = ("tool_call", {"name": "read_file", "args": {}, "call_id": "1"}), ("tool_result", {"name": "read_file", "call_id": "1", "content": "ok"})
    retry = ("notice", {"key": "modelRetryOffline", "detail": "", "group": "model-retry"})
    blocks = answer(("content", "First I look."), *call, ("content", "The cart is"), retry, broken(), ("content", "The cart is wrong"), retry, broken(), ("content", "The cart"), broken("last"), ("content", "The cart is right."))
    assert [(block["type"], block.get("text") or block.get("name")) for block in blocks if block["type"] != "notice"] == [
        ("content", "First I look."), ("tool", "read_file"), ("cut", "The cart is wrong"), ("content", "The cart is right.")]
    [notice] = [block for block in blocks if block["type"] == "notice"]
    assert notice["key"] == "stepBrokenTimes" and notice["params"] == {"count": 3} and notice["detail"] == "last"
    # Once is said in the words of once; what was only thought stays a thought.
    blocks = answer(("thinking", "Hm"), broken(), ("content", "Done."))
    assert [block["type"] for block in blocks] == ["thinking", "notice", "content"] and blocks[1]["key"] == "stepFailed"
    # A step that broke later in the same answer is another trouble.
    blocks = answer(("content", "a"), broken(), ("content", "b"), *call, ("content", "c"), broken(), ("content", "d"))
    assert [block.get("key") for block in blocks if block["type"] == "notice"] == ["stepFailed", "stepFailed"]


def test_the_page_hears_that_the_words_it_shows_were_set_apart():
    """A try of the connection stands under the words by then, so they are not the newest block of the answer any more."""
    session = {"messages": [{"id": "u", "role": "user", "text": "go"}], "status": "running", "stats": {}}
    told = lambda *event: apply_event(session, {"type": event[0], "payload": event[1]})
    told("content", "I look at")
    told("notice", {"key": "modelRetry", "group": "model-retry", "detail": "Connection error."})
    _, shown = Bridge.tail_delta(session, None)
    told(*broken())
    changed = dict(Bridge.tail_delta(session, shown)[0]["blocks"])
    assert changed[0] == {"type": "cut", "text": "I look at"} and changed[1]["key"] == "stepFailed"


@ENGINE
def test_a_web_page_instead_of_a_model_is_asked_once(tmp_path):
    router = Api(lambda request, number: {"headers": {"Content-Type": "text/html"}, "body": [(PAGE, 0)]})
    client = Client(tmp_path, router, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Hello", planning=False)
        with pytest.raises(AssertionError, match="web page"):  # the client stops at an error
            client.until("turn_finished", timeout=60)
        said = client.seen[-1]["payload"]
        assert refusals.key_of(said) == "modelNotAServer" and "/chat/completions" in said
        assert len(router.requests) == 1
    finally:
        client.close()
        router.close()


def test_the_way_to_the_connection_stands_beside_the_refusal(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session; Object.assign(s.messages[1], { interrupted: true, blocks: [
      { type: 'cut', text: 'Начал отвечать и' }, { type: 'notice', key: 'stepBrokenTimes', text: '', detail: 'Connection error.', params: { count: 3 } },
      { type: 'error', text: 'Error code: 401 - Incorrect API key', key: 'modelKeyRefused', detail: 'Error code: 401 - Incorrect API key' }] });
      s.messages = [...s.messages]; window.__fixture.emit(); }""")
    answer = page.locator(".message.assistant").first
    expect(answer.locator(".error-block")).to_have_text("Сервер модели не принял ключ — Error code: 401 - Incorrect API key Открыть подключение")
    expect(answer.locator(".notice-block")).to_have_text("Ответ обрывался, шаг каждый раз начинался заново. Раз: 3 — Connection error.")
    expect(answer.locator(".sequence-label")).to_have_text("Начало ответа, который оборвался")
    expect(answer).not_to_contain_text("Начал отвечать и")
    answer.locator(".tool-sequence > summary").click()
    answer.locator(".thought-block > summary").click()
    expect(answer.locator(".thought-body")).to_have_text("Начал отвечать и")
    answer.locator(".error-block button").click()
    expect(page.locator("#settings-tab-provider")).to_have_attribute("aria-selected", "true")
