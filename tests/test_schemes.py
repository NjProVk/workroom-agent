"""Schemes: blocks with their own prompts and tools, the links between them, the main block that
sends work back, the checks before a result counts as done, and what happens after a finished run."""
from __future__ import annotations

import json
import math
import re
import subprocess

import pytest

from sim_gui.engine.process import AgentProcess
from sim_gui.schemes import clean_scheme, parse_handoff
from sim_gui.services.settings import DEFAULT_ENGINE
from test_channels import body, server  # noqa: F401 (fixture)
from test_qt_bridge import bridge_with_chat, spin_until
from test_worker_integration import api  # noqa: F401 (fixture: a scripted model server)

TOOLS = [{"name": "read_file", "read_only": True}, {"name": "grep_search", "read_only": True},
         {"name": "write_file", "destructive": True}, {"name": "run_command", "destructive": True}]


@pytest.fixture
def no_engine(monkeypatch):
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)


def scheme(project, **extra):
    return {"name": "Feature", "project": str(project), "done_when": "The tests pass and the code is reviewed.",
            "max_steps": 10, "after": {"notify": True, "git": "commit", "commands": []},
            "blocks": [
                {"id": "plan", "name": "Planner", "prompt": "You plan.", "start": True, "tools": "read"},
                {"id": "code", "name": "Coder", "prompt": "You write code.", "tools": "chosen", "tool_list": ["read_file", "write_file"]},
                {"id": "review", "name": "Reviewer", "prompt": "You review.", "main": True, "tools": "none", "subagents": True},
            ],
            "links": [{"from": "plan", "to": "code", "kind": "confident"},
                      {"from": "plan", "to": "plan", "kind": "always"} if extra.get("bad") else
                      {"from": "code", "to": "review", "kind": "always"}],
            **{key: value for key, value in extra.items() if key != "bad"}}


def turn(bridge, chat, text):
    bridge.receive(chat, {"type": "content", "payload": text})
    bridge.receive(chat, {"type": "turn_finished"})


def handoff(**data):
    return "Work done.\n<handoff>" + json.dumps(data) + "</handoff>"


def test_schemes_are_checked():
    with pytest.raises(ValueError, match="different blocks"):
        clean_scheme(scheme("", bad=True))
    with pytest.raises(ValueError, match="needs its words"):
        clean_scheme({**scheme(""), "links": [{"from": "plan", "to": "code", "kind": "decide", "text": "  \n "}]})
    # An own condition keeps its words (on one line); a template the app checks has none of its own.
    worded = clean_scheme({**scheme(""), "links": [{"from": "plan", "to": "code", "kind": "decide", "text": " the tests\n fail "},
                                                   {"from": "code", "to": "plan", "kind": "unsure", "text": "stray"}]})
    assert [(row["kind"], row["text"]) for row in worded["links"]] == [("decide", "the tests fail"), ("unsure", "")]
    with pytest.raises(ValueError, match="Only one block can be the main"):
        clean_scheme({**scheme(""), "blocks": [{"id": "a", "name": "A", "main": True}, {"id": "b", "name": "B", "main": True}]})
    plain = clean_scheme({"name": "One", "blocks": [{"name": "Solo"}]})
    assert plain["blocks"][0]["start"] and plain["blocks"][0]["tools"] == "all" and plain["max_steps"] == 20
    assert plain["checks"] == {"commands": [], "on_fail": "stop"} and plain["after"]["commands"] == []
    # A check that names a removed block stops the run instead.
    gone = clean_scheme({"name": "Two", "blocks": [{"name": "Solo"}], "checks": {"commands": "pytest -q\n\n", "on_fail": "nope"}})
    assert gone["checks"] == {"commands": ["pytest -q"], "on_fail": "stop"}


def test_a_handoff_is_read_even_when_the_model_wraps_it():
    assert parse_handoff('Done.\n<handoff>\n```json\n{"confident": true, "route": "Coder", "output": "plan"}\n```\n</handoff>') == \
        {"confident": True, "route": "Coder", "output": "plan"}
    loose = parse_handoff("I could not finish: the API is down.")
    assert loose == {"confident": False, "output": "I could not finish: the API is down.", "unreadable": True}
    assert parse_handoff('<handoff>{"done": true}</handoff>Final text') == {"done": True, "confident": True, "output": "Final text"}
    # Booleans written as words, as small models do: "false" and "no" are no, never yes.
    for word in ('"false"', '"no"', '"False"', '0', '"maybe"', 'null'):
        said = parse_handoff('<handoff>{"done": %s, "confident": %s, "output": "x"}</handoff>' % (word, word))
        assert said["done"] is False and said["confident"] is False, word
    for word in ('"true"', '"yes"', '"TRUE"', '1'):
        said = parse_handoff('<handoff>{"done": %s, "output": "x"}</handoff>' % word)
        assert said["done"] is True and said["confident"] is True, word


def test_a_scheme_runs_its_chain_and_the_main_block_sends_work_back(tmp_path, no_engine, server):  # noqa: F811
    project = tmp_path / "app"
    project.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.org"], ["config", "user.name", "T"]):
        subprocess.run(["git", *args], cwd=project, check=True)
    (project / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=project, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "first"], cwd=project, check=True)
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        bridge.tool_cache["builtins"] = TOOLS
        bridge.channels.save({"kind": "webhook", "name": "Ops", "events": ["workflow"], "secrets": {"url": server.url + "/flow"}})
        saved = bridge.schemes.save(scheme(project))
        started = bridge.schemes.start(saved["id"], "Add a search box")
        run = bridge.schemes.runs[started["run"]]
        parent = bridge.sessions[started["chat"]]
        assert parent["title"] == "▶ Feature: Add a search box" and parent["messages"][0]["text"] == "Add a search box"

        planner = run["chats"]["plan"]
        sent = bridge.processes[planner].outbox[-1]
        assert sent["system_prompt"].startswith("You plan.") and '<handoff>' in sent["system_prompt"]
        assert "<task>\nAdd a search box\n</task>" in sent["text"]
        assert bridge.process_options[planner]["disabled_tools"] == ["run_command", "write_file"]  # read-only
        assert bridge.sessions[planner]["parent_id"] == parent["id"]

        turn(bridge, planner, handoff(confident=True, output="1. Add an input. 2. Filter the list."))
        coder = run["chats"]["code"]
        assert "<input from=\"Planner\">\n1. Add an input." in bridge.processes[coder].outbox[-1]["text"]
        assert bridge.process_options[coder]["disabled_tools"] == ["grep_search", "run_command"]  # only its chosen tools

        turn(bridge, coder, handoff(confident=True, output="Added search.py"))
        reviewer = run["chats"]["review"]
        options = bridge.process_options[reviewer]
        assert options["disabled_tools"] == ["grep_search", "read_file", "run_command", "write_file"] and options["subagents_enabled"]
        rules = bridge.processes[reviewer].outbox[-1]["system_prompt"]
        assert "You are the main block" in rules and "The tests pass and the code is reviewed." in rules

        # Not done: the Coder starts over with the feedback.
        turn(bridge, reviewer, handoff(done=False, back_to="Coder", context="fresh", feedback="The filter ignores case."))
        again = run["chats"]["code"]
        assert again != coder and "The filter ignores case." in bridge.processes[again].outbox[-1]["text"]
        (project / "search.py").write_text("def search(q):\n    return q.lower()\n", encoding="utf-8")
        turn(bridge, again, handoff(confident=True, output="Case-insensitive now"))
        # The Reviewer continues its own conversation and is satisfied.
        assert run["chats"]["review"] == reviewer
        turn(bridge, reviewer, handoff(done=True, output="Search box added; tests pass."))

        spin_until(app, lambda: "after" in run, timeout=20)
        assert run["status"] == "done" and [step["name"] for step in run["steps"]] == ["Planner", "Coder", "Reviewer", "Coder", "Reviewer"]
        assert parent["messages"][-1]["role"] == "assistant"
        assert "Search box added; tests pass." in json.dumps(parent["messages"][-1])
        assert [row["step"] for row in run["after"]] == ["git add", "git commit"]
        log = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=project, capture_output=True, text=True).stdout.strip()
        assert log == "Feature: Add a search box"
        spin_until(app, lambda: any(row["path"] == "/flow" for row in server.seen), timeout=10)
        flow = body(next(row for row in server.seen if row["path"] == "/flow"))
        assert flow["event"] == "workflow" and "Search box added" in flow["text"]
        assert not any(chat in bridge.processes for chat in run["chats"].values())  # engines stopped
    finally:
        bridge.close()


