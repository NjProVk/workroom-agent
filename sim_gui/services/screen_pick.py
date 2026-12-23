"""What is on the screens at one moment: a picture of each and the windows seen on it ("select on the screen and
ask"). It is looked at only when the user asks, never before and never by itself.

The picture and the list of windows are taken together, before anything of the app's is shown: what the user then
points at is what the picture shows. Windows and X11 tell where a window is in the pixels of its screen, Qt counts in
units of its own, and every screen may have its own scale: Shot is the one place where the two meet.

macOS and Wayland let no program look at the screen by itself: there the system asks the user what to take (way,
by_system), and its file is deleted once it is read."""
from __future__ import annotations

import ctypes
from dataclasses import dataclass, field
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from PySide6.QtCore import QPointF, QRect, QRectF, QUrl
from PySide6.QtGui import QGuiApplication, QImage

PICKING = 600  # seconds the system's own picker may take


@dataclass
class Found:
    """A window as the system tells of it: (x, y, width, height) in pixels, and those of the parts inside it."""
    area: tuple[int, int, int, int]
    title: str = ""
    parts: list = field(default_factory=list)


@dataclass
class Window:
    area: QRectF
    title: str = ""
    parts: list[QRectF] = field(default_factory=list)


@dataclass
class Shot:
    """One screen: where it stands among the others as Qt counts, its pixels, and its windows, the front one first,
    counted as Qt does from the screen's own corner."""
    area: QRect
    image: QImage
    windows: list[Window] = field(default_factory=list)

    @classmethod
    def of(cls, area: QRect, image: QImage, found=()) -> "Shot":
        shot = cls(area, image)
        for row in found:
            if (inside := shot.local(row.area)) is not None:
                shot.windows.append(Window(inside, row.title, [part for one in row.parts if (part := shot.local(one)) is not None]))
        return shot

    @property
    def scale(self) -> float:
        return self.image.width() / max(1, self.area.width())

    @property
    def whole(self) -> QRectF:
        return QRectF(0, 0, self.area.width(), self.area.height())

    def local(self, pixels) -> QRectF | None:
        """Qt keeps a screen's corner where the system has it and scales only what is on the screen."""
        x, y, width, height = pixels
        rect = QRectF((x - self.area.x()) / self.scale, (y - self.area.y()) / self.scale, width / self.scale, height / self.scale)
        rect = rect.intersected(self.whole)
        return rect if rect.width() >= 2 and rect.height() >= 2 else None

    def cut(self, area: QRectF) -> QImage:
        left, top = round(area.left() * self.scale), round(area.top() * self.scale)
        pixels = QRect(left, top, round(area.right() * self.scale) - left, round(area.bottom() * self.scale) - top)
        return self.image.copy(pixels.intersected(self.image.rect()))

    def under(self, point: QPointF) -> list[Window]:
        """The window under a point, then its parts there, each smaller than the one before."""
        window = next((row for row in self.windows if row.area.contains(point)), None)
        if window is None:
            return []
        rows, sizes = [window], {(window.area.width(), window.area.height())}
        for part in sorted((part for part in window.parts if part.contains(point)), key=lambda part: -part.width() * part.height()):
            if (part.width(), part.height()) not in sizes:
                sizes.add((part.width(), part.height()))
                rows.append(Window(part, window.title))
        return rows


@dataclass
class Cut:
    """What the user selected: its pixels, where it is on the screen (None: the system did not say), and the title of
    the window it is."""
    image: QImage
    spot: QRect | None = None
    title: str = ""


def way(platform=sys.platform, environ=os.environ) -> str:
    """"layer": the app shows the screen and the user points at it. "system": only the system may ask."""
    x11 = environ.get("DISPLAY") and not environ.get("WAYLAND_DISPLAY") and environ.get("XDG_SESSION_TYPE") != "wayland"
    return "layer" if platform == "win32" or (platform != "darwin" and x11) else "system"


def shots() -> list[Shot]:
    """Every screen as it is now."""
    found = windows()
    return [Shot.of(screen.geometry(), picture, found) for screen in QGuiApplication.screens()
            if not (picture := screen.grabWindow(0).toImage()).isNull()]


def windows() -> list[Found]:
    """The windows to be seen, the front one first; none where the system does not tell."""
    platform = QGuiApplication.platformName()
    try:
        if platform == "windows":
            return _windows_of_windows()
        if platform == "xcb":
            from . import x11
            return [Found(*row) for row in x11.windows()]
    except OSError:
        pass  # a rectangle can still be drawn
    return []


