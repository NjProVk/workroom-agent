"""The findings in the side panel (sim_gui/frontend/findings.js), its requests answered by the app's own code: what the
agent saved is read, scored, confirmed, changed and copied out, and the tab is there only where a program is."""
from __future__ import annotations

import re

from PySide6.QtWidgets import QFileDialog
import pytest

from test_frontend import page  # noqa: F401 (fixture)
from playwright.sync_api import expect
from sim_gui.finding_page import FindingPage
from test_finding_page import ORDER, PICTURE
from test_program_hub import app, program  # noqa: F401 (fixture)
from test_program_page import ask  # noqa: F401 (fixture)
from test_programs_page import flows, open_chat, tab, talk, until  # noqa: F401 (fixture)


@pytest.fixture
def panel(talk):  # noqa: F811
    """The open chat of a program's folder with two findings of its agent's, and the side panel on them."""
    talk.evaluate("(names) => window.fixtureAnswers.push(...names)", list(FindingPage.METHODS))
    save = lambda **more: talk.app.program_hub.finding_save(talk.session, {**ORDER, **more})  # noqa: E731
    save(impact="Names and addresses.", evidence_title="The answer", evidence="GET /orders/7\nCookie: sid=abcdefgh\n200")
    save(title="return_to leads away", place="GET /login?return_to=", kind="CWE-601", cvss="", evidence="")
    talk.save = save
    talk.here = talk.shop["id"]
    talk.rows = lambda: talk.app.program_hub.findings(talk.here).rows
    open_chat(talk)
    talk.locator('[data-action="toggle-details"]').click()
    talk.locator('[data-action="details-tab"][data-tab="findings"]').click()
    expect(talk.locator('.findings .fd-item').first).to_be_visible()
    return talk


def heard(panel):
    panel.evaluate("(program) => window.__fixture.send('findings', { program, count: 0 })", panel.here)


def test_the_tab_is_there_only_under_a_program(talk):  # noqa: F811
    open_chat(talk)
    talk.locator('[data-action="toggle-details"]').click()
    button = talk.locator('[data-action="details-tab"][data-tab="findings"]')
    expect(button).to_be_visible()
    talk.app.program_hub.set_mode(False)
    talk.evaluate("window.__fixture.send('programs', { on: false })")
    expect(button).to_be_hidden()


def test_the_findings_are_read_the_gravest_first(panel):
    items = panel.locator('.fd-item')
    expect(items).to_have_count(2)
    expect(panel.locator('#findings-count')).to_have_text('2')
    expect(panel.locator('.fd-tools')).to_contain_text('2 находки')
    expect(panel.locator('#details-caption')).to_have_text('Находки · Shop')
    expect(panel.locator('.details-footer')).to_contain_text('Никуда не отправляется')
    expect(items.nth(0)).to_contain_text("7.1")
    expect(items.nth(0)).to_contain_text('Черновик · Высокая · 1 доказательство')
    expect(items.nth(1)).to_contain_text('Без оценки')
    items.nth(0).click()
    whole = panel.locator('.fd-body')
    expect(items.nth(0)).to_have_attribute('aria-expanded', 'true')
    expect(whole).to_contain_text('GET https://api.shop.test/orders/{id}')
    expect(whole).to_contain_text('Names and addresses.')
    for tag in ('CWE-639', 'VRT: Insecure Direct Object References (IDOR)', 'WSTG-ATHZ-04'):
        expect(whole.locator('.fd-tags')).to_contain_text(tag)
    expect(whole.locator('.fd-way')).to_contain_text('найдена')
    whole.locator('[data-action="finding-evidence"]').click()
    expect(whole.locator('.fd-shown')).to_contain_text('GET /orders/7')
    expect(whole.locator('.fd-shown')).not_to_contain_text('abcdefgh')


