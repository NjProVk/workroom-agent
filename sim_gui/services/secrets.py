"""Keep a saved API key out of plain sight, scoped to the current OS user.

Windows: DPAPI. Linux and macOS: the system keyring (KWallet, GNOME Keyring, Keychain)
through the keyring package; without one, the key is stored in settings.json, which is
then readable only by its owner (0600). Stored values carry a prefix naming their method.
"""
from __future__ import annotations

import base64
import ctypes
import os
import secrets

KEYRING_SERVICE = "AgentSim"
KEYRING_USER = "api_key"


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.POINTER(ctypes.c_char))]


def _transform(value: bytes, encrypt: bool) -> bytes:
    if os.name != "nt":
        raise ValueError("Windows DPAPI is not available on this platform.")
    buffer = ctypes.create_string_buffer(value)
    source = Blob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    target = Blob()
    crypt = ctypes.windll.crypt32
    if encrypt:
        ok = crypt.CryptProtectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target))
    else:
        ok = crypt.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target))
    if not ok:
        raise OSError("Windows could not access the protected API key.")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        ctypes.windll.kernel32.LocalFree(target.data)


def _keyring():
    try:
        import keyring
        from keyring.backends.fail import Keyring as Missing
    except ImportError:
        return None
    return None if isinstance(keyring.get_keyring(), Missing) else keyring


def protect(value: str, name: str | None = None) -> str:
    """name tells secrets apart in the keyring (the main API key, KEYRING_USER, keeps the old bare
    marker). Without a name a secret gets a slot of its own: another model's key, a search service's
    or a profile's copy must never land in the main key's slot and overwrite it (nor take it along
    when it is forgotten)."""
    if name is None:
        name = "secret-" + secrets.token_hex(8)
    if os.name == "nt":
        return base64.b64encode(_transform(value.encode("utf-8"), True)).decode("ascii")
    store = _keyring()
    if store is not None:
        try:
            store.set_password(KEYRING_SERVICE, name, value)
            return "keyring:" if name == KEYRING_USER else "keyring:" + name
        except Exception:
            pass
    return "plain:" + base64.b64encode(value.encode("utf-8")).decode("ascii")


def storage() -> str:
    """Where a key saved now goes: "dpapi" (Windows), "keyring" (the system's), or "file" when this
    computer has no keyring (settings.json, readable by its owner only)."""
    if os.name == "nt":
        return "dpapi"
    return "keyring" if _keyring() is not None else "file"


def _keyring_name(value: str) -> str:
    return value[len("keyring:"):] or KEYRING_USER


def unprotect(value: str, _name: str = "") -> str:
    if not value:
        return ""
    if value.startswith("plain:"):
        return base64.b64decode(value[6:]).decode("utf-8")
    if value.startswith("keyring:"):
        store = _keyring()
        return (store.get_password(KEYRING_SERVICE, _keyring_name(value)) or "") if store else ""
    # A DPAPI value copied from Windows cannot be read elsewhere; enter the key again.
    return _transform(base64.b64decode(value), False).decode("utf-8") if os.name == "nt" else ""


def forget_key(value: str, _name: str = "") -> None:
    if value.startswith("keyring:") and (store := _keyring()) is not None:
        try:
            store.delete_password(KEYRING_SERVICE, _keyring_name(value))
        except Exception:
            pass
