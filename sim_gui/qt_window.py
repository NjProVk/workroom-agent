"""The built-in Qt window, used only when no Chrome, Chromium or Edge is installed.

Kept apart from app.py because Qt WebEngine needs system libraries (NSS on Linux) that the
usual browser-hosted window does not, so a machine without them still starts the app.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

from PySide6.QtCore import Qt, QUrl, QTimer, QSettings
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings, QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView

from . import i18n
from .app import FRONTEND, app_icon
from .bridge import Bridge


class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main_frame):
        if url.scheme() in {"http", "https"}:
            if kind == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                QDesktopServices.openUrl(url)
            return False
        if main_frame:
            return url.isLocalFile() and Path(url.toLocalFile()).resolve() == (FRONTEND / "index.html").resolve()
        return url.scheme() in {"file", "qrc", "about"}

    def javaScriptConsoleMessage(self, level, message, line, source):
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            print(f"UI: {Path(source).name}:{line}: {message}", file=sys.stderr)


class Window(QMainWindow):
    def __init__(self, settings, smoke_path=None, persist_geometry=True):
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Workroom Agent")
        self.setWindowIcon(app_icon())
        self.resize(1440, 940)
        self.setMinimumSize(1000, 660)
        self.persist_geometry = persist_geometry and not smoke_path
        self.qsettings = QSettings("AgentSim", "Desktop")
        if self.persist_geometry and self.qsettings.value("geometry"):
            self.restoreGeometry(self.qsettings.value("geometry"))
        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.profile = QWebEngineProfile(self)  # off the record; all app state is in SQLite
        self.page = LocalPage(self.profile, self.view)
        from .services.themes import base_of
        dark = base_of(settings.values, self.palette().window().color().lightness() < 128) == "dark"
        self.page.setBackgroundColor(QColor("#0f1521" if dark else "#f7f9fb"))
        # Apply the saved palette before the first page paint, including dark startup.
        initial = QWebEngineScript()
        initial.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        initial.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        initial.setRunsOnSubFrames(False)
        initial.setSourceCode("""(() => {
            const apply = () => {
                if (!document.documentElement) return false;
                document.documentElement.dataset.theme = """ + json.dumps("dark" if dark else "light") + """;
                return true;
            };
            if (!apply()) { const observer=new MutationObserver(()=>{if(apply())observer.disconnect();}); observer.observe(document,{childList:true}); }
        })();""")
        self.page.scripts().insert(initial)
        self.view.setPage(self.page)
        self.answer_the_page()
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        self.channel = QWebChannel(self.page)
        self.bridge = Bridge(settings, self)
        if not smoke_path:
            self.bridge.ready.activate()
        # The tray icon (Settings -> Tray): show this window, new chat, Settings, the user's items, quit.
        from .tray import Tray
        self.quitting = False
        self.tray = Tray(self.bridge, self.bring_back, self.quit_from_tray, lambda: self.isVisible(), app_icon())
        if not smoke_path:
            self.bridge.screen.attach(self.tray)
            from .console_door import Door, Stays
            Stays(Door(self.bridge, settings.directory), lambda: self.isVisible() or self.isMinimized() or self.tray.keeps_running(), self.quit_from_tray)
        self.channel.registerObject("desktop", self.bridge)
        self.page.setWebChannel(self.channel)
        self.setCentralWidget(self.view)
        self.view.load(QUrl.fromLocalFile(str(FRONTEND / "index.html")))
        if smoke_path:
            self.view.loadFinished.connect(lambda ok: self.smoke_once_ready(smoke_path, ok, time.monotonic() + 60))

    def answer_the_page(self):
        """The page's Windows notifications (Settings -> Notifications) appear through the tray, and its
        voice input has the microphone; every other permission a page could ask for stays denied."""
        from PySide6.QtWidgets import QSystemTrayIcon
        self.tray = None

        def asked(permission):
            from PySide6.QtWebEngineCore import QWebEnginePermission
            kinds = QWebEnginePermission.PermissionType
            if permission.permissionType() in (kinds.Notifications, kinds.MediaAudioCapture):
                permission.grant()
            else:
                permission.deny()

        def present(notification):
            if self.tray is None:
                self.tray = QSystemTrayIcon(app_icon(), self)
                self.tray.messageClicked.connect(lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
            self.tray.show()
            self.tray.showMessage(notification.title(), notification.message(), app_icon(), 8000)
            notification.show()

        try:
            self.page.permissionRequested.connect(asked)
            self.profile.setNotificationPresenter(present)
        except (AttributeError, TypeError):
            pass  # an older Qt: the page simply shows none

    def smoke_once_ready(self, directory, ok, until):
        """The picture is taken when the page says that it is there, however slow the machine is, or after a minute."""
        def heard(ready):
            late = time.monotonic() > until
            QTimer.singleShot(900 if ready or late else 250, lambda: self.smoke(directory, ok) if ready or late else self.smoke_once_ready(directory, ok, until))
        self.page.runJavaScript("!!window.agentSimReady", heard)

    def smoke(self, directory, ok):
        directory.mkdir(parents=True, exist_ok=True)
        self.view.grab().save(str(directory / "desktop.png"))
        self.page.runJavaScript("JSON.stringify({ready:!!window.agentSimReady,title:document.title,errors:window.uiErrors||[],text:document.body.innerText.slice(0,1800)})",
                                lambda value: self.finish_smoke(directory, value, ok))

    def finish_smoke(self, directory, value, ok):
        (directory / "smoke.json").write_text(json.dumps({"loaded": ok, "ui": json.loads(value or "{}")}, ensure_ascii=False, indent=2), encoding="utf-8")
        self.close()
        QApplication.instance().quit()

    def bring_back(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_from_tray(self):
        self.quitting = True  # the tray asked already
        self.close()

    def closeEvent(self, event):
        if not self.quitting and (self.tray.keeps_running() or len(self.bridge.viewers) > 1):
            # The app stays in the tray, or for the consoles that look at its chats: agents and scheduled tasks go on.
            event.ignore()
            self.hide()
            return
        counts = self.bridge.activity_counts()
        active = 0 if self.quitting else counts["running"] + counts["waiting"]
        # Commands the agent left running in the background end with the app as well.
        background = 0 if self.quitting else counts["background"]
        if active or background:
            question = self.settings.text("closeActive").format(count=active) if active else ""
            if background:
                question = (question + "\n\n" if question else "") + self.settings.text("closeBackground").format(count=background)
            i18n.turn_windows(self.settings.values.get("language"))  # it may have changed since the start
            result = QMessageBox.question(self, "Workroom Agent", question,
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if result != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        if self.persist_geometry:
            self.qsettings.setValue("geometry", self.saveGeometry())
        self.bridge.close()
        event.accept()
