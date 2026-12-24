"""Rows that stand under each other: what follows the name begins at the same place in all of them, like the commands of the
ready-made hooks or the words beside the commands at "/". Every page of Settings, the windows and the menus, narrow and wide."""
import json

import pytest

pytest.importorskip("playwright.sync_api")

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_secrets_page import filled  # noqa: E402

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
