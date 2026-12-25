"""Settings lose nothing: what is chosen or typed in an open form is asked about on closing and kept by Save, a typed
key stays with its server, and an answer is shown only for what was asked."""
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_connection_page import calls, open_tab  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)

SAVE, CLOSE = '[data-action="save-settings"]', '.settings-modal [data-action="close-modal"]'


def put(page, **values):  # noqa: F811
    page.evaluate("(own) => { Object.assign(window.__fixture.settings, own); window.__fixture.send('settings', window.__fixture.settings); }", values)


def asks_about(page):  # noqa: F811
    """The window's cross asks before what was typed is lost; the editing goes on."""
    page.locator(CLOSE).click()
    expect(page.locator('.settings-confirm')).to_be_visible()
    page.locator('[data-action="settings-keep"]').click()


def pick(page, field, value):  # noqa: F811
    """From the app's own list, as a user does: select_option sends an event more than it."""
    field = page.locator(field)
    field.locator("xpath=..").locator(".inline-select-trigger").click()
    index = field.evaluate("(node, value) => [...node.options].findIndex((option) => option.value === value)", value)
    page.locator('.inline-select-menu [role="option"]').nth(index).click()


def test_a_choice_that_redraws_its_page_is_asked_about(page):  # noqa: F811
    put(page, research_services=[{"id": "s-aaaa", "name": "Mine", "url": "https://x.example/s?q={query}", "method": "GET", "kind": "json",
                                  "enabled": True, "rate": 30, "role": "general", "headers": "", "body": "", "lang": ""}])
    open_tab(page, "research")
    page.evaluate("document.querySelectorAll('#settings-main details').forEach((box) => { box.open = true; })")
    pick(page, 'select[data-rs="method"]', "POST")
    expect(page.locator('select[data-rs="method"]')).to_have_value("POST")
    asks_about(page)
    page.locator(CLOSE).click()
    page.locator('.settings-confirm [data-action="settings-discard"]').click()
    open_tab(page, "servers")
    page.locator('[data-action="server-new"]').click()
    pick(page, '#server-engine', "vllm")
    asks_about(page)


def test_save_keeps_the_open_forms(page):  # noqa: F811
    # A form opened and left alone holds nothing up.
    open_tab(page, "proxies")
    page.locator('[data-action="proxy-add"]').click()
    page.locator('#proxy-host').fill("proxy.example.com")
    page.locator('#proxy-password').fill("s3cret")
    page.locator('#settings-tab-webhooks').click()
    expect(page.locator(SAVE)).to_be_visible()  # no form is open on this page, only its own fields
    page.locator('#webhooks-public').fill("https://agent.example.com")
    page.locator('[data-action="webhook-add"]').click()
    asks_about(page)  # the proxy's form, from another page
    # Beside a form with its own two buttons the window's pair waits; from another page Save keeps the forms as well.
    expect(page.locator(SAVE)).to_be_hidden()
    page.locator('#settings-tab-general').click()
    # The port is missing: its page is opened, the mistake said, the window stays with what was typed.
    page.locator(SAVE).click()
    expect(page.locator('.field-wrong')).to_be_visible()
    expect(page.locator('#proxy-port')).to_be_focused()
    expect(page.locator('#proxy-password')).to_have_value("s3cret")
    assert not calls(page, "save_settings")
    page.locator('#proxy-port').fill("1080")
    page.locator('#settings-tab-webhooks').click()
    page.locator('[data-hook="name"]').fill("Parser")
    page.locator('[data-hook="project"]').fill("F:/work/parser")
    page.locator('#settings-tab-general').click()
    page.locator(SAVE).click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'save_settings')")
    assert calls(page, "proxy_save")[-1]["password"] == "s3cret" and calls(page, "webhook_save")[-1]["name"] == "Parser"
    assert calls(page, "webhooks_configure")[-1]["public_url"] == "https://agent.example.com"
    # A new webhook's token is shown once, so the window waits for it to be copied.
    expect(page.locator('.webhook-token')).to_contain_text("tok-h1")
    page.locator(SAVE).click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    assert len(calls(page, "webhook_save")) == 1
    # A server without its model file is said at the first Save, from another page too, and kept at the second.
    open_tab(page, "servers")
    page.locator('[data-action="server-new"]').click()
    page.locator('#server-name').fill("Mine")
    page.locator('#settings-tab-general').click()
    page.locator(SAVE).click()
    expect(page.locator('.field-wrong')).to_contain_text("Выбери файл модели")
    assert not calls(page, "server_save")
    page.locator(SAVE).click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    assert calls(page, "server_save")[-1]["profile"]["name"] == "Mine"
    assert page.evaluate("window.uiErrors") == []


