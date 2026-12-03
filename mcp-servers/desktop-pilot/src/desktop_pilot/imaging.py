"""Image helpers: resizing for the model, encoding, overlays (grid, marks, cursor) and diffs."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Iterable

from PIL import Image, ImageChops, ImageDraw, ImageFont

from .geometry import ImageMapping, Rect

_FONT_CACHE: dict[int, ImageFont.ImageFont] = {}


def _font(size: int) -> ImageFont.ImageFont:
    if size not in _FONT_CACHE:
        font = None
        for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
            try:
                font = ImageFont.truetype(name, size)
                break
            except OSError:
                continue
        _FONT_CACHE[size] = font or ImageFont.load_default()
    return _FONT_CACHE[size]


def resize(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    if img.size == size:
        return img
    if size[0] < img.width:
        # reduce() first for big factors: much faster and still high quality
        factor = img.width // size[0]
        if factor >= 2:
            img = img.reduce(factor)
        return img.resize(size, Image.LANCZOS)
    return img.resize(size, Image.LANCZOS)


def encode(img: Image.Image, fmt: str, quality: int, png_max_bytes: int) -> tuple[bytes, str]:
    """Encode to PNG/JPEG. fmt='auto' picks PNG unless it is too large."""
    if fmt in ("png", "auto"):
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=False, compress_level=6)
        data = buf.getvalue()
        if fmt == "png" or len(data) <= png_max_bytes:
            return data, "image/png"
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue(), "image/jpeg"


def draw_grid(img: Image.Image, step: int | None = None) -> Image.Image:
    """Overlay a labelled grid in IMAGE coordinates (helps the model estimate positions)."""
    img = img.convert("RGB").copy()
    w, h = img.size
    if step is None:
        step = 100 if max(w, h) > 700 else 50
    draw = ImageDraw.Draw(img, "RGBA")
    font = _font(11)
    for x in range(step, w, step):
        draw.line([(x, 0), (x, h)], fill=(255, 0, 255, 90), width=1)
        draw.text((x + 2, 2), str(x), fill=(255, 0, 255, 230), font=font)
    for y in range(step, h, step):
        draw.line([(0, y), (w, y)], fill=(255, 0, 255, 90), width=1)
        draw.text((2, y + 2), str(y), fill=(255, 0, 255, 230), font=font)
    return img


@dataclass
class Mark:
    number: int
    rect: Rect  # image px


def draw_marks(img: Image.Image, marks: Iterable[Mark]) -> Image.Image:
    """Set-of-marks overlay: numbered boxes around UI elements."""
    img = img.convert("RGB").copy()
    draw = ImageDraw.Draw(img, "RGBA")
    font = _font(12)
    palette = [(230, 25, 75), (60, 180, 75), (0, 130, 200), (245, 130, 48), (145, 30, 180), (0, 128, 128)]
    for m in marks:
        color = palette[m.number % len(palette)]
        r = m.rect
        draw.rectangle([r.x, r.y, r.right - 1, r.bottom - 1], outline=color + (255,), width=2)
        label = str(m.number)
        tw = int(draw.textlength(label, font=font)) + 4
        lx, ly = r.x, max(0, r.y - 14)
        draw.rectangle([lx, ly, lx + tw, ly + 13], fill=color + (220,))
        draw.text((lx + 2, ly), label, fill=(255, 255, 255, 255), font=font)
    return img


def draw_cursor(img: Image.Image, x: int, y: int) -> Image.Image:
    """Mark the mouse pointer position (screen captures don't include the cursor)."""
    img = img.convert("RGB").copy()
    draw = ImageDraw.Draw(img, "RGBA")
    r = max(6, min(img.size) // 120)
    draw.ellipse([x - r, y - r, x + r, y + r], outline=(255, 0, 0, 255), width=2)
    draw.line([(x - 2 * r, y), (x - r // 2, y)], fill=(255, 0, 0, 255), width=2)
    draw.line([(x + r // 2, y), (x + 2 * r, y)], fill=(255, 0, 0, 255), width=2)
    draw.line([(x, y - 2 * r), (x, y - r // 2)], fill=(255, 0, 0, 255), width=2)
    draw.line([(x, y + r // 2), (x, y + 2 * r)], fill=(255, 0, 0, 255), width=2)
    return img


# --------------------------------------------------------------------------------------- diffs


def reduce_for_diff(img: Image.Image, max_edge: int = 960) -> tuple[Image.Image, int]:
    factor = max(1, (max(img.size) + max_edge - 1) // max_edge)
    small = img.reduce(factor) if factor > 1 else img
    return small.convert("L"), factor


@dataclass
class DiffResult:
    changed_pixels: int
    total_pixels: int
    bbox: Rect | None  # in the coordinates of the compared images (reduced)

    @property
    def fraction(self) -> float:
        return self.changed_pixels / self.total_pixels if self.total_pixels else 0.0


def diff(a: Image.Image, b: Image.Image, threshold: int = 24) -> DiffResult:
    """Count pixels whose luminance differs by more than threshold. Images must be same size/mode."""
    if a.size != b.size:
        return DiffResult(a.width * a.height, a.width * a.height, Rect(0, 0, a.width, a.height))
    d = ImageChops.difference(a, b)
    if d.mode != "L":
        d = d.convert("L")
    mask = d.point(lambda v: 255 if v > threshold else 0)
    bbox = mask.getbbox()
    if bbox is None:
        return DiffResult(0, a.width * a.height, None)
    changed = mask.histogram()[255]
    return DiffResult(changed, a.width * a.height, Rect.from_ltrb(*bbox))


def map_reduced_bbox(bbox: Rect, factor: int, region: Rect) -> Rect:
    """Map a bbox found on a reduced capture of `region` back to screen coordinates."""
    return Rect(
        region.x + bbox.x * factor,
        region.y + bbox.y * factor,
        min(bbox.width * factor, region.width),
        min(bbox.height * factor, region.height),
    )


def mapping_for(region: Rect, size: tuple[int, int]) -> ImageMapping:
    return ImageMapping(region, size[0], size[1])
