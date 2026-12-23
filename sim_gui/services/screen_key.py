"""A key that works in any program: taken from the system while the app runs, given back when it is changed, turned off
or the app ends. Windows and X11 give one to a program; on Wayland and macOS the user sets it in the system, for the
app's own command (screen_ask.command).

A key another program holds is not given, and one that types a letter is not asked for: on a Polish keyboard
Ctrl+Alt+S is AltGr+S, the letter ś, and nobody could write it any more."""
from __future__ import annotations

import ctypes
import os
import re
import sys
import threading

from PySide6.QtCore import QObject, Signal

COMBO = re.compile(r"((?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:Meta\+)?)([A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4]))")
OFFERS = ("Ctrl+Alt+S", "Ctrl+Alt+Q", "Ctrl+Alt+F9", "Ctrl+Shift+F9", "Ctrl+Alt+Shift+F9", "Alt+Shift+F10")


def parse(combo: str) -> tuple[frozenset, str] | None:
    """(what is held, the key); None for what cannot be a key of this kind: a letter alone could never be typed again."""
    found = COMBO.fullmatch(str(combo or ""))
    held = frozenset(found[1].split("+")[:-1]) if found else frozenset()
    return (held, found[2]) if found and (held - {"Shift"} or len(found[2]) > 1) else None


class Key(QObject):
    pressed = Signal()  # told on the thread that heard it, taken by Qt to the one that listens

    def __init__(self, grab=None, types=None):
        """grab(held, key, pressed): takes a key and gives what gives it back, None when another program has it."""
        super().__init__()
        self.system, self.types = grab or {"win32": windows}.get(sys.platform, x11), types or typed
        self.combo, self.release = "", None

    def grab(self, held, key, pressed):
        try:
            return self.system(held, key, pressed)
        except OSError:
            return None  # this system gives none

    def take(self, combo: str) -> dict:
        """The key in place of the one before; what is wrong with it, and one that is free instead."""
        wrong = self.wrong(combo)
        self.drop()
        if combo and not wrong["error"]:
            self.release = self.grab(*parse(combo), self.pressed.emit)
            self.combo = combo if self.release else ""
        return wrong

    def drop(self):
        if self.release is not None:
            self.release()
        self.combo, self.release = "", None

    def wrong(self, combo: str) -> dict:
        found = self.look(combo) if combo else {"error": ""}
        if found["error"]:
            found["offer"] = next((other for other in OFFERS if other != combo and not self.look(other)["error"]), "")
        return found

    def look(self, combo) -> dict:
        """Whether a key can be had, by taking it for a moment."""
        parts = parse(combo)
        if parts is None:
            return {"error": "invalid"}
        if letter := self.types(*parts):
            return {"error": "letter", "letter": letter}
        if combo == self.combo:
            return {"error": ""}
        release = self.grab(*parts, lambda: None)
        if release is None:
            return {"error": "busy"}
        release()
        return {"error": ""}


# Windows -------------------------------------------------------------------------------------------------------------
HELD = {"Alt": 1, "Ctrl": 2, "Shift": 4, "Meta": 8}
ONCE, HOTKEY, QUIT = 0x4000, 0x0312, 0x0012  # one press is one, however long it is held; the messages of a thread


def code(key: str) -> int:
    return 0x6F + int(key[1:]) if len(key) > 1 else ord(key)


def windows(held, key, pressed):
    from ctypes import wintypes as w
    user32 = ctypes.WinDLL("user32")
    user32.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]
    ready, took = threading.Event(), {}

    def listen():
        # A hotkey belongs to the thread that asked for it: a thread of its own leaves Qt's messages alone.
        message = w.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
        took.update(thread=ctypes.WinDLL("kernel32").GetCurrentThreadId(),
                    ok=user32.RegisterHotKey(None, 1, sum(HELD[name] for name in held) | ONCE, code(key)))
        ready.set()
        while took["ok"] and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == HOTKEY:
                pressed()
        if took["ok"]:
            user32.UnregisterHotKey(None, 1)
    thread = threading.Thread(target=listen, name="screen-key", daemon=True)
    thread.start()
    ready.wait(3)
    if not took.get("ok"):
        return None

    def release():
        user32.PostThreadMessageW(took["thread"], QUIT, 0, 0)
        thread.join(3)
    return release


def typed(held, key) -> str:
    """The letter these keys type in one of the user's keyboard layouts (Ctrl+Alt is AltGr there), or ""."""
    if sys.platform != "win32" or not {"Ctrl", "Alt"} <= held or "Meta" in held or len(key) > 1:
        return ""
    user32 = ctypes.WinDLL("user32")
    user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
    user32.ToUnicodeEx.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_char_p, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p]
    layouts = (ctypes.c_void_p * 32)()
    down = bytearray(256)
    for name, place in (("Ctrl", 0x11), ("Alt", 0x12), ("Shift", 0x10)):
        down[place] = 0x80 if name in held else 0
    for layout in layouts[:user32.GetKeyboardLayoutList(32, layouts)]:
        text = ctypes.create_unicode_buffer(8)
        # 4: the state of the keyboard stays as it is. A dead key (an accent before its letter) answers with -1.
        if user32.ToUnicodeEx(code(key), 0, bytes(down), text, 8, 4, layout) and text.value.strip() and text.value.isprintable():
            return text.value[0]
    return ""


# X11 -----------------------------------------------------------------------------------------------------------------
def x11(held, key, pressed):
    import select

    from .x11 import KEY_PRESS, LOCKS, MODIFIERS, Display
    display = Display()
    x, down = display.x, sum(MODIFIERS[name] for name in held)
    place = x.XKeysymToKeycode(display.handle, x.XStringToKeysym((key.lower() if len(key) == 1 else key).encode()))
    with display.errors() as refused:
        for lock in LOCKS:
            x.XGrabKey(display.handle, place, down | lock, display.root, 1, 1, 1)
    if refused or not place:
        display.close()  # what was taken of it goes with the connection
        return None
    ended, end = os.pipe()

    def listen():
        event = ctypes.create_string_buffer(192)
        while True:
            if not x.XPending(display.handle) and ended in select.select([x.XConnectionNumber(display.handle), ended], [], [])[0]:
                break
            while x.XPending(display.handle):
                x.XNextEvent(display.handle, event)
                if ctypes.cast(event, ctypes.POINTER(ctypes.c_int))[0] == KEY_PRESS:
                    pressed()
        display.close()
    thread = threading.Thread(target=listen, name="screen-key", daemon=True)
    thread.start()

    def release():
        os.write(end, b".")
        thread.join(3)
        os.close(end)
        os.close(ended)
    return release
