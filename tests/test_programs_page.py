"""Settings -> Bug bounty in the page (sim_gui/frontend/programs.js), its requests answered by the app's own
code: what is typed becomes a program, a mistake is shown at its line, an address is tried, a chat at work is
never left without its limits unasked, the journal is read."""
from __future__ import annotations

import json
import re

import pytest

from test_frontend import page  # noqa: F401 (fixture)
from playwright.sync_api import expect
from sim_gui.program_page import ProgramPage
from sim_gui.services.program_log import Journal
from test_program_hub import app, program, started  # noqa: F401 (fixture)
from test_program_page import ask  # noqa: F401 (fixture)


@pytest.fixture
def tab(page, app, ask):  # noqa: F811
    """The page over the real programs of a data folder of its own; its folder question answers with the shop's."""
    def answer(method, args):
        told = ask(method, **json.loads(args))
        failed = isinstance(told, dict) and set(told) == {"error"}
        return json.dumps({"error": told["error"], "result": None} if failed else {"error": None, "result": told})
    page.expose_function("fixtureAnswer", answer)
    page.evaluate("""([names, folder]) => { const f = window.__fixture; window.fixtureAnswers = names; window.fixtureFolder = folder;
      f.settings.default_project = ''; f.send('settings', f.settings); }""", [[*ProgramPage.METHODS, "scheme_stop"], str(app.shop)])
    page.app = app
    return page


def open_bounty(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="bounty"]').click()
    root = page.locator('#bounty-root')
    expect(root.locator('.bounty-mode')).to_be_visible()
    return root


def rows(app):  # noqa: F811
    return app.program_hub.programs.rows


def until(page, holds):  # noqa: F811
    """What a press led to in the app itself, a moment later."""
    for _ in range(100):
        if holds():
            return
        page.wait_for_timeout(50)
    raise AssertionError("it never came")


def flows(field, value):  # noqa: F811
    """Which way a field reads with this in it."""
    field.fill(value)
    return field.evaluate("(node) => getComputedStyle(node).direction")


# Programs ------------------------------------------------------------------------------------------------------
def test_words_read_their_own_way_and_addresses_from_left_to_right(tab):
    tab.evaluate("() => { const f = window.__fixture; f.settings.language = 'ar'; f.send('settings', f.settings); }")
    root = open_bounty(tab)
    root.locator('#bounty-new').click()
    arabic, latin = '\u0645\u062a\u062c\u0631 (1).', 'No load tests (1).'
    for name in ('name', 'forbidden', 'contacts'):
        field = root.locator(f'#bounty-{name}')
        if name == 'contacts':
            root.locator('.bounty-more summary').click()
        assert (flows(field, arabic), flows(field, latin)) == ('rtl', 'ltr'), name
    for name in ('link', 'headers', 'user_agent', 'targets', 'exclusions', 'addresses'):
        assert flows(root.locator(f'#bounty-{name}'), 'https://shop.test/ (1).') == 'ltr' and flows(root.locator(f'#bounty-{name}'), arabic) == 'ltr', name


def test_a_program_is_made_in_the_page_and_switched_on_with_the_users_word(tab):
    root = open_bounty(tab)
    expect(root).to_contain_text('Программ пока нет')
    root.locator('#bounty-new').click()
    expect(tab.locator('#bounty-heading')).to_be_focused()
    root.locator('#bounty-name').fill('Example Shop')
    root.locator('#bounty-platform').select_option('hackerone')
    root.locator('#bounty-folder').click()
    expect(root.locator('.bounty-chip bdi')).to_have_text(str(tab.app.shop))
    root.locator('#bounty-targets').fill('shop.test\n*.shop.test   # every subdomain')
    root.locator('#bounty-exclusions').fill('admin.shop.test')
    root.locator('#bounty-headers').fill('X-Bug-Bounty: me')
    root.locator('[data-action="bounty-save"]').click()
    row = root.locator('.bounty-row')
    expect(row).to_contain_text('Example Shop')
    expect(row).to_contain_text('HackerOne')
    (kept,) = rows(tab.app)
    assert kept["targets"][1] == {"rule": "*.shop.test", "note": "every subdomain"} and kept["headers"] == [{"name": "X-Bug-Bounty", "value": "me"}]
    # New and off: it says so, and counts nothing it does not hold.
    expect(row).to_contain_text('Выключена')
    row.locator('[data-bounty-switch]').click()
    question = tab.locator('.settings-confirm-box')
    expect(question).to_contain_text('Тебе разрешено проверять эти цели?')
    question.locator('[data-confirm="no"]').click()
    expect(row.locator('[data-bounty-switch]')).not_to_be_checked()
    assert rows(tab.app)[0]["enabled"] is False
    row.locator('[data-bounty-switch]').click()
    tab.locator('.settings-confirm-box [data-confirm="yes"]').click()
    expect(row.locator('[data-bounty-switch]')).to_be_checked()
    expect(row).to_contain_text('2 цели · 1 исключение · 75 вспомогательных · до 5 в секунду на хост')
    # The mode itself is a switch of its own: off, no program holds anything, and the page says it.
    expect(root).to_contain_text('Режим выключен')
    root.locator('#bounty-mode').click()
    expect(root).not_to_contain_text('Режим выключен')
    assert tab.app.program_hub.on() is True and rows(tab.app)[0]["enabled"] is True


