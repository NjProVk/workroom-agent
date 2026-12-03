"""Monitors and screen capture on Windows (mss/GDI for the screen, PrintWindow for covered windows)."""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes as wt

import mss
from PIL import Image

from ...errors import DesktopError, ErrorCode
from ...geometry import Rect
from ..base import MonitorInfo, ScreenBackend, WindowInfo
from . import win32 as w


class WindowsScreen(ScreenBackend):
    def __init__(self) -> None:
        self._tls = threading.local()

    # ---------------------------------------------------------------------------------- monitors
    def monitors(self) -> list[MonitorInfo]:
        handles: list[int] = []

        @w.MONITORENUMPROC
        def _cb(hmon, hdc, lprect, lparam):  # noqa: ANN001
            handles.append(hmon)
            return True

        w.EnumDisplayMonitors(None, None, _cb, 0)
        result: list[MonitorInfo] = []
        for hmon in handles:
            mi = w.MONITORINFOEXW()
            mi.cbSize = ctypes.sizeof(mi)
            if not w.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                continue
            dpi = 96
            if w.GetDpiForMonitor is not None:
                dx, dy = wt.UINT(), wt.UINT()
                if w.GetDpiForMonitor(hmon, w.MDT_EFFECTIVE_DPI, ctypes.byref(dx), ctypes.byref(dy)) == 0:
                    dpi = int(dx.value)
            rm, rw = mi.rcMonitor, mi.rcWork
            result.append(
                MonitorInfo(
                    index=0,
                    name=mi.szDevice,
                    bounds=Rect.from_ltrb(rm.left, rm.top, rm.right, rm.bottom),
                    work_area=Rect.from_ltrb(rw.left, rw.top, rw.right, rw.bottom),
                    primary=bool(mi.dwFlags & w.MONITORINFOF_PRIMARY),
                    dpi=dpi,
                    scale=dpi / 96.0,
                )
            )
        # Stable order: primary first, then left-to-right, top-to-bottom.
        result.sort(key=lambda m: (not m.primary, m.bounds.x, m.bounds.y))
        for i, m in enumerate(result):
            m.index = i
        return result

    # ----------------------------------------------------------------------------------- capture
    def _sct(self) -> "mss.MSS":
        sct = getattr(self._tls, "sct", None)
        if sct is None:
            sct = mss.MSS()
            self._tls.sct = sct
        return sct

    def capture(self, rect: Rect) -> Image.Image:
        if rect.empty:
            raise DesktopError(ErrorCode.INVALID_ARGUMENT, "capture region is empty")
        try:
            shot = self._sct().grab({"left": rect.x, "top": rect.y, "width": rect.width, "height": rect.height})
        except Exception as exc:  # mss raises ScreenShotError
            desk = w.input_desktop_name()
            if desk is None or (desk and desk.lower() != "default"):
                raise DesktopError(
                    ErrorCode.SECURE_DESKTOP,
                    "the screen cannot be captured while a secure desktop (UAC prompt / lock screen) is active",
                    details={"desktop": desk},
                ) from exc
            # Recreate the GDI context (it can go stale after display changes) and retry once.
            self._tls.sct = None
            try:
                shot = self._sct().grab(
                    {"left": rect.x, "top": rect.y, "width": rect.width, "height": rect.height}
                )
            except Exception as exc2:
                raise DesktopError(ErrorCode.CAPTURE_FAILED, f"screen capture failed: {exc2}") from exc2
        return Image.frombytes("RGB", (shot.width, shot.height), shot.bgra, "raw", "BGRX")

    def capture_window_content(self, window: WindowInfo) -> Image.Image:
        """PrintWindow(PW_RENDERFULLCONTENT): works for covered windows (not minimized ones)."""
        hwnd = window.handle
        if w.IsIconic(hwnd):
            raise DesktopError(ErrorCode.CAPTURE_FAILED, "window is minimized; restore it first")
        wr = w.window_rect(hwnd)
        fr = w.frame_rect(hwnd)
        if not wr or not fr:
            raise DesktopError(ErrorCode.WINDOW_NOT_FOUND, "window disappeared")
        width, height = wr[2] - wr[0], wr[3] - wr[1]
        if width <= 0 or height <= 0:
            raise DesktopError(ErrorCode.CAPTURE_FAILED, "window has no size")
        hdc_screen = w.GetDC(None)
        mem = w.CreateCompatibleDC(hdc_screen)
        bmp = w.CreateCompatibleBitmap(hdc_screen, width, height)
        old = w.SelectObject(mem, bmp)
        try:
            ok = w.PrintWindow(hwnd, mem, w.PW_RENDERFULLCONTENT)
            if not ok:
                raise DesktopError(ErrorCode.CAPTURE_FAILED, "PrintWindow failed for this window")
            bmi = w.BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(w.BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = width
            bmi.bmiHeader.biHeight = -height  # top-down
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = w.BI_RGB
            buf = ctypes.create_string_buffer(width * height * 4)
            lines = w.GetDIBits(mem, bmp, 0, height, buf, ctypes.byref(bmi), w.DIB_RGB_COLORS)
            if lines != height:
                raise DesktopError(ErrorCode.CAPTURE_FAILED, "GetDIBits failed")
            img = Image.frombuffer("RGB", (width, height), buf.raw, "raw", "BGRX", 0, 1)
        finally:
            w.SelectObject(mem, old)
            w.DeleteObject(bmp)
            w.DeleteDC(mem)
            w.ReleaseDC(None, hdc_screen)
        # Crop the invisible resize borders so the image matches window.rect exactly.
        left, top = fr[0] - wr[0], fr[1] - wr[1]
        return img.crop((left, top, left + (fr[2] - fr[0]), top + (fr[3] - fr[1])))

    def cursor_position(self) -> tuple[int, int]:
        pt = w.POINT()
        if not w.GetCursorPos(ctypes.byref(pt)):
            raise DesktopError(ErrorCode.SECURE_DESKTOP, "cursor position unavailable (secure desktop?)")
        return pt.x, pt.y
