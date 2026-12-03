"""Windows UI Automation (UIA) client through comtypes.

All UIA calls run on MTA worker threads with timeouts so that a hung application cannot
block the server. Pattern invocations (which may block until a modal dialog closes) run on
their own short-lived thread.
"""

from __future__ import annotations

import concurrent.futures
import logging
import sys
import threading
import time
from typing import Any, Callable

from ...errors import DesktopError, ErrorCode
from ...geometry import Rect
from ..base import AccessibilityBackend, ElementData, WindowInfo

log = logging.getLogger(__name__)

ROLE_BY_CONTROL_TYPE = {
    50000: "button", 50001: "calendar", 50002: "checkbox", 50003: "combobox", 50004: "edit",
    50005: "hyperlink", 50006: "image", 50007: "listitem", 50008: "list", 50009: "menu",
    50010: "menubar", 50011: "menuitem", 50012: "progressbar", 50013: "radiobutton",
    50014: "scrollbar", 50015: "slider", 50016: "spinner", 50017: "statusbar", 50018: "tab",
    50019: "tabitem", 50020: "text", 50021: "toolbar", 50022: "tooltip", 50023: "tree",
    50024: "treeitem", 50025: "custom", 50026: "group", 50027: "thumb", 50028: "datagrid",
    50029: "dataitem", 50030: "document", 50031: "splitbutton", 50032: "window", 50033: "pane",
    50034: "header", 50035: "headeritem", 50036: "table", 50037: "titlebar", 50038: "separator",
    50039: "semanticzoom", 50040: "appbar",
}
CONTROL_TYPE_BY_ROLE = {v: k for k, v in ROLE_BY_CONTROL_TYPE.items()}

# Property ids
P_RUNTIME_ID, P_BOUNDS, P_PID, P_CONTROL_TYPE, P_NAME = 30000, 30001, 30002, 30003, 30005
P_HAS_FOCUS, P_FOCUSABLE, P_ENABLED, P_AUTOMATION_ID, P_CLASS = 30008, 30009, 30010, 30011, 30012
P_HWND, P_IS_PASSWORD, P_OFFSCREEN = 30020, 30019, 30022
P_HAS_INVOKE, P_HAS_EXPAND, P_HAS_RANGE, P_HAS_SCROLL, P_HAS_SCROLLITEM = 30031, 30028, 30033, 30034, 30035
P_HAS_SELITEM, P_HAS_TEXT, P_HAS_TOGGLE, P_HAS_VALUE, P_HAS_LEGACY = 30036, 30040, 30041, 30043, 30090
P_VALUE, P_VALUE_RO, P_RANGE_VALUE, P_EXPAND_STATE, P_IS_SELECTED, P_TOGGLE_STATE = 30045, 30046, 30047, 30070, 30079, 30086
P_LEGACY_DEFAULT_ACTION = 30100
P_VSCROLL_PCT, P_HSCROLL_PCT = 30057, 30053

CACHED_PROPS = [
    P_RUNTIME_ID, P_BOUNDS, P_PID, P_CONTROL_TYPE, P_NAME, P_HAS_FOCUS, P_FOCUSABLE, P_ENABLED,
    P_AUTOMATION_ID, P_CLASS, P_HWND, P_IS_PASSWORD, P_OFFSCREEN, P_HAS_INVOKE, P_HAS_EXPAND,
    P_HAS_RANGE, P_HAS_SCROLL, P_HAS_SCROLLITEM, P_HAS_SELITEM, P_HAS_TEXT, P_HAS_TOGGLE, P_HAS_VALUE,
    P_HAS_LEGACY, P_VALUE, P_VALUE_RO, P_RANGE_VALUE, P_EXPAND_STATE, P_IS_SELECTED, P_TOGGLE_STATE,
    P_LEGACY_DEFAULT_ACTION, P_VSCROLL_PCT, P_HSCROLL_PCT,
]

# Pattern ids
PAT_INVOKE, PAT_VALUE, PAT_RANGE, PAT_SCROLL, PAT_EXPAND = 10000, 10002, 10003, 10004, 10005
PAT_SELITEM, PAT_TEXT, PAT_TOGGLE, PAT_SCROLLITEM, PAT_LEGACY = 10010, 10014, 10015, 10017, 10018

TOGGLE_STATES = {0: "off", 1: "on", 2: "indeterminate"}
EXPAND_STATES = {0: "collapsed", 1: "expanded", 2: "partially_expanded", 3: "leaf"}

_mod = None
_mod_lock = threading.Lock()


def _uia_module():
    global _mod
    with _mod_lock:
        if _mod is None:
            if "comtypes" not in sys.modules:
                sys.coinit_flags = 0  # COINIT_MULTITHREADED for the importing thread
            import comtypes.client

            _mod = comtypes.client.GetModule("UIAutomationCore.dll")
    return _mod


