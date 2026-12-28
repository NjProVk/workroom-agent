"""What the console asks of Windows itself: the pipe to the app and the terminal's keys. Other systems have both as files."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
security = ctypes.WinDLL("advapi32", use_last_error=True)
kernel.CreateFileW.restype = kernel.CreateEventW.restype = kernel.OpenProcess.restype = kernel.GetCurrentProcess.restype = wintypes.HANDLE
kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
kernel.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel.GetNamedPipeServerProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
security.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
security.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
security.GetLengthSid.argtypes = [wintypes.LPVOID]

NOT_A_HANDLE = wintypes.HANDLE(-1).value
READ_WRITE, OPEN_EXISTING, OVERLAPPED = 0xC0000000, 3, 0x40000000
ONLY_WHO_I_AM = 0x00110000  # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION: whoever listens there cannot act in our name
PENDING, PIPE_BUSY = 997, 231


class Overlapped(ctypes.Structure):
    _fields_ = [("internal", ctypes.c_void_p), ("internal_high", ctypes.c_void_p), ("offset", ctypes.c_uint64), ("event", wintypes.HANDLE)]


for name in ("ReadFile", "WriteFile"):
    getattr(kernel, name).argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, ctypes.POINTER(Overlapped)]
kernel.GetOverlappedResult.argtypes = [wintypes.HANDLE, ctypes.POINTER(Overlapped), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]


def failed():
    return ctypes.WinError(ctypes.get_last_error())


def user_of(process) -> bytes:
    """Whose the process is: the user's identifier (SID); b"" when that is not told, as of another user's process."""
    token, size = wintypes.HANDLE(), wintypes.DWORD()
    if not process or not security.OpenProcessToken(process, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        return b""
    try:
        security.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser
        about = ctypes.create_string_buffer(size.value)
        if not security.GetTokenInformation(token, 1, about, size, ctypes.byref(size)):
            return b""
        sid = ctypes.cast(about, ctypes.POINTER(ctypes.c_void_p))[0]
        return ctypes.string_at(sid, security.GetLengthSid(sid))
    finally:
        kernel.CloseHandle(token)


class Pipe:
    """A line to the app. Read and written by two threads at once, which an ordinary handle does not allow: its calls wait for each other."""
    def __init__(self, name: str):
        self.handle = kernel.CreateFileW("\\\\.\\pipe\\" + name, READ_WRITE, 0, None, OPEN_EXISTING, OVERLAPPED | ONLY_WHO_I_AM, None)
        if self.handle == NOT_A_HANDLE:
            raise failed()
        server = wintypes.ULONG()
        kernel.GetNamedPipeServerProcessId(self.handle, ctypes.byref(server))
        other = kernel.OpenProcess(0x1000, False, server.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        theirs = user_of(other)
        if other:
            kernel.CloseHandle(other)
        if theirs != user_of(kernel.GetCurrentProcess()):  # anybody on this computer may wait at a pipe by that name
            self.close()
            raise PermissionError("The app at this address is another user's")

    def carry(self, call, buffer, size) -> int:
        event = kernel.CreateEventW(None, True, False, None)
        done, place = wintypes.DWORD(), Overlapped(event=event)
        try:
            if not call(self.handle, buffer, size, None, ctypes.byref(place)) and ctypes.get_last_error() != PENDING:
                raise failed()
            if not kernel.GetOverlappedResult(self.handle, ctypes.byref(place), ctypes.byref(done), True):
                raise failed()
            return done.value
        finally:
            kernel.CloseHandle(event)

    def recv(self, size: int) -> bytes:
        buffer = ctypes.create_string_buffer(size)
        got = self.carry(kernel.ReadFile, buffer, size)
        return ctypes.string_at(buffer, got)

    def sendall(self, data: bytes) -> None:
        while data:
            data = data[self.carry(kernel.WriteFile, data, len(data)):]

    def close(self) -> None:
        handle, self.handle = self.handle, NOT_A_HANDLE
        if handle != NOT_A_HANDLE:
            kernel.CloseHandle(handle)


# The terminal ---------------------------------------------------------------------------------------------------------
class KeyRecord(ctypes.Structure):
    _fields_ = [("down", wintypes.BOOL), ("times", wintypes.WORD), ("code", wintypes.WORD), ("place", wintypes.WORD), ("sign", wintypes.WORD), ("held", wintypes.DWORD)]


class About(ctypes.Union):
    _fields_ = [("key", KeyRecord), ("rest", ctypes.c_byte * 16)]


class Record(ctypes.Structure):
    _fields_ = [("kind", wintypes.WORD), ("about", About)]


class ScreenInfo(ctypes.Structure):
    _fields_ = [("width", ctypes.c_short), ("height", ctypes.c_short), ("x", ctypes.c_short), ("y", ctypes.c_short), ("attributes", wintypes.WORD),
                ("left", ctypes.c_short), ("top", ctypes.c_short), ("right", ctypes.c_short), ("bottom", ctypes.c_short), ("most", ctypes.c_short * 2)]


kernel.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
kernel.ReadConsoleInputW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Record), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
kernel.WriteConsoleW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
kernel.GetConsoleScreenBufferInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(ScreenInfo)]
kernel.SetEvent.argtypes = kernel.ResetEvent.argtypes = [wintypes.HANDLE]
# In: the window's changes, the mouse left to the terminal, and the keys as the signs a terminal of any other system sends (keys.py), Ctrl+C
# among them. Out: the orders of screen.py.
KEYS_IN = 0x0008 | 0x0080 | 0x0200  # ENABLE_WINDOW_INPUT | ENABLE_EXTENDED_FLAGS | ENABLE_VIRTUAL_TERMINAL_INPUT
QUICK_EDIT = 0x0040                 # selecting with the mouse, where the user has it on
ORDERS_OUT = 0x0001 | 0x0002 | 0x0004  # ENABLE_PROCESSED_OUTPUT | ENABLE_WRAP_AT_EOL_OUTPUT | ENABLE_VIRTUAL_TERMINAL_PROCESSING
PIECE = 8000  # signs written at once


class Console:
    """The terminal this program runs in, whatever its input and output are led to."""
    def __init__(self):
        self.input, self.output = (kernel.CreateFileW(name, READ_WRITE, 3, None, OPEN_EXISTING, 0, None) for name in ("CONIN$", "CONOUT$"))
        if NOT_A_HANDLE in (self.input, self.output):
            raise failed()
        self.wake = kernel.CreateEventW(None, True, False, None)
        self.before, self.title = [wintypes.DWORD(), wintypes.DWORD()], None
        for handle, mode in zip((self.input, self.output), self.before):
            kernel.GetConsoleMode(handle, ctypes.byref(mode))

    def enter(self) -> None:
        kernel.ResetEvent(self.wake)
        kernel.SetConsoleMode(self.input, KEYS_IN | self.before[0].value & QUICK_EDIT)
        kernel.SetConsoleMode(self.output, self.before[1].value | ORDERS_OUT)
        title = ctypes.create_unicode_buffer(4096)
        self.title = title.value if kernel.GetConsoleTitleW(title, len(title)) else None

    def leave(self) -> None:
        kernel.SetEvent(self.wake)
        if self.title is not None:
            kernel.SetConsoleTitleW(self.title)
        kernel.SetConsoleMode(self.input, self.before[0])
        kernel.SetConsoleMode(self.output, self.before[1])

    def read(self) -> tuple[str, bool] | None:
        """Waits for keys: (their signs, whether the window has changed); None when it is time to end."""
        waited = (wintypes.HANDLE * 2)(self.wake, self.input)
        if kernel.WaitForMultipleObjects(2, waited, False, 0xFFFFFFFF) != 1:
            return None
        records, count = (Record * 1024)(), wintypes.DWORD()
        if not kernel.ReadConsoleInputW(self.input, records, len(records), ctypes.byref(count)):
            return None
        signs, sized = [], False
        for record in records[:count.value]:
            if record.kind == 1 and record.about.key.sign and (record.about.key.down or record.about.key.code == 18):
                signs += [record.about.key.sign] * max(1, record.about.key.times)
            sized = sized or record.kind == 4
        raw = b"".join(sign.to_bytes(2, "little") for sign in signs)
        return raw.decode("utf-16-le", "surrogatepass"), sized

    def write(self, text: str) -> None:
        done = wintypes.DWORD()
        while text:
            size = PIECE if len(text) > PIECE and not 0xD800 <= ord(text[PIECE - 1]) < 0xDC00 else min(len(text), PIECE + 1)
            piece, text = text[:size], text[size:]
            kernel.WriteConsoleW(self.output, piece, len(piece.encode("utf-16-le", "surrogatepass")) // 2, ctypes.byref(done), None)

    def size(self) -> tuple[int, int]:
        about = ScreenInfo()
        if not kernel.GetConsoleScreenBufferInfo(self.output, ctypes.byref(about)):
            return 80, 24
        return about.right - about.left + 1, about.bottom - about.top + 1


# The user's environment ---------------------------------------------------------------------------------------------------
userenv = ctypes.WinDLL("userenv", use_last_error=True)
userenv.CreateEnvironmentBlock.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.BOOL]
userenv.DestroyEnvironmentBlock.argtypes = [ctypes.c_void_p]


def login_environment() -> dict[str, str]:
    """The variables a program has that is opened from the desktop: the computer's and the user's, and none that was set in this terminal."""
    token, block = wintypes.HANDLE(), ctypes.c_void_p()
    if not security.OpenProcessToken(kernel.GetCurrentProcess(), 0x000A, ctypes.byref(token)):  # TOKEN_QUERY | TOKEN_DUPLICATE
        raise failed()
    try:
        if not userenv.CreateEnvironmentBlock(ctypes.byref(block), token, False):
            raise failed()
    finally:
        kernel.CloseHandle(token)
    out, at = {}, block.value
    try:
        while row := ctypes.wstring_at(at):
            name, _, value = row.partition("=")
            if name:
                out[name] = value
            at += 2 * (len(row.encode("utf-16-le", "surrogatepass")) // 2 + 1)
    finally:
        userenv.DestroyEnvironmentBlock(block)
    return out
