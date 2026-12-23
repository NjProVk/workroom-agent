"""The interface review's round: the "/" list and the model list from the keyboard, the send key and
the key page, windows that keep the keyboard, questions before anything is lost or deleted, and the
smaller fixes found on screen in light and dark, wide and narrow."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload, sidebar_link  # noqa: F401,E402 (fixture)


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    # Loaded: what the test sends next is for the open chat, not for the one before it.
    expect(page.locator('#session-topline')).to_be_visible()


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((c) => c.method === method).map((c) => c.args)", method)


ACTIVE = re.compile(r"\bactive\b")


def test_the_command_list_works_from_the_keyboard(page):  # noqa: F811
    open_chat(page)
    prompt = page.locator('#prompt')
    prompt.fill('/co')
    rows = page.locator('#command-picker [data-action="command-select"]')
    expect(rows.first).to_have_class(ACTIVE)
    assert rows.count() >= 2
    prompt.press('ArrowDown')
    expect(rows.nth(1)).to_have_class(ACTIVE)
    expect(rows.first).not_to_have_class(ACTIVE)
    prompt.press('ArrowUp')
    prompt.press('ArrowUp')  # round to the last one
    expect(rows.last).to_have_class(ACTIVE)
    prompt.press('ArrowDown')
    chosen = rows.first.get_attribute('data-value')
    prompt.press('Tab')
    expect(prompt).to_have_value(chosen)
    expect(prompt).to_be_focused()
    expect(page.locator('#command-picker')).to_be_hidden()
    # Enter puts the chosen command in the field; a command already typed whole goes on Enter.
    prompt.fill('/comp')
    prompt.press('Enter')
    expect(prompt).to_have_value('/compact ')
    prompt.fill('/compact')
    prompt.press('Enter')
    expect(prompt).to_have_value('')
    assert [row["text"] for row in calls(page, "send")] == ['/compact']


def test_the_model_list_shows_every_model_and_esc_gives_the_keys_back(page):  # noqa: F811
    open_chat(page)
    page.locator('#model-button').click()
    models = page.locator('#model-list [data-action="set-model"]')
    expect(models).to_have_count(3)
    expect(page.locator('#model-search')).to_be_focused()
    page.keyboard.type('deep')
    expect(models.filter(has_text='deepseek-coder')).to_have_count(1)
    expect(models.filter(has_text='qwen-coder')).to_have_count(0)
    page.keyboard.press('Escape')
    expect(page.locator('#popover')).to_be_hidden()
    expect(page.locator('#model-button')).to_be_focused()


def test_the_send_key_is_enter_and_the_key_page_reads_like_the_others(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="shortcuts"]').click()
    main = page.locator('.settings-main, .settings-content').first
    expect(main).to_contain_text('Щёлкни по полю')
    expect(main).not_to_contain_text('Ярлык на рабочем столе')
    send = page.locator('[data-shortcut="send"]')
    send.click()
    page.keyboard.press('s')
    expect(page.locator('#shortcut-error-send')).to_contain_text('только Enter')
    expect(send).to_have_value('Enter')
    page.keyboard.press('Control+Enter')
    expect(send).to_have_value('Ctrl+Enter')
    expect(page.locator('#shortcut-error-send')).to_be_hidden()
    # Keys another action has are refused under the field; one key goes back to its own by itself.
    search = page.locator('[data-shortcut="search"]')
    search.click()
    page.keyboard.press('Control+n')
    expect(page.locator('#shortcut-error-search')).to_have_text('Занято: «Новая сессия». Нажми другое сочетание.')
    expect(search).to_have_value('Ctrl+K')
    page.locator('[data-action="shortcut-default"][data-key="send"]').click()
    expect(send).to_have_value('Enter')
    expect(page.locator('[data-action="shortcut-default"][data-key="send"]')).to_be_hidden()
    # Keys as they read, not their codes.
    expect(page.locator('[data-shortcut="settings"]')).to_have_value('Ctrl+,')
    expect(page.locator('[data-shortcut="message-previous"]')).to_have_value('Alt+↑')
    expect(page.locator('[data-shortcut="terminal"]')).to_have_value('Ctrl+`')
    # Each key is a field like the other settings' and the settings search finds it by its name.
    expect(page.locator('.shortcut-field label [data-label]').first).to_be_visible()
    page.locator('#settings-search').fill('Палитра команд')
    expect(page.locator('.settings-hit').filter(has_text='Палитра команд')).to_have_count(1)


def test_the_key_sheet_shows_arrows_not_codes(page):  # noqa: F811
    page.keyboard.press('F1')
    sheet = page.locator('.shortcut-sheet')
    expect(sheet).to_contain_text('Alt+↑')
    expect(sheet).not_to_contain_text('ArrowUp')
    expect(sheet).not_to_contain_text('Comma')
    size = page.locator('.shortcut-sheet kbd').first.evaluate("node => parseFloat(getComputedStyle(node).fontSize)")
    assert size >= 11.5


def test_an_open_window_keeps_the_keyboard(page):  # noqa: F811
    inside = "() => !!document.activeElement && !!document.activeElement.closest('#modal-root')"
    for opener, window in (('[data-action="schemes-open"]', '.schemes-modal'), ('[data-action="notebook"]', '.modal')):
        page.locator(opener).click()
        expect(page.locator(window)).to_be_visible()
        page.wait_for_function(inside)
        for _ in range(25):
            page.keyboard.press('Tab')
            assert page.evaluate(inside), page.evaluate("document.activeElement.outerHTML.slice(0, 200)")
        for _ in range(5):
            page.keyboard.press('Shift+Tab')
            assert page.evaluate(inside)
        page.keyboard.press('Escape')
        expect(page.locator('#modal-root .modal-overlay')).to_have_count(0)


def test_enter_in_the_schemes_task_starts_the_run(page):  # noqa: F811
    page.locator('[data-action="schemes-open"]').click()
    task = page.locator('#scheme-task')
    task.fill('Add a search box')
    task.press('Enter')
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'scheme_run')")
    assert calls(page, "scheme_run")[-1]["task"] == 'Add a search box'


def test_the_chats_menu_closes_once_it_opened_a_chat_beside(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture;
      f.sessions.push({ id: 'docs', title: 'Документация', project: 'F:/work/atlas', status: 'idle', created: new Date().toISOString(),
        updated: new Date().toISOString(), messages: [{ id: 'd1', role: 'user', text: 'Write the docs', attachments: [] }],
        options: {}, stats: {}, subagents: {} });
      f.send('session_summary', f.sessions.at(-1)); }""")
    open_chat(page)
    page.locator('.session-row[data-id="docs"]').click(button="right")
    page.locator('#popover [data-action="split-open"]').click()
    expect(page.locator('#split-pane')).to_be_visible()
    expect(page.locator('#popover')).to_be_hidden()


