"""Machine-readable errors returned to the MCP client.

Every failure that the model should be able to react to is a :class:`DesktopError`
with a stable ``code``. The MCP layer turns it into a ``CallToolResult`` with
``is_error=True`` and a JSON body ``{"error": {...}}``.
"""

from __future__ import annotations

from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    OUT_OF_BOUNDS = "OUT_OF_BOUNDS"
    OBSERVATION_NOT_FOUND = "OBSERVATION_NOT_FOUND"
    DISPLAY_CHANGED = "DISPLAY_CHANGED"
    TARGET_CHANGED = "TARGET_CHANGED"
    TARGET_OCCLUDED = "TARGET_OCCLUDED"
    WINDOW_NOT_FOUND = "WINDOW_NOT_FOUND"
    WINDOW_NOT_RESPONDING = "WINDOW_NOT_RESPONDING"
    ELEMENT_NOT_FOUND = "ELEMENT_NOT_FOUND"
    ELEMENT_STALE = "ELEMENT_STALE"
    ACTION_NOT_SUPPORTED = "ACTION_NOT_SUPPORTED"
    FOCUS_FAILED = "FOCUS_FAILED"
    FOCUS_LOST = "FOCUS_LOST"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    SECURE_DESKTOP = "SECURE_DESKTOP"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    EMERGENCY_STOP = "EMERGENCY_STOP"
    USER_INTERRUPTED = "USER_INTERRUPTED"
    UNSUPPORTED = "UNSUPPORTED"
    CAPTURE_FAILED = "CAPTURE_FAILED"
    INPUT_FAILED = "INPUT_FAILED"
    LAUNCH_FAILED = "LAUNCH_FAILED"
    CLIPBOARD_UNAVAILABLE = "CLIPBOARD_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


# code -> (retryable, default suggestion for the model)
_DEFAULTS: dict[ErrorCode, tuple[bool, str]] = {
    ErrorCode.INVALID_ARGUMENT: (False, "Fix the arguments according to the tool schema and call again."),
    ErrorCode.OUT_OF_BOUNDS: (False, "Use coordinates inside the image (0..width-1, 0..height-1) or inside a monitor."),
    ErrorCode.OBSERVATION_NOT_FOUND: (True, "Take a new screenshot and use its observation_id."),
    ErrorCode.DISPLAY_CHANGED: (True, "Monitor layout or resolution changed. Take a new screenshot."),
    ErrorCode.TARGET_CHANGED: (True, "The screen changed since the observation. Take a new screenshot and re-locate the target, or pass verify_target=false if you are sure."),
    ErrorCode.TARGET_OCCLUDED: (True, "Another window covers the target. Activate the target window or close the covering one, then retry."),
    ErrorCode.WINDOW_NOT_FOUND: (True, "The window no longer exists. Call desktop_state to get the current window list."),
    ErrorCode.WINDOW_NOT_RESPONDING: (True, "The application is not responding. Wait (wait_for) and retry, or ask the user."),
    ErrorCode.ELEMENT_NOT_FOUND: (True, "Call ui_elements again or fall back to screenshot coordinates."),
    ErrorCode.ELEMENT_STALE: (True, "The UI element disappeared or was rebuilt. Call ui_elements again to get fresh element ids."),
    ErrorCode.ACTION_NOT_SUPPORTED: (False, "Use another action for this element (see its 'actions') or click it by coordinates."),
    ErrorCode.FOCUS_FAILED: (True, "Windows refused to change focus. Click inside the target window or ask the user to bring it to front."),
    ErrorCode.FOCUS_LOST: (False, "Another window came to the front during the action, so the rest of the input was not sent (details say how much was). Take a screenshot and ask the user before continuing; pass window_id to aim at the intended window."),
    ErrorCode.PERMISSION_DENIED: (False, "The target is protected by OS permissions (e.g. runs as administrator). Do not try to bypass it; ask the user."),
    ErrorCode.SECURE_DESKTOP: (True, "A secure desktop is active (UAC prompt, lock screen, Ctrl+Alt+Del). Only the user can interact with it; ask them."),
    ErrorCode.TIMEOUT: (True, "The condition was not met in time. Take a screenshot to see the actual state."),
    ErrorCode.CANCELLED: (True, "The operation was cancelled. Observe the screen before continuing."),
    ErrorCode.EMERGENCY_STOP: (False, "The user activated the emergency stop. Stop and ask the user before doing anything else."),
    ErrorCode.USER_INTERRUPTED: (True, "The user moved the mouse during the action and took over. Observe the screen and ask before continuing."),
    ErrorCode.UNSUPPORTED: (False, "This capability is not available on this platform/session. Use screenshot + coordinates instead."),
    ErrorCode.CAPTURE_FAILED: (True, "Screen capture failed. Retry; check desktop_state.capabilities."),
    ErrorCode.INPUT_FAILED: (True, "The OS rejected the injected input. Check desktop_state for secure desktop / permission problems."),
    ErrorCode.LAUNCH_FAILED: (False, "Check the program name/path or URL."),
    ErrorCode.CLIPBOARD_UNAVAILABLE: (True, "Another program holds the clipboard. Retry, or use method='type'."),
    ErrorCode.INTERNAL_ERROR: (True, "Unexpected server error. Retry once; if it repeats, report to the user."),
}


class DesktopError(Exception):
    """An error with a stable machine-readable code."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        retryable: bool | None = None,
        suggestion: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        default_retryable, default_suggestion = _DEFAULTS.get(code, (False, ""))
        self.code = code
        self.message = message
        self.retryable = default_retryable if retryable is None else retryable
        self.suggestion = suggestion or default_suggestion
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "code": self.code.value,
            "message": self.message,
            "retryable": self.retryable,
            "suggestion": self.suggestion,
        }
        if self.details:
            body["details"] = self.details
        return body

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"DesktopError({self.code.value}, {self.message!r})"


def invalid(message: str, **details: Any) -> DesktopError:
    return DesktopError(ErrorCode.INVALID_ARGUMENT, message, details=details or None)


def unsupported(message: str, **details: Any) -> DesktopError:
    return DesktopError(ErrorCode.UNSUPPORTED, message, details=details or None)
