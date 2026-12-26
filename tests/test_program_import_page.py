"""Targets taken into a program's form (sim_gui/frontend/program_import.js), read by the app's own code: what was found is
shown first, only "Add" puts it into the form, and only the form's own button keeps it."""
from __future__ import annotations

import threading

import pytest

from test_frontend import page  # noqa: F401 (fixture)
from playwright.sync_api import expect
from sim_gui.services import scope_import
from test_program_hub import app  # noqa: F401 (fixture)
from test_program_page import ask  # noqa: F401 (fixture)
from test_programs_page import open_bounty, rows, tab  # noqa: F401 (fixture)
from test_scope_import import LISTS, burp, both

SCOPE = """In scope
*.shop.test - all of it
https://pay.test/app/*
https://play.google.com/store/apps/details?id=com.shop
Out of scope
shop.test
admin.shop.test
Social engineering of the staff"""


@pytest.fixture
def form(tab):  # noqa: F811
    """The form of a new program with the import open."""
    root = open_bounty(tab)
    root.locator('#bounty-new').click()
    root.locator('#bounty-targets').fill('*.shop.test')
    root.locator('#bounty-take').click()
    expect(root.locator('#bounty-take')).to_have_attribute('aria-expanded', 'true')
    expect(root.locator('#bounty-take-text')).to_be_focused()
    return root


def test_what_was_found_is_shown_first_and_added_with_a_press(tab, form):  # noqa: F811
    form.locator('#bounty-take-text').fill(SCOPE)
    form.locator('#bounty-take-read').click()
    found = form.locator('#bounty-take-panel')
    expect(found).to_contain_text('1 цель')  # one of the two is in the form already
    expect(found).to_contain_text('https://pay.test/app/*')
    expect(found).to_contain_text('2 исключения')
    expect(found).to_contain_text('https://shop.test/')
    expect(found).to_contain_text('приложения и устройства')
    expect(found).to_contain_text('Social engineering of the staff')
    expect(form.locator('#bounty-targets')).to_have_value('*.shop.test')
    form.locator('[data-action="bounty-take-add"]').click()
    expect(form.locator('#bounty-targets')).to_have_value('*.shop.test\nhttps://pay.test/app/*')
    expect(form.locator('#bounty-targets')).to_be_focused()
    expect(form.locator('#bounty-exclusions')).to_have_value('https://shop.test/\nadmin.shop.test')
    expect(form.locator('#bounty-forbidden')).to_have_value('Вне области программы:\n- Social engineering of the staff')
    expect(form.locator('#bounty-take-panel')).to_have_count(0)
    assert rows(tab.app) == []


def test_the_words_may_be_left_out_and_nothing_found_is_said(form):
    form.locator('#bounty-take-text').fill('pay.test\nOut of scope\nSpam')
    form.locator('#bounty-take-read').click()
    form.locator('#bounty-take-words').uncheck()
    form.locator('[data-action="bounty-take-add"]').click()
    expect(form.locator('#bounty-forbidden')).to_have_value('')
    form.locator('#bounty-take').click()
    form.locator('#bounty-take-text').fill('nothing of use here')
    form.locator('#bounty-take-read').click()
    expect(form.locator('#bounty-take-panel')).to_contain_text('Новых адресов здесь нет')
    expect(form.locator('[data-action="bounty-take-add"]')).to_be_disabled()
    form.locator('[data-action="bounty-take-back"]').click()
    expect(form.locator('#bounty-take-text')).to_have_value('nothing of use here')
    form.locator('#bounty-take').click()
    expect(form.locator('#bounty-take-panel')).to_have_count(0)


def test_a_file_is_chosen(form, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    file = tmp_path / "burp.json"
    file.write_text(burp(both(r"^pay\.test$")), "utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: ("", ""))
    form.locator('[data-action="bounty-take-file"]').click()
    expect(form.locator('#bounty-take-text')).to_be_visible()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(file), ""))
    form.locator('[data-action="bounty-take-file"]').click()
    expect(form.locator('#bounty-take-panel')).to_contain_text('pay.test')


