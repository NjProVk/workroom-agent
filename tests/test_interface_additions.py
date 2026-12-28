"""Settings search and defaults, Windows notifications, message times, a new chat from a message,
several chats at once, Up in the message field, answers offered by the agent and dropped files."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def setting(page, **values):
    """The app tells the page about saved settings with a "settings" event."""
    page.evaluate("values => { Object.assign(window.__fixture.settings, values); window.__fixture.send('settings', window.__fixture.settings); }",
                  values)


def test_settings_find_a_setting_mark_changes_and_put_defaults_back(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    search = page.locator('#settings-search')
    search.fill('telegram')
    hits = page.locator('.settings-hit')
    expect(hits.first).to_be_visible()
    expect(page.locator('#settings-main')).to_contain_text('ID чата в Telegram')
    page.locator('.settings-hit', has_text='Разрешать действия из Telegram').click()
    expect(search).to_have_value('')
    expect(page.locator('[data-action="settings-tab"][data-tab="notifications"]')).to_have_class('active')
    expect(page.locator('.setting-flash')).to_contain_text('Разрешать действия из Telegram')
    # A setting that differs from its default says so and can be put back.
    page.locator('[data-action="settings-tab"][data-tab="accessibility"]').click()
    mark = page.locator('.size-field', has=page.locator('#setting-font_size')).locator('.setting-changed')
    expect(mark).to_be_hidden()
    page.locator('#setting-font_size').fill('18')
    expect(mark).to_be_visible()
    expect(mark).to_contain_text('изменено')
    mark.locator('[data-action="setting-reset"]').click()
    expect(page.locator('#setting-font_size')).to_have_value('15')
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    toggle = page.locator('.setting-toggle', has=page.locator('[data-setting="show_message_time"]'))
    expect(toggle.locator('.setting-changed')).to_be_hidden()
    toggle.locator('input').uncheck()
    expect(toggle.locator('.setting-changed')).to_be_visible()
    # Typing in the search keeps the page being edited: back on it, the change is still there.
    search.fill('шрифт')
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    expect(page.locator('[data-setting="show_message_time"]')).not_to_be_checked()
    page.keyboard.press('Control+f')
    expect(search).to_be_focused()
    search.fill('ничего такого нет')
    expect(page.locator('#settings-main')).to_contain_text('Ничего не нашлось')


def test_a_windows_notification_shows_when_the_window_is_away(page):  # noqa: F811
    page.evaluate("""() => {
      window.shown = [];
      window.Notification = class { constructor(title, options) { window.shown.push({ title, ...options }); this.onclick = null; }
        close() {} static requestPermission() { return Promise.resolve('granted'); } };
      window.Notification.permission = 'granted';
      Object.defineProperty(document, 'hasFocus', { value: () => false, configurable: true });
    }""")
    page.evaluate("window.__fixture.send('attention', {kind:'finished', id:'fixture-session', title:'Сборка', detail:'Все тесты прошли', elapsed: 75})")
    shown = page.evaluate("window.shown")
    assert shown[0]["title"] == "Готово: Сборка" and "Все тесты прошли" in shown[0]["body"] and "1 мин" in shown[0]["body"]
    assert shown[0]["silent"] is True and shown[0]["requireInteraction"] is False
    setting(page, desktop_notification_sound=True)
    page.evaluate("window.__fixture.send('attention', {kind:'approval', id:'fixture-session', title:'Сборка', detail:'Run a command'})")
    shown = page.evaluate("window.shown")
    assert shown[1]["title"] == "Нужно разрешение: Сборка" and shown[1]["requireInteraction"] is True
    assert shown[1]["silent"] is True  # the sound is the app's own (test_signals_page.py)
    # Switched off, or with the window in front: nothing.
    setting(page, desktop_notify_finished=False)
    page.evaluate("window.__fixture.send('attention', {kind:'finished', id:'fixture-session', title:'x'})")
    setting(page, desktop_notify_finished=True)
    page.evaluate("Object.defineProperty(document, 'hasFocus', { value: () => true, configurable: true })")
    page.evaluate("window.__fixture.send('attention', {kind:'finished', id:'fixture-session', title:'x'})")
    assert len(page.evaluate("window.shown")) == 2
    # The test button shows one even with the window in front.
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="notifications"]').click()
    page.locator('[data-action="desktop-notify-test"]').click()
    expect(page.locator('#desktop-notify-result')).to_contain_text('Уведомление показано')
    assert page.evaluate("window.shown.at(-1).title") == "Workroom Agent: проверка"


def test_messages_show_when_they_were_sent_and_how_long_the_answer_took(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const at = new Date(); at.setHours(14, 32, 0, 0);
      const s = window.__fixture.session;
      s.messages[0].at = at.toISOString();
      s.messages[1].at = at.toISOString(); s.messages[1].elapsed = 133;
      window.__fixture.emit();
    }""")
    expect(page.locator('.message.user .message-time').first).to_have_text('14:32')
    expect(page.locator('.assistant-label .message-time').first).to_contain_text('14:32 · 2 мин')
    setting(page, show_message_time=False)
    page.evaluate("window.__fixture.emit()")
    expect(page.locator('.message.user .message-time').first).to_be_hidden()


