"""Rows that stand under each other: what follows the name begins at the same place in all of them, like the commands of the
ready-made hooks or the words beside the commands at "/". Every page of Settings, the windows and the menus, narrow and wide."""
import json

import pytest

pytest.importorskip("playwright.sync_api")

from test_frontend import ARTIFACTS, page  # noqa: F401,E402 (fixture)
from test_secrets_page import filled  # noqa: E402
from test_watch_page import world  # noqa: F401,E402 (fixture)

# Rows of one kind in one place (the same element with the same parts in it), one under another, whose next part neither begins nor ends in line.
RAGGED = r"""() => {
  const box = (node) => node.getBoundingClientRect(), rows = new Map(), told = [], rtl = document.documentElement.dir === 'rtl';
  const seen = (node) => { const { width, height } = box(node); return width > 3 && height > 3 && getComputedStyle(node).visibility !== 'hidden'; };
  for (const node of document.querySelectorAll('body *')) {
    if (node.children.length < 2 || node.closest('svg') || !seen(node)) continue;
    const parts = [...node.children].filter(seen), line = parts.length ? parts.filter((part) => box(part).top < box(parts[0]).bottom - 2 && box(part).bottom > box(parts[0]).top + 2) : [];
    if (line.length < 2) continue;
    const kind = [node.localName, ...[...node.classList].filter((name) => !/active|chosen|selected|\bon\b|\boff\b/.test(name))].join('.') + ' > ' + parts.map((part) => part.localName).join(' ');
    if (!rows.has(node.parentElement)) rows.set(node.parentElement, {});
    (rows.get(node.parentElement)[kind] ||= []).push(line);
  }
  const apart = (values) => Math.max(...values) - Math.min(...values);
  for (const kinds of rows.values()) for (const [kind, list] of Object.entries(kinds)) {
    if (list.length < 2 || apart(list.map(([first]) => rtl ? box(first).right : box(first).left)) > 2) continue;
    for (let at = 1; at < Math.min(...list.map((line) => line.length)); at++) {
      if (apart(list.map((line) => box(line[at]).left)) <= 3 || apart(list.map((line) => box(line[at]).right)) <= 3) continue;
      told.push([kind, list.slice(0, 4).map((line) => line.map((part) => part.innerText?.trim().slice(0, 30)).join(' | '))]);
      break;
    }
  }
  return told; }"""
REFUSED = """() => { const s = window.__fixture.session, row = (address, kind, count) => ({ address, kind, count, rule: '', detail: '', tool: 'browser_navigate', who: 'agent', machine: '' });
  s.messages = [{ id: 'u', role: 'user', text: 'Look at the cart', attachments: [] }, { id: 'a', role: 'assistant', complete: true, blocks: [{ type: 'notice', key: 'programRefused', text: '', detail: '',
    params: { program: 'p', rows: [row('a.test', 'outside', 3), row('cdn.partner.test:8080', 'outside', 2), row('admin.shop.test', 'excluded', 12)] } }] }];
  window.__fixture.emit(); }"""


