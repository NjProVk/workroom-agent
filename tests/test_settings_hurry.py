"""Someone in a hurry in Settings: a key pressed over what was typed, a button pressed twice, a form left for another
page, a profile saved before the settings are. Nothing typed goes without a word, and nothing is added unasked."""
import json

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services.settings import Settings  # noqa: E402
from test_connection_page import calls, open_tab  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_settings_keep import CLOSE, SAVE, asks_about, pick, put  # noqa: E402

WINDOW, ASKED = ".settings-modal", ".settings-confirm"
SERVERS = '{"mcpServers": {"notes": {"command": "python", "args": ["notes.py"]}}}'


def reply(page, body):  # noqa: F811
    """What the made-up app answers with, or how late (tests/ui_fixture.js)."""
    page.evaluate("(body) => { window.__fixtureReply = new Function('method', 'args', body); }", body)


def twice(page, selector):  # noqa: F811
    page.evaluate("(selector) => { for (let i = 0; i < 2; i++) document.querySelector(selector)?.click(); }", selector)


def go(page, tab):  # noqa: F811
    page.locator(f"#settings-tab-{tab}").click()


def answer(page, word="no"):  # noqa: F811
    page.locator(f'{ASKED} [data-confirm="{word}"]').click()


def discard(page):  # noqa: F811
    page.locator(CLOSE).click()
    page.locator(f'{ASKED} [data-action="settings-discard"]').click()
    expect(page.locator(WINDOW)).to_have_count(0)


def test_looking_through_every_page_changes_nothing(page, tmp_path):  # noqa: F811
    """With the app's own values the window closes without a question: a field that reads back something else than it was
    given would make a change of a look round."""
    put(page, **{key: value for key, value in json.loads(json.dumps(Settings(tmp_path).values, default=str)).items() if key != "language"})
    open_tab(page, "profiles")
    reply(page, "return method === 'settings_import' ? { result: null } : null;")
    page.locator('[data-action="settings-import"]').click()  # any button that may change something has the values compared
    tabs = page.eval_on_selector_all('[data-action="settings-tab"]', "(nodes) => nodes.map((node) => node.dataset.tab)")
    for name in tabs:
        go(page, name)
    page.locator(CLOSE).click()
    expect(page.locator(WINDOW)).to_have_count(0)
    assert len(tabs) > 30


# Profiles, and what changes under the open window ---------------------------------------------------------------------
def test_a_profile_takes_what_was_changed_and_not_saved(page):  # noqa: F811
    open_tab(page, "agent")
    page.locator('[data-setting="model_context_tokens"]').fill("50000")
    go(page, "profiles")
    page.locator("#profile-new-name").fill("Для дома")
    page.locator('[data-action="profile-save"]').click()
    expect(page.locator(".toast")).to_have_text("Профиль «Для дома» сохранён вместе с тем, что ты сейчас изменил в настройках")
    methods = page.evaluate("window.__fixture.calls.map((call) => call.method)")
    assert methods.index("save_settings") < methods.index("profile_save") and calls(page, "save_settings")[-1]["model_context_tokens"] == 50000
    go(page, "agent")
    expect(page.locator('[data-setting="model_context_tokens"]')).to_have_value("50000")
    page.locator(CLOSE).click()
    expect(page.locator(WINDOW)).to_have_count(0)


def test_a_profile_waits_for_what_cannot_be_saved_and_keeps_its_name(page):  # noqa: F811
    open_tab(page, "prompts")
    page.locator('[data-action="prompt-new"]').first.click()
    page.locator("#prompt-description").fill("Без текста")
    go(page, "profiles")
    page.locator("#profile-new-name").fill("Для дома")
    page.locator('[data-action="profile-save"]').click()
    expect(page.locator("#prompt-error")).not_to_be_empty()
    assert not calls(page, "profile_save")
    go(page, "profiles")
    expect(page.locator("#profile-new-name")).to_have_value("Для дома")


