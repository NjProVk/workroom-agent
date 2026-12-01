"""The app's icon for the release files, drawn as the app draws it (sim_gui/app.py), at any size."""
from __future__ import annotations

import os
from pathlib import Path


def render(size: int):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 128, size / 128)
    painter.setBrush(QColor("#c46c4b"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(4, 4, 120, 120, 28, 28)
    painter.translate(64, 64)
    painter.setPen(QPen(QColor("#fff9ef"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for _ in range(12):
        painter.drawLine(0, -17, 0, -37)
        painter.rotate(30)
    painter.end()
    return image


def write(folder: Path) -> dict:
    """icon.png (512), icon.ico (256) and, for macOS's iconutil, icon.iconset with every size it wants."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 (painting needs one)
    folder.mkdir(parents=True, exist_ok=True)
    paths = {"png": folder / "icon.png", "ico": folder / "icon.ico", "iconset": folder / "icon.iconset"}
    render(512).save(str(paths["png"]), "PNG")
    if not render(256).save(str(paths["ico"]), "ICO"):
        paths.pop("ico")
    paths["iconset"].mkdir(exist_ok=True)
    for size in (16, 32, 128, 256, 512):
        render(size).save(str(paths["iconset"] / f"icon_{size}x{size}.png"), "PNG")
        render(size * 2).save(str(paths["iconset"] / f"icon_{size}x{size}@2x.png"), "PNG")
    return paths
