"""axe-core over the app's main screens (WCAG 2.2, levels A and AA). What it finds and is known stands in axe_known.json with
the reason it is left; anything new fails, and so does a line of that list whose fault is gone. A clean run is no proof of
an accessible page: axe sees a good half of what a person would."""
from __future__ import annotations

import json
from pathlib import Path
import time
from types import SimpleNamespace

import pytest
from playwright.sync_api import expect

from sim_gui.services import external_models, machine_pilot
import test_locks_page
import test_secrets_page
import test_shown_page
from test_accessibility import PALE_HINTS
from test_code_blocks import chat, open_block, paste
from test_devices_page import machine
from test_devices_page import tab as devices  # noqa: F401 (fixture)
from test_finding_page import ORDER
from test_findings_panel import FindingPage
from test_frontend import builtin, page, preload  # noqa: F401 (fixture)
from test_honest_summary_page import CHECK, facts, tool
from test_honest_summary_page import show as show_turns
from test_own_model import computer, site, world  # noqa: F401 (fixtures)
from test_own_model_page import desk, setup  # noqa: F401 (fixture)
from test_program_hub import app, program  # noqa: F401 (fixture)
from test_program_page import ask  # noqa: F401 (fixture)
from test_points_page import AFTER, PIXEL, point, side
from test_programs_page import open_chat, tab, talk  # noqa: F401 (fixture)
from test_strong_help_page import ADVICE, OFFER
from test_strong_help_page import show as show_help
from test_study_page import world as learning  # noqa: F401 (fixture)
from test_study_probe_hub import Many
from test_study_probe_page import follow, solve
from test_turn_timeline_page import LOSSES, USUAL
from test_turn_timeline_page import shown as show_timeline
from test_watch_page import COIN, sample
from test_watch_page import world as watched  # noqa: F401 (fixture)

axe = pytest.importorskip("axe_playwright_python", reason="axe-core comes with the development packages: pip install axe-playwright-python")
SCRIPT = (Path(axe.__file__).parent / "axe.min.js").read_text(encoding="utf-8")
KNOWN = json.loads(Path(__file__).with_name("axe_known.json").read_text(encoding="utf-8"))
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
# What is wrong and with what: the element by its own marks, not by its place, which changes with every row above it.
RUN = """async (rules) => {
  const told = await axe.run(document, { runOnly: { type: 'tag', values: rules }, resultTypes: ['violations'] });
  const mark = (node) => { if (!node) return '?'; const data = ['action', 'setting', 'tab'].filter((key) => node.dataset?.[key]).map((key) => `[${key}=${node.dataset[key]}]`).join('');
    return node.localName + (node.id ? '#' + node.id : '') + (data || [...node.classList].map((name) => '.' + name).join('')); };
  return told.violations.flatMap((rule) => rule.nodes.map((node) => { const found = document.querySelector(node.target[0]);
    return [rule.id, mark(found?.className || found?.id || found?.dataset.action ? found : found?.parentElement) + (found?.className || found?.id || found?.dataset.action ? '' : ' > ' + found?.localName), (node.any[0] || node.all[0] || node.none[0] || {}).message || rule.help]; })); }"""

# Fields whose edge is not seen at 3:1 (WCAG 1.4.11): their own, or that of the box they stand in, to what is on either side of it.
EDGES = r"""() => {
  const parts = (color) => { const p = color.match(/[\d.]+/g).map(Number); return p.length < 4 ? [...p, 1] : p; };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const ground = (node) => { const layers = []; for (let at = node; at; at = at.parentElement) { const c = parts(getComputedStyle(at).backgroundColor); if (c[3]) layers.push(c); if (c[3] === 1) break; } return layers.reverse().reduce((under, top) => over(top, under), [255, 255, 255, 1]); };
  const light = (color) => { const [r, g, b] = color.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (one, other) => { const [low, high] = [light(one), light(other)].sort((a, b) => a - b); return (high + 0.05) / (low + 0.05); };
  const told = [];
  for (const field of document.querySelectorAll('input:not([type=hidden], [type=checkbox], [type=radio], [type=range], [type=file]), textarea, .inline-select-trigger, select')) {
    const box = field.getBoundingClientRect(), style = getComputedStyle(field);
    if (!box.width || !box.height || style.visibility === 'hidden' || field.closest('[aria-hidden=true], [inert]')) continue;
    // A message in pieces is one field: its words have the frame that goes round all of them, however high it is.
    if (!field.matches('.code-area') && field.closest('.composer .prompt-parts.has-code')) continue;
    let best = 0;
    for (let at = field, up = 0; at && up < 4 && at.offsetHeight <= box.height + 160; at = at.parentElement, up++) {
      const own = getComputedStyle(at);
      if (!parseFloat(own.borderTopWidth) || own.borderTopStyle === 'none') continue;
      const edge = over(parts(own.borderTopColor), ground(at));
      best = Math.max(best, contrast(edge, ground(at.parentElement)), contrast(edge, ground(at)));
    }
    if (best < 3) told.push(['field-edge', field.localName + (field.id ? '#' + field.id : [...field.classList].map((name) => '.' + name).join('')), 'seen at ' + best.toFixed(2)]);
  }
  return told; }"""

# Two controls with an edge or a ground of their own, side by side and closer than 8 px: they look like one, and are easy to miss.
CLOSE = r"""() => {
  const clear = (colour) => colour === 'transparent' || /,\s*0\)$/.test(colour), told = [];
  const mark = (node) => node.localName + (node.id ? '#' + node.id : [...node.classList].slice(0, 2).map((name) => '.' + name).join(''));
  const there = (node) => { const box = node.getBoundingClientRect(), style = getComputedStyle(node); if (box.width < 5 || box.height < 5 || !node.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
    const at = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2); if (!at || !node.contains(at)) return false; // scrolled away under something else
    return !clear(style.backgroundColor) || (parseFloat(style.borderTopWidth) > 0 && style.borderTopStyle !== 'none' && !clear(style.borderTopColor)); };
  const root = [...document.querySelectorAll('#modal-root .modal, #modal-root .settings-confirm')].pop() || document.body;
  const controls = [...root.querySelectorAll('button, input:not([type=hidden], [type=checkbox], [type=radio], [type=range]), textarea, a.btn')].filter(there);
  for (const one of controls) for (const next of controls) {
    if (one === next || one.contains(next) || next.contains(one)) continue;
    const a = one.getBoundingClientRect(), b = next.getBoundingClientRect(), apart = b.left - a.right, beside = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    if (beside > 0.6 * Math.min(a.height, b.height) && apart > -1 && apart < 7.5) told.push(['too-close', `${mark(one)} | ${mark(next)}`, `${Math.round(apart * 10) / 10} px between "${one.textContent.trim().slice(0, 30)}" and "${next.textContent.trim().slice(0, 30)}", in ${mark(one.parentElement)}`]);
  }
  return told; }"""

