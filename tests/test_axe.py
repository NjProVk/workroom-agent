"""axe-core over the app's main screens (WCAG 2.2, levels A and AA). What it finds and is known stands in axe_known.json with
the reason it is left; anything new fails, and so does a line of that list whose fault is gone. A clean run is no proof of
an accessible page: axe sees a good half of what a person would."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import expect

from test_accessibility import PALE_HINTS
from test_finding_page import ORDER
from test_findings_panel import FindingPage
from test_frontend import page  # noqa: F401 (fixture)
from test_program_hub import app, program  # noqa: F401 (fixture)
from test_program_page import ask  # noqa: F401 (fixture)
from test_programs_page import open_chat, tab, talk  # noqa: F401 (fixture)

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


class Walk:
    def __init__(self, page):  # noqa: F811
        self.page, self.found = page, {}
        page.evaluate(SCRIPT)

    def look(self, screen):
        self.page.wait_for_timeout(250)  # colours fade in
        for rule, what, why in self.page.evaluate(RUN, RULES) + self.page.evaluate(EDGES) + self.page.evaluate(PALE_HINTS):
            self.found.setdefault(f"{rule}: {what}", f"on the screen \"{screen}\": {why}")

    def settle(self, theme):
        new = {key: why for key, why in self.found.items() if key not in KNOWN}
        assert not new, json.dumps(new, ensure_ascii=False, indent=1)
        return set(self.found)


def dress(page, theme):  # noqa: F811
    page.evaluate("(theme) => { const f = window.__fixture; f.settings.theme = theme; f.send('settings', f.settings); }", theme)


HELPERS = """() => { const s = window.__fixture.session;
  const agent = (id, name, status) => ({ id, name, status, task: 'Look at the cart', stats: { model_calls: 3, ctx_tokens: 1200, ctx_limit: 32000 }, messages: [{ id: 'm' + id, role: 'assistant', complete: status !== 'running', blocks: [{ type: 'content', text: 'Looking at `cart.py`.' }] }] });
  s.subagents = { a1: agent('a1', 'Scout', 'running'), a2: agent('a2', 'Reviewer', 'completed'), a3: agent('a3', 'Tester', 'error') };
  const other = { id: 'other', title: 'Another chat', project: 'F:/work/atlas', status: 'idle', created: s.created, updated: s.updated, options: {}, stats: {}, subagents: {}, messages: [{ id: 'x', role: 'user', text: 'Hello', attachments: [] }] };
  window.__fixture.sessions.push(other);
  window.__fixture.send('session_summary', other);
  window.__fixture.emit(); }"""
CARD = """() => { const s = window.__fixture.session; s.status = 'waiting'; s.question = { id: 'q1', kind: 'tool_confirm', message: 'run_command', call: { name: 'run_command', args: { cmd_command: 'pytest -q' } } }; window.__fixture.emit(); }"""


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
    page.evaluate("() => { const s = window.__fixture.session; s.status = 'running'; s.question = null; window.__fixture.emit(); }")
    walk.look("the agent works")
    page.locator('[data-action="agent-tab"][data-id="a1"]').first.click()
    walk.look("a helper's tab")
    page.locator("#code-tab").click()
    page.evaluate("() => { const s = window.__fixture.session; s.status = 'idle'; window.__fixture.emit(); }")
    page.locator('.topbar [data-action="toggle-details"]').click()
    for name in ("changes", "files", "activity", "subagents", "browser"):
        page.locator(f'.details-tabs [data-tab="{name}"]').click()
        walk.look(f"panel: {name}")
    for name in ("permission-menu", "mode-menu", "model-menu", "folder-menu", "session-menu"):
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
    for name in ("schemes-open", "notebook", "bookmarks-open", "instructions"):
        page.locator(f'.sidebar [data-action="{name}"]').first.click()
        expect(page.locator(".modal")).to_be_visible()
        walk.look(f"window: {name}")
        page.keyboard.press("Escape")
        expect(page.locator(".modal")).to_have_count(0)
    seen.setdefault("chat", set()).update(walk.settle(theme))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_pages_of_settings(page, theme, seen):  # noqa: F811
    dress(page, theme)
    walk = Walk(page)
    page.locator('.sidebar [data-action="settings"]').click()
    for name in page.eval_on_selector_all('[data-action="settings-tab"]', "(nodes) => nodes.map((node) => node.dataset.tab)"):
        page.locator(f'[data-action="settings-tab"][data-tab="{name}"]').click()
        walk.look(f"settings: {name}")
    seen.setdefault("settings", set()).update(walk.settle(theme))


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


def test_the_check_sees_a_fault(page):  # noqa: F811
    walk = Walk(page)
    page.evaluate("""() => document.querySelector('.topbar').insertAdjacentHTML('beforeend', '<button class="planted"></button><p class="pale" style="color: #c0c4cc">Too pale</p><input class="bare" aria-label="x" style="border: 1px solid #e2e8f0">')""")
    walk.look("planted")
    assert {"button-name: button.planted", "color-contrast: p.pale", "field-edge: input.bare"} <= set(walk.found)


def test_the_list_of_known_faults_holds_nothing_that_is_gone(seen):
    if set(seen) != {"chat", "settings", "program"}:
        pytest.skip("only with the screens looked at in the same run")
    assert set(KNOWN) <= set().union(*seen.values()), "mended: take these lines out of axe_known.json"