def test_an_unfinished_channel_command_or_prompt_is_not_dropped(page):  # noqa: F811
    open_tab(page, "notifications")
    page.locator('[data-action="channel-add"]').click()
    page.locator('[data-channel-secret="url"]').fill("https://hook.example.com/x")
    page.locator('#settings-tab-commands').click()
    page.locator('[data-action="command-new"]').click()
    page.locator('#command-description').fill("Проверка перед выпуском")
    asks_about(page)
    page.locator(SAVE).click()
    expect(page.locator('#command-name-error')).not_to_be_empty()
    assert page.locator('#command-name').get_attribute("aria-invalid") == "true"
    page.locator('[data-action="command-cancel"]').click()
    page.locator('#settings-tab-prompts').click()
    page.locator('[data-action="prompt-new"]').first.click()
    page.locator('#prompt-description').fill("Проверка")
    page.locator(SAVE).click()
    expect(page.locator('#prompt-error')).not_to_be_empty()
    assert not calls(page, "save_settings")
    page.locator('[data-action="prompt-cancel"]').click()
    page.locator(SAVE).click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    assert calls(page, "channel_save")[-1]["secrets"] == {"url": "https://hook.example.com/x"}


def test_the_cross_asks_about_every_rule_that_save_would_take(page):  # noqa: F811
    put(page, permission_deny=["run_command(git push*)", "edit_file( src/* )"], permission_allow=[], permission_ask=[])
    open_tab(page, "permissions")
    page.locator(SAVE).click()  # fields the made-up settings lack are filled in: from here on nothing differs by itself
    expect(page.locator('.settings-modal')).to_have_count(0)

    def edited(number=0):
        page.locator('[data-action="rule-edit"][data-list="permission_deny"]').nth(number).click()

    def chosen():
        pick(page, '#rule-list', "permission_deny")
        page.locator('#rule-tool').click()
        page.locator('[data-action="rule-pick"][data-value="todo_write"]').click()

    def back():
        pick(page, '#rule-list', "permission_ask")
        pick(page, '#rule-list', "permission_allow")
    for work, asks in ((lambda: (edited(), pick(page, '#rule-list', "permission_ask")), True), (lambda: (edited(), page.locator('#rule-about').fill("")), True),
                       (chosen, True), (lambda: page.locator('[data-rule-input="web_allow_hosts"]').fill("192.168.1.20"), True),
                       (back, False), (edited, False), (lambda: edited(1), False)):
        open_tab(page, "permissions")
        work()
        if asks:
            asks_about(page)
        page.locator(CLOSE).click()
        if asks:
            page.locator('.settings-confirm [data-action="settings-discard"]').click()
        expect(page.locator('.settings-modal')).to_have_count(0)


def test_a_typed_key_is_not_sent_to_another_server_by_a_click(page):  # noqa: F811
    page.evaluate("window.__fixtureServerModels = ['claude-opus-5-5']")
    open_tab(page, "provider")
    page.locator('[data-setting="api_provider"]').select_option("openrouter")
    page.locator('#setting-api_key').fill("sk-or-1")
    page.locator('#setting-model').click()
    expect(page.locator('.model-menu')).to_be_visible()  # the key's own server: asked at a click
    page.locator('[data-setting="api_provider"]').select_option("anthropic")
    asked = len(calls(page, "setup_check"))
    page.locator('#setting-model').click()
    page.locator('#setting-model').press("ArrowDown")
    expect(page.locator('[data-model-field="main"] [data-model-note]')).to_contain_text("другого адреса")
    assert len(calls(page, "setup_check")) == asked
    page.locator('[data-model-show]').click()  # asked for by name
    expect(page.locator('.model-menu')).to_be_visible()
    assert calls(page, "setup_check")[-1]["key"] == "sk-or-1"
    # What the field's own line says stays when the mistakes of a refused Save are cleared.
    page.evaluate("window.__fixtureServerModels = null")
    page.locator('#setting-model').press("Escape")
    page.locator('[data-model-show]').click()
    note = page.locator('[data-model-field="main"] [data-model-note]')
    expect(note).to_contain_text("Сервер не принял ключ")
    page.evaluate("FieldWrong.clear()")
    expect(note).to_be_visible()


