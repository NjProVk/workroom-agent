"""The rules about calls (Settings -> Permissions and MCP), the form of an MCP server, and what is refused on
saving, shown at its place."""
import json

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services import external_models, schedules  # noqa: E402
from sim_gui.services.settings import clean_hooks  # noqa: E402
from sim_gui.services.wrong import said  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)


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
    assert sent(page, "mcp_config")[-1] == {"action": "save", "name": "github", "config": {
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
    assert sent(page, "mcp_config") == [{"action": "remove", "name": "filesystem"}]


# Settings -> Permissions ------------------------------------------------------------------------------------------
def test_a_rule_is_put_together_and_changed_in_the_same_form(page):  # noqa: F811
    opened(page, "permissions", permission_deny=["mcp__db__*"], permission_ask=["edit_file(config/*)"])
    page.locator('#rule-about').fill("git status*")
    page.locator('[data-action="rule-save"]').click()
    expect(page.locator('.rule-row').first).to_contain_text("run_command(git status*)")
    # A file's path is chosen, and told from the project's folder.
    page.evaluate("window.fixtureFolder = 'F:\\\\work\\\\atlas\\\\src'")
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
    page.locator('#toggle-hooks_enabled').check()
    expect(page.locator('.settings-off')).to_be_hidden()
