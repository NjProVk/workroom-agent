"""Linux accessibility through AT-SPI2 (GObject introspection ``gi.repository.Atspi``).

Needs the system packages ``at-spi2-core`` and ``python-gobject`` (Manjaro: ``sudo pacman -S
at-spi2-core python-gobject``) and a virtualenv created with ``--system-site-packages`` so that
``gi`` is importable. Without them the server works, but without ui_elements/ui_action.

Coordinates: on X11 AT-SPI reports screen coordinates. On Wayland most toolkits report
window-relative coordinates, so element bounds are not reliable there.
"""

from __future__ import annotations

import concurrent.futures
import logging
import threading
import time
from typing import Any

from ...errors import DesktopError, ErrorCode
from ...geometry import Rect
from ..base import AccessibilityBackend, ElementData, WindowInfo

log = logging.getLogger(__name__)

ROLE_MAP = {
    "push button": "button", "toggle button": "button", "button": "button", "check box": "checkbox",
    "radio button": "radiobutton", "combo box": "combobox", "text": "edit", "entry": "edit",
    "password text": "edit", "terminal": "edit", "label": "text", "static": "text", "heading": "text",
    "paragraph": "text", "link": "hyperlink", "list item": "listitem", "list": "list", "list box": "list",
    "menu item": "menuitem", "check menu item": "menuitem", "radio menu item": "menuitem", "menu": "menu",
    "menu bar": "menubar", "page tab": "tabitem", "page tab list": "tab", "tree item": "treeitem",
    "tree": "tree", "tree table": "tree", "table": "table", "table cell": "dataitem", "table row": "dataitem",
    "slider": "slider", "spin button": "spinner", "scroll bar": "scrollbar", "frame": "window",
    "window": "window", "dialog": "window", "alert": "window", "panel": "pane", "filler": "pane",
    "document web": "document", "document frame": "document", "document text": "document",
    "tool bar": "toolbar", "status bar": "statusbar", "image": "image", "icon": "image", "section": "group",
    "progress bar": "progressbar", "separator": "separator", "tool tip": "tooltip", "header": "header",
    "column header": "headeritem", "row header": "headeritem",
}
_INVOKE_NAMES = ("click", "press", "activate", "jump", "open")


def _gi_atspi():
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    return Atspi


