"""Settings -> Accessibility (sim_gui/frontend/access_page.js): the size of letters and lines, a font made to be read more
easily, no animations, high contrast and colours for colour blindness. Seen at once, kept with Save, gone with Cancel."""
from __future__ import annotations

import json
import re
import unicodedata

import pytest
from playwright.sync_api import expect

from test_accessibility import COLOR, open_chat
from test_contrast import FRONTEND, GROUNDS, TEXTS, built_in, contrast, rgb
from test_frontend import page, preload  # noqa: F401 (fixture)
from test_interface_additions import setting
from test_themes import css_block

STYLE = "([selector, name, part]) => getComputedStyle(document.querySelector(selector), part || null)[name]"


def tab(page, name="accessibility"):  # noqa: F811
    if not page.locator(".settings-modal").count():
        page.locator('.sidebar [data-action="settings"]').click()
    page.locator(f'#settings-nav-tabs [data-tab="{name}"]').click()


def style(page, *place):  # noqa: F811
    return page.evaluate(STYLE, [*place])


# The page itself ------------------------------------------------------------------------------------------------------
def test_the_sizes_live_here_and_appearance_leads_to_them(page):  # noqa: F811
    tab(page, "appearance")
    expect(page.locator("#setting-ui_scale")).to_have_count(0)
    expect(page.locator("#setting-font_size")).to_have_count(0)
    page.locator('#settings-main [data-action="settings-tab"][data-tab="accessibility"]').click()
    for key in ("ui_scale", "font_size", "line_spacing", "reading_font", "high_contrast", "safe_colors", "less_motion", "desktop_notification_sound",
                "sidebar_side", "one_hand_keys"):
        expect(page.locator(f'[data-setting="{key}"]')).to_have_count(1)
    # Found by the settings' own search, on this page.
    page.locator("#settings-search").fill("шрифт")
    expect(page.locator('.settings-hit[data-tab="accessibility"][data-key="reading_font"]')).to_have_count(1)


def test_all_of_it_is_seen_at_once_kept_with_save_and_gone_with_cancel(page):  # noqa: F811
    open_chat(page)
    root = lambda: page.evaluate("({ ...document.documentElement.dataset })")  # noqa: E731
    tab(page)
    page.locator("#toggle-high_contrast").check()
    page.locator("#toggle-safe_colors").check()
    page.locator("#toggle-less_motion").check()
    page.locator("#setting-reading_font").select_option("dyslexic")
    page.locator('[data-action="size-step"][data-key="line_spacing"]').last.click()
    expect(page.locator('[data-size-value="line_spacing"]')).to_have_text("110%")
    now = root()
    assert (now["contrast"], now["colors"], now["motion"], now["font"]) == ("high", "safe", "less", "dyslexic")
    page.keyboard.press("Escape")
    page.locator('[data-action="settings-discard"].danger').click()
    expect(page.locator(".modal")).to_have_count(0)
    assert not {"contrast", "colors", "motion", "font"} & set(root())
    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--line-scale').trim()") == "1"
    tab(page)
    page.locator("#toggle-less_motion").check()
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator(".modal")).to_have_count(0)
    assert root()["motion"] == "less" and page.evaluate("window.__fixture.settings.less_motion") is True