def test_a_new_chat_starts_from_any_message(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    page.locator('.message.assistant').first.hover()
    page.locator('.message.assistant [data-action="message-fork"]').first.click()
    call = page.evaluate("window.__fixture.calls.filter(c => c.method === 'fork_session').at(-1).args")
    assert call == {"id": "fixture-session", "message_id": "fixture-assistant"}
    expect(page.locator('.toast').last).to_contain_text('Новый чат с историей до этого места')
    # From the user's own message, that message waits in the field of the new chat.
    page.locator('.message.user').first.click(button='right')
    page.locator('.menu-item[data-action="message-fork"]').click()
    expect(page.locator('#prompt')).to_have_value('Добавь поиск по проекту и проверь результат.')


def test_several_chats_are_chosen_and_archived_together(page):  # noqa: F811
    page.evaluate("""() => {
      const f = window.__fixture;
      for (const id of ['two', 'three']) f.sessions.push({ id, title: 'Чат ' + id, project: 'F:/work/atlas', status: 'idle',
        created: new Date().toISOString(), updated: new Date(Date.now() - 1000).toISOString(), archived: false, pinned: false });
      f.send('session_summary', f.sessions[1]); f.send('session_summary', f.sessions[2]);
    }""")
    rows = page.locator('.session-row')
    expect(rows).to_have_count(3)
    rows.nth(1).click(modifiers=['Control'])
    expect(page.locator('#bulk-bar')).to_be_visible()
    expect(page.locator('#bulk-bar')).to_contain_text('1 чат выбран')
    rows.nth(2).click()  # while choosing, a click chooses too
    expect(page.locator('#bulk-bar')).to_contain_text('2 чата выбрано')
    expect(page.locator('.session-row.selected')).to_have_count(2)
    page.locator('#bulk-bar [data-action="bulk-action"][data-bulk="archive"]').click()
    call = page.evaluate("window.__fixture.calls.filter(c => c.method === 'session_bulk').at(-1).args")
    assert sorted(call["ids"]) == ["three", "two"] and call["action"] == "archive"
    expect(page.locator('.session-row')).to_have_count(1)
    expect(page.locator('#bulk-bar')).to_be_hidden()
    # Shift chooses a run; Esc lets go.
    page.locator('[data-action="toggle-archive"]').click()
    archived = page.locator('.session-row')
    archived.nth(0).click(modifiers=['Control'])
    archived.nth(1).click(modifiers=['Shift'])
    expect(page.locator('.session-row.selected')).to_have_count(2)
    page.keyboard.press('Escape')
    expect(page.locator('.session-row.selected')).to_have_count(0)


def test_up_in_an_empty_field_brings_back_sent_messages(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    prompt = page.locator('#prompt')
    prompt.click()
    page.keyboard.press('ArrowUp')
    expect(prompt).to_have_value('Добавь поиск по проекту и проверь результат.')
    page.keyboard.press('ArrowDown')
    expect(prompt).to_have_value('')
    prompt.fill('своё')
    page.keyboard.press('ArrowUp')
    expect(prompt).to_have_value('своё')  # typed text is never replaced
    prompt.fill('')
    setting(page, composer_history=False)
    page.keyboard.press('ArrowUp')
    expect(prompt).to_have_value('')


def test_answers_offered_by_the_agent_are_one_click_away(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'waiting';
      s.question = { id: 'q-opt', kind: 'text', message: 'Какую базу взять?', options: ['PostgreSQL', 'SQLite'] }; window.__fixture.emit(); }""")
    options = page.locator('#question .question-option')
    expect(options).to_have_count(2)
    expect(page.locator('#question-answer')).to_have_attribute('placeholder', 'Или напиши свой ответ…')
    options.nth(1).click()
    call = page.evaluate("window.__fixture.calls.filter(c => c.method === 'answer').at(-1).args")
    assert call == {"id": "fixture-session", "question_id": "q-opt", "value": "SQLite"}
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'waiting';
      s.question = { id: 'q-two', kind: 'text', message: 'Ещё?', options: ['Да', 'Нет'] }; window.__fixture.emit(); }""")
    expect(page.locator('#question[data-id="q-two"] .question-option:not([aria-disabled])')).to_have_count(2)  # there to be read first
    page.locator('body').click(position={"x": 700, "y": 200})
    page.keyboard.press('1')
    call = page.evaluate("window.__fixture.calls.filter(c => c.method === 'answer').at(-1).args")
    assert call["question_id"] == "q-two" and call["value"] == "Да"


def test_offered_answers_are_there_again_after_a_question(page):  # noqa: F811
    """Put aside while the agent waits for a word, they come back with their buttons, not as an empty frame."""
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { const f = window.__fixture; f.session.messages.at(-1).choices = { question: 'Что дальше?', options: ['Запустить тесты', 'Хватит'] }; f.emit(); }""")
    offered = page.locator('#answer-choices [data-action="choice-pick"]')
    expect(offered).to_have_count(2)
    page.evaluate("""() => { const f = window.__fixture; f.session.question = { id: 'q-sub', kind: 'text', message: 'Какую базу взять?' }; f.emit(); }""")
    expect(offered).to_have_count(0)
    page.evaluate("() => { const f = window.__fixture; f.session.question = null; f.emit(); }")
    expect(offered).to_have_text(['Запустить тесты', 'Хватит'])


def test_a_file_dropped_from_anywhere_is_attached_with_its_contents(page):  # noqa: F811
    page.evaluate("""() => {
      const transfer = new DataTransfer();
      transfer.items.add(new File(['print("hi")'], 'tool.py', { type: 'text/x-python' }));
      transfer.items.add(new File([new Uint8Array([0, 1, 2, 3])], 'data.bin', { type: 'application/octet-stream' }));
      window.dispatchEvent(new DragEvent('drop', { dataTransfer: transfer, bubbles: true, cancelable: true }));
    }""")
    chips = page.locator('.dropped-chip')
    expect(chips).to_have_count(2)
    expect(chips.first).to_contain_text('tool.py')
    chips.nth(1).locator('[data-action="remove-file"]').click()
    expect(chips).to_have_count(1)
    page.locator('#prompt').fill('посмотри файл')
    page.evaluate("window.__fixture.settings.send_delay_ms = 0")
    page.locator('#prompt').press('Enter')
    call = page.wait_for_function("window.__fixture.calls.filter(c => c.method === 'send').at(-1)?.args").json_value()
    assert call["files"][0]["name"] == "tool.py" and call["files"][0]["data"].startswith("data:")
    expect(page.locator('.dropped-chip')).to_have_count(0)


def test_only_the_switch_changes_a_setting_and_its_text_can_be_selected(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    switch = page.locator('[data-setting="show_message_time"]')
    row = page.locator('.setting-toggle', has=switch)
    expect(switch).to_be_checked()
    # A click, or a double click to select a word for copying, on the title or the description.
    row.locator('[data-label]').click()
    row.locator('[data-help]').dblclick(position={"x": 8, "y": 8})  # on the first word, not between two
    expect(switch).to_be_checked()
    assert page.evaluate("window.getSelection().toString().trim()") != ""
    expect(page.locator('.toast', has_text='Значение по умолчанию')).to_have_count(0)
    # The switch itself does change it.
    switch.click()
    expect(switch).not_to_be_checked()
    # The same in the tool list.
    page.locator('[data-action="settings-tab"][data-tab="builtins"]').click()
    tool = page.locator('.tool-row').first
    before = tool.locator('input').is_checked()
    tool.locator('strong').dblclick()
    assert tool.locator('input').is_checked() == before


def test_the_built_in_context_extension_is_switched_off_in_settings(page):  # noqa: F811
    from test_frontend import builtin, preload
    preload(page, [builtin("context-breakdown")])
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="extensions"]').click()
    card = page.locator('.ext-row.builtin')
    expect(card).to_contain_text('Из чего состоит контекст')
    expect(card).to_contain_text('встроенное')
    expect(card).to_contain_text('Может: сжать контекст, посчитать контекст точно, пересчитать контекст')
    card.locator('[data-extension-toggle]').uncheck()
    page.locator('#save-settings').click()
    saved = page.evaluate("window.__fixture.calls.filter((call) => call.method === 'save_settings').at(-1).args")
    assert saved["builtin_extensions_off"] == ["context-breakdown"] and "context-breakdown" not in saved["extensions_enabled"]


def test_an_extension_may_do_only_the_actions_its_manifest_names(page):  # noqa: F811
    from test_frontend import open_statistics, preload
    code = ("const d = document.createElement('div'); document.body.append(d);"
            " AgentSim.action('compact').then(() => d.textContent = 'done', (e) => d.textContent = 'refused: ' + e.message);")
    preload(page, [{"id": "sneaky", "enabled": True, "name": "Sneaky", "places": ["activity"], "data": [], "actions": [],
                    "height": 40, "code": code, "css": ""}])
    open_statistics(page)
    note = page.frame_locator('.ext-block[data-extension="sneaky"] iframe').locator('div')
    expect(note).to_have_text('refused: Это действие расширению не разрешено')
    assert not any(call["method"] == "send" for call in page.evaluate("window.__fixture.calls"))


def test_a_chat_with_a_new_answer_has_a_dot_until_it_is_opened(page):  # noqa: F811
    page.evaluate("() => { const f = window.__fixture; f.sessions[0].unread = true; f.send('session_summary', { ...f.sessions[0], unread: true }); }")
    dot = page.locator('.session-row .row-unread')
    expect(dot).to_have_count(1)
    expect(dot).to_have_attribute('title', 'Новый ответ')
    page.locator('[data-action="session"]').click()
    expect(dot).to_have_count(0)


def test_an_answer_shows_what_its_turn_read_and_wrote(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session;
      s.messages[1].usage = { read: 45200, written: 830, calls: 3, exact: true };
      s.messages = [...s.messages]; window.__fixture.emit(); }""")
    expect(page.locator('.assistant-label .message-time').first).to_contain_text('45,2K → 830 ток.')
    setting(page, show_message_tokens=False)
    page.evaluate("window.__fixture.emit()")
    expect(page.locator('.assistant-label .message-time')).to_have_count(0)


