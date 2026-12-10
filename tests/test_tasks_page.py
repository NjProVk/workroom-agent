"""The windows of Settings -> Experimental's new things, as the page draws them: Tasks (the queue
and the board), a project's check in the chat, the project library and its citations, the phone
page's section."""
from __future__ import annotations

import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((row) => row.method === method).map((row) => row.args)", method)


def test_the_queue_is_filled_started_and_shows_what_became_of_its_tasks(page):  # noqa: F811
    expect(page.locator('#tasks-link')).to_be_hidden()  # off until switched on in Settings
    setting(page, task_queue=True)
    expect(page.locator('#tasks-link')).to_be_visible()
    page.locator('#tasks-link').click()
    expect(page.locator('.tasks-modal')).to_be_visible()
    expect(page.locator('#tasks-tabs [data-action="tasks-tab"]')).to_have_count(1)  # the board is not switched on
    expect(page.locator('#queue-rows')).to_contain_text('Очередь пуста')
    expect(page.locator('[data-action="queue-start"]')).to_be_disabled()
    # A task: its text, its folder, its model and its permissions.
    page.locator('[data-action="queue-new"]').click()
    page.locator('[data-action="queue-save"]').click()
    expect(page.locator('#queue-error')).to_have_text('Напиши, что сделать.')
    page.locator('#queue-text').fill('Обновить зависимости\nи починить тесты')
    page.locator('#queue-mode').select_option('acceptEdits')
    page.locator('[data-action="queue-save"]').click()
    row = page.locator('.queue-row')
    expect(row).to_have_count(1)
    expect(row.locator('strong')).to_have_text('Обновить зависимости')
    expect(row.locator('small')).to_have_text('atlas · модель чатов · Принимать правки')
    assert calls(page, 'queue')[-1] == {"action": "add", "id": "", "text": "Обновить зависимости\nи починить тесты", "folder": "F:/work/atlas",
                                        "model": "", "permission_mode": "acceptEdits"}
    for text in ('Перевести README', 'Сравнить библиотеки'):
        page.locator('[data-action="queue-new"]').click()
        page.locator('#queue-text').fill(text)
        if text.startswith('Сравнить'):
            page.locator('#queue-folder').select_option('')  # no project: a folder of its own
        page.locator('[data-action="queue-save"]').click()
    expect(row).to_have_count(3)
    expect(row.nth(2).locator('small')).to_contain_text('без проекта')
    expect(page.locator('#queue-head small')).to_have_text('3')
    # Changed while it waits; a waiting task dragged over another takes its place.
    row.nth(1).locator('.queue-actions [data-action="queue-edit"]').click()
    expect(page.locator('#queue-text')).to_have_value('Перевести README')
    page.locator('#queue-text').fill('Перевести README на польский')
    page.locator('[data-action="queue-save"]').click()
    expect(row.nth(1).locator('strong')).to_have_text('Перевести README на польский')
    row.nth(2).drag_to(row.nth(0))
    expect(row.nth(0).locator('strong')).to_have_text('Сравнить библиотеки')
    assert calls(page, 'queue')[-1]["action"] == "move"
    # What the queue does about errors and approvals is kept as it is ticked.
    page.locator('#queue-defer').uncheck()
    assert calls(page, 'queue')[-1] == {"action": "options", "continue_on_error": True, "defer_questions": False}
    # A start set for a time, taken back, then started now.
    page.locator('#queue-time').fill('01:30')
    page.locator('[data-action="queue-schedule"]').click()
    expect(page.locator('#queue-foot .queue-state')).to_contain_text('Запуск в 01:30')
    page.locator('[data-action="queue-stop"]').click()
    page.locator('[data-action="queue-start"]').click()
    expect(row.nth(0).locator('.queue-badge')).to_have_text('идёт · шаг 4')
    expect(page.locator('#queue-foot')).to_contain_text('идёт с')
    expect(page.locator('[data-action="queue-stop"]')).to_be_visible()
    expect(row.nth(0).locator('.queue-actions [data-action="queue-edit"]')).to_have_count(0)  # a task under way is not changed
    # What became of each: the digest follows the app's word.
    page.evaluate("""() => { const box = window.__fixture.queue; const [one, two, three] = box.tasks;
      Object.assign(one, { status: 'done', files: 14, started: 1765155600, finished: 1765158480 });
      Object.assign(two, { status: 'asking', chat: 'two', chat_there: true, question: { id: 'q', kind: 'approval', title: 'Выполнить команду?', detail: 'git push' } });
      Object.assign(three, { status: 'failed', note: { key: 'queueNoteError', detail: 'сервер модели не ответил' }, started: 1765158480, finished: 1765158640 });
      box.run = { ...box.run, state: 'idle', finished: 1765158640 };
      window.__fixture.send('queue', { enabled: true, tasks: box.tasks, run: box.run, options: box.options,
        counts: { waiting: 0, running: 0, asking: 1, done: 1, failed: 1, stopped: 0 } });
      window.__fixture.send('queue_done', { done: 1, asking: 1, failed: 1, stopped: 0 }); }""")
    expect(page.locator('.toast').last).to_have_text('Очередь закончена: готово 1, ждут тебя 1, упало 1')
    expect(page.locator('#digest-counts .digest-tile strong')).to_have_text(['1', '1', '1'])
    digest = page.locator('.digest-row')
    expect(digest).to_have_count(3)
    expect(page.locator('.digest-row.done small')).to_have_text('14 файлов изменено · 48 мин 0 с')
    expect(page.locator('.digest-row.asking small')).to_have_text('Выполнить команду?')
    expect(page.locator('.digest-row.failed small')).to_contain_text('ошибка: сервер модели не ответил')
    expect(page.locator('#queue-rows')).to_contain_text('Очередь пуста')
    # Tried again, it waits in the queue once more; the finished ones are cleared.
    page.locator('.digest-row.failed [data-action="queue-retry"]').click()
    expect(page.locator('.queue-row')).to_have_count(1)
    page.locator('[data-action="queue-clear"]').click()
    expect(page.locator('.digest-row')).to_have_count(1)  # the one that waits for the user stays
    # "Answer" opens the task's chat.
    page.evaluate("window.__fixture.queue.tasks.find((row) => row.status === 'asking').chat = window.__fixture.session.id")
    page.locator('.tasks-modal').evaluate("() => null")
    page.wait_for_timeout(2300)  # the window asks again by itself
    page.locator('.digest-row.asking [data-action="tasks-open"]').last.click()
    expect(page.locator('.tasks-modal')).to_have_count(0)
    expect(page.locator('#session-title')).to_have_text('Добавить поиск по проекту')
    # Switched off again: the link goes.
    setting(page, task_queue=False)
    expect(page.locator('#tasks-link')).to_be_hidden()


