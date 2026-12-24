"""Settings -> Connection, Model servers, Voice, Webhooks, Browser and Proxies: what the app knows is chosen from
a list, what is typed can be checked before it is saved, and a mistake is said beside its field."""
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)


def open_tab(page, tab):  # noqa: F811
    page.locator('[data-action="settings"]').first.click()
    page.locator(f'#settings-tab-{tab}').click()


def calls(page, method):  # noqa: F811
    return page.evaluate("(name) => window.__fixture.calls.filter((call) => call.method === name).map((call) => call.args)", method)


def test_the_connection_is_checked_as_typed_and_nothing_is_saved(page):  # noqa: F811
    page.evaluate("window.__fixtureServerModels = ['qwen3-coder', 'gpt-oss-20b']")
    open_tab(page, "provider")
    page.locator('#setting-ollama_host').fill("http://127.0.0.1:9090/v1")
    page.locator('[data-action="test-connection"]').click()
    expect(page.locator('#connection-result')).to_have_text("Подключено. Доступно моделей: 2")
    assert calls(page, "setup_check")[-1]["url"] == "http://127.0.0.1:9090/v1"
    assert not calls(page, "save_settings")
    # A refused key is said in the reader's language, as a mistake.
    page.evaluate("window.__fixtureServerModels = null")
    page.locator('[data-action="test-connection"]').click()
    expect(page.locator('#connection-result.error')).to_contain_text("Сервер не принял ключ")
    expect(page.locator('.toast')).to_have_count(0)


def test_a_model_is_chosen_from_the_servers_list(page):  # noqa: F811
    page.evaluate("window.__fixtureServerModels = ['gpt-oss-20b', 'qwen3-coder', 'qwen3-vl']")
    open_tab(page, "provider")
    model, rows = page.locator('#setting-model'), page.locator('.model-menu [data-model-name]')
    page.locator('[data-model-field="main"] [data-model-show]').click()
    expect(rows).to_have_count(3)  # every one, whatever the field holds
    expect(rows.last).to_be_in_viewport(ratio=1)
    expect(model).to_be_focused()
    model.fill("qwen")
    expect(rows).to_have_text(["qwen3-coder", "qwen3-vl"])
    model.press("ArrowDown")
    model.press("ArrowDown")
    model.press("Enter")
    expect(model).to_have_value("qwen3-vl")
    expect(rows).to_have_count(0)
    # Esc closes the list and leaves the window; the same address is not asked again.
    model.click()
    expect(rows).to_have_count(3)
    model.press("Escape")
    expect(rows).to_have_count(0)
    expect(page.locator('.settings-modal')).to_be_visible()
    assert len(calls(page, "setup_check")) == 1
    # What only one's own server needs waits folded, and the search still leads to it.
    expect(page.locator('#toggle-slot_save')).to_be_hidden()
    expect(page.locator('#toggle-clear_api_key')).to_have_count(0)  # no key is saved
    page.locator('#settings-search').fill("слот")
    page.locator('.settings-hit[data-key="llama_slots"]').click()
    expect(page.locator('#toggle-llama_slots')).to_be_visible()
    # Another model's own server: its only model goes into the empty field.
    page.evaluate("window.__fixtureServerModels = ['only-one']")
    page.locator('#settings-tab-external').click()
    page.locator('[data-action="ext-add"][data-preset="local"]').click()
    page.locator('[data-ext-card] [data-model-show]').click()
    expect(page.locator('[data-ext="model"]')).to_have_value("only-one")
    asked = calls(page, "setup_check")[-1]
    assert asked["url"] == "http://127.0.0.1:8080/v1" and asked["profile"]
    assert page.evaluate("window.uiErrors") == []


def test_a_server_without_a_model_is_kept_only_at_the_second_press(page):  # noqa: F811
    open_tab(page, "servers")
    page.locator('[data-action="server-new"]').click()
    page.locator('[data-action="server-done"]').click()
    expect(page.locator('.field-wrong')).to_contain_text("Выбери файл модели")
    expect(page.locator('#server-field-model')).to_be_focused()
    assert not calls(page, "server_save")
    page.locator('[data-action="server-done"]').click()
    expect(page.locator('.server-card')).to_have_count(1)
    assert "warned" not in calls(page, "server_save")[-1]["profile"]


