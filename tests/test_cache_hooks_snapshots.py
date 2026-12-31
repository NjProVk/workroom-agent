"""The cache on each answer and why it was lost, the turn's timeline, the notebook kept out of the
system prompt, hook scripts, copies before console commands, hunk-by-hunk review, answer variants,
settings profiles and the chat beside the open one."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest

from sim_gui.engine import model_gate
from sim_gui.engine.hunk_review import answer_of, hunks_of, merged
from sim_gui.services import turns
from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import FakeProcess, bridge_with_chat
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


# -- The cache -------------------------------------------------------------------------------------
def test_the_servers_cache_figures_are_read():
    llama = model_gate.usage_of({"timings": {"prompt_n": 300, "cache_n": 41000, "predicted_n": 20}})
    assert llama == {"prompt": 41300, "completion": 20, "cached": 41000, "fresh": 300}
    openai = model_gate.usage_of({"usage": {"prompt_tokens": 1500, "completion_tokens": 9, "prompt_tokens_details": {"cached_tokens": 1200}}})
    assert openai["cached"] == 1200 and openai["fresh"] == 300
    plain = model_gate.usage_of({"usage": {"prompt_tokens": 1500, "completion_tokens": 9}})
    assert plain["cached"] is None and plain["fresh"] is None


def test_what_made_the_server_read_anew_is_named():
    model_gate.CACHE_SEEN.clear()
    system = {"role": "system", "content": "You are an agent."}
    body = {"model": "m", "tools": [{"name": "read_file"}], "messages": [system, {"role": "user", "content": "hi"}]}
    assert model_gate.cache_cause(body) == "first"
    later = {**body, "messages": [*body["messages"], {"role": "assistant", "content": "hello"}, {"role": "user", "content": "go"}]}
    assert model_gate.cache_cause(later) == ""  # only new messages at the end
    edited = {**later, "messages": [system, {"role": "user", "content": "HI"}, *later["messages"][2:]]}
    assert model_gate.cache_cause(edited) == "history"
    assert model_gate.cache_cause({**edited, "tools": []}) == "tools"
    assert model_gate.cache_cause({**edited, "tools": [], "model": "other"}) == "model"
    assert model_gate.cache_cause({**edited, "tools": [], "model": "other",
                                   "messages": [{"role": "system", "content": "New rules."}, *edited["messages"][1:]]}) == "system"


def test_a_turn_shortened_as_it_ended_is_named_and_a_lost_cache_comes_first():
    model_gate.CACHE_SEEN.clear()
    system, ask = {"role": "system", "content": "You are an agent."}, {"role": "user", "content": "Read notes.txt"}
    call = {"role": "assistant", "content": "<think>Where is it?</think>\n", "reasoning_content": "Where is it?",
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]}
    result = {"role": "tool", "tool_call_id": "c1", "content": "MARKER"}
    body = {"model": "m", "tools": [{"name": "read_file"}], "messages": [system, ask]}
    model_gate.cache_cause(body)
    assert model_gate.cache_cause({**body, "messages": [system, ask, call, result]}) == ""  # the turn's next step
    # The next turn: only the answer stands for the last one, its tool call and result are gone.
    answer, again = {"role": "assistant", "content": "It says MARKER."}, {"role": "user", "content": "Is that all?"}
    facts = model_gate.cache_facts({**body, "messages": [system, ask, answer, again]})
    assert facts["cause"] == "turn" and facts["kept"] > 0
    # The turn kept whole: only its reasoning is gone.
    model_gate.cache_cause({**body, "messages": [system, ask, call, result]})
    plain = {"role": "assistant", "content": None, "tool_calls": call["tool_calls"]}
    assert model_gate.cache_cause({**body, "messages": [system, ask, plain, result, answer, again]}) == "reasoning"
    # An earlier message edited is still that.
    model_gate.cache_cause({**body, "messages": [system, ask, call, result]})
    assert model_gate.cache_cause({**body, "messages": [system, {"role": "user", "content": "Read it"}, answer, again]}) == "history"
    # The server kept less than half of what was still the same: it lost the cache, whatever else changed.
    assert model_gate.settled_cause("turn", 4000, 3900) == "turn"
    assert model_gate.settled_cause("turn", 4000, 0) == "" and model_gate.settled_cause("history", 4000, 120) == ""
    assert model_gate.settled_cause("system", 0, 0) == "system" and model_gate.settled_cause("turn", 4000, None) == "turn"


@ENGINE
def test_each_answer_says_how_much_came_from_the_cache_and_the_turn_has_a_timeline(tmp_path, api):  # noqa: F811
    api.usage = {"prompt_tokens": 1500, "completion_tokens": 20, "prompt_tokens_details": {"cached_tokens": 1200}}
    api.tool_override = ("write_file", {"path": "result.txt", "content": "done\n"})
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="A note of the app's.\n\nWrite the file", title="Write the file", asked=time.time() - 20, planning=False)
        client.until("turn_finished", timeout=60)
        usage = next(event["payload"] for event in reversed(client.seen) if event["type"] == "turn_usage")
        cache = usage["cache"]
        assert cache["cached"] == 1200 and cache["cached_all"] == 2400 and cache["fresh_first"] == 300 and cache["calls"] == 2
        # The second call kept the first one's prompt: 1520 held, 1200 used again.
        assert cache["rows"][0]["cause"] == "first" and cache["rows"][1]["cause"] == "" and cache["rows"][1]["lost"] == 320
        turn = next(event["payload"] for event in reversed(client.seen) if event["type"] == "turn_timeline")
        assert turn["ended"] and turn["title"] == "Write the file" and turn["started"] - turn["asked"] >= 20
        kinds = {(span["lane"], span["kind"]) for span in turn["spans"]}
        assert ("model", "prompt") in kinds and ("model", "write") in kinds and ("tools", "tool") in kinds
        prompt = next(span for span in turn["spans"] if span["kind"] == "prompt")
        assert prompt["cached"] == 1200 and prompt["fresh"] == 300 and prompt["end"] >= prompt["start"]
        tool = next(span for span in turn["spans"] if span["kind"] == "tool")
        assert tool["label"] == "write_file" and tool["end"] >= tool["start"]
    finally:
        client.close()


@ENGINE
def test_the_bridge_keeps_the_timeline_apart_from_the_streamed_updates(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    bridge.processes[sid] = FakeProcess()
    try:
        for number in range(25):
            bridge.receive(sid, {"type": "turn_timeline", "payload": {"id": f"t{number}", "started": number, "ended": number + 1, "spans": []}})
        assert len(session["timeline"]) == 20 and session["timeline"][0]["id"] == "t5"
        bridge.receive(sid, {"type": "turn_timeline", "payload": {"id": "t24", "started": 24, "ended": 30, "spans": []}})
        assert len(session["timeline"]) == 20 and session["timeline"][-1]["ended"] == 30
        bridge.receive(sid, {"type": "turn_usage", "payload": {"read": 5, "written": 1, "calls": 1, "exact": True,
                                                               "cache": {"cached": 4, "fresh": 1}}})
    finally:
        bridge.close()


# -- The notebook's titles ----------------------------------------------------------------------
@ENGINE
def test_the_notebooks_titles_come_with_the_message_not_in_the_system_prompt(tmp_path, api):  # noqa: F811
    from sim_gui.services.notebook import Notebook
    Notebook(tmp_path).save("Build server", "It listens on port 8080.")
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", runtime=tmp_path / "runtime" / "chat",
                    extra_options={"global_notebook": True})
    try:
        client.send(type="send", text="Hello", planning=False)
        client.until("turn_finished")
        first = api.requests[-1]["messages"]
        said = lambda messages: str([row for row in messages if row["role"] == "user"][-1]["content"])  # noqa: E731
        system = str(first[0]["content"])
        assert "Build server" not in system and "come with the user's messages" in system
        assert "<notebook_index>" in said(first) and "Build server" in said(first)
        client.send(type="send", text="Again", planning=False)
        client.until("turn_finished")
        again = api.requests[-1]["messages"]
        assert str(again[0]["content"]) == system  # the start of the prompt did not change
        assert "Again" in said(again) and "<notebook_index>" not in said(again)  # the titles did not change either
    finally:
        client.close()


# -- Hunk by hunk -----------------------------------------------------------------------------------
def test_a_change_is_split_into_hunks_and_merged_as_chosen():
    old = "".join(f"line {n}\n" for n in range(1, 21))
    new = old.replace("line 2\n", "line two\n").replace("line 18\n", "line eighteen\n")
    a, b, hunks = hunks_of(old, new)
    assert len(hunks) == 2 and hunks[0]["added"] == 1 and "-line 2" in hunks[0]["lines"] and "+line two" in hunks[0]["lines"]
    assert merged(a, b, hunks, {0}) == old.replace("line 2\n", "line two\n")
    assert merged(a, b, hunks, {0, 1}) == new and merged(a, b, hunks, set()) == old
    assert answer_of('{"accept": [1, 7], "note": " keep 2 "}', 2) == ({1}, "keep 2")
    assert answer_of("y", 2) == ({0, 1}, "") and answer_of("n", 2) == (set(), "")


@ENGINE
def test_the_user_writes_only_the_hunks_they_accept(tmp_path, api):  # noqa: F811
    project = tmp_path / "project"
    project.mkdir()
    old = "".join(f"line {n}\n" for n in range(1, 21))
    (project / "notes.txt").write_text(old, encoding="utf-8")
    new = old.replace("line 2\n", "line two\n").replace("line 18\n", "line eighteen\n")
    api.tool_override = ("write_file", {"path": "notes.txt", "content": new})
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"hunk_review": True})
    try:
        client.send(type="send", text="Rewrite the notes", planning=False)
        question = client.until("question", timeout=60)["payload"]
        assert question["kind"] == "hunks" and len(question["hunks"]["items"]) == 2  # shown even with full access
        client.send(type="answer", id=question["id"], value=json.dumps({"accept": [0], "note": "keep line 18"}))
        client.until("turn_finished", timeout=60)
        assert (project / "notes.txt").read_text(encoding="utf-8") == old.replace("line 2\n", "line two\n")
        told = json.dumps(api.requests[-1]["messages"], ensure_ascii=False)
        assert "applied only part of your change" in told and "keep line 18" in told
    finally:
        client.close()


# -- Hooks ----------------------------------------------------------------------------------------
HOOK = """
import json, sys
call = json.load(sys.stdin)
if call["event"] == "pre_tool_use" and "secret" in call["args"].get("path", ""):
    print("secret files stay as they are", file=sys.stderr)
    sys.exit(2)
