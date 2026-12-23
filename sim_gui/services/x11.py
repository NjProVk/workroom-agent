"""The little the app asks an X server itself: which windows are seen and where (screen_pick.py), and a key pressed in
any program (screen_key.py). Through libX11, which every X11 desktop has: no package is needed for it."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import POINTER, byref, c_char_p, c_int, c_long, c_uint, c_ulong, c_void_p

VIEWABLE = 2
KEY_PRESS = 2
MODIFIERS = {"Shift": 1, "Ctrl": 4, "Alt": 8, "Meta": 64}
LOCKS = (0, 2, 16, 18)  # Caps Lock and Num Lock count as modifiers: the key is asked for with each


class Attributes(ctypes.Structure):
    _fields_ = [(name, c_int) for name in ("x", "y", "width", "height", "border_width", "depth")] + [
        ("visual", c_void_p), ("root", c_ulong), ("kind", c_int), ("bit_gravity", c_int), ("win_gravity", c_int), ("backing_store", c_int),
        ("backing_planes", c_ulong), ("backing_pixel", c_ulong), ("save_under", c_int), ("colormap", c_ulong), ("map_installed", c_int),
        ("map_state", c_int), ("all_event_masks", c_long), ("your_event_mask", c_long), ("do_not_propagate_mask", c_long),
        ("override_redirect", c_int), ("screen", c_void_p)]


HANDLER = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)


class Display:
    """A connection of its own. One thread at a time may use it."""

    def __init__(self):
        x = self.x = ctypes.CDLL("libX11.so.6")
        for name, result, arguments in (
                ("XOpenDisplay", c_void_p, [c_char_p]), ("XCloseDisplay", c_int, [c_void_p]), ("XDefaultRootWindow", c_ulong, [c_void_p]),
                ("XInternAtom", c_ulong, [c_void_p, c_char_p, c_int]), ("XSync", c_int, [c_void_p, c_int]), ("XFree", c_int, [c_void_p]),
                ("XGetWindowAttributes", c_int, [c_void_p, c_ulong, POINTER(Attributes)]),
                ("XTranslateCoordinates", c_int, [c_void_p, c_ulong, c_ulong, c_int, c_int, POINTER(c_int), POINTER(c_int), POINTER(c_ulong)]),
                ("XGetWindowProperty", c_int, [c_void_p, c_ulong, c_ulong, c_long, c_long, c_int, c_ulong, POINTER(c_ulong), POINTER(c_int),
                                               POINTER(c_ulong), POINTER(c_ulong), POINTER(c_void_p)]),
                ("XStringToKeysym", c_ulong, [c_char_p]), ("XKeysymToKeycode", ctypes.c_ubyte, [c_void_p, c_ulong]),
                ("XGrabKey", c_int, [c_void_p, c_int, c_uint, c_ulong, c_int, c_int, c_int]), ("XPending", c_int, [c_void_p]),
                ("XNextEvent", c_int, [c_void_p, c_void_p]), ("XConnectionNumber", c_int, [c_void_p]), ("XSetErrorHandler", c_void_p, [c_void_p])):
            function = getattr(x, name)
            function.restype, function.argtypes = result, arguments
        self.handle = x.XOpenDisplay(None)
        if not self.handle:
            raise OSError("No X server")
        self.root = x.XDefaultRootWindow(self.handle)

    def close(self):
        self.x.XCloseDisplay(self.handle)

    @contextmanager
    def errors(self):
        """What the server refuses, as a list: by itself the library would end the whole program for a window that
        was closed a moment ago."""
        met = []
        handler = HANDLER(lambda _display, _error: met.append(True) or 0)
        before = self.x.XSetErrorHandler(ctypes.cast(handler, c_void_p))
        try:
            yield met
            self.x.XSync(self.handle, 0)
        finally:
            self.x.XSetErrorHandler(before)

    def property(self, window, name: str):
        """Numbers, or the bytes of a text; nothing when the window has none."""
        kind, size, count, left, data = c_ulong(), c_int(), c_ulong(), c_ulong(), c_void_p()
        atom = self.x.XInternAtom(self.handle, name.encode(), 0)
        if self.x.XGetWindowProperty(self.handle, window, atom, 0, 4096, 0, 0, byref(kind), byref(size), byref(count), byref(left), byref(data)) \
                or not data.value:
            return b""
        try:
            if size.value == 8:
                return ctypes.string_at(data, count.value)
            return list(ctypes.cast(data, POINTER(c_ulong))[:count.value]) if size.value == 32 else []
        finally:
            self.x.XFree(data)

    def place(self, window):
        """(x, y, width, height) with the frame around it and without the shadow a program draws itself; None unseen."""
        about, x, y, child = Attributes(), c_int(), c_int(), c_ulong()
        if not self.x.XGetWindowAttributes(self.handle, window, byref(about)) or about.map_state != VIEWABLE:
            return None
        self.x.XTranslateCoordinates(self.handle, window, self.root, 0, 0, byref(x), byref(y), byref(child))
        left, right, top, bottom = (self.property(window, "_NET_FRAME_EXTENTS") or [0] * 4)[:4]
        shadow = (self.property(window, "_GTK_FRAME_EXTENTS") or [0] * 4)[:4]
        left, right, top, bottom = left - shadow[0], right - shadow[1], top - shadow[2], bottom - shadow[3]
        return x.value - left, y.value - top, about.width + left + right, about.height + top + bottom


def windows() -> list[tuple]:
    """(place, title) of the windows seen, the front one first."""
    display = Display()
    try:
        with display.errors():
            rows = []
            for window in reversed(display.property(display.root, "_NET_CLIENT_LIST_STACKING") or []):
                if (place := display.place(window)) is not None:
                    title = display.property(window, "_NET_WM_NAME") or display.property(window, "WM_NAME") or b""
                    rows.append((place, title.decode("utf-8", "replace")))
            return rows
    finally:
        display.close()
