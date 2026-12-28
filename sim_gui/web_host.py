"""Host the interface in a Chrome or Edge app window instead of Qt WebEngine.

Qt WebEngine has no usable mode on Windows: software composition takes about 700 ms to show
a dialog on a 4K screen, and GPU composition loses one frame-sized texture per frame
(tests/qt_vram_runner.py). Chrome and Edge composite on the GPU without that leak, so one
of them only draws the page. Python keeps every process, file and setting; the page reaches
it through one loopback WebSocket guarded by a per-launch token.

Chrome comes first because Edge adds its own interface on top of pages: Copilot writing
help, a selection menu, translate offers. Those change with every Edge release, so a window
free of them cannot be guaranteed there. Everything is switched off in a private profile;
the user's normal browser is not touched.
"""
from __future__ import annotations

import ctypes
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import threading
from urllib.parse import unquote

from PySide6.QtCore import QBuffer, QIODevice, QLocale, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocketServer
from PySide6.QtWidgets import QApplication, QWidget

from . import i18n
from .services.browsers import BROWSERS, UNIX_BROWSERS, find_browser  # noqa: F401

# Windows reads file types from the registry, where .svg may be missing or wrong: the logo must come
# as an image whatever is installed.
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")
RECONNECT_GRACE_MS = 4000
# Linux: native Wayland when the session has it, and no KWallet or GNOME Keyring unlock prompt
# for a profile that stores no passwords anyway.
UNIX_FLAGS = ("--ozone-platform-hint=auto", "--password-store=basic") if os.name != "nt" else ()
# What a frame's page is served with, over the policy it has in itself. "sandbox": opened on its own, by whatever
# address, it is still nobody's page. An empty Connection-Allowlist: the browser opens no connection for the frame at
# all, by any way there is, those a content policy says nothing of included (WebRTC, a link's preconnect, going to
# another address). preview.html, the code the user chose to run, may load from https, so it has none.
SANDBOXED = {"Content-Security-Policy": "sandbox allow-scripts; frame-ancestors 'self'"}
SEALED = {**SANDBOXED, "Connection-Allowlist": "()"}
FRAMES = {"visual.html": SEALED, "extension.html": SEALED, "preview.html": SANDBOXED}
# The same allowlist in a browser whose version still has it off.
SEAL_FLAGS = ("--enable-features=ConnectionAllowlists",)
# Written into the private profile before every launch. Names are the browsers' own preferences.
PROFILE_PREFERENCES = {
    "translate": {"enabled": False},
    # Nothing is looked up or connected to ahead of a load: a frame's refused link would still tell a name server where to.
    "net": {"network_prediction_options": 2},
    "credentials_enable_service": False,
    "autofill": {"enabled": False, "profile_enabled": False, "credit_card_enabled": False},
    "spellcheck": {"use_spelling_service": False},
    "browser": {"enable_spellchecking": False, "enable_text_prediction_v2": False, "show_hub_apps_tower": False,
                "has_seen_welcome_page": True},
    # A window closed by the system must not reopen with a "restore pages" bubble.
    "profile": {"exit_type": "Normal", "exited_cleanly": True, "password_manager_enabled": False},
    "edge": {"compose_inline_enabled": False, "compose_inline_show_writing_hints": False},
    "edge_quick_search": {"show_mini_menu": False, "show_smart_actions": False, "show_inlined_smart_card": False},
    "visual_search": {"enabled": False},
    "smart_explore": {"on_image_hover": False},
}


def merge(target: dict, updates: dict):
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge(target[key], value)
        else:
            target[key] = value


def notification_permission(origin: str) -> dict:
    """The page may show Windows notifications (Settings -> Notifications decides whether it
    does). The port changes with every launch, so the permission is written for this one; the
    private profile opens nothing but the app's own page."""
    return {"profile": {"content_settings": {"exceptions": {"notifications": {
        f"{origin},*": {"setting": 1, "last_modified": "13300000000000000"}}}}}}


BROWSER_LANGUAGES = {"en": "en-US", "pt": "pt-BR", "zh": "zh-CN"}  # where the browser has several of the app's one


def system_languages() -> list[str]:
    return QLocale.system().uiLanguages()


