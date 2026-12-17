"""The page: Settings -> Experimental (things being tried out, each off as it comes), the notices of
words in another script under an answer, and their count in the statistics by model."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def open_experimental(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    expect(page.locator('[data-experiment="script_guard"]')).to_be_visible()


def test_the_experimental_tab_holds_what_is_tried_out(page):  # noqa: F811
    open_experimental(page)
    expect(page.locator('#settings-main h3')).to_have_text('Экспериментальное')
    # Off as it comes: a switch that is not on, and none of its settings to look at.
    switch = page.locator('#toggle-script_guard')
    expect(switch).not_to_be_checked()
    expect(page.locator('.experiment-body')).to_have_count(0)
    expect(page.locator('#setting-script_guard, [data-script-own]')).to_have_count(0)
    switch.check()
    expect(page.locator('.experiment.on .experiment-body')).to_be_visible()
    expect(page.locator('#setting-script_guard')).to_have_value('fix')
    expect(page.locator('#setting-script_guard option')).to_have_count(2)  # what it does; whether it works is the switch
    expect(page.locator('#setting-script_guard_way')).to_have_value('auto')
    expect(page.locator('[data-script-own]')).to_have_count(11)
    expect(page.locator('[data-script-own]:checked')).to_have_count(0)
    # Each script is shown in itself, whatever the interface's language is.
    expect(page.locator('.research-check', has=page.locator('[data-script-own="han"]'))).to_contain_text('中文')
    page.locator('[data-script-own="kana"]').check()
    page.locator('[data-script-own="cyrillic"]').check()
    page.locator('#setting-script_guard_words').fill('重要\nДао')
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: "script_guard" in args)
    assert saved["script_guard"] == "fix" and saved["script_guard_way"] == "auto"
    assert saved["script_guard_scripts"] == ["cyrillic", "kana"] and saved["script_guard_words"] == "重要\nДао"
    # What was saved is what the tab shows the next time.
    setting(page, script_guard="mark", script_guard_scripts=["han"], script_guard_way="message")
    open_experimental(page)
    expect(page.locator('#toggle-script_guard')).to_be_checked()
    expect(page.locator('#setting-script_guard')).to_have_value('mark')
    expect(page.locator('[data-script-own]:checked')).to_have_count(1)
    expect(page.locator('[data-script-own="han"]')).to_be_checked()
    # Switched off, it keeps what was chosen for the next time it is on, and saves as off.
    page.locator('#toggle-script_guard').uncheck()
    expect(page.locator('.experiment-body')).to_have_count(0)
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: args.get("script_guard") == "off")
    assert saved["script_guard_scripts"] == ["han"] and saved["script_guard_way"] == "message"
    open_experimental(page)
    page.locator('#toggle-script_guard').check()
    expect(page.locator('#setting-script_guard')).to_have_value('mark')
    # The settings search finds it by its words.
    page.locator('#settings-search').fill('письменност')
    expect(page.locator('.settings-hit[data-tab="experimental"]').first).to_be_visible()
    assert page.evaluate("window.uiErrors") == []


def test_the_summary_through_the_cache_is_a_switch_off_as_it_comes(page):  # noqa: F811
    open_experimental(page)
    section = page.locator('[data-experiment="compact_through_cache"]')
    switch = page.locator('#toggle-compact_through_cache')
    expect(section).to_contain_text('Сводка при сжатии — через кэш чата')
    expect(section).to_contain_text('сводка пишется обычным способом')
    expect(switch).not_to_be_checked()
    switch.check()
    # A switch and nothing else: no settings of its own, and the other experiment stays as it was.
    expect(section).to_have_class(re.compile(r"\bon\b"))
    expect(section.locator('.experiment-body')).to_have_count(0)
    expect(page.locator('#toggle-script_guard')).not_to_be_checked()
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: args.get("compact_through_cache") is True)
    assert saved["script_guard"] == "off"
    setting(page, compact_through_cache=True)
    open_experimental(page)
    expect(page.locator('#toggle-compact_through_cache')).to_be_checked()
    assert page.evaluate("window.uiErrors") == []



def test_reading_sites_through_chrome_is_a_section_off_as_it_comes(page):  # noqa: F811
    """The network server's rendering: a switch and nothing to set up (leanpage comes with the app);
    the user's own server and its key wait under "Advanced", a key that never comes back to the page."""
    open_experimental(page)
    section = page.locator('[data-experiment="web_render"]')
    expect(section).to_contain_text('Чтение сайтов через скрытый Chrome')
    expect(section).to_contain_text('проходит ту же проверку адресов')
    switch = page.locator('#toggle-web_render')
    expect(switch).not_to_be_checked()
    expect(page.locator('#setting-web_render_url, #setting-web_render_key')).to_have_count(0)
    switch.check()
    expect(section.locator('.experiment-body')).to_be_visible()
    # Switched on, it works as it is: the own server's fields stay folded away.
    more = section.locator('[data-render-more]')
    expect(more.locator('summary')).to_have_text('Дополнительно: свой сервер отрисовки')
    expect(more).not_to_have_attribute('open', '')
    expect(page.locator('#setting-web_render_url')).not_to_be_visible()
    more.locator('summary').click()
    expect(page.locator('#setting-web_render_url')).to_have_value('')
    expect(more).to_contain_text('Пусто — работает встроенный Chrome')
    expect(page.locator('#setting-web_render_key')).to_have_attribute('type', 'password')
    expect(page.locator('#toggle-clear_web_render_key')).to_have_count(0)  # nothing saved to forget
    page.locator('#setting-web_render_url').fill('http://192.168.1.20:3002')
    page.locator('#setting-web_render_key').fill('fc-key')
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: args.get("web_render") is True)
    assert saved["web_render_url"] == "http://192.168.1.20:3002" and saved["web_render_key"] == "fc-key"
    assert saved["script_guard"] == "off" and saved["compact_through_cache"] is False
    # A server is set: "Advanced" opens by itself and shows it.
    open_experimental(page)
    expect(page.locator('#toggle-web_render')).to_be_checked()
    expect(page.locator('[data-render-more]')).to_have_attribute('open', '')
    expect(page.locator('#setting-web_render_url')).to_have_value('http://192.168.1.20:3002')
    expect(page.locator('#setting-web_render_key')).to_have_value('')
    expect(page.locator('#setting-web_render_key')).to_have_attribute('placeholder', '•••••• сохранён')
    page.locator('#toggle-clear_web_render_key').check()
    page.locator('[data-action="save-settings"]').click()
    saved = wait_call(page, "save_settings", lambda args: args.get("clear_web_render_key") is True)
    assert saved["web_render"] is True
    assert page.evaluate("window.uiErrors") == []