def test_a_profiles_name_is_taken_by_the_press_that_saves_it(page):  # noqa: F811
    """On a slow computer the answer comes later than Esc, and there is nothing left to ask about."""
    page.locator('[data-action="settings"]').first.click()
    go(page, "profiles")
    reply(page, "if (method === 'profile_save') return { delay: 400 };")
    page.locator("#profile-new-name").fill("Облако")
    page.locator('[data-action="profile-save"]').click()
    expect(page.locator("#profile-new-name")).to_have_value("")
    page.keyboard.press("Escape")
    expect(page.locator(WINDOW)).to_have_count(0)
    expect(page.locator("#profile-chip")).to_contain_text("Облако")
    # What could not be saved stands in its field again.
    page.locator('[data-action="settings"]').first.click()
    go(page, "profiles")
    reply(page, "if (method === 'profile_save') return { error: 'The disk is full' };")
    page.locator("#profile-new-name").fill("Свой сервер")
    page.locator('[data-action="profile-save"]').click()
    expect(page.locator("#profile-new-name")).to_have_value("Свой сервер")
    page.keyboard.press("Escape")
    expect(page.locator(ASKED)).to_be_visible()


def test_renaming_and_deleting_a_profile_leave_the_other_pages_alone(page):  # noqa: F811
    put(page, settings_profiles=[{"id": "p1", "name": "Work", "saved": 1795000000}, {"id": "p2", "name": "Old", "saved": 1795000000}])
    open_tab(page, "agent")
    page.locator('[data-setting="model_context_tokens"]').fill("50000")
    go(page, "profiles")
    page.locator('[data-action="profile-rename"][data-id="p1"]').click()
    page.locator(".profile-rename-input").fill("Job")
    page.locator(".profile-rename-input").press("Enter")
    expect(page.locator('[data-profile="p1"]')).to_contain_text("Job")
    # It goes with its key, for good: asked about, by its name, and a double click is no answer. So is writing over it.
    page.locator('[data-action="profile-delete"][data-id="p2"]').dblclick()
    expect(page.locator(".settings-confirm")).to_contain_text("Удалить профиль «Old»?")
    answer(page, "no")
    expect(page.locator('[data-profile="p2"]')).to_have_count(1)
    page.locator('[data-action="profile-overwrite"][data-id="p2"]').click()
    expect(page.locator(".settings-confirm")).to_contain_text("Перезаписать профиль «Old»?")
    answer(page, "no")
    assert not calls(page, "profile_save") and not calls(page, "profile_delete")
    page.locator('[data-action="profile-delete"][data-id="p2"]').click()
    answer(page, "yes")
    expect(page.locator('[data-profile="p2"]')).to_have_count(0)
    go(page, "agent")
    expect(page.locator('[data-setting="model_context_tokens"]')).to_have_value("50000")
    asks_about(page)


@pytest.mark.parametrize("mine", [True, False])
def test_a_profile_that_says_otherwise_asks_whose_word_it_is(page, mine):  # noqa: F811
    put(page, settings_profiles=[{"id": "p1", "name": "Work", "saved": 1795000000}], model_context_tokens=30000, max_tool_concurrency=2)
    open_tab(page, "agent")
    page.locator('[data-setting="model_context_tokens"]').fill("50000")
    go(page, "profiles")
    reply(page, "if (method !== 'profile_apply') return null; const s = window.__fixture.settings; Object.assign(s, { model_context_tokens: 8000, max_tool_concurrency: 7 }); return { result: { ...s } };")
    page.locator('[data-action="profile-apply"]').click()
    answer(page, "no" if mine else "yes")
    go(page, "agent")
    expect(page.locator('[data-setting="model_context_tokens"]')).to_have_value("50000" if mine else "8000")
    expect(page.locator('[data-setting="max_tool_concurrency"]')).to_have_value("7")


def test_what_is_kept_by_itself_is_not_called_unsaved(page):  # noqa: F811
    put(page, proxies=[])
    open_tab(page, "agent")
    page.locator(SAVE).click()  # fields the made-up settings lack are filled in: from here on nothing differs by itself
    expect(page.locator(WINDOW)).to_have_count(0)
    open_tab(page, "proxies")
    page.locator('[data-action="proxy-add"]').click()
    page.locator("#proxy-host").fill("proxy.example.com")
    page.locator("#proxy-port").fill("1080")
    page.locator('[data-action="proxy-save"]').click()
    expect(page.locator("#proxy-host")).to_have_count(0)
    page.evaluate("() => window.__fixture.send('settings', { ...window.__fixture.settings, proxies: [{ id: 'p', name: 'proxy-1' }] })")
    go(page, "agent")
    for _ in range(2):  # something moved and put back
        page.locator("#toggle-planning_enabled").click()
    page.locator(CLOSE).click()
    expect(page.locator(WINDOW)).to_have_count(0)