@pytest.mark.parametrize("width", [720, 1440])
def test_what_follows_a_name_begins_in_line(page, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 860})
    page.evaluate("""() => { const f = window.__fixture; Object.assign(f.settings, { hooks_enabled: true, permission_allow: ['run_command(git status*)', 'read_file'], permission_deny: ['write_file(.env)'],
      custom_commands: [{ name: 'review', description: 'Look a file over', text: 'x', action: 'send' }, { name: 'ship-it-now', description: 'A new version', text: 'y', action: 'chat' }],
      settings_profiles: [{ id: 'p1', name: 'Work', saved: 1, has_key: false, changed: false }, { id: 'p2', name: 'The model at home', saved: 1, has_key: true, changed: true }] });
      f.send('settings', f.settings); }""")
    filled(page)
    found = {}

    def look(where):
        page.wait_for_timeout(150)
        for kind, rows in page.evaluate(RAGGED):
            found.setdefault(kind, [where, *rows])
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    look("the chat")
    for typed in ("/", "/s"):
        page.locator("#prompt").fill("")
        page.locator("#prompt").press_sequentially(typed)
        look(f"the menu at {typed}")
    page.locator("#prompt").fill("")
    for key in ("F1", "Control+Shift+P", "Control+K"):
        page.keyboard.press(key)
        look(f"the window at {key}")
        page.keyboard.press("Escape")
    page.evaluate(REFUSED)
    look("what a program refused")
    page.keyboard.press("Control+,")
    tabs = page.eval_on_selector_all('[data-action="settings-tab"]', "(nodes) => nodes.map((node) => node.dataset.tab)")
    for tab in tabs:
        page.locator(f"#settings-tab-{tab}").click()
        look(f"settings: {tab}")
    page.locator("#settings-tab-locks").click()
    page.locator("#locks-tab-secrets").click()
    page.locator(".secret-marks").first.wait_for()
    look("settings: secrets")
    assert len(tabs) > 30 and not found, json.dumps(found, ensure_ascii=False, indent=1)


# A button inside a framed block and another right under the block: the frame moves the upper one aside, and the lower looks crooked.
STEPPED = """() => { const at = (node) => node.getBoundingClientRect(), found = [];
  for (const block of document.querySelectorAll('.settings-main .settings-empty')) for (const upper of block.querySelectorAll('.btn'))
    for (const lower of document.querySelectorAll('.settings-main .btn')) {
      const apart = Math.abs(at(upper).left - at(lower).left), below = at(lower).top - at(block).bottom;
      if (!block.contains(lower) && at(lower).width && below >= 0 && below < 60 && apart > 2 && apart < 60) found.push(`${upper.innerText.trim()} / ${lower.innerText.trim()}`);
    }
  return found; }"""


@pytest.mark.parametrize("width", [720, 1440])
def test_no_button_stands_a_step_aside_of_the_one_above_it(page, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 860})
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    page.keyboard.press("Control+,")
    tabs, found = page.eval_on_selector_all('[data-action="settings-tab"]', "(nodes) => nodes.map((node) => node.dataset.tab)"), {}
    for tab in tabs:
        page.locator(f"#settings-tab-{tab}").click()
        page.wait_for_timeout(120)
        if pairs := page.evaluate(STEPPED):
            found[tab] = pairs
    assert len(tabs) > 30 and not found, found


def ragged(page, where, found):  # noqa: F811
    page.wait_for_timeout(200)
    for kind, rows in page.evaluate(RAGGED):
        found.setdefault(kind, [where, *rows])


@pytest.mark.parametrize("width", [720, 1440])
def test_actions_shown_once_and_marks_on_a_page_are_in_line(page, tmp_path, monkeypatch, width):  # noqa: F811
    from sim_gui.services import shown
    from test_shown import SALT, visit
    from test_shown_page import Desk, action, side
    desk, found = Desk(page, tmp_path, monkeypatch), {}
    try:
        side(desk)
        page.locator(".shown-record").click()
        page.wait_for_timeout(900)
        desk.told = {"on": True, "steps": visit()}
        page.wait_for_timeout(1500)
        page.set_viewport_size({"width": width, "height": 860})
        ragged(page, "the recording", found)
        page.set_viewport_size({"width": 1440, "height": 860})
        page.locator('[data-shown="stop"]').first.click()
        page.locator(".shown-modal").wait_for()
        page.set_viewport_size({"width": width, "height": 860})
        ragged(page, "the recording put in order", found)
        page.locator('[data-action="shown-drop"]').click()
        page.keyboard.press("Escape")
        rows = [action(desk, command="счёт", schedule={"repeat": "monthly", "day": 1, "time": "10:00", "enabled": True}),
                desk.hub.save({**shown.begin(visit(), [], SALT), "name": "Отчёт для бухгалтерии за весь квартал", "command": "сводка-за-квартал"})]
        rows[0]["runs"] = [{"at": "2026-12-01T10:00:00", "by": "schedule", "state": state, "seconds": seconds, "step": 3, "files": files, "places": [], "note": ""}
                           for state, seconds, files in (("done", 4, ["invoice-1203.pdf"]), ("failed", 128, []), ("done", 11, ["a.pdf", "b.pdf"]))]
        desk.tell()
        page.evaluate("document.querySelector('#shown-link').click()")
        for row in rows:
            page.locator(f'.shown-list [data-id="{row["id"]}"]').click()
            ragged(page, f"the action {row['name']}", found)
        page.keyboard.press("Escape")
        page.locator("#prompt").fill("")
        page.locator("#prompt").press_sequentially("/с")
        ragged(page, "the menu at / with actions", found)
        assert page.locator("#command-picker .command-skill").count() >= 2
    finally:
        desk.bridge.close()
    assert not found, json.dumps(found, ensure_ascii=False, indent=1)