def test_the_board_shows_the_chats_in_columns_and_answers_an_approval(page):  # noqa: F811
    setting(page, task_queue=True, task_board=True)
    page.evaluate("""() => { const id = window.__fixture.session.id;
      window.__fixture.board = { queue_on: true,
        queue: [{ id: 't1', title: 'Перевести README', project: 'shop-api', model: '', permission_mode: '', status: 'waiting' }],
        working: [{ id: 'w1', title: 'Обновить зависимости', project: 'shop-api', branch: 'workroom/deps', phase: 'tool', tool: 'edit_file', target: 'package.json',
                    subagents: 2, todo_done: 5, todo_total: 9 },
                  { id: 'w2', title: 'Тёмная тема', project: 'web', branch: '', phase: 'thinking', tool: '', target: '', subagents: 0, todo_done: 0, todo_total: 0 }],
        waiting: [{ id: 'q1', title: 'Ревью платежей', project: 'shop-api', branch: '', question: { id: 'qq', kind: 'approval', title: 'Выполнить команду?', detail: 'git push' } },
                  { id: id, title: 'Миграция схемы', project: 'shop-api', branch: '', question: { id: 'qt', kind: 'text', title: 'Какая версия?', detail: '' } }],
        done: [{ id: id, title: 'Починить вход', project: 'web', branch: '', files: 5, check: 'passed', unread: true },
               { id: 'd2', title: 'Импорт заказов', project: 'shop-api', branch: '', files: 0, check: 'failed' },
               { id: 'd3', title: 'Парсер', project: 'ops', branch: '', files: 0, failed: true }] }; }""")
    page.locator('#tasks-link').click()
    expect(page.locator('#tasks-tabs [data-action="tasks-tab"]')).to_have_text(['Доска', 'Очередь'])
    columns = page.locator('.board-column')
    expect(columns.locator('header strong')).to_have_text(['В очереди', 'Работает', 'Ждёт тебя', 'Готово'])
    expect(columns.locator('header small')).to_have_text(['1', '2', '2', '3'])
    working = page.locator('[data-column="working"] .board-card')
    expect(working.nth(0)).to_contain_text('shop-api · workroom/deps')
    expect(working.nth(0).locator('.board-doing')).to_have_text('edit_file · package.json')
    expect(working.nth(0)).to_contain_text('Субагенты: 2 · 5 / 9')
    assert working.nth(0).locator('.board-bar i').evaluate("node => node.style.width") == "56%"
    expect(working.nth(1).locator('.board-doing')).to_have_text('думает')
    expect(working.nth(1).locator('.board-bar')).to_have_class(re.compile(r"\bbusy\b"))  # no task list to count by
    done = page.locator('[data-column="done"] .board-card')
    expect(done.nth(0)).to_have_class(re.compile(r"\bunread\b"))
    expect(done.nth(0).locator('.board-result')).to_have_text('проверка прошла')
    expect(done.nth(1).locator('.board-result')).to_have_text('проверка не прошла')
    expect(done.nth(2).locator('.board-result')).to_have_text('упало')
    # An approval answered right on its card; the window stays.
    waiting = page.locator('[data-column="waiting"] .board-card')
    expect(waiting.nth(0).locator('.board-ask')).to_have_text('Выполнить команду?')
    waiting.nth(0).locator('[data-action="board-answer"][data-value="y"]').click()
    assert calls(page, 'answer')[-1] == {"id": "q1", "question_id": "qq", "value": "y"}
    expect(page.locator('.tasks-modal')).to_be_visible()
    # A question in words is answered in the chat; so is any card pressed.
    expect(waiting.nth(1).locator('[data-action="board-answer"]')).to_have_count(0)
    # "New task" leads to the queue with its form open.
    page.locator('[data-column="queue"] [data-action="queue-new"]').click()
    expect(page.locator('#queue-text')).to_be_focused()
    page.locator('#tasks-tabs [data-action="tasks-tab"][data-tab="board"]').click()
    page.locator('[data-column="done"] .board-card').first.click()
    expect(page.locator('.tasks-modal')).to_have_count(0)
    expect(page.locator('#session-title')).to_have_text('Добавить поиск по проекту')
    # Without the queue the board has three columns.
    setting(page, task_queue=False)
    page.evaluate("window.__fixture.board.queue_on = false")
    page.locator('#tasks-link').click()
    expect(page.locator('.board-column')).to_have_count(3)
    expect(page.locator('#tasks-tabs [data-action="tasks-tab"]')).to_have_count(1)


