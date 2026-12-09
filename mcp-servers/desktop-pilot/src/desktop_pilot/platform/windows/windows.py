"""Top-level window enumeration and management on Windows."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes as wt

from ...errors import DesktopError, ErrorCode
from ...geometry import Rect
from ..base import WindowBackend, WindowInfo
from . import win32 as w

log = logging.getLogger(__name__)

ShowWindowAsync = w._proto(w.user32, "ShowWindowAsync", wt.BOOL, wt.HWND, ctypes.c_int)
SWP_ASYNCWINDOWPOS = 0x4000

_SHADOW_CLASSES = ("SysShadow",)
_DESKTOP_CLASSES = ("Progman", "WorkerW")
_SHELL_CLASSES = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")
_IGNORED_CLASSES = ("tooltips_class32", "IME", "MSCTFIME UI", "SysShadow", "ForegroundStaging")


def format_window_id(hwnd: int) -> str:
    return f"win:{hwnd:#x}"


def parse_window_id(window_id: str) -> int:
    s = window_id.strip()
    if s.lower().startswith("win:"):
        s = s[4:]
    try:
        return int(s, 0)
    except ValueError:
        raise DesktopError(ErrorCode.INVALID_ARGUMENT, f"malformed window_id {window_id!r}; expected 'win:0x...'") from None


class WindowsWindows(WindowBackend):
    def __init__(self) -> None:
        self._seen_pid: dict[int, int] = {}
        self._lock = threading.Lock()

    # --------------------------------------------------------------------------- enumeration
    def _enum_hwnds(self) -> list[int]:
        hwnds: list[int] = []

        @w.WNDENUMPROC
        def _cb(hwnd, lparam):  # noqa: ANN001
            hwnds.append(hwnd)
            return True

        w.EnumWindows(_cb, 0)
        return hwnds

    def _info(self, hwnd: int, z: int, fg: int | None, monitors_cache: dict | None = None) -> WindowInfo | None:
        if not w.IsWindow(hwnd):
            return None
        style = w.GetWindowLongPtrW(hwnd, w.GWL_STYLE) & 0xFFFFFFFF
        exstyle = w.GetWindowLongPtrW(hwnd, w.GWL_EXSTYLE) & 0xFFFFFFFF
        visible = bool(w.IsWindowVisible(hwnd))
        cls = w.class_name(hwnd)
        title = w.window_text(hwnd)
        fr = w.frame_rect(hwnd) or (0, 0, 0, 0)
        rect = Rect.from_ltrb(*fr)
        pid, _tid = w.window_pid_tid(hwnd)
        proc, elevated = w.process_info(pid) if pid else (None, None)
        with self._lock:
            if len(self._seen_pid) > 20000:
                self._seen_pid.clear()
            self._seen_pid.setdefault(hwnd, pid)
            if self._seen_pid[hwnd] != pid:
                self._seen_pid[hwnd] = pid
        if w.IsIconic(hwnd):
            state = "minimized"
            nr = w.normal_rect(hwnd)
            if nr:
                rect = Rect.from_ltrb(*nr)  # where it will appear when restored
        elif not visible:
            state = "hidden"
        elif w.IsZoomed(hwnd):
            state = "maximized"
        else:
            state = "normal"
        if cls in _DESKTOP_CLASSES:
            kind = "desktop"
        elif cls in _SHELL_CLASSES:
            kind = "shell"
        elif cls == "#32768":
            kind = "popup"
        elif cls == "#32770":
            kind = "dialog"
        elif exstyle & w.WS_EX_TOOLWINDOW:
            kind = "tool"
        elif (style & w.WS_POPUP) and not (style & w.WS_CAPTION) and w.GetWindow(hwnd, w.GW_OWNER):
            kind = "popup"
        else:
            kind = "app"
        cr = w.client_rect_screen(hwnd)
        mon = w.MonitorFromWindow(hwnd, w.MONITOR_DEFAULTTONEAREST)
        dpi = w.GetDpiForWindow(hwnd) if w.GetDpiForWindow else None
        info = WindowInfo(
            id=format_window_id(hwnd),
            handle=hwnd,
            title=title,
            rect=rect,
            pid=pid or None,
            process=proc,
            class_name=cls,
            client_rect=Rect.from_ltrb(*cr) if cr else None,
            state=state,
            foreground=(fg == hwnd),
            z=z,
            topmost=bool(exstyle & w.WS_EX_TOPMOST),
            elevated=elevated,
            responding=not bool(w.IsHungAppWindow(hwnd)),
            monitor=None,
            dpi=int(dpi) if dpi else None,
            kind=kind,
            on_current_desktop=not w.is_cloaked(hwnd),
        )
        info._hmonitor = mon  # type: ignore[attr-defined]
        info._exstyle = exstyle  # type: ignore[attr-defined]
        if state == "normal" and kind == "app" and not (style & w.WS_CAPTION) and mon:
            mi = w.MONITORINFOEXW()
            mi.cbSize = ctypes.sizeof(mi)
            if w.GetMonitorInfoW(mon, ctypes.byref(mi)):
                m = mi.rcMonitor
                if (rect.x, rect.y, rect.right, rect.bottom) == (m.left, m.top, m.right, m.bottom):
                    info.state = "fullscreen"
        return info

    def list_windows(self, include_hidden: bool = False) -> list[WindowInfo]:
        fg = w.GetForegroundWindow()
        out: list[WindowInfo] = []
        z = 0
        for hwnd in self._enum_hwnds():
            if not include_hidden and not w.IsWindowVisible(hwnd):
                continue
            exstyle = w.GetWindowLongPtrW(hwnd, w.GWL_EXSTYLE) & 0xFFFFFFFF
            cls = w.class_name(hwnd)
            if cls in _IGNORED_CLASSES or "GlowWindow" in cls:
                continue
            if exstyle & w.WS_EX_TRANSPARENT and not include_hidden:
                continue  # click-through overlays
            if not include_hidden and w.is_cloaked(hwnd):
                continue  # other virtual desktop / suspended UWP frame
            info = self._info(hwnd, z, fg)
            if info is None:
                continue
            if info.rect.empty and info.state not in ("minimized", "hidden"):
                continue
            out.append(info)
            z += 1
        self._mark_click_through(out)
        return out

    def _mark_click_through(self, wins: list[WindowInfo]) -> None:
        """Layered windows can be partly/fully click-through (overlays such as GeForce Overlay).
        Probe them with WindowFromPoint: if clicks provably fall through to windows *below*,
        exclude them from hit-testing."""
        z_of = {win.handle: win.z for win in wins}
        for win in wins:
            ex = getattr(win, "_exstyle", 0)
            if not (ex & w.WS_EX_LAYERED) or win.state in ("minimized", "hidden") or win.rect.empty:
                continue
            r = win.rect
            probes = [
                (r.x + r.width // 2, r.y + r.height // 2),
                (r.x + r.width // 4, r.y + r.height // 4),
                (r.x + 3 * r.width // 4, r.y + r.height // 4),
                (r.x + r.width // 4, r.y + 3 * r.height // 4),
                (r.x + 3 * r.width // 4, r.y + 3 * r.height // 4),
            ]
            hit = passed_through = False
            for px, py in probes:
                h = w.WindowFromPoint(w.POINT(px, py))
                root = w.GetAncestor(h, w.GA_ROOT) if h else None
                if root == win.handle:
                    hit = True
                    break
                if root and z_of.get(root, 10**6) > win.z:
                    passed_through = True
            if not hit and passed_through:
                win.click_through = True

    def foreground(self) -> WindowInfo | None:
        fg = w.GetForegroundWindow()
        if not fg:
            return None
        return self._info(fg, 0, fg)

    def foreground_handle(self) -> int | None:
        return w.GetForegroundWindow() or None

    def same_task(self, handle: int, original: int) -> bool:
        # A dialog or popup is owned by the window that opened it: both lead to the same root
        # owner. Another program's window (or the Alt+Tab switcher) does not.
        if handle == original:
            return True
        return bool(handle) and w.GetAncestor(handle, w.GA_ROOTOWNER) == w.GetAncestor(original, w.GA_ROOTOWNER)

    def get(self, window_id: str) -> WindowInfo | None:
        hwnd = parse_window_id(window_id)
        if not w.IsWindow(hwnd):
            return None
        pid, _ = w.window_pid_tid(hwnd)
        with self._lock:
            seen = self._seen_pid.get(hwnd)
        if seen is not None and seen != pid:
            return None  # handle was reused by another process
        fg = w.GetForegroundWindow()
        # Find its z-order position cheaply.
        z = 0
        for i, h in enumerate(self._enum_hwnds()):
            if h == hwnd:
                z = i
                break
        return self._info(hwnd, z, fg)

    def is_hit_testable(self, window: WindowInfo) -> bool:
        return (
            window.state not in ("minimized", "hidden")
            and window.on_current_desktop
            and not window.click_through
            and not (getattr(window, "_exstyle", 0) & w.WS_EX_TRANSPARENT)
        )

    # ------------------------------------------------------------------------------ actions
    def _wait(self, predicate, timeout: float = 1.0, interval: float = 0.03) -> bool:
        end = time.monotonic() + timeout
        while True:
            if predicate():
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(interval)

    def activate(self, window: WindowInfo) -> bool:
        hwnd = window.handle
        if not w.IsWindow(hwnd):
            raise DesktopError(ErrorCode.WINDOW_NOT_FOUND, "window no longer exists", details={"window_id": window.id})
        if w.IsIconic(hwnd):
            ShowWindowAsync(hwnd, w.SW_RESTORE)
            self._wait(lambda: not w.IsIconic(hwnd), 1.5)

        def is_fg() -> bool:
            return w.GetForegroundWindow() == hwnd

        if is_fg():
            return True
        # 1) Plain request, preceded by an empty mouse input so that *we* are "the process that
        #    received the last input event" (otherwise Windows' foreground lock may refuse).
        from .input import _mouse_input, _send

        try:
            _send([_mouse_input(0)])
        except DesktopError:
            pass
        w.SetForegroundWindow(hwnd)
        if self._wait(is_fg, 0.4):
            return True
        # 2) Attach to the current foreground thread's input queue.
        fg = w.GetForegroundWindow()
        our_tid = w.GetCurrentThreadId()
        fg_tid = w.window_pid_tid(fg)[1] if fg else 0
        target_tid = w.window_pid_tid(hwnd)[1]
        attached: list[int] = []
        try:
            for tid in {fg_tid, target_tid}:
                if tid and tid != our_tid and w.AttachThreadInput(our_tid, tid, True):
                    attached.append(tid)
            w.BringWindowToTop(hwnd)
            w.SetForegroundWindow(hwnd)
        finally:
            for tid in attached:
                w.AttachThreadInput(our_tid, tid, False)
        if self._wait(is_fg, 0.5):
            return True
        # 3) Last resort: restore/show again (some apps hide/restore their frame) and retry.
        ShowWindowAsync(hwnd, w.SW_SHOW)
        w.SetForegroundWindow(hwnd)
        return self._wait(is_fg, 0.5)

    def set_state(self, window: WindowInfo, state: str) -> None:
        cmd = {"minimize": w.SW_MINIMIZE, "maximize": w.SW_MAXIMIZE, "restore": w.SW_RESTORE}.get(state)
        if cmd is None:
            raise DesktopError(ErrorCode.INVALID_ARGUMENT, f"unknown window state {state!r}")
        if not ShowWindowAsync(window.handle, cmd) and not w.IsWindow(window.handle):
            raise DesktopError(ErrorCode.WINDOW_NOT_FOUND, "window no longer exists")
        hwnd = window.handle
        checks = {
            "minimize": lambda: bool(w.IsIconic(hwnd)),
            "maximize": lambda: bool(w.IsZoomed(hwnd)),
            "restore": lambda: not w.IsIconic(hwnd) and not w.IsZoomed(hwnd),
        }
        self._wait(checks[state], 1.5)

    def set_bounds(self, window: WindowInfo, rect: Rect) -> None:
        hwnd = window.handle
        if w.IsIconic(hwnd) or w.IsZoomed(hwnd):
            ShowWindowAsync(hwnd, w.SW_RESTORE)
            self._wait(lambda: not w.IsIconic(hwnd) and not w.IsZoomed(hwnd), 1.5)
        wr = w.window_rect(hwnd)
        fr = w.frame_rect(hwnd)
        if not wr or not fr:
            raise DesktopError(ErrorCode.WINDOW_NOT_FOUND, "window no longer exists")
        # Compensate the invisible borders so the *visible* frame lands on rect.
        dl, dt = fr[0] - wr[0], fr[1] - wr[1]
        dr, db = wr[2] - fr[2], wr[3] - fr[3]
        x, y = rect.x - dl, rect.y - dt
        cw, ch = rect.width + dl + dr, rect.height + dt + db
        ok = w.SetWindowPos(hwnd, None, x, y, cw, ch, w.SWP_NOZORDER | w.SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS)
        if not ok:
            raise DesktopError(
                ErrorCode.PERMISSION_DENIED if ctypes.get_last_error() == w.ERROR_ACCESS_DENIED else ErrorCode.INPUT_FAILED,
                "SetWindowPos failed",
                details={"winerror": ctypes.get_last_error()},
            )

        def done() -> bool:
            cur = w.frame_rect(hwnd)
            return bool(cur) and Rect.from_ltrb(*cur) == rect

        self._wait(done, 1.0)

    def close(self, window: WindowInfo) -> None:
        if not w.PostMessageW(window.handle, w.WM_CLOSE, 0, 0):
            if not w.IsWindow(window.handle):
                raise DesktopError(ErrorCode.WINDOW_NOT_FOUND, "window no longer exists")
            raise DesktopError(
                ErrorCode.PERMISSION_DENIED,
                "could not post WM_CLOSE to the window (higher-privileged process?)",
                details={"winerror": ctypes.get_last_error()},
            )

    def window_at(self, x: int, y: int, windows: list[WindowInfo] | None = None) -> WindowInfo | None:
        wins = windows if windows is not None else self.list_windows()
        for win in wins:
            if self.is_hit_testable(win) and win.rect.contains(x, y):
                return win
        return None
