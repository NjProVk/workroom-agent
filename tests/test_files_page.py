"""What a file is shown as on the page, in the changes and in the files of the project: a picture, a sound, an array, a table,
its text; and the tab of the project's files above the chat (file_look.js, table_view.js, files_page.js)."""
import base64
import re
import struct
import zlib

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services.file_look import png  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_tabs_changes_page import open_chat  # noqa: E402


def drawn(width, height, color):
    return "data:image/png;base64," + base64.b64encode(png(width, height, 3, bytes(color) * (width * height))).decode()


RED, BLUE = drawn(40, 30, (200, 30, 30)), drawn(60, 60, (30, 30, 200))
WAV = "data:audio/wav;base64," + base64.b64encode(b"RIFF" + struct.pack("<I", 836) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 8000, 1, 8) + b"data" + struct.pack("<I", 800) + b"\x80" * 800).decode()


def look(url, name, kind="image", size=2048, **more):
    return {"kind": kind, "url": url, "name": name, "size": size, **more}


ARRAY = {"kind": "array", "name": "0.npy", "size": 1228928, "shape": [640, 640, 3], "type": "uint8", "low": 0, "high": 255, "order": "BGR", "pictures": {"RGB": RED, "BGR": BLUE}}
CHANGED = {
    "img/new.jpg": {"content": "", "binary": True, "old_bytes": 0, "new_bytes": 7065, "now": look(RED, "new.jpg", size=7065)},
    "img/other.png": {"content": "", "binary": True, "old_bytes": 5120, "new_bytes": 7065, "was": look(RED, "other.png", size=5120), "now": look(BLUE, "other.png", size=7065)},
    "img/gone.png": {"content": "", "binary": True, "old_bytes": 5120, "new_bytes": 0, "was": look(RED, "gone.png", size=5120)},
    "img/big.png": {"content": "", "large": True, "lost": True, "old_bytes": 3145728, "new_bytes": 4194304, "now": look(BLUE, "big.png", size=4194304)},
    "img/0.npy": {"content": "", "binary": True, "old_bytes": 0, "new_bytes": 1228928, "now": ARRAY},
    "labels.npy": {"content": "", "binary": True, "old_bytes": 0, "new_bytes": 2528, "now": {"kind": "array", "name": "labels.npy", "size": 2528, "shape": [120, 5], "type": "float32"}},
    "hit.wav": {"content": "", "binary": True, "old_bytes": 0, "new_bytes": 844, "now": look(WAV, "hit.wav", "audio", 844)},
    "logo.svg": {"content": "--- /dev/null\n+++ b/logo.svg\n@@ -0,0 +1 @@\n+<svg/>\n", "added": 1, "removed": 0, "chars_added": 7, "chars_removed": 0, "now": look(BLUE, "logo.svg", size=7)},
    "model.bin": {"content": "", "binary": True, "old_bytes": 0, "new_bytes": 102400},
    "run.log": {"content": "", "large": True, "old_bytes": 0, "new_bytes": 3145728},
    ".secret.png": {"content": "", "binary": True, "closed": True, "old_bytes": 0, "new_bytes": 900},
    "prices.csv": {"content": "--- a/prices.csv\n+++ b/prices.csv\n@@ -2,3 +2,4 @@\n-mug;180,50;12\n+mug;195,00;12\n notebook;95,00;40\n pen;1 450,30;310\n+flask;640,00;15\n",
                   "head": "item;price;stock", "added": 2, "removed": 1, "chars_added": 30, "chars_removed": 14},
    "bench.csv": {"content": "--- /dev/null\n+++ b/bench.csv\n@@ -0,0 +1,3 @@\n+time,mode,ms\n+2026-12-30 00:12:06,manual,455.3\n+2026-12-30 00:12:07,\"auto, fast\",7.1\n", "head": "time,mode,ms",
                  "added": 3, "removed": 0, "chars_added": 90, "chars_removed": 0},
}


def give(page, changed=CHANGED, **more):  # noqa: F811
    """The files the chat has changed, and what the app would answer about each."""
    files = [{"path": path, "status": "D" if not one.get("new_bytes", 1) else "M" if one.get("old_bytes") or one.get("removed") else "A", "added": one.get("added", 0), "removed": one.get("removed", 0),
              "chars_added": 0, "chars_removed": 0, "old_bytes": one.get("old_bytes", 0), "new_bytes": one.get("new_bytes", 100), **({"binary": True} if one.get("binary") or one.get("large") else {})}
             for path, one in changed.items()]
    page.evaluate("""([changed, files, more]) => { const f = window.__fixture; f.changed = {}; for (const [path, one] of Object.entries(changed)) f.changed[path] = { path, ...one };
      Object.assign(f, more); f.session.changes = { files, count: files.length, added: 6, removed: 1, chars_added: 0, chars_removed: 0 }; f.emit(); }""", [changed, files, more])


