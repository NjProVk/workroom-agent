"""Mouse and keyboard injection with SendInput (physical pixels, layout-independent text)."""

from __future__ import annotations

import ctypes
import time

from ...errors import DesktopError, ErrorCode, invalid
from ..base import InputBackend
from . import win32 as w

# canonical key -> (virtual key code, extended?)
VK: dict[str, tuple[int, bool]] = {
    "ctrl": (0x11, False), "lctrl": (0xA2, False), "rctrl": (0xA3, True),
    "shift": (0x10, False), "lshift": (0xA0, False), "rshift": (0xA1, False),
    "alt": (0x12, False), "lalt": (0xA4, False), "ralt": (0xA5, True),
    "win": (0x5B, True), "lwin": (0x5B, True), "rwin": (0x5C, True),
    "enter": (0x0D, False), "numpadenter": (0x0D, True),
    "esc": (0x1B, False), "tab": (0x09, False), "space": (0x20, False), "backspace": (0x08, False),
    "delete": (0x2E, True), "insert": (0x2D, True), "home": (0x24, True), "end": (0x23, True),
    "pageup": (0x21, True), "pagedown": (0x22, True),
    "left": (0x25, True), "up": (0x26, True), "right": (0x27, True), "down": (0x28, True),
    "capslock": (0x14, False), "numlock": (0x90, True), "scrolllock": (0x91, False),
    "printscreen": (0x2C, True), "pause": (0x13, False), "menu": (0x5D, True),
    "multiply": (0x6A, False), "add": (0x6B, False), "subtract": (0x6D, False),
    "decimal": (0x6E, False), "divide": (0x6F, True),
    "volumemute": (0xAD, True), "volumedown": (0xAE, True), "volumeup": (0xAF, True),
    "nexttrack": (0xB0, True), "prevtrack": (0xB1, True), "stop": (0xB2, True), "playpause": (0xB3, True),
    "browserback": (0xA6, True), "browserforward": (0xA7, True),
    ";": (0xBA, False), "=": (0xBB, False), ",": (0xBC, False), "-": (0xBD, False), ".": (0xBE, False),
    "/": (0xBF, False), "`": (0xC0, False), "[": (0xDB, False), "\\": (0xDC, False), "]": (0xDD, False),
    "'": (0xDE, False),
}
for _i in range(1, 25):
    VK[f"f{_i}"] = (0x70 + _i - 1, False)
for _i in range(10):
    VK[f"numpad{_i}"] = (0x60 + _i, False)
    VK[str(_i)] = (0x30 + _i, False)
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK[_c] = (ord(_c.upper()), False)

_BUTTON_FLAGS = {
    "left": (w.MOUSEEVENTF_LEFTDOWN, w.MOUSEEVENTF_LEFTUP, 0),
    "right": (w.MOUSEEVENTF_RIGHTDOWN, w.MOUSEEVENTF_RIGHTUP, 0),
    "middle": (w.MOUSEEVENTF_MIDDLEDOWN, w.MOUSEEVENTF_MIDDLEUP, 0),
    "x1": (w.MOUSEEVENTF_XDOWN, w.MOUSEEVENTF_XUP, w.XBUTTON1),
    "x2": (w.MOUSEEVENTF_XDOWN, w.MOUSEEVENTF_XUP, w.XBUTTON2),
}


def _send(inputs: list[w.INPUT]) -> None:
    if not inputs:
        return
    arr = (w.INPUT * len(inputs))(*inputs)
    sent = w.SendInput(len(inputs), arr, ctypes.sizeof(w.INPUT))
    if sent != len(inputs):
        err = ctypes.get_last_error()
        desk = w.input_desktop_name()
        if desk is None or (desk and desk.lower() != "default"):
            raise DesktopError(
                ErrorCode.SECURE_DESKTOP,
                "input is blocked: a secure desktop (UAC prompt, lock screen) is active",
                details={"desktop": desk, "winerror": err},
            )
        if err == w.ERROR_ACCESS_DENIED:
            raise DesktopError(
                ErrorCode.PERMISSION_DENIED,
                "the OS rejected injected input (target has higher privileges)",
                details={"winerror": err},
            )
        raise DesktopError(ErrorCode.INPUT_FAILED, f"SendInput injected {sent}/{len(inputs)} events", details={"winerror": err})