def test_links_follow_their_conditions_and_the_step_limit_holds(tmp_path, no_engine):
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        saved = bridge.schemes.save({"name": "Triage", "project": str(tmp_path), "max_steps": 4, "blocks": [
            {"id": "a", "name": "Sorter", "start": True},
            {"id": "b", "name": "Bugs"}, {"id": "c", "name": "Features"}, {"id": "d", "name": "Unsure"}],
            "links": [{"from": "a", "to": "d", "kind": "unsure"},
                      {"from": "a", "to": "b", "kind": "decide", "text": "a bug report"},
                      {"from": "a", "to": "c", "kind": "contains", "text": "feature request"},
                      {"from": "b", "to": "a", "kind": "always"}]})
        first = bridge.schemes.start(saved["id"], "The page crashes on save")
        run = bridge.schemes.runs[first["run"]]
        told = bridge.processes[run["chats"]["a"]].outbox[-1]["system_prompt"]
        # The block hears every line out of it, in order, with its condition.
        assert '1. to "Unsure" when you are not sure' in told
        assert '2. to "Bugs" when this holds: a bug report (to send it there, put "route": "Bugs")' in told
        assert '3. to "Features" when your output mentions "feature request"' in told
        turn(bridge, run["chats"]["a"], handoff(confident=True, route="bugs", output="A crash on save."))
        assert run["current_block"] == "Bugs"
        turn(bridge, run["chats"]["b"], handoff(confident=True, output="Fixed."))
        assert run["current_block"] == "Sorter"  # back along the always link, its conversation kept
        turn(bridge, run["chats"]["a"], handoff(confident=True, route="", output="This is a feature request now."))
        assert run["current_block"] == "Features"
        turn(bridge, run["chats"]["c"], handoff(confident=True, output="Noted."))
        assert run["status"] == "done"  # no link and no main block: the confident end finishes it

        loop = bridge.schemes.start(saved["id"], "Loop")
        run = bridge.schemes.runs[loop["run"]]
        for _ in range(2):
            turn(bridge, run["chats"]["a"], handoff(confident=True, route="Bugs", output="again"))
            turn(bridge, run["chats"]["b"], handoff(confident=True, output="again"))
        assert run["status"] == "failed" and "step limit 4" in run["reason"]

        third = bridge.schemes.start(saved["id"], "Unclear")
        run = bridge.schemes.runs[third["run"]]
        turn(bridge, run["chats"]["a"], "I am not sure what this is.")  # no handoff: unsure
        assert run["current_block"] == "Unsure"
        bridge.schemes.stop(run["id"])
        assert run["status"] == "stopped"
    finally:
        bridge.close()


PAIR = {"name": "Mend and check", "blocks": [{"id": "a", "name": "Mender", "start": True}, {"id": "b", "name": "Checker"}],
        "links": [{"from": "a", "to": "b", "kind": "always"}]}


@pytest.mark.parametrize("state", ["starting", "running", "waiting"])
@pytest.mark.parametrize("engines", [True, False])
def test_a_stopped_run_leaves_no_chat_at_work(tmp_path, no_engine, state, engines):
    """Stopped in the seconds in which the next block's engine rises, the run left its chat "starting" for ever: nobody told it
    of the end, and it could not even be deleted."""
    app, bridge, _session = bridge_with_chat(tmp_path)
    try:
        saved = bridge.schemes.save({**PAIR, "project": str(tmp_path), "close_engines": engines})
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Mend the cart")["run"]]
        turn(bridge, run["chats"]["a"], handoff(confident=True, output="Mended."))
        chat = bridge.sessions[run["chats"]["b"]]
        assert chat["status"] == "starting"
        chat["status"] = state
        bridge.schemes.stop(run["id"])
        assert run["status"] == "stopped" and chat["status"] == "idle" and chat["id"] not in bridge.processes
        bridge.request(json.dumps({"id": "d", "method": "session_action", "args": {"id": chat["id"], "action": "delete"}}))
        assert chat["id"] not in bridge.sessions
    finally:
        bridge.close()


def test_a_deleted_scheme_works_no_more(tmp_path, no_engine):
    """Its runs went on, block after block, and the window had no Stop for them any more."""
    app, bridge, _session = bridge_with_chat(tmp_path)
    try:
        saved = bridge.schemes.save({**PAIR, "project": str(tmp_path)})
        other = bridge.schemes.save({**PAIR, "name": "Another", "project": str(tmp_path)})
        going, left = (bridge.schemes.runs[bridge.schemes.start(one["id"], "Mend the cart")["run"]] for one in (saved, other))
        refused = []
        bridge.schemes.waiting += [(saved["id"], "From outside", {"failed": refused.append}), (other["id"], "Waits on", None)]
        view = bridge.schemes.delete(saved["id"])
        assert going["status"] == "stopped" and left["status"] == "running"
        assert [row["name"] for row in view["schemes"]] == ["Another"] and all(bridge.sessions[one]["status"] == "idle" for one in going["chats"].values())
        assert refused == ["This scheme no longer exists"] and [row[1] for row in bridge.schemes.waiting] == ["Waits on"]
        turn(bridge, going["chats"]["a"], handoff(confident=True, output="Mended."))
        assert "b" not in going["chats"]  # and a late answer starts nothing
    finally:
        bridge.close()


def test_a_block_runs_with_its_own_model_generation_mcp_and_subagents(tmp_path, no_engine, monkeypatch):
    from sim_gui.services.secrets import protect
    started = {}
    original = AgentProcess.__init__

    def spy(self, session, options, directory, api_key, *rest, **more):
        started[session["id"]] = (options, api_key)
        original(self, session, options, directory, api_key, *rest, **more)
    monkeypatch.setattr(AgentProcess, "__init__", spy)
    with pytest.raises(ValueError, match="Block Writer: temperature"):
        clean_scheme({"name": "Bad", "blocks": [{"name": "Writer", "advanced": {"sampling": {"temperature": 5}}}]})
    with pytest.raises(ValueError, match="Block Writer: subagents_max"):
        clean_scheme({"name": "Bad", "blocks": [{"name": "Writer", "advanced": {"subagents_max": 50}}]})
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        values = bridge.settings.values
        values.update(sampling={"top_p": 0.9}, mcp_enabled=["github"], external_agents=[
            {"id": "cloud-fast", "name": "Cloud fast", "host": "https://openrouter.ai/api/v1", "model": "qwen3-coder",
             "api_provider": "openrouter", "reasoning": "low", "protected_key": protect("sk-block")}])
        bridge.tool_cache["builtins"] = TOOLS
        saved = bridge.schemes.save({"name": "Own", "project": str(tmp_path), "blocks": [
            {"id": "a", "name": "Writer", "start": True, "mcp": True, "subagents": True, "advanced": {
                "profile": "cloud-fast", "reasoning": "high", "sampling": {"temperature": 0.2, "top_k": ""},
                "mcp_servers": ["docs"], "mcp_tools_off": ["docs/search", "fs/read_file"], "skills": "off", "vision": "on",
                "context_tokens": "32768", "subagents_max": 4}},
            {"id": "b", "name": "Plain"}], "links": [{"from": "a", "to": "b", "kind": "always"}]})
        stored = bridge.schemes.rows()[0]["blocks"]
        assert stored[0]["advanced"]["sampling"] == {"temperature": 0.2} and stored[0]["advanced"]["context_tokens"] == 32768
        assert stored[1]["advanced"]["profile"] == "" and stored[1]["advanced"]["subagents_max"] is None
        public = bridge.schemes.public()
        assert public["profiles"] == [{"id": "cloud-fast", "name": "Cloud fast", "model": "qwen3-coder", "provider": "openrouter"}]
        assert "sk-block" not in json.dumps(public) and public["inherited"]["sampling"] == {"top_p": 0.9}
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Write the docs")["run"]]
        chat = run["chats"]["a"]
        options, key = started[chat]
        # Its own model, from Settings -> Other models, with that model's key.
        assert key == "sk-block" and options["model"] == "qwen3-coder" and options["api_provider"] == "openrouter"
        assert options["ollama_host"] == "https://openrouter.ai/api/v1" and options["model_profile"] == "cloud-fast"
        assert options["use_think"] is True and options["reasoning_effort"] == "high"  # the block's, over the profile's
        assert options["model_context_tokens"] == 32768 and options["context_auto"] is False
        assert options["skills_enabled"] is False and options["vision_enabled"] is True and options["subagents_max_concurrent"] == 4
        assert options["use_mcp"] is True and options["mcp_enabled"] == ["docs"]
        disabled = set(options["disabled_tools"])
        assert {"search", "docs__search", "fs__read_file"} <= disabled and "read_file" not in disabled  # a built-in keeps its name
        assert bridge.processes[chat].outbox[-1]["sampling"] == {"top_p": 0.9, "temperature": 0.2}
        turn(bridge, chat, handoff(confident=True, output="Docs written."))
        plain, plain_key = started[run["chats"]["b"]]
        assert "model_profile" not in plain and plain_key == bridge.settings.api_key() and plain["mcp_enabled"] == []
        assert bridge.processes[run["chats"]["b"]].outbox[-1]["sampling"] == {"top_p": 0.9}
        # A model taken out of Settings since: the run says which block needs another.
        values["external_agents"] = []
        with pytest.raises(ValueError, match="Block Writer: its model is no longer"):
            bridge.schemes.start(saved["id"], "Again")
    finally:
        bridge.close()


