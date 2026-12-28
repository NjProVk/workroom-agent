"""The rules about calls (Settings -> Permissions and MCP), the form of an MCP server, and what is refused on
saving, shown at its place."""
import json
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services import external_models, schedules  # noqa: E402
from sim_gui.services.mcp_rename import Rename  # noqa: E402
from sim_gui.services.settings import clean_hooks  # noqa: E402
from sim_gui.services.wrong import said  # noqa: E402
from test_frontend import away, page, preload  # noqa: F401,E402 (fixture)
from test_rules_bridge import RENAMED_HOOKS, RENAMED_RULES  # noqa: E402


def opened(page, tab, **settings):  # noqa: F811
    page.set_default_timeout(5000)
    page.evaluate("(more) => { const f = window.__fixture; Object.assign(f.settings, more); f.send('settings', f.settings); }", settings)
    page.locator('[data-action="settings"]').first.click()
    page.locator(f'#settings-tab-{tab}').click()


def kept(page, key):  # noqa: F811
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'save_settings')")
    return page.evaluate("window.__fixture.calls.filter((row) => row.method === 'save_settings').at(-1).args")[key]


def sent(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((row) => row.method === method).map((row) => row.args)", method)


# Settings -> MCP: no rule is out of sight --------------------------------------------------------------------
def test_every_rule_that_lets_a_call_through_is_listed_and_can_be_taken_out(page):  # noqa: F811
    opened(page, "mcp", mcp_approvals=[
        {"server": "gone", "tool": "delete_all", "args": None},          # a server that is not there any more
        {"server": "browser", "tool": "renamed", "args": None},          # a tool its server no longer has
        {"server": "browser", "tool": "*", "args": None},
        {"server": "browser", "tool": "browser_click", "args": None, "ask": True},
        {"server": "browser", "tool": "browser_click", "args": {"selector": "#a"}}])
    rows = page.locator('#mcp-rules .rule-row')
    expect(rows).to_have_count(5)
    expect(rows.nth(0)).to_contain_text("gone / delete_all")
    expect(rows.nth(0)).to_contain_text("любые аргументы")
    expect(rows.nth(2)).to_contain_text("все инструменты")
    expect(rows.nth(3)).to_contain_text("Всегда спрашивать")
    expect(rows.nth(4)).to_contain_text('{"selector":"#a"}')
    for left in range(4, -1, -1):
        rows.first.locator('[data-action="mcp-rule-remove"]').click()
        expect(rows).to_have_count(left)
    assert kept(page, "mcp_approvals") == []


def test_a_rule_without_arguments_shows_up_once_it_is_added(page):  # noqa: F811
    opened(page, "mcp")
    page.locator('#mcp-rule-editor > summary').click()
    page.locator('[data-action="mcp-rule-save"]').click()
    expect(page.locator('.field-wrong')).to_have_text("Выбери инструмент.")
    page.locator('#mcp-rule-tool').click()
    page.locator('[data-rule-find]').fill("navigate")
    page.locator('[data-action="rule-pick"][data-value="browser/browser_navigate"]').click()
    expect(page.locator('#mcp-rule-tool')).to_contain_text("browser / browser_navigate")
    page.locator('[data-action="mcp-rule-save"]').click()
    expect(page.locator('#mcp-rules .rule-row')).to_contain_text("browser / browser_navigate")
    # The tick at the tool says the same, and taking it off takes the rule out of the list.
    page.locator('.mcp-server').filter(has_text='browser').locator('summary').click()
    tick = page.locator('[data-rule-tool="browser_navigate"]')
    expect(tick).to_be_checked()
    tick.uncheck()
    expect(page.locator('#mcp-rules .rule-row')).to_have_count(0)
    # By hand, with arguments: what is not JSON is said under the field.
    page.locator('[data-action="mcp-rule-by-hand"]').click()
    page.locator('#rule-server').fill("files")
    page.locator('#rule-tool').fill("read")
    page.locator('.rule-more > summary').click()
    page.locator('#rule-args').fill("path=docs")
    page.locator('[data-action="mcp-rule-save"]').click()
    expect(page.locator('.field-wrong')).to_contain_text("JSON")
    page.locator('#rule-args').fill('{"path": "docs"}')
    page.locator('[data-action="mcp-rule-save"]').click()
    assert kept(page, "mcp_approvals") == [{"server": "files", "tool": "read", "args": {"path": "docs"}}]


# Settings -> MCP: a server --------------------------------------------------------------------------------------
def test_a_servers_variables_are_typed_as_lines_or_pasted(page):  # noqa: F811
    opened(page, "mcp")
    page.locator('#mcp-config-editor > summary').click()
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator('#mcp-name + .field-wrong')).to_be_visible()
    page.locator('#mcp-name').fill("github")
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator('#mcp-command + .field-wrong')).to_have_text("Впиши команду, которая запускает сервер.")
    page.locator('#mcp-command').fill("npx")
    page.locator('#mcp-arguments').fill("-y\nserver-github")
    page.locator('#mcp-stdio [data-action="mcp-pair-add"]').click()
    expect(page.locator('#mcp-env-0')).to_be_focused()
    page.locator('#mcp-env-0').fill("KEY=1")
    page.locator('#mcp-stdio [data-action="mcp-pair-add"]').click()
    page.locator('#mcp-env-1').evaluate("""(node) => { const data = new DataTransfer(); data.setData("text", 'TOKEN="a=b"\\n# note\\nexport MODE: fast');
      node.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true })); }""")
    expect(page.locator('#mcp-env-2')).to_have_value("MODE")
    assert page.locator('[data-pair="value"]').first.get_attribute("type") == "password"
    # A server that answers meanwhile draws the page anew: what was typed stays.
    page.locator('#mcp-config-editor > summary').evaluate("(node) => node.ownerDocument.activeElement.blur()")
    page.evaluate("window.__fixture.send('probe', false)")
    expect(page.locator('#mcp-command')).to_have_value("npx")
    page.locator('#mcp-stdio [data-action="mcp-pairs-raw"]').click()
    raw = page.locator('#mcp-env')
    assert json.loads(raw.input_value()) == {"KEY": "1", "TOKEN": "a=b", "MODE": "fast"}
    raw.fill("not at all")
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator('.field-wrong')).to_contain_text("ИМЯ=значение")
    raw.fill("KEY=1")
    page.locator('[data-action="mcp-save"]').click()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'mcp_config' && row.args.action === 'save')")
    last = sent(page, "mcp_config")[-1]
    assert set(last.pop("draft")) == {"permission_allow", "permission_ask", "permission_deny", "mcp_approvals", "mcp_enabled", "hooks"}
    assert last == {"action": "save", "name": "github", "config": {
        "transport": "stdio", "command": "npx", "args": ["-y", "server-github"], "env": {"KEY": "1"}}}
    expect(page.locator('#mcp-config-editor')).not_to_have_attribute("open", "")


