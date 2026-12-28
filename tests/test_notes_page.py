"""Notes on the page (notes.js): the buttons at a selected text, the menu, the window of bookmarks and notes, with the app's own
code behind them."""
import json
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_notes import Desk as Hub  # noqa: E402
from test_qt_bridge import spin_until  # noqa: E402

CHAT = "fixture-session"  # the page's own chat (ui_fixture.js)
WINDOW, CARD, TOAST = ".notes-modal", ".notes-modal .note-card", "#toasts .toast"


class Desk(Hub):
    def __init__(self, folder, page):  # noqa: F811
        super().__init__(folder)
        self.page, before = page, self.session["id"]
        self.bridge.sessions[CHAT] = self.bridge.sessions.pop(before)
        self.session.update(id=CHAT, title="Добавить поиск по проекту", messages=page.evaluate("window.__fixture.session.messages"))
        page.expose_function("notesBackend", self.backend)

    def backend(self, method, args):
        self.answers.clear()
        self.bridge.request(json.dumps({"id": "n", "method": method, "args": args}))
        spin_until(self.app, lambda: self.answers)
        return {key: value for key, value in self.answers.pop().items() if key != "id"}  # the page has a number of its own for it

    def kept(self):
        return [(row["text"], row["everywhere"]) for row in self.bridge.store.notes()]

    def write(self, text, **more):
        return self.ask("add", text=text, chat=CHAT, **more)["note"]["id"]

    def open_chat(self):
        self.page.locator('[data-action="session"]').first.click()
        expect(self.page.locator("#messages")).to_contain_text("Готово.")

    def select(self, words="Добавил поиск по имени файла"):
        """That piece of the answer, as the mouse leaves it."""
        self.page.evaluate("""(words) => { const node = [...document.querySelectorAll('#messages .message.assistant p')].map((p) => p.firstChild).find((one) => one.data?.includes(words));
          const range = document.createRange(), at = node.data.indexOf(words); range.setStart(node, at); range.setEnd(node, at + words.length);
          const all = getSelection(); all.removeAllRanges(); all.addRange(range); }""", words)

    def open(self):
        self.page.locator('.sidebar-link[data-action="bookmarks-open"]').click()
        expect(self.page.locator(WINDOW)).to_be_visible()


@pytest.fixture
def desk(page, tmp_path):  # noqa: F811
    made = Desk(tmp_path, page)
    yield made
    assert page.evaluate("window.uiErrors") == []
    made.bridge.close()


def test_a_selected_piece_is_kept_and_leads_back_to_its_place(desk, page):  # noqa: F811
    desk.open_chat()
    desk.select()
    pair = page.locator(".quote-pair")
    expect(pair.locator("button")).to_have_text(["Спросить об этом", "В заметки"])
    pair.locator(".note-keep").click()
    expect(page.locator(TOAST)).to_contain_text("Сохранено в заметках проекта atlas")
    expect(pair).to_be_hidden()
    assert desk.kept() == [("Добавил поиск по имени файла", False)] and page.evaluate("String(getSelection())") == ""
    page.locator(TOAST).get_by_role("button", name="Открыть").click()
    expect(page.locator(TOAST)).to_have_count(0)
    expect(page.locator(".notes-kinds .active")).to_have_text("Заметки 1")
    expect(page.locator(".notes-scope .active")).to_have_text("Проект atlas")
    card = page.locator(CARD)
    expect(card.locator(".note-text")).to_have_text("Добавил поиск по имени файла")
    expect(card.locator(".note-where")).to_have_text("Только в atlas")
    card.locator(".note-from").click()
    expect(page.locator(WINDOW)).to_have_count(0)
    expect(page.locator("#messages .message.search-flash")).to_contain_text("Готово.")