def test_a_renamed_server_of_tools_is_followed_by_the_schemes(tmp_path, no_engine, monkeypatch):
    monkeypatch.setenv("AGENT_SIM_HOME", str(tmp_path / "engine-home"))
    _app, bridge, _session = bridge_with_chat(tmp_path)
    try:
        config = {"transport": "stdio", "command": "npx", "args": [], "env": {}}

        def ask(**args):
            bridge.request(json.dumps({"id": "x", "method": "mcp_config", "args": {"action": "save", "config": config, **args}}))
        ask(name="docs")
        bridge.tool_cache["builtins"] = TOOLS
        blocks = [{"id": "a", "name": "Writer", "start": True, "mcp": True,
                   "advanced": {"mcp_servers": ["docs", "fs"], "mcp_tools_off": ["docs/read_file", "docs2/search"]},
                   "helpers": [{"id": "h", "name": "Reader", "kind": "subagent", "mcp": True, "mcp_servers": ["docs"]}]},
                  {"id": "b", "name": "Plain", "mcp": True}]
        saved = bridge.schemes.save({"name": "Own", "mode": "team", "project": str(tmp_path), "blocks": blocks, "links": [{"from": "a", "to": "b", "kind": "always"}]})
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Write the docs")["run"]]
        chat = bridge.sessions[run["chats"]["a"]]
        assert "docs__read_file" in chat["overrides"]["disabled_tools"]
        ask(name="papers", was="docs")
        for scheme in (bridge.schemes.rows()[0], run["scheme"]):
            block = scheme["blocks"][0]
            assert sorted(block["advanced"]["mcp_servers"]) == ["fs", "papers"] and sorted(block["advanced"]["mcp_tools_off"]) == ["docs2/search", "papers/read_file"]
            assert block["helpers"][0]["mcp_servers"] == ["papers"] and scheme["blocks"][1]["advanced"]["mcp_servers"] == []
        # The chat it works in goes on with the server, less the same tool.
        options = bridge.chosen_options(chat, {})
        assert "papers" in options["mcp_enabled"] and "docs" not in options["mcp_enabled"]
        assert "papers__read_file" in options["disabled_tools"] and "docs__read_file" not in options["disabled_tools"]
        assert options["scheme_team"]["helpers"][0]["mcp_servers"] == ["papers"]
        assert json.loads(bridge.settings.path.read_text(encoding="utf-8"))["schemes"][0]["blocks"][0]["helpers"][0]["mcp_servers"] == ["papers"]
    finally:
        bridge.close()


def test_a_scheme_being_edited_follows_a_renamed_server():
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="schemes-open"]').click()
            page.locator('#scheme-inspector [data-scheme-field="name"]').fill("Night shift")
            page.locator("#scheme-canvas .scheme-block:not(.scheme-finish) .scheme-block-head").first.click()
            page.locator('#scheme-inspector [data-scheme-field="block.mcp"]').check()
            page.locator('#scheme-inspector .scheme-advanced > summary').click()
            page.locator('#scheme-inspector [data-scheme-mcp="github"]').check()
            page.locator('#scheme-inspector [data-scheme-mcp-tool="github/create_issue"]').uncheck()
            page.evaluate("""() => { const f = window.__fixture;
              f.send('schemes', { ...f.schemes, mcp: ['hub'], mcp_tools: { hub: ['create_issue', 'list_issues'] } });
              f.send('mcp_renamed', { was: 'github', name: 'hub' }); }""")
            expect(page.locator('#scheme-inspector [data-scheme-mcp="hub"]')).to_be_checked()
            expect(page.locator('#scheme-inspector [data-scheme-mcp-tool="hub/create_issue"]')).not_to_be_checked()
            page.locator('[data-action="scheme-save"]').first.click()
            page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'scheme_save')")
            sent = page.evaluate("window.__fixture.calls.filter((call) => call.method === 'scheme_save').at(-1).args")
            own = next(block["advanced"] for block in sent["blocks"] if (block.get("advanced") or {}).get("mcp_servers"))
            assert (sent["name"], own["mcp_servers"], own["mcp_tools_off"]) == ("Night shift", ["hub"], ["hub/create_issue"])
        finally:
            browser.close()


def test_a_scheme_with_limited_tools_needs_the_tool_list(tmp_path, no_engine):
    app, bridge, _session = bridge_with_chat(tmp_path)
    try:
        bridge.tool_cache["builtins"] = []
        saved = bridge.schemes.save({"name": "Read", "project": str(tmp_path), "blocks": [{"name": "Reader", "tools": "read"}]})
        # The first time, a short-lived engine reports its tools, and the run starts then.
        waiting = bridge.schemes.start(saved["id"], "Read the code")
        assert waiting["waiting"] and not bridge.schemes.runs and bridge.probe is not None
        bridge.remember_tools({"builtins": TOOLS})
        spin_until(app, lambda: bridge.schemes.runs, timeout=5)
        run = next(iter(bridge.schemes.runs.values()))
        assert run["task"] == "Read the code" and run["status"] == "running"
        block = bridge.schemes.rows()[0]["blocks"][0]["id"]
        assert "write_file" in bridge.sessions[run["chats"][block]]["overrides"]["disabled_tools"]
        assert bridge.settings.save({"schemes": []})["schemes"]  # the Settings window's Save never drops them
    finally:
        bridge.close()


def test_checks_send_failed_work_back_and_then_the_commands_run(tmp_path, no_engine):
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        flag = tmp_path / "fixed.txt"
        check = f'python -c "import pathlib, sys; sys.exit(0 if pathlib.Path(r\'{flag}\').exists() else 3)"'
        saved = bridge.schemes.save({"name": "Fix", "project": str(tmp_path), "max_steps": 10,
            "blocks": [{"id": "code", "name": "Coder", "start": True}, {"id": "lead", "name": "Lead", "main": True}],
            "links": [{"from": "code", "to": "lead", "kind": "always"}],
            "checks": {"commands": [check], "on_fail": "code"},
            "after": {"notify": False, "git": "none", "command": "python -c \"print('deployed')\""}})
        scheme_row = bridge.schemes.rows()[0]
        assert scheme_row["after"]["commands"] == ["python -c \"print('deployed')\""]  # the older single command
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Fix the bug")["run"]]
        turn(bridge, run["chats"]["code"], handoff(confident=True, output="Patched."))
        turn(bridge, run["chats"]["lead"], handoff(done=True, output="Looks done."))
        # The check fails: the Coder gets its output, in its own conversation.
        spin_until(app, lambda: run["current_block"] == "Coder" and len(run["steps"]) == 3, timeout=20)
        assert run["status"] == "running"
        sent = bridge.processes[run["chats"]["code"]].outbox[-1]["text"]
        assert '<feedback from="the checks">' in sent and "failed" in sent
        flag.write_text("ok", encoding="utf-8")
        turn(bridge, run["chats"]["code"], handoff(confident=True, output="Really fixed."))
        turn(bridge, run["chats"]["lead"], handoff(done=True, output="Done now."))
        spin_until(app, lambda: "after" in run, timeout=20)
        assert run["status"] == "done" and run["checks"][0]["ok"]
        assert run["after"][0]["ok"] and "deployed" in run["after"][0]["output"]
    finally:
        bridge.close()