def browser_language(values) -> str:
    """What the browser draws by itself (a field for a time, a date or a number, its menus) is in its own language: the app's,
    then. "": the system's, which is the same one with the ways of its country (a British date), or when none has been
    chosen yet and the first start asks the browser which to begin with (setup.js)."""
    language, system = values.get("language") or "en", system_languages()
    if (language == "en" and not values.get("setup_done")) or (system and system[0].split("-")[0].lower() == language):
        return ""
    return BROWSER_LANGUAGES.get(language, language)


def prepare_profile(profile: Path, origin: str = ""):
    """Keep what the browser stored, such as the window size, and reset everything else we own."""
    path = profile / "Default" / "Preferences"
    try:
        preferences = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        preferences = {}
    if origin:
        # Permissions of earlier launches (other ports) are dropped, so they do not pile up.
        exceptions = preferences.get("profile", {}).get("content_settings", {}).get("exceptions", {})
        if isinstance(exceptions, dict):
            exceptions.pop("notifications", None)
        merge(preferences, notification_permission(origin))
    merge(preferences, PROFILE_PREFERENCES)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(preferences), encoding="utf-8")


WINDOW_FILE = "window.json"
DEFAULT_SIZE = (1440, 940)


def clean_window_state(value, previous=None) -> dict | None:
    """The window as the page reports it. A maximized window keeps the size it had before, so
    it comes back to that size when it is restored."""
    if not isinstance(value, dict):
        return None
    try:
        x, y = int(value.get("x", 0)), int(value.get("y", 0))
        width, height = int(value.get("width", 0)), int(value.get("height", 0))
    except (TypeError, ValueError):
        return None
    maximized = bool(value.get("maximized"))
    if not (-20000 <= x <= 20000 and -20000 <= y <= 20000 and 300 <= width <= 20000 and 200 <= height <= 20000):
        return None
    if maximized and isinstance(previous, dict) and previous.get("width"):
        return {**previous, "maximized": True}
    return {"x": x, "y": y, "width": width, "height": height, "maximized": maximized}


MIN_SIZE = (640, 420)


def window_flags(state, screens) -> list[str]:
    """Browser switches that open the window where and as large as it was when closed.

    screens: the available areas (x, y, width, height) of the monitors now attached, the main one
    first. Whatever was saved, the window opens whole on one of them: never smaller than
    MIN_SIZE (or the screen, if that is smaller), never larger than the screen, never off it.
    A window left on a monitor that is gone opens centred on the main one."""
    screens = [area for area in screens or [] if area[2] > 0 and area[3] > 0]
    if not screens:
        return [f"--window-size={DEFAULT_SIZE[0]},{DEFAULT_SIZE[1]}"]
    if isinstance(state, dict) and state.get("maximized"):
        # A size or a position would make the browser open it normal; it comes back maximized.
        return ["--start-maximized"]
    if not isinstance(state, dict):
        state = {"width": DEFAULT_SIZE[0], "height": DEFAULT_SIZE[1]}
    width, height = int(state["width"]), int(state["height"])

    def overlap(area):
        if "x" not in state:
            return 0
        left, top = max(state["x"], area[0]), max(state["y"], area[1])
        right, bottom = min(state["x"] + width, area[0] + area[2]), min(state["y"] + height, area[1] + area[3])
        return max(0, right - left) * max(0, bottom - top)

    area = max(screens, key=overlap)
    if overlap(area) < 120 * 60:
        area = screens[0]
    width = max(min(MIN_SIZE[0], area[2]), min(width, area[2]))
    height = max(min(MIN_SIZE[1], area[3]), min(height, area[3]))
    if overlap(area) < 120 * 60:
        x, y = area[0] + (area[2] - width) // 2, area[1] + (area[3] - height) // 2
    else:
        x = min(max(int(state["x"]), area[0]), area[0] + area[2] - width)
        y = min(max(int(state["y"]), area[1]), area[1] + area[3] - height)
    return [f"--window-position={x},{y}", f"--window-size={width},{height}"]