def open_change(page, path):  # noqa: F811
    if not page.locator("#changes-tab-content").is_visible():
        page.locator("#change-card [data-action='view-session-changes']").first.click()
        page.locator("#details-content [data-action='changes-tab-open']").first.click()
    page.locator(f'.changes-page-file[data-path="{path}"]').click()
    expect(page.locator(".changes-page-path strong")).to_have_text(path)
    return page.locator(".changes-page-diff")


def row(page, path):  # noqa: F811
    return page.locator(f'.changes-page-file[data-path="{path}"] .diff-count')


# The changes --------------------------------------------------------------------------------------------------------

def test_a_picture_of_the_changes_is_a_picture(page):  # noqa: F811
    """It said "Binary or oversized file", "+0 lines" and "+0 −0" of a photo."""
    open_chat(page)
    give(page)
    shown = open_change(page, "img/new.jpg")
    expect(shown.locator(".look-side img")).to_have_attribute("src", RED)
    expect(shown.locator(".look-facts")).to_have_text("40 × 30")  # as large as it is, known once it is here
    expect(shown.locator(".changes-page-path")).to_contain_text("+6,9 КБ")
    expect(shown).not_to_contain_text("строк")
    expect(row(page, "img/new.jpg")).to_have_text("6,9 КБ")
    expect(row(page, "prices.csv")).to_have_text("+2 −1")
    # The same viewer as in the chat, and Esc puts the focus back.
    shown.locator(".chat-media-frame").click()
    expect(page.locator(".media-viewer img")).to_have_attribute("src", RED)
    page.keyboard.press("Escape")
    expect(page.locator(".media-viewer")).to_have_count(0)


def test_a_changed_picture_stands_beside_what_it_was(page):  # noqa: F811
    open_chat(page)
    give(page)
    shown = open_change(page, "img/other.png")
    expect(shown.locator(".look-side")).to_have_count(2)
    expect(shown.locator("figcaption")).to_have_text(["Было40 × 30 · 5 КБ", "Стало60 × 60 · 6,9 КБ"])
    expect(shown.locator(".changes-page-path")).to_contain_text("5 КБ → 6,9 КБ")
    one, other = (shown.locator(".look-side").nth(index).bounding_box() for index in (0, 1))
    assert abs(one["y"] - other["y"]) < 1 and other["x"] > one["x"] + 100
    gone = open_change(page, "img/gone.png")
    expect(gone.locator("figcaption")).to_have_text("Было40 × 30")
    expect(gone.locator(".look-note")).to_have_text("Файл удалён.")
    expect(gone.locator(".changes-page-path")).to_contain_text("−5 КБ")
    expect(gone.locator('[data-action="files-tab-open"]')).to_have_count(0)  # there is no file to open
    lost = open_change(page, "img/big.png")
    expect(lost.locator(".look-side")).to_have_count(1)
    expect(lost.locator(".look-note")).to_contain_text("Прежняя версия не сохранилась")


def test_an_array_is_drawn_and_its_colours_can_be_turned(page):  # noqa: F811
    open_chat(page)
    give(page)
    shown = open_change(page, "img/0.npy")
    expect(shown.locator(".look-facts")).to_have_text("Массив NumPy · 640 × 640 × 3 · uint8 · от 0 до 255")
    expect(shown.locator('.look-order [aria-pressed="true"]')).to_have_text("BGR")
    expect(shown.locator("img")).to_have_attribute("src", BLUE)
    shown.locator(".look-order button", has_text="RGB").click()
    expect(shown.locator("img")).to_have_attribute("src", RED)
    expect(shown.locator('.look-order [aria-pressed="true"]')).to_have_text("RGB")
    shown.locator(".chat-media-frame").click()
    expect(page.locator(".media-viewer img")).to_have_attribute("src", RED)  # the viewer opens what is seen
    page.keyboard.press("Escape")
    # One that is no picture is told in words.
    words = open_change(page, "labels.npy")
    expect(words.locator(".look-told")).to_have_text("Массив NumPy · 120 × 5 · float32")
    expect(words.locator("img")).to_have_count(0)


def test_a_sound_has_its_player_and_the_rest_says_what_it_is(page):  # noqa: F811
    open_chat(page)
    give(page)
    player = open_change(page, "hit.wav").locator("audio")
    expect(player).to_be_visible()
    assert player.bounding_box()["width"] > 250  # it was drawn with no width at all
    expect(open_change(page, "model.bin").locator(".panel-empty")).to_contain_text("Двоичный файл, текста в нём нет")
    expect(open_change(page, "run.log").locator(".panel-empty")).to_contain_text("Файл слишком большой")
    closed = open_change(page, ".secret.png")
    expect(closed.locator(".panel-empty")).to_contain_text("Замки")
    expect(closed.locator("img")).to_have_count(0)


