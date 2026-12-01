"""Route tool questions into the active TUI rather than competing for stdin."""
from contextlib import contextmanager

_handler = None


@contextmanager
def prompt_handler(handler):
    global _handler
    previous, _handler = _handler, handler
    try:
        yield
    finally:
        _handler = previous


def request(kind, message, default=None, check=None):
    handler = _handler
    if handler is None:
        return False, None
    return True, handler(kind, message, default, check) if check is not None else handler(kind, message, default)
