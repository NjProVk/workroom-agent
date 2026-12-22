"""Help of a stronger model (Settings -> Experimental), the parts without the app: when the agent counts as
stuck, the brief that leaves, the one way out, and the ceilings (sim_gui/services/strong_model.py, spending.py)."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest

from fake_server import Api
from sim_gui.services import strong_model
from sim_gui.services.spending import Spending
from test_turn_facts import PYTEST_BAD, edit, out, run, said

KEY, DASHES = "sk-" + "a1B2" * 8, "-" * 5  # made up, and in pieces: the commit check knows a key by its look


def tool_result(text="", failed=False, name="read_file", **args):
    return {"type": "tool", "name": name, "args": args or {"path": "a.py"}, "state": "error" if failed else "done", "result": text}


def bad(command="pytest", failed=2, passed=5):
    return run(command, f"=== {failed} failed, {passed} passed in 1.0s ===", 1)


def chat(*turns, task="Fix the parser", **more):
    """A chat with one task and these answers (lists of blocks)."""
    messages = [{"id": "u0", "role": "user", "text": "Earlier"}, {"id": "a", "role": "assistant", "blocks": [bad(), edit(), bad(), edit()], "complete": True},
                {"id": "u1", "role": "user", "text": task}]
    for index, blocks in enumerate(turns):
        if index:
            messages.append({"id": f"s{index}", "role": "user", "text": "go on", "automatic": True})
        messages.append({"id": f"a{index}", "role": "assistant", "blocks": list(blocks), "complete": True, "commands_followed": True})
    return {"id": "c", "project": ".", "messages": messages, **more}


# -- When it is stuck ------------------------------------------------------------------------------

@pytest.mark.parametrize("turns, stuck", [
    ([[edit(), bad(), edit(), bad(), edit(), bad()]], True),
    ([[edit(), bad(), edit(), bad()]], False),                                           # twice only
    ([[edit(), bad(), bad(), bad()]], False),                                            # nothing was tried between
    ([[edit(), bad(), edit(), bad(), edit(), run(), edit(), bad()]], False),             # it passed meanwhile
    ([[edit(), bad(), edit(), bad(), edit(), bad(), edit(), run()]], False),             # and passes now
    ([[edit(), bad(failed=9), edit(), bad(failed=5), edit(), bad(failed=2)]], False),    # each time fewer fail: it goes on
    ([[edit(), bad(failed=2), edit(), bad(failed=2), edit(), bad(failed=3)]], True),
    ([[edit(), bad("pytest a"), edit(), bad("pytest b"), edit(), bad("pytest c")]], False),  # not one check
    ([[edit(), bad(), edit(), bad()], [edit(), bad()]], True),                           # over two turns of one task
])
def test_the_same_check_failing_again_and_again(turns, stuck):
    found = strong_model.sign(chat(*turns))
    assert (found is not None) == stuck
    if stuck:
        assert (found["sign"], found["check"], found["count"]) == ("check", "pytest", 3)


@pytest.mark.parametrize("states, stuck", [("eeeee", True), ("eeee", False), ("eeeeoe", False), ("oeeeee", True), ("eeeeeo", False)])
def test_five_calls_in_a_row_that_failed(states, stuck):
    found = strong_model.sign(chat([tool_result("Error: no", state == "e", path=f"{index}.py") for index, state in enumerate(states)]))
    assert (found is not None) == stuck
    if stuck:
        assert (found["sign"], found["count"]) == ("errors", 5)


def test_commands_that_end_badly_count_as_failed_calls():
    commands = ["python a.py", "node b.js", "python a.py -v", "make c", "python d.py"]
    assert strong_model.sign(chat([run(command, "boom", 2) for command in commands]))["sign"] == "errors"
    # A search that finds nothing ends with 1 too: that is an answer, not a failure.
    assert strong_model.sign(chat([run(f"grep -rn word{index} src", "", 1) for index in range(5)])) is None


def test_what_was_answered_already_does_not_count_again():
    session = chat([edit(), bad(), edit(), bad(), edit(), bad()], [edit(), bad(), edit(), bad()])
    assert strong_model.sign(session)["count"] == 5
    mark = {"message": "a0", "block": 6}
    assert strong_model.sign(session, mark) is None
    session["messages"][-1]["blocks"] += [edit(), bad()]
    assert strong_model.sign(session, mark)["count"] == 3
    assert strong_model.sign(session, {"message": "gone", "block": 3})["count"] == 6  # that answer was deleted


def test_words_of_the_answer_are_no_sign():
    assert strong_model.sign(chat([edit(), said("I cannot figure this out. I am stuck, please help.")])) is None


@pytest.mark.parametrize("blocks, moved", [([edit()], True), ([run()], True), ([bad()], False), ([tool_result("x")], False), ([], False)])
def test_whether_a_goals_turn_got_anywhere(blocks, moved):
    session = chat(blocks)
    assert strong_model.moved(session, session["messages"][-1]) is moved


# -- The brief -------------------------------------------------------------------------------------

def brief(session, sign=None, **more):
    return strong_model.brief(session, sign or {"sign": "check", "check": "pytest", "count": 3}, **more)


def test_the_brief_tells_the_task_what_was_tried_and_the_error(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "parser.py").write_text("\n".join(f"line {n}" for n in range(1, 200)), encoding="utf-8")
    failure = run("pytest", 'File "src/parser.py", line 100, in parse\nsrc/parser.py:100: ValueError: empty\n=== 1 failed, 2 passed in 1s ===', 1)
    fixed = edit("src/parser.py", result="Edited: src/parser.py\n```diff\n-old line\n+new line\n```")
    session = chat([fixed, failure, edit("src/parser.py", state="error", result="Error: no match"), failure, said("Still empty.")], task="Parse empty rows")
    session.update(project=str(tmp_path), goal={"condition": "all tests pass"})
    text = brief(session)["text"]
    for part in ("Parse empty rows", "all tests pass", "pytest", "failed 3 times", "+new line", "ValueError: empty", "Still empty.", "100: line 100", "1 failed, 2 passed"):
        assert part in text, part
    assert "Earlier" not in text and "line 10\n" not in text  # another task; far from the error
    asked = brief(session, {"sign": "user", "question": "Is the regex wrong?"})["text"]
    assert "Is the regex wrong?" in asked


def test_the_brief_stays_within_its_size_in_any_script(tmp_path):
    for letter in ("word ", "слово ", "文字列"):
        (tmp_path / "big.py").write_text(letter * 20000, encoding="utf-8")
        long = run("pytest", "big.py:1: " + letter * 30000, 1)
        session = chat([edit("big.py", result="```diff\n+" + letter * 5000 + "\n```"), long] * 30, task=letter * 30000)
        session["project"] = str(tmp_path)
        found = brief(session)
        assert found["tokens"] <= strong_model.BRIEF_TOKENS and strong_model.tokens(found["text"]) == found["tokens"]
        assert "pytest" in found["text"] and found["tokens"] > 3000


def test_no_secret_is_in_the_brief_even_with_hiding_switched_off(tmp_path):
    (tmp_path / "conf.py").write_text(f"first\nAPI_TOKEN = '{KEY}'\nlast\n{DASHES}BEGIN PRIVATE KEY{DASHES}\n" + "abc\n" * 40 + f"{DASHES}END PRIVATE KEY{DASHES}\nafter = 1\n", encoding="utf-8")
    (tmp_path / ".env").write_text("PIN=short1", encoding="utf-8")
    failure = run("pytest", f"conf.py:46: bad token {KEY}\n.env:1: wrong\npassword=\"hunter2-long\"\nword Klondike", 1)
    session = chat([edit("conf.py", result=f"```diff\n+token = '{KEY}'\n```"), failure, said(f"I used {KEY}")], task=f"Use the key {KEY}")
    session["project"] = str(tmp_path)
    found = brief(session, words="Klondike", known=["app-held-key-1"], salt=b"x")
    text = found["text"]
    for secret in (KEY, KEY[:16], "hunter2-long", "Klondike", "PIN=short1", "abc\nabc"):
        assert secret not in text, secret
    assert "[[SECRET_" in text and KEY in found["hidden"].values()
    assert "46: after = 1" in text  # the lines keep their numbers
    # The advice speaks of a secret by its stand-in: the agent gets the real one.
    name = next(name for name, value in found["hidden"].items() if value == KEY)
    assert strong_model.shown_again(f"Put [[SECRET_{name}]] there", found["hidden"]) == f"Put {KEY} there"


def test_the_users_own_secret_marks_stay_marks():
    session = chat([run("deploy", "PASSWORD=[[SECRET:db password]] refused\n\"token\": \"[[SECRET:a]]\"\nhttps://me:[[SECRET:a]]@host", 1)], task="Use [[SECRET:db password]]")
    text = brief(session)["text"]
    assert "PASSWORD=[[SECRET:db password]] refused" in text and "https://me:[[SECRET:a]]@host" in text and "Use [[SECRET:db password]]" in text
    assert "[[SECRET_" not in text and not any("\ue000" <= sign <= "\uf8ff" for sign in text)


def test_the_place_of_the_last_change_is_in_the_brief_when_the_error_does_not_name_it(tmp_path):
    (tmp_path / "add.py").write_text("\n".join(f"row {n}" for n in range(1, 200)), encoding="utf-8")
    change = edit("add.py", result="Edited\n```diff\n--- a/add.py\n+++ b/add.py\n@@ -98,3 +99,4 @@\n row 99\n+row 100\n```")
    session = chat([change, run("pytest", "assert 5 == 3", 1)])
    session["project"] = str(tmp_path)
    text = brief(session)["text"]
    assert "100: row 100" in text and "150: row 150" not in text


def test_the_users_own_folder_is_not_named():
    home = str(Path.home())
    session = chat([run("pytest", f"{home}\\work\\a.py: no\n{home.replace(chr(92), '/')}/work/b.py: no", 1)], task=f"Look into {home}")
    text = brief(session)["text"]
    assert home not in text and home.replace("\\", "/") not in text and "~/work/b.py" in text and "Look into ~" in text


def test_files_outside_the_project_do_not_leave(tmp_path):
    inside = tmp_path / "in"
    inside.mkdir()
    (tmp_path / "outside.py").write_text("private = 1", encoding="utf-8")
    session = chat([run("pytest", f"../outside.py:1: E\n{tmp_path / 'outside.py'}:1: E", 1)])
    session["project"] = str(inside)
    assert "private = 1" not in brief(session)["text"]


def test_the_end_of_a_long_output_is_in_the_brief(tmp_path):
    from sim_gui.services.outputs import Outputs
    kept = Outputs(tmp_path).capture({"name": "run_command", "content": out("collected\n" + "x = 1\n" * 5000 + "E   the real reason\n1 failed in 2s", 1)})
    block = {**bad(), "result": kept["content"], **{key: kept[key] for key in ("output", "result_chars", "heard")}}
    assert "the real reason" not in block["result"]
    assert "the real reason" in brief(chat([block]), outputs=tmp_path / "outputs")["text"]


# -- The one way out -------------------------------------------------------------------------------

def reply(text="Look at line 3.", finish="stop", usage=None, status=200, **more):
    body = {"model": "big-1", "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
            "usage": usage or {"prompt_tokens": 1000, "completion_tokens": 200}}
    raw = json.dumps(body).encode()
    return {"status": status, "headers": {"Content-Type": "application/json", "Content-Length": str(len(raw))}, "body": [(raw, 0)], **more}


@pytest.fixture
def server():
    made = []

    def make(script):
        made.append(Api(script))
        return made[-1], {"id": "big", "name": "Big", "host": made[-1].url, "model": "big-1", "api_provider": "openai", "reasoning": "default"}
    yield make
    for api in made:
        api.close()


def test_what_is_sent_is_what_was_shown(server):
    api, profile = server(lambda request, number: reply(usage={"prompt_tokens": 1000, "completion_tokens": 200, "cost": 0.012}))
    got = strong_model.Exit().send(profile, "secret-key", "The brief")
    assert api.requests[0]["messages"] == [{"role": "user", "content": "The brief"}] and "tools" not in api.requests[0]
    assert api.headers[0]["Authorization"] == "Bearer secret-key"
    assert (got["text"], got["read"], got["written"], got["cost"], got["cut"]) == ("Look at line 3.", 1000, 200, 0.012, False)


@pytest.mark.parametrize("plan, cut, error", [
    (reply("Half of it", "length"), True, ""),
    (reply("", "length"), False, "empty"),
    (reply("no", status=402), False, "HTTP 402"),
    ({**reply("x" * 5000), "body": [(b'{"choices": [', 0)], "reset": True}, False, ""),
    ({"headers": {"Content-Type": "text/html"}, "body": [(b"<html>", 0)]}, False, "JSON"),
])
def test_an_answer_that_breaks_off(server, plan, cut, error):
    _, profile = server(lambda request, number: plan)
    if cut:
        assert strong_model.Exit().send(profile, "", "b")["cut"] is True
        return
    with pytest.raises(strong_model.NoAdvice, match=error) as failed:
        strong_model.Exit().send(profile, "", "b")
    # Refused before anything was written costs nothing; what broke off later may have been paid for.
    assert failed.value.sent is (error != "HTTP 402")


def test_locks_stand_in_the_one_way_out(server):
    api, profile = server(lambda request, number: reply())

    class Locks:
        def closed(self, session, profile):
            return "home" if session.get("home") else ""

        def clean(self, session, profile, text):
            return text.replace("closed content", "[[LOCKED: plan.md]]")
    way = strong_model.Exit()
    assert way.closed({}, profile) == "" and way.clean({}, profile, "closed content") == "closed content"
    way.locks = Locks()
    assert way.closed({"home": True}, profile) == "home" and way.closed({}, profile) == ""
    assert way.clean({}, profile, "a closed content") == "a [[LOCKED: plan.md]]"


# -- The price and the ceilings --------------------------------------------------------------------

def test_whose_model_and_what_it_costs():
    own = {"host": "http://192.168.1.5:8080", "model": "qwen4"}
    cloud = {"host": "https://openrouter.ai/api/v1", "model": "maker/big"}
    assert strong_model.own(own) and not strong_model.own(cloud)
    assert not strong_model.own({"host": "http://localhost:11434", "model": "gpt-oss:120b-cloud"})  # sent on by the server
    price = {"ok": True, "prompt": 3.0, "completion": 15.0}
    assert strong_model.cost(price, 10000, 2000) == pytest.approx(0.06)
    assert strong_model.cost({"ok": False}, 10000, 2000) is None and strong_model.cost(None, 1, 1) is None
    assert strong_model.cost({"ok": True, "prompt": None, "completion": 15.0}, 1, 1) is None


def test_the_ceilings(tmp_path):
    book = Spending(tmp_path)
    now = datetime(2026, 12, 22, 12).astimezone()
    limits = {"chat": 0.5, "day": 1.0, "month": 2.0, "calls": 2}
    assert book.over(limits, "c1", 0.1, now) == ""
    book.add("help", "c1", "Big", 0.45, 1000, 200, now)
    assert book.over(limits, "c1", 0.1, now) == "chat" and book.over(limits, "c2", 0.1, now) == ""
    assert book.over(limits, "c1", 0.05, now) == ""  # up to it, not over it
    book.add("call_model", "c2", "Big", 0.5, 1, 1, now)
    assert book.over(limits, "c3", 0.1, now) == "day" and book.over(limits, "c3", 0.1, now + timedelta(days=1)) == ""
    book.add("help", "c4", "Big", 1.0, 1, 1, now - timedelta(days=5))
    assert book.over(limits, "c5", 0.1, now + timedelta(days=1)) == "month"
    assert book.over(limits, "c5", 0.1, datetime(2027, 1, 1, 1).astimezone()) == ""
    assert book.over({**limits, "month": 0}, "c5", 0.1, now + timedelta(days=1)) == ""  # 0: no ceiling
    # A model whose price is not known: so many times a day.
    assert book.over(limits, "c9", None, now + timedelta(days=1)) == ""
    book.add("help", "c9", "Odd", None, 1, 1, now + timedelta(days=1))
    book.add("help", "c8", "Odd", None, 1, 1, now + timedelta(days=1))
    assert book.over(limits, "c9", None, now + timedelta(days=1)) == "calls"
    assert book.spent("c1", now) == {"chat": 0.45, "day": pytest.approx(0.95), "month": pytest.approx(1.95), "calls": 0}


def test_the_book_is_kept_and_a_broken_one_does_not_stop_the_app(tmp_path):
    Spending(tmp_path).add("help", "c1", "Big", 0.2, 1, 1)
    assert Spending(tmp_path).spent("c1")["chat"] == 0.2
    next(tmp_path.glob("*.jsonl")).open("a", encoding="utf-8").write("{broken\n")
    assert Spending(tmp_path).spent("c1")["month"] == 0.2


def test_one_run_of_a_called_model_is_one_call(tmp_path):
    book = Spending(tmp_path)
    for _ in range(5):
        book.add("call_model", "c1", "Odd", None, 10, 5, run="r1")
    assert book.spent("c1")["calls"] == 1
