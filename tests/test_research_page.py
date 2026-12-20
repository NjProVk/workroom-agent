"""The page: the Research tab of the settings (profiles and search services), the profile list of the
Mode menu, and the notebook dialog with its two notebooks."""
import json
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def open_research(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="research"]').click()
    expect(page.locator('[data-research-page]')).to_be_visible()


def save(page):  # noqa: F811
    page.locator('[data-action="save-settings"]').click()
    return wait_call(page, "save_settings", lambda args: "research_profiles" in args)


def test_research_has_a_tab_with_profiles(page):  # noqa: F811
    open_research(page)
    chips = page.locator('[data-action="research-profile"]')
    expect(chips).to_have_count(6)
    expect(page.locator('[data-action="research-profile"].active')).to_have_attribute('data-id', 'general')
    # The switch of the mode itself lives here now, not on the Agent tab.
    expect(page.locator('[data-research-page] .switch').first).not_to_be_checked()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    expect(page.locator('#settings-main [data-setting="deep_research"], #settings-main #setting-deep_research')).to_have_count(0)
    page.locator('[data-action="settings-tab"][data-tab="research"]').click()
    # A built-in profile: the app's own purpose shows as a hint, its services are ticked.
    page.locator('[data-action="research-profile"][data-id="science"]').click()
    card = page.locator('[data-rp-card="science"]')
    expect(card.locator('[data-rp="goal"]')).to_have_value('')
    assert len(card.locator('[data-rp="goal"]').get_attribute('placeholder')) > 20
    expect(card.locator('[data-rp-service="arxiv"]')).to_be_checked()
    expect(card.locator('[data-rp-service="github"]')).not_to_be_checked()
    expect(card.locator('[data-rp="name"]')).to_have_count(0)
    expect(card.locator('[data-action="research-profile-remove"]')).to_have_count(0)  # nothing to put back yet
    # Chosen and left as it came, it is not stored as an edit.
    saved = save(page)
    assert saved["research_profile"] == "science" and saved["research_profiles"] == []
    # Edited, it is stored whole under its own id, and can be put back.
    open_research(page)
    card.locator('[data-rp="depth"]').select_option('quick')
    card.locator('[data-rp-service="github"]').check()
    card.locator('[data-rp="blocked"]').fill('pinterest.com, quora.com\npinterest.com')
    saved = save(page)
    edit, = saved["research_profiles"]
    assert edit["id"] == "science" and edit["depth"] == "quick" and edit["blocked"] == ["pinterest.com", "quora.com"]
    assert edit["services"][-1] == "github" and "arxiv" in edit["services"]
    setting(page, research_profile="science", research_profiles=saved["research_profiles"])
    open_research(page)
    page.locator('[data-rp-card="science"] [data-action="research-profile-remove"]').click()
    expect(page.locator('[data-rp-card="science"] [data-rp="depth"]')).to_have_value('deep')
    assert save(page)["research_profiles"] == []


def test_a_profile_of_ones_own_is_added_and_removed(page):  # noqa: F811
    open_research(page)
    page.locator('[data-action="research-profile"][data-id="tech"]').click()
    page.locator('[data-action="research-profile-add"]').click()
    expect(page.locator('[data-action="research-profile"]')).to_have_count(7)
    card = page.locator('[data-rp-card]')
    assert card.get_attribute('data-rp-card').startswith('p-')
    # It starts as a copy of the profile that was open.
    expect(card.locator('[data-rp-service="github"]')).to_be_checked()
    card.locator('[data-rp="name"]').fill('Цены')
    card.locator('[data-rp="goal"]').fill('Найти цены в рублях.')
    # A form of one's own for the answer shows a field for it.
    expect(card.locator('[data-rp="template"]')).to_have_count(0)
    card.locator('[data-rp="format"]').select_option('custom')
    card = page.locator('[data-rp-card]')
    expect(card.locator('[data-rp="name"]')).to_have_value('Цены')  # what was typed is kept across the redraw
    card.locator('[data-rp="template"]').fill('## Цены\n## Вывод')
    card.locator('[data-rp="local_first"]').check()
    saved = save(page)
    own, = saved["research_profiles"]
    assert saved["research_profile"] == own["id"] and own["name"] == "Цены" and own["goal"] == "Найти цены в рублях."
    assert own["format"] == "custom" and own["template"] == "## Цены\n## Вывод" and own["local_first"] is True
    setting(page, research_profile=own["id"], research_profiles=[own])
    open_research(page)
    expect(page.locator('[data-action="research-profile"].active')).to_have_text('Цены')
    page.locator('[data-rp-card] [data-action="research-profile-remove"]').click()
    expect(page.locator('[data-action="research-profile"]')).to_have_count(6)
    saved = save(page)
    assert saved["research_profiles"] == [] and saved["research_profile"] == "general"