@pytest.mark.parametrize("width", [720, 1440])
def test_marks_on_a_page_are_in_line(page, width):  # noqa: F811
    from test_points_page import AFTER, PIXEL, point, side
    found = {}
    side(page)
    page.locator(".point-toggle").click()
    for selector, words in ((".cta", "Сделай зелёной"), ("h1", "Короче"), ("#cards .card:nth-child(1)", "Больше места вокруг")):
        point(page, selector)
        page.keyboard.type(words)
        page.keyboard.press("Enter")
    page.set_viewport_size({"width": width, "height": 860})
    ragged(page, "the marks", found)
    page.screenshot(path=str(ARTIFACTS / f"marks-{width}.png"))
    page.evaluate("document.querySelector('#send-button').click()")  # under the panel in a narrow window
    page.locator(".points-sent li").first.wait_for()
    ragged(page, "the marks sent", found)
    row = lambda label, state: {"label": label, "before": PIXEL, "after": PIXEL, "state": state}  # noqa: E731
    page.evaluate(AFTER, [{"message": "m", "number": number, "note": note, "items": [row(label, state)]}
                          for number, note, label, state in ((1, "Зелёная", "кнопка «Заказать»", "changed"), (2, "Короче, и без восклицания", "заголовок", "same"))])
    ragged(page, "the places after", found)
    assert not found, json.dumps(found, ensure_ascii=False, indent=1)


@pytest.mark.parametrize("width", [720, 1440])
def test_the_memory_is_in_line(tmp_path, width):
    import test_memory_page as mem
    made, found = mem.Desk(tmp_path), {}
    mem.fill(made.shared, made.own)
    with mem.playwright.sync_playwright() as pw:
        browser, page = mem.open_page(pw)
        made.show(page)
        page.set_viewport_size({"width": width, "height": 860})
        made.open()
        for tab in page.eval_on_selector_all('[data-action="memory-tab"]', "(nodes) => nodes.map((node) => node.dataset.tab)"):
            made.tab(tab)
            ragged(page, f"memory: {tab}", found)
        page.locator("#memory-new").click()
        ragged(page, "a note being written", found)
        browser.close()
    made.bridge.close()
    assert not found, json.dumps(found, ensure_ascii=False, indent=1)


@pytest.mark.parametrize("width", [720, 1440])
def test_the_watchers_are_in_line(world, page, width):  # noqa: F811
    from test_watch_page import sample
    found = {}
    world.bridge.shown.rows = [{"id": "a1", "name": "Счёт за месяц"}]
    rows = sample(world)
    page.set_viewport_size({"width": width, "height": 860})
    world.show()
    page.evaluate("document.querySelector('#watchers-link').click()")
    for row in rows:
        page.locator(f'.watch-list [data-id="{row["id"]}"]').first.click()
        ragged(page, f"the watcher {row['name']}", found)
    page.locator("#watch-edit").click()
    for step in ("scheme", "shown", "post"):
        page.locator(f'[data-do="{step}"]').click()
    ragged(page, "the form", found)
    assert not found, json.dumps(found, ensure_ascii=False, indent=1)
