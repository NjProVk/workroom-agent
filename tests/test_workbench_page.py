"""The page: the cache on answers, answer variants, the hunk review card, the task list, the chat's
outline, settings profiles, hooks and the chat beside."""
import json
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import builtin, page, preload  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    # Loaded: what the test sends next is for the open chat, not for the one before it.
    expect(page.locator('#session-topline')).to_be_visible()


def change(page, script, *values):  # noqa: F811
    page.evaluate("(values) => { const s = window.__fixture.session; (" + script + ")(s, ...values); window.__fixture.emit(); }", list(values))


def last_call(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((c) => c.method === method).at(-1)?.args", method)


def test_an_answer_shows_its_cache_and_what_was_lost(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.messages[1].usage = { read: 42000, written: 800, calls: 2, exact: true,
      cache: { calls: 2, cached: 0, cached_all: 41000, fresh_first: 1200, fresh: 3400, lost: 39000, worst: 39500, cause: 'tools' } }; }""")
    chip = page.locator('.message.assistant .cache-chip').first
    # Both of the whole answer: of its first request alone, a new chat said "cache 0" beside all that was read in eleven of them.
    expect(chip).to_contain_text('кэш 41K · заново 3,4K')
    assert "за весь ход: 41 000" in chip.get_attribute("title").replace("\u00a0", " ").lower() and "в первом запросе: 0" in chip.get_attribute("title").lower()
    expect(chip).to_have_class(re.compile(r"\bwarn\b"))
    expect(chip).to_contain_text('потеряно 39K: изменился набор инструментов')
    setting(page, cache_warn_tokens=50000)
    expect(page.locator('.message.assistant .cache-chip.warn')).to_have_count(0)
    # An answer of an earlier version has it request by request.
    change(page, "(s) => { const cache = s.messages[1].usage.cache; delete cache.cached_all; cache.rows = [{ cached: 0, fresh: 1200 }, { cached: 52000, fresh: 2200 }]; }")
    expect(chip).to_contain_text('кэш 52K · заново 3,4K')
    setting(page, show_cache_stats=False)
    expect(page.locator('.message.assistant .cache-chip')).to_have_count(0)


def test_the_last_answer_is_written_again_and_its_variants_paged(page):  # noqa: F811
    open_chat(page)
    answer_again(page)
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(page.locator('.settings-confirm')).to_have_count(0)
    assert last_call(page, "regenerate")["id"] == "fixture-session"
    change(page, """(s) => { const last = s.messages.at(-1); last.variants = [{ blocks: [{ type: 'content', text: 'An older answer.' }] }];
      last.variant_index = 1; }""")
    switch = page.locator('.message.assistant').last.locator('.variant-switch')
    expect(switch).to_contain_text('2/2')
    switch.locator('[data-action="variant"][data-to="0"]').click()
    assert last_call(page, "variant")["index"] == 0
    expect(page.locator('.message.assistant').last).to_contain_text('An older answer.')
    expect(page.locator('.message.assistant').last.locator('.variant-switch')).to_contain_text('1/2')
    setting(page, answer_variants=False)
    expect(page.locator('.variant-switch')).to_have_count(0)


def answer_again(page):  # noqa: F811
    answer = page.locator('.message.assistant').last
    answer.hover()
    answer.locator('[data-action="message-regenerate"]').click()


def test_an_answer_is_not_written_again_by_a_chance_press(page):  # noqa: F811
    open_chat(page)
    answer_again(page)
    window = page.locator('.settings-confirm')
    expect(window.locator('h3')).to_have_text('Ответить заново?')
    # Who will answer, and that nothing is lost by it.
    expect(window).to_contain_text(page.locator('#model-button span').inner_text())
    expect(window).to_contain_text('Этот ответ останется')
    expect(window).not_to_contain_text('Файлы')
    expect(window.locator('[data-confirm="no"]')).to_be_focused()
    page.keyboard.press('Escape')
    expect(window).to_have_count(0)
    answer_again(page)
    window.locator('[data-confirm="no"]').click()
    expect(window).to_have_count(0)
    assert last_call(page, "regenerate") is None
    # What the answer did to files is not undone, and an answer that is not kept goes.
    change(page, "(s) => { s.messages.at(-1).turn_files = [{ path: 'src/search.py', backup: 'b', after_hash: 'h' }]; }")
    setting(page, answer_variants=False)
    answer_again(page)
    expect(window).to_contain_text('Этот ответ пропадёт')
    expect(window).to_contain_text('Файлы, которые он изменил, останутся как есть')
    window.locator('[data-confirm="yes"]').click()
    expect(window).to_have_count(0)
    assert last_call(page, "regenerate")["id"] == "fixture-session"
    assert last_call(page, "save_settings") is None


def test_the_question_before_answering_again_can_be_switched_off(page):  # noqa: F811
    open_chat(page)
    answer_again(page)
    window = page.locator('.settings-confirm')
    # Ticked and then Cancel: nothing is sent, nothing is kept.
    window.get_by_label('Больше не спрашивать').check()
    window.locator('[data-confirm="no"]').click()
    assert last_call(page, "save_settings") is None
    answer_again(page)
    expect(window.get_by_label('Больше не спрашивать')).not_to_be_checked()
    window.get_by_label('Больше не спрашивать').check()
    window.locator('[data-confirm="yes"]').click()
    expect(window).to_have_count(0)
    assert last_call(page, "save_settings") == {"confirm_regenerate": False}
    expect(page.locator('#toasts')).to_contain_text('Внешний вид')
    answer_again(page)
    page.wait_for_function("window.__fixture.calls.filter((c) => c.method === 'regenerate').length === 2")
    expect(window).to_have_count(0)
    # On again in Settings -> Appearance: it asks.
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    box = page.locator('[data-setting="confirm_regenerate"]')
    expect(box).not_to_be_checked()
    box.evaluate('(one) => one.click()')
    page.locator('.settings-modal [data-action="save-settings"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    answer_again(page)
    expect(window.locator('h3')).to_have_text('Ответить заново?')


def test_a_file_change_is_accepted_hunk_by_hunk(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.status = 'waiting'; s.question = { id: 'q-h', kind: 'hunks', message: 'Review',
      hunks: { path: 'src/search.py', tool: 'write_file', new_file: false, items: [
        { header: '@@ -1,3 +1,3 @@', lines: [' import os', '-old = 1', '+new = 1'], added: 1, removed: 1, cut: 0 },
        { header: '@@ -10,3 +10,3 @@', lines: ['-x = 2', '+x = 3'], added: 1, removed: 1, cut: 0 }] } }; }""")
    card = page.locator('#question')
    expect(card).to_contain_text('src/search.py')
    expect(card.locator('.hunk')).to_have_count(2)
    expect(card.locator('.hunk .diff-add').first).to_have_text('+new = 1')
    card.locator('[data-hunk-check="1"]').uncheck()
    expect(card.locator('[data-action="hunks-apply"]')).to_have_text('Применить выбранное (1 из 2)')
    card.locator('#hunk-note').fill('x stays 2')
    card.locator('[data-action="hunks-apply"]').click()
    answer = last_call(page, "answer")
    assert answer["question_id"] == "q-h" and json.loads(answer["value"]) == {"accept": [0], "note": "x stays 2"}


