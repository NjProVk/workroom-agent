"""Settings -> Hooks: the tools chosen from those there are, a rule of one's own, trying a hook, and what the engine makes of it."""
import json
import os
import sys

import pytest

from sim_gui.engine import user_hooks

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import away, page, preload  # noqa: F401,E402 (fixture)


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
    page.locator('[data-name-of="mcp__browser__browser_click"]').check()
    find.fill("")
    away(page)
    page.locator('[data-name-of="write_file"]').check()
    expect(page.locator('.hook-chip')).to_have_text(["browser_clickbrowser", "write_file"])  # a server's tool says whose it is
    page.locator('[data-action="hook-drop"][data-name="mcp__browser__browser_click"]').click()
    expect(page.locator('[data-name-of="mcp__browser__browser_click"]')).not_to_be_checked()
    page.locator('#hook-0-command').fill("python check.py")
    row = kept(page)[0]
    assert (row["match"], row["command"], row["event"], row["enabled"]) == ("write_file", "python check.py", "pre_tool_use", True)


def test_a_rule_of_ones_own(page):  # noqa: F811
    hooks(page)
    page.locator('[data-action="hook-add"]').click()
    page.locator('[data-action="hook-pick"]').click()
    page.locator('[data-action="hook-rule"]').click()
    rule = page.locator('[data-tool-hook="match"]')
    rule.fill("mcp__browser__.*")
    expect(page.locator('.hook-fits')).to_contain_text("browser_click, mcp__browser__browser_navigate")
    # One that fits nothing here, or cannot be read, stays what it is: an empty choice would run it on every call.
    for text, told in (("mcp__browser__(", "не читается"), ("create_.*", "")):
        rule.fill(text)
        expect(page.locator('.hook-fits')).to_contain_text(told)
        page.locator('[data-action="hook-rule"]').click()
        expect(rule).to_have_value(text)
    rule.fill("mcp__browser__.*")
    page.locator('[data-action="hook-rule"]').click()  # back to the list: what fitted stays chosen
    expect(page.locator('.hook-chip')).to_have_count(2)


def test_what_was_looked_at_is_forgotten_with_the_window(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture; f.settings.hooks = [{ id: 'h1', event: 'pre_tool_use', match: 'mcp__browser__.*', command: 'x', timeout: 30, enabled: true }]; f.send('settings', f.settings); }""")
    hooks(page)
    page.locator('[data-action="hook-rule"]').click()
    expect(page.locator('.hook-chip')).to_have_count(2)
    page.locator('[data-action="close-modal"]').first.click()
    page.locator('.settings-confirm [data-action="settings-discard"]').click()
    hooks(page)
    expect(page.locator('[data-tool-hook="match"]')).to_have_value("mcp__browser__.*")


def test_names_with_a_dot_and_servers_taken_out(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture, had = f.catalog; const tools = (names) => ({ status: 'ready', error: '', tools: names.map((name) => ({ name, description: '' })) });
      f.catalog = () => ({ ...had(), mcp: [{ name: 'a.b', transport: 'stdio' }], tools: { builtins: had().tools.builtins, mcp: { 'a.b': tools(['do.it', 'plain']), gone: tools(['left_behind']) } } }); }""")
    hooks(page)
    page.locator('[data-action="hook-add"]').click()
    page.locator('[data-action="hook-pick"]').click()
    expect(page.locator('.hook-tools legend')).to_contain_text(["a.b"])
    expect(page.locator('.hook-tools')).not_to_contain_text("left_behind")
    page.locator('[data-name-of="mcp__a.b__do.it"]').check()
    page.locator('[data-name-of="mcp__a.b__plain"]').check()
    expect(page.locator('.hook-chip code')).to_have_text(["do.it", "plain"])
    page.locator('#hook-0-command').fill("x")
    assert kept(page)[0]["match"] == r"mcp__a\.b__do\.it|mcp__a\.b__plain"


