"""Platform abstraction: what every OS backend must (or may) provide.

The MCP layer and the core services only talk to these interfaces. All methods
are synchronous and may block; the core runs them on worker threads.
Optional capabilities raise ``DesktopError(UNSUPPORTED)`` by default.
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from typing import Any, Callable

from PIL import Image

from ..errors import DesktopError, ErrorCode, unsupported
from ..geometry import Rect


@dataclass
class MonitorInfo:
    index: int
    name: str
    bounds: Rect
    work_area: Rect
    primary: bool
    dpi: int = 96
    scale: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "name": self.name,
            "primary": self.primary,
            "bounds": self.bounds.to_dict(),
            "work_area": self.work_area.to_dict(),
            "dpi": self.dpi,
            "scale_factor": round(self.scale, 3),
        }


@dataclass
class WindowInfo:
    id: str
    handle: int
    title: str
    rect: Rect  # visible frame in screen px
    pid: int | None = None
    process: str | None = None
    class_name: str | None = None
    client_rect: Rect | None = None
    state: str = "normal"  # normal | minimized | maximized | fullscreen | hidden
    foreground: bool = False
    z: int = 0  # 0 = topmost in the z-order list
    topmost: bool = False
    elevated: bool | None = None
    responding: bool = True
    monitor: int | None = None
    dpi: int | None = None
    kind: str = "app"  # app | dialog | popup | tool | shell | desktop
    on_current_desktop: bool = True
    click_through: bool = False  # overlay that does not receive clicks

    def to_dict(self, brief: bool = False) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "process": self.process,
            "state": self.state,
            "rect": self.rect.to_dict(),
            "foreground": self.foreground,
        }
        if brief:
            return d
        d.update(
            {
                "pid": self.pid,
                "class_name": self.class_name,
                "kind": self.kind,
                "z_order": self.z,
                "monitor": self.monitor,
                "topmost": self.topmost,
                "responding": self.responding,
            }
        )
        if self.client_rect is not None:
            d["client_rect"] = self.client_rect.to_dict()
        if self.dpi:
            d["dpi"] = self.dpi
        if self.elevated is not None:
            d["elevated"] = self.elevated
        if not self.on_current_desktop:
            d["on_current_desktop"] = False
        return d


@dataclass
class ElementData:
    """A UI element as reported by an accessibility backend (UIA / AT-SPI)."""

    ref: Any  # backend object (COM pointer / Atspi.Accessible)
    role: str
    name: str = ""
    automation_id: str = ""
    class_name: str = ""
    rect: Rect | None = None
    enabled: bool = True
    focused: bool = False
    focusable: bool = False
    offscreen: bool = False
    value: str | None = None
    states: dict[str, Any] = field(default_factory=dict)
    actions: list[str] = field(default_factory=list)
    depth: int = 0
    window_handle: int | None = None
    runtime_id: tuple | None = None
    pid: int | None = None
    parent_index: int | None = None  # index in the same result list (tree output)
    is_password: bool = False


INTERACTIVE_ROLES = frozenset(
    {
        "button", "checkbox", "combobox", "edit", "hyperlink", "link", "listitem", "menuitem",
        "radiobutton", "slider", "spinner", "spinbutton", "tabitem", "treeitem", "splitbutton",
        "dataitem", "headeritem", "scrollbar", "document", "entry", "text_input", "toggle_button",
        "push_button", "check_box", "radio_button", "combo_box", "list_item", "menu_item", "page_tab",
        "tree_item", "table_cell", "password_text", "spin_button", "toggle button", "push button",
        "check box", "radio button", "combo box", "list item", "menu item", "page tab", "tree item",
        "table cell", "password text", "spin button", "text", "terminal",
    }
)


# ----------------------------------------------------------------------------------------------
# Backend interfaces
# ----------------------------------------------------------------------------------------------


class ScreenBackend:
    def monitors(self) -> list[MonitorInfo]:
        raise NotImplementedError

    def capture(self, rect: Rect) -> Image.Image:
        """Capture a screen rectangle (physical px) as an RGB image of exactly rect.width x rect.height."""
        raise NotImplementedError

    def capture_window_content(self, window: WindowInfo) -> Image.Image:
        """Render a window's own content even if covered by other windows (optional)."""
        raise unsupported("capturing covered window content is not supported on this platform")

    def cursor_position(self) -> tuple[int, int]:
        raise NotImplementedError

    def pixel(self, x: int, y: int) -> tuple[int, int, int]:
        img = self.capture(Rect(x, y, 1, 1))
        return img.getpixel((0, 0))  # type: ignore[return-value]