def test_a_search_service_of_ones_own_is_added_and_tried(page):  # noqa: F811
    open_research(page)
    page.locator('#research-test-query').fill('тихий поиск')
    # A built-in service is tried as it is.
    page.locator('[data-action="research-service-test"][data-builtin="duckduckgo"]').click()
    row = page.locator('.research-builtin-row').first
    expect(row.locator('.ext-result.ok')).to_contain_text('2')
    expect(row.locator('.research-found li').first).to_contain_text('https://example.org/first')
    assert wait_call(page, "research_test") == {"service": {"builtin": "duckduckgo"}, "query": "тихий поиск"}
    # A ready form: the address has the marks the app fills in.
    page.locator('[data-action="research-service-add"][data-preset="searxng"]').click()
    card = page.locator('[data-rs-card]')
    expect(card).to_have_count(1)
    expect(card.locator('[data-rs="name"]')).to_have_value('SearXNG')
    assert "{query}" in card.locator('[data-rs="url"]').input_value()
    expect(page.locator('#research-test-query')).to_have_value('тихий поиск')
    card.locator('[data-rs="url"]').fill('http://search.lan/search?q={query}&format=json')
    card.locator('[data-rs="api_key"]').fill('typed-key')
    card.locator('[data-action="research-service-test"]').click()
    expect(card.locator('.ext-result.ok')).to_be_visible()
    tried = wait_call(page, "research_test", lambda args: "url" in args["service"])
    assert tried["service"]["url"] == "http://search.lan/search?q={query}&format=json" and tried["service"]["api_key"] == "typed-key"
    # What was typed is still there after the try; a service that fails says why.
    card = page.locator('[data-rs-card]')
    expect(card.locator('[data-rs="api_key"]')).to_have_value('typed-key')
    card.locator('[data-rs="url"]').fill('http://down.lan/search?q={query}')
    card.locator('[data-action="research-service-test"]').click()
    expect(card.locator('.ext-result.error')).to_contain_text('HTTP 500')
    # A second one of the same form gets a name of its own; removed, it is gone.
    page.locator('[data-action="research-service-add"][data-preset="searxng"]').click()
    expect(page.locator('[data-rs-card]')).to_have_count(2)
    expect(page.locator('[data-rs-card]').nth(1).locator('[data-rs="name"]')).to_have_value('SearXNG 2')
    page.locator('[data-action="research-service-remove"][data-index="1"]').click()
    expect(page.locator('[data-rs-card]')).to_have_count(1)
    page.locator('[data-rs-card] [data-rs="role"]').select_option('special')
    saved = save(page)
    service, = saved["research_services"]
    assert service["name"] == "SearXNG" and service["url"] == "http://down.lan/search?q={query}" and service["role"] == "special"
    assert service["api_key"] == "typed-key" and service["enabled"] is True and service["id"].startswith("s-")
    assert page.evaluate("window.uiErrors") == []


def test_the_mode_menu_picks_the_research_profile(page):  # noqa: F811
    setting(page, mode="agent", deep_research=False)
    page.locator('#mode-button').click()
    # Research off: no profile to pick.
    expect(page.locator('#popover [data-action="research-profile-menu"]')).to_have_count(0)
    page.locator('#popover [data-action="toggle-research"]').click()
    row = page.locator('#popover [data-action="research-profile-menu"]')
    expect(row).to_be_visible()
    row.click()
    picks = page.locator('#popover [data-action="research-profile-pick"]')
    expect(picks).to_have_count(6)
    expect(page.locator('#popover [data-action="research-profile-pick"].selected')).to_have_attribute('data-id', 'general')
    page.locator('#popover [data-action="research-profile-pick"][data-id="tech"]').click()
    # Back in the Mode menu, the row names the profile now in use.
    row = page.locator('#popover [data-action="research-profile-menu"]')
    expect(row).to_be_visible()
    name = page.evaluate("window.__fixtureTranslations.ru.researchProfile_tech")
    expect(row).to_contain_text(name)
    # It is this chat's (test_chat_mode_page.py): Settings keep the one a new chat starts with.
    assert not page.evaluate("window.__fixture.calls.some((c) => c.method === 'save_settings' && 'research_profile' in c.args)")
    row.click()
    page.locator('#popover [data-action="research-manage"]').click()
    expect(page.locator('[data-research-page]')).to_be_visible()
    expect(page.locator('[data-action="research-profile"].active')).to_have_attribute('data-id', 'general')


