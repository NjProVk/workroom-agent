"""Webhooks: the agent started from outside, the steps after it, and approvals answered by a
server through the app's own webhook server."""
from __future__ import annotations

import json
import socket
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from sim_gui.engine.process import AgentProcess
from test_channels import Recorder, body, server  # noqa: F401 (fixture)
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def call(app, url, data=None, token="", method=None):
    """An HTTP request from another thread while the Qt loop answers it, as a real caller would."""
    result = {}

    def run():
        request = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                         method=method or ("POST" if data is not None else "GET"),
                                         headers={"Content-Type": "application/json",
                                                  **({"Authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                result.update(status=response.status, body=json.loads(response.read()))
        except urllib.error.HTTPError as exc:
            result.update(status=exc.code, body=json.loads(exc.read()))
    threading.Thread(target=run, daemon=True).start()
    spin_until(app, lambda: "status" in result, timeout=25)
    return result["status"], result["body"]


@pytest.fixture
def no_engine(monkeypatch):
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, check=True).stdout


def test_a_webhook_starts_a_chat_and_commits_what_the_agent_did(tmp_path, no_engine):
    project = tmp_path / "parser"
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    git(project, "config", "user.email", "test@example.org")
    git(project, "config", "user.name", "Test")
    (project / "parser.py").write_text("SELECTOR = '.price'\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "first")
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        port = free_port()
        bridge.webhooks.configure({"enabled": True, "host": "127.0.0.1", "port": port})
        made = bridge.webhooks.save({"name": "Parser repair", "project": str(project), "git": "commit",
                                     "instructions": "Fix the selectors, run the parser once.", "permission_mode": "bypassPermissions",
                                     "after_command": "python -c \"print('parser ran')\"", "close_engine": True})
        token, hook = made["token"], made["hooks"][0]
        assert hook["url"] == f"http://127.0.0.1:{port}/hooks/{hook['id']}" and "token" not in bridge.webhooks.public()
        assert token not in json.dumps(bridge.settings.public())

        status, answer = call(app, hook["url"], {"message": "x"}, token="wrong")
        assert status == 404 and not answer["ok"]
        status, answer = call(app, hook["url"], {"message": "The parser broke: no .price on the page",
                                                  "files": [{"name": "run log.txt", "content": "KeyError: price"}]}, token=token)
        assert status == 202 and answer["ok"]
        chat = answer["chat_id"]
        session = bridge.sessions[chat]
        sent = bridge.processes[chat].outbox[-1]
        assert session["title"].startswith("⚡ Parser repair: The parser broke")
        assert "<webhook_instructions>\nFix the selectors" in sent["text"] and "KeyError: price" in sent["text"]
        assert bridge.process_options[chat]["permission_mode"] == "bypassPermissions"
        incoming = list((project / ".workroom" / "incoming").glob("*/run_log.txt"))
        assert len(incoming) == 1 and (project / ".workroom" / ".gitignore").read_text() == "*\n"

        status, running = call(app, answer["status_url"] + "?token=" + token)
        assert status == 200 and running["status"] == "running"
        # The agent fixes the parser, and its turn ends.
        (project / "parser.py").write_text("SELECTOR = '.product-price'\n", encoding="utf-8")
        bridge.receive(chat, {"type": "content", "payload": "Fixed the selector; the parser found 12 prices."})
        bridge.receive(chat, {"type": "turn_finished"})
        spin_until(app, lambda: chat not in bridge.webhooks.runs, timeout=30)
        last = bridge.webhooks.history[hook["id"]]
        assert last["status"] == "done", last
        assert [row["step"] for row in last["after"]] == ["git add", "git commit", "python -c \"print('parser ran')\""]
        assert "parser ran" in last["after"][-1]["output"]
        assert git(project, "log", "-1", "--format=%s").strip() == "Parser repair: The parser broke: no .price on the page"
        assert git(project, "status", "--porcelain").strip() == ""  # the incoming log was not committed
        assert chat not in bridge.processes  # its engine was stopped
        status, done = call(app, answer["status_url"], token=token)
        assert done["status"] == "done" and "12 prices" in done["answer"]
    finally:
        bridge.close()


def test_a_webhook_runs_a_scheme_on_what_arrived(tmp_path, no_engine):
    """The parser on a server breaks and posts its log; a scheme fixes it, its check runs the
    parser, and its own steps after the work commit the fix."""
    project = tmp_path / "parser"
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    git(project, "config", "user.email", "test@example.org")
    git(project, "config", "user.name", "Test")
    (project / "parser.py").write_text("SELECTOR = '.price'\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "first")
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        port = free_port()
        bridge.webhooks.configure({"enabled": True, "host": "127.0.0.1", "port": port})
        scheme = bridge.schemes.save({"name": "Parser repair", "project": str(project), "max_steps": 5,
                                      "checks": {"commands": ["python -c \"print('parser ran')\""]},
                                      "after": {"notify": True, "git": "commit", "commands": []},
                                      "blocks": [{"id": "fix", "name": "Fixer", "prompt": "You fix the parser.",
                                                  "start": True, "main": True}], "links": []})
        with pytest.raises(ValueError, match="no longer exists"):
            bridge.webhooks.save({"name": "Gone", "scheme": "missing"})
        made = bridge.webhooks.save({"name": "Parser down", "scheme": scheme["id"],
                                     "instructions": "Read the log and fix the parser."})
        token, hook = made["token"], made["hooks"][0]
        # A scheme brings its own folder: the webhook needs none.
        assert hook["scheme"] == scheme["id"] and hook["project"] == ""
        assert {"id": scheme["id"], "name": "Parser repair"} in made["schemes"]

        status, answer = call(app, hook["url"], {"message": "The parser broke: no .price on the page",
                                                  "files": [{"name": "run.log", "content": "KeyError: price"}],
                                                  "data": {"exit_code": 1}}, token=token)
        assert status == 202 and answer["chat_id"].startswith("scheme-")
        run = next(iter(bridge.schemes.runs.values()))
        assert bridge.sessions[run["chat"]]["title"] == "▶ Parser repair: The parser broke: no .price on the page"
        block = run["chats"]["fix"]
        told = bridge.processes[block].outbox[-1]["text"]
        assert "<webhook_instructions>\nRead the log" in told and "KeyError: price" in told and '"exit_code": 1' in told
        assert len(list((project / ".workroom" / "incoming").glob("*/run.log"))) == 1
        status, running = call(app, answer["status_url"] + "?token=" + token)
        assert status == 200 and running["status"] == "running"

        # The block fixes the parser and calls it done; the check runs the parser, then the commit.
        (project / "parser.py").write_text("SELECTOR = '.product-price'\n", encoding="utf-8")
        bridge.receive(block, {"type": "content", "payload": 'Fixed the selector.\n<handoff>{"done": true, "output": "The parser reads .product-price now."}</handoff>'})
        bridge.receive(block, {"type": "turn_finished"})
        spin_until(app, lambda: answer["chat_id"] not in bridge.webhooks.runs, timeout=30)
        last = bridge.webhooks.history[hook["id"]]
        assert last["status"] == "done", last
        assert [row["step"] for row in last["after"]] == ["python -c \"print('parser ran')\"", "git add", "git commit"]
        assert git(project, "log", "-1", "--format=%s").strip() == "Parser repair: The parser broke: no .price on the page"
        assert git(project, "status", "--porcelain").strip() == ""  # the incoming log was not committed
        status, done = call(app, answer["status_url"], token=token)
        assert done["status"] == "done" and ".product-price" in done["answer"]
    finally:
        bridge.close()


def test_the_server_is_off_by_default_and_refuses_what_it_does_not_know(tmp_path):
    app, bridge, _session = bridge_with_chat(tmp_path)
    try:
        assert bridge.webhooks.httpd is None and bridge.answer_url() == ""
        with pytest.raises(ValueError, match="existing folder"):
            bridge.webhooks.save({"name": "Nowhere", "project": str(tmp_path / "missing")})
        port = free_port()
        bridge.webhooks.configure({"enabled": True, "host": "127.0.0.1", "port": port})
        base = f"http://127.0.0.1:{port}"
        assert call(app, base + "/health")[1]["ok"]
        assert call(app, base + "/hooks/nothing", {"message": "x"}, token="t")[0] == 404
        assert call(app, base + "/answer", {"token": "unknown", "value": "y"})[0] == 409
        # A wait it cannot read is refused before anything starts (a caller retrying would start twice).
        made = bridge.webhooks.save({"name": "Waits", "project": str(tmp_path)})
        status, answer = call(app, f"{base}/hooks/{made['id']}", {"message": "hi", "wait": True, "timeout": "10m"}, token=made["token"])
        assert status == 400 and "timeout" in answer["error"] and not bridge.webhooks.runs
        # A wrong token is answered before the body is read; a negative length is refused.
        import socket
        with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
            raw.sendall(f"POST /hooks/{made['id']} HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer wrong\r\n"
                        "Content-Length: 99999999\r\n\r\n".encode())
            assert b" 404 " in raw.recv(4096).split(b"\r\n", 1)[0]
        with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
            raw.sendall(f"POST /hooks/{made['id']} HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {made['token']}\r\n"
                        "Content-Length: -1\r\n\r\n".encode())
            assert b" 400 " in raw.recv(4096).split(b"\r\n", 1)[0]
        bridge.webhooks.configure({"enabled": False, "port": port})
        assert bridge.webhooks.httpd is None
    finally:
        bridge.close()


def test_a_call_the_window_never_took_up_is_dropped_and_one_it_took_up_is_waited_for(tmp_path):
    # After 30 s the caller heard "try again" although the run still started: a retrying caller got
    # two runs of the same task.
    app, bridge, _session = bridge_with_chat(tmp_path)
    try:
        server, started = bridge.webhooks, []
        server.handle_slow = lambda payload: started.append(payload) or (202, {"ok": True})
        server.asked.disconnect()
        server.asked.connect(lambda box: None)  # the window never gets to it
        assert server.call("slow", {"n": 1}, timeout=0.2)[0] == 503
        box = {"kind": "slow", "payload": {"n": 1}, "done": threading.Event(), "abandoned": True}
        server.on_asked(box)
        assert started == [] and not box["done"].is_set()
    finally:
        bridge.close()


def test_a_server_answers_an_approval_through_the_generic_webhook(tmp_path, server):  # noqa: F811
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    sid = session["id"]
    bridge.processes[sid] = process = FakeProcess()
    try:
        port = free_port()
        bridge.webhooks.configure({"enabled": True, "host": "127.0.0.1", "port": port})
        bridge.channels.save({"kind": "webhook", "name": "Ops", "events": ["approval"], "config": {"answers": True},
                              "secrets": {"url": server.url + "/ops"}})
        assert bridge.channels.public()["channels"][0]["can_answer"]
        bridge.window_focused = False
        bridge.receive(sid, {"type": "question", "payload": {"id": "q9", "kind": "tool_confirm", "message": "write_file",
                                                             "view": {"title": "Write a file", "rows": [["Path", "a.txt"]]}}})
        spin_until(app, lambda: any(row["path"] == "/ops" for row in server.seen), timeout=10)
        card = body(next(row for row in server.seen if row["path"] == "/ops"))
        assert card["answer"]["url"] == f"http://127.0.0.1:{port}/answer"
        assert [row["value"] for row in card["answer"]["choices"]] == ["y", "n"]
        status, answered = call(app, card["answer"]["url"], {"token": card["answer"]["token"], "value": "y"})
        assert status == 200 and answered["ok"]
        assert {"type": "answer", "id": "q9", "value": "y"} in process.written
        # The same token again: the card is closed.
        assert call(app, card["answer"]["url"], {"token": card["answer"]["token"], "value": "n"})[0] == 409
    finally:
        bridge.close()


def test_the_webhooks_page_shows_a_new_token_once():
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page
    from test_console_stats_page import wait_call

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="settings"]').first.click()
            page.locator('[data-action="settings-tab"][data-tab="webhooks"]').click()
            root = page.locator("#webhooks-root")
            root.locator('[data-hook-server="enabled"]').click()  # at once: "Apply" is for the address and the port
            expect(root.locator(".connection-result.ok")).to_contain_text("127.0.0.1:8787")
            expect(root.locator("#webhooks-host")).to_be_hidden()
            root.locator("#webhooks-place").select_option("")
            root.locator("#webhooks-host").fill("192.168.1.5")
            root.locator('[data-action="webhooks-apply"]').click()
            expect(root.locator(".connection-result.ok")).to_contain_text("192.168.1.5:8787")
            root.locator("#webhooks-place").select_option("127.0.0.1")
            root.locator('[data-action="webhooks-apply"]').click()
            expect(root.locator(".connection-result.ok")).to_contain_text("127.0.0.1:8787")
            root.locator('[data-action="webhook-add"]').click()
            root.locator('[data-hook="name"]').fill("Parser repair")
            root.locator('[data-hook="project"]').fill("F:/work/parser")
            root.locator('[data-hook="instructions"]').fill("Fix the selectors and push.")
            root.locator('[data-hook="git"]').select_option("push")
            root.locator('[data-action="webhook-save"]').click()
            saved = wait_call(page, "webhook_save")
            assert saved["git"] == "push" and saved["permission_mode"] == "acceptEdits" and saved["close_engine"] is True
            expect(root.locator(".webhook-token")).to_contain_text("tok-h1")
            expect(root.locator(".webhook-token")).to_contain_text('curl -X POST "http://127.0.0.1:8787/hooks/h1"')
            root.locator('[data-action="webhook-token-hide"]').click()
            expect(root.locator(".webhook-token")).to_have_count(0)
            expect(root.locator(".channel-row")).to_contain_text("POST http://127.0.0.1:8787/hooks/h1")
            # A webhook that runs a scheme: the agent's own fields go, the scheme's note comes.
            root.locator('[data-action="webhook-add"]').click()
            expect(root.locator(".webhook-scheme-only")).to_be_hidden()
            expect(root.locator('[data-hook="project"]')).to_be_visible()
            root.locator('[data-hook="name"]').fill("Parser down")
            root.locator('[data-hook="scheme"]').select_option("s1")
            expect(root.locator(".webhook-scheme-only")).to_be_visible()
            expect(root.locator('[data-hook="project"]')).to_be_hidden()
            expect(root.locator('[data-hook="git"]')).to_be_hidden()
            expect(root.locator('[data-hook="instructions"]')).to_be_visible()
            root.locator('[data-action="webhook-save"]').click()
            assert wait_call(page, "webhook_save")["scheme"] == "s1"
            root.locator('[data-action="webhook-token-hide"]').click()
            expect(root.locator(".channel-row").nth(1)).to_contain_text("Схема: Parser repair")
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_a_branch_never_pushed_is_pushed_and_tracked(tmp_path):
    # The push after a run works on a fresh branch too: it goes to origin and tracks it.
    from sim_gui.webhooks import at_start, git_steps, step_line

    def git(folder, *args):
        return subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()

    remote, project = tmp_path / "remote.git", tmp_path / "project"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    (project / "a.txt").write_text("one\n", encoding="utf-8")
    git(project, "add", ".")
    git(project, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q", "-m", "First")
    git(project, "remote", "add", "origin", str(remote))
    before = at_start(str(project))
    (project / "a.txt").write_text("two\n", encoding="utf-8")
    subprocess.run(["git", "config", "user.name", "T"], cwd=project, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=project, check=True)
    steps = git_steps(str(project), "Second", True, before)
    assert [row["step"] for row in steps] == ["git add", "git commit", "git push"] and all(row["ok"] for row in steps), steps
    assert git(remote, "log", "--format=%s", "main") == "Second\nFirst"
    assert git(project, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}") == "origin/main"
    # A step without output reads without a dangling colon.
    assert step_line({"step": "git add", "ok": True, "output": ""}) == "✓ git add"
    assert step_line({"step": "git push", "ok": False, "output": "no remote"}) == "✗ git push: no remote"


def test_the_git_step_commits_only_what_the_run_changed(tmp_path):
    """The user's own uncommitted work and files never meant for git stay out of the run's commit;
    a file the user and the run both changed stays out too, and the step says so."""
    from sim_gui.webhooks import at_start, git_steps
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "T")
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text("one\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "start")
    # Before the run: the user's work in b.txt, a secret never meant for git.
    (tmp_path / "b.txt").write_text("the user's\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=x\n", encoding="utf-8")
    before = at_start(str(tmp_path))
    assert set(before["files"]) == {"b.txt", ".env"}
    # The run: a.txt changed, c.txt new, and b.txt changed again.
    (tmp_path / "a.txt").write_text("two\n", encoding="utf-8")
    (tmp_path / "c.txt").write_text("new\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("the user's and the run's\n", encoding="utf-8")
    steps = git_steps(str(tmp_path), "Run: fix", False, before)
    assert all(step["ok"] for step in steps)
    committed = git(tmp_path, "show", "--name-only", "--format=", "HEAD").split()
    assert sorted(committed) == ["a.txt", "c.txt"]
    assert "b.txt" in steps[-1]["output"]
    left = git(tmp_path, "status", "--porcelain").splitlines()
    assert " M b.txt" in left and "?? .env" in left
    # Nothing new of the run's: nothing to commit, fine.
    assert git_steps(str(tmp_path), "Run: again", False, at_start(str(tmp_path)))[-1]["output"] == "nothing to commit"


def test_an_approval_nobody_answers_in_an_unattended_run_is_denied(tmp_path):
    """In a run nobody watches (a webhook's, a scheme's without the user) an approval is denied after
    a while, so the run never hangs; in the user's own chats it waits for them."""
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    bridge.processes[sid] = process = FakeProcess()
    try:
        question = {"id": "q1", "kind": "tool_confirm", "message": "run_command", "view": {"title": "Run a command", "rows": []}}
        bridge.receive(sid, {"type": "question", "payload": dict(question)})
        assert "deadline" not in session["question"]  # the user's own chat: it waits for them
        bridge.webhooks.runs[sid] = {"hook": "h1", "status": "running", "started": 0, "event": threading.Event(),
                                     "first": "x", "chat_id": sid}
        bridge.receive(sid, {"type": "question", "payload": {**question, "id": "q2"}})
        assert session["question"]["deadline"] > 0
        bridge.expire_approval(sid, "q2")
        assert process.written[-1] == {"type": "answer", "id": "q2", "value": "n"}
        assert session["messages"][-1]["blocks"][-1]["key"] == "approvalTimedOut"
        # Set to wait: no deadline, even unattended.
        bridge.settings.save({"unattended_approval_timeout": 0})
        bridge.receive(sid, {"type": "question", "payload": {**question, "id": "q3"}})
        assert "deadline" not in session["question"]
        # A scheme's block is unattended when the scheme runs without the user or a webhook started it.
        bridge.schemes.runs["r1"] = {"scheme": {"unattended": False}, "origin": {"hook": "h1"}}
        bridge.schemes.by_chat["block-chat"] = "r1"
        assert bridge.unattended("block-chat")
        bridge.schemes.runs["r1"] = {"scheme": {"unattended": False}, "origin": {}}
        assert not bridge.unattended("block-chat")
    finally:
        bridge.webhooks.runs.pop(sid, None)
        bridge.schemes.runs.pop("r1", None)
        bridge.close()
