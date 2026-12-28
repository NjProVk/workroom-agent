"""A chat without a project works in a folder the app makes for it in Temp. It is called "Temporary folder" wherever a chat's
folder is named, from the first message on, and never by the name it has on the disk; and it is that chat's alone: a new chat
begun beside it gets another."""
import json
from pathlib import Path

import pytest

from sim_gui.services import export
from sim_gui.services.settings import Settings

NAME = "chat-20261228-021836-96c791"


def test_what_was_taken_for_a_project_is_a_temporary_folder_again(tmp_path):
    """A new chat begun from a temporary one used to make its folder the project of every chat after it."""
    from PySide6.QtCore import QCoreApplication
    from sim_gui.bridge import Bridge, is_temporary
    QCoreApplication.instance() or QCoreApplication([])
    folder, project = tmp_path / "AgentSim" / NAME, tmp_path / "shop"
    folder.mkdir(parents=True)
    project.mkdir()
    assert is_temporary(folder) and not is_temporary(project) and not is_temporary("") and not is_temporary(tmp_path / NAME)
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(project)})
    bridge = Bridge(settings)
    try:
        other, plain = bridge.store.create(str(folder), {}), bridge.store.create(str(project), {})
        for session in (other, plain):
            bridge.store.save(session)
        bridge.store.save_draft(f"new:{folder}", {"text": "Недописанное", "attachments": []})
    finally:
        bridge.close()
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(folder)})
    bridge = Bridge(settings)
    try:
        assert bridge.sessions[other["id"]]["temporary"] is True and "temporary" not in bridge.sessions[plain["id"]]
        assert bridge.settings.values["default_project"] == ""
        assert bridge.store.drafts()["new:"]["text"] == "Недописанное"
    finally:
        bridge.close()


def test_a_saved_chat_names_its_folder_by_what_it_is():
    words = json.loads((Path(__file__).resolve().parents[1] / "sim_gui/frontend/locales/ru.json").read_text(encoding="utf-8"))
    labels = export.labels_from(lambda key: words[key])
    chat = {"id": "a", "title": "Проба", "project": f"C:/Temp/AgentSim/{NAME}", "messages": [], "created": "", "updated": ""}
    rows = dict(export._header({**chat, "temporary": True}, labels))
    assert rows["Проект"] == "Временная папка"
    assert dict(export._header({**chat, "project": "F:/work/shop"}, labels))["Проект"] == "F:/work/shop"


# -- The page ----------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)

FOLDER = f"C:/Users/me/AppData/Local/Temp/AgentSim/{NAME}"
# Where the name on the disk can be seen, or heard: in a text, a field, a tip, a name for a screen reader.
SEEN = """(name) => [...document.querySelectorAll('*')].filter((node) => node.checkVisibility()).flatMap((node) =>
  [...[...node.childNodes].filter((part) => part.nodeType === 3).map((part) => part.data), node.value, node.title, node.getAttribute('aria-label')]
    .filter((text) => String(text ?? '').includes(name)).map((text) => `${node.tagName} ${node.className} ${text}`))"""


@pytest.fixture
def temporary(page):  # noqa: F811
    """The open chat works in a temporary folder; the app tells of it as of any chat, by its path."""
    page.evaluate("(folder) => { const f = window.__fixture; f.session.project = folder; f.session.temporary = true; f.emit(); f.send('session_summary', { ...f.session, messages: undefined }); }", FOLDER)
    page.locator('.session-row[data-id="fixture-session"]').click()
    return page


def test_a_chat_just_begun_is_called_so_at_once(page):  # noqa: F811
    # As after the first message: the chat comes with its first event, and nothing is loaded anew.
    page.evaluate("""(folder) => { const f = window.__fixture; f.send('session_summary', { ...f.session, id: 'fresh', title: 'Только что начатый', project: folder, temporary: true, parent_id: 'fixture-session', messages: undefined }); }""", FOLDER)
    row = page.locator('.session-row[data-id="fresh"]')
    expect(row.locator("small")).to_have_text("Временная папка")
    expect(row.locator(".row-child")).to_be_visible()  # and whose child it is, which came as late


