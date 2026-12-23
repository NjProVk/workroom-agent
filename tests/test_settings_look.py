"""How the pages of Settings stand, measured on every one of them: fields of one row as tall as each other, nothing
stuck to what is above it, a page no wider than it can be read, and a page opened from its beginning."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_frontend import page, preload  # noqa: F401,E402 (fixture)

ADD = {"hooks": "hook-add", "webhooks": "webhook-add", "notifications": "channel-add", "proxies": "proxy-add", "prompts": "prompt-new", "servers": "server-new",
       "commands": "command-new", "schedules": "schedule-add", "research": "research-service-add"}
ROWS = r"""() => { const out = [], root = document.querySelector('#settings-main'), seen = (n) => n.getClientRects().length && getComputedStyle(n).visibility !== 'hidden';
  const fields = [...root.querySelectorAll('input:not([type=checkbox], [type=radio], [type=range], [type=color], [type=file], .inline-select *), .inline-select-trigger')].filter(seen);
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
        if tab in ADD and page.locator(f'[data-action="{ADD[tab]}"]').count():
            page.locator(f'[data-action="{ADD[tab]}"]').first.click()
        if found := page.evaluate(ROWS):
            wrong[tab] = found
        wide = page.evaluate("document.querySelector('.settings-page').getBoundingClientRect().width")
        assert wide <= 1081, (tab, wide)
        page.evaluate("document.querySelector('#settings-main').scrollTop = 9999")
    assert not wrong, wrong
