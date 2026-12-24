"""Settings -> Locks -> Secrets: keys, tokens and passwords replaced by placeholders in what a model is
sent; a model on this computer or its local network is left alone unless the user asks for it too.
How a value goes back into a call is in test_secret_keeper.py."""
from __future__ import annotations

import json
import time
import re

import httpx
import pytest

from sim_gui.engine.secret_mask import HEAD, NOTE, PLACEHOLDER, Mask, likely, local
from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import bridge_with_chat
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
# Made of pieces: the file itself holds nothing that looks like a key (the commit check refuses that).
KEY = "sk-" + "live-" + "9f8e7d6c5b4a3928" + "1706f5e4d3c2b1a0"
GITHUB = "ghp_" + "a1B2c3D4e5F6g7H8i9J0" + "k1L2m3N4o5P6q7R8"
CLOUD = "https://api.models.example/v1/chat/completions"


def mask(mode="cloud", words="", known=()):
    one = Mask()
    one.configure(mode, words, known, b"salt-of-this-chat")
    return one


def test_a_server_on_this_computer_or_its_network_is_local_and_the_rest_is_not():
    for address in ("http://127.0.0.1:8080/v1", "http://localhost:11434", "http://[::1]:8080/v1", "http://192.168.1.20:8080",
                    "http://10.0.0.7:8000/v1", "http://172.20.0.2/v1", "http://gpubox:8080/v1", "http://rig.local:8080",
                    "http://100.101.102.103:8080/v1", "http://llm.lan/v1"):
        assert local(address), address
    for address in ("https://api.models.example/v1", "https://openrouter.ai/api/v1", "http://8.8.8.8:8080/v1",
                    "https://my-server.example.com/v1"):
        assert not local(address), address
    assert not mask("cloud").applies("http://127.0.0.1:8080/v1") and mask("cloud").applies(CLOUD)
    assert mask("all").applies("http://127.0.0.1:8080/v1") and not mask("off").applies(CLOUD)


def test_well_known_formats_and_named_values_are_found_and_code_is_left_alone():
    one = mask()
    found = one.known
    text = one.text(f"export OPENAI_API_KEY={KEY}\nGH={GITHUB}\nDB_PASSWORD=\"Tr0ub4dor&3xyz\"\n"
                    "url = postgres://admin:s3cretPass@db.internal:5432/app\n"
                    'config = {"client_secret": "aB3dE5gH7jK9mN1p", "retries": 3}\n'
                    "Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345\n")
    for secret in (KEY, GITHUB, "Tr0ub4dor&3xyz", "s3cretPass", "aB3dE5gH7jK9mN1p", "abcdefghijklmnopqrstuvwxyz012345"):
        assert secret not in text and secret in found.values(), secret
    assert text.count(HEAD) == 6 and "postgres://admin:" in text and "@db.internal:5432/app" in text
    assert '"retries": 3' in text and "OPENAI_API_KEY=" in text
    # Code that only has such a word in a name, and stand-ins for a value, stay as they are.
    code = ("MAX_TOKENS=100000000\ntoken = tokenizer.encode(text)\nAPI_KEY=${API_KEY}\npassword = \"<your-password>\"\n"
            "SECRET_KEY=changeme_please\napi_key = os.environ[\"API_KEY\"]\nTOKEN_LIMIT=4096\n\"token_count\": 15000\n")
    assert one.text(code) == code
    assert not likely("100000000") and not likely("development") and likely("correcthorsebatterystaple") and likely("Ab1-xyzq")
    key = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow\nIBAAKC\n-----END " + "RSA PRIVATE KEY-----"
    assert "MIIEow" not in one.text("key:\n" + key + "\nend")


def test_one_secret_is_one_placeholder_and_its_name_is_keyed_by_the_chat():
    one = mask()
    first, again = one.text(f"key {KEY} here"), one.text(f"and again: {KEY}.")
    name = PLACEHOLDER.search(first).group(1)
    assert PLACEHOLDER.search(again).group(1) == name and one.known == {name: KEY}
    other = Mask()
    other.configure("cloud", "", (), b"salt-of-another-chat")
    assert PLACEHOLDER.search(other.text(f"key {KEY} here")).group(1) != name
    # A placeholder that is already there (the model wrote it, nobody could put it back) stays.
    assert one.text(f"use [[SECRET_{name}]] please") == f"use [[SECRET_{name}]] please"


def test_the_users_own_words_patterns_and_the_apps_keys_are_hidden_too():
    one = mask(words="Project Falcon\n/acct-\\d{6}/\n/(unclosed/\nab", known=["app-held-key-123456"])
    text = one.text("Project Falcon pays from acct-204817 with app-held-key-123456; ab stays, acct-12 stays.")
    assert sorted(one.known.values()) == ["acct-204817", "app-held-key-123456"] and [row.value for row in one.listed.secrets] == ["Project Falcon"]
    assert "ab stays, acct-12 stays." in text and text.count(HEAD) == 2 and text.startswith("[[SECRET:hidden_")