def _mouse_input(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> w.INPUT:
    inp = w.INPUT(type=w.INPUT_MOUSE)
    inp.mi = w.MOUSEINPUT(dx, dy, ctypes.c_uint32(data).value, flags, 0, w.INJECTED_TAG)
    return inp


def _key_input(vk: int, scan: int, flags: int) -> w.INPUT:
    inp = w.INPUT(type=w.INPUT_KEYBOARD)
    inp.ki = w.KEYBDINPUT(vk, scan, flags, 0, w.INJECTED_TAG)
    return inp


def key_inputs(key: str, down: bool) -> list[w.INPUT]:
    try:
        vk, ext = VK[key]
    except KeyError:
        raise invalid(f"key {key!r} has no Windows virtual-key mapping") from None
    sc_ex = w.MapVirtualKeyW(vk, w.MAPVK_VK_TO_VSC_EX)
    scan = sc_ex & 0xFF
    if (sc_ex >> 8) in (0xE0, 0xE1):
        ext = True
    flags = (w.KEYEVENTF_EXTENDEDKEY if ext else 0) | (0 if down else w.KEYEVENTF_KEYUP)
    return [_key_input(vk, scan, flags)]


def unicode_inputs(text: str) -> list[w.INPUT]:
    """KEYEVENTF_UNICODE events for every UTF-16 code unit (surrogate pairs included)."""
    out: list[w.INPUT] = []
    data = text.encode("utf-16-le")
    for i in range(0, len(data), 2):
        unit = data[i] | (data[i + 1] << 8)
        out.append(_key_input(0, unit, w.KEYEVENTF_UNICODE))
        out.append(_key_input(0, unit, w.KEYEVENTF_UNICODE | w.KEYEVENTF_KEYUP))
    return out


class WindowsInput(InputBackend):
    supports_hscroll = True
    supports_unicode_typing = True

    def move(self, x: int, y: int) -> None:
        vx, vy, vw, vh = w.virtual_screen()
        if vw <= 1 or vh <= 1:
            raise DesktopError(ErrorCode.INPUT_FAILED, "virtual screen has no size")
        nx = int(round((x - vx + 0.5) * 65536 / vw))
        ny = int(round((y - vy + 0.5) * 65536 / vh))
        nx = min(max(nx, 0), 65535)
        ny = min(max(ny, 0), 65535)
        _send([_mouse_input(w.MOUSEEVENTF_MOVE | w.MOUSEEVENTF_ABSOLUTE | w.MOUSEEVENTF_VIRTUALDESK, nx, ny)])
        # Normalised coordinates can round to a neighbouring pixel; make it exact.
        pt = w.POINT()
        if w.GetCursorPos(ctypes.byref(pt)) and (pt.x != x or pt.y != y):
            w.SetCursorPos(int(x), int(y))

    def _logical_button(self, button: str) -> str:
        # With swapped buttons the OS treats injected LEFT as physical left -> logical right.
        if button in ("left", "right") and w.GetSystemMetrics(w.SM_SWAPBUTTON):
            return "right" if button == "left" else "left"
        return button

    def button(self, button: str, down: bool) -> None:
        try:
            fdown, fup, data = _BUTTON_FLAGS[self._logical_button(button)]
        except KeyError:
            raise invalid(f"unknown mouse button {button!r}") from None
        _send([_mouse_input(fdown if down else fup, data=data)])

    def wheel(self, dx: float, dy: float) -> None:
        events: list[w.INPUT] = []
        if dy:
            events.append(_mouse_input(w.MOUSEEVENTF_WHEEL, data=int(round(-dy * w.WHEEL_DELTA))))
        if dx:
            events.append(_mouse_input(w.MOUSEEVENTF_HWHEEL, data=int(round(dx * w.WHEEL_DELTA))))
        _send(events)

    def key(self, key: str, down: bool) -> None:
        _send(key_inputs(key, down))

    def tap_combo(self, modifiers: list[str], key: str | None) -> None:
        """Press modifiers, tap key, release in reverse order – as ONE atomic SendInput batch,
        so a crash can never leave a modifier stuck."""
        events: list[w.INPUT] = []
        for m in modifiers:
            events += key_inputs(m, True)
        if key:
            events += key_inputs(key, True)
            events += key_inputs(key, False)
        for m in reversed(modifiers):
            events += key_inputs(m, False)
        _send(events)

    def type_chars(self, text: str) -> None:
        _send(unicode_inputs(text))

    def key_state(self, key: str) -> bool | None:
        try:
            vk, _ = VK[key]
        except KeyError:
            return None
        return bool(w.GetAsyncKeyState(vk) & 0x8000)

    def toggled(self, key: str) -> bool:
        vk, _ = VK[key]
        return bool(w.GetKeyState(vk) & 1)

    def double_click_time_ms(self) -> int:
        return int(w.GetDoubleClickTime())

    def cursor(self) -> tuple[int, int]:
        pt = w.POINT()
        w.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y


def sleep_ms(ms: float) -> None:
    if ms > 0:
        time.sleep(ms / 1000.0)
