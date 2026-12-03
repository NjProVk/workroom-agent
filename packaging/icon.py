"""The app's icon for the release files: the same SVG the app's window and tray show
(sim_gui/frontend/brand/logo.svg), drawn at each size the systems want."""
from __future__ import annotations

import os
from pathlib import Path
import sys

LOGO = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend" / "brand" / "logo.svg"


def render(size: int):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(LOGO)).render(painter)
    painter.end()
    return image


def write(folder: Path) -> dict:
    """icon.png (512), icon.ico (16 to 256) and, for macOS's iconutil, icon.iconset with every size it wants."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 (painting needs one)
    folder.mkdir(parents=True, exist_ok=True)
    paths = {"png": folder / "icon.png", "ico": folder / "icon.ico", "iconset": folder / "icon.iconset"}
    render(512).save(str(paths["png"]), "PNG")
    sys.path.insert(0, str(LOGO.parents[3]))
    try:
        from sim_gui import brand
        brand.write_ico(paths["ico"])  # every size from 16 to 256, so nothing is scaled up
    finally:
        sys.path.remove(str(LOGO.parents[3]))
    paths["iconset"].mkdir(exist_ok=True)
    for size in (16, 32, 128, 256, 512):
        render(size).save(str(paths["iconset"] / f"icon_{size}x{size}.png"), "PNG")
        render(size * 2).save(str(paths["iconset"] / f"icon_{size}x{size}@2x.png"), "PNG")
    return paths
