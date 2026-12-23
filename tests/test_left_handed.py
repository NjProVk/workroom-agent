"""The sides of the window (Settings -> Accessibility): the left-handed mode puts the sidebar, the project panel, a tab's
cross, the second chat and the menus on the other side, all at once or one by one."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

from sim_gui.services.settings import Settings
from test_frontend import page  # noqa: F401 (fixture)

USUAL = {"sidebar_side": "start", "tab_close_side": "end", "split_side": "end", "menu_side": "end"}
LEFT = {"sidebar_side": "end", "tab_close_side": "start", "split_side": "start", "menu_side": "start"}


def test_the_sides_are_kept_checked_and_no_business_of_the_engines(tmp_path):
    from sim_gui.bridge import PAGE_ONLY
    settings = Settings(tmp_path)
    assert {key: settings.values[key] for key in USUAL} == USUAL
    settings.save(LEFT)
    assert {key: Settings(tmp_path).values[key] for key in LEFT} == LEFT
    for key in USUAL:
        with pytest.raises(ValueError, match=key):
            settings.save({key: "left"})
    assert set(USUAL) <= PAGE_ONLY


# The page ----------------------------------------------------------------------------------------------------------
def held(page, **sides):  # noqa: F811
    page.evaluate("(sides) => { const f = window.__fixture; Object.assign(f.settings, sides); f.send('settings', f.settings); }", {**USUAL, **sides})


def left(page, selector):  # noqa: F811
    return page.locator(selector).first.bounding_box()["x"]


def right(page, selector):  # noqa: F811
    box = page.locator(selector).first.bounding_box()
    return box["x"] + box["width"]


@pytest.fixture
def chat(page):  # noqa: F811
    held(page)
    page.locator('[data-action="session"]').first.click()
    page.evaluate("""() => { const s = window.__fixture.session; s.subagents = { a1: { id: 'a1', name: 'Scout', status: 'running', task: 'x', stats: {}, messages: [] } }; window.__fixture.emit();
      const other = { id: 'other', title: 'Another chat', project: 'F:/work/atlas', status: 'idle', created: s.created, updated: s.updated, options: {}, stats: {}, subagents: {}, messages: [{ id: 'x', role: 'user', text: 'Hello', attachments: [] }] };
      window.__fixture.sessions.push(other); window.__fixture.send('session_summary', other); }""")
    page.locator('.topbar [data-action="toggle-details"]').click()
    expect(page.locator("#details")).to_be_visible()
    return page


def test_the_window_stands_as_it_did(chat):
    assert left(chat, "#sidebar") == 0 and right(chat, "#details") == 1440
    assert right(chat, "#sidebar") <= left(chat, "#conversation") < left(chat, "#details")
    assert right(chat, ".agent-tab .tab-close") > right(chat, ".agent-tab > button")


def test_the_sidebar_goes_to_the_right_and_the_project_panel_across_from_it(chat):
    held(chat, sidebar_side="end")
    assert right(chat, "#sidebar") == 1440 and left(chat, "#details") == 0
    assert right(chat, "#details") <= left(chat, "#conversation") and right(chat, "#conversation") <= left(chat, "#sidebar")
    # Its edge is on the chat's side, moves the right way, and the buttons that open the two stand by them.
    width = chat.locator("#details").bounding_box()["width"]
    chat.locator("#resize-handle").focus()
    chat.keyboard.press("ArrowRight")
    assert chat.locator("#details").bounding_box()["width"] == width + 16
    grip = chat.locator("#resize-handle").bounding_box()
    chat.mouse.move(grip["x"] + 2, 400)
    chat.mouse.down()
    chat.mouse.move(grip["x"] + 42, 400)
    chat.mouse.up()
    assert chat.locator("#details").bounding_box()["width"] == pytest.approx(width + 56, abs=1)
    assert left(chat, '.topbar [data-action="toggle-details"]') < left(chat, "#code-tab")
    chat.locator('#sidebar [data-action="toggle-sidebar"]').click()
    assert left(chat, ".sidebar-reopen") > right(chat, "#terminal-open")
    chat.locator(".sidebar-reopen").click()
    # And back: nothing stays behind.
    held(chat)
    assert left(chat, "#sidebar") == 0 and right(chat, "#details") == 1440 and left(chat, '.topbar [data-action="toggle-details"]') > left(chat, "#terminal-open")


def test_in_a_narrow_window_the_panel_opens_over_the_chat_from_its_side(chat):
    chat.set_viewport_size({"width": 860, "height": 700})
    assert right(chat, "#details") == 860 and left(chat, "#details") > left(chat, "#conversation")
    held(chat, sidebar_side="end")
    assert left(chat, "#details") == 0 and right(chat, "#details") < right(chat, "#conversation")


def test_beside_two_chats_the_panel_lies_over_them_from_its_side(chat):
    chat.locator('.session-row[data-id="other"]').click(button="right")
    chat.locator('#popover [data-action="split-open"]').click()
    chat.set_viewport_size({"width": 1200, "height": 800})
    assert right(chat, "#details") == 1200 and left(chat, "#details") < right(chat, "#split-pane")
    held(chat, sidebar_side="end")
    assert left(chat, "#details") == 0 and right(chat, "#details") > left(chat, "#conversation")


def test_the_cross_of_a_tab_goes_before_its_name(chat):
    held(chat, tab_close_side="start")
    assert right(chat, ".agent-tab .tab-close") <= left(chat, ".agent-tab > button:not(.tab-close)")
    assert left(chat, "#sidebar") == 0  # nothing else moved


def test_the_second_chat_opens_on_the_other_side(chat):
    chat.locator('.topbar [data-action="toggle-details"]').click()
    chat.locator('.session-row[data-id="other"]').click(button="right")
    chat.locator('#popover [data-action="split-open"]').click()
    expect(chat.locator("#split-pane")).to_be_visible()
    assert left(chat, "#split-pane") >= right(chat, "#conversation")
    held(chat, split_side="start")
    assert right(chat, "#split-pane") <= left(chat, "#conversation") and left(chat, "#split-pane") >= right(chat, "#sidebar")


def test_menus_open_to_the_left_of_the_pointer(chat):
    row = chat.locator('.session-row[data-id="fixture-session"]')
    held(chat, sidebar_side="end", menu_side="start")
    row.click(button="right", position={"x": 120, "y": 10})
    pointer = left(chat, '.session-row[data-id="fixture-session"]') + 120
    assert right(chat, "#popover") == pytest.approx(pointer, abs=2)
    chat.keyboard.press("Escape")
    chat.locator("#mode-button").click()
    assert right(chat, "#popover") == pytest.approx(right(chat, "#mode-button"), abs=2)
    chat.keyboard.press("Escape")
    # Never past the window, whichever way it opens.
    held(chat, menu_side="start")
    row.click(button="right", position={"x": 20, "y": 10})
    assert left(chat, "#popover") >= 8


def test_one_switch_turns_everything_and_each_side_has_its_own(chat):
    sent = lambda: chat.evaluate("window.__fixture.calls.filter((call) => call.method === 'save_settings').at(-1).args")  # noqa: E731
    chat.locator('.sidebar [data-action="settings"]').click()
    chat.locator('[data-action="settings-tab"][data-tab="accessibility"]').click()
    switch = chat.locator("#left-handed")
    expect(switch).not_to_be_checked()
    expect(chat.locator('[data-setting="sidebar_side"] option:checked')).to_have_text("Слева")
    switch.click()
    # At once, before anything is saved: the window is seen as it will stand.
    assert right(chat, "#sidebar") == 1440
    for key, value in LEFT.items():
        expect(chat.locator(f'[data-setting="{key}"]')).to_have_value(value)
    chat.locator('[data-action="save-settings"]').click()
    expect(chat.locator(".modal")).to_have_count(0)
    assert {key: sent()[key] for key in LEFT} == LEFT
    # One of them back: the switch says that it is neither.
    chat.locator('.sidebar [data-action="settings"]').click()
    chat.locator('[data-action="settings-tab"][data-tab="accessibility"]').click()
    expect(switch).to_be_checked()
    chat.locator('[data-setting="menu_side"]').select_option("end")
    assert switch.evaluate("(node) => node.indeterminate") and not switch.is_checked()
    # Not saved: everything stands as it was kept.
    chat.keyboard.press("Escape")
    chat.locator('.settings-confirm [data-action="settings-discard"]').click()
    chat.locator("#mode-button").click()
    assert right(chat, "#popover") == pytest.approx(right(chat, "#mode-button"), abs=2)


@pytest.mark.parametrize("handed", [USUAL, LEFT], ids=["usual", "left-handed"])
@pytest.mark.parametrize("language", ["en", "ar"])
def test_the_hand_and_the_language_turn_the_window_each_by_itself(chat, language, handed):
    """Start is where a line begins: on the left in English, on the right in Arabic. The left-handed mode turns that once more,
    so an Arabic window under the left hand stands as an English one does."""
    chat.locator('.session-row[data-id="other"]').click(button="right")
    chat.locator('#popover [data-action="split-open"]').click()
    expect(chat.locator("#split-pane")).to_be_visible()
    chat.set_viewport_size({"width": 1900, "height": 940})
    held(chat, language=language, **handed)
    straight = (language == "en") == (handed is USUAL)  # the sidebar on the left, everything else across from it
    edges = lambda what: (left(chat, what), right(chat, what))  # noqa: E731
    order = ["#sidebar", "#conversation", "#split-pane", "#details"]
    places = [edges(what) for what in (order if straight else order[::-1])]
    assert places[0][0] == 0 and places[-1][1] == 1900 and all(one[1] <= other[0] + 1 for one, other in zip(places, places[1:])), places
    cross, name = edges(".agent-tab .tab-close"), edges(".agent-tab > button:not(.tab-close)")
    assert (cross[0] >= name[1] - 6) if straight else (cross[1] <= name[0] + 6)
    # The menus: from the button's left edge to the right, or from its right edge to the left.
    chat.locator("#mode-button").click()
    assert (left if straight else right)(chat, "#popover") == pytest.approx((left if straight else right)(chat, "#mode-button"), abs=2)
    chat.keyboard.press("Escape")
    # The edge of the project panel makes it wider when it is drawn away from it.
    width = chat.locator("#details").bounding_box()["width"]
    chat.locator("#resize-handle").focus()
    chat.keyboard.press("ArrowLeft" if straight else "ArrowRight")
    assert chat.locator("#details").bounding_box()["width"] == width + 16