def test_the_right_button_offers_the_same(desk, page):  # noqa: F811
    desk.open_chat()
    words = page.locator("#messages .message.assistant p", has_text="Добавил поиск").first
    page.evaluate("getSelection().removeAllRanges()")
    words.click(button="right")
    expect(page.locator("#popover")).to_be_visible()
    expect(page.locator('#popover [data-action="note-keep"]')).to_have_count(0)  # nothing is selected
    page.keyboard.press("Escape")
    desk.select()
    words.click(button="right", position={"x": 60, "y": 8})
    menu = page.locator("#popover .menu-item")
    expect(menu.nth(0)).to_have_text("Копировать")
    expect(menu.nth(1)).to_have_text("В заметки")
    expect(menu.nth(2)).to_have_text("Спросить об этом")
    menu.nth(1).click()
    expect(page.locator(TOAST)).to_contain_text("Сохранено")
    expect(page.locator("#popover")).to_be_hidden()
    assert desk.kept() == [("Добавил поиск по имени файла", False)]
    desk.select()
    words.click(button="right", position={"x": 60, "y": 8})
    menu.nth(2).click()
    expect(page.locator("#popover")).to_be_hidden()
    expect(page.locator("#prompt")).to_have_value("> Добавил поиск по имени файла\n\n")


def test_the_word_of_it_can_show_it_in_all_projects(desk, page):  # noqa: F811
    desk.open_chat()
    desk.select()
    page.locator(".note-keep").click()
    page.locator(TOAST).get_by_role("button", name="Показывать во всех").click()
    expect(page.locator(TOAST)).to_have_text("Заметка видна во всех проектах")
    assert desk.kept() == [("Добавил поиск по имени файла", True)]


def test_ones_own_words_are_written_in_the_window(desk, page):  # noqa: F811
    desk.open_chat()
    desk.open()
    field = page.locator(".notes-new textarea")
    expect(field).to_be_focused()
    expect(page.locator(".notes-empty")).to_contain_text("Выдели текст в чате")
    page.keyboard.type("Спросить про адрес")
    page.keyboard.press("Shift+Enter")
    page.keyboard.type("и про порт")
    page.keyboard.press("Enter")
    expect(page.locator(CARD)).to_have_count(1)
    expect(field).to_have_value("")
    expect(field).to_be_focused()
    assert desk.kept() == [("Спросить про адрес\nи про порт", False)]
    expect(page.locator(CARD + " .note-from")).to_contain_text("Своя запись")
    page.locator(".notes-new .btn").click()  # nothing is typed: nothing is added
    expect(field).to_be_focused()
    page.keyboard.type("Второе")
    page.locator(".notes-new .btn").click()
    expect(page.locator(CARD + " .note-text").first).to_have_text("Второе")
    # What the app refuses stays in the field, with the reason said.
    page.evaluate("document.querySelector('.notes-new textarea').value = 'x'.repeat(20001)")
    page.locator(".notes-new .btn").click()
    expect(page.locator(TOAST)).to_contain_text("до 20 000 знаков")
    assert len(field.input_value()) == 20001


def test_a_note_is_changed_in_its_place(desk, page):  # noqa: F811
    note = desk.write("Старые слова")
    desk.write("Другая")
    desk.open_chat()
    desk.open()
    card, field = page.locator(f'{WINDOW} [data-note="{note}"]').first, page.locator(".note-form textarea")
    card.locator('[data-action="note-edit"]').click()
    expect(field).to_be_focused()
    expect(field).to_have_value("Старые слова")
    page.keyboard.type(" не те")
    page.keyboard.press("Escape")  # the note's field goes, the window stays
    expect(field).to_have_count(0)
    expect(page.locator(WINDOW)).to_be_visible()
    expect(card.locator(".note-text")).to_have_text("Старые слова")
    expect(card.locator('[data-action="note-edit"]')).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.type(" и новые")
    # Another note is shown everywhere meanwhile: what is typed here stays.
    page.locator(CARD + " .note-where").first.click()
    expect(page.locator(CARD + " .note-where").first).to_have_text("Во всех проектах")
    expect(field).to_have_value("Старые слова и новые")
    field.press("Enter")
    expect(card.locator(".note-text")).to_have_text("Старые слова и новые")
    expect(card.locator('[data-action="note-edit"]')).to_be_focused()
    assert ("Старые слова и новые", False) in desk.kept()


