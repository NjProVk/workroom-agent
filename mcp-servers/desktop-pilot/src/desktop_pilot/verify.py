"""Post-action verification: what observably changed after an action.

A successful injection only proves that the OS accepted the events. The probe captures the
relevant screen region and window state *before* the action (after the pointer has already
moved, so hover effects are excluded), waits for the UI to settle afterwards, and reports
concrete evidence: pixel changes (with bounding box), foreground/window list changes, focus.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from .errors import DesktopError
from .geometry import Rect
from .imaging import diff, map_reduced_bbox, reduce_for_diff

if TYPE_CHECKING:  # pragma: no cover
    from .controller import CancelToken
    from .desktop import Desktop

log = logging.getLogger(__name__)


class ChangeProbe:
    def __init__(self, desk: "Desktop", region: Rect | None, *, watch_windows: bool = True) -> None:
        self.d = desk
        self.region = region
        self.watch_windows = watch_windows
        self.img0 = None
        self.factor = 1
        self.fg0 = None
        self.wins0: dict[str, Any] = {}
        self.error: str | None = None

    def before(self) -> "ChangeProbe":
        try:
            if self.watch_windows:
                wins = self.d.p.windows.list_windows()
                self.wins0 = {w.id: w for w in wins}
                self.fg0 = next((w for w in wins if w.foreground), None) or self.d.p.windows.foreground()
            if self.region is not None and not self.region.empty:
                self.img0, self.factor = reduce_for_diff(self.d.p.screen.capture(self.region))
        except DesktopError as exc:
            self.error = exc.message
        return self

    def _grab(self):
        img, _ = reduce_for_diff(self.d.p.screen.capture(self.region))  # type: ignore[arg-type]
        return img

    def after(self, token: "CancelToken | None" = None, *, settle_timeout_ms: int | None = None) -> dict[str, Any]:
        s = self.d.s
        timeout = (settle_timeout_ms if settle_timeout_ms is not None else s.settle_timeout_ms) / 1000.0
        quiet = s.settle_quiet_ms / 1000.0
        result: dict[str, Any] = {}
        evidence: list[str] = []
        changed = False
        if self.error:
            return {"status": "unverifiable", "reason": self.error}
        start = time.monotonic()
        frame = None
        settled = False
        if self.img0 is not None:
            try:
                time.sleep(0.05)
                prev = self._grab()
                last_change = time.monotonic()
                while time.monotonic() - start < timeout:
                    if token is not None and token.cancelled:
                        break
                    time.sleep(0.04)
                    cur = self._grab()
                    if diff(prev, cur, s.diff_threshold).changed_pixels > s.diff_min_pixels:
                        last_change = time.monotonic()
                    elif time.monotonic() - last_change >= quiet:
                        settled = True
                        prev = cur
                        break
                    prev = cur
                frame = prev
            except DesktopError as exc:
                return {"status": "unverifiable", "reason": exc.message}
            d = diff(self.img0, frame, s.diff_threshold)
            screen: dict[str, Any] = {
                "changed": d.changed_pixels > s.diff_min_pixels,
                "changed_fraction": round(d.fraction, 4),
                "settled": settled,
                "settle_ms": int((time.monotonic() - start) * 1000),
                "region": self.region.to_dict(),  # type: ignore[union-attr]
            }
            if d.bbox is not None and screen["changed"]:
                screen["changed_bbox"] = map_reduced_bbox(d.bbox, self.factor, self.region).to_dict()  # type: ignore[arg-type]
            result["screen"] = screen
            if screen["changed"]:
                changed = True
                evidence.append(f"{screen['changed_fraction'] * 100:.2f}% of the watched region changed")
        if self.watch_windows:
            try:
                wins = self.d.p.windows.list_windows()
                fg1 = next((w for w in wins if w.foreground), None) or self.d.p.windows.foreground()
            except DesktopError:
                wins, fg1 = [], None
            now = {w.id: w for w in wins}
            opened = [w.to_dict(brief=True) for wid, w in now.items() if wid not in self.wins0 and w.title]
            closed = [w.to_dict(brief=True) for wid, w in self.wins0.items() if wid not in now and w.title]
            if opened:
                result["windows_opened"] = opened[:5]
                evidence.append(f"{len(opened)} window(s) opened")
                changed = True
            if closed:
                result["windows_closed"] = closed[:5]
                evidence.append(f"{len(closed)} window(s) closed")
                changed = True
            fg0_id = self.fg0.id if self.fg0 else None
            fg1_id = fg1.id if fg1 else None
            if fg0_id != fg1_id:
                result["foreground_changed"] = {
                    "before": self.fg0.to_dict(brief=True) if self.fg0 else None,
                    "after": fg1.to_dict(brief=True) if fg1 else None,
                }
                evidence.append("foreground window changed")
                changed = True
            elif fg1 is not None:
                result["foreground"] = {"id": fg1.id, "title": fg1.title}
        result["status"] = "changed" if changed else "no_visible_change"
        if evidence:
            result["evidence"] = evidence
        elif self.img0 is None and not self.watch_windows:
            result["status"] = "unverifiable"
        return result


def finish(verification: dict[str, Any] | None, *, confirmed: list[str] | None = None, failed: list[str] | None = None) -> dict[str, Any]:
    """Merge semantic checks (e.g. 'field value contains the typed text') into a probe result."""
    v = dict(verification or {"status": "not_checked"})
    if failed:
        v["status"] = "failed"
        v["failed_checks"] = failed
    elif confirmed:
        v["status"] = "confirmed"
        v["confirmed_checks"] = confirmed
    return v
