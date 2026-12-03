"""EXPERIMENTAL Wayland backend (untested on real hardware by the author - see docs/LIMITATIONS).

Wayland deliberately prevents applications from reading the screen, injecting input and
listing other windows. This backend uses the tools a user can install to allow it:

* screenshots: ``grim`` (wlroots: Sway, Hyprland), ``spectacle`` (KDE Plasma), ``gnome-screenshot``
* input: ``ydotool`` (needs the ``ydotoold`` daemon and access to /dev/uinput); text: ``wtype`` if the
  compositor supports the virtual-keyboard protocol, otherwise the server falls back to clipboard paste
* windows: ``kdotool`` on KDE Plasma; elsewhere the window list is unavailable
* cursor position: ``hyprctl`` on Hyprland; elsewhere unknown (user-interrupt detection is off)

Coordinates are pixels of the full-desktop screenshot. If outputs use (fractional) scaling, the
pointer is moved in logical units = pixels / scale.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable

from PIL import Image

from ...errors import DesktopError, ErrorCode, invalid, unsupported
from ...geometry import Rect
from ..base import InputBackend, MonitorInfo, ScreenBackend, SystemBackend, WindowBackend, WindowInfo
from .common import launch_linux, run, screen_locked, which

log = logging.getLogger(__name__)

# canonical key -> Linux input event code (linux/input-event-codes.h)
EVDEV = {
    "esc": 1, "-": 12, "=": 13, "backspace": 14, "tab": 15, "[": 26, "]": 27, "enter": 28, "ctrl": 29, "lctrl": 29,
    ";": 39, "'": 40, "`": 41, "shift": 42, "lshift": 42, "\\": 43, ",": 51, ".": 52, "/": 53, "rshift": 54,
    "multiply": 55, "alt": 56, "lalt": 56, "space": 57, "capslock": 58, "numlock": 69, "scrolllock": 70,
    "subtract": 74, "add": 78, "decimal": 83, "numpadenter": 96, "rctrl": 97, "divide": 98, "printscreen": 99,
    "ralt": 100, "home": 102, "up": 103, "pageup": 104, "left": 105, "right": 106, "end": 107, "down": 108,
    "pagedown": 109, "insert": 110, "delete": 111, "volumemute": 113, "volumedown": 114, "volumeup": 115,
    "pause": 119, "win": 125, "lwin": 125, "rwin": 126, "menu": 127, "browserback": 158, "browserforward": 159,
    "nexttrack": 163, "playpause": 164, "prevtrack": 165, "stop": 166,
}
for _i, _c in enumerate("1234567890"):
    EVDEV[_c] = 2 + _i
for _row, _start in (("qwertyuiop", 16), ("asdfghjkl", 30), ("zxcvbnm", 44)):
    for _i, _c in enumerate(_row):
        EVDEV[_c] = _start + _i
for _i in range(1, 11):
    EVDEV[f"f{_i}"] = 58 + _i
EVDEV["f11"], EVDEV["f12"] = 87, 88
for _i in range(13, 25):
    EVDEV[f"f{_i}"] = 183 + _i - 13
for _k, _v in {"numpad7": 71, "numpad8": 72, "numpad9": 73, "numpad4": 75, "numpad5": 76, "numpad6": 77,
               "numpad1": 79, "numpad2": 80, "numpad3": 81, "numpad0": 82}.items():
    EVDEV[_k] = _v

_YDO_BUTTON = {"left": 0x00, "right": 0x01, "middle": 0x02, "x1": 0x03, "x2": 0x04}


def _logical_outputs() -> list[dict[str, Any]]:
    """Output layout from the compositor's own CLI (logical coordinates + scale)."""
    try:
        if which("kscreen-doctor"):
            data = json.loads(run(["kscreen-doctor", "-j"], timeout=4))
            outs = []
            for o in data.get("outputs", []):
                if not o.get("enabled"):
                    continue
                mode = next((m for m in o.get("modes", []) if m.get("id") == o.get("currentModeId")), None)
                size = (mode or {}).get("size", {})
                scale = float(o.get("scale", 1.0))
                outs.append({"name": o.get("name"), "x": o["pos"]["x"], "y": o["pos"]["y"],
                             "w": int(size.get("width", 0) / scale), "h": int(size.get("height", 0) / scale),
                             "scale": scale, "primary": o.get("priority", 99) == 1})
            return outs
        if which("hyprctl"):
            data = json.loads(run(["hyprctl", "monitors", "-j"], timeout=3))
            return [{"name": m["name"], "x": m["x"], "y": m["y"], "w": int(m["width"] / m["scale"]),
                     "h": int(m["height"] / m["scale"]), "scale": float(m["scale"]), "primary": m.get("focused", False)}
                    for m in data]
        if which("swaymsg"):
            data = json.loads(run(["swaymsg", "-t", "get_outputs", "-r"], timeout=3))
            return [{"name": o["name"], "x": o["rect"]["x"], "y": o["rect"]["y"], "w": o["rect"]["width"],
                     "h": o["rect"]["height"], "scale": float(o.get("scale", 1.0)), "primary": o.get("focused", False)}
                    for o in data if o.get("active")]
    except (DesktopError, ValueError, KeyError) as exc:
        log.debug("output query failed: %s", exc)
    return []