def test_the_schemes_window_keeps_changes_not_saved():
    """A click beside the window or a key for another window never closes it; closing it with
    changes not saved asks first: keep editing, close without saving, or save and close."""
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            modal, ask = page.locator(".schemes-modal"), page.locator(".schemes-modal .settings-confirm")
            # A template nobody touched is nothing to lose: the window closes at once.
            page.locator('[data-action="schemes-open"]').click()
            expect(modal).to_be_visible()
            page.locator('.schemes-modal [data-action="close-modal"]').click()
            expect(modal).to_have_count(0)

            page.locator('[data-action="schemes-open"]').click()
            name = page.locator('#scheme-inspector [data-scheme-field="name"]')
            name.fill("Night shift")
            # The backdrop, and the keys that open search, the palette, Settings and the shortcuts.
            page.mouse.click(5, 5)
            for key in ["Control+K", "Control+Shift+P", "Control+Comma", "F1"]:
                page.keyboard.press(key)
            expect(modal).to_be_visible()
            expect(page.locator(".search-modal, .palette-modal, .settings-modal, .shortcut-sheet")).to_have_count(0)
            # The close button asks; keeping on leaves the change where it was.
            blocks = page.locator("#scheme-canvas .scheme-block:not(.scheme-finish)")
            count = blocks.count()
            blocks.first.locator(".scheme-block-head").click()
            page.locator('.schemes-modal [data-action="close-modal"]').click()
            expect(ask).to_be_visible()
            page.keyboard.press("Delete")  # the question is open: the chosen block stays
            ask.locator('[data-action="scheme-close-keep"]').click()
            expect(ask).to_have_count(0)
            expect(blocks).to_have_count(count)
            page.locator("#scheme-canvas").click(position={"x": 8, "y": 8})
            expect(name).to_have_value("Night shift")
            # Escape asks too, and Escape again goes back to editing.
            page.keyboard.press("Escape")
            expect(ask).to_be_visible()
            page.keyboard.press("Escape")
            expect(ask).to_have_count(0)
            expect(modal).to_be_visible()
            # Save and close: the scheme is there when the window opens again.
            page.locator('.schemes-modal [data-action="close-modal"]').click()
            ask.locator('[data-action="scheme-close-save"]').click()
            expect(modal).to_have_count(0)
            page.locator('[data-action="schemes-open"]').click()
            expect(page.locator('#scheme-inspector [data-scheme-field="name"]')).to_have_value("Night shift")
            # Close without saving: the change is gone.
            page.locator('#scheme-inspector [data-scheme-field="name"]').fill("Day shift")
            page.locator('.schemes-modal [data-action="close-modal"]').click()
            ask.locator('[data-action="scheme-close-discard"]').click()
            expect(modal).to_have_count(0)
            page.locator('[data-action="schemes-open"]').click()
            expect(page.locator('#scheme-inspector [data-scheme-field="name"]')).to_have_value("Night shift")
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_a_scheme_is_started_by_a_webhook_made_in_its_own_panel():
    """The scheme's panel says how it starts and makes the webhook for it: the server is switched
    on with it, its address and token come with a ready example, and the start block shows it.
    What the Finish card does is told there too, one click from the card itself."""
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from sim_gui.webhooks import NAME
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            calls = lambda method: [call["args"] for call in page.evaluate("window.__fixture.calls") if call["method"] == method]  # noqa: E731
            page.locator('[data-action="schemes-open"]').click()
            hooks = page.locator("#scheme-hooks")
            # A webhook starts a saved scheme: until then the panel says so.
            expect(hooks.locator(".notice-block")).to_be_visible()
            expect(hooks.locator('[data-action="scheme-hook-add"]')).to_have_count(0)
            summary = page.locator("#scheme-inspector .scheme-summary")
            expect(summary).to_contain_text("уведомить")
            page.locator('#scheme-inspector [data-scheme-field="name"]').fill("Парсер → сервер")
            page.locator('[data-action="scheme-save"]').click()
            hooks.locator('[data-action="scheme-hook-add"]').click()
            # One click: the server on, a webhook for this scheme with a name the server takes.
            expect(hooks.locator(".scheme-hook code")).to_have_text("POST http://127.0.0.1:8787/hooks/h1")
            assert calls("webhooks_configure")[-1]["enabled"] is True
            made = calls("webhook_save")[-1]
            assert made["scheme"] and made["project"] == "" and NAME.fullmatch(made["name"])
            expect(hooks.locator(".scheme-token")).to_contain_text("tok-h1")
            expect(hooks.locator(".notice-block")).to_contain_text("Без меня")  # calls come when nobody is there
            expect(page.locator('#scheme-canvas .scheme-block:not(.scheme-finish)').first.locator(".scheme-hook-chip")).to_be_visible()
            hooks.locator('[data-action="scheme-hook-copy-python"]').click()
            page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'copy')")
            example = calls("copy")[-1]["text"]
            assert "urllib.request" in example and "http://127.0.0.1:8787/hooks/h1" in example and "Bearer tok-h1" in example
            compile(example, "example", "exec")  # the example runs as it is
            # The Finish card, from the panel.
            page.locator('[data-action="scheme-show-finish"]').click()
            expect(page.locator("#scheme-inspector .scheme-finish-title")).to_be_visible()
            expect(page.locator("#scheme-canvas .scheme-finish.selected")).to_have_count(1)
            # Every webhook, in Settings: the window closes (nothing unsaved) and Settings opens there.
            page.locator("#scheme-canvas").click(position={"x": 8, "y": 8})
            page.locator('[data-action="scheme-hook-settings"]').click()
            expect(page.locator(".schemes-modal")).to_have_count(0)
            expect(page.locator("#webhooks-root")).to_contain_text("POST http://127.0.0.1:8787/hooks/h1")
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_the_schemes_window_resizes_and_its_canvas_zooms():
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page, preload

    def wheel(page, x, y, delta, ctrl):
        # Cancelled by the canvas: a Ctrl + wheel never reaches the browser's own page zoom.
        return not page.evaluate("""([x, y, delta, ctrl]) => document.getElementById('scheme-canvas').dispatchEvent(
            new WheelEvent('wheel', {deltaY: delta, ctrlKey: ctrl, clientX: x, clientY: y, cancelable: true, bubbles: true}))""",
                                 [x, y, delta, ctrl])

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            # It opens as large as it was left, the block panel as wide.
            preload(page, layout={"schemes": {"width": 1100, "height": 700, "maximized": False, "inspector": 420}})
            page.locator('[data-action="schemes-open"]').click()
            modal = page.locator(".schemes-modal")
            expect(modal.locator(":scope > .frame-handle")).to_have_count(8)  # any edge or corner resizes it
            assert round(modal.bounding_box()["width"]) == 1100
            inspector = page.locator("#scheme-inspector")
            assert round(inspector.bounding_box()["width"]) == 420
            canvas = page.locator("#scheme-canvas")
            blocks = canvas.locator(".scheme-block:not(.scheme-finish)")
            zoom = page.locator("#scheme-zoom-value")
            # The window is narrower than the scheme here: it opens at a readable size from its start,
            # the rest a drag away, rather than shrunk until no block can be read.
            box = canvas.bounding_box()
            cards = [card.bounding_box() for card in canvas.locator(".scheme-block").all()]
            start = min(cards, key=lambda card: card["x"])
            assert box["x"] <= start["x"] and start["x"] + start["width"] <= box["x"] + box["width"]
            assert all(box["y"] <= card["y"] and card["y"] + card["height"] <= box["y"] + box["height"] for card in cards)
            expect(zoom).to_have_text("72%")
            # The Finish card stays where the blocks put it, whatever the zoom or the canvas's position.
            finish = canvas.locator(".scheme-finish")
            placed = finish.evaluate("node => node.style.left + ' ' + node.style.top")
            # Ctrl + wheel zooms around the pointer: the block under it stays under it.
            first = blocks.nth(0).bounding_box()
            x, y = first["x"] + 40, first["y"] + 30
            before = zoom.inner_text()
            assert wheel(page, x, y, -400, True)
            expect(zoom).not_to_have_text(before)
            after = blocks.nth(0).bounding_box()
            assert after["width"] > first["width"] * 1.3
            assert after["x"] <= x <= after["x"] + after["width"] and after["y"] <= y <= after["y"] + after["height"]
            # The wheel alone moves the scheme.
            top = blocks.nth(0).bounding_box()["y"]
            assert wheel(page, x, y, 100, False)
            assert abs(blocks.nth(0).bounding_box()["y"] - (top - 100)) < 1
            # The buttons in the corner; Ctrl + 0 is the scheme's actual size, not the page's.
            page.locator('[data-action="scheme-zoom-reset"]').click()
            expect(zoom).to_have_text("100%")
            page.locator('[data-action="scheme-zoom-out"]').click()
            expect(zoom).to_have_text("83%")
            page.keyboard.press("Control+0")
            expect(zoom).to_have_text("100%")
            page.locator('[data-action="scheme-zoom-out"]').click()
            page.locator('[data-action="scheme-zoom-fit"]').click()
            for index in range(3):
                inside = blocks.nth(index).bounding_box()
                box = canvas.bounding_box()
                assert box["x"] <= inside["x"] and inside["x"] + inside["width"] <= box["x"] + box["width"]
            assert finish.evaluate("node => node.style.left + ' ' + node.style.top") == placed
            # A block added from the menu lands where the right-click was, at any zoom.
            page.locator('[data-action="scheme-zoom-out"]').click()
            box = canvas.bounding_box()
            spot = (box["x"] + 160, box["y"] + box["height"] - 140)
            page.mouse.click(*spot, button="right")
            page.locator('.scheme-menu [data-action="scheme-menu-add"]').click()
            expect(blocks).to_have_count(4)
            added = blocks.nth(3).bounding_box()
            assert abs(added["x"] + added["width"] / 2 - spot[0]) < 3
            # The divider: dragged to the left, the block panel grows, and its width is kept.
            splitter = page.locator("#scheme-splitter").bounding_box()
            page.mouse.move(splitter["x"] + 3, splitter["y"] + 200)
            page.mouse.down()
            page.mouse.move(splitter["x"] - 117, splitter["y"] + 200, steps=6)
            page.mouse.up()
            assert abs(inspector.bounding_box()["width"] - 540) < 3
            saved = [call["args"] for call in page.evaluate("window.__fixture.calls") if call["method"] == "layout"]
            assert saved[-1]["key"] == "schemes" and abs(saved[-1]["value"]["inspector"] - 540) < 3
            page.locator('[data-action="scheme-maximize"]').click()
            expect(modal).to_have_class(re.compile("maximized"))
            saved = [call["args"] for call in page.evaluate("window.__fixture.calls") if call["method"] == "layout"]
            assert saved[-1]["value"]["maximized"] is True and abs(saved[-1]["value"]["inspector"] - 540) < 3
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_a_scheme_is_drawn_linked_and_run_from_its_canvas():
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page
    from test_console_stats_page import wait_call

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="schemes-open"]').click()
            canvas = page.locator("#scheme-canvas")
            blocks = canvas.locator(".scheme-block:not(.scheme-finish)")
            expect(blocks).to_have_count(3)  # the Plan -> Code -> Review template
            expect(canvas.locator(".scheme-link[data-link]")).to_have_count(2)
            expect(blocks.nth(2)).to_contain_text("главный")
            # The Finish card: what counts as done, in plain sight, joined to the main block.
            finish = canvas.locator(".scheme-finish")
            expect(finish).to_contain_text("ревьюеру больше нечего исправлять")
            expect(canvas.locator(".scheme-link.done")).to_have_count(1)
            # The permission modes by their names, not their translation keys.
            expect(page.locator('#scheme-inspector [data-scheme-field="permission_mode"] option').first).to_have_text(
                "Принимать правки, спрашивать команды")
            # A link back from the Reviewer to the Planner, drawn by dragging its dot.
            port = blocks.nth(2).locator(".scheme-port.out").bounding_box()
            target = blocks.nth(0).bounding_box()
            page.mouse.move(port["x"] + port["width"] / 2, port["y"] + port["height"] / 2)
            page.mouse.down()
            page.mouse.move(target["x"] + 60, target["y"] + 50, steps=8)
            page.mouse.up()
            expect(canvas.locator(".scheme-link[data-link]")).to_have_count(3)
            inspector = page.locator("#scheme-inspector")
            kind = inspector.locator('[data-scheme-field="link.kind"]')
            kind.select_option("unsure")
            # The template's words fill the condition; changing them makes it the user's own.
            words = inspector.locator('[data-scheme-field="link.words"]')
            expect(words).to_have_value("Когда чего-то не хватает, что-то сломано или неясно и нужен ещё один круг.")
            expect(inspector).to_contain_text("Это слова шаблона")
            words.fill("Ревьюер нашёл дыру в плане")
            expect(kind).to_have_value("decide")
            expect(inspector).to_contain_text("Напиши простыми словами")
            expect(canvas.locator(".scheme-link[data-link]").nth(2)).to_contain_text("“Ревьюер нашёл дыру в плане”")
            expect(canvas.locator("[data-link-label]").nth(2)).to_have_text("3. “Ревьюер нашёл дыру в плане”")
            # The link back goes round the blocks, and each link's words stay on their own line in sight.
            assert_lines_and_words_clear(canvas_layout(page))
            inspector.locator('[data-scheme-field="link.context"]').select_option("fresh")
            # A block's tools: only the chosen ones.
            blocks.nth(1).locator(".scheme-block-head").click()
            inspector.locator('[data-scheme-field="block.tools"]').select_option("chosen")
            inspector.locator('[data-scheme-tool="read_file"]').check()
            # The list keeps its rows when the panel is short and scrolls: it is never squeezed flat.
            page.set_viewport_size({"width": 1280, "height": 560})
            listed = inspector.locator(".scheme-tool-list").first
            expect(listed.locator("label")).to_have_count(2)
            assert listed.bounding_box()["height"] >= listed.locator("label").first.bounding_box()["height"] * 2
            page.set_viewport_size({"width": 1440, "height": 940})
            # Its advanced settings: folded until wanted, then the block's own model and the rest.
            advanced = inspector.locator(".scheme-advanced")
            expect(advanced).not_to_have_attribute("open", "")
            advanced.locator("summary").click()
            inspector.locator('[data-scheme-field="adv.profile"]').select_option("cloud-fast")
            expect(inspector.locator('[data-scheme-field="block.model"]')).to_have_attribute("placeholder", "qwen3-coder")
            inspector.locator('[data-scheme-field="adv.reasoning"]').select_option("high")
            temperature = inspector.locator('[data-scheme-field="adv.sampling.temperature"]')
            expect(temperature).to_have_attribute("placeholder", "0.7")  # what it inherits
            temperature.fill("0.2")
            inspector.locator('[data-scheme-field="adv.context_tokens"]').fill("32768")
            inspector.locator('[data-scheme-field="adv.skills"]').select_option("off")
            inspector.locator('[data-scheme-field="block.mcp"]').check()
            expect(advanced).to_have_attribute("open", "")  # still open after the form is drawn anew
            inspector.locator('[data-scheme-mcp="github"]').check()
            inspector.locator('[data-scheme-mcp-tool="github/create_issue"]').uncheck()
            expect(inspector.locator(".scheme-mcp").nth(1)).to_contain_text("поработает в чате")
            inspector.locator('[data-scheme-field="adv.subagents_max"]').fill("4")
            expect(blocks.nth(1)).to_contain_text("Cloud fast")
            # The checks and what happens after, on the Finish card.
            finish.locator(".scheme-block-head").click()
            inspector.locator('[data-scheme-field="done_when"]').fill("All tests pass")
            # The checks are optional: folded until wanted.
            optional = inspector.locator(".scheme-optional")
            expect(optional).to_contain_text("необязательно")
            expect(optional.locator('[data-scheme-field="checks.commands"]')).to_be_hidden()
            optional.locator("summary").click()
            inspector.locator('[data-scheme-field="checks.commands"]').fill("pytest -q\nnpm run build")
            inspector.locator('[data-scheme-field="checks.on_fail"]').select_option(label="вернуть блоку Программист с выводом")
            inspector.locator('[data-scheme-field="after.commands"]').fill("python deploy.py")
            expect(finish).to_contain_text("All tests pass")
            expect(finish).to_contain_text("Проверки: 2")
            page.locator("#scheme-task").fill("Add a search box")
            page.locator('[data-action="scheme-run"]').click()
            saved = wait_call(page, "scheme_save")
            assert len(saved["blocks"]) == 3 and saved["blocks"][1]["tools"] == "chosen" and saved["blocks"][1]["tool_list"] == ["read_file"]
            own = saved["blocks"][1]["advanced"]
            assert own["profile"] == "cloud-fast" and own["reasoning"] == "high" and own["sampling"] == {"temperature": 0.2}
            assert own["context_tokens"] == 32768 and own["skills"] == "off" and own["subagents_max"] == 4
            assert own["mcp_servers"] == ["github"] and own["mcp_tools_off"] == ["github/create_issue"] and saved["blocks"][1]["mcp"]
            assert saved["done_when"] == "All tests pass" and saved["checks"]["commands"] == ["pytest -q", "npm run build"]
            assert saved["checks"]["on_fail"] == saved["blocks"][1]["id"] and saved["after"]["commands"] == ["python deploy.py"]
            back = saved["links"][-1]
            assert back["kind"] == "decide" and back["text"] == "Ревьюер нашёл дыру в плане" and back["context"] == "fresh"
            assert back["from"] == saved["blocks"][2]["id"] and back["to"] == saved["blocks"][0]["id"]
            run = wait_call(page, "scheme_run")
            assert run == {"id": "s1", "task": "Add a search box"}
            expect(page.locator(".scheme-live")).to_contain_text("Add a search box")
            expect(blocks.nth(0)).to_have_class(re.compile("running"))
            # Moving a block by its head moves it, and its links follow.
            head = blocks.nth(0).locator(".scheme-block-head").bounding_box()
            page.mouse.move(head["x"] + 20, head["y"] + 8)
            page.mouse.down()
            page.mouse.move(head["x"] + 20, head["y"] + 220, steps=6)
            page.mouse.up()
            assert blocks.nth(0).bounding_box()["y"] > head["y"] + 150
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def canvas_layout(page):
    """The blocks, every line as points along it, and every link's words, as the canvas drew them."""
    return page.evaluate("""() => {
      const boxes = [...document.querySelectorAll('#scheme-blocks [data-block]')].map((node) => ({
        id: node.dataset.block, x: node.offsetLeft, y: node.offsetTop, w: node.offsetWidth, h: node.offsetHeight }));
      const lines = [...document.querySelectorAll('#scheme-links .scheme-link')].map((group) => {
        const line = group.querySelector('.line'), total = line.getTotalLength(), points = [];
        for (let at = 0; at <= total; at += 2) {
          const point = line.getPointAtLength(at);
          points.push({ x: point.x, y: point.y });
        }
        return { id: group.dataset.link || 'done:' + group.dataset.done, points };
      });
      const words = [...document.querySelectorAll('#scheme-words .scheme-link-label')].map((group) => {
        const text = group.querySelector('text'), box = text.getBBox();
        return { id: group.dataset.linkLabel || 'done:' + group.dataset.done, text: text.textContent,
          at: { x: Number(text.getAttribute('x')), y: Number(text.getAttribute('y')) },
          box: { x: box.x, y: box.y, w: box.width, h: box.height } };
      });
      const blocks = document.getElementById('scheme-blocks'), layer = document.getElementById('scheme-words');
      return { boxes, lines, words, above: !!layer && !!(blocks.compareDocumentPosition(layer) & Node.DOCUMENT_POSITION_FOLLOWING) };
    }""")


