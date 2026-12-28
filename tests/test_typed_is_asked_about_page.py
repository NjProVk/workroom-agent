"""One rule for every window: what a person has typed is thrown away only at their word, whether it is Esc, the cross or a click
beside the window; a window nobody typed in closes at once. The windows with a text of their own to keep (notes, memory,
instructions, watchers) have their tests beside them."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)

TYPED = "Проверь цены в прайсе"


def link(name):
    return lambda page: page.evaluate("(name) => document.querySelector(`.sidebar [data-action=\"${name}\"]`).click()", name)  # noqa: F811


def item(action):
    def way(page):  # noqa: F811
        page.locator('.session-row[data-id="fixture-session"]').click(button="right")
        page.locator(f'#popover [data-action="{action}"]').click()
    return way


def queue(page):  # noqa: F811
    link("tasks-open-window")(page)
    page.locator('[data-action="queue-new"]').click()


# The window: how it is opened, the field, the window itself.
WINDOWS = {
    "a chat's name": (item("session-edit"), "#session-name", ".compact-modal"),
    "a chat's description": (item("session-edit"), "#session-description", ".compact-modal"),
    "a workspace": (link("workspace-edit"), "#workspace-name", ".compact-modal"),
    "a task of the queue": (queue, "#queue-text", ".tasks-modal"),
    "a page for the library": (link("library-open"), "#library-url", ".library-modal"),
    "a project's check": (item("check-open"), "#check-commands", ".check-modal"),
    "the task of a run": (link("schemes-open"), "#scheme-task", ".schemes-modal"),
}
WAYS = {"Esc": lambda page, box: page.keyboard.press("Escape"),
        "the cross": lambda page, box: box.locator('header .icon-button[data-action$="close-modal"], .modal-header .icon-button[data-action$="-close"]').last.click(),
        "beside": lambda page, box: page.mouse.click(4, 400)}


def ready(page):  # noqa: F811
    page.evaluate("""() => { const f = window.__fixture; Object.assign(f.settings, { task_queue: true, project_library: true }); f.send('settings', f.settings); }""")
    page.locator('.session-row[data-id="fixture-session"]').click()


@pytest.mark.parametrize("name", WINDOWS)
def test_what_is_typed_in_a_window_is_lost_only_at_a_word(page, name):  # noqa: F811
    ready(page)
    open_it, field, window = WINDOWS[name]
    box, question = page.locator(window), page.locator(".settings-confirm")
    for way, close in WAYS.items():
        if way == "beside" and name == "the task of a run":
            continue  # a window of work never closes from beside it
        # Nothing typed, or typed and taken back: nothing to ask about.
        open_it(page)
        at = page.locator(field)
        was = at.input_value()
        at.fill(TYPED)
        at.fill(was)
        close(page, box)
        expect(box).to_have_count(0)
        expect(question).to_have_count(0)
        # Typed: asked, and at "no" everything stays, the caret too.
        open_it(page)
        at.fill(TYPED)
        close(page, box)
        expect(question).to_have_count(1)
        expect(question).to_contain_text("Набранный здесь текст не сохранён")
        page.keyboard.press("Escape")
        expect(question).to_have_count(0)
        expect(at).to_have_value(TYPED)
        if way != "the cross":  # it has the focus of whoever pressed it
            expect(at).to_be_focused()
        close(page, box)
        question.locator("button", has_text="Закрыть без сохранения").click()
        expect(box).to_have_count(0)


def test_the_question_of_a_check_stands_over_it_and_keeps_the_keyboard(page):  # noqa: F811
    """Its window lies over Settings, so the question belongs in it, and Tab goes round its two buttons."""
    ready(page)
    page.keyboard.press("Control+Comma")
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    page.locator('#settings-main [data-action="check-add"]').click()
    page.locator("#check-commands").fill("pytest -q")
    page.keyboard.press("Escape")
    question = page.locator("#check-sheet .settings-confirm")
    expect(question.locator('[data-confirm="no"]')).to_be_focused()
    for _ in range(3):
        page.keyboard.press("Tab")
        assert page.evaluate("!!document.activeElement.closest('#check-sheet .settings-confirm')")
    question.locator('[data-confirm="yes"]').click()
    expect(page.locator("#check-sheet")).to_have_count(0)
    expect(page.locator(".settings-modal")).to_be_visible()  # the window under it stays


def test_a_task_begun_is_not_replaced_by_another(page):  # noqa: F811
    ready(page)
    page.evaluate("() => { const f = window.__fixture; f.settings.task_board = true; f.send('settings', f.settings); f.board = { queue: [], queue_on: true, working: [], waiting: [], done: [{ id: 'fixture-session', title: 'Готовый чат', project: 'atlas' }] }; }")
    link("tasks-open-window")(page)
    page.locator('[data-action="tasks-tab"][data-tab="queue"]').click()
    page.locator('[data-action="queue-new"]').click()
    page.locator("#queue-text").fill("Первая задача")
    page.locator('[data-action="queue-save"]').click()
    page.locator('[data-action="queue-new"]').click()
    page.locator("#queue-text").fill(TYPED)
    # Another task's pencil.
    page.locator('.queue-row [data-action="queue-edit"].icon-button').click()
    page.locator('.settings-confirm [data-confirm="no"]').click()
    expect(page.locator("#queue-text")).to_have_value(TYPED)
    # The board's own "new task" comes back to the one begun; a chat of the board is asked about.
    page.locator('[data-action="tasks-tab"][data-tab="board"]').click()
    page.locator('#board [data-action="queue-new"]').click()
    expect(page.locator("#queue-text")).to_have_value(TYPED)
    page.locator('[data-action="tasks-tab"][data-tab="board"]').click()
    page.locator('.board-card[data-action="tasks-open"]').click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(page.locator(".tasks-modal")).to_have_count(0)


def test_the_task_of_a_run_stays_while_the_window_is_drawn_anew(page):  # noqa: F811
    ready(page)
    link("schemes-open")(page)
    task = page.locator("#scheme-task")
    task.fill(TYPED)
    for press in ('[data-action="scheme-save"]', '[data-action="scheme-maximize"]', '[data-action="scheme-new"][data-kind="empty"]'):
        page.locator(press).click()
        expect(task).to_have_value(TYPED)
    # With the scheme changed too: "Save and close" keeps the scheme, and the task is still asked about.
    page.locator('[data-scheme-field="name"]').first.fill("Сверка")
    page.keyboard.press("Escape")
    question = page.locator(".schemes-modal .settings-confirm")
    question.locator('[data-action="scheme-close-save"]').click()
    expect(question).to_contain_text("Набранный здесь текст не сохранён")
    question.locator('[data-action="scheme-close-keep"]').click()
    expect(task).to_have_value(TYPED)
    page.locator('[data-action="scheme-run"]').click()
    expect(task).to_have_value("")  # begun: nothing is left to lose
    page.keyboard.press("Escape")
    expect(page.locator(".schemes-modal")).to_have_count(0)


def test_what_is_typed_in_settings_beside_the_settings(page):  # noqa: F811
    """A theme pasted, a new profile's name, a skill's address: no settings, each with a button of its own."""
    page.keyboard.press("Control+Comma")
    question = page.locator(".settings-confirm")
    page.locator('[data-action="settings-tab"][data-tab="profiles"]').click()
    page.locator("#profile-new-name").fill("Дома")
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator("#theme-paste").fill('{"name": "Моя"')
    page.locator("#theme-follow-system").click()  # the page is drawn anew
    expect(page.locator("#theme-paste")).to_have_value('{"name": "Моя"')
    page.locator('[data-action="settings-tab"][data-tab="profiles"]').click()
    expect(page.locator("#profile-new-name")).to_have_value("Дома")
    # Save keeps the settings, and the window stays with what is not one.
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator("#toasts")).to_contain_text("Настройки сохранены")
    expect(page.locator("#profile-new-name")).to_have_value("Дома")
    page.keyboard.press("Escape")
    expect(question).to_contain_text("Набранный здесь текст не сохранён")
    page.keyboard.press("Escape")
    # Used, it is nothing to lose any more; what is typed on the other page still is.
    page.locator('[data-action="profile-save"]').click()
    expect(page.locator(".profile-row")).to_contain_text("Дома")
    expect(page.locator("#profile-new-name")).to_have_value("")
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator("#theme-paste").fill("")
    page.keyboard.press("Escape")
    expect(page.locator(".settings-modal")).to_have_count(0)


def test_the_app_itself_asks_before_another_window(page):  # noqa: F811
    """The tray's "Settings" while something is typed in the window that is open."""
    ready(page)
    link("instructions")(page)
    page.locator("#instructions-text").fill(TYPED)
    page.evaluate("() => window.__fixture.send('page_command', { action: 'settings', tab: 'tray' })")
    page.locator('.settings-confirm [data-confirm="no"]').click()
    expect(page.locator("#instructions-text")).to_have_value(TYPED)
    page.evaluate("() => window.__fixture.send('page_command', { action: 'settings', tab: 'tray' })")
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(page.locator('.settings-modal [data-tab="tray"]')).to_have_class("active")


@pytest.mark.parametrize("way", ["Esc", "skip"])
def test_a_key_typed_in_the_first_run_is_asked_about(page, way):  # noqa: F811
    page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    page.reload()
    page.wait_for_function("window.agentSimReady === true")
    leave = (lambda: page.keyboard.press("Escape")) if way == "Esc" else page.locator('[data-action="setup-skip"]').click
    page.locator('[data-action="setup-next"]').click()
    page.locator('[data-action="setup-cloud"][data-id="openrouter"]').click()
    page.locator('[data-setup="key"]').fill("good-key")
    leave()
    page.locator('.settings-confirm [data-confirm="no"]').click()
    expect(page.locator('[data-setup="key"]')).to_have_value("good-key")
    leave()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(page.locator(".setup-modal")).to_have_count(0)
    assert page.evaluate("window.__fixture.settings.setup_done") is True and not page.evaluate("window.__fixture.settings.has_api_key")