def test_a_check_answers_only_for_what_was_asked(page):  # noqa: F811
    page.evaluate("window.__fixtureServerModels = ['one']")
    open_tab(page, "provider")
    result = page.locator('#connection-result')
    page.evaluate("""() => { window.fixtureAnswers = ['setup_check'];
      window.fixtureAnswer = () => new Promise((go) => setTimeout(() => go(JSON.stringify({ ok: true, result: { ok: true, models: ['one'] } })), 400)); }""")
    page.locator('[data-action="test-connection"]').click()
    page.locator('#setting-ollama_host').fill("http://127.0.0.1:9191/v1")
    page.wait_for_timeout(600)
    expect(result).to_contain_text("Проверит то, что вписано")
    page.evaluate("window.fixtureAnswers = []")
    page.locator('[data-action="test-connection"]').click()
    expect(result).to_contain_text("Доступно моделей: 1")
    page.locator('#setting-api_key').fill("other")
    expect(result).to_contain_text("Проверит то, что вписано")
    # A request that fails says so instead of checking for ever.
    page.evaluate("Object.defineProperty(window, '__fixtureServerModels', { get() { throw new Error('no bridge'); } })")
    page.locator('[data-action="test-connection"]').click()
    expect(page.locator('#connection-result.error')).to_contain_text("no bridge")


def test_a_pasted_address_leaves_the_login_and_the_kind(page):  # noqa: F811
    open_tab(page, "proxies")
    page.locator('[data-action="proxy-add"]').click()
    page.locator('#proxy-username').fill("me")
    page.locator('#proxy-password').fill("mine")
    pick(page, '#proxy-kind', "https")
    page.locator('#proxy-paste').fill("10.0.0.7:3128")
    page.locator('#proxy-paste').blur()
    for part, value in (("host", "10.0.0.7"), ("port", "3128"), ("username", "me"), ("password", "mine"), ("kind", "https")):
        expect(page.locator(f'#proxy-{part}')).to_have_value(value)
    # The mistake's frame is the field's, not its words'.
    page.locator('#proxy-name').fill("не то")
    page.locator('[data-action="proxy-save"]').click()
    expect(page.locator('.field-wrong')).to_be_visible()
    assert page.evaluate("getComputedStyle(document.querySelector('.field-wrong')).outlineStyle") == "none"
    assert page.evaluate("[...document.querySelectorAll('[data-field-wrong]')].map((node) => node.id)") == ["proxy-name"]


def test_the_microphone_is_never_left_on(page):  # noqa: F811
    page.evaluate("""() => { window.__streams = [];
      Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia: async () => {
        await new Promise((go) => setTimeout(go, 250));
        const stream = new AudioContext().createMediaStreamDestination().stream; window.__streams.push(stream); return stream; } } }); }""")
    live = "window.__streams.filter((stream) => stream.getTracks().some((track) => track.readyState === 'live')).length"
    put(page, voice_url="http://127.0.0.1:8178/inference")
    open_tab(page, "voice")
    page.evaluate("() => { const button = document.querySelector('#voice-check'); button.click(); button.click(); }")
    page.wait_for_timeout(700)
    assert page.evaluate("window.__streams.length") == 1 and page.evaluate(live) == 1
    page.locator(CLOSE).click()
    assert page.evaluate(live) == 0
    # Closed before the browser gave the microphone: it is let go as it comes.
    open_tab(page, "voice")
    page.locator('#voice-check').click()
    page.locator(CLOSE).click()
    page.wait_for_timeout(500)
    assert page.evaluate("window.__streams.length") == 2 and page.evaluate(live) == 0
    assert not calls(page, "voice_transcribe")


def test_whose_the_model_is_follows_the_fallback(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    place = page.locator('.local-badge[data-model-place]')
    expect(place).to_contain_text("Локальная")
    page.evaluate("window.__fixtureOwn = false")  # the chat has gone to its fallback, a cloud one, and says only that a turn ended
    page.evaluate("window.__fixture.emit()")
    expect(place).to_contain_text("Облачная")
