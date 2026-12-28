"""While the agent works there is a button that stops it, whatever stands in the message field: it has a place of its own,
is called by what it does, and typing moves neither it nor the button that sends."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((call) => call.method === method).map((call) => call.args)", method)


def working(page, status="running"):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    page.evaluate("(status) => { window.__fixture.session.status = status; window.__fixture.emit(); }", status)
    expect(page.locator("#run-status")).to_be_visible(visible=status != "idle")


def places(page):  # noqa: F811
    return page.evaluate("() => ['#model-button', '#stop-button', '#send-button'].map((id) => Math.round(document.querySelector(id).getBoundingClientRect().x))")


@pytest.mark.parametrize("size", [(1440, 940), (1000, 620), (720, 820)])
def test_the_agent_can_be_stopped_with_words_in_the_field(page, size):  # noqa: F811
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.evaluate("document.body.classList.toggle('sidebar-hidden', innerWidth < 800)")
    page.evaluate("document.querySelector('[data-action=\"session\"]').click()")
    stop, send, prompt = (page.locator(id) for id in ("#stop-button", "#send-button", "#prompt"))
    expect(stop).to_be_hidden()  # nothing works: nothing to stop
    page.evaluate("() => { window.__fixture.session.status = 'running'; window.__fixture.emit(); }")
    expect(stop).to_be_in_viewport(ratio=1)
    expect(send).to_be_disabled()  # nothing to send yet
    before = places(page)
    prompt.fill("Ещё вот что")
    expect(send).to_be_enabled()
    expect(stop).to_be_in_viewport(ratio=1)
    assert places(page) == before, "what is typed moves the buttons"
    expect(page.locator("#composer-hint")).to_contain_text("■")
    stop.click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'cancel')")
    assert calls(page, "cancel") == [{"id": "fixture-session"}] and calls(page, "send") == []
    expect(prompt).to_have_value("Ещё вот что")


def test_the_button_says_what_it_does_and_by_which_key(page):  # noqa: F811
    working(page)
    stop = page.locator("#stop-button")
    for name in ("title", "aria-label"):
        expect(stop).to_have_attribute(name, "Остановить · Ctrl+P")
    # The key goes with the settings, and one's own takes its place when the app's was given away.
    page.evaluate("() => { const f = window.__fixture; f.settings.shortcuts = { stop: 'Alt+Q' }; f.send('settings', f.settings); }")
    expect(stop).to_have_attribute("title", "Остановить · Alt+Q")
    page.evaluate("""() => { const f = window.__fixture; f.settings.shortcuts = { stop: '' };
      f.settings.own_shortcuts = [{ id: 'k1', keys: 'Alt+W', action: 'command', value: 'stop', label: '', send: false }]; f.send('settings', f.settings); }""")
    expect(stop).to_have_attribute("title", "Остановить · Alt+W")


def test_a_message_waiting_to_leave_does_not_take_the_button_away(page):  # noqa: F811
    page.evaluate("() => { const f = window.__fixture; f.settings.send_delay_ms = 5000; f.send('settings', f.settings); }")
    working(page)
    page.locator("#prompt").fill("Уточнение")
    page.locator("#prompt").press("Enter")
    expect(page.locator("#send-button")).to_have_class("send-button pending")
    page.locator("#stop-button").click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'cancel')")
    expect(page.locator("#send-button")).not_to_have_class("send-button pending")
    expect(page.locator("#prompt")).to_have_value("Уточнение")
    assert calls(page, "send") == []


def test_enter_in_an_empty_field_stops_nothing(page):  # noqa: F811
    """The key that sends has nothing to send; before, it was the key of the button that also stopped."""
    working(page)
    page.locator("#prompt").press("Enter")
    page.locator("#prompt").press("Enter")
    page.wait_for_timeout(200)
    assert calls(page, "cancel") == [] and calls(page, "send") == []
    page.keyboard.press("Control+p")
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'cancel')")


def test_the_keyboard_goes_to_the_field_when_the_button_goes(page):  # noqa: F811
    working(page)
    page.locator("#stop-button").focus()
    page.evaluate("() => { window.__fixture.session.status = 'idle'; window.__fixture.emit(); }")
    expect(page.locator("#stop-button")).to_be_hidden()
    expect(page.locator("#prompt")).to_be_focused()
