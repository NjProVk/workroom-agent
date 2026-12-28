"""A chat keeps the folder it was made in. Another one chosen in it is a new chat there: the menu says so before the press,
and what stands in the message field goes along, so that nothing typed disappears from the screen."""
import base64

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import away, page  # noqa: F401,E402 (fixture)

DOT = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
SPACE = """() => { const f = window.__fixture;
  f.settings.workspaces = [{ id: 'w', name: 'Магазин', folders: ['F:/work/atlas', 'F:/work/shop'] }]; f.settings.active_workspace = 'w';
  f.session.workspace_id = 'w'; f.send('settings', f.settings); f.emit(); }"""


def shop(page, chat=True):  # noqa: F811
    """A workspace of two folders, and the chat of the first one open."""
    page.evaluate(SPACE)
    if chat:
        page.locator('.session-row[data-id="fixture-session"]').click()
        expect(page.locator("#session-topline")).to_be_visible()


def menu(page):  # noqa: F811
    page.locator("#composer-project").click()
    away(page)
    return page.locator("#popover")


def draft(page, key):  # noqa: F811
    return page.evaluate("(key) => window.__fixture.calls.filter((call) => call.method === 'save_draft' && call.args.id === key).at(-1)?.args", key)


def test_the_menu_of_an_open_chat_says_that_another_folder_is_another_chat(page):  # noqa: F811
    shop(page, chat=False)
    # No chat yet: the folder of the next one is chosen here, and the one chosen now is marked.
    box = menu(page)
    expect(box.locator(".menu-label")).to_have_text("Магазин")
    expect(box.locator('[data-action="use-folder"]')).to_have_count(2)
    expect(box.locator(".menu-item.selected")).to_contain_text("atlas")
    page.keyboard.press("Escape")
    page.locator('.session-row[data-id="fixture-session"]').click()
    box = menu(page)
    expect(box.locator(".menu-label")).to_have_text(["Новый чат в другой папке", "Этот чат"])
    expect(box.locator('[data-action="use-folder"]')).to_have_count(1)  # its own is no other folder
    expect(box.locator('[data-action="use-folder"]')).to_contain_text("shop")
    expect(box.locator('[data-action="reveal"]')).to_contain_text("F:/work/atlas")
    expect(box.locator(".menu-item.selected")).to_have_count(0)


@pytest.mark.parametrize("way", ["use-folder", "project", "use-temporary"])
def test_what_is_typed_goes_along_into_the_new_chat(page, way):  # noqa: F811
    shop(page)
    page.locator("#prompt").fill("Проверь цены в прайсе")
    page.evaluate("""([name, data]) => { const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0)), items = new DataTransfer();
      items.items.add(new File([bytes], name, { type: 'image/png' })); items.items.add(new File(['Кружка 450 ₴'], 'прайс.txt', { type: 'text/plain' }));
      document.dispatchEvent(new ClipboardEvent('paste', { clipboardData: items, bubbles: true })); }""", ["чек.png", base64.b64encode(DOT).decode()])
    expect(page.locator("#attachments .attachment-chip")).to_have_count(2)
    menu(page).locator(f'[data-action="{way}"]').click()
    expect(page.locator("#session-topline")).to_be_hidden()  # a new chat
    expect(page.locator("#prompt")).to_have_value("Проверь цены в прайсе")
    expect(page.locator("#attachments .attachment-chip")).to_have_count(2)
    key = {"use-folder": "new:F:/work/shop", "project": "new:F:/work/new-project", "use-temporary": "new:"}[way]
    assert draft(page, key)["text"] == "Проверь цены в прайсе" and draft(page, "fixture-session")["text"] == ""
    # The chat it was typed in is empty now, and the new one still has it.
    page.locator('.session-row[data-id="fixture-session"]').click()
    expect(page.locator("#prompt")).to_have_value("")
    expect(page.locator("#attachments .attachment-chip")).to_have_count(0)
    page.locator('[data-action="new"]').first.click()
    expect(page.locator("#prompt")).to_have_value("Проверь цены в прайсе")
    expect(page.locator("#attachments .attachment-chip")).to_have_count(2)


