"""Serialized, cancellable input execution with held-input bookkeeping.

* All input-producing operations run one at a time (FIFO asyncio lock), so concurrent MCP
  requests can never interleave clicks and keystrokes.
* Every operation receives a :class:`CancelToken`. MCP cancellation, the emergency-stop
  hotkey and "user moved the mouse" all cancel it; the operation stops at the next check.
* Every key/button pressed during an operation is released in ``finally`` – also on errors,
  cancellation and shutdown. Explicit long holds (``hold_input``) are tracked separately,
  reported in every result and auto-released after ``max_hold_seconds``.
"""

from __future__ import annotations

import asyncio
import logging
import math
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar

import anyio
import anyio.to_thread

from .config import Settings
from .errors import DesktopError, ErrorCode
from .keys import KeyCombo, normalize_text, parse_combo
from .platform.base import Platform

log = logging.getLogger(__name__)
T = TypeVar("T")


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()
        self.code: ErrorCode | None = None
        self.reason: str | None = None

    def cancel(self, code: ErrorCode = ErrorCode.CANCELLED, reason: str = "cancelled") -> None:
        if not self._event.is_set():
            self.code, self.reason = code, reason
            self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise DesktopError(self.code or ErrorCode.CANCELLED, self.reason or "cancelled")

    def sleep(self, seconds: float) -> None:
        if seconds <= 0:
            self.check()
            return
        if self._event.wait(seconds):
            self.check()