def test_a_note_is_deleted_only_after_a_yes(page):  # noqa: F811
    page.locator('[data-action="notebook"]').click()
    note = page.locator('.note-row')
    expect(note).to_have_count(1)
    # A bin, not a cross that looks like the window's close button.
    expect(note.locator('[data-action="note-delete"] svg path')).to_have_attribute('d', re.compile(r'^M4 7h16'))
    note.locator('[data-action="note-delete"]').click()
    question = page.locator('.settings-confirm')
    expect(question).to_contain_text('Предпочтения')
    question.locator('[data-confirm="no"]').click()
    expect(note).to_have_count(1)
    note.locator('[data-action="note-delete"]').click()
    page.keyboard.press('Escape')  # Esc answers the question, the notebook stays open
    expect(question).to_have_count(0)
    expect(page.locator('.notebook-modal')).to_be_visible()
    note.locator('[data-action="note-delete"]').click()
    question.locator('[data-confirm="yes"]').click()
    expect(note).to_have_count(0)


def test_cancel_in_the_trash_question_keeps_the_trash_open(page):  # noqa: F811
    page.evaluate("""() => { window.__fixture.trash = {days: 30,
      chats: [{id: "gone", title: "Старая задача", project: "F:/work/atlas", deleted: new Date().toISOString(),
               updated: new Date().toISOString(), messages: 4}], backups: []}; }""")
    page.locator('#trash-button').click()
    trash = page.locator('.trash-modal')
    trash.locator('[data-action="trash-purge"]').click()
    question = page.locator('.settings-confirm')
    expect(question).to_be_visible()
    question.locator('[data-confirm="no"]').click()
    expect(trash).to_be_visible()
    expect(trash).to_contain_text('Старая задача')
    assert calls(page, "trash_purge") == []
    trash.locator('[data-action="trash-purge"]').click()
    question.locator('[data-confirm="yes"]').click()
    expect(trash).to_be_visible()
    assert calls(page, "trash_purge") == [{"id": "gone"}]