def test_what_the_browser_cannot_show_is_said(page):  # noqa: F811
    """A clip in a coding the browser does not know, or a broken picture, was an empty frame and not a word."""
    open_chat(page)
    broken = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"no picture").decode()
    give(page, {"broken.png": {"content": "", "binary": True, "old_bytes": 0, "new_bytes": 18, "now": look(broken, "broken.png", size=18)}, "clip.mp4": {"content": "", "binary": True, "old_bytes": 0, "new_bytes": 18, "now": look("data:video/mp4;base64,AAAA", "clip.mp4", "video", 18)}})
    for path in ("broken.png", "clip.mp4"):
        shown = open_change(page, path)
        expect(shown.locator(".look-told")).to_contain_text("Браузер не может это показать")
        expect(shown.locator("img, video, figcaption")).to_have_count(0)  # nor an empty line where its size would be


def test_in_arabic_the_unit_follows_its_number(page):  # noqa: F811
    """It was read as "MB 1.5": the size was laid from left to right with a unit that is an Arabic word."""
    open_chat(page)
    setting(page, language="ar")
    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    give(page, {"model.bin": {"content": "", "binary": True, "old_bytes": 0, "new_bytes": 408}})
    head = open_change(page, "model.bin").locator(".changes-page-path .added")
    expect(head).to_contain_text("بايت")
    # From the right: the number, its sign on its left as in the counts of lines, then the word.
    places = head.evaluate("(node) => { const text = node.firstChild, at = (sign) => { const one = document.createRange(), from = text.data.indexOf(sign); one.setStart(text, from); one.setEnd(text, from + 1); return one.getBoundingClientRect().x; }; return ['ب', '+', '4', '8'].map(at); }")
    assert places == sorted(places)


def test_news_of_other_files_leaves_the_open_one_as_it_is(page):  # noqa: F811
    """Each file the agent touched had the open one drawn anew, a long one line by line."""
    open_chat(page)
    log = "--- /dev/null\n+++ b/x\n@@ -0,0 +1,8000 @@\n" + "".join(f"+line {n}\n" for n in range(8000))
    both = {"long.log": {"content": log, "added": 8000}, "a.py": {"content": "", "added": 1}}
    give(page, both)
    shown = open_change(page, "long.log")
    expect(shown.locator(".diff-line")).to_have_count(3000)
    page.evaluate("() => { document.querySelector('.changes-page-diff .diff-line').mark = 1; }")
    both["a.py"]["added"] = 2
    give(page, both)
    expect(row(page, "a.py")).to_have_text("+2 −0")
    assert page.evaluate("document.querySelector('.changes-page-diff .diff-line').mark") == 1
    # Its button goes on from what is drawn, and the last piece is the end of the file.
    shown.locator(".look-more").focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelectorAll('.changes-page-diff .diff-line').length === 8001")
    assert page.evaluate("[...document.querySelectorAll('.changes-page-diff .diff-line')].slice(2999, 3002).map((one) => one.textContent)") == ["+line 2998", "+line 2999", "+line 3000"]


def test_what_stands_under_the_head_does_not_jump_from_file_to_file(page):  # noqa: F811
    open_chat(page)
    give(page)
    heads = {open_change(page, path).locator(".changes-page-path").bounding_box()["height"] for path in ("img/new.jpg", "img/gone.png", "prices.csv", "logo.svg")}
    assert len(heads) == 1, heads


def test_a_table_is_read_as_a_table(page):  # noqa: F811
    """A .csv of measurements was a wall of commas."""
    open_chat(page)
    give(page)
    shown = open_change(page, "bench.csv")
    table = shown.locator(".data-table")
    expect(table.locator("thead th")).to_have_text(["", "time", "mode", "ms"])
    expect(table.locator("tbody tr")).to_have_count(3)
    expect(table.locator("tbody tr").nth(0)).to_have_text("новый файл")
    expect(table.locator("tbody tr").nth(2).locator("th, td")).to_have_text(["3", "2026-12-30 00:12:07", "auto, fast", "7.1"])
    expect(table.locator("tbody .number")).to_have_text(["455.3", "7.1"])
    changed = open_change(page, "prices.csv").locator(".data-table")
    expect(changed.locator("thead th")).to_have_text(["", "item", "price", "stock"])  # named by the file, not by the lines that changed
    expect(changed.locator("tbody tr")).to_have_text(["Строки 2–5", "−2mug180,5012", "+2mug195,0012", "3notebook95,0040", "4pen1 450,30310", "+5flask640,0015"])
    expect(changed.locator(".other")).to_have_text(["180,50", "195,00"])  # what is another in the row
    expect(changed.locator("thead .number")).to_have_text(["price", "stock"])