def test_the_voice_page_fills_in_addresses_and_lists_what_there_is(page):  # noqa: F811
    page.evaluate("""() => Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: { cancel() {}, addEventListener() {},
      getVoices: () => [{ name: 'Online Natural', lang: 'ru-RU', localService: false }, { name: 'Local Irina', lang: 'ru-RU', localService: true }] } })""")
    page.evaluate("() => { Object.assign(window.__fixture.settings, { voice_url: '', voice_language: 'auto', speech_voice: '' }); window.__fixture.send('settings', window.__fixture.settings); }")
    open_tab(page, "voice")
    expect(page.locator('#setting-voice_model')).to_have_count(0)
    page.locator('#toggle-voice_enabled').check()
    expect(page.locator('#setting-voice_url')).to_have_value("http://127.0.0.1:8178/inference")
    page.locator('#setting-voice_api').select_option("openai")
    expect(page.locator('#setting-voice_url')).to_have_value("http://127.0.0.1:8000/v1/audio/transcriptions")
    expect(page.locator('#setting-voice_model')).to_be_visible()
    page.locator('#setting-voice_language').select_option("ru")
    # The voices of this computer only, and the server's own fields once a server is chosen.
    assert page.locator('#setting-speech_voice option').all_inner_texts()[1:] == ["Local Irina"]
    page.locator('#setting-speech_voice').select_option("Local Irina")
    expect(page.locator('#setting-speech_url')).to_have_count(0)
    page.locator('#setting-speech_engine').select_option("server")
    expect(page.locator('#setting-speech_url')).to_have_value("http://127.0.0.1:8880/v1/audio/speech")
    expect(page.locator('#setting-speech_voice')).to_have_value("")
    page.locator('#setting-speech_voice').fill("af_heart")
    page.locator('#setting-speech_engine').select_option("system")
    expect(page.locator('#setting-speech_voice')).to_have_value("Local Irina")
    page.locator('#setting-speech_engine').select_option("server")
    expect(page.locator('#setting-speech_voice')).to_have_value("af_heart")
    page.locator('#setting-speech_engine').select_option("system")
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'save_settings')")
    saved = calls(page, "save_settings")[-1]
    assert (saved["voice_api"], saved["voice_language"], saved["speech_engine"], saved["speech_voice"]) == ("openai", "ru", "system", "Local Irina")


def test_the_agents_browser_is_one_switch(page):  # noqa: F811
    open_tab(page, "browser")
    page.locator('#browser-for-agent').check()
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'save_settings')")
    saved = calls(page, "save_settings")[-1]
    assert saved["use_mcp"] is True and saved["mcp_enabled"] == ["browser"]


def test_a_key_goes_only_to_the_server_it_was_saved_for(monkeypatch):
    """A list of models asked for with a saved key: the chat's own server's, or one of the Other models'."""
    from types import SimpleNamespace

    from sim_gui import bridge
    asked = []
    monkeypatch.setattr(bridge.providers, "list_models", lambda url, key: asked.append((url, key)))
    monkeypatch.setattr(bridge.external_models, "keys", lambda rows: {row["id"]: "other-key" for row in rows})
    desk = SimpleNamespace(main_key=lambda url: "main-key" if url.startswith("https://main.example") else "", background=lambda _id, work, *_: work(), settings=SimpleNamespace(
        values={"ollama_host": "https://main.example/v1", "external_agents": [{"id": "a", "host": "https://other.example/v1"}]}))
    for url, profile in (("https://main.example/v1", ""), ("https://other.example/v1", ""), ("https://other.example/v1", "a"),
                         ("https://main.example/v1", "a"), ("https://main.example/v1", "gone")):
        bridge.Bridge.setup_check(desk, "1", {"url": url, "saved_key": True, "profile": profile})
    assert [key for _url, key in asked] == ["main-key", "", "other-key", "", ""]


def test_the_microphone_and_the_voice_are_tried_before_saving(page):  # noqa: F811
    page.evaluate("""() => { Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
      getUserMedia: async () => new AudioContext().createMediaStreamDestination().stream } }); }""")
    open_tab(page, "voice")
    button, said = page.locator('#voice-check'), page.locator('#voice-check-result')
    page.locator('#setting-voice_url').fill("http://127.0.0.1:9999/inference")
    button.click()
    expect(said).to_contain_text("Говори")
    expect(button).to_contain_text("Готово")
    page.wait_for_timeout(900)
    button.click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'voice_transcribe')")
    assert calls(page, "voice_transcribe")[-1]["try"]["voice_url"] == "http://127.0.0.1:9999/inference"
    expect(button).to_contain_text("Проверить микрофон")
    expect(page.locator('#voice-check-result.ok')).to_contain_text("Услышал")
    page.locator('#setting-speech_engine').select_option("server")
    page.locator('#setting-speech_voice').fill("af_heart")
    page.locator('#speech-check').click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'speech_synthesize')")
    tried = calls(page, "speech_synthesize")[-1]
    assert tried["try"]["speech_voice"] == "af_heart" and tried["text"]
    assert not calls(page, "save_settings")


def test_what_is_tried_stays_with_the_voice():
    from types import SimpleNamespace

    from sim_gui.bridge import Bridge
    desk = SimpleNamespace(settings=SimpleNamespace(values={"voice_enabled": False, "voice_url": "a", "proxies": [1]}))
    assert Bridge.voice_values(desk, {}, "voice_") is desk.settings.values
    tried = Bridge.voice_values(desk, {"try": {"voice_url": "b", "proxies": []}}, "voice_")
    assert tried == {"voice_enabled": True, "voice_url": "b", "proxies": [1]}
