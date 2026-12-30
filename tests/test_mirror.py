"""The interface read from right to left (Arabic, Urdu): its sides are said as start and end, so that a page with
`dir="rtl"` turns round by itself."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / "sim_gui"
SHEETS = sorted([*GUI.glob("frontend/**/*.css"), *GUI.glob("builtin_extensions/**/*.css"), *GUI.glob("extension_examples/**/*.css")])
PAGES = [GUI / "frontend" / "extension.html", GUI / "services" / "export.py"]

# What stays said as left and right, and why. A selector is a regular expression for the whole of it.
KEPT = [
    (r"\.browser-(pointer|click)", "margin", "put by a script at a point of the window: half of its own size back from it"),
    (r"\.toast-stack", "left", "a script puts it at the middle of the message box, in the window's pixels"),
    (r"\.voice-button\.recording::after", "left", "its middle, the same from both sides"),
    (r"\.prompt-mirror", "left", "lies exactly over the field it repeats"),
    (r"\.frame-handle\..*", ".*", "the edges of a window by the compass: the pointer drags that very edge"),
    (r'\.markdown t[dh]\[align="(left|right)"\].*', "text-align", "the side the author of the table asked for"),
    (r":is\(\.changes-page-file, \.files-row\) \.file-dir|\.term-cwd", "direction", "a path cut at its start: its end is what tells two apart"),
    (r'\[dir="rtl"\] (\.diff \.place|:is\(\.diff-place, \.table-place span\))', "direction", "words of the interface among lines of code, which are read from left to right"),
    (r"\.scheme-port\.(in|out)", "left|right", "a scheme's canvas is not turned: where its blocks lie is the person's own"),
    (r"\.screen-aim > b", "left", "a mark on a picture of a screen, which is never turned"),
    (r"\.st :is\(p, input, strong\)\.code, \.st-option code, \.st-tile code", "text-align", "a program is read from left to right in any language"),
    (r"\.setup-swatch\.\w+", "background", "a slanted sample of two colours, with no side of its own"),
    (r"i\.k-retry|\.k-lost|(i|\.bar)\.r-(server|you|lost)|\.folded\.lost|\.st-bar \.model", "background", "slanted stripes, with no side of their own"),
]
SIDE = re.compile(r"(margin|padding|border|scroll-margin|scroll-padding)-(left|right)(-\w+)?|left|right|border-(top|bottom)-(left|right)-radius")


def rules(text):
    """(selector, property, value) of every declaration, however deep its rule lies."""
    for head, body in re.findall(r"([^{}]*)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", text, flags=re.S)):
        selector = " ".join(head.split(";")[-1].split())
        for line in split(body, ";"):
            name, colon, value = line.partition(":")
            if colon and not name.strip().startswith("--"):
                yield selector, name.strip().lower(), " ".join(value.replace("!important", "").split())


def split(value, by):
    """The parts of a value, whatever is in brackets being one part."""
    parts, depth = [""], 0
    for sign in value:
        depth += (sign == "(") - (sign == ")")
        if sign == by and not depth:
            parts.append("")
        else:
            parts[-1] += sign
    return [part.strip() for part in parts if part.strip()]


def one_sided(name, value):
    """Whether this declaration says a side of the screen, not the start or the end of the line."""
    parts, way = split(value, " "), "var(--way)" in value
    if SIDE.fullmatch(name) or name in {"text-align", "text-align-last", "float", "clear"} and value in {"left", "right"}:
        return True
    if name in {"margin", "padding", "inset", "border-width", "border-style", "border-color", "scroll-margin", "scroll-padding"}:
        return len(parts) == 4 and parts[1] != parts[3]
    if name == "border-radius" and "/" not in value:
        corners = (parts + parts[:1] * 3 if len(parts) == 1 else parts + parts[:2] if len(parts) == 2 else parts + parts[1:2] if len(parts) == 3 else parts)[:4]
        return corners[0] != corners[1] or corners[2] != corners[3]
    if way:
        return False
    if name in {"transform", "translate"}:
        shifts = re.findall(r"translate(?:X|3d)?\(\s*([^,()]+)", value) + (parts[:1] if name == "translate" and value != "none" else [])
        return any(not re.fullmatch(r"-?0\w*|-50%", shift.strip()) for shift in shifts)
    if name in {"box-shadow", "text-shadow"}:
        return any(re.match(r"-?[1-9.]", next((part for part in split(shadow, " ") if re.match(r"-?[\d.]", part)), "0")) for shadow in split(value, ","))
    if name.startswith("background") or name.startswith("mask"):
        turned = [angle for angle in re.findall(r"gradient\(\s*(-?[\d.]+)deg", value) if float(angle) % 180]
        return bool(turned or re.search(r"gradient\(\s*to [^,]*(left|right)", value) or re.search(r"(^|\s)(left|right)(\s|$|/)", re.sub(r"\(.*\)", "", value)))
    if name in {"object-position", "transform-origin"}:
        return bool(re.search(r"left|right", value))
    return name == "direction" and value == "rtl"  # what is read from left to right in any language may say so


def test_a_side_is_said_as_the_start_or_the_end_of_the_line():
    """What is to the left in English is to the right in Arabic. A side that must not turn is in KEPT with its reason;
    a shift, a shadow or a gradient, which have no start and end in CSS, is multiplied by `var(--way)`."""
    found, used = [], set()
    for path in SHEETS + PAGES:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".html":
            text = "".join(re.findall(r"<style>(.*?)</style>", text, flags=re.S))
        if path.suffix == ".py":
            text = re.search(r'STYLE = """(.*?)"""', text, flags=re.S)[1]
        for selector, name, value in rules(text):
            if not one_sided(name, value):
                continue
            kept = next((row for row in KEPT if re.fullmatch(row[0], selector) and re.fullmatch(row[1], name)
                         or all(re.fullmatch(row[0], one.strip()) for one in selector.split(",")) and re.fullmatch(row[1], name)), None)
            if kept:
                used.add(kept)
            else:
                found.append(f"{path.relative_to(ROOT).as_posix()}: {selector} {{ {name}: {value} }}")
    assert not found, "say start or end, or give the reason in KEPT:\n" + "\n".join(found)
    assert not [row[0] for row in KEPT if row not in used], "in the list, but nowhere in the styles"


def test_the_check_of_sides_sees_a_side():
    seen = [("margin-left", "4px"), ("left", "0"), ("text-align", "right"), ("float", "left"), ("padding", "0 2px 28px 6px"), ("border-left-color", "red"),
            ("border-radius", "9px 0 0 9px"), ("border-radius", "9px 0"), ("border-top-left-radius", "3px"), ("transform", "translateX(12px)"),
            ("transform", "translate(-4px, 0)"), ("box-shadow", "-14px 0 32px rgba(15, 23, 42, 0.18)"), ("box-shadow", "0 1px 2px red, 3px 0 0 blue"),
            ("background", "linear-gradient(to right, red, blue)"), ("background", "linear-gradient(90deg, red, blue)"), ("background-position", "right top")]
    assert not [row for row in seen if not one_sided(*row)]
    fine = [("margin-inline-start", "4px"), ("inset-inline", "0 auto"), ("text-align", "start"), ("padding", "0 2px 28px 2px"), ("padding", "calc(4px * var(--a, 1)) 6px"),
            ("border-radius", "14px"), ("border-radius", "9px 9px 0 0"), ("transform", "translateX(calc(12px * var(--way)))"), ("transform", "translate(-50%, -4px)"),
            ("box-shadow", "0 14px 32px rgba(15, 23, 42, 0.18)"), ("box-shadow", "inset 0 0 0 1px color-mix(in srgb, var(--c) 70%, black 12%), 0 1px 2px red"), ("background", "linear-gradient(var(--line), red)"),
            ("background", "linear-gradient(180deg, red, blue)"), ("background", "linear-gradient(calc(90deg * var(--way)), red, blue)")]
    assert not [row for row in fine if one_sided(*row)]


def test_arabic_and_urdu_are_the_languages_read_from_right_to_left():
    from sim_gui import i18n
    assert {code for code in i18n.names() if i18n.direction(code) == "rtl"} == {"ar", "ur"}
    assert i18n.direction(None) == i18n.direction("he-nowhere") == "ltr"


def test_the_first_paint_has_the_language_and_its_direction():
    """Else an Arabic reader would see the window drawn from left to right and turned round a moment later."""
    import threading
    import urllib.request
    from sim_gui.web_host import PageServer, static_handler
    for language, said in (("ar", b'<html lang="ar" data-theme="dark" dir="rtl"'), ("de", b'<html lang="de" data-theme="dark" dir="ltr"')):
        server = PageServer(("127.0.0.1", 0), static_handler(GUI / "frontend", "dark", b"", language=language))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/index.html", timeout=5) as answer:
                assert said in answer.read()
        finally:
            server.shutdown()
            server.server_close()


def test_an_arrow_between_arabic_words_points_where_they_go():
    """"Settings → Agent" is read from right to left there: the arrow turns too (between names in Latin letters it does not). "←→" are two keys."""
    import json
    letter, found = "[\u0600-\u06ff\ufb50-\ufdff\ufe70-\ufeff]", []

    def texts(node, path=""):
        if isinstance(node, str):
            yield path, node
        for key, value in node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ():
            yield from texts(value, f"{path}.{key}")
    for code in ("ar", "ur"):
        for path, text in texts(json.loads((GUI / "frontend" / "locales" / f"{code}.json").read_text(encoding="utf-8"))):
            if re.search(rf"{letter}[\W\d_]*→|→[\W\d_]*{letter}", text.replace("←→", "")):
                found.append(f"{code}{path}: {text[max(0, text.index('→') - 30):text.index('→') + 30]}")
    assert not found, "\n".join(found)


def test_the_trays_menu_and_the_apps_own_questions_turn_with_the_language(tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from sim_gui.app import app_icon
    from sim_gui.tray import Tray
    from test_qt_bridge import bridge_with_chat
    right, left = Qt.LayoutDirection.RightToLeft, Qt.LayoutDirection.LeftToRight
    _app, bridge, _session = bridge_with_chat(tmp_path, {"language": "ar"})
    try:
        tray = Tray(bridge, lambda: None, lambda: None, lambda: False, app_icon())
        tray.build()
        assert (tray.menu.layoutDirection(), QApplication.layoutDirection()) == (right, right)
        for language, way in (("de", left), ("ur", right), ("en", left)):
            bridge.settings.save({"language": language})
            tray.changed('{"type": "settings"}')
            assert (tray.menu.layoutDirection(), QApplication.layoutDirection()) == (way, way), language
    finally:
        QApplication.setLayoutDirection(left)
        bridge.close()
