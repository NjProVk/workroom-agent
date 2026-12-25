"""How the pages of Settings stand, measured on every one of them: fields of one row as tall as each other, nothing
stuck to what is above it, a page no wider than it can be read, and a page opened from its beginning."""
import json

import pytest

pytest.importorskip("playwright.sync_api")

import test_locks_page  # noqa: E402
import test_secrets_page  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)

ADD = {"hooks": "hook-add", "webhooks": "webhook-add", "notifications": "channel-add", "proxies": "proxy-add", "prompts": "prompt-new", "servers": "server-new",
       "commands": "command-new", "schedules": "schedule-add", "research": "research-service-add"}
ROWS = r"""() => { const out = [], root = document.querySelector('#settings-main'), seen = (n) => n.getClientRects().length && getComputedStyle(n).visibility !== 'hidden';
  // A list whose chosen words take two lines is higher for that, and may be.
  const lines = (n) => { const r = document.createRange(); r.selectNodeContents(n); return new Set([...r.getClientRects()].filter((b) => b.width > 9).map((b) => Math.round(b.top))).size; };
  const fields = [...root.querySelectorAll('input:not([type=checkbox], [type=radio], [type=range], [type=color], [type=file], .inline-select *), .inline-select-trigger')].filter((n) => seen(n) && lines(n) < 2);
  for (const a of fields) for (const b of fields) { if (a === b) continue; const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    if (p.right <= q.left && q.left - p.right < 60 && Math.abs((p.top + p.bottom) / 2 - (q.top + q.bottom) / 2) < 12 && Math.abs(p.height - q.height) > 1.5)
      out.push(`${a.id || a.className} ${Math.round(p.height)} | ${b.id || b.className} ${Math.round(q.height)}`); }
  const boxed = (n) => { const s = getComputedStyle(n); return s.borderTopWidth !== '0px' && s.borderTopStyle !== 'none' && s.borderTopColor !== 'rgba(0, 0, 0, 0)'; };
  for (const n of root.querySelectorAll('.btn, .settings-empty, .locks-box, .notice-block, .catalog-item')) { if (!seen(n)) continue; const p = n.getBoundingClientRect();
    for (const m of root.querySelectorAll('.btn, .settings-empty, .locks-box, .notice-block, .catalog-item, .secret-found')) { if (n === m || !seen(m) || n.contains(m) || m.contains(n) || !boxed(n) || !boxed(m)) continue; const q = m.getBoundingClientRect();
      if (q.top >= p.bottom - 1 && q.top - p.bottom < 3 && q.left < p.right && p.left < q.right) out.push(`stuck: ${n.className} | ${m.className} by ${Math.round(q.top - p.bottom)}`); } }
  return [...new Set(out)]; }"""


@pytest.mark.parametrize("width", [2560, 1000])
def test_every_page_of_settings_stands_even(page, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 1200 if width > 1500 else 800})
    page.locator('[data-action="settings"]').first.click()
    if width > 1500:
        page.locator("#settings-maximize").click()
    wrong = {}
    for tab in page.evaluate("[...document.querySelectorAll('[data-action=settings-tab]')].map((n) => n.dataset.tab)"):
        page.locator(f"#settings-tab-{tab}").click()
        assert page.evaluate("document.querySelector('#settings-main').scrollTop") == 0, tab
        assert page.locator('[data-action="save-settings"]').is_visible(), tab  # it waits only beside a form with buttons of its own
        if tab in ADD and page.locator(f'[data-action="{ADD[tab]}"]').count():
            page.locator(f'[data-action="{ADD[tab]}"]').first.click()
        if found := page.evaluate(ROWS):
            wrong[tab] = found
        wide = page.evaluate("document.querySelector('.settings-page').getBoundingClientRect().width")
        assert wide <= 1081, (tab, wide)
        page.evaluate("document.querySelector('#settings-main').scrollTop = 9999")
    assert not wrong, wrong


