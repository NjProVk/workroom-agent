"""The README's look for a recorded clip: the app in a window on a soft gradient, a caption for each
step, and the camera moving in on what matters.

Frames are drawn at a steady rate from the page's own repaints (the latest one at each moment), so a
camera move is smooth even while the page holds still. A scene marks what to show when:
    stage.caption("Draw a team of agents")      shown from now until the next one (None hides it)
    stage.focus("#scheme-inspector", zoom=1.6)  the camera moves in on that element
    stage.focus(None)                           and back out to the whole window
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CANVAS = (1600, 900)
PAGE = (1440, 810)            # the page as recorded
WINDOW = (1344, 756)          # the page as shown (scaled), under a title bar
BAR = 34                      # the window's title bar
MOVE = 0.7                    # seconds a camera move takes
MARGIN = 28                   # page pixels the camera keeps beside a focused element
FADE = 0.25                   # seconds a caption fades in


def font(size: int, bold=True):
    names = (["segoeuib.ttf", "seguisb.ttf"] if bold else ["segoeui.ttf"]) + \
            (["Arial Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else ["Arial.ttf", "DejaVuSans.ttf"])
    folders = [Path("C:/Windows/Fonts"), Path("/Library/Fonts"), Path("/System/Library/Fonts/Supplemental"),
               Path("/usr/share/fonts/truetype/dejavu")]
    for folder in folders:
        for name in names:
            if (folder / name).is_file():
                return ImageFont.truetype(str(folder / name), size)
    return ImageFont.load_default(size)


def backdrop() -> Image.Image:
    """A deep diagonal gradient in the logo's colours behind the window."""
    width, height = CANVAS
    top, bottom = (13, 20, 38), (7, 30, 36)  # the logo's navy, into a deep teal
    gradient = Image.new("RGB", (1, 256))
    for y in range(256):
        mix = y / 255
        gradient.putpixel((0, y), tuple(int(a + (b - a) * mix) for a, b in zip(top, bottom)))
    image = gradient.resize((width * 2, height * 2)).rotate(-28, resample=Image.BICUBIC).crop(
        (width // 2, height // 2, width // 2 + width, height // 2 + height))
    # Two soft lights, the logo's two ribbons: sky from the top left, emerald from the bottom right.
    for colour, box, strength in (((56, 189, 248), (-0.25, -0.35, 0.55, 0.65), 0.42),
                                  ((52, 211, 153), (0.45, 0.35, 1.25, 1.35), 0.45)):
        glow = Image.new("L", CANVAS, 0)
        ImageDraw.Draw(glow).ellipse(tuple(int(value * (width if index % 2 == 0 else height)) for index, value in enumerate(box)),
                                     fill=255)
        glow = glow.filter(ImageFilter.GaussianBlur(190))
        image = Image.composite(Image.new("RGB", CANVAS, colour), image, glow.point(lambda value, s=strength: int(value * s)))
    return image


def window_frame(bare=False) -> tuple[Image.Image, Image.Image, tuple[int, int]]:
    """What stays the same in every frame: the backdrop with the window's shadow and title bar,
    the mask that rounds the page's corners, and where the page goes. bare: what is shown is a whole
    screen and not the app's window, so it has an edge around it and no title bar."""
    width, height = CANVAS
    bar, edge = (0, 6) if bare else (BAR, 0)
    full = (WINDOW[0], WINDOW[1] + bar)
    left, top = (width - full[0]) // 2, (height - full[1]) // 2 - 8
    base = backdrop()
    shadow = Image.new("L", CANVAS, 0)
    ImageDraw.Draw(shadow).rounded_rectangle((left, top + 26, left + full[0], top + full[1] + 26), 16, fill=150)
    shadow = shadow.filter(ImageFilter.GaussianBlur(34))
    base = Image.composite(Image.new("RGB", CANVAS, (0, 0, 0)), base, shadow)
    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle((left - edge, top - edge, left + full[0] + edge, top + full[1] + edge), 14 + edge, fill=(24, 24, 27), outline=(70, 70, 78))
    for index, colour in enumerate([] if bare else [(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
        x = left + 20 + index * 22
        draw.ellipse((x, top + 11, x + 12, top + 23), fill=colour)
    title = "" if bare else "Workroom Agent"
    face = font(15)
    draw.text((left + full[0] / 2, top + BAR / 2), title, fill=(170, 170, 180), font=face, anchor="mm")
    mask = Image.new("L", WINDOW, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0 if bare else -20, WINDOW[0] - 1, WINDOW[1] - 1), 14, fill=255)
    return base, mask, (left, top + bar)


def ease(value: float) -> float:
    value = max(0.0, min(1.0, value))
    return 4 * value ** 3 if value < 0.5 else 1 - (-2 * value + 2) ** 3 / 2


def view_rect(rect, zoom):
    """The part of the page the camera shows for a focus on rect: 16:9, inside the page. The zoom
    gives way rather than cut the element at the sides: its whole width shows, with a margin."""
    if rect is not None:
        zoom = min(zoom, PAGE[0] / (rect[2] + 2 * MARGIN))
    if rect is None or zoom <= 1:
        return (0.0, 0.0, float(PAGE[0]), float(PAGE[1]))
    width, height = PAGE[0] / zoom, PAGE[1] / zoom
    cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
    left = min(max(0.0, cx - width / 2), PAGE[0] - width)
    top = min(max(0.0, cy - height / 2), PAGE[1] - height)
    return (left, top, width, height)


def camera_at(focus, when):
    """The view at a moment: from the focus before the last one to the last, eased over MOVE seconds."""
    previous = current = view_rect(None, 1)
    since = None
    for stamp, rect, zoom in focus:
        if stamp > when:
            break
        previous, current, since = current, view_rect(rect, zoom), stamp
    if since is None:
        return current
    return blend(previous, current, ease((when - since) / MOVE))


def blend(a, b, mix):
    return tuple(x + (y - x) * mix for x, y in zip(a, b))


def caption_at(captions, when):
    shown, since = None, 0.0
    for stamp, text in captions:
        if stamp > when:
            break
        shown, since = text, stamp
    return shown, min(1.0, (when - since) / FADE) if shown else 0.0


def draw_caption(image: Image.Image, text: str, alpha: float, origin):
    if not text or alpha <= 0:
        return image
    face = font(27)
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    box = draw.textbbox((0, 0), text, font=face)
    width, height = box[2] - box[0] + 56, box[3] - box[1] + 30
    x = (CANVAS[0] - width) // 2
    y = origin[1] + WINDOW[1] - height - 28 + int((1 - alpha) * 12)
    draw.rounded_rectangle((x, y, x + width, y + height), height // 2, fill=(14, 14, 18, int(225 * alpha)),
                           outline=(255, 255, 255, int(40 * alpha)))
    draw.ellipse((x + 20, y + height // 2 - 5, x + 30, y + height // 2 + 5), fill=(52, 211, 153, int(255 * alpha)))
    draw.text((x + 40, y + height / 2 - 1), text, font=face, fill=(255, 255, 255, int(255 * alpha)), anchor="lm")
    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def compose(shots, captions, focus, folder: Path, fps=15, hold=2.0, bare=False):
    """The clip's frames, styled, at a steady rate: [(path, seconds)]. shots: [(time, page image)]. bare: as in window_frame()."""
    base, mask, origin = window_frame(bare)
    start, end = shots[0][0], shots[-1][0] + hold
    count = max(1, int((end - start) * fps))
    folder.mkdir(parents=True, exist_ok=True)
    frames, index, cache = [], 0, {}
    for number in range(count):
        when = start + number / fps
        while index + 1 < len(shots) and shots[index + 1][0] <= when:
            index += 1
        view = camera_at(focus, when)
        text, alpha = caption_at(captions, when)
        key = (index, tuple(round(value, 1) for value in view), text, round(alpha, 2))
        if key in cache:
            frames.append((cache[key], 1 / fps))
            continue
        page = Image.open(shots[index][1]).convert("RGB")
        if page.size != PAGE:
            page = page.resize(PAGE, Image.LANCZOS)
        left, top, width, height = view
        shown = page.resize(WINDOW, Image.LANCZOS, box=(left, top, left + width, top + height))
        image = base.copy()
        image.paste(shown, origin, mask)
        image = draw_caption(image, text, alpha, origin)
        path = folder / f"styled-{number:05d}.png"
        image.save(path)
        cache[key] = path
        frames.append((path, 1 / fps))
    # Runs of the same picture become one frame shown longer: a smaller GIF.
    merged = []
    for path, seconds in frames:
        if merged and merged[-1][0] == path:
            merged[-1] = (path, merged[-1][1] + seconds)
        else:
            merged.append((path, seconds))
    return merged


if __name__ == "__main__":
    # A look at the frame without a recording: python scripts/demo/style.py out.png
    sample = Image.new("RGB", PAGE, (32, 32, 36))
    base, mask, origin = window_frame()
    base.paste(sample.resize(WINDOW), origin, mask)
    draw_caption(base, "Draw a team of agents, link them in your own words", 1.0, origin).save(sys.argv[1] if len(sys.argv) > 1 else "frame.png")