def test_the_text_is_one_press_away_and_stays_chosen(page):  # noqa: F811
    open_chat(page)
    give(page)
    shown = open_change(page, "prices.csv")
    switch = shown.locator(".look-switch")
    expect(switch.locator('[aria-pressed="true"]')).to_have_text("Таблица")
    switch.locator("button", has_text="Текст").click()
    expect(shown.locator(".data-table")).to_have_count(0)
    expect(shown.locator(".diff-add")).to_have_text(["+mug;195,00;12", "+flask;640,00;15"])
    # The next one opens the same way, a drawing made of words too.
    drawing = open_change(page, "logo.svg")
    expect(drawing.locator(".diff-add")).to_have_text("+<svg/>")
    drawing.locator(".look-switch button", has_text="Картинка").click()
    expect(drawing.locator(".look-side img")).to_have_attribute("src", BLUE)
    expect(open_change(page, "bench.csv").locator(".data-table")).to_be_visible()
    # News of the chat meanwhile leaves what is chosen as it is.
    page.evaluate("() => { window.__fixture.session.messages.at(-1).text = 'x'; window.__fixture.emit(); }")
    expect(shown.locator(".data-table")).to_be_visible()


def test_what_is_long_is_drawn_piece_by_piece(page):  # noqa: F811
    """A log of 60 000 lines took over a second to be drawn, all of it at once."""
    open_chat(page)
    table = "n,name\n" + "".join(f"{n},row {n}\n" for n in range(1, 6001))
    log = "".join(f"line {n}\n" for n in range(1, 10001))
    content = lambda text: f"--- /dev/null\n+++ b/x\n@@ -0,0 +1,{text.count(chr(10))} @@\n" + "".join("+" + line + "\n" for line in text.splitlines())  # noqa: E731
    give(page, {"long.csv": {"content": content(table), "head": "n,name", "added": 6001}, "long.log": {"content": content(log), "added": 10000}})
    shown = open_change(page, "long.csv")
    expect(shown.locator("tbody tr")).to_have_count(1000)
    button = shown.locator(".look-more")
    expect(button).to_contain_text("осталось 5")
    button.scroll_into_view_if_needed()  # the end of what is drawn is in sight: the next piece comes by itself
    page.wait_for_function("() => document.querySelectorAll('.data-table tbody tr').length >= 4000")
    shown.locator(".data-table").evaluate("(node) => { node.scrollTop = node.scrollHeight; }")
    expect(shown.locator("tbody tr").last).to_have_text("6001" + "6000" + "row 6000")
    expect(button).to_have_count(0)
    lines = open_change(page, "long.log")
    expect(lines.locator(".diff-line")).to_have_count(3000)
    lines.locator(".look-more").focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelectorAll('.changes-page-diff .diff-line').length >= 9000")


def test_the_side_panel_and_the_window_of_a_turn_show_the_same(page):  # noqa: F811
    open_chat(page)
    give(page)
    page.evaluate("""() => { const f = window.__fixture; f.session.messages.at(-1).turn_files = [{ path: 'img/other.png', backup: 'b', after_hash: 'h' }, { path: 'prices.csv', backup: 'b', after_hash: 'h' }]; f.emit(); }""")
    page.locator("#change-card [data-action='view-session-changes']").first.click()
    listed = page.locator('#session-change-list .change-file[data-path="img/other.png"]')
    expect(listed).to_contain_text("5 КБ → 6,9 КБ")
    expect(listed).not_to_contain_text("строки")
    listed.click()
    panel = page.locator("#details-content")
    expect(panel.locator(".look-side img")).to_have_count(2)
    expect(panel.locator(".diff-statline")).to_have_text("5 КБ → 6,9 КБ")
    page.locator('[data-action="toggle-details"]').first.click()
    page.locator('#change-card [data-action="turn-files"]').click()
    window = page.locator(".turn-files-modal")
    window.locator('[data-path="img/other.png"]').click()
    expect(window.locator("#turn-diff .look-side img")).to_have_count(2)
    window.locator('[data-path="prices.csv"]').click()
    expect(window.locator("#turn-diff .data-table tbody tr")).to_have_count(6)
    window.locator(".look-switch button", has_text="Текст").click()
    expect(window.locator("#turn-diff .diff-add")).to_have_count(2)


# The files of the project -------------------------------------------------------------------------------------------

