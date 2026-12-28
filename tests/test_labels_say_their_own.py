"""Words that said another thing than what they stand at: a pencil of a note, the usual address of a recogniser, the line over
a command that has gone from under it, a piece of an answer in the search, where a note comes from."""
import pytest

from sim_gui.engine.turn_support import question_view
from sim_gui.services import search


@pytest.mark.parametrize("line, left", [
    ("Выполнить команду в консоли (таймаут 120 сек):", "Выполнить команду в консоли (таймаут 120 сек)"),
    ("Exécuter dans la console (délai 120 s) :", "Exécuter dans la console (délai 120 s)"), ("在控制台执行（超时 120 秒）：", "在控制台执行（超时 120 秒）")])
def test_the_card_of_a_command_has_no_line_that_leads_nowhere(line, left):
    """The console writes the command under it; the card shows the command by itself, on the page and on the phone."""
    command = "pytest -q\npython report.py"
    for shown in (command, "pytest -q\n  python report.py"):  # also where the console shows it a little differently
        view = question_view(f"Выполнить?\n{line}\n{shown}\nОсторожно: меняет файлы\n\ny — выполнить", command)
        assert view["title"] == "Выполнить?" and view["notes"] == [left]
        assert view["rows"] == [["$", command], ["Осторожно", "меняет файлы"]]
    # A colon that leads somewhere stays.
    assert question_view("Удалить?\nУйдут файлы:\nстарое.txt")["notes"] == ["Уйдут файлы:", "старое.txt"]


def test_a_found_answer_is_shown_as_it_is_read():
    answer = "## Итог\n\n- **Корзина** считает [сумму](https://shop.test/cart) верно\n- `__init__` не менял\n\n| Файл | Строк |\n|---|---|\n| cart.py | 12 |"
    chat = {"id": "a", "title": "", "project": "", "updated": "2026-12-28T10:00:00", "messages": [
        {"id": "u", "role": "user", "text": "Почини **корзину**"}, {"id": "m", "role": "assistant", "blocks": [{"type": "content", "text": answer}]}]}
    found = {row["kind"]: row["snippet"] for row in search.search([chat], "корзин")["results"]}
    assert found["assistant"] == "Итог Корзина считает сумму верно __init__ не менял Файл · Строк cart.py · 12"
    assert found["user"] == "Почини **корзину**"  # what a person typed is shown as typed
    # Found inside the marks themselves (an address): the piece is shown with them, or it would not have the word.
    assert "https://shop.test/cart" in search.search([chat], "shop.test")["results"][0]["snippet"]


# -- The page ----------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def test_the_usual_address_is_named_and_not_said_to_be_filled_in(page):  # noqa: F811
    page.keyboard.press("Control+Comma")
    page.locator('[data-action="settings-tab"][data-tab="voice"]').click()
    field = page.locator(".setting-field", has=page.locator("#setting-voice_url"))
    expect(field.locator("input")).to_have_value("")
    expect(field.locator("[data-help]")).to_have_text("Обычно это http://127.0.0.1:8178/inference. Меняй, если программа запущена на другом.")
    page.locator("#settings-search").fill("распознавания")  # and the search shows it so
    expect(page.locator(".settings-hits")).to_contain_text("http://127.0.0.1:8178/inference")


def test_a_note_of_memory_says_what_its_pencil_does_and_whose_it_is(page):  # noqa: F811
    title = "Очень длинное название чата, в котором эта заметка появилась на свет"
    page.evaluate("""(title) => { const note = { scope: 'global', title: 'Сборка', body: 'Тесты запускаются из .venv', updated: '2026-12-01 10:00:00', until: '', author: 'agent', project: 'atlas', used: 2,
      chat: { id: 'fixture-session', title }, not_here: [], unused: false, doubted: false };
      window.__fixtureReply = (method) => (method === 'memory' ? { result: { notes: [note], past: [], rivals: [], others: [], project: 'atlas', days: 30, chat: null } } : undefined); }""", title)
    page.locator('.sidebar [data-action="notebook"]').click()
    card = page.locator(".memory-card").first
    expect(card.locator('[data-action="memory-edit"]')).to_have_attribute("title", "Редактировать заметку")
    origin, link = card.locator(".memory-origin"), card.locator('[data-action="memory-chat"]')
    expect(origin).to_contain_text(f"из чата «{title}» · atlas · ")
    # The name goes on where the words before it end, and what follows goes on where it ends: one text over two lines.
    lines = origin.evaluate("""(node) => { const range = document.createRange(), link = node.querySelector('a'), at = (box) => Math.round(box.top);
      range.selectNodeContents(link); const name = [...range.getClientRects()]; range.setStart(node, 0); range.setEndBefore(link);
      const before = [...range.getClientRects()].at(-1); range.setStartAfter(link); range.setEnd(node, node.childNodes.length); const after = range.getClientRects()[0];
      return [name.length, at(before) === at(name[0]), at(after) === at(name.at(-1))]; }""")
    assert lines[0] > 1 and lines[1:] == [True, True], lines
    link.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".memory-modal")).to_have_count(0)
    expect(page.locator("#session-title")).to_be_visible()