def test_ready_ones_a_script_and_trying_it(page):  # noqa: F811
    hooks(page)
    page.locator('[data-action="hook-ready"]').nth(1).click()
    expect(page.locator('#hook-0-command')).to_have_value("ruff check . 1>&2 || exit 2")
    page.locator('[data-action="hook-file"]').click()
    script = r'python "F:\work\atlas\tools\check.py"'  # the whole path: another project may have a tools/check.py of its own
    expect(page.locator('#hook-0-command')).to_have_value(script)
    page.evaluate("window.__fixture.hookTry = { kind: 'told', text: 'F841 never used' }")
    page.locator('[data-action="hook-try"]').click()
    expect(page.locator('.hook-tried')).to_contain_text("Агент прочтёт")
    expect(page.locator('.hook-tried pre')).to_have_text("F841 never used")
    sent = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'hook_try').at(-1).args")
    assert sent["tool"] == "write_file" and sent["row"] == {"event": "post_tool_use", "command": script, "timeout": 120}
    for picked, command in (("C:/R&D/run me.bat", r'"C:\R&D\run me.bat"'), ("/home/me/it's here/check.sh", r"bash '/home/me/it'\''s here/check.sh'")):
        page.evaluate("(path) => { window.__fixture.projectFile = { path, inside: '' }; }", picked)
        page.locator('[data-action="hook-file"]').click()
        expect(page.locator('#hook-0-command')).to_have_value(command)
    page.locator('.hook-note [data-tab="webhooks"]').click()  # where to go for an address
    expect(page.locator('#settings-tab-webhooks')).to_have_attribute("aria-selected", "true")


def test_the_next_hook_is_written_while_the_first_is_tried(page):  # noqa: F811
    hooks(page)
    page.locator('[data-action="hook-ready"]').nth(1).click()
    page.locator('[data-action="hook-ready"]').nth(1).click()
    page.evaluate("window.__fixture.hookTry = { kind: 'told', text: 'F841 never used' }; window.__fixtureReply = (method) => (method === 'hook_try' ? { delay: 250 } : null)")
    page.locator('[data-action="hook-try"]').first.click()
    seconds = page.locator('[data-tool-hook="timeout"][data-index="1"]')
    seconds.fill("")  # an empty number is not thirty again while its next one is being thought of
    expect(page.locator(".hook-tried")).to_be_visible()
    page.keyboard.type("90")
    expect(seconds).to_have_value("90")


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


def test_a_servers_tool_is_known_whatever_it_is_published_as(monkeypatch):
    """Bare while no other server has its name, with the server's before it once one has: a rule goes by neither."""
    from agent_sim.core import tool_meta
    from agent_sim.core.permissions import _name_matches
    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))
    for name, server, original in (("create_issue", "gh", "create_issue"), ("a_b__create_issue", "a.b", "create_issue"), ("a_b__create_issue_2", "a_b", "create_issue")):
        tool = type("Tool", (), {"name": name, "description": "", "metadata": {"is_mcp": True, "mcp_server": server, "mcp_tool": original}})()
        tool_meta.register_tool(tool, is_mcp=True, server=server)
        rows = [{"command": "x", "event": "pre_tool_use", "match": match} for match in (rf"mcp__{server}__create_issue".replace(".", r"\."), "mcp__.*", "write_file")]
        assert len(user_hooks.UserHooks(None, rows, ".").matching("pre_tool_use", name)) == 2
        assert _name_matches(f"mcp__{server}__create_issue", name) and _name_matches(f"mcp__{server}", name) and not _name_matches("mcp__other__create_issue", name)
    assert tool_meta.names_of("write_file") == ["write_file"]


def test_a_hook_past_its_time_is_stopped_with_what_it_started(tmp_path):
    """Only the shell was: the program went on, held its pipes and the agent's turn with them."""
    import time
    left = tmp_path / "left.txt"
    script = tmp_path / "slow.py"
    script.write_text(f"import time\ntime.sleep(6)\nopen({str(left)!r}, 'w').close()", encoding="utf-8")
    began = time.monotonic()
    said = user_hooks.try_out({"event": "pre_tool_use", "command": f'"{sys.executable}" "{script}"', "timeout": 1}, tmp_path)
    assert said["kind"] == "failed" and "longer than 1 s" in said["text"] and time.monotonic() - began < 5
    time.sleep(max(0.0, 7 - (time.monotonic() - began)))
    assert not left.exists()