def test_what_the_agent_saves_shows_at_once(panel):
    panel.save(title="A third one", place="GET /carts/{id}")
    heard(panel)
    expect(panel.locator('.fd-item')).to_have_count(3)
    expect(panel.locator('#findings-count')).to_have_text('3')


def test_the_score_is_put_together_by_its_questions(panel):
    panel.locator('.fd-item').nth(1).click()
    box = panel.locator('.fd-cvss')
    expect(box).to_contain_text('Без оценки')
    box.locator('.fd-metric', has_text='Утечка данных').first.locator('label', has_text='Слабо').click()
    expect(box.locator('.top b')).to_have_text('6.9')
    expect(box.locator('.top em')).to_have_text('Средняя')
    box.locator('.fd-metric', has_text='Нужные права').locator('label', has_text='Низкие').click()
    expect(box.locator('.top b')).to_have_text('5.3')
    assert next(row for row in panel.rows() if row["id"] == "F2")["cvss"] == "CVSS:4.0/AV:N/AC:L/AT:N/PR:L/UI:N/VC:L/VI:N/VA:N/SC:N/SI:N/SA:N"
    # The same answers in the older version: what both ask is carried over, and the keyboard stays where it was.
    box.locator('label', has_text='CVSS 3.1').click()
    expect(box.locator('.fd-vector')).to_contain_text('CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:L/I:N/A:N')
    expect(box.locator('.top b')).to_have_text('4.3')
    assert panel.evaluate("document.activeElement.value") == "3.1"
    # With the keys, as any group of choices.
    box.locator('[name="finding-PR"]:checked').focus()
    panel.keyboard.press('ArrowLeft')
    expect(box.locator('.top b')).to_have_text('5.3')
    assert panel.evaluate("[document.activeElement.name, document.activeElement.value]") == ["finding-PR", "N"]


def test_the_user_confirms_and_the_agent_changes_it_no_more(panel):
    panel.locator('.fd-item').first.click()
    # Pressed twice in a hurry: the next step's button is where this one was, and is not taken for it.
    panel.locator('[data-action="finding-state"][data-state="confirmed"]').click()
    panel.locator('.fd-acts [data-action="finding-state"][data-state="sent"]').click()
    expect(panel.locator('.fd-item').first).to_contain_text('Подтверждена')
    panel.wait_for_timeout(600)
    assert panel.rows()[0]["state"] == "confirmed"
    expect(panel.locator('.fd-tools')).to_contain_text('2 находки, 1 подтверждена')
    expect(panel.locator('.fd-way')).to_contain_text('ты')
    panel.locator('[data-action="finding-menu"]').click()
    panel.locator('#popover [data-action="finding-state"][data-state="closed"]').click()
    expect(panel.locator('.fd-item.open')).to_contain_text('Закрыта')
    assert panel.rows()[0]["state"] == "closed"


def test_a_finding_is_written_and_changed_in_a_form(panel):
    panel.locator('[data-action="finding-new"]').click()
    form = panel.locator('.fd-form')
    expect(form.locator('#finding-field-title')).to_be_focused()
    form.locator('#finding-field-title').fill('Mine')
    form.locator('#finding-save').click()
    expect(form.locator('[role="alert"]')).to_contain_text('название, цель и класс')
    expect(form.locator('#finding-field-title')).to_have_value('Mine')
    form.locator('#finding-field-target').fill('https://shop.test')
    form.locator('#finding-field-kind').fill('CWE-79')
    # The agent saves something meanwhile: what is typed stays.
    panel.save(title="Another", place="GET /x")
    heard(panel)
    panel.wait_for_timeout(200)
    expect(form.locator('#finding-field-kind')).to_have_value('CWE-79')
    form.locator('#finding-save').click()
    expect(panel.locator('.fd-item.open')).to_contain_text('Mine')
    assert [row["title"] for row in panel.rows()].count("Mine") == 1
    panel.locator('[data-action="finding-edit"]').click()
    form.locator('#finding-field-steps').fill('1. Open the page.')
    form.locator('#finding-save').click()
    expect(panel.locator('.fd-body')).to_contain_text('Open the page.')
    assert next(row for row in panel.rows() if row["title"] == "Mine")["steps"] == "1. Open the page."