def test_a_saved_value_never_shows_and_stays_unless_it_is_typed_anew(page):  # noqa: F811
    page.evaluate("""() => { window.fixtureAnswers = ['mcp_config']; window.fixtureAnswer = (method, args) => { window.asked = JSON.parse(args);
      return Promise.resolve(JSON.stringify({ error: null, result: window.asked.action === 'get'
        ? { transport: 'streamable_http', url: 'https://example.com/mcp', headers: { Authorization: '********' } } : window.__fixture.catalog() })); }; }""")
    opened(page, "mcp")
    page.locator('[data-action="mcp-edit"][data-name="browser"]').click()
    value = page.locator('#mcp-http [data-pair="value"]')
    expect(value).to_have_value("")
    assert value.get_attribute("placeholder") == "сохранено, менять не нужно"
    page.locator('#mcp-headers-0').fill("X-Key")
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator('.field-wrong')).to_contain_text("впиши значение ещё раз")
    page.locator('#mcp-headers-0').fill("Authorization")
    page.locator('[data-action="mcp-save"]').click()
    page.wait_for_function("window.asked.action === 'save'")
    assert page.evaluate("window.asked.config") == {"transport": "streamable_http", "url": "https://example.com/mcp", "headers": {"Authorization": "********"}}


def test_a_server_that_cannot_be_brought_back_is_asked_about(page):  # noqa: F811
    page.evaluate("""() => { const catalog = window.__fixture.catalog;
      window.__fixture.catalog = () => { const all = catalog(); all.mcp[0].own = true; return all; }; }""")
    opened(page, "mcp")
    page.locator('[data-action="mcp-remove"][data-name="browser"]').click()
    expect(page.get_by_text("Удалить сервер «browser»?")).to_be_visible()
    assert not sent(page, "mcp_config")
    page.keyboard.press("Escape")
    # One of the app's own is only hidden: nothing to ask.
    page.locator('[data-action="mcp-remove"][data-name="filesystem"]').click()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'mcp_config')")
    assert [{key: row[key] for key in ("action", "name")} for row in sent(page, "mcp_config")] == [{"action": "remove", "name": "filesystem"}]