class InputBackend:
    supports_hscroll: bool = True
    supports_unicode_typing: bool = True

    def move(self, x: int, y: int) -> None:
        raise NotImplementedError

    def button(self, button: str, down: bool) -> None:
        raise NotImplementedError

    def wheel(self, dx: float, dy: float) -> None:
        """Scroll by wheel notches. dy > 0 scrolls down (content moves up), dx > 0 scrolls right."""
        raise NotImplementedError

    def key(self, key: str, down: bool) -> None:
        """Press/release a canonical key (see keys.py)."""
        raise NotImplementedError

    def type_chars(self, text: str) -> None:
        """Type characters exactly (no special handling of control chars; caller handles newlines/tabs)."""
        raise NotImplementedError

    def key_state(self, key: str) -> bool | None:
        """Is the key physically/logically down right now? None if unknown."""
        return None

    def double_click_time_ms(self) -> int:
        return 500


class WindowBackend:
    def list_windows(self, include_hidden: bool = False) -> list[WindowInfo]:
        """All top-level windows in z-order (topmost first). Used both for listing and hit-testing."""
        raise NotImplementedError

    def foreground(self) -> WindowInfo | None:
        raise NotImplementedError

    def foreground_handle(self) -> Any:
        """The handle of the window in front, as cheaply as the platform allows (checked before
        each chunk of keystrokes); None when unknown."""
        fg = self.foreground()
        return fg.handle if fg is not None else None

    def same_task(self, handle: Any, original: Any) -> bool:
        """Whether keystrokes meant for window `original` may go on into window `handle`: the
        window itself, or a dialog or popup it owns (Save As after ctrl+s)."""
        return handle == original

    def get(self, window_id: str) -> WindowInfo | None:
        raise NotImplementedError

    def activate(self, window: WindowInfo) -> bool:
        raise NotImplementedError

    def set_state(self, window: WindowInfo, state: str) -> None:
        """state: minimize | maximize | restore"""
        raise NotImplementedError

    def set_bounds(self, window: WindowInfo, rect: Rect) -> None:
        """Move/resize so that the *visible* frame matches rect."""
        raise NotImplementedError

    def close(self, window: WindowInfo) -> None:
        raise NotImplementedError

    def is_hit_testable(self, window: WindowInfo) -> bool:
        """Whether the window can receive clicks (used by window_at)."""
        return window.state not in ("minimized", "hidden") and window.on_current_desktop and not window.click_through

    def window_at(self, x: int, y: int, windows: list[WindowInfo] | None = None) -> WindowInfo | None:
        for w in windows if windows is not None else self.list_windows():
            if self.is_hit_testable(w) and w.rect.contains(x, y):
                return w
        return None


class AccessibilityBackend:
    name: str = "none"

    def available(self) -> bool:
        return False

    def elements(
        self,
        window: WindowInfo | None,
        root: Any | None,
        *,
        max_depth: int,
        max_elements: int,
        deadline: float,
    ) -> list[ElementData]:
        raise unsupported("accessibility tree is not available")

    def element_at(self, x: int, y: int) -> list[ElementData]:
        """Element under the point followed by up to a few ancestors."""
        raise unsupported("accessibility is not available")

    def focused_element(self) -> ElementData | None:
        raise unsupported("accessibility is not available")

    def refresh(self, ref: Any) -> ElementData:
        """Re-read live properties of an element; raise ELEMENT_STALE if gone."""
        raise unsupported("accessibility is not available")

    def perform(self, ref: Any, action: str, value: str | None = None) -> dict[str, Any]:
        raise unsupported("accessibility actions are not available")

    def read_text(self, ref: Any, max_chars: int) -> str | None:
        raise unsupported("accessibility is not available")

    def same_element(self, a: ElementData, b: ElementData) -> bool:
        return a.runtime_id is not None and a.runtime_id == b.runtime_id