# Words of another length: out of their button, over their neighbour, in two lines where the row has one, cut with nothing to say so.
WORDS = r"""(where) => { const root = document.querySelector(where), out = [];
  const seen = (n) => n.checkVisibility({ visibilityProperty: true }) && !n.closest('details:not([open]) > :not(summary), svg, .sr-only') && n.getClientRects().length;
  const name = (n) => (n.id || n.className || n.tagName) + ' «' + (n.innerText || '').trim().slice(0, 40) + '»';
  const area = (n) => n.closest('.settings-main, .settings-nav');  // what is scrolled out of one lies under the rest of the window
  const shown = (n, box) => { let { left, right, top, bottom } = box;  // the part of it that is not cut off by what it lies in
    for (let m = n; m && m !== area(n); m = m.parentElement) if (getComputedStyle(m).overflowX !== 'visible') { const q = m.getBoundingClientRect(); left = Math.max(left, q.left); right = Math.min(right, q.right); top = Math.max(top, q.top); bottom = Math.min(bottom, q.bottom); }
    return { left, right, top, bottom }; };
  const own = (n) => [...n.childNodes].filter((one) => one.nodeType === 3 && one.data.trim()), spots = [];
  for (const n of root.querySelectorAll('*')) { if (!seen(n)) continue; const style = getComputedStyle(n);
    if (n.clientWidth && n.scrollWidth > n.clientWidth + 1 && style.display !== 'inline' && !n.closest('.scheme-stage')) {
      if (style.overflowX === 'visible') out.push(`sticks out by ${n.scrollWidth - n.clientWidth}: ${name(n)}`);
      else if (own(n).length && /hidden|clip/.test(style.overflowX) && style.textOverflow !== 'ellipsis') out.push(`cut: ${name(n)}`); }
    const rows = own(n).flatMap((one) => { const range = document.createRange(); range.selectNodeContents(one); return [...range.getClientRects()].filter((r) => r.width > 2); });
    if (n.matches('.btn, .badge, .link-button, .inline-select-trigger') && new Set(rows.map((r) => Math.round(r.top))).size > 1) out.push(`in two lines: ${name(n)}`);
    for (const r of rows) spots.push([n, shown(n, r)]);
    if (n.matches('.btn, input:not([type=checkbox], [type=radio]), .switch')) spots.push([n, shown(n, n.getBoundingClientRect())]); }
  for (let i = 0; i < spots.length; i++) for (let j = i + 1; j < spots.length; j++) { const [n, p] = spots[i], [m, q] = spots[j]; if (n.contains(m) || m.contains(n) || area(n) !== area(m)) continue;
    if (Math.min(p.right, q.right) - Math.max(p.left, q.left) > 2 && Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top) > 5) out.push(`${name(n)} over ${name(m)}`); }
  return [...new Set(out)]; }"""


def speak(page, language, **more):  # noqa: F811
    page.evaluate("([language, more]) => { const f = window.__fixture; Object.assign(f.settings, { language }, more); f.send('settings', f.settings); }", [language, more])
    page.wait_for_function("(language) => document.documentElement.lang === language", arg=language)


@pytest.mark.parametrize("language, more", [("de", {}), ("de", {"font_size": 21}), ("hi", {}), ("zh", {})], ids=["de", "de-large", "hi", "zh"])
def test_words_of_other_languages_fit(page, language, more):  # noqa: F811
    page.set_viewport_size({"width": 1100, "height": 850})
    speak(page, language, **more)
    test_locks_page.filled(page, home=True)
    test_secrets_page.filled(page)
    page.locator('[data-action="settings"]').first.click()
    wrong = {}

    def look(name):
        if found := page.evaluate(WORDS, ".settings-modal"):
            wrong[name] = found

    for tab in page.evaluate("[...document.querySelectorAll('[data-action=settings-tab]')].map((n) => n.dataset.tab)"):
        page.locator(f"#settings-tab-{tab}").click()
        if tab in ADD and page.locator(f'[data-action="{ADD[tab]}"]').count():
            page.locator(f'[data-action="{ADD[tab]}"]').first.click()
        if tab == "locks":
            page.locator("#locks-root .locks-table").first.wait_for()
        look(tab)
        if tab == "hooks":
            page.locator('[data-action="hook-pick"]').click()
            look("tools of a hook")
            if page.locator(".hook-find .search-input").bounding_box()["width"] < 140:
                wrong["tools of a hook"] = "no room to search in"
        if tab == "locks":
            page.locator("#locks-tab-secrets").click()
            page.locator(".secret-row").first.wait_for()
            look("secrets")
    assert not wrong, json.dumps(wrong, ensure_ascii=False, indent=1)


def test_the_start_screen_in_other_languages(page):  # noqa: F811
    """Narrower than 1200: the cards stand in the middle over the message box, and the mode of permissions is read whole."""
    page.set_viewport_size({"width": 1100, "height": 850})
    speak(page, "de")
    middles = page.evaluate("['.suggestions', '.composer'].map((one) => { const box = document.querySelector(one).getBoundingClientRect(); return (box.left + box.right) / 2; })")
    assert abs(middles[0] - middles[1]) < 8, middles
    assert page.evaluate("(() => { const n = document.querySelector('#permission-button > span'); return n.scrollWidth - n.clientWidth; })()") <= 1
    speak(page, "hi")
    spread = "['.eyebrow', '.welcome h1'].map((one) => getComputedStyle(document.querySelector(one)).letterSpacing)"
    assert page.evaluate(spread) == ["normal", "normal"]  # the letters of a word hang together
    speak(page, "de")
    assert "normal" not in page.evaluate(spread)


def test_the_steps_of_the_first_run_in_large_letters(page):  # noqa: F811
    page.set_viewport_size({"width": 1100, "height": 850})
    page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    preload(page)
    speak(page, "de", font_size=21)
    page.locator('.setup-modal [data-action="setup-language"][data-code="de"]').click()
    steps = page.evaluate("""[...document.querySelectorAll('.setup-steps li')].map((one) => { const mark = one.querySelector('span').getBoundingClientRect(), text = document.createRange();
      text.selectNodeContents(one.lastChild); return [Math.round(mark.width - mark.height), text.getClientRects().length]; })""")
    assert steps == [[0, 1]] * 4  # the number in a circle, the name in one line
