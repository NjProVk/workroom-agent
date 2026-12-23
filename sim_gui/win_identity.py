"""Windows: the app's own name and icon on the taskbar and in notifications.

The window is a Chrome or Edge app window, and those draw their taskbar button from the page's
favicon, made for 16 pixels and blown up: blurry and blocky. Here the window gets the app's icon
at the size the screen wants (WM_SETICON), and the app's id (AppUserModelID) with how to start
the app again: its taskbar button stands apart from the browser's, and a pinned button starts
Workroom Agent rather than the browser. The app's process carries the same id, registered with
the app's name and logo, so its notifications say "Workroom Agent" and not the browser's or
Python's name.

Nothing here runs on other systems; every call fails quietly (the window keeps the browser's
look), so a Windows that refuses one of them only loses the nicer icon.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path

APP_ID = "WorkroomAgent"
NAME = "Workroom Agent"

WM_SETICON, ICON_SMALL, ICON_BIG = 0x0080, 0, 1
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x0010
SM_CXICON, SM_CXSMICON = 11, 49
VT_LPWSTR = 31


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text):
        import uuid
        raw = uuid.UUID(text).bytes_le
        guid = cls()
        ctypes.memmove(ctypes.byref(guid), raw, 16)
        return guid


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", ctypes.c_ulong)]


class PROPVARIANT(ctypes.Structure):
    # vt, three reserved words, then the value; the union is two pointers wide.
    _fields_ = [("vt", ctypes.c_ushort), ("reserved1", ctypes.c_ushort), ("reserved2", ctypes.c_ushort),
                ("reserved3", ctypes.c_ushort), ("value", ctypes.c_void_p), ("extra", ctypes.c_void_p)]


IID_IPropertyStore = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"
APP_USER_MODEL = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"
# System.AppUserModel.* property ids in that set.
RELAUNCH_COMMAND, RELAUNCH_ICON, RELAUNCH_NAME, ID = 2, 3, 4, 5


def available() -> bool:
    return os.name == "nt"


def use_app_id() -> bool:
    """This process (the tray and its notifications) speaks as Workroom Agent."""
    if not available():
        return False
    try:
        return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID)) == 0
    except Exception:
        return False


def register_app_id(icon_png: Path) -> bool:
    """The name and logo Windows shows for APP_ID in notifications (HKCU, no administrator
    needed; the installer removes the key on uninstall)."""
    if not available():
        return False
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId" + "\\" + APP_ID) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, NAME)
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(icon_png))
        return True
    except OSError:
        return False


def find_window(pid: int, title: str):
    """The visible top-level window of process pid whose title contains title, or None."""
    if not available():
        return None
    user32 = ctypes.windll.user32
    found = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def visit(handle, _parameter):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.pointer(owner))
        if owner.value == pid and (user32.IsWindowVisible(ctypes.c_void_p(handle)) or user32.IsIconic(ctypes.c_void_p(handle))):
            length = user32.GetWindowTextLengthW(ctypes.c_void_p(handle))
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(ctypes.c_void_p(handle), buffer, length + 1)
            if title in buffer.value:
                found.append(handle)
                return False
        return True

    user32.EnumWindows(callback_type(visit), None)
    return found[0] if found else None


def to_front(window: int):
    """A window in front with the keyboard. Windows refuses that to a program that is not in front itself, unless its
    input is joined for a moment with that of the one that is."""
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.SetForegroundWindow.argtypes = user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
    ours = ctypes.windll.kernel32.GetCurrentThreadId()
    others = {user32.GetWindowThreadProcessId(handle, None) for handle in (window, user32.GetForegroundWindow()) if handle} - {ours, 0}
    for thread in others:
        user32.AttachThreadInput(ours, thread, True)
    user32.SetForegroundWindow(window)
    user32.BringWindowToTop(window)
    for thread in others:
        user32.AttachThreadInput(ours, thread, False)


def stamp_shortcut(path: Path) -> bool:
    """Puts APP_ID on a .lnk: Windows then names the app's notifications after the shortcut
    ("Workroom Agent") and groups its window with it. The installer's shortcuts get it too."""
    if not available():
        return False
    try:
        shell32 = ctypes.windll.shell32
        ctypes.windll.ole32.CoInitializeEx(None, 2)
        store = ctypes.c_void_p()
        iid = GUID.parse(IID_IPropertyStore)
        shell32.SHGetPropertyStoreFromParsingName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_int,
                                                              ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
        if shell32.SHGetPropertyStoreFromParsingName(str(path), None, 2, ctypes.byref(iid), ctypes.byref(store)) != 0:
            return False  # 2: GPS_READWRITE
        return _write(store, {ID: APP_ID})
    except Exception:
        return False


