"""Saving settings, switching a profile or importing settings leaves an open chat its own permission mode and model:
the app-wide ones are for new chats, and could be laxer than what the user chose here."""
import json

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_nothing_lost import chat  # noqa: F401,E402 (fixture)
from test_qt_bridge import FakeProcess  # noqa: E402

LABEL = {"default": "Спрашивать", "bypassPermissions": "Полный доступ", "acceptEdits": "Правки", "plan": "Только смотреть"}


def app_wide(page, **values):  # noqa: F811
    """Settings as they were when the page was opened."""
    page.evaluate("(values) => { Object.assign(window.__fixture.settings, values); window.__fixture.send('settings', window.__fixture.settings); }", values)


def open_chat(page, **options):  # noqa: F811
    page.evaluate("(options) => Object.assign(window.__fixture.session.options, options)", options)
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    page.wait_for_selector("#messages [data-message]")


def new_chat(page):  # noqa: F811
    page.locator('[data-action="new"]').first.click()
    expect(page.locator("#messages [data-message]")).to_have_count(0)


def pick(page, kind, value):  # noqa: F811
    page.locator(f"#{kind}-button").click()
    page.locator(f'#popover [data-value="{value}"]').click()


def save(page, **values):  # noqa: F811
    """The Settings window saved, with only this changed in it."""
    page.locator('[data-action="settings"]').first.click()
    page.wait_for_selector(".settings-modal")
    tabs = {"font_size": "accessibility", "permission_mode": "permissions", "model": "model", "ollama_host": "model"}
    for key, value in values.items():
        page.locator(f'[data-action="settings-tab"][data-tab="{tabs[key]}"]').click()
        if key == "permission_mode":  # cards to choose from, not a field
            page.locator(f'.mode-card[data-value="{value}"]').click()
            continue
        field = page.locator(f'#setting-{key}')
        if field.evaluate("node => node.tagName") == "SELECT":
            field.select_option(value)
        else:
            field.fill(str(value))
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_selector(".settings-modal", state="detached")


def sent(page, text="go on"):  # noqa: F811
    page.locator("#prompt").fill(text)
    page.locator("#prompt").press("Enter")
    call = wait_call(page, "send", lambda args: args["text"] == text)
    return call["permission_mode"], call["model"]


@pytest.mark.parametrize("own, common", [("bypassPermissions", "default"), ("default", "bypassPermissions")])
def test_an_open_chat_keeps_its_mode_when_settings_are_saved(page, own, common):  # noqa: F811
    app_wide(page, permission_mode=common)
    open_chat(page, permission_mode=own, model="local-coder")
    expect(page.locator("#permission-button")).to_contain_text(LABEL[own])
    save(page, font_size=16)
    expect(page.locator("#permission-button")).to_contain_text(LABEL[own])
    save(page, permission_mode="plan")  # even the app-wide mode itself: it is for new chats
    expect(page.locator("#permission-button")).to_contain_text(LABEL[own])
    assert sent(page)[0] == own


def test_an_open_chat_keeps_its_model(page):  # noqa: F811
    open_chat(page, model="chats-own", permission_mode="default")
    expect(page.locator("#model-button")).to_contain_text("chats-own")
    save(page, font_size=16)
    expect(page.locator("#model-button")).to_contain_text("chats-own")
    page.evaluate("() => { window.__fixture.models = ['local-coder', 'just-picked']; }")
    page.locator("#model-button").click()
    page.locator("#model-search").fill("just-picked")
    page.locator("#model-search").press("Enter")  # chosen for the next message, not sent yet
    save(page, font_size=17)
    assert sent(page) == ("default", "just-picked")


def test_another_server_does_not_get_the_old_ones_model(page):  # noqa: F811
    app_wide(page, ollama_host="http://192.168.1.5:8080/v1")
    open_chat(page, model="chats-own", ollama_host="http://192.168.1.5:8080/v1")
    page.evaluate("""() => { Object.assign(window.__fixture.settings, { ollama_host: 'https://models.example.com/v1', model: 'theirs' });
      window.__fixture.send('settings', window.__fixture.settings); }""")
    expect(page.locator("#model-button")).to_contain_text("theirs")


