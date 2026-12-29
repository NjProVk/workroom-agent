"""The small card beside what was selected on the screen: a question, then the answer as it is written. It lies over
other programs, so it is a window of Qt's and not a part of the page. It shows and tells what was pressed; what is
asked, and of whom, is decided in screen_ask.py."""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAccessible, QAccessibleAnnouncementEvent, QColor, QDesktopServices, QGuiApplication, QIcon, QImage, QPainter, QPalette,
                           QPen, QPixmap, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextOption)
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QToolTip, QVBoxLayout, QWidget

from .screen_layer import OVER_ALL
from .services.native_look import Look

SHADOW, GAP = 14, 14  # around the card; between it and what was selected
QUICK = ("What", "Fix", "Translate", "Text")
SAID = 2000  # ms the button says that the answer is copied
UNREAD = 0.5  # seconds a button that has just come takes no press: the second click of a double one was meant for what stood there before
CODE = ["Cascadia Mono", "Consolas", "SF Mono", "Menlo", "DejaVu Sans Mono", "Courier New"]
LINKS = {"http", "https", "mailto"}


def beside(spot: QRect, size: QSize, area: QRect, rightward=True) -> QPoint:
    """Where a card of this size goes: past the end of the line, before it, below, above, or where it covers least of
    what was selected; when that is the whole screen, in its corner. Whole on the screen in every case."""
    after = QPoint(spot.right() + 1 + GAP, spot.top())
    before = QPoint(spot.left() - GAP - size.width(), spot.top())
    start = spot.left() if rightward else spot.right() + 1 - size.width()
    places = [after, before] if rightward else [before, after]
    places += [QPoint(start, spot.bottom() + 1 + GAP), QPoint(start, spot.top() - GAP - size.height())]
    corner = QPoint(spot.right() - size.width() - GAP if rightward else spot.left() + GAP, spot.bottom() - size.height() - GAP)

    def covered(place):
        both = QRect(place, size).intersected(spot)
        return both.width() * both.height() if both.isValid() else 0
    best, corner = min((inside(place, size, area) for place in places), key=covered), inside(corner, size, area)
    return best if covered(best) < covered(corner) else corner


def inside(place: QPoint, size: QSize, area: QRect) -> QPoint:
    return QPoint(max(area.left(), min(place.x(), area.right() + 1 - size.width())),
                  max(area.top(), min(place.y(), area.bottom() + 1 - size.height())))


