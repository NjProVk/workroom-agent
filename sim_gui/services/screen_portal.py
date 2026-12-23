"""The desktop's own screenshot window on Linux (xdg-desktop-portal, org.freedesktop.portal.Screenshot): on Wayland a
program gets a picture of the screen only this way, chosen by the user there.

The call answers at once with the name of a request, and the picture's address comes later as that request's signal.
The name is known before the call, so the signal is listened for first and cannot be missed."""
from __future__ import annotations

import uuid

from PySide6.QtCore import QEventLoop, QObject, QTimer, Slot, SLOT
from PySide6.QtDBus import QDBusConnection, QDBusMessage

SERVICE, PLACE = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
REQUEST = "org.freedesktop.portal.Request"


class Request(QObject):
    def __init__(self):
        super().__init__()
        self.loop, self.address = QEventLoop(), ""

    # Named by their types: a map in a whole message comes as a QDBusArgument, which Python cannot look into.
    @Slot("uint", "QVariantMap")
    def answered(self, code, found):
        if code == 0:  # 1: closed by the user; 2: ended in another way
            self.address = str(found.get("uri") or "")
        self.loop.quit()


def ask(seconds: int) -> str:
    """The picture's address, "" when the user closed the window; OSError where there is no portal."""
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        raise OSError("No D-Bus session")
    token = "workroom" + uuid.uuid4().hex[:12]
    sender = bus.baseService().lstrip(":").replace(".", "_")
    request = Request()
    bus.connect(SERVICE, f"{PLACE}/request/{sender}/{token}", REQUEST, "Response", request, SLOT("answered(uint,QVariantMap)"))
    call = QDBusMessage.createMethodCall(SERVICE, PLACE, "org.freedesktop.portal.Screenshot", "Screenshot")
    call.setArguments(["", {"handle_token": token, "interactive": True}])
    answer = bus.call(call)
    if answer.type() == QDBusMessage.MessageType.ErrorMessage:
        raise OSError(answer.errorMessage() or answer.errorName())
    QTimer.singleShot(seconds * 1000, request.loop.quit)
    request.loop.exec()
    return request.address