def read_window_state(directory: Path):
    try:
        return clean_window_state(json.loads((directory / WINDOW_FILE).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def save_window_state(directory: Path, value) -> dict | None:
    previous = read_window_state(directory)
    state = clean_window_state(value, previous)
    if state is not None and state != previous:
        path = directory / WINDOW_FILE
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        temporary.replace(path)
    return state


def screen_areas():
    from PySide6.QtGui import QGuiApplication
    primary = QGuiApplication.primaryScreen()
    screens = [primary, *(screen for screen in QGuiApplication.screens() if screen is not primary)] if primary else []
    return [(area.x(), area.y(), area.width(), area.height()) for area in (screen.availableGeometry() for screen in screens)]


def icon_png(icon: QIcon) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    icon.pixmap(128, 128).save(buffer, "PNG")
    return bytes(buffer.data())


class PageServer(ThreadingHTTPServer):
    """The page asks for some fifty files over several connections at once. While the app is busy
    they wait in the system's queue, whose usual length (5) would have the rest refused."""
    request_queue_size = 128


def first_paint(page: bytes, theme: str, language: str = "en", still: bool = False) -> bytes:
    """The page as it is seen until the app behind it is there: in the saved theme, or a dark user sees a white flash,
    and with the few words of that moment in the user's language, read the way it is (Arabic from right to left, or the
    window would turn round a moment later). still: the user wants nothing to move."""
    look = f'data-theme="{theme}"' + (' data-motion="less"' if still else "")
    page = page.replace(b'data-theme="light"', look.encode(), 1).replace(b'lang="en"', f'lang="{escape(language)}"'.encode(), 1)
    page = page.replace(b'dir="ltr"', f'dir="{i18n.direction(language)}"'.encode(), 1)
    return re.sub(rb'(data-first="(\w+)">)[^<]*', lambda found: found[1] + escape(i18n.text(language, found[2].decode())).encode(), page)


def static_handler(root: Path, theme: str, favicon, media=None, language: str = "en", still: bool = False):
    """favicon: bytes, or a dict whose "png" changes with the user's logo. media: gives the file
    and type of a ticket (/media/<ticket>/<name>), for the pictures and clips an answer shows.

    The page's files are listed here once, and a request only picks one of them by its name: no path made of what
    was asked ever reaches the disk. Windows, asked for \\\\host\\share, would call that computer and offer it the login."""
    files = {path.relative_to(root).as_posix(): path for path in root.rglob("*") if path.is_file()}

    class Static(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if not self.from_the_app():
                self.send_error(404)
                return
            name = unquote(self.path.partition("?")[0]).removeprefix("/") or "index.html"
            if name == "favicon.png":
                self.reply(favicon["png"] if isinstance(favicon, dict) else favicon, "image/png")
                return
            if name.startswith("media/"):
                found = media(name.split("/")[1]) if media is not None else None
                if found is None:
                    self.send_error(404)
                else:
                    self.send_file(*found)
                return
            if name not in files:
                self.send_error(404)
                return
            body = files[name].read_bytes()
            if name == "index.html":
                body = first_paint(body, theme, language, still)
            self.reply(body, mimetypes.guess_type(name)[0] or "application/octet-stream", FRAMES.get(name))

        def from_the_app(self):
            """Not a site in the user's own browser that guessed the port, by this address or by a name of its own
            for it. (A page in a sandboxed frame is such a stranger too.)"""
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}" and self.headers.get("Sec-Fetch-Site") != "cross-site"

        def send_file(self, path, kind):
            """A media file, whole or the part a player asks for (it seeks with Range)."""
            from sim_gui.services.media import byte_range
            try:
                size = path.stat().st_size
                wanted = byte_range(self.headers.get("Range"), size)
                if wanted is False:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                first, last = wanted or (0, size - 1)
                self.send_response(206 if wanted else 200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(max(0, last - first + 1)))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "private, max-age=3600")
                self.send_header("X-Content-Type-Options", "nosniff")
                if kind == "image/svg+xml":
                    # A drawing that is opened on its own must not run as a page of this address.
                    self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
                if wanted:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                self.end_headers()
                with path.open("rb") as source:
                    source.seek(first)
                    left = last - first + 1
                    while left > 0:
                        chunk = source.read(min(262144, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (OSError, ConnectionError):
                pass  # the player closed the connection, or the file went away

        def reply(self, body, kind, headers=None):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for header, value in (headers or {}).items():
                self.send_header(header, value)
            self.end_headers()
            self.wfile.write(body)

    return Static


class DialogOwner:
    """Windows opens an ownerless dialog behind the active window of another process."""

    widget = None

    def __call__(self):
        if os.name != "nt":
            return None
        if self.widget is None:
            self.widget = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
            self.widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.widget.resize(1, 1)
            self.widget.setWindowOpacity(0)
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        browser = user32.GetForegroundWindow()
        self.widget.show()
        handle = int(self.widget.winId())
        if browser == handle:
            return self.widget  # asked for again before anything else came in front
        user32.SetWindowLongPtrW(handle, -8, browser)  # GWLP_HWNDPARENT
        # Windows refuses focus to a background process unless its input is attached.
        ours = ctypes.windll.kernel32.GetCurrentThreadId()
        theirs = user32.GetWindowThreadProcessId(browser, None)
        user32.AttachThreadInput(ours, theirs, True)
        user32.SetForegroundWindow(handle)
        user32.AttachThreadInput(ours, theirs, False)
        return self.widget

    def make_way(self):
        """Lets the window opened next, the file manager's or a browser's, come in front of the app's.
        Windows allows that to what the program in front starts, and that program is the page's browser,
        not this one; so for a moment this one is in front."""
        if self() is None:
            return
        ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)  # whoever it is: the file manager runs already
        # Gone again, so that the keyboard goes back to the page when that window is closed.
        QTimer.singleShot(3000, self.widget.hide)


class WebHost(QObject):
    def __init__(self, bridge, frontend: Path, icon: QIcon, theme: str, directory: Path, language: str = "en", still: bool = False):
        super().__init__()
        self.bridge = bridge
        self.token = secrets.token_urlsafe(32)
        self.client = None
        self.browser = None
        self.closing = False
        self.directory = directory
        self.sockets = QWebSocketServer("AgentSim", QWebSocketServer.SslMode.NonSecureMode, self)
        if not self.sockets.listen(QHostAddress.SpecialAddress.LocalHost, 0):
            raise OSError("Cannot open the local interface socket")
        self.sockets.newConnection.connect(self.accept)
        self.favicon = {"png": icon_png(icon)}
        self.pages = PageServer(("127.0.0.1", 0), static_handler(frontend, theme, self.favicon,
                                                                 lambda ticket: (getattr(self.bridge, "media_file", None) or (lambda _: None))(ticket),
                                                                 language, still))
        threading.Thread(target=self.pages.serve_forever, daemon=True).start()
        self.origin = f"http://127.0.0.1:{self.pages.server_port}"
        self.url = f"{self.origin}/index.html#ws={self.sockets.serverPort()}&token={self.token}"
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.timeout.connect(QApplication.instance().quit)
        self.tray = None
        self.executable, self.extra = "", ()
        self.switches = lambda: []  # the browser's, as Settings have them when a window opens
        self.language = lambda: ""
        self.brand = None  # Windows: the app's icon and id on the browser's window (win_identity.py)
        if bridge is not None:
            self.attach(bridge)

    def attach(self, bridge):
        """The app behind the page. It may come after the window was opened: the page's connection is
        taken by the event loop, which runs once all is there."""
        self.bridge = bridge
        bridge.response.connect(lambda raw: self.send("r", raw))
        bridge.changed.connect(lambda raw: self.send("c", raw))
        bridge.dialog_owner = DialogOwner()
        bridge.make_way = DialogOwner().make_way  # a window of its own: this one is hidden again
        # Commands from the tray reach the page when a window is open, else they wait for it.
        bridge.page_connected = lambda: self.client is not None

    def send(self, channel, raw):
        if self.client is not None:
            self.client.sendTextMessage(channel + raw)

    def accept(self):
        socket = self.sockets.nextPendingConnection()
        if socket.origin() != self.origin or socket.requestUrl().query() != "token=" + self.token:
            socket.close()
            socket.deleteLater()
            return
        if self.client is not None:
            self.client.close()
        self.client = socket
        # The browser puts the favicon back on the window when the page loads: the app's own
        # icon goes on again once it has (the favicon arrives a moment after the page).
        self.brand_soon()
        # A message goes out whole: cut into the default 512 KB frames, the start-up message (every
        # language) can split a letter between frames, which a strict client takes for broken UTF-8.
        socket.setOutgoingFrameSize(64 * 1024 * 1024)
        self.idle.stop()
        socket.textMessageReceived.connect(self.bridge.request)
        socket.disconnected.connect(lambda: self.lost(socket))

    def brand_soon(self):
        """After a page load or a new favicon, once the browser has put its own icon back."""
        if self.brand is not None:
            for delay in (300, 1500, 5000):
                QTimer.singleShot(delay, self.brand_window)

    def brand_window(self):
        if self.brand is not None and self.browser is not None and self.browser.poll() is None:
            self.brand.apply(self.browser.pid)

    def lost(self, socket):
        if self.closing:
            return
        socket.deleteLater()
        if self.client is socket:
            self.client = None
            # A reload reconnects at once; a closed window does not, unless the app stays in the tray.
            if not (self.tray is not None and self.tray.keeps_running()):
                self.idle.start(RECONNECT_GRACE_MS)
            else:
                QTimer.singleShot(RECONNECT_GRACE_MS, self.hidden_in_tray)

    def hidden_in_tray(self):
        """The window was closed, not reloaded: the first time, the tray says the app is still there."""
        if self.client is not None or self.closing or self.tray is None or getattr(self, "told_tray", False):
            return
        if not self.bridge.settings.values.get("tray_notifications", True):
            return
        self.told_tray = True
        self.tray.message("Workroom Agent", self.tray.text("trayStillRunning"))

    def show_window(self):
        """The window in front; opened again when it was closed (the app stayed in the tray)."""
        if self.browser is not None and self.browser.poll() is None and focus_window(self.browser.pid, "Workroom Agent"):
            return
        if self.browser is None or self.browser.poll() is not None:
            self.launch(self.executable, self.extra)

    def launch(self, executable: str, extra=()):
        self.executable, self.extra = executable, tuple(extra)
        # Version 0.3.0 kept one shared profile; each browser now has its own.
        shutil.rmtree(self.directory / "interface-profile", ignore_errors=True)
        self.profile = self.directory / ("interface-profile-" + Path(executable).stem)
        # The window opens where and as large as it was left. The page reports it as it changes:
        # the browser's own memory of it is lost when its process ends before it writes it out.
        size = window_flags(read_window_state(self.directory), screen_areas())
        prepare_profile(self.profile, self.origin)
        language = self.language()
        self.browser = subprocess.Popen([
            executable, "--app=" + self.url, f"--user-data-dir={self.profile}", *size,
            "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
            "--disable-background-networking", "--disable-component-update", "--disable-default-apps",
            "--disable-session-crashed-bubble", "--disable-infobars",
            # Edge answers some ms* flags with a warning bar, so its extras are off through preferences.
            "--disable-features=Translate,TranslateUI,AutofillServerCommunication,MediaRouter", *SEAL_FLAGS,
            *UNIX_FLAGS, *([f"--lang={language}"] if language else []), *self.switches(), *extra],
            env={**os.environ, "LANGUAGE": language} if language and os.name != "nt" else None)
        from .engine.process import WINDOW_PIDS
        WINDOW_PIDS.add(self.browser.pid)  # the desktop tools must not act on the app's own window
        # A browser that never connects would otherwise leave Python running forever.
        if not (self.tray is not None and self.tray.keeps_running()):
            self.idle.start(60000)

    def close(self):
        self.closing = True
        self.pages.shutdown()
        self.sockets.close()
        if self.browser is not None and self.browser.poll() is None:
            self.browser.terminate()


def focus_window(pid: int, title: str) -> bool:
    """Bring the browser's app window to the front (restored if minimized). Windows only."""
    from .win_identity import find_window, to_front
    found = find_window(pid, title)
    if found is None:
        return False
    user32 = ctypes.windll.user32
    handle = ctypes.c_void_p(found)
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)  # SW_RESTORE
    to_front(found)
    return True


def single_instance(directory: Path, show, screen=lambda: None):
    """A second start of the app shows this one's window instead of an "already open" box, or asks about the screen
    (main.py --screen, the command a key of the system's own can start)."""
    from PySide6.QtNetwork import QLocalServer
    import hashlib
    name = "AgentSim-" + hashlib.sha1(str(directory.resolve()).encode()).hexdigest()[:16]
    server = QLocalServer()
    QLocalServer.removeServer(name)
    if not server.listen(name):
        return None

    def connected():
        socket = server.nextPendingConnection()

        def read():
            asked = bytes(socket.readAll())
            if asked.startswith(b"show"):
                show()
            elif asked.startswith(b"screen"):
                screen()
            # The new start keeps the line open until this: its request is never cut short.
            socket.disconnectFromServer()

        socket.readyRead.connect(read)
        if socket.bytesAvailable():
            read()  # it arrived before the signal was connected

    server.newConnection.connect(connected)
    return server


def ask_running_instance(directory: Path, what=b"show") -> bool:
    """Tell the app already running on this data folder to show its window, or to ask about the screen."""
    from PySide6.QtNetwork import QLocalSocket
    import hashlib
    socket = QLocalSocket()
    socket.connectToServer("AgentSim-" + hashlib.sha1(str(directory.resolve()).encode()).hexdigest()[:16])
    if not socket.waitForConnected(1500):
        return False
    socket.write(what)
    if not socket.waitForBytesWritten(1500):
        return False
    # The running app closes the line once it has read the request.
    socket.waitForDisconnected(3000)
    return True


def run(settings, start, frontend, icon, executable, screen=False):
    """The window first: the browser needs as long to start as the app's own modules and chats
    (start(), which gives the bridge), so both happen at once."""
    from .tray import Tray, logo_icon
    icon_now = logo_icon(settings.values.get("app_logo") or "", icon)
    QApplication.instance().setWindowIcon(icon_now)
    host = WebHost(None, frontend, icon_now, resolved_theme(settings), settings.directory, settings.values.get("language") or "en",
                   bool(settings.values.get("less_motion")))
    host.switches = lambda: [] if settings.values["interface_gpu"] else ["--disable-gpu"]
    host.language = lambda: browser_language(settings.values)
    host.launch(executable)
    server = single_instance(settings.directory, host.show_window, lambda: host.bridge is not None and host.bridge.screen.begin())
    try:
        bridge = start()
    except BaseException:
        host.close()  # no window without an app behind it
        raise
    host.attach(bridge)
    host.tray = Tray(bridge, host.show_window, QApplication.instance().quit, lambda: host.client is not None, icon)
    if host.tray.keeps_running():
        host.idle.stop()  # a closed window does not end the app
    host.brand = windows_brand(settings.directory, icon_now)
    bridge.screen.attach(host.tray)
    # The page's notifications go out through the tray, as the app's own.
    bridge.notifier = host.tray.notify

    def logo_changed(raw):
        # The page's favicon, and on Windows the window's icon, follow the user's logo.
        if '"type": "settings"' in raw[:40]:
            current = host.tray.current_icon()
            png = icon_png(current)
            if png != host.favicon["png"]:
                host.favicon["png"] = png
                if host.brand is not None:
                    write_brand_files(settings.directory, current)
                    host.brand_soon()  # the page fetches the new favicon too

    bridge.changed.connect(logo_changed)
    if screen:
        QTimer.singleShot(0, bridge.screen.begin)
    code = QApplication.instance().exec()
    if server is not None:
        server.close()
    bridge.close()
    host.close()
    return code


def write_brand_files(directory: Path, icon: QIcon):
    """window-icon.ico (every size) for the window and its pinned button, notify-icon.png for
    the notifications' header."""
    from . import brand
    brand.write_ico(directory / "window-icon.ico", icon)
    icon.pixmap(256, 256).save(str(directory / "notify-icon.png"), "PNG")


def windows_brand(directory: Path, icon: QIcon):
    """Windows: the app's id for this process, its name and logo for notifications, and what
    puts the app's icon on the browser's window. None elsewhere, or when Windows refuses."""
    from . import win_identity
    if not win_identity.available():
        return None
    try:
        write_brand_files(directory, icon)
        win_identity.register_app_id(directory / "notify-icon.png")
        from .services.shortcut import ROOT, pythonw
        command = f'"{pythonw()}" "{ROOT / "main.py"}"'
    except Exception:
        return None
    return win_identity.WindowBrand(directory / "window-icon.ico", command)


def resolved_theme(settings):
    """The built-in theme under the one shown at start (a theme of the user's own lies over it)."""
    from .services.themes import base_of
    return base_of(settings.values, QApplication.instance().palette().window().color().lightness() < 128)
