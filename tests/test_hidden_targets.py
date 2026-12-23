"""A program's targets kept from a model on somebody else's server (the switch of a program, Settings -> Bug bounty): the
model sees placeholders, the tools get the real addresses, and a model on this computer or its network sees everything."""
from __future__ import annotations

import json
import time

import httpx
import pytest

from sim_gui.engine.secret_mask import HEAD, NOTE, PLACEHOLDER, PLACES, Mask, Unmasker, held
from sim_gui.services import goals
from sim_gui.services.program_scope import Verdict
from test_program_hub import app, program, say, started  # noqa: F401 (fixture)

CLOUD, HERE = "https://api.models.example/v1/chat/completions", "http://192.168.1.20:8080/v1/chat/completions"
KEY = "sk-" + "live-" + "9f8e7d6c5b4a3928" + "1706f5e4d3c2b1a0"
HOSTS = {"names": ["shop.test", "pay.test", "xn--80aairftm.xn--p1ai", "магазин.рф"], "nets": ["203.0.113.0/28", "2001:db8:5::/48"]}


def mask(mode="off", hosts=HOSTS, secrets=()):
    one = Mask()
    one.configure(mode, "", (), b"salt", secrets, hosts=hosts)
    return one


def hidden(text, **more):
    found = {}
    return mask(**more).text(text, formats=False, hosts=found), found


def test_a_name_is_hidden_with_whatever_stands_before_it():
    text, found = hidden("GET https://api.shop.test:8443/orders?next=//PAY.test/x then shop.test, not myshop.test or shop.testing or shop-test.")
    assert sorted(found.values()) == ["PAY.test", "shop.test"] and "https://api.[[SECRET_" in text and "]]:8443/orders?next=//[[SECRET_" in text
    assert "myshop.test or shop.testing or shop-test." in text
    # One name is one placeholder, so the model can tell the hosts apart and put them together.
    names = {value: name for name, value in found.items()}
    assert text.count(names["shop.test"]) == 2


def test_a_name_inside_an_escaped_or_encoded_text_is_hidden_too():
    for text in (json.dumps({"command": "cat <<EOF\nshop.test\nEOF\n\tpay.test"}), "return_to=https%3A%2F%2Fshop.test%2Flogin", "see shop.test.Then go on", "[shop.test](http://pay.test)", "магазин.рф и xn--80aairftm.xn--p1ai"):
        told, _found = hidden(text)
        assert "shop.test" not in told and "pay.test" not in told and "магазин" not in told and "xn--80" not in told, told
        assert Unmasker(_found, False).plain(told) == text


def test_the_addresses_of_a_network_are_hidden_and_others_are_not():
    text, found = hidden("203.0.113.5:80, 203.0.113.15, 203.0.113.16, 203.0.113.0/28, [2001:db8:5::1]:443 and 2001:db8:6::1, version 1.2.3.4, 999.1.1.1")
    assert sorted(found.values()) == ["2001:db8:5::1", "203.0.113.0", "203.0.113.15", "203.0.113.5"]
    assert "203.0.113.16" in text and "]]/28" in text and "2001:db8:6::1, version 1.2.3.4, 999.1.1.1" in text


def test_only_a_model_somewhere_else_is_kept_from_them():
    one = mask()
    assert one.hides_hosts(CLOUD) and not one.hides_hosts(HERE) and one.hides_hosts(HERE, "minimax-m2:cloud")
    body = {"model": "m", "messages": [{"role": "system", "content": "You are an agent."}, {"role": "user", "content": f"Look at shop.test with {KEY}"}]}
    request, found = one.masked(httpx, httpx.Request("POST", CLOUD, json=body))
    sent = json.loads(request.content)
    assert "shop.test" not in sent["messages"][1]["content"] and KEY in sent["messages"][1]["content"]  # hiding keys is a switch of its own
    assert sent["messages"][0]["content"] == "You are an agent." + PLACES and "hosts under test" in PLACES
    near = httpx.Request("POST", HERE, json=body)
    assert list(found.values()) == ["shop.test"] and one.masked(httpx, near) == (near, {})
    # Keys are kept from every model by the user's own setting: the targets still only from a cloud one.
    both = mask("all")
    near, far = (json.loads(both.request(httpx, httpx.Request("POST", url, json=body)).content)["messages"] for url in (HERE, CLOUD))
    assert "shop.test" in near[1]["content"] and KEY not in near[1]["content"] and near[0]["content"].endswith(NOTE)
    assert "shop.test" not in far[1]["content"] and KEY not in far[1]["content"] and far[0]["content"].endswith(NOTE + PLACES)