def test_evidence_is_added_and_taken_away(panel, tmp_path, monkeypatch):
    panel.locator('.fd-item').nth(1).click()
    panel.locator('[data-action="finding-evidence-add"]').click()
    panel.locator('#finding-evidence-title').fill('Redirect')
    panel.locator('#finding-evidence-text').fill('HTTP/1.1 302\nLocation: https://evil.test')
    panel.locator('[data-action="finding-evidence-save"]').click()
    expect(panel.locator('.fd-proof')).to_contain_text('Redirect')
    shot = tmp_path / "page.png"
    shot.write_bytes(PICTURE)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(shot), ""))
    panel.locator('[data-action="finding-evidence-add"]').click()
    panel.locator('[data-action="finding-evidence-file"]').click()
    picture = panel.locator('.fd-proof', has_text='page.png')
    picture.locator('[data-action="finding-evidence"]').click()
    expect(panel.locator('.fd-shown img')).to_be_visible()
    picture.locator('[data-action="finding-evidence-drop"]').click()
    panel.locator('.settings-confirm-box [data-confirm="yes"]').click()
    expect(panel.locator('.fd-proof')).to_have_count(1)


def test_a_report_is_copied_for_the_programs_platform_and_a_finding_is_deleted(panel):
    panel.locator('.fd-item').first.click()
    panel.locator('[data-action="finding-copy"]').click()
    expect(panel.locator('.toast')).to_contain_text('вид под HackerOne')
    copied = panel.evaluate("window.__fixture.calls.filter((c) => c.method === 'copy').at(-1).args.text")
    assert copied.startswith("# Somebody else's order") and "## Steps To Reproduce:" in copied and "abcdefgh" not in copied
    panel.locator('[data-action="finding-menu"]').click()
    panel.locator('#popover [data-action="finding-remove"]').click()
    expect(panel.locator('.settings-confirm-box')).to_contain_text('вместе с доказательствами')
    panel.locator('.settings-confirm-box [data-confirm="yes"]').click()
    expect(panel.locator('.fd-item')).to_have_count(1)


def test_all_of_them_go_into_a_file(panel, tmp_path, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda _parent, _title, name, _filter: (str(tmp_path / re.split(r"[\\/]", name)[-1]), ""))
    panel.locator('[data-action="finding-export"]').click()
    panel.locator('#popover [data-kind="archive"]').click()
    expect(panel.locator('.toast')).to_contain_text('Shop-findings.zip')
    until(panel, lambda: (tmp_path / "Shop-findings.zip").exists())


def test_the_panel_beside_the_chat_keeps_the_findings_too(panel):
    panel.locator('#pin-panel').click()
    pinned = panel.locator('.pinned-column .fd-item')
    expect(pinned).to_have_count(2)
    pinned.first.click()
    expect(panel.locator('.pinned-column .fd-body')).to_be_visible()
    # An answer streams beside it: what is open there stays as it is.
    panel.evaluate("() => { const s = window.__fixture.session; s.messages.push({ id: 'z', role: 'assistant', complete: false, blocks: [{ type: 'content', text: 'More' }] }); window.__fixture.emit(); }")
    panel.wait_for_timeout(300)
    expect(panel.locator('.pinned-column .fd-body')).to_be_visible()


def test_the_tab_stands_first_and_a_closed_finding_last(panel):
    assert panel.evaluate("[...document.querySelectorAll('.details-tabs button')].find((b) => !b.hidden).dataset.tab") == 'findings'
    panel.app.program_hub.findings(panel.here).mark("F1", "closed")
    heard(panel)
    items = panel.locator('.fd-item')
    expect(items.nth(1)).to_contain_text('Закрыта')
    expect(items.nth(1)).to_contain_text('F1')
    # A closed one is not a confirmed one.
    expect(panel.locator('.fd-tools > span')).to_have_text('2 находки')