FOLDERS = {
    "": [{"name": "img", "path": "img", "directory": True}, {"name": "src", "path": "src", "directory": True}, {"name": "bench.csv", "path": "bench.csv", "directory": False, "size": 90},
         {"name": "README.md", "path": "README.md", "directory": False, "size": 50}],
    "img": [{"name": "raw", "path": "img/raw", "directory": True}, {"name": "0.jpg", "path": "img/0.jpg", "directory": False, "size": 7065}, {"name": "10.jpg", "path": "img/10.jpg", "directory": False, "size": 900}],
    "img/raw": [{"name": "0.npy", "path": "img/raw/0.npy", "directory": False, "size": 1228928}],
    "src": [{"name": "view.py", "path": "src/view.py", "directory": False, "size": 400}, {"more": 4500}],
}
OPENED = {
    "img/0.jpg": {"content": "", "size": 7065, "now": look(RED, "0.jpg", size=7065)},
    "img/raw/0.npy": {"content": "", "size": 1228928, "now": ARRAY},
    "bench.csv": {"content": "time,ms\n00:12,455.3\n00:13,7.1\n", "size": 32},
    "src/view.py": {"content": "".join(f"line {n}\n" for n in range(1, 5001)), "size": 45000},
    "README.md": {"content": "# Atlas\n", "size": 9000000, "cut": True},
    "model.bin": {"content": "", "size": 5, "binary": True},
}


def files(page):  # noqa: F811
    page.evaluate("([folders, opened]) => { const f = window.__fixture; f.folders = folders; f.opened = {}; for (const [path, one] of Object.entries(opened)) f.opened[path] = { path, ...one }; }", [FOLDERS, OPENED])


def open_files_tab(page):  # noqa: F811
    page.locator('[data-action="toggle-details"]').first.click()
    page.locator('[data-action="details-tab"][data-tab="files"]').click()
    page.locator("#files-in-tab").click()
    expect(page.locator(".files-row").first).to_be_visible()
    return page.locator("#files-tab-content")


def names(page):  # noqa: F811
    return page.locator(".files-row .filename > b, .files-more .filename")


def test_a_press_on_a_picture_in_the_files_shows_it(page):  # noqa: F811
    """It answered "Binary file: open it in its associated application", in red and in English."""
    open_chat(page)
    files(page)
    page.locator('[data-action="toggle-details"]').first.click()
    expect(page.locator("#files-in-tab")).to_be_hidden()  # of the files alone
    page.locator('[data-action="details-tab"][data-tab="files"]').click()
    page.locator('.file-row[data-path="img"]').click()
    page.locator('.file-row[data-path="img/0.jpg"]').click()
    panel = page.locator("#details-content")
    expect(panel.locator(".look-side img")).to_have_attribute("src", RED)
    expect(panel.locator(".look-facts")).to_have_text("40 × 30 · 6,9 КБ")
    page.locator('#details-content .file-back').click()
    expect(page.locator('.file-row[data-path="img/0.jpg"]')).to_be_visible()
    page.locator('#details-content .file-back').press("Enter")  # by a key: a second click there would come too soon (aim.js)
    page.locator('.file-row[data-path="src"]').click()
    page.locator('.file-row[data-action="folder-more"]').click()  # a long folder, further
    page.wait_for_function("() => window.__fixture.calls.filter((c) => c.method === 'files').at(-1).args.rows === 2500")
    page.locator('#details-content .file-back').press("Enter")
    page.wait_for_function("() => window.__fixture.calls.filter((c) => c.method === 'files').at(-1).args.rows === 500")
    page.locator('.file-row[data-path="img"]').click()
    page.locator('.file-row[data-path="img/0.jpg"]').click()
    expect(panel.locator(".look-side img")).to_be_visible()
    # The same file in the tab above the chat, the panel out of its way and the folders open around it.
    page.locator("#files-in-tab").click()
    expect(page.locator("#details")).to_be_hidden()
    expect(page.locator(".files-file .look-side img")).to_have_attribute("src", RED)
    expect(page.locator(".files-row.active")).to_have_attribute("data-path", "img/0.jpg")


