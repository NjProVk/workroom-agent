"""In-memory state: observations (screenshots + context) and UI element references.

Nothing here is written to disk. Images are kept only for the last few observations
(for change detection), everything is lost when the server exits.
"""

from __future__ import annotations

import hashlib
import itertools
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from PIL import Image

from .errors import DesktopError, ErrorCode
from .geometry import ImageMapping, Rect
from .platform.base import ElementData, MonitorInfo, WindowInfo


def layout_signature(monitors: list[MonitorInfo]) -> str:
    raw = "|".join(f"{m.bounds.to_list()}@{m.dpi}{'p' if m.primary else ''}" for m in monitors)
    return hashlib.sha1(raw.encode()).hexdigest()[:10]


@dataclass
class WindowSnap:
    id: str
    handle: int
    rect: Rect
    title: str
    pid: int | None
    hit_testable: bool


@dataclass
class Observation:
    id: str
    created_mono: float
    created_wall: datetime
    kind: str  # monitor | window | region | all | zoom
    mapping: ImageMapping
    layout_id: str
    window_id: str | None = None
    monitor_index: int | None = None
    windows: list[WindowSnap] = field(default_factory=list)  # z-order snapshot, topmost first
    foreground_id: str | None = None
    image: Image.Image | None = None  # reduced grayscale copy kept for change detection
    image_factor: int = 1
    marks: dict[int, str] = field(default_factory=dict)  # mark number -> element id
    parent_id: str | None = None

    @property
    def age_s(self) -> float:
        return time.monotonic() - self.created_mono

    def window_at(self, x: int, y: int) -> WindowSnap | None:
        for w in self.windows:
            if w.hit_testable and w.rect.contains(x, y):
                return w
        return None


class ObservationStore:
    def __init__(self, history: int = 200, image_history: int = 12) -> None:
        self._items: OrderedDict[str, Observation] = OrderedDict()
        self._history = history
        self._image_history = image_history
        self._counter = itertools.count(1)
        self._lock = threading.Lock()
        self.latest_id: str | None = None

    def new_id(self) -> str:
        return f"obs_{next(self._counter)}"

    def add(self, obs: Observation) -> None:
        with self._lock:
            self._items[obs.id] = obs
            self.latest_id = obs.id
            while len(self._items) > self._history:
                self._items.popitem(last=False)
            # keep images only for the most recent observations
            with_images = [o for o in self._items.values() if o.image is not None]
            for o in with_images[: max(0, len(with_images) - self._image_history)]:
                o.image = None

    def get(self, obs_id: str) -> Observation:
        with self._lock:
            obs = self._items.get(obs_id)
        if obs is None:
            raise DesktopError(
                ErrorCode.OBSERVATION_NOT_FOUND,
                f"unknown or expired observation_id {obs_id!r}",
                details={"latest_observation_id": self.latest_id},
            )
        return obs


@dataclass
class ElementRef:
    id: str
    data: ElementData
    window_id: str | None
    created: float
    observation_id: str | None = None


class ElementRegistry:
    """Maps short ids ("e12") to backend element objects. Ids are never reused."""

    def __init__(self, capacity: int = 4000) -> None:
        self._items: OrderedDict[str, ElementRef] = OrderedDict()
        self._by_runtime: dict[tuple, str] = {}
        self._counter = itertools.count(1)
        self._capacity = capacity
        self._lock = threading.Lock()

    def register(self, data: ElementData, window_id: str | None, observation_id: str | None = None) -> str:
        with self._lock:
            key = (data.runtime_id, window_id) if data.runtime_id else None
            if key and key in self._by_runtime and self._by_runtime[key] in self._items:
                eid = self._by_runtime[key]
                ref = self._items[eid]
                ref.data = data  # refresh the backend object and cached properties
                ref.observation_id = observation_id or ref.observation_id
                self._items.move_to_end(eid)
                return eid
            eid = f"e{next(self._counter)}"
            self._items[eid] = ElementRef(eid, data, window_id, time.monotonic(), observation_id)
            if key:
                self._by_runtime[key] = eid
            while len(self._items) > self._capacity:
                old_id, old = self._items.popitem(last=False)
                if old.data.runtime_id:
                    self._by_runtime.pop((old.data.runtime_id, old.window_id), None)
            return eid

    def get(self, eid: str) -> ElementRef:
        with self._lock:
            ref = self._items.get(eid)
        if ref is None:
            raise DesktopError(
                ErrorCode.ELEMENT_NOT_FOUND,
                f"unknown element_id {eid!r} (ids come from ui_elements / screenshot marks / inspect_point)",
            )
        return ref


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")


def element_summary(eid: str | None, d: ElementData, mapping: ImageMapping | None = None, value_chars: int = 120) -> dict[str, Any]:
    out: dict[str, Any] = {"role": d.role, "name": d.name[:200]}
    if eid:
        out = {"id": eid, **out}
    if d.automation_id:
        out["automation_id"] = d.automation_id[:100]
    if d.value is not None and not d.is_password:
        out["value"] = d.value[:value_chars] + ("…" if len(d.value) > value_chars else "")
    if d.is_password:
        out["password"] = True
    if d.rect is not None:
        out["rect"] = d.rect.to_list()
        cx, cy = d.rect.center
        out["center"] = [cx, cy]
        if mapping is not None:
            ic = mapping.screen_to_image(cx, cy)
            if ic is not None:
                out["center_image"] = list(ic)
    flags = []
    if not d.enabled:
        flags.append("disabled")
    if d.focused:
        flags.append("focused")
    if d.offscreen:
        flags.append("offscreen")
    if flags:
        out["flags"] = flags
    if d.states:
        out["states"] = {k: v for k, v in d.states.items() if k != "read_only" or v}
    if d.actions:
        out["actions"] = d.actions
    return out