def test_a_deleted_note_can_be_had_back(desk, page):  # noqa: F811
    for text in ("Первая", "Вторая", "Третья"):
        desk.write(text)
    desk.open_chat()
    desk.open()
    texts = page.locator(CARD + " .note-text")
    expect(texts).to_have_text(["Третья", "Вторая", "Первая"])
    cards, gone = page.locator(CARD), re.compile(r"\bgone\b")
    places = [card.bounding_box() for card in cards.all()]
    # Pressed twice and once more in one place: one note is gone, and it keeps its place, to be had back.
    remove = cards.nth(0).locator('[data-action="note-remove"]').bounding_box()
    x, y = remove["x"] + remove["width"] / 2, remove["y"] + remove["height"] / 2
    page.mouse.dblclick(x, y)
    page.wait_for_timeout(600)
    page.mouse.click(x, y)
    expect(page.locator(".notes-kinds .active")).to_have_text("Заметки 2")
    expect(cards.nth(0)).to_have_class(gone)
    assert [text for text, _ in desk.kept()] == ["Вторая", "Первая"] and [card.bounding_box() for card in cards.all()] == places
    # Each of several, not the last one alone.
    cards.nth(1).locator('[data-action="note-remove"]').click()
    expect(page.locator(".notes-kinds .active")).to_have_text("Заметки 1")
    for number in (0, 1):
        cards.nth(number).get_by_role("button", name="Вернуть").click()
        expect(cards.nth(number)).not_to_have_class(gone)
    expect(texts).to_have_text(["Третья", "Вторая", "Первая"])
    assert [text for text, _ in desk.kept()] == ["Третья", "Вторая", "Первая"]
    # From the keyboard the focus goes to the way back, and not to the next one's "Delete".
    cards.nth(1).locator('[data-action="note-remove"]').focus()
    page.keyboard.press("Enter")
    expect(cards.nth(1).get_by_role("button", name="Вернуть")).to_be_focused()
    page.keyboard.press("Enter")
    expect(cards.nth(1)).not_to_have_class(gone)
    # With the window closed as well.
    cards.nth(0).locator('[data-action="note-remove"]').click()
    expect(cards.nth(0)).to_have_class(gone)
    page.keyboard.press("Escape")
    expect(page.locator(WINDOW)).to_have_count(0)
    page.locator(TOAST).get_by_role("button", name="Вернуть").click()
    page.wait_for_function("!document.querySelector('#toasts .toast')")
    assert [text for text, _ in desk.kept()] == ["Третья", "Вторая", "Первая"]


def test_the_places_are_chosen_and_a_note_goes_from_one_to_all(desk, page):  # noqa: F811
    shop = desk.chat("shop", "Каталог")
    desk.ask("add", text="Из магазина", chat=shop["id"], message="m")
    desk.write("Из атласа")
    desk.open_chat()
    desk.open()
    texts, scope = page.locator(CARD + " .note-text"), page.locator(".notes-scope .tab-button")
    expect(scope).to_have_text(["Этот чат", "Проект atlas", "Все"])
    expect(texts).to_have_text(["Из атласа"])
    scope.nth(2).click()
    expect(texts).to_have_text(["Из атласа", "Из магазина"])
    where = page.locator(CARD).nth(1).locator(".note-where")
    expect(where).to_have_text("Только в shop")
    where.click()
    expect(where).to_have_text("Во всех проектах")
    scope.nth(1).click()
    expect(texts).to_have_text(["Из атласа", "Из магазина"])
    where.click()  # hidden here from now on, and still in the list: the press can be taken back
    expect(where).to_have_text("Только в shop")
    expect(where).to_be_focused()
    scope.nth(0).click()
    expect(page.locator(".notes-empty")).to_be_visible()
    page.keyboard.press("Escape")
    desk.open()
    expect(texts).to_have_text(["Из атласа"])