def test_what_a_tool_was_called_with_and_what_it_said_are_hidden():
    body = {"model": "m", "messages": [{"role": "assistant", "content": None, "tool_calls": [{"id": "t", "type": "function", "function": {"name": "fetch", "arguments": json.dumps({"url": "https://shop.test/a", "name": "pay.test"})}}]},
                                       {"role": "tool", "tool_call_id": "t", "name": "fetch", "content": "shop.test says hello"}]}
    found = {}
    masked = mask().body(body, False, False, hosts=found)
    wire = json.dumps(masked)
    assert "shop.test" not in wire and "pay.test" not in wire and masked["messages"][1]["tool_calls"][0]["function"]["name"] == "fetch" and len(found) == 2


def test_the_targets_are_no_secrets_of_the_count():
    one = mask("cloud")
    one.body({"messages": [{"role": "user", "content": f"shop.test {KEY}"}]}, hosts={})
    assert sum(one.take().values()) == 1


def test_a_long_text_and_a_long_list_are_read_quickly():
    one = mask(hosts={"names": [f"host{n}.shop{n % 50}.test" for n in range(5000)], "nets": [f"10.{n // 250}.{n % 250}.0/24" for n in range(2000)]})
    text = ("GET https://api.host77.shop27.test/a 10.1.7.9 " * 4000) + "a" * 300_000 + ("deadbeef." * 20_000) + ("1:" * 50_000)
    began = time.time()
    told = one.text(text, hosts={})
    assert time.time() - began < 6 and "host77.shop27.test" not in told and "10.1.7.9" not in told


# From the program to the model -------------------------------------------------------------------------------------------
def last(engine):
    return [row for row in engine.written if row.get("type") == "send"][-1]["mask"]


def test_the_chats_of_a_program_get_what_to_hide_with_each_message(app):  # noqa: F811
    session, engine = started(app, app.shop)
    assert "hosts" not in last(engine)  # a chat without a program is told what it always was
    row = program(app, targets=["*.shop.test", "https://pay.test:8443/app/*", "203.0.113.0/28", "магазин.рф"], exclusions=["api-*.partner.test", "status.shop.test"])
    engine = say(app, session)
    assert not last(engine).get("hosts")
    app.program_hub.save({**row, "hide_targets": True, "enabled": True})
    engine = say(app, session)
    hosts = last(engine)["hosts"]
    assert set(hosts["names"]) == {"shop.test", "pay.test", "магазин.рф", "xn--80aairftm.xn--p1ai", "partner.test", "status.shop.test"} and hosts["nets"] == ["203.0.113.0/28"]
    _other, second = started(app, app.other)
    assert "hosts" not in last(second)
    app.program_hub.set_mode(False)
    assert not app.program_hub.hidden(session)


def test_the_agent_is_not_told_whose_program_it_is(app):  # noqa: F811
    row = program(app, name="Example Shop", link="https://hackerone.com/example-shop")
    session, _engine = started(app, app.shop)
    assert "Example Shop" in app.program_hub.desk.rules(session["id"])
    app.program_hub.save({**row, "hide_targets": True})
    say(app, session)
    desk = app.program_hub.desk
    told = desk.rules(session["id"])
    assert "Example Shop" not in told and "example-shop" not in told and "shop.test" in told  # the addresses are hidden on their way out
    seat, held = desk.seats[session["id"]], app.program_hub.programs.rows[0]
    refusals = [desk.words(seat, held, Verdict(kind, "shop.test", "https://shop.test/x", "10.0.0.7")) for kind in ("excluded", "inner", "unclear", "outside", "blocked")]
    assert all(words and "Example Shop" not in words for words in refusals) and "outside the program: none of its lines" in refusals[3]
    assert "Example Shop" in desk.words(seat, {**held, "hide_targets": False}, Verdict("outside", "", "https://a.test/"))