def test_typed_text_is_not_thrown_away_by_esc(page):  # noqa: F811
    # The project's instructions: Esc with text typed asks; Cancel goes back to the text.
    page.locator('[data-action="instructions"]').click()
    page.locator('#instructions-text').fill('# Правила проекта')
    page.keyboard.press('Escape')
    question = page.locator('.settings-confirm')
    expect(question).to_contain_text('не сохранён')
    question.locator('[data-confirm="no"]').click()
    expect(page.locator('#instructions-text')).to_have_value('# Правила проекта')
    page.keyboard.press('Escape')
    question.locator('[data-confirm="yes"]').click()
    expect(page.locator('#modal-root .modal')).to_have_count(0)
    # Untouched, it closes at once.
    page.locator('[data-action="instructions"]').click()
    page.keyboard.press('Escape')
    expect(page.locator('#modal-root .modal')).to_have_count(0)


def test_a_message_is_edited_in_its_own_font_and_esc_asks(page):  # noqa: F811
    open_chat(page)
    message = page.locator('.message.user').first
    message.hover()
    message.locator('[data-action="message-edit"]').click()
    field = page.locator('#message-edit-text')
    expect(field).to_be_visible()
    # One "Edit message" (the title), not a second one over the field; prose, not code's font.
    expect(page.locator('.modal .setting-field')).to_have_count(0)
    assert "Consolas" not in field.evaluate("node => getComputedStyle(node).fontFamily")
    field.fill('Добавь поиск по всем файлам проекта')
    page.keyboard.press('Escape')
    page.locator('.settings-confirm [data-confirm="no"]').click()
    expect(field).to_have_value('Добавь поиск по всем файлам проекта')


def test_picking_a_scheme_asks_only_when_something_was_changed(page):  # noqa: F811
    native = []
    page.on("dialog", lambda dialog: (native.append(dialog.message), dialog.dismiss()))
    page.locator('[data-action="schemes-open"]').click()
    page.locator('[data-action="scheme-save"]').click()  # the template, saved
    expect(page.locator('[data-action="scheme-save"]')).not_to_contain_text('•')
    page.locator('[data-action="scheme-new"][data-kind="empty"]').click()
    page.locator('#scheme-pick').select_option(index=1)
    expect(page.locator('.schemes-modal .settings-confirm')).to_have_count(0)
    # Changed, it asks in the window itself, never with the browser's own box.
    page.locator('[data-action="scheme-add-block"]').click()
    page.locator('[data-action="scheme-new"][data-kind="empty"]').click()
    question = page.locator('.schemes-modal .settings-confirm')
    expect(question).to_be_visible()
    question.locator('[data-confirm="no"]').click()
    assert native == []


