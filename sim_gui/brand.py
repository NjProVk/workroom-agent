"""The app's logo, drawn from one SVG at any size: the window, the tray, shortcuts and the release
files use it. The page shows the same art from frontend/brand/ (the mark, without its tile)."""
from __future__ import annotations

from pathlib import Path

BRAND = Path(__file__).resolve().parent / "frontend" / "brand"
LOGO = BRAND / "logo.svg"
# The sizes the system picks from: title bars and the tray (16-32), lists (48-64), docks and installers.
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def image(size: int, svg: Path = LOGO):
    """The logo as a QImage of size x size; Qt needs a QGuiApplication first."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    picture = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    QSvgRenderer(str(svg)).render(painter)
    painter.end()
    return picture


def icon(svg: Path = LOGO):
    """A QIcon holding every size, so each place gets a sharp one rather than a scaled one."""
    from PySide6.QtGui import QIcon, QPixmap
    result = QIcon()
    for size in SIZES:
        result.addPixmap(QPixmap.fromImage(image(size, svg)))
    return result
