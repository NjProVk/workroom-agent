"""Startup / runtime debug tracing for slow MCP and agent turns."""
from __future__ import annotations

import sys
import time
from contextlib import contextmanager
from typing import Iterator

_enabled = False
_t0 = time.perf_counter()


def set_debug(enabled: bool) -> None:
    global _enabled, _t0
    _enabled = bool(enabled)
    _t0 = time.perf_counter()


def is_debug() -> bool:
    return _enabled


def elapsed() -> float:
    return time.perf_counter() - _t0


def debug(msg: str) -> None:
    if not _enabled:
        return
    line = f"[debug +{elapsed():6.2f}s] {msg}"
    print(line, file=sys.stderr, flush=True)


@contextmanager
def debug_span(name: str) -> Iterator[None]:
    """Log start + duration of a named step (no-op when debug is off)."""
    if not _enabled:
        yield
        return
    debug(f"{name} …")
    t = time.perf_counter()
    try:
        yield
    except Exception as exc:
        debug(f"{name} FAILED after {time.perf_counter() - t:.2f}s: {type(exc).__name__}: {exc}")
        raise
    else:
        debug(f"{name} done ({time.perf_counter() - t:.2f}s)")


def ignored(where: str, error: BaseException) -> None:
    """An error deliberately passed over (best-effort cleanup, an optional extra), shown with --debug."""
    if _enabled:
        debug(f"ignored at {where}: {type(error).__name__}: {error}")