# A button with an edge or a ground of its own that touches the words beside, above or below it: a line of a long text that ran on into it.
STUCK = r"""() => {
  const clear = (colour) => colour === 'transparent' || /,\s*0\)$/.test(colour), told = [], seen = new Set();
  const mark = (node) => node.localName + (node.id ? '#' + node.id : [...node.classList].slice(0, 2).map((name) => '.' + name).join(''));
  const shows = (node) => node.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  const root = [...document.querySelectorAll('#modal-root .modal, #modal-root .settings-confirm')].pop() || document.body, words = [];
  // Seen where it stands: not scrolled away, and no line of a long text folded under "Show more".
  const onTop = (box, node) => { const at = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2); return !!at && node.contains(at); };
  for (const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); walk.nextNode();) {
    const text = walk.currentNode, at = text.parentElement;
    if (!text.data.trim() || !at || !shows(at) || at.closest('button, select, textarea, script, style, .btn, [aria-hidden=true]')) continue;
    const range = document.createRange();
    range.selectNodeContents(text);
    for (const box of range.getClientRects()) if (box.width > 2 && box.height > 5 && onTop(box, at)) words.push([box, at]);
  }
  for (const node of root.querySelectorAll('button, .btn')) {
    if (node.matches('.secret-spot, .point-layer *')) continue; // stands in a text for its letters; lies on the picture of a page
    const box = node.getBoundingClientRect(), style = getComputedStyle(node);
    if (box.width < 5 || box.height < 5 || !shows(node) || node.closest('[aria-hidden=true]') || !onTop(box, node)) continue;
    if (clear(style.backgroundColor) && !(parseFloat(style.borderTopWidth) > 0 && style.borderTopStyle !== 'none' && !clear(style.borderTopColor))) continue;
    for (const [line, at] of words) {
      if (node.contains(at) || at.contains(node) && getComputedStyle(at).display === 'inline') continue;
      const along = Math.min(box.right, line.right) - Math.max(box.left, line.left), beside = Math.min(box.bottom, line.bottom) - Math.max(box.top, line.top);
      const apart = Math.max(line.left - box.right, box.left - line.right), over = Math.max(line.top - box.bottom, box.top - line.bottom);
      const gap = beside > 5 && apart > -1 && apart < 4.5 ? apart : along > 10 && over > -1 && over < 3 ? over : null, key = mark(node) + mark(at);
      if (gap === null || seen.has(key)) continue;
      seen.add(key);
      told.push(['stuck', `${mark(node)} | ${mark(at)}`, `${Math.round(gap * 10) / 10} px between "${node.textContent.trim().slice(0, 30)}" and "${at.textContent.trim().slice(0, 40)}"`]);
    }
  }
  return told; }"""

# What a checker does not look at: a choice told by its look alone, tabs without their panel, buttons that sound the same.
WORDS = r"""() => {
  const seen = (node) => { const box = node.getBoundingClientRect(); return box.width && box.height && getComputedStyle(node).visibility !== 'hidden' && !node.closest('[aria-hidden=true], [inert]'); };
  const mark = (node) => node.localName + (node.id ? '#' + node.id : ['action', 'tab', 'key'].filter((key) => node.dataset?.[key]).map((key) => `[${key}=${node.dataset[key].slice(0, 24)}]`).join('') || [...node.classList].map((name) => '.' + name).join(''));
  const name = (node) => (node.getAttribute('aria-label') || node.textContent.trim() || node.labels?.[0]?.textContent || node.title).trim();
  const all = (what) => [...document.querySelectorAll(what)].filter(seen), told = [];
  for (const node of all('button, [role=button], a[href], [tabindex="0"]')) {
    const look = [...node.classList].filter((one) => ['chosen', 'on', 'active', 'selected', 'current', 'checked'].includes(one));
    if (look.length && !['pressed', 'selected', 'checked', 'current', 'expanded'].some((one) => node.hasAttribute('aria-' + one))) told.push(['chosen-by-look', mark(node), 'only its look says: ' + look]);
  }
  for (const node of all('[role=tablist], [role=radiogroup], [role=menu], [role=dialog], [role=alertdialog]')) if (!node.hasAttribute('aria-label') && !document.getElementById(node.getAttribute('aria-labelledby'))) told.push(['no-name', mark(node), node.getAttribute('role')]);
  for (const node of all('[role=tab]')) if (document.getElementById(node.getAttribute('aria-controls'))?.getAttribute('role') !== 'tabpanel') told.push(['tab-without-panel', mark(node), '']);
  for (const list of all('[role=tablist]')) if ([...list.querySelectorAll('[role=tab]')].filter((tab) => tab.tabIndex === 0).length !== 1) told.push(['tab-stops', mark(list), 'one tab of a row is a stop']);
  const root = [...document.querySelectorAll('#modal-root .modal, #modal-root .settings-confirm, body > dialog')].pop() || (parent !== window ? document.body : null), same = {};  // a block's frame: all of it
  for (const node of root ? root.querySelectorAll('button:not([role=tab], [role=radio], [role=option]), input[type=checkbox]') : []) if (seen(node)) (same[name(node)] ||= []).push(node);
  for (const [one, nodes] of Object.entries(same)) if (nodes.filter((node) => !node.hasAttribute('aria-describedby')).length > 1) told.push(['same-name', mark(nodes[0]), nodes.length + ' times: ' + one.slice(0, 60)]);
  return told; }"""


class Walk:
    def __init__(self, page):  # noqa: F811
        self.page, self.found = page, {}
        page.evaluate(SCRIPT)

    def look(self, screen):
        self.page.wait_for_timeout(250)  # colours fade in
        for rule, what, why in self.page.evaluate(RUN, RULES) + self.page.evaluate(EDGES) + self.page.evaluate(PALE_HINTS) + self.page.evaluate(WORDS) + self.page.evaluate(CLOSE) + self.page.evaluate(STUCK):
            self.found.setdefault(f"{rule}: {what}", f"on the screen \"{screen}\": {why}")

    def settle(self, theme):
        new = {key: why for key, why in self.found.items() if key not in KNOWN}
        assert not new, json.dumps(new, ensure_ascii=False, indent=1)
        return set(self.found)


