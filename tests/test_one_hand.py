"""Second keys under one hand (Settings -> Accessibility, sim_gui/frontend/controls.js): every main action has a key that the
left hand, or the right one, reaches alone, and the usual keys stay as they are."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

from test_accessibility import open_chat
from test_frontend import page  # noqa: F401 (fixture)
from test_interface_additions import setting

LEFT = {*"12345QWERTASDFGZXCVB", "Tab", "Backquote", "F1", "F2", "F3", "F4", "F5"}
RIGHT = {*"67890YUIOPHJKLNM", "Comma", "Period", "Slash", "Enter", "Backspace", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End", "Insert", "Delete",
         "F6", "F7", "F8", "F9", "F10", "F11", "F12"}
KEYS = "() => { const { KEYS, HANDS } = window.DesktopControls; return { keys: Object.fromEntries(Object.entries(KEYS).map(([name, [key]]) => [name, key])), HANDS }; }"


def test_every_action_is_under_each_hand(page):  # noqa: F811
    told = page.evaluate(KEYS)
    for hand, reach in (("left", LEFT), ("right", RIGHT)):
        second = told["HANDS"][hand]
        assert not set(second.values()) & set(told["keys"].values()) and len(set(second.values())) == len(second)
        out = {action: (key, second.get(action)) for action, key in told["keys"].items() if not any(one and one.split("+")[-1] in reach and not (hand == "right" and "Alt" in one) for one in (key, second.get(action)))}
        assert not out, f"{hand}: {out}"
        # Only where it is needed: what the hand reaches already has no second key.
        spare = [action for action in second if told["keys"][action].split("+")[-1] in reach and not (hand == "right" and "Alt" in told["keys"][action])]
        assert not spare, f"{hand}: {spare}"


def test_the_left_hand_alone(page):  # noqa: F811
    open_chat(page)
    page.locator("#prompt").focus()
    page.keyboard.press("Alt+2")
    expect(page.locator(".modal")).to_have_count(0)  # off as it comes
    setting(page, one_hand_keys="left")
    page.keyboard.press("Alt+2")
    expect(page.locator("#session-search")).to_be_focused()
    page.keyboard.press("Escape")
    page.keyboard.press("Alt+3")
    expect(page.locator("#palette-search")).to_be_focused()
    page.keyboard.press("Escape")
    page.keyboard.press("Alt+4")
    expect(page.locator(".settings-modal")).to_be_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Alt+1")
    expect(page.locator("#prompt")).to_be_focused()
    page.keyboard.type("Look at the cart")
    page.keyboard.press("Alt+S")
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'send')")
    sent = page.evaluate("window.__fixture.calls.filter((call) => call.method === 'send').at(-1).args.text")
    assert sent == "Look at the cart"  # and no letter of the key got in
    # The usual ones are as they were.
    page.keyboard.press("Control+K")
    expect(page.locator("#session-search")).to_be_focused()


def test_the_right_hand_alone(page):  # noqa: F811
    setting(page, one_hand_keys="right")
    open_chat(page)
    page.keyboard.press("Control+O")
    expect(page.locator("#details")).to_be_visible()
    page.keyboard.press("Control+I")
    assert page.evaluate("document.body.classList.contains('sidebar-hidden')")
    page.keyboard.press("Control+L")
    sheet = page.locator(".shortcut-sheet")
    expect(sheet).to_be_visible()
    expect(sheet).to_contain_text("Ctrl+Shift+E / Ctrl+O")
    expect(sheet).to_contain_text("Ctrl+Tab / Ctrl+PageDown")
    page.keyboard.press("Escape")
    page.evaluate("""() => { const s = window.__fixture.session; s.subagents = { a1: { id: 'a1', name: 'Scout', status: 'completed', task: 'x', stats: {}, messages: [] } }; window.__fixture.emit(); }""")
    expect(page.locator(".agent-tab")).to_have_count(1)
    page.keyboard.press("Control+PageDown")
    expect(page.locator("#agent-tab-content")).to_be_visible()


def test_a_key_of_the_users_own_comes_first(page):  # noqa: F811
    setting(page, one_hand_keys="left", shortcuts={"sidebar": "Alt+2"})
    page.keyboard.press("Alt+2")
    assert page.evaluate("document.body.classList.contains('sidebar-hidden')")
    expect(page.locator(".modal")).to_have_count(0)
    page.keyboard.press("F1")
    row = page.locator(".shortcut-sheet dl > div", has_text="Поиск сессий")
    expect(row.locator("kbd")).to_have_text("Ctrl+K")


def test_the_pages_of_settings_show_them(page):  # noqa: F811
    page.keyboard.press("Control+,")
    page.locator('[data-action="settings-tab"][data-tab="shortcuts"]').click()
    expect(page.locator(".shortcut-second:visible")).to_have_text(["или Ctrl+Enter"])  # sending has it for everybody
    page.locator("#setting-one_hand_keys").select_option("left")
    field = page.locator(".shortcut-field", has=page.locator("#shortcut-search"))
    expect(field.locator(".shortcut-second")).to_have_text("или Alt+2")
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator(".modal")).to_have_count(0)
    assert page.evaluate("window.__fixture.settings.one_hand_keys") == "left"
    expect(page.locator("#composer-hint")).to_contain_text("Alt+S")


@pytest.mark.parametrize("keys", ["Control+Alt+KeyS", "Control+Alt+Digit2"])
def test_a_letter_typed_with_altgr_is_no_command(page, keys):  # noqa: F811
    setting(page, one_hand_keys="left")
    open_chat(page)
    page.locator("#prompt").fill("x")
    page.keyboard.press(keys)
    page.wait_for_timeout(200)
    assert not page.evaluate("window.__fixture.calls.some((call) => call.method === 'send')")
    expect(page.locator(".modal")).to_have_count(0)