class WaylandScreen(ScreenBackend):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._scale = 1.0

    @property
    def scale(self) -> float:
        return self._scale

    def _capture_full(self) -> Image.Image:
        with self._lock:
            if which("grim"):
                return Image.open(io.BytesIO(run(["grim", "-t", "png", "-"], timeout=10))).convert("RGB")
            with tempfile.TemporaryDirectory(prefix="dp-shot-") as tmp:
                path = os.path.join(tmp, "s.png")
                if which("spectacle"):
                    run(["spectacle", "-b", "-n", "-f", "-o", path], timeout=15, check=False)
                elif which("gnome-screenshot"):
                    run(["gnome-screenshot", "-f", path], timeout=15, check=False)
                else:
                    raise unsupported("no Wayland screenshot tool found: install grim (wlroots), spectacle (KDE) or gnome-screenshot")
                for _ in range(50):
                    if os.path.exists(path) and os.path.getsize(path) > 0:
                        break
                    time.sleep(0.1)
                if not os.path.exists(path):
                    raise DesktopError(ErrorCode.CAPTURE_FAILED, "the screenshot tool produced no image (permission denied?)")
                return Image.open(path).convert("RGB")

    def monitors(self) -> list[MonitorInfo]:
        outs = _logical_outputs()
        if outs:
            scale = max(o["scale"] for o in outs) or 1.0
            self._scale = scale
            mons = []
            for i, o in enumerate(outs):
                r = Rect(int(o["x"] * scale), int(o["y"] * scale), int(o["w"] * scale), int(o["h"] * scale))
                mons.append(MonitorInfo(i, str(o["name"]), r, r, bool(o["primary"]), int(96 * o["scale"]), o["scale"]))
            if not any(m.primary for m in mons):
                mons[0].primary = True
            mons.sort(key=lambda m: (not m.primary, m.bounds.x, m.bounds.y))
            for i, m in enumerate(mons):
                m.index = i
            return mons
        img = self._capture_full()
        r = Rect(0, 0, img.width, img.height)
        return [MonitorInfo(0, "wayland", r, r, True, 96, 1.0)]

    def capture(self, rect: Rect) -> Image.Image:
        full = self._capture_full()
        out = Image.new("RGB", (rect.width, rect.height))
        out.paste(full.crop((rect.x, rect.y, rect.right, rect.bottom)), (0, 0))
        return out

    def cursor_position(self) -> tuple[int, int]:
        if which("hyprctl"):
            m = re.match(r"\s*(-?\d+),\s*(-?\d+)", run(["hyprctl", "cursorpos"], timeout=2).decode())
            if m:
                return int(int(m.group(1)) * self._scale), int(int(m.group(2)) * self._scale)
        raise unsupported("the cursor position is not available on this Wayland compositor")


class WaylandInput(InputBackend):
    supports_hscroll = True

    def __init__(self, screen: WaylandScreen) -> None:
        self.screen = screen
        self.has_ydotool = which("ydotool") is not None
        self.has_wtype = which("wtype") is not None
        self.supports_unicode_typing = self.has_wtype

    def _ydo(self, *args: str) -> None:
        if not self.has_ydotool:
            raise unsupported("input on Wayland needs ydotool + the ydotoold daemon (sudo pacman -S ydotool)")
        try:
            run(["ydotool", *args], timeout=5)
        except DesktopError as exc:
            raise DesktopError(ErrorCode.INPUT_FAILED, f"ydotool failed (is ydotoold running?): {exc.message}") from exc

    def move(self, x: int, y: int) -> None:
        s = self.screen.scale or 1.0
        self._ydo("mousemove", "--absolute", "-x", str(int(round(x / s))), "-y", str(int(round(y / s))))

    def button(self, button: str, down: bool) -> None:
        if button not in _YDO_BUTTON:
            raise invalid(f"unknown mouse button {button!r}")
        self._ydo("click", hex(_YDO_BUTTON[button] | (0x40 if down else 0x80)))

    def wheel(self, dx: float, dy: float) -> None:
        self._ydo("mousemove", "--wheel", "-x", str(int(round(dx))), "-y", str(int(round(-dy))))

    def key(self, key: str, down: bool) -> None:
        code = EVDEV.get(key)
        if code is None:
            raise invalid(f"key {key!r} has no evdev mapping")
        self._ydo("key", f"{code}:{1 if down else 0}")

    def tap_combo(self, modifiers: list[str], key: str | None) -> None:
        codes = [EVDEV[m] for m in modifiers if m in EVDEV]
        seq = [f"{c}:1" for c in codes]
        if key:
            if key not in EVDEV:
                raise invalid(f"key {key!r} has no evdev mapping")
            seq += [f"{EVDEV[key]}:1", f"{EVDEV[key]}:0"]
        seq += [f"{c}:0" for c in reversed(codes)]
        self._ydo("key", *seq)

    def type_chars(self, text: str) -> None:
        if self.has_wtype:
            run(["wtype", "--", text], timeout=30)
            return
        if text.isascii():
            self._ydo("type", "--key-delay", "4", "--", text)  # assumes a US-compatible layout
            return
        raise unsupported("typing non-ASCII text on this compositor needs wtype; use method='paste'")


