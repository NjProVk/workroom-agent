"""X11 backend: mss capture, XTest input, EWMH window management, XGrabKey hotkey.

Works on any X11 session (Manjaro Xfce / Plasma X11 / i3 ...). Under Wayland it only sees
XWayland windows - use the wayland backend there (see linux/__init__.py).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import select
import threading
import time
from typing import Any, Callable

import mss
from PIL import Image
from Xlib import X, Xatom, display, error
from Xlib.ext import xtest
from Xlib.protocol import event as xevent

from ...errors import DesktopError, ErrorCode, invalid
from ...geometry import Rect
from ...keys import base_modifier, parse_combo
from ..base import InputBackend, MonitorInfo, ScreenBackend, SystemBackend, WindowBackend, WindowInfo
from . import xkeys
from .common import launch_linux, screen_locked

log = logging.getLogger(__name__)

_BUTTONS = {"left": 1, "middle": 2, "right": 3, "x1": 8, "x2": 9}


class XConn:
    """One shared Display connection guarded by a lock (python-xlib is not thread-safe)."""

    def __init__(self) -> None:
        self.d = display.Display()
        self.root = self.d.screen().root
        self.lock = threading.RLock()
        self._atoms: dict[str, int] = {}
        if not self.d.has_extension("XTEST"):
            raise RuntimeError("the X server has no XTEST extension (needed for input injection)")

    def atom(self, name: str) -> int:
        a = self._atoms.get(name)
        if a is None:
            a = self.d.intern_atom(name)
            self._atoms[name] = a
        return a

    def prop(self, win, name: str, ptype: int = X.AnyPropertyType):
        try:
            p = win.get_full_property(self.atom(name), ptype)
        except (error.BadWindow, error.BadMatch):
            return None
        return p.value if p is not None else None

    def window(self, wid: int):
        return self.d.create_resource_object("window", wid)


def _xft_dpi(conn: XConn) -> int:
    try:
        res = conn.root.get_full_property(Xatom.RESOURCE_MANAGER, Xatom.STRING)
        if res is not None:
            text = res.value.decode("utf-8", "replace") if isinstance(res.value, bytes) else str(res.value)
            for line in text.splitlines():
                if line.startswith("Xft.dpi:"):
                    return int(float(line.split(":", 1)[1].strip()))
    except Exception:
        pass
    return 96


# =============================================================================================
# Screen
# =============================================================================================


class X11Screen(ScreenBackend):
    def __init__(self, conn: XConn) -> None:
        self.c = conn
        self._tls = threading.local()

    def _sct(self):
        sct = getattr(self._tls, "sct", None)
        if sct is None:
            sct = mss.MSS()
            self._tls.sct = sct
        return sct

    def monitors(self) -> list[MonitorInfo]:
        dpi = _xft_dpi(self.c)
        mons = []
        for i, m in enumerate(self._sct().monitors[1:]):
            r = Rect(m["left"], m["top"], m["width"], m["height"])
            mons.append(MonitorInfo(i, str(m.get("name") or f"monitor{i}"), r, r, bool(m.get("is_primary", i == 0)),
                                    dpi, dpi / 96.0))
        if not any(m.primary for m in mons) and mons:
            mons[0].primary = True
        mons.sort(key=lambda m: (not m.primary, m.bounds.x, m.bounds.y))
        # work areas from EWMH (_NET_WORKAREA is per desktop; use the first rectangle)
        wa = self.c.prop(self.c.root, "_NET_WORKAREA")
        for i, m in enumerate(mons):
            m.index = i
            if wa and len(wa) >= 4:
                w = Rect(int(wa[0]), int(wa[1]), int(wa[2]), int(wa[3]))
                inter = w.intersect(m.bounds)
                if inter:
                    m.work_area = inter
        return mons

    def capture(self, rect: Rect) -> Image.Image:
        try:
            shot = self._sct().grab({"left": rect.x, "top": rect.y, "width": rect.width, "height": rect.height})
        except Exception as exc:
            self._tls.sct = None
            raise DesktopError(ErrorCode.CAPTURE_FAILED, f"X11 capture failed: {exc}") from exc
        return Image.frombytes("RGB", (shot.width, shot.height), shot.bgra, "raw", "BGRX")

    def cursor_position(self) -> tuple[int, int]:
        with self.c.lock:
            p = self.c.root.query_pointer()
        return int(p.root_x), int(p.root_y)


# =============================================================================================
# Input
# =============================================================================================


class _Xkb:
    """Current XKB group and lock state via libX11's XkbGetState (python-xlib lacks XKB)."""

    class State(ctypes.Structure):
        _fields_ = [
            ("group", ctypes.c_ubyte), ("locked_group", ctypes.c_ubyte), ("base_group", ctypes.c_ushort),
            ("latched_group", ctypes.c_ushort), ("mods", ctypes.c_ubyte), ("base_mods", ctypes.c_ubyte),
            ("latched_mods", ctypes.c_ubyte), ("locked_mods", ctypes.c_ubyte), ("compat_state", ctypes.c_ubyte),
            ("grab_mods", ctypes.c_ubyte), ("compat_grab_mods", ctypes.c_ubyte), ("lookup_mods", ctypes.c_ubyte),
            ("compat_lookup_mods", ctypes.c_ubyte), ("ptr_buttons", ctypes.c_ushort),
        ]

    def __init__(self) -> None:
        self.lib = None
        self.dpy = None
        try:
            lib = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
            lib.XOpenDisplay.restype = ctypes.c_void_p
            lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
            lib.XkbGetState.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(self.State)]
            self.dpy = lib.XOpenDisplay(None)
            self.lib = lib if self.dpy else None
        except OSError:
            self.lib = None

    def state(self) -> tuple[int, bool]:
        """(active group, caps lock on)."""
        if self.lib is None:
            return 0, False
        st = self.State()
        if self.lib.XkbGetState(self.dpy, 0x0100, ctypes.byref(st)) != 0:  # XkbUseCoreKbd
            return 0, False
        return int(st.group), bool(st.locked_mods & 0x02)  # LockMask