def test_esc_in_the_first_start_keeps_what_was_chosen():
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
            page.reload()
            page.wait_for_function("window.agentSimReady === true")
            wizard = page.locator(".setup-modal")
            wizard.locator('[data-action="setup-language"][data-code="ru"]').click()
            wizard.locator('[data-action="setup-theme"][data-theme="dark"]').click()
            # A click beside it does not close it.
            page.mouse.click(5, 5)
            expect(wizard).to_be_visible()
            page.keyboard.press("Escape")
            expect(wizard).to_have_count(0)
            finished = [call["args"] for call in page.evaluate("window.__fixture.calls") if call["method"] == "setup_finish"]
            assert finished and finished[-1]["language"] == "ru" and finished[-1]["theme"] == "dark" and "url" not in finished[-1]
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_settings_say_which_pages_act_at_once_and_their_search_fits(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    footer = page.locator('.settings-modal .settings-footer > span')
    expect(footer).to_have_text('')  # nothing on General waits for a message
    page.locator('[data-action="settings-tab"][data-tab="mcp"]').click()
    expect(footer).to_contain_text('сохраняется сразу. Поля и переключатели')
    page.locator('[data-action="settings-tab"][data-tab="locks"]').click()
    expect(footer).to_have_text('Здесь всё сохраняется сразу. Форму, которую ты начал, заберёт и кнопка «Сохранить».')
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    expect(footer).to_contain_text('следующего сообщения')
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    expect(footer).to_have_text('')  # its switches wait for Save like any other
    page.locator('[data-action="settings-tab"][data-tab="general"]').click()
    # The search field's hint is read whole, not cut in the middle of a word.
    fits = page.evaluate("""() => { const input = document.querySelector('#settings-search');
      const style = getComputedStyle(input), ruler = document.createElement('canvas').getContext('2d');
      ruler.font = `${style.fontSize} ${style.fontFamily}`;
      return ruler.measureText(input.placeholder).width <= input.clientWidth; }""")
    assert fits
    # Two pages, two pictures: the keys are not drawn as the gear of General, nor tools as the console.
    icons = page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('#settings-nav-tabs [data-tab]')]
      .map((node) => [node.dataset.tab, node.querySelector('svg')?.innerHTML || '']))""")
    assert icons["shortcuts"] != icons["general"] and icons["builtins"] != icons["console"]


def test_what_a_search_found_is_marked_in_the_apps_colour(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('#settings-search').fill('тема')
    mark = page.locator('.settings-hit mark').first
    expect(mark).to_be_visible()
    colour = mark.evaluate("node => getComputedStyle(node).backgroundColor")
    assert colour not in ("rgb(255, 255, 0)", "yellow"), colour


def test_the_sidebar_tells_work_from_news_and_keeps_its_rows_tidy(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture;
      f.sessions.push({ id: 'busy', title: 'Сборка', project: 'F:/work/a-very-long-folder-name-that-would-wrap-onto-three-lines',
        status: 'running', created: new Date().toISOString(), updated: new Date().toISOString(), messages: [], options: {}, stats: {}, subagents: {} },
        { id: 'news', title: 'Ответ готов', project: 'F:/work/atlas', status: 'idle', unread: true,
        created: new Date().toISOString(), updated: new Date().toISOString(), messages: [], options: {}, stats: {}, subagents: {} });
      f.send('session_summary', f.sessions.at(-2)); f.send('session_summary', f.sessions.at(-1)); }""")
    running = page.locator('.session-row[data-id="busy"] .row-running')
    unread = page.locator('.session-row[data-id="news"] .row-unread')
    expect(running).to_be_visible()
    expect(unread).to_be_visible()
    assert running.evaluate("node => getComputedStyle(node).animationName") == "spin"
    assert unread.evaluate("node => getComputedStyle(node).animationName") == "none"
    folder = page.locator('.session-row[data-id="busy"] small')
    assert folder.evaluate("node => getComputedStyle(node).whiteSpace") == "nowrap"
    assert folder.bounding_box()["height"] < 20


def test_the_bar_of_chosen_chats_stays_inside_the_sidebar():
    import json
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            spaces = [{"id": "w1", "name": "Клиент", "folders": ["F:/work/atlas", "F:/work/atlas-api"]}]
            page.evaluate("(s) => sessionStorage.setItem('fixtureSettings', s)", json.dumps({"workspaces": spaces}))
            page.reload()
            page.wait_for_function("window.agentSimReady === true")
            for width, height in ((1440, 940), (1000, 620)):
                page.set_viewport_size({"width": width, "height": height})
                page.locator('.session-row').first.click(modifiers=["Control"])
                bar = page.locator('#bulk-bar')
                expect(bar).to_be_visible()
                edge = bar.bounding_box()
                for button in bar.locator('button').all():
                    box = button.bounding_box()
                    assert box["x"] >= edge["x"] - 0.5 and box["x"] + box["width"] <= edge["x"] + edge["width"] + 0.5, (width, box, edge)
                page.keyboard.press("Escape")
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_the_right_panel_fits_beside_a_second_chat_and_its_tabs_stay_on_one_row(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture;
      f.sessions.push({ id: 'docs', title: 'Документация', project: 'F:/work/atlas', status: 'idle', created: new Date().toISOString(),
        updated: new Date().toISOString(), messages: [{ id: 'd1', role: 'user', text: 'Write the docs', attachments: [] }],
        options: {}, stats: {}, subagents: {} });
      f.send('session_summary', f.sessions.at(-1)); }""")
    page.set_viewport_size({"width": 1000, "height": 620})
    open_chat(page)
    page.locator('.session-row[data-id="docs"]').click(button="right")
    page.locator('#popover [data-action="split-open"]').click()
    expect(page.locator('#split-pane')).to_be_visible()
    # The second chat's field is drawn like the main one, not as the browser's bare box.
    radius = page.locator('#split-prompt').evaluate("node => parseFloat(getComputedStyle(node).borderTopLeftRadius)")
    assert radius >= 8
    page.locator('[data-action="toggle-details"]').first.click()
    details = page.locator('#details')
    expect(details).to_be_visible()
    box = details.bounding_box()
    assert box["x"] + box["width"] <= 1000.5, box
    tabs = details.locator('.details-tabs button:visible')
    tops = {round(tab.bounding_box()["y"]) for tab in tabs.all()}
    assert len(tops) == 1, tops
    # The tabs drawn as icons say their names in a tip; the pin and refresh sit together at the right.
    assert details.locator('.details-tabs [data-tab="browser"]').get_attribute('title') == 'Браузер'
    pin, refresh = details.locator('#pin-panel').bounding_box(), details.locator('[data-action="refresh-details"]').bounding_box()
    assert 0 <= refresh["x"] - (pin["x"] + pin["width"]) < 16
    # The branch is at the foot from the start.
    expect(details.locator('#git-branch')).not_to_have_text('—')


def test_ctrl_k_with_nothing_found_shows_no_empty_headings(page):  # noqa: F811
    page.keyboard.press('Control+k')
    page.locator('#session-search').fill('zzzzqqqq')
    results = page.locator('#search-results')
    expect(results.locator('.sidebar-empty')).to_have_count(1)
    expect(results.locator('.search-section')).to_have_count(0)


ANSWER = """Готово:

- [ ] задача не сделана
- [x] задача сделана

| Файл | Строк добавлено | Строк удалено |
|---|---|---|
| src/search/index.py | 120 | 4 |

```
python -m pytest tests/test_search_index_and_every_other_module_of_the_project.py -k "long_name and another_long_name" -q
```
"""


def test_answers_show_task_boxes_whole_words_in_tables_and_code_beside_its_buttons(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""(text) => { const s = window.__fixture.session;
      s.messages.push({ id: 'md-1', role: 'assistant', complete: true, blocks: [{ type: 'content', text }] });
      window.__fixture.emit(); }""", ANSWER)
    answer = page.locator('.message.assistant').last
    expect(answer.locator('.task-box')).to_have_count(2)
    expect(answer.locator('.task-box.done')).to_have_text('☑')
    # A table's heading keeps its words whole.
    whole = answer.locator('th').nth(1).evaluate("""(cell) => { const style = getComputedStyle(cell), ruler = document.createElement('canvas').getContext('2d');
      ruler.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      const longest = Math.max(...cell.textContent.split(' ').map((word) => ruler.measureText(word).width));
      return cell.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight) + 0.5 >= longest; }""")
    assert whole
    # The copy button sits beside the code's scrolling area, not over its line.
    code, button = answer.locator('.code-copy-wrap pre'), answer.locator('.code-copy-wrap .code-copy')
    answer.locator('.code-copy-wrap').hover()
    expect(button).to_be_visible()
    assert button.bounding_box()["x"] >= code.bounding_box()["x"] + code.bounding_box()["width"] - 0.5


def test_counts_dates_and_sizes_read_as_russian(page):  # noqa: F811
    page.evaluate("""() => { window.__fixture.trash = {days: 30,
      chats: [{id: "four", title: "Четыре", project: "F:/work/atlas", deleted: new Date().toISOString(), updated: new Date().toISOString(), messages: 4},
              {id: "one", title: "Одно", project: "F:/work/atlas", deleted: new Date().toISOString(), updated: new Date().toISOString(), messages: 1}],
      backups: [{name: "sessions-2026-11-21.sqlite3", date: "2026-11-21", size: 2097152}]}; }""")
    page.locator('#trash-button').click()
    trash = page.locator('.trash-modal')
    expect(trash.locator('.trash-row').nth(0)).to_contain_text('удалена сегодня · 4 сообщения')
    expect(trash.locator('.trash-row').nth(1)).to_contain_text('1 сообщение')
    expect(trash.locator('.backup-row')).to_contain_text('2 МБ')
    page.keyboard.press('Escape')
    # A file dropped in: its size in the interface's units.
    page.evaluate("""() => { const transfer = new DataTransfer();
      transfer.items.add(new File([new Uint8Array(2048)], 'data.bin', { type: 'application/octet-stream' }));
      window.dispatchEvent(new DragEvent('drop', { dataTransfer: transfer, bubbles: true, cancelable: true })); }""")
    expect(page.locator('.dropped-chip')).to_contain_text('2 КБ')
    # The labels that were left in English.
    expect(page.locator('#code-tab')).to_contain_text('Код')
    expect(page.locator('.profile strong')).to_have_text('Локальная среда')
    assert page.locator('#chat-outline').get_attribute('aria-label') == 'Оглавление чата'