def blank(image: QImage) -> bool:
    """A game or a protected film gave nothing but black in place of its picture."""
    small = image.scaled(16, 16)
    return all(small.pixelColor(x, y).lightness() < 3 for x in range(small.width()) for y in range(small.height()))


# Windows -------------------------------------------------------------------------------------------------------------
IGNORED = {"tooltips_class32", "IME", "MSCTFIME UI", "SysShadow", "ForegroundStaging"}
TRANSPARENT, LAYERED = 0x20, 0x80000  # extended styles: clicks fall through it; drawn over what is behind
FRAME_BOUNDS, CLOAKED = 9, 14  # DWM: the frame that is seen, without the shadow around it; on another desktop
FULL_SCREEN_GAME = 3


def _windows_of_windows() -> list[Found]:
    from ctypes import wintypes as w
    user32, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
    visit = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user32.EnumWindows.argtypes, user32.EnumChildWindows.argtypes = [visit, w.LPARAM], [w.HWND, visit, w.LPARAM]
    for name in ("IsWindowVisible", "IsIconic", "GetWindowTextLengthW"):
        getattr(user32, name).argtypes = [w.HWND]
    user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
    user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [w.POINT], w.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
    dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]

    def area(handle, frame=True):
        rect = w.RECT()
        if not frame or dwm.DwmGetWindowAttribute(handle, FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)):
            user32.GetWindowRect(handle, ctypes.byref(rect))
        return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top

    def words(read, handle, size=260):
        text = ctypes.create_unicode_buffer(size)
        read(handle, text, size)
        return text.value

    def touched(handle, box):
        """Some programs lay a clear window over the whole screen: a click goes through it, and so does ours."""
        x, y, width, height = box
        return any(user32.GetAncestor(user32.WindowFromPoint(w.POINT(x + width * right // 4, y + height * down // 4)), 2) == handle
                   for right in (1, 2, 3) for down in (1, 2, 3))

    def seen(handle):
        cloaked, style = w.DWORD(), user32.GetWindowLongW(handle, -20)
        dwm.DwmGetWindowAttribute(handle, CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if not user32.IsWindowVisible(handle) or user32.IsIconic(handle) or cloaked.value or style & TRANSPARENT \
                or words(user32.GetClassNameW, handle) in IGNORED:
            return None
        box = area(handle)
        return box if box[2] > 0 and box[3] > 0 and not (style & LAYERED and not touched(handle, box)) else None

    rows = []

    def top(handle, _):
        if (box := seen(handle)) is not None:
            row = Found(box, words(user32.GetWindowTextW, handle))

            def inner(child, _):
                if user32.IsWindowVisible(child):
                    row.parts.append(area(child, frame=False))
                return True
            user32.EnumChildWindows(handle, visit(inner), 0)
            rows.append(row)
        return True
    user32.EnumWindows(visit(top), 0)
    return rows


def in_game() -> bool:
    """A game has the screen to itself (Windows): a window over it would throw the player out."""
    if sys.platform != "win32":
        return False
    state = ctypes.c_int()
    return ctypes.WinDLL("shell32").SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value == FULL_SCREEN_GAME


# The system's own picker ---------------------------------------------------------------------------------------------
# On Linux, when there is no portal: what is installed, each told to let the user choose an area.
TOOLS = (("spectacle", "-r", "-b", "-n", "-o"), ("gnome-screenshot", "-a", "-f"))


def by_system(folder: Path, platform=sys.platform) -> QImage | None:
    """The user chooses in the system's own way; None when they changed their mind. It waits for them: not for the
    app's main thread. OSError: this system has no way to choose."""
    path = Path(folder) / f"screen-{uuid.uuid4().hex}.png"
    try:
        if platform == "darwin":
            subprocess.run(["screencapture", "-i", "-x", str(path)], timeout=PICKING)
        else:
            try:
                address = portal()
                if not address:
                    return None
                path = Path(QUrl(address).toLocalFile())
            except OSError:
                tool = next((row for row in TOOLS if shutil.which(row[0])), None)
                if tool is None:
                    raise
                subprocess.run([*tool, str(path)], timeout=PICKING)
        image = QImage(str(path))
        return None if image.isNull() else image
    except subprocess.TimeoutExpired:
        return None
    finally:
        path.unlink(missing_ok=True)


def portal() -> str:
    """The picture's address from the desktop's own screenshot window (xdg-desktop-portal); "" when it was closed."""
    from .screen_portal import ask
    return ask(PICKING)
