"""Platform-independent key names and shortcut parsing.

Canonical key names (lower case):

* modifiers: ``ctrl shift alt win`` and side-specific ``lctrl rctrl lshift rshift lalt ralt lwin rwin``
  (``altgr`` = ``ralt``)
* named keys: ``enter esc tab space backspace delete insert home end pageup pagedown
  up down left right capslock numlock scrolllock printscreen pause menu f1..f24``
* numpad: ``numpad0..numpad9 multiply add subtract decimal divide numpadenter``
* media/browser: ``volumeup volumedown volumemute playpause nexttrack prevtrack stop browserback browserforward``
* characters: ``a..z 0..9`` and US-layout punctuation `` ` - = [ ] \\ ; ' , . / ``

Shortcuts are written ``ctrl+shift+t``; a trailing ``+`` means the plus/equals key
(``ctrl++`` == ``ctrl+=``). Several shortcuts can be given as a list or separated by
spaces: ``"ctrl+a delete"``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .errors import DesktopError, ErrorCode, invalid

MODIFIERS = ("ctrl", "shift", "alt", "win", "lctrl", "rctrl", "lshift", "rshift", "lalt", "ralt", "lwin", "rwin")
MODIFIER_SET = frozenset(MODIFIERS)

NAMED_KEYS = frozenset(
    [
        "enter", "esc", "tab", "space", "backspace", "delete", "insert", "home", "end",
        "pageup", "pagedown", "up", "down", "left", "right", "capslock", "numlock",
        "scrolllock", "printscreen", "pause", "menu", "numpadenter",
        "multiply", "add", "subtract", "decimal", "divide",
        "volumeup", "volumedown", "volumemute", "playpause", "nexttrack", "prevtrack", "stop",
        "browserback", "browserforward",
    ]
    + [f"f{i}" for i in range(1, 25)]
    + [f"numpad{i}" for i in range(10)]
)

PUNCTUATION = frozenset("`-=[]\\;',./")

# Shifted US characters -> (base key). Used when a shortcut names a shifted symbol.
SHIFTED_US = {
    "~": "`", "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
    "(": "9", ")": "0", "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";", '"': "'",
    "<": ",", ">": ".", "?": "/",
}

ALIASES = {
    "control": "ctrl", "ctl": "ctrl", "lcontrol": "lctrl", "rcontrol": "rctrl",
    "leftctrl": "lctrl", "rightctrl": "rctrl", "left_ctrl": "lctrl", "right_ctrl": "rctrl",
    "ctrl_l": "lctrl", "ctrl_r": "rctrl", "control_l": "lctrl", "control_r": "rctrl",
    "leftshift": "lshift", "rightshift": "rshift", "left_shift": "lshift", "right_shift": "rshift",
    "shift_l": "lshift", "shift_r": "rshift",
    "option": "alt", "opt": "alt", "leftalt": "lalt", "rightalt": "ralt", "left_alt": "lalt",
    "right_alt": "ralt", "alt_l": "lalt", "alt_r": "ralt", "altgr": "ralt", "alt_gr": "ralt",
    "meta": "win", "super": "win", "cmd": "win", "command": "win", "windows": "win", "start": "win",
    "lmeta": "lwin", "rmeta": "rwin", "lsuper": "lwin", "rsuper": "rwin", "super_l": "lwin", "super_r": "rwin",
    "return": "enter", "ret": "enter", "newline": "enter",
    "escape": "esc",
    "spacebar": "space", " ": "space",
    "back": "backspace", "bksp": "backspace", "bs": "backspace",
    "del": "delete", "forwarddelete": "delete",
    "ins": "insert",
    "pgup": "pageup", "page_up": "pageup", "prior": "pageup",
    "pgdn": "pagedown", "pgdown": "pagedown", "page_down": "pagedown", "next": "pagedown",
    "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
    "uparrow": "up", "downarrow": "down", "leftarrow": "left", "rightarrow": "right",
    "caps": "capslock", "caps_lock": "capslock", "num_lock": "numlock", "scroll_lock": "scrolllock",
    "prtsc": "printscreen", "prtscr": "printscreen", "print": "printscreen", "print_screen": "printscreen",
    "snapshot": "printscreen", "break": "pause",
    "apps": "menu", "contextmenu": "menu", "context_menu": "menu", "application": "menu",
    "plus": "=", "equal": "=", "equals": "=", "minus": "-", "hyphen": "-", "dash": "-",
    "comma": ",", "period": ".", "dot": ".", "slash": "/", "backslash": "\\", "semicolon": ";",
    "quote": "'", "apostrophe": "'", "backquote": "`", "backtick": "`", "grave": "`", "tilde": "`",
    "bracketleft": "[", "bracketright": "]", "leftbracket": "[", "rightbracket": "]",
    "kp_enter": "numpadenter", "numpad_enter": "numpadenter",
    "kp_multiply": "multiply", "kp_add": "add", "kp_subtract": "subtract", "kp_decimal": "decimal",
    "kp_divide": "divide",
    "volume_up": "volumeup", "volume_down": "volumedown", "mute": "volumemute", "volume_mute": "volumemute",
    "play": "playpause", "pause_media": "playpause", "media_play_pause": "playpause",
    "next_track": "nexttrack", "prev_track": "prevtrack", "previous_track": "prevtrack",
    "browser_back": "browserback", "browser_forward": "browserforward",
}
for _i in range(10):
    ALIASES[f"kp_{_i}"] = f"numpad{_i}"
    ALIASES[f"kp{_i}"] = f"numpad{_i}"
    ALIASES[f"num{_i}"] = f"numpad{_i}"


def normalize_key(name: str) -> str:
    """Return the canonical name of a single key or raise INVALID_ARGUMENT."""
    if not isinstance(name, str) or name == "":
        raise invalid("empty key name")
    if len(name) == 1:
        ch = name
        if ch == " ":
            return "space"
        low = ch.lower()
        if "a" <= low <= "z" or "0" <= low <= "9" or low in PUNCTUATION:
            return low
        if ch in SHIFTED_US:
            # Caller decides whether to add shift; plain normalization returns the base key.
            return SHIFTED_US[ch]
        raise invalid(
            f"key {name!r} is not a key name. To type arbitrary characters use type_text.",
            key=name,
        )
    key = name.strip().lower().replace("-", "_") if len(name.strip()) > 1 else name.strip().lower()
    key = ALIASES.get(key, ALIASES.get(key.replace("_", ""), key))
    if key in MODIFIER_SET or key in NAMED_KEYS:
        return key
    if len(key) == 1:
        return normalize_key(key)
    compact = key.replace("_", "")
    if compact in MODIFIER_SET or compact in NAMED_KEYS:
        return compact
    raise invalid(f"unknown key name {name!r}", key=name, hint="see keys reference in the press_keys description")


@dataclass(frozen=True)
class KeyCombo:
    """A shortcut: modifiers held while ``key`` is tapped. ``key`` may be None (modifier-only tap)."""

    modifiers: tuple[str, ...] = field(default_factory=tuple)
    key: str | None = None

    @property
    def all_keys(self) -> tuple[str, ...]:
        return self.modifiers + ((self.key,) if self.key else ())

    def __str__(self) -> str:
        return "+".join(self.all_keys)


def _split_combo(text: str) -> list[str]:
    text = text.strip()
    if not text:
        raise invalid("empty shortcut")
    if text == "+":
        return ["+"]
    parts: list[str] = []
    # A trailing '+' (e.g. "ctrl++") denotes the plus key.
    trailing_plus = text.endswith("++") or (text.endswith("+") and len(text) > 1 and text[-2] == "+")
    body = text[:-2] if trailing_plus else text
    for p in body.split("+"):
        if p == "":
            raise invalid(f"malformed shortcut {text!r}")
        parts.append(p)
    if trailing_plus:
        parts.append("+")
    return parts


def parse_combo(text: str, *, check: bool = True) -> KeyCombo:
    """Parse ``"ctrl+shift+t"`` into a KeyCombo. Shifted symbols add ``shift`` implicitly.

    ``check=False`` skips the forbidden/reserved-shortcut check (used for our own hotkey)."""
    parts = _split_combo(text)
    mods: list[str] = []
    key: str | None = None
    for raw in parts:
        implicit_shift = len(raw) == 1 and raw in SHIFTED_US
        name = normalize_key(raw)
        if implicit_shift and "shift" not in mods:
            mods.append("shift")
        if name in MODIFIER_SET:
            if name not in mods:
                mods.append(name)
            continue
        if key is not None:
            raise invalid(f"shortcut {text!r} has more than one non-modifier key; use a list for sequences")
        key = name
    combo = KeyCombo(tuple(mods), key)
    if check:
        _check_forbidden(combo, text)
    return combo


def parse_key_sequence(keys: str | list[str]) -> list[KeyCombo]:
    """Parse one or many shortcuts. Strings may contain several space-separated shortcuts."""
    items: list[str] = []
    if isinstance(keys, str):
        if keys.strip() == "":
            if keys == " ":
                items = ["space"]
            else:
                raise invalid("keys must not be empty")
        else:
            items = keys.split()
    else:
        for k in keys:
            if not isinstance(k, str):
                raise invalid("each key must be a string")
            if k == " ":
                items.append("space")
            elif k.strip():
                items.extend(k.split())
            else:
                raise invalid("empty key in list")
    if not items:
        raise invalid("keys must not be empty")
    if len(items) > 100:
        raise invalid("at most 100 shortcuts per call")
    return [parse_combo(i) for i in items]


def base_modifier(name: str) -> str:
    """Map side-specific modifiers to their generic name (lctrl -> ctrl)."""
    return {"lctrl": "ctrl", "rctrl": "ctrl", "lshift": "shift", "rshift": "shift", "lalt": "alt",
            "ralt": "alt", "lwin": "win", "rwin": "win"}.get(name, name)


_FORBIDDEN: list[tuple[frozenset[str], str]] = [
    (frozenset({"ctrl", "alt", "delete"}), "Ctrl+Alt+Del is a secure attention sequence and cannot be injected."),
]

# Filled by the server at start-up with the emergency-stop hotkey so the agent cannot trigger it itself.
RESERVED_COMBOS: list[tuple[frozenset[str], str]] = []


def combo_signature(combo: KeyCombo) -> frozenset[str]:
    return frozenset(base_modifier(m) for m in combo.modifiers) | ({combo.key} if combo.key else set())


def _check_forbidden(combo: KeyCombo, text: str) -> None:
    sig = combo_signature(combo)
    for forbidden, reason in _FORBIDDEN:
        if sig == forbidden:
            raise DesktopError(ErrorCode.UNSUPPORTED, reason, details={"keys": text})
    for reserved, reason in RESERVED_COMBOS:
        if sig == reserved:
            raise DesktopError(ErrorCode.INVALID_ARGUMENT, reason, details={"keys": text})


def reserve_combo(text: str, reason: str) -> None:
    combo = parse_combo(text, check=False)
    RESERVED_COMBOS.append((combo_signature(combo), reason))


def normalize_text(text: str) -> str:
    """Normalize line endings to \\n."""
    return text.replace("\r\n", "\n").replace("\r", "\n")