def test_the_agents_task_list_shows_above_the_field(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.status = 'running'; s.messages.push({ id: 'todo-a', role: 'assistant', complete: false, blocks: [
      { type: 'tool', name: 'todo_write', state: 'done', args: { todos: [
        { content: 'Read the parser', activeForm: 'Reading the parser', status: 'completed' },
        { content: 'Fix the bug', activeForm: 'Fixing the bug', status: 'in_progress' },
        { content: 'Run the tests', activeForm: 'Running the tests', status: 'pending' }] } }] }); }""")
    panel = page.locator('#todo-panel')
    expect(panel).to_contain_text('Задачи 1/3')
    expect(panel.locator('.todo-now')).to_have_text('Fixing the bug')
    expect(panel.locator('.todo-item.completed')).to_have_text('Read the parser')
    panel.locator('[data-action="todo-fold"]').click()
    expect(panel.locator('.todo-list')).to_have_count(0)
    panel.locator('[data-action="todo-fold"]').click()
    expect(panel.locator('.todo-item')).to_have_count(3)
    # Everything done while the turn still runs: one line, no list of crossed-out tasks to read.
    change(page, """(s) => { for (const row of s.messages.at(-1).blocks[0].args.todos) row.status = 'completed';
      s.messages.at(-1).blocks = [...s.messages.at(-1).blocks]; }""")
    expect(panel).to_have_class(re.compile('finished'))
    expect(panel).to_contain_text('Задачи 3/3')
    expect(panel.locator('.todo-list, [data-action="todo-fold"]')).to_have_count(0)
    # The turn ended: gone. The next message does not bring the finished list back.
    change(page, "(s) => { s.status = 'idle'; s.messages.at(-1).complete = true; }")
    expect(panel).to_be_hidden()
    change(page, """(s) => { s.status = 'running';
      s.messages.push({ id: 'todo-u', role: 'user', text: 'And one more thing', attachments: [] }); }""")
    expect(panel).to_be_hidden()
    change(page, "(s) => { s.status = 'idle'; s.messages.pop(); }")
    change(page, """(s) => { s.status = 'running'; s.messages.at(-1).blocks[0].args.todos[2].status = 'pending';
      s.messages.at(-1).blocks = [...s.messages.at(-1).blocks]; }""")
    expect(panel).to_contain_text('Задачи 2/3')
    setting(page, show_todo_panel=False)
    expect(panel).to_be_hidden()


def test_a_task_begun_turns_only_while_the_agent_works(page):  # noqa: F811
    """A model often leaves the last task open: after its turn, a stop or a restart nobody is at it."""
    open_chat(page)
    change(page, """(s) => { s.status = 'running'; s.messages.push({ id: 'todo-c', role: 'assistant', complete: false, blocks: [
      { type: 'tool', name: 'todo_write', state: 'done', args: { todos: [
        { content: 'Прочитать корзину', activeForm: 'Читаю корзину', status: 'completed' },
        { content: 'Исправить сумму', activeForm: 'Исправляю сумму', status: 'in_progress' }] } }] }); }""")
    panel = page.locator('#todo-panel')
    task = panel.locator('.todo-item.in_progress')
    expect(task).to_have_text('Исправляю сумму')
    expect(task.locator('.todo-spin')).to_be_visible()
    change(page, "(s) => { s.status = 'idle'; s.messages.at(-1).complete = true; }")
    expect(task.locator('.todo-spin')).to_have_count(0)
    expect(task.locator('.todo-begun')).to_have_attribute('title', 'Начато, не закончено')
    assert task.locator('.todo-begun').evaluate('node => node.getAnimations().length') == 0
    # Said as the task itself, not as something being done this moment: in the list and in its one line.
    expect(task).to_have_text('Исправить сумму')
    expect(panel.locator('.todo-now')).to_have_text('Исправить сумму')
    change(page, "(s) => { s.status = 'running'; }")
    expect(task.locator('.todo-spin')).to_be_visible()


def test_the_cards_over_the_field_never_push_it_out_of_the_window(page):  # noqa: F811
    # A question with the task list over it, then a long hunk review, in a small window: the message
    # field and the card's buttons stay in sight, and the chat keeps some room above them.
    page.set_viewport_size({"width": 1000, "height": 620})
    open_chat(page)
    change(page, """(s) => { s.status = 'waiting'; s.messages.push({ id: 'todo-b', role: 'assistant', complete: false, blocks: [
      { type: 'tool', name: 'todo_write', state: 'done', args: { todos: Array.from({ length: 8 }, (_, i) =>
        ({ content: 'Task ' + i, activeForm: 'Doing task ' + i, status: i ? 'pending' : 'in_progress' })) } }] });
      s.question = { id: 'q-big', kind: 'tool_confirm', message: 'Run this?\\n' + 'one more line\\n'.repeat(30) }; }""")

    def in_window(selector):
        box = page.locator(selector).bounding_box()
        return box is not None and box["y"] >= 0 and box["y"] + box["height"] <= 620.5

    expect(page.locator('#question')).to_be_visible()
    # The list folds to its one line while the agent waits for the answer.
    expect(page.locator('#todo-panel .todo-list')).to_have_count(0)
    expect(page.locator('#todo-panel')).to_contain_text('Задачи 0/8')
    assert in_window('#prompt') and in_window('#send-button'), page.locator('#prompt').bounding_box()
    assert in_window('#question [data-action="answer"][data-value="y"]')
    assert page.locator("#conversation-scroll").bounding_box()["height"] >= 38  # the chat keeps a strip; the card is what is read
    # Opened by hand it stays open for this question, and the field still stays in sight.
    page.locator('#todo-panel [data-action="todo-fold"]').click()
    expect(page.locator('#todo-panel .todo-item')).to_have_count(8)
    assert in_window('#prompt') and in_window('#question [data-action="answer"][data-value="y"]')
    change(page, """(s) => { s.question = { id: 'q-h2', kind: 'hunks', message: 'Review', hunks: { path: 'src/a.py', tool: 'write_file',
      new_file: false, items: Array.from({ length: 4 }, (_, i) => ({ header: '@@ -' + i + ' +' + i + ' @@',
        lines: Array.from({ length: 12 }, (_, j) => '+line ' + j), added: 12, removed: 0, cut: 0 })) } }; }""")
    expect(page.locator('#question .hunk')).to_have_count(4)
    expect(page.locator('#todo-panel .todo-list')).to_have_count(0)  # a new question folds it again
    assert in_window('[data-action="hunks-apply"]') and in_window('#prompt')
    assert page.evaluate("window.uiErrors") == []


def test_a_long_chat_has_an_outline_to_jump_through(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { for (let n = 0; n < 8; n++) {
      s.messages.push({ id: 'u' + n, role: 'user', text: 'Request ' + n + ' ' + 'word '.repeat(80), attachments: [] });
      s.messages.push({ id: 'a' + n, role: 'assistant', complete: true, interrupted: n === 3, bookmark: n === 5,
        blocks: [{ type: 'content', text: 'Answer ' + n + ' ' + 'line\\n\\n'.repeat(12) }] }); } }""")
    outline = page.locator('#chat-outline')
    expect(outline).to_be_visible()
    expect(outline.locator('.outline-mark.error')).to_have_count(1)
    expect(outline.locator('.outline-mark.bookmark')).to_have_count(1)
    assert outline.locator('.outline-mark.user').count() >= 8
    page.locator('#conversation-scroll').evaluate("node => { node.scrollTop = node.scrollHeight; }")
    outline.locator('.outline-mark.error').click(force=True)
    expect(page.locator('#messages [data-message="a3"]')).to_be_in_viewport()
    setting(page, show_outline=False)
    expect(outline).to_be_hidden()