def test_what_an_earlier_server_of_the_name_was_allowed_is_not_saved_again(page):  # noqa: F811
    """The app drops it from the settings; the page holds a copy of them, and its Save must not bring it back."""
    page.evaluate("""() => { const f = window.__fixture; Object.assign(f.settings, { mcp_approvals: [{ server: 'github', tool: '*', args: null }], permission_allow: ['mcp__github', 'run_command(ls*)'] });
      f.send('settings', f.settings); const plain = f.catalog;
      f.catalog = () => { const last = f.calls.at(-1), drop = last.method === 'mcp_config' && last.args.action === 'save';
        return { ...plain(), ...(drop ? { permits: { mcp_approvals: [], permission_allow: ['run_command(ls*)'] } } : {}) }; }; }""")
    opened(page, "mcp")
    page.locator('#mcp-config-editor > summary').click()
    page.locator('#mcp-name').fill("github")
    page.locator('#mcp-command').fill("npx")
    page.locator('[data-action="mcp-save"]').click()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'mcp_config' && row.args.action === 'save')")
    assert sent(page, "mcp_config")[-1]["draft"]["permission_allow"] == ["mcp__github", "run_command(ls*)"]
    page.locator('#save-settings').click()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'save_settings')")
    saved = sent(page, "save_settings")[-1]
    assert saved["mcp_approvals"] == [] and saved["permission_allow"] == ["run_command(ls*)"]


# Settings -> Permissions ------------------------------------------------------------------------------------------
def test_a_rule_is_put_together_and_changed_in_the_same_form(page):  # noqa: F811
    opened(page, "permissions", permission_deny=["mcp__db__*"], permission_ask=["edit_file(config/*)"])
    page.locator('#rule-about').fill("git status*")
    page.locator('[data-action="rule-save"]').click()
    expect(page.locator('.rule-row').first).to_contain_text("run_command(git status*)")
    # A file's path is chosen, and told from the project's folder.
    page.locator('#rule-tool').click()
    page.locator('[data-action="rule-pick"][data-value="write_file"]').click()
    page.locator('[data-action="rule-folder"]').click()
    expect(page.locator('#rule-about')).to_have_value("src/*")
    page.locator('#rule-list').evaluate("(node) => { node.value = 'permission_deny'; node.dispatchEvent(new Event('change', { bubbles: true })); }")
    page.locator('[data-action="rule-save"]').click()
    # A kept rule opens by its parts; one the form cannot say stays text.
    page.locator('.rule-row', has_text="edit_file(config/*)").locator('[data-action="rule-edit"]').click()
    expect(page.locator('#rule-about')).to_have_value("config/*")
    page.locator('#rule-about').fill("config/**")
    page.locator('[data-action="rule-save"]').click()
    page.locator('.rule-row', has_text="mcp__db__*").locator('[data-action="rule-edit"]').click()
    expect(page.locator('#rule-text')).to_have_value("mcp__db__*")
    page.locator('[data-action="rule-cancel"]').click()
    assert kept(page, "permission_deny") == ["mcp__db__*", "write_file(src/*)"]
    assert kept_last(page)["permission_ask"] == ["edit_file(config/**)"] and kept_last(page)["permission_allow"] == ["run_command(git status*)"]


