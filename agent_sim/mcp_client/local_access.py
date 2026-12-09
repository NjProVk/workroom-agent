"""Addresses on this computer or the local network that the network server may reach.

The network server refuses loopback and private (LAN) addresses unless they are allowed. Besides
AGENT_WEB_ALLOW_HOSTS, fixed when it starts, it reads the file AGENT_WEB_ALLOW_FILE names on every
request. This module writes that file: the user's own list (from the host program's settings) and
what the user allowed in this session, so an approval takes effect without restarting the server.

A refusal the server gives before anything was sent carries the address as it can be allowed
({{local-address: host:port}}); the MCP wrapper asks the user about it and calls again.
"""
from __future__ import annotations

import atexit
from collections import Counter
from contextlib import contextmanager
import os
from pathlib import Path
import re
import tempfile
import threading
import time

ENV = "AGENT_WEB_ALLOW_FILE"
MARK = re.compile(r"\{\{local-address: ([^{}\s]{1,300})\}\}")
# The network server's tools whose refusals are asked about.
TOOLS = frozenset({"http_request", "http_download", "check_internet"})

_lock = threading.RLock()
_listed: list[str] = []      # the user's list (Settings)
_session: set[str] = set()   # allowed for the rest of this session
_once: Counter = Counter()   # allowed for a call in progress


def allow_file() -> Path:
    """The file the network server reads. The host program names it (a chat's own folder); an
    engine run without one gets a file of its own in the temporary folder."""
    named = os.environ.get(ENV, "").strip()
    if named:
        return Path(named)
    path = Path(tempfile.gettempdir()) / f"agent_sim_web_allow_{os.getpid()}.txt"
    os.environ[ENV] = str(path)
    atexit.register(lambda: path.unlink(missing_ok=True))
    return path


def address_in(result) -> str:
    """The address a network tool's refusal asks the user about, or ''."""
    match = MARK.search(result if isinstance(result, str) else str(result))
    return match.group(1) if match else ""


def allowed(address: str) -> bool:
    with _lock:
        return address in _session or address in _listed


def set_listed(entries) -> None:
    """The user's own list, as the host program's settings hold it."""
    global _listed
    with _lock:
        _listed = list(dict.fromkeys(str(row).strip() for row in entries or [] if str(row).strip()))
        _write()


def allow_for_session(address: str) -> None:
    with _lock:
        _session.add(address)
        _write()


@contextmanager
def allowed_once(address: str):
    """The address allowed for one call: in the file while the call runs."""
    with _lock:
        _once[address] += 1
        _write()
    try:
        yield
    finally:
        with _lock:
            _once[address] -= 1
            if _once[address] <= 0:
                del _once[address]
            _write()


def reset() -> None:
    """Nothing allowed but the user's list (a new session)."""
    with _lock:
        _session.clear()
        _once.clear()
        _write()


def _write() -> None:
    path = allow_file()
    rows = list(dict.fromkeys([*_listed, *sorted(_session), *_once]))
    text = "".join(row + "\n" for row in rows)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        for attempt in range(5):
            try:
                os.replace(temporary, path)  # the server never reads half a file
                return
            except PermissionError:  # Windows: the server has it open for a moment
                time.sleep(0.02 * (attempt + 1))
        path.write_text(text, encoding="utf-8")
        temporary.unlink(missing_ok=True)
    except OSError:
        pass