def _co_init() -> None:
    import comtypes

    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:
        pass  # already initialised in this thread


def _plain(v: Any) -> Any:
    """Drop UIA 'NotSupported'/'Mixed' sentinels (COM objects) and empty values."""
    if v is None or isinstance(v, (bool, int, float, str, tuple, list)):
        return v
    return None


class UIAccessibility(AccessibilityBackend):
    name = "uia"

    def __init__(self, timeout_ms: int = 5000) -> None:
        self.timeout = timeout_ms / 1000.0
        self._pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=3, thread_name_prefix="uia", initializer=_co_init
        )
        self._auto = None
        self._cr = None
        self._ok: bool | None = None
        self._init_error: str | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------------------- plumbing
    def _ensure(self):
        with self._lock:
            if self._auto is None:
                mod = _uia_module()
                import comtypes.client

                try:
                    auto = comtypes.client.CreateObject(mod.CUIAutomation8, interface=mod.IUIAutomation2)
                    auto.ConnectionTimeout = 2000
                    auto.TransactionTimeout = int(self.timeout * 1000)
                except Exception:
                    auto = comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)
                cr = auto.CreateCacheRequest()
                for pid in CACHED_PROPS:
                    try:
                        cr.AddProperty(pid)
                    except Exception:  # property unknown on old Windows
                        pass
                self._auto, self._cr = auto, cr
            return self._auto, self._cr

    def _run(self, fn: Callable[[], Any], timeout: float | None = None) -> Any:
        fut = self._pool.submit(fn)
        try:
            return fut.result(timeout=timeout or self.timeout)
        except concurrent.futures.TimeoutError:
            raise DesktopError(
                ErrorCode.TIMEOUT,
                "UI Automation call timed out (the application may be busy or hung)",
            ) from None

    def available(self) -> bool:
        if self._ok is None:
            try:
                self._run(lambda: self._ensure(), timeout=15)
                self._ok = True
            except Exception as exc:  # pragma: no cover - environment specific
                self._ok = False
                self._init_error = str(exc)
                log.warning("UI Automation unavailable: %s", exc)
        return bool(self._ok)

    # ------------------------------------------------------------------------------ conversion
    def _data(self, el, depth: int = 0) -> ElementData:
        g = el.GetCachedPropertyValue
        ct = _plain(g(P_CONTROL_TYPE)) or 0
        role = ROLE_BY_CONTROL_TYPE.get(int(ct), f"type{ct}")
        b = _plain(g(P_BOUNDS))
        rect = None
        if b and len(b) == 4 and (b[2] > 0 and b[3] > 0):
            rect = Rect(int(round(b[0])), int(round(b[1])), int(round(b[2])), int(round(b[3])))
        is_password = bool(_plain(g(P_IS_PASSWORD)))
        actions: list[str] = []
        states: dict[str, Any] = {}
        if _plain(g(P_HAS_INVOKE)):
            actions.append("invoke")
        if _plain(g(P_HAS_TOGGLE)):
            actions.append("toggle")
            ts = _plain(g(P_TOGGLE_STATE))
            if ts is not None:
                states["toggle_state"] = TOGGLE_STATES.get(int(ts), str(ts))
        if _plain(g(P_HAS_SELITEM)):
            actions.append("select")
            sel = _plain(g(P_IS_SELECTED))
            if sel is not None:
                states["selected"] = bool(sel)
        if _plain(g(P_HAS_EXPAND)):
            es = _plain(g(P_EXPAND_STATE))
            if es is not None:
                states["expand_state"] = EXPAND_STATES.get(int(es), str(es))
            if es != 3:
                actions += ["expand", "collapse"]
        value = None
        if _plain(g(P_HAS_VALUE)):
            ro = bool(_plain(g(P_VALUE_RO)))
            if not ro:
                actions.append("set_value")
            if not is_password:
                v = _plain(g(P_VALUE))
                if isinstance(v, str):
                    value = v
            states["read_only"] = ro
        if _plain(g(P_HAS_RANGE)):
            rv = _plain(g(P_RANGE_VALUE))
            if rv is not None:
                states["range_value"] = rv
                if value is None:
                    value = str(rv)
        if _plain(g(P_HAS_SCROLL)):
            actions.append("scroll")
            vs = _plain(g(P_VSCROLL_PCT))
            hs = _plain(g(P_HSCROLL_PCT))
            if isinstance(vs, (int, float)) and vs >= 0:
                states["vscroll_percent"] = round(float(vs), 2)
            if isinstance(hs, (int, float)) and hs >= 0:
                states["hscroll_percent"] = round(float(hs), 2)
        if _plain(g(P_HAS_SCROLLITEM)):
            actions.append("scroll_into_view")
        if _plain(g(P_HAS_TEXT)):
            actions.append("read_text")
        focusable = bool(_plain(g(P_FOCUSABLE)))
        if focusable:
            actions.append("focus")
        if _plain(g(P_HAS_LEGACY)):
            da = _plain(g(P_LEGACY_DEFAULT_ACTION))
            if isinstance(da, str) and da:
                actions.append("default_action")
                states["default_action"] = da
        rid = _plain(g(P_RUNTIME_ID))
        hwnd = _plain(g(P_HWND))
        return ElementData(
            ref=el,
            role=role,
            name=(_plain(g(P_NAME)) or ""),
            automation_id=(_plain(g(P_AUTOMATION_ID)) or ""),
            class_name=(_plain(g(P_CLASS)) or ""),
            rect=rect,
            enabled=bool(_plain(g(P_ENABLED))),
            focused=bool(_plain(g(P_HAS_FOCUS))),
            focusable=focusable,
            offscreen=bool(_plain(g(P_OFFSCREEN))),
            value=value,
            states=states,
            actions=actions,
            depth=depth,
            window_handle=int(hwnd) if hwnd else None,
            runtime_id=tuple(rid) if rid else None,
            pid=_plain(g(P_PID)),
            is_password=is_password,
        )

    # --------------------------------------------------------------------------------- queries
    def elements(self, window: WindowInfo | None, root: Any | None, *, max_depth: int, max_elements: int, deadline: float) -> list[ElementData]:
        def work() -> list[ElementData]:
            auto, cr = self._ensure()
            mod = _uia_module()
            if root is not None:
                start = root.BuildUpdatedCache(cr)
            elif window is not None:
                start = auto.ElementFromHandleBuildCache(window.handle, cr)
            else:
                start = auto.GetRootElementBuildCache(cr)
            if not start:
                return []
            out: list[ElementData] = []
            first = self._data(start, 0)
            out.append(first)
            frontier: list[tuple[Any, int, int]] = [(start, 0, 0)]
            cond = auto.ControlViewCondition
            while frontier:
                next_frontier: list[tuple[Any, int, int]] = []
                for el, depth, idx in frontier:
                    if depth >= max_depth or len(out) >= max_elements or time.monotonic() > deadline:
                        continue
                    try:
                        arr = el.FindAllBuildCache(mod.TreeScope_Children, cond, cr)
                    except Exception:
                        continue
                    if not arr:
                        continue
                    for i in range(arr.Length):
                        if len(out) >= max_elements:
                            break
                        child = arr.GetElement(i)
                        try:
                            d = self._data(child, depth + 1)
                        except Exception:
                            continue
                        d.parent_index = idx
                        out.append(d)
                        next_frontier.append((child, depth + 1, len(out) - 1))
                frontier = next_frontier
            return out

        remaining = max(0.5, deadline - time.monotonic() + 1.0)
        return self._run(work, timeout=remaining)

    def element_at(self, x: int, y: int) -> list[ElementData]:
        def work() -> list[ElementData]:
            auto, cr = self._ensure()
            mod = _uia_module()
            el = auto.ElementFromPointBuildCache(mod.tagPOINT(int(x), int(y)), cr)
            if not el:
                return []
            chain = [self._data(el, 0)]
            walker = auto.ControlViewWalker
            cur = el
            for level in range(1, 4):
                try:
                    cur = walker.GetParentElementBuildCache(cur, cr)
                except Exception:
                    break
                if not cur:
                    break
                d = self._data(cur, -level)
                if d.role in ("pane",) and not d.name and level > 1:
                    continue
                chain.append(d)
                if d.role == "window":
                    break
            return chain

        return self._run(work)

    def focused_element(self) -> ElementData | None:
        def work() -> ElementData | None:
            auto, cr = self._ensure()
            el = auto.GetFocusedElementBuildCache(cr)
            return self._data(el) if el else None

        return self._run(work)

    def refresh(self, ref: Any) -> ElementData:
        def work() -> ElementData:
            _auto, cr = self._ensure()
            try:
                el = ref.BuildUpdatedCache(cr)
            except Exception as exc:
                raise DesktopError(ErrorCode.ELEMENT_STALE, "UI element is no longer available") from exc
            if not el:
                raise DesktopError(ErrorCode.ELEMENT_STALE, "UI element is no longer available")
            return self._data(el)

        return self._run(work)

    # --------------------------------------------------------------------------------- actions
    def _pattern(self, ref: Any, pattern_id: int, iface_name: str):
        mod = _uia_module()
        try:
            unk = ref.GetCurrentPattern(pattern_id)
        except Exception as exc:
            raise DesktopError(ErrorCode.ELEMENT_STALE, "UI element is no longer available") from exc
        if not unk:
            return None
        return unk.QueryInterface(getattr(mod, iface_name))

    def perform(self, ref: Any, action: str, value: str | None = None) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            _co_init()
            self._ensure()
            info: dict[str, Any] = {}
            if action == "invoke":
                p = self._pattern(ref, PAT_INVOKE, "IUIAutomationInvokePattern")
                if p is None:
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element does not support Invoke")
                p.Invoke()
            elif action == "toggle":
                p = self._pattern(ref, PAT_TOGGLE, "IUIAutomationTogglePattern")
                if p is None:
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element does not support Toggle")
                p.Toggle()
                info["toggle_state"] = TOGGLE_STATES.get(int(p.CurrentToggleState), "?")
            elif action == "select":
                p = self._pattern(ref, PAT_SELITEM, "IUIAutomationSelectionItemPattern")
                if p is None:
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element does not support SelectionItem")
                p.Select()
                info["selected"] = bool(p.CurrentIsSelected)
            elif action in ("expand", "collapse"):
                p = self._pattern(ref, PAT_EXPAND, "IUIAutomationExpandCollapsePattern")
                if p is None:
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element does not support ExpandCollapse")
                p.Expand() if action == "expand" else p.Collapse()
                info["expand_state"] = EXPAND_STATES.get(int(p.CurrentExpandCollapseState), "?")
            elif action == "set_value":
                if value is None:
                    raise DesktopError(ErrorCode.INVALID_ARGUMENT, "set_value requires 'value'")
                p = self._pattern(ref, PAT_VALUE, "IUIAutomationValuePattern")
                if p is not None and not p.CurrentIsReadOnly:
                    p.SetValue(value)
                    try:
                        info["value_matches"] = (p.CurrentValue == value)
                    except Exception:
                        pass
                else:
                    rp = self._pattern(ref, PAT_RANGE, "IUIAutomationRangeValuePattern")
                    if rp is None:
                        raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element has no writable Value/RangeValue")
                    try:
                        num = float(value)
                    except ValueError:
                        raise DesktopError(ErrorCode.INVALID_ARGUMENT, "range values must be numeric") from None
                    rp.SetValue(num)
                    info["range_value"] = rp.CurrentValue
            elif action == "focus":
                ref.SetFocus()
            elif action == "scroll_into_view":
                p = self._pattern(ref, PAT_SCROLLITEM, "IUIAutomationScrollItemPattern")
                if p is None:
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element does not support ScrollItem")
                p.ScrollIntoView()
            elif action == "default_action":
                p = self._pattern(ref, PAT_LEGACY, "IUIAutomationLegacyIAccessiblePattern")
                if p is None:
                    raise DesktopError(ErrorCode.ACTION_NOT_SUPPORTED, "element has no default action")
                p.DoDefaultAction()
            else:
                raise DesktopError(ErrorCode.INVALID_ARGUMENT, f"unknown UI action {action!r}")
            return info

        # Pattern calls can block until a modal dialog closes: give them their own thread.
        result: dict[str, Any] = {}
        error: list[BaseException] = []

        def runner() -> None:
            try:
                result.update(work())
            except BaseException as exc:  # noqa: BLE001
                error.append(exc)

        t = threading.Thread(target=runner, name=f"uia-{action}", daemon=True)
        t.start()
        t.join(self.timeout)
        if t.is_alive():
            return {"returned": False, "note": "the call has not returned yet (a modal dialog may have opened)"}
        if error:
            exc = error[0]
            if isinstance(exc, DesktopError):
                raise exc
            raise DesktopError(ErrorCode.ELEMENT_STALE, f"UI Automation action failed: {exc}") from exc
        result["returned"] = True
        return result

    def read_text(self, ref: Any, max_chars: int) -> str | None:
        def work() -> str | None:
            p = self._pattern(ref, PAT_TEXT, "IUIAutomationTextPattern")
            if p is not None:
                try:
                    return p.DocumentRange.GetText(max_chars)
                except Exception:
                    pass
            p = self._pattern(ref, PAT_VALUE, "IUIAutomationValuePattern")
            if p is not None:
                try:
                    return p.CurrentValue[:max_chars]
                except Exception:
                    pass
            p = self._pattern(ref, PAT_LEGACY, "IUIAutomationLegacyIAccessiblePattern")
            if p is not None:
                try:
                    v = p.CurrentValue
                    if v:
                        return v[:max_chars]
                except Exception:
                    pass
            return None

        return self._run(work)

    def scroll_percent(self, ref: Any) -> tuple[float | None, float | None]:
        def work():
            p = self._pattern(ref, PAT_SCROLL, "IUIAutomationScrollPattern")
            if p is None:
                return None, None
            return float(p.CurrentHorizontalScrollPercent), float(p.CurrentVerticalScrollPercent)

        return self._run(work)
