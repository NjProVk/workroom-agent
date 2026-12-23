"""What is on the screens at one moment (sim_gui/services/screen_pick.py): the pixels of screens with scales of their
own, the windows on them, and the system's own picker where an app may not look at the screen itself."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QColor, QImage

from sim_gui.services import screen_pick
from sim_gui.services.screen_pick import Found, Shot


def picture(width, height, colour="#204060"):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return image


def second_screen(found=()):
    """A monitor of 2560 x 1440 at 150 %, to the right of one of 1920 and a little higher: Qt counts it 1707 wide."""
    return Shot.of(QRect(1920, -200, 1707, 960), picture(2560, 1440), found)


def test_a_window_is_found_where_it_is_seen_whatever_the_scale_of_its_screen():
    window = Found((2070, 100, 750, 600), "Error", [(2100, 400, 150, 45)])
    shot = second_screen([window])
    assert shot.scale == pytest.approx(1.5, abs=0.001)
    [seen] = shot.windows
    assert seen.title == "Error" and [round(value) for value in seen.area.getRect()] == [100, 200, 500, 400]
    # Back to pixels, the picture is the window to the pixel.
    assert (shot.cut(seen.area).width(), shot.cut(seen.area).height()) == (750, 600)
    # The first screen, at 125 %, does not have it.
    assert Shot.of(QRect(0, 0, 1536, 864), picture(1920, 1080), [window]).windows == []


def test_the_pixels_cut_out_are_those_selected():
    image = picture(1920, 1080, "#ffffff")
    for x in range(500, 600):
        for y in range(250, 300):
            image.setPixelColor(x, y, QColor("#ff0000"))
    shot = Shot.of(QRect(0, 0, 1536, 864), image)
    cut = shot.cut(QRectF(400, 200, 80, 40))
    assert (cut.width(), cut.height()) == (100, 50)
    assert {cut.pixelColor(x, y).name() for x in (0, 99) for y in (0, 49)} == {"#ff0000"}
    # A selection dragged past the edge ends at the edge.
    assert shot.cut(QRectF(1500, 800, 400, 400)).width() == 1920 - 1875


def test_under_the_pointer_is_the_front_window_then_its_smaller_parts():
    front = Found((100, 100, 400, 300), "Front", [(100, 140, 400, 260), (110, 150, 80, 30), (100, 100, 400, 300)])
    back = Found((0, 0, 1000, 800), "Back", [])
    shot = Shot.of(QRect(0, 0, 1000, 800), picture(1000, 800), [front, back])
    assert [row.area.width() for row in shot.under(QPointF(120, 160))] == [400, 400, 80]
    assert {row.title for row in shot.under(QPointF(120, 160))} == {"Front"}
    assert [row.title for row in shot.under(QPointF(700, 600))] == ["Back"]
    assert Shot.of(QRect(0, 0, 1000, 800), picture(1000, 800), []).under(QPointF(5, 5)) == []


def test_a_screen_that_gave_nothing_but_black_is_told_from_a_dark_one():
    dark = picture(400, 300, "#000000")
    assert screen_pick.blank(dark)
    for x in range(150, 260):
        for y in range(100, 200):
            dark.setPixelColor(x, y, QColor("#30343a"))
    assert not screen_pick.blank(dark)


@pytest.mark.parametrize("platform, environ, way", [
    ("win32", {}, "layer"), ("darwin", {}, "system"),
    ("linux", {"DISPLAY": ":0"}, "layer"), ("linux", {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}, "system"),
    ("linux", {"DISPLAY": ":0", "XDG_SESSION_TYPE": "wayland"}, "system"), ("linux", {}, "system")])
def test_where_an_app_may_not_look_at_the_screen_the_system_asks_the_user(platform, environ, way):
    assert screen_pick.way(platform, environ) == way


def test_the_systems_picker_leaves_no_copy_behind(tmp_path, monkeypatch):
    ran = []

    def run(command, **_options):
        ran.append(command)
        if command[0] == "screencapture":
            picture(30, 20).save(command[-1], "PNG")
    monkeypatch.setattr(screen_pick.subprocess, "run", run)
    image = screen_pick.by_system(tmp_path, "darwin")
    assert (image.width(), image.height()) == (30, 20) and ran[0][:2] == ["screencapture", "-i"]
    assert list(tmp_path.iterdir()) == []
    # Esc there: no file, and nothing to ask about.
    monkeypatch.setattr(screen_pick.subprocess, "run", lambda command, **_options: ran.append(command))
    assert screen_pick.by_system(tmp_path, "darwin") is None and list(tmp_path.iterdir()) == []


def test_on_wayland_the_portal_is_asked_first_then_the_tools_there_are(tmp_path, monkeypatch):
    kept = tmp_path / "Pictures" / "Screenshot.png"
    kept.parent.mkdir()
    picture(40, 40).save(str(kept), "PNG")
    monkeypatch.setattr(screen_pick, "portal", lambda: kept.as_uri())
    assert screen_pick.by_system(tmp_path, "linux").width() == 40 and not kept.exists()  # the portal's own copy goes too
    monkeypatch.setattr(screen_pick, "portal", lambda: "")  # the user closed it: nobody is asked again
    monkeypatch.setattr(screen_pick.subprocess, "run", lambda *_a, **_k: pytest.fail("asked twice"))
    assert screen_pick.by_system(tmp_path, "linux") is None

    def none():
        raise OSError("no portal")

    def spectacle(command, **_options):
        picture(50, 40).save(command[-1], "PNG")
    monkeypatch.setattr(screen_pick, "portal", none)
    monkeypatch.setattr(screen_pick.shutil, "which", lambda name: "/usr/bin/" + name if name == "spectacle" else None)
    monkeypatch.setattr(screen_pick.subprocess, "run", spectacle)
    assert screen_pick.by_system(tmp_path, "linux").width() == 50
    monkeypatch.setattr(screen_pick.shutil, "which", lambda _name: None)
    with pytest.raises(OSError):
        screen_pick.by_system(tmp_path, "linux")
    assert [path.name for path in tmp_path.iterdir()] == ["Pictures"]