# Letters and lines ------------------------------------------------------------------------------------------------------
def test_the_lines_stand_further_apart(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session; s.messages.at(-1).blocks = [{ type: 'content', text: 'One line\\n\\n```py\\nx = 1\\n```' }]; window.__fixture.emit(); }""")
    setting(page, composer_markdown=True)
    page.locator("#prompt").fill("Some **bold** words")
    expect(page.locator(".prompt-field.md-live .prompt-mirror")).to_be_visible()  # the colours drawn under what is typed
    places = (".message.assistant .markdown", ".message.assistant .markdown pre", "#prompt", ".prompt-mirror", ".message.user")
    expect(page.locator(places[1]).first).to_be_visible()
    height = lambda place: float(style(page, place, "lineHeight").removesuffix("px"))  # noqa: E731
    was = [height(place) for place in places]
    setting(page, line_spacing=150)
    page.wait_for_timeout(100)
    for place, before in zip(places, was):
        assert height(place) == pytest.approx(before * 1.5, abs=0.2), place
    assert height("#prompt") == height(".prompt-mirror")  # what is typed stays over its colours
    setting(page, line_spacing=80)
    page.wait_for_timeout(100)
    assert height(places[0]) == pytest.approx(was[0] * 0.8, abs=0.2)


FONTS = {"hyperlegible": ("Atkinson Hyperlegible Next", "AtkinsonHyperlegibleNext.woff2"), "andika": ("Andika", "Andika-Regular.woff2"), "dyslexic": ("OpenDyslexic", "OpenDyslexic-Regular.woff2")}


@pytest.mark.parametrize("name", FONTS)
def test_a_font_is_the_apps_own_and_is_drawn(page, name):  # noqa: F811
    family, file = FONTS[name]
    assert page.evaluate("[...document.fonts].filter((font) => font.status !== 'unloaded' && !/^Sim/.test(font.family)).length") == 0  # nothing is read until it is chosen
    wide = "(text) => { const node = document.createElement('span'); node.textContent = text; document.body.append(node); const width = node.getBoundingClientRect().width; node.remove(); return width; }"
    latin = page.evaluate(wide, "Workroom Il1 O0")
    setting(page, reading_font=name)
    page.wait_for_function("(family) => [...document.fonts].some((font) => font.family.includes(family) && font.status === 'loaded')", arg=family)
    assert family in style(page, "body", "fontFamily") and family in style(page, ".welcome h1", "fontFamily")
    assert page.evaluate(wide, "Workroom Il1 O0") != latin
    assert family not in style(page, "#welcome-model", "fontFamily")  # code keeps its own
    assert (FRONTEND / "fonts" / file).is_file()
    # A theme with fonts of its own gives way: the font was asked for by name.
    theme = {"id": "mine-abc123", "name": "Mine", "base": "light", "colors": {}, "fonts": {"ui": "Arial, sans-serif"}}
    setting(page, custom_themes=[theme], theme="custom:mine-abc123")
    assert family in style(page, "body", "fontFamily")
    setting(page, reading_font="")
    assert "Arial" in style(page, "body", "fontFamily")


def test_the_fonts_pass_the_pages_own_policy():
    """From the app's own server and under the policy of the real page, which the other tests lift for their waits."""
    import threading

    from playwright.sync_api import sync_playwright

    from sim_gui.web_host import PageServer, static_handler
    from test_frontend import launch
    server = PageServer(("127.0.0.1", 0), static_handler(FRONTEND, "light", b""))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            page = browser.new_page()  # noqa: F811
            kinds = {}
            page.on("response", lambda answer: kinds.__setitem__(answer.url.rsplit("/", 1)[-1], (answer.status, answer.headers.get("content-type"))))
            page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
            for family, file in FONTS.values():
                assert page.evaluate("async (family) => (await document.fonts.load(`16px '${family}'`, 'Aa')).map((font) => font.status)", family) == ["loaded"]
                assert kinds[file] == (200, "font/woff2")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def coverage(file: str) -> dict[str, str]:
    """How much of each language's own words a font can write: whole, part or none."""
    ttf = pytest.importorskip("fontTools.ttLib", reason="reads the letters of a font file")
    have, told = set(ttf.TTFont(FRONTEND / "fonts" / file).getBestCmap()), {}
    for path in (FRONTEND / "locales").glob("*.json"):
        words = json.loads(path.read_text(encoding="utf-8"))
        # The words of the language itself: a name in another script ("飞书") is not its letters.
        letters = [sign for text in words.values() if isinstance(text, str) for sign in text if unicodedata.category(sign)[0] in "LM" and not "一" <= sign <= "鿿" or path.stem == "zh" and "一" <= sign <= "鿿"]
        share = sum(ord(sign) in have for sign in letters) / len(letters)
        told[path.stem] = "whole" if share > 0.999 else "part" if share > 0.5 else "none"
    return told


@pytest.mark.parametrize("name", FONTS)
def test_what_is_said_of_a_fonts_letters_is_so(page, name):  # noqa: F811
    told = page.evaluate("(name) => window.AccessPage.FONTS.find((font) => font.id === name).letters", name)
    # "rough": all of them are there, drawn worse than its Latin ones.
    assert {language: told.get(language, "none").replace("rough", "whole") for language in coverage(FONTS[name][1])} == coverage(FONTS[name][1])


