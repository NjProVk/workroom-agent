"""Geometry primitives and the image <-> screen coordinate mapping.

Coordinate systems used by the server
-------------------------------------
* **screen** – physical pixels of the virtual desktop (the process is per-monitor
  DPI aware on Windows). The primary monitor's top-left is (0, 0); monitors to the
  left/top of it have negative coordinates.
* **image** – pixels of an image returned by ``screenshot``/``zoom``. Integer pixel
  indices, origin at the image's top-left. Each observation stores the screen
  ``region`` it was captured from and its image size, so the mapping is exact:

      screen_x = region.x + floor((image_x + 0.5) * region.width  / image.width)
      screen_y = region.y + floor((image_y + 0.5) * region.height / image.height)

  i.e. an image pixel maps to the screen pixel under the *centre* of the area it
  covers. With scale 1.0 this is the identity plus the region offset.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True, slots=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @classmethod
    def from_ltrb(cls, left: int, top: int, right: int, bottom: int) -> "Rect":
        return cls(int(left), int(top), max(0, int(right) - int(left)), max(0, int(bottom) - int(top)))

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Rect":
        return cls(int(d["x"]), int(d["y"]), int(d["width"]), int(d["height"]))

    @property
    def right(self) -> int:
        """Exclusive right edge."""
        return self.x + self.width

    @property
    def bottom(self) -> int:
        """Exclusive bottom edge."""
        return self.y + self.height

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)

    @property
    def empty(self) -> bool:
        return self.width <= 0 or self.height <= 0

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.right and self.y <= py < self.bottom

    def contains_rect(self, other: "Rect") -> bool:
        return (
            other.x >= self.x
            and other.y >= self.y
            and other.right <= self.right
            and other.bottom <= self.bottom
        )

    def intersect(self, other: "Rect") -> "Rect | None":
        left = max(self.x, other.x)
        top = max(self.y, other.y)
        right = min(self.right, other.right)
        bottom = min(self.bottom, other.bottom)
        if right <= left or bottom <= top:
            return None
        return Rect(left, top, right - left, bottom - top)

    def union(self, other: "Rect") -> "Rect":
        return Rect.from_ltrb(
            min(self.x, other.x), min(self.y, other.y), max(self.right, other.right), max(self.bottom, other.bottom)
        )

    def offset(self, dx: int, dy: int) -> "Rect":
        return Rect(self.x + dx, self.y + dy, self.width, self.height)

    def inflate(self, d: int) -> "Rect":
        return Rect(self.x - d, self.y - d, self.width + 2 * d, self.height + 2 * d)

    def to_dict(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}

    def to_list(self) -> list[int]:
        return [self.x, self.y, self.width, self.height]


def bounding_rect(rects: Iterable[Rect]) -> Rect | None:
    result: Rect | None = None
    for r in rects:
        result = r if result is None else result.union(r)
    return result


@dataclass(frozen=True, slots=True)
class ImageMapping:
    """Exact mapping between an image and the screen region it was captured from."""

    region: Rect
    image_width: int
    image_height: int

    def __post_init__(self) -> None:
        if self.region.width <= 0 or self.region.height <= 0:
            raise ValueError("region must be non-empty")
        if self.image_width <= 0 or self.image_height <= 0:
            raise ValueError("image size must be positive")

    @property
    def scale_x(self) -> float:
        """Image pixels per screen pixel horizontally (1.0 = native, <1 = downscaled)."""
        return self.image_width / self.region.width

    @property
    def scale_y(self) -> float:
        return self.image_height / self.region.height

    def in_image(self, ix: float, iy: float) -> bool:
        return 0 <= ix < self.image_width and 0 <= iy < self.image_height

    def image_to_screen(self, ix: float, iy: float) -> tuple[int, int]:
        """Map an image pixel to the screen pixel under the centre of its source area.

        Raises ValueError when the point is outside the image.
        """
        if not self.in_image(ix, iy):
            raise ValueError(
                f"image point ({ix}, {iy}) is outside the image {self.image_width}x{self.image_height}"
            )
        sx = self.region.width / self.image_width
        sy = self.region.height / self.image_height
        x = self.region.x + math.floor((ix + 0.5) * sx)
        y = self.region.y + math.floor((iy + 0.5) * sy)
        # Clamp against floating point edge cases; the formula never leaves the region otherwise.
        x = min(max(x, self.region.x), self.region.right - 1)
        y = min(max(y, self.region.y), self.region.bottom - 1)
        return x, y

    def screen_to_image(self, x: float, y: float) -> tuple[int, int] | None:
        """Map a screen pixel to the image pixel containing its centre, or None if outside the region.

        Inverse of image_to_screen: screen_to_image(*image_to_screen(ix, iy)) == (ix, iy)."""
        if not self.region.contains(x, y):
            return None
        ix = math.floor((math.floor(x) - self.region.x + 0.5) * self.image_width / self.region.width)
        iy = math.floor((math.floor(y) - self.region.y + 0.5) * self.image_height / self.region.height)
        return min(ix, self.image_width - 1), min(iy, self.image_height - 1)

    def rect_to_image(self, rect: Rect) -> Rect | None:
        """Map a screen rectangle to the (clipped) image rectangle covering it."""
        clipped = rect.intersect(self.region)
        if clipped is None:
            return None
        kx = self.image_width / self.region.width
        ky = self.image_height / self.region.height
        left = math.floor((clipped.x - self.region.x) * kx)
        top = math.floor((clipped.y - self.region.y) * ky)
        right = math.ceil((clipped.right - self.region.x) * kx)
        bottom = math.ceil((clipped.bottom - self.region.y) * ky)
        right = min(max(right, left + 1), self.image_width)
        bottom = min(max(bottom, top + 1), self.image_height)
        return Rect.from_ltrb(left, top, right, bottom)

    def image_rect_to_screen(self, rect: Rect) -> Rect:
        """Map an image rectangle back to the screen rectangle it was captured from."""
        clipped = rect.intersect(Rect(0, 0, self.image_width, self.image_height))
        if clipped is None:
            raise ValueError("rectangle is outside the image")
        sx = self.region.width / self.image_width
        sy = self.region.height / self.image_height
        left = self.region.x + math.floor(clipped.x * sx)
        top = self.region.y + math.floor(clipped.y * sy)
        right = self.region.x + math.ceil(clipped.right * sx)
        bottom = self.region.y + math.ceil(clipped.bottom * sy)
        return Rect.from_ltrb(left, top, min(right, self.region.right), min(bottom, self.region.bottom))

    def to_dict(self) -> dict[str, Any]:
        return {
            "region": self.region.to_dict(),
            "image_width": self.image_width,
            "image_height": self.image_height,
            "scale_x": round(self.scale_x, 6),
            "scale_y": round(self.scale_y, 6),
        }


def fit_size(
    width: int,
    height: int,
    *,
    max_width: int | None = None,
    max_height: int | None = None,
    max_pixels: int | None = None,
    scale: float | None = None,
    allow_upscale: bool = False,
    max_upscale: float = 4.0,
) -> tuple[int, int]:
    """Compute an output size that keeps aspect ratio and respects the limits.

    ``scale`` (if given) is applied first, then the max_* limits cap it.
    Downscaling only, unless ``allow_upscale``.
    """
    if width <= 0 or height <= 0:
        raise ValueError("size must be positive")
    k = float(scale) if scale else 1.0
    if not allow_upscale:
        k = min(k, 1.0)
    else:
        k = min(k, max_upscale)
    if max_width:
        k = min(k, max_width / width)
    if max_height:
        k = min(k, max_height / height)
    if max_pixels:
        k = min(k, math.sqrt(max_pixels / (width * height)))
    out_w = max(1, int(round(width * k)))
    out_h = max(1, int(round(height * k)))
    # Rounding can push us 1px over a hard limit; correct it.
    if max_width and out_w > max_width:
        out_w = max_width
    if max_height and out_h > max_height:
        out_h = max_height
    return out_w, out_h