class InputController:
    def __init__(self, platform: Platform, settings: Settings) -> None:
        self.p = platform
        self.s = settings
        self._lock: asyncio.Lock | None = None
        self._state = threading.RLock()
        self._persistent_keys: dict[str, float] = {}
        self._persistent_buttons: dict[str, float] = {}
        self._transient_keys: list[str] = []
        self._transient_buttons: list[str] = []
        self._estop = threading.Event()
        self._estop_info: dict[str, Any] = {}
        self._active: set[CancelToken] = set()
        self._baseline: tuple[int, int] | None = None
        self._busy = 0
        self._warnings: list[str] = []
        self._watchdog: threading.Thread | None = None
        self._stop = threading.Event()

    # ================================================================================ lifecycle
    def start(self) -> None:
        if self._watchdog is None:
            self._watchdog = threading.Thread(target=self._watch_holds, name="hold-watchdog", daemon=True)
            self._watchdog.start()

    def shutdown(self) -> None:
        self._stop.set()
        for tok in list(self._active):
            tok.cancel(ErrorCode.CANCELLED, "server is shutting down")
        self.release_all("shutdown")

    def _watch_holds(self) -> None:
        while not self._stop.wait(1.0):
            limit = self.s.max_hold_seconds
            if limit <= 0:
                continue
            now = time.monotonic()
            with self._state:
                if self._busy:
                    continue
                expired = [k for k, t in self._persistent_keys.items() if now - t > limit]
                expired_b = [b for b, t in self._persistent_buttons.items() if now - t > limit]
            if expired or expired_b:
                released = self._release(expired, expired_b)
                msg = f"auto-released inputs held longer than {limit:g}s: {', '.join(released)}"
                log.warning(msg)
                with self._state:
                    self._warnings.append(msg)

    # ================================================================================ safety
    @property
    def estop_active(self) -> bool:
        return self._estop.is_set()

    def emergency_stop(self, source: str = "hotkey") -> bool:
        """Toggle the emergency stop. Returns the new state (True = stopped)."""
        if self._estop.is_set():
            if source == "agent" and not self.s.allow_agent_resume:
                return True
            self._estop.clear()
            self._estop_info = {}
            log.warning("emergency stop released (%s)", source)
            try:
                self.p.system.beep("resume")
            except Exception:
                pass
            return False
        self._estop.set()
        self._estop_info = {"since": time.time(), "source": source}
        for tok in list(self._active):
            tok.cancel(ErrorCode.EMERGENCY_STOP, "emergency stop activated by the user")
        released = self.release_all("emergency stop")
        log.warning("EMERGENCY STOP activated (%s); released: %s", source, released)
        try:
            self.p.system.beep("stop")
        except Exception:
            pass
        return True

    def _raise_if_stopped(self) -> None:
        if self._estop.is_set():
            raise DesktopError(
                ErrorCode.EMERGENCY_STOP,
                f"emergency stop is active (press {self.s.estop_hotkey} again to resume)",
                details={"hotkey": self.s.estop_hotkey},
            )

    def check(self, token: CancelToken, *, user: bool = True) -> None:
        """Abort points used between injected events."""
        token.check()
        self._raise_if_stopped()
        if user and self.s.user_interrupt and self._baseline is not None:
            try:
                cx, cy = self.p.screen.cursor_position()
            except DesktopError:
                return
            bx, by = self._baseline
            if math.hypot(cx - bx, cy - by) > self.s.user_interrupt_px:
                token.cancel(ErrorCode.USER_INTERRUPTED, "the user moved the mouse during the action")
                token.check()

    # ================================================================================ runner
    def _get_lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    @property
    def busy(self) -> bool:
        return self._busy > 0

    async def run(self, fn: Callable[[CancelToken], T], *, exclusive: bool, during_stop: bool = False) -> T:
        """Run blocking ``fn(token)`` on a worker thread; exclusive ops are serialized.

        While the emergency stop is active nothing runs unless ``during_stop``: the user has
        taken over, and what they do then (a bank, a private chat) is not captured, read by OCR
        or through accessibility either. Only the state report that shows the stop runs."""
        token = CancelToken()
        lock = self._get_lock() if exclusive else None
        if not during_stop:
            self._raise_if_stopped()
        if exclusive:
            await lock.acquire()  # type: ignore[union-attr]
        done = threading.Event()

        def work() -> T:
            try:
                if exclusive:
                    with self._state:
                        self._busy += 1
                    self._begin_action()
                return fn(token)
            finally:
                if exclusive:
                    try:
                        self.release_transient()
                    finally:
                        with self._state:
                            self._busy -= 1
                done.set()

        self._active.add(token)
        try:
            try:
                if exclusive:
                    self._raise_if_stopped()
                return await anyio.to_thread.run_sync(work, abandon_on_cancel=True)
            except anyio.get_cancelled_exc_class():
                token.cancel(ErrorCode.CANCELLED, "cancelled by the client")
                with anyio.CancelScope(shield=True):
                    await anyio.to_thread.run_sync(done.wait, 5.0)
                    if exclusive:
                        await anyio.to_thread.run_sync(self.release_transient)
                raise
        finally:
            self._active.discard(token)
            if lock is not None:
                lock.release()

    def _begin_action(self) -> None:
        with self._state:
            self._transient_keys.clear()
            self._transient_buttons.clear()
        try:
            self._baseline = self.p.screen.cursor_position()
        except DesktopError:
            self._baseline = None

    def pop_warnings(self) -> list[str]:
        with self._state:
            w, self._warnings = self._warnings, []
        return w

    # ================================================================================ primitives
    def _note_cursor(self, x: int, y: int) -> None:
        self._baseline = (x, y)

    def move(self, token: CancelToken, x: int, y: int, *, check_user: bool = True) -> None:
        self.check(token, user=check_user)
        self.p.input.move(int(x), int(y))
        self._note_cursor(int(x), int(y))

    def move_smooth(self, token: CancelToken, x: int, y: int, duration_ms: int, *, check_user: bool = True) -> None:
        if duration_ms <= 0:
            self.move(token, x, y, check_user=check_user)
            return
        try:
            sx, sy = self.p.screen.cursor_position()
        except DesktopError:
            sx, sy = x, y
        steps = max(2, min(240, int(duration_ms / 12)))
        for i in range(1, steps + 1):
            t = i / steps
            e = t * t * (3 - 2 * t)  # smoothstep easing
            self.move(token, round(sx + (x - sx) * e), round(sy + (y - sy) * e), check_user=check_user)
            if i < steps:
                time.sleep(duration_ms / 1000.0 / steps)

    def button_down(self, token: CancelToken, button: str, *, persistent: bool = False) -> None:
        self.check(token)
        self.p.input.button(button, True)
        with self._state:
            if persistent:
                self._persistent_buttons[button] = time.monotonic()
            else:
                self._transient_buttons.append(button)

    def button_up(self, button: str) -> None:
        self.p.input.button(button, False)
        with self._state:
            self._persistent_buttons.pop(button, None)
            if button in self._transient_buttons:
                self._transient_buttons.remove(button)

    def key_down(self, token: CancelToken, key: str, *, persistent: bool = False) -> None:
        self.check(token, user=False)
        self.p.input.key(key, True)
        with self._state:
            if persistent:
                self._persistent_keys[key] = time.monotonic()
            else:
                self._transient_keys.append(key)

    def key_up(self, key: str) -> None:
        self.p.input.key(key, False)
        with self._state:
            self._persistent_keys.pop(key, None)
            while key in self._transient_keys:
                self._transient_keys.remove(key)

    def tap(self, token: CancelToken, combo: KeyCombo) -> None:
        """Press modifiers + key and release everything, atomically where the backend allows."""
        self.check(token, user=False)
        tap_combo = getattr(self.p.input, "tap_combo", None)
        if tap_combo is not None:
            tap_combo(list(combo.modifiers), combo.key)
            return
        pressed: list[str] = []
        try:
            for k in combo.all_keys:
                self.key_down(token, k)
                pressed.append(k)
            time.sleep(0.01)
        finally:
            for k in reversed(pressed):
                self.key_up(k)

    def wheel(self, token: CancelToken, dx: float, dy: float) -> None:
        self.check(token)
        self.p.input.wheel(dx, dy)

    def type_text(
        self,
        token: CancelToken,
        text: str,
        *,
        newline: str = "enter",
        chunk: int | None = None,
        char_delay_ms: int | None = None,
        guard: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        """Type text exactly. Newlines become key presses (Enter / Shift+Enter / Ctrl+Enter),
        tabs become Tab presses; other control characters are dropped. ``guard`` runs before
        every chunk and key press and raises to stop the rest (the target lost the focus)."""
        text = normalize_text(text)
        chunk = max(1, chunk or self.s.type_chunk_chars)
        delay = (self.s.type_char_delay_ms if char_delay_ms is None else char_delay_ms) / 1000.0
        nl_combo = parse_combo({"enter": "enter", "shift_enter": "shift+enter", "ctrl_enter": "ctrl+enter"}[newline])
        tab_combo = parse_combo("tab")
        typed = dropped = 0
        buf: list[str] = []

        def ready() -> None:
            self.check(token)
            if guard is not None:
                guard()

        def flush() -> None:
            nonlocal typed
            s = "".join(buf)
            buf.clear()
            for i in range(0, len(s), chunk):
                part = s[i : i + chunk]
                ready()
                self.p.input.type_chars(part)
                typed += len(part)
                if delay:
                    time.sleep(delay * len(part))

        try:
            for ch in text:
                if ch == "\n" or ch == "\t":
                    flush()
                    ready()
                    self.tap(token, nl_combo if ch == "\n" else tab_combo)
                    typed += 1
                    time.sleep(max(delay, 0.01))
                elif ord(ch) < 32 or ord(ch) == 127:
                    dropped += 1
                else:
                    buf.append(ch)
            flush()
        except DesktopError as exc:
            exc.details = {**exc.details, "typed_chars": typed}  # what already went out
            raise
        return {"typed_chars": typed, "dropped_control_chars": dropped}

    # ================================================================================ release
    def _release(self, keys: list[str], buttons: list[str]) -> list[str]:
        released: list[str] = []
        for b in buttons:
            try:
                self.p.input.button(b, False)
                released.append(f"mouse:{b}")
            except Exception:
                log.exception("failed to release mouse button %s", b)
        for k in reversed(keys):
            try:
                self.p.input.key(k, False)
                released.append(k)
            except Exception:
                log.exception("failed to release key %s", k)
        with self._state:
            for k in keys:
                self._persistent_keys.pop(k, None)
                while k in self._transient_keys:
                    self._transient_keys.remove(k)
            for b in buttons:
                self._persistent_buttons.pop(b, None)
                while b in self._transient_buttons:
                    self._transient_buttons.remove(b)
        return released

    def release_transient(self) -> list[str]:
        with self._state:
            keys = list(dict.fromkeys(self._transient_keys))
            buttons = list(dict.fromkeys(self._transient_buttons))
        if not keys and not buttons:
            return []
        return self._release(keys, buttons)

    def release_all(self, reason: str = "") -> list[str]:
        with self._state:
            keys = list(dict.fromkeys(self._transient_keys + list(self._persistent_keys)))
            buttons = list(dict.fromkeys(self._transient_buttons + list(self._persistent_buttons)))
        if not keys and not buttons:
            return []
        released = self._release(keys, buttons)
        if released:
            log.info("released held inputs (%s): %s", reason, released)
        return released

    def held(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._state:
            return {
                "keys": {k: round(now - t, 1) for k, t in self._persistent_keys.items()},
                "mouse_buttons": {b: round(now - t, 1) for b, t in self._persistent_buttons.items()},
            }

    def held_brief(self) -> list[str]:
        with self._state:
            return list(self._persistent_keys) + [f"mouse:{b}" for b in self._persistent_buttons]