def assert_lines_and_words_clear(layout):
    """No line runs under a block; each link's words sit on their own line, in sight: over the blocks,
    clear of each other, and off the blocks. Words longer than the gap between two blocks side by
    side can only sit centred in it, over the blocks' edges by a few pixels (the system's font sets
    how wide they are); never further in, as when a block covered them."""
    def inside(point, box):
        return box["x"] + 2 < point["x"] < box["x"] + box["w"] - 2 and box["y"] + 2 < point["y"] < box["y"] + box["h"] - 2

    def overlap(one, other):
        return (one["x"] < other["x"] + other["w"] and other["x"] < one["x"] + one["w"]
                and one["y"] < other["y"] + other["h"] and other["y"] < one["y"] + one["h"])

    def into(one, other):
        # How far one box reaches into the other: the smaller side of what they share.
        wide = min(one["x"] + one["w"], other["x"] + other["w"]) - max(one["x"], other["x"])
        tall = min(one["y"] + one["h"], other["y"] + other["h"]) - max(one["y"], other["y"])
        return max(0, min(wide, tall))

    for line in layout["lines"]:
        under = [box["id"] for box in layout["boxes"] if any(inside(point, box) for point in line["points"])]
        assert not under, f"the line {line['id']} runs under {under}"
    words = layout["words"]
    assert layout["above"] and len(words) == len(layout["lines"]), layout["words"]
    for index, word in enumerate(words):
        assert not [box["id"] for box in layout["boxes"] if into(word["box"], box) > 6], word
        assert not [other["text"] for other in words[index + 1:] if overlap(word["box"], other["box"])], word
        line = next(row for row in layout["lines"] if row["id"] == word["id"])
        assert min(math.hypot(point["x"] - word["at"]["x"], point["y"] - word["at"]["y"]) for point in line["points"]) < 3, word