def test_a_mistake_is_shown_at_its_line_and_the_text_stays(tab):
    root = open_bounty(tab)
    root.locator('#bounty-new').click()
    root.locator('[data-action="bounty-save"]').click()
    expect(root.locator('#bounty-name-wrong')).to_have_text('Дай программе название.')
    expect(root.locator('#bounty-name')).to_be_focused()
    root.locator('#bounty-name').fill('Shop')
    root.locator('#bounty-folder').click()
    root.locator('#bounty-targets').fill('shop.test\n\nnot an address\n*.shop.test')
    root.locator('[data-action="bounty-save"]').click()
    expect(root.locator('#bounty-targets-wrong')).to_have_text('Строка 3. Это не адрес: not an address')
    field = root.locator('#bounty-targets')
    expect(field).to_have_attribute('aria-invalid', 'true')
    expect(field).to_have_value('shop.test\n\nnot an address\n*.shop.test')
    assert field.evaluate("node => node.value.slice(node.selectionStart, node.selectionEnd)") == "not an address"
    assert rows(tab.app) == []
    field.fill('shop.test')
    root.locator('[data-action="bounty-save"]').click()
    expect(root.locator('.bounty-row')).to_contain_text('Shop')


def test_a_program_opens_as_it_was_written_and_is_changed(tab):
    program(tab.app, targets=[{"rule": "shop.test", "note": ""}, {"rule": "*.shop.test", "note": "every subdomain"}], rate=2, automation="allowed",
            machines=[{"id": "", "name": "kali-vps"}])
    tab.app.devices.known = lambda: [{"id": "m-1", "name": "mac-mini", "system": "macOS 15", "online": True}]
    root = open_bounty(tab)
    root.locator('[data-action="bounty-edit"]').click()
    expect(root.locator('#bounty-targets')).to_have_value('shop.test\n*.shop.test   # every subdomain')
    expect(root.locator('#bounty-rate')).to_have_value('2')
    expect(root.locator('#bounty-automation')).to_have_value('allowed')
    # This computer, the devices of the "Devices" tab, and one the program was given by its name alone. A new one is added there.
    expect(root.locator('.bounty-machine')).to_have_count(3)
    expect(root.locator('.bounty-machine', has_text='mac-mini')).to_contain_text('macOS 15')
    expect(root.locator('[data-action="bounty-devices"]')).to_be_visible()
    root.locator('[data-bounty-machine="mac-mini"]').check()
    root.locator('[data-bounty-machine="kali-vps"]').uncheck()
    root.locator('#bounty-automation').select_option('forbidden')
    expect(root.locator('#bounty-automation-help')).to_contain_text('Сканеры получат отказ')
    root.locator('#bounty-rate').fill('0')
    root.locator('[data-action="bounty-save"]').click()
    expect(root.locator('.wrong')).to_contain_text('числа в своих пределах')
    root.locator('#bounty-rate').fill('3')
    root.locator('[data-action="bounty-save"]').click()
    expect(root.locator('.bounty-row')).to_be_visible()
    (kept,) = rows(tab.app)
    assert kept["machines"] == [{"id": "m-1", "name": "mac-mini"}] and kept["rate"] == 3 and kept["automation"] == "forbidden" and kept["enabled"] is True