def test_a_file_of_the_folder_stays_with_it_and_is_named(page):  # noqa: F811
    """It is read in its own folder only, and its text carried over would go round the locks of that project."""
    shop(page)
    page.evaluate("""() => { window.__fixtureReply = (method) => method === 'attach' ? { result: [{ path: 'src/cart.py', size: 10 }] } : undefined; }""")
    page.locator('[data-action="add-menu"]').click()
    page.locator('#popover [data-action="attach"]').click()
    expect(page.locator("#attachments")).to_contain_text("cart.py")
    page.locator("#prompt").fill("Проверь")
    menu(page).locator('[data-action="use-folder"]').click()
    expect(page.locator("#toasts")).to_contain_text("Файлы из прежней папки не перенесены: cart.py")
    expect(page.locator("#prompt")).to_have_value("Проверь")
    expect(page.locator("#attachments .attachment-chip")).to_have_count(0)
    page.locator('.session-row[data-id="fixture-session"]').click()
    expect(page.locator("#attachments")).to_contain_text("cart.py")


def test_a_message_begun_there_before_is_kept_too(page):  # noqa: F811
    shop(page, chat=False)
    menu(page).locator('[data-action="use-folder"]').nth(1).click()
    page.locator("#prompt").fill("Начато раньше")
    page.locator('.session-row[data-id="fixture-session"]').click()
    page.locator("#prompt").fill("Набрано сейчас")
    menu(page).locator('[data-action="use-folder"]').click()
    expect(page.locator("#prompt")).to_have_value("Начато раньше\n\nНабрано сейчас")


def test_what_is_typed_while_the_folder_changes_is_kept(page):  # noqa: F811
    """The app was busy for a moment, and the words typed right after the folder was chosen were gone with its answer."""
    shop(page, chat=False)
    page.evaluate("() => { window.__fixtureReply = (method) => method === 'use_folder' ? { delay: 150 } : undefined; }")
    menu(page).locator('[data-action="use-folder"]').nth(1).click()
    page.locator("#prompt").fill("Набрано в ту же секунду")
    expect(page.locator("#composer-project")).to_contain_text("shop")
    expect(page.locator("#prompt")).to_have_value("Набрано в ту же секунду")


def test_an_empty_field_takes_nothing_along(page):  # noqa: F811
    shop(page)
    menu(page).locator('[data-action="use-folder"]').click()
    expect(page.locator("#session-topline")).to_be_hidden()
    expect(page.locator("#prompt")).to_have_value("")
    expect(page.locator("#composer-project")).to_contain_text("shop")
    expect(page.locator("#toasts")).to_be_empty()


def test_the_names_of_the_files_go_the_way_the_page_is_read(page):  # noqa: F811
    shop(page)
    page.evaluate("""() => { const f = window.__fixture; f.settings.language = 'ar'; f.send('settings', f.settings);
      window.__fixtureReply = (method) => method === 'attach' ? { result: [{ path: 'src/cart.py', size: 10 }, { path: 'README.md', size: 10 }] } : undefined; }""")
    page.locator('[data-action="add-menu"]').click()
    page.locator('#popover [data-action="attach"]').click()
    menu(page).locator('[data-action="use-folder"]').click()
    expect(page.locator("#toasts")).to_contain_text("README.md")
    first, second = page.evaluate("""() => { const walk = document.createTreeWalker(document.querySelector('#toasts'), NodeFilter.SHOW_TEXT), at = {}; let node;
      while ((node = walk.nextNode())) for (const name of ['cart.py', 'README.md']) { const from = node.data.indexOf(name); if (from < 0) continue;
        const range = document.createRange(); range.setStart(node, from); range.setEnd(node, from + name.length); at[name] = range.getBoundingClientRect().x; }
      return [at['cart.py'], at['README.md']]; }""")
    assert first > second, "the first of the names stands first, on the right"
