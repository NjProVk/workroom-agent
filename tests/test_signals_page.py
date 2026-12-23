"""Two short sounds of the page (sim_gui/frontend/signals.js): the agent needs an answer, the agent has finished. The same
events and the same switches as the notifications have, so nothing is told twice."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

from test_frontend import page  # noqa: F401 (fixture)
from test_interface_additions import setting

# Notes instead of sound: when each was to begin, and how high it is.
STUB = """() => { window.notes = [];
  const param = () => ({ value: 0, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {} });
  window.AudioContext = class { constructor() { this.currentTime = 0; this.state = 'running'; this.destination = {}; }
    createGain() { return { gain: param(), connect() {} }; }
    createOscillator() { const one = { frequency: param(), connect() {}, start(at) { window.notes.push([Math.round(at * 100) / 100, one.frequency.value]); }, stop() {} }; return one; } }; }"""


@pytest.fixture
def heard(page):  # noqa: F811
    page.evaluate(STUB)
    page.away = lambda away: page.evaluate("(away) => Object.defineProperty(document, 'hasFocus', { value: () => !away, configurable: true })", away)

    def told(kind, **more):
        page.evaluate("window.notes = []")
        page.evaluate("(event) => window.__fixture.send('attention', event)", {"kind": kind, "id": "fixture-session", "title": "x", **more})
        page.wait_for_timeout(150)
        notes = page.evaluate("window.notes")
        page.wait_for_timeout(800)  # one sound at a time
        return notes
    page.told = told
    page.away(False)
    return page


def test_what_the_agent_needs_is_heard_with_the_window_open(heard):
    assert heard.told("finished") == [] and heard.told("approval") == []  # off as it comes
    setting(heard, desktop_notification_sound=True)
    done, waiting = heard.told("finished"), heard.told("question")
    assert done and waiting and heard.told("approval") == waiting
    # Told apart without a fine ear: more notes, going up; fewer, coming down.
    assert len(waiting) > len(done) and waiting[0][1] < waiting[1][1] and done[0][1] > done[-1][1]


def test_the_events_are_those_of_the_notifications(heard):
    setting(heard, desktop_notification_sound=True, desktop_notify_finished=False)
    assert heard.told("finished") == [] and heard.told("question")
    setting(heard, desktop_notify_finished=True, desktop_notify_waiting=False)
    assert heard.told("finished") and heard.told("question") == []


def test_nothing_is_heard_twice(heard):
    setting(heard, desktop_notification_sound=True)
    heard.evaluate("""() => { window.shown = []; window.Notification = class { constructor(title, options) { window.shown.push(options); } close() {} }; window.Notification.permission = 'granted'; }""")
    heard.away(True)
    # The system shows it, with the sound the system has for it.
    heard.evaluate("window.__fixtureReply = (method) => method === 'desktop_notify' ? { result: { shown: true } } : null")
    assert heard.told("finished") == [] and heard.evaluate("window.shown") == []
    # Where there is no tray the window shows it, silently, and the sound is the page's.
    heard.evaluate("window.__fixtureReply = (method) => method === 'desktop_notify' ? { result: { shown: false } } : null")
    assert heard.told("finished") and [one["silent"] for one in heard.evaluate("window.shown")] == [True]
    # Without notifications the sound stays.
    setting(heard, desktop_notifications=False)
    assert heard.told("question") and len(heard.evaluate("window.shown")) == 1


def test_two_chats_that_end_together_make_one_sound(heard):
    setting(heard, desktop_notification_sound=True)
    heard.evaluate("""() => { window.notes = []; for (const id of ['a', 'b']) window.__fixture.send('attention', { kind: 'finished', id, title: id }); }""")
    heard.wait_for_timeout(300)
    assert len(heard.evaluate("window.notes")) == 2  # the two notes of one


@pytest.mark.parametrize("tab", ["accessibility", "notifications"])
def test_they_can_be_listened_to_where_they_are_switched_on(heard, tab):
    heard.locator('.sidebar [data-action="settings"]').click()
    heard.locator(f'[data-action="settings-tab"][data-tab="{tab}"]').click()
    expect(heard.locator("#toggle-desktop_notification_sound")).not_to_be_checked()
    heard.locator('[data-action="signal-hear"][data-kind="waiting"]').click()
    assert len(heard.evaluate("window.notes")) == 4
    heard.locator('[data-action="signal-hear"][data-kind="done"]').click()  # asked for: at once
    assert len(heard.evaluate("window.notes")) == 6


def test_the_browsers_own_sound_takes_the_notes(page):  # noqa: F811
    """Not the stub: a real sound is made without an error."""
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="accessibility"]').click()
    for kind in ("waiting", "done"):
        page.locator(f'[data-action="signal-hear"][data-kind="{kind}"]').click()
    assert page.evaluate("window.uiErrors") == []