def test_a_schemes_runs_say_their_steps_and_cut_their_task_with_an_ellipsis(page):  # noqa: F811
    page.locator('[data-action="schemes-open"]').click()
    page.locator('[data-action="scheme-save"]').click()
    expect(page.locator('[data-action="scheme-save"]')).not_to_contain_text('•')
    page.evaluate("""() => { const view = window.__fixture.schemes, scheme = view.schemes[0], block = scheme.blocks[0];
      view.runs.push({ id: "r-long", scheme_id: scheme.id, name: scheme.name, status: "done", chat: "fixture-session",
        task: "Перенести весь модуль авторизации на новую библиотеку и сохранить совместимость со старыми клиентами",
        current_block: block.name, started: 1, finished: 2, result: "", reason: "Готово", steps: [{ block: block.id, name: block.name,
        chat: "fixture-session", status: "done", confident: true, route: "", summary: "" }] });
      window.__fixture.send("schemes", JSON.parse(JSON.stringify(view))); }""")
    run = page.locator('#scheme-runs .scheme-run').first
    expect(run).to_contain_text('1 шаг')
    expect(run).not_to_contain_text('1 шагов')
    task = run.locator('span').first
    expect(task).to_contain_text('…')
    assert task.get_attribute('title').startswith('Перенести весь модуль')


def test_the_tool_windows_show_what_they_are_about_whole(page):  # noqa: F811
    from test_interface_additions import setting
    setting(page, task_queue=True, task_board=True, project_library=True)
    command = "git push --force-with-lease origin feature/very-long-branch-name-for-the-payment-review"
    page.evaluate("""(command) => { window.__fixture.board = { queue_on: true, queue: [], working: [], done: [],
      waiting: [{ id: 'q1', title: 'Ревью платежей', project: 'shop-api', branch: '',
        question: { id: 'qq', kind: 'approval', title: 'Выполнить команду?', detail: command } }] }; }""", command)
    page.locator('#tasks-link').click()
    shown = page.locator('.board-card .board-command')
    expect(shown).to_have_text(command)
    assert shown.evaluate("node => node.scrollWidth <= node.clientWidth + 1")  # wrapped, not cut at the edge
    page.keyboard.press('Escape')
    # The library: a document that failed says why in full; the head counts the ready ones of all.
    page.locator('#library-link').click()
    window = page.locator('.library-modal')
    window.locator('[data-action="library-files"]').click()
    window.locator('[data-action="library-folder"]').click()
    page.evaluate("""() => { const box = window.__fixture.library; Object.assign(box.docs[0], { status: 'failed', error: 'scan', progress: 0 });
      window.__fixture.send('library', { enabled: true, folder: window.__fixture.session.project, docs: box.docs, mode: 'words',
        stats: { docs: 1, pages: 12, chunks: 30 }, vectors: null, error: '' }); }""")
    failed = window.locator('.library-row.failed small')
    expect(failed).to_have_attribute('title', re.compile('скан'))
    assert failed.evaluate("node => getComputedStyle(node).whiteSpace") == "normal"
    expect(window.locator('#library-head small')).to_contain_text('из 2')


def test_errors_read_as_errors_and_a_tray_heading_is_not_a_button(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="webhooks"]').click()
    page.evaluate("""() => { const node = document.createElement('div'); node.className = 'connection-result error';
      node.id = 'probe-error'; node.textContent = 'Port 80 refused'; document.querySelector('#settings-main').append(node); }""")
    colour = page.locator('#probe-error').evaluate("node => getComputedStyle(node).color")
    muted = page.evaluate("getComputedStyle(document.querySelector('.settings-description')).color")
    assert colour != muted
    page.locator('[data-action="settings-tab"][data-tab="tray"]').click()
    heading = page.locator('.settings-subheading').filter(has_text='Свои пункты меню')
    expect(heading.locator('svg')).to_have_count(1)
    plus = page.locator('[data-action="tray-add"] svg').inner_html()  # the "+" of the button below it
    assert heading.locator('svg').inner_html() != plus