def test_the_notebook_dialog_shows_both_notebooks(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#session-topline')).to_be_visible()
    page.locator('[data-action="notebook"]').click()
    scopes = page.locator('#note-scopes [data-action="note-scope"]')
    expect(scopes).to_have_count(2)
    expect(page.locator('#note-scopes .active')).to_have_attribute('data-scope', 'global')
    expect(page.locator('.note-row')).to_contain_text('Отвечать кратко')
    before = page.locator('#note-help').inner_text()
    page.locator('[data-action="note-scope"][data-scope="project"]').click()
    expect(page.locator('#note-scopes .active')).to_have_attribute('data-scope', 'project')
    expect(page.locator('.note-row')).to_have_count(1)
    expect(page.locator('.note-row')).to_contain_text('Тесты запускаются из .venv')
    assert page.locator('#note-help').inner_text() != before
    assert wait_call(page, "notes", lambda args: args.get("scope") == "project") == {"query": "", "scope": "project", "id": "fixture-session"}
    # A note added here goes to the project's notebook, not to the shared one.
    page.locator('[data-action="note-new"]').click()
    page.locator('#note-title').fill('Ветки')
    page.locator('#note-body').fill('Релизы идут из main')
    page.locator('[data-action="note-save"]').click()
    expect(page.locator('.note-row')).to_have_count(2)
    # (the list is read again right after, so the save is not the page's latest call)
    saved = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'notes' && c.args.action === 'save').at(-1).args")
    assert saved["scope"] == "project" and saved["id"] == "fixture-session" and saved["title"] == "Ветки"
    page.locator('[data-action="note-scope"][data-scope="global"]').click()
    expect(page.locator('.note-row')).to_have_count(1)
    expect(page.locator('.note-row')).not_to_contain_text('Ветки')
    assert re.search(r"\S", page.locator('#note-help').inner_text()) and page.locator('#note-help').inner_text() == before
    assert page.evaluate("window.uiErrors") == []


def show_brief(page, identifier, **changes):  # noqa: F811
    brief = {"question": "Сравнение двух HTTP-клиентов", "subquestions": ["Скорость", "Возможности"],
             "queries": ["httpx vs aiohttp"], "assumptions": "Речь о последних версиях",
             "profile": {"id": "science", "name": "", "builtin": True}, "depth": "normal",
             "services": ["DuckDuckGo", "arXiv"], "sites": ["docs.python.org"], **changes}
    page.evaluate("""([id, brief]) => { const s = window.__fixture.session; s.status = 'waiting';
      s.question = { id, kind: 'text', message: 'the same brief in words', options: ['Начать'], brief }; window.__fixture.emit(); }""",
                  [identifier, brief])
    return page.locator('#question')