def test_fields_side_by_side_are_of_one_height_whatever_is_in_them(tab):
    program(tab.app)
    root = open_bounty(tab)
    root.locator('[data-action="bounty-edit"]').click()
    size = lambda key: root.locator(f'#bounty-{key}').evaluate("node => { const box = node.closest('.inline-select') || node; const r = box.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.height)]; }")  # noqa: E731
    for one, other in (("name", "platform"), ("automation", "proxy"), ("headers", "user_agent"), ("rate", "parallel")):
        assert size(one) == size(other), (one, other)
    # One of them grows with its lines, and the other keeps up.
    before = size("headers")[1]
    root.locator('#bounty-headers').fill('X-One: 1\nX-Two: 2\nX-Three: 3\nX-Four: 4\nX-Five: 5')
    assert size("headers")[1] > before and size("headers") == size("user_agent")
    root.locator('#bounty-user_agent').fill('Mozilla/5.0 (Windows NT 10.0; Win64; x64)\nAppleWebKit/537.36 (KHTML, like Gecko)\nmy-handle (bug bounty)')
    root.locator('[data-action="bounty-save"]').click()
    expect(root.locator('.bounty-row')).to_be_visible()
    assert rows(tab.app)[0]["user_agent"] == "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) my-handle (bug bounty)"


def test_what_is_typed_in_a_program_is_not_lost_with_the_window(tab):
    program(tab.app)
    root = open_bounty(tab)
    root.locator('[data-action="bounty-edit"]').click()
    # Opened and left as it was: nothing to ask about.
    tab.keyboard.press('Escape')
    expect(tab.locator('.settings-modal')).to_have_count(0)
    root = open_bounty(tab)
    root.locator('[data-action="bounty-edit"]').click()
    root.locator('#bounty-targets').fill('shop.test\n*.com')
    # Another page of Settings and back: the text is there.
    tab.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    tab.locator('[data-action="settings-tab"][data-tab="bounty"]').click()
    expect(root.locator('#bounty-targets')).to_have_value('shop.test\n*.com')
    tab.keyboard.press('Escape')
    question = tab.locator('.settings-confirm')
    expect(question).to_be_visible()
    # Kept with the window's own button, from any page: a mistake opens the program at its place.
    question.locator('[data-action="settings-keep"]').click()
    tab.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    tab.locator('#save-settings').click()
    expect(root.locator('#bounty-targets-wrong')).to_contain_text('Строка 2. Слишком широко')
    expect(tab.locator('.settings-modal')).to_have_count(1)
    root.locator('#bounty-targets').fill('shop.test\napi.shop.test')
    tab.locator('#save-settings').click()
    expect(tab.locator('.settings-modal')).to_have_count(0)
    assert [row["rule"] for row in rows(tab.app)[0]["targets"]] == ["shop.test", "api.shop.test"]
    # The way back to the list asks as well; Cancel gives up what was typed, as for every other field.
    root = open_bounty(tab)
    root.locator('[data-action="bounty-edit"]').click()
    root.locator('#bounty-name').fill('Another')
    root.locator('.bounty-back').click()
    tab.locator('.settings-confirm-box [data-confirm="no"]').click()
    expect(root.locator('#bounty-name')).to_have_value('Another')
    tab.locator('.settings-footer [data-action="settings-discard"]').click()
    expect(tab.locator('.settings-modal')).to_have_count(0)
    assert rows(tab.app)[0]["name"] == "Shop"


def test_the_ready_helpers_go_on_and_off_by_groups_and_open_as_a_list(tab):
    root = open_bounty(tab)
    root.locator('#bounty-new').click()
    packages, signin = root.locator('#bounty-group-packages'), root.locator('#bounty-group-signin')
    expect(packages).to_have_attribute('aria-pressed', 'true')
    expect(signin).to_have_attribute('aria-pressed', 'false')
    packages.click()
    expect(packages).to_have_attribute('aria-pressed', 'false')
    expect(packages).to_be_focused()
    signin.click()
    expect(signin).to_have_attribute('aria-pressed', 'true')
    root.locator('#bounty-helpers-all').click()
    whole = root.locator('#bounty-helpers')
    text = whole.input_value()
    assert "pypi.org" not in text and "accounts.google.com" in text
    whole.fill(text + "\nmy.docs.example   # ours")
    root.locator('#bounty-helpers-all').click()
    expect(root.locator('#bounty-helpers-all')).to_contain_text('+1')
    root.locator('#bounty-name').fill('Shop')
    root.locator('#bounty-folder').click()
    root.locator('#bounty-targets').fill('shop.test')
    root.locator('[data-action="bounty-save"]').click()
    expect(root.locator('.bounty-row')).to_be_visible()
    helpers = {row["rule"]: row for row in rows(tab.app)[0]["helpers"]}
    assert "pypi.org" not in helpers and helpers["accounts.google.com"]["group"] == "signin" and helpers["my.docs.example"]["note"] == "ours"


