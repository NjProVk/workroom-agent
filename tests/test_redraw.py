"""A page is drawn anew while somebody types in it (sim_gui/frontend/redraw.js): news of the app and late answers leave the
field as it is, with what is marked in it, its caret and a word half composed. First the drawing itself, on a form of the
test's own; then the pages of Settings, each with news of its own."""
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_connection_page import calls, open_tab  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_settings_hurry import reply  # noqa: E402

PROXY = {"kind": "socks5", "host": "198.51.100.7", "port": 1080, "note": "", "defaults": [], "has_login": False, "enabled": True}
PRICES = '[data-what-if="main"] [data-wi-price="{}"]'


@pytest.fixture
def drawn(page):  # noqa: F811
    """The form, and what the browser says of its fields; drawn(note, ...) draws it anew and tells whether the field stayed."""
    page.evaluate("""() => {
      document.body.insertAdjacentHTML('beforeend', '<div id="probe" style="position:fixed;inset:0;z-index:99999;background:#fff"></div>');
      const root = document.getElementById('probe'); window.heard = [];
      for (const name of ['change', 'focusout']) root.addEventListener(name, (event) => window.heard.push(name + ' ' + (event.target.id || event.target.dataset.field)));
      window.drawn = (note, news, { port = '8787', name = 'old', of = 'a', deeper = false, open = true } = {}) => Redraw.into(root,
        `<h4>${note}</h4><details class="${note}"${open ? ' open' : ''}><summary>More</summary><label>Port <input type="number" id="probe-port" value="${port}" aria-label="${note}"></label>${note}` +
        `<label>${deeper ? '<b>' : ''}Name <input data-field="name" data-of="${of}" value="${name}">${deeper ? '</b>' : ''}</label></details><p>${note}</p>`, news);
      window.drawn('first', false); }""")
    yield lambda note, news=False, **more: page.evaluate("([note, news, more]) => window.drawn(note, news, more)", [note, news, more])
    page.evaluate("document.getElementById('probe').remove()")


# The drawing itself ------------------------------------------------------------------------------------------------------------
def test_the_field_never_leaves_the_page_and_all_around_it_is_new(page, drawn):  # noqa: F811
    port, name = page.locator("#probe-port"), page.locator('[data-field="name"]')
    port.click()
    page.keyboard.press("Control+a")
    page.evaluate("window.kept = document.activeElement")
    assert drawn("second") is True
    page.keyboard.type("48")  # over what was marked, and nobody can ask a number what is marked in it
    assert drawn("third", True, open=False) is True
    page.keyboard.type("000")
    expect(port).to_have_value("48000")
    assert page.evaluate("window.kept === document.getElementById('probe-port')") and page.evaluate("window.heard") == []
    # Around it everything says the new thing, the field's own name too; the fold that was opened is not shut over it.
    assert page.locator("#probe").inner_text().split("\n")[0] == "third" and page.locator("#probe p").inner_text() == "third"
    expect(port).to_have_attribute("aria-label", "third")
    assert page.locator("#probe details").evaluate("(node) => [node.open, node.className, node.childNodes.length]") == [True, "third", 4]
    page.keyboard.press("Tab")
    assert page.evaluate("window.heard") == ["change probe-port", "focusout probe-port"]  # as if nothing had been drawn
    name.evaluate("(node) => { node.focus(); node.setSelectionRange(1, 2); }")
    assert drawn("fourth") is True
    page.keyboard.type("X")
    expect(name).to_have_value("oXd")
    page.keyboard.press("Control+z")
    expect(name).to_have_value("old")


def test_a_press_has_its_way_and_news_does_not(page, drawn):  # noqa: F811
    name = page.locator('[data-field="name"]')
    name.fill("typed")
    assert drawn("asked", name="") is False  # what was entered is taken, and its field is empty for the next one
    expect(name).to_have_value("")
    name.fill("typed")
    assert drawn("came", True, name="") is True
    expect(name).to_have_value("typed")
    assert drawn("another", True, of="b") is False  # the same field of something else
    expect(name).to_have_value("old")
    name.fill("typed")
    assert drawn("built", True, deeper=True) is False
    expect(name).to_have_value("old")
    name.focus()
    assert drawn("shut", open=False) is False  # Esc in a form that folds up
    assert page.locator("#probe details").evaluate("(node) => node.open") is False


def test_a_word_half_composed_is_finished(page, drawn):  # noqa: F811
    """Chinese is typed by its sounds, Korean by its letters: the word is not in the field yet when the page is drawn."""
    name, keys = page.locator('[data-field="name"]'), page.context.new_cdp_session(page)
    name.fill("")
    keys.send("Input.imeSetComposition", {"text": "ni", "selectionStart": 2, "selectionEnd": 2})
    assert drawn("came", True) is True
    keys.send("Input.imeSetComposition", {"text": "nihao", "selectionStart": 5, "selectionEnd": 5})
    keys.send("Input.insertText", {"text": "你好"})
    expect(name).to_have_value("你好")