def kept_last(page):  # noqa: F811
    return sent(page, "save_settings")[-1]


# What is refused, at its place ----------------------------------------------------------------------------------------
def test_a_card_left_half_filled_is_shown_where_it_is(page):  # noqa: F811
    def answer(method, raw):
        args = json.loads(raw)
        try:
            schedules.clean(args["schedules"])
            external_models.clean(args["external_agents"])
            clean_hooks(args["hooks"])
        except ValueError as exc:
            return json.dumps({"error": str(exc), "wrong": said(exc).told, "result": None})
        return json.dumps({"error": None, "result": args})
    page.expose_function("fixtureAnswer", answer)
    page.evaluate("() => { window.fixtureAnswers = ['save_settings']; }")
    opened(page, "schedules", hooks=[], external_agents=[], schedules=[])
    save = page.locator('[data-action="save-settings"]')
    page.locator('[data-action="schedule-add"]').click()
    page.locator('#settings-tab-hooks').click()
    page.locator('[data-action="hook-add"]').click()
    page.locator('#settings-tab-external').click()
    page.locator('[data-action="ext-add"][data-preset="openrouter"]').click()
    page.locator('#settings-tab-about').click()
    save.click()
    # Each in its turn: its page, its field with the caret in it, and what to do.
    expect(page.locator('#settings-tab-schedules')).to_have_class("active")
    prompt = page.locator('[data-schedule="prompt"]')
    expect(prompt).to_be_focused()
    expect(page.locator('.field-wrong')).to_have_text("Напиши, что сделать агенту, или удали задачу.")
    expect(page.locator('.toast.error')).to_contain_text("пока не сохранены")
    prompt.fill("Собери отчёт")
    expect(page.locator('.field-wrong')).to_have_count(0)
    save.click()
    expect(page.locator('[data-ext="model"]')).to_be_focused()
    expect(page.locator('.field-wrong')).to_have_text("Впиши ID модели или удали карточку.")
    page.locator('[data-ext="model"]').fill("qwen")
    save.click()
    expect(page.locator('[data-tool-hook="command"]')).to_be_focused()
    page.locator('[data-action="hook-remove"]').click()
    save.click()
    expect(page.locator('.settings-modal')).to_have_count(0)


def test_a_command_begun_is_not_thrown_away_on_saving(page):  # noqa: F811
    opened(page, "commands")
    page.locator('[data-action="command-new"]').click()
    page.locator('#command-name').fill("review")
    page.locator('#settings-tab-about').click()
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('#command-name')).to_have_value("review")
    expect(page.locator('#command-error')).to_have_text("Команде нужен текст.")
    assert not sent(page, "save_settings")


def test_a_list_that_does_nothing_says_so_until_it_is_switched_on(page):  # noqa: F811
    opened(page, "mcp", use_mcp=False, mcp_enabled=[])
    note = page.locator('.settings-off')
    expect(note).to_be_hidden()  # no server chosen: nothing to warn about
    page.locator('[data-mcp="browser"]').check()
    expect(note).to_be_visible()
    note.locator('button').click()
    expect(note).to_be_hidden()
    expect(page.locator('#toggle-use_mcp')).to_be_checked()
    page.locator('#settings-tab-hooks').click()
    page.locator('[data-action="hook-add"]').click()
    expect(page.locator('.settings-off')).to_be_visible()
    expect(page.locator('.settings-off button')).to_have_count(0)  # the switch itself is right above it
    page.locator('#toggle-hooks_enabled').check()
    expect(page.locator('.settings-off')).to_be_hidden()


# Any file, and folders ---------------------------------------------------------------------------------------------------
def pick(page, tool):  # noqa: F811
    page.locator('#rule-tool').click()
    page.locator(f'[data-action="rule-pick"][data-value="{tool}"]').click()


