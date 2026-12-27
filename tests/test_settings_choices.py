"""Settings where a thing is chosen, not typed: ready examples, places of a command, files closed from the system's
own window, and the parts of the long pages."""
import json

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import away, page, preload  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_settings_hurry import put  # noqa: E402

from sim_gui.services.settings import DEFAULTS, Settings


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


def test_a_new_task_at_the_end_of_a_long_list_is_brought_into_sight(page):  # noqa: F811
    tab(page, "schedules")
    page.locator('[data-action="schedule-example"]').click()
    names = page.locator('.schedule-list > * input:not([type=checkbox])')
    for count in range(2, 8):
        page.locator('[data-action="schedule-add"]').click()
        expect(page.locator('.schedule-list > *')).to_have_count(count)
    seen = page.evaluate("""() => { const name = document.activeElement, box = name.getBoundingClientRect(), page = document.querySelector('.settings-main').getBoundingClientRect();
      return [name.closest('.schedule-list > *') === document.querySelector('.schedule-list > :last-child'), box.top >= page.top && box.bottom <= page.bottom, name.selectionEnd - name.selectionStart === name.value.length]; }""")
    assert seen == [True, True, True] and names.count() >= 7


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
    page.wait_for_function("window.__fixture.calls.filter((row) => row.method === 'locks_add').length === 2")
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


HOMES = {"agent": ["turn_facts", "suggest_next", "answer_choices", "compact_through_cache"], "generation": ["script_guard"], "permissions": ["rule_of_two", "outside_frame"],
         "research": ["project_library", "web_render"], "schedules": ["watchers", "task_queue", "task_board"], "servers": ["own_model_tools"], "external": ["strong_help"],
         "phone": ["phone_page"], "browser": ["point_edit", "show_once"]}


def test_each_feature_stands_where_it_is_looked_for(page, tmp_path):  # noqa: F811
    put(page, **{key: value for key, value in json.loads(json.dumps(Settings(tmp_path).values, default=str)).items() if key != "language"})
    page.locator('[data-action="settings"]').click()
    expect(page.locator('#settings-nav-tabs [data-tab="experimental"]')).to_have_count(0)  # nothing is being tried out
    for name, keys in HOMES.items():
        page.locator(f'#settings-nav-tabs [data-tab="{name}"]').click()
        for key in keys:
            expect(page.locator(f'#toggle-{key}')).to_have_count(1)
    page.locator('#settings-nav-tabs [data-tab="agent"]').click()
    expect(page.locator('#settings-main .settings-subheading').filter(has_text='Ответы')).to_have_count(1)
    expect(page.locator('#settings-main [data-check-list]')).to_be_visible()
    # Looked for by the name of the page they left: every one is found, and opens where it is now.
    search = page.locator('#settings-search')
    search.fill('экспериментальное')
    hits = page.locator('.settings-hit')
    assert hits.count() >= 18
    for words, tab_name, key in (('хитрая очередь', '', ''), ('очередь задач', 'schedules', 'task_queue'), ('письменност', 'generation', 'script_guard'), ('честный итог', 'agent', 'turn_facts')):
        search.fill(words)
        if not key:
            expect(hits).to_have_count(0)
            continue
        page.locator(f'.settings-hit[data-key="{key}"]').click()
        expect(page.locator(f'#settings-tab-{tab_name}')).to_have_attribute('aria-selected', 'true')
        expect(page.locator('.setting-flash')).to_be_visible()
    # A scheme's way is chosen in the scheme: the search leads to the window of schemes.
    search.fill('режим команды')
    away(page)
    page.locator('.settings-hit[data-key="scheme_team_mode"]').click()
    expect(page.locator('.schemes-modal')).to_be_visible()


@pytest.mark.parametrize("words, key", [("выдели на экране", "screen_key"), ("снимок экрана", "screen_key"), ("записная книжка", "global_notebook"), ("записать действия", "show_once"),
                                        ("сильная модель", "strong_help"), ("следить за ценой", "watchers")])
def test_a_setting_is_found_by_other_words_too(page, words, key):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('#settings-search').fill(words)
    hit = page.locator(f'.settings-hit[data-key="{key}"]')
    expect(hit).to_be_visible()
    assert words not in hit.inner_text().lower()  # they are for the search alone
    tab = hit.get_attribute("data-tab")
    hit.click()
    expect(page.locator(f'#settings-tab-{tab}')).to_have_attribute('aria-selected', 'true')


def test_what_led_to_experimental_leads_on(page):  # noqa: F811
    page.evaluate("window.__fixture.send('page_command', { action: 'settings', tab: 'experimental' })")
    expect(page.locator('#settings-tab-agent')).to_have_attribute('aria-selected', 'true')


def test_what_left_experimental_is_on_for_whoever_had_not_chosen(tmp_path):
    from sim_gui.services import settings_transfer
    from sim_gui.services.settings import SETTLED

    def opened(name, values, *traces):
        folder = tmp_path / name
        for trace in traces:
            (folder / trace).parent.mkdir(parents=True, exist_ok=True)
            (folder / trace).write_text("{}", encoding="utf-8")
        folder.mkdir(exist_ok=True)
        (folder / "settings.json").write_text(json.dumps(values), encoding="utf-8")
        return Settings(folder).values
    off, check = dict.fromkeys(SETTLED, False), {"folder": str(tmp_path), "commands": ["ruff check ."], "when": "changed"}
    assert all(Settings(tmp_path / "new").values[key] for key in SETTLED)
    before = opened("before", {**off, "defaults_seen": 3, "answer_check": True, "answer_checks": [check], "suggest_next": False})
    assert all(before[key] is True for key in SETTLED) and before["suggest_next"] is False and before["answer_checks"][0].get("enabled", True)
    # Used and switched off: it stays off, and so does the check whose switch was off.
    mine = opened("mine", {**off, "defaults_seen": 3, "turn_facts_checks": "make smoke", "answer_check": False, "answer_checks": [check]}, "task-queue.json", "library/a/library.db", "watchers.json")
    assert {key for key in SETTLED if not mine[key]} == {"task_queue", "task_board", "project_library", "turn_facts", "watchers"} and mine["answer_checks"][0]["enabled"] is False
    # Switched off since then, it is the user's word; a file of settings from before brings the old default to nobody.
    assert not any(opened("after", {**off, "defaults_seen": 4})[key] for key in SETTLED)
    old, new = ({"format": settings_transfer.FORMAT, "version": 1, "settings": {**off, "defaults_seen": seen}} for seen in (3, 4))
    assert settings_transfer.read(old, DEFAULTS, dict(DEFAULTS))[0] == {} and set(settings_transfer.read(new, DEFAULTS, dict(DEFAULTS))[0]) == set(SETTLED)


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
