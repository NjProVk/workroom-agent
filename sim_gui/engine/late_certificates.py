"""TLS set-ups that read their certificates when a connection first needs them.

Libraries make theirs as they are loaded, each reads the same list (half a second of the processor each time), and an
engine whose model server is on this computer needs none of them. A set-up made here is the ordinary one in everything
but that moment: with its first use it becomes a plain ssl.SSLContext.
"""
from __future__ import annotations

import os
import ssl
import threading

READS = ("load_verify_locations", "load_default_certs")
USES = (*READS, "wrap_socket", "wrap_bio", "set_default_verify_paths", "cert_store_stats", "get_ca_certs", "load_cert_chain")
_lock = threading.RLock()
_making = threading.local()
_plain = {name: getattr(ssl.SSLContext, name) for name in USES}
_create = ssl.create_default_context


class LateContext(ssl.SSLContext):
    def settle(self):
        """Read what was put off. Another thread's connection waits here until it is done."""
        with _lock:
            later = self.__dict__.get("later")
            if later is None:  # being read now, by this very thread
                return
            self.later = None
            try:
                for name, args, kwargs in later:
                    _plain[name](self, *args, **kwargs)
            except BaseException:
                self.later = later
                raise
            del self.later
            self.__class__ = ssl.SSLContext


def _used(name):
    def method(self, *args, **kwargs):
        self.settle()
        return _plain[name](self, *args, **kwargs)
    method.__name__ = name
    return method


for _name in USES:
    setattr(LateContext, _name, _used(_name))


def _noted(name):
    def method(self, *args, **kwargs):
        calls = getattr(_making, "calls", None)
        if calls is None:
            return _plain[name](self, *args, **kwargs)
        calls.append((name, args, kwargs))
        return None
    method.__name__ = name
    return method


def create_default_context(purpose=ssl.Purpose.SERVER_AUTH, *, cafile=None, capath=None, cadata=None):
    if cadata is not None or any(path is not None and not os.path.exists(path) for path in (cafile, capath)):
        return _create(purpose, cafile=cafile, capath=capath, cadata=cadata)  # what is wrong with them is said at once
    _making.calls = calls = []
    try:
        context = _create(purpose, cafile=cafile, capath=capath)
    finally:
        _making.calls = None
    if calls and type(context) is ssl.SSLContext:
        context.later = calls
        context.__class__ = LateContext
    else:
        for name, args, kwargs in calls:
            _plain[name](context, *args, **kwargs)
    return context


def install():
    if ssl.create_default_context is create_default_context:
        return
    for name in READS:
        setattr(ssl.SSLContext, name, _noted(name))
    ssl.create_default_context = create_default_context
    if ssl._create_default_https_context is _create:
        ssl._create_default_https_context = create_default_context


def read_ahead(context):
    """In a thread of its own, before the first connection: beside the rest of a start, or while the engine waits."""
    def run():
        if isinstance(context, LateContext):
            context.settle()
    threading.Thread(target=run, name="certificates", daemon=True).start()
