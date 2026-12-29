"""A folder the app is writing in while a check reads it."""
from __future__ import annotations

import time


def what_is_in(file) -> bytes:
    """Nothing in a folder, nor in a file that is gone by now: the app writes a file under another name until it is whole."""
    for _ in range(100):
        try:
            return file.read_bytes() if file.is_file() else b""
        except FileNotFoundError:
            return b""
        except PermissionError:  # Windows, while it is being put in its place
            time.sleep(0.02)
    return file.read_bytes()