def test_a_check_by_another_model_hides_them_too_and_answers_in_plain_words(monkeypatch):
    asked = []

    def ask(profile, key, body, timeout):
        asked.append(body)
        name = PLACEHOLDER.search(json.dumps(body["messages"][1])).group(0)
        return httpx.Response(200, json={"choices": [{"message": {"content": f"NOT MET: the page of {name} was not opened"}}]}, request=httpx.Request("POST", CLOUD))
    from sim_gui.services import external_models
    monkeypatch.setattr(external_models, "ask", ask)
    session = {"messages": [{"role": "user", "text": "Open shop.test"}]}
    _verdict, reason = goals.ask_other_model({"model": "judge", "host": "https://api.models.example/v1"}, "", "shop.test was opened", session, mask={"mode": "off", "words": "", "hosts": HOSTS})
    assert "shop.test" not in json.dumps(asked[0]) and HEAD not in reason and "shop.test" in reason


@pytest.mark.parametrize("text", [
    "scan_shop.test.txt", "shop.test-scan.txt", "_shop.test_ and **shop.test**", "my-shop.test", "shop.test.", "https%253A%252F%252Fshop.test%252Fx", "\x1b[32mshop.test\x1b[0m", "\x1b[1;32mshop.test", "\\x1b[32mshop.test", "\x0cshop.test", "\\x0cshop.test",
    r"^shop\.test$", r"(?:shop\.test|pay\.test)", "data: shop.test", "data:shop.test", json.dumps(json.dumps({"a": "x\nshop.test"})), "\u00e9shop.test/shop.test"])
def test_a_name_is_hidden_beside_any_sign(text):
    told, found = hidden(text)
    assert "shop.test" not in told.replace("\u00e9shop.test", "").replace("\\", "") and "shop.test" in [value.replace("\\", "") for value in found.values()], told
    back = Unmasker(found, False)
    assert back.plain(told, escaped=False) == text


@pytest.mark.parametrize("text, left", [
    ("203.0.113.5-20", "-20"), ("203.0.113.7-203.0.113.9", "-"), ("nmap_203.0.113.7.xml", "nmap_"), (json.dumps({"content": "a\n203.0.113.7\t203.0.113.8"}), "content"), ("http%3A%2F%2F203.0.113.7%2F", "%2F"), ("203.0.113.7.nip.io", ".nip.io"), ("v203.0.113.7", "v"),
    (json.dumps({"content": "a\n2001:db8:5::7"}), "content"), ("%2F2001:db8:5::7", "%2F"), ("[2001:db8:5::7]:443", ":443"), ("2001:db8:5::7_x", "_x")])
def test_an_address_is_hidden_beside_any_sign(text, left):
    told, found = hidden(text)
    assert "203.0.113" not in told and "2001:db8:5" not in told and found and left in told, told


def test_what_is_no_address_of_the_program_stays():
    for text in ("1.203.0.113.7", "203.0.113.7.8", "203.0.113.700", "203.0.113.16", "the release 2.5.1", "node.js", "myshop.test", "shop.tests", "data:image/png;base64,c2hvcC50ZXN0"):
        assert hidden(text)[0] == text


def test_a_page_with_another_address_in_it_hides_its_own_host(app):  # noqa: F811
    row = program(app, targets=["https://web.shop.test/r/https://x.test/*", "*.lab.test"], exclusions=["https://api-*.dev.shop.test/x"])
    app.program_hub.save({**row, "hide_targets": True, "enabled": True})
    session, _engine = started(app, app.shop)
    assert app.program_hub.hidden(session)["names"] == ["web.shop.test", "lab.test", "dev.shop.test"]


