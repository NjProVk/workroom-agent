"""Thin ctypes bindings for the Win32 APIs we need (no pywin32 dependency)."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
try:
    shcore = ctypes.WinDLL("shcore")
except OSError:  # pragma: no cover - Windows 7
    shcore = None

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t
HRESULT = ctypes.c_long

# --------------------------------------------------------------------------------------------
# Structures
# --------------------------------------------------------------------------------------------


class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wt.DWORD),
        ("szDevice", wt.WCHAR * 32),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wt.HWND),
        ("message", wt.UINT),
        ("wParam", wt.WPARAM),
        ("lParam", wt.LPARAM),
        ("time", wt.DWORD),
        ("pt", POINT),
        ("lPrivate", wt.DWORD),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", wt.UINT),
        ("flags", wt.UINT),
        ("showCmd", wt.UINT),
        ("ptMinPosition", POINT),
        ("ptMaxPosition", POINT),
        ("rcNormalPosition", RECT),
    ]


class TOKEN_ELEVATION(ctypes.Structure):
    _fields_ = [("TokenIsElevated", wt.DWORD)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("flags", wt.DWORD),
        ("hwndActive", wt.HWND),
        ("hwndFocus", wt.HWND),
        ("hwndCapture", wt.HWND),
        ("hwndMenuOwner", wt.HWND),
        ("hwndMoveSize", wt.HWND),
        ("hwndCaret", wt.HWND),
        ("rcCaret", RECT),
    ]


# sanity: SendInput requires the exact native size
assert ctypes.sizeof(INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)

# --------------------------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------------------------

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x0020, 0x0040
MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP = 0x0080, 0x0100
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x0800, 0x1000
MOUSEEVENTF_VIRTUALDESK, MOUSEEVENTF_ABSOLUTE = 0x4000, 0x8000
XBUTTON1, XBUTTON2 = 0x0001, 0x0002
WHEEL_DELTA = 120

KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x4, 0x8
MAPVK_VK_TO_VSC_EX = 4

SM_CXSCREEN, SM_CYSCREEN = 0, 1
SM_SWAPBUTTON = 23
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_VISIBLE, WS_MINIMIZE, WS_MAXIMIZE, WS_CAPTION, WS_POPUP, WS_CHILD, WS_DISABLED = (
    0x10000000, 0x20000000, 0x01000000, 0x00C00000, 0x80000000, 0x40000000, 0x08000000)
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT, WS_EX_LAYERED, WS_EX_NOACTIVATE, WS_EX_APPWINDOW = (
    0x8, 0x80, 0x20, 0x80000, 0x08000000, 0x40000)

GA_ROOT, GA_ROOTOWNER = 2, 3
GW_OWNER = 4

SW_MINIMIZE, SW_MAXIMIZE, SW_RESTORE, SW_SHOW, SW_SHOWNOACTIVATE = 6, 3, 9, 5, 4
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x4, 0x10, 0x40
HWND_TOP = 0
WM_CLOSE, WM_QUIT, WM_HOTKEY, WM_NULL = 0x0010, 0x0012, 0x0312, 0x0000
SMTO_ABORTIFHUNG = 0x0002

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14

MONITOR_DEFAULTTONULL, MONITOR_DEFAULTTONEAREST = 0, 2
MONITORINFOF_PRIMARY = 1
MDT_EFFECTIVE_DPI = 0

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TokenElevation = 20
ERROR_ACCESS_DENIED = 5

DESKTOP_READOBJECTS = 0x0001
UOI_NAME = 2

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
HWND_MESSAGE = wt.HWND(-3)

PW_RENDERFULLCONTENT = 0x00000002
DIB_RGB_COLORS, BI_RGB = 0, 0
SRCCOPY, CAPTUREBLT = 0x00CC0020, 0x40000000

DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4

MB_OK, MB_ICONHAND, MB_ICONASTERISK = 0x0, 0x10, 0x40

INJECTED_TAG = 0x44504C54  # 'DPLT' – tags our own SendInput events (dwExtraInfo)

# --------------------------------------------------------------------------------------------
# Function prototypes
# --------------------------------------------------------------------------------------------

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(RECT), wt.LPARAM)


def _proto(dll, name, restype, *argtypes):
    fn = getattr(dll, name)
    fn.restype = restype
    fn.argtypes = list(argtypes)
    return fn


SendInput = _proto(user32, "SendInput", wt.UINT, wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
GetCursorPos = _proto(user32, "GetCursorPos", wt.BOOL, ctypes.POINTER(POINT))
SetCursorPos = _proto(user32, "SetCursorPos", wt.BOOL, ctypes.c_int, ctypes.c_int)
GetSystemMetrics = _proto(user32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
MapVirtualKeyW = _proto(user32, "MapVirtualKeyW", wt.UINT, wt.UINT, wt.UINT)
GetAsyncKeyState = _proto(user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
GetKeyState = _proto(user32, "GetKeyState", ctypes.c_short, ctypes.c_int)
GetDoubleClickTime = _proto(user32, "GetDoubleClickTime", wt.UINT)

EnumWindows = _proto(user32, "EnumWindows", wt.BOOL, WNDENUMPROC, wt.LPARAM)
GetWindowTextLengthW = _proto(user32, "GetWindowTextLengthW", ctypes.c_int, wt.HWND)
GetWindowTextW = _proto(user32, "GetWindowTextW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
GetClassNameW = _proto(user32, "GetClassNameW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
IsWindow = _proto(user32, "IsWindow", wt.BOOL, wt.HWND)
IsWindowVisible = _proto(user32, "IsWindowVisible", wt.BOOL, wt.HWND)
IsIconic = _proto(user32, "IsIconic", wt.BOOL, wt.HWND)
IsZoomed = _proto(user32, "IsZoomed", wt.BOOL, wt.HWND)
IsHungAppWindow = _proto(user32, "IsHungAppWindow", wt.BOOL, wt.HWND)
GetWindowRect = _proto(user32, "GetWindowRect", wt.BOOL, wt.HWND, ctypes.POINTER(RECT))
GetClientRect = _proto(user32, "GetClientRect", wt.BOOL, wt.HWND, ctypes.POINTER(RECT))
ClientToScreen = _proto(user32, "ClientToScreen", wt.BOOL, wt.HWND, ctypes.POINTER(POINT))
GetWindowThreadProcessId = _proto(user32, "GetWindowThreadProcessId", wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
GetForegroundWindow = _proto(user32, "GetForegroundWindow", wt.HWND)
SetForegroundWindow = _proto(user32, "SetForegroundWindow", wt.BOOL, wt.HWND)
BringWindowToTop = _proto(user32, "BringWindowToTop", wt.BOOL, wt.HWND)
SetFocus = _proto(user32, "SetFocus", wt.HWND, wt.HWND)
SetActiveWindow = _proto(user32, "SetActiveWindow", wt.HWND, wt.HWND)
ShowWindow = _proto(user32, "ShowWindow", wt.BOOL, wt.HWND, ctypes.c_int)
SetWindowPos = _proto(user32, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)
PostMessageW = _proto(user32, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
SendMessageTimeoutW = _proto(user32, "SendMessageTimeoutW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.POINTER(ULONG_PTR))
GetWindow = _proto(user32, "GetWindow", wt.HWND, wt.HWND, wt.UINT)
GetAncestor = _proto(user32, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
WindowFromPoint = _proto(user32, "WindowFromPoint", wt.HWND, POINT)
AttachThreadInput = _proto(user32, "AttachThreadInput", wt.BOOL, wt.DWORD, wt.DWORD, wt.BOOL)
AllowSetForegroundWindow = _proto(user32, "AllowSetForegroundWindow", wt.BOOL, wt.DWORD)
GetWindowPlacement = _proto(user32, "GetWindowPlacement", wt.BOOL, wt.HWND, ctypes.POINTER(WINDOWPLACEMENT))
GetGUIThreadInfo = _proto(user32, "GetGUIThreadInfo", wt.BOOL, wt.DWORD, ctypes.POINTER(GUITHREADINFO))
if ctypes.sizeof(ctypes.c_void_p) == 8:
    GetWindowLongPtrW = _proto(user32, "GetWindowLongPtrW", ctypes.c_ssize_t, wt.HWND, ctypes.c_int)
else:  # pragma: no cover
    GetWindowLongPtrW = _proto(user32, "GetWindowLongW", ctypes.c_long, wt.HWND, ctypes.c_int)

EnumDisplayMonitors = _proto(user32, "EnumDisplayMonitors", wt.BOOL, wt.HDC, ctypes.POINTER(RECT), MONITORENUMPROC, wt.LPARAM)
GetMonitorInfoW = _proto(user32, "GetMonitorInfoW", wt.BOOL, wt.HMONITOR, ctypes.POINTER(MONITORINFOEXW))
MonitorFromPoint = _proto(user32, "MonitorFromPoint", wt.HMONITOR, POINT, wt.DWORD)
MonitorFromWindow = _proto(user32, "MonitorFromWindow", wt.HMONITOR, wt.HWND, wt.DWORD)
try:
    GetDpiForWindow = _proto(user32, "GetDpiForWindow", wt.UINT, wt.HWND)
except AttributeError:  # pragma: no cover
    GetDpiForWindow = None
try:
    SetProcessDpiAwarenessContext = _proto(user32, "SetProcessDpiAwarenessContext", wt.BOOL, ctypes.c_void_p)
    GetThreadDpiAwarenessContext = _proto(user32, "GetThreadDpiAwarenessContext", ctypes.c_void_p)
    GetAwarenessFromDpiAwarenessContext = _proto(user32, "GetAwarenessFromDpiAwarenessContext", ctypes.c_int, ctypes.c_void_p)
    AreDpiAwarenessContextsEqual = _proto(user32, "AreDpiAwarenessContextsEqual", wt.BOOL, ctypes.c_void_p, ctypes.c_void_p)
except AttributeError:  # pragma: no cover
    SetProcessDpiAwarenessContext = None
    GetThreadDpiAwarenessContext = None
    GetAwarenessFromDpiAwarenessContext = None
    AreDpiAwarenessContextsEqual = None
if shcore is not None:
    GetDpiForMonitor = _proto(shcore, "GetDpiForMonitor", HRESULT, wt.HMONITOR, ctypes.c_int, ctypes.POINTER(wt.UINT), ctypes.POINTER(wt.UINT))
    SetProcessDpiAwareness = _proto(shcore, "SetProcessDpiAwareness", HRESULT, ctypes.c_int)
else:  # pragma: no cover
    GetDpiForMonitor = None
    SetProcessDpiAwareness = None

RegisterHotKey = _proto(user32, "RegisterHotKey", wt.BOOL, wt.HWND, ctypes.c_int, wt.UINT, wt.UINT)
UnregisterHotKey = _proto(user32, "UnregisterHotKey", wt.BOOL, wt.HWND, ctypes.c_int)
GetMessageW = _proto(user32, "GetMessageW", wt.BOOL, ctypes.POINTER(MSG), wt.HWND, wt.UINT, wt.UINT)
PeekMessageW = _proto(user32, "PeekMessageW", wt.BOOL, ctypes.POINTER(MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT)
TranslateMessage = _proto(user32, "TranslateMessage", wt.BOOL, ctypes.POINTER(MSG))
DispatchMessageW = _proto(user32, "DispatchMessageW", LRESULT, ctypes.POINTER(MSG))
PostThreadMessageW = _proto(user32, "PostThreadMessageW", wt.BOOL, wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
MessageBeep = _proto(user32, "MessageBeep", wt.BOOL, wt.UINT)

OpenInputDesktop = _proto(user32, "OpenInputDesktop", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
CloseDesktop = _proto(user32, "CloseDesktop", wt.BOOL, wt.HANDLE)
GetUserObjectInformationW = _proto(user32, "GetUserObjectInformationW", wt.BOOL, wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD))

OpenClipboard = _proto(user32, "OpenClipboard", wt.BOOL, wt.HWND)
CloseClipboard = _proto(user32, "CloseClipboard", wt.BOOL)
EmptyClipboard = _proto(user32, "EmptyClipboard", wt.BOOL)
EnumClipboardFormats = _proto(user32, "EnumClipboardFormats", wt.UINT, wt.UINT)
GetClipboardData = _proto(user32, "GetClipboardData", wt.HANDLE, wt.UINT)
SetClipboardData = _proto(user32, "SetClipboardData", wt.HANDLE, wt.UINT, wt.HANDLE)
RegisterClipboardFormatW = _proto(user32, "RegisterClipboardFormatW", wt.UINT, wt.LPCWSTR)
GetClipboardFormatNameW = _proto(user32, "GetClipboardFormatNameW", ctypes.c_int, wt.UINT, wt.LPWSTR, ctypes.c_int)
GetClipboardSequenceNumber = _proto(user32, "GetClipboardSequenceNumber", wt.DWORD)
IsClipboardFormatAvailable = _proto(user32, "IsClipboardFormatAvailable", wt.BOOL, wt.UINT)
CreateWindowExW = _proto(user32, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
DestroyWindow = _proto(user32, "DestroyWindow", wt.BOOL, wt.HWND)

GetDC = _proto(user32, "GetDC", wt.HDC, wt.HWND)
GetWindowDC = _proto(user32, "GetWindowDC", wt.HDC, wt.HWND)
ReleaseDC = _proto(user32, "ReleaseDC", ctypes.c_int, wt.HWND, wt.HDC)
PrintWindow = _proto(user32, "PrintWindow", wt.BOOL, wt.HWND, wt.HDC, wt.UINT)
CreateCompatibleDC = _proto(gdi32, "CreateCompatibleDC", wt.HDC, wt.HDC)
CreateCompatibleBitmap = _proto(gdi32, "CreateCompatibleBitmap", wt.HBITMAP, wt.HDC, ctypes.c_int, ctypes.c_int)
SelectObject = _proto(gdi32, "SelectObject", wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ)
DeleteObject = _proto(gdi32, "DeleteObject", wt.BOOL, wt.HGDIOBJ)
DeleteDC = _proto(gdi32, "DeleteDC", wt.BOOL, wt.HDC)
GetDIBits = _proto(gdi32, "GetDIBits", ctypes.c_int, wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wt.UINT)

OpenProcess = _proto(kernel32, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
CloseHandle = _proto(kernel32, "CloseHandle", wt.BOOL, wt.HANDLE)
QueryFullProcessImageNameW = _proto(kernel32, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
GetCurrentProcess = _proto(kernel32, "GetCurrentProcess", wt.HANDLE)
GetCurrentThreadId = _proto(kernel32, "GetCurrentThreadId", wt.DWORD)
GlobalAlloc = _proto(kernel32, "GlobalAlloc", wt.HGLOBAL, wt.UINT, ctypes.c_size_t)
GlobalLock = _proto(kernel32, "GlobalLock", wt.LPVOID, wt.HGLOBAL)
GlobalUnlock = _proto(kernel32, "GlobalUnlock", wt.BOOL, wt.HGLOBAL)
GlobalSize = _proto(kernel32, "GlobalSize", ctypes.c_size_t, wt.HGLOBAL)
GlobalFree = _proto(kernel32, "GlobalFree", wt.HGLOBAL, wt.HGLOBAL)

OpenProcessToken = _proto(advapi32, "OpenProcessToken", wt.BOOL, wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE))
GetTokenInformation = _proto(advapi32, "GetTokenInformation", wt.BOOL, wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD))

userenv = ctypes.WinDLL("userenv", use_last_error=True)
CreateEnvironmentBlock = _proto(userenv, "CreateEnvironmentBlock", wt.BOOL, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.BOOL)
DestroyEnvironmentBlock = _proto(userenv, "DestroyEnvironmentBlock", wt.BOOL, ctypes.c_void_p)
TOKEN_DUPLICATE = 0x0002

DwmGetWindowAttribute = _proto(dwmapi, "DwmGetWindowAttribute", HRESULT, wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD)


# --------------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------------

_dpi_mode: str | None = None


def ensure_dpi_awareness() -> str:
    """Make the process per-monitor DPI aware (v2) so that every API speaks physical pixels.

    Must run before any window/GDI work. Returns the mode actually in effect.
    """
    global _dpi_mode
    if _dpi_mode is not None:
        return _dpi_mode
    mode = "unaware"
    if SetProcessDpiAwarenessContext is not None and SetProcessDpiAwarenessContext(
        ctypes.c_void_p(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
    ):
        mode = "per_monitor_v2"
    elif SetProcessDpiAwareness is not None and SetProcessDpiAwareness(2) == 0:
        mode = "per_monitor"
    else:
        try:
            if user32.SetProcessDPIAware():
                mode = "system"
        except Exception:  # pragma: no cover
            pass
    # Report what is effective (the executable's manifest or another library may have set it first).
    if GetThreadDpiAwarenessContext is not None and GetAwarenessFromDpiAwarenessContext is not None:
        ctx = GetThreadDpiAwarenessContext()
        aw = GetAwarenessFromDpiAwarenessContext(ctx)
        if aw == 2 and AreDpiAwarenessContextsEqual is not None and AreDpiAwarenessContextsEqual(
            ctx, ctypes.c_void_p(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
        ):
            mode = "per_monitor_v2"
        else:
            mode = {0: "unaware", 1: "system", 2: "per_monitor"}.get(aw, mode)
    _dpi_mode = mode
    return mode


def window_text(hwnd: int) -> str:
    n = GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    r = RECT()
    if not GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right, r.bottom


def frame_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Visible window bounds (without the invisible resize borders of Windows 10/11)."""
    r = RECT()
    hr = DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r))
    if hr != 0:
        return window_rect(hwnd)
    return r.left, r.top, r.right, r.bottom


