"""Taking back a waiting message, draft marks, a turn's files and their revert, search filters, deny
always, the tray and icons pages, commands from the tray, retry and fallback settings."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    # Loaded: what the test sends next is for the open chat, not for the one before it.
    expect(page.locator('#session-topline')).to_be_visible()


def test_a_message_waiting_for_the_agent_is_taken_back_into_the_field(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      s.messages.push({ id: 'wait-1', role: 'steering', text: 'use port 8080', attachments: [], pending: true });
      window.__fixture.emit(); }""")
    waiting = page.locator('.message.steering')
    expect(waiting).to_contain_text('ждёт конца шага агента')
    waiting.hover()
    waiting.locator('[data-action="steering-take"]').click()
    expect(page.locator('#prompt')).to_have_value('use port 8080')
    expect(page.locator('.message.steering')).to_have_count(0)
    # Delivered already: it stays, and the user is told.
    page.evaluate("""() => { const s = window.__fixture.session;
      s.messages.push({ id: 'wait-2', role: 'steering', text: 'too late', attachments: [] }); window.__fixture.emit(); }""")
    expect(page.locator('.message.steering [data-action="steering-take"]')).to_have_count(0)


def test_a_chat_with_a_draft_has_a_pencil_in_the_list(page):  # noqa: F811
    open_chat(page)
    page.locator('#prompt').fill('начатое сообщение')
    page.wait_for_timeout(800)  # the draft is saved a moment after typing stops
    row = page.locator('.session-row[data-id="fixture-session"]')
    expect(row.locator('.row-draft')).to_have_count(0)  # not for the chat being written in
    page.evaluate("window.__fixture.send('page_command', { action: 'new_chat' })")
    pencil = row.locator('.row-draft')
    expect(pencil).to_have_count(1)
    expect(pencil).to_have_attribute('title', 'Черновик')
    setting(page, show_draft_marks=False)
    expect(row.locator('.row-draft')).to_have_count(0)


def test_a_turns_files_are_shown_and_put_back(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session;
      s.messages[1].turn_files = [{ path: 'F:/work/atlas/src/search.py', backup: 'b', after_hash: 'h' },
                                  { path: 'F:/work/atlas/src/new.py', backup: '', after_hash: 'h2' },
                                  { path: 'F:/work/atlas/big', backup: '', after_hash: null, moved: 'F:/work/atlas/.agent_sim/trash/1/big' }];
      s.messages[1].turn_beyond = [{ path: 'F:/work/atlas/cloned', why: 'made' }];
      s.messages = [...s.messages]; window.__fixture.emit(); }""")
    answer = page.locator('.message.assistant').first
    answer.hover()
    answer.locator('[data-action="turn-files"]').click()
    dialog = page.locator('.turn-files-modal')
    expect(dialog).to_contain_text('командами в консоли')  # they go back too (command_snapshots)
    expect(dialog.locator('.notice-block')).to_have_text('Команда создала папку со своим git: cloned. При откате она останется.')
    expect(dialog.locator('.change-file')).to_have_text(['src/search.py', 'src/new.py', 'big'])
    dialog.locator('.change-file').first.click()
    expect(dialog.locator('#turn-diff .diff-add')).to_have_text('+new line')
    # A folder too large to copy: where it lies meanwhile, and that it comes back with the turn.
    page.evaluate("""() => { window.__fixtureReply = (method) => method === 'turn_diff' ? { result: { content: '', moved: 'F:/work/atlas/.agent_sim/trash/1/big', kept: true } } : null; }""")
    dialog.locator('.change-file').nth(2).click()
    expect(dialog.locator('#turn-diff')).to_contain_text('Пока лежит здесь: F:/work/atlas/.agent_sim/trash/1/big. Откат хода вернёт')
    assert dialog.locator('.change-file').evaluate_all("(rows) => rows.map((row) => row.querySelector('svg').innerHTML).length === 3 && new Set(rows.map((row) => row.querySelector('svg').innerHTML)).size === 3")
    page.evaluate("() => { window.__fixtureReply = null; }")
    revert = dialog.locator('[data-action="turn-revert"]')
    revert.dblclick()  # one press: the words that ask are there to be read
    expect(revert).to_have_text('Точно откатить? Нажми ещё раз')
    page.wait_for_timeout(300)
    expect(page.locator('.turn-files-modal')).to_be_visible()
    revert.click()
    expect(page.locator('.turn-files-modal')).to_have_count(0)
    call = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'turn_revert').at(-1).args")
    assert call == {"id": "fixture-session", "message_id": "fixture-assistant"}
    expect(page.locator('.toast').last).to_contain_text('Откат выполнен, файлов: 3')
    # Reverted: no more button for it.
    answer.hover()
    expect(answer.locator('[data-action="turn-files"]')).to_have_count(0)


def test_search_keeps_only_what_the_filters_ask_for(page):  # noqa: F811
    page.keyboard.press('Control+k')
    page.locator('[data-action="search-filter"][data-filter="errors"]').click()
    expect(page.locator('[data-filter="errors"]')).to_have_class(re.compile(r"\bon\b"))
    page.locator('#search-period').select_option('week')
    last = "window.__fixture.calls.filter((c) => c.method === 'search').at(-1)?.args"
    for _ in range(40):  # the page asks again a moment after a filter changes
        call = page.evaluate(last)
        if call and call["filters"].get("errors") and call["filters"].get("since"):
            break
        page.wait_for_timeout(100)
    assert call["query"] == "" and call["filters"]["errors"] is True and call["filters"]["bookmarks"] is False
    assert call["filters"]["since"].endswith("Z") and call["filters"]["folder"] == ""


def test_an_approval_can_be_denied_for_good(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'waiting';
      s.question = { id: 'q-deny', kind: 'tool_confirm', message: 'Run git push --force?',
        view: { title: 'Выполнить команду', rows: [['Команда', 'git push --force']], notes: [], options: {} },
        call: { name: 'run_command', args: { cmd_command: 'git push --force origin main' } } };
      window.__fixture.emit(); }""")
    page.locator('#question [data-action="deny-always-menu"]').click()
    choices = page.locator('#popover [data-action="deny-always"]')
    expect(choices).to_have_count(2)
    expect(choices.first).to_contain_text('run_command(git push*)')
    choices.first.click()
    call = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'deny_always').at(-1).args")
    assert call == {"id": "fixture-session", "question_id": "q-deny", "rule": "run_command(git push*)"}
    expect(page.locator('.toast').last).to_contain_text('Добавлено правило запрета')
    # The engine says plainly what the line runs, each command of it apart; in the chat's console too.
    for tool, key in (("run_command", "cmd_command"), ("terminal_run", "command")):
        page.evaluate("""([tool, key]) => { const s = window.__fixture.session;
          s.question = { ...s.question, id: 'q-' + tool, call: { name: tool, args: { [key]: 'npm test && git  push' }, deny: ['npm test', 'git push'] } };
          window.__fixture.emit(); }""", [tool, key])
        page.locator('#question [data-action="deny-always-menu"]').click()
        assert choices.evaluate_all("(rows) => rows.map((row) => row.dataset.rule)") == ["run_command(npm test*)", "run_command(git push*)", tool]
        page.keyboard.press('Escape')