def test_an_address_is_tried_against_the_rules_and_the_line_is_named(tab):
    program(tab.app, targets=["shop.test", "*.shop.test"], exclusions=["admin.shop.test"])
    root = open_bounty(tab)
    line, verdict = root.locator('#bounty-try'), root.locator('#bounty-verdict')
    for address, told in (("https://shop.test/cart", "Можно. Это цель, строка shop.test."), ("api.admin.shop.test", "Нельзя. Исключение, строка admin.shop.test. Она сильнее цели *.shop.test."),
                          ("pypi.org", "Только читать. Вспомогательный адрес, строка pypi.org: только GET и HEAD."), ("other.test", "Нельзя. Ни одна строка программы его не называет."),
                          ("169.254.169.254", "Нельзя. Служебный адрес, он закрыт всегда."), ("not an address", "Нельзя. Это не похоже на адрес.")):
        line.fill(address)
        line.press('Enter')
        expect(verdict).to_have_text(told)
    expect(verdict).to_have_attribute('role', 'status')


def test_switching_off_over_a_chat_at_work_asks_what_becomes_of_it(tab):
    row = program(tab.app)
    session, engine = started(tab.app, tab.app.shop, title="Parser")
    session["status"] = "running"
    root = open_bounty(tab)
    switch = root.locator('.bounty-row [data-bounty-switch]')
    switch.click()
    question = tab.locator('.settings-confirm-box')
    expect(question).to_contain_text('Без программы они пойдут дальше без всяких рамок: Parser.')
    tab.keyboard.press('Escape')  # no answer: everything stays
    expect(question).to_have_count(0)
    expect(switch).to_be_checked()
    assert rows(tab.app)[0]["enabled"] is True and not engine.stopped
    switch.click()
    question.locator('[data-choice="keep"]').click()
    expect(switch).not_to_be_checked()
    assert rows(tab.app)[0]["enabled"] is False and not engine.stopped
    # Its engine still goes out by the program's ports, so the program may come back over it at once.
    switch.click()
    expect(switch).to_be_checked()
    assert rows(tab.app)[0]["enabled"] is True and rows(tab.app)[0]["id"] == row["id"]


def test_a_program_does_not_come_over_a_chat_already_at_work_without_it(tab):
    session, _engine = started(tab.app, tab.app.shop, title="Parser")
    session["status"] = "running"
    program(tab.app, on=False)
    tab.app.program_hub.set_mode(True)
    root = open_bounty(tab)
    switch = root.locator('.bounty-row [data-bounty-switch]')
    switch.click()
    tab.locator('.settings-confirm-box [data-confirm="yes"]').click()
    expect(tab.locator('.toast')).to_contain_text('Чаты этой папки сейчас работают: Parser')
    expect(switch).not_to_be_checked()
    session["status"] = "idle"
    switch.click()
    tab.locator('.settings-confirm-box [data-confirm="yes"]').click()
    expect(switch).to_be_checked()


def test_a_program_is_deleted_after_a_question(tab):
    program(tab.app)
    root = open_bounty(tab)
    root.locator('[data-action="bounty-remove"]').click()
    expect(tab.locator('.settings-confirm-box')).to_contain_text('Журнал и находки останутся на диске')
    tab.locator('.settings-confirm-box [data-confirm="yes"]').click()
    expect(root).to_contain_text('Программ пока нет')
    assert rows(tab.app) == []


def test_a_program_that_cannot_be_read_says_what_is_wrong(tab):
    program(tab.app)
    programs = tab.app.program_hub.programs
    kept = json.loads(programs.path.read_text("utf-8"))
    kept["programs"][0]["targets"].append({"rule": "not an address", "note": ""})  # changed by hand, and a field lost
    del kept["programs"][0]["machines"]
    programs.path.write_text(json.dumps(kept), "utf-8")
    programs.load()
    root = open_bounty(tab)
    expect(root.locator('.bounty-trouble')).to_have_text('Не пропускает ничего: Это не адрес: not an address')
    root.locator('[data-action="bounty-edit"]').click()
    expect(root.locator('.notice-block')).to_contain_text('Не пропускает ничего')


def test_a_broken_file_closes_everything_and_gives_the_copy_back(tab):
    program(tab.app)
    programs = tab.app.program_hub.programs
    tab.app.program_hub.save({**rows(tab.app)[0], "name": "Shop, changed"})  # a copy is kept of what was before
    programs.path.write_text("{", "utf-8")
    programs.load()
    root = open_bounty(tab)
    expect(root.locator('.bounty-broken')).to_contain_text('закрыто всё')
    root.locator('[data-action="bounty-restore"]').click()
    expect(root.locator('.bounty-broken')).to_have_count(0)
    expect(root.locator('.bounty-row')).to_contain_text('Shop')