def test_the_files_have_a_tab_above_the_chat(page):  # noqa: F811
    open_chat(page)
    files(page)
    tab = open_files_tab(page)
    expect(page.locator('[data-tab-key="files"]')).to_have_class(re.compile(r"\bactive\b"))
    expect(page.locator("#messages")).to_be_hidden()
    expect(names(page)).to_have_text(["img", "src", "bench.csv", "README.md"])
    expect(tab.locator(".files-file")).to_contain_text("Выбери файл слева")
    tab.locator('[data-path="img"]').click()
    expect(names(page)).to_have_text(["img", "raw", "0.jpg", "10.jpg", "src", "bench.csv", "README.md"])
    tab.locator('[data-path="src"]').click()
    expect(names(page).last).to_have_text("README.md")
    expect(tab.locator(".files-more")).to_have_text("Показать ещё 2 000")  # of the 4 500 left: not all of them at once
    tab.locator(".files-more").click()
    page.wait_for_function("() => window.__fixture.calls.filter((c) => c.method === 'files').at(-1).args.rows === 2500")
    assert page.evaluate("window.__fixture.calls.filter((c) => c.method === 'files').at(-1).args") == {"id": "fixture-session", "path": "src", "rows": 2500}
    tab.locator('[data-path="img"]').click()
    expect(names(page)).to_have_text(["img", "src", "view.py", "Показать ещё 2 000", "bench.csv", "README.md"])
    tab.locator('[data-path="bench.csv"]').click()
    expect(tab.locator(".data-table tbody tr")).to_have_count(2)
    expect(tab.locator(".files-facts")).to_have_text("32 Б")
    tab.locator('[data-path="README.md"]').click()
    expect(tab.locator(".look-note")).to_contain_text("Показано начало файла")
    expect(tab.locator(".line-text").first).to_have_text("# Atlas")
    # It is a tab like the others: the chat and back, closed, and there after the app is started again.
    page.locator("#code-tab").click()
    expect(tab).to_be_hidden()
    page.locator('[data-action="files-tab"]').click()
    expect(tab.locator(".files-row.active")).to_have_attribute("data-path", "README.md")
    assert page.evaluate("window.__fixture.calls.filter((c) => c.method === 'layout').at(-1).args.value.files") is True
    page.locator('[data-tab-key="files"]').click(button="right")
    page.locator('#popover [data-action="tab-side"][data-side="right"]').click()
    expect(page.locator('#tabs-right [data-action="files-tab"]')).to_be_visible()
    page.locator('[data-action="files-tab-close"]').click()
    expect(page.locator('[data-tab-key="files"]')).to_have_count(0)
    expect(page.locator("#messages")).to_be_visible()


def test_the_folders_are_walked_by_keys(page):  # noqa: F811
    open_chat(page)
    files(page)
    open_files_tab(page)
    on = lambda: page.evaluate("document.activeElement.dataset.path ?? document.activeElement.className")  # noqa: E731
    page.locator(".files-find").focus()
    page.keyboard.press("ArrowDown")
    assert on() == "img" and page.locator('.files-row[tabindex="0"]').count() == 1
    page.keyboard.press("ArrowRight")
    expect(names(page)).to_have_text(["img", "raw", "0.jpg", "10.jpg", "src", "bench.csv", "README.md"])
    assert on() == "img"  # opened, and the focus stays on it
    page.keyboard.press("ArrowRight")
    assert on() == "img/raw"
    page.keyboard.press("ArrowDown")
    assert on() == "img/0.jpg"
    page.keyboard.press("Enter")
    expect(page.locator(".files-file img")).to_have_attribute("src", RED)
    assert on() == "img/0.jpg"
    page.keyboard.press("ArrowLeft")
    assert on() == "img"
    page.keyboard.press("ArrowLeft")
    expect(names(page)).to_have_text(["img", "src", "bench.csv", "README.md"])
    page.keyboard.press("r")
    assert on() == "README.md"
    page.keyboard.press("Home")
    page.keyboard.press("ArrowUp")
    assert "files-find" in on()


def test_a_file_is_found_by_a_part_of_its_name(page):  # noqa: F811
    open_chat(page)
    files(page)
    tab = open_files_tab(page)
    field = page.locator(".files-find")
    field.fill("npy")
    found = tab.locator(".files-row.found")
    expect(found).to_have_count(1)
    expect(found).to_contain_text("img/raw")
    field.press("Enter")  # the first of them
    expect(tab.locator(".look-facts")).to_contain_text("640 × 640 × 3")
    field.press("Escape")
    expect(field).to_have_value("")
    # The search is over: the file is where it lies, its folders open around it.
    expect(names(page)).to_have_text(["img", "raw", "0.npy", "0.jpg", "10.jpg", "src", "bench.csv", "README.md"])
    expect(tab.locator(".files-row.active")).to_have_attribute("data-path", "img/raw/0.npy")
    field.fill("nothing like it")
    expect(tab.locator(".files-list")).to_contain_text("Такого файла здесь нет")