def test_a_new_chat_keeps_what_was_chosen_in_it_unless_that_very_setting_changed(page):  # noqa: F811
    app_wide(page, permission_mode="default", model="local-coder")
    new_chat(page)
    pick(page, "permission", "bypassPermissions")
    page.locator("#model-button").click()
    page.locator("#model-search").fill("just-picked")
    page.locator("#model-search").press("Enter")
    save(page, font_size=16)
    expect(page.locator("#permission-button")).to_contain_text(LABEL["bypassPermissions"])
    expect(page.locator("#model-button")).to_contain_text("just-picked")
    save(page, permission_mode="plan")
    expect(page.locator("#permission-button")).to_contain_text(LABEL["plan"])
    expect(page.locator("#model-button")).to_contain_text("just-picked")
    assert sent(page, "begin") == ("plan", "just-picked")


@pytest.mark.parametrize("way", ["profile", "import", "elsewhere"])
def test_the_same_for_a_profile_an_import_and_a_change_made_elsewhere(page, way):  # noqa: F811
    def change(**values):
        if way == "elsewhere":
            app_wide(page, **values)
            return
        page.evaluate("""([way, values]) => { window.__fixtureReply = (method) => method === (way === 'profile' ? 'profile_apply' : 'settings_import')
          ? (Object.assign(window.__fixture.settings, values), { result: way === 'profile' ? window.__fixture.settings : { settings: window.__fixture.settings, count: 1, schemes: 0 } })
          : null; }""", [way, values])
        if way == "profile":
            page.locator("#profile-chip").click()
            page.locator('#popover [data-action="profile-pick"]').first.click()
        else:
            page.locator('[data-action="settings"]').first.click()
            page.locator('[data-action="settings-tab"][data-tab="profiles"]').click()
            page.locator('[data-action="settings-import"]').click()
            page.wait_for_timeout(300)
            page.locator('.settings-modal [data-action="close-modal"]').first.click()
        page.wait_for_function("(mode) => window.__fixture.settings.permission_mode === mode", arg=values["permission_mode"])
        page.wait_for_timeout(200)
    app_wide(page, permission_mode="default", model="local-coder", settings_profiles=[{"id": "p1", "name": "Work", "saved": 1, "has_key": False, "changed": False}])
    open_chat(page, permission_mode="default", model="chats-own")
    change(permission_mode="bypassPermissions", model="profiles-model")
    expect(page.locator("#permission-button")).to_contain_text(LABEL["default"])
    expect(page.locator("#model-button")).to_contain_text("chats-own")
    new_chat(page)  # begins with the app-wide ones, and follows them while nothing else was chosen
    expect(page.locator("#permission-button")).to_contain_text(LABEL["bypassPermissions"])
    change(permission_mode="plan", model="another")
    expect(page.locator("#permission-button")).to_contain_text(LABEL["plan"])
    expect(page.locator("#model-button")).to_contain_text("another")


def test_saving_settings_does_not_touch_the_mode_of_an_engine_at_work(chat):  # noqa: F811
    """In the app: the engine, the chat, and the messages the app sends by itself keep the chat's mode."""
    bridge, session, _ = chat
    sid = session["id"]
    for own, common in (("default", "bypassPermissions"), ("bypassPermissions", "default")):
        process = FakeProcess()
        bridge.processes[sid] = process
        session["options"].update(permission_mode=own)
        session["status"] = "idle"
        bridge.process_options[sid] = bridge.engine_options(session, {})
        bridge.update_configuration({"permission_mode": common, "font_size": 16})
        assert not [row for row in process.written if row["type"] == "permission"] and session["options"]["permission_mode"] == own
        bridge.send_message({"id": sid, "text": "[a command ended]", "automatic": True})
        assert session["options"]["permission_mode"] == own and bridge.process_options[sid]["permission_mode"] == own
        assert json.loads(json.dumps(session["options"]))["permission_mode"] == own
        bridge.processes.pop(sid, None)
