"""Native Qt shell. UI assets are bundled and work without a web server or Node."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from PySide6 import __version_info__
from PySide6.QtCore import QCoreApplication, Qt, QStandardPaths, QLockFile

from . import i18n
from .console.place import named_folder
from .qt_parts import MISSING, QApplication, QMessageBox
from .services.browsers import find_browser
from .services.settings import Settings
from .version import VERSION

FRONTEND = Path(__file__).parent / "frontend"
# The exit codes of an app started for a terminal (console/link.py): another one has the data folder; the screen that is named does not answer.
TAKEN, NO_SCREEN = 3, 4


def configure_renderer(backend="software"):
    """Configure both WebEngine and its Qt Quick scene graph before QApplication.

    This window is the fallback for machines without Edge or Chrome; see web_host.py.
    Software is its only supported mode: GPU composition on Qt 6.10 and 6.12 with D3D11
    leaks one frame-sized texture per painted frame (about 12 MB at 2160x1410, never
    released). A bare QWebEngineView reproduces it; run tests/qt_vram_runner.py against a
    newer Qt before enabling it again. AGENT_SIM_GPU=1 exists only for that check.
    """
    if backend == "software":
        os.environ["QT_OPENGL"] = "software"
        os.environ["QT_QUICK_BACKEND"] = "software"
        flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        if "--disable-gpu" not in flags.split():
            os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (flags + " --disable-gpu").strip()
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseSoftwareOpenGL)


def run_server(app, settings):
    """--server: the app without a window. Webhooks start chats, approvals and answers go through
    the notification channels, and the chats are kept in the data folder as usual. Ctrl+C or
    SIGTERM stops it, and every chat's engine with it."""
    import signal
    from PySide6.QtCore import QTimer

    from .bridge import Bridge
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  # a service's journal shows the addresses now, not when it ends
    from .console_door import Door
    bridge = Bridge(settings)
    bridge.has_window = lambda: False
    Door(bridge, settings.directory)
    bridge.own_servers.begin()
    bridge.webhooks.apply(force=True)
    server = bridge.webhooks
    print("Workroom Agent runs without a window.")
    print(f"Data: {settings.directory}")
    if server.httpd is None:
        print("Webhooks: " + (server.error or "not listening"), file=sys.stderr)
    else:
        print(f"Webhooks: {server.base_url()}/hooks/<id> (POST), health: {server.base_url()}/health")
        for row in server.rows():
            print(f"  {'on ' if row.get('enabled', True) else 'off'} {row['name']}: {server.base_url()}/hooks/{row['id']} -> {row['project']}")
        if not server.rows():
            print("  No webhooks yet: add them in Settings -> Webhooks of the desktop app on the same data folder.")
    channels = [row["name"] for row in settings.values.get("notify_channels") or [] if row.get("enabled")]
    print("Notification channels: " + (", ".join(channels) or "none"))
    for name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_args: app.quit())
    beat = QTimer()
    beat.timeout.connect(lambda: None)  # lets Python see Ctrl+C while Qt waits
    beat.start(300)
    try:
        return app.exec()
    finally:
        bridge.close()


def ends_when_told(app):
    """SIGTERM (a service is stopped, the computer goes off) ends the app as its own menu does: what the agents have written is saved, and the
    consoles are told. Python carries out a signal only when its turn comes, and Qt may sleep for long: a byte in a socket wakes it at once."""
    import signal
    import socket
    from PySide6.QtCore import QSocketNotifier, QTimer
    heard, told = socket.socketpair()
    told.setblocking(False)
    wakes = QSocketNotifier(heard.fileno(), QSocketNotifier.Type.Read)
    wakes.activated.connect(lambda: heard.recv(64))
    app.told_to_end = heard, told, wakes  # for as long as the app is there
    signal.set_wakeup_fd(told.fileno(), warn_on_full_buffer=False)
    signal.signal(signal.SIGTERM, lambda *_: QTimer.singleShot(0, app.quit))  # not at once: it may have only begun