def test_what_was_taken_out_is_told_under_the_answer(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session;
      s.messages.at(-1).blocks.push({ type: 'notice', key: 'scriptFixed', text: '重要', detail: '重要' },
        { type: 'notice', key: 'scriptNames', text: 'соnfig', detail: 'соnfig' });
      window.__fixture.emit(); }""")
    notices = page.locator('.notice-block')
    expect(notices.filter(has_text='Из ответа убраны слова на чужой письменности — 重要')).to_have_count(1)
    expect(notices.filter(has_text='Похожие буквы другого алфавита в имени файла или команде — соnfig')).to_have_count(1)
    assert page.evaluate("window.uiErrors") == []


def nav_width(page):  # noqa: F811
    return page.locator('#settings-nav').bounding_box()["width"]


def nav_overflow(page):  # noqa: F811
    """How far the list of pages runs out sideways, and the pages whose names do."""
    return page.evaluate("""() => { const nav = document.querySelector('#settings-nav');
      return [nav.scrollWidth - nav.clientWidth, [...nav.querySelectorAll('button')].filter((b) => b.scrollWidth > b.clientWidth + 1).map((b) => b.dataset.tab)]; }""")


def test_the_list_of_settings_pages_is_dragged_wider(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    divider = page.locator('#settings-splitter')
    expect(divider).to_have_attribute('title', 'Потяни, чтобы изменить ширину списка страниц; двойной щелчок возвращает как было')
    assert abs(nav_width(page) - 190) < 2
    box = divider.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 120)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 120, box["y"] + 130, steps=6)
    page.mouse.up()
    assert abs(nav_width(page) - 310) < 3
    saved = wait_call(page, "layout", lambda args: args["key"] == "settings" and args["value"].get("nav"))
    assert abs(saved["value"]["nav"] - 310) < 3 and saved["value"]["width"] > 0  # the window's own size stays with it
    # The arrow keys move it too; a double-click gives back the width that follows the text.
    divider.focus()
    page.keyboard.press('ArrowLeft')
    assert abs(nav_width(page) - 294) < 3
    divider.dblclick()
    assert abs(nav_width(page) - 190) < 2
    assert wait_call(page, "layout", lambda args: args["value"].get("nav") == 0)["key"] == "settings"
    # Larger text makes the list wider by itself, and no page's name runs out of it.
    page.evaluate("document.documentElement.style.setProperty('--text-scale', '1.6')")
    assert abs(nav_width(page) - 304) < 2 and nav_overflow(page) == [0, []]
    # Dragged as narrow as it goes, a long name breaks; nothing scrolls sideways.
    box = divider.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 120)
    page.mouse.down()
    page.mouse.move(box["x"] - 400, box["y"] + 130, steps=6)
    page.mouse.up()
    assert abs(nav_width(page) - 150) < 2 and nav_overflow(page)[0] == 0
    # Nor in a wider font, such as another system's own: a group's title breaks as a page's name does.
    page.add_style_tag(content="#settings-nav, #settings-nav * { font-family: Verdana, 'DejaVu Sans', sans-serif !important; }")
    assert nav_overflow(page)[0] == 0
    # The width that was kept comes back with the window.
    page.locator('.settings-footer [data-action="settings-discard"]').click()
    page.evaluate("document.documentElement.style.removeProperty('--text-scale')")
    page.locator('[data-action="settings"]').click()
    assert abs(nav_width(page) - 150) < 2
    assert page.evaluate("window.uiErrors") == []


def test_cache_marks_stand_with_openrouters_settings_and_are_on_as_they_come(page):  # noqa: F811
    open_experimental(page)
    expect(page.locator('[data-experiment="prompt_cache_marks"]')).to_have_count(0)
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    page.locator('[data-setting="api_provider"]').select_option("openrouter")
    switch = page.locator('#settings-main [data-setting="prompt_cache_marks"]')
    expect(page.locator('#settings-main')).to_contain_text('Метки кэша для Claude и Qwen (OpenRouter)')
    expect(switch).to_be_checked()
    switch.uncheck()
    page.locator('[data-action="save-settings"]').click()
    wait_call(page, "save_settings", lambda args: args.get("prompt_cache_marks") is False)
    assert page.evaluate("window.uiErrors") == []
