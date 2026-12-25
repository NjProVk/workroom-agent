"""The links under the chats fold like a shade: the bar on the line above them, dragged down, puts
them one by one from the top into a Menu button; a short sidebar folds what it cannot show."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.bridge import PAGE_ONLY  # noqa: E402
from sim_gui.services.settings import Settings  # noqa: E402
from sim_gui.services.settings_transfer import LOCAL  # noqa: E402
from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402

LINKS = '.sidebar-bottom .sidebar-link:not(#sidebar-more):not([hidden])'


def shown(page):  # noqa: F811
    return page.locator(LINKS + ':not(.folded) > span[data-i18n]').all_inner_texts()


def drag(page, rows):  # noqa: F811
    grip = page.locator('#sidebar-grip').bounding_box()
    row = page.locator(LINKS).last.bounding_box()["height"]
    x, y = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + rows * row / 2, steps=3)
    page.mouse.move(x, y + rows * row + 4, steps=3)
    page.mouse.up()


def test_the_shade_folds_the_links_into_the_menu_button(page):  # noqa: F811
    more = page.locator('#sidebar-more')
    expect(more).to_be_hidden()
    assert shown(page) == ['Закладки и заметки', 'Память', 'Схемы', 'Действия', 'Инструкции проекта', 'Импорт сессии', 'Настройки']
    expect(page.locator('#sidebar-grip')).to_have_attribute('title', 'Потяни вниз, чтобы убрать эти пункты в «Меню». Двойной клик сворачивает или разворачивает все.')
    # Two rows down: the Menu row takes one of them, so three links go into it, from the top.
    drag(page, 2)
    expect(more).to_be_visible()
    expect(more).to_contain_text('Меню')
    expect(more.locator('.sidebar-more-count')).to_have_text('3')
    assert shown(page) == ['Действия', 'Инструкции проекта', 'Импорт сессии', 'Настройки']
    assert wait_call(page, "save_settings", lambda args: "sidebar_menu_fold" in args) == {"sidebar_menu_fold": 2}
    # The menu lists them in their order, Settings' key beside it when it is there.
    more.click()
    items = page.locator('#popover .folded-link')
    expect(items).to_have_text(['Закладки и заметки', 'Память', 'Схемы'])
    # A link picked there does what it does in the sidebar, and the menu goes.
    items.nth(0).click()
    assert wait_call(page, "notes")["action"] == "list"
    expect(page.locator('#popover')).to_be_hidden()
    expect(page.locator('#modal-root [role="dialog"]')).to_be_visible()  # before that there is nothing to close
    page.keyboard.press('Escape')
    expect(page.locator('#modal-root [role="dialog"]')).to_have_count(0)
    # A double click on the bar unfolds a folded menu, and folds an open one whole; Settings goes last.
    page.locator('#sidebar-grip').dblclick()
    expect(more).to_be_hidden()
    assert len(shown(page)) == 7
    page.locator('#sidebar-grip').dblclick()
    expect(more.locator('.sidebar-more-count')).to_have_text('7')
    assert shown(page) == []
    more.click()
    expect(items.last).to_contain_text('Настройки')
    expect(items.last.locator('kbd')).to_be_visible()
    more.click()  # a second click closes the menu
    expect(page.locator('#popover')).to_be_hidden()
    # From the keyboard: up gives a row back, Home unfolds all.
    page.locator('#sidebar-grip').focus()
    page.keyboard.press('ArrowUp')
    assert shown(page) == ['Настройки']
    page.keyboard.press('Home')
    expect(more).to_be_hidden()
    assert len(shown(page)) == 7
    assert wait_call(page, "save_settings", lambda args: args.get("sidebar_menu_fold") == 0) == {"sidebar_menu_fold": 0}
    assert page.evaluate("window.uiErrors") == []


def test_the_fold_is_kept_and_a_short_sidebar_folds_what_it_cannot_show(page):  # noqa: F811
    more = page.locator('#sidebar-more')
    # Kept in the settings: an app started again shows the menu as it was left.
    setting(page, sidebar_menu_fold=3)
    expect(more.locator('.sidebar-more-count')).to_have_text('4')
    assert shown(page) == ['Инструкции проекта', 'Импорт сессии', 'Настройки']
    setting(page, sidebar_menu_fold=0)
    expect(more).to_be_hidden()
    # A short window: the links that do not fit fold into the menu, named as ever, and the sidebar
    # does not have to scroll; a taller one gives them back.
    page.set_viewport_size({"width": 1280, "height": 560})
    expect(more).to_be_visible()
    side = page.locator('.sidebar')
    assert side.evaluate("node => node.scrollHeight <= node.clientHeight + 1")
    assert shown(page)[-1] == 'Настройки'
    page.set_viewport_size({"width": 1440, "height": 940})
    expect(more).to_be_hidden()
    assert len(shown(page)) == 7
    # A link switched on in Settings (the library) takes its place among the links the shade folds.
    setting(page, project_library=True, sidebar_menu_fold=2)
    expect(more.locator('.sidebar-more-count')).to_have_text('3')
    assert shown(page) == ['Действия', 'Библиотека', 'Инструкции проекта', 'Импорт сессии', 'Настройки']
    setting(page, sidebar_menu_fold=4)
    assert shown(page) == ['Инструкции проекта', 'Импорт сессии', 'Настройки']
    assert page.evaluate("window.uiErrors") == []


def test_the_fold_is_the_pages_own_setting(tmp_path):
    """How the sidebar looks is this computer's: it never reaches the engine or a settings file."""
    assert "sidebar_menu_fold" in PAGE_ONLY and "sidebar_menu_fold" in LOCAL
    settings = Settings(tmp_path)
    settings.save({"sidebar_menu_fold": 4})
    assert Settings(tmp_path).values["sidebar_menu_fold"] == 4
    with pytest.raises(ValueError):
        settings.save({"sidebar_menu_fold": 21})
