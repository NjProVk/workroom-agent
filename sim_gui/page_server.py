"""The page's files over HTTP, on this computer alone: for the app's own window (web_host.py) and for a browser at the other end of an SSH line
(served_page.py). Nothing here needs a screen.
"""
from __future__ import annotations

from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import mimetypes
from pathlib import Path
import re
import socket
from urllib.parse import unquote

from . import i18n

# Windows reads file types from the registry, where .svg may be missing or wrong: the logo must come
# as an image whatever is installed.
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")
# What a frame's page is served with, over the policy it has in itself. "sandbox": opened on its own, by whatever
# address, it is still nobody's page. An empty Connection-Allowlist: the browser opens no connection for the frame at
# all, by any way there is, those a content policy says nothing of included (WebRTC, a link's preconnect, going to
# another address). preview.html, the code the user chose to run, may load from https, so it has none.
SANDBOXED = {"Content-Security-Policy": "sandbox allow-scripts; frame-ancestors 'self'"}
SEALED = {**SANDBOXED, "Connection-Allowlist": "()"}
FRAMES = {"visual.html": SEALED, "extension.html": SEALED, "preview.html": SANDBOXED}


# Browsers open nothing at these ports, where servers of other kinds are at home. A random one is among them now and then on a Windows that gives them
# out from 1024 up.
SHUNNED = frozenset({1719, 1720, 1723, 2049, 3659, 4045, 4190, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669, 6679, 6697, 10080})


class PageServer(ThreadingHTTPServer):
    """The page asks for some fifty files over several connections at once. While the app is busy
    they wait in the system's queue, whose usual length (5) would have the rest refused."""
    request_queue_size = 128

    def server_bind(self):
        wanted = self.server_address
        super().server_bind()
        while not wanted[1] and self.server_port in SHUNNED:
            self.socket.close()
            self.socket, self.server_address = socket.socket(self.address_family, self.socket_type), wanted
            super().server_bind()


def first_paint(page: bytes, theme: str, language: str = "en", still: bool = False, served: bool = False) -> bytes:
    """The page as it is seen until the app behind it is there: in the saved theme, or a dark user sees a white flash,
    and with the few words of that moment in the user's language, read the way it is (Arabic from right to left, or the
    window would turn round a moment later). still: the user wants nothing to move. served: it is for a browser far away
    (served_page.py), and that is said here, not guessed there."""
    look = f'data-theme="{theme}"' + (' data-motion="less"' if still else "") + (" data-served" if served else "")
    page = page.replace(b'data-theme="light"', look.encode(), 1).replace(b'lang="en"', f'lang="{escape(language)}"'.encode(), 1)
    page = page.replace(b'dir="ltr"', f'dir="{i18n.direction(language)}"'.encode(), 1)
    return re.sub(rb'(data-first="(\w+)">)[^<]*', lambda found: found[1] + escape(i18n.text(language, found[2].decode())).encode(), page)


def static_handler(root: Path, theme: str, favicon, media=None, language: str = "en", still: bool = False, served: bool = False):
    """favicon: bytes, or a dict whose "png" changes with the user's logo. media: gives the file
    and type of a ticket (/media/<ticket>/<name>), for the pictures and clips an answer shows.

    The page's files are listed here once, and a request only picks one of them by its name: no path made of what
    was asked ever reaches the disk. Windows, asked for \\\\host\\share, would call that computer and offer it the login."""
    files = {path.relative_to(root).as_posix(): path for path in root.rglob("*") if path.is_file()}

    class Static(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if not self.from_the_app():
                self.send_error(404)
                return
            name = unquote(self.path.partition("?")[0]).removeprefix("/") or "index.html"
            if name == "favicon.png" and (picture := favicon["png"] if isinstance(favicon, dict) else favicon):
                self.reply(picture, "image/png")
                return
            name = "brand/logo.svg" if name == "favicon.png" else name  # no picture could be made of it (served_page.py)
            if name.startswith("media/"):
                found = media(name.split("/")[1]) if media is not None else None
                if found is None:
                    self.send_error(404)
                else:
                    self.send_file(*found)
                return
            if name not in files:
                self.send_error(404)
                return
            body = files[name].read_bytes()
            if name == "index.html":
                body = first_paint(body, theme, language, still, served)
            self.reply(body, mimetypes.guess_type(name)[0] or "application/octet-stream", FRAMES.get(name))

        def from_the_app(self):
            """Not a site in the user's own browser that guessed the port, by this address or by a name of its own
            for it. (A page in a sandboxed frame is such a stranger too.)"""
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}" and self.headers.get("Sec-Fetch-Site") != "cross-site"

        def send_file(self, path, kind):
            """A media file, or bytes that lie in none, whole or the part a player asks for (it seeks with Range)."""
            from sim_gui.services.media import byte_range
            held = path if isinstance(path, bytes) else None
            try:
                size = path.stat().st_size if held is None else len(held)
                wanted = byte_range(self.headers.get("Range"), size)
                if wanted is False:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                first, last = wanted or (0, size - 1)
                self.send_response(206 if wanted else 200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(max(0, last - first + 1)))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "private, max-age=3600")
                self.send_header("X-Content-Type-Options", "nosniff")
                if kind == "image/svg+xml":
                    # A drawing that is opened on its own must not run as a page of this address.
                    self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
                if wanted:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                self.end_headers()
                with path.open("rb") if held is None else io.BytesIO(held) as source:
                    source.seek(first)
                    left = last - first + 1
                    while left > 0:
                        chunk = source.read(min(262144, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (OSError, ConnectionError):
                pass  # the player closed the connection, or the file went away

        def reply(self, body, kind, headers=None):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for header, value in (headers or {}).items():
                self.send_header(header, value)
            self.end_headers()
            self.wfile.write(body)

    return Static