def test_the_tab_follows_the_agent(page):  # noqa: F811
    """A file the agent makes, or changes while it is open, is there without a press."""
    open_chat(page)
    files(page)
    tab = open_files_tab(page)
    tab.locator('[data-path="bench.csv"]').click()
    expect(tab.locator("tbody tr")).to_have_count(2)
    page.evaluate("""() => { const f = window.__fixture; f.folders[""].push({ name: "made.txt", path: "made.txt", directory: false, size: 5 });
      f.opened["bench.csv"].content += "00:14,9.9\\n"; f.changed = {};
      f.session.changes = { files: [{ path: "bench.csv", status: "M", added: 1, removed: 0, new_bytes: 42, mark: "b" }, { path: "made.txt", status: "A", added: 1, removed: 0, new_bytes: 5, mark: "a" }], count: 2, added: 2, removed: 0 }; f.emit(); }""")
    expect(names(page)).to_have_text(["img", "src", "bench.csv", "README.md", "made.txt"])
    expect(tab.locator("tbody tr")).to_have_count(3)
    expect(tab.locator('.files-row[data-path="made.txt"] .file-status')).to_have_text("A")
    # What the chat did to it is one press away, and the way back too.
    tab.locator('.files-acts [data-action="changes-tab-open"]').click()
    expect(page.locator("#changes-tab-content .changes-page-path strong")).to_have_text("bench.csv")
    page.locator('.changes-page-path [data-action="files-tab-open"]').click()
    expect(tab.locator(".files-row.active")).to_have_attribute("data-path", "bench.csv")


def test_a_file_that_grows_stays_where_it_is_read(page):  # noqa: F811
    """A log or a table the agent goes on writing jumped to its first line at every change, by way of "Loading"."""
    open_chat(page)
    rows = lambda many: "n,name\n" + "".join(f"{n},row {n}\n" for n in range(1, many + 1))  # noqa: E731
    change = lambda many: {"content": f"--- /dev/null\n+++ b/x\n@@ -0,0 +1,{many + 1} @@\n" + "".join("+" + line + "\n" for line in rows(many).splitlines()), "head": "n,name", "added": many + 1}  # noqa: E731
    seen = lambda box: page.evaluate("(box) => { const node = document.querySelector(box); return [node.scrollTop, node.scrollHeight]; }", box)  # noqa: E731
    give(page, {"log.csv": change(2500)})
    shown = open_change(page, "log.csv")
    page.evaluate("() => { window.said = []; new MutationObserver(() => window.said.push(document.querySelector('.changes-page-diff').textContent.slice(0, 40))).observe(document.querySelector('.changes-page-diff'), { childList: true, subtree: true }); }")
    page.locator(".changes-page-diff .look-more").scroll_into_view_if_needed()
    page.wait_for_function("() => document.querySelectorAll('.data-table tbody tr').length > 2400")
    page.locator(".changes-page-diff .data-table").evaluate("(node) => { node.scrollTop = 40000; }")
    give(page, {"log.csv": change(2600)})
    page.wait_for_function("() => document.querySelector('.changes-page-path').textContent.includes('2') && window.__fixture.calls.filter((c) => c.method === 'session_diff').length === 2")
    page.wait_for_timeout(200)
    assert abs(seen(".changes-page-diff .data-table")[0] - 40000) < 2
    assert not [words for words in page.evaluate("window.said") if "Загрузка" in words]
    # The same in the files, as text.
    files(page)
    page.evaluate("([a]) => { const f = window.__fixture; f.folders[''].push({ name: 'log.csv', path: 'log.csv', directory: false, size: 9 }); f.opened['log.csv'] = { path: 'log.csv', content: a, size: 9 }; }", [rows(5000)])
    page.locator("#code-tab").click()
    tab = open_files_tab(page)
    tab.locator('[data-path="log.csv"]').click()
    tab.locator(".look-switch button").last.click()
    expect(tab.locator(".code-line")).to_have_count(3000)
    tab.locator(".look-more").scroll_into_view_if_needed()
    expect(tab.locator(".code-line")).to_have_count(5002)
    page.locator(".files-file").evaluate("(node) => { node.scrollTop = 80000; }")
    page.evaluate("([b]) => { const f = window.__fixture; f.opened['log.csv'].content = b; f.session.changes = { files: [{ path: 'log.csv', status: 'M', added: 3, removed: 0, new_bytes: 11, mark: 'z' }], count: 1, added: 3, removed: 0 }; f.emit(); }", [rows(5100)])
    page.wait_for_function("() => window.__fixture.calls.filter((c) => c.method === 'read_file').length === 2")
    page.wait_for_timeout(200)
    assert abs(seen(".files-file")[0] - 80000) < 2


def test_a_file_named_in_an_answer_opens_where_it_was_chosen(page):  # noqa: F811
    open_chat(page)
    files(page)
    page.evaluate("""() => { const f = window.__fixture; f.session.messages.at(-1).blocks = [{ type: 'content', text: 'See `src/view.py:4000`.' }]; f.emit(); }""")
    link = page.locator('.path-link[data-path="src/view.py"]')
    link.click()
    line = page.locator("#details-content .code-line.line-flash")
    expect(line).to_contain_text("line 4000")  # further than what is drawn at first
    setting(page, files_open_in_tab=True)
    link.click()
    tab = page.locator("#files-tab-content")
    expect(tab.locator(".code-line.line-flash")).to_contain_text("line 4000")
    expect(tab.locator(".code-line.line-flash")).to_be_in_viewport()
    expect(tab.locator(".files-row.active")).to_have_attribute("data-path", "src/view.py")


