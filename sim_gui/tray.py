"""The app's icon in the system tray (Settings -> Tray).

A click shows the window; the menu has a new chat, Settings, what the agents are doing now, the
user's own items (a prompt for a new chat, a scheduled task, a link, a folder, a Settings page,
a chat) and Quit. With "keep running" on, closing the window leaves the app here: agents and
scheduled tasks go on, the window opens again from the icon, and what needs the user (a finished
turn, a question) appears as a tray notification. The window's own notifications come from here
too (notify), never from the browser: they carry the app's name, and a click opens the app.
"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QRectF, QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QMessageBox, QSystemTrayIcon

from . import i18n

MENU_FADES = 300  # ms until the tray's own menu is not on the screen any more

def logo_icon(svg: str, fallback: QIcon) -> QIcon:
    """The user's logo (Settings -> Icons) as the window, taskbar and tray icon."""
    if not svg:
        return fallback
    from PySide6.QtSvg import QSvgRenderer
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        return fallback
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class Tray(QObject):
    def __init__(self, bridge, show_window, quit_app, is_open, base_icon: QIcon):
        super().__init__()
        self.bridge, self.settings = bridge, bridge.settings
        self.show_window, self.quit_app, self.is_open = show_window, quit_app, is_open
        self.base_icon = base_icon
        self.logo = None
        self.icon = QSystemTrayIcon(self)
        self.menu = QMenu()
        self.icon.setContextMenu(self.menu)
        self.menu.aboutToShow.connect(self.build)
        self.icon.activated.connect(self.activated)
        self.icon.messageClicked.connect(self.message_clicked)
        # What a click on the last notification does: opens the chat it was about, a page of Settings.
        self.last = None
        bridge.changed.connect(self.changed)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tooltip)
        self.timer.start(3000)
        self.apply()

    def text(self, key):
        return self.settings.text(key)

    def current_icon(self) -> QIcon:
        return logo_icon(self.settings.values.get("app_logo") or "", self.base_icon)

    def apply(self):
        i18n.turn_windows(self.settings.values.get("language"))
        logo = self.settings.values.get("app_logo") or ""
        if logo != self.logo:
            self.logo = logo
            icon = self.current_icon()
            self.icon.setIcon(icon)
            from PySide6.QtWidgets import QApplication
            QApplication.instance().setWindowIcon(icon)
        visible = bool(self.settings.values.get("tray_enabled", True)) and QSystemTrayIcon.isSystemTrayAvailable()
        self.icon.setVisible(visible)
        self.tooltip()

    def message(self, title, text, command=None):
        """A short note from the tray (not about a chat); command: what the window does when it is clicked."""
        self.last = command
        self.icon.showMessage(title, text, self.current_icon())

    def notify(self, title, text, chat="") -> bool:
        """A notification from the app itself, not from the browser that draws its window: it
        carries the app's name and logo, and a click brings the app's window up on that chat.
        With the tray icon switched off, the icon shows for the notification only."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        if not self.icon.isVisible():
            self.icon.setVisible(True)
            QTimer.singleShot(20000, self.apply)  # back as Settings -> Tray has it
        self.last = {"action": "chat", "id": str(chat)} if chat else None
        self.icon.showMessage(str(title)[:200], str(text or "")[:400], self.current_icon(), 10000)
        return True

    def message_clicked(self):
        command, self.last = self.last, None
        if command:
            self.page(command)
        else:
            self.show_window()

    def keeps_running(self) -> bool:
        """Closing the window leaves the app in the tray."""
        return bool(self.settings.values.get("tray_enabled", True) and self.settings.values.get("tray_close_to_tray", True)
                    and QSystemTrayIcon.isSystemTrayAvailable())

    def tooltip(self):
        counts = self.bridge.activity_counts()
        lines = ["Workroom Agent"]
        if counts["running"] or counts["waiting"] or counts["background"]:
            lines.append(self.text("trayStatus").format(**counts))
        self.icon.setToolTip("\n".join(lines))

    def activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def build(self):
        menu = self.menu
        menu.clear()
        menu.addAction(self.text("trayShow"), self.show_window)
        menu.addAction(self.text("newSession"), lambda: self.page({"action": "new_chat"}))
        menu.addAction(self.text("screenAsk"), lambda: self.bridge.screen.begin(MENU_FADES))
        menu.addAction(self.text("settings"), lambda: self.page({"action": "settings", "tab": "general"}))
        counts = self.bridge.activity_counts()
        status = menu.addAction(self.text("trayStatus").format(**counts) if any(counts.values()) else self.text("trayIdle"))
        status.setEnabled(False)
        items = self.settings.values.get("tray_items") or []
        if items:
            menu.addSeparator()
            for item in items:
                menu.addAction(item["label"], lambda item=item: self.run_item(item))
        menu.addSeparator()
        menu.addAction(self.text("trayQuit"), self.quit)

    def page(self, command):
        """Something the window does: shown first, then told (or told once it has opened)."""
        self.show_window()
        self.bridge.page_command(command)

    def run_item(self, item):
        action, value = item["action"], item.get("value") or ""
        if action == "prompt":
            self.page({"action": "prompt", "text": value})
        elif action == "chat":
            self.page({"action": "chat", "id": value})
        elif action == "settings":
            self.page({"action": "settings", "tab": value or "general"})
        elif action == "url" and value.startswith(("http://", "https://")):
            QDesktopServices.openUrl(QUrl(value))
        elif action == "folder":
            if Path(value).is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(value))
            else:
                self.message("Workroom Agent", self.text("trayNoFolder").format(path=value))
        elif action == "task":
            row = next((row for row in self.settings.values.get("schedules") or [] if row["id"] == value), None)
            if row is None:
                self.message("Workroom Agent", self.text("trayNoTask"))
                return
            try:
                self.bridge.start_schedule(row, manual=True)
                self.message("Workroom Agent", self.text("scheduleStarted").replace("{name}", row["name"]))
            except Exception as exc:
                self.message("Workroom Agent", str(exc))

    def quit(self):
        counts = self.bridge.activity_counts()
        if counts["running"] or counts["waiting"] or counts["background"]:
            question = self.text("trayQuitBusy").format(**counts)
            if QMessageBox.question(None, "Workroom Agent", question) != QMessageBox.StandardButton.Yes:
                return
        self.quit_app()

    def changed(self, raw):
        event = json.loads(raw)
        if event.get("type") == "settings":
            self.apply()
            self.bridge.screen.apply()
        elif event.get("type") == "attention" and not self.is_open() and self.icon.isVisible():
            # No window to show it in: the tray says it (Settings -> Notifications decides which).
            values, payload = self.settings.values, event.get("payload") or {}
            if not values.get("desktop_notifications", True) or not values.get("tray_notifications", True):
                return
            kind = payload.get("kind")
            if kind == "finished" and not values.get("desktop_notify_finished", True):
                return
            if kind != "finished" and not values.get("desktop_notify_waiting", True):
                return
            title = self.text({"finished": "desktopFinished", "approval": "desktopApproval"}.get(kind, "desktopQuestion"))
            self.notify(title.replace("{title}", payload.get("title") or self.text("untitled")),
                        str(payload.get("detail") or "")[:300], payload.get("id") or "")