def refuse(page):  # noqa: F811
    page.locator('#rule-list').evaluate("(node) => { node.value = 'permission_deny'; node.dispatchEvent(new Event('change', { bubbles: true })); }")


def test_any_file_is_kept_so_that_every_tool_like_it_is_held(page):  # noqa: F811
    opened(page, "permissions", permission_deny=["read_file"], permission_ask=["read_file(*)"])
    refuse(page)
    pick(page, "write_file")
    page.locator('[data-action="rule-save"]').click()
    # Opened again it is the same form with no path; one kept bare says less, so it opens as it is.
    page.locator('.rule-row', has_text="write_file(*)").locator('[data-action="rule-edit"]').click()
    expect(page.locator('#rule-tool')).to_contain_text("write_file")
    expect(page.locator('#rule-about')).to_have_value("")
    page.locator('[data-action="rule-cancel"]').click()
    page.locator('.rule-row').filter(has=page.locator('code', has_text=re.compile("^read_file$"))).locator('[data-action="rule-edit"]').click()
    expect(page.locator('#rule-text')).to_have_value("read_file")
    page.locator('[data-action="rule-cancel"]').click()
    pick(page, "write_file")
    page.locator('[data-action="rule-save"]').click()
    assert kept(page, "permission_deny") == ["read_file", "write_file(*)"]
    assert kept_last(page)["permission_allow"] == ["write_file"]


def test_a_folder_is_told_by_the_app_from_the_project(page):  # noqa: F811
    opened(page, "permissions")
    pick(page, "write_file")
    for told, wanted in (({"path": "F:\\\\work\\\\other", "full": "F:/work/other", "inside": ""}, "F:/work/other/*"),
                         ({"path": "F:\\\\work\\\\atlas", "full": "F:/work/atlas", "inside": "."}, "*"),
                         ({"path": "D:\\\\", "full": "D:/", "inside": ""}, "D:/*")):
        page.evaluate("(told) => { window.__fixture.projectFolder = told; }", told)
        page.locator('[data-action="rule-folder"]').click()
        expect(page.locator('#rule-about')).to_have_value(wanted)


# Save at the bottom keeps what stands in the forms ---------------------------------------------------------------------------
def elsewhere(page):  # noqa: F811
    page.locator('#settings-tab-about').click()


def test_a_rule_typed_and_not_added_is_kept_with_the_rest(page):  # noqa: F811
    opened(page, "permissions")
    refuse(page)
    page.locator('#rule-about').fill("git push*")
    elsewhere(page)
    assert kept(page, "permission_deny") == ["run_command(git push*)"]


def test_a_rule_begun_is_shown_and_never_becomes_wider_than_said(page):  # noqa: F811
    opened(page, "permissions")
    pick(page, "write_file")  # no path: "any file" is for the user's own press on the button
    elsewhere(page)
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('#rule-about')).to_be_focused()
    expect(page.locator('.field-wrong')).to_be_visible()
    assert not sent(page, "save_settings")
    page.locator('[data-action="rule-cancel"]').click()
    assert kept(page, "permission_allow") == []


def test_an_mcp_rule_chosen_and_not_added_is_kept_with_the_rest(page):  # noqa: F811
    opened(page, "mcp", mcp_approvals=[])
    page.locator('#mcp-rule-editor > summary').click()
    page.locator('#mcp-rule-tool').click()
    page.locator('[data-action="rule-pick"][data-value="browser/browser_click"]').click()
    page.locator('.rule-more > summary').click()
    page.locator('#rule-args').fill("nonsense")
    elsewhere(page)
    page.locator('[data-action="save-settings"]').click()
    # Right under the field, not at the end of the window.
    expect(page.locator('#rule-args + .field-wrong')).to_contain_text("JSON")
    assert not sent(page, "save_settings")
    page.locator('#rule-args').fill("")
    assert kept(page, "mcp_approvals") == [{"server": "browser", "tool": "browser_click", "args": None}]


