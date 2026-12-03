"""X11 keyboard logic that does not need a display (unit-testable on any OS).

* canonical key name -> keysym
* unicode character -> keysym candidates (legacy keysym via libxkbcommon if present, and the
  universal Unicode keysym 0x01000000 | codepoint)
* locating a keysym in the core keyboard mapping for the *active XKB group*
* choosing spare keycodes for temporary remapping (how text in any script is typed, like xdotool)
"""

from __future__ import annotations

import ctypes
import ctypes.util
from dataclasses import dataclass

NO_SYMBOL = 0

_NAMED = {
    "enter": 0xFF0D, "esc": 0xFF1B, "tab": 0xFF09, "space": 0x0020, "backspace": 0xFF08, "delete": 0xFFFF,
    "insert": 0xFF63, "home": 0xFF50, "end": 0xFF57, "pageup": 0xFF55, "pagedown": 0xFF56,
    "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54,
    "capslock": 0xFFE5, "numlock": 0xFF7F, "scrolllock": 0xFF14, "printscreen": 0xFF61, "pause": 0xFF13,
    "menu": 0xFF67, "numpadenter": 0xFF8D, "multiply": 0xFFAA, "add": 0xFFAB, "subtract": 0xFFAD,
    "decimal": 0xFFAE, "divide": 0xFFAF,
    "ctrl": 0xFFE3, "lctrl": 0xFFE3, "rctrl": 0xFFE4,
    "shift": 0xFFE1, "lshift": 0xFFE1, "rshift": 0xFFE2,
    "alt": 0xFFE9, "lalt": 0xFFE9, "ralt": 0xFFEA,
    "win": 0xFFEB, "lwin": 0xFFEB, "rwin": 0xFFEC,
    "volumeup": 0x1008FF13, "volumedown": 0x1008FF11, "volumemute": 0x1008FF12, "playpause": 0x1008FF14,
    "stop": 0x1008FF15, "prevtrack": 0x1008FF16, "nexttrack": 0x1008FF17,
    "browserback": 0x1008FF26, "browserforward": 0x1008FF27,
}
for _i in range(1, 25):
    _NAMED[f"f{_i}"] = 0xFFBE + _i - 1  # F1 = 0xFFBE
for _i in range(10):
    _NAMED[f"numpad{_i}"] = 0xFFB0 + _i  # KP_0

# Alternative keysyms some layouts use for the same physical key
ALTERNATIVES = {0xFFEA: (0xFE03,)}  # Alt_R -> ISO_Level3_Shift (AltGr layouts)
SHIFT_L = 0xFFE1
CAPS_LOCK = 0xFFE5


def key_keysym(name: str) -> int:
    """Keysym for a canonical key name from keys.py."""
    if name in _NAMED:
        return _NAMED[name]
    if len(name) == 1 and 0x20 <= ord(name) < 0x7F:
        return ord(name)  # Latin-1 keysyms equal the code point for ASCII
    raise KeyError(name)


_xkb = None
_xkb_loaded = False


def _xkbcommon():
    global _xkb, _xkb_loaded
    if not _xkb_loaded:
        _xkb_loaded = True
        path = ctypes.util.find_library("xkbcommon")
        for cand in ([path] if path else []) + ["libxkbcommon.so.0"]:
            try:
                lib = ctypes.CDLL(cand)
                lib.xkb_utf32_to_keysym.argtypes = [ctypes.c_uint32]
                lib.xkb_utf32_to_keysym.restype = ctypes.c_uint32
                lib.xkb_keysym_to_utf32.argtypes = [ctypes.c_uint32]
                lib.xkb_keysym_to_utf32.restype = ctypes.c_uint32
                _xkb = lib
                break
            except OSError:
                continue
    return _xkb


