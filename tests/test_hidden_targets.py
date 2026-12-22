"""A program's targets kept from a model on somebody else's server (the switch of a program, Settings -> Bug bounty): the
model sees placeholders, the tools get the real addresses, and a model on this computer or its network sees everything."""
from __future__ import annotations

import json
import time

import httpx
import pytest

from sim_gui.engine.secret_mask import HEAD, NOTE, PLACEHOLDER, PLACES, Mask, Unmasker
from sim_gui.services import goals
from sim_gui.services.program_scope import Verdict
from test_program_hub import app, program, say, started  # noqa: F401 (fixture)

CLOUD, HERE = "https://api.models.example/v1/chat/completions", "http://192.168.1.20:8080/v1/chat/completions"
KEY = "sk-" + "live-" + "9f8e7d6c5b4a3928" + "1706f5e4d3c2b1a0"
HOSTS = {"names": ["shop.test", "pay.test", "xn--80aairftm.xn--p1ai", "магазин.рф"], "nets": ["203.0.113.0/28", "2001:db8:5::/48"]}


def mask(mode="off", hosts=HOSTS):
    one = Mask()
    one.configure(mode, "", (), b"salt", hosts)
    return one


def hidden(text, **more):
    found = {}
    return mask(**more).text(text, found), found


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
    assert one.applies(CLOUD) and not one.applies(HERE)
    body = {"model": "m", "messages": [{"role": "system", "content": "You are an agent."}, {"role": "user", "content": f"Look at shop.test with {KEY}"}]}
    request, found = one.request(httpx, httpx.Request("POST", CLOUD, json=body))
    sent = json.loads(request.content)
    assert "shop.test" not in sent["messages"][1]["content"] and KEY in sent["messages"][1]["content"]  # hiding keys is a switch of its own
    assert sent["messages"][0]["content"] == "You are an agent." + PLACES and "hosts under test" in PLACES
    assert one.request(httpx, httpx.Request("POST", HERE, json=body))[1] is None
    # Keys are kept from every model by the user's own setting: the targets still only from a cloud one.
    both = mask("all")
    near, far = (json.loads(both.request(httpx, httpx.Request("POST", url, json=body))[0].content)["messages"] for url in (HERE, CLOUD))
    assert "shop.test" in near[1]["content"] and KEY not in near[1]["content"] and near[0]["content"].endswith(NOTE)
    assert "shop.test" not in far[1]["content"] and KEY not in far[1]["content"] and far[0]["content"].endswith(NOTE + PLACES)


def test_what_a_tool_was_called_with_and_what_it_said_are_hidden():
    body = {"model": "m", "messages": [{"role": "assistant", "content": None, "tool_calls": [{"id": "t", "type": "function", "function": {"name": "fetch", "arguments": json.dumps({"url": "https://shop.test/a", "name": "pay.test"})}}]},
                                       {"role": "tool", "tool_call_id": "t", "name": "fetch", "content": "shop.test says hello"}]}
    masked, found = mask().body(body)
    wire = json.dumps(masked)
    assert "shop.test" not in wire and "pay.test" not in wire and masked["messages"][1]["tool_calls"][0]["function"]["name"] == "fetch" and len(found) == 2


def test_the_targets_are_no_secrets_of_the_count():
    one = mask("cloud")
    one.body({"messages": [{"role": "user", "content": f"shop.test {KEY}"}]})
    assert one.take() == 1


def test_a_long_text_and_a_long_list_are_read_quickly():
    one = mask(hosts={"names": [f"host{n}.shop{n % 50}.test" for n in range(5000)], "nets": [f"10.{n // 250}.{n % 250}.0/24" for n in range(2000)]})
    text = ("GET https://api.host77.shop27.test/a 10.1.7.9 " * 4000) + "a" * 300_000 + ("deadbeef." * 20_000) + ("1:" * 50_000)
    began = time.time()
    told = one.text(text, {})
    assert time.time() - began < 6 and "host77.shop27.test" not in told and "10.1.7.9" not in told


# From the program to the model -------------------------------------------------------------------------------------------
def last(engine):
    return [row for row in engine.written if row.get("type") == "send"][-1]["mask"]


def test_the_chats_of_a_program_get_what_to_hide_with_each_message(app):  # noqa: F811
    session, engine = started(app, app.shop)
    assert set(last(engine)) == {"mode", "words"}  # a chat without a program is told what it always was
    row = program(app, targets=["*.shop.test", "https://pay.test:8443/app/*", "203.0.113.0/28", "магазин.рф"], exclusions=["api-*.partner.test", "status.shop.test"])
    engine = say(app, session)
    assert not last(engine).get("hosts")
    app.program_hub.save({**row, "hide_targets": True, "enabled": True})
    engine = say(app, session)
    hosts = last(engine)["hosts"]
    assert set(hosts["names"]) == {"shop.test", "pay.test", "магазин.рф", "xn--80aairftm.xn--p1ai", "partner.test", "status.shop.test"} and hosts["nets"] == ["203.0.113.0/28"]
    _other, second = started(app, app.other)
    assert set(last(second)) == {"mode", "words"}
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
        one.text(text, {})
    assert time.time() - began < 8
    # And finds what it found.
    found = {}
    one.text('config = {"client_secret": "aB3dE5gH7jK9mN1p"}\nmy-api-key: \'Zx9-Yw8-Vu7-Ts6\'\nexport DB_PASSWORD="Tr0ub4dor&3xyz"', found)
    assert sorted(found.values()) == ["Tr0ub4dor&3xyz", "Zx9-Yw8-Vu7-Ts6", "aB3dE5gH7jK9mN1p"]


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
