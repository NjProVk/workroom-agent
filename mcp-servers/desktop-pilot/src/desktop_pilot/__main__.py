"""Entry point: ``desktop-pilot`` (stdio MCP server) and ``desktop-pilot diagnose``."""

from __future__ import annotations

import argparse
import atexit
import json
import logging
import os
import signal
import sys
import time
from typing import Any

from . import __version__
from .config import Settings


def setup_logging(settings: Settings) -> None:
    # stdout belongs to the MCP protocol: logs go to stderr (and optionally a file) only.
    # Clients may start us with a minimal environment (cp1252 stderr): never fail on Cyrillic titles.
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if settings.log_file:
        handlers.append(logging.FileHandler(settings.log_file, encoding="utf-8"))
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    for noisy in ("comtypes", "PIL", "mcp.server.lowlevel.server", "mcp.shared"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _apply_cli(settings: Settings, args: argparse.Namespace) -> None:
    if args.log_level:
        settings.log_level = args.log_level
    if args.no_hotkey:
        settings.enable_hotkey = False
    if args.hotkey:
        settings.estop_hotkey = args.hotkey
    if args.max_image_edge:
        settings.max_image_edge = args.max_image_edge
    if args.no_user_interrupt:
        settings.user_interrupt = False


def serve(settings: Settings) -> int:
    from .desktop import Desktop
    from .platform import create_platform
    from .platform.base import tidy_environment
    from .server import build_server

    log = logging.getLogger("desktop_pilot")
    platform = create_platform(settings.uia_timeout_ms)
    # Programs it launches inherit this process's environment: give them the user's, not the
    # private Python path this server was started with.
    try:
        tidy_environment(os.environ, platform.system.user_environment())
    except Exception:  # pragma: no cover - never keep the server from starting
        log.warning("could not prepare the environment for launched programs", exc_info=True)
    desk = Desktop(platform, settings)
    mcp, _tools = build_server(desk, settings)
    desk.start()

    stopped = {"done": False}

    def cleanup() -> None:
        if not stopped["done"]:
            stopped["done"] = True
            try:
                desk.shutdown()
            except Exception:  # pragma: no cover
                log.exception("shutdown failed")

    atexit.register(cleanup)

    def on_signal(signum: int, frame: Any) -> None:  # noqa: ARG001
        cleanup()
        raise KeyboardInterrupt

    usr1 = getattr(signal, "SIGUSR1", None)
    if usr1 is not None:  # Linux: `pkill -USR1 -f desktop_pilot` toggles the emergency stop
        try:
            signal.signal(usr1, lambda s, f: desk.ctl.emergency_stop("signal"))
        except (ValueError, OSError):
            pass

    for sig_name in ("SIGTERM", "SIGBREAK", "SIGHUP"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, on_signal)
            except (ValueError, OSError):
                pass

    log.info("desktop-pilot %s on %s; emergency stop: %s", __version__, platform.name,
             settings.estop_hotkey if desk.hotkey_ok else "unavailable")
    try:
        mcp.run("stdio")
    except KeyboardInterrupt:
        pass
    finally:
        cleanup()
    return 0


def diagnose(settings: Settings) -> int:
    """Check every subsystem and print a JSON report (safe: no input is injected)."""
    report: dict[str, Any] = {"version": __version__, "python": sys.version.split()[0], "platform": sys.platform}
    ok = True
    try:
        from .platform import create_platform

        p = create_platform(settings.uia_timeout_ms)
        report["backend"] = p.name
        report["capabilities"] = p.capabilities()
        report["session"] = p.system.session_info()
    except Exception as exc:
        report["backend_error"] = f"{type(exc).__name__}: {exc}"
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1

    def check(name: str, fn) -> None:
        nonlocal ok
        t = time.perf_counter()
        try:
            res = fn()
            report[name] = {"ok": True, "ms": round((time.perf_counter() - t) * 1000, 1), **(res or {})}
        except Exception as exc:  # noqa: BLE001
            ok = False
            report[name] = {"ok": False, "error": f"{type(exc).__name__}: {getattr(exc, 'message', exc)}"}

    check("monitors", lambda: {"monitors": [m.to_dict() for m in p.screen.monitors()]})
    check("capture", lambda: {"size": list(p.screen.capture(p.screen.monitors()[0].bounds).size)})
    check("cursor", lambda: {"position": list(p.screen.cursor_position())})
    check("windows", lambda: {"count": len(p.windows.list_windows()),
                              "foreground": (lambda f: f.title if f else None)(p.windows.foreground())})
    check("input_allowed", lambda: (p.system.check_input_allowed(p.windows.foreground()) or {}))

    def acc() -> dict[str, Any]:
        if not p.accessibility.available():
            raise RuntimeError("accessibility backend not available")
        f = p.accessibility.focused_element()
        return {"backend": p.accessibility.name, "focused_role": f.role if f else None}

    check("accessibility", acc)
    report["ocr"] = {"available": p.ocr.available(), "backend": p.ocr.name,
                     "languages": getattr(p.ocr, "languages", None)}

    def clip() -> dict[str, Any]:
        t = p.clipboard.get_text()
        return {"has_text": t is not None}

    check("clipboard", clip)

    def hotkey() -> dict[str, Any]:
        if not settings.enable_hotkey:
            return {"enabled": False}
        okk, msg = p.system.start_hotkey(settings.estop_hotkey, lambda: None)
        p.system.stop_hotkey()
        if not okk:
            raise RuntimeError(msg)
        return {"hotkey": settings.estop_hotkey}

    check("emergency_hotkey", hotkey)
    report["ok"] = ok
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="desktop-pilot", description="Desktop control MCP server (stdio).")
    parser.add_argument("command", nargs="?", default="serve", choices=["serve", "diagnose"])
    parser.add_argument("--version", action="version", version=f"desktop-pilot {__version__}")
    parser.add_argument("--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--hotkey", help="emergency stop hotkey (default ctrl+alt+end)")
    parser.add_argument("--no-hotkey", action="store_true", help="do not register the emergency stop hotkey")
    parser.add_argument("--no-user-interrupt", action="store_true", help="do not abort actions when the user moves the mouse")
    parser.add_argument("--max-image-edge", type=int, help="max screenshot edge in pixels (default 1568)")
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    _apply_cli(settings, args)
    setup_logging(settings)
    if args.command == "diagnose":
        return diagnose(settings)
    return serve(settings)


if __name__ == "__main__":
    sys.exit(main())