def test_the_parts_of_the_page_go_by_the_arrows(tab):
    program(tab.app)
    root = open_bounty(tab)
    first = root.locator('#bounty-tab-programs')
    first.focus()
    tab.keyboard.press('ArrowRight')
    expect(root.locator('#bounty-tab-journal')).to_be_focused()
    expect(root.locator('#bounty-tab-journal')).to_have_attribute('aria-selected', 'true')
    tab.keyboard.press('End')
    expect(root.locator('#bounty-tab-where')).to_be_focused()
    expect(root.locator('.holds')).to_contain_text('Команды мимо прокси')
    tab.keyboard.press('Home')
    expect(first).to_be_focused()


# The schemes of a program ---------------------------------------------------------------------------------------------
def test_a_scheme_at_work_is_stopped_and_opened_from_its_program(tab):
    program(tab.app)
    scheme = {"id": "s1", "name": "Проверка входа", "project": str(tab.app.shop), "blocks": [
        {"id": "a", "name": "Разведка", "prompt": "look", "start": True}, {"id": "b", "name": "Проверка", "prompt": "check"}, {"id": "c", "name": "Отчёт", "prompt": "report"}],
        "links": [{"from": "a", "to": "b", "condition": ""}, {"from": "b", "to": "a", "condition": "found"}, {"from": "b", "to": "c", "condition": ""}]}
    tab.app.schemes.save(scheme)
    tab.app.schemes.start("s1", "Look at the login")
    root = open_bounty(tab)
    root.locator('[data-action="bounty-edit"]').click()
    line = root.locator('#bounty-schemes .bounty-scheme')
    expect(line).to_contain_text('Проверка входа')
    expect(line).to_contain_text('Петля')
    expect(line.locator('.bounty-flow b')).to_have_text('РазведкаПроверка')
    line.locator('[data-action="bounty-scheme-stop"]').click()
    expect(line.locator('[data-action="bounty-scheme-stop"]')).to_have_count(0)
    assert [run["status"] for run in tab.app.schemes.runs.values()] == ["stopped"]


def test_a_scheme_of_the_program_opens_in_its_own_window(tab):
    program(tab.app)
    for number, name in enumerate(("Первая", "Вторая"), 1):
        tab.app.schemes.save({"id": f"s{number}", "name": name, "project": str(tab.app.shop), "blocks": [{"id": "a", "name": "Шаг", "prompt": "do", "start": True}], "links": []})
    tab.evaluate("window.fixtureAnswers.push('schemes')")
    root = open_bounty(tab)
    root.locator('[data-action="bounty-edit"]').click()
    root.locator('#bounty-name').fill('Another')
    second = root.locator('.bounty-scheme', has_text='Вторая').locator('[data-action="bounty-scheme-open"]')
    second.click()
    # The other window takes this one's place: what was typed is asked about first.
    tab.locator('.settings-confirm-box [data-confirm="no"]').click()
    expect(root.locator('#bounty-name')).to_have_value('Another')
    second.click()
    tab.locator('.settings-confirm-box [data-confirm="yes"]').click()
    expect(tab.locator('.schemes-modal')).to_be_visible()
    expect(tab.locator('.settings-modal')).to_have_count(0)
    expect(tab.locator('[data-scheme-field="name"]')).to_have_value('Вторая')


# The journal --------------------------------------------------------------------------------------------------------------
def written(app, row):  # noqa: F811
    """A journal with what the page has to tell apart."""
    journal = app.program_hub.desk.journal(row["id"])
    assert isinstance(journal, Journal)
    base = {"chat": "c1", "title": "Проверка входа", "who": "agent", "tool": "http_request", "method": "GET", "kind": "target"}
    for line in ({"target": "https://shop.test/login", "result": "200", "rule": "shop.test"},
                 {"target": "https://admin.shop.test/", "result": "refused", "note": "excluded", "rule": "admin.shop.test"},
                 {"chat": "c2", "title": "Порты", "who": "subagent: Scout", "tool": "run_command", "method": "", "machine": "kali-vps", "target": "203.0.113.7:443", "result": "the user allowed it"},
                 {"chat": "c3", "title": "", "who": "scheme: Проверка", "run": "abcd1234", "scheme": "Петля входа", "round": 2, "target": "https://other.test/", "result": "refused"}):
        journal.add(**{**base, **line})
    return journal