def test_the_rest_of_the_patterns_reads_a_long_run_of_letters_once():
    one = mask("cloud")
    began = time.time()
    for text in ("a-" * 100_000, "token-" * 50_000, "TOKEN_" * 50_000 + "\n", "password." * 30_000, "a.b-" * 50_000, "secret " * 30_000):
        one.text(text, hosts={})
    assert time.time() - began < 8
    # And finds what it found.
    one = mask("cloud")
    one.text('config = {"client_secret": "aB3dE5gH7jK9mN1p"}\nmy-api-key: \'Zx9-Yw8-Vu7-Ts6\'\nexport DB_PASSWORD="Tr0ub4dor&3xyz"')
    assert sorted(one.known.values()) == ["Tr0ub4dor&3xyz", "Zx9-Yw8-Vu7-Ts6", "aB3dE5gH7jK9mN1p"]


def test_the_judge_gets_no_name_that_can_be_guessed_and_no_half_of_one(monkeypatch):
    asked = []

    def ask(profile, key, body, timeout):
        asked.append(json.dumps(body))
        return httpx.Response(200, json={"choices": [{"message": {"content": "MET"}}]}, request=httpx.Request("POST", CLOUD))
    from sim_gui.services import external_models
    monkeypatch.setattr(external_models, "ask", ask)
    # A result cut in the middle, with the name across the cut.
    result = "x" * 690 + "https://shop.test/" + "y" * 1500 + " shop.test " + "z" * 690
    session = {"messages": [{"role": "assistant", "blocks": [{"type": "tool", "name": "fetch", "args": {"url": "https://shop.test/" + "a" * 700}, "result": result}]}]}
    for _ in range(2):
        goals.ask_other_model({"model": "judge", "host": "https://api.models.example/v1"}, "", "shop.test was opened", session, mask={"mode": "off", "words": "", "hosts": HOSTS})
    assert "shop.t" not in asked[0] and "https://sho" not in asked[0]
    assert PLACEHOLDER.search(asked[0]).group(1) != PLACEHOLDER.search(asked[1]).group(1)  # keyed anew: nobody makes a list of them


# The way back: only the hosts, and also when an answer is cut anywhere ------------------------------------------------------
def sse(*chunks, done=True):
    rows = [b"data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "model": "m",
                                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}).encode()
            for delta, finish in chunks]
    return b"\n\n".join(rows + ([b"data: [DONE]"] if done else [])) + b"\n\n"


def deltas(stream: bytes):
    rows = [json.loads(line[6:]) for line in stream.decode().split("\n") if line.startswith("data: {")]
    content = "".join(row["choices"][0]["delta"].get("content") or "" for row in rows)
    arguments = "".join(call["function"].get("arguments") or "" for row in rows
                        for call in row["choices"][0]["delta"].get("tool_calls") or [])
    return content, arguments


def test_a_streamed_answer_gets_the_hosts_back_even_when_a_placeholder_is_broken_between_events():
    found = {"3f9a12cd": "shop.test", "0badc0de": 'a"b.test'}
    stream = sse(({"role": "assistant", "content": "The host is [[SEC"}, None), ({"content": "RET_0badc"}, None),
                 ({"content": "0de]], the key [[SECRET:shop pass]] and a list: ["}, None), ({"content": "1, 2]."}, None),
                 ({"tool_calls": [{"index": 0, "id": "c", "function": {"name": "run_command", "arguments": '{"command": "curl [[SECRET_3f9'}}]}, None),
                 ({"tool_calls": [{"index": 0, "function": {"arguments": 'a12cd]] [[SECRET_0badc0de]]"}'}}]}, None), ({}, "tool_calls"))
    for size in (len(stream), 7, 1):  # whole, in small pieces, byte by byte
        unmasker, out = Unmasker(found, True), b""
        for start in range(0, len(stream), size):
            out += b"".join(unmasker.feed(stream[start:start + size]))
        out += b"".join(unmasker.end())
        content, arguments = deltas(out)
        assert content == 'The host is a"b.test, the key [[SECRET:shop pass]] and a list: [1, 2].'
        assert json.loads(arguments) == {"command": 'curl shop.test a"b.test'}  # as JSON inside the call's arguments
        assert out.rstrip().endswith(b"data: [DONE]")
    # A stream that ends in the middle of a placeholder gives what it had; an unknown name is left.
    unmasker = Unmasker(found, True)
    out = b"".join(unmasker.feed(sse(({"content": "see [[SECRET_ffffffff]] and [[SECR"}, None), done=False))) + b"".join(unmasker.end())
    assert deltas(out)[0] == "see [[SECRET_ffffffff]] and [[SECR"
    assert held("abc [") == 1 and held("x [[SECRET_0bad") == 13 and held("[[SECRET_0badc0de]]") == 0 and held("[[SEC!") == 0


