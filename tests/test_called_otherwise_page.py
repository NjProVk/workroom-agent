"""Things are found by what people call them: the dark theme by "dark", new versions by "updates", in each of the languages, in
the palette, in the search of Settings and where a key of one's own is given. The words are `searchAlso` in the locale files."""
import json

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import ROOT, page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_own_keys_page import begin  # noqa: E402

WORDS = {path.stem: json.loads(path.read_text(encoding="utf-8"))["searchAlso"] for path in sorted((ROOT / "sim_gui/frontend/locales").glob("*.json"))}


def speak(page, language):  # noqa: F811
    page.evaluate("(language) => sessionStorage.setItem('fixtureSettings', JSON.stringify({ language }))", language)
    page.reload()
    page.wait_for_function("window.agentSimReady === true")


def in_settings(page, words):  # noqa: F811
    """What the search of Settings lists: the setting's key, or its page where it is the page itself."""
    if not page.locator(".settings-modal").count():
        page.keyboard.press("Control+Comma")
    page.locator("#settings-search").fill(words)
    page.wait_for_function("() => document.querySelector('.settings-hits, .settings-modal .sidebar-empty')")
    return page.locator(".settings-hit").evaluate_all("(rows) => rows.map((row) => row.dataset.key || row.dataset.tab)")


def in_palette(page, words):  # noqa: F811
    if not page.locator("#palette-search").count():
        page.keyboard.press("Control+Shift+KeyP")
    page.locator("#palette-search").fill(words)
    return page.locator("#palette-results .palette-row strong").all_inner_texts()


def test_the_words_people_use_come_first(page):  # noqa: F811
    for words, wanted in (("тема", "theme"), ("тёмная", "theme"), ("темная", "theme"), ("светлая", "theme"), ("обновления", "about"), ("обновлений", "about"),
                          ("версия", "about"), ("автозапуск", "servers"), ("папка данных", "about"), ("хоткеи", "shortcuts"), ("ключ", "provider"), ("левша", "accessibility"),
                          ("english", "language"), ("полный доступ", "permission_mode")):
        found = in_settings(page, words)
        assert found[:1] == [wanted], (words, found[:5])
    assert "update_check" in in_settings(page, "обновления") and "about" in in_settings(page, "автозапуск")
    # Still found by any piece of what is said of it, and by its name in the code; after what is called so.
    assert "desktop_notification_sound" in in_settings(page, "тема") and in_settings(page, "stable_tool_list") == ["stable_tool_list"]


def test_the_palette_finds_the_same_and_its_own_commands(page):  # noqa: F811
    for words, wanted in (("тёмная", "Оформление"), ("обновления", "О приложении"), ("vpn", "Прокси"), ("новый чат", "Новая сессия"), ("нейросеть", "Сменить модель")):
        found = in_palette(page, words)
        assert found[:1] == [wanted], (words, found[:5])
    # Opened, the setting has the keyboard in its field, not on "put back" beside its name.
    page.evaluate("() => { const f = window.__fixture; f.settings.theme = 'dark'; f.send('settings', f.settings); }")
    page.locator("#palette-search").fill("темная")
    page.keyboard.press("Enter")
    field = page.locator(".settings-modal .setting-field", has=page.locator('[data-setting="theme"]'))
    expect(field).to_be_in_viewport()
    expect(field.locator('[data-action="setting-reset"]')).to_be_visible()
    expect(field.locator(".inline-select-trigger")).to_be_focused()


@pytest.mark.parametrize("language", sorted(WORDS))
def test_every_language_has_its_own_words(page, language):  # noqa: F811
    speak(page, language)
    also = WORDS[language]
    for name in ("theme", "update_check", "shortcuts", "statistics", "extensions"):
        said = " ".join(also[name].split()[:2 if language == "vi" else 1])  # a word there is two or three syllables written apart
        found = in_settings(page, said)
        assert name in found and (name != "theme" or found[0] == name), (language, name, said, found[:4])
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(page.locator(".settings-modal")).to_have_count(0)
    title = json.loads((ROOT / f"sim_gui/frontend/locales/{language}.json").read_text(encoding="utf-8"))["newSession"]
    assert title in in_palette(page, " ".join(also["new"].split()[:2]))[0]


def test_marks_over_letters_may_be_left_out_and_count_when_typed(page):  # noqa: F811
    speak(page, "vi")
    assert in_settings(page, "chữ")[0] == "font_size" and in_settings(page, "chủ đề")[0] == "theme"
    assert "theme" in in_settings(page, "chu de") and "font_size" in in_settings(page, "chu")


def test_every_entry_is_of_something_there_is(page):  # noqa: F811
    """An entry whose setting was renamed would silently find nothing."""
    setting(page, api_provider="openrouter")  # what is said of its companies stands on the page only with it
    page.locator('[data-action="session"]').first.click()
    missing = [name for name, said in WORDS["ru"].items() if name not in in_settings(page, " ".join(said.split()[:2]))]
    assert sorted(missing) == ["export", "new"]  # commands of the palette
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    assert in_palette(page, "скачать чат")[:1] == ["Экспортировать сессию"]


def test_a_page_is_found_by_what_stands_on_it(page):  # noqa: F811
    assert in_settings(page, "сведения для отчёта") == ["about"]
    assert in_settings(page, page.locator("#app-version").inner_text().lstrip("v"))[:1] == ["about"]


def test_a_key_of_ones_own_finds_them_too(page):  # noqa: F811
    begin(page, "Alt+K")
    page.locator("#own-key-find").fill("темная")
    expect(page.locator(".own-key-option").first).to_contain_text("Оформление")