def test_a_note_goes_into_the_message_only_by_the_users_hand(desk, page):  # noqa: F811
    desk.write("Адрес: api.example\nпорт 8080")
    desk.open_chat()
    page.locator("#prompt").fill("Проверь")
    desk.open()
    page.locator(CARD).get_by_role("button", name="В сообщение").click()
    expect(page.locator(WINDOW)).to_have_count(0)
    expect(page.locator("#prompt")).to_have_value("Проверь\n\n> Адрес: api.example\n> порт 8080\n\n")
    expect(page.locator("#prompt")).to_be_focused()


def test_words_not_kept_yet_are_asked_about(desk, page):  # noqa: F811
    desk.write("Есть")
    desk.open_chat()
    desk.open()
    page.keyboard.type("Не дописал")
    page.keyboard.press("Escape")
    asks = page.locator(".settings-confirm")
    expect(asks).to_be_visible()
    asks.get_by_role("button", name="Отмена").click()
    expect(page.locator(".notes-new textarea")).to_have_value("Не дописал")
    page.locator(CARD + " .note-copy, " + CARD + ' [data-action="note-copy"]').click()
    expect(page.locator(TOAST)).to_contain_text("Скопировано")
    page.locator(WINDOW + ' [data-action="close-modal"]').click()
    asks.get_by_role("button", name="Отмена").click()
    page.locator(".notes-new textarea").fill("")
    page.keyboard.press("Escape")
    expect(page.locator(WINDOW)).to_have_count(0)


def test_each_button_says_whose_note_it_is_about(desk, page):  # noqa: F811
    for text in ("Первая", "Вторая, " + "слово " * 40, "Третья\nи ещё строка"):
        desk.write(text, message="m")
    desk.open_chat()
    desk.open()
    names = page.locator(CARD + " button").evaluate_all("(all) => all.map((one) => one.getAttribute('aria-label') || one.getAttribute('aria-describedby'))")
    assert len(names) == len(set(names)) and "Удалить: Третья" in names and max(map(len, names)) < 120


def test_a_long_note_is_folded(desk, page):  # noqa: F811
    desk.write("\n".join(f"строка {number}" for number in range(30)))
    desk.write("Короткая")
    desk.open_chat()
    desk.open()
    more = page.locator('[data-action="note-whole"]')
    expect(more).to_have_text(["Показать целиком"])
    low = page.locator(CARD + " .note-text").nth(1).bounding_box()["height"]
    more.click()
    expect(more).to_have_text(["Свернуть"])
    expect(more).to_be_focused()
    assert page.locator(CARD + " .note-text").nth(1).bounding_box()["height"] > low * 3


def test_many_notes_come_in_parts(desk, page):  # noqa: F811
    for number in range(103):
        desk.write(f"заметка {number}")
    desk.open_chat()
    desk.open()
    expect(page.locator(CARD)).to_have_count(100)
    page.locator('[data-action="notes-more"]').click()
    expect(page.locator(CARD)).to_have_count(103)
    expect(page.locator('[data-action="notes-more"]')).to_have_count(0)


def test_bookmarks_are_in_the_same_window(desk, page):  # noqa: F811
    desk.write("Заметка")
    answer = next(row for row in desk.session["messages"] if row["role"] == "assistant")
    desk.bridge.set_bookmark({"id": CHAT, "message_id": answer["id"], "value": True})
    desk.open_chat()
    desk.open()
    page.locator('.notes-kinds [data-name="bookmarks"]').click()
    expect(page.locator(".notes-new")).to_be_hidden()
    hit = page.locator(WINDOW + ' [data-action="bookmark-hit"]')
    expect(hit).to_contain_text("Добавить поиск по проекту")
    hit.click()
    expect(page.locator("#messages .message.search-flash")).to_be_visible()
    # Opened again it is on the page it was left on; from the chat's own button, for this chat.
    page.locator('#session-topline [data-action="bookmarks-open"]').click()
    expect(page.locator(".notes-kinds .active")).to_have_text("Закладки 1")
    expect(page.locator(".notes-scope .active")).to_have_text("Этот чат")


