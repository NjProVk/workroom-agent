"""The layer on which a piece of the screen is selected: every screen as it was a moment ago, a little darker, and on
it what the pointer would take. A click takes the window under the pointer, a drag a rectangle, Enter the whole screen;
the wheel and the arrows go from a window to its parts and back, Tab from window to window without a mouse."""
from __future__ import annotations

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent, QColor, QCursor, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from .services.native_look import Look
from .services.screen_pick import Cut, Shot

SMALLEST = 8  # a rectangle narrower than this is a click with an unsteady hand
OVER_ALL = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint


def forward(window: QWidget):
    """In front of the other programs, and the keyboard with it: what is typed goes here now."""
    window.raise_()
    window.activateWindow()
    if QGuiApplication.platformName() == "windows":
        from .win_identity import to_front
        to_front(int(window.winId()))


class Sheet(QWidget):
    """One screen."""

    def __init__(self, layer: "Layer", shot: Shot):
        super().__init__(None, OVER_ALL | Qt.WindowType.NoDropShadowWindowHint)
        self.layer, self.shot = layer, shot
        self.picture = QPixmap.fromImage(shot.image)
        self.setGeometry(shot.area)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setLayoutDirection(layer.look.direction)
        self.setAccessibleName(layer.words("screenPick"))
        self.setAccessibleDescription(layer.words("screenPickHint"))
        self.at = None  # what would be taken now
        self.rows, self.depth = [], 0  # the window under the pointer and its parts; which of them
        self.tabbed = -1  # the window Tab is on
        self.pressed = self.dragged = None
        self.hint = QLabel(layer.words("screenPickHint"), self)
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        look = layer.look
        self.hint.setStyleSheet(f"QLabel {{ background: {look.css('card')}; color: {look.css('ink')}; border: 1px solid {look.css('line')};"
                                f" border-radius: 12px; padding: 10px 18px; font-size: {look.size}px; }}")
        self.hint.ensurePolished()
        width = min(round(self.width() * 0.9), self.hint.fontMetrics().horizontalAdvance(self.hint.text()) + 44)
        self.hint.setFixedSize(width, self.hint.heightForWidth(width))
        self.place_hint(QPointF(0, 0))

    def place_hint(self, pointer: QPointF):
        """At the bottom, and at the top while the pointer is at the bottom: it covers nothing one wants to take."""
        low = pointer.y() < self.height() - self.hint.height() - 120
        self.hint.move((self.width() - self.hint.width()) // 2, self.height() - self.hint.height() - 60 if low else 60)

    # What would be taken ------------------------------------------------------------------------------------------
    def aim(self, area: QRectF | None):
        if area != self.at:
            before, self.at = self.at, area
            for part in (before, area):
                if part is not None:
                    self.update(part.toAlignedRect().adjusted(-12, -12, 12, 12))

    def point(self, where: QPointF):
        rows = self.shot.under(where)
        if [row.area for row in rows[:1]] != [row.area for row in self.rows[:1]]:
            self.depth = 0
        self.rows, self.tabbed = rows, -1
        self.aim(rows[min(self.depth, len(rows) - 1)].area if rows else None)

    def go_deeper(self, step: int):
        if self.rows:
            self.depth = max(0, min(len(self.rows) - 1, self.depth + step))
            self.aim(self.rows[self.depth].area)

    def next_window(self, step: int):
        windows = self.shot.windows
        if not windows:
            return
        self.tabbed = (self.tabbed + step) % len(windows) if self.tabbed >= 0 else 0 if step > 0 else len(windows) - 1
        window = windows[self.tabbed]
        self.rows, self.depth = [window], 0
        self.aim(window.area)
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self, window.title or self.layer.words("screenNoTitle")))

    def take(self, area: QRectF, title=""):
        self.layer.take(Cut(self.shot.cut(area), area.toAlignedRect().translated(self.shot.area.topLeft()), title))

    # The mouse ----------------------------------------------------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.layer.cancel()
        elif event.button() == Qt.MouseButton.LeftButton:
            self.pressed = event.position()

    def mouseMoveEvent(self, event):
        where = event.position()
        self.place_hint(where)
        if self.pressed is None:
            self.layer.pointed(self)
            self.point(where)
            return
        if self.dragged is None and (where - self.pressed).manhattanLength() < QApplication.startDragDistance():
            return
        self.dragged = QRectF(self.pressed, where).normalized().intersected(self.shot.whole)
        self.aim(self.dragged)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.pressed is None:
            return
        dragged, self.pressed, self.dragged = self.dragged, None, None
        if dragged is not None and dragged.width() >= SMALLEST and dragged.height() >= SMALLEST:
            self.take(dragged)
            return
        self.point(event.position())
        if self.at is not None:
            self.take(self.at, self.rows[0].title)

    def wheelEvent(self, event):
        if event.angleDelta().y():
            self.go_deeper(1 if event.angleDelta().y() < 0 else -1)

    # The keyboard -------------------------------------------------------------------------------------------------
    def event(self, event):
        if event.type() == event.Type.KeyPress and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):  # Qt would move the focus with it
            self.next_window(-1 if event.key() == Qt.Key.Key_Backtab else 1)
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.layer.cancel()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.tabbed >= 0:
                self.take(self.at, self.rows[0].title)
            else:
                self.take(self.shot.whole)
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.go_deeper(1 if key == Qt.Key.Key_Down else -1)

    def closeEvent(self, event):
        event.accept()
        self.layer.cancel()  # Alt+F4

    # The picture --------------------------------------------------------------------------------------------------
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRegion(event.region())
        painter.drawPixmap(self.rect(), self.picture)
        shade = QColor(0, 0, 0, 120)
        if self.at is None:
            painter.fillRect(self.rect(), shade)
            return
        taken = self.at.toAlignedRect().intersected(self.rect())
        for part in event.region().subtracted(taken):
            painter.fillRect(part, shade)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = QRectF(taken).adjusted(-3, -3, 3, 3).intersected(self.shot.whole.adjusted(2, 2, -2, -2))
        # Two lines, a dark one under the dashes: seen on a white window and on a black one.
        painter.setPen(QPen(QColor(0, 0, 0, 170), 4))
        painter.drawRoundedRect(edge, 6, 6)
        pen = QPen(self.layer.look.glow, 2.5)
        pen.setDashPattern([4, 2])
        painter.setPen(pen)
        painter.drawRoundedRect(edge, 6, 6)


class Layer(QObject):
    """The sheets of all the screens; one selection ends them all."""
    picked = Signal(object)
    cancelled = Signal()

    def __init__(self, shots: list[Shot], look: Look, words):
        super().__init__()
        self.look, self.words, self.over = look, words, False
        self.sheets = [Sheet(self, shot) for shot in shots]

    def show(self):
        for sheet in self.sheets:
            sheet.show()
        here = next((sheet for sheet in self.sheets if sheet.shot.area.contains(QCursor.pos())), self.sheets[0])
        forward(here)
        here.setFocus()

    def pointed(self, on: Sheet):
        """The keyboard goes with the pointer: Enter takes the screen one looks at."""
        for sheet in self.sheets:
            if sheet is not on:
                sheet.aim(None)
        if not on.isActiveWindow():
            on.activateWindow()

    def end(self) -> bool:
        if self.over:
            return False
        self.over = True
        for sheet in self.sheets:
            sheet.hide()
            sheet.deleteLater()
        return True

    def take(self, cut: Cut):
        if self.end():
            self.picked.emit(cut)

    def cancel(self):
        if self.end():
            self.cancelled.emit()