def char_keysyms(ch: str) -> list[int]:
    """Keysyms that produce the character, most specific first."""
    cp = ord(ch)
    out: list[int] = []
    if 0x20 <= cp <= 0x7E or 0xA0 <= cp <= 0xFF:
        out.append(cp)
    lib = _xkbcommon()
    if lib is not None:
        ks = lib.xkb_utf32_to_keysym(cp)
        if ks and ks not in out:
            out.append(ks)
    uni = 0x01000000 | cp
    if uni not in out:
        out.append(uni)
    return out


def _lower_keysym(ks: int) -> int | None:
    """Lower-case counterpart of an upper-case Latin keysym (core protocol case rule)."""
    if (0x41 <= ks <= 0x5A) or (0xC0 <= ks <= 0xDE and ks != 0xD7):
        return ks + 0x20
    return None


@dataclass
class KeyPos:
    keycode: int
    level: int  # 0 = plain, 1 = with Shift


class KeymapModel:
    """The core-protocol keyboard mapping: keysyms[keycode - min_keycode][column]."""

    def __init__(self, min_keycode: int, keysyms: list[list[int]]) -> None:
        self.min_keycode = min_keycode
        self.keysyms = [list(row) for row in keysyms]

    def _columns(self, group: int) -> tuple[int, int]:
        # Core mapping column layout: G1L1 G1L2 G2L1 G2L2 (G1L3 G1L4 ...)
        return (0, 1) if group == 0 else (2, 3)

    def find(self, keysym: int, group: int = 0) -> KeyPos | None:
        """Where `keysym` can be typed with at most Shift in the given XKB group."""
        if group > 1:
            return None
        c0, c1 = self._columns(group)
        lower = _lower_keysym(keysym)
        for i, row in enumerate(self.keysyms):
            s0 = row[c0] if c0 < len(row) else NO_SYMBOL
            s1 = row[c1] if c1 < len(row) else NO_SYMBOL
            if group == 1 and s0 == NO_SYMBOL and s1 == NO_SYMBOL:
                continue  # key has a single group: not part of group 2
            if s0 == keysym:
                return KeyPos(self.min_keycode + i, 0)
            if s1 == keysym:
                return KeyPos(self.min_keycode + i, 1)
            if lower is not None and s0 == lower and s1 == NO_SYMBOL:
                return KeyPos(self.min_keycode + i, 1)
        return None

    def find_any(self, keysym: int) -> int | None:
        """Keycode of the first key carrying the keysym in any column (for shortcuts)."""
        for col in range(max((len(r) for r in self.keysyms), default=0)):
            for i, row in enumerate(self.keysyms):
                if col < len(row) and row[col] == keysym:
                    return self.min_keycode + i
        return None

    def spare_keycodes(self, limit: int = 8) -> list[int]:
        """Keycodes without any keysym - safe to remap temporarily. Taken from the top end."""
        spares = [self.min_keycode + i for i, row in enumerate(self.keysyms) if all(s == NO_SYMBOL for s in row)]
        return spares[-limit:][::-1]

    def set(self, keycode: int, syms: list[int]) -> None:
        row = self.keysyms[keycode - self.min_keycode]
        for c in range(len(row)):
            row[c] = syms[c] if c < len(syms) else NO_SYMBOL


def remap_keysym(ch: str) -> int:
    """Keysym to put on a spare keycode: Latin-1 keysyms are the code point, everything else
    uses the universal Unicode keysym which all modern toolkits translate."""
    cp = ord(ch)
    return cp if cp <= 0xFF else 0x01000000 | cp


def plan_text(text: str, keymap: KeymapModel, group: int) -> list[tuple[str, int, int]]:
    """For each character: ("key", keycode, level) if typable directly, else ("remap", keysym, 0)."""
    out: list[tuple[str, int, int]] = []
    for ch in text:
        cands = char_keysyms(ch)
        pos = None
        for ks in cands:
            pos = keymap.find(ks, group)
            if pos:
                break
        if pos:
            out.append(("key", pos.keycode, pos.level))
        else:
            out.append(("remap", remap_keysym(ch), 0))
    return out