def _set_properties(handle, values: dict) -> bool:
    """values: {property id: text} in the System.AppUserModel set, on the window's property store."""
    shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
    ole32.CoInitializeEx(None, 2)  # already done by Qt on this thread; harmless when so
    store = ctypes.c_void_p()
    iid = GUID.parse(IID_IPropertyStore)
    shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    if shell32.SHGetPropertyStoreForWindow(handle, ctypes.byref(iid), ctypes.byref(store)) != 0 or not store:
        return False
    return _write(store, values)


def _write(store, values: dict) -> bool:
    """Sets the texts on an IPropertyStore, commits and releases it."""
    if not store:
        return False
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    set_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY),
                                   ctypes.POINTER(PROPVARIANT))(table[6])
    commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(table[7])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
    ok = True
    try:
        fmtid = GUID.parse(APP_USER_MODEL)
        # The id last: Windows reads the relaunch details when the id is set.
        for pid in sorted(values, key=lambda key: key == ID):
            text = ctypes.create_unicode_buffer(values[pid])
            variant = PROPVARIANT(vt=VT_LPWSTR, value=ctypes.cast(text, ctypes.c_void_p))
            ok = set_value(store, ctypes.byref(PROPERTYKEY(fmtid, pid)), ctypes.byref(variant)) == 0 and ok
        ok = commit(store) == 0 and ok
    finally:
        release(store)
    return ok


class WindowBrand:
    """Gives the browser's app window the app's icon and id; again after each page load, since
    the browser puts its favicon back when the page loads."""

    def __init__(self, icon_file: Path, command: str):
        self.icon_file, self.command = icon_file, command
        self.icons = []

    def load_icons(self, handle):
        user32 = ctypes.windll.user32
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        try:
            dpi = ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(handle)) or 96
        except Exception:
            dpi = 96
        big = round(user32.GetSystemMetrics(SM_CXICON) * dpi / 96)
        small = round(user32.GetSystemMetrics(SM_CXSMICON) * dpi / 96)
        return [user32.LoadImageW(None, str(self.icon_file), IMAGE_ICON, size, size, LR_LOADFROMFILE)
                for size in (big, small)]

    def apply(self, pid: int, title: str = NAME) -> bool:
        if not available() or not self.icon_file.is_file():
            return False
        handle = find_window(pid, title)
        if handle is None:
            return False
        user32 = ctypes.windll.user32
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        try:
            _set_properties(handle, {ID: APP_ID, RELAUNCH_COMMAND: self.command,
                                     RELAUNCH_NAME: NAME, RELAUNCH_ICON: f"{self.icon_file},0"})
        except Exception:
            pass
        big, small = self.load_icons(handle)
        if not big:
            return False
        user32.SendMessageW(handle, WM_SETICON, ICON_BIG, big)
        user32.SendMessageW(handle, WM_SETICON, ICON_SMALL, small or big)
        # The window holds the icons it was given; the ones from two loads ago are free to go.
        self.icons.append((big, small))
        while len(self.icons) > 2:
            for old in self.icons.pop(0):
                if old:
                    user32.DestroyIcon(ctypes.c_void_p(old))
        return True
