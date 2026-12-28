"""Qt's windows, dialogs and pictures. They need the libraries of a desktop (OpenGL, X11, fonts), which a server has none of; the app
without a window (--server) does without them, for nobody is there to be shown a dialog. The names are None then."""
from __future__ import annotations

from pathlib import Path

from .services.wrong import Wrong

try:
    from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QImage
    from PySide6.QtWidgets import QApplication, QFileDialog as SystemDialog, QMessageBox
    MISSING = ""
except ImportError as error:
    QApplication = QCursor = QDesktopServices = SystemDialog = QGuiApplication = QImage = QMessageBox = None
    MISSING = str(error)


class QFileDialog:
    """The system's own dialogs, for whoever sits before this computer's screen. Who asks from elsewhere, a terminal at the other end of
    an SSH line, names the path with the request (Bridge.serving), or is told that one is wanted: no window opens for them."""
    given = None  # the paths that came with the request; None: a dialog may open
    over = False  # whether a file that is there may be written over: the dialogs of the system ask about it themselves

    @classmethod
    def path(cls, title, kind, start="") -> str:
        """start: where the dialog would begin, for whoever is asked in its place."""
        if not cls.given:
            key = "pathWanted" if title else "pathWantedFolder" if kind == "folder" else "pathWantedFile"
            raise Wrong(f"Name the path: {title or kind}", key, what=str(title), kind=kind, start=str(Path.home() / start))
        return cls.typed(cls.given[0], kind, start)

    @classmethod
    def typed(cls, path, kind, start="") -> str:
        """The path as somebody types it: "~" is the home folder, and one that does not say where it begins begins there. A file to be written gets
        the ending it was offered with, and in a folder that is named instead of a file its name as well."""
        full = Path.home() / Path(path).expanduser()
        if kind == "save":
            full = full / Path(start).name if full.is_dir() else full if full.suffix else full.with_name(full.name + Path(start).suffix)
            if full.exists() and not cls.over:
                raise Wrong(f"There is such a file already: {full}", "consoleFileThere", name=full.name)
        folder = {"folder": full, "save": full.parent}.get(kind)
        if folder is None and not full.is_file():
            raise Wrong(f"There is no such file: {full}", "pathNoFile", path=str(full))
        if folder is not None and not folder.is_dir():
            raise Wrong(f"There is no such folder: {folder}", "trayNoFolder", path=str(folder))
        return str(full)

    @classmethod
    def getOpenFileName(cls, parent=None, title="", *more, **named):
        return SystemDialog.getOpenFileName(parent, title, *more, **named) if cls.given is None else (cls.path(title, "file", *more[:1]), "")

    @classmethod
    def getOpenFileNames(cls, parent=None, title="", *more, **named):
        return SystemDialog.getOpenFileNames(parent, title, *more, **named) if cls.given is None else (cls.path(title, "files", *more[:1]) and [cls.typed(path, "files") for path in cls.given], "")

    @classmethod
    def getSaveFileName(cls, parent=None, title="", *more, **named):
        return SystemDialog.getSaveFileName(parent, title, *more, **named) if cls.given is None else (cls.path(title, "save", *more[:1]), "")

    @classmethod
    def getExistingDirectory(cls, parent=None, title="", *more, **named):
        return SystemDialog.getExistingDirectory(parent, title, *more, **named) if cls.given is None else cls.path(title, "folder", *more[:1])


__all__ = ["MISSING", "QApplication", "QCursor", "QDesktopServices", "QFileDialog", "QGuiApplication", "QImage", "QMessageBox"]