# The windows -------------------------------------------------------------------------------------------------------------------
def test_an_address_typed_on_the_first_day_does_not_end_in_the_key(page):  # noqa: F811
    """The servers of this computer are looked for meanwhile: what was found moved the cursor on to the field of the key."""
    page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    preload(page)
    reply(page, "return method === 'setup_detect' ? { delay: 600 } : null;")
    page.locator('.setup-modal [data-action="setup-language"][data-code="ru"]').click()
    page.locator('[data-action="setup-next"]').click()
    page.locator('[data-action="setup-search"]').click()
    page.locator('[data-action="setup-cloud"][data-id="custom"]').click()
    address = page.locator('[data-setup="url"]')
    address.click()
    page.keyboard.type("https://my-ser")
    expect(page.locator(".setup-server")).to_have_count(1)
    page.keyboard.type("ver.example/v1")
    expect(address).to_have_value("https://my-server.example/v1")
    expect(page.locator('[data-setup="key"]')).to_have_value("")


def test_an_address_for_the_library_outlives_the_first_document(page):  # noqa: F811
    page.evaluate("() => { const f = window.__fixture; f.settings.project_library = true; f.send('settings', f.settings); }")
    page.locator('[data-action="session"]').first.click()
    page.locator("#library-link").click()
    field = page.locator("#library-url")
    field.click()
    page.keyboard.type("https://docs.exa")
    page.evaluate("""() => { const f = window.__fixture; f.send('library', { enabled: true, folder: f.session.project, mode: 'words', stats: { docs: 0, pages: 0 },
      docs: [{ id: 'd1', name: 'plan.pdf', kind: 'file', source: 'plan.pdf', status: 'parsing', progress: 0.2 }] }); }""")
    expect(page.locator("#library-rows")).to_contain_text("plan.pdf")
    page.keyboard.type("mple/page")
    expect(field).to_have_value("https://docs.example/page")


# The pages, each with its own news ---------------------------------------------------------------------------------------------
FORMS = [
    ("schedules", "schedule-add", '[data-schedule="name"]', "send('schedules', { enabled: true, tasks: {} })"),
    ("servers", "server-new", "#server-field-slots", "send('servers', { servers: [], gpu: null })"),
]


@pytest.mark.parametrize(("tab", "door", "field", "news"), FORMS, ids=[row[0] for row in FORMS])
def test_news_leaves_a_form_as_it_is_being_filled(page, tab, door, field, news):  # noqa: F811
    open_tab(page, tab)
    page.locator(f'[data-action="{door}"]').first.click()
    node = page.locator(field)
    node.click()
    page.keyboard.press("Control+a")
    page.evaluate(f"window.__fixture.{news}")
    page.keyboard.type("12")
    page.evaluate(f"window.__fixture.{news}")
    page.keyboard.type("34")
    expect(node).to_have_value("1234")
    expect(node).to_be_focused()


def test_a_cleared_interval_does_not_come_back_by_itself(page):  # noqa: F811
    open_tab(page, "schedules")
    page.locator('[data-action="schedule-add"]').click()
    page.locator('[data-schedule="repeat"]').select_option("interval", force=True)
    every = page.locator('[data-schedule="every"]')
    every.fill("")
    page.evaluate("window.__fixture.send('schedules', { enabled: true, tasks: {} })")
    page.keyboard.type("15")
    expect(every).to_have_value("15")


def test_a_port_typed_while_the_app_answers_is_kept_for_the_next_press(page):  # noqa: F811
    open_tab(page, "webhooks")
    port, apply = page.locator("#webhooks-port"), page.locator('[data-action="webhooks-apply"]')
    reply(page, "return method === 'webhooks_configure' ? { delay: 250 } : null;")
    apply.click()
    port.click()
    page.keyboard.press("Control+a")
    page.keyboard.type("90")
    page.wait_for_timeout(400)
    page.keyboard.type("01")
    expect(port).to_have_value("9001")
    apply.click()
    page.wait_for_function("window.__fixture.calls.filter((call) => call.method === 'webhooks_configure').length === 2")
    assert [call["port"] for call in calls(page, "webhooks_configure")] == [8787, 9001]


def test_the_words_a_search_service_is_tried_with_are_written_over(page):  # noqa: F811
    open_tab(page, "research")
    words = page.locator("#research-test-query")
    words.fill("old words")
    reply(page, "return method === 'research_test' ? { delay: 200 } : null;")
    page.locator('[data-action="research-service-test"]').first.click()
    words.click()
    page.keyboard.press("Control+a")
    expect(page.locator("#settings-main")).to_contain_text("First result")
    page.keyboard.type("new")
    expect(words).to_have_value("new")


def test_a_form_opened_while_a_proxy_is_tried_keeps_what_is_typed(page):  # noqa: F811
    page.evaluate("(rows) => { window.__fixture.settings.proxies = rows; window.__fixture.send('settings', window.__fixture.settings); }",
                  [{**PROXY, "id": name, "name": name} for name in ("de-1", "us-1")])
    open_tab(page, "proxies")
    reply(page, "return method === 'proxy_check' ? { delay: 250 } : null;")
    page.locator('[data-action="proxy-check"][data-id="de-1"]').click()
    page.locator('[data-action="proxy-edit"][data-id="us-1"]').click()
    page.locator("#proxy-host").fill("203.0.113.9")
    note = page.locator("#proxy-note")
    note.click()
    page.keyboard.type("the one ")
    page.wait_for_timeout(400)
    page.keyboard.type("at home")
    expect(note).to_have_value("the one at home")
    expect(page.locator("#proxy-host")).to_have_value("203.0.113.9")