def test_the_files_are_there_before_the_first_message(page):  # noqa: F811
    files(page)
    page.locator('[data-action="new"]').first.click()
    tab = open_files_tab(page)
    expect(names(page)).to_have_text(["img", "src", "bench.csv", "README.md"])
    tab.locator('[data-path="bench.csv"]').click()
    expect(tab.locator('[data-action="reveal-path"]')).to_have_count(0)  # what the app does for a chat's folder


def test_a_file_goes_with_the_message_from_the_tab(page):  # noqa: F811
    open_chat(page)
    files(page)
    tab = open_files_tab(page)
    tab.locator('[data-path="img"]').click()
    tab.locator('[data-path="img/0.jpg"]').click()
    tab.locator('.files-acts [data-action="attach-path"]').click()
    expect(page.locator("#toasts")).to_contain_text("Файл 0.jpg прикреплён к сообщению")
    tab.locator('.files-row[data-path="bench.csv"]').click(button="right")
    expect(page.locator("#popover .menu-item").first).to_have_text("Открыть файл")
    page.locator('#popover [data-action="attach-path"]').click()
    page.locator("#code-tab").click()
    expect(page.locator(".image-chip")).to_have_count(1)  # a picture goes as one, for the model to see
    expect(page.locator(".attachment-chip:not(.image-chip)")).to_contain_text("bench.csv")
    page.locator("#prompt").fill("look")
    page.locator("#prompt").press("Enter")
    page.wait_for_function("() => window.__fixture.calls.some((c) => c.method === 'send')")
    sent = page.evaluate("window.__fixture.calls.find((c) => c.method === 'send').args")
    assert sent["attachments"] == ["bench.csv"] and sent["images"][0]["name"] == "0.jpg"
    head = base64.b64decode(sent["images"][0]["data"].split(",")[1])[:3]
    assert head == b"\xff\xd8\xff"


def test_a_long_table_cut_inside_of_a_cell_is_a_table_still(page):  # noqa: F811
    open_chat(page)
    files(page)
    page.evaluate("() => { window.__fixture.opened['bench.csv'] = { path: 'bench.csv', content: 'n,words\\n1,one\\n2,\"two\\nlines\"\\n3,\"cut he\\n', size: 9000000, cut: true }; }")
    tab = open_files_tab(page)
    tab.locator('[data-path="bench.csv"]').click()
    expect(tab.locator(".data-table tbody tr")).to_have_text(["21one", "32two\nlines"])
    # A quote that is left open near the beginning is another thing: all that follows would be gone from the table.
    left = page.evaluate("() => { const text = 'n,words\\n1,\"open\\n' + '2,two\\n'.repeat(9000), made = window.TableView.create({ t: String, escape: String, formatNumber: String, changeLines: {}, pieces: {} }); return [made.whole('a.csv', text, true), made.whole('a.csv', text, false)]; }")
    assert left == [None, None]


def test_a_folder_that_does_not_open_says_why(page):  # noqa: F811
    """It closed again without a word, as if it had not been pressed."""
    open_chat(page)
    files(page)
    tab = open_files_tab(page)
    page.evaluate("() => { window.__fixture.folders.src = 'src: access is denied'; }")
    tab.locator('[data-path="src"]').click()
    expect(page.locator(".toast")).to_contain_text("src: access is denied")
    expect(tab.locator('[data-path="src"]')).to_have_attribute("aria-expanded", "false")
    expect(names(page)).to_have_text(["img", "src", "bench.csv", "README.md"])


def test_a_folder_that_is_gone_is_said_and_the_rest_stays(page):  # noqa: F811
    open_chat(page)
    files(page)
    tab = open_files_tab(page)
    tab.locator('[data-path="img"]').click()
    expect(names(page).nth(1)).to_have_text("raw")
    page.evaluate("() => { const f = window.__fixture; f.opened['bench.csv'] = undefined; const ask = f.folders; ask[''] = ask[''].filter((one) => one.name !== 'img'); }")
    tab.locator('[data-action="files-refresh"]').click()
    expect(names(page)).to_have_text(["src", "bench.csv", "README.md"])


def test_png_of_the_checks_is_one(page):  # noqa: F811
    assert zlib.crc32(b"IEND") == 0xAE426082 and page.evaluate("async (src) => { const one = new Image(); one.src = src; await one.decode(); return [one.naturalWidth, one.naturalHeight]; }", RED) == [40, 30]
