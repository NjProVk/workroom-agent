"""The windows Qt draws for "select on the screen and ask", on two screens that are not there: 1920 x 1080 at 125 % and
to its right, a little higher, 2560 x 1440 at 150 %. Run by tests/test_screen_card.py in a process of its own, so that
nothing here ever reaches the screen of whoever runs the tests."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QImage, QTextCursor, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from sim_gui import i18n
from sim_gui.screen_card import Answer, Card, beside
from sim_gui.screen_layer import Layer
from sim_gui.server_said import said
from sim_gui.services.native_look import colour, look
from sim_gui.services.screen_pick import Found, Shot

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


@pytest.fixture(autouse=True)
def nobody_sees():
    assert QGuiApplication.platformName() == "offscreen" and len(QGuiApplication.screens()) == 2
    yield
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()


def words(key, **values):
    return i18n.text("ru", key, **values)


@pytest.fixture
def layer():
    """An error over an editor on the second screen, the first one empty."""
    shots = []
    for screen, size in zip(QGuiApplication.screens(), ((1920, 1080), (2560, 1440))):
        image = QImage(*size, QImage.Format.Format_RGB32)
        image.fill(QColor("#3a5a7a"))
        shots.append(Shot.of(screen.geometry(), image, [
            Found((2520, 400, 600, 300), "Ошибка", [(2520, 460, 600, 240), (2560, 600, 120, 60)]),
            Found((2220, 100, 1500, 1200), "Редактор")]))
    result = Layer(shots, look({"language": "ru"}, False), words)
    result.taken, result.left = [], []
    result.picked.connect(result.taken.append)
    result.cancelled.connect(lambda: result.left.append(True))
    result.show()
    yield result
    result.end()


def test_the_layer_covers_every_screen_with_its_own_pixels(layer):
    first, second = layer.sheets
    assert first.geometry() == QRect(0, 0, 1536, 864) and second.geometry().topLeft() == QPoint(1920, -200)
    assert abs(second.grab().width() - 2560) <= 1  # a pixel of the picture is one of the screen
    assert second.shot.image.width() == 2560 and second.isVisible() and first.isVisible()


def test_a_click_takes_the_window_under_the_pointer_which_is_shown_before(layer):
    sheet = layer.sheets[1]
    QTest.mouseMove(sheet, QPoint(500, 500))
    assert [round(value) for value in sheet.at.getRect()] == [400, 400, 400, 200]
    # The window is seen as it is, all the rest darker.
    seen = sheet.grab().toImage()
    assert seen.pixelColor(700, 750).name() == "#3a5a7a" and seen.pixelColor(100, 100).lightness() < 60
    QTest.mouseClick(sheet, LEFT, NONE, QPoint(500, 500))
    [cut] = layer.taken
    assert (cut.image.width(), cut.image.height()) == (600, 300) and cut.title == "Ошибка"
    assert abs(cut.spot.x() - 2320) <= 1 and abs(cut.spot.y() - 200) <= 1  # where it is among all the screens
    assert not sheet.isVisible() and not layer.sheets[0].isVisible() and not layer.left


def test_the_wheel_and_the_arrows_go_to_a_part_of_the_window_and_back(layer):
    sheet = layer.sheets[1]
    QTest.mouseMove(sheet, QPoint(440, 550))

    def wheel(down):
        turn = QPoint(0, -120 if down else 120)
        QApplication.sendEvent(sheet, QWheelEvent(QPointF(440, 550), QPointF(sheet.mapToGlobal(QPoint(440, 550))), QPoint(), turn,
                                                  Qt.MouseButton.NoButton, NONE, Qt.ScrollPhase.NoScrollPhase, False))
    wheel(True)
    assert round(sheet.at.height()) == 160
    QTest.keyClick(sheet, Qt.Key.Key_Down)
    assert round(sheet.at.width()) == 80
    wheel(True)
    assert round(sheet.at.width()) == 80  # there is nothing smaller
    wheel(False)
    QTest.mouseClick(sheet, LEFT, NONE, QPoint(440, 550))
    assert (layer.taken[0].image.width(), layer.taken[0].image.height()) == (600, 240)


def drag(sheet, start, end):
    QTest.mousePress(sheet, LEFT, NONE, start)
    for step in range(1, 6):
        QTest.mouseMove(sheet, start + (end - start) * step / 5)
    QTest.mouseRelease(sheet, LEFT, NONE, end)


def test_a_drag_takes_a_rectangle_in_any_direction_and_not_past_the_screen(layer):
    drag(layer.sheets[1], QPoint(300, 300), QPoint(100, 200))
    [cut] = layer.taken
    assert (cut.image.width(), cut.image.height()) == (300, 150) and cut.title == ""
    assert cut.spot == QRect(2020, 0, 200, 100)


def test_a_drag_ends_at_the_edge_of_its_screen(layer):
    drag(layer.sheets[0], QPoint(1400, 800), QPoint(1900, 1200))
    assert (layer.taken[0].image.width(), layer.taken[0].image.height()) == (170, 80)


def test_a_click_with_an_unsteady_hand_is_a_click(layer):
    drag(layer.sheets[1], QPoint(500, 500), QPoint(503, 502))
    assert layer.taken[0].title == "Ошибка"


def test_a_click_where_no_window_is_known_takes_nothing(layer):
    QTest.mouseClick(layer.sheets[0], LEFT, NONE, QPoint(500, 500))
    assert not layer.taken and not layer.left and layer.sheets[0].isVisible()


def test_without_a_mouse(layer):
    sheet = layer.sheets[1]
    QTest.keyClick(sheet, Qt.Key.Key_Tab)
    QTest.keyClick(sheet, Qt.Key.Key_Tab)
    assert round(sheet.at.width()) == 1000
    QTest.keyClick(sheet, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(sheet, Qt.Key.Key_Return)
    assert layer.taken[0].title == "Ошибка"


def test_enter_takes_the_whole_screen(layer):
    QTest.keyClick(layer.sheets[1], Qt.Key.Key_Return)
    assert (layer.taken[0].image.width(), layer.taken[0].image.height()) == (2560, 1440)


@pytest.mark.parametrize("leave", [lambda sheet: QTest.keyClick(sheet, Qt.Key.Key_Escape), lambda sheet: sheet.close(),
                                   lambda sheet: QTest.mouseClick(sheet, Qt.MouseButton.RightButton, NONE, QPoint(50, 50))])
def test_esc_a_right_click_and_closing_leave_everything_as_it_was(layer, leave):
    leave(layer.sheets[1])
    assert layer.left == [True] and not layer.taken and not any(sheet.isVisible() for sheet in layer.sheets)


def test_the_words_of_the_layer_make_way_for_the_pointer(layer):
    sheet = layer.sheets[0]
    assert sheet.hint.y() > 600 and "Esc" in sheet.hint.text() and sheet.accessibleName()
    QTest.mouseMove(sheet, QPoint(760, 800))
    assert sheet.hint.y() < 100


# The look ------------------------------------------------------------------------------------------------------------
def test_the_colours_are_the_pages():
    assert colour("#0a776c80").getRgb() == (10, 119, 108, 128) and colour("#fff").name() == "#ffffff"
    assert colour("rgb(10, 20, 30)").getRgb()[:3] == (10, 20, 30) and colour("hsl(120 100% 50% / 0.5)").getRgb() == (0, 255, 0, 128)
    light, dark = look({}, False), look({"theme": "dark"}, False)
    assert light.colors["accent"].name() == "#0a776c" and dark.colors["card"].name() == "#172131" and dark.size == 15
    assert look({"theme": "system"}, True).colors["card"] == dark.colors["card"]
    own = {"theme": "custom:mine", "custom_themes": [{"id": "mine", "base": "dark", "colors": {"accent": "#ff8800"}, "fonts": {"ui": "'Fira Sans', sans-serif"}}],
           "font_size": 20, "ui_scale": 150, "language": "ar"}
    mine = look(own, False)
    assert mine.colors["accent"].name() == "#ff8800" and mine.colors["card"] == dark.colors["card"]
    assert mine.families == ["Fira Sans"] and mine.size == 30 and mine.direction == Qt.LayoutDirection.RightToLeft
    # High contrast lies over a theme of one's own, as on the page; the colours for colour blindness over both.
    strong = look({**own, "high_contrast": True}, False)
    assert strong.colors["card"].name() == "#000000" and strong.colors["accent"].name() == "#66f2c4" and strong.strong
    assert look({**own, "high_contrast": True, "safe_colors": True}, False).colors["accent"].name() == "#8edcff"


# The card ------------------------------------------------------------------------------------------------------------
SCREEN = QRect(0, 0, 1536, 824)


def picture(width=430, height=170):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#ffffff"))
    return image


def card_at(spot=QRect(300, 250, 430, 170), **values):
    values = {"language": "ru", **values}
    card = Card(picture(), spot, look(values, False), lambda key, **more: i18n.text(values["language"], key, **more), "Ошибка", "Русский")
    card.heard = []
    card.asked.connect(lambda *what: card.heard.append(what))
    for name in ("stopped", "continued", "choosing", "closed"):
        getattr(card, name).connect(lambda name=name: card.heard.append(name))
    card.agreed.connect(card.heard.append)
    card.show()
    return card


def press(card, text):
    button = next(button for button in card.findChildren(QPushButton) if button.text() == text and button.isVisible())
    QTest.mouseClick(button, LEFT)


def seen(card) -> QRect:
    """The card without the shadow around it."""
    return card.geometry().adjusted(14, 14, -14, -14)


def whole(card):
    """Nothing in it is cut: every part is as large as it asks to be, and inside the card."""
    for part in card.body.findChildren(QPushButton) + card.body.findChildren(QLineEdit):
        inside = QRect(part.mapTo(card, QPoint(0, 0)), part.size())
        assert card.rect().adjusted(14, 14, -14, -14).contains(inside), part.accessibleName() or part.text()
        assert not isinstance(part, QPushButton) or part.width() >= part.sizeHint().width() - 1, part.text()


@pytest.mark.parametrize("spot, rightward, side", [
    (QRect(300, 250, 430, 170), True, "right"), (QRect(1000, 250, 430, 170), True, "left"), (QRect(300, 250, 430, 170), False, "right"),
    (QRect(700, 250, 430, 170), False, "left"), (QRect(200, 60, 1200, 170), True, "below"), (QRect(200, 600, 1200, 170), True, "above"),
    (QRect(0, 0, 1536, 824), True, "over")])
def test_the_card_goes_where_there_is_room(spot, rightward, side):
    size = QSize(440, 300)
    card = QRect(beside(spot, size, SCREEN, rightward), size)
    assert SCREEN.contains(card) and card.intersects(spot) == (side == "over")
    assert {"right": card.left() > spot.right(), "left": card.right() < spot.left(), "below": card.top() > spot.bottom(),
            "above": card.bottom() < spot.top(), "over": card.right() < 1536}[side]


def test_a_question_is_typed_or_one_of_the_ready_ones():
    card = card_at()
    assert seen(card).left() == 300 + 430 + 14 and seen(card).top() == 250
    field = card.findChild(QLineEdit)
    assert field.placeholderText() == "Спроси про это" and card.focusWidget() is field
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert card.heard == []  # nothing was asked
    QTest.keyClicks(field, "Why?")
    QTest.keyClick(field, Qt.Key.Key_Return)
    press(card, "Спросить")
    press(card, "Как исправить?")
    press(card, "Переведи")
    assert card.heard[:2] == [("Why?", "")] * 2 and card.heard[2][1] == "Fix" and card.heard[3] == ("Переведи текст с картинки. Язык перевода: Русский.", "Translate")
    whole(card)


def test_the_answer_grows_in_its_place_and_never_past_the_screen():
    card = card_at(QRect(300, 600, 430, 170))
    card.work("Что это?")
    where = card.pos()
    card.write("Код **0x80070070**")
    assert card.answer.isVisible() and not card.status.isVisible() and "0x80070070" in card.answer.toPlainText() and "**" not in card.answer.toPlainText()
    for lines in (5, 20, 200):
        card.write("\n\n".join(["Строка ответа, которая длиннее ширины карточки и переносится."] * lines))
        assert SCREEN.adjusted(0, 0, 0, 40).contains(seen(card)) and card.x() == where.x()
    assert card.answer.verticalScrollBar().maximum() > 0
    press(card, "Остановить")
    card.finish("Всё.", "Остановлено.")
    assert card.answer.isVisible() and card.answer.toPlainText() == "Всё." and card.focusWidget() is card.answer
    press(card, "Копировать")
    assert QGuiApplication.clipboard().text() == "Всё."
    press(card, "Продолжить в чате")
    whole(card)
    press(card, "Закрыть")
    assert card.heard == ["stopped", "continued", "closed"]


@pytest.mark.parametrize("language", list(i18n.names()))
def test_copying_says_that_it_has_copied(monkeypatch, language):
    monkeypatch.setattr("sim_gui.screen_card.SAID", 90)
    card = card_at(language=language)
    usual, done = i18n.text(language, "screenCopy"), i18n.text(language, "copied")
    card.work("?")
    card.finish("Ответ")
    row = card.body.findChildren(QPushButton)
    copy, places, told = next(button for button in row if button.text() == usual), [button.geometry() for button in row], []
    natural = [button.sizeHint().width() + 8 for button in row]
    assert (len({place.y() for place in places}) == 1) is (sum(natural) <= card.width() - 28 - 36 + 8), "the room for the other word breaks no row"
    card.say = told.append
    QTest.mouseClick(copy, LEFT)
    assert QGuiApplication.clipboard().text() == "Ответ" and copy.property("copied") is True and copy.accessibleName() == done and told == [done]
    assert copy.text() == done or not copy.text() and not copy.icon().isNull()
    assert [button.geometry() for button in row] == places and copy.width() >= copy.sizeHint().width(), "nothing moves, nothing is cut"
    QTest.qWait(60)
    QTest.mouseClick(copy, LEFT)  # pressed again: it is said for as long as at first
    QTest.qWait(60)
    assert copy.property("copied") is True
    QTest.qWait(90)
    assert copy.text() == usual and copy.icon().isNull() and copy.property("copied") is False and [button.geometry() for button in row] == places


def test_a_server_that_does_not_answer_has_its_buttons(monkeypatch):
    card, heard = card_at(), []
    card.server_told.connect(heard.append)
    card.server(said(words, {"state": "off", "name": "Qwen", "address": "127.0.0.1:8080", "held": 1}))
    press(card, "Не отправлять")
    assert heard == [], "it has only just come: the second click of a double one"
    monkeypatch.setattr("sim_gui.screen_card.UNREAD", 0)
    card.server(said(words, {"state": "off", "name": "Qwen", "address": "127.0.0.1:8080", "held": 1}))
    whole(card)
    assert card.focusWidget().text() == "Запустить и отправить" and any("Сервер «Qwen» не запущен" in label.text() for label in card.findChildren(QLabel))
    press(card, "Запустить и отправить")
    card.server(said(words, {"state": "starting", "name": "Qwen", "held": 1}))
    assert card.focusWidget().text() == "Продолжить в чате", "Enter pressed twice does not stop what the first one started"
    press(card, "Остановить")
    press(card, "Не отправлять")
    press(card, "Продолжить в чате")
    assert heard == ["start", "stop", "drop"] and card.heard == ["continued"]


def test_esc_closes_it_at_any_moment():
    for stage in (lambda card: None, lambda card: card.confirm("openrouter.ai"), lambda card: card.blind("tiny"),
                  lambda card: card.work("?"), lambda card: (card.work("?"), card.finish("Ответ"))):
        card = card_at()
        stage(card)
        QTest.keyClick(card.focusWidget(), Qt.Key.Key_Escape)
        assert card.heard == ["closed"]


def test_it_is_moved_by_hand_to_the_other_screen_too_but_not_off_it():
    card = card_at()
    grip = QPoint(40, 30)
    QTest.mousePress(card, LEFT, NONE, grip)
    QTest.mouseMove(card, grip + QPoint(-900, -700))
    assert seen(card).topLeft() == QPoint(0, 0)
    QTest.mouseMove(card, card.mapFromGlobal(QPoint(2200, 300)))
    assert QGuiApplication.screens()[1].geometry().contains(seen(card))
    QTest.mouseRelease(card, LEFT, NONE, grip)
    here = card.pos()
    card.work("?")
    card.write("Текст")
    assert card.pos() == here  # where the user put it


def test_before_a_picture_leaves_the_safe_answer_has_the_focus():
    card = card_at()
    card.confirm("openrouter.ai")
    assert card.focusWidget().text() == "Не отправлять" and any("openrouter.ai" in label.text() for label in card.findChildren(QLabel))
    press(card, "Не отправлять")
    press(card, "Отправить")
    assert card.heard == [False, True]


def test_nothing_the_model_names_is_opened_by_itself(monkeypatch):
    opened = []
    monkeypatch.setattr("sim_gui.screen_card.QDesktopServices.openUrl", lambda link: opened.append(link.toString()))
    card = card_at()
    card.work("?")
    loaded = []
    monkeypatch.setattr(Answer, "loadResource", lambda self, kind, name: loaded.append(name.toString()) or None)
    card.write("![x](//attacker.example/s/a.png) <img src='file:///c:/a.png'> <b>raw</b> [here](https://example.com/a)")
    card.answer.grab()
    link = QTextCursor(card.answer.document().find("here")).charFormat()
    assert link.isAnchor() and link.foreground().color() == card.look.colors["accent"]
    assert all("file:" not in name for name in loaded) and "<b>raw</b>" in card.answer.toPlainText()
    for link in ("https://example.com/a", "file:///c:/windows/system32/calc.exe", "javascript:1", "ms-settings:about"):
        card.answer.anchorClicked.emit(QUrl(link))
    assert opened == ["https://example.com/a"]
    monkeypatch.undo()
    assert card.answer.loadResource(2, QUrl("file:///c:/a.png")) is None


@pytest.mark.parametrize("values", [{"language": "ar"}, {"language": "de", "font_size": 24}, {"language": "fr", "font_size": 20}, {"language": "vi", "font_size": 20}, {"language": "ru", "font_size": 24, "ui_scale": 200},
                                    {"language": "ur", "theme": "dark", "high_contrast": True}])
def test_large_letters_and_lines_read_from_the_right_fit(values):
    card = card_at(**values)
    right = values["language"] in ("ar", "ur")
    assert card.layoutDirection() == (Qt.LayoutDirection.RightToLeft if right else Qt.LayoutDirection.LeftToRight)
    for stage in (lambda: None, lambda: card.confirm("openrouter.ai"), lambda: card.blind("a-model-with-a-long-name-70b"), lambda: card.work("?"),
                  lambda: card.server(said(card.words, {"state": "off", "name": "Qwen4 35B", "address": "127.0.0.1:8080", "held": 1})), lambda: card.server(said(card.words, {"state": "starting", "name": "Qwen4 35B"})),
                  lambda: card.finish("Ответ", "Остановлено.")):
        stage()
        for label in card.findChildren(QLabel):  # a line begins where lines begin in this language, whatever language it is in
            assert label.property("kind") == "picture" or bool(label.alignment() & Qt.AlignmentFlag.AlignRight) == right
        whole(card)
        assert QRect(0, 0, 1536, 864).contains(seen(card))


# From the key to the answer ------------------------------------------------------------------------------------------
def test_from_the_key_to_the_answer(tmp_path, monkeypatch):
    from sim_gui.bridge import Bridge
    from sim_gui.engine.process import AgentProcess
    from sim_gui.services import model_sight, screen_key, screen_pick
    from sim_gui.services.settings import Settings
    from test_qt_bridge import spin_until
    from test_screen_ask import Tray
    app, pressed = QApplication.instance(), []
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    monkeypatch.setattr(model_sight, "sees", lambda *_args, **_more: True)
    monkeypatch.setattr(screen_pick, "way", lambda *_args: "layer")
    monkeypatch.setattr(screen_pick, "in_game", lambda: False)
    monkeypatch.setattr(screen_key, "windows", lambda held, key, told: pressed.append(told) or (lambda: None))
    monkeypatch.setattr(screen_key, "x11", screen_key.windows)
    monkeypatch.setattr(screen_key, "typed", lambda *_args: "")
    settings = Settings(tmp_path / "data")
    settings.save({"ollama_host": "http://127.0.0.1:8080/v1", "model": "eyes", "language": "ru"})
    bridge = Bridge(settings)
    try:
        bridge.screen.attach(Tray())
        pressed[-1]()
        spin_until(app, lambda: bridge.screen.layer, timeout=5)
        drag(bridge.screen.layer.sheets[1], QPoint(100, 100), QPoint(400, 300))
        card = bridge.screen.card
        assert isinstance(card, Card) and card.isVisible() and not bridge.screen.picking
        assert bridge.screen.cut.image.width() == 450  # 300 units of a screen at 150 %
        QTest.keyClicks(card.focusWidget(), "Why?")
        QTest.keyClick(card.focusWidget(), Qt.Key.Key_Return)
        spin_until(app, lambda: bridge.screen.sid, timeout=5)
        sid = bridge.screen.sid
        for event in ({"type": "ready"}, {"type": "content", "payload": "Because **so**."}):
            bridge.receive(sid, event)
        spin_until(app, lambda: card.answer.isVisible(), timeout=5)
        assert card.answer.toPlainText() == "Because so."
        bridge.receive(sid, {"type": "turn_finished"})
        spin_until(app, lambda: not bridge.screen.timer.isActive(), timeout=5)
        assert card.focusWidget() is card.answer
        # Pressed again: the card goes before the next picture is taken, its chat stays.
        pressed[-1]()
        spin_until(app, lambda: bridge.screen.layer, timeout=5)
        assert bridge.screen.card is None and sid in bridge.sessions
        QTest.keyClick(bridge.screen.layer.sheets[0], Qt.Key.Key_Escape)
        assert not bridge.screen.picking and bridge.screen.card is None
    finally:
        bridge.close()