def test_no_screen_shows_the_name_on_the_disk(temporary):
    page = temporary
    page.evaluate("""([folder, name]) => { const f = window.__fixture, row = { id: 'gone', title: 'Удалённый', project: folder, updated: new Date().toISOString(), deleted: new Date().toISOString(), messages: 2 };
      f.trash = { chats: [row], backups: [], days: 30 }; f.settings.locks_enabled = f.settings.task_board = f.settings.task_queue = f.settings.project_library = true; f.send('settings', f.settings);
      f.board = { queue: [], queue_on: true, working: [], waiting: [], done: [{ id: 'fixture-session', title: 'Проба', project: '', branch: '', updated: '' }] };
      f.terminal = { cwd: folder, family: 'powershell', running: null, alive: true, entries: [] };
      const note = { id: 'n1', text: 'Моя заметка', made: '2026-12-01T10:00:00+00:00', everywhere: false, project: name, chat: null };
      window.__fixtureReply = (method, args) => (method === 'notes' ? { result: { note: null, notes: [note, { ...note, id: 'n2', everywhere: true }], total: 2, bookmarks: 0, project: name } } : undefined); }""", [FOLDER, NAME])
    expect(page.locator("#session-subtitle")).to_contain_text("Временная папка")
    expect(page.locator("#header-project")).to_have_text("Временная папка")

    def clean(where):
        assert page.evaluate(SEEN, NAME) == [], where

    def window(action, inside, where):
        page.evaluate("(action) => document.querySelector(`.sidebar [data-action='${action}']`).click()", action)
        expect(page.locator("#modal-root")).to_contain_text(inside)
        clean(where)
        page.keyboard.press("Escape")
        expect(page.locator("#modal-root .modal")).to_have_count(0)

    clean("the chat")
    page.locator("#composer-project").click()
    expect(page.locator("#popover")).to_contain_text("Этот чат")
    clean("the folder menu")
    page.keyboard.press("Escape")
    page.keyboard.press("Control+KeyK")
    page.locator("#search-input, .search-modal input").first.fill("временная папка")  # found by what it is called
    expect(page.locator("#search-results .search-result").first).to_contain_text("Временная папка")
    clean("the search")
    page.keyboard.press("Escape")
    window("trash", "Временная папка", "the trash")
    window("tasks-open-window", "Временная папка", "the tasks")
    window("library-open", "Временная папка", "the library")
    window("bookmarks-open", "Только во временной папке", "the notes")
    page.keyboard.press("Control+Comma")
    page.locator('[data-action="settings-tab"][data-tab="locks"]').click()
    expect(page.locator("#locks-root")).to_contain_text("Закрыто во временной папке")
    clean("the locks")
    page.locator("#locks-tab-secrets").click()
    page.locator('[data-action="secret-find"]').click()
    clean("the secrets")
    page.locator('.settings-modal .modal-header [data-action="close-modal"]').click()
    # The console's own line is what a shell writes, the path it stands in; over it the folder is called by its name here.
    page.keyboard.press("Control+Backquote")
    expect(page.locator(".term-cwd")).to_have_text("Временная папка")
    expect(page.locator(".term-prompt[for]")).to_contain_text(NAME)


def test_a_new_chat_beside_a_temporary_one_gets_a_folder_of_its_own(temporary):
    page = temporary
    asked = "window.__fixture.calls.map((call) => call.method).filter((name) => ['use_folder', 'use_temporary'].includes(name))"
    page.locator('[data-action="new"]').first.click()
    expect(page.locator("#session-topline")).to_be_hidden()
    assert page.evaluate(asked) == ["use_temporary"] and page.evaluate("window.__fixture.settings.default_project") == ""
    # Begun there and left: from a project's chat the new chat goes back to it, not into that project.
    page.locator("#prompt").fill("Недописанное без проекта")
    page.evaluate("() => { const f = window.__fixture; Object.assign(f.session, { project: 'F:/work/atlas', temporary: false }); f.send('session_summary', { ...f.session, messages: undefined }); }")
    page.locator('.session-row[data-id="fixture-session"]').click()
    expect(page.locator("#prompt")).to_have_value("")
    page.locator('[data-action="new"]').first.click()
    expect(page.locator("#prompt")).to_have_value("Недописанное без проекта")
    page.locator("#prompt").fill("")
    page.locator('.session-row[data-id="fixture-session"]').click()
    page.locator('[data-action="new"]').first.click()
    page.wait_for_function("window.__fixture.settings.default_project === 'F:/work/atlas'")