CHECKED = [
    {"id": "u1", "role": "user", "text": "Почини итог корзины", "attachments": [], "images": []},
    {"id": "a1", "role": "assistant", "complete": True, "blocks": [
        {"type": "tool", "name": "edit_file", "args": {"path": "cart.py"}, "state": "done", "result": "ok", "call_id": "1"},
        {"type": "content", "text": "Поправил расчёт итога."},
        {"type": "check", "ok": False, "skipped": False, "count": 2, "fix": 0, "fixes": 3, "sent": True, "seconds": 41, "text": "check failed: pytest -q",
         "steps": [{"command": "ruff check .", "ok": True, "output": "", "seconds": 2, "code": 0},
                   {"command": "pytest -q", "ok": False, "output": "FAILED test_cart.py::test_total\n2 failed, 212 passed", "seconds": 39, "code": 1}]}]},
    {"id": "u2", "role": "user", "automatic": True, "check": True, "attachments": [], "images": [], "text": "SYSTEM EVENT: The project's check did not pass."},
    {"id": "a2", "role": "assistant", "complete": True, "blocks": [
        {"type": "tool", "name": "edit_file", "args": {"path": "cart.py"}, "state": "done", "result": "ok", "call_id": "2"},
        {"type": "content", "text": "Готово: скидка считается один раз."},
        {"type": "check", "ok": True, "skipped": False, "count": 2, "fix": 1, "fixes": 3, "sent": False, "seconds": 38, "text": "check passed",
         "steps": [{"command": "ruff check .", "ok": True, "output": "", "seconds": 2, "code": 0},
                   {"command": "pytest -q", "ok": True, "output": "214 passed", "seconds": 36, "code": 0}]}]},
]