def test_a_server_typed_and_not_saved_is_kept_with_the_rest(page):  # noqa: F811
    opened(page, "mcp")
    page.locator('#mcp-config-editor > summary').click()
    page.locator('#mcp-name').fill("github")
    elsewhere(page)
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('#mcp-command + .field-wrong')).to_be_visible()
    assert not sent(page, "save_settings") and not sent(page, "mcp_config")
    page.locator('#mcp-command').fill("npx")
    assert "github" in kept(page, "mcp_enabled")
    assert [row["name"] for row in sent(page, "mcp_config")] == ["github"]


def test_forms_opened_and_left_alone_hold_nothing_up(page):  # noqa: F811
    opened(page, "mcp", mcp_approvals=[])
    page.locator('#mcp-config-editor > summary').click()
    page.locator('#mcp-rule-editor > summary').click()
    page.locator('#settings-tab-permissions').click()
    refuse(page)
    refuse(page)
    page.locator('#rule-list').evaluate("(node) => { node.value = 'permission_allow'; node.dispatchEvent(new Event('change', { bubbles: true })); }")
    page.locator('[data-action="rule-by-hand"]').click()
    assert kept(page, "permission_allow") == [] and not sent(page, "mcp_config")


# A server's name, and what goes with it ------------------------------------------------------------------------------------------
def renames(page, others=("filesystem",)):  # noqa: F811
    """The app's side of a rename: its own code, as the bridge calls it."""
    asked, catalog = [], page.evaluate("window.__fixture.catalog()")

    def answer(_method, raw):
        args = json.loads(raw)
        asked.append(args)
        if args["action"] == "get":
            return json.dumps({"error": None, "result": {"transport": "stdio", "command": "npx", "args": [], "env": {"TOKEN": "********"}}})
        told = catalog
        if args.get("was"):
            catalog["mcp"] = [{**row, "name": args["name"]} if row["name"] == args["was"] else row for row in catalog["mcp"]]
            draft, look = Rename(args["was"], args["name"], [args["was"], *others]).settings(args.get("draft") or {})
            told = {**catalog, "renamed": {"draft": draft, "look": look}}
        return json.dumps({"error": None, "result": told})
    page.expose_function("fixtureAnswer", answer)
    page.evaluate("() => { window.fixtureAnswers = ['mcp_config']; }")
    return asked


def rename(page, name="web", was="browser"):  # noqa: F811
    page.locator(f'header [data-action="mcp-edit"][data-name="{was}"]').click()
    page.locator('#mcp-name').fill(name)


def test_a_server_renamed_takes_its_rules_along_and_no_other_servers_place(page):  # noqa: F811
    opened(page, "mcp", mcp_enabled=["browser"], permission_deny=["mcp__browser__browser_click", "browser__run(x)", "mcp__browser2__a"],
           mcp_approvals=[{"server": "browser", "tool": "*", "args": None}, {"server": "filesystem", "tool": "read", "args": None}],
           hooks=[{"id": "h1", "event": "pre_tool_use", "match": "mcp__browser__browser_click|mcp__browser2__a|write_file", "command": "check"}])
    asked = renames(page)
    page.locator('header [data-action="mcp-edit"][data-name="browser"]').click()
    page.locator('#mcp-name').fill("filesystem")
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator('#mcp-name + .field-wrong')).to_have_text("Сервер с таким именем уже есть.")
    page.locator('#mcp-name').fill("web")
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator('#mcp-rules')).to_contain_text("web / все инструменты")
    expect(page.locator('#mcp-renamed')).to_have_count(0)  # all of it could be told
    last = asked[-1]
    assert (last["name"], last["was"], last["config"]["env"]) == ("web", "browser", {"TOKEN": "********"})
    assert kept(page, "mcp_enabled") == ["web"]
    saved = kept_last(page)
    assert [row["server"] for row in saved["mcp_approvals"]] == ["web", "filesystem"]
    assert saved["permission_deny"] == ["mcp__web__browser_click", "web__run(x)", "mcp__browser2__a"]
    assert [hook["match"] for hook in saved["hooks"]] == ["mcp__web__browser_click|mcp__browser2__a|write_file"]


