"""Settings where a thing is chosen, not typed: ready examples, places of a command, files closed from the system's
own window, and the parts of the long pages."""
import json

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402

from sim_gui.services.settings import Settings


def tab(page, name):  # noqa: F811
    if not page.locator('.settings-modal').count():
        page.locator('[data-action="settings"]').click()
    page.locator(f'[data-action="settings-tab"][data-tab="{name}"]').click()


def draft(page, key):  # noqa: F811
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    return page.evaluate("(key) => window.__fixture.calls.findLast((row) => row.method === 'save_settings').args[key]", key)


def test_what_few_change_is_folded_and_the_search_still_finds_it(page):  # noqa: F811
    tab(page, "agent")
    stop = page.locator('#setting-thinking_stop_mode')
    expect(stop).to_be_hidden()
    page.locator('#settings-search').fill('stable_tool_list')
    page.locator('.settings-hit[data-key="stable_tool_list"]').click()
    expect(page.locator('#toggle-stable_tool_list')).to_be_visible()
    # Put back or drawn anew for another reason, the part stays open.
    page.locator('#setting-max_tool_concurrency').fill('7')
    page.evaluate("window.__fixture.send('schedules', {})")
    expect(stop).to_be_visible()
    # A changed mark beside a label does not move the field under it.
    tops = page.evaluate("""() => { const pair = document.querySelector('#setting-turn_limit_minutes').closest('.field-pair'), at = () => [...pair.querySelectorAll('input')].map((node) => node.getBoundingClientRect().top);
      const label = pair.querySelector('label'); label.querySelector('.setting-changed')?.remove();
      label.insertAdjacentHTML('beforeend', '<span class="setting-changed"><em>изменено</em><button type="button" class="link-button"><svg></svg>вернуть</button></span>'); return at(); }""")
    assert abs(tops[0] - tops[1]) < 0.6, tops
    # The memory opens from here, after a question while something is not saved.
    page.locator('[data-action="notebook-from-settings"]').click()
    page.locator('[data-confirm="yes"]').click()
    expect(page.locator('#memory-panel')).to_be_visible()


def test_a_command_from_the_example_and_places_put_in_with_a_press(page):  # noqa: F811
    tab(page, "commands")
    page.locator('[data-action="command-example"]').click()
    expect(page.locator('.prompt-card[data-command="review"]')).to_be_visible()
    page.locator('[data-action="command-new"]').click()
    page.locator('#command-name').press_sequentially('проверка')
    expect(page.locator('#command-name-error')).to_contain_text('латинские')
    page.locator('#command-name').fill('review')
    expect(page.locator('#command-name-error')).to_contain_text('уже есть')
    page.locator('#command-name').fill('check')
    expect(page.locator('#command-name-error')).to_be_empty()
    page.locator('#command-text').fill('Look into  now')
    page.evaluate("document.querySelector('#command-text').setSelectionRange(10, 10)")
    page.locator('[data-action="command-place"][data-place="args"]').click()
    expect(page.locator('#command-text')).to_have_value('Look into {{args}} now')
    page.locator('[data-action="command-done"]').click()
    assert [row["name"] for row in draft(page, "custom_commands")] == ["review", "check"]


def test_a_task_from_the_example_works_in_a_folder_chosen_in_the_system(page):  # noqa: F811
    tab(page, "schedules")
    page.locator('[data-action="schedule-example"]').click()
    expect(page.locator('[data-action="schedule-run"]')).to_be_disabled()  # not kept yet
    page.evaluate("window.fixtureFolder = 'F:/work/elsewhere'")
    page.locator('[data-schedule="folder"]').select_option(label="Другая папка…")
    expect(page.locator('[data-schedule="folder"]')).to_have_value("F:/work/elsewhere")
    task, = draft(page, "schedules")
    assert task["time"] == "09:00" and task["repeat"] == "daily" and task["prompt"] and task["folder"] == "F:/work/elsewhere"