def test_a_projects_check_is_set_from_the_chat_and_shows_in_the_answer(page):  # noqa: F811
    page.locator('[data-action="session"]').click()
    setting(page, answer_check=True)
    page.locator('[data-action="session-menu"]').click()
    page.locator('#popover [data-action="check-open"]').click()
    sheet = page.locator('#check-sheet')
    expect(sheet.locator('h2')).to_have_text('Проверка перед ответом')
    expect(sheet.locator('.settings-description')).to_contain_text('atlas')
    expect(sheet.locator('[data-action="check-remove"]')).to_have_count(0)  # nothing to remove yet
    sheet.locator('[data-action="check-save"]').click()
    expect(sheet.locator('#check-error')).to_have_text('Напиши хотя бы одну команду.')
    sheet.locator('#check-commands').fill('ruff check .\n\n  pytest -q  ')
    sheet.locator('#check-when').select_option('always')
    sheet.locator('#check-attempts').fill('2')
    sheet.locator('[data-action="check-save"]').click()
    expect(sheet).to_have_count(0)
    expect(page.locator('.toast').last).to_have_text('Проверка сохранена')
    saved = calls(page, 'check')[-1]
    assert saved["action"] == "save" and saved["commands"] == ["ruff check .", "pytest -q"] and saved["when"] == "always" and saved["attempts"] == 2
    assert page.evaluate("window.__fixture.settings.answer_checks.length") == 1
    # Opened again it shows what was kept, and can run the check at once.
    page.locator('[data-action="session-menu"]').click()
    page.locator('#popover [data-action="check-open"]').click()
    expect(sheet.locator('#check-commands')).to_have_value('ruff check .\npytest -q')
    expect(sheet.locator('#check-when')).to_have_value('always')
    sheet.locator('[data-action="check-run"]').click()
    # Saved first, then run once the save is answered: the second call comes a moment later.
    page.wait_for_function("() => window.__fixture.calls.some((row) => row.method === 'check' && row.args.action === 'run')")
    assert [row["action"] for row in calls(page, 'check')][-2:] == ["save", "run"]
    # While the check runs the chat says so, and the user may stop waiting for it.
    page.evaluate("""(messages) => { const session = window.__fixture.session;
      Object.assign(session, { messages: messages.slice(0, 1).concat([{ ...messages[1], blocks: messages[1].blocks.slice(0, 2) }]), status: 'idle',
        check: { status: 'running', answer: 'a1', commands: ['ruff check .', 'pytest -q'], fix: 0, fixes: 3 } });
      window.__fixture.emit(); }""", CHECKED)
    status = page.locator('#run-status')
    expect(status).to_contain_text('Идёт проверка · ruff check ., pytest -q')
    status.locator('[data-action="check-skip"]').click()
    assert calls(page, 'check')[-1] == {"action": "skip", "id": page.evaluate("window.__fixture.session.id")}
    # The answers with their checks: the failed one with what it printed, the fixed one with its mark.
    page.evaluate("(messages) => { const session = window.__fixture.session; Object.assign(session, { messages, status: 'idle', check: { status: 'passed' } }); window.__fixture.emit(); }", CHECKED)
    expect(status).to_be_hidden()
    blocks = page.locator('.check-block')
    expect(blocks).to_have_count(2)
    expect(blocks.nth(0).locator('.check-line')).to_contain_text('Проверка не прошла: pytest -q')
    expect(blocks.nth(0).locator('.check-output')).to_contain_text('FAILED test_cart.py::test_total')
    expect(blocks.nth(0).locator('.check-after')).to_have_text('вывод отдан агенту · исправление 1 из 3')
    expect(blocks.nth(1).locator('.check-line')).to_contain_text('Проверка прошла: ruff check ., pytest -q')
    expect(blocks.nth(1).locator('.check-badge')).to_have_text('проверено · команд: 2 · исправлений: 1')
    # What went to the agent is marked as the check's, and the work before the last text is folded as ever.
    expect(page.locator('.message.user.automatic .check-label')).to_have_text('Проверка не прошла: её вывод для агента')
    expect(page.locator('[data-message="a2"] .work-group')).to_have_count(1)
    # Settings lists the projects that have a check; one is changed there without closing Settings.
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    card = page.locator('[data-check-list] .prompt-card')
    expect(card).to_have_count(1)
    expect(card).to_contain_text('atlas')
    expect(card).to_contain_text('После каждого ответа')
    card.locator('[data-action="check-edit"]').click()
    expect(sheet.locator('#check-commands')).to_have_value('ruff check .\npytest -q')
    expect(page.locator('.settings-modal')).to_be_visible()
    # Escape and a click beside the dialog close the dialog, not the Settings under it.
    page.keyboard.press('Escape')
    expect(sheet).to_have_count(0)
    expect(page.locator('.settings-modal')).to_be_visible()
    card.locator('[data-action="check-edit"]').click()
    sheet.click(position={"x": 8, "y": 8})
    expect(sheet).to_have_count(0)
    expect(page.locator('.settings-modal')).to_be_visible()
    card.locator('[data-action="check-edit"]').click()
    sheet.locator('[data-action="check-remove"]').click()
    expect(page.locator('.toast').last).to_have_text('Проверка удалена')
    expect(page.locator('[data-check-list]')).to_contain_text('Проверки пока нет ни у одного проекта')
    # Kept by its own request: closing Settings has nothing to ask about.
    page.locator('.settings-modal [data-action="close-modal"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)


def test_the_library_window_adds_documents_and_tries_the_search(page):  # noqa: F811
    expect(page.locator('#library-link')).to_be_hidden()
    setting(page, project_library=True)
    page.locator('#library-link').click()
    window = page.locator('.library-modal')
    expect(window.locator('#library-project')).to_have_text('atlas')
    expect(window.locator('#library-rows')).to_contain_text('Библиотека пуста')
    expect(window.locator('#library-head small')).to_have_text('документов: 0 · страниц: 0')
    # Files picked in the system's dialog; a document being read shows how far it is.
    window.locator('[data-action="library-files"]').click()
    row = window.locator('.library-row')
    expect(row.locator('strong')).to_have_text('Supply contract.pdf')
    expect(row.locator('small')).to_have_text('разбор 61%')
    assert row.locator('.board-bar i').evaluate("node => node.style.width") == "61%"
    window.locator('[data-action="library-folder"]').click()
    expect(row.nth(1).locator('small')).to_have_text('12 стр. · разобран')
    # The app says when the reading ends, or why it failed.
    page.evaluate("""() => { const box = window.__fixture.library; Object.assign(box.docs[0], { status: 'failed', error: 'scan', progress: 0 });
      window.__fixture.send('library', { enabled: true, folder: window.__fixture.session.project, docs: box.docs, mode: 'words',
        stats: { docs: 1, pages: 12, chunks: 30 }, vectors: null, error: '' }); }""")
    expect(row.nth(0).locator('small')).to_have_text('не разобран: текста нет: это скан, его страницы — картинки')
    row.nth(0).locator('[data-action="library-retry"]').click()
    expect(row.nth(0).locator('small')).to_have_text('3 стр. · разобран')
    # A web page, and how often it is fetched again.
    window.locator('#library-url').fill('https://docs.example.com/webhooks')
    window.locator('#library-url').press('Enter')
    expect(row).to_have_count(3)
    expect(row.nth(2).locator('strong')).to_have_text('docs.example.com/webhooks')
    row.nth(2).locator('select').select_option('weekly')
    assert calls(page, 'library')[-1]["action"] == "refresh" and calls(page, 'library')[-1]["refresh"] == "weekly"
    expect(window.locator('#library-head small')).to_have_text('документов: 3 · страниц: 16')
    # Files dropped on the window go to the app as their bytes.
    page.evaluate("""() => { const data = new DataTransfer(); data.items.add(new File(['Invoices are due in thirty days.'], 'terms.txt', { type: 'text/plain' }));
      document.querySelector('#library-drop').dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: data })); }""")
    expect(row).to_have_count(4)
    upload = [args for args in calls(page, 'library') if args["action"] == "upload"][-1]
    assert upload["files"][0]["name"] == "terms.txt" and upload["files"][0]["data"].startswith("data:text/plain;base64,")
    assert page.evaluate("document.querySelector('#prompt').value") == ""  # it did not land in the chat
    row.nth(3).locator('[data-action="library-remove"]').click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(row).to_have_count(3)
    # The search the agent will use, tried by hand.
    expect(window.locator('#library-results')).to_contain_text('Набери вопрос')
    window.locator('#library-query').fill('срок возврата')
    window.locator('#library-query').press('Enter')
    found = window.locator('#library-results .answer-source')
    expect(found).to_have_count(2)
    expect(found.nth(0).locator('strong')).to_have_text('Returns policy.docx · стр. 3 · Returns')
    window.locator('#library-query').fill('zebra')
    window.locator('[data-action="library-search"]').click()
    expect(window.locator('#library-results')).to_contain_text('Ничего не найдено')
    # How it searches is said under the list, with the way to change it.
    expect(window.locator('#library-foot')).to_contain_text('Как искать: По словам: без модели')
    window.locator('[data-action="library-settings"]').click()
    expect(page.locator('.settings-modal [data-experiment="project_library"]')).to_be_visible()
    # By meaning: the address of the embeddings and their model show when it is chosen.
    expect(page.locator('#setting-library_embed_url')).to_have_count(0)
    page.locator('#setting-library_mode').select_option('both')
    page.locator('#setting-library_embed_url').fill('http://127.0.0.1:8081/v1')
    page.locator('#setting-library_embed_model').fill('nomic-embed-text')
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("!document.querySelector('.settings-modal')")
    kept = page.evaluate("window.__fixture.settings")
    assert kept["library_mode"] == "both" and kept["library_embed_url"] == "http://127.0.0.1:8081/v1" and kept["library_embed_model"] == "nomic-embed-text"
    # A chat without a project has no library.
    page.evaluate("window.__fixture.libraryFolder = ''")
    page.locator('#library-link').click()
    expect(page.locator('#library-rows')).to_contain_text('У этого чата нет проекта')


def test_an_answer_shows_the_passages_it_cites_from_the_library(page):  # noqa: F811
    sources = [
        {"n": 1, "chunk": 11, "doc": "a", "name": "Регламент возвратов.docx", "page": 3, "pages": 12, "heading": "Сроки", "kind": "docx", "source": "",
         "quote": "Возврат принимается в срок не позднее 14 календарных дней с момента получения."},
        {"n": 2, "chunk": 12, "doc": "b", "name": "Договор поставки.pdf", "page": 31, "pages": 48, "heading": "", "kind": "pdf", "source": "",
         "quote": "Расходы на обратную транспортировку несёт поставщик."},
        {"n": 3, "chunk": 13, "doc": "c", "name": "docs.example.com/webhooks", "page": 1, "pages": 1, "heading": "Webhooks", "kind": "url", "source": "https://docs.example.com/webhooks",
         "quote": "A webhook is retried five times."},
    ]
    text = ("Возврат принимается в течение 14 дней [1]. Доставку оплачивает поставщик, если причина — брак [2][1].\n\n"
            "В коде это `rows[1]`, а источника [7] нет. См. также [1, 2].")
    page.evaluate("""([sources, text]) => { const session = window.__fixture.session;
      session.messages = [{ id: 'u1', role: 'user', text: 'Какой срок возврата?', attachments: [], images: [] },
        { id: 'a1', role: 'assistant', complete: true, sources, blocks: [
          { type: 'tool', name: 'library_search', args: { query: 'срок возврата' }, state: 'done', result: '[1] …', call_id: '1' },
          { type: 'content', text }] }];
      session.status = 'idle'; window.__fixture.emit(); }""", [sources, text])
    page.locator('[data-action="session"]').click()
    answer = page.locator('[data-message="a1"]')
    marks = answer.locator('.markdown .source-ref')
    # Each number that is a passage becomes a mark; a number that is none, and code, stay as written.
    expect(marks).to_have_text(['1', '2', '1', '1', '2'])
    assert marks.nth(0).get_attribute('title') == 'Регламент возвратов.docx · стр. 3 · Сроки'
    expect(answer.locator('.markdown code')).to_have_text('rows[1]')
    expect(answer.locator('.markdown')).to_contain_text('источника [7] нет')
    # Under the answer: the passages it cited, and only those.
    listed = answer.locator('.answer-sources .answer-source')
    expect(answer.locator('.answer-sources-title')).to_have_text('Источники')
    expect(listed).to_have_count(2)
    expect(listed.nth(0).locator('strong')).to_have_text('Регламент возвратов.docx · стр. 3 · Сроки')
    expect(listed.nth(0).locator('small')).to_contain_text('«Возврат принимается в срок не позднее 14 календарных дней')
    expect(listed.nth(1).locator('strong')).to_have_text('Договор поставки.pdf · стр. 31')
    # A mark pressed brings its passage into view, lit.
    marks.nth(1).click()
    expect(listed.nth(1)).to_have_class(re.compile(r"\blit\b"))
    expect(listed.nth(0)).not_to_have_class(re.compile(r"\blit\b"))
    # Drawn again (another language, a setting), the marks are there once, not twice.
    setting(page, show_message_time=False)
    expect(marks).to_have_count(5)
    # An answer still being written is left as it is until it ends.
    page.evaluate("() => { const session = window.__fixture.session; session.messages[1].complete = false; session.status = 'running'; window.__fixture.emit(); }")
    expect(answer.locator('.answer-sources')).to_have_count(0)


def test_the_phone_pages_section_shows_the_address_the_code_and_the_phones(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    names = page.eval_on_selector_all('[data-experiment]', "nodes => nodes.map((node) => node.dataset.experiment)")
    assert names[-6:] == ["task_queue", "task_board", "answer_check", "project_library", "phone_page", "web_render"]
    for name in names[-6:]:
        expect(page.locator(f'#toggle-{name}')).not_to_be_checked()  # every one off as it comes
        expect(page.locator(f'[data-experiment="{name}"] .experiment-body')).to_have_count(0)
    # Switched on but not saved: the server follows what is saved, and the section says so.
    page.locator('#toggle-phone_page').check()
    section = page.locator('[data-experiment="phone_page"]')
    expect(section.locator('.phone-save')).to_have_text('Сохрани настройки: страница заработает вместе с ними.')
    expect(section.locator('.phone-qr')).to_have_count(0)
    page.locator('#setting-phone_port').fill('8799')
    for name in ("task_queue", "task_board", "answer_check", "project_library"):
        page.locator(f'#toggle-{name}').check()
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("!document.querySelector('.settings-modal')")
    kept = page.evaluate("window.__fixture.settings")
    assert all(kept[name] is True for name in ("task_queue", "task_board", "answer_check", "project_library", "phone_page")) and kept["phone_port"] == 8799
    expect(page.locator('#tasks-link')).to_be_visible()
    expect(page.locator('#library-link')).to_be_visible()
    # Saved: the address as text and as a QR code; a code only when one is asked for.
    page.evaluate("window.__fixture.phone = { code: '', until: 0, devices: [{ id: 'd1', name: 'Pixel 8', added: 1765100000, seen: 1765150000 }] }")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    expect(section.locator('[data-phone-url]')).to_have_text('http://192.168.1.20:8799/')
    expect(section.locator('.phone-others')).to_have_text('http://10.8.0.2:8799/')
    assert section.locator('svg.phone-qr').get_attribute('viewBox') == '0 0 27 27'  # 21 modules and a quiet zone of three
    assert section.locator('svg.phone-qr path').get_attribute('d').startswith('M3 3h1v1h-1z')
    expect(section.locator('[data-phone-code]')).to_have_count(0)
    section.locator('[data-action="phone-code"]').click()
    expect(section.locator('[data-phone-code]')).to_have_text('417 902')
    expect(section.locator('[data-phone-left]')).to_have_text(re.compile(r"^ещё [45]:\d\d$"))
    # The code's time runs on the page; at its end the section asks the app anew and the code is gone.
    page.evaluate("window.__fixture.phone.until = Date.now() / 1000 + 2")
    section.locator('[data-action="phone-refresh"]').click()
    page.evaluate("window.__fixture.phone.code = ''")
    expect(section.locator('[data-phone-code]')).to_have_count(0, timeout=8000)
    # A phone was let in: the app says so, and its access can be taken back.
    devices = section.locator('.phone-device')
    expect(devices).to_have_count(1)
    expect(devices.locator('strong')).to_have_text('Pixel 8')
    page.evaluate("""() => { const box = window.__fixture.phone; box.devices.push({ id: 'd2', name: 'iPhone', added: 1765160000, seen: 1765160000 });
      window.__fixture.send('phone', { enabled: true, running: true, error: '', port: 8799, addresses: ['http://192.168.1.20:8799/'], url: 'http://192.168.1.20:8799/',
        qr: ['101', '010', '101'], code: '', code_until: 0, view_only: false, devices: box.devices }); }""")
    expect(devices).to_have_count(2)
    devices.nth(0).locator('[data-action="phone-revoke"]').click()
    expect(devices).to_have_count(1)
    expect(devices.locator('strong')).to_have_text('iPhone')
    assert calls(page, 'phone')[-1] == {"action": "revoke", "id": "d1"}
    # None of that marked the settings as changed: they close without a question.
    page.locator('.settings-modal [data-action="close-modal"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    # A server that could not start says why instead of an address.
    page.evaluate("window.__fixture.phoneError = 'Cannot listen on port 8799: in use'")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    expect(section.locator('.check-off')).to_have_text('Cannot listen on port 8799: in use')
