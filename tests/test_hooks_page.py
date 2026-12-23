"""Settings -> Hooks: the tools chosen from those there are, a rule of one's own, trying a hook, and what the engine makes of it."""
import json
import os
import sys

import pytest

from sim_gui.engine import user_hooks

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)


def hooks(page):  # noqa: F811
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="hooks"]').click()


def kept(page):  # noqa: F811
    """What saving Settings sends of the hooks."""
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'save_settings')")
    return page.evaluate("window.__fixture.calls.filter((row) => row.method === 'save_settings').at(-1).args")["hooks"]


def test_the_tools_are_chosen_from_the_list(page):  # noqa: F811
    hooks(page)
    page.locator('[data-action="hook-add"]').click()
    expect(page.locator('.hook-any')).to_be_visible()
    page.locator('[data-action="hook-pick"]').click()
    find = page.locator('[data-tool-hook="find"]')
    expect(find).to_be_focused()
    find.fill("клик")
    expect(page.locator('.hook-tools label:visible')).to_have_count(0)
    find.fill("click")  # by its description or its name, a server's tools too
    expect(page.locator('.hook-tools label:visible')).to_have_count(1)
    page.locator('[data-name-of="browser_click"]').check()
    find.fill("")
    page.locator('[data-name-of="write_file"]').check()
    expect(page.locator('.hook-chip')).to_have_count(2)
    page.locator('[data-action="hook-drop"][data-name="browser_click"]').click()
    expect(page.locator('[data-name-of="browser_click"]')).not_to_be_checked()
    page.locator('#hook-0-command').fill("python check.py")
    row = kept(page)[0]
    assert (row["match"], row["command"], row["event"], row["enabled"]) == ("write_file", "python check.py", "pre_tool_use", True)


def test_a_rule_of_ones_own(page):  # noqa: F811
    hooks(page)
    page.locator('[data-action="hook-add"]').click()
    page.locator('[data-action="hook-pick"]').click()
    page.locator('[data-action="hook-rule"]').click()
    rule = page.locator('[data-tool-hook="match"]')
    rule.fill("browser_.*")
    expect(page.locator('.hook-fits')).to_contain_text("browser_click, browser_navigate")
    rule.fill("browser_(")
    expect(page.locator('.hook-fits')).to_contain_text("не читается")
    rule.fill("browser_.*")
    page.locator('[data-action="hook-rule"]').click()  # back to the list: what fitted stays chosen
    expect(page.locator('.hook-chip')).to_have_count(2)


def test_ready_ones_a_script_and_trying_it(page):  # noqa: F811
    hooks(page)
    page.locator('[data-action="hook-ready"]').nth(1).click()
    expect(page.locator('#hook-0-command')).to_have_value("ruff check . 1>&2 || exit 2")
    page.locator('[data-action="hook-file"]').click()
    expect(page.locator('#hook-0-command')).to_have_value("python tools/check.py")
    page.evaluate("window.__fixture.hookTry = { kind: 'told', text: 'F841 never used' }")
    page.locator('[data-action="hook-try"]').click()
    expect(page.locator('.hook-tried')).to_contain_text("Агент прочтёт")
    expect(page.locator('.hook-tried pre')).to_have_text("F841 never used")
    sent = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'hook_try').at(-1).args")
    assert sent["tool"] == "write_file" and sent["row"] == {"event": "post_tool_use", "command": "python tools/check.py", "timeout": 120}
    page.locator('.hook-note [data-tab="webhooks"]').click()  # where to go for an address
    expect(page.locator('#settings-tab-webhooks')).to_have_attribute("aria-selected", "true")


@pytest.mark.parametrize("event, code, kind, text", [
    ("pre_tool_use", "", "goes", ""),
    ("pre_tool_use", "sys.stderr.write('not here'); sys.exit(2)", "denied", "not here"),
    ("pre_tool_use", "print(json.dumps({'decision': 'ask', 'reason': 'sure?'}))", "ask", "sure?"),
    ("pre_tool_use", "print(json.dumps({'updated_input': {**call['args'], 'path': 'b.py'}}))", "changed", '"path": "b.py"'),
    ("pre_tool_use", "sys.stderr.write('broken'); sys.exit(1)", "failed", "broken"),
    ("post_tool_use", "", "quiet", ""),
    ("post_tool_use", "sys.stderr.write('F841'); sys.exit(2)", "told", "F841"),
])
def test_what_would_come_of_it(tmp_path, event, code, kind, text):
    script = tmp_path / "hook.py"
    script.write_text("import json, sys\ncall = json.load(sys.stdin)\nassert call['tool'] == 'write_file' and call['args']['path']\n" + code, encoding="utf-8")
    said = user_hooks.try_out({"event": event, "command": f'"{sys.executable}" "{script}"', "timeout": 30}, tmp_path, "write_file")
    assert said["kind"] == kind and text in said["text"] and said["tool"] == "write_file" and said["seconds"] >= 0


def test_a_rule_that_cannot_be_read_is_told():
    """It was passed over in silence, and the hook simply never ran."""
    told = []

    class Worker:
        def event(self, kind, payload):
            told.append((kind, payload["key"], payload["detail"]))
    assert not user_hooks.UserHooks(Worker(), [{"command": "x", "match": "write_("}], ".").rows
    assert told[0][:2] == ("notice", "hookFailed") and "cannot be read" in told[0][2]


def test_the_apps_own_keys_stay_out_of_a_hook(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_SIM_API_KEY", "sk-secret")
    script = tmp_path / "hook.py"
    script.write_text("import os, sys\nsys.stderr.write(str('AGENT_SIM_API_KEY' in os.environ)); sys.exit(2)", encoding="utf-8")
    assert user_hooks.try_out({"event": "pre_tool_use", "command": f'"{sys.executable}" "{script}"'}, tmp_path)["text"] == "False"
    assert os.environ["AGENT_SIM_API_KEY"] == "sk-secret" and json.dumps({}) == "{}"
