"""A chat put in the archive leaves the list: the app says where it is and offers the way back, for one and for several,
and an archived chat that stays open says in its head what it is."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)

MORE = """() => { const f = window.__fixture;
  for (const [id, title, archived] of [['two', 'Второй чат', false], ['three', 'Третий чат', false], ['old', 'Давно в архиве', true]]) {
    const row = { ...JSON.parse(JSON.stringify(f.session)), id, title, archived };
    f.sessions.push(row); f.send('session_summary', { ...row, messages: undefined }); } }"""


@pytest.fixture
def chats(page):  # noqa: F811
    page.evaluate(MORE)
    page.locator('.session-row[data-id="fixture-session"]').click()
    expect(page.locator("#session-topline")).to_be_visible()
    return page


def archive(page, sid):  # noqa: F811
    page.locator(f'.session-row[data-id="{sid}"]').click(button="right")
    page.locator('#popover [data-action="archive"]').click()


def rows(page):  # noqa: F811
    return page.locator(".session-row").evaluate_all("(rows) => rows.map((row) => row.dataset.id).sort()")


def test_a_chat_that_leaves_the_list_says_where_it_went(chats):
    page = chats
    archive(page, "two")
    note = page.locator("#toasts .toast")
    expect(note.locator("span").first).to_have_text("Чат в архиве")
    assert rows(page) == ["fixture-session", "three"]
    expect(page.locator("#archive-chip")).to_be_hidden()  # the open chat is not the one that went
    note.locator(".toast-do", has_text="Вернуть").click()
    expect(page.locator('.session-row[data-id="two"]')).to_be_visible()
    assert page.evaluate("window.__fixture.sessions.find((row) => row.id === 'two').archived") is False


def test_the_open_chat_says_that_it_is_in_the_archive(chats):
    page = chats
    archive(page, "fixture-session")
    chip = page.locator("#archive-chip")
    expect(chip).to_be_visible()
    expect(chip).to_contain_text("Чат в архиве")
    expect(page.locator("#messages")).to_contain_text("Готово.")  # it stays open
    page.set_viewport_size({"width": 1000, "height": 620})
    expect(chip.locator("span")).to_be_in_viewport(ratio=1)
    # The way back, from the keyboard too: the focus does not go with the button.
    chip.focus()
    page.keyboard.press("Enter")
    expect(chip).to_be_hidden()
    expect(page.locator("#toasts")).to_be_empty()  # it said that the chat is in the archive
    expect(page.locator("#prompt")).to_be_focused()
    expect(page.locator('.session-row[data-id="fixture-session"]')).to_be_visible()
    # Opened from the archive, it says so at once.
    page.locator('[data-action="toggle-archive"]').click()
    page.evaluate("() => { window.__fixture.sessions.find((row) => row.id === 'old').messages[0].text = 'из архива'; }")
    page.locator('.session-row[data-id="old"]').click()
    expect(chip).to_be_visible()


def test_several_chats_go_and_come_back_together(chats):
    page = chats
    for sid in ("two", "three"):
        page.locator(f'.session-row[data-id="{sid}"]').click(modifiers=["Control"])
    page.locator('#bulk-bar [data-bulk="archive"]').click()
    note = page.locator("#toasts .toast")
    expect(note.locator("span").first).to_have_text("2 чата в архиве")
    assert rows(page) == ["fixture-session"]
    note.locator(".toast-do", has_text="Вернуть").click()
    expect(page.locator(".session-row")).to_have_count(3)
    # Only those that went come back: what was in the archive before stays there.
    assert page.evaluate("window.__fixture.calls.filter((call) => call.method === 'session_bulk').at(-1).args") == {"ids": ["two", "three"], "action": "unarchive"}
    assert page.evaluate("window.__fixture.sessions.find((row) => row.id === 'old').archived") is True