def test_settings_profiles_are_saved_and_switched(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="profiles"]').click()
    main = page.locator('#settings-main')
    expect(main).to_contain_text('Профилей пока нет')
    main.locator('#profile-new-name').fill('Локально, один слот')
    main.locator('[data-action="profile-save"]').click()
    assert last_call(page, "profile_save") == {"name": "Локально, один слот"}
    expect(main.locator('.profile-row.active')).to_contain_text('Локально, один слот')
    main.locator('#profile-new-name').fill('Облако')
    main.locator('[data-action="profile-save"]').click()
    page.keyboard.press('Escape')
    chip = page.locator('#profile-chip')
    expect(chip).to_contain_text('Облако')
    chip.click()
    page.locator('#popover [data-action="profile-pick"]').first.click()
    assert last_call(page, "profile_apply") == {"id": "profile-1"}
    expect(chip).to_contain_text('Локально, один слот')
    setting(page, profiles_switcher=False)
    expect(chip).to_be_hidden()


def test_another_chat_opens_beside_the_open_one(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture;
      f.sessions.push({ id: 'docs', title: 'Документация', project: 'F:/work/atlas', status: 'idle', created: new Date().toISOString(),
        updated: new Date().toISOString(), messages: [{ id: 'd1', role: 'user', text: 'Write the docs', attachments: [] },
        { id: 'd2', role: 'assistant', complete: true, blocks: [{ type: 'content', text: 'The docs are written.' }] }],
        options: {}, stats: {}, subagents: {} });
      f.send('session_summary', f.sessions.at(-1)); }""")
    open_chat(page)
    page.locator('.session-row[data-id="docs"]').click(button="right")
    page.locator('#popover [data-action="split-open"]').click()
    pane = page.locator('#split-pane')
    expect(pane).to_be_visible()
    expect(pane.locator('.split-head')).to_contain_text('Документация')
    expect(pane).to_contain_text('The docs are written.')
    assert last_call(page, "split_watch") == {"id": "docs"}
    expect(page.locator('#messages')).to_contain_text('Готово')  # the open chat stays
    pane.locator('#split-prompt').fill('Add a section on search')
    pane.locator('[data-action="split-send"]').click()
    sent = last_call(page, "send")
    assert sent["id"] == "docs" and sent["split"] is True and sent["text"] == "Add a section on search"
    pane.locator('[data-action="split-close"]').click()
    expect(pane).to_be_hidden()
    assert last_call(page, "split_watch") == {"id": None}
