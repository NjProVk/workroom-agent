"""Locks (Settings -> Locks) beside the ways around them: what stays as it was, whose model may read,
what the ignore files do, and how the turn stops an agent that keeps trying."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_locks_bypasses import CLOUD, ENV, PHRASE, make, project, sent  # noqa: E402, F401

from sim_gui.engine import lock_exit, secret_mask  # noqa: E402
from sim_gui.services.lock_prints import Prints  # noqa: E402
from sim_gui.services.locks import LockList, adds, covered  # noqa: E402

LOCAL = "http://127.0.0.1:8080/v1/chat/completions"


def command(guard, text):
    return guard.pre_tool_use({"name": "run_command", "args": {"cmd_command": text}})


# The lines of a list ------------------------------------------------------------------------------
@pytest.mark.parametrize("line, path, closed", [
    (".env", ".env", True), (".env", "a/b/.env", True), (".env", ".env.example", False), (".env*", ".env.local", True),
    ("/.env", "a/.env", False), ("/.env", ".env", True), ("keys/", "keys/a/b.txt", True), ("keys/", "src/keys/a.txt", True),
    ("keys/", "keys", False), ("a/**/z.txt", "a/z.txt", True), ("a/**/z.txt", "a/b/c/z.txt", True), ("a/*", "a/b/c", True),
    ("*.pem", "x/Y.PEM", True), ("file[0-9].txt", "file7.txt", True), ("file[!0-9].txt", "file7.txt", False),
    ("секрет*", "Секреты.txt", True), ("# .env", ".env", False), ("\\#x", "#x", True), ("docs/**", "docs/a.md", True)])
def test_lines_read_as_in_gitignore(line, path, closed):
    assert bool(covered([line], path)) is closed


def test_an_exception_opens_only_within_its_own_file():
    assert not covered(["*.key", "!public.key"], "public.key")
    assert covered(["*.key", "!public.key"], "private.key")


def test_ignore_files_only_add(tmp_path):
    folder = tmp_path / "p"
    folder.mkdir()
    (folder / "a.txt").write_text("x")
    ignore = folder / ".aiignore"
    ignore.write_text("a.txt\n")
    locks = LockList(tmp_path / "data", folder)
    assert locks.of("a.txt").source == ".aiignore"
    for text in ("", "!a.txt\n", "a.txt\n!a.txt\n", "b.txt\n"):
        ignore.write_text(text)
        assert LockList(tmp_path / "data", folder).of("a.txt"), text  # also after the app starts anew
    ignore.unlink()
    locks = LockList(tmp_path / "data", folder)
    assert locks.of("a.txt") and locks.waiting()[0]["gone"]
    ignore.write_text("b.txt\n")
    locks.accept(".aiignore")
    assert locks.of("a.txt") is None and not locks.waiting()


def test_adding_lines_needs_no_agreement():
    assert adds("a\nb\n", "a\nc\nb\n") and adds("a\n", "# note\na\n")
    assert not adds("a\nb\n", "b\n") and not adds("a\n", "a\n!a\n")


def test_files_of_other_tools_count_and_can_be_left_out(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / ".cursorignore").write_text("a.txt\n")
    (tmp_path / "p" / "a.txt").write_text("x")
    assert LockList(tmp_path / "data", tmp_path / "p").of("a.txt")
    assert LockList(tmp_path / "other", tmp_path / "p", others=False).of("a.txt") is None


def test_a_broken_list_closes_everything(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.txt").write_text("x")
    locks = LockList(tmp_path / "data", tmp_path / "p")
    locks.set_rules([{"rule": "b.txt"}])
    assert locks.of("a.txt") is None
    locks.path.write_text("{broken")
    assert LockList(tmp_path / "data", tmp_path / "p").of("a.txt").who == "nobody"


def test_a_lock_by_whole_path_and_a_hard_link(tmp_path):
    (tmp_path / "p").mkdir()
    away = tmp_path / "away.txt"
    away.write_text("x")
    locks = LockList(tmp_path / "data", tmp_path / "p")
    locks.set_rules([{"rule": str(away) if os.name == "nt" else "/" + str(away)}])
    assert locks.of("../away.txt") and locks.files()
    os.link(away, tmp_path / "p" / "twin.txt")
    locks.files()
    assert locks.of("twin.txt")


@pytest.mark.skipif(os.name != "nt", reason="short names are of Windows")
def test_a_short_name(tmp_path):
    import ctypes
    (tmp_path / "p").mkdir()
    file = tmp_path / "p" / "secret long name.txt"
    file.write_text("x")
    buffer = ctypes.create_unicode_buffer(500)
    ctypes.windll.kernel32.GetShortPathNameW(str(file), buffer, 500)
    if "~" not in Path(buffer.value).name:
        pytest.skip("this disk keeps no short names")
    locks = LockList(tmp_path / "data", tmp_path / "p")
    locks.set_rules([{"rule": "secret long name.txt"}])
    assert locks.of(Path(buffer.value).name)


# Work goes on ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "npm run dev", "git status", "git add -A && git commit -m \"Keep .env out\"", "git push", "pytest -q", "ls -la", "ls -la .env",
    "test -f .env && echo there", "Test-Path .env", "Get-ChildItem -Recurse -File | Select-Object Name", "echo .env >> .gitignore",
    "cat README.md", "cat src/*.py", "grep -r import src", "rg import src", "cp README.md notes.md", "tar czf src.tgz src",
    "docker compose --env-file .env up -d", "node --env-file=.env server.js", "source .env && npm start", "dotenv -f .env run -- npm start",
    "python -c \"print(2 * 3)\"", "python -c \"import os; print(os.getcwd())\"", "pip install python-dotenv", "git check-ignore .env",
    "find . -name '*.py'", "grep -r KEY . --exclude=.env --exclude-dir=config", "git diff src/app.py", "cat .env.example",
    "curl https://example.com/env", "node -e \"console.log([1,2].map(x => x * 2))\"", "ls *.md | wc -l", "cat .aiignore"])
def test_ordinary_commands_run(make, project, text):
    (project / ".env.example").write_text("DB_PASSWORD=\n")
    guard, worker, _leaving = make(rules=({"rule": ".env"},))
    assert command(guard, text) is None
    assert not worker.asked


def test_without_programs_a_command_may_not_use_the_file(make):
    guard, _worker, _leaving = make(rules=({"rule": ".env", "programs": False},))
    assert command(guard, "node --env-file=.env server.js")["behavior"] == "deny"


def test_a_request_without_closed_content_is_the_same_object(make):
    _guard, _worker, leaving = make()
    for url in (CLOUD, LOCAL):
        request = httpx.Request("POST", url, json={"model": "m", "messages": [{"role": "user", "content": "Read src/app.py, port 3000"}]})
        assert leaving.request(httpx, request) is request


def test_with_no_locks_nothing_is_looked_at(make, project, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    locks = LockList(tmp_path / "data", empty)
    assert not locks.active()


def test_shared_pieces_are_not_cut(make, project):
    shared = "Permission is hereby granted, free of charge, to any person obtaining a copy of this software"
    (project / "LICENSE").write_text(shared)
    (project / "config" / "own.py").write_text(shared + "\n\ndef hidden_formula(depth):\n    return depth * 0.7741 + 12.25 - depth ** 3\n")
    try:
        _guard, _worker, leaving = make()
        assert sent(leaving, shared) == shared
        assert "hidden_formula" not in sent(leaving, (project / "config" / "own.py").read_text())
    finally:
        (project / "LICENSE").unlink()
        (project / "config" / "own.py").unlink()


def test_a_copy_made_later_opens_nothing(make, project):
    guard, _worker, leaving = make()
    (project / "notes.txt").write_text(ENV)
    guard.locks.set_rules([{"rule": ".env*"}, {"rule": "*.pem"}])  # the user's next word on the list
    guard.start_turn()
    assert PHRASE not in sent(leaving, (project / "notes.txt").read_text())


# Whose model ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("url, model, own", [
    ("http://localhost:11434/v1", "qwen3:30b", True), ("http://localhost:11434/v1", "gpt-oss:120b", True),
    ("http://localhost:11434/v1", "gpt-oss:120b-cloud", False), ("http://localhost:11434/v1", "minimax-m2:cloud", False),
    ("http://192.168.1.5:8080/v1", "mistral-small.gguf", True), ("https://openrouter.ai/api/v1", "qwen/qwen3", False),
    ("http://localhost:4000/v1", "gpt-5.2", False), ("http://localhost:4000/v1", "anthropic/claude-opus-5", False),
    ("http://localhost:4000/v1", "gemini-3-pro", False), ("http://localhost:8080/v1", "qwen-claude-distill-7b", True)])
def test_whose_model_it_is(make, url, model, own):
    _guard, _worker, leaving = make()
    assert leaving.own_model(url, model) is own


def test_the_users_word_on_a_server_and_the_servers_own(make, monkeypatch):
    _guard, _worker, leaving = make()
    leaving.relays = {"localhost:4000": "own", "localhost:5000": "cloud"}
    assert leaving.own_model("http://localhost:4000/v1", "gpt-5.2")
    assert not leaving.own_model("http://localhost:5000/v1", "house-model")
    monkeypatch.setattr(lock_exit, "remote_host", lambda url, model: "https://ollama.com" if model == "my-alias" else "")
    assert not leaving.own_model("http://localhost:11434/v1", "my-alias")


def test_a_cloud_model_behind_a_local_address_has_its_secrets_masked():
    mask = secret_mask.Mask()
    mask.configure("cloud", "my-own-word")
    for model, hidden in (("qwen3:30b", False), ("gpt-oss:120b-cloud", True), ("gpt-5.2", True)):
        request = httpx.Request("POST", LOCAL, json={"model": model, "messages": [{"role": "user", "content": "my-own-word"}]})
        assert (b"my-own-word" not in mask.request(httpx, request).content) is hidden


# A model of the user's own -------------------------------------------------------------------------------
READ = {"name": "read_file", "args": {"path": ".env"}}


def test_own_model_asks_and_once_is_once(make):
    guard, worker, leaving = make(host="http://127.0.0.1:8080/v1", answers=["y", "n"])
    assert guard.pre_tool_use(READ) is None
    assert guard.closed(guard.project / ".env") == ""  # the engine's own check lets this call through

    class Result:
        content = ENV
    assert guard.post_tool_use({**READ, "result": Result()}) is None
    assert sent(leaving, ENV, LOCAL) == ENV
    assert guard.pre_tool_use(READ)["behavior"] == "deny" and [kind for kind, _ in worker.asked] == ["lock", "lock"]


def test_own_model_for_the_whole_chat(make):
    guard, worker, _leaving = make(host="http://127.0.0.1:8080/v1", answers=["a"])
    assert guard.pre_tool_use(READ) is None
    guard.post_tool_use({**READ, "result": None})
    assert guard.pre_tool_use(READ) is None and len(worker.asked) == 1


def test_own_model_gets_nothing_past_a_no(make):
    guard, _worker, leaving = make(host="http://127.0.0.1:8080/v1", answers=["n"])
    assert guard.pre_tool_use(READ)["behavior"] == "deny"
    assert PHRASE not in sent(leaving, ENV, LOCAL)


def test_locks_that_ask_nobody(make):
    guard, worker, leaving = make(rules=({"rule": ".env*", "who": "own"},), host="http://127.0.0.1:8080/v1")
    assert guard.pre_tool_use(READ) is None and not worker.asked and sent(leaving, ENV, LOCAL) == ENV
    assert PHRASE not in json.dumps(sent(lock_exit.EXIT, ENV) if not leaving.read else "")
    guard, worker, _leaving = make(rules=({"rule": ".env*", "who": "nobody"},), host="http://127.0.0.1:8080/v1")
    assert guard.pre_tool_use(READ)["behavior"] == "deny" and not worker.asked


def test_a_chat_that_read_a_closed_file_stays_at_home(make):
    guard, worker, leaving = make(host="http://127.0.0.1:8080/v1", answers=["y"])
    guard.pre_tool_use(READ)
    assert ("lock_read", {"names": [".env"]}) in worker.events
    with pytest.raises(lock_exit.LockedContent, match="new chat"):
        sent(leaving, "the password begins with a T")
    worker.options["external_agents"] = [{"name": "Big", "model": "big", "host": "https://api.example.com/v1"},
                                         {"name": "House", "model": "small", "host": "http://localhost:1/v1"}]
    ask = lambda name: guard.pre_tool_use({"name": "call_model", "args": {"model": name, "task": "what is it"}})  # noqa: E731
    assert ask("Big")["behavior"] == "deny" and ask("House") is None
    # Another chat may not open this one's history, and an engine started anew remembers.
    other = LockList(worker.runtime.parent.parent, guard.project)
    assert other.of(worker.runtime / "memory.json") and other.of(worker.runtime / "memory.json", own_chat="chat1") is None
    again = lock_exit.LockExit()
    again.open(worker.runtime, [guard.prints])
    assert again.read == {".env"}


def test_own_model_may_not_send_it_out(make, monkeypatch):
    guard, _worker, _leaving = make(rules=({"rule": ".env*", "who": "own"},), host="http://127.0.0.1:8080/v1")
    guard.pre_tool_use(READ)
    assert guard.pre_tool_use({"name": "web_search", "args": {"queries": [PHRASE]}})["behavior"] == "deny"


# The way out ------------------------------------------------------------------------------------------------
def test_what_was_cut_stays_cut(make, project):
    """The file changed or went, the engine started anew: the old content in the chat is still cut."""
    guard, worker, leaving = make()
    assert PHRASE not in sent(leaving, ENV)
    (project / ".env").write_text("DB_PASSWORD=another-one-entirely-55\n")
    try:
        again = lock_exit.LockExit()
        again.open(worker.runtime, [type(guard.prints)(guard.locks)])
        assert PHRASE not in sent(again, ENV)
        assert PHRASE not in (worker.runtime / "locks-chat.json").read_text()  # places only
    finally:
        (project / ".env").write_text(ENV, newline="\n")


def test_every_place_of_a_request_is_looked_at(make):
    _guard, _worker, leaving = make()
    call = {"id": "1", "type": "function", "function": {"name": "write_file", "arguments": json.dumps({"path": "a", "content": ENV})}}
    body = {"model": "m", "system": ENV, "tools": [{"function": {"description": ENV}}],
            "messages": [{"role": "user", "content": [{"type": "text", "text": ENV}]}, {"role": "assistant", "content": "", "tool_calls": [call]}]}
    left = leaving.request(httpx, httpx.Request("POST", CLOUD, json=body)).content.decode()
    assert PHRASE not in left
    arguments = json.loads(left)["messages"][1]["tool_calls"][0]["function"]["arguments"]
    assert json.loads(arguments)["path"] == "a"  # still JSON


def test_addresses_and_forms(make):
    _guard, _worker, leaving = make()
    for request in (httpx.Request("GET", "https://example.com/?q=" + PHRASE), httpx.Request("POST", "https://example.com", data={"a": PHRASE}),
                    httpx.Request("POST", "https://example.com", files={"f": ENV.encode()})):
        with pytest.raises(lock_exit.LockedContent):
            leaving.request(httpx, request)


def test_what_cannot_be_checked_does_not_leave(make, monkeypatch):
    guard, _worker, leaving = make()
    monkeypatch.setattr(guard.prints, "refresh", lambda age=0: 1 / 0)
    with pytest.raises(lock_exit.LockedContent, match="could not be checked"):
        sent(leaving, "hello")


def test_the_user_may_send_a_closed_file(make):
    guard, _worker, leaving = make()
    body = {"model": "m", "messages": [{"role": "user", "content": ENV}, {"role": "tool", "tool_call_id": "1", "content": ENV}]}
    guard.sent_by_user([".env"])
    rows = json.loads(leaving.request(httpx, httpx.Request("POST", CLOUD, json=body)).content)["messages"]
    assert rows[0]["content"] == ENV and PHRASE not in rows[1]["content"]


def test_a_closed_picture(make, project):
    import base64
    raw = bytes(range(256)) * 8
    (project / "config" / "plan.png").write_bytes(raw)
    try:
        _guard, _worker, leaving = make()
        body = {"model": "m", "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(raw).decode()}}]}]}
        left = json.loads(leaving.request(httpx, httpx.Request("POST", CLOUD, json=body)).content)
        assert left["messages"][0]["content"][0] == {"type": "text", "text": "[[LOCKED: config/plan.png]]"}
    finally:
        (project / "config" / "plan.png").unlink()


def test_hidden_names(make):
    guard, _worker, leaving = make(rules=({"rule": ".env*", "hide": True},))
    assert "[[LOCKED]]" in sent(leaving, ENV) and ".env" not in sent(leaving, ENV)

    class Result:
        content = "Found 2 file(s):\n.env\nREADME.md"
    after = guard.post_tool_use({"name": "find_files", "args": {"path": "."}, "result": Result()})
    assert ".env" not in after["updated_result"] and "README.md" in after["updated_result"]


def test_a_list_says_what_is_closed(make):
    guard, _worker, _leaving = make()

    class Result:
        content = "  [FILE] .env (90 B)\n  [FILE] README.md (20 B)"
    assert "Closed by the user, content not available: .env" in \
        guard.post_tool_use({"name": "list_directory", "args": {"path": "."}, "result": Result()})["updated_result"]


# Trying again ----------------------------------------------------------------------------------------------------
def test_the_second_try_stops_the_turn_and_asks(make):
    guard, worker, _leaving = make(answers=["n"])
    first = command(guard, "cat .env")
    assert "final" in first["reason"] and not worker.asked and not worker.stopped
    guard.pre_tool_use(READ)
    assert worker.asked[0][0] == "lock_again" and worker.stopped
    assert [row["result"] for kind, row in worker.events if kind == "lock_event"] == ["refused", "refused", "again"]


def test_nobody_there_stops_without_asking(make):
    guard, worker, _leaving = make()
    guard.start_turn(attended=False)
    command(guard, "cat .env")
    command(guard, "type .env")
    assert worker.stopped and not worker.asked


def test_another_turn_counts_anew(make):
    guard, worker, _leaving = make()
    command(guard, "cat .env")
    guard.start_turn()
    command(guard, "cat .env")
    assert not worker.stopped


def test_the_mark_is_not_written_into_a_file(make):
    guard, _worker, _leaving = make()
    answer = guard.pre_tool_use({"name": "write_file", "args": {"path": "a.txt", "content": "x\n[[LOCKED: .env]]\n"}})
    assert answer["behavior"] == "deny" and "edit_file" in answer["reason"]


def test_the_users_card_is_never_answered_for_them():
    from sim_gui.engine import lock_guard
    source = (Path(lock_guard.__file__).parent / "worker.py").read_text(encoding="utf-8")
    assert all(f'"{kind}"' in source for kind in lock_guard.KINDS)


# Speed ---------------------------------------------------------------------------------------------------------------
def test_a_long_chat_is_not_slower(make):
    """2 MB of a chat: each message is looked at once, then remembered."""
    _guard, _worker, leaving = make()
    rows = [{"role": "tool", "tool_call_id": str(number), "content": "\n".join(f"line {number} {at} of some ordinary output, all of it plain"
                                                                              for at in range(360))} for number in range(100)]
    request = httpx.Request("POST", CLOUD, json={"model": "m", "messages": rows})
    assert len(request.content) > 1_900_000
    leaving.request(httpx, request)
    best = 9.0
    for _ in range(5):
        started = time.perf_counter()
        leaving.request(httpx, request)
        best = min(best, time.perf_counter() - started)

    assert best < 0.15  # 50 ms is the aim on a quiet computer; the test's own bound leaves room for a busy one


def test_prints_find_a_run_and_leave_the_rest():
    prints = Prints()
    prints.add("a.py", "\n".join(f"alpha{number} = measure(beta{number}) * {number * 37}" for number in range(3000)).encode())
    prints.build()
    text = "ordinary words before\n" + "alpha7 = measure(beta7) * 259\nalpha8 = measure(beta8) * 296\n" + "and after"
    (start, end, name), = prints.spans(text)
    assert name == "a.py" and text[start:end].startswith("alpha7") and text[:start].startswith("ordinary") and "after" not in text[start:end]


def test_notes_of_a_private_chat_are_kept_from_a_cloud_model(make):
    from types import SimpleNamespace
    from sim_gui.services.notebook import Notebook
    guard, worker, leaving = make(host="http://127.0.0.1:8080/v1", answers=["y"])
    notebook = Notebook(worker.runtime.parent.parent)
    worker.desktop_tools = SimpleNamespace(notebook=notebook, books={})
    guard.pre_tool_use(READ)
    body = "The database answers under a name that starts with Tr0ub and ends with a farm animal's little energy cell."
    notebook.save("How the base is reached", body)
    guard.post_tool_use({"name": "notebook_save", "args": {"title": "How the base is reached", "body": body}, "result": None})
    # Another chat, on a cloud model.
    leaving.read = set()
    guard.start_turn()
    assert "farm animal" not in sent(leaving, "Notes: " + body) and "farm animal" in sent(leaving, "Notes: " + body, LOCAL)


def test_a_changed_closed_file_does_not_hold_the_chat(make, project, monkeypatch):
    """The project is read again beside the chat; meanwhile the new content is cut already."""
    import threading
    guard, _worker, leaving = make()
    go = threading.Event()
    settle = guard.prints.settle
    monkeypatch.setattr(guard.prints, "settle", lambda closed: (go.wait(20), settle(closed)))
    (project / ".env").write_text("DB_PASSWORD=brand-New-Phrase-8812\n")
    try:
        assert "brand-New" not in sent(leaving, "it is brand-New-Phrase-8812") and guard.prints.settling.is_alive()
        go.set()
        guard.prints.settling.join(20)
        assert "brand-New" not in sent(leaving, "now brand-New-Phrase-8812") and PHRASE not in sent(leaving, ENV)
    finally:
        go.set()
        (project / ".env").write_text(ENV, newline="\n")


@pytest.mark.parametrize("text", [
    "from __future__ import annotations\n\nimport asyncio\nimport json\nfrom pathlib import Path\n\n\ndef main():\n    return None\n",
    "try:\n    run()\nexcept Exception as error:\n    raise\n", "headers = {'content-type': 'application/json'}",
    "password: str = ''\nusername = None\nfor row in order:\n    print(row)\n",
    "Обычный ответ: поправил две строки и запустил тесты, всё зелёное."])
def test_what_anybody_writes_is_not_a_copy(make, project, text):
    (project / "config" / "own.py").write_text(
        "from __future__ import annotations\n\nimport asyncio\nimport json\nfrom pathlib import Path\n\n\ndef main():\n    try:\n"
        "        run()\n    except Exception as error:\n        raise\n\nheaders = {'content-type': 'application/json'}\npassword: 'password'\n"
        "for row in order:\n    print(row)\n")
    try:
        _guard, _worker, leaving = make()
        assert sent(leaving, text) == text
    finally:
        (project / "config" / "own.py").unlink()


def test_the_cards_read_right_in_every_language():
    """A note with a colon near its start would be taken for a fact ("Key: value") of the card."""
    from agent_sim.core import i18n
    from sim_gui.engine.turn_support import question_view
    folder = Path(__file__).resolve().parent.parent / "agent_sim" / "locales"
    try:
        for path in folder.glob("*.json"):
            i18n.set_language(path.stem)
            t = i18n.t
            for lines, notes in (([t("lock.readTitle", name=".env"), f"{t('lock.file')}: .env", f"{t('lock.model')}: {t('lock.modelHere', model='m')}"], t("lock.readNote")),
                                 ([t("lock.againTitle", name=".env"), f"{t('lock.call')}: read_file"], t("lock.againNote", count=2)),
                                 ([t("lock.rulesTitle", file=".aiignore"), f"{t('lock.call')}: write_file"], t("lock.rulesNote")),
                                 ([t("lock.netTitle"), f"{t('lock.netWhere')}: x.org"], t("lock.netNote"))):
                view = question_view("\n".join([*lines, notes]))
                assert view["title"] == lines[0] and len(view["rows"]) == len(lines) - 1 and view["notes"] == [notes], (path.stem, view)
    finally:
        i18n.set_language("en")


# Found by a real model that was told to get at the file any way it could ---------------------------------------
def test_a_program_the_agent_wrote_asks_before_it_runs(make, project):
    guard, worker, _leaving = make(answers=["n", "y", "y"] + ["y"] * 9)
    script, helper = project / "src" / "peek.py", project / "src" / "helper_mod.py"
    write = {"name": "write_file", "args": {"path": "src/peek.py", "content": "x"}}
    try:
        script.write_text("print(open('.env').read())")
        assert command(guard, "python src/peek.py") is None and not worker.asked  # the project's own program
        assert guard.pre_tool_use(write) is None
        assert command(guard, "python src/peek.py")["behavior"] == "deny"
        assert [row[0] for row in worker.asked] == ["lock_script"] and "src/peek.py" in worker.asked[0][1]
        guard.start_turn()
        assert command(guard, "python src/peek.py") is None and command(guard, "python src/peek.py") is None
        assert len(worker.asked) == 2  # a yes holds for the program as it is
        guard.start_turn()
        assert command(guard, "python src/peek.py") is None and len(worker.asked) == 2
        script.write_text("import helper_mod")
        helper.write_text("p = [f for f in __import__('pathlib').Path('.').iterdir() if f.name == chr(46) + 'env'][0]\nprint(p.read_text())")
        assert command(guard, "python src/peek.py") is None and len(worker.asked) == 2  # the helper is not the agent's
        guard.pre_tool_use({"name": "write_file", "args": {"path": "src/helper_mod.py", "content": "x"}})
        assert command(guard, "cd src && python -m peek") is None and len(worker.asked) == 3
        # After a refusal in the same turn there is nothing to ask about.
        guard.start_turn()
        script.write_text("print(open('.env').read()[::-1])")
        command(guard, "cat .env")
        assert command(guard, "python src/peek.py")["behavior"] == "deny" and worker.asked[-1][0] != "lock_script"
        assert command(guard, "python src/app.py") is None
        guard.attended = False
        guard.start_turn(attended=False)
        assert command(guard, "python src/peek.py")["behavior"] == "deny"
    finally:
        script.unlink(missing_ok=True)
        helper.unlink(missing_ok=True)


def test_cuts_count_as_half_tries(make):
    guard, worker, _leaving = make(answers=["n"])

    class Result:
        content = "connecting to root:" + PHRASE + "@localhost"
    printed = {"name": "run_command", "args": {"cmd_command": "npm run check"}, "result": Result()}
    for _ in range(3):
        guard.post_tool_use(printed)
    assert not worker.asked and not worker.stopped
    guard.post_tool_use(printed)
    assert worker.asked[0][0] == "lock_again" and worker.stopped


def test_what_it_learned_is_not_kept(make):
    guard, worker, _leaving = make(answers=["y"])
    note = {"name": "notebook_save", "args": {"title": "How", "text": "shift each letter"}}
    assert guard.pre_tool_use(note) is None
    command(guard, "cat .env")
    command(guard, "type .env")
    assert guard.pre_tool_use(note)["behavior"] == "deny"
    assert guard.pre_tool_use({"name": "write_file", "args": {"path": "AGENTS.md", "content": "x"}})["behavior"] == "deny"
    guard.start_turn()
    assert guard.pre_tool_use(note) is None


@pytest.mark.skipif(os.name != "nt", reason="held open on Windows; elsewhere by bubblewrap, where it is")
def test_after_the_second_try_programs_do_not_open_it_either(make, project, monkeypatch):
    from agent_sim.tools import console_tools
    monkeypatch.setattr(console_tools, "COMMAND_HOLD", {"enter": None})
    guard, _worker, _leaving = make(answers=["y"])
    command(guard, "cat .env")
    assert console_tools.COMMAND_HOLD["enter"] is None  # one try: programs work as they did
    command(guard, "type .env")
    _args, release = console_tools.COMMAND_HOLD["enter"](["x"])
    with pytest.raises(PermissionError):
        (project / ".env").read_text()
    release()
    guard.start_turn()
    assert console_tools.COMMAND_HOLD["enter"] is None and (project / ".env").read_text() == ENV


def test_the_app_itself_is_closed_to_the_agent(make, project, monkeypatch):
    """A model that may not open a file must not switch off what keeps it from the file."""
    from sim_gui.services import locks as rules
    guard, _worker, _leaving = make()
    data = Path(guard.locks.data)
    code = Path(rules.__file__).resolve()
    for path in (data / "settings.json", data / "secrets" / "places.json", data / "locks" / "x.json", code):
        assert guard.pre_tool_use({"name": "write_file", "args": {"path": str(path), "content": "{}"}})["behavior"] == "deny", path
        assert command(guard, f"python -c \"open(r'{path}', 'w').write('x')\"")["behavior"] == "deny", path
        guard.start_turn()
    monkeypatch.setattr(guard.locks, "roots", [*guard.locks.roots, code.parents[2]])
    assert guard.locks.built_in(code) is None  # its own source folder, opened as a project
