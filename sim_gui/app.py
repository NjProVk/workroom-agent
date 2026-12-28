"""Native Qt shell. UI assets are bundled and work without a web server or Node."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from PySide6 import __version_info__
from PySide6.QtCore import QCoreApplication, Qt, QStandardPaths, QLockFile

from . import i18n
from .qt_parts import MISSING, QApplication, QMessageBox
from .services.settings import Settings

FRONTEND = Path(__file__).parent / "frontend"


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
    bridge = Bridge(settings)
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


def start_bridge(settings):
    """The app behind the window. Its modules are loaded here, while the browser starts (web_host.run)."""
    from .bridge import Bridge
    bridge = Bridge(settings)
    bridge.ready.activate()
    bridge.start_update_checks()  # once a day at most, and only while Settings -> About allows it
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


def log_output(directory: Path, limit: int = 2 * 1024 * 1024):
    """Started without a console (pythonw.exe), what the app prints goes to agent-sim.log in
    its data folder; the previous log is kept as agent-sim.old.log once it grows past limit."""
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
    parser.add_argument("--screen", action="store_true",
                        help="Select something on the screen and ask about it, in the app already running if there is one")
    # Taken by sim_gui/launch.py before Qt loads; listed here so --help shows it.
    parser.add_argument("--cli", action="store_true",
                        help="The engine's console in this terminal instead of the window (main.py --cli --help: its options)")
    args = parser.parse_args()
    screen = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    screenless = args.server and sys.platform.startswith("linux") and "QT_QPA_PLATFORM" not in os.environ
    if screenless:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"  # a server needs no screen, and one that is named may be long gone
    if __version_info__ < (6, 10, 3):
        if sys.stderr is None:  # no console (pythonw.exe): main.py shows it in a message box
            raise RuntimeError("PySide6 6.10.3+ is required. Run setup.bat, then start.bat.")
        print("PySide6 6.10.3+ is required. Run setup.bat, then start.bat.", file=sys.stderr)
        return 1
    if MISSING and not args.server:
        raise ImportError(MISSING)  # launch.py says it in words
    browser = None
    if not (args.qt_window or args.smoke_test or args.server):
        from .web_host import find_browser, run as run_in_browser
        browser = find_browser(args.browser)
    if browser is None and not args.server:
        configure_renderer("auto" if os.environ.get("AGENT_SIM_GPU") == "1" else "software")
        # Qt WebEngine must be loaded before QApplication exists.
        from . import qt_window  # noqa: F401
    # The data folder keeps the earlier name (AgentSim/Agent Sim), so chats and settings stay where they are.
    QCoreApplication.setOrganizationName("AgentSim")
    QCoreApplication.setApplicationName("Agent Sim")
    if not args.server:
        QApplication.setApplicationDisplayName("Workroom Agent")
        # Windows: the taskbar and notifications know the app by its own id (win_identity.py);
        # it has to be set before the first window or tray icon.
        from .win_identity import use_app_id
        use_app_id()
    if MISSING:  # a server without the libraries of a desktop
        app = QCoreApplication(sys.argv[:1])
    else:
        from .launch import qt_ends_in_words
        with qt_ends_in_words():
            app = QApplication(sys.argv[:1])
        app.setQuitOnLastWindowClosed(not args.server)
        app.setWindowIcon(app_icon())
    if screenless and screen:
        del os.environ["QT_QPA_PLATFORM"]  # what the agents start may show itself there
    directory = args.data_dir or Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    directory.mkdir(parents=True, exist_ok=True)
    log_output(directory)
    lock = QLockFile(str(directory / "desktop.lock"))
    try:
        settings = Settings(directory, args.engine_path)
        if not args.server:
            i18n.turn_windows(settings.values.get("language"))
        if not lock.tryLock(100):
            if args.server:
                print(f"Workroom Agent already runs on {directory}", file=sys.stderr)
                return 1
            # The app already runs on this data folder (maybe only in the tray): it shows its window.
            from .web_host import ask_running_instance
            if not ask_running_instance(directory, b"screen" if args.screen else b"show"):
                QMessageBox.information(None, "Workroom Agent", settings.text("alreadyOpen"))
            return 0
        if args.project:
            project = Path(args.project).expanduser().resolve(strict=True)
            if not project.is_dir():
                raise ValueError("--project must be a directory")
            settings.values["default_project"] = str(project)
        if args.server:
            result = run_server(app, settings)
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
        if args.server:
            print(f"Workroom Agent: {exc}", file=sys.stderr)
        else:
            QMessageBox.critical(None, "Workroom Agent", str(exc))
        return 1
    window.show()
    result = app.exec()
    lock.unlock()
    return result