def test_a_form_opened_while_a_channel_is_tried_keeps_what_is_typed(page):  # noqa: F811
    open_tab(page, "notifications")
    root = page.locator("#channels-root")
    for name in ("one", "two"):
        root.locator('[data-action="channel-add"]').click()
        root.locator("[data-channel-kind]").select_option("ntfy", force=True)
        root.locator('[data-channel-field="topic"]').fill(name)
        root.locator('[data-action="channel-save"]').click()
        expect(root.locator(".channel-row")).to_have_count(1 if name == "one" else 2)
    reply(page, "return method === 'channel_test' ? { delay: 250 } : null;")
    root.locator('[data-action="channel-test"]').first.click()
    root.locator('[data-action="channel-edit"]').last.click()
    topic = root.locator('[data-channel-field="topic"]')
    root.locator("#channel-name").fill("Phone")
    topic.click()
    page.keyboard.press("Control+a")
    page.keyboard.type("agent")
    page.wait_for_timeout(400)
    page.keyboard.type("-x7k2")
    expect(topic).to_have_value("agent-x7k2")
    expect(root.locator("#channel-name")).to_have_value("Phone")


def test_prices_are_typed_one_after_another(page):  # noqa: F811
    """The sum is counted anew after each, and the fields of the next ones are there meanwhile."""
    from test_what_if_page import open_connection, pick
    open_connection(page, "https://models.example.com/v1", "openai", "my-own")
    pick(page, "all")
    names = ("prompt", "cache_read", "completion")
    for name in names:
        page.locator(PRICES.format(name)).fill("9")
        page.locator(PRICES.format(name)).press("Tab")
    reply(page, "return method === 'what_if' ? { delay: 120 } : null;")
    page.locator(PRICES.format("prompt")).click()
    page.keyboard.press("Control+a")
    for value in ("1", "0.1", "10"):
        page.keyboard.type(value)
        page.keyboard.press("Tab")
        page.wait_for_timeout(60)
    assert [page.locator(PRICES.format(name)).input_value() for name in names] == ["1", "0.1", "10"]


def test_a_lock_is_written_while_another_one_is_switched(page):  # noqa: F811
    from test_locks_page import filled, settings
    filled(page)
    settings(page)
    field = page.locator("#lock-new")
    field.fill("*.old")
    reply(page, "return method.startsWith('locks_') ? { delay: 200 } : null;")
    page.locator("#locks-root [data-locks-programs]").first.evaluate("(node) => node.click()")
    field.click()
    page.keyboard.press("Control+a")
    page.wait_for_timeout(350)
    page.keyboard.type("*.pem")
    expect(field).to_have_value("*.pem")


def test_a_renamed_server_leaves_the_form_of_a_scheme(page):  # noqa: F811
    page.locator('[data-action="schemes-open"]').click()
    steps = page.locator('#scheme-inspector [data-scheme-field="max_steps"]')
    steps.click()
    page.keyboard.press("Control+a")
    page.evaluate("window.__fixture.send('mcp_renamed', { was: 'github', name: 'hub' })")
    page.keyboard.type("7")
    expect(steps).to_have_value("7")


def test_the_list_of_models_opens_again_after_the_page_was_drawn(page):  # noqa: F811
    page.evaluate("window.__fixtureServerModels = ['qwen3-coder', 'gpt-oss-20b']")
    open_tab(page, "external")
    page.locator('[data-action="ext-add"]').first.click()
    field, rows = page.locator('#settings-main [data-ext="model"]'), page.locator(".model-menu [data-model-name]")
    page.locator('#settings-main [data-ext="host"]').fill("http://127.0.0.1:9090/v1")
    field.click()
    expect(rows).to_have_count(2)
    reply(page, "return method === 'external_test' ? { delay: 150 } : null;")
    page.locator('[data-action="ext-test"]').evaluate("(node) => node.click()")
    field.click()
    page.wait_for_timeout(300)
    expect(field).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(rows).to_have_count(2)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(field).to_have_value("qwen3-coder")


def test_a_late_list_of_models_leaves_the_field_that_is_written_in(page):  # noqa: F811
    page.evaluate("window.__fixtureServerModels = ['qwen3-coder', 'gpt-oss-20b']")
    open_tab(page, "external")
    page.locator('[data-action="ext-add"]').first.click()
    page.locator('#settings-main [data-ext="host"]').fill("http://127.0.0.1:9090/v1")
    reply(page, "return method === 'setup_check' ? { delay: 200 } : null;")
    page.locator("#settings-main [data-model-show]").click()
    name = page.locator('#settings-main [data-ext="name"]')
    name.fill("Second ")
    page.wait_for_timeout(350)
    page.keyboard.type("opinion")
    expect(name).to_have_value("Second opinion")