def start_bridge(settings):
    """The app behind the window. Its modules are loaded here, while the browser starts (web_host.run)."""
    from .bridge import Bridge
    bridge = Bridge(settings)
    bridge.ready.activate()
    bridge.start_update_checks()  # once a day at most, and only while Settings -> About allows it
    bridge.own_servers.begin()
    return bridge


def app_icon():
    """The app's logo (frontend/brand/logo.svg) at every size the system asks for."""
    from sim_gui import brand
    return brand.icon()


def __getattr__(name):
    """The Qt window loads on demand; see qt_window.py."""
    if name in {"Window", "LocalPage"}:
        from . import qt_window
        return getattr(qt_window, name)
    raise AttributeError(name)


def log_output(directory: Path, limit: int = 2 * 1024 * 1024, whole: bool = False):
    """Started without a console (pythonw.exe), what the app prints goes to agent-sim.log in
    its data folder; the previous log is kept as agent-sim.old.log once it grows past limit.
    whole: whatever it prints, from now on."""
    if whole:
        sys.stdout = sys.stderr = None
    if sys.stdout is not None and sys.stderr is not None:
        return None
    log = directory / "agent-sim.log"
    try:
        if log.is_file() and log.stat().st_size > limit:
            log.replace(directory / "agent-sim.old.log")
        stream = open(log, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        return None
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream
    return log


def data_folder(args) -> Path:
    # It keeps the earlier name (AgentSim/Agent Sim), so chats and settings stay where they are.
    QCoreApplication.setOrganizationName("AgentSim")
    QCoreApplication.setApplicationName("Agent Sim")
    return args.data_dir or named_folder() or Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))


def end_the_app(args) -> int:
    """--quit. It opens nothing, so it works where the libraries of a desktop are missing, as the app that a terminal has started does."""
    from .one_app import ask_running_instance
    program, directory = QCoreApplication(sys.argv[:1]), data_folder(args)  # noqa: F841 - Qt's sockets need the program to be there
    return 0 if not ask_running_instance(directory, b"quit") or QLockFile(str(directory / "desktop.lock")).tryLock(20_000) else 1


