"""A copy of the project for a branch of its own takes seconds in a large one: whoever asks for it (a new chat, the browser, the
queue, a webhook, a scheme), it is made aside, and the window, the other chats and their answers go on meanwhile."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import threading

import pytest

from sim_gui.engine.process import AgentProcess
from sim_gui.services import worktrees
from test_qt_bridge import bridge_with_chat, spin_until
from test_worktrees import branch_gone, git, repo  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")


@pytest.fixture
def desk(tmp_path, repo, monkeypatch):  # noqa: F811
    """The app with the project open, and a disk that is as slow as the check wants: nothing is copied until `go` is set."""
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    go, real = threading.Event(), worktrees.create

    def create(*args):
        assert threading.current_thread() is not threading.main_thread(), "the window waits for the copy"
        assert go.wait(20)
        return real(*args)
    monkeypatch.setattr(worktrees, "create", create)
    app, bridge, other = bridge_with_chat(tmp_path, {"default_project": str(repo), "worktree_mode": "chat", "use_mcp": True, "mcp_enabled": ["browser"]})
    bridge.app, bridge.go, bridge.other, bridge.told = app, go, other, {}
    bridge.response.connect(lambda raw: bridge.told.update({json.loads(raw)["id"]: json.loads(raw)}))
    bridge.ask = lambda number, method, **args: bridge.request(json.dumps({"id": number, "method": method, "args": args}))
    yield bridge
    go.set()
    bridge.close()


def copies(bridge):
    home = Path(bridge.settings.directory) / "worktrees"
    return [one for one in home.glob("*/*/shop") if one.is_dir()]


@pytest.mark.parametrize("method", ["send", "browser_start"])
def test_a_new_chat_waits_for_its_copy_and_nothing_else_does(desk, repo, method):  # noqa: F811
    before = set(desk.sessions)
    desk.ask("new", method, text="Fix the price", model="m")
    desk.ask("old", "get_session", id=desk.other["id"])
    assert "old" in desk.told and "new" not in desk.told and set(desk.sessions) == before
    desk.settings.values["default_project"] = ""  # another folder is chosen for the next chat meanwhile
    desk.go.set()
    spin_until(desk.app, lambda: "new" in desk.told, timeout=20)
    assert desk.told["new"]["error"] is None
    chat = desk.sessions[desk.told["new"]["result"]["id"]]
    assert chat["worktree"]["branch"] == "workroom/chat-" + chat["id"][:8] and chat["worktree"]["project"] == str(repo.resolve())
    assert (Path(chat["project"]) / "app.py").is_file() and chat["status"] == "starting"


def test_what_could_not_begin_leaves_no_copy_behind(desk, repo, monkeypatch):  # noqa: F811
    desk.go.set()
    monkeypatch.setattr(desk.lock_desk, "check_message", lambda *_: (_ for _ in ()).throw(ValueError("lockedFiles: [\"a\"]")))
    desk.ask("new", "send", text="Fix the price")
    spin_until(desk.app, lambda: "new" in desk.told, timeout=20)
    assert desk.told["new"]["error"].startswith("lockedFiles") and len(desk.sessions) == 1
    spin_until(desk.app, lambda: not copies(desk) and git(repo, "branch").split() == ["*", "main"], timeout=20)


def test_a_copy_that_could_not_be_made_is_told_and_starts_no_chat(desk, repo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worktrees, "create", lambda *_: (_ for _ in ()).throw(ValueError("A branch of its own could not be made: no space")))
    desk.ask("new", "send", text="Fix the price")
    spin_until(desk.app, lambda: "new" in desk.told, timeout=20)
    assert "no space" in desk.told["new"]["error"] and len(desk.sessions) == 1


def test_the_queues_task_waits_for_its_copy(desk, repo):  # noqa: F811
    desk.settings.values["task_queue"] = True
    for text in ("Fix the price", "Write the docs"):
        desk.queue.action({"action": "add", "text": text, "folder": str(repo)})
    desk.queue.start()
    first, second = desk.queue.tasks
    assert first["status"] == "running" and not first.get("chat") and second["status"] == "waiting"
    desk.go.set()
    spin_until(desk.app, lambda: first.get("chat"), timeout=20)
    chat = desk.sessions[first["chat"]]
    assert chat["worktree"]["branch"].startswith("workroom/chat-") and chat["status"] == "starting" and second["status"] == "waiting"


def test_a_queues_task_whose_copy_fails_lets_the_next_one_go(desk, repo, monkeypatch):  # noqa: F811
    desk.settings.values["task_queue"] = True
    for text in ("Fix the price", "Write the docs"):
        desk.queue.action({"action": "add", "text": text, "folder": str(repo)})
    calls, real = [], worktrees.create

    def once(*args):
        calls.append(args)
        if len(calls) == 1:
            raise ValueError("no space")
        return real(*args)
    monkeypatch.setattr(worktrees, "create", once)
    desk.go.set()
    desk.queue.start()
    first, second = desk.queue.tasks
    spin_until(desk.app, lambda: second.get("chat"), timeout=20)
    assert first["status"] == "failed" and "no space" in first["note"]["detail"] and second["status"] == "running"


def test_a_webhooks_caller_hears_of_the_chat_once_there_is_one(desk, repo):  # noqa: F811
    desk.settings.values["worktree_mode"] = "off"
    made = desk.webhooks.save({"name": "Price repair", "project": str(repo), "worktree": True, "permission_mode": "bypassPermissions"})
    hook, heard = made["hooks"][0], []
    threading.Thread(target=lambda: heard.append(desk.webhooks.call("run", {"hook": hook["id"], "token": made["token"], "data": {"message": "The price"}})),
                     daemon=True).start()
    desk.ask("old", "get_session", id=desk.other["id"])
    spin_until(desk.app, lambda: desk.webhooks.preparing, timeout=10)
    assert "old" in desk.told and not heard and not desk.webhooks.runs
    desk.go.set()
    spin_until(desk.app, lambda: heard, timeout=20)
    [(status, body)] = heard
    assert status == 202 and desk.sessions[body["chat_id"]]["worktree"]["branch"].startswith("workroom/price-repair-") and not desk.webhooks.preparing
    # A call that says nothing is refused, and leaves no copy.
    threading.Thread(target=lambda: heard.append(desk.webhooks.call("run", {"hook": hook["id"], "token": made["token"], "data": {}})), daemon=True).start()
    spin_until(desk.app, lambda: len(heard) == 2, timeout=20)
    assert heard[1][0] == 400 and "Send a message" in heard[1][1]["error"]
    spin_until(desk.app, lambda: len(copies(desk)) == 1, timeout=20)


def scheme(bridge, project):
    return bridge.schemes.save({"name": "Night fix", "project": str(project), "worktree": True,
                                "blocks": [{"id": "fix", "name": "Fixer", "start": True}], "links": []})["id"]


def test_a_scheme_starts_once_its_copy_is_there(desk, repo):  # noqa: F811
    one, started = scheme(desk, repo), []
    assert desk.schemes.start(one, "Fix the price", {"started": started.append})["waiting"] == "copy"
    assert not desk.schemes.runs
    desk.go.set()
    spin_until(desk.app, lambda: started, timeout=20)
    assert started[0]["project"] != str(repo.resolve()) and desk.sessions[started[0]["chat"]]["worktree"]["branch"].startswith("workroom/night-fix-")


def test_a_scheme_deleted_while_its_copy_was_made_does_not_start(desk, repo):  # noqa: F811
    one, refused = scheme(desk, repo), []
    desk.schemes.start(one, "Fix the price", {"failed": refused.append})
    desk.schemes.delete(one)
    desk.go.set()
    spin_until(desk.app, lambda: refused, timeout=20)
    spin_until(desk.app, lambda: not copies(desk), timeout=20)
    assert not desk.schemes.runs and "no longer exists" in refused[0]


playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def test_the_page_says_what_a_new_chat_waits_for_and_sends_in_another_one_meanwhile(page):  # noqa: F811
    page.evaluate("() => window.__fixture.send('settings', { ...window.__fixture.settings, worktree_mode: 'chat' })")
    page.locator('[data-action="new"]').first.click()
    page.evaluate("""() => { window.__fixtureReply = (method, args) => (method === 'send' && !args.id
      ? { delay: 4000, result: { ...structuredClone(window.__fixture.session), id: 'fresh', title: 'Fresh one', messages: [] } } : {}); }""")
    page.fill("#prompt", "Fix the price")
    page.keyboard.press("Enter")
    hint = page.locator("#composer-hint")
    expect(hint).to_have_text("Готовлю копию проекта для своей ветки чата…")
    expect(page.locator("#prompt")).to_have_value("")
    # Another chat is opened: nothing there is held up by it.
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(hint).not_to_contain_text("Готовлю копию")
    page.fill("#prompt", "And here?")
    expect(page.locator("#send-button")).to_be_enabled()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__fixture.calls.filter((call) => call.method === 'send').length === 2")
    expect(page.locator("#prompt")).to_have_value("")
    page.wait_for_timeout(3500)  # the first one's answer comes: the reader stays where they are
    expect(page.locator("#session-title")).to_have_text(page.evaluate("() => window.__fixture.session.title"))
    assert page.evaluate("window.uiErrors") == []