def test_a_list_has_the_comma_of_its_language(panel):
    panel.app.program_hub.findings(panel.here).mark("F1", "confirmed")
    panel.evaluate("() => { const f = window.__fixture; f.settings.language = 'ar'; f.send('settings', f.settings); }")
    expect(panel.locator('.fd-tools > span')).to_contain_text('،')
    expect(panel.locator('.fd-tools > span')).not_to_contain_text(',')


def test_what_is_being_typed_is_not_disturbed_by_what_the_agent_saves(panel):
    panel.locator('.fd-item').first.click()
    panel.locator('[data-action="finding-evidence-add"]').click()
    field = panel.locator('#finding-evidence-text')
    field.fill('one three')
    field.evaluate("(node) => node.setSelectionRange(4, 4)")
    panel.save(title="Another", place="GET /x")
    heard(panel)
    expect(panel.locator('.fd-item')).to_have_count(3)
    panel.keyboard.type('two ')
    expect(field).to_have_value('one two three')
    # A form is left alone altogether.
    panel.locator('[data-action="finding-new"]').click()
    panel.evaluate("window.__field = document.querySelector('#finding-field-title')")
    panel.save(title="One more", place="GET /y")
    heard(panel)
    until(panel, lambda: panel.evaluate("window.__fixture.calls.filter((c) => c.method === 'findings').length") > 2)
    panel.wait_for_timeout(200)
    assert panel.evaluate("window.__field.isConnected")
    expect(panel.locator('.fd-form h4')).to_have_text('Новая находка')
    panel.locator('[data-action="finding-cancel"]').click()
    expect(panel.locator('.fd-item')).to_have_count(4)


def test_a_finding_taken_away_meanwhile_is_said_to_be_gone(panel):
    panel.locator('.fd-item').first.click()
    panel.app.program_hub.findings(panel.here).remove("F1")
    panel.locator('[data-action="finding-state"][data-state="confirmed"]').click()
    expect(panel.locator('.toast')).to_contain_text('больше нет')
    expect(panel.locator('.fd-item')).to_have_count(1)
    panel.locator('.fd-item').click()
    panel.locator('[data-action="finding-evidence-add"]').click()
    panel.locator('#finding-evidence-text').fill('x')
    panel.app.program_hub.findings(panel.here).remove("F2")
    panel.locator('[data-action="finding-evidence-save"]').click()
    expect(panel.locator('.panel-empty')).to_contain_text('Находок пока нет')


def test_a_pinned_panel_follows_the_program_of_its_chat(panel):
    panel.locator('#pin-panel').click()
    expect(panel.locator('.pinned-column .fd-item')).to_have_count(2)
    panel.app.program_hub.set_mode(False)
    panel.evaluate("window.__fixture.send('programs', { on: false })")
    expect(panel.locator('#pinned-right')).to_contain_text('нет программы')
    panel.app.program_hub.set_mode(True)
    panel.evaluate("window.__fixture.send('programs', { on: true })")
    expect(panel.locator('.pinned-column .fd-item')).to_have_count(2)


def test_the_form_reads_words_their_own_way_and_addresses_from_left_to_right(panel):
    panel.evaluate("() => { const f = window.__fixture; f.settings.language = 'ar'; f.send('settings', f.settings); }")
    panel.locator('[data-action="finding-new"]').click()
    arabic, latin = '\u0645\u062a\u062c\u0631 (1).', 'An order opens (1).'
    for name in ('title', 'kind', 'steps', 'impact', 'fix'):
        field = panel.locator(f'#finding-field-{name}')
        assert (flows(field, arabic), flows(field, latin)) == ('rtl', 'ltr'), name
    for name in ('target', 'place'):
        assert flows(panel.locator(f'#finding-field-{name}'), arabic) == 'ltr', name
