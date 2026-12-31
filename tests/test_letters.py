"""The letters that a bare Linux has not (frontend/letters.js, scripts/letters.py): no empty boxes for Hindi, Bengali, Korean, Chinese or Urdu."""
import importlib.util
import json
import sys
import threading
from pathlib import Path

import pytest

from test_frontend import BREAKDOWN, builtin, open_page, open_statistics, page, playwright, preload  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "sim_gui" / "frontend"
spec = importlib.util.spec_from_file_location("letters_tool", ROOT / "scripts" / "letters.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
# Fonts of any system have these: Latin with its marks, Greek, Cyrillic, Hebrew, punctuation, money, "№" and "™". The last one is never drawn: it asks
# for the picture of the sign before it.
USUAL = [(0x00, 0x52F), (0x590, 0x5FF), (0x1E00, 0x1EFF), (0x2000, 0x206F), (0x20A0, 0x20CF), (0x2100, 0x214F), (0xFE0F, 0xFE0F)]
# A Linux whose fonts have none of the letters: each comes out as the same box.
BARE = """Object.defineProperty(navigator, 'platform', { get: () => 'Linux x86_64' });
CanvasRenderingContext2D.prototype.fillText = function (text, x, y) { this.fillRect(x, y - 16, 10, 16); };"""


def test_only_a_linux_that_lacks_letters_reads_them(page):  # noqa: F811
    missing = lambda platform, lacks: page.evaluate("([platform, lacks]) => window.Letters.missing(platform, (letter) => !lacks.includes(letter))", [platform, lacks])
    assert missing("Linux x86_64", "") == []
    # Urdu's own letters are not in a font that has the Arabic ones.
    assert missing("Linux x86_64", "한ہ⚠") == ["arabic", "hangul", "signs"]
    assert missing("Win32", "한ہ⚠") == missing("MacIntel", "한ہ⚠") == []


def fonts():
    ttf = pytest.importorskip("fontTools.ttLib", reason="reads the letters of a font file")
    pytest.importorskip("brotli", reason="reads a .woff2")
    return {name: set(ttf.TTFont(FRONTEND / "fonts" / f"letters-{name}.woff2").getBestCmap()) for name in tool.SOURCES}


def test_the_page_asks_a_file_for_what_is_in_it_and_no_more():
    """A letter asked of a file that has it not is lost, where it would have been a box, or drawn by the system."""
    have, asked = fonts(), tool.table()
    assert set(asked) == set(tool.SOURCES)
    assert [name for name in have if have[name] != asked[name]] == []
    # The names 喆 and 髙橋, Cantonese 嘅 and 喺: no text of today is left without.
    assert {ord(letter) for letter in "喆堃镕嘅咗喺髙橋"} <= have["han"] and not have["signs"] & (have["emoji"] | {ord(sign) for sign in "→≥−█░─"})


def test_every_letter_of_the_interface_is_in_the_files():
    have = fonts()
    said = {}
    for path in [*FRONTEND.glob("*.js"), *FRONTEND.glob("*.css"), *(FRONTEND / "locales").glob("*.json"), *(ROOT / "sim_gui" / "builtin_extensions").rglob("*.js*")]:
        for letter in path.read_text(encoding="utf-8"):
            said.setdefault(ord(letter), path.name)
    lost = {chr(code): name for code, name in said.items() if not any(low <= code <= high for low, high in USUAL) and code not in tool.AT_HAND
            and not any(code in letters for letters in have.values())}
    assert not lost


@pytest.fixture
def bare(tmp_path):
    """The page from the app's own server, under its own policy, on a Linux without letters."""
    from sim_gui.page_server import PageServer, static_handler
    server = PageServer(("127.0.0.1", 0), static_handler(FRONTEND, "light", b""))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as pw:
            browser, opened = open_page(pw, bypass_csp=False, address=f"http://127.0.0.1:{server.server_port}/index.html", before=BARE)
            yield opened
            assert opened.evaluate("window.uiErrors") == []
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def write(page, text, font="var(--font-ui)"):  # noqa: F811
    page.evaluate("""([text, font]) => { document.getElementById('written')?.remove(); const box = document.createElement('p'); box.id = 'written';
      box.style.cssText = `position:fixed;inset:40% 0 auto;z-index:9999;font:20px ${font}`; box.textContent = text; document.body.append(box); }""", [text, font])


def drawn_by(page, selector, count=False):  # noqa: F811
    """What draws each of these: {True} the page's own fonts, {False} those of the system, both when it has Latin words or spaces too. count: how many
    pictures of letters, by whom."""
    asked = page.context.new_cdp_session(page)
    asked.send("DOM.enable")
    asked.send("CSS.enable")
    root = asked.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
    nodes = asked.send("DOM.querySelectorAll", {"nodeId": root, "selector": selector})["nodeIds"]
    told = [asked.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"] for node in nodes]
    asked.detach()
    if count:
        return [{font["isCustomFont"]: font["glyphCount"] for font in fonts} for fonts in told]
    return [{font["isCustomFont"] for font in fonts} for fonts in told]


def until(page, check):  # noqa: F811
    """A page under its policy lets no wait of the test's own be polled in it."""
    for _ in range(100):
        if check():
            return True
        page.wait_for_timeout(100)
    return False


def test_the_first_screen_names_every_language_in_its_letters(bare):
    bare.evaluate("() => sessionStorage.setItem('fixtureFresh', '1')")
    bare.reload()
    bare.wait_for_selector(".setup-languages")
    for language in ("ar", "bn", "hi", "ko", "ur", "zh"):
        assert until(bare, lambda: drawn_by(bare, f'.setup-languages [data-code="{language}"]') == [{True}]), language
    assert drawn_by(bare, '.setup-languages [data-code="de"]') == [{False}]
    # A line of names is as high as the others: the fonts themselves ask for more.
    heights = bare.evaluate("[...document.querySelectorAll('.setup-languages button')].map((button) => button.offsetHeight)")
    assert max(heights) - min(heights) <= 1
    bare.locator('[data-action="setup-language"][data-code="hi"]').click()
    assert until(bare, lambda: drawn_by(bare, '#setup-title ~ h3') == [{True}] * bare.locator("#setup-title ~ h3").count())


def test_a_high_font_of_the_system_makes_no_row_of_names_higher(page):  # noqa: F811
    """A Mac writes Urdu in Nastaliq, whose lines are nearly twice as high as any other's."""
    page.evaluate("() => sessionStorage.setItem('fixtureFresh', '1')")
    page.reload()
    page.wait_for_selector(".setup-languages")
    page.add_style_tag(content='@font-face{font-family:High;src:url("fonts/letters-arabic.woff2");ascent-override:170%;descent-override:80%} .setup-languages [lang="ur"]{font-family:High}')
    page.evaluate("document.fonts.load('15px High', 'اردو')")
    heights = page.evaluate("[...document.querySelectorAll('.setup-languages button')].map((button) => button.offsetHeight)")
    assert max(heights) - min(heights) <= 1, heights


def test_a_joined_picture_is_one_and_a_number_stays_a_number(bare):
    for text in ("1️⃣", "#️⃣", "🤷‍♀️", "❤️‍🔥", "🏴‍☠️", "👩‍✈️", "🇺🇦", "喆"):
        write(bare, text)
        assert until(bare, lambda: drawn_by(bare, "#written", count=True) == [{True: 1}]), (text, drawn_by(bare, "#written", count=True))
    # The digits of a number, and what a code block builds its columns of, are the system's: another font has them of another width.
    for text in ("10", "#1", "2*3", "→", "≥", "−", "██░░", "┌─┐"):
        write(bare, text, "var(--font-code)")
        assert drawn_by(bare, "#written") == [{False}], text


def test_boxes_with_the_number_of_the_letter_in_them_are_seen_as_boxes():
    """Firefox draws them so: no two are alike, and all are as wide."""
    numbered = """Object.defineProperty(navigator, 'platform', { get: () => 'Linux x86_64' });
    Object.defineProperty(navigator, 'userAgent', { get: () => 'Mozilla/5.0 (X11; Linux x86_64; rv:157.0) Gecko/20100101 Firefox/157.0' });
    CanvasRenderingContext2D.prototype.fillText = function (text, x, y) { this.fillRect(x, y - 16, 10, 1 + text.codePointAt(0) % 13); };
    CanvasRenderingContext2D.prototype.measureText = () => ({ width: 14.5 });"""
    with playwright.sync_playwright() as pw:
        browser, opened = open_page(pw, before=numbered)
        assert opened.evaluate("Letters.brought.length") == len(tool.SOURCES)
        browser.close()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only there may a system have no font")
def test_a_system_without_a_single_font_does_not_end_the_browser(no_fonts):
    """With nothing to draw with until a file is read, Chrome ended and the window of the app itself hung."""
    with playwright.sync_playwright() as pw:
        browser, opened = open_page(pw)
        assert opened.evaluate("Letters.brought") == [] and opened.evaluate("window.uiErrors") == []
        browser.close()


def test_the_letters_reach_the_frames_that_may_load_nothing(bare):
    words = json.loads((FRONTEND / "locales" / "ko.json").read_text(encoding="utf-8"))
    preload(bare, [builtin("context-breakdown")], settings={"language": "ko"})
    open_statistics(bare)
    bare.evaluate("""(words) => { const message = window.__fixture.session.messages.at(-1); message.complete = true;
      message.blocks = [{ type: 'content', text: '```visual\\n<p>' + words + '</p>\\n```' }]; window.__fixture.session.status = 'idle'; window.__fixture.emit(); }""", words["setupLanguage"])
    told = lambda name: [frame.evaluate("[...document.fonts].map((font) => font.family.replaceAll('\"', '') + ' ' + font.status)") for frame in bare.frames if frame.url.endswith(name)]
    for name in ("extension.html", "visual.html"):
        assert until(bare, lambda: told(name) and all("Workroom letters loaded" in one for one in told(name))), (name, told(name))
    # A block is told its news several times a second, and the letters are megabytes: it is given them once.
    block = next(frame for frame in bare.frames if frame.url.endswith("extension.html"))
    block.evaluate("() => { window.__given = window.__news = 0; Workroom.onData(() => window.__news++);"
                   " new MutationObserver(() => window.__given++).observe(document.getElementById('letters'), { childList: true }); }")
    for total in range(1, 5):
        bare.evaluate("(total) => { const session = window.__fixture.session; session.context_breakdown = { ...session.context_breakdown, total }; window.__fixture.emit(); }", total)
        bare.wait_for_timeout(250)
    assert block.evaluate("[window.__given, window.__news > 3]") == [0, True]


def test_a_block_gets_the_signs_it_draws_itself(bare):
    """↻ and ▾ stand in its code and its styles, not in what it is told."""
    preload(bare, [builtin("turn-timeline", "lanes")], settings={"language": "en"})
    bare.locator('[data-action="session"]').click()
    bare.locator('#agent-tabs [data-action="extension-tab"]').click()
    signs = "[...document.fonts].some((font) => font.unicodeRange.includes('U+2070') || font.unicodeRange.includes('2196'))"
    assert until(bare, lambda: any(frame.evaluate(signs) for frame in bare.frames if frame.url.endswith("extension.html")))


def test_an_original_is_the_one_that_was_published(tmp_path, capsys):
    assert tool.main(tmp_path) == 1
    assert "NotoSansArabic[wdth,wght].ttf" in capsys.readouterr().out
    (tmp_path / "NotoSansArabic[wdth,wght].ttf").write_bytes(b"another")
    assert tool.main(tmp_path) == 1
    assert "another file than the one published at https://github.com/google/fonts/raw/" in capsys.readouterr().out
    assert all(len(sha) == 64 for _, sha in tool.SOURCES.values())


def test_a_tooltip_is_drawn_by_the_page_where_the_system_cannot(bare):
    preload(bare, settings={"language": "ko", "ui_scale": 150})
    bare.evaluate("() => { [...document.querySelectorAll('button[title]')].find((node) => /[가-힣]/.test(node.title) && node.checkVisibility()).id = 'titled'; }")
    button, tip = bare.locator("#titled"), bare.locator(".letters-tip")
    said = button.get_attribute("title")
    box = button.bounding_box()
    at = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    bare.mouse.move(at[0] - 1, at[1])
    bare.mouse.move(*at)
    playwright.expect(tip).to_have_text(said)
    assert until(bare, lambda: True in drawn_by(bare, ".letters-tip")[0])
    assert button.get_attribute("title") == "", "the system would draw its own beside it"
    # Beside the pointer and whole in the window, at any scale of the interface.
    seen, wide = tip.bounding_box(), bare.evaluate("innerWidth")
    assert 0 < seen["y"] - at[1] < 60 and seen["x"] >= 0 and seen["x"] + seen["width"] <= wide
    bare.mouse.move(wide / 2, 500)
    playwright.expect(tip).to_have_count(0)
    assert button.get_attribute("title") == said
    # Its name stays its name, for whoever hears the page; and drawn anew without the button, the page takes the words away.
    bare.mouse.move(wide / 2, 500)
    button.evaluate("(node) => { node.removeAttribute('aria-label'); }")
    bare.mouse.move(*at)
    playwright.expect(tip).to_have_count(1)
    assert button.get_attribute("aria-label") == said
    bare.evaluate("() => { const node = document.getElementById('titled'), twin = node.cloneNode(true); twin.title = node.ariaLabel; twin.removeAttribute('aria-label'); node.replaceWith(twin); }")
    playwright.expect(tip).to_have_count(0)
    # A very long one begins inside the window.
    button.evaluate("(node) => { node.title = '한국어 '.repeat(400); }")
    bare.mouse.move(wide / 2, 500)
    bare.mouse.move(*at)
    playwright.expect(tip).to_have_count(1)
    assert tip.bounding_box()["y"] >= 0
    bare.mouse.move(wide / 2, 500)
    assert button.get_attribute("aria-label") is None
    # What the system can draw is left to it.
    button.evaluate("(node) => { node.title = 'Ctrl+E'; }")
    bare.mouse.move(*at)
    bare.wait_for_timeout(800)
    assert tip.count() == 0 and button.get_attribute("title") == "Ctrl+E"
    # A press ends it, and it does not come back while the pointer rests on what was pressed.
    button.evaluate("(node) => { node.title = '한국어'; }")
    bare.mouse.move(wide / 2, 500)
    bare.mouse.move(*at)
    playwright.expect(tip).to_have_count(1)
    bare.mouse.down()
    bare.mouse.up()
    bare.mouse.move(at[0] + 1, at[1])
    bare.wait_for_timeout(800)
    assert tip.count() == 0 and button.get_attribute("title")
