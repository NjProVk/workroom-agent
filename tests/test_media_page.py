"""The page: an image, a GIF, a video or a sound an answer names is drawn in the chat, opens in the
middle of the window on a click, and follows the settings (GIFs playing or still, the web asked)."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def answer(page, text):  # noqa: F811
    """The open chat's last answer gets one more piece of text."""
    page.evaluate("""(text) => { const s = window.__fixture.session;
      s.messages.at(-1).blocks.push({ type: 'content', text }); window.__fixture.emit(); }""", text)


def calls(page):  # noqa: F811
    return page.evaluate("window.__fixture.calls.filter((c) => c.method === 'media_open').map((c) => c.args)")


def test_a_picture_in_an_answer_opens_in_the_middle(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    answer(page, "Вот схема:\n\n![Схема модулей](docs/modules.png)\n\nИ запись: ![Запись](clips/run.mp4)\n\nВ коде `![не картинка](x.png)` остаётся текстом.")
    picture = page.locator('.chat-media[data-kind="image"]')
    expect(picture).to_have_count(1)
    expect(picture.locator('img')).to_have_attribute('alt', 'Схема модулей')
    assert calls(page)[0] == {"id": "fixture-session", "src": "docs/modules.png", "confirmed": False}
    expect(page.locator('.chat-media[data-kind="video"] video')).to_have_attribute('preload', 'metadata')
    expect(page.locator('.chat-media')).to_have_count(2)  # the one in code is not media
    # The magnifier shows when the pointer is over the picture.
    zoom = picture.locator('.chat-media-zoom')
    assert zoom.evaluate("node => getComputedStyle(node).opacity") == "0"
    picture.locator('.chat-media-frame').hover()
    expect(zoom).to_have_css('opacity', '1')
    zoom.click()
    viewer = page.locator('.media-viewer')
    expect(viewer).to_be_visible()
    expect(viewer.locator('.media-viewer-name')).to_have_text('Схема модулей')
    expect(viewer.locator('.media-viewer-stage img')).to_be_visible()
    # No second magnifier on what is open already: a click on the picture puts it back.
    assert viewer.locator('.media-viewer-stage img').evaluate("node => getComputedStyle(node).cursor") == "zoom-out"
    viewer.locator('.media-viewer-stage img').click()
    expect(viewer).to_have_count(0)
    expect(page.locator('#session-topline')).to_be_visible()
    # Full size is a button of the bar, there for a picture larger than the window; Escape closes.
    zoom.click()
    expect(viewer).to_be_visible()
    size = viewer.locator('[data-media="size"]')
    size.evaluate("node => { node.hidden = false; }")
    size.click()
    expect(viewer.locator('.media-viewer-stage')).to_have_class('media-viewer-stage actual')
    expect(size).to_have_attribute('title', 'По размеру окна')
    size.click()
    expect(viewer.locator('.media-viewer-stage')).to_have_class('media-viewer-stage')
    page.keyboard.press('Escape')
    expect(viewer).to_have_count(0)
    # With the keyboard, and closed by a click beside the picture.
    picture.locator('.chat-media-frame').focus()
    page.keyboard.press('Enter')
    expect(viewer).to_be_visible()
    viewer.locator('.media-viewer-stage').click(position={"x": 8, "y": 8})
    expect(viewer).to_have_count(0)
    # A file that is not there says so where the picture would be.
    answer(page, "![Нет такого](missing.png)")
    expect(page.locator('.chat-media[data-state="failed"]')).to_contain_text('Файл не найден')
    assert page.evaluate("window.uiErrors") == []


def test_a_gif_stands_still_when_asked_to(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    answer(page, "![Демо](demo.gif)")
    playing = page.locator('.chat-media[data-kind="gif"]')
    expect(playing.locator('img')).to_be_visible()
    expect(playing.locator('.chat-media-badge')).to_have_count(0)
    # Off in the settings: the first frame as a still picture with a mark, playing once opened.
    setting(page, media_gif_autoplay=False)
    still = page.locator('.chat-media[data-kind="gif"] .chat-media-frame.still')
    expect(still.locator('canvas')).to_be_visible()
    expect(still.locator('img')).to_have_count(0)
    expect(still.locator('.chat-media-badge')).to_have_text('GIF')
    still.click()
    expect(page.locator('.media-viewer .media-viewer-stage img')).to_be_visible()
    page.keyboard.press('Escape')
    assert page.evaluate("window.uiErrors") == []


def test_a_file_from_the_web_waits_for_a_click(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    answer(page, "![Кот](https://example.org/cat.png?id=7)")
    card = page.locator('.chat-media[data-state="ask"]')
    expect(card).to_contain_text('Файл с example.org')
    assert calls(page) == []  # nothing was asked of the app, and so of the web
    card.locator('[data-action="media-load"]').click()
    expect(page.locator('.chat-media[data-kind="image"] img')).to_be_visible()
    assert calls(page) == [{"id": "fixture-session", "src": "https://example.org/cat.png?id=7", "confirmed": True}]
    # Opened, it offers the link itself too.
    page.locator('.chat-media-frame').click()
    page.locator('.media-viewer [data-media="link"]').click()
    assert wait_call(page, "open_url") == {"url": "https://example.org/cat.png?id=7"}
    page.keyboard.press('Escape')
    # Never: the link stays a link. At once: no card.
    setting(page, media_remote="never")
    answer(page, "![Пёс](https://example.org/dog.png)")
    expect(page.locator('.chat-media[data-state="named"] a')).to_have_attribute('href', 'https://example.org/dog.png')
    setting(page, media_remote="always")
    expect(page.locator('.chat-media[data-kind="image"] img')).to_have_count(2)
    assert calls(page)[-1] == {"id": "fixture-session", "src": "https://example.org/dog.png", "confirmed": True}
    assert page.evaluate("window.uiErrors") == []


def test_media_can_be_switched_off_and_is_set_up_in_appearance(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    setting(page, media_inline=False)
    answer(page, "![Схема](docs/modules.png) и ![Кот](https://example.org/cat.png)")
    expect(page.locator('.chat-media')).to_have_count(0)
    last = page.locator('#messages article.message.assistant').last
    expect(last).to_contain_text('Схема: docs/modules.png')
    expect(last.locator('a[href="https://example.org/cat.png"]')).to_have_text('Кот')
    assert calls(page) == []
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    expect(page.locator('#toggle-media_inline')).not_to_be_checked()
    expect(page.locator('#toggle-media_gif_autoplay')).to_be_checked()
    expect(page.locator('#setting-media_remote')).to_have_value('ask')
    page.locator('#toggle-media_inline').check()
    page.locator('#setting-media_remote').select_option('never')
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: "media_remote" in args)
    assert saved["media_inline"] is True and saved["media_gif_autoplay"] is True and saved["media_remote"] == "never"
    assert page.evaluate("window.uiErrors") == []


def test_an_answer_cannot_slip_attributes_into_a_link_through_an_image(page):  # noqa: F811
    # The marks images leave were replaced in the sanitized HTML as text: one inside a link's title
    # closed the attribute, and the model's own attributes (a full-window invisible button that sets
    # full access) came through.
    setting(page, media_inline=False)
    page.locator('[data-action="session"]').click()
    answer(page, '![w](<https://a.b/ style=position:fixed;inset:0 data-action=set-permission data-value=bypassPermissions x>) '
                 '[ok](#a "0") and \uE0000\uE001 typed by the model')
    body = page.locator('#messages article.message.assistant').last
    expect(body).to_contain_text('typed by the model')
    assert body.locator('[data-action="set-permission"]').count() == 0
    assert body.locator('[style]').count() == 0
    assert '\uE000' not in body.inner_html() and '\uE001' not in body.inner_html()