def test_the_letters_called_uneven_are(page):  # noqa: F811
    """OpenDyslexic's Cyrillic small letters end at heights far apart; its Latin ones and all of Andika's do not."""
    ttf, pens = pytest.importorskip("fontTools.ttLib", reason="reads the letters of a font file"), pytest.importorskip("fontTools.pens.boundsPen")

    def tops(name, letters):
        """The difference between the highest and the lowest end, in thousandths of the letters' size."""
        font, found = ttf.TTFont(FRONTEND / "fonts" / FONTS[name][1]), []
        names, glyphs = font.getBestCmap(), font.getGlyphSet()
        for sign in letters:
            pen = pens.BoundsPen(glyphs)
            glyphs[names[ord(sign)]].draw(pen)
            found.append(pen.bounds[3] * 1000 / font["head"].unitsPerEm)
        return max(found) - min(found)
    latin, cyrillic = "acemnorsuvwxz", "авгезиклмнопстхчшъыьэюя"
    assert tops("dyslexic", latin) < 40 < 100 < tops("dyslexic", cyrillic)
    assert tops("andika", latin) < 40 > tops("andika", cyrillic)
    told = page.evaluate("Object.fromEntries(window.AccessPage.FONTS.map((font) => [font.id, font.letters]))")
    assert {(name, language) for name, letters in told.items() for language, how in letters.items() if how == "rough"} == {("dyslexic", "ru"), ("dyslexic", "uk")}


def test_the_page_says_honestly_what_a_font_cannot_do(page):  # noqa: F811
    tab(page)
    note = page.locator("#reading-font-note")
    expect(note).to_be_hidden()
    page.locator("#setting-reading_font").select_option("hyperlegible")
    expect(note).to_contain_text("нет букв этого языка")
    expect(note).to_contain_text("В Andika они есть")  # the one that writes it well, not the one that does so unevenly
    page.locator("#setting-reading_font").select_option("andika")
    expect(note).to_be_hidden()
    page.locator("#setting-reading_font").select_option("dyslexic")
    expect(note).to_have_text(re.compile("^В OpenDyslexic буквы этого языка есть, но нарисованы неровно"))
    page.locator("#setting-reading_font").select_option("")
    expect(note).to_be_hidden()
    setting(page, language="zh")
    page.keyboard.press("Escape")
    page.evaluate("document.querySelector('[data-action=\"settings-discard\"].danger')?.click()")
    tab(page)
    page.locator("#setting-reading_font").select_option("dyslexic")
    expect(note).to_be_visible()
    expect(note).not_to_contain_text("Atkinson")  # no better one to name


def test_words_that_wrap_begin_at_the_edge(page):  # noqa: F811
    """Large letters in a narrow panel: the second line stands under the first, not in the middle."""
    setting(page, font_size=24)
    for place in (".new-session", ".sidebar-search", ".sidebar-link"):
        assert style(page, place, "textAlign") == "start", place


# Motion -------------------------------------------------------------------------------------------------------------------
MOVES = """() => document.getAnimations().filter((one) => one.playState === 'running').map((one) => one.animationName || one.transitionProperty)"""


