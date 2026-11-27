"""The user's own icons and logo (Settings -> Icons), as SVG.

An icon is drawn inside the app's own page, which can reach the app itself, so nothing but
shapes is kept: no scripts, no event attributes, no styles, no links, no external references,
no foreign elements. Anything else is dropped, and a file that is not plain SVG is refused.
"""
from __future__ import annotations

import re
from xml.etree import ElementTree

LIMIT = 64 * 1024
MAX_ELEMENTS = 2000
SVG = "http://www.w3.org/2000/svg"
ELEMENTS = {"svg", "g", "path", "circle", "ellipse", "line", "polyline", "polygon", "rect", "defs",
            "linearGradient", "radialGradient", "stop", "clipPath", "title"}
ATTRIBUTES = {"viewBox", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "x1", "y1", "x2", "y2", "fx", "fy", "points",
              "width", "height", "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
              "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "opacity", "fill-opacity",
              "stroke-opacity", "fill-rule", "clip-rule", "transform", "id", "offset", "stop-color", "stop-opacity",
              "gradientUnits", "gradientTransform", "spreadMethod", "clip-path", "preserveAspectRatio"}
SAFE_VALUE = re.compile(r"[\w\s.,:;#%()+\-/*]*")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")


def local(tag: str) -> str:
    return tag.split("}", 1)[1] if tag.startswith("{") else tag


def clean_svg(text: str) -> str:
    """A safe copy of the SVG, or ValueError saying why it was refused."""
    text = str(text or "").strip().lstrip("﻿")
    if not text:
        raise ValueError("The SVG is empty")
    if len(text.encode("utf-8")) > LIMIT:
        raise ValueError("The SVG is larger than 64 KB")
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
        raise ValueError("SVG with DOCTYPE or ENTITY is not accepted")
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        raise ValueError(f"Not valid SVG: {exc}") from None
    if local(root.tag) != "svg":
        raise ValueError("The file is not an SVG image")
    count = 0

    def copy(node):
        nonlocal count
        count += 1
        if count > MAX_ELEMENTS:
            raise ValueError("The SVG has too many elements")
        made = ElementTree.Element(local(node.tag))
        for key, value in node.attrib.items():
            name, value = local(key), str(value)
            if name not in ATTRIBUTES or not SAFE_VALUE.fullmatch(value):
                continue
            # Only references inside the icon itself (a gradient, a clip path).
            if "url(" in value.replace(" ", "") and not re.fullmatch(r"\s*url\(\s*#[\w-]+\s*\)\s*", value):
                continue
            if "javascript" in value.lower() or "expression" in value.lower():
                continue
            made.set(name, value)
        if local(node.tag) == "title":
            made.text = (node.text or "")[:200]
        for child in node:
            if local(child.tag) in ELEMENTS and local(child.tag) != "svg":
                made.append(copy(child))
        return made

    result = copy(root)
    if not result.get("viewBox"):
        width = re.match(r"[\d.]+", result.get("width") or "")
        height = re.match(r"[\d.]+", result.get("height") or "")
        result.set("viewBox", f"0 0 {width.group(0) if width else 24} {height.group(0) if height else 24}")
    # The app sizes the icon; the file's own size would fight it.
    for key in ("width", "height"):
        result.attrib.pop(key, None)
    result.set("xmlns", SVG)
    if not any(local(child.tag) != "title" for child in result):
        raise ValueError("The SVG draws nothing")
    return ElementTree.tostring(result, encoding="unicode")


def clean_icons(values) -> dict:
    """{icon name: SVG} as Settings keeps them."""
    if not isinstance(values, dict) or len(values) > 200:
        raise ValueError("Invalid icon set")
    result = {}
    for name, text in values.items():
        if not NAME.fullmatch(str(name)):
            raise ValueError(f"Invalid icon name: {name}")
        if text:
            result[str(name)] = clean_svg(text)
    return result