def test_the_journal_says_who_went_where_and_what_came_of_it(tab):
    written(tab.app, program(tab.app))
    root = open_bounty(tab)
    root.locator('#bounty-tab-journal').click()
    lines = root.locator('.bounty-table tbody tr')
    expect(lines).to_have_count(4)
    # The newest first; the words are the reader's, whatever the journal keeps.
    expect(lines.nth(0)).to_contain_text('Проверка')
    expect(lines.nth(0)).to_contain_text('круг 2')
    expect(lines.nth(0)).to_contain_text('вне программы')
    expect(lines.nth(1)).to_contain_text('субагент Scout')
    expect(lines.nth(1)).to_contain_text('kali-vps')
    expect(lines.nth(1)).to_contain_text('ты разрешил')
    expect(lines.nth(2)).to_contain_text('исключение')
    expect(lines.nth(3)).to_contain_text('200')
    expect(root.locator('.bounty-foot')).to_contain_text('4 строки. Цепочка цела')
    root.locator('#bounty-log-only').select_option('refused')
    expect(lines).to_have_count(2)
    root.locator('#bounty-log-only').select_option('')
    root.locator('#bounty-log-whose').select_option('chat:c2')
    expect(lines).to_have_count(1)
    root.locator('#bounty-log-whose').select_option('')
    root.locator('#bounty-log-text').fill('admin.shop')
    expect(lines).to_have_count(1)
    expect(root.locator('#bounty-log-text')).to_be_focused()
    root.locator('#bounty-log-text').fill('nothing like this')
    expect(root.locator('#bounty-log')).to_contain_text('Ничего не найдено')


def test_a_long_journal_is_read_by_parts_and_a_change_of_it_is_told(tab):
    row = program(tab.app)
    journal = tab.app.program_hub.desk.journal(row["id"])
    for number in range(230):
        journal.add(chat="c1", title="Порты", who="agent", tool="http_request", method="GET", target=f"https://shop.test/{number}", result="200")
    root = open_bounty(tab)
    root.locator('#bounty-tab-journal').click()
    lines = root.locator('.bounty-table tbody tr')
    expect(lines).to_have_count(200)
    root.locator('[data-action="bounty-log-more"]').click()
    expect(lines).to_have_count(230)
    expect(root.locator('[data-action="bounty-log-more"]')).to_have_count(0)
    # A line changed in the file by hand: the page says from where.
    path = journal.path
    text = path.read_text("utf-8").splitlines()
    text[9] = text[9].replace("https://shop.test/9", "https://shop.test/nothing")
    path.write_text("\n".join(text) + "\n", "utf-8")
    root.locator('#bounty-tab-programs').click()
    root.locator('#bounty-tab-journal').click()
    expect(root.locator('.bounty-foot')).to_contain_text(re.compile(r'Цепочка нарушена со строки 1\d'))


def test_the_journal_of_a_program_no_chat_of_which_went_anywhere(tab):
    program(tab.app)
    root = open_bounty(tab)
    root.locator('#bounty-tab-journal').click()
    expect(root.locator('#bounty-log')).to_contain_text('Журнал пуст')


# A chat under a program --------------------------------------------------------------------------------------------------
@pytest.fixture
def talk(tab):
    """The page's chat is a chat of the program's folder in the app as well, in the middle of an answer."""
    shop = program(tab.app, targets=["shop.test", "*.shop.test"], exclusions=["admin.shop.test"], platform="hackerone", link="https://hackerone.com/shop",
                   machines=[{"id": "", "name": "kali-vps"}], addresses=[{"rule": "198.51.100.23", "note": "kali-vps"}])
    session, _engine = started(tab.app, tab.app.shop, title="Orders")
    tab.app.sessions["fixture-session"] = tab.app.sessions.pop(session["id"])
    desk = tab.app.program_hub.desk
    desk.seats["fixture-session"] = desk.seats.pop(session["id"])
    session["id"] = desk.seats["fixture-session"].chat = "fixture-session"
    tab.session, tab.shop = session, shop
    return tab


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#session-topline')).to_be_visible()