def dress(page, theme):  # noqa: F811
    page.evaluate("(theme) => { const f = window.__fixture; f.settings.theme = theme; f.send('settings', f.settings); }", theme)


HELPERS = """() => { const s = window.__fixture.session;
  const agent = (id, name, status) => ({ id, name, status, task: 'Look at the cart', stats: { model_calls: 3, ctx_tokens: 1200, ctx_limit: 32000 }, messages: [{ id: 'm' + id, role: 'assistant', complete: status !== 'running', blocks: [{ type: 'content', text: 'Looking at `cart.py`, as [the plan](https://example.com) says.' }] }] });
  s.subagents = { a1: agent('a1', 'Scout', 'running'), a2: agent('a2', 'Reviewer', 'completed'), a3: agent('a3', 'Tester', 'error') };
  const other = { id: 'other', title: 'Another chat', project: 'F:/work/atlas', status: 'idle', created: s.created, updated: s.updated, options: {}, stats: {}, subagents: {}, messages: [{ id: 'x', role: 'user', text: 'Hello', attachments: [] }] };
  s.messages.at(-1).blocks.push({ type: 'content', text: 'More in [the documentation](https://example.com/docs) of the project.' });
  Object.assign(other, { agents_running: 2 }); s.agents_running = 1;
  window.__fixture.sessions.push(other);
  window.__fixture.send('session_summary', other);
  window.__fixture.emit(); }"""
CARD = """() => { const s = window.__fixture.session; s.status = 'waiting'; s.question = { id: 'q1', kind: 'tool_confirm', message: 'run_command', call: { name: 'run_command', args: { cmd_command: 'pytest -q' } },
  view: { title: 'Edit a file', rows: [['File', 'cart.js']], notes: [], options: {}, args: 0, diff: ['@@ -3,3 +3,3 @@', ' const items = [];', '-let sum = 0;', '+let sum = 1;', '… (+12)'] } }; window.__fixture.emit(); }"""