def main():
    parser = argparse.ArgumentParser(description="Workroom Agent")
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--engine-path", default="")
    parser.add_argument("--project", default="")
    parser.add_argument("--smoke-test", type=Path, metavar="OUTPUT_DIR", help="Save a UI screenshot and boot report, then exit")
    parser.add_argument("--qt-window", action="store_true", help="Use the slower built-in Qt window instead of Chrome or Edge")
    parser.add_argument("--browser", choices=["auto", "chrome", "edge"], default="auto", help="Browser that draws the interface")
    parser.add_argument("--server", action="store_true",
                        help="No window: the webhooks, notification channels and agents only (on a server)")
    parser.add_argument("--for-console", action="store_true", help=argparse.SUPPRESS)  # started by one (console_host.py)
    parser.add_argument("--screen", action="store_true",
                        help="Select something on the screen and ask about it, in the app already running if there is one")
    parser.add_argument("--quit", action="store_true", help="End the app that runs on this data folder, with or without a window (for the uninstaller)")
    # Taken by sim_gui/launch.py before Qt loads; listed here so --help shows them.
    parser.add_argument("--cli", action="store_true",
                        help="The engine's console in this terminal instead of the window (main.py --cli --help: its options)")
    parser.add_argument("-V", "--version", action="version", version=f"Workroom Agent {VERSION}")
    args = parser.parse_args()
    if args.quit:
        return end_the_app(args)
    screen, far = (any(os.environ.get(name) for name in names) for names in (("DISPLAY", "WAYLAND_DISPLAY"), ("SSH_CONNECTION", "SSH_TTY")))
    # A server needs no screen, and one that is named may be long gone. The one an SSH line brings along (ssh -X) goes with it, and an app
    # that was started for a console would go too.
    screenless = sys.platform.startswith("linux") and "QT_QPA_PLATFORM" not in os.environ and (args.server or args.for_console and (far or not screen))
    if screenless:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    elif args.for_console and sys.platform == "darwin":
        os.environ["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"  # no icon in the Dock for an app without a window
    if __version_info__ < (6, 10, 3):
        if sys.stderr is None:  # no console (pythonw.exe): main.py shows it in a message box
            raise RuntimeError("PySide6 6.10.3+ is required. Run setup.bat, then start.bat.")
        print("PySide6 6.10.3+ is required. Run setup.bat, then start.bat.", file=sys.stderr)
        return 1
    if MISSING and not args.server and not args.for_console:
        raise ImportError(MISSING)  # launch.py says it in words
    browser = None
    if not (args.qt_window or args.smoke_test or args.server or args.for_console):
        from .web_host import run as run_in_browser
        browser = find_browser(args.browser)
    if browser is None and not args.server and not args.for_console:
        configure_renderer("auto" if os.environ.get("AGENT_SIM_GPU") == "1" else "software")
        # Qt WebEngine must be loaded before QApplication exists.
        from . import qt_window  # noqa: F401
        from .launch import fonts, no_fonts
        if not fonts():
            return no_fonts()
    if not args.server and not MISSING:
        QApplication.setApplicationDisplayName("Workroom Agent")
        # Windows: the taskbar and notifications know the app by its own id (win_identity.py);
        # it has to be set before the first window or tray icon.
        from .win_identity import use_app_id
        use_app_id()
    if MISSING:  # a server without the libraries of a desktop
        app = QCoreApplication(sys.argv[:1])
    else:
        from .launch import qt_ends_in_words
        with qt_ends_in_words(NO_SCREEN if args.for_console else 0):
            app = QApplication(sys.argv[:1])
        app.setQuitOnLastWindowClosed(not args.server and not args.for_console)
        app.setWindowIcon(app_icon())
    if screenless and screen:
        del os.environ["QT_QPA_PLATFORM"]  # what the agents start may show itself there
    directory = data_folder(args)
    directory.mkdir(parents=True, exist_ok=True)
    log_output(directory)
    starter = sys.stderr  # who has started the app reads there why it does not go on (console/link.py)
    lock = QLockFile(str(directory / "desktop.lock"))
    try:
        settings = Settings(directory, args.engine_path)
        if not args.server and not MISSING:
            i18n.turn_windows(settings.values.get("language"))
        if not lock.tryLock(100):
            if args.server or args.for_console:
                print(f"Workroom Agent already runs on {directory}", file=sys.stderr)
                return TAKEN if args.for_console else 1
            # The app already runs on this data folder (maybe only in the tray): it shows its window.
            from .one_app import ask_running_instance
            told = ask_running_instance(directory, b"screen" if args.screen else b"show")
            # One without a window, started for a terminal, may leave its place to this start.
            if told != "take" or not lock.tryLock(30_000):
                if told is not True:
                    QMessageBox.information(None, "Workroom Agent", settings.text("consoleHoldsIt" if told == "busy" else "alreadyOpen"))
                return 0
            settings = Settings(directory, args.engine_path)
        if args.project:
            project = Path(args.project).expanduser().resolve(strict=True)
            if not project.is_dir():
                raise ValueError("--project must be a directory")
            settings.values["default_project"] = str(project)
        if args.server:
            result = run_server(app, settings)
            lock.unlock()
            return result
        if os.name != "nt":  # Windows ends a program without a word to it
            ends_when_told(app)
        if args.for_console:
            log_output(directory, whole=True)
            from .console_host import run_for_consoles
            result = run_for_consoles(settings, lambda: start_bridge(settings), FRONTEND, app_icon, lambda: find_browser(args.browser))
            lock.unlock()
            return result
        if browser:
            app.setQuitOnLastWindowClosed(False)
            result = run_in_browser(settings, lambda: start_bridge(settings), FRONTEND, app_icon(), browser, args.screen)
            lock.unlock()
            return result
        from .qt_window import Window
        window = Window(settings, args.smoke_test)
    except Exception as exc:
        if args.server or args.for_console:
            for reader in {id(stream): stream for stream in (starter, sys.stderr)}.values():
                print(f"Workroom Agent: {exc}", file=reader)
        else:
            QMessageBox.critical(None, "Workroom Agent", str(exc))
        return 1
    window.show()
    result = app.exec()
    lock.unlock()
    return result