class KdotoolWindows(WindowBackend):
    """KDE Plasma (KWin) windows through kdotool. Window ids look like 'kde:{uuid}'."""

    def __init__(self) -> None:
        self._ids: dict[int, str] = {}

    def _k(self, *args: str) -> str:
        return run(["kdotool", *args], timeout=4).decode("utf-8", "replace").strip()

    def _info(self, kid: str, z: int, active: str | None) -> WindowInfo | None:
        try:
            geo = self._k("getwindowgeometry", kid)
            name = self._k("getwindowname", kid)
        except DesktopError:
            return None
        pos = re.search(r"Position:\s*(-?\d+),(-?\d+)", geo)
        size = re.search(r"Geometry:\s*(\d+)x(\d+)", geo)
        if not pos or not size:
            return None
        pid = None
        try:
            pid = int(self._k("getwindowpid", kid))
        except (DesktopError, ValueError):
            pass
        handle = abs(hash(kid)) & 0x7FFFFFFF
        self._ids[handle] = kid
        return WindowInfo(id=f"kde:{kid}", handle=handle, title=name,
                          rect=Rect(int(pos.group(1)), int(pos.group(2)), int(size.group(1)), int(size.group(2))),
                          pid=pid, foreground=(kid == active), z=z)

    def list_windows(self, include_hidden: bool = False) -> list[WindowInfo]:
        try:
            ids = [i for i in self._k("search", "--name", ".").splitlines() if i.strip()]
            active = self._k("getactivewindow")
        except DesktopError:
            return []
        out = []
        for z, kid in enumerate(([active] if active in ids else []) + [i for i in ids if i != active]):
            info = self._info(kid, z, active)
            if info:
                out.append(info)
        return out

    def foreground(self) -> WindowInfo | None:
        try:
            a = self._k("getactivewindow")
        except DesktopError:
            return None
        return self._info(a, 0, a) if a else None

    def get(self, window_id: str) -> WindowInfo | None:
        kid = window_id[4:] if window_id.startswith("kde:") else window_id
        try:
            active = self._k("getactivewindow")
        except DesktopError:
            active = None
        return self._info(kid, 0, active)

    def _kid(self, w: WindowInfo) -> str:
        return w.id[4:]

    def activate(self, window: WindowInfo) -> bool:
        self._k("windowactivate", self._kid(window))
        time.sleep(0.2)
        return self._k("getactivewindow") == self._kid(window)

    def set_state(self, window: WindowInfo, state: str) -> None:
        if state == "minimize":
            self._k("windowminimize", self._kid(window))
        elif state == "restore":
            self._k("windowactivate", self._kid(window))
        else:
            raise unsupported("maximize is not available through kdotool; use a shortcut (e.g. meta+up)")

    def set_bounds(self, window: WindowInfo, rect: Rect) -> None:
        self._k("windowmove", self._kid(window), str(rect.x), str(rect.y))
        self._k("windowsize", self._kid(window), str(rect.width), str(rect.height))

    def close(self, window: WindowInfo) -> None:
        self._k("windowclose", self._kid(window))


class NoWindows(WindowBackend):
    """Wayland compositors without a window-control tool: nothing to list."""

    def list_windows(self, include_hidden: bool = False) -> list[WindowInfo]:
        return []

    def foreground(self) -> WindowInfo | None:
        return None

    def get(self, window_id: str) -> WindowInfo | None:
        return None

    def activate(self, window: WindowInfo) -> bool:
        raise unsupported("window management is not available on this Wayland compositor (install kdotool on KDE)")

    def set_state(self, window: WindowInfo, state: str) -> None:
        self.activate(window)

    def set_bounds(self, window: WindowInfo, rect: Rect) -> None:
        self.activate(window)

    def close(self, window: WindowInfo) -> None:
        self.activate(window)


class WaylandSystem(SystemBackend):
    def check_input_allowed(self, target: WindowInfo | None) -> None:
        if screen_locked():
            raise DesktopError(ErrorCode.SECURE_DESKTOP, "the screen is locked; only the user can unlock it")

    def launch(self, target: str, args: list[str], cwd: str | None) -> dict[str, Any]:
        return launch_linux(target, args, cwd)

    def start_hotkey(self, combo: str, callback: Callable[[], None]) -> tuple[bool, str]:
        return False, ("Wayland does not allow global hotkeys for this process; bind a desktop shortcut to "
                       "`pkill -USR1 -f desktop_pilot` (toggles the emergency stop)")

    def session_info(self) -> dict[str, Any]:
        return {
            "session": "wayland",
            "desktop": os.environ.get("XDG_CURRENT_DESKTOP"),
            "tools": {t: bool(which(t)) for t in ("grim", "spectacle", "gnome-screenshot", "ydotool", "wtype",
                                                    "kdotool", "wl-copy", "hyprctl", "swaymsg")},
            "experimental": True,
        }