class AtspiAccessibility(AccessibilityBackend):
    name = "atspi"

    def __init__(self, timeout_ms: int = 5000) -> None:
        self.timeout = timeout_ms / 1000.0
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="atspi")
        self._ok: bool | None = None
        self.A = None

    def available(self) -> bool:
        if self._ok is None:
            try:
                self.A = _gi_atspi()
                try:
                    self.A.set_timeout(int(self.timeout * 1000), 2000)
                except Exception:
                    pass
                self._ok = self.A.get_desktop(0) is not None
            except Exception as exc:  # ImportError, GLib.Error
                log.info("AT-SPI unavailable: %s", exc)
                self._ok = False
        return bool(self._ok)

    def _run(self, fn, timeout: float | None = None):
        if not self.available():
            raise DesktopError(ErrorCode.UNSUPPORTED, "AT-SPI is not available (install at-spi2-core + python-gobject)")
        fut = self._pool.submit(fn)
        try:
            return fut.result(timeout=timeout or self.timeout)
        except concurrent.futures.TimeoutError:
            raise DesktopError(ErrorCode.TIMEOUT, "AT-SPI call timed out (application busy?)") from None

    # ------------------------------------------------------------------------ conversion
    def _rect(self, acc) -> Rect | None:
        A = self.A
        try:
            if acc.get_component_iface() is None:
                return None
            r = acc.get_extents(A.CoordType.SCREEN)
        except Exception:
            return None
        if r is None or r.width <= 0 or r.height <= 0:
            return None
        return Rect(int(r.x), int(r.y), int(r.width), int(r.height))

    def _data(self, acc, depth: int, path: tuple, pid: int | None) -> ElementData:
        A = self.A
        role_name = (acc.get_role_name() or "").lower()
        role = ROLE_MAP.get(role_name, role_name.replace(" ", "_") or "unknown")
        try:
            ss = acc.get_state_set()
            has = ss.contains
        except Exception:
            has = lambda s: False  # noqa: E731
        actions: list[str] = []
        states: dict[str, Any] = {}
        value = None
        try:
            if acc.get_action_iface() is not None:
                names = [(acc.get_action_name(i) or "").lower() for i in range(acc.get_n_actions())]
                if any(n in _INVOKE_NAMES for n in names):
                    actions.append("invoke")
                if "toggle" in names or role in ("checkbox", "radiobutton"):
                    actions.append("toggle")
                if any("expand" in n or "contract" in n for n in names):
                    actions += ["expand", "collapse"]
                if names:
                    actions.append("default_action")
                    states["default_action"] = names[0]
        except Exception:
            pass
        if has(A.StateType.SELECTABLE):
            actions.append("select")
            states["selected"] = bool(has(A.StateType.SELECTED))
        if has(A.StateType.CHECKABLE) or role in ("checkbox", "radiobutton"):
            states["toggle_state"] = "indeterminate" if has(A.StateType.INDETERMINATE) else ("on" if has(A.StateType.CHECKED) else "off")
        if has(A.StateType.EXPANDABLE):
            states["expand_state"] = "expanded" if has(A.StateType.EXPANDED) else "collapsed"
        is_password = role_name == "password text"
        try:
            if acc.get_text_iface() is not None:
                actions.append("read_text")
                if not is_password:
                    n = acc.get_character_count()
                    value = acc.get_text(0, min(n, 2000))
            if acc.get_editable_text_iface() is not None and has(A.StateType.EDITABLE):
                actions.append("set_value")
            if acc.get_value_iface() is not None:
                states["range_value"] = acc.get_current_value()
                if "set_value" not in actions:
                    actions.append("set_value")
                if value is None:
                    value = str(states["range_value"])
        except Exception:
            pass
        focusable = bool(has(A.StateType.FOCUSABLE))
        if focusable:
            actions.append("focus")
        return ElementData(
            ref=acc, role=role, name=acc.get_name() or "", automation_id="",
            class_name=role_name, rect=self._rect(acc), enabled=bool(has(A.StateType.ENABLED) or has(A.StateType.SENSITIVE)),
            focused=bool(has(A.StateType.FOCUSED)), focusable=focusable,
            offscreen=not bool(has(A.StateType.SHOWING)), value=value, states=states, actions=actions, depth=depth,
            runtime_id=(pid, *path) if pid is not None else None, pid=pid, is_password=is_password,
        )

    def _frame_for(self, window: WindowInfo | None):
        A = self.A
        desktop = A.get_desktop(0)
        best = None
        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            if app is None:
                continue
            try:
                pid = app.get_process_id()
            except Exception:
                continue
            if window is not None and window.pid and pid != window.pid:
                continue
            for j in range(app.get_child_count()):
                fr = app.get_child_at_index(j)
                if fr is None:
                    continue
                try:
                    name = fr.get_name() or ""
                    active = fr.get_state_set().contains(A.StateType.ACTIVE)
                except Exception:
                    continue
                if window is None:
                    if active:
                        return fr, pid
                    continue
                if name == window.title:
                    return fr, pid
                if active or best is None:
                    best = (fr, pid)
        return best if best else (None, None)

    # ------------------------------------------------------------------------ queries
    def elements(self, window, root, *, max_depth, max_elements, deadline):
        def work():
            if root is not None:
                start, pid = root, None
                try:
                    pid = root.get_process_id()
                except Exception:
                    pass
            else:
                start, pid = self._frame_for(window)
            if start is None:
                return []
            out = [self._data(start, 0, (), pid)]
            frontier = [(start, 0, 0, ())]
            while frontier and len(out) < max_elements and time.monotonic() < deadline:
                nxt = []
                for acc, depth, idx, path in frontier:
                    if depth >= max_depth:
                        continue
                    try:
                        n = min(acc.get_child_count(), 500)
                    except Exception:
                        continue
                    for i in range(n):
                        if len(out) >= max_elements or time.monotonic() > deadline:
                            break
                        try:
                            ch = acc.get_child_at_index(i)
                            if ch is None:
                                continue
                            d = self._data(ch, depth + 1, path + (i,), pid)
                        except Exception:
                            continue
                        d.parent_index = idx
                        out.append(d)
                        nxt.append((ch, depth + 1, len(out) - 1, path + (i,)))
                frontier = nxt
            return out

        return self._run(work, timeout=max(1.0, deadline - time.monotonic() + 1.0))

    def _path_of(self, acc) -> tuple:
        path = []
        cur = acc
        for _ in range(40):
            try:
                parent = cur.get_parent()
                if parent is None or parent.get_role_name() == "application":
                    break
                path.append(cur.get_index_in_parent())
                cur = parent
            except Exception:
                break
        return tuple(reversed(path))

    def element_at(self, x, y):
        def work():
            frame, pid = self._frame_for(None)
            if frame is None:
                return []
            A = self.A
            cur = frame
            for _ in range(40):  # descend to the deepest element at the point
                try:
                    nxt = cur.get_accessible_at_point(int(x), int(y), A.CoordType.SCREEN)
                except Exception:
                    nxt = None
                if nxt is None or nxt == cur:
                    break
                cur = nxt
            chain = [self._data(cur, 0, self._path_of(cur), pid)]
            p = cur
            for level in range(1, 4):
                try:
                    p = p.get_parent()
                except Exception:
                    break
                if p is None:
                    break
                chain.append(self._data(p, -level, self._path_of(p), pid))
            return chain

        return self._run(work)

    def focused_element(self):
        def work():
            frame, pid = self._frame_for(None)
            if frame is None:
                return None
            A = self.A
            stack = [(frame, 0)]
            seen = 0
            while stack and seen < 3000:
                acc, depth = stack.pop()
                seen += 1
                try:
                    ss = acc.get_state_set()
                    if ss.contains(A.StateType.FOCUSED):
                        return self._data(acc, depth, self._path_of(acc), pid)
                    if depth < 40 and ss.contains(A.StateType.SHOWING):
                        for i in range(min(acc.get_child_count(), 300)):
                            ch = acc.get_child_at_index(i)
                            if ch is not None:
                                stack.append((ch, depth + 1))
                except Exception:
                    continue
            return None

        return self._run(work)

    def refresh(self, ref):
        def work():
            try:
                if ref.get_state_set().contains(self.A.StateType.DEFUNCT):
                    raise DesktopError(ErrorCode.ELEMENT_STALE, "UI element no longer exists")
                pid = ref.get_process_id()
                return self._data(ref, 0, self._path_of(ref), pid)
            except DesktopError:
                raise
            except Exception as exc:
                raise DesktopError(ErrorCode.ELEMENT_STALE, f"UI element is no longer available: {exc}") from exc

        return self._run(work)

    def perform(self, ref, action, value=None):
        A = self.A

        def do_named(names: tuple[str, ...]) -> bool:
            if ref.get_action_iface() is None:
                return False
            all_names = [(ref.get_action_name(i) or "").lower() for i in range(ref.get_n_actions())]
            for want in names:
                for i, n in enumerate(all_names):
                    if n == want or (want in n):
                        return bool(ref.do_action(i))
            return False

        def work():
            info: dict[str, Any] = {}
            if action == "invoke":
                if not do_named(_INVOKE_NAMES):
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element has no press/click action")
            elif action == "toggle":
                if not do_named(("toggle", "click", "press", "activate")):
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element cannot be toggled")
            elif action == "select":
                parent = ref.get_parent()
                if parent is not None and parent.get_selection_iface() is not None:
                    parent.select_child(ref.get_index_in_parent())
                elif not do_named(("select", "click", "activate")):
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element cannot be selected")
            elif action in ("expand", "collapse"):
                if not do_named(("expand or contract", action, "open" if action == "expand" else "close")):
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, f"element cannot {action}")
            elif action == "set_value":
                if value is None:
                    raise DesktopError(ErrorCode.INVALID_ARGUMENT, "set_value requires value")
                if ref.get_editable_text_iface() is not None:
                    ref.set_text_contents(value)
                elif ref.get_value_iface() is not None:
                    ref.set_current_value(float(value))
                else:
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element has no editable value")
            elif action == "focus":
                if ref.get_component_iface() is None or not ref.grab_focus():
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element did not accept focus")
            elif action == "scroll_into_view":
                try:
                    ref.scroll_to(A.ScrollType.ANYWHERE)
                except Exception as exc:
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "scroll_to is not supported") from exc
            elif action == "default_action":
                if ref.get_action_iface() is None or not ref.do_action(0):
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element has no default action")
            else:
                raise DesktopError(ErrorCode.INVALID_ARGUMENT, f"unknown UI action {action!r}")
            info["returned"] = True
            return info

        result: dict[str, Any] = {}
        errors: list[BaseException] = []

        def runner():
            try:
                result.update(work())
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        t = threading.Thread(target=runner, daemon=True)
        t.start()
        t.join(self.timeout)
        if t.is_alive():
            return {"returned": False, "note": "the call has not returned yet (a modal dialog may have opened)"}
        if errors:
            e = errors[0]
            if isinstance(e, DesktopError):
                raise e
            raise DesktopError(ErrorCode.ELEMENT_STALE, f"AT-SPI action failed: {e}") from e
        return result

    def read_text(self, ref, max_chars):
        def work():
            if ref.get_text_iface() is not None:
                n = ref.get_character_count()
                return ref.get_text(0, min(n, max_chars))
            if ref.get_value_iface() is not None:
                return str(ref.get_current_value())
            return None

        return self._run(work)