def test_a_program_is_looked_for_by_its_name(tab, form, monkeypatch):  # noqa: F811
    monkeypatch.setattr(scope_import, "listing", lambda platform, _folder: LISTS[platform])
    form.locator('#bounty-take-platform').select_option('bugcrowd')
    form.locator('#bounty-take-name').fill('nobody')
    form.locator('[data-action="bounty-take-find"]').click()
    expect(form.locator('#bounty-take-panel')).to_contain_text('Такой программы в списке нет')
    form.locator('#bounty-take-name').fill('shop')
    form.locator('#bounty-take-name').press('Enter')
    form.locator('[data-action="bounty-take-pick"]', has_text='Example Shop').click()
    expect(form.locator('#bounty-take-panel')).to_contain_text('https://admin.shop.example')
    form.locator('[data-action="bounty-take-add"]').click()
    # What the list says of the program fills what is still empty.
    expect(form.locator('#bounty-name')).to_have_value('Example Shop')
    expect(form.locator('#bounty-platform')).to_have_value('bugcrowd')
    expect(form.locator('#bounty-link')).to_have_value('https://bugcrowd.com/engagements/shop')
    expect(form.locator('#bounty-safe_harbor')).to_have_value('full')

    def away(*_args):
        raise ValueError("programListAway")
    monkeypatch.setattr(scope_import, "listing", away)
    form.locator('#bounty-take').click()
    form.locator('#bounty-take-name').fill('other')
    form.locator('[data-action="bounty-take-find"]').click()
    expect(form.locator('#bounty-take-panel [role="alert"]')).to_contain_text('github.com')


def test_an_exclusion_over_a_target_is_pointed_out(form):
    form.locator('#bounty-take-text').fill('api.dev.shop.test\nOut of scope\n*.dev.shop.test')
    form.locator('#bounty-take-read').click()
    expect(form.locator('#bounty-take-panel')).to_contain_text('*.dev.shop.test закрывает цель api.dev.shop.test')


def test_what_no_line_can_say_is_shown_before_the_lists(form):
    form.locator('#bounty-take-text').fill('pay.test\nOut of scope\nhttps://pay.test/?page=12\nblog.pay.test\nIn scope\nanything else')
    form.locator('#bounty-take-read').click()
    found = form.locator('#bounty-take-panel')
    expect(found.locator('.bounty-watch')).to_contain_text('https://pay.test/?page=12')
    expect(found.locator('.bounty-watch')).to_contain_text('не передать точно')


def test_an_unclear_text_says_so_and_a_damaged_table_is_refused(form):
    form.locator('#bounty-take-text').fill('pay.test\nOut of scope\nblog.pay.test\nIn scope\nXSS')
    form.locator('#bounty-take-read').click()
    expect(form.locator('#bounty-take-panel .notice-block')).to_contain_text('Не до конца ясно')
    form.locator('[data-action="bounty-take-back"]').click()
    form.locator('#bounty-take-text').fill('identifier,asset_type,instruction\npay.test,URL,"open\nold.test,URL,x')
    form.locator('#bounty-take-read').click()
    expect(form.locator('#bounty-take-panel [role="alert"]')).to_contain_text('не закрыта кавычка')


def test_an_answer_for_a_form_that_was_left_goes_nowhere(tab, form, monkeypatch):  # noqa: F811
    waits = threading.Event()
    monkeypatch.setattr(scope_import, "listing", lambda platform, _folder: waits.wait(10) and LISTS[platform])
    form.locator('#bounty-take-name').fill('shop')
    form.locator('[data-action="bounty-take-find"]').click()
    form.locator('[data-action="bounty-back"]').click()
    tab.locator('.settings-confirm-box [data-confirm="yes"]').click()
    form.locator('#bounty-new').click()
    form.locator('#bounty-take').click()
    expect(form.locator('#bounty-take-find')).to_be_enabled()
    waits.set()
    tab.wait_for_timeout(700)
    expect(form.locator('.bounty-match')).to_have_count(0)
    expect(form.locator('#bounty-take-find')).to_be_enabled()


def test_the_form_is_filled_on_while_a_program_is_looked_for(tab, form, monkeypatch):  # noqa: F811
    monkeypatch.setattr(scope_import, "listing", lambda platform, _folder: LISTS[platform])
    form.locator('#bounty-take-name').fill('shop')
    name = form.locator('#bounty-name')
    tab.evaluate("""() => { const ask = window.fixtureAnswer; window.held = [];
      window.fixtureAnswer = (method, args) => { const told = ask(method, args); return method === 'program_import' ? new Promise((go) => window.held.push(() => told.then(go))) : told; }; }""")
    form.locator('[data-action="bounty-take-find"]').click()
    tab.wait_for_function("window.held.length === 1")
    name.click()
    tab.keyboard.type("Shop ")
    tab.evaluate("window.held.shift()()")
    expect(form.locator('#bounty-take-find')).to_be_enabled()
    tab.keyboard.type("of tests")
    expect(name).to_have_value("Shop of tests")


def test_the_targets_are_hidden_from_a_cloud_model_with_a_switch(tab, form):  # noqa: F811
    form.locator('#bounty-name').fill('Shop')
    form.locator('#bounty-folder').click()
    expect(form.locator('#bounty-hide')).not_to_be_checked()
    form.locator('#bounty-hide').check()
    form.locator('[data-action="bounty-save"]').click()
    expect(form.locator('.bounty-row')).to_contain_text('Shop')
    assert rows(tab.app)[0]["hide_targets"] is True