def test_the_page_and_the_app_rename_alike_and_name_what_they_cannot(page):  # noqa: F811
    was, name, others, rules = RENAMED_RULES[0]
    _was, _name, _others, hooks = RENAMED_HOOKS[0]
    others = ["github", "network"]
    opened(page, "mcp", mcp_enabled=[was], permission_ask=[], permission_deny=[text for text, _new in rules], mcp_approvals=[],
           hooks=[{"id": f"hook-{at}", "event": "pre_tool_use", "match": text, "command": f"check {at}"} for at, (text, _new) in enumerate(hooks)])
    renames(page, others)
    rename(page, name)
    # Named by Save too, when the server's form was only filled in: the window waits for it once.
    page.locator('[data-action="save-settings"]').click()
    look = page.locator('#mcp-renamed')
    expect(look).to_be_visible()
    expect(look).to_contain_text("Сервер «browser» теперь называется «web»")
    expect(look.locator('.rule-row code')).to_have_text([text for text, new in [*rules, *hooks] if new is None])
    saved = kept_last(page)
    assert saved["permission_deny"] == [text if new is None else new for text, new in rules]
    assert [hook["match"] for hook in saved["hooks"]] == [text if new is None else new for text, new in hooks]
    # One put right is not named any more.
    look.locator('[data-tab="permissions"]').first.click()
    page.locator('.rule-row').filter(has=page.locator('code', has_text=re.compile(r"^mcp__bro\*$"))).locator('[data-action="rule-remove"]').click()
    page.locator('#settings-tab-mcp').click()
    expect(look.locator('.rule-row')).to_have_count(sum(new is None for _text, new in [*rules, *hooks]) - 1)
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)


def test_the_browsers_switch_finds_it_under_its_new_name(page):  # noqa: F811
    page.evaluate("""() => { const catalog = window.__fixture.catalog;
      window.__fixture.catalog = () => { const all = catalog(); Object.assign(all.mcp[0], { name: 'web', browser: true }); return all; }; }""")
    opened(page, "browser", use_mcp=True, mcp_enabled=["web"])
    switch = page.locator('#browser-for-agent')
    expect(switch).to_be_checked()
    switch.uncheck()
    switch.check()
    assert kept(page, "mcp_enabled") == ["web"]


def test_a_rule_open_in_its_form_is_that_rule_after_the_servers_new_name(page):  # noqa: F811
    opened(page, "permissions", mcp_enabled=["browser"], permission_deny=["mcp__browser__*"])
    page.locator('[data-action="rule-edit"]').click()
    page.locator('#settings-tab-mcp').click()
    renames(page)
    rename(page)
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator('#mcp-config-editor')).not_to_have_attribute("open", "")
    page.locator('#settings-tab-permissions').click()
    expect(page.locator('#rule-text')).to_have_value("mcp__web__*")
    # Typed over and not added yet, it follows as well.
    page.locator('#rule-text').fill("mcp__web__evaluate")
    page.locator('#settings-tab-mcp').click()
    rename(page, "net", "web")
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator('#mcp-config-editor')).not_to_have_attribute("open", "")
    page.locator('#settings-tab-permissions').click()
    expect(page.locator('#rule-text')).to_have_value("mcp__net__evaluate")
    assert kept(page, "permission_deny") == ["mcp__net__evaluate"]