def refusal(page, *rows, complete=True, after=True):  # noqa: F811
    """The answer of the open chat with a notice of refusals among its blocks."""
    page.evaluate("""([rows, complete, after, program]) => { const s = window.__fixture.session; s.status = complete ? 'idle' : 'running';
      s.messages = [{ id: 'u', role: 'user', text: 'Look at the cart', attachments: [] }, { id: 'a', role: 'assistant', complete, blocks: [
        { type: 'tool', name: 'browser_navigate', args: { url: 'https://shop.test/cart' }, state: 'done', result: 'ok' },
        { type: 'notice', key: 'programRefused', text: rows.map((row) => row.address).join(', '), detail: rows.map((row) => row.address).join(', '), params: { program, rows } },
        { type: 'tool', name: 'http_request', args: { url: 'https://shop.test/' }, state: 'done', result: '200' },
        ...(after ? [{ type: 'content', text: 'Everything is fine there.' }] : [])] }];
      window.__fixture.emit(); }""", [[{"kind": "outside", "rule": "", "detail": "", "tool": "browser_navigate", "who": "agent", "machine": "", "count": 1, **row} for row in rows], complete, after, page.shop["id"]])


def test_a_chat_under_a_program_wears_its_badge(talk):
    open_chat(talk)
    badge = talk.locator('#program-badge')
    expect(badge).to_be_visible()
    expect(badge).to_have_text('Shop')
    # From another machine: named in the badge as soon as the app says so.
    talk.app.program_hub.desk.seats["fixture-session"].machine = "kali-vps"
    talk.evaluate("window.__fixture.send('programs', { on: true, chat: 'fixture-session' })")
    expect(badge).to_have_text('Shopkali-vps')
    # The mode switched off: the chat is a chat like any other.
    talk.app.program_hub.set_mode(False)
    talk.evaluate("window.__fixture.send('programs', { on: false })")
    expect(badge).to_be_hidden()


def test_a_chat_to_come_shows_whose_rules_it_will_work_by(tab):
    program(tab.app)
    choose = "(folder) => { const f = window.__fixture; f.settings.default_project = folder; f.send('settings', f.settings); }"
    tab.evaluate(choose, str(tab.app.shop))
    badge = tab.locator('#welcome-program')
    expect(badge).to_have_text('Shop')
    badge.click()
    box = tab.locator('#popover')
    expect(box).to_contain_text('1 цель')
    expect(box.locator('[data-action="program-journal"]')).to_have_count(0)  # there is no chat yet
    box.locator('[data-action="program-setup"]').click()
    expect(tab.locator('#bounty-name')).to_have_value('Shop')
    tab.keyboard.press('Escape')
    tab.evaluate(choose, str(tab.app.other))
    expect(badge).to_be_hidden()


def test_a_chat_of_another_folder_has_no_badge(tab):
    open_chat(tab)
    tab.wait_for_timeout(300)
    expect(tab.locator('#program-badge')).to_be_hidden()


def test_the_badge_tells_what_may_be_done_and_leads_on(talk):
    hub = talk.app.program_hub
    hub.desk.seats["fixture-session"].machine = "kali-vps"
    journal = hub.desk.journal(talk.shop["id"])
    for result in ("200", "200", "refused"):
        journal.add(chat="fixture-session", title="Orders", who="agent", tool="http_request", method="GET", target="https://shop.test/", result=result)
    journal.add(chat="another", title="Ports", who="agent", tool="http_request", method="GET", target="https://shop.test/", result="200")
    open_chat(talk)
    talk.locator('#program-badge').click()
    box = talk.locator('#popover')
    expect(box).to_contain_text('HackerOne')
    expect(box).to_contain_text('2 цели · 1 исключение · 75 вспомогательных')
    expect(box).to_contain_text('До 5 в секунду на хост')
    expect(box).to_contain_text('Работа идёт с kali-vps, 198.51.100.23')
    expect(box).to_contain_text('Ещё можно: этот ПК')
    expect(box).to_contain_text('3 строки, 1 отказ')
    box.locator('[data-action="program-link"]').click()
    talk.wait_for_function("window.__fixture.calls.some((c) => c.method === 'open_url' && c.args.url === 'https://hackerone.com/shop')")
    # The journal, held to this chat; and the program itself, open to be changed.
    talk.locator('#program-badge').click()
    box.locator('[data-action="program-journal"]').click()
    lines = talk.locator('.bounty-table tbody tr')
    expect(lines).to_have_count(3)
    expect(talk.locator('#bounty-log-whose')).to_have_value('chat:fixture-session')
    expect(talk.locator('#settings-nav-tabs .active')).to_be_in_viewport()  # low in the list, and still to be seen
    talk.keyboard.press('Escape')
    talk.locator('#program-badge').click()
    box.locator('[data-action="program-setup"]').click()
    expect(talk.locator('#bounty-name')).to_have_value('Shop')