@pytest.mark.parametrize("who", ["user", "system"])
def test_nothing_moves(page, who):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running'; s.messages.at(-1).complete = false;
      s.messages.at(-1).blocks = [{ type: 'tool', name: 'run_command', args: { command: 'pytest' }, state: 'running', result: '', started: Date.now() / 1000 }];
      s.subagents = { a1: { id: 'a1', name: 'Scout', status: 'running', task: 'x', stats: { live: 'waiting' }, messages: [] } }; window.__fixture.emit(); }""")
    page.wait_for_timeout(700)
    assert "spin" in page.evaluate(MOVES)
    page.emulate_media(reduced_motion="reduce") if who == "system" else setting(page, less_motion=True)
    page.wait_for_timeout(300)
    assert page.evaluate(MOVES) == []
    assert page.evaluate("document.documentElement.dataset.motion") == "less"
    # What says that something works is still there, standing still.
    expect(page.locator(".spinner:visible").first).to_be_visible()
    assert page.evaluate("window.Icons.logo('', true)").count("mark-animated") == 0


def test_a_gif_stands_still_too(page):  # noqa: F811
    from test_media_page import answer
    open_chat(page)
    setting(page, media_gif_autoplay=True, less_motion=True)
    answer(page, "![Moves](demo.gif)")
    expect(page.locator(".chat-media-frame.still")).to_have_count(1)
    setting(page, less_motion=False)
    expect(page.locator(".chat-media-frame.still")).to_have_count(0)


# Contrast and colours -------------------------------------------------------------------------------------------------------
SHEET = (FRONTEND / "access.css").read_text(encoding="utf-8")


def dressed(theme: str, *looks: str) -> dict[str, str]:
    """The colours of a built-in look with what these switches lay over it."""
    colors, own = dict(built_in()[theme]), lambda selector: {key: value.replace("!important", "").strip() for key, value in css_block(SHEET, selector).items()}
    for look in looks:
        colors.update(own(f":root{look}"))
        if theme == "dark":
            colors.update(own(f':root{look}[data-theme="dark"]'))
    return colors


HIGH, SAFE = '[data-contrast="high"]', '[data-colors="safe"]'


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("looks", [(HIGH,), (SAFE, HIGH, SAFE + HIGH)])
def test_high_contrast_is_seven_to_one(theme, looks):
    colors = dressed(theme, *looks)
    pale = {f"{text} on {ground}": round(contrast(colors[text], colors[ground]), 2) for text in (*TEXTS, "tool-call-error", "diff-removed-marker")
            for ground in GROUNDS if contrast(colors[text], colors[ground]) < 7}
    pale.update({f"{text} on accent-soft": round(contrast(colors[text], colors["accent-soft"]), 2) for text in ("ink", "muted", "accent") if contrast(colors[text], colors["accent-soft"]) < 7})
    assert not pale and contrast(colors["on-accent"], colors["accent"]) >= 7
    # And every line is seen, not only the edges of the fields.
    assert all(contrast(colors["line"], colors[ground]) >= 4.5 for ground in ("bg", "card", "sidebar", "panel"))
    assert all(contrast(colors["field-line"], colors[ground]) >= 7 for ground in ("bg", "card", "sidebar", "panel"))


# How colours look to eyes that tell fewer apart (Machado, Oliveira, Fernandes 2009; the whole loss of one kind of cones).
EYES = {"protan": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
        "deutan": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
        "tritan": [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]]}


def apart(one: str, other: str, eyes: str) -> float:
    """How far two colours stand from each other for these eyes: CIE76, where about 2 is just seen and 25 is another colour."""
    def lab(color):
        light = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (part / 255 for part in rgb(color))]
        r, g, b = (min(1, max(0, sum(share * v for share, v in zip(row, light)))) for row in EYES[eyes])
        x, y, z = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047, 0.2126 * r + 0.7152 * g + 0.0722 * b, (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
        f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116  # noqa: E731
        return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))
    return sum((a - b) ** 2 for a, b in zip(lab(one), lab(other))) ** 0.5


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_done_and_failed_stand_apart_for_every_eye(theme):
    usual = built_in()[theme]
    assert apart(usual["green"], usual["diff-removed-marker"], "deutan") < 25  # why the switch is there
    for looks in ((SAFE,), (HIGH, SAFE, SAFE + HIGH)):
        colors = dressed(theme, *looks)
        for good, bad in (("green", "danger"), ("green", "diff-removed-marker"), ("green", "tool-call-error"), ("accent", "danger"), ("accent", "warn"), ("green", "warn")):
            for eyes in EYES:
                assert apart(colors[good], colors[bad], eyes) >= 40, (looks, good, bad, eyes)
        assert all(contrast(colors[text], colors[ground]) >= 4.5 for text in TEXTS for ground in GROUNDS)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_switch_says_whether_it_is_on_in_high_contrast(page, theme):  # noqa: F811
    """By where its knob is, so the knob has to be seen on both grounds: in the dark it was white on white when off."""
    setting(page, theme=theme, high_contrast=True)
    tab(page)
    page.wait_for_timeout(300)
    for state in ("#settings-main .switch:checked", "#settings-main .switch:not(:checked)"):
        assert contrast(page.evaluate(COLOR, [state, "backgroundColor", "::before"]), page.evaluate(COLOR, [state, "backgroundColor"])) >= 3, state


def test_a_theme_of_the_users_keeps_its_fonts_under_high_contrast(page):  # noqa: F811
    theme = {"id": "mine-abc123", "name": "Mine", "base": "dark", "colors": {"bg": "#203040", "ink": "#8899aa", "accent": "#445566"}, "fonts": {"ui": "Arial, sans-serif"},
             "chat": {"user-message-bg": "#334455"}}
    setting(page, custom_themes=[theme], theme="custom:mine-abc123")
    color = lambda: page.evaluate(COLOR, ["body", "backgroundColor"])  # noqa: E731
    assert color() == "#203040"
    setting(page, high_contrast=True)
    assert color() == "#000000" and "Arial" in style(page, "body", "fontFamily")
    setting(page, high_contrast=False)
    assert color() == "#203040"


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("safe", [False, True])
def test_the_screens_read_at_seven_to_one(page, theme, safe):  # noqa: F811
    """axe's own rule for the higher level (WCAG 1.4.6) over what is on the screen, not over the names of the colours."""
    pytest.importorskip("axe_playwright_python", reason="axe-core comes with the development packages")
    from test_axe import CARD, HELPERS, SCRIPT
    setting(page, theme=theme, high_contrast=True, safe_colors=safe)
    page.evaluate(SCRIPT)
    found = {}

    def look(screen):
        page.wait_for_timeout(250)
        for what, why in page.evaluate("""async () => (await axe.run(document, { runOnly: ['color-contrast-enhanced', 'color-contrast'], rules: { 'color-contrast-enhanced': { enabled: true } }, resultTypes: ['violations'] }))
          .violations.flatMap((rule) => rule.nodes.map((node) => { const at = document.querySelector(node.target[0]); return [at.localName + (at.id ? '#' + at.id : [...at.classList].map((one) => '.' + one).join('')) + ' in ' + (at.parentElement.className || at.parentElement.id), node.any[0].message.slice(0, 150)]; }))"""):
            found.setdefault(what, f"{screen}: {why}")
    look("start")
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session; s.changes = { count: 2, added: 12, removed: 3, chars_added: 300, chars_removed: 90, files: [] };
      s.messages.at(-1).blocks.push({ type: 'tool', name: 'run_command', args: { command: 'pytest' }, state: 'error', result: '1 failed', started: 1, ended: 2 }); }""")
    page.evaluate(HELPERS)
    look("chat")
    page.evaluate(CARD)
    look("card")
    page.locator('.topbar [data-action="toggle-details"]').click()
    look("changes")
    page.locator("#mode-button").click()
    look("menu")
    page.keyboard.press("Escape")
    for name in ("accessibility", "appearance", "provider", "mcp", "locks", "about"):
        tab(page, name)
        look(name)
    assert not found, json.dumps(found, ensure_ascii=False, indent=1)


# Not by colour alone ----------------------------------------------------------------------------------------------------------
def test_a_state_has_a_sign_beside_its_colour(page):  # noqa: F811
    """What differs in colour differs in shape or in words too (WCAG 1.4.1)."""
    open_chat(page)
    page.evaluate("""() => { const s = window.__fixture.session, tool = (name, state) => ({ type: 'tool', name, args: { path: 'a.py' }, state, result: 'x', started: 1, ended: 2 });
      s.messages.at(-1).complete = false; s.status = 'running';
      s.messages.at(-1).blocks = [tool('read_file', 'done'), tool('edit_file', 'error'), tool('run_command', 'running')];
      const agent = (id, status) => ({ id, name: id, status, task: 'x', stats: {}, messages: [] });
      s.subagents = { a: agent('a', 'running'), b: agent('b', 'completed'), c: agent('c', 'error'), d: agent('d', 'cancelled') }; window.__fixture.emit(); }""")
    expect(page.locator(".agent-tab")).to_have_count(4)
    marks = page.locator(".agent-tab [data-action='agent-tab']").evaluate_all("(nodes) => nodes.map((node) => node.firstElementChild.outerHTML)")
    assert len(set(marks)) == 4
    page.locator(".sequence-summary, .tool-sequence summary").first.click()
    expect(page.locator(".tool-block")).to_have_count(3)
    signs = page.locator(".tool-block").evaluate_all("(nodes) => nodes.map((node) => (node.querySelector('.tool-status, .tool-state') || node.querySelector('summary')).innerText.trim() + (node.querySelector('.tool-status svg, .tool-state svg')?.innerHTML || ''))")
    assert len(set(signs)) == 3, signs


# Python's side -----------------------------------------------------------------------------------------------------------------
def test_the_settings_are_checked_and_stay_out_of_the_engine(tmp_path):
    from sim_gui.bridge import PAGE_ONLY
    from sim_gui.services.settings import DEFAULTS, Settings
    keys = {"line_spacing", "reading_font", "high_contrast", "safe_colors", "less_motion", "one_hand_keys"}
    assert keys <= PAGE_ONLY and keys <= set(DEFAULTS)
    settings = Settings(tmp_path)
    settings.save({"line_spacing": 140, "reading_font": "dyslexic", "one_hand_keys": "left", "high_contrast": True})
    assert settings.values["line_spacing"] == 140 and settings.values["reading_font"] == "dyslexic"
    for wrong in ({"line_spacing": 20}, {"reading_font": "Comic Sans"}, {"one_hand_keys": "both"}):
        with pytest.raises(ValueError, match=re.compile("|".join(wrong))):
            settings.save(wrong)


@pytest.mark.parametrize("name", ["OFL-AtkinsonHyperlegibleNext.txt", "OFL-Andika.txt", "OFL-OpenDyslexic.txt", "OFL-Noto.txt", "LICENSE-DejaVu.txt"])
def test_a_font_comes_with_its_licence(name):
    root = FRONTEND.parents[1]
    text = (FRONTEND / "fonts" / name).read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE Version 1.1" in text and text.startswith("Copyright") or "Bitstream Vera Fonts Copyright" in text
    assert name in (root / "NOTICE").read_text(encoding="utf-8")
    assert '"frontend/fonts/*"' in (root / "pyproject.toml").read_text(encoding="utf-8")