if call["event"] == "pre_tool_use":
    args = dict(call["args"])
    args["content"] = args.get("content", "") + "# checked\\n"
    print(json.dumps({"decision": "allow", "updated_input": args}))
if call["event"] == "post_tool_use":
    print("lint: line 1 too long", file=sys.stderr)
    sys.exit(2)
"""


@ENGINE
@pytest.mark.parametrize("path", ["result.txt", "secret.txt"])
def test_hooks_check_change_and_answer_tool_calls(tmp_path, api, path):  # noqa: F811
    script = tmp_path / "hook.py"
    script.write_text(HOOK, encoding="utf-8")
    command = f'"{sys.executable}" "{script}"'
    hooks = [{"id": "check-1", "event": "pre_tool_use", "match": "write_file", "command": command, "timeout": 30, "enabled": True},
             {"id": "lint-1", "event": "post_tool_use", "match": "write_file", "command": command, "timeout": 30, "enabled": True},
             {"id": "off-1", "event": "pre_tool_use", "match": ".*", "command": "exit 2", "timeout": 5, "enabled": False}]
    api.tool_override = ("write_file", {"path": path, "content": "hello\n"})
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"hooks_enabled": True, "hooks": hooks})
    try:
        client.send(type="send", text="Write it", planning=False)
        client.until("turn_finished", timeout=90)
        result = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "write_file")
        if path == "secret.txt":
            assert "secret files stay as they are" in result and not (client.project / path).exists()
        else:
            assert (client.project / path).read_text(encoding="utf-8") == "hello\n# checked\n"
            told = json.dumps(api.requests[-1]["messages"], ensure_ascii=False)
            assert "lint: line 1 too long" in told
            assert any(event["type"] == "notice" and isinstance(event["payload"], dict) and event["payload"].get("key") == "hookFeedback"
                       for event in client.seen)
    finally:
        client.close()


# -- Copies before console commands ---------------------------------------------------------------
@pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")
def test_what_a_command_changes_is_copied_and_put_back(tmp_path):
    from sim_gui.engine.command_snapshots import CommandSnapshots
    project, runtime = tmp_path / "project", tmp_path / "runtime"
    project.mkdir()
    (project / "a.txt").write_bytes(b"alpha\r\n")
    (project / "gone.txt").write_text("bye", encoding="utf-8")
    (project / "node_modules").mkdir()
    (project / "node_modules" / "big.js").write_text("x", encoding="utf-8")
    copies = CommandSnapshots(project, runtime)
    call = {"name": "run_command", "args": {"cmd_command": "format"}}
    copies.pre_tool_use(call)
    (project / "a.txt").write_bytes(b"ALPHA\r\n")
    (project / "gone.txt").unlink()
    (project / "new.txt").write_text("made", encoding="utf-8")
    (project / "node_modules" / "big.js").write_text("y", encoding="utf-8")  # not followed
    copies.post_tool_use(call, anchor="mark")
    writes = copies.take()
    assert sorted(Path(row["path"]).name for row in writes) == ["a.txt", "gone.txt", "new.txt"]
    assert all(row["anchor"] == "mark" for row in writes) and not (project / ".git").exists()
    # "Revert this turn" with these copies: everything as it was before the command, bytes and all.
    message = {"role": "assistant", "turn_files": [{key: row[key] for key in ("path", "backup", "after_hash")} for row in writes]}
    turns.revert([message], 0, runtime)
    assert (project / "a.txt").read_bytes() == b"alpha\r\n" and (project / "gone.txt").read_text(encoding="utf-8") == "bye"
    assert not (project / "new.txt").exists()
    # A command that waited for the user's answer: what another chat changed meanwhile is not its own.
    asked = {"name": "run_command", "args": {"cmd_command": "git status"}}
    copies.pre_tool_use(asked)
    (project / "others.txt").write_text("another chat wrote this while the card was open", encoding="utf-8")
    copies.waited(asked["args"])
    (project / "mine.txt").write_text("the command wrote this", encoding="utf-8")
    copies.post_tool_use(asked)
    assert [Path(row["path"]).name for row in copies.take()] == ["mine.txt"]
    # A background command is not followed; a folder over the limit gets no copies.
    copies.pre_tool_use({"name": "run_command", "args": {"cmd_command": "serve", "background": True}})
    assert not copies.before
    large = CommandSnapshots(project, tmp_path / "other", max_files=1)
    large.pre_tool_use(call)
    large.post_tool_use(call)
    assert large.usable is False and large.take() == [] and large.beyond == {project: "large"}


def followed(copies, work, line="a command"):
    """The files the app puts down to a command that does this work."""
    call = {"name": "run_command", "args": {"cmd_command": line}}
    copies.pre_tool_use(call)
    work()
    copies.post_tool_use(call)
    return copies.take()


def answer_with(writes):
    return {"role": "assistant", "turn_files": [{key: value for key, value in row.items() if key != "anchor"} for row in writes]}


@pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")
def test_what_git_ignores_and_nobody_can_make_again_is_copied_too(tmp_path):
    # `git clean -fdx`, or the example copied over .env, took the only copy of the user's keys: the project's
    # .gitignore kept such files out of the copies, and the turn had "changed no files".
    from sim_gui.engine.command_snapshots import CommandSnapshots
    project, runtime = tmp_path / "project", tmp_path / "chats" / "one"
    for folder in ("secrets", "node_modules/x", "sub/node_modules", "vendored/.git", "many"):
        (project / folder).mkdir(parents=True)
    kept = {".env": b"KEY=the-only-copy\r\n", "secrets/key.pem": b"pem", "sub/local.json": b"{}",
            "local.\u0438\u043c\u044f [1].txt": b"name", "vendored/f.txt": b"a git of its own, so a record of its own"}
    left = {"server.log": b"line", "node_modules/x/i.js": b"x", "sub/node_modules/j.js": b"y",
            "local.big": b"0" * 1_100_000, **{f"many/{number}.csv": b"1" for number in range(150)}}
    (project / ".gitignore").write_text(".env\n*.log\nsecrets/\nvendored/\nmany/\nnode_modules/\nlocal.*\n", encoding="utf-8")
    (project / "app.py").write_text("print()", encoding="utf-8")
    for name, data in {**kept, **left}.items():
        (project / name).write_bytes(data)
    copies = CommandSnapshots(project, runtime)

    def clean():
        for name in (*kept, *left):
            (project / name).unlink()
    writes = followed(copies, clean)
    assert {Path(row["path"]).relative_to(project).as_posix() for row in writes} == set(kept)
    assert all(row.get("ignored") for row in writes if "vendored" not in row["path"])
    turns.revert([answer_with(writes)], 0, runtime)
    assert {name: (project / name).read_bytes() for name in kept} == kept
    # Written over, and at once a later command too: the files are followed from then on.
    writes = followed(copies, lambda: (project / ".env").write_bytes(b"KEY=put-yours-here"))
    assert [Path(row["path"]).name for row in writes] == [".env"]
    turns.revert([answer_with(writes)], 0, runtime)
    assert (project / ".env").read_bytes() == kept[".env"]
    # The project's own files are told apart from them.
    writes = followed(copies, lambda: (project / "app.py").write_text("changed", encoding="utf-8"))
    assert len(writes) == 1 and not writes[0].get("ignored")
    # An engine started anew knows them again. One that has grown large is let go, and that is no change made
    # by the command.
    copies = CommandSnapshots(project, runtime)
    writes = followed(copies, lambda: (project / ".env").unlink())
    assert len(writes) == 1 and writes[0]["ignored"]
    (project / "local.big").write_bytes(b"small")
    for content in (None, b"1" * 1_100_000, None):
        if content:
            (project / "local.big").write_bytes(content)
        copies.main.looked = -1000  # half a minute later
        assert followed(copies, lambda: None) == []


@pytest.fixture
def shut(request):
    """A file nobody can read for now: held by a program (Windows), or somebody else's (a container's data)."""
    opened = []

    def close(path):
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            create = ctypes.windll.kernel32.CreateFileW
            create.restype = wintypes.HANDLE
            handle = wintypes.HANDLE(create(str(path), 0x80000000, 0, None, 3, 0x80, None))
            opened.append(lambda: ctypes.windll.kernel32.CloseHandle(handle))
        else:
            if os.geteuid() == 0:
                pytest.skip("root reads everything")
            path.chmod(0)
            opened.append(lambda: path.exists() and path.chmod(0o600))
        return opened.pop()
    return close


@pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")
@pytest.mark.parametrize("ignored", [False, True])
def test_one_file_that_cannot_be_read_does_not_switch_the_copies_off(tmp_path, shut, ignored):
    from sim_gui.engine.command_snapshots import CommandSnapshots
    project, runtime = tmp_path / "project", tmp_path / "chats" / "one"
    project.mkdir()
    (project / ".gitignore").write_text("held.db\n.env\n" if ignored else "", encoding="utf-8")
    for name in ("held.db", "app.py", ".env"):
        (project / name).write_text("before", encoding="utf-8")
    copies = CommandSnapshots(project, runtime)
    free = shut(project / "held.db")

    def work():
        (project / "app.py").write_text("changed", encoding="utf-8")
        (project / ".env").unlink()
        free()  # the program ends while the command runs: the file is no work of the command's
    writes = followed(copies, work)
    assert sorted(Path(row["path"]).name for row in writes) == [".env", "app.py"]
    turns.revert([answer_with(writes)], 0, runtime)
    assert {(project / name).read_text(encoding="utf-8") for name in ("held.db", "app.py", ".env")} == {"before"}
    # From the next command on it is followed like any other.
    writes = followed(copies, lambda: (project / "held.db").write_text("changed", encoding="utf-8"))
    assert [Path(row["path"]).name for row in writes] == ["held.db"]
    # Written to by its program while it was held: what it was just before the command nobody knows.
    (project / "held.db").write_text("by its program", encoding="utf-8")
    free = shut(project / "held.db")
    assert followed(copies, free) == []


@pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")
def test_the_first_copy_of_a_project_is_one_pack(tmp_path):
    # A file for every file of the project: the first command of each chat waited 24 s in a project of 10,000.
    from sim_gui.engine.command_snapshots import CommandSnapshots
    project, runtime = tmp_path / "project", tmp_path / "chats" / "one"
    project.mkdir()
    for number in range(60):
        (project / f"{number}.txt").write_text(f"file {number}", encoding="utf-8")
    copies = CommandSnapshots(project, runtime)
    writes = followed(copies, lambda: (project / "7.txt").write_text("changed", encoding="utf-8"))
    assert Path(writes[0]["backup"]).read_text(encoding="utf-8") == "file 7"
    assert sum(path.is_file() for path in (copies.main.folder / "objects").rglob("*")) < 12


@pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")
def test_an_ignored_file_changed_since_stays_and_does_not_hold_up_the_rest(tmp_path):
    # A local database or a cache changes all the time: "revert this turn" must not be refused because of it.
    from sim_gui.engine.command_snapshots import CommandSnapshots
    project, runtime = tmp_path / "project", tmp_path / "chats" / "one"
    project.mkdir()
    (project / ".gitignore").write_text("db.sqlite3\n", encoding="utf-8")
    (project / "app.py").write_text("one", encoding="utf-8")
    (project / "db.sqlite3").write_bytes(b"rows")
    copies = CommandSnapshots(project, runtime)

    def migrate():
        (project / "app.py").write_text("two", encoding="utf-8")
        (project / "db.sqlite3").write_bytes(b"rows and more")
    writes = followed(copies, migrate)
    assert sorted(Path(row["path"]).name for row in writes) == ["app.py", "db.sqlite3"]
    (project / "db.sqlite3").write_bytes(b"what the user did since")
    message = answer_with(writes)
    assert [Path(path).name for path in turns.revert([message], 0, runtime)] == ["app.py"]
    assert (project / "app.py").read_text(encoding="utf-8") == "one"
    assert (project / "db.sqlite3").read_bytes() == b"what the user did since"
    # Nothing else in the turn: said plainly, not "done" with nothing put back.
    writes = followed(copies, lambda: (project / "db.sqlite3").write_bytes(b"again"))
    (project / "db.sqlite3").write_bytes(b"the user once more")
    with pytest.raises(ValueError, match="changed after"):
        turns.revert([answer_with(writes)], 0, runtime)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")
def test_what_file_tools_wrote_during_a_command_is_not_the_commands(tmp_path):
    # Tests ran in one chat while another wrote a file: it was put down to the tests, and reverting that turn
    # took the other chat's work out of the folder. The same with a subagent of the chat's own.
    from agent_sim.core.file_history import FileHistory
    from sim_gui.engine.command_snapshots import CommandSnapshots
    project, chats = tmp_path / "project", tmp_path / "chats"
    project.mkdir()
    (project / "shared.py").write_text("before", encoding="utf-8")
    other, own = (FileHistory(chats / name / "core" / "file-history") for name in ("two", "one"))
    other.write(project / "long-ago.py", b"written before the command")
    copies = CommandSnapshots(project, chats / "one")

    def tests_beside_others():
        other.write(project / "neighbour.py", b"the other chat's work")
        other.write(project / "shared.py", b"the other chat's version")
        own.write(project / "subagent.py", b"this chat's subagent")
        (project / "report.txt").write_text("the command's own", encoding="utf-8")
        (project / "long-ago.py").write_text("changed by the command", encoding="utf-8")
    writes = followed(copies, tests_beside_others)
    assert sorted(Path(row["path"]).name for row in writes) == ["long-ago.py", "report.txt"]
    turns.revert([answer_with(writes)], 0, chats / "one")
    assert (project / "neighbour.py").read_bytes() == b"the other chat's work" and not (project / "report.txt").exists()
    # A history that is being written this moment, or is no history, is no reason to lose the copies.
    (chats / "three" / "core" / "file-history").mkdir(parents=True)
    (chats / "three" / "core" / "file-history" / "index.json").write_text("[{", encoding="utf-8")
    assert len(followed(copies, lambda: (project / "report.txt").write_text("again", encoding="utf-8"))) == 1


@pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")
def test_a_file_that_stops_being_ignored_was_not_made_by_the_command(tmp_path):
    # `git checkout` of a branch with another .gitignore: the logs and data that lay there all along looked
    # like files the command had made, and "revert this turn" would have deleted them.
    from sim_gui.engine.command_snapshots import CommandSnapshots
    project, runtime = tmp_path / "project", tmp_path / "chats" / "one"
    (project / "data" / "raw").mkdir(parents=True)
    (project / ".gitignore").write_text("*.log\ndata/\nbig.bin\n", encoding="utf-8")
    (project / "server.log").write_text("line", encoding="utf-8")
    (project / "big.bin").write_bytes(b"0" * 1_100_000)
    for number in range(120):
        (project / "data" / "raw" / f"{number}.csv").write_text("1", encoding="utf-8")
    copies = CommandSnapshots(project, runtime)

    def checkout():
        (project / ".gitignore").write_text("", encoding="utf-8")
        (project / "made.txt").write_text("made", encoding="utf-8")
    writes = followed(copies, checkout)
    assert sorted(Path(row["path"]).name for row in writes) == [".gitignore", "made.txt"]
    turns.revert([answer_with(writes)], 0, runtime)
    assert (project / "server.log").is_file() and (project / "data" / "raw" / "7.csv").is_file()


def test_what_the_agent_last_saw_of_the_files_outlives_the_engine(tmp_path):
    # A chat opened again the next day wrote a whole file by what it had read the day before.
    from agent_sim.tools import file_tools
    from sim_gui.engine.worker import Worker
    worker = Worker()
    worker.known_path = tmp_path / "core" / "known-files.json"
    file_tools.forget_files()
    try:
        worker.recall_files()  # a new chat: nothing is kept yet
        file_tools.restore_known_files({"/p/app.py": "1234"})
        worker.keep_known_files()
        written = worker.known_path.stat().st_mtime_ns
        worker.keep_known_files()  # nothing new: nothing written
        assert worker.known_path.stat().st_mtime_ns == written
        file_tools.forget_files()
        worker.recall_files()
        assert file_tools.known_files() == {"/p/app.py": "1234"}
        worker.known_path.write_text("[broken", encoding="utf-8")
        worker.recall_files()
    finally:
        file_tools.forget_files()


def test_a_file_written_while_the_turn_is_being_put_back_is_left_alone(tmp_path, monkeypatch):
    # Another chat wrote between the check of the files and their being put back: its line was gone from the folder.
    names = ("a.py", "b.py")
    (tmp_path / "copies").mkdir()
    for name in names:
        (tmp_path / name).write_text("the turn's", encoding="utf-8")
        (tmp_path / "copies" / name).write_text("before", encoding="utf-8")
    message = {"role": "assistant", "turn_files": [
        {"path": str(tmp_path / name), "backup": str(tmp_path / "copies" / name), "after_hash": turns.digest(b"the turn's")} for name in names]}
    checked = turns.plan

    def plan(*args):
        found = checked(*args)
        (tmp_path / "a.py").write_text("another chat's", encoding="utf-8")
        return found
    monkeypatch.setattr(turns, "plan", plan)
    with pytest.raises(ValueError, match="a.py was changed"):
        turns.revert([message], 0, tmp_path)
    assert [(tmp_path / name).read_text(encoding="utf-8") for name in names] == ["another chat's", "the turn's"]
    assert not message.get("reverted")


def test_ignored_files_are_put_back_but_are_not_the_turns_work():
    # A cache rewritten by a command is no change to check, to sum up or to count.
    from sim_gui.services.turn_facts import facts
    from sim_gui.task_queue import changed_files
    cache = {"path": "/p/db.sqlite3", "backup": "/c/1.bak", "after_hash": "1", "command": True, "by": "migrate", "ignored": True}
    code = {"path": "/p/app.py", "backup": "/c/2.bak", "after_hash": "2", "command": True, "by": "migrate"}
    message = {"role": "assistant", "blocks": [], "turn_files": [cache], "commands_followed": True}
    assert facts(message)["edits"] == [] and changed_files({"messages": [message]}) == 0
    message["turn_files"] = [cache, code]
    assert [row["path"] for row in facts(message)["edits"]] == ["/p/app.py"] and changed_files({"messages": [message]}) == 1


def test_the_hunk_review_sees_patches_and_dry_run_as_the_tool_reads_it(tmp_path, monkeypatch):
    # dry_run="false" skipped the review although the tool wrote the file; apply_patch was never
    # reviewed at all.
    from agent_sim.core import config
    from agent_sim.tools import file_tools
    from sim_gui.engine.hunk_review import HunkReview
    monkeypatch.setattr(config, "get_files_base_path", lambda: tmp_path)
    # The file tools keep their own name for it, taken when they were first imported.
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: tmp_path)
    (tmp_path / "a.py").write_text("one\ntwo\n", encoding="utf-8")
    asked = []

    class Worker:
        options = {}

        def question(self, kind, message, default, check, extra):
            asked.append(extra["hunks"])
            return asked_answer[0]

        def hook_feedback(self, *args, **kwargs):
            pass
    asked_answer = ["y"]
    review = HunkReview(Worker())
    monkeypatch.setattr(review, "inside", lambda path: True)
    write = {"name": "write_file", "args": {"path": "a.py", "content": "one\nTWO\n", "dry_run": "false"}}
    assert review.pre_tool_use(write)["behavior"] == "allow" and len(asked) == 1
    assert review.pre_tool_use({"name": "write_file", "args": {"path": "a.py", "content": "x\n", "dry_run": True}}) is None
    patch = "--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n one\n-two\n+TWO\n"
    assert review.pre_tool_use({"name": "apply_patch", "args": {"patch": patch}})["behavior"] == "allow"
    assert asked[-1]["tool"] == "apply_patch" and asked[-1]["items"][0]["header"].startswith("a.py")
    asked_answer[0] = '{"accept": [], "note": "not now"}'
    refused = review.pre_tool_use({"name": "apply_patch", "args": {"patch": patch}})
    assert refused["behavior"] == "deny" and "not now" in refused["reason"]


def test_a_stopped_command_is_copied_when_the_turn_ends(tmp_path):
    # Stop ends the command before post_tool_use: what it changed until then was missing from the
    # turn, so "revert this turn" could not undo it. A git killed mid-way left index.lock behind.
    from sim_gui.engine.command_snapshots import CommandSnapshots
    project, runtime = tmp_path / "project", tmp_path / "runtime"
    project.mkdir()
    (project / "a.txt").write_text("before", encoding="utf-8")
    copies = CommandSnapshots(project, runtime)
    call = {"name": "terminal_run", "args": {"command": "rewrite"}}
    copies.pre_tool_use(call)
    (project / "a.txt").write_text("half rewritten", encoding="utf-8")
    (copies.main.folder / "index.lock").write_text("", encoding="utf-8")  # a git that was killed
    copies.finish("last write")
    writes = copies.take()
    assert [Path(row["path"]).name for row in writes] == ["a.txt"]
    assert writes[0]["command"] is True and writes[0]["anchor"] == "last write"
    assert copies.before == {}


def test_a_turn_whose_first_copies_are_gone_is_not_reverted_halfway(tmp_path):
    # Past the engine's limit of copies, putting back the later writes alone left the earliest
    # changes in place and marked the turn reverted.
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    message = {"role": "assistant", "turn_files_partial": True,
               "turn_files": [{"path": str(tmp_path / "a.txt"), "backup": "", "after_hash": turns.digest(b"x")}]}
    with pytest.raises(ValueError, match="no copy of some files"):
        turns.plan([message], 0, tmp_path)
    assert (tmp_path / "a.txt").exists() and not message.get("reverted")


def test_a_revert_is_all_or_nothing_and_keeps_copies_of_what_it_replaced(tmp_path, monkeypatch):
    project, runtime = tmp_path / "project", tmp_path / "runtime"
    (runtime / "copies").mkdir(parents=True)
    project.mkdir()
    rows = []
    for name in ("a.txt", "b.txt"):
        backup = runtime / "copies" / (name + ".bak")
        backup.write_text("old " + name, encoding="utf-8")
        (project / name).write_text("new " + name, encoding="utf-8")
        rows.append({"path": str(project / name), "backup": str(backup),
                     "after_hash": turns.digest(("new " + name).encode())})
    message = {"role": "assistant", "turn_files": rows}
    real = Path.write_bytes

    def refuse_b(self, data):
        if self.name == "b.txt":
            raise PermissionError(13, "Access is denied", str(self))
        return real(self, data)
    monkeypatch.setattr(Path, "write_bytes", refuse_b)
    with pytest.raises(ValueError, match="nothing was changed"):
        turns.revert([message], 0, runtime)
    monkeypatch.setattr(Path, "write_bytes", real)
    # a.txt, already put back, returned to how it was; the turn can be reverted again later.
    assert (project / "a.txt").read_text(encoding="utf-8") == "new a.txt" and not message.get("reverted")
    turns.revert([message], 0, runtime)
    assert (project / "a.txt").read_text(encoding="utf-8") == "old a.txt" and message["reverted"]
    kept = sorted(path.read_text(encoding="utf-8") for path in Path(message["revert_copies"]).iterdir())
    assert kept == ["new a.txt", "new b.txt"]  # the revert itself can be undone


# -- Variants, profiles, the chat beside ----------------------------------------------------------
@ENGINE
def test_an_answer_written_again_keeps_the_earlier_one(tmp_path):
    from sim_gui.engine.process import AgentProcess
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    session["messages"].append({"id": "a1", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "First answer."}]})
    original = AgentProcess.start
    AgentProcess.start = lambda self: None
    try:
        bridge.regenerate({"id": sid})
        sent = bridge.processes[sid].outbox[-1]
        assert sent["type"] == "send" and sent["text"] == "fix the parser"
        assert [row["id"] for row in session["messages"]] == ["m1"]  # the request stays, its answer goes
        memory = json.loads((bridge.settings.directory / "runtime" / sid / "memory.json").read_text(encoding="utf-8"))
        assert "fix the parser" not in json.dumps(memory)  # it is sent again, not remembered twice
        bridge.processes[sid] = FakeProcess()
        session["status"] = "running"
        bridge.receive(sid, {"type": "content", "payload": "Second answer."})
        bridge.receive(sid, {"type": "turn_finished"})
        answer = session["messages"][-1]
        assert answer["variants"][0]["blocks"][0]["text"] == "First answer." and answer["variant_index"] == 1
        # Back to the first: it is the answer the chat goes on from.
        bridge.choose_variant({"id": sid, "message_id": answer["id"], "index": 0})
        assert answer["blocks"][0]["text"] == "First answer." and answer["variant_index"] == 0
        assert answer["variants"][0]["blocks"][0]["text"] == "Second answer."
        memory = json.dumps(json.loads((bridge.settings.directory / "runtime" / sid / "memory.json").read_text(encoding="utf-8")))
        assert "First answer." in memory and "Second answer." not in memory
        with pytest.raises(ValueError):
            bridge.choose_variant({"id": sid, "message_id": answer["id"], "index": 5})
    finally:
        AgentProcess.start = original
        bridge.close()


@ENGINE
def test_profiles_switch_settings_and_keep_their_own_key(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        bridge.update_configuration({"model": "local-model", "api_key": "local-key"})
        saved = bridge.profile_action("profile_save", {"name": "Local, one slot"})
        local = saved["settings_profiles"][0]
        assert local["has_key"] is True and "values" not in local and "protected_key" not in json.dumps(saved)
        bridge.update_configuration({"model": "cloud-model", "api_key": "cloud-key"})
        cloud = bridge.profile_action("profile_save", {"name": "Cloud, fast"})["settings_profiles"][1]
        before = bridge.chosen_options(session, {})
        applied = bridge.profile_action("profile_apply", {"id": local["id"]})
        assert applied["model"] == "local-model" and bridge.settings.api_key() == "local-key"
        assert applied["active_profile"] == local["id"] and bridge.needs_restart(before, bridge.chosen_options(session, {}))
        bridge.profile_action("profile_apply", {"id": cloud["id"]})
        assert bridge.settings.api_key() == "cloud-key"
        renamed = bridge.profile_action("profile_rename", {"id": cloud["id"], "name": "Cloud"})
        assert [row["name"] for row in renamed["settings_profiles"]] == ["Local, one slot", "Cloud"]
        left = bridge.profile_action("profile_delete", {"id": cloud["id"]})
        assert len(left["settings_profiles"]) == 1 and left["active_profile"] == ""
        # Saving settings from the page never touches the profiles.
        bridge.update_configuration({"settings_profiles": []})
        assert len(bridge.settings.values["settings_profiles"]) == 1
    finally:
        bridge.close()


@ENGINE
def test_the_chat_beside_gets_live_updates(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    other = bridge.store.create(str(tmp_path), {})
    other.update(title="Docs", messages=[])
    bridge.sessions[other["id"]] = other
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    try:
        bridge.visible = session["id"]
        bridge.request(json.dumps({"id": "w", "method": "split_watch", "args": {"id": other["id"]}}))
        bridge.processes[other["id"]] = FakeProcess()
        other["status"] = "running"
        bridge.receive(other["id"], {"type": "content", "payload": "Writing the docs"})
        bridge.publish_dirty()
        assert any(row["type"] in {"session", "session_delta"} and row["payload"]["id"] == other["id"] for row in events)
        assert bridge.visible == session["id"]  # the open chat stays in front
    finally:
        bridge.close()
