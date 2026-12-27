"""Keys of the user's own on the page: how one is made, which cannot be given, what a press does, and where the keys are seen
(Settings -> Hotkeys, the command palette, the sheet of F1)."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_connection_page import calls, open_tab  # noqa: E402
from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402

PRESS, FIND, OPTION, SAID = "#own-key-press", "#own-key-find", ".own-key-option", "#own-key-said"
CHATS = """(rows) => { const f = window.__fixture, now = Date.now(); rows.forEach((row, at) => { f.sessions.push({ title: row.id, project: 'C:/projects/shop', status: 'idle', messages: [], options: {}, stats: {}, subagents: {},
  created: new Date(now - 9e6).toISOString(), updated: new Date(now - (at + 5) * 60000).toISOString(), ...row }); f.send('session_summary', f.sessions.at(-1)); }); }"""


def key(keys, action, value, **more):
    return {"id": more.pop("id", "k" + keys.lower().replace("+", "-")), "keys": keys, "action": action, "value": value, "label": more.pop("label", ""), "send": False, **more}


def button(page, action):  # noqa: F811
    return page.locator(f'[data-action="own-key-{action}"]')


def begin(page, keys=""):  # noqa: F811
    open_tab(page, "shortcuts")
    button(page, "add").click()
    expect(page.locator(PRESS)).to_be_focused()
    if keys:
        page.keyboard.press(keys)


def save(page):  # noqa: F811
    page.locator('#save-settings').click()
    expect(page.locator(".settings-modal")).to_have_count(0)
    return calls(page, "save_settings")[-1]


def now(page, name):  # noqa: F811
    page.wait_for_function("(id) => document.querySelector('.session-row.active')?.dataset.id === id", arg=name)


def chats(page, *rows):  # noqa: F811
    """These chats in the list, the first of them open."""
    page.evaluate(CHATS, [row if isinstance(row, dict) else {"id": row} for row in rows])
    page.locator(f'.session-row[data-id="{rows[0]}"]').click()
    now(page, rows[0])


def test_a_key_is_made_in_settings_is_kept_with_save_and_works(page):  # noqa: F811
    chats(page, "atlas", {"id": "shop", "updated": "2099-01-01T00:00:00Z"})  # never open yet: the one worked in last is the one before
    begin(page, "Alt+K")
    expect(page.locator(".own-key-press kbd")).to_have_text(["Alt", "K"])
    expect(page.locator(SAID)).to_have_text("свободно")
    page.locator(OPTION, has_text="Предыдущий чат").click()
    button(page, "done").click()
    row = page.locator(".own-key-row")
    expect(row).to_have_count(1)
    expect(row.locator("strong")).to_have_text("Предыдущий чат")
    assert not calls(page, "save_settings")  # as every setting: Save keeps it, Cancel does not
    kept = save(page)
    assert [(one["keys"], one["action"], one["value"], one["send"]) for one in kept["own_shortcuts"]] == [("Alt+K", "command", "previous-chat", False)]
    assert kept["shortcuts"] == {}
    page.keyboard.press("Alt+K")
    now(page, "shop")
    page.locator("#prompt").click()
    page.keyboard.press("Alt+K")  # it works from the message field too
    now(page, "atlas")
    assert page.locator("#prompt").input_value() == ""


def test_a_taken_key_says_whose_it_is_and_goes_only_at_a_word(page):  # noqa: F811
    setting(page, own_shortcuts=[key("Alt+J", "command", "notes", id="notes")])
    begin(page, "Control+K")
    expect(page.locator(SAID)).to_have_text("занято: «Поиск сессий»")
    expect(button(page, "done")).to_be_disabled()
    expect(button(page, "try")).to_have_text(["Alt+K", "Ctrl+Shift+K"])
    button(page, "try").first.click()
    expect(page.locator(".own-key-press kbd")).to_have_text(["Alt", "K"])
    expect(page.locator(SAID)).to_have_text("свободно")
    expect(page.locator(FIND)).to_be_focused()  # on to what is still to be said
    page.locator(PRESS).click()
    page.keyboard.press("Control+K")
    button(page, "take").click()
    expect(page.locator(SAID)).to_have_text("«Поиск сессий» останется без клавиши")
    page.locator(OPTION, has_text="Чат, который ждёт тебя").click()
    button(page, "done").click()
    expect(page.locator("#shortcut-search")).to_have_value("")
    # One of the user's own gives its key up too, and stays in the list without one.
    button(page, "add").click()
    page.keyboard.press("Alt+J")
    expect(page.locator(SAID)).to_have_text("занято: «Заметки»")
    button(page, "take").click()
    page.locator(FIND).fill("закладки")
    page.locator(OPTION, has_text="Все закладки").first.click()
    button(page, "done").click()
    expect(page.locator('[data-own-key="notes"]')).to_contain_text("без клавиши")
    kept = save(page)
    assert kept["shortcuts"] == {"search": ""}
    assert [(one["keys"], one["value"]) for one in kept["own_shortcuts"]] == [("", "notes"), ("Control+K".replace("Control", "Ctrl"), "waiting-chat"), ("Alt+J", "bookmarks")]
    # The button of the search says no key it does not have, and the key does the new work only.
    expect(page.locator('[data-action="search"] kbd')).to_be_hidden()
    page.keyboard.press("Control+K")
    expect(page.locator(".toast").last).to_contain_text("никто тебя не ждёт")
    expect(page.locator("#session-search")).to_have_count(0)
    # Taken away from there again, the key goes back to the search.
    open_tab(page, "shortcuts")
    page.locator(".own-key-row", has_text="Чат, который ждёт тебя").locator('[data-action="own-key-remove"]').click()
    expect(page.locator("#shortcut-search")).to_have_value("Ctrl+K")
    assert save(page)["shortcuts"] == {}
    page.keyboard.press("Control+K")
    expect(page.locator("#session-search")).to_be_focused()


@pytest.mark.parametrize("pressed, said", [
    ("k", "нужен Ctrl или Alt"), ("Shift+K", "нужен Ctrl или Alt"), ("Control+C", "нужно системе или правке текста"), ("Control+Shift+Z", "нужно системе или правке текста"),
    ("Control+W", "нужно системе или правке текста"), ("Alt+F4", "нужно системе или правке текста"), ("Control+Enter", "нужно системе или правке текста"), ("Control+Equal", "нужно системе или правке текста"),
    ("Control+F", "поиск по настройкам"), ("Meta+K", "нужно системе или правке текста"),
])
def test_keys_that_type_edit_or_are_the_systems_are_not_given(page, pressed, said):  # noqa: F811
    begin(page, pressed)
    expect(page.locator(SAID)).to_contain_text(said)
    expect(button(page, "done")).to_be_disabled()
    expect(button(page, "take")).to_have_count(0)
    expect(page.locator(PRESS)).to_be_focused()  # Ctrl+F went to the field, not to the search


def test_a_key_that_writes_a_sign_is_told_with_the_sign(page):  # noqa: F811
    begin(page)
    page.locator(PRESS).evaluate("(field) => field.dispatchEvent(new KeyboardEvent('keydown', { key: '€', code: 'KeyE', bubbles: true, cancelable: true, modifierAltGraph: true }))")
    expect(page.locator(SAID)).to_contain_text("печатает «€»")
    expect(button(page, "try")).to_have_text(["Alt+E", "Alt+Shift+E"])  # and not Ctrl+Alt+E, which writes it
    button(page, "try").first.click()
    expect(page.locator(SAID)).to_have_text("свободно")
    # A key made on another layout leaves the sign alone where it writes one.
    setting(page, own_shortcuts=[key("Ctrl+Alt+E", "command", "notes")])
    button(page, "cancel").click()
    page.keyboard.press("Escape")
    page.locator("#prompt").evaluate("(field) => { field.focus(); window.left = field.dispatchEvent(new KeyboardEvent('keydown', { key: '€', code: 'KeyE', bubbles: true, cancelable: true, modifierAltGraph: true })); }")
    assert page.evaluate("window.left") and page.locator(".notes-modal").count() == 0


def test_on_a_mac_a_sign_is_given_up_only_at_a_word(page):  # noqa: F811
    page.add_init_script("Object.defineProperty(Navigator.prototype, 'platform', { get: () => 'MacIntel' })")
    page.reload()
    page.wait_for_function("window.agentSimReady === true")
    begin(page)
    expect(page.locator(".own-keys")).to_contain_text("Свои сочетания")
    page.keyboard.press("Meta+K")
    expect(page.locator(SAID)).to_have_text("занято: «Поиск сессий»")
    expect(button(page, "try")).to_have_text(["⌘⇧K", "⌘⌥K"])  # Alt with a letter writes a sign there
    page.keyboard.press("Meta+Q")
    expect(page.locator(SAID)).to_contain_text("нужно системе")
    page.locator(PRESS).evaluate("(field) => field.dispatchEvent(new KeyboardEvent('keydown', { key: 'œ', code: 'KeyQ', altKey: true, bubbles: true, cancelable: true }))")
    expect(page.locator(SAID)).to_contain_text("печатает «œ»")
    button(page, "take").click()
    expect(page.locator(SAID)).to_have_text("свободно")
    page.locator(FIND).fill("заметки")
    page.keyboard.press("Enter")
    button(page, "done").click()
    assert [(one["keys"], one["value"]) for one in save(page)["own_shortcuts"]] == [("Alt+Q", "notes")]


def test_every_kind_of_key_does_its_work(page):  # noqa: F811
    chats(page, "atlas", "shop")
    setting(page, schedules=[{"id": "t1", "name": "Утренний отчёт", "enabled": True}], schemes=[{"id": "s1", "name": "Проверка", "blocks": [], "links": []}],
            own_shortcuts=[key("Alt+C", "chat", "shop"), key("Alt+S", "setting", "servers"), key("Alt+R", "setting", "provider/single_model_stream"), key("Alt+M", "switch", "single_model_stream"),
                           key("Alt+F", "folder", "D:/work/shop"), key("Alt+T", "task", "t1"), key("Alt+G", "scheme", "s1"), key("F9", "command", "sidebar")])
    page.evaluate("() => { window.__fixtureReply = (method, args) => method === 'own_key' ? { result: args.id === 'kalt-t' ? 'Утренний отчёт' : '' } : null; }")
    page.keyboard.press("Alt+C")
    now(page, "shop")
    page.keyboard.press("Alt+S")
    expect(page.locator("#settings-tab-servers")).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Alt+R")  # from one page of Settings to a setting on another
    expect(page.locator("#settings-tab-provider")).to_have_attribute("aria-selected", "true")
    expect(page.locator('[data-setting="single_model_stream"]')).to_be_in_viewport()
    page.locator('.settings-modal [data-action="close-modal"]').click()
    expect(page.locator(".settings-modal")).to_have_count(0)
    was = page.evaluate("!!window.__fixture.settings.single_model_stream")
    page.keyboard.press("Alt+M")
    expect(page.locator(".toast").last).to_contain_text("выключено" if was else "включено")
    assert calls(page, "save_settings")[-1] == {"single_model_stream": not was}
    page.keyboard.press("Alt+F")
    page.keyboard.press("Alt+T")
    expect(page.locator(".toast").last).to_contain_text("Утренний отчёт")
    assert [one["id"] for one in calls(page, "own_key")] == ["kalt-f", "kalt-t"]
    page.keyboard.press("F9")
    expect(page.locator("body")).to_have_class("sidebar-hidden")
    page.keyboard.press("F9")
    page.keyboard.press("Alt+G")
    expect(page.locator(".schemes-modal")).to_be_visible()  # opened and ready: a key starts nothing that has rights of its own


def test_a_text_goes_to_the_caret_and_leaves_only_from_an_empty_field(page):  # noqa: F811
    setting(page, send_delay_ms=0, own_shortcuts=[key("Alt+1", "text", "Почини и прогони тесты"), key("Alt+2", "text", "Объясни ошибку", send=True)])
    prompt = page.locator("#prompt")
    page.keyboard.press("Alt+1")
    expect(prompt).to_be_focused()
    expect(prompt).to_have_value("Почини и прогони тесты")
    assert not calls(page, "send")
    prompt.fill("Сначала это. Потом то.")
    prompt.evaluate("(field) => field.setSelectionRange(12, 12)")
    page.keyboard.press("Alt+1")
    expect(prompt).to_have_value("Сначала это. Почини и прогони тесты Потом то.")
    page.keyboard.press("Alt+2")  # something is written already: nothing goes by itself
    assert "Объясни ошибку" in prompt.input_value() and not calls(page, "send")
    prompt.fill("")
    page.keyboard.press("Alt+2")
    assert wait_call(page, "send")["text"] == "Объясни ошибку"
    expect(prompt).to_have_value("")


def test_a_text_brings_the_chat_back_from_what_lies_over_it(page):  # noqa: F811
    chats(page, "atlas")
    setting(page, own_shortcuts=[key("Alt+1", "text", "Почини")])
    page.keyboard.press("Control+Backquote")  # the console has the place of the chat
    expect(page.locator("#prompt")).to_be_hidden()
    page.keyboard.press("Alt+1")
    expect(page.locator("#prompt")).to_be_focused()
    expect(page.locator("#prompt")).to_have_value("Почини")


def test_every_command_of_the_palette_works_by_a_key_and_says_what_no_window_shows(page):  # noqa: F811
    chats(page, "atlas", "shop")
    setting(page, connections=[{"id": "c1", "name": "DeepSeek", "host": "https://api.deepseek.com", "model": "chat"}, {"id": "c2", "name": "Дом", "host": "http://localhost:8080", "model": "own"}], connection="c1",
            study=True, watchers=True, project_library=True, task_board=True)
    page.keyboard.press("Control+Shift+P")
    page.locator("#palette-search").fill("Дом")
    expect(page.locator(".palette-row", has_text="Подключение: Дом").locator("small")).to_have_text("localhost:8080")  # which of the two it is
    page.keyboard.press("Escape")
    said = {"permission:plan": "Разрешения: Только смотреть", "permission:bypassPermissions": "Разрешения: Полный доступ", "planning": "Планирование: ", "connection:c2": "Дом"}
    names = ["new", "search", "settings", "help", "notes", "bookmarks", "bookmarks-chat", "sidebar", "details", "statistics", "changes", "planning", "permission:plan", "permission:bypassPermissions",
             "model", "connection:c2", "terminal", "palette", "message-next", "tab-next", "rename", "trash", "memory", "schemes", "tasks", "actions", "library", "watchers", "study", "instructions", "stop"]
    for name in names:
        setting(page, own_shortcuts=[key("F9", "command", name)])
        page.keyboard.press("F9")
        page.wait_for_timeout(60)
        if name in said:
            expect(page.locator(".toast").last).to_contain_text(said[name])
        if name == "stop":  # nothing runs: it says so and does nothing
            expect(page.locator(".toast").last).to_contain_text("сейчас недоступно")
        assert page.evaluate("window.uiErrors") == [], name
        page.evaluate("() => { document.querySelector('#modal-root').innerHTML = ''; document.querySelectorAll('.toast').forEach((one) => one.remove()); }")
        page.keyboard.press("Escape")


def test_the_palette_shows_the_keys_and_gives_one(page):  # noqa: F811
    setting(page, own_shortcuts=[key("Alt+Q", "command", "previous-chat")])
    page.keyboard.press("Control+Shift+P")
    expect(page.locator(".palette-row", has_text="Предыдущий чат").locator("kbd")).to_have_text("Alt+Q")
    assign = page.locator("#palette-assign")
    expect(assign).to_be_hidden()  # the first line has the app's own key
    page.locator("#palette-search").fill("импорт")
    expect(assign).to_be_visible()
    line, over = page.locator(".palette-row.active").bounding_box(), assign.bounding_box()
    assert line["y"] < over["y"] and over["y"] + over["height"] < line["y"] + line["height"]
    assign.click()
    expect(page.locator(PRESS)).to_be_focused()
    expect(page.locator(".own-key-chosen")).to_contain_text("Импорт сессии")
    page.keyboard.press("Alt+I")
    button(page, "done").click()
    expect(page.locator(".own-key-modal")).to_have_count(0)
    kept = calls(page, "save_settings")[-1]
    assert [(one["keys"], one["value"]) for one in kept["own_shortcuts"]] == [("Alt+Q", "previous-chat"), ("Alt+I", "import")] and set(kept) == {"own_shortcuts", "shortcuts"}
    expect(page.locator(".toast").last).to_contain_text("Alt+I: Импорт сессии")
    page.keyboard.press("Control+Shift+P")
    page.locator("#palette-search").fill("импорт")
    expect(page.locator(".palette-row.active kbd")).to_have_text("Alt+I")
    expect(assign).to_be_hidden()
    # A setting has a key as a command does: to turn it over, or to open its place.
    page.locator("#palette-search").fill("один запрос")
    assign.click()
    expect(page.locator('input[name="own-key-way"]:checked')).to_have_value("switch")
    page.locator('input[name="own-key-way"][value="setting"]').check()
    page.locator(PRESS).click()
    page.keyboard.press("Alt+O")
    button(page, "done").click()
    page.wait_for_function("window.__fixture.settings.own_shortcuts.length === 3")
    last = page.evaluate("window.__fixture.settings.own_shortcuts.at(-1)")
    assert last["action"] == "setting" and last["value"].endswith("/single_model_stream")


def test_a_key_that_could_not_be_kept_stays_in_its_window(page):  # noqa: F811
    page.keyboard.press("Control+Shift+P")
    page.locator("#palette-search").fill("импорт")
    page.locator("#palette-assign").click()
    page.keyboard.press("Alt+I")
    page.evaluate("() => { window.__fixtureReply = (method) => method === 'save_settings' ? { error: 'Диск полон' } : null; }")
    button(page, "done").click()
    expect(page.locator(".toast").last).to_contain_text("Диск полон")
    expect(page.locator(".own-key-modal .own-key-press kbd")).to_have_text(["Alt", "I"])
    page.evaluate("() => { window.__fixtureReply = null; }")
    button(page, "done").click()  # and goes at the second try, once
    expect(page.locator(".own-key-modal")).to_have_count(0)
    assert [one["keys"] for one in calls(page, "save_settings")[-1]["own_shortcuts"]] == ["Alt+I"]


def test_the_palette_has_one_chosen_line_under_the_mouse_and_the_arrows(page):  # noqa: F811
    page.keyboard.press("Control+Shift+P")
    rows = page.locator(".palette-row")
    rows.nth(3).hover()
    expect(page.locator(".palette-row.active")).to_have_count(1)
    expect(rows.nth(3)).to_have_class("search-result palette-row active")
    page.keyboard.press("ArrowDown")
    expect(rows.nth(4)).to_have_class("search-result palette-row active")
    page.wait_for_function("() => [...document.querySelectorAll('.palette-row')].filter((row) => getComputedStyle(row).backgroundColor !== 'rgba(0, 0, 0, 0)').length === 1")


def test_the_sheet_shows_the_users_own_first(page):  # noqa: F811
    page.keyboard.press("F1")
    expect(page.locator(".sheet-part")).to_have_count(0)  # none of one's own: the sheet is as it was
    page.keyboard.press("Escape")
    setting(page, shortcuts={"search": ""}, own_shortcuts=[key("Ctrl+K", "text", "Почини"), key("Alt+S", "setting", "servers"), key("", "command", "notes", id="none")])
    page.keyboard.press("F1")
    expect(page.locator(".sheet-part")).to_have_text(["Твои", "Готовые"])
    expect(page.locator(".sheet").first.locator("div")).to_have_text(["Ctrl+KПодставить свой текст: «Почини»", "Alt+SНастройки · Серверы моделей"])
    assert "Поиск сессий" not in page.locator(".sheet").last.inner_text()  # it has no key now


def test_there_and_back_and_on_to_the_chat_that_waits(page):  # noqa: F811
    setting(page, own_shortcuts=[key("Alt+Q", "command", "previous-chat"), key("Alt+W", "command", "waiting-chat")])
    chats(page, "one", "two", {"id": "asks", "status": "waiting"}, {"id": "agent-asks", "asks": True}, {"id": "answered", "unread": True}, {"id": "put-away", "archived": True, "unread": True})
    page.locator('.session-row[data-id="two"]').click()
    now(page, "two")
    for name in ("one", "two", "one"):
        page.keyboard.press("Alt+Q")
        now(page, name)
    # First where a word is asked for, the longest waiting first, then where a new answer is, and round again.
    for name in ("agent-asks", "asks", "answered"):
        page.keyboard.press("Alt+W")
        now(page, name)
    for name in ("asks", "agent-asks", "answered"):
        page.evaluate("(id) => window.__fixture.send('session_summary', { id, status: 'idle', asks: false, unread: false })", name)
    page.keyboard.press("Alt+W")
    expect(page.locator(".toast").last).to_contain_text("никто тебя не ждёт")


def test_the_list_shows_the_chat_a_key_has_opened(page):  # noqa: F811
    chats(page, "first", *[f"chat-{number}" for number in range(40)], {"id": "far", "asks": True})
    setting(page, own_shortcuts=[key("Alt+Q", "command", "previous-chat"), key("Alt+W", "command", "waiting-chat")])
    row = lambda name: page.locator(f'.session-row[data-id="{name}"]')  # noqa: E731
    expect(row("far")).not_to_be_in_viewport()
    page.keyboard.press("Alt+W")
    now(page, "far")
    expect(row("far")).to_be_in_viewport()
    page.keyboard.press("Alt+Q")
    now(page, "first")
    expect(row("first")).to_be_in_viewport()


def test_a_form_left_open_goes_with_save_or_says_what_it_lacks(page):  # noqa: F811
    begin(page)
    assert "own_shortcuts" in save(page)  # an empty form is no reason to stay
    begin(page, "Alt+K")
    page.locator('#save-settings').click()
    expect(page.locator("#own-key-error")).to_have_text("Выбери, что сделать")
    expect(page.locator(FIND)).to_be_focused()
    page.locator(OPTION, has_text="Подставить свой текст").click()
    expect(page.locator("#own-key-value")).to_be_focused()
    page.locator('#settings-tab-general').click()  # the form is kept while other pages are looked at
    page.locator('#save-settings').click()
    expect(page.locator("#own-key-error")).to_have_text("Заполни это поле")
    page.locator("#own-key-value").fill("Привет")
    assert [(one["keys"], one["action"], one["value"]) for one in save(page)["own_shortcuts"]] == [("Alt+K", "text", "Привет")]


def test_esc_leaves_the_form_and_not_settings(page):  # noqa: F811
    setting(page, own_shortcuts=[key("Alt+Q", "command", "previous-chat", id="a")])
    open_tab(page, "shortcuts")
    button(page, "edit").click()
    page.keyboard.press("Escape")  # nothing was changed: nothing to ask
    expect(page.locator("#own-key-form")).to_have_count(0)
    expect(page.locator(".settings-modal")).to_be_visible()
    button(page, "edit").click()
    page.keyboard.press("Alt+K")
    page.keyboard.press("Escape")
    expect(page.locator(".settings-confirm")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".own-key-press kbd")).to_have_text(["Alt", "K"])
    button(page, "done").click()
    button(page, "remove").click()
    expect(page.locator(".own-key-row")).to_have_count(0)
    expect(page.locator(".own-keys .settings-empty")).to_contain_text("Пока ни одного")
    assert save(page)["own_shortcuts"] == []


def test_what_is_no_more_says_so_and_another_is_asked_for(page):  # noqa: F811
    setting(page, own_shortcuts=[key("Alt+C", "chat", "deleted", id="a", label="Старый чат"), key("Alt+D", "command", "connection:gone", id="b", label="Подключение: DeepSeek")])
    page.keyboard.press("Alt+C")
    expect(page.locator(".toast").last).to_contain_text("«Старый чат»: этого больше нет")
    open_tab(page, "shortcuts")
    expect(page.locator(".own-key-row .gone")).to_have_count(2)
    page.locator('[data-own-key="b"] [data-action="own-key-edit"]').click()
    expect(page.locator(FIND)).to_be_visible()
    page.locator('[data-own-key="a"] [data-action="own-key-edit"]').click()
    expect(page.locator("#own-key-value")).to_have_value("")
    save(page)  # looked at and left: nothing stands in the way


def test_a_held_key_does_its_work_once_and_leaves_the_browser_nothing(page):  # noqa: F811
    setting(page, own_shortcuts=[key("F9", "command", "sidebar")])
    page.evaluate("() => { window.left = []; window.addEventListener('keydown', (event) => { if (!event.defaultPrevented) left.push(event.code); }); }")
    for held, name in ((None, "F9"), ("Control", "KeyP"), ("Control", "KeyB")):  # Ctrl+P held would open the browser's print window
        if held:
            page.keyboard.down(held)
        for _ in range(3):
            page.keyboard.down(name)
        page.keyboard.up(name)
        if held:
            page.keyboard.up(held)
    assert [name for name in page.evaluate("window.left") if not name.startswith("Control")] == []
    expect(page.locator("body")).not_to_have_class("sidebar-hidden")  # F9 hid it once, Ctrl+B brought it back once
    page.locator("#prompt").fill("Привет")
    for _ in range(3):
        page.keyboard.down("Enter")
    page.keyboard.up("Enter")
    expect(page.locator("#prompt")).to_have_value("")  # and no empty lines are left behind
    page.locator("#prompt").press("Shift+Enter")
    expect(page.locator("#prompt")).to_have_value("\n")


def test_typed_text_in_a_window_is_asked_about_before_a_key_leaves_it(page):  # noqa: F811
    chats(page, "atlas", "shop")
    setting(page, own_shortcuts=[key("Alt+C", "chat", "shop")])
    begin(page, "Alt+K")
    page.locator(FIND).click()
    page.keyboard.press("Alt+C")
    expect(page.locator(".settings-confirm")).to_be_visible()
    now(page, "atlas")
    page.locator('[data-action="settings-keep"]').click()
    expect(page.locator(".own-key-press kbd")).to_have_text(["Alt", "K"])


def test_the_search_of_settings_finds_the_keys_of_ones_own(page):  # noqa: F811
    page.locator('[data-action="settings"]').first.click()
    page.locator("#settings-search").fill("свои сочетания")
    page.locator(".settings-hit").first.click()
    expect(page.locator(".own-keys")).to_be_in_viewport()


def test_the_keyboard_alone_is_enough(page):  # noqa: F811
    begin(page, "Alt+K")
    page.keyboard.press("Enter")
    expect(page.locator(FIND)).to_be_focused()
    page.keyboard.type("заметки")
    page.keyboard.press("Enter")
    expect(button(page, "done")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator(".own-key-row strong")).to_have_text("Заметки")
    expect(button(page, "add")).to_be_focused()