def test_lines_go_round_the_blocks_and_their_words_stay_in_sight():
    # Two blocks linked both ways, one under the other and then apart on a slant: no line runs under
    # a block and hides how the work gets there.
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="schemes-open"]').click()
            expect(page.locator("#scheme-canvas .scheme-block")).to_have_count(4)
            page.keyboard.press("Escape")  # the template, not touched: nothing to lose
            expect(page.locator(".schemes-modal")).to_have_count(0)
            for planner, coder in (((40, 40), (46, 186)), ((330, 40), (40, 330)), ((40, 330), (330, 40))):
                page.evaluate("""([planner, coder]) => {
                  const block = (id, name, [x, y], extra) => ({ id, name, prompt: 'Ты делаешь.', x, y, start: false, main: false,
                    tools: 'all', tool_list: [], mcp: false, subagents: false, model: '', permission_mode: '', ...extra });
                  window.__fixture.schemes.schemes = [{ id: 's1', name: 'Два блока', project: '', done_when: 'Готово',
                    max_steps: 20, permission_mode: 'acceptEdits', close_engines: true, finish: { x: 0, y: 0 },
                    after: { notify: true, git: 'none', commands: [] }, checks: { commands: [], on_fail: 'stop' },
                    blocks: [block('p', 'Планировщик', planner, { start: true, tools: 'read' }),
                             block('c', 'Программист', coder, { main: true, subagents: true })],
                    links: [{ id: 'l1', from: 'p', to: 'c', kind: 'confident', text: '', context: 'keep' },
                            { id: 'l2', from: 'c', to: 'p', kind: 'decide', text: 'Для дополнительной оценки планировщика', context: 'keep' }] }];
                }""", [list(planner), list(coder)])
                page.locator('[data-action="schemes-open"]').click()
                expect(page.locator("#scheme-canvas .scheme-link[data-link]")).to_have_count(2)
                assert_lines_and_words_clear(canvas_layout(page))
                page.keyboard.press("Escape")
                expect(page.locator(".schemes-modal")).to_have_count(0)
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


@pytest.mark.parametrize("words", ["The plan names the files to change, and each step is small", "计划写明了要改哪些文件，而且每一步都很小，可以单独检查，不需要再问别人，也不会影响其他模块"])
def test_a_long_condition_between_two_blocks_covers_neither(words):
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="schemes-open"]').click()
            expect(page.locator("#scheme-canvas .scheme-block")).to_have_count(4)
            page.locator("#scheme-canvas .scheme-link[data-link] .hit").first.dispatch_event("pointerdown")
            page.locator("#scheme-canvas .scheme-link[data-link] .hit").first.dispatch_event("click")
            page.locator('[data-scheme-field="link.words"]').fill(words)
            shown = page.locator("#scheme-words .scheme-link-label text").first
            expect(shown).to_contain_text(words[:20])
            # Where the letters come with the app, they are read now, and the words are placed anew once they are there.
            page.evaluate("() => document.fonts.ready.then(() => new Promise((done) => setTimeout(done, 100)))")
            layout = canvas_layout(page)
            assert_lines_and_words_clear(layout)
            long = next(row for row in layout["words"] if words[:20] in row["text"])
            assert long["text"].endswith("…”") or long["text"].endswith("…")
            for box in layout["boxes"]:
                assert long["box"]["x"] >= box["x"] + box["w"] - 3 or long["box"]["x"] + long["box"]["w"] <= box["x"] + 3 \
                    or long["box"]["y"] >= box["y"] + box["h"] or long["box"]["y"] + long["box"]["h"] <= box["y"], (long, box)
            assert 2 <= shown.locator("tspan").count() <= 3
        finally:
            browser.close()


def test_words_are_placed_anew_once_their_font_is_read():
    """A font of the page is read when it is first drawn, after the words were measured with another: a reading font, the letters of a bare Linux."""
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="schemes-open"]').click()
            expect(page.locator("#scheme-canvas .scheme-block")).to_have_count(4)
            page.locator("#scheme-canvas .scheme-link[data-link] .hit").first.dispatch_event("pointerdown")
            page.locator("#scheme-canvas .scheme-link[data-link] .hit").first.dispatch_event("click")
            page.locator('[data-scheme-field="link.words"]').fill("Every file is named in it")
            lines = page.locator("#scheme-words .scheme-link-label text").first.locator("tspan")
            before = lines.count()
            page.evaluate("""() => { const wide = new FontFace('Workroom letters', 'url("fonts/OpenDyslexic-Bold.woff2")', { sizeAdjust: '140%' });
              document.fonts.add(wide); return wide.loaded.then(() => new Promise((done) => setTimeout(done, 300))); }""")
            assert_lines_and_words_clear(canvas_layout(page))
            assert lines.count() > before
        finally:
            browser.close()


