"""The app behind the page is gone: the window says so for as long as it lasts, shows nothing as going on, sends nothing into
nowhere and loses nothing typed; an app that is still there is found again by the page itself."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_a_web_host import host  # noqa: F401,E402 (fixture)
from test_frontend import ROOT, launch, page  # noqa: F401,E402 (fixture)

# The page joined to the fixture as the app's window is to the app: by a socket, which the test cuts.
SOCKET = """(() => {
  let app = null, now = null;
  const line = window.__line = { down: false, tries: 0, cut(code = 1006) { this.down = code !== 1000; const was = now; now = null; was.onclose({ code }); } };
  window.WebSocket = class {
    constructor() {
      if (!app) window.QWebChannel({}, ({ objects }) => {
        app = objects.desktop;
        for (const [sign, channel] of [['r', app.response], ['c', app.changed]]) channel.connect((raw) => now?.onmessage({ data: sign + raw }));
      });
      line.tries++;
      setTimeout(() => { if (line.down) { this.onerror(new Event('error')); this.onclose({ code: 1006 }); } else { now = this; this.onopen(); } });
    }
    send(raw) { if (now === this) app.request(raw); }
  };
})();"""
RUNNING = """() => { const { session } = window.__fixture; session.status = 'running'; session.stats.turn_started = Date.now() / 1000;
  session.messages.push({ id: 'u2', role: 'user', text: 'Собери отчёт', attachments: [] }, { id: 'a2', role: 'assistant', complete: false,
    blocks: [{ type: 'tool', name: 'run_command', args: { cmd_command: 'python report.py' }, state: 'running', started: Date.now() / 1000 }] });
  window.__fixture.emit(); }"""


@pytest.fixture
def joined(page):  # noqa: F811
    page.context.add_init_script(SOCKET)
    page.goto("about:blank")
    page.goto((ROOT / "sim_gui" / "frontend" / "index.html").as_uri() + "#ws=1&token=t")
    page.wait_for_function("window.agentSimReady === true")
    page.locator('[data-action="session"]').first.click()
    return page


def test_a_lost_connection_is_said_until_it_is_over(joined):
    page, bar, prompt = joined, joined.locator("#lost-bar"), joined.locator("#prompt")
    place = page.locator(".sidebar [data-model-place]")
    page.evaluate(RUNNING)
    expect(page.locator("#run-status")).to_be_visible()
    expect(page.locator(".row-running")).to_have_count(1)
    expect(place).to_be_visible()
    expect(bar).to_be_hidden()
    page.evaluate("window.__line.cut()")
    expect(bar).to_contain_text("Связь с Workroom Agent потеряна")
    # Nothing on the page says that somebody works, and the answer is shown as cut off.
    expect(page.locator("#run-status")).to_be_hidden()
    expect(page.locator("#stop-button")).to_be_hidden()
    expect(page.locator(".row-running")).to_have_count(0)
    expect(place).to_be_hidden()
    expect(page.locator("#messages .spinner")).to_have_count(0)
    expect(page.locator('#messages [data-action="continue-reply"]')).to_be_visible()
    # It stays, and typing on only writes: the draft that cannot be kept is no news every time.
    prompt.press_sequentially("Длинная мысль")
    page.wait_for_timeout(1500)
    expect(page.locator("#toasts")).to_be_empty()
    # Sent: nobody is there, and the text is in the field at once, not half a minute later.
    prompt.press("Enter")
    expect(page.locator("#toasts")).to_contain_text("Связь с Workroom Agent потеряна", timeout=1000)
    expect(prompt).to_have_value("Длинная мысль", timeout=1000)
    page.wait_for_timeout(8000)  # longer than a notice lives
    expect(bar).to_be_visible()


def test_an_app_that_is_still_there_is_found_again(joined):
    page, bar = joined, joined.locator("#lost-bar")
    page.evaluate(RUNNING)
    expect(page.locator("#run-status")).to_be_visible()
    page.evaluate("window.__line.cut()")
    expect(bar).to_be_visible()
    page.locator("#prompt").fill("Набрано без связи")
    page.wait_for_function("window.__line.tries > 2")  # it goes on trying
    page.evaluate("() => { window.__fixture.session.title = 'Переименован тем временем'; window.__line.down = false; }")
    expect(bar).to_be_hidden(timeout=8000)
    # The chat as it is now, with its turn that went on, and what was typed still in the field and kept by the app.
    expect(page.locator("#session-title")).to_have_text("Переименован тем временем")
    expect(page.locator("#run-status")).to_be_visible()
    expect(page.locator("#prompt")).to_have_value("Набрано без связи")
    assert page.evaluate("window.__fixture.calls.filter((call) => call.method === 'save_draft').at(-1).args.text") == "Набрано без связи"


def test_a_window_whose_place_was_taken_says_that(joined):
    """The app lets one page speak to it: a window opened later has it, and the earlier one does not fight for it."""
    page = joined
    page.evaluate("window.__line.cut(1000)")
    expect(page.locator("#lost-bar")).to_contain_text("открыт в другом окне")
    page.wait_for_timeout(2600)
    assert page.evaluate("window.__line.tries") == 1


def test_the_bar_covers_nothing(joined):
    page = joined
    top = page.locator(".topbar").bounding_box()["y"]
    page.keyboard.press("Control+Comma")
    page.locator("#settings-maximize").click()
    page.evaluate("window.__line.cut()")
    bar = page.locator("#lost-bar").bounding_box()
    assert bar["y"] == 0 and bar["width"] == 1440
    page.wait_for_function("getComputedStyle(document.documentElement).getPropertyValue('--lost-bar') !== '0px'")
    assert page.locator(".settings-modal").bounding_box()["y"] >= bar["height"], "the window's own cross stays in reach"
    page.locator('.settings-modal .modal-header [data-action="close-modal"]').click()
    shell = page.locator(".app-shell").bounding_box()
    assert abs(page.locator(".topbar").bounding_box()["y"] - top - bar["height"]) < 1
    assert abs(shell["y"] + shell["height"] - 940) < 1  # and nothing goes past the lower edge


def test_the_page_finds_the_real_app_after_the_line_was_cut(host):  # noqa: F811
    app, server, bridge = host

    def spin(page, check, seconds=15):
        for _ in range(int(seconds * 50)):
            app.processEvents()
            if check():
                return True
            page.wait_for_timeout(20)
        return False

    with playwright.sync_playwright() as pw:
        browser = launch(pw)
        page = browser.new_page()
        page.goto(server.url, wait_until="commit")
        assert spin(page, lambda: page.evaluate("window.agentSimReady === true"))
        first = server.client
        first.abort()  # as a line that breaks: no word of farewell
        assert spin(page, lambda: page.evaluate("!document.querySelector('#lost-bar').hidden"))
        assert spin(page, lambda: server.client is not None and server.client is not first)
        assert spin(page, lambda: page.evaluate("document.querySelector('#lost-bar').hidden"))
        assert not server.idle.isActive()  # the app has its window again and does not end
        browser.close()