def normal_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Restored ("normal") position of a minimized/maximized window (workspace coordinates)."""
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(wp)
    if not GetWindowPlacement(hwnd, ctypes.byref(wp)):
        return None
    r = wp.rcNormalPosition
    return r.left, r.top, r.right, r.bottom


def client_rect_screen(hwnd: int) -> tuple[int, int, int, int] | None:
    r = RECT()
    if not GetClientRect(hwnd, ctypes.byref(r)):
        return None
    pt = POINT(0, 0)
    if not ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    return pt.x, pt.y, pt.x + r.right, pt.y + r.bottom


def is_cloaked(hwnd: int) -> bool:
    val = wt.DWORD(0)
    hr = DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
    return hr == 0 and val.value != 0


def window_pid_tid(hwnd: int) -> tuple[int, int]:
    pid = wt.DWORD(0)
    tid = GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value, tid


_proc_name_cache: dict[int, tuple[str | None, bool | None]] = {}


def process_info(pid: int) -> tuple[str | None, bool | None]:
    """(image base name, elevated?) for a pid. elevated None = unknown (access denied)."""
    if pid in _proc_name_cache:
        return _proc_name_cache[pid]
    name: str | None = None
    elevated: bool | None = None
    h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wt.DWORD(1024)
            if QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                name = os.path.basename(buf.value)
            tok = wt.HANDLE()
            if OpenProcessToken(h, TOKEN_QUERY, ctypes.byref(tok)):
                try:
                    te = TOKEN_ELEVATION()
                    ret = wt.DWORD()
                    if GetTokenInformation(tok, TokenElevation, ctypes.byref(te), ctypes.sizeof(te), ctypes.byref(ret)):
                        elevated = bool(te.TokenIsElevated)
                finally:
                    CloseHandle(tok)
        finally:
            CloseHandle(h)
    else:
        # Cannot even query: protected or higher-integrity process.
        elevated = None
    if len(_proc_name_cache) > 2048:
        _proc_name_cache.clear()
    _proc_name_cache[pid] = (name, elevated)
    return name, elevated


def forget_process(pid: int) -> None:
    _proc_name_cache.pop(pid, None)


_self_elevated: bool | None = None


def self_is_elevated() -> bool:
    global _self_elevated
    if _self_elevated is None:
        tok = wt.HANDLE()
        _self_elevated = False
        if OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(tok)):
            try:
                te = TOKEN_ELEVATION()
                ret = wt.DWORD()
                if GetTokenInformation(tok, TokenElevation, ctypes.byref(te), ctypes.sizeof(te), ctypes.byref(ret)):
                    _self_elevated = bool(te.TokenIsElevated)
            finally:
                CloseHandle(tok)
    return _self_elevated


def user_environment() -> dict[str, str]:
    """The user's default environment (system and user variables from the registry, profile
    folders), as Explorer gives it to a program started from the Start menu; {} on failure."""
    tok = wt.HANDLE()
    if not OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY | TOKEN_DUPLICATE, ctypes.byref(tok)):
        return {}
    block = ctypes.c_void_p()
    try:
        if not CreateEnvironmentBlock(ctypes.byref(block), tok, False) or not block.value:
            return {}
        try:
            env: dict[str, str] = {}
            address = block.value
            while True:  # NAME=value strings, each ending in a NUL; an empty one ends the block
                entry = ctypes.wstring_at(address)
                if not entry:
                    break
                address += len(entry.encode("utf-16-le", "surrogatepass")) + 2
                cut = entry.find("=", 1)
                if cut > 0:
                    env[entry[:cut]] = entry[cut + 1:]
            return env
        finally:
            DestroyEnvironmentBlock(block)
    finally:
        CloseHandle(tok)


def input_desktop_name() -> str | None:
    """Name of the desktop receiving input ("Default" normally), None if we cannot open it
    (secure desktop: UAC prompt, lock screen, Ctrl+Alt+Del screen)."""
    h = OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(256)
        needed = wt.DWORD(0)
        if GetUserObjectInformationW(h, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
            return buf.value
        return ""
    finally:
        CloseDesktop(h)


def virtual_screen() -> tuple[int, int, int, int]:
    return (
        GetSystemMetrics(SM_XVIRTUALSCREEN),
        GetSystemMetrics(SM_YVIRTUALSCREEN),
        GetSystemMetrics(SM_CXVIRTUALSCREEN),
        GetSystemMetrics(SM_CYVIRTUALSCREEN),
    )