def test_the_research_brief_is_a_card_with_a_start_a_depth_and_changes(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    card = show_brief(page, 'q-brief')
    expect(card.locator('.question-header')).to_contain_text('Бриф исследования')
    expect(card.locator('.question-header .question-agent')).to_have_text('Научный')
    expect(card.locator('.brief-question')).to_have_text('Сравнение двух HTTP-клиентов')
    expect(card.locator('.brief-part ol li')).to_have_text(['Скорость', 'Возможности'])
    expect(card.locator('.brief-queries code')).to_have_text(['httpx vs aiohttp'])
    expect(card.locator('.brief-part h4')).to_have_text(['Что выясню', 'Первые запросы', 'Из чего исхожу', 'Где ищу', 'Глубина'])
    expect(card.locator('.brief-part').nth(3)).to_contain_text('DuckDuckGo, arXiv · сначала на: docs.python.org')
    # A card of its own: neither the plain question's field nor the offered answers as buttons.
    expect(card.locator('#question-answer, .question-option')).to_have_count(0)
    expect(card.locator('.brief-depths .active')).to_have_attribute('data-depth', 'normal')
    card.locator('[data-action="research-brief-answer"]').click()
    call = wait_call(page, "answer")
    assert call["id"] == "fixture-session" and call["question_id"] == "q-brief"
    assert json.loads(call["value"]) == {"brief": "start", "depth": "normal", "text": ""}
    # Another depth and a change, sent with Enter; a profile of the user's own shows its name.
    card = show_brief(page, 'q-brief-2', profile={"id": "p-mine", "name": "Цены", "builtin": False}, queries=[], assumptions="", sites=[])
    expect(card.locator('.question-header .question-agent')).to_have_text('Цены')
    expect(card.locator('.brief-part h4')).to_have_text(['Что выясню', 'Где ищу', 'Глубина'])
    before = card.locator('.brief-depth-help').inner_text()
    card.locator('[data-action="research-brief-depth"][data-depth="deep"]').click()
    expect(card.locator('.brief-depths .active')).to_have_attribute('data-depth', 'deep')
    assert card.locator('.brief-depth-help').inner_text() != before
    card.locator('#research-brief-change').fill('только версия 2')
    page.keyboard.press('Enter')
    call = wait_call(page, "answer", lambda args: args["question_id"] == "q-brief-2")
    assert json.loads(call["value"]) == {"brief": "edit", "depth": "deep", "text": "только версия 2"}
    assert page.evaluate("window.uiErrors") == []


def test_a_profile_can_go_without_the_brief(page):  # noqa: F811
    open_research(page)
    card = page.locator('[data-rp-card="general"]')
    expect(card.locator('[data-rp="brief"]')).to_be_checked()
    assert save(page)["research_profiles"] == []  # left as it came, the profile is not stored as an edit
    open_research(page)
    card.locator('[data-rp="brief"]').uncheck()
    edit, = save(page)["research_profiles"]
    assert edit["id"] == "general" and edit["brief"] is False
    assert page.evaluate("window.uiErrors") == []



SOURCES = {
    "pages": [{"url": "https://docs.example.org/guide", "title": "Руководство по таймаутам", "site": "docs.example.org", "read": True,
               "cited": True, "notes": 2, "checked": 1, "failed": 1, "at": 5, "date": "2026-03-04"},
              {"url": "https://blog.example.com/post", "title": "", "site": "blog.example.com", "read": False, "cited": False,
               "notes": 1, "checked": 0, "failed": 0, "at": 0, "date": ""}],
    "notes": [{"n": 1, "fact": "Таймаут по умолчанию — пять секунд.", "url": "https://docs.example.org/guide",
               "quote": "after 5 seconds", "checked": True, "title": "Руководство по таймаутам"},
              {"n": 2, "fact": "Повторы удваивают ожидание.", "url": "https://docs.example.org/guide", "quote": "tripled",
               "checked": False, "title": "Руководство по таймаутам"}],
    "queries": [{"query": "таймауты клиента", "service": "DuckDuckGo", "found": 8}],
    "markdown": "# Источники\n\n1. [Руководство](https://docs.example.org/guide)\n",
}


def research_count(page, **counts):  # noqa: F811
    page.evaluate("""([counts, sources]) => { const s = window.__fixture.session; window.__fixture.sources = sources;
      s.research = counts; window.__fixture.emit(); }""", [counts, SOURCES])


def test_the_sources_tab_shows_what_the_research_read(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    tab = page.locator('.details-tabs [data-tab="sources"]')
    expect(tab).to_be_hidden()  # a chat that did not research has no such tab
    research_count(page, pages=2, notes=2, queries=1, version=1)
    page.locator('[data-action="toggle-details"]').click()
    expect(tab).to_be_visible()
    expect(tab.locator('#sources-count')).to_have_text('2')
    tab.click()
    panel = page.locator('#details-content .sources-panel')
    expect(page.locator('#details-caption')).to_have_text('Источники')
    expect(page.locator('#pin-panel')).to_be_hidden()  # one chat's own list is not a panel to keep beside every chat
    rows = panel.locator('.source-row')
    expect(rows).to_have_count(2)
    expect(rows.nth(0).locator('.source-title')).to_have_text('Руководство по таймаутам')
    expect(rows.nth(0).locator('.source-site')).to_have_text('docs.example.org · 2026-03-04')
    expect(rows.nth(0).locator('.source-mark')).to_have_text(['прочитано', 'в ответе', 'Заметки: 2', '✓ 1', '✗ 1'])
    # A page that only a note names is told apart, and has the site for its name.
    expect(rows.nth(1)).to_have_class('source-row unread')
    expect(rows.nth(1).locator('.source-title')).to_have_text('blog.example.com')
    expect(rows.nth(1).locator('.source-mark').first).to_have_text('не прочитано')
    notes = panel.locator('.source-group').nth(0)
    expect(notes.locator('summary')).to_contain_text('Заметки')
    expect(notes.locator('.source-note')).to_have_count(2)
    expect(notes.locator('.source-note').nth(1).locator('.source-mark')).to_have_text('цитаты нет на странице')
    panel.locator('.source-group').nth(1).locator('summary').click()
    expect(panel.locator('.source-group').nth(1).locator('code')).to_have_text('таймауты клиента')
    # A click on a source opens its page in the browser; the list is copied or saved as Markdown.
    rows.nth(0).locator('.source-title').click()
    assert wait_call(page, "open_url") == {"url": "https://docs.example.org/guide"}
    panel.locator('[data-action="research-sources-copy"]').click()
    assert wait_call(page, "copy")["text"].startswith('# Источники')
    panel.locator('[data-action="research-sources-export"]').click()
    assert wait_call(page, "research_export") == {"id": "fixture-session"}
    expect(page.locator('.toast', has_text='Источники сохранены')).to_be_visible()
    # The research goes on: the list is read again, and what was opened stays open.
    asked = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'research_sources').length")
    research_count(page, pages=3, notes=2, queries=1, version=2)
    expect(tab.locator('#sources-count')).to_have_text('3')
    page.wait_for_function("(asked) => window.__fixture.calls.filter((c) => c.method === 'research_sources').length > asked", arg=asked)
    assert panel.locator('.source-group').nth(1).evaluate("node => node.open") is True
    assert page.evaluate("window.uiErrors") == []


def test_the_numbers_of_a_research_answer_open_the_pages_of_its_sources_list(page):  # noqa: F811
    text = ("Сканеры секретов ищут ключи в коде [1]. Песочницы закрывают сеть [2, 3].\n\n"
            "В коде это `rows[1]`, а источника [7] нет.\n\n"
            "Источники:\n\n"
            "[1] Gitleaks — https://github.com/gitleaks/gitleaks\n\n"
            "2. [Claude Code sandboxing](https://code.claude.com/docs/en/sandboxing)\n"
            "3. GitHub Copilot sandboxes: <https://docs.github.com/copilot/sandboxes>\n")
    page.evaluate("""(text) => { const session = window.__fixture.session;
      session.messages = [{ id: 'u1', role: 'user', text: 'Что с безопасностью агентов?', attachments: [], images: [] },
        { id: 'a1', role: 'assistant', complete: true, blocks: [{ type: 'content', text }] }];
      session.status = 'idle'; window.__fixture.emit(); }""", text)
    page.locator('[data-action="session"]').click()
    answer = page.locator('[data-message="a1"]')
    marks = answer.locator('.markdown a.source-ref')
    # Each number the list names becomes a link to its page, the list's own [1] too; code and a
    # number the list does not name stay as written.
    expect(marks).to_have_text(['1', '2', '3', '1'])
    assert [marks.nth(n).get_attribute('href') for n in range(3)] == [
        'https://github.com/gitleaks/gitleaks', 'https://code.claude.com/docs/en/sandboxing', 'https://docs.github.com/copilot/sandboxes']
    assert [marks.nth(n).get_attribute('title') for n in range(3)] == [
        'Gitleaks — github.com', 'Claude Code sandboxing — code.claude.com', 'GitHub Copilot sandboxes — docs.github.com']
    expect(answer.locator('.markdown code')).to_have_text('rows[1]')
    expect(answer.locator('.markdown')).to_contain_text('источника [7] нет')
    # A mark opens its page in the browser.
    marks.nth(1).click()
    assert wait_call(page, "open_url") == {"url": "https://code.claude.com/docs/en/sandboxing"}
    # Drawn again (a setting), the marks are there once, not twice.
    setting(page, show_message_time=False)
    expect(marks).to_have_count(4)
    assert page.evaluate("window.uiErrors") == []


def test_a_picture_from_a_tool_opens_in_the_viewer(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session;
      s.messages.at(-1).blocks.push({ type: 'tool', name: 'take_screenshot', args: {}, state: 'done', result: 'saved',
        media: [{ id: 'shot-1', bytes: 2048 }] }); window.__fixture.emit(); }""")
    page.locator('.tool-sequence > summary').last.click()
    block = page.locator('.tool-block').last  # its body, the picture with it, is drawn when it is opened
    if not block.evaluate("node => node.open"):
        block.locator('summary').first.click()
    figure = block.locator('.tool-image')
    expect(figure.locator('img')).to_have_attribute('src', re.compile('^data:image/gif'))
    figure.hover()
    expect(figure.locator('.chat-media-zoom')).to_have_css('opacity', '1')
    figure.locator('.chat-media-zoom').click()
    expect(page.locator('.media-viewer .media-viewer-stage img')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('.media-viewer')).to_have_count(0)
    figure.focus()
    page.keyboard.press('Enter')
    expect(page.locator('.media-viewer')).to_be_visible()
    page.keyboard.press('Escape')
    assert page.evaluate("window.uiErrors") == []
