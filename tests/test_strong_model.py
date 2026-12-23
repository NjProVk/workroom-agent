"""Help of a stronger model (Settings -> Experimental), the parts without the app: when the agent counts as
stuck, the brief that leaves, the one way out, and the ceilings (sim_gui/services/strong_model.py, spending.py)."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import time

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


DENIED = ["Tool call denied: Plan mode allows reading and planning only. Approve the saved plan before making changes.",
          "The user declined this edit.\nThis is the user's decision, not an error.",
          "Tool call denied: Denied by rule: run_command(git push*). The user set this rule.", "The action was not carried out: later"]


def refused(number, text=None):
    return tool_result(text or DENIED[number % len(DENIED)], True, "edit_file" if number % 2 else "run_command", path=f"{number}.py", command=f"make {number}")


def test_what_the_user_does_not_allow_is_not_being_stuck():
    for text in (None, *DENIED):
        assert strong_model.sign(chat([refused(number, text) for number in range(12)])) is None
    stopped = [{**run(f"make {number}", ""), "state": "interrupted"} for number in range(6)]
    assert strong_model.sign(chat(stopped)) is None  # stopped by the user: the same
    # Between failures of the agent's own it neither counts nor breaks the row.
    failed = [tool_result("Error: no such file", True, path=f"{number}.py") for number in range(5)]
    assert strong_model.sign(chat([*failed[:2], refused(1), *failed[2:4], refused(2)])) is None
    assert strong_model.sign(chat([*failed[:2], refused(1), *failed[2:], refused(2)])) == {"sign": "errors", "count": 5}


def test_a_refusal_is_told_as_one_and_is_no_error_to_explain():
    text = brief(chat([bad(), refused(1)]), {"sign": "user"})["text"]
    assert "edit_file 1.py -> refused: The user declined this edit." in text
    assert "2 failed, 5 passed" in text[text.index("## The last failure"):]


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


def test_a_long_output_without_a_space_does_not_hold_the_brief_up(tmp_path):
    from sim_gui.services.outputs import Outputs
    began = time.process_time()
    for letters in ("字", "a", "A_", "a/", "+a"):
        kept = Outputs(tmp_path).capture({"name": "run_command", "content": out(letters * 300_000, 1)})
        block = {**bad(), "result": kept["content"], **{key: kept[key] for key in ("output", "result_chars", "heard")}}
        assert letters * 1000 in brief(chat([block]), outputs=tmp_path / "outputs")["text"]
    assert time.process_time() - began < 10  # one of them took half a minute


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


PASSWORD = "Winter-" + "Lantern-42"


def leaving(*blocks, sign=None, **more):
    """All that leaves for a chat with these calls and one last failure that says nothing."""
    session = chat([*blocks, run("node other.js", "boom", 1)], task=more.pop("task", "Fix it"), **{key: more.pop(key) for key in ("goal",) if key in more})
    session["project"] = str(more.pop("project", "."))
    return brief(session, sign or {"sign": "user"}, **more)["text"]


def test_a_secret_is_hidden_before_an_output_is_put_on_one_line_and_cut():
    text = leaving(run("node start.js", f"DB_HOST=x\nDB_PASSWORD={PASSWORD}\nPORT=5", 1))
    assert PASSWORD not in text and "DB_HOST=x" in text
    for before in range(100, 200):
        text = leaving(run("node start.js", "x" * before + f" {KEY} tail", 1))
        assert KEY[:8] not in text, before
        text = leaving(run("y" * (before + 90) + f" {KEY} tail", "no", 1))  # the command's own line is cut too
        assert KEY[:8] not in text, before


@pytest.mark.parametrize("command", [f"docker run -e DB_PASSWORD={PASSWORD} img", f"cd app && API_TOKEN='{PASSWORD}' pytest -q", f"ls\nexport DB_PASSWORD={PASSWORD}\nmake"])
def test_a_password_in_the_middle_of_a_command_stays_here(command):
    assert PASSWORD not in leaving(run(command, "no", 1))
    # Named as the reason, where the command is on one line.
    from sim_gui.services.check_commands import shown
    assert PASSWORD not in leaving(sign={"sign": "attempts", "check": command, "count": 2})
    assert PASSWORD not in leaving(sign={"sign": "check", "check": shown(command), "count": 3})


def test_what_was_cut_before_it_came_here_does_not_end_in_half_a_secret():
    for size in (3, 9, 18, 30):
        half = KEY[:size]
        cut = "z " * 20 + half
        assert not half_of(KEY, leaving(sign={"sign": "attempts", "check": ("w " * 80 + KEY)[:159 + size - 18] + "…", "count": 1}))
        assert not half_of(KEY, leaving(sign={"sign": "goal", "count": 3, "reason": ("r " * 400)[:600 - size] + half}))
        block = {**run("node start.js", "", 1), "result": cut, "result_chars": 90000, "state": "error"}
        assert not half_of(KEY, brief(chat([block]), {"sign": "user"})["text"])
        changed = {**edit("app.py", result="Edited\n```diff\n+a = 1\n+key = " + half), "result_chars": 90000}
        assert not half_of(KEY, leaving(changed))
        check = {"type": "check", "ok": False, "steps": [{"command": "make", "ok": False, "output": KEY[-size:] + " " + "o" * (5999 - size)}]}
        assert not half_of(KEY, brief(chat([edit(), check]), {"sign": "attempts", "check": "make", "count": 1})["text"])


def half_of(secret, text):
    return next((secret[at:at + 8] for at in range(len(secret) - 8) if secret[at:at + 8] in text), "") if len(secret) >= 8 else ""


def test_a_private_key_cut_off_on_either_side_stays_here():
    lines = [f"MIIEow{n:02d}" + "aB3d" * 14 for n in range(30)]
    begin, end = f"{DASHES}BEGIN RSA PRIVATE KEY{DASHES}", f"{DASHES}END RSA PRIVATE KEY{DASHES}"
    for output in ("\n".join(["key is", begin, *lines]), "\n".join([*lines, end, "after it"]), "\n".join(["+" + row for row in (begin, *lines)])):
        text = leaving({**run("node start.js", "", 1), "result": output, "state": "error"}, run("node start.js", output, 1))
        assert "MIIEow" not in text and "aB3daB3d" not in text
        text = brief(chat([run("node start.js", output, 1)]), {"sign": "user"})["text"]
        assert "MIIEow" not in text and ("after it" in text) == ("after it" in output)
        # A judge of a goal, or a command's line, may have it all on one line.
        if begin in output:
            text = leaving(sign={"sign": "goal", "count": 3, "reason": " ".join(("it says " + output).split())[:600]})
            assert "aB3daB3d" not in text and "it says" in text
    assert "how it begins" in leaving(task=f"The file has {begin} in it, that is how it begins")  # only spoken of


def test_a_long_question_is_hidden_before_it_is_cut():
    for before in (780, 2400, 3990):
        assert KEY[:8] not in leaving(sign={"sign": "asked", "question": "q " * (before // 2) + KEY})


def test_a_secret_known_from_one_place_is_hidden_in_every_other(tmp_path):
    (tmp_path / "app.py").write_text(f"one\nconnect('{PASSWORD}')\n", encoding="utf-8")
    text = leaving(run("node start.js", f"DB_PASSWORD={PASSWORD}\napp.py:2: refused {PASSWORD}", 1), said(f"I tried {PASSWORD} too"),
                   edit("app.py", result=f"```diff\n@@ -1,2 +1,2 @@\n+connect('{PASSWORD}')\n```"), project=tmp_path, task=f"Log in with {PASSWORD}")
    assert PASSWORD not in text and text.count("[[SECRET_") >= 4
    # A short value could be any word: it is hidden only where a rule knows it.
    assert "tok7en" in leaving(run("node start.js", "API_TOKEN=tok7en", 1), task="Say tok7en")
    # The user's own marks are never touched.
    assert "[[SECRET:db password-1]]" in leaving(run("a", "DB_PASSWORD=password-1", 1), task="Use [[SECRET:db password-1]]")


def test_the_advice_before_goes_out_as_it_came_in():
    """The agent got it with the real values; the stronger model wrote stand-ins."""
    session = chat([bad()])
    session["messages"].insert(-1, {"id": "adv", "role": "user", "automatic": True, "text": "x",
                                    "advice": {"text": f"Put {PASSWORD} there", "as_sent": "Put [[SECRET_12345678]] there"}})
    text = brief(session)["text"]
    assert PASSWORD not in text and "Put [[SECRET_12345678]] there" in text


PRIVATE = [".env", ".envrc", ".env.local", "prod.env", "conf/app.env", ".htpasswd", ".pgpass", "terraform.tfvars", "kubeconfig", "service-account.json", "id_rsa",
           "server.pem", "secrets.toml", ".git-credentials", "vault.yml", "conf/database.yml", "wp-config.php", "appsettings.json", "local_settings.py", ".kube/config",
           ".aws/config", ".docker/config.json", "infra/prod.tfstate", "firebase-adminsdk-x1.json", "deploy.p8"]
VALUES = f"DB_HOST=db.internal\nDB_PASSWORD={PASSWORD}\nPIN=4821\nADMIN=alice:Blue-9\npwd: ab12"


@pytest.mark.parametrize("name", PRIVATE)
def test_a_file_of_secrets_is_neither_quoted_nor_shown_as_a_change(tmp_path, name):
    (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / name).write_text(VALUES, encoding="utf-8")
    secrets = ("4821", "Blue-9", "ab12", PASSWORD, "db.internal")
    change = edit(name, result="Edited\n```diff\n@@ -1,4 +1,4 @@\n" + "\n".join("+" + row for row in VALUES.split("\n")) + "\n```")
    failed = edit(name, state="error", result=f"Error: no match. The nearest text is:\n{VALUES}")
    text = leaving(change, failed, run("python app.py", f'File "{name}", line 3, in x\nboom', 1), project=tmp_path)
    assert not [value for value in secrets if value in text] and f"From {name}" not in text
    assert f"{name}\n(changed)" in text and name in text  # that it was changed is told
    # A command that prints it: the values go, their names stay.
    shown = brief({**chat([run(f"cat {name} && false", VALUES, 1)]), "project": str(tmp_path)}, {"sign": "user"})["text"]
    assert "4821" not in shown and "Blue-9" not in shown and "PIN=[[SECRET_" in shown


def test_the_values_a_command_prints_of_a_private_file_go_whole_and_ordinary_words_stay(tmp_path):
    printed = "DATABASE_URL=postgres://bob:Blue-Harbor-9@db.internal/x\nAPP=frontend\nHOST=db7.internal.corp\nKEEP=[[SECRET:mail]]"
    session = {**chat([run("cat .env && false", printed, 1)], task="Open frontend/app.js, ask db7.internal.corp"), "project": str(tmp_path)}
    found = brief(session)
    text = found["text"]
    assert "bob" not in text and "db.internal" not in text and "APP=[[SECRET_" in text and "KEEP=[[SECRET:mail]]" in text
    assert "Open frontend/app.js" in text and "db7.internal.corp" not in text
    # The agent gets the whole value back, in one step.
    name = next(name for name, value in found["hidden"].items() if value.startswith("postgres://"))
    assert strong_model.shown_again(f"[[SECRET_{name}]]", found["hidden"]) == "postgres://bob:Blue-Harbor-9@db.internal/x"


@pytest.mark.parametrize("name", ["src/keys.py", "app/environment.ts", "docs/env.md", "src/vault.js", "token_counter.py", "config.py", "settings.json", "password_reset.py"])
def test_ordinary_files_are_quoted(tmp_path, name):
    (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / name).write_text("one\ntwo\nthree", encoding="utf-8")
    assert "2: two" in leaving(run("node other.js", f"{name}:2: boom", 1), run("node other.js", f"{name}:2: boom", 1), project=tmp_path) or \
        "2: two" in brief({**chat([run("x", f"{name}:2: boom", 1)]), "project": str(tmp_path)}, {"sign": "user"})["text"]


def test_the_users_own_secret_marks_stay_marks():
    session = chat([run("deploy", "PASSWORD=[[SECRET:db password]] refused\n\"token\": \"[[SECRET:a]]\"\nhttps://me:[[SECRET:a]]@host", 1)], task="Use [[SECRET:db password]]")
    text = brief(session)["text"]
    assert "PASSWORD=[[SECRET:db password]] refused" in text and "https://me:[[SECRET:a]]@host" in text and "Use [[SECRET:db password]]" in text
    assert "[[SECRET_" not in text.replace("[[SECRET_xxxxxxxx]]", "") and not any("\ue000" <= sign <= "\uf8ff" for sign in text)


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
    name = Path.home().name
    other = [repr(home + "\\a.py"), json.dumps({"path": home + "\\a.py"}), "/c/" + "/".join(Path.home().parts[1:]) + "/a.py", "/mnt/c/" + "/".join(Path.home().parts[1:]) + "/a.py"]
    session = chat([run("pytest", "\n".join(other), 1)])
    session["messages"][-2]["attachments"] = [{"path": home + "\\notes.txt"}]
    assert name not in brief(session)["text"] or Path.home().drive.upper() != "C:"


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
    (reply("", "stop"), False, "empty"),
    (reply("", "length"), False, "thinking"),
    (reply("<think>on and on", "length"), False, "thinking"),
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


def test_the_longest_answer_is_what_the_price_was_counted_for(monkeypatch):
    """Some settings of a model bring an own limit of the answer: the ceiling on the card is the one that is sent."""
    from sim_gui.services import external_models
    sent = []

    class Answer:
        status_code, text = 200, ""

        @staticmethod
        def json():
            return {"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}]}
    monkeypatch.setattr(external_models, "ask", lambda profile, key, body, timeout: sent.append(body) or Answer())
    for provider, model in (("anthropic", "claude-sonnet-4"), ("anthropic", "claude-opus-5-5"), ("openrouter", "maker/big"), ("openai", "big")):
        for reasoning in ("default", "off", "low", "high"):
            strong_model.Exit().send({"host": "https://x.example/v1", "model": model, "api_provider": provider, "reasoning": reasoning}, "k", "b")
            assert sent[-1]["max_tokens"] == strong_model.ANSWER_TOKENS == 16000
            # A budget of thoughts leaves room for the words; a model that has none thinks as deep as the user set.
            assert (sent[-1].get("thinking") or {}).get("budget_tokens", 0) <= 10000
            if (provider, reasoning) == ("anthropic", "high"):
                assert sent[-1]["reasoning_effort"] == ("high" if "5-5" in model else "medium")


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
