"""The main screen and the windows outside Settings: whose the model is, what a menu says, where a window stands."""
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect

from test_frontend import page, preload  # noqa: F401,E402 (fixture)

PLACES = ('.local-badge', '.profile [data-model-place]', '#welcome .welcome-project')


def setting(page, **values):  # noqa: F811
    page.evaluate("(values) => { Object.assign(window.__fixture.settings, values); window.__fixture.send('settings', window.__fixture.settings); }", values)


def test_a_cloud_model_is_never_called_local(page):  # noqa: F811
    badge, sidebar, welcome = (page.locator(place) for place in PLACES)
    expect(badge).to_have_text('Локальная модель')
    expect(sidebar).to_contain_text('Локальная модель')
    expect(welcome).to_contain_text('Локальная модель')
    # Another model chosen for the next message: the app is asked about that one.
    page.evaluate("window.__fixtureReply = (method, args) => method === 'model_place' ? { result: { own: args.model !== 'gpt-9' } } : undefined")
    page.locator('#model-button').click()
    page.locator('#model-search').fill('gpt-9')
    page.locator('#model-search').press('Enter')
    expect(badge).to_have_text('Облачная модель')
    expect(sidebar).to_contain_text('Облачная модель')
    expect(welcome).to_contain_text('Облачная модель')
    expect(page.locator('#welcome-model')).to_have_text('gpt-9')
    assert 'Локальная модель' not in page.locator('body').inner_text()
    # No answer about it: nothing is claimed.
    page.evaluate("window.__fixtureReply = (method) => method === 'model_place' ? { error: 'gone' } : undefined")
    setting(page, ollama_host="https://api.example.com/v1")
    for place in PLACES:
        expect(page.locator(place)).to_be_hidden()


def test_the_message_box_menus_say_that_they_are_menus(page):  # noqa: F811
    arrows = page.evaluate("""() => ['#composer-project', '#permission-button', '#mode-button', '#model-button'].map((id) => {
      const box = document.querySelector(id + ' > svg:last-child').getBoundingClientRect(); return [box.width, box.height]; })""")
    assert arrows == [[10, 10]] * 4
    page.locator('#composer-project').click()
    help_ = page.locator('#popover [data-action="use-temporary"] small')
    assert help_.evaluate("node => node.scrollWidth <= node.clientWidth && node.scrollHeight <= node.clientHeight + 1")


def test_the_search_field_stays_where_it_is(page):  # noqa: F811
    page.keyboard.press('Control+Shift+P')
    field = page.locator('#palette-search')
    before = field.bounding_box()["y"]
    assert page.locator('.palette-row small', has_text='Ctrl').count() == 0  # the keys stand at the right only
    field.fill('ывап')
    expect(page.locator('#palette-results')).to_contain_text('Попробуй другое слово')
    assert field.bounding_box()["y"] == before


def test_the_side_panel_has_room_for_its_words_on_a_large_screen(page):  # noqa: F811
    page.locator('[data-action="toggle-details"]').click()
    panel = page.locator('#details')
    assert round(panel.bounding_box()["width"]) == 366
    page.set_viewport_size({"width": 2560, "height": 1200})
    assert round(panel.bounding_box()["width"]) == 480
    expect(panel.locator('.details-tabs [data-tab="subagents"] > span[data-i18n]')).to_be_visible()
    assert panel.locator('.details-tabs').evaluate("node => node.scrollWidth <= node.clientWidth")
    page.locator('#resize-handle').focus()
    page.keyboard.press('Home')
    assert round(panel.bounding_box()["width"]) == 290  # chosen by hand, it stays so
    page.set_viewport_size({"width": 1440, "height": 900})
    assert round(panel.bounding_box()["width"]) == 290


def test_no_subagents_leads_to_their_settings(page):  # noqa: F811
    setting(page, subagents_enabled=False)
    page.locator('[data-action="toggle-details"]').click()
    page.locator('.details-tabs [data-tab="subagents"]').click()
    page.locator('#details-content [data-action="settings"]').click()
    expect(page.locator('#settings-tab-subagents')).to_have_attribute('aria-selected', 'true')


def test_schemes_say_what_they_are_until_it_is_read(page):  # noqa: F811
    page.locator('[data-action="schemes-open"]').click()
    expect(page.locator('#scheme-intro')).to_contain_text('несколько агентов работают по очереди')
    page.locator('[data-action="scheme-intro-close"]').click()
    expect(page.locator('#scheme-intro')).to_have_count(0)
    kept = page.evaluate("window.__fixture.calls.findLast((call) => call.method === 'layout').args")
    assert kept["key"] == "schemes" and kept["value"]["intro_read"] is True
    # The app's own lists, and what is chosen in one reaches the scheme.
    page.locator('.scheme-block:not(.scheme-finish) .scheme-block-head').first.click()
    assert page.locator('#scheme-inspector select:visible').count() == page.locator('#scheme-inspector .inline-select-trigger:visible').count()
    field = page.locator('.inline-select', has=page.locator('[data-scheme-field="block.tools"]'))
    field.locator('.inline-select-trigger').click()
    page.locator('.inline-select-menu [role="option"]').nth(1).click()
    chosen = page.locator('[data-scheme-field="block.tools"]').evaluate("node => [node.selectedIndex, node.selectedOptions[0].textContent]")
    assert chosen[0] == 1
    expect(field.locator('.inline-select-trigger')).to_have_text(chosen[1])
    expect(field.locator('.inline-select-trigger')).to_be_focused()
    page.locator('[data-action="scheme-save"]').first.click()
    page.locator('[data-action="close-modal"]').first.click()
    page.locator('[data-action="schemes-open"]').click()
    expect(page.locator('#scheme-canvas')).to_be_visible()
    expect(page.locator('#scheme-intro')).to_have_count(0)


def test_an_empty_library_begins_with_adding(page):  # noqa: F811
    setting(page, project_library=True)
    page.locator('#library-link').click()
    expect(page.locator('#library-drop')).to_contain_text('Здесь пока пусто')
    expect(page.locator('[data-action="library-files"]')).to_be_focused()
    expect(page.locator('#library-query')).to_be_disabled()
    page.locator('[data-action="library-url"]').click()
    expect(page.locator('#library-url-error')).to_contain_text('Вставь адрес страницы')
    expect(page.locator('#library-url')).to_be_focused()
    page.locator('[data-action="library-folder"]').click()
    expect(page.locator('.library-row')).to_have_count(1)
    expect(page.locator('#library-query')).to_be_enabled()


def test_saving_instructions_the_agent_does_not_read_says_so(page):  # noqa: F811
    setting(page, project_instructions=False)
    page.locator('[data-action="instructions"]').first.evaluate("node => node.click()")
    expect(page.locator('#instructions-text')).to_have_attribute('placeholder', 'Например:\nТесты: pytest -q\nПапку legacy не трогать')
    page.locator('#instructions-text').fill('Тесты: pytest')
    page.locator('[data-action="instructions-save"]').click()
    expect(page.locator('.toast').last).to_contain_text('чтение инструкций выключено')


def test_the_first_run_opens_without_a_frame_around_its_title(page):  # noqa: F811
    page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    page.reload()
    title = page.locator('#setup-title')
    expect(title).to_be_focused()
    page.keyboard.press('Shift')
    assert title.evaluate("node => getComputedStyle(node).outlineStyle") == "none"