def test_files_are_closed_and_looked_up_from_the_systems_window(page):  # noqa: F811
    tab(page, "locks")
    expect(page.locator('#locks-panel .settings-empty')).to_contain_text('.env')  # what it would do, said while it is off
    page.locator('#locks-enabled').check()
    page.locator('[data-action="lock-pick"][data-use="add"]:not([data-folder])').click()
    expect(page.locator('.locks-table').first).to_contain_text('tools/check.py')
    page.locator('[data-action="lock-pick"][data-use="add"][data-folder]').click()
    added = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'locks_add').map((row) => row.args.paths[0])")
    assert added[0] == "tools/check.py" and added[1].startswith("F:/work/folder-")
    page.locator('[data-action="lock-pick"][data-use="check"]:not([data-folder])').click()
    expect(page.locator('#lock-path')).to_have_value('tools/check.py')
    expect(page.locator('#locks-panel')).to_contain_text('Не закрыт.')


def test_a_search_service_shows_what_its_request_needs(page):  # noqa: F811
    tab(page, "research")
    page.locator('[data-action="research-service-add"][data-preset="own"]').click()
    card = page.locator('[data-rs-card]')
    expect(card.locator('[data-rs="method"]')).to_be_hidden()
    card.locator('summary').click()
    expect(card.locator('[data-rs="body"]')).to_have_count(0)
    card.locator('[data-rs="method"]').select_option('POST')
    card.locator('[data-rs="body"]').fill('{"q": "{query}"}')
    card.locator('[data-rs="lang"]').select_option('uk')
    card.locator('[data-rs="method"]').select_option('GET')
    expect(card.locator('[data-rs="body"]')).to_have_count(0)
    service, = draft(page, "research_services")
    assert service["method"] == "GET" and service["body"] == "" and service["lang"] == "uk"


def test_the_experiments_stand_in_groups_and_lead_to_the_locks(page):  # noqa: F811
    tab(page, "experimental")
    heads = page.locator('#settings-main .settings-subheading')
    expect(heads).to_have_text(['Ответы', 'Безопасность', 'Задачи и телефон', 'Модели и поиск'])
    assert page.locator('[data-experiment]').count() == 18
    page.locator('#toggle-secret_mask').check()
    page.locator('[data-action="locks-secrets"]').click()
    expect(page.locator('#locks-tab-secrets')).to_have_attribute('aria-selected', 'true')
    page.locator('#locks-panel [data-action="settings-tab"][data-tab="experimental"]').click()
    expect(page.locator('#toggle-secret_mask')).to_be_checked()  # nothing typed was lost on the way
    page.locator('#toggle-locks_strict').check()
    page.locator('[data-experiment="locks_strict"] [data-tab="locks"]').click()
    expect(page.locator('#locks-root')).to_be_visible()


def test_new_skills_go_into_the_main_folder_and_earlier_ones_stay_in_reach(tmp_path):
    assert Settings(tmp_path / "new").values["skills_install_target"] == "user"
    kept = tmp_path / "old" / "skills-test" / "mine"
    kept.mkdir(parents=True)
    (kept / "SKILL.md").write_text("---\nname: mine\n---\n", encoding="utf-8")
    settings = Settings(tmp_path / "old")
    assert settings.values["skills_install_target"] == "test"
    settings.save({"skills_install_target": "user"})
    assert Settings(tmp_path / "old").values["skills_install_target"] == "user"
    assert "Python" in settings.public()["about_system"]


def test_the_test_folder_an_earlier_version_wrote_down_is_nobodys_choice(tmp_path):
    """0.9.1 kept every value, its defaults too: "test" there means nothing unless skills were put there."""
    def opened(name, seen, skill=False):
        folder = tmp_path / name
        (folder / "skills-test" / "mine").mkdir(parents=True)
        if skill:
            (folder / "skills-test" / "mine" / "SKILL.md").write_text("---\nname: mine\n---\n", encoding="utf-8")
        (folder / "settings.json").write_text(json.dumps({"skills_install_target": "test", "defaults_seen": seen}), encoding="utf-8")
        settings = Settings(folder)
        settings.save({})
        return settings.values["skills_install_target"], Settings(folder)
    assert opened("untouched", 2)[0] == "user"
    assert opened("used", 2, skill=True)[0] == "test"
    # Once: whoever chooses it now keeps it.
    _was, settings = opened("later", 2)
    settings.save({"skills_install_target": "test"})
    assert Settings(tmp_path / "later").values["skills_install_target"] == "test"