def test_the_tray_page_keeps_its_own_items(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="tray"]').click()
    expect(page.locator('#settings-main')).to_contain_text('Не закрывать приложение вместе с окном')
    page.locator('[data-action="tray-add"]').click()
    item = page.locator('.tray-item')
    item.locator('[data-tray="label"]').fill('Документация')
    item.locator('[data-tray="action"]').select_option('url')
    item.locator('[data-tray="value"]').fill('https://example.com/docs')
    page.locator('#save-settings').click()
    saved = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1).args")
    row = saved["tray_items"][0]
    assert row["label"] == "Документация" and row["action"] == "url" and row["value"] == "https://example.com/docs"


def test_own_icons_replace_the_standard_ones_everywhere(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="icons"]').click()
    cell = page.locator('.icon-cell', has=page.locator('code', has_text=re.compile(r"^settings$")))
    cell.locator('[data-action="icon-upload"]').click()
    expect(cell.locator('svg.custom-icon')).to_have_count(1)
    page.locator('[data-action="logo-upload"]').click()
    expect(page.locator('.logo-preview svg.custom-icon')).to_have_count(1)
    page.locator('#save-settings').click()
    saved = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1).args")
    assert saved["custom_icons"]["settings"].startswith("<svg") and saved["app_logo"].startswith("<svg")
    # Every settings icon on the page, the sidebar's included, is the user's now; the logo stands in for the spark.
    expect(page.locator('.sidebar-link[data-action="settings"] svg.custom-icon')).to_have_count(1)
    expect(page.locator('.welcome-logo svg.custom-icon, [data-icon="spark"] svg.custom-icon').first).to_be_visible()


def test_the_tray_opens_settings_and_new_chats_in_the_page(page):  # noqa: F811
    page.evaluate("window.__fixture.send('page_command', { action: 'settings', tab: 'icons' })")
    expect(page.locator('.settings-modal')).to_be_visible()
    expect(page.locator('[data-action="settings-tab"][data-tab="icons"]')).to_have_class(re.compile("active"))
    page.keyboard.press('Escape')
    # A command given while the window was closed arrives when it opens.
    preload(page)
    page.evaluate("sessionStorage.setItem('fixtureCommands', JSON.stringify([{ action: 'prompt', text: 'Проверь сборку' }]))")
    page.reload()
    page.wait_for_function("window.agentSimReady === true")
    expect(page.locator('#prompt')).to_have_value('Проверь сборку')


def test_retry_and_fallback_are_set_on_the_connection_page(page):  # noqa: F811
    setting(page, external_agents=[{"id": "big-api", "name": "Big API", "model": "big", "host": "https://x"}])
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    expect(page.locator('#settings-main')).to_contain_text('Повторять ход при обрыве связи')
    expect(page.locator('#setting-auto_retry_attempts')).to_have_value('3')
    page.locator('#setting-fallback_model').select_option('big-api')
    page.locator('#save-settings').click()
    saved = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1).args")
    assert saved["fallback_model"] == "big-api" and saved["auto_retry_enabled"] is True


def test_a_page_of_settings_that_is_not_there_opens_the_first_one(page):  # noqa: F811
    """A window with a bare word for a name and nothing under it helps nobody."""
    page.evaluate("window.__fixture.send('page_command', { action: 'settings', tab: 'gone' })")
    expect(page.locator("#settings-tab-general")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#settings-main .settings-description").first).to_be_visible()