def test_a_request_is_masked_where_the_model_reads_and_the_model_is_told():
    one = mask()
    body = {"model": "big-model", "stream": True, "temperature": 0.2,
            "tools": [{"type": "function", "function": {"name": "run_command", "description": "token = value"}}],
            "messages": [
                {"role": "system", "content": "You are an agent."},
                {"role": "user", "content": [{"type": "text", "text": f"Deploy with {KEY}"},
                                             {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
                {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "run_command",
                                                                  "arguments": json.dumps({"command": f"curl -H 'X: {KEY}' https://x"})}}]},
                {"role": "tool", "tool_call_id": "c1", "name": "run_command", "content": f"GITHUB_TOKEN={GITHUB}\nok"}]}
    masked = one.body(body)
    wire = json.dumps(masked)
    assert KEY not in wire and GITHUB not in wire and sorted(one.known.values()) == sorted([KEY, GITHUB])
    assert masked["messages"][0]["content"] == "You are an agent." + NOTE
    assert masked["tools"] == body["tools"] and masked["model"] == "big-model"
    assert masked["messages"][1]["content"][1] == body["messages"][1]["content"][1]
    arguments = json.loads(masked["messages"][2]["tool_calls"][0]["function"]["arguments"])
    assert PLACEHOLDER.search(arguments["command"]) and masked["messages"][3]["name"] == "run_command"
    assert body["messages"][3]["content"].startswith("GITHUB_TOKEN=ghp_")  # the engine's own history is untouched
    # The same request again is the same bytes: the model server's cache holds.
    assert json.dumps(one.body(body)) == wire and sum(one.take().values()) == 3 and one.take() == {}
    # Without a system message, the note becomes one.
    bare = one.body({"messages": [{"role": "user", "content": "hi"}]})
    assert bare["messages"][0] == {"role": "system", "content": NOTE.strip()}


def test_the_answer_is_left_as_the_model_wrote_it_and_other_requests_too():
    one = mask()
    request = httpx.Request("POST", CLOUD, json={"model": "big", "messages": [{"role": "user", "content": f"Use {KEY} to log in"}]},
                            headers={"Authorization": "Bearer provider-key-that-is-not-in-the-body"})
    sent = one.request(httpx, request)
    assert KEY not in sent.content.decode() and sent.headers["authorization"] == "Bearer provider-key-that-is-not-in-the-body"
    # A local model, a request that is not to a model, and the setting off: nothing is touched.
    for other, address in ((mask("cloud"), "http://127.0.0.1:8080/v1/chat/completions"), (mask("off"), CLOUD),
                           (mask("all"), "https://api.models.example/v1/models")):
        plain = httpx.Request("POST", address, json={"model": "m", "messages": [{"role": "user", "content": KEY}], "input": KEY})
        assert other.request(httpx, plain) is plain
    # Another service whose address only looks like a model's (no model is named) is left alone too.
    other = httpx.Request("POST", "https://chat.example.com/api/messages", json={"messages": [{"text": KEY}]})
    assert one.request(httpx, other) is other


@ENGINE
@pytest.mark.parametrize("mode", ["all", "cloud"])
def test_the_model_gets_placeholders_and_its_tool_call_runs_with_the_real_value_after_a_yes(tmp_path, api, mode):  # noqa: F811
    """The scripted server is on this computer: with "all" it is kept from the secret, with "cloud"
    it reads everything, as a local model does by default."""
    def script(messages):
        text = json.dumps(messages, ensure_ascii=False)
        value = PLACEHOLDER.search(text).group(0) if PLACEHOLDER.search(text) else KEY
        if not any(message.get("role") == "tool" for message in messages):
            return "tool", "write_file", {"path": "deploy.env", "content": f"API_KEY={value}\n"}
        return "answer", f"Saved {value} to deploy.env."
    api.reasoning_script = script
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text=f"Put the key {KEY} into deploy.env", planning=False, mask={"mode": mode, "words": ""})
        asked = []
        while (event := client.until({"question", "turn_finished"}, timeout=120))["type"] == "question":
            asked.append(event["payload"]["kind"])
            client.send(type="answer", id=event["payload"]["id"], value="y")
        kinds = [event["type"] for event in client.seen]
        assert "error" not in kinds and "cancelled" not in kinds
        wire = json.dumps(api.requests, ensure_ascii=False)
        # Whatever the model was shown, the file has the real value; the chat has what the model wrote.
        assert (client.project / "deploy.env").read_text(encoding="utf-8") == f"API_KEY={KEY}\n"
        answer = "".join(str(event["payload"]) for event in client.seen if event["type"] == "content")
        notices = [event["payload"] for event in client.seen if event["type"] == "notice" and isinstance(event["payload"], dict)]
        if mode == "all":
            assert KEY not in wire and HEAD in wire and "placeholders such as" in wire and asked == ["secret_use"]
            assert f"Saved {HEAD}" in answer and KEY not in answer
            assert {"key": "secretsHidden", "detail": "1"} in notices
        else:
            assert KEY in wire and HEAD not in wire and f"Saved {KEY} to deploy.env." in answer and not asked and not [row for row in notices if row.get("key") == "secretsHidden"]
    finally:
        client.close()


