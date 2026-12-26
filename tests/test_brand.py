"""The logo: one SVG for the window, the tray, the release files, the page and the README."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "sim_gui" / "frontend" / "brand"


def qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_every_logo_file_is_an_svg_and_the_readmes_show_the_moving_one():
    for name in ("logo.svg", "logo-animated.svg", "mark.svg", "mark-animated.svg"):
        root = ElementTree.parse(BRAND / name).getroot()
        assert root.tag.endswith("svg") and root.get("viewBox") == "0 0 128 128", name
    for readme in ROOT.glob("README*.md"):
        assert 'src="sim_gui/frontend/brand/logo-animated.svg"' in readme.read_text(encoding="utf-8"), readme.name


def test_the_app_icon_is_drawn_from_the_svg_at_every_size():
    qt()
    from sim_gui import brand
    from sim_gui.app import app_icon
    image = brand.image(128)
    assert image.pixelColor(0, 0).alpha() == 0  # the tile's rounded corner
    tile = image.pixelColor(20, 64)
    assert (tile.red(), tile.green(), tile.blue()) == (0x0F, 0x17, 0x2A)
    assert {16, 32, 48, 256} <= {size.width() for size in app_icon().availableSizes()}


def test_the_ico_carries_every_size_so_windows_never_scales_one_up(tmp_path):
    qt()
    import struct
    from PySide6.QtGui import QIcon
    from sim_gui import brand
    path = brand.write_ico(tmp_path / "app.ico")
    data = path.read_bytes()
    assert struct.unpack("<HHH", data[:6]) == (0, 1, len(brand.ICO_SIZES))
    assert sorted(size.width() for size in QIcon(str(path)).availableSizes()) == sorted(brand.ICO_SIZES)
    # The user's own logo as well (a QIcon).
    assert struct.unpack("<HHH", brand.ico_bytes(brand.icon())[:6])[2] == len(brand.ICO_SIZES)


def test_the_release_icons_come_from_the_same_svg(tmp_path):
    qt()
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        import icon
    finally:
        sys.path.remove(str(ROOT / "packaging"))
    assert icon.LOGO == BRAND / "logo.svg"
    paths = icon.write(tmp_path)
    assert paths["png"].is_file() and (paths["iconset"] / "icon_16x16.png").is_file()
    from PySide6.QtGui import QImage
    big = QImage(str(paths["png"]))
    assert big.width() == 512 and big.pixelColor(80, 256).blue() == 0x2A


playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def test_the_page_shows_the_brand_mark_until_the_user_has_a_logo(page):  # noqa: F811
    expect(page.locator('.brand-symbol img.brand-logo')).to_have_attribute('src', 'brand/mark.svg')
    expect(page.locator('.welcome-logo img.brand-logo')).to_have_attribute('src', 'brand/mark-animated.svg')
    page.wait_for_function("[...document.querySelectorAll('img.brand-logo')].every((img) => img.complete && img.naturalWidth > 0)")
    # Less motion asked for: the welcome logo stands still.
    page.emulate_media(reduced_motion="reduce")
    page.evaluate("Icons.hydrate()")
    expect(page.locator('.welcome-logo img.brand-logo')).to_have_attribute('src', 'brand/mark.svg')


def test_the_moving_mark_goes_smoothly_and_comes_to_rest_in_the_still_one(page):  # noqa: F811
    """After its last round the page puts mark.svg in its place: it was cut off half way, with a light in the middle."""
    import io
    from PySide6.QtGui import QImage

    def drawn(name, *moments):
        page.set_content(f"<body style='margin:0;background:#0f1520'>{(BRAND / name).read_text(encoding='utf-8')}</body>")
        page.evaluate("() => document.querySelector('svg').pauseAnimations()")
        for moment in moments:
            page.evaluate("(at) => document.querySelector('svg').setCurrentTime(at)", moment)
            image = QImage.fromData(io.BytesIO(page.screenshot(clip={"x": 0, "y": 0, "width": 128, "height": 128})).getvalue())
            yield bytes(image.convertToFormat(QImage.Format.Format_Grayscale8).constBits())

    def change(one, other):
        return sum(abs(a - b) for a, b in zip(one, other)) / len(one)
    (still,), (rest,) = drawn("mark.svg", 0), drawn("mark-animated.svg", 9.05)
    assert change(rest, still) < 0.05
    for name, begin in (("logo-animated.svg", 1.8), ("mark-animated.svg", 7.2)):
        shots = list(drawn(name, *(begin + at / 30 for at in range(55))))
        steps = [change(one, other) for one, other in zip(shots, shots[1:])]
        assert max(steps) < 1.3, (name, max(steps))