@pytest.fixture(scope="module")
def seen():
    """What was found in both themes, for the list to be held to."""
    return {}


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_chat_and_its_windows(page, theme, seen):  # noqa: F811
    dress(page, theme)
    walk = Walk(page)
    page.wait_for_timeout(400)
    walk.look("start")
    page.locator('[data-action="session"]').first.click()
    page.evaluate(HELPERS)
    walk.look("chat with helpers")
    page.evaluate(CARD)
    expect(page.locator("#question")).to_be_visible()
    walk.look("a card asks")
    page.evaluate("() => { const s = window.__fixture.session; s.question = { id: 'q-screen', kind: 'text', message: 'Which window?', on_screen: true }; window.__fixture.emit(); }")
    expect(page.locator('[data-action="screen-answer"]')).to_be_visible()
    walk.look("a question about the screen")
    page.evaluate("() => { const s = window.__fixture.session; s.status = 'running'; s.question = null; window.__fixture.emit(); }")
    walk.look("the agent works")
    page.locator('[data-action="agent-tab"][data-id="a1"]').first.click()
    walk.look("a helper's tab")
    page.locator("#code-tab").click()
    page.evaluate("(blocks) => { const s = window.__fixture.session; s.status = 'idle'; s.messages.push({ id: 'refused', role: 'assistant', complete: true, blocks }); window.__fixture.emit(); }",
                  [{"type": "error", "key": "modelNoCompany", "text": "x", "detail": "Error code: 404 - No endpoints found matching your data policy. Configure: https://openrouter.ai/settings/privacy"},
                   {"type": "notice", "key": "mcpServerFailed", "text": "x", "params": {"name": "files"}}])
    expect(page.locator(".with-act button")).to_have_count(2)
    walk.look("an answer that failed, with what can be done about it")
    page.locator('.topbar [data-action="toggle-details"]').click()
    for name in ("changes", "files", "activity", "subagents", "browser"):
        page.locator(f'.details-tabs [data-tab="{name}"]').click()
        walk.look(f"panel: {name}")
    for name in ("add-menu", "permission-menu", "mode-menu", "model-menu", "folder-menu", "session-menu"):
        page.locator(f'#conversation [data-action="{name}"]').first.click()
        walk.look(f"menu: {name}")
        page.keyboard.press("Escape")
    page.locator('[data-action="session"][data-id="other"]').first.click(button="right")
    walk.look("menu of a chat in the list")
    beside = page.locator('#popover [data-action="split-open"]')
    beside.click()
    walk.look("a second chat beside the first")
    page.locator('[data-action="split-close"]').click()
    for keys, name in (("Control+K", "search"), ("Control+Shift+P", "palette"), ("F1", "keys")):
        page.keyboard.press(keys)
        expect(page.locator(".modal")).to_be_visible()
        walk.look(f"window: {name}")
        page.keyboard.press("Escape")
        expect(page.locator(".modal")).to_have_count(0)
    page.keyboard.press("Control+Shift+P")
    page.locator("#palette-search").fill("импорт")
    expect(page.locator("#palette-assign")).to_be_visible()
    walk.look("window: palette, a line without a key")
    page.locator("#palette-assign").click()
    expect(page.locator("#own-key-press")).to_be_focused()
    walk.look("window: a key for a line of the palette")
    page.keyboard.press("Escape")
    for name in ("schemes-open", "notebook", "bookmarks-open", "instructions"):
        page.locator(f'.sidebar [data-action="{name}"]').first.click()
        expect(page.locator(".modal")).to_be_visible()
        walk.look(f"window: {name}")
        page.keyboard.press("Escape")
        expect(page.locator(".modal")).to_have_count(0)
    seen.setdefault("chat", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_code_in_a_message(page, theme, seen):  # noqa: F811
    dress(page, theme)
    walk = Walk(page)
    code = "\n".join(f"line_{n} = call({n})" for n in range(30))
    chat(page, f"Вот:\n```python\n{code}\n```\nчто не так?")
    page.locator("#prompt").click()
    page.keyboard.insert_text("Смотри:")
    page.keyboard.press("Shift+Enter")
    open_block(page.keyboard, code)
    walk.look("a message with code, being written and sent")
    page.locator(".code-part .code-lang").first.click()
    walk.look("menu: the language of the code")
    page.keyboard.press("Escape")
    page.evaluate("document.querySelector('#prompt').value = ''")
    page.locator("#prompt").click()
    paste(page, "def pay(cart):\n    total = cart.total()\n    return total")
    walk.look("pasted code, offered a block")
    seen.setdefault("code in a message", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_files_and_what_has_changed_in_them(page, theme, seen):  # noqa: F811
    from test_files_page import files, give, open_change, open_files_tab
    dress(page, theme)
    walk = Walk(page)
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.locator('.message.assistant').last.hover()
    page.locator('.message.assistant').last.locator('[data-action="message-regenerate"]').click()
    expect(page.locator(".settings-confirm")).to_be_visible()
    walk.look("window: whether to answer again")
    page.keyboard.press("Escape")
    give(page)
    files(page)
    for path in ("img/other.png", "img/0.npy", "labels.npy", "hit.wav", "prices.csv", "bench.csv", "logo.svg", "img/big.png", "model.bin", ".secret.png"):
        open_change(page, path)
        walk.look(f"changes: {path}")
    page.locator('.changes-page-file[data-path="prices.csv"]').click()
    page.locator(".look-switch button").last.click()
    walk.look("changes: a table as its text")
    page.locator(".look-switch button").first.click()
    page.locator("#code-tab").click()
    tab = open_files_tab(page)
    walk.look("files: nothing open")
    tab.locator('[data-path="img"]').click()
    tab.locator('[data-path="img/0.jpg"]').click()
    expect(tab.locator(".look-side img")).to_be_visible()
    walk.look("files: a picture")
    tab.locator('[data-path="README.md"]').click()
    walk.look("files: the beginning of a long text")
    tab.locator('[data-path="bench.csv"]').click()
    tab.locator('.files-row[data-path="bench.csv"]').click(button="right")
    walk.look("menu of a file")
    page.keyboard.press("Escape")
    page.locator(".files-find").fill("0.")
    expect(tab.locator(".files-row.found").first).to_be_visible()
    walk.look("files: found by a name")
    page.locator(".files-find").fill("nothing")
    expect(tab.locator(".sidebar-empty")).to_be_visible()
    walk.look("files: nothing found")
    seen.setdefault("files", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_companies_behind_a_model(page, theme, seen):  # noqa: F811
    from test_openrouter_shields_page import ROWS, RULES, opened, shield
    dress(page, theme)
    walk = Walk(page)
    helper = {"id": "one", "name": "Helper", "model": "a/b", "api_provider": "openrouter", "host": "https://openrouter.ai/api/v1", "access": "read"}
    opened(page, [*ROWS, {**ROWS[0], "tag": "calm/fp8/eu"}], {**RULES, "calm/fp8/eu": RULES["calm/fp8"]}, external_agents=[helper])
    shield(page, "keeper").click()
    walk.look("the companies: a card")
    for tag in ("keeper", "calm/fp8"):
        page.locator(f'[data-pp-row="{tag}"] .pp-number').first.click()
    page.locator('[data-pp-zdr="on"]').check()
    walk.look("the companies: only those who keep nothing")
    page.locator('[data-or-tag="new"]').focus()
    page.keyboard.press("Enter")
    walk.look("the companies: a card of one that is not confirmed")
    seen[theme] = seen.get(theme, set()) | walk.settle(theme)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_pages_of_settings(page, theme, seen):  # noqa: F811
    dress(page, theme)
    walk = Walk(page)
    page.locator('.sidebar [data-action="settings"]').click()
    for name in page.eval_on_selector_all('[data-action="settings-tab"]', "(nodes) => nodes.map((node) => node.dataset.tab)"):
        page.locator(f'#settings-nav-tabs [data-tab="{name}"]').click()
        walk.look(f"settings: {name}")
    seen.setdefault("settings", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_copy_that_a_command_has_installed(page, theme, seen):  # noqa: F811
    """Its own servers on their way and not come, the shortcut of each system, and the command that updates it."""
    from test_package_page import UPDATE, servers
    dress(page, theme)
    walk = Walk(page)
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('#settings-nav-tabs [data-tab="mcp"]').click()
    servers(page, ["network", "browser"], told=True)
    walk.look("package: servers on their way")
    servers(page, ["network", "browser"], "ERROR: No matching distribution")
    walk.look("package: servers that did not come")
    page.locator('#settings-nav-tabs [data-tab="devices"]').click()
    page.evaluate("""() => window.__fixture.send('devices', { on: false, available: false, state: 'off', coming: true, coming_trouble: 'ERROR: No matching distribution', machines: [], requests: [] })""")
    walk.look("package: what devices run on did not come")
    for system in ("mac", "linux"):
        page.evaluate("(system) => { const f = window.__fixture; f.settings.can_make_shortcut = system; f.send('settings', f.settings); }", system)
        page.locator('#settings-nav-tabs [data-tab="mcp"]').click()
        page.locator('#settings-nav-tabs [data-tab="about"]').click()
        walk.look(f"package: the shortcut on {system}")
    page.evaluate(UPDATE)
    walk.look("package: the command that updates it")
    seen.setdefault("package", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_forms_of_settings(page, theme, seen):  # noqa: F811
    """What a page of Settings shows once something in it is pressed: a list to choose from, a form, a mistake, what a check came to."""
    dress(page, theme)
    page.evaluate("""() => { const f = window.__fixture; window.__fixtureServerModels = ['gpt-oss-20b', 'qwen3-coder'];
      f.settings.proxies = [{ id: 'p1', name: 'us-1', kind: 'socks5', host: 'proxy.example.com', port: 1080, url: 'http://127.0.0.1:47920', defaults: ['http'], has_login: true, note: 'Work' },
        { id: 'p2', name: 'de-1', kind: 'http', host: 'proxy.example.net', port: 8080, url: 'http://127.0.0.1:47921', defaults: [], enabled: false }];
      f.webhooks = { enabled: true, host: '127.0.0.1', port: 8787, public_url: '', running: true, error: '', base_url: 'http://127.0.0.1:8787', schemes: [{ id: 's1', name: 'Parser repair' }],
        hooks: [{ id: 'h1', name: 'CI', scheme: '', project: 'F:/work/atlas', instructions: 'Look', permission_mode: 'plan', enabled: true, url: 'http://127.0.0.1:8787/hooks/h1', last: { status: 'done', finished: 1 }, running: ['r'] },
          { id: 'h2', name: 'Night', scheme: 's1', project: '', instructions: '', permission_mode: 'plan', enabled: false, url: 'http://127.0.0.1:8787/hooks/h2', last: null, running: [] }] };
      f.settings.hooks = [{ id: 'off', event: 'pre_tool_use', match: 'read_file', command: 'python check.py', timeout: 30, enabled: false }];
      Object.assign(f.settings, { permission_allow: ['run_command(git status*)', 'read_file'], permission_deny: ['write_file(.env)'], mcp_approvals: [{ server: 'browser', tool: 'browser_click', args: null }] });
      f.send('settings', f.settings); }""")
    walk = Walk(page)
    press = lambda action, more="": page.locator(f'#settings-main [data-action="{action}"]{more}').first.click()  # noqa: E731
    tab = lambda name: page.locator(f'#settings-nav-tabs [data-tab="{name}"]').click()  # noqa: E731
    page.locator('.sidebar [data-action="settings"]').click()
    page.evaluate("() => { window.__fixture.heldKeys = ['Ctrl+Alt+S']; Object.assign(window.__fixture.settings, { screen_key: 'Ctrl+Alt+S', screen_hosts: ['openrouter.ai:443'] }); window.__fixture.send('settings', window.__fixture.settings); }")
    tab("shortcuts")
    page.locator("[data-screen-key]").press("Control+Alt+s")
    expect(page.locator('#screen-key-wrong [data-action="screen-key-use"]')).to_be_visible()
    walk.look("keys: one that another program has")
    page.evaluate("""() => { const f = window.__fixture; f.settings.own_shortcuts = [{ id: 'a', keys: 'Alt+Q', action: 'command', value: 'previous-chat' }, { id: 'b', keys: 'Alt+1', action: 'text', value: 'Run the tests', send: true },
      { id: 'c', keys: '', action: 'chat', value: 'gone', label: 'An old chat' }]; f.send('settings', f.settings); }""")
    press("own-key-add")
    page.locator("#own-key-press").press("Control+k")
    walk.look("keys of one's own: one that is taken")
    press("own-key-try")
    page.locator("#own-key-find").fill("модел")
    walk.look("keys of one's own: what it does")
    page.locator('.own-key-option').first.click()
    press("own-key-done")
    press("own-key-edit", '[data-id="b"]')
    walk.look("keys of one's own: a text")
    press("own-key-cancel")
    tab("hooks")
    press("hook-add")
    press("hook-ready")
    press("hook-pick")
    walk.look("hooks: the list of tools")
    page.evaluate("window.__fixture.hookTry = { kind: 'failed', text: 'no such file' }")
    press("hook-try", '[data-index="2"]')
    expect(page.locator(".hook-tried")).to_be_visible()
    press("hook-rule")
    page.locator("#hook-0-match").fill("mcp__(")
    walk.look("hooks: a rule of one's own, and a check that failed")
    tab("permissions")
    press("rule-tool")
    walk.look("rules: the list of tools")
    page.locator('.rule-option[data-value="read_file"]').click()
    walk.look("rules: a rule about files")
    press("rule-edit")  # over a rule begun and not saved
    walk.look("rules: asked about the one begun")
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    press("rule-by-hand")
    page.locator("#rule-text").fill("a b")
    press("rule-save")
    expect(page.locator(".field-wrong")).to_be_visible()
    walk.look("rules: a mistake in one")
    tab("mcp")
    page.locator("#mcp-config-editor > summary").click()
    for _ in range(2):
        press("mcp-pair-add")
    press("mcp-save")
    page.locator(".mcp-tool-list > summary").first.click()
    page.locator("#mcp-rule-editor > summary").click()
    press("mcp-rule-tool")
    walk.look("the form of an MCP server and of its rule")
    tab("provider")
    page.locator('[data-model-field="main"] [data-model-show]').click()
    expect(page.locator(".model-menu [data-model-name]")).to_have_count(2)
    page.keyboard.press("ArrowDown")
    walk.look("the list of models")
    tab("voice")
    page.evaluate("Object.assign(document.querySelector('#voice-check-result'), { textContent: 'The server did not answer', className: 'connection-result error' })")
    page.locator('.inline-select-trigger[data-select="setting-speech_engine"]').click()
    page.locator(".inline-select-menu [role=option]").last.click()
    walk.look("voice: a speech server")
    tab("webhooks")
    walk.look("webhooks")
    press("webhook-edit")
    walk.look("the form of a webhook")
    page.locator('[data-hook="new_token"]').check()
    press("webhook-save")
    expect(page.locator(".webhook-token")).to_be_visible()
    walk.look("the token of a webhook")
    tab("proxies")
    press("proxy-check")
    expect(page.locator(".proxy-ok")).to_be_visible()
    walk.look("proxies")
    press("proxy-edit")
    page.locator("#proxy-port").fill("")
    press("proxy-save")
    expect(page.locator(".field-wrong")).to_be_visible()
    walk.look("the form of a proxy")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    walk.look("a question over Settings")
    seen.setdefault("forms", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_timeline_in_both_views(page, theme, seen):  # noqa: F811
    """The block stands in a frame of its own, so everything is looked at from inside it."""
    found = {}
    for view in ("steps", "lanes"):
        preload(page, [builtin("turn-timeline", view), builtin("context-breakdown")])
        dress(page, theme)
        page.locator('.sidebar [data-action="settings"]').click()
        page.locator('#settings-nav-tabs [data-tab="extensions"]').click()
        expect(page.locator(".ext-views input")).to_have_count(2)
        outside = Walk(page)
        outside.look("the view of an extension")
        page.keyboard.press("Escape")
        live = ("const losses = (() => { " + LOSSES + " return losses; })(); " + USUAL +
                " const live = { ...usual, id: 'live', title: 'Going on', started: t + 1, ended: null, spans: [...usual.spans, s('tools', 'tool', 90, 91, 'grep', { failed: true }), s('tools', 'tool', 96, null, 'web_fetch')] }; RETURN [losses, usual, live]")
        block = show_timeline(page, live, "en", view)
        dress(page, theme)
        inside = Walk(next(one for one in page.frames if one.url.endswith("extension.html") and one.evaluate("!!document.querySelector('.tl')")))
        inside.page.evaluate("document.documentElement.style.background = 'var(--bg)'")  # from in there the ground of the app is not seen
        inside.look(f"timeline, {view}: a turn that runs")
        for name in ("Where the cache went", "Fix the parser"):
            block.locator(".tl-turn, .turn", has_text=name).click()
            inside.look(f"timeline, {view}: {name}")
        if view == "steps":
            block.locator(".tl-row", has_text="Reviewer").focus()
            page.keyboard.press("Enter")
        else:
            block.locator(".plot").focus()
            page.keyboard.press("+")
            page.keyboard.press("ArrowRight")
        inside.look(f"timeline, {view}: nearer")
        found.update(outside.found | inside.found)
    walk = Walk(page)
    walk.found = found
    seen.setdefault("timeline", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_screens_of_a_security_program(talk, theme, seen):  # noqa: F811
    dress(talk, theme)
    talk.evaluate("(names) => window.fixtureAnswers.push(...names)", list(FindingPage.METHODS))
    talk.app.program_hub.finding_save(talk.session, {**ORDER, "impact": "Names and addresses.", "evidence_title": "The answer", "evidence": "GET /orders/7\n200"})
    walk = Walk(talk)
    open_chat(talk)
    talk.locator("#program-badge").click()
    walk.look("card of a program")
    talk.keyboard.press("Escape")
    talk.locator('.topbar [data-action="toggle-details"]').click()
    talk.locator('.details-tabs [data-tab="findings"]').click()
    talk.locator(".fd-item").first.click()
    walk.look("a finding")
    talk.locator('[data-action="finding-edit"]').first.click()
    walk.look("form of a finding")
    talk.locator('[data-action="finding-cancel"]').click()
    talk.locator('.sidebar [data-action="settings"]').click()
    talk.locator('[data-action="settings-tab"][data-tab="bounty"]').click()
    walk.look("programs")
    talk.locator('[data-action="bounty-edit"]').first.click()
    talk.locator("#bounty-take").click()
    walk.look("form of a program")
    talk.locator('[data-action="bounty-back"]').click()
    talk.locator("#bounty-tab-journal").click()
    walk.look("journal of a program")
    seen.setdefault("program", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_watchers(watched, page, theme, seen):  # noqa: F811
    sample(watched)
    link = watched.show(theme=theme)
    walk = Walk(page)
    link.click()
    expect(page.locator(".watch-journal li").first).to_be_visible()
    walk.look("the watchers")
    page.locator(".watch-row").nth(2).click()
    walk.look("a watcher that cannot look")
    page.locator("#watch-new").click()
    page.locator("#watch-kind-json").click()
    page.locator("#watch-address").fill(COIN)
    page.locator("#watch-try").click()
    expect(page.locator(".watch-choices:visible")).to_have_count(1)  # under its button, or beside the form in a wide window
    for name in ("agent", "channel", "scheme", "post"):
        page.locator(f'[data-do="{name}"]').click()
    page.locator("#watch-when-add").click()
    page.locator("#watch-judge").check()
    page.locator("#watch-quiet").check()
    walk.look("the form of a watcher")
    seen.setdefault("watchers", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_learning_tab(learning, page, theme, seen):  # noqa: F811
    link = learning.show(theme=theme)
    walk = Walk(page)
    link.click()
    walk.look("learning, with no course yet")
    page.locator("#study-goal").fill("Считать в уме")
    page.locator("#study-goal").press("Enter")
    learning.heard()
    page.locator(".st-step").first.click()
    walk.look("the plan of a course")
    page.locator('[data-action="study-accept"]').click()
    learning.heard()
    walk.look("a course")
    page.locator('[data-action="study-another"]').first.click()
    learning.models.changed = {"add": [{"after": 1, "title": "Вычитание", "can": "вычитает", "about": "до ста", "by": ["number"]}], "out": [4], "every": "Больше про деньги", "say": "Добавлю вычитание."}
    page.locator("#study-wishes-text").fill("Хочу вычитание")
    page.locator("#study-wishes-text").press("Enter")
    expect(page.locator("#study-wish-yes")).to_be_visible()
    for note in ("Сначала дойди до десяти", "Потом прибавь остаток"):
        page.locator("#study-note").fill(note)
        page.locator("#study-note").press("Enter")
    page.locator("#study-notes [data-action='study-note-edit']").first.click()
    walk.look("another lesson, a wish and notes")
    page.locator('#study-wishes [data-action="study-wish-answer"]').last.click()
    page.locator("#study-today .st-row .primary").first.click()
    page.locator("#study-seen").click()
    walk.look("the new thing of a lesson")
    page.locator("#study-next").click()
    page.locator("#study-answer").fill("1000")
    page.locator("#study-sure").click()
    learning.settle()
    page.locator("#study-hint").click()
    page.locator("#study-more").click()
    page.locator("#study-talk").fill("Почему?")
    page.locator("#study-talk").press("Enter")
    learning.settle()
    walk.look("a task with a mistake, a hint and the Teacher")
    seen.setdefault("study", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_check_before_a_course(learning, page, theme, seen, monkeypatch):  # noqa: F811
    class Both(Many):  # two things done by hand, the rest by tasks
        def map(self, system, user):
            told = json.loads(super().map(system, user))
            for row in told["steps"][:2]:
                row.update(kind="hands", by=["do"])
            return json.dumps(told, ensure_ascii=False)
    learning.models = Both()
    monkeypatch.setattr(external_models, "ask", learning.models)
    follow(learning, page)
    link = learning.show(theme=theme)
    walk = Walk(page)
    link.click()
    page.locator("#study-choices .inline-select-trigger").first.click()
    walk.look("the level, with the check to choose")
    page.locator(".inline-select-noted").click()
    page.locator("#study-goal").fill("Считать в уме")
    page.locator("#study-goal").press("Enter")
    learning.heard()
    expect(page.locator(".st-say")).to_have_count(2)
    page.locator("#study-say-s1-yes").check(force=True)
    page.locator("#study-probe-said").click()
    expect(page.locator(".st-say .field-wrong")).to_be_visible()
    walk.look("questions of a check, one without an answer")
    page.locator("#study-say-s2-hard").check(force=True)
    page.locator("#study-probe-said").click()
    learning.heard()
    expect(page.locator("#study-sure")).to_be_visible()
    page.locator("#study-sure").click()
    walk.look("a task of a check")
    solve(learning, page, known=7)
    page.locator("#study-answers-open").click()
    page.locator("#study-found li .btn").first.click()
    walk.look("the outcome of a check with its answers")
    page.locator('[data-action="study-probe-use"]').click()
    learning.heard()
    walk.look("a course after a check")
    seen.setdefault("study", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_locks_and_the_secrets(page, theme, seen):  # noqa: F811
    dress(page, theme)
    test_locks_page.filled(page, home=True)
    test_secrets_page.filled(page)
    walk = Walk(page)
    test_locks_page.settings(page)
    expect(page.locator(".journal tbody tr")).to_have_count(6)
    walk.look("locks")
    page.locator("#locks-tab-secrets").click()
    page.locator("#secret-path").fill("src/config.py")
    page.locator('[data-action="secret-look"]').click()
    page.locator(".secret-code .secret-spot.doubt").click()
    walk.look("secrets and a file as the model sees it")
    page.locator('[data-action="secret-find"]').click()
    walk.look("secrets found in the project")
    page.locator(".secret-row").first.locator('[data-action="secret-edit"]').click()
    walk.look("form of a secret")
    page.keyboard.press("Escape")
    expect(page.locator(".secret-row.editing")).to_have_count(0)  # the form alone
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    if page.locator('[data-action="settings-discard"].danger').count():  # "Cancel" at the bottom of the window does the same
        page.locator('[data-action="settings-discard"].danger').click()
    expect(page.locator(".modal")).to_have_count(0)
    page.evaluate("() => { window.__fixture.session.locks_read = ['.env']; }")
    page.locator('[data-action="session"]').first.click()
    for kind, (title, rows, _buttons) in {**test_locks_page.CARDS, "secret_use": ("Put the secret in?", [["Where", "db.shop.local"]], [])}.items():
        page.evaluate("""([kind, title, rows]) => { const s = window.__fixture.session; s.status = 'waiting';
          s.question = { id: 'q-' + kind, kind, keep: true, message: title, view: { title, rows, notes: ['A word about it.'], args: 0, options: {} } }; window.__fixture.emit(); }""", [kind, title, rows])
        expect(page.locator("#question .question-header")).to_have_text(title)
        walk.look(f"card: {kind}")
    seen.setdefault("locks", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_stronger_model_and_the_honest_summary(page, theme, seen):  # noqa: F811
    dress(page, theme)
    walk = Walk(page)
    page.evaluate("() => { window.__fixtureReply = (method, args) => method === 'help' ? { result: args.action === 'text' ? { text: '## The task\\nFix it' } : true } : null; }")
    show_help(page, help={"offer": OFFER}, messages=[{"id": "u", "role": "user", "text": "Fix", "attachments": []},
              {"id": "adv", "role": "user", "text": "[Advice from another model]", "automatic": True, "advice": ADVICE, "attachments": []},
              {"id": "a", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Moving."}]}])
    page.locator('#help-card [data-action="help-text"]').click()
    page.locator('[data-message="adv"] summary').click()
    walk.look("card of a stronger model")
    page.evaluate("() => { window.__fixture.session.help = { asking: { id: 'o1', name: 'Qwen4 Max', since: Date.now() / 1000 - 12 } }; window.__fixture.emit(); }")
    walk.look("a stronger model is asked")
    page.evaluate("() => { delete window.__fixture.session.help; }")
    blocks = [tool("edit_file", {"path": "src/parser.py"}), tool("run_command", {"command": "pytest -q"}, "1 failed", "error"), {"type": "content", "text": "Done."}]
    good = {**CHECK, "result": "passed", "passed": 124, "failures": None, "code": None}
    show_turns(page, {"facts": facts(check=good, checks=[good])}, {"facts": facts("stale")}, {"facts": facts("unchecked", check=None, checks=[])},
               {"blocks": blocks, "facts": facts("failed", also=["undone"], checks=[{**CHECK, "block": 1}], edits=[{"agent": "", "block": 0, "path": "src/parser.py", "text": "src/parser.py"}],
                                                 undone=[{"agent": "", "block": 1, "name": "run_command", "text": "git push", "why": "refused"}], named=["npm run lint"])})
    page.locator(".facts-head").last.click()
    walk.look("the honest summary")
    seen.setdefault("help", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_chats_that_write_to_each_other(page, theme, seen):  # noqa: F811
    dress(page, theme)
    walk = Walk(page)
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session, now = Date.now() / 1000, tool = (more, ...rows) => ({ type: 'tool', name: 'message_chat', args: {}, state: 'done', result: 'ok', started: now - 60, ended: now - 50,
        talk: { chat: 'game', title: 'Игра', rows }, ...more });
      window.__fixture.send('session', { ...s, id: 'game', title: 'Игра', messages: [], holds: [{ id: 'h', by: s.id, to: 'game', what: 'Не запускать сборки', since: now - 60 }] });
      s.holds = [{ id: 'h', by: s.id, to: 'game', what: 'Не запускать сборки', since: now - 60 }, { id: 'i', by: 'game', to: s.id, what: 'Не трогать порт 8080', since: now - 30 }];
      s.messages.push({ id: 'from', role: 'steering', text: 'x', automatic: true, pending: true, attachments: [], chat: { id: 'game', title: 'Игра', at: now - 70, text: 'Какой у тебя порт?', hold: 'Не трогать порт 8080' } },
        { id: 'to', role: 'assistant', blocks: [tool({}, [now - 60, 'me', 'Не запускай сборки.'], [now - 50, 'them', 'Хорошо.']), tool({ state: 'running', ended: undefined, talk: { chat: 'game', title: 'Игра', waits: now, rows: [[now - 5, 'me', 'Спасибо.']] } })] });
      s.status = 'running'; window.__fixture.emit(); }""")
    expect(page.locator(".talk-card")).to_have_count(2)
    expect(page.locator("#talk-bars .talk-bar")).to_have_count(2)
    walk.look("two chats that write to each other")
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'waiting'; s.question = { id: 'q', kind: 'chat_talk', purpose: 'chat_talk', message: 'raw', view: { title: 'Написать другому чату?', rows: [['Кому', 'Игра · game'], ['Что', 'Можно продолжать.']],
      notes: ['Для того чата это просьба другого агента.'], options: { a: 'Всегда этим двум чатам' }, args: 0 } }; window.__fixture.emit(); }""")
    walk.look("may this chat write to another")
    seen.setdefault("talk", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_first_run_and_ones_own_model(desk, theme, seen):  # noqa: F811
    page = desk.page  # noqa: F811
    page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    preload(page)
    page.locator(f'.setup-modal [data-action="setup-theme"][data-theme="{theme}"]').click()
    walk = Walk(page)
    walk.look("first run: look")
    page.locator('[data-action="setup-next"]').click()
    expect(desk.card().locator('[data-action="own-start"]')).to_be_enabled()
    walk.look("first run: model")
    desk.card().locator('[data-action="own-change"][data-tab="model"]').click()
    window = page.locator(".own-dialog")
    for name in ("model", "engine", "where", "sources"):
        window.locator(f'[data-action="own-tab"][data-key="{name}"]').click()
        walk.look(f"own model: {name}")
    page.keyboard.press("Escape")
    page.locator('[data-action="setup-cloud"][data-id="openrouter"]').click()
    walk.look("first run: a cloud")
    desk.card().locator('[data-action="own-start"]').click()
    desk.spin(lambda: desk.card().locator('[data-own-input="autostart"]').count())
    walk.look("own model: it runs")
    page.locator('[data-action="setup-server"]').first.click()
    page.locator('[data-action="setup-next"]').click()
    walk.look("first run: folder")
    page.locator('[data-action="setup-next"]').click()
    walk.look("first run: ready")
    page.locator('[data-action="setup-finish"]').click()
    desk.settings()
    walk.look("own model in the settings")
    seen.setdefault("own", set()).update(walk.settle(theme))


@pytest.mark.skipif(not machine_pilot.available(), reason="machine-pilot's own packages are not installed (setup installs them)")
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_devices(devices, theme, seen):  # noqa: F811
    dress(devices, theme)
    walk = Walk(devices)
    devices.show(False)
    walk.look("devices: off")
    devices.keyboard.press("Escape")
    now = time.time()
    asks = {"id": "r1", "how": "digits", "address": "192.168.1.40", "via": "network", "until": now + 300, "digits": "483 920", "labels": [], "by": "",
            "name": "", "machine": {"name": "nas", "system": "Debian 13", "user": "maria"}}
    log = [{"at": now - 60, "action": "end", "job": "j1", "machine": "web1", "reason": "exit", "exit_code": 0, "state": "ended"},
           {"at": now - 62, "action": "run", "job": "j1", "machine": "web1", "command": "systemctl status nginx", "client": "Workroom Agent"},
           {"at": now - 90, "action": "write", "machine": "desk", "path": "C:/x.txt", "result": "created", "client": "Workroom Agent"}]
    root = devices.show(machines=[machine("web1", labels=["web", "prod"]), machine("desk", "device", info={"system": "Windows 11"}),
                              machine("old", "device", online=False), machine("db", problem="ssh was not let in", reason="not_let_in", words="Permission denied")],
                    requests=[asks], journal=log)
    walk.look("devices: the list, and one that asks")
    devices.hub.requests.clear()
    devices.heard()
    for name in ("journal", "connection"):
        root.locator(f"#devices-tab-{name}").click()
        walk.look(f"devices: {name}")
    root.locator("#devices-tab-list").click()
    root.locator('[data-action="devices-edit"][data-id="m-web1"]').click()
    walk.look("devices: one of them")
    root.locator("#devices-back").click()
    root.locator("#devices-new").click()
    walk.look("devices: ways to add one")
    for name in ("server", "near", "phone", "far"):
        root.locator(f"#devices-way-{name}").click()
        walk.look(f"devices: {name}")
        if name in ("near", "phone"):
            root.locator("#devices-open" if name == "near" else "#devices-line").click()
            walk.look(f"devices: {name}, waiting")
    seen.setdefault("devices", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_places_marked_on_a_page(page, theme, seen):  # noqa: F811
    dress(page, theme)
    walk = Walk(page)
    side(page)
    page.locator(".point-toggle").click()
    walk.look("pointing")
    point(page, ".cta")
    walk.look("pointing: what to change")
    page.keyboard.type("Green")
    page.keyboard.press("Enter")
    walk.look("a mark at the message field")
    page.locator('[data-browser="open-page"]').click()
    expect(page.locator("#browser-tab-content .point-all")).to_be_visible()
    walk.look("the browser's own tab with a mark")
    page.locator("#code-tab").click()
    page.locator("#send-button").click()
    item = {"label": "button", "before": PIXEL, "after": PIXEL, "state": "same"}
    page.evaluate(AFTER, [{"message": "m", "number": 1, "note": "Green", "items": [item, {**item, "after": "", "state": "missing"}]}])
    expect(page.locator(".points-after")).to_be_visible()
    walk.look("before and after")
    seen.setdefault("points", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_what_is_shown_once(page, tmp_path, monkeypatch, theme, seen):  # noqa: F811
    desk = test_shown_page.Desk(page, tmp_path, monkeypatch)
    try:
        dress(page, theme)
        walk = Walk(page)
        test_shown_page.window(desk)
        walk.look("actions: none yet")
        page.keyboard.press("Escape")
        test_shown_page.side(desk)
        page.locator(".shown-record").click()
        desk.told = {"on": True, "steps": test_shown_page.visit()}
        expect(page.locator(".shown-steps li")).to_have_count(8)
        walk.look("recording")
        page.locator('[data-shown="stop"]').click()
        expect(page.locator(".shown-step")).to_have_count(8)
        walk.look("actions: just recorded")
        page.locator("#shown-name").fill("Invoice")
        page.locator('[data-action="shown-save"]').click()
        expect(page.locator(".shown-head")).to_be_visible()
        walk.look("actions: one of them")
        row = desk.hub.rows[0]
        row["steps"][7]["repair"] = "Save as"
        desk.tell()
        expect(page.locator(".shown-repair")).to_be_visible()
        walk.look("actions: a button has another name now")
        row["steps"][7].pop("repair")
        text = desk.bridge.settings.text
        desk.hub.runs[row["id"]] = SimpleNamespace(end=lambda why: None, join=lambda seconds: None, view=lambda: {"step": 8, "began": "", "by": "person", "chat": "", "asks": {
            "id": "q", "message": "The site has changed", "picture": PIXEL, "options": [text("shownYes"), text("shownStop")], "on_page": None, "secret": None}})
        desk.tell()
        expect(page.locator(".shown-asks")).to_be_visible()
        walk.look("actions: the site has changed")
        seen.setdefault("shown", set()).update(walk.settle(theme))
    finally:
        desk.hub.runs.clear()
        desk.bridge.close()


def test_the_check_sees_a_fault(page):  # noqa: F811
    walk = Walk(page)
    page.evaluate("""() => document.querySelector('.topbar').insertAdjacentHTML('beforeend', '<button class="planted"></button><p class="pale" style="color: #c0c4cc">Too pale</p><input class="bare" aria-label="x" style="border: 1px solid #e2e8f0"><span style="display: flex; gap: 6px"><button class="near btn">One</button><button class="nearer btn">Two</button></span>')""")
    walk.look("planted")
    assert {"button-name: button.planted", "color-contrast: p.pale", "field-edge: input.bare", "too-close: button.near.btn | button.nearer.btn"} <= set(walk.found)


def test_the_list_of_known_faults_holds_nothing_that_is_gone(seen):
    if set(seen) - {"devices", "points", "shown"} != {"chat", "settings", "forms", "timeline", "program", "locks", "help", "own", "watchers", "study", "talk"}:
        pytest.skip("only with the screens looked at in the same run")
    assert set(KNOWN) <= set().union(*seen.values()), "mended: take these lines out of axe_known.json"