def test_a_run_started_elsewhere_shows_in_the_open_window():
    # A webhook or a schedule starts the scheme while its window is open: the run shows at once.
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="schemes-open"]').click()
            save = page.locator('[data-action="scheme-save"]')
            expect(save).to_contain_text("•")  # the template, not saved yet
            save.click()
            # Saved: the window edits the scheme under its saved id, which the run will name.
            expect(save).not_to_contain_text("•")
            canvas = page.locator("#scheme-canvas")
            expect(page.locator("#scheme-runs .scheme-run")).to_have_count(0)
            page.evaluate("""() => {
              const view = window.__fixture.schemes, scheme = view.schemes[0], block = scheme.blocks[0];
              view.runs.push({ id: "r-hook", scheme_id: scheme.id, name: scheme.name, task: "The parser crashed on the server",
                status: "running", chat: "fixture-session", current_block: block.name, started: 1, finished: null, result: "",
                reason: "", steps: [{ block: block.id, name: block.name, chat: "fixture-session", status: "running",
                confident: null, route: "", summary: "" }] });
              window.__fixture.send("schemes", JSON.parse(JSON.stringify(view)));
            }""")
            expect(canvas.locator(".scheme-block.running")).to_have_count(1)
            expect(page.locator("#scheme-runs .scheme-live")).to_contain_text("The parser crashed on the server")
            # Deleting it now says that it works, and that the run ends with it; a scheme at rest is only asked about.
            delete, asked = page.locator('[data-action="scheme-delete"]'), page.locator(".settings-confirm")
            delete.click()
            expect(asked).to_contain_text("Сейчас она работает")
            expect(asked.locator("button", has_text="Остановить и удалить")).to_be_visible()
            page.keyboard.press("Escape")
            page.evaluate("() => { const view = window.__fixture.schemes; view.runs[0].finished = 2; view.runs[0].status = 'done'; window.__fixture.send('schemes', JSON.parse(JSON.stringify(view))); }")
            expect(page.locator("#scheme-runs .scheme-live")).to_have_count(0)
            delete.click()
            expect(asked).not_to_contain_text("Сейчас она работает")
            expect(asked.locator("button", has_text="Удалить")).to_be_visible()
            page.keyboard.press("Escape")
            # With the window closed, the event changes nothing.
            page.keyboard.press("Escape")
            page.evaluate("window.__fixture.send('schemes', JSON.parse(JSON.stringify(window.__fixture.schemes)))")
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_the_schemes_own_checks_count_for_its_blocks_edits(tmp_path, no_engine):
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        saved = bridge.schemes.save({"name": "Checked", "project": str(tmp_path), "blocks": [{"id": "code", "name": "Coder", "start": True, "main": True}]})
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Ship it")["run"]]
        facts = {"state": "unchecked", "also": [], "edits": [], "checks": [], "check": None, "running": []}
        bridge.sessions[run["chats"]["code"]]["messages"].append({"id": "a", "role": "assistant", "blocks": [], "facts": facts})
        said = lambda: {block: row["level"] for block, row in bridge.schemes.facts_of(run).items()}
        assert said() == {"code": "warn"}
        run["checks"] = [{"step": "pytest", "ok": True}, {"step": "build", "ok": False}]
        assert said() == {"code": "warn"}
        run["checks"] = [{"step": "pytest", "ok": True}]
        assert said() == {}
        facts["also"] = ["cut"]  # what a check cannot settle stays
        assert said() == {"code": "bad"}
    finally:
        bridge.close()


def test_only_the_main_blocks_done_finishes_the_scheme(tmp_path, no_engine):
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        saved = bridge.schemes.save({"name": "Strict", "project": str(tmp_path), "max_steps": 10,
            "blocks": [{"id": "code", "name": "Coder", "start": True}, {"id": "lead", "name": "Lead", "main": True}],
            "links": [{"from": "code", "to": "lead", "kind": "always"}]})
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Ship it")["run"]]
        turn(bridge, run["chats"]["code"], handoff(confident=True, output="Patched."))
        # Sure of its review, but not done and no block named: the work goes back to the Coder.
        turn(bridge, run["chats"]["lead"], handoff(confident=True, done=False, feedback="Add the test."))
        assert run["status"] == "running" and run["current_block"] == "Coder"
        assert "Add the test." in bridge.processes[run["chats"]["code"]].outbox[-1]["text"]
        turn(bridge, run["chats"]["code"], handoff(confident=True, output="Test added."))
        turn(bridge, run["chats"]["lead"], handoff(done=True, output="Shipped."))
        assert run["status"] == "done"

        # The main block is where it starts: nobody to send the work back to, so the run stops.
        alone = bridge.schemes.save({"name": "Alone", "project": str(tmp_path), "blocks": [{"id": "m", "name": "Lead", "main": True}]})
        run = bridge.schemes.runs[bridge.schemes.start(alone["id"], "Think")["run"]]
        turn(bridge, run["chats"]["m"], handoff(confident=True, done=False, output="Not yet."))
        assert run["status"] == "failed" and "no block to send it back to" in run["reason"]
    finally:
        bridge.close()


def test_the_canvas_has_a_right_click_menu_and_asks_before_deleting():
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="schemes-open"]').click()
            canvas = page.locator("#scheme-canvas")
            blocks = canvas.locator(".scheme-block:not(.scheme-finish)")
            expect(blocks).to_have_count(3)
            box = canvas.bounding_box()
            page.mouse.click(box["x"] + 200, box["y"] + box["height"] - 120, button="right")
            menu = page.locator(".scheme-menu")
            expect(menu).to_contain_text("Добавить блок здесь")
            menu.locator('[data-action="scheme-menu-add"]').click()
            expect(blocks).to_have_count(4)
            expect(menu).to_have_count(0)
            # Right-click on a block: its menu; a "no" to the question keeps it.
            blocks.nth(1).locator("p").click(button="right")
            expect(menu).to_contain_text("Сделать главным")
            menu.locator('[data-action="scheme-remove"]').click()
            question = page.locator(".schemes-modal .settings-confirm")
            expect(question).to_contain_text("Программист")
            question.locator('[data-confirm="no"]').click()
            expect(question).to_have_count(0)
            expect(blocks).to_have_count(4)
            blocks.nth(1).locator("p").click(button="right")
            menu.locator('[data-action="scheme-remove"]').click()
            question.locator('[data-confirm="yes"]').click()
            expect(blocks).to_have_count(3)
            expect(canvas.locator(".scheme-link[data-link]")).to_have_count(0)  # its two links went with it
            # Delete on the keyboard asks too, but not from a list of the block's form.
            blocks.nth(0).locator(".scheme-block-head").click()
            page.locator(".schemes-modal .inline-select-trigger").first.focus()
            page.keyboard.press("Delete")
            expect(question).to_have_count(0)
            page.evaluate("document.activeElement.blur()")
            page.keyboard.press("Delete")
            question.locator('[data-confirm="yes"]').click()
            expect(blocks).to_have_count(2)
            # The main block's form has no button that only opens the Finish card.
            blocks.nth(0).locator(".scheme-block-head").click()
            expect(page.locator('#scheme-inspector [data-action="scheme-finish"]')).to_have_count(0)
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_a_block_with_a_long_name_can_be_copied_again_and_again():
    """The copy's number was cut off with the end of its name: the same name again, for ever, and the page stood."""
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        page.set_default_timeout(10_000)
        page.locator('[data-action="schemes-open"]').click()
        page.locator('[data-action="scheme-new"][data-kind="empty"]').click()
        head = page.locator(".scheme-block:not(.scheme-finish) .scheme-block-head")
        head.first.click()
        page.locator('[data-scheme-field="block.name"]').fill("Б" * 40)
        for number in range(11):
            head.first.click(button="right")
            page.locator('[data-action="scheme-menu-duplicate"]').click(no_wait_after=True)
            expect(head).to_have_count(number + 2)
        names = page.locator(".scheme-block:not(.scheme-finish) strong").all_inner_texts()
        assert len(set(names)) == 12 and max(map(len, names)) <= 40, names
        browser.close()