def test_a_project_with_none_shows_what_there_is_elsewhere(desk, page):  # noqa: F811
    shop = desk.chat("shop", "Каталог")
    desk.ask("add", text="Из магазина", chat=shop["id"])
    desk.open_chat()
    desk.open()
    expect(page.locator(".notes-scope .active")).to_have_text("Все")
    expect(page.locator(CARD)).to_have_count(1)


def test_a_note_of_a_chat_that_is_gone_says_so(desk, page):  # noqa: F811
    shop = desk.chat("atlas", "Старый разговор")
    desk.ask("add", text="Осталась", chat=shop["id"], message="m")
    desk.bridge.sessions.pop(shop["id"])
    desk.open_chat()
    desk.open()
    expect(page.locator(CARD + " .note-from")).to_contain_text("Старый разговор")
    expect(page.locator(CARD + " .note-from")).to_contain_text("чат удалён")
    expect(page.locator(CARD + " button.note-from")).to_have_count(0)


def test_the_word_of_it_never_lies_over_the_window(desk, page):  # noqa: F811
    """Said in the chat, it goes aside when a window opens over it; its own buttons keep their words on one line."""
    for number in range(12):
        desk.write(f"заметка {number}")
    desk.open_chat()
    desk.select()
    page.locator(".note-keep").click()
    told = page.locator(TOAST)
    lines = "(node) => { const range = document.createRange(); range.selectNodeContents(node); return new Set([...range.getClientRects()].map((one) => Math.round(one.top))).size; }"
    expect(told).to_be_visible()
    assert told.locator(".toast-do").evaluate_all(f"(all) => all.map({lines})") == [1, 1]
    desk.open()
    box = page.locator(WINDOW).bounding_box()
    page.wait_for_function("(low) => document.querySelector('#toasts .toast').getBoundingClientRect().top >= low", arg=box["y"] + box["height"])
    page.locator(CARD).first.locator('[data-action="note-remove"]').click()
    expect(told).to_contain_text("Заметка удалена")
    under = "() => document.querySelector('#toasts .toast').getBoundingClientRect().top >= document.querySelector('.notes-modal').getBoundingClientRect().bottom - 1"
    page.wait_for_function(under)
    for kind in ("bookmarks", "notes"):  # one is lower than the other
        page.locator(f'.notes-kinds [data-name="{kind}"]').click()
        expect(page.locator(".notes-kinds .active")).to_have_attribute("data-name", kind)
        page.wait_for_function(under)


@pytest.mark.parametrize("width", [700, 520])
def test_what_is_done_with_a_note_stays_together_in_a_narrow_window(desk, page, width):  # noqa: F811
    desk.write("Заметка", message="m")
    desk.open_chat()
    page.set_viewport_size({"width": width, "height": 760})
    page.evaluate("document.querySelector('.sidebar-link[data-action=bookmarks-open]').click()")
    page.locator(CARD).wait_for()
    tops = page.locator(CARD + " .note-tools > *").evaluate_all("(all) => all.map((one) => { const box = one.getBoundingClientRect(); return Math.round(box.top + box.height / 2); })")
    assert max(tops) - min(tops) <= 2 and len(tops) == 5
    assert page.locator(WINDOW).evaluate("(node) => node.scrollWidth - node.clientWidth") == 0


def test_the_switch_of_the_button_puts_both_away_and_the_menu_stays(desk, page):  # noqa: F811
    desk.open_chat()
    setting(page, quote_selection=False)
    desk.select()
    page.wait_for_timeout(300)
    assert page.locator(".quote-pair:visible").count() == 0
    page.locator("#messages .message.assistant p", has_text="Добавил поиск").first.click(button="right", position={"x": 60, "y": 8})
    expect(page.locator('#popover [data-action="note-keep"]')).to_be_visible()