def test_the_badge_says_which_target_is_left_alone_for_a_while(talk):
    pace = talk.app.program_hub.desk.pace(talk.shop)
    for _ in range(12):
        pace.answered("api.shop.test", 503, None)
    open_chat(talk)
    talk.locator('#program-badge').click()
    expect(talk.locator('#popover [role="status"]')).to_contain_text(re.compile(r'api\.shop\.test отвечает ошибками: пауза ещё \d+ с'))


def test_a_program_in_trouble_says_so_in_the_badge(talk):
    programs = talk.app.program_hub.programs
    kept = json.loads(programs.path.read_text("utf-8"))
    kept["programs"][0]["targets"].append({"rule": "not an address", "note": ""})
    programs.path.write_text(json.dumps(kept), "utf-8")
    programs.load()
    open_chat(talk)
    badge = talk.locator('#program-badge')
    expect(badge).to_have_class(re.compile('trouble'))
    badge.click()
    expect(talk.locator('#popover')).to_contain_text('Не пропускает ничего: Это не адрес: not an address')


def test_a_refusal_stands_in_the_answer_and_its_host_may_be_added(talk):
    open_chat(talk)
    refusal(talk, {"address": "cdn.partner.test"})
    notice = talk.locator('.bounty-notice')
    # Among the folded work it would be missed: it stands by itself, before the answer's words.
    expect(notice).to_be_visible()
    expect(notice.locator('strong')).to_have_text('Вне программы: cdn.partner.test')
    expect(notice).to_contain_text('Ни одна строка программы его не называет. Запрос не ушёл.')
    order = talk.locator('.message.assistant .message-content').evaluate("node => [...node.children].map((child) => child.className.split(' ')[0])")
    assert order == ["work-group", "bounty-notice", "markdown"]
    notice.locator('[data-action="program-helper"]').click()
    until(talk, lambda: "cdn.partner.test" in [row["rule"] for row in rows(talk.app)[0]["helpers"]])
    # The app marks the notice of its own chat; the page draws what it is given.
    refusal(talk, {"address": "cdn.partner.test", "added": True})
    expect(notice).to_contain_text('Добавлен: туда можно читать')
    expect(notice.locator('[data-action="program-helper"]')).to_have_count(0)
    notice.locator('[data-action="program-journal"]').click()
    expect(talk.locator('#bounty-log-only')).to_have_value('refused')


def test_refusals_of_other_kinds_offer_no_way_round_them(talk):
    open_chat(talk)
    refusal(talk, {"address": "admin.shop.test", "kind": "excluded", "rule": "admin.shop.test"})
    notice = talk.locator('.bounty-notice')
    expect(notice.locator('strong')).to_have_text('Исключение: admin.shop.test')
    expect(notice).to_contain_text('Исключение, строка admin.shop.test.')
    expect(notice.locator('[data-action="program-helper"]')).to_have_count(0)


def test_many_refusals_are_a_list(talk):
    open_chat(talk)
    refusal(talk, {"address": "a.test", "count": 3}, {"address": "admin.shop.test", "kind": "excluded", "rule": "admin.shop.test"}, {"address": "", "machine": "nas", "kind": "machine"},
            *({"address": f"cdn{number}.test"} for number in range(7)), complete=False, after=False)
    notice = talk.locator('.bounty-notice')
    expect(notice.locator('strong')).to_have_text('Программа не пропустила: 10 адресов')
    expect(notice.locator('li')).to_have_count(6)
    expect(notice.locator('li').first).to_contain_text('a.test')
    expect(notice.locator('li').first).to_contain_text('×3')
    expect(notice.locator('li').nth(1).locator('button')).to_have_count(0)
    expect(notice.locator('li').nth(2)).to_contain_text('nas')
    expect(notice).to_contain_text('и ещё 4')


def test_the_card_of_a_schemes_chat_allows_to_the_end_of_the_scheme(talk):
    open_chat(talk)
    card = """(block) => { const s = window.__fixture.session; s.scheme_block = block; s.status = 'waiting';
      s.question = { id: 'q' + (block || 'plain'), kind: 'program', message: 'run_command', view: { title: 'Мимо проверок', rows: [['$', 'nmap shop.test']], notes: [],
        options: { y: 'once', a: 'to the end', n: 'no', r: 'why' } }, call: { name: 'run_command', args: { cmd_command: 'nmap shop.test' } } };
      window.__fixture.emit(); }"""
    talk.evaluate(card, "")
    button = talk.locator('#question [data-action="answer"][data-value="a"]')
    expect(button).to_have_text('До конца сессии')
    talk.evaluate(card, "b1")
    expect(button).to_have_text('До конца схемы')
