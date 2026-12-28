"""A server on a port of its own. Windows gives one port to two programs that ask for it the way Python's own servers do, and
at an address the app called its own another program answered."""
from __future__ import annotations

import errno
from http.server import ThreadingHTTPServer
import os
import socket
import threading

from sim_gui.i18n import text


class OwnPort(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(place: tuple[str, int], handler, name: str) -> OwnPort:
    """The server at work. OSError: refused() says of it."""
    server = OwnPort(place, handler)
    threading.Thread(target=server.serve_forever, daemon=True, name=name).start()
    return server


def refused(exc: OSError, place: tuple[str, int], language: str) -> str:
    # Windows says "access denied" of a port that is held by one program alone.
    taken = exc.errno == errno.EADDRINUSE or (os.name == "nt" and exc.errno == errno.EACCES)
    words = text(language, "portTaken" if taken else "portRefused")
    return words.replace("{port}", str(place[1])).replace("{address}", f"{place[0]}:{place[1]}").replace("{detail}", str(exc.strerror or exc))