def test_the_answer_has_the_hosts_back_and_the_secrets_stay_names():
    one = mask("cloud", secrets=[{"name": "shop_password", "value": "Tr0ub4dor&3xyz", "kind": "password"}])
    body = {"model": "m", "messages": [{"role": "user", "content": f"Log in at shop.test, password = \"Tr0ub4dor&3xyz\", key {KEY}"}]}
    sent, hosts = one.masked(httpx, httpx.Request("POST", CLOUD, json=body, headers={"authorization": "Bearer the-providers-own", "accept-encoding": "gzip"}))
    wire = json.loads(sent.content)["messages"][-1]["content"]
    assert all(value not in wire for value in ("shop.test", "Tr0ub4dor", KEY)) and "[[SECRET:shop_password]]" in wire
    assert list(hosts.values()) == ["shop.test"] and sent.headers["accept-encoding"] == "identity" and sent.headers["authorization"] == "Bearer the-providers-own"
    host, key = next(iter(hosts)), next(iter(one.known))
    said = f"curl https://[[SECRET_{host}]]/ -u me:[[SECRET:shop_password]] -H [[SECRET_{key}]]"
    answer = {"choices": [{"index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "content": said, "tool_calls": [
        {"id": "c", "type": "function", "function": {"name": "run_command", "arguments": json.dumps({"cmd_command": said})}}]}}]}
    message = one.response(httpx, httpx.Response(200, json=answer, request=sent), hosts, False).json()["choices"][0]["message"]
    real = f"curl https://shop.test/ -u me:[[SECRET:shop_password]] -H [[SECRET_{key}]]"
    assert message["content"] == real and json.loads(message["tool_calls"][0]["function"]["arguments"]) == {"cmd_command": real}


def test_a_secret_with_a_hosts_name_in_it_is_known_by_the_whole_of_it():
    one = mask(secrets=[{"name": "link", "value": "https://me:Zx9-Yw8@shop.test/a?t=Q1w2E3", "kind": "token"}])
    found = {}
    assert one.text("open https://me:Zx9-Yw8@shop.test/a?t=Q1w2E3 and shop.test", hosts=found) == f"open [[SECRET:link]] and [[SECRET_{next(iter(found))}]]"
    # A secret named after a host keeps its name: the model has to write it exactly so.
    named = mask(secrets=[{"name": "shop.test", "value": "Tr0ub4dor&3xyz", "kind": "password"}])
    assert named.text("the password is Tr0ub4dor&3xyz", hosts={}) == "the password is [[SECRET:shop.test]]"


def test_texts_sent_to_be_searched_name_no_host_either():
    request = httpx.Request("POST", "https://api.models.example/v1/embeddings", json={"model": "e", "input": ["shop.test is slow", "pay.test"]})
    sent, hosts = mask().masked(httpx, request)
    assert "shop.test" not in sent.content.decode() and "pay.test" not in sent.content.decode() and hosts == {}


def test_a_change_in_the_users_secrets_leaves_the_hosts_hidden(app):  # noqa: F811
    row = program(app, targets=["shop.test"])
    app.program_hub.save({**row, "hide_targets": True, "enabled": True})
    session, engine = started(app, app.shop)
    _other, second = started(app, app.other)
    app.secret_request("r", "secrets_save", {"name": "shop password", "value": "Tr0ub4dor&3xyz", "kind": "password", "id": session["id"]})
    end = time.time() + 20
    while time.time() < end and not any(row.get("type") == "mask" for row in engine.written):
        from PySide6.QtWidgets import QApplication
        QApplication.instance().processEvents()
        time.sleep(0.01)
    told = [row["mask"] for row in engine.written if row.get("type") == "mask"][-1]
    assert told["hosts"]["names"] == ["shop.test"] and [one["label"] for one in told["secrets"]] == ["shop password"]
    assert "hosts" not in [row["mask"] for row in second.written if row.get("type") == "mask"][-1]