class ClipboardBackend:
    def get_text(self) -> str | None:
        raise unsupported("clipboard is not available")

    def set_text(self, text: str, *, private: bool = True) -> None:
        raise unsupported("clipboard is not available")

    def snapshot(self) -> Any:
        """Opaque copy of the current clipboard content (as complete as the platform allows)."""
        raise unsupported("clipboard is not available")

    def restore(self, snap: Any) -> dict[str, Any]:
        raise unsupported("clipboard is not available")


class OcrBackend:
    name: str = "none"

    def available(self) -> bool:
        return False

    def recognize(self, image: Image.Image, languages: list[str] | None = None) -> list[dict[str, Any]]:
        """Return lines: [{text, rect: Rect(image px), words: [{text, rect}]}]"""
        raise unsupported("OCR is not available; install the 'ocr' extra (Windows) or tesseract (Linux)")


class SystemBackend:
    def check_input_allowed(self, target: WindowInfo | None) -> None:
        """Raise SECURE_DESKTOP / PERMISSION_DENIED when injected input cannot reach the target."""

    def launch(self, target: str, args: list[str], cwd: str | None) -> dict[str, Any]:
        raise unsupported("launching applications is not supported")

    def start_hotkey(self, combo: str, callback: Callable[[], None]) -> tuple[bool, str]:
        """Register a global hotkey; returns (ok, message)."""
        return False, "global hotkey not supported on this platform"

    def stop_hotkey(self) -> None:
        pass

    def beep(self, kind: str = "stop") -> None:
        pass

    def session_info(self) -> dict[str, Any]:
        return {}

    def user_environment(self) -> dict[str, str]:
        """The user's own default environment, as a program started from the desktop gets it;
        {} where there is no such thing to ask for."""
        return {}


# Set for this server by whoever started it and never meant for the programs it launches: the
# Python path of its own packages (a Python program would import those instead of its own, and
# lose its user site-packages) and the client's own settings.
PRIVATE_VARIABLES = frozenset({"PYTHONPATH", "PYTHONNOUSERSITE"})
PRIVATE_PREFIXES = ("AGENT_SIM_",)


def tidy_environment(environ: MutableMapping[str, str], defaults: Mapping[str, str] | None = None) -> None:
    """Make this process's environment fit to hand on. Every program it launches inherits it, a
    document or app the shell opens for it included, so: the variables set only for this server
    go, and the user's own variables a client left out (ProgramFiles, ProgramData, ComSpec,
    PSModulePath...) come back from `defaults` without replacing anything that is set."""
    for key in list(environ):
        if key.upper() in PRIVATE_VARIABLES or key.upper().startswith(PRIVATE_PREFIXES):
            del environ[key]
    present = {key.upper() for key in environ}
    for key, value in (defaults or {}).items():
        # The user's own PYTHONPATH, if they have one, is theirs and comes back with the rest.
        if key and key.upper() not in present and not key.upper().startswith(PRIVATE_PREFIXES):
            environ[key] = value
            present.add(key.upper())


@dataclass
class Platform:
    name: str
    screen: ScreenBackend
    input: InputBackend
    windows: WindowBackend
    accessibility: AccessibilityBackend
    clipboard: ClipboardBackend
    system: SystemBackend
    ocr: OcrBackend
    notes: list[str] = field(default_factory=list)

    def capabilities(self) -> dict[str, Any]:
        caps: dict[str, Any] = {
            "platform": self.name,
            "accessibility": self.accessibility.name if self.accessibility.available() else None,
            "ocr": self.ocr.name if self.ocr.available() else None,
            "horizontal_scroll": self.input.supports_hscroll,
            "unicode_typing": self.input.supports_unicode_typing,
        }
        if self.notes:
            caps["notes"] = self.notes
        return caps


def require(cond: bool, code: ErrorCode, message: str, **details: Any) -> None:
    if not cond:
        raise DesktopError(code, message, details=details or None)
