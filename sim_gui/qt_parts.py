"""Qt's windows, dialogs and pictures. They need the libraries of a desktop (OpenGL, X11, fonts), which a server has none of; the app
without a window (--server) does without them, for nobody is there to be shown a dialog. The names are None then."""
from __future__ import annotations

try:
    from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QImage
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    MISSING = ""
except ImportError as error:
    QApplication = QCursor = QDesktopServices = QFileDialog = QGuiApplication = QImage = QMessageBox = None
    MISSING = str(error)

__all__ = ["MISSING", "QApplication", "QCursor", "QDesktopServices", "QFileDialog", "QGuiApplication", "QImage", "QMessageBox"]