def test_the_schemes_window_maximizes_to_the_whole_window_and_its_panel_starts_at_the_top(page):  # noqa: F811
    page.set_viewport_size({"width": 1000, "height": 620})
    sidebar_link(page, "schemes-open").click()  # a window this short folds it into the Menu button
    modal = page.locator('.schemes-modal')
    before = modal.bounding_box()
    page.locator('[data-action="scheme-maximize"]').click()
    after = modal.bounding_box()
    assert after["width"] >= 999 and after["height"] >= 619 and after["width"] > before["width"], (before, after)
    # The run's field and the window's buttons stay together when the header wraps.
    group = page.locator('.scheme-head-actions')
    tops = {round(page.locator(f'.scheme-head-actions {selector}').bounding_box()["y"] // 10)
            for selector in ('#scheme-task', '[data-action="scheme-run"]', '[data-action="scheme-save"]', '[data-action="close-modal"]')}
    assert len(tops) == 1 and group.count() == 1
    # Another block chosen: its form from the top.
    inspector = page.locator('#scheme-inspector')
    inspector.evaluate("node => { node.scrollTop = node.scrollHeight; }")
    page.locator('#scheme-canvas .scheme-block:not(.scheme-finish)').nth(1).locator('.scheme-block-head').click()
    assert inspector.evaluate("node => node.scrollTop") == 0


def test_a_long_note_shows_its_first_lines_and_opens_whole(page):  # noqa: F811
    page.locator('[data-action="notebook"]').click()
    page.locator('[data-action="note-new"]').click()
    page.locator('#note-title').fill('Длинная')
    page.locator('#note-body').fill('\n'.join(f'строка {number}' for number in range(30)))
    page.locator('[data-action="note-save"]').click()
    row = page.locator('.note-row').filter(has_text='Длинная')
    height = row.locator('p').bounding_box()["height"]
    assert height < 120, height
    row.locator('[data-action="note-more"]').click()
    assert row.locator('p').bounding_box()["height"] > height * 2


def test_a_dropdown_reads_in_the_size_of_the_fields_beside_it(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="schedules"]').click()
    page.locator('[data-action="settings-tab"][data-tab="general"]').click()
    trigger = page.locator('#settings-main .inline-select-trigger').first
    expect(trigger).to_be_visible()
    field = page.locator('#settings-main .setting-field input:not([type=checkbox]):not([type=range])').first
    size = lambda node: node.evaluate("node => parseFloat(getComputedStyle(node).fontSize)")  # noqa: E731
    assert abs(size(trigger) - size(field)) < 0.5
    assert trigger.get_attribute('aria-label')


MCP_ARGS = {"title": "Парсер падает на пустом файле", "body": "Шаг 1: создать пустой файл.\nШаг 2: запустить парсер.\n" + "Подробности. " * 60,
            "labels": ["bug", "parser", "regression"], "assignee": "elena", "priority": 1}


def test_an_mcp_approval_shows_what_is_approved_whole(page):  # noqa: F811
    # As the worker sends it (tests/test_turn_support.py): the call's arguments are the card's last rows.
    from sim_gui.engine.turn_support import question_view
    call = {"server": "tracker", "tool": "create_ticket", "args": MCP_ARGS}
    message = ("MCP: подтверждение\nИнструмент: create_ticket · вызов #call_05\n\nMCP: tracker / create_ticket\n" + str(MCP_ARGS)[:300] +
               "\n\ny — выполнить один раз · n — отказать\na / allowed — разрешить этот инструмент до конца сессии\nr — отказать и написать причину для агента")
    open_chat(page)
    page.evaluate("""(q) => { const s = window.__fixture.session; s.status = 'waiting'; s.question = q; window.__fixture.emit(); }""",
                  {"id": "q-mcp", "kind": "tool_confirm", "message": message, "view": question_view(message, None, call), "mcp": call})
    card = page.locator('#question')
    names = card.locator('.question-facts .question-arg dt')
    expect(names).to_have_text(list(MCP_ARGS))
    values = card.locator('.question-facts .question-arg dd')
    assert values.nth(1).evaluate("node => node.textContent") == MCP_ARGS["body"]  # every line of it, to the end
    assert values.nth(1).evaluate("node => getComputedStyle(node).whiteSpace") == "pre-wrap"
    expect(values.nth(3)).to_have_text('elena')
    expect(values.nth(4)).to_have_text('1')
    assert "{'title'" not in card.inner_text()
    # Nothing runs past the card's edge, and the buttons stay in sight.
    assert card.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
    expect(card.locator('[data-action="answer"][data-value="y"]')).to_be_in_viewport()


def test_a_typed_questions_second_button_says_what_it_does(page):  # noqa: F811
    open_chat(page)
    ask = "(q) => { const s = window.__fixture.session; s.status = 'waiting'; s.question = q; window.__fixture.emit(); }"
    page.evaluate(ask, {"id": "q-ask", "kind": "text", "message": "Удалить old_config.ini?", "options": ["Удалить", "Оставить"]})
    card = page.locator('#question')
    skip = card.locator('[data-action="answer"][data-value=""]')
    expect(skip).to_have_text('Не отвечать')
    assert 'продолжит сам' in skip.get_attribute('title')
    expect(card).not_to_contain_text('Отмена')
    skip.click()
    answer = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'answer').at(-1).args")
    assert answer["question_id"] == "q-ask" and answer["value"] == ""
    # A guard's card: no answer does what the settings say for nobody answering in time.
    page.evaluate(ask, {"id": "q-guard", "kind": "text", "message": "Ход идёт 30 минут.", "options": ["Продолжить", "Остановить"],
                        "source": "turn_limit", "timeout": 120})
    expect(page.locator('#question[data-id="q-guard"]')).to_be_visible()
    assert 'без ответа вовремя' in card.locator('[data-action="answer"][data-value=""]').get_attribute('title')
    # The reason of a refusal is the app's own question: named so, with buttons that say what they do.
    page.evaluate(ask, {"id": "q-reason", "kind": "text", "message": "Причина отказа для агента (Enter — без пояснения)", "purpose": "deny_reason"})
    expect(page.locator('#question[data-id="q-reason"]')).to_be_visible()
    expect(card.locator('.question-header')).to_contain_text('Отклонить с пояснением')
    expect(card.locator('.question-body')).to_have_text('Напиши агенту, почему нет и что сделать вместо этого.')
    expect(card.locator('[data-action="answer"][data-value="text"]')).to_have_text('Отклонить')
    expect(card.locator('[data-action="answer"][data-value=""]')).to_have_text('Без пояснения')
    card.locator('#question-answer').fill('используй тестовую базу')
    card.locator('#question-answer').press('Enter')
    answer = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'answer').at(-1).args")
    assert answer["question_id"] == "q-reason" and answer["value"] == "используй тестовую базу"