def test_a_rule_from_a_chats_card_is_not_lost_by_the_open_window(page):  # noqa: F811
    put(page, permission_deny=[], permission_allow=["read_file"])
    open_tab(page, "agent")
    page.locator('[data-setting="model_context_tokens"]').fill("50000")
    page.evaluate("() => window.__fixture.send('settings', { ...window.__fixture.settings, permission_deny: ['run_command(rm *)'] })")
    page.locator(SAVE).click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'save_settings')")
    saved = calls(page, "save_settings")[-1]
    assert (saved["permission_deny"], saved["permission_allow"], saved["model_context_tokens"]) == (["run_command(rm *)"], ["read_file"], 50000)


# Keys ------------------------------------------------------------------------------------------------------------------
def test_a_key_for_another_window_asks_as_the_cross_does(page):  # noqa: F811
    open_tab(page, "prompts")
    page.locator('[data-action="prompt-new"]').first.click()
    text = page.locator("#prompt-text")
    text.fill("Мой длинный промпт")
    page.keyboard.press("Control+Comma")
    expect(text).to_have_value("Мой длинный промпт")
    for key in ("Control+K", "F1"):
        page.keyboard.press(key)
        expect(page.locator(ASKED)).to_contain_text("Изменения не сохранены")
        page.keyboard.press("Escape")
        expect(page.locator(ASKED)).to_have_count(0)
        expect(text).to_have_value("Мой длинный промпт")
    # Let go, the window that was wanted opens; and it was only that once.
    page.keyboard.press("Control+K")
    page.locator('[data-action="settings-discard"]').last.click()
    expect(page.locator(".search-modal")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#modal-root > *")).to_have_count(0)


def test_esc_leaves_only_the_form_it_is_pressed_in_and_asks(page):  # noqa: F811
    open_tab(page, "mcp")
    page.locator("#mcp-config-editor > summary").click()
    page.locator("#mcp-name").fill("github")
    page.locator('[data-mcp="browser"]').focus()
    page.keyboard.press("Escape")  # beside the form: the window is what is being left
    expect(page.locator(ASKED)).to_contain_text("Изменения не сохранены")
    page.locator('[data-action="settings-keep"]').click()
    expect(page.locator("#mcp-name")).to_have_value("github")
    page.locator("#mcp-name").focus()
    page.keyboard.press("Escape")
    answer(page)
    expect(page.locator("#mcp-name")).to_have_value("github")
    expect(page.locator("#mcp-name")).to_be_focused()
    page.keyboard.press("Escape")
    answer(page, "yes")
    expect(page.locator("#mcp-config-editor")).not_to_have_attribute("open", "")
    for tab, opener, field in (("prompts", "prompt-new", "#prompt-text"), ("webhooks", "webhook-add", "#hook-instructions"), ("commands", "command-new", "#command-text")):
        go(page, tab)
        page.locator(f'[data-action="{opener}"]').first.click()
        page.locator(field).focus()
        page.keyboard.press("Escape")  # nothing typed, nothing asked
        expect(page.locator(field)).to_have_count(0)
        page.locator(f'[data-action="{opener}"]').first.click()
        page.locator(field).fill("Длинный текст")
        page.keyboard.press("Escape")
        answer(page)
        expect(page.locator(field)).to_have_value("Длинный текст")
        page.keyboard.press("Escape")
        answer(page, "yes")
        expect(page.locator(field)).to_have_count(0)
    expect(page.locator(WINDOW)).to_be_visible()


# Secrets and locks -----------------------------------------------------------------------------------------------------
def test_a_typed_secret_is_kept_by_save_and_asked_about(page):  # noqa: F811
    open_tab(page, "locks")
    page.locator("#locks-tab-secrets").click()
    page.locator("#secret-value").fill("correct-horse-battery")
    asks_about(page)
    go(page, "general")
    page.locator(SAVE).click()
    # Without a name it cannot be kept: its page is opened and its field says so.
    expect(page.locator("#secret-name")).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#secret-value")).to_have_value("correct-horse-battery")
    assert not calls(page, "save_settings")
    page.locator("#secret-name").fill("Shop password")
    page.locator(SAVE).click()
    expect(page.locator(WINDOW)).to_have_count(0)
    assert calls(page, "secrets_save")[-1]["value"] == "correct-horse-battery"
    # Let go, it does not wait in the page for the next time.
    open_tab(page, "locks")
    page.locator("#secret-name").fill("Another")
    discard(page)
    open_tab(page, "locks")
    expect(page.locator("#secret-name")).to_have_value("")


def test_a_path_to_close_is_kept_by_save(page):  # noqa: F811
    put(page, locks_enabled=True)
    open_tab(page, "locks")
    page.locator("#lock-new").fill("private/")
    asks_about(page)
    page.locator(SAVE).click()
    expect(page.locator(WINDOW)).to_have_count(0)
    assert calls(page, "locks_add")[-1]["rule"] == "private/"


# Rules -----------------------------------------------------------------------------------------------------------------
def test_a_whole_server_is_let_through_by_its_own_button_only(page):  # noqa: F811
    put(page, mcp_approvals=[])
    open_tab(page, "mcp")

    def chosen():
        page.locator("#mcp-rule-editor > summary").click()
        page.locator("#mcp-rule-tool").click()
        page.locator('[data-action="rule-pick"][data-value="browser/*"]').click()
    chosen()
    page.locator(SAVE).click()
    expect(page.locator("#mcp-rule-tool")).to_have_attribute("aria-invalid", "true")
    assert not calls(page, "save_settings")
    page.locator('[data-action="mcp-rule-cancel"]').click()
    expect(page.locator("#mcp-rule-editor")).not_to_have_attribute("open", "")
    # Folded, whichever way, the form has let go of the choice.
    chosen()
    page.locator("#mcp-rule-editor > summary").click()
    chosen()
    expect(page.locator("#mcp-rule-tool")).to_contain_text("browser")
    page.locator('[data-action="mcp-rule-by-hand"]').click()
    page.locator("#rule-tool").fill("typed")
    page.locator("#mcp-rule-editor > summary").click()
    answer(page)
    expect(page.locator("#rule-tool")).to_have_value("typed")
    page.locator("#mcp-rule-editor > summary").click()
    answer(page, "yes")
    page.locator(SAVE).click()
    expect(page.locator(WINDOW)).to_have_count(0)
    assert calls(page, "save_settings")[-1]["mcp_approvals"] == []


def test_a_rule_taken_out_while_it_is_changed_stays_out(page):  # noqa: F811
    put(page, permission_allow=["run_command(git push*)", "run_command(git log*)"])
    open_tab(page, "permissions")
    pencils = page.locator('[data-action="rule-edit"]')
    pencils.first.click()
    page.locator("#rule-about").fill("git pull*")
    pencils.nth(1).click()  # another one's pencil asks before the typed text goes
    answer(page)
    expect(page.locator("#rule-about")).to_have_value("git pull*")
    page.locator('[data-action="rule-remove"][data-list="permission_allow"]').first.click()
    expect(page.locator("#rule-about")).to_have_value("")
    page.locator(SAVE).click()
    expect(page.locator(WINDOW)).to_have_count(0)
    assert calls(page, "save_settings")[-1]["permission_allow"] == ["run_command(git log*)"]


def test_long_arguments_leave_the_bin_in_sight(page):  # noqa: F811
    put(page, mcp_approvals=[{"server": "browser", "tool": "browser_click", "args": {"url": "https://example.com/" + "a" * 300, "body": "b " * 200}}])
    open_tab(page, "mcp")
    bin_ = page.locator('[data-action="mcp-rule-remove"]')
    expect(bin_).to_be_visible()
    assert page.evaluate("(() => { const main = document.querySelector('#settings-main'); return main.scrollWidth <= main.clientWidth && "
                         "document.querySelector('[data-action=\"mcp-rule-remove\"]').getBoundingClientRect().right <= main.getBoundingClientRect().right; })()")


# Servers of tools ------------------------------------------------------------------------------------------------------
def test_pasted_servers_are_kept_and_leave_the_switches_alone(page):  # noqa: F811
    put(page, mcp_enabled=[])
    open_tab(page, "mcp")
    box = page.locator("#mcp-json")
    page.locator('[data-keep="json"] > summary').click()
    box.fill(SERVERS)
    page.locator('[data-mcp="browser"]').check()
    page.evaluate("() => window.__fixture.send('tools', window.__fixture.catalog().tools)")
    expect(box).to_have_value(SERVERS)
    asks_about(page)
    reply(page, "if (method === 'mcp_import') window.__fixture.send('settings', Object.assign(window.__fixture.settings, { mcp_enabled: ['notes'] })); return null;")
    page.locator(SAVE).click()
    expect(page.locator(WINDOW)).to_have_count(0)
    assert calls(page, "mcp_import")[-1]["text"] == SERVERS and sorted(calls(page, "save_settings")[-1]["mcp_enabled"]) == ["browser", "notes"]


def test_a_server_that_is_off_stays_off_after_a_change(page):  # noqa: F811
    put(page, use_mcp=True, mcp_enabled=["browser"])
    open_tab(page, "mcp")
    reply(page, "return method === 'mcp_config' && args.action === 'get' ? { result: { transport: 'stdio', command: 'python', args: ['fs.py'], env: {} } } : null")
    page.locator('header [data-action="mcp-edit"][data-name="filesystem"]').click()
    page.locator("#mcp-command").fill("python3")
    page.locator('[data-action="mcp-save"]').click()
    expect(page.locator("#mcp-config-editor")).not_to_have_attribute("open", "")
    expect(page.locator('[data-mcp="filesystem"]')).not_to_be_checked()


def test_the_tools_that_came_are_shown_while_the_search_is_typed_in(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture; f.kept = structuredClone(f.catalog().tools); const old = f.catalog;
      f.catalog = () => ({ ...old(), tools: { builtins: [], mcp: {} } }); }""")
    open_tab(page, "builtins")
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'mcp_live')")
    page.evaluate("() => window.__fixture.send('probe', true)")
    page.locator("#tool-search").click()
    page.keyboard.type("rea")
    page.evaluate("() => { window.__fixture.send('tools', window.__fixture.kept); window.__fixture.send('probe', false); }")
    page.keyboard.type("d")
    expect(page.locator("#tool-search")).to_have_value("read")
    expect(page.locator(".tool-row:not([hidden])").first).to_contain_text("read")
    expect(page.locator('[data-action="tools-refresh"]').first).to_be_enabled()


def test_a_servers_button_asks_the_app_about_that_server(page):  # noqa: F811
    """The call itself: news made up by a check come whatever the button has asked for."""
    page.evaluate("""() => { const f = window.__fixture, old = f.catalog;
      f.catalog = () => { const all = old(); return { ...all, tools: { ...all.tools, mcp: { filesystem: { status: 'failed', error: 'ImportError', tools: [] } } } }; }; }""")
    open_tab(page, "mcp")
    page.locator('[data-action="mcp-load"][data-name="browser"]').click()
    page.locator('.mcp-error [data-action="mcp-restart"][data-name="filesystem"]').click()
    page.locator('[data-action="tools-refresh"]').click()
    assert [call.get("server") for call in calls(page, "mcp_live")] == ["browser", "filesystem", None]


# One press, one thing --------------------------------------------------------------------------------------------------
def test_a_button_pressed_twice_adds_one(page):  # noqa: F811
    reply(page, "return ['webhook_save', 'channel_save', 'secrets_save', 'schedule_run'].includes(method) ? { delay: 150 } : null")
    open_tab(page, "webhooks")
    page.locator('[data-action="webhook-add"]').click()
    page.locator("#hook-name").fill("Parser")
    page.locator("#hook-project").fill("F:/work/atlas")
    twice(page, '[data-action="webhook-save"]')
    page.locator("#settings-tab-general").click()
    page.locator(SAVE).click()  # and the window's own Save waits for it
    expect(page.locator(".toast").first).to_be_visible()
    assert len(calls(page, "webhook_save")) == 1
    if page.locator(WINDOW).count():
        page.locator(CLOSE).click()
    open_tab(page, "notifications")
    page.locator('[data-action="channel-add"]').click()
    page.locator("[data-channel-secret]").first.fill("https://example.com/x")
    twice(page, '[data-action="channel-save"]')
    expect(page.locator("[data-channel-secret]")).to_have_count(0)
    go(page, "locks")
    page.locator("#locks-tab-secrets").click()
    page.locator("#secret-name").fill("Shop")
    page.locator("#secret-value").fill("correct-horse")
    twice(page, '[data-action="secret-save"]')
    expect(page.locator(".secret-row")).to_have_count(1)
    assert (len(calls(page, "channel_save")), len(calls(page, "secrets_save"))) == (1, 1)
    # The press over, the button works again.
    page.locator("#secret-name").fill("Shop 2")
    page.locator("#secret-value").fill("correct-horse")
    page.locator('[data-action="secret-save"]').click()
    expect(page.locator(".secret-row")).to_have_count(2)


def test_a_question_left_with_its_window_does_not_hold_its_button(page):  # noqa: F811
    page.evaluate("""() => { const catalog = window.__fixture.catalog;
      window.__fixture.catalog = () => { const all = catalog(); all.mcp[0].own = true; return all; }; }""")
    for _ in range(2):
        open_tab(page, "mcp")
        page.locator('[data-action="mcp-remove"][data-name="browser"]').click()
        expect(page.locator(ASKED)).to_contain_text("Удалить сервер «browser»?")
        page.evaluate("document.querySelector('.settings-modal [data-action=\"settings-discard\"]').click()")
        expect(page.locator(WINDOW)).to_have_count(0)


def test_what_is_being_saved_cannot_be_called_back(page):  # noqa: F811
    open_tab(page, "agent")
    page.locator('[data-setting="model_context_tokens"]').fill("50000")
    reply(page, "return method === 'save_settings' ? { delay: 700 } : null")
    page.locator(SAVE).click()
    expect(page.locator('.settings-footer [data-action="settings-discard"]')).to_be_disabled()
    page.keyboard.press("Control+K")
    page.locator(CLOSE).click()
    expect(page.locator(f"{WINDOW}, .search-modal")).to_have_count(1)
    expect(page.locator(".toast")).to_contain_text("Настройки сохранены")
    expect(page.locator("#modal-root > *")).to_have_count(0)


def test_an_address_the_library_could_not_take_stays_typed(page):  # noqa: F811
    put(page, project_library=True)
    page.evaluate("() => { const node = document.createElement('button'); node.dataset.action = 'library-open'; document.body.append(node); node.click(); node.remove(); }")
    url = page.locator("#library-url")
    url.fill("https://docs.example.com/a/long/address")
    reply(page, "return method === 'library' && args.action === 'add_url' ? { error: 'no network' } : null")
    page.locator('[data-action="library-url"]').click()
    expect(page.locator(".toast")).to_contain_text("no network")
    expect(url).to_have_value("https://docs.example.com/a/long/address")
    reply(page, "return null")
    page.locator('[data-action="library-url"]').click()
    expect(url).to_have_value("")


def test_what_is_refused_opens_its_page_at_its_field(page):  # noqa: F811
    page.expose_function("fixtureAnswer", lambda _method, _args: json.dumps({"result": None, "error": "Voice input: no", "wrong":
                         {"key": "wrongAddress", "values": {}, "tab": "", "row": None, "field": "voice_url"}}))
    page.evaluate("() => { window.fixtureAnswers = ['save_settings']; }")
    open_tab(page, "general")
    page.locator(SAVE).click()
    expect(page.locator('[data-setting="voice_url"]')).to_be_focused()
    expect(page.locator(".field-wrong")).to_have_text("Адрес начинается с http:// или https://, без логина и пароля внутри.")