def tick(colour: QColor, size: int, scale: float) -> QIcon:
    """The page's own check mark, drawn: not every font has one."""
    pixels = QPixmap(round(size * scale), round(size * scale))
    pixels.setDevicePixelRatio(scale)
    pixels.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixels)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(colour, size / 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([QPointF(x * size / 24, y * size / 24) for x, y in ((5, 12), (9, 16), (19, 6))])
    painter.end()
    return QIcon(pixels)


class Answer(QTextBrowser):
    """What the model wrote, by Qt's own Markdown. A picture or a file it names is not opened: the address alone could
    carry something out. A link says where it leads, and the system opens it."""

    def __init__(self, look: Look):
        super().__init__()
        self.setOpenLinks(False)
        self.setFrameShape(QTextBrowser.Shape.NoFrame)
        self.document().setDocumentMargin(0)
        palette = self.palette()
        for role, name in ((QPalette.ColorRole.Text, "ink"), (QPalette.ColorRole.Link, "accent"), (QPalette.ColorRole.Base, "card")):
            palette.setColor(role, look.colors[name])
        self.setPalette(palette)
        self.link = QTextCharFormat()
        self.link.setForeground(look.colors["accent"])
        self.link.setFontUnderline(True)
        self.code = QTextCharFormat()
        self.code.setFontFamilies(CODE)
        self.code.setProperty(QTextFormat.Property.FontPixelSize, look.size)
        self.anchorClicked.connect(self.open)
        self.highlighted.connect(lambda link: QToolTip.showText(self.cursor().pos(), link.toString(), self))

    def loadResource(self, kind, name):
        return None

    @staticmethod
    def open(link: QUrl):
        if link.scheme() in LINKS:
            QDesktopServices.openUrl(link)

    def write(self, text: str):
        read = self.verticalScrollBar().value()  # where the reader is they stay
        self.document().setMarkdown(text, QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML)
        way = QTextOption()
        way.setTextDirection(Qt.LayoutDirection.LayoutDirectionAuto)  # an answer in Arabic is read as Arabic in any interface
        way.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDefaultTextOption(way)
        self.dress()
        self.verticalScrollBar().setValue(read)

    def dress(self):
        """Links in the theme's colour and code in letters of one width: Qt's Markdown takes neither from anywhere."""
        block, marks = self.document().begin(), []
        while block.isValid():
            pieces = block.begin()
            while not pieces.atEnd():
                piece = pieces.fragment()
                style = self.link if piece.charFormat().isAnchor() else self.code if piece.charFormat().fontFixedPitch() else None
                if style is not None:
                    marks.append((piece.position(), piece.length(), style))
                pieces += 1
            block = block.next()
        cursor = QTextCursor(self.document())
        for start, length, style in marks:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(style)


class Card(QWidget):
    asked = Signal(str, str)  # the question; which of the ready ones it is, or ""
    agreed = Signal(bool)  # the picture may go to the server named, or not
    placed = Signal(bool)  # whether the question goes to the chat that is open in the window
    server_told = Signal(str)  # what to do about a model server that does not answer
    stopped, continued, choosing, closed, elsewhere = Signal(), Signal(), Signal(), Signal(), Signal()

    def __init__(self, picture: QImage, spot: QRect | None, look: Look, words, title="", language="", place=None):
        """place: (the title of the chat that is open in the window, whether the question goes there), or None."""
        super().__init__(None, OVER_ALL | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.look, self.words, self.title, self.language, self.place = look, words, title, language, place
        self.picture, self.moved, self.held = picture, False, None
        screen = QGuiApplication.screenAt(spot.center()) if spot is not None else None
        self.area = (screen or QGuiApplication.primaryScreen()).availableGeometry()
        self.spot = spot
        self.setLayoutDirection(look.direction)
        self.setWindowTitle(words("screenAsk"))
        self.setAccessibleName(words("screenAsk"))
        self.setStyleSheet(self.sheet())
        self.setFixedWidth(min(round(27 * look.size) + 40, self.area.width() - 20) + 2 * SHADOW)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(SHADOW + 18, SHADOW + 12, SHADOW + 18, SHADOW + 16)
        self.box.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(self.label(title or words("screenAsk"), "small", lines=1), 1)
        cross = self.button("×", self.close, "cross")
        cross.setAccessibleName(words("close"))
        cross.setToolTip(words("close"))
        cross.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        head.addWidget(cross)
        self.box.addLayout(head)
        self.body = None
        self.ask()

    def sheet(self) -> str:
        look, css = self.look, self.look.css
        family = "font-family: " + ", ".join(f'"{name}"' for name in look.families) + ";" if look.families else ""
        edge = 2 if look.strong else 1
        return f"""
            QWidget {{ font-size: {look.size}px; color: {css('ink')}; {family} }}
            QLabel[kind="small"] {{ font-size: {look.small()}px; color: {css('muted')}; }}
            QLabel[kind="strong"] {{ font-weight: 600; }}
            QLabel[kind="picture"] {{ border: 1px solid {css('line')}; border-radius: 6px; background: {css('code')}; padding: 3px; }}
            QLineEdit {{ background: {css('bg')}; border: {edge}px solid {css('field-line')}; border-radius: 8px; padding: 7px 10px;
                         selection-background-color: {css('accent')}; selection-color: {css('on-accent')}; }}
            QPushButton {{ background: {css('card')}; border: {edge}px solid {css('field-line')}; border-radius: 8px; padding: 6px 13px; min-height: 18px; }}
            QPushButton:hover {{ background: {css('hover')}; }}
            QPushButton[copied="true"] {{ color: {css('accent')}; padding-left: 5px; padding-right: 5px; }}
            QPushButton[kind="main"] {{ background: {css('accent')}; color: {css('on-accent')}; border-color: {css('accent')}; font-weight: 600; }}
            QPushButton[kind="main"]:hover {{ background: {css('accent-hover')}; }}
            QPushButton[kind="main"]:disabled {{ background: {css('hover')}; color: {css('muted')}; border-color: {css('line')}; }}
            QPushButton[kind="where"] {{ padding: 3px 11px; border-color: {css('line')}; color: {css('muted')}; font-size: {look.small()}px; }}
            QPushButton[kind="where"]:checked {{ border-color: {css('accent')}; color: {css('ink')}; background: {css('hover')}; }}
            QPushButton[kind="cross"] {{ background: transparent; border: 2px solid transparent; padding: 0; min-width: 24px; min-height: 24px;
                                         font-size: {round(look.size * 1.3)}px; color: {css('muted')}; }}
            QPushButton[kind="cross"]:hover {{ background: {css('hover')}; color: {css('ink')}; }}
            QLineEdit:focus, QPushButton:focus, QPushButton[kind="cross"]:focus {{ border: 2px solid {css('accent')}; }}
            QPushButton[kind="main"]:focus {{ border: 2px solid {css('ink')}; }}
            QTextBrowser {{ background: transparent; border: 0; }}
            QScrollBar:vertical {{ background: transparent; width: 10px; }}
            QScrollBar::handle:vertical {{ background: {css('field-line')}; border-radius: 4px; min-height: 24px; margin: 1px; }}
            QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
            QToolTip {{ background: {css('card')}; color: {css('ink')}; border: 1px solid {css('line')}; font-size: {look.small()}px; }}"""

    # Its parts ----------------------------------------------------------------------------------------------------
    def label(self, text, kind="", lines=0) -> QLabel:
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setProperty("kind", kind)
        if lines:
            label.setMinimumWidth(1)  # a long title is cut, the card does not grow with it
            label.setToolTip(text)
        label.setWordWrap(not lines)
        # Said outright: Qt would lay a line by the language of its own words.
        label.setAlignment((Qt.AlignmentFlag.AlignRight if self.look.direction == Qt.LayoutDirection.RightToLeft else Qt.AlignmentFlag.AlignLeft)
                           | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter)
        label.setText(text)
        return label

    def button(self, text, pressed, kind="") -> QPushButton:
        button = QPushButton(text.replace("&", "&&"))
        button.setProperty("kind", kind)
        button.setAutoDefault(True)
        button.clicked.connect(lambda: pressed())
        return button

    def stage(self, *parts, focus=None):
        """What the card shows now, in place of what it showed."""
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        for part in parts:
            column.addLayout(part) if isinstance(part, (QHBoxLayout, QGridLayout)) else column.addWidget(part)
        if self.body is not None:
            self.box.removeWidget(self.body)
            self.body.hide()
            self.body.deleteLater()
        self.body = body
        self.box.addWidget(body)
        body.show()  # by itself it would be shown a moment later, and measured as nothing until then
        self.settle()
        if focus is not None:
            focus.setFocus()

    def buttons(self, *buttons) -> QGridLayout:
        """In a row while they fit in one, else one under another: a translation or large letters may be long."""
        grid = QGridLayout()
        grid.setSpacing(8)
        room = self.width() - 2 * SHADOW - 36
        for button in buttons:
            button.setParent(self)
            button.ensurePolished()
        fits = sum(button.sizeHint().width() + 8 for button in buttons) <= room + 8
        if fits and sum(max(button.sizeHint().width(), button.minimumWidth()) + 8 for button in buttons) > room + 8:
            for button in buttons:
                button.setMinimumWidth(0)  # the room for its other words (copying) is not worth a broken row
        for place, button in enumerate(buttons):
            grid.addWidget(button, *((0, place) if fits else (place, 0)))
        if fits:
            grid.setColumnStretch(len(buttons), 1)
        return grid

    def thumbnail(self) -> QLabel:
        """What is asked about, as the model will see it, only smaller."""
        scale = self.devicePixelRatioF()
        room = QSize(self.width() - 2 * SHADOW - 44, 6 * self.look.size) * scale
        size = self.picture.size()
        small = self.picture.scaled(room, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation) \
            if size.width() > room.width() or size.height() > room.height() else self.picture
        pixels = QPixmap.fromImage(small)
        pixels.setDevicePixelRatio(scale)
        label = self.label("", "picture")
        label.setPixmap(pixels)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setAccessibleName(self.words("screenPicture"))
        return label

    # What it shows ------------------------------------------------------------------------------------------------
    def ask(self, text=""):
        field = QLineEdit(text)
        field.setPlaceholderText(self.words("screenPlaceholder"))
        field.setAccessibleName(self.words("screenPlaceholder"))
        field.setMaxLength(8000)
        send = self.button(self.words("screenSend"), lambda: self.send(field.text()), "main")
        send.setEnabled(bool(text.strip()))
        field.textChanged.connect(lambda now: send.setEnabled(bool(now.strip())))
        field.returnPressed.connect(lambda: self.send(field.text()))
        row = QHBoxLayout()
        row.addWidget(field, 1)
        row.addWidget(send)
        quick = QGridLayout()
        quick.setSpacing(8)
        for place, name in enumerate(QUICK):
            button = self.button(self.words("screen" + name), lambda name=name: self.asked.emit(
                self.words(f"screen{name}Ask", name=self.language), name))
            quick.addWidget(button, place // 2, place % 2)
        self.stage(self.thumbnail(), row, *([self.where()] if self.place else []), quick, focus=field)

    def where(self) -> QGridLayout:
        """A new chat, or the one that is open in the window: seen before the question goes, and changed by one press."""
        title, here = self.place
        group = QButtonGroup(self)
        new, there = (self.button(text, lambda value=value: self.choose(value), "where") for text, value in ((self.words("screenToNew"), False), (self.words("screenToChat", name=title), True)))
        for button, value in ((new, False), (there, True)):
            button.setCheckable(True)
            button.setParent(self)
            button.ensurePolished()
            group.addButton(button)
            button.setChecked(value == here)
        there.setToolTip(title)
        there.setAccessibleName(there.text())
        room = self.width() - 2 * SHADOW - 36 - new.sizeHint().width() - 8 - 30
        # A button's words are laid from left to right: the mark at the end keeps its closing quote on its own side.
        end = "\u200f" if self.look.direction == Qt.LayoutDirection.RightToLeft else ""
        there.setText(there.fontMetrics().elidedText(there.text(), Qt.TextElideMode.ElideRight, max(room, 60)) + end)
        return self.buttons(new, there)

    def choose(self, here):
        self.place = (self.place[0], here)
        self.placed.emit(here)

    def send(self, text):
        if text.strip():
            self.asked.emit(text.strip(), "")

    def confirm(self, name):
        """The picture is about to leave the user's own machines, to this server for the first time."""
        keep = self.button(self.words("screenKeep"), lambda: self.agreed.emit(False))
        send = self.button(self.words("screenSendIt"), lambda: self.agreed.emit(True), "main")
        self.stage(self.thumbnail(), self.label(self.words("screenLeaves", name=name), "strong"),
                   self.label(self.words("screenLeavesHelp"), "small"), self.buttons(send, keep), focus=keep)
        self.say(self.words("screenLeaves", name=name))

    def blind(self, model, here=False):
        """Nobody here can look at the picture: it waits until the user has chosen who will. here: it was for the chat that
        is open, whose model does not see; a new chat may have one that does."""
        said = self.words("screenBlind", model=model) if model else self.words("screenNoModel")
        choose = self.button(self.words("screenChoose"), self.choosing.emit, "main")
        if here:
            choose = self.button(self.words("screenToNew"), self.elsewhere.emit, "main")
        self.stage(self.thumbnail(), self.label(said, "strong"), *([] if here else [self.label(self.words("screenBlindHelp"), "small")]), self.buttons(choose), focus=choose)
        self.say(said)

    def work(self, question):
        self.status = self.label(self.words("screenLooking"), "small")
        self.answer = Answer(self.look)
        self.answer.setAccessibleName(self.words("screenQuestion", text=question))
        self.answer.hide()
        self.question = self.label(self.words("screenQuestion", text=question if len(question) < 160 else question[:160] + "…"), "small")
        stop = self.button(self.words("screenStop"), self.stopped.emit)
        self.stage(self.question, self.answer, self.status, self.buttons(stop), focus=stop)

    def server(self, said):
        """The model's server does not answer, and the question waits for it: what is the matter, and what can be done (server_said.py)."""
        came = time.monotonic()

        def told(act):
            if time.monotonic() - came >= UNREAD:
                self.server_told.emit(act)
        does = [self.button(words, lambda act=act: told(act), "main" if act == "start" else "") for act, words in said["choices"]]
        does.append(self.button(self.words("screenContinue"), self.continued.emit))
        self.stage(self.thumbnail(), self.label(said["title"], "strong"), *(self.label(note, "small") for note in said["notes"] if note), self.buttons(*does),
                   focus=does[0] if said["choices"][0][0] == "start" else does[-1])
        self.say(said["title"])

    def write(self, text, doing=""):
        """The answer as far as it is written, and under it what is being done meanwhile."""
        if text:
            self.answer.write(text)
            self.answer.show()
        if text or doing != self.status.text():
            self.status.setText(doing)
            self.status.setVisible(bool(doing))
            self.settle()

    def finish(self, text, note="", chat=True):
        """The turn is over; note: what is to be said of it besides the answer; chat: there is one to go on in."""
        parts = [self.question]
        for part in (self.question, self.answer):
            part.setParent(None)  # they go over to the new stage as they are
        if text:
            self.answer.write(text)
            self.answer.show()
            parts.append(self.answer)
        if note:
            parts.append(self.label(note, "small" if text else ""))
        buttons = [self.button(self.words("screenContinue"), self.continued.emit, "main")] if chat else []
        if text:
            buttons.append(self.copying(text))
        buttons.append(self.button(self.words("close"), self.close))
        self.stage(*parts, self.buttons(*buttons), focus=self.answer if text else buttons[0])
        self.say(" ".join(part for part in (text[:1500], note) if part))

    def copying(self, text) -> QPushButton:
        """Copies the answer and says that it has: its words change for a while. The button stays as wide as it was, and nothing beside it moves:
        a check mark with the word, the word alone, or the mark alone, whichever has room."""
        done, mark = self.words("copied"), tick(self.look.colors["accent"], self.look.size, self.devicePixelRatioF())

        def show(copied, words, icon):
            button.setText(words.replace("&", "&&"))
            button.setIcon(icon)
            button.setProperty("copied", copied)
            button.style().unpolish(button)
            button.style().polish(button)
            return button.sizeHint().width()

        def copy():
            nonlocal least
            QGuiApplication.clipboard().setText(text)
            if not back.isActive():
                least = button.minimumWidth()
            wide = button.width()
            button.setFixedWidth(wide)
            for words, icon in ((done, mark), (done, QIcon()), ("", mark)):
                if show(True, words, icon) <= wide:
                    break
            button.setAccessibleName(done)
            self.say(done)
            back.start(SAID)

        def usual():
            show(False, self.words("screenCopy"), QIcon())
            button.setAccessibleName("")
            button.setMinimumWidth(least)
            button.setMaximumWidth(16777215)  # Qt's own "as wide as it likes"
        button = self.button("", copy)
        button.setIconSize(QSize(self.look.size, self.look.size))
        back = QTimer(button)
        back.setSingleShot(True)
        back.timeout.connect(usual)
        button.setParent(self)  # measured as it will look
        least = show(True, done, mark)
        usual()
        return button

    def say(self, text):
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self, text))

    # Its place ----------------------------------------------------------------------------------------------------
    def settle(self):
        """As high as what it shows, and whole on its screen."""
        self.box.activate()
        width = self.width()
        answer = next(iter(self.body.findChildren(Answer)), None)
        if answer is not None and not answer.isHidden():
            answer.document().setTextWidth(width - 2 * SHADOW - 36 - 12)
            most = round(self.area.height() * 0.55)
            answer.setFixedHeight(min(most, round(answer.document().size().height()) + 4))
        self.body.layout().activate()
        self.box.activate()
        high = self.box.totalHeightForWidth(width) if self.box.hasHeightForWidth() else self.box.totalSizeHint().height()
        self.setFixedHeight(min(high, self.area.height() + 2 * SHADOW))
        # The shadow may go past the edge, the card itself not.
        room, size = self.area.adjusted(-SHADOW, -SHADOW, SHADOW, SHADOW), self.size()
        if self.held is None and not self.moved:
            size = QSize(self.width() - 2 * SHADOW, self.height() - 2 * SHADOW)
            spot = self.spot or QRect(self.area.center(), QSize(1, 1))
            corner = beside(spot, size, self.area, self.look.direction == Qt.LayoutDirection.LeftToRight) if self.spot is not None \
                else QPoint(spot.x() - size.width() // 2, spot.y() - size.height() // 2)
            self.move(corner - QPoint(SHADOW, SHADOW))
            self.moved = True  # where it was put it stays while the answer grows, or it would jump about
        else:
            self.move(inside(self.pos(), size, room))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.windowHandle()
            if QGuiApplication.platformName() == "wayland" and handle is not None:
                handle.startSystemMove()  # only the desktop itself moves windows there
                return
            self.held = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.held is not None:
            pointer = event.globalPosition().toPoint()
            if (screen := QGuiApplication.screenAt(pointer)) is not None:
                self.area = screen.availableGeometry()
            self.move(inside(pointer - self.held, self.size(), self.area.adjusted(-SHADOW, -SHADOW, SHADOW, SHADOW)))

    def mouseReleaseEvent(self, _event):
        self.held = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        event.accept()
        self.closed.emit()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        card = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        for step in range(SHADOW, 0, -2):
            painter.setBrush(QColor(0, 0, 0, 9))
            painter.drawRoundedRect(card.adjusted(-step, -step + 3, step, step), 12 + step, 12 + step)
        painter.setBrush(self.look.colors["card"])
        painter.setPen(self.look.colors["field-line" if self.look.strong else "line"])
        painter.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