def test_a_servers_form_put_aside_loses_nothing(page):  # noqa: F811
    opened(page, "mcp", mcp_enabled=["browser"])
    asked = renames(page)
    form, command = page.locator('#mcp-config-editor'), page.locator('#mcp-command')
    pencil = lambda name: page.locator(f'header [data-action="mcp-edit"][data-name="{name}"]')  # noqa: E731
    pencil("browser").click()
    # Left alone and folded, it is a new server's form again.
    form.locator('> summary').click()
    page.locator('#settings-tab-permissions').click()
    page.locator('#settings-tab-mcp').click()
    expect(form.locator('> summary')).not_to_contain_text("browser")
    # Its own pencil folds it with what was typed, and opens it again.
    pencil("browser").click()
    command.fill("mine")
    pencil("browser").click()
    expect(form).not_to_have_attribute("open", "")
    pencil("browser").click()
    expect(form).to_have_attribute("open", "")
    expect(command).to_have_value("mine")
    # Another one's asks first.
    away(page)
    pencil("filesystem").click()
    page.locator('.settings-confirm [data-confirm="no"]').click()
    expect(command).to_have_value("mine")
    # Folded by its heading, it is asked about on closing and taken along by Save.
    form.locator('> summary').click()
    page.locator('.settings-modal .modal-header [data-action="close-modal"]').click()
    page.locator('[data-action="settings-keep"]').click()
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    assert [(row["name"], row["config"]["command"]) for row in asked if row["action"] == "save"] == [("browser", "mine")]
    # Let go by the user's own word.
    page.evaluate("() => { window.__fixture.calls.length = 0; }")
    page.locator('[data-action="settings"]').first.click()
    page.locator('#settings-tab-mcp').click()
    pencil("browser").click()
    command.fill("other")
    pencil("filesystem").click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(page.locator('#mcp-name')).to_have_value("filesystem")
    expect(command).to_have_value("npx")


def test_a_server_the_user_set_up_is_asked_about_though_it_can_come_back(page):  # noqa: F811
    page.evaluate("""() => { const catalog = window.__fixture.catalog;
      window.__fixture.catalog = () => { const all = catalog(); all.mcp[0].overridden = true; return all; }; }""")
    opened(page, "mcp")
    page.locator('[data-action="mcp-remove"][data-name="browser"]').click()
    expect(page.get_by_text("Удалить сервер «browser»?")).to_be_visible()
    assert not sent(page, "mcp_config")


def test_variables_that_cannot_be_read_say_so_in_words(page):  # noqa: F811
    opened(page, "mcp")
    page.locator('#mcp-config-editor > summary').click()
    page.locator('#mcp-name').fill("one")
    page.locator('#mcp-command').fill("npx")
    add, save, wrong = page.locator('#mcp-stdio [data-action="mcp-pair-add"]'), page.locator('[data-action="mcp-save"]'), page.locator('.field-wrong')
    add.click()
    page.locator('#mcp-env-0').fill('{"A": "1"')
    add.click()
    expect(page.locator('#mcp-env-1')).to_be_visible()
    save.click()
    expect(wrong).to_contain_text("Не получилось разобрать")
    page.locator('#mcp-env-0').fill("A=1")
    page.locator('#mcp-env-1').fill("A=2")
    save.click()
    expect(wrong).to_contain_text("уже есть")
    page.locator('#mcp-stdio [data-action="mcp-pair-remove"]').nth(1).click()
    page.locator('#mcp-stdio [data-action="mcp-pairs-raw"]').click()
    page.locator('#mcp-env').fill('{"": "x"}')
    save.click()
    expect(page.locator('#mcp-env + .field-wrong, #mcp-env ~ .field-wrong')).to_have_text("Впиши имя.")
    assert not sent(page, "mcp_config")


# The search through Settings ---------------------------------------------------------------------------------------------------------
def test_what_was_found_stays_while_the_engine_tells_its_tools(page):  # noqa: F811
    opened(page, "permissions")
    search = page.locator('#settings-search')
    search.fill("git")
    expect(page.locator('.settings-hit').first).to_be_visible()
    page.evaluate("""() => { const tools = window.__fixture.catalog().tools; window.__fixture.send('tools', { ...tools, builtins: [...tools.builtins, { name: 'brand_new', description: 'New' }] }); }""")
    page.wait_for_timeout(100)
    expect(page.locator('.settings-hit').first).to_be_visible()
    # Cleared, the page is there with what came meanwhile.
    search.fill("")
    page.locator('#rule-tool').click()
    expect(page.locator('[data-action="rule-pick"][data-value="brand_new"]')).to_be_visible()