def test_a_blocks_question_goes_to_the_block_before_it_then_to_the_user(tmp_path, no_engine, monkeypatch):
    written, asked = [], []
    monkeypatch.setattr(AgentProcess, "write", lambda self, command: written.append(command))
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        monkeypatch.setattr(bridge, "question_to_user", lambda session, payload: asked.append((session["id"], payload["id"])))
        saved = bridge.schemes.save({"name": "Ask", "project": str(tmp_path), "blocks": [
            {"id": "plan", "name": "Planner", "start": True}, {"id": "code", "name": "Coder"},
            {"id": "review", "name": "Reviewer", "asks": "user"}],
            "links": [{"from": "plan", "to": "code", "kind": "always"}, {"from": "code", "to": "review", "kind": "always"},
                      {"from": "code", "to": "review", "kind": "confident"}]})
        stored = bridge.schemes.rows()[0]
        assert [(row["from"], row["to"], row["kind"]) for row in stored["links"]] == [("plan", "code", "always"), ("code", "review", "always")]
        assert [row["asks"] for row in stored["blocks"]] == ["sender", "sender", "user"]
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Add --align")["run"]]
        planner = run["chats"]["plan"]
        turn(bridge, planner, handoff(confident=True, output="Plan: change render()."))
        coder = run["chats"]["code"]
        # The coder asks: the planner answers in its own chat, and the answer goes back to the coder.
        bridge.receive(coder, {"type": "question", "payload": {"id": "q1", "kind": "text", "message": "Which file holds render()?"}})
        first = bridge.processes[planner].outbox[0]["system_prompt"]
        sent = bridge.processes[planner].outbox[-1]["text"]
        assert 'the block "Coder" you handed your work to asks you' in sent and "Which file holds render()?" in sent and not asked
        # The planner answers with the system prompt of its own turn: the model server's cache holds.
        assert bridge.processes[planner].outbox[-1]["system_prompt"] == first
        turn(bridge, planner, 'csv2md/table.py holds render().\n<handoff>{"confident": true, "output": "table.py"}</handoff>')
        assert {"type": "answer", "id": "q1", "value": "csv2md/table.py holds render()."} in written
        assert run["current_block"] == "Coder" and run["status"] == "running"  # the answer did not move the scheme on
        # What the planner does not know comes to the user.
        bridge.receive(coder, {"type": "question", "payload": {"id": "q2", "kind": "text", "message": "Keep the old flag?"}})
        turn(bridge, planner, "ASK_USER")
        assert asked == [(coder, "q2")]
        # The reviewer's questions go straight to the user.
        turn(bridge, coder, handoff(confident=True, output="Done."))
        reviewer = run["chats"]["review"]
        bridge.receive(reviewer, {"type": "question", "payload": {"id": "q3", "kind": "text", "message": "Is a test needed?"}})
        assert asked[-1] == (reviewer, "q3")
    finally:
        bridge.close()


def test_ask_previous_block_answers_the_tool_or_sends_it_to_the_user(tmp_path, no_engine, monkeypatch):
    written = []
    monkeypatch.setattr(AgentProcess, "write", lambda self, command: written.append(command))
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        saved = bridge.schemes.save({"name": "Ask", "project": str(tmp_path), "blocks": [
            {"id": "plan", "name": "Planner", "start": True}, {"id": "code", "name": "Coder"},
            {"id": "review", "name": "Reviewer", "asks": "user"}],
            "links": [{"from": "plan", "to": "code", "kind": "always"}, {"from": "code", "to": "review", "kind": "always"}]})
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Add --align")["run"]]
        planner = run["chats"]["plan"]
        assert bridge.sessions[planner]["overrides"]["scheme_block"] is True  # its chat gets ask_previous_block
        assert "ask_previous_block" in bridge.processes[planner].outbox[-1]["system_prompt"]
        turn(bridge, planner, handoff(confident=True, output="Plan."))
        coder = run["chats"]["code"]
        bridge.receive(coder, {"type": "scheme_ask", "payload": {"id": "t1", "question": "Centred columns too?"}})
        assert "Centred columns too?" in bridge.processes[planner].outbox[-1]["text"]
        turn(bridge, planner, "Only l and r for now.")
        assert {"type": "answer", "id": "t1", "value": {"answer": "Only l and r for now."}} in written
        bridge.receive(coder, {"type": "scheme_ask", "payload": {"id": "t2", "question": "Which release is it for?"}})
        turn(bridge, planner, "ASK_USER")
        assert {"type": "answer", "id": "t2", "value": {"ask_user": True}} in written  # the tool asks the user
        turn(bridge, coder, handoff(confident=True, output="Done."))
        reviewer = run["chats"]["review"]
        bridge.receive(reviewer, {"type": "scheme_ask", "payload": {"id": "t3", "question": "Is a test needed?"}})
        assert {"type": "answer", "id": "t3", "value": {"ask_user": True}} in written  # its questions go to the user
    finally:
        bridge.close()


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
@pytest.mark.parametrize("slots,cause", [("own", "turn"), ("shared", "")])
def test_a_blocks_answer_to_a_question_says_why_the_server_read_anew(tmp_path, api, slots, cause):  # noqa: F811
    """The block asked answers in its own chat, after a turn with a tool call. With "Do not shrink
    the context between messages" off, only that turn's answer stays in its history, so the new
    request no longer has the tool call: its answer says so. With one slot for every chat, the
    asking block's turn took the server's cache meanwhile: it says that."""
    held = {}

    def usage(request):
        # A llama.cpp server holds the prompt before: this chat's (a slot of its own) or any chat's.
        messages = request["messages"]
        parts = [json.dumps(part, sort_keys=True, ensure_ascii=False)
                 for part in [messages[0], request.get("tools") or [], *messages[1:]]]
        key = parts[0] if slots == "own" else "one"
        cached = 0
        for old, new in zip(held.get(key, []), parts):
            if old != new:
                break
            cached += len(new) // 4
        held[key] = parts
        total = sum(len(part) // 4 for part in parts)
        return {"prompt_tokens": total, "completion_tokens": 10,
                "prompt_tokens_details": {"cached_tokens": min(cached, total - 1)}}

    def moves(messages):
        last = max(index for index, message in enumerate(messages) if message.get("role") == "user")
        if any(message.get("role") == "tool" for message in messages[last:]) or "asks you]" in str(messages[last].get("content")):
            return None  # the answer
        if 'block "Researcher"' in str(messages[0].get("content")):
            return "read_file", {"path": "notes.txt"}
        return "ask_previous_block", {"question": "Which file holds the notes?"}

    api.usage, api.main_script = usage, moves
    project = tmp_path / "project"
    project.mkdir()
    (project / "notes.txt").write_text("The notes.\n", encoding="utf-8")
    app, bridge, _session = bridge_with_chat(tmp_path, {
        "language": "en", "mode": "agent", "model": "desktop-fixture", "planning_enabled": False, "keep_turn_tools": False,
        "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp"})
    try:
        saved = bridge.schemes.save({"name": "Notes", "project": str(project), "permission_mode": "bypassPermissions",
                                     "blocks": [{"id": "research", "name": "Researcher", "start": True, "prompt": "You research."},
                                                {"id": "code", "name": "Coder", "prompt": "You write code."}],
                                     "links": [{"from": "research", "to": "code", "kind": "always"}]})
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Read the notes")["run"]]
        spin_until(app, lambda: run["status"] != "running", timeout=120)
        researcher = bridge.sessions[run["chats"]["research"]]
        answers = [message for message in researcher["messages"] if message["role"] == "assistant"]
        assert len(answers) == 2  # its own turn, then its answer to the coder
        assert answers[-1]["usage"]["cache"]["cause"] == cause
    finally:
        bridge.close()


def test_an_unattended_scheme_never_waits_for_the_user(tmp_path, no_engine, monkeypatch):
    written, asked = [], []
    monkeypatch.setattr(AgentProcess, "write", lambda self, command: written.append(command))
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        monkeypatch.setattr(bridge, "question_to_user", lambda session, payload: asked.append(payload["id"]))
        saved = bridge.schemes.save({"name": "Night", "project": str(tmp_path), "unattended": True, "blocks": [
            {"id": "plan", "name": "Planner", "start": True}, {"id": "code", "name": "Coder", "asks": "user"}],
            "links": [{"from": "plan", "to": "code", "kind": "always"}]})
        assert bridge.schemes.rows()[0]["unattended"] is True
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Fix the scraper")["run"]]
        planner = run["chats"]["plan"]
        # The start block has nobody before it: it decides itself, through its tool or an MCP ask_user.
        bridge.receive(planner, {"type": "scheme_ask", "payload": {"id": "t1", "question": "Which site version?"}})
        reply = next(row for row in written if row.get("id") == "t1")["value"]
        assert reply["answer"].startswith("Nobody can answer now")
        bridge.receive(planner, {"type": "question", "payload": {"id": "q1", "kind": "text", "message": "Which version?"}})
        assert next(row for row in written if row.get("id") == "q1")["value"].startswith("Nobody can answer now")
        assert not asked
        # Approvals still follow the permission mode: they come to the user.
        bridge.receive(planner, {"type": "question", "payload": {"id": "q2", "kind": "tool_confirm", "message": "Run?"}})
        assert asked == ["q2"]
    finally:
        bridge.close()