@ENGINE
def test_the_setting_rides_on_each_message_and_is_off_as_it_comes(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    try:
        assert bridge.settings.values["secret_mask"] == "off"
        bridge.send_message({"id": sid, "text": "Hello"})
        assert bridge.processes[sid].outbox[-1]["mask"] == {"mode": "off", "words": "", "secrets": [], "names_mode": "all", "missing": []}
        session["status"] = "idle"
        bridge.settings.save({"secret_mask": "all", "secret_mask_words": " Project Falcon \n\nProject Falcon\n/acct-\\d+/ "})
        bridge.send_message({"id": sid, "text": "Again"})
        mask = bridge.processes[sid].outbox[-1]["mask"]
        assert (mask["mode"], mask["words"]) == ("all", "Project Falcon\n/acct-\\d+/")
        with pytest.raises(ValueError):
            bridge.settings.save({"secret_mask": "sometimes"})
    finally:
        bridge.close()


def test_a_goal_judge_on_another_server_reads_the_chat_without_its_secrets(monkeypatch):
    from sim_gui.services import goals
    sent = {}

    def post(url, json=None, **_values):  # noqa: A002
        sent.update(url=url, body=json)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"verdict": "met", "reason": "done"}'}}]})
    monkeypatch.setattr(httpx, "post", post)
    session = {"messages": [{"role": "user", "text": f"Deploy with {KEY}"},
                            {"role": "assistant", "blocks": [{"type": "content", "text": "Deployed."}]}]}
    profile = {"host": "https://api.models.example/v1", "model": "judge", "api_provider": "openai"}
    goals.ask_other_model(profile, "judge-key", "the app is deployed", session, mask={"mode": "cloud", "words": ""})
    assert KEY not in json.dumps(sent["body"]) and HEAD in json.dumps(sent["body"])
    goals.ask_other_model({**profile, "host": "http://127.0.0.1:8080/v1"}, "", "the app is deployed", session,
                          mask={"mode": "cloud", "words": ""})
    assert KEY in json.dumps(sent["body"])  # a local judge, as a local model, reads everything
    goals.ask_other_model(profile, "judge-key", "the app is deployed", session)
    assert KEY in json.dumps(sent["body"])  # and with the setting off nothing changes


# -- The page ----------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services.settings import Settings  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_settings_hurry import put  # noqa: E402


def test_it_stands_with_the_secrets_off_as_it_comes_and_is_kept_at_once(page, tmp_path):  # noqa: F811
    put(page, **{key: value for key, value in json.loads(json.dumps(Settings(tmp_path).values, default=str)).items() if key != "language"})
    page.evaluate("""() => { const before = window.__fixtureReply; window.__fixtureReply = (method, args) => method === 'secrets_view'
      ? { result: { rows: [], words: 0, mode: 'all', project: '' } } : before?.(method, args); }""")
    last = "window.__fixture.calls.filter((row) => row.method === 'save_settings').pop()?.args"
    page.locator('[data-action="settings"]').click()
    # Found by the search, it opens on the half of the page it stands on.
    page.locator('#settings-search').fill('скрывать секреты')
    page.locator('.settings-hit[data-tab="locks"]').filter(has_text='Скрывать секреты от модели').click()
    expect(page.locator('#locks-tab-secrets')).to_have_attribute('aria-selected', 'true')
    mask = page.locator('#secret-mask')
    expect(mask).to_have_value('off')
    expect(page.locator('#secret-mask-words')).to_have_count(0)
    choose = lambda name: mask.evaluate("(node, name) => { node.value = name; node.dispatchEvent(new Event('change', { bubbles: true })); }", name)  # noqa: E731
    choose('cloud')
    page.locator('#secret-mask-words').fill('Project Falcon')
    page.locator('#secret-mask-words').blur()
    page.wait_for_function(f"({last}).secret_mask_words === 'Project Falcon'")
    choose('all')
    page.wait_for_function(f"({last}).secret_mask === 'all'")
    expect(page.locator('#secret-mask-words')).to_have_value('Project Falcon')
    # Nothing is left to save.
    page.locator('.settings-modal [data-action="close-modal"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)


def test_a_long_run_of_letters_is_read_in_no_time():
    """A dump in hex, or a page without a space: each letter in it could begin an address."""
    began = time.monotonic()
    for text in ("a1" * 100_000, "y" * 200_000, "&token" * 2_000):
        assert not mask("all").spans(text)
    assert time.monotonic() - began < 2
    assert len(mask("all").spans("dump " + "ab" * 5000 + " postgres://admin:s3cretPass@db.internal:5432/app")) == 1