def test_a_board_card_that_shows_only_part_is_opened_not_approved(page):  # noqa: F811
    from test_interface_additions import setting
    setting(page, task_queue=True, task_board=True)
    page.evaluate("""() => { const id = window.__fixture.session.id; window.__fixture.board = { queue_on: true, queue: [], working: [], done: [],
      waiting: [{ id: 'q1', title: 'Короткая', project: 'shop-api', branch: '',
          question: { id: 'qa', kind: 'approval', title: 'Выполнить команду?', detail: 'git push', partial: false } },
        { id: id, title: 'Тикет', project: 'shop-api', branch: '',
          question: { id: 'qb', kind: 'approval', title: 'MCP: подтверждение', detail: 'tracker / create_ticket · Парсер падает', partial: true } }] }; }""")
    page.locator('#tasks-link').click()
    cards = page.locator('.board-card.ask')
    expect(cards).to_have_count(2)
    expect(cards.nth(0).locator('[data-action="board-answer"][data-value="y"]')).to_have_text('Разрешить')
    # Part of the call is out of sight: no approving from here; the chat shows it all, refusing stays.
    expect(cards.nth(1).locator('[data-action="board-answer"][data-value="y"]')).to_have_count(0)
    expect(cards.nth(1).locator('[data-action="board-answer"][data-value="n"]')).to_have_text('Отклонить')
    cards.nth(1).locator('button[data-action="tasks-open"]').click()
    expect(page.locator('.tasks-modal, .modal-overlay')).to_have_count(0)
    expect(page.locator('#session-topline')).to_be_visible()


@pytest.mark.parametrize("size", [{"width": 1300, "height": 900}, {"width": 900, "height": 560}])
def test_a_long_list_of_models_keeps_the_menu_inside_the_window(page, size):  # noqa: F811
    # OpenRouter lists hundreds of models; they come in after the menu has opened.
    page.set_viewport_size(size)
    page.evaluate("() => { window.__fixtureModels = Array.from({length: 300}, (_, i) => 'vendor/model-' + i); }")
    page.locator('[data-action="model-menu"]').click()
    expect(page.locator('#model-list .menu-item')).to_have_count(70)
    menu = page.locator('#popover').bounding_box()
    button = page.locator('[data-action="model-menu"]').bounding_box()
    assert menu["y"] >= 0 and menu["y"] + menu["height"] <= size["height"]
    assert menu["y"] + menu["height"] <= button["y"]  # above its button, which stays in view
    for action in ("refresh-models", "provider-settings"):
        box = page.locator(f'#popover [data-action="{action}"]').bounding_box()
        assert box["y"] >= menu["y"] and box["y"] + box["height"] <= menu["y"] + menu["height"] + 1
    # Typed down to a few, the menu still sits on its button instead of hanging where it was.
    page.locator('#model-search').fill("vendor/model-299")
    expect(page.locator('#model-list .menu-item')).to_have_count(1)
    menu = page.locator('#popover').bounding_box()
    assert button["y"] - (menu["y"] + menu["height"]) < 20