class X11Input(InputBackend):
    supports_hscroll = True
    supports_unicode_typing = True

    def __init__(self, conn: XConn) -> None:
        self.c = conn
        self.xkb = _Xkb()
        self._remapped: dict[int, int] = {}  # keycode -> keysym currently remapped
        self._load_keymap()

    def _load_keymap(self) -> None:
        d = self.c.d
        first = d.display.info.min_keycode
        count = d.display.info.max_keycode - first + 1
        self.keymap = xkeys.KeymapModel(first, [list(r) for r in d.get_keyboard_mapping(first, count)])
        self.spares = self.keymap.spare_keycodes(8)

    def _fake(self, etype: int, detail: int = 0, **kw: Any) -> None:
        xtest.fake_input(self.c.d, etype, detail, **kw)

    def move(self, x: int, y: int) -> None:
        with self.c.lock:
            self._fake(X.MotionNotify, 0, x=int(x), y=int(y))
            self.c.d.sync()

    def button(self, button: str, down: bool) -> None:
        b = _BUTTONS.get(button)
        if b is None:
            raise invalid(f"unknown mouse button {button!r}")
        with self.c.lock:
            self._fake(X.ButtonPress if down else X.ButtonRelease, b)
            self.c.d.sync()

    def wheel(self, dx: float, dy: float) -> None:
        with self.c.lock:
            for amount, neg, pos in ((dy, 4, 5), (dx, 6, 7)):
                n = int(round(abs(amount))) or (1 if amount else 0)
                btn = pos if amount > 0 else neg
                for _ in range(n):
                    self._fake(X.ButtonPress, btn)
                    self._fake(X.ButtonRelease, btn)
            self.c.d.sync()

    def _keycode_for_key(self, key: str) -> int:
        try:
            ks = xkeys.key_keysym(key)
        except KeyError:
            raise invalid(f"key {key!r} has no X11 keysym mapping") from None
        for cand in (ks, *xkeys.ALTERNATIVES.get(ks, ())):
            kc = self.keymap.find_any(cand)
            if kc:
                return kc
        # Not on the keyboard (e.g. a media key on a laptop layout): remap a spare key.
        return self._remap(ks)

    def key(self, key: str, down: bool) -> None:
        with self.c.lock:
            kc = self._keycode_for_key(key)
            self._fake(X.KeyPress if down else X.KeyRelease, kc)
            self.c.d.sync()

    def key_state(self, key: str) -> bool | None:
        try:
            kc = self._keycode_for_key(key)
        except DesktopError:
            return None
        with self.c.lock:
            keys = self.c.d.query_keymap()
        return bool(keys[kc // 8] & (1 << (kc % 8)))

    # ------------------------------------------------------------------ text
    def _remap(self, keysym: int) -> int:
        for kc, ks in self._remapped.items():
            if ks == keysym:
                return kc
        if not self.spares:
            raise DesktopError(ErrorCode.UNSUPPORTED, "no free keycode to type this character; use method='paste'")
        free = [k for k in self.spares if k not in self._remapped]
        kc = free[0] if free else next(iter(self._remapped))
        self.c.d.change_keyboard_mapping(kc, [(keysym, keysym, keysym, keysym)])
        self.c.d.sync()
        self._remapped.pop(kc, None)
        self._remapped[kc] = keysym
        self.keymap.set(kc, [keysym] * 4)
        time.sleep(0.05)  # let clients process MappingNotify before the key is used
        return kc

    def _restore_remaps(self) -> None:
        for kc in list(self._remapped):
            try:
                self.c.d.change_keyboard_mapping(kc, [(0, 0, 0, 0)])
            except Exception:
                log.debug("could not restore keycode %s", kc)
            self.keymap.set(kc, [0])
        self._remapped.clear()
        self.c.d.sync()

    def type_chars(self, text: str) -> None:
        with self.c.lock:
            group, caps = self.xkb.state()
            shift_kc = self.keymap.find_any(xkeys.SHIFT_L)
            caps_kc = self.keymap.find_any(xkeys.CAPS_LOCK)
            if caps and caps_kc:  # typed text must not be affected by Caps Lock
                self._fake(X.KeyPress, caps_kc)
                self._fake(X.KeyRelease, caps_kc)
            try:
                for kind, val, level in xkeys.plan_text(text, self.keymap, group):
                    kc = val if kind == "key" else self._remap(val)
                    use_shift = kind == "key" and level == 1 and shift_kc
                    if use_shift:
                        self._fake(X.KeyPress, shift_kc)
                    self._fake(X.KeyPress, kc)
                    self._fake(X.KeyRelease, kc)
                    if use_shift:
                        self._fake(X.KeyRelease, shift_kc)
                    self.c.d.sync()
            finally:
                if self._remapped:
                    time.sleep(0.03)
                    self._restore_remaps()
                if caps and caps_kc:
                    self._fake(X.KeyPress, caps_kc)
                    self._fake(X.KeyRelease, caps_kc)
                    self.c.d.sync()

    def tap_combo(self, modifiers: list[str], key: str | None) -> None:
        with self.c.lock:
            codes = [self._keycode_for_key(m) for m in modifiers]
            kc = self._keycode_for_key(key) if key else None
            try:
                for c in codes:
                    self._fake(X.KeyPress, c)
                if kc:
                    self._fake(X.KeyPress, kc)
                    self._fake(X.KeyRelease, kc)
            finally:
                for c in reversed(codes):
                    self._fake(X.KeyRelease, c)
                self.c.d.sync()
                if self._remapped:
                    time.sleep(0.03)
                    self._restore_remaps()


# =============================================================================================
# Windows (EWMH)
# =============================================================================================


def format_wid(wid: int) -> str:
    return f"x11:{wid:#x}"


def parse_wid(window_id: str) -> int:
    s = window_id.strip()
    if s.lower().startswith("x11:"):
        s = s[4:]
    try:
        return int(s, 0)
    except ValueError:
        raise DesktopError(ErrorCode.INVALID_ARGUMENT, f"malformed window_id {window_id!r}; expected 'x11:0x...'") from None


class X11Windows(WindowBackend):
    def __init__(self, conn: XConn) -> None:
        self.c = conn
        self._seen_pid: dict[int, int | None] = {}

    def _text_prop(self, w, name: str) -> str | None:
        v = self.c.prop(w, name)
        if v is None:
            return None
        if isinstance(v, bytes):
            return v.decode("utf-8", "replace")
        return str(v)

    def _toplevel(self, w) -> int:
        """The ancestor of w that is a direct child of the root (the WM frame)."""
        cur = w
        for _ in range(16):
            try:
                tree = cur.query_tree()
            except error.BadWindow:
                return cur.id
            if tree.parent == 0 or tree.parent.id == self.c.root.id:
                return cur.id
            cur = tree.parent
        return cur.id

    def _info(self, wid: int, z: int, active: int, current_desktop: int | None) -> WindowInfo | None:
        c = self.c
        w = c.window(wid)
        try:
            attrs = w.get_attributes()
            geo = w.get_geometry()
            pos = c.root.translate_coords(w, 0, 0)
        except (error.BadWindow, error.BadDrawable, error.BadMatch):
            return None
        title = self._text_prop(w, "_NET_WM_NAME") or (self._text_prop(w, "WM_NAME") or "")
        pidv = c.prop(w, "_NET_WM_PID")
        pid = int(pidv[0]) if pidv is not None and len(pidv) else None
        process = None
        if pid:
            try:
                with open(f"/proc/{pid}/comm", encoding="utf-8") as f:
                    process = f.read().strip()
            except OSError:
                pass
        cls = None
        try:
            wc = w.get_wm_class()
            cls = wc[1] if wc else None
        except Exception:
            pass
        x, y, width, height = int(pos.x), int(pos.y), int(geo.width), int(geo.height)
        fe = c.prop(w, "_NET_FRAME_EXTENTS")  # left, right, top, bottom (WM decorations)
        gtk = c.prop(w, "_GTK_FRAME_EXTENTS")  # client-side shadows inside the window
        if gtk is not None and len(gtk) == 4:
            x, y = x + int(gtk[0]), y + int(gtk[2])
            width, height = width - int(gtk[0]) - int(gtk[1]), height - int(gtk[2]) - int(gtk[3])
        elif fe is not None and len(fe) == 4:
            x, y = x - int(fe[0]), y - int(fe[2])
            width, height = width + int(fe[0]) + int(fe[1]), height + int(fe[2]) + int(fe[3])
        states = set(c.prop(w, "_NET_WM_STATE") or [])
        if c.atom("_NET_WM_STATE_HIDDEN") in states:
            state = "minimized"
        elif c.atom("_NET_WM_STATE_FULLSCREEN") in states:
            state = "fullscreen"
        elif {c.atom("_NET_WM_STATE_MAXIMIZED_VERT"), c.atom("_NET_WM_STATE_MAXIMIZED_HORZ")} <= states:
            state = "maximized"
        elif attrs.map_state != X.IsViewable:
            state = "hidden"
        else:
            state = "normal"
        types = set(c.prop(w, "_NET_WM_WINDOW_TYPE") or [])
        kind = "app"
        if c.atom("_NET_WM_WINDOW_TYPE_DESKTOP") in types:
            kind = "desktop"
        elif c.atom("_NET_WM_WINDOW_TYPE_DOCK") in types:
            kind = "shell"
        elif c.atom("_NET_WM_WINDOW_TYPE_DIALOG") in types:
            kind = "dialog"
        elif types & {c.atom(n) for n in ("_NET_WM_WINDOW_TYPE_MENU", "_NET_WM_WINDOW_TYPE_POPUP_MENU",
                                          "_NET_WM_WINDOW_TYPE_DROPDOWN_MENU", "_NET_WM_WINDOW_TYPE_TOOLTIP",
                                          "_NET_WM_WINDOW_TYPE_NOTIFICATION", "_NET_WM_WINDOW_TYPE_COMBO")}:
            kind = "popup"
        elif types & {c.atom("_NET_WM_WINDOW_TYPE_UTILITY"), c.atom("_NET_WM_WINDOW_TYPE_TOOLBAR")}:
            kind = "tool"
        desk = c.prop(w, "_NET_WM_DESKTOP")
        on_current = True
        if desk is not None and len(desk) and current_desktop is not None:
            dv = int(desk[0])
            on_current = dv in (current_desktop, 0xFFFFFFFF)
        self._seen_pid.setdefault(wid, pid)
        if len(self._seen_pid) > 20000:
            self._seen_pid.clear()
        return WindowInfo(
            id=format_wid(wid), handle=wid, title=title, rect=Rect(x, y, max(0, width), max(0, height)), pid=pid,
            process=process, class_name=cls, client_rect=Rect(int(pos.x), int(pos.y), int(geo.width), int(geo.height)),
            state=state, foreground=(wid == active), z=z, topmost=c.atom("_NET_WM_STATE_ABOVE") in states,
            responding=True, kind=kind, on_current_desktop=on_current,
        )

    def _active(self) -> int:
        v = self.c.prop(self.c.root, "_NET_ACTIVE_WINDOW")
        return int(v[0]) if v is not None and len(v) else 0

    def _current_desktop(self) -> int | None:
        v = self.c.prop(self.c.root, "_NET_CURRENT_DESKTOP")
        return int(v[0]) if v is not None and len(v) else None

    def list_windows(self, include_hidden: bool = False) -> list[WindowInfo]:
        c = self.c
        with c.lock:
            clients = list(c.prop(c.root, "_NET_CLIENT_LIST_STACKING") or c.prop(c.root, "_NET_CLIENT_LIST") or [])
            active = self._active()
            cur_desk = self._current_desktop()
            frame_to_client: dict[int, int] = {}
            for wid in clients:
                try:
                    frame_to_client[self._toplevel(c.window(int(wid)))] = int(wid)
                except Exception:
                    continue
            try:
                order = [ch.id for ch in c.root.query_tree().children][::-1]  # topmost first
            except error.BadWindow:
                order = []
            result: list[WindowInfo] = []
            seen: set[int] = set()
            z = 0
            for top in order:
                if top in frame_to_client:
                    wid = frame_to_client[top]
                    info = self._info(wid, z, active, cur_desk)
                    seen.add(wid)
                else:
                    # unmanaged override-redirect popups (menus, tooltips) can cover other windows
                    w = c.window(top)
                    try:
                        attrs = w.get_attributes()
                        if not attrs.override_redirect or attrs.map_state != X.IsViewable:
                            continue
                        geo = w.get_geometry()
                    except (error.BadWindow, error.BadDrawable):
                        continue
                    if geo.width <= 2 or geo.height <= 2:
                        continue
                    info = WindowInfo(id=format_wid(top), handle=top, title="", rect=Rect(geo.x, geo.y, geo.width, geo.height),
                                      kind="popup", z=z)
                if info is None:
                    continue
                if not include_hidden and info.state == "hidden":
                    continue
                if not include_hidden and not info.on_current_desktop:
                    continue
                result.append(info)
                z += 1
            for wid in reversed(clients):  # clients we could not place via the tree
                if int(wid) not in seen and int(wid) not in {w.handle for w in result}:
                    info = self._info(int(wid), z, active, cur_desk)
                    if info and (include_hidden or (info.state != "hidden" and info.on_current_desktop)):
                        result.append(info)
                        z += 1
            return result

    def foreground(self) -> WindowInfo | None:
        with self.c.lock:
            a = self._active()
            return self._info(a, 0, a, self._current_desktop()) if a else None

    def get(self, window_id: str) -> WindowInfo | None:
        wid = parse_wid(window_id)
        with self.c.lock:
            info = self._info(wid, 0, self._active(), self._current_desktop())
        if info is None:
            return None
        seen = self._seen_pid.get(wid)
        if seen is not None and info.pid is not None and seen != info.pid:
            return None
        for w in self.list_windows(include_hidden=True):
            if w.handle == wid:
                info.z = w.z
                break
        return info

    def _send(self, w, name: str, data: list[int]) -> None:
        c = self.c
        ev = xevent.ClientMessage(window=w, client_type=c.atom(name), data=(32, (data + [0] * 5)[:5]))
        c.root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        c.d.flush()

    def _wait(self, pred: Callable[[], bool], timeout: float = 1.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self.c.lock:
                if pred():
                    return True
            time.sleep(0.03)
        with self.c.lock:
            return pred()

    def activate(self, window: WindowInfo) -> bool:
        c = self.c
        with c.lock:
            w = c.window(window.handle)
            desk = c.prop(w, "_NET_WM_DESKTOP")
            cur = self._current_desktop()
            if desk is not None and len(desk) and cur is not None and int(desk[0]) not in (cur, 0xFFFFFFFF):
                self._send(c.root, "_NET_CURRENT_DESKTOP", [int(desk[0]), X.CurrentTime])
            self._send(w, "_NET_ACTIVE_WINDOW", [2, X.CurrentTime, self._active()])
        if self._wait(lambda: self._active() == window.handle, 1.0):
            return True
        with c.lock:  # fallback for WMs without EWMH activation
            try:
                w = c.window(window.handle)
                w.map()
                w.configure(stack_mode=X.Above)
                w.set_input_focus(X.RevertToParent, X.CurrentTime)
                c.d.sync()
            except error.XError:
                pass
        return self._wait(lambda: self._active() == window.handle, 0.5)

    def set_state(self, window: WindowInfo, state: str) -> None:
        c = self.c
        with c.lock:
            w = c.window(window.handle)
            mv, mh = c.atom("_NET_WM_STATE_MAXIMIZED_VERT"), c.atom("_NET_WM_STATE_MAXIMIZED_HORZ")
            if state == "minimize":
                self._send(w, "WM_CHANGE_STATE", [3])  # IconicState
            elif state == "maximize":
                self._send(w, "_NET_WM_STATE", [1, mv, mh, 2])
            elif state == "restore":
                self._send(w, "_NET_WM_STATE", [0, mv, mh, 2])
                if window.state == "minimized":
                    self._send(w, "_NET_ACTIVE_WINDOW", [2, X.CurrentTime, 0])
            else:
                raise invalid(f"unknown window state {state!r}")
        time.sleep(0.25)

    def set_bounds(self, window: WindowInfo, rect: Rect) -> None:
        c = self.c
        with c.lock:
            w = c.window(window.handle)
            if window.state == "maximized":
                mv, mh = c.atom("_NET_WM_STATE_MAXIMIZED_VERT"), c.atom("_NET_WM_STATE_MAXIMIZED_HORZ")
                self._send(w, "_NET_WM_STATE", [0, mv, mh, 2])
            fe = c.prop(w, "_NET_FRAME_EXTENTS")
            gtk = c.prop(w, "_GTK_FRAME_EXTENTS")
            x, y, width, height = rect.x, rect.y, rect.width, rect.height
            if gtk is not None and len(gtk) == 4:
                l, r, t, b = (int(v) for v in gtk)
                x, y, width, height = x - l, y - t, width + l + r, height + t + b
            elif fe is not None and len(fe) == 4:
                l, r, t, b = (int(v) for v in fe)
                width, height = width - l - r, height - t - b
            flags = 1 | (1 << 8) | (1 << 9) | (1 << 10) | (1 << 11) | (2 << 12)  # NorthWest gravity, x y w h, pager
            if c.atom("_NET_MOVERESIZE_WINDOW") in set(c.prop(c.root, "_NET_SUPPORTED") or []):
                self._send(w, "_NET_MOVERESIZE_WINDOW", [flags, x, y, max(1, width), max(1, height)])
            else:
                w.configure(x=x, y=y, width=max(1, width), height=max(1, height))
                c.d.sync()
        self._wait(lambda: (lambda i: i is not None and i.rect == rect)(self._info(window.handle, 0, 0, None)), 1.0)

    def close(self, window: WindowInfo) -> None:
        with self.c.lock:
            self._send(self.c.window(window.handle), "_NET_CLOSE_WINDOW", [X.CurrentTime, 2])


# =============================================================================================
# System
# =============================================================================================


class X11System(SystemBackend):
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def check_input_allowed(self, target: WindowInfo | None) -> None:
        if screen_locked():
            raise DesktopError(ErrorCode.SECURE_DESKTOP, "the screen is locked; only the user can unlock it")

    def launch(self, target: str, args: list[str], cwd: str | None) -> dict[str, Any]:
        return launch_linux(target, args, cwd)

    def start_hotkey(self, combo: str, callback: Callable[[], None]) -> tuple[bool, str]:
        parsed = parse_combo(combo, check=False)
        if not parsed.key:
            return False, "hotkey needs a non-modifier key"
        masks = {"ctrl": X.ControlMask, "shift": X.ShiftMask, "alt": X.Mod1Mask, "win": X.Mod4Mask}
        mods = 0
        for m in parsed.modifiers:
            mods |= masks[base_modifier(m)]
        try:
            d = display.Display()
        except Exception as exc:
            return False, f"cannot open X display for the hotkey: {exc}"
        root = d.screen().root
        try:
            ks = xkeys.key_keysym(parsed.key)
        except KeyError:
            return False, f"unsupported hotkey key {parsed.key!r}"
        kc = d.keysym_to_keycode(ks)
        if not kc:
            return False, f"key {parsed.key!r} is not on this keyboard"
        catcher = error.CatchError(error.BadAccess)
        for extra in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):  # Caps/NumLock variants
            root.grab_key(kc, mods | extra, True, X.GrabModeAsync, X.GrabModeAsync, onerror=catcher)
        d.sync()
        if catcher.get_error():
            d.close()
            return False, f"hotkey {combo} is already grabbed by another program"

        def loop() -> None:
            fd = d.fileno()
            while not self._stop.is_set():
                r, _, _ = select.select([fd], [], [], 0.25)
                while d.pending_events():
                    ev = d.next_event()
                    if ev.type == X.KeyPress and ev.detail == kc:
                        try:
                            callback()
                        except Exception:
                            log.exception("emergency stop callback failed")
            try:
                root.ungrab_key(kc, X.AnyModifier)
                d.close()
            except Exception:
                pass

        self._thread = threading.Thread(target=loop, name="estop-hotkey-x11", daemon=True)
        self._thread.start()
        return True, f"emergency stop hotkey {combo} grabbed on X11"

    def stop_hotkey(self) -> None:
        self._stop.set()

    def session_info(self) -> dict[str, Any]:
        return {
            "session": "x11",
            "display": os.environ.get("DISPLAY"),
            "desktop": os.environ.get("XDG_CURRENT_DESKTOP"),
        }