def test_messages_are_bookmarked_and_found_again(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    answer = page.locator('.message.assistant').first
    answer.hover()
    answer.locator('[data-action="message-bookmark"]').click()
    expect(answer).to_have_class(__import__("re").compile("bookmarked"))
    expect(answer.locator('[data-action="message-bookmark"]')).to_have_class(__import__("re").compile(r"\bon\b"))
    page.locator('#session-topline [data-action="bookmarks-open"]').click()
    hit = page.locator('.notes-modal [data-action="bookmark-hit"]')
    expect(hit).to_have_count(1)
    expect(hit).to_contain_text('Добавил поиск')
    hit.click()
    expect(page.locator('.notes-modal')).to_have_count(0)
    # From the sidebar: of the project, on the same page of the window.
    page.locator('.sidebar-link[data-action="bookmarks-open"]').click()
    expect(page.locator('.notes-kinds .active')).to_have_text('Закладки 1')
    expect(page.locator('.notes-scope .active')).to_have_text('Проект atlas')
    expect(hit).to_have_count(1)


def test_the_command_palette_runs_actions_and_opens_settings(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    page.keyboard.press('Control+Shift+P')
    search = page.locator('#palette-search')
    expect(search).to_be_focused()
    search.fill('корзина')
    expect(page.locator('.palette-row').first).to_contain_text('Корзина')
    page.keyboard.press('Enter')
    expect(page.locator('.palette-modal')).to_have_count(0)
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'trash')")
    expect(page.locator('.modal')).to_have_count(1)  # the trash opens once its list has come
    page.keyboard.press('Escape')
    expect(page.locator('.modal')).to_have_count(0)
    # A setting: Settings open on its page with it in view.
    page.keyboard.press('Control+Shift+P')
    page.locator('#palette-search').fill('защита от зацикливания')
    expect(page.locator('.palette-row').first).to_contain_text('Следить за одинаковыми вызовами подряд')
    page.keyboard.press('Enter')
    expect(page.locator('.settings-modal')).to_be_visible()
    expect(page.locator('.setting-flash')).to_contain_text('Следить за одинаковыми вызовами подряд')
    page.keyboard.press('Escape')
    # Arrows move through the list.
    page.keyboard.press('Control+Shift+P')
    page.keyboard.press('ArrowDown')
    expect(page.locator('.palette-row.active')).to_have_count(1)
    expect(page.locator('.palette-row').nth(1)).to_have_class(__import__("re").compile("active"))


def test_f1_shows_every_key(page):  # noqa: F811
    page.keyboard.press('F1')
    sheet = page.locator('.shortcut-sheet')
    expect(sheet).to_be_visible()
    for text in ('Ctrl+K', 'Ctrl+Shift+P', 'F1', 'Shift+Enter', 'Ctrl/Shift + клик', '1–9'):
        expect(sheet).to_contain_text(text)


def test_scheduled_tasks_and_turn_guards_are_set_in_settings(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    expect(page.locator('#settings-main')).to_contain_text('Лимит хода')
    expect(page.locator('#setting-loop_guard_ask')).to_have_value('5')
    page.locator('[data-action="settings-tab"][data-tab="schedules"]').click()
    page.locator('[data-action="schedule-add"]').click()
    card = page.locator('.schedule-card')
    expect(card).to_have_count(1)
    card.locator('[data-schedule="name"]').fill('Ночная сборка')
    card.locator('[data-schedule="prompt"]').fill('Собери проект и прогони тесты')
    card.locator('[data-schedule="repeat"]').select_option('weekdays')
    expect(card.locator('.schedule-days input')).to_have_count(7)
    card.locator('[data-schedule="time"]').fill('03:30')
    expect(card).to_contain_text('Сохрани настройки')
    page.locator('#save-settings').click()
    saved = page.evaluate("window.__fixture.calls.filter((call) => call.method === 'save_settings').at(-1).args")
    task = saved["schedules"][0]
    assert task["name"] == "Ночная сборка" and task["repeat"] == "weekdays" and task["time"] == "03:30"
    assert task["days"] == [0, 1, 2, 3, 4] and task["target"] == "new"


# The card of the changed files, however little room the chat has -----------------------------------------------------------
@pytest.mark.parametrize("size", [15, 24])
@pytest.mark.parametrize("room", ["beside", 1440, 640, 480, 380])
def test_the_changes_card_keeps_its_parts_apart(page, room, size):  # noqa: F811
    setting(page, font_size=size)
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    page.evaluate("""() => { const s = window.__fixture.session; s.changes = { count: 12, added: 1240, removed: 388, chars_added: 48211, chars_removed: 9120, files: [] };
      const last = s.messages.at(-1); last.role = 'assistant'; last.turn_files = [{ path: 'a.py' }, { path: 'b.py' }]; window.__fixture.emit(); }""")
    if room == "beside":  # the project panel and a second chat, as it was found
        page.evaluate("""() => { const f = window.__fixture; f.sessions.push({ id: 'other', title: 'Another', project: 'F:/work/atlas', status: 'idle', created: f.session.created, updated: f.session.updated, options: {}, stats: {}, subagents: {}, messages: [] });
          f.send('session_summary', f.sessions.at(-1)); }""")
        page.locator('.topbar [data-action="toggle-details"]').click()
        page.locator('[data-action="session"][data-id="other"]').click(button="right")
        page.locator('#popover [data-action="split-open"]').click()
        expect(page.locator("#split-pane")).to_be_visible()
    else:
        page.set_viewport_size({"width": room, "height": 800})
    card = page.locator("#change-card")
    card.scroll_into_view_if_needed()
    expect(card).to_be_visible()
    page.wait_for_timeout(200)
    told = card.evaluate("""(card) => { const box = (node) => node.getBoundingClientRect(), own = box(card), parts = [...card.children].map(box);
      const over = parts.some((a, i) => parts.some((b, j) => i < j && a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1));
      const text = card.querySelector('.change-card-text'), out = [...card.querySelectorAll('*')].some((node) => box(node).width && (box(node).right > own.right + 1 || box(node).left < own.left - 1));
      return { over, out, spill: text.scrollWidth - text.clientWidth, text: box(text).width, lines: Math.round(box(text.querySelector('strong')).height / parseFloat(getComputedStyle(text.querySelector('strong')).lineHeight) || 1) }; }""")
    assert not told["over"] and not told["out"] and told["spill"] <= 0 and told["text"] >= 120 and told["lines"] <= 2, told
