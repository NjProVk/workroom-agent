"""A release that is not out yet, on this computer, at the addresses by which the lines of this folder ask GitHub for one:

    python packaging/install/release_here.py dist 0.14.0

serves the files of dist, with the two scripts and SHA256SUMS.txt beside them, at http://127.0.0.1:8099/releases: what WORKROOM_RELEASES
names then. For the build machines (.github/workflows/install.yml) and the tests."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
from pathlib import Path
import shutil
import sys

PORT = 8099
SCRIPTS = ("install.sh", "install.ps1")


class Releases:
    """GitHub's page of releases, as far as the scripts know it."""

    def __init__(self, port: int = 0):
        self.files, self.newest, self.asked = {}, "", []  # files: address -> what is there, bytes or a path
        releases = self

        class Answer(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                path = self.path.removeprefix("/releases")
                releases.asked.append(path)
                if path == "/latest":
                    self.send_response(302)
                    self.send_header("Location", f"/releases/tag/v{releases.newest}")
                    self.end_headers()
                    return
                if path.startswith("/latest/download/"):
                    path = f"/download/v{releases.newest}/" + path.rpartition("/")[2]
                body = b"the page" if path.startswith("/tag/") else releases.files.get(path)
                size = body.stat().st_size if isinstance(body, Path) else len(body or b"")
                self.send_response(404 if body is None else 200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(size))
                self.end_headers()
                if self.command != "GET":
                    return
                if isinstance(body, Path):
                    with body.open("rb") as source:
                        shutil.copyfileobj(source, self.wfile, 1 << 20)
                else:
                    self.wfile.write(body or b"")

            do_HEAD = do_GET
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Answer)
        self.address = f"http://127.0.0.1:{self.server.server_port}/releases"

    def put(self, version: str, name: str, body: bytes | Path, told: str = "") -> None:
        """told: the sum the release names, when it is another one."""
        if not told:
            with body.open("rb") if isinstance(body, Path) else io.BytesIO(body) as source:
                told = hashlib.file_digest(source, "sha256").hexdigest()
        there = f"/download/v{version}"
        self.files[f"{there}/{name}"] = body
        self.files[f"{there}/SHA256SUMS.txt"] = self.files.get(f"{there}/SHA256SUMS.txt", b"") + f"{told}  {name}\n".encode()


def main(folder: str, version: str) -> int:
    here = Releases(PORT)
    here.newest = version
    for path in [*sorted(Path(folder).glob("WorkroomAgent-*")), *(Path(__file__).with_name(name) for name in SCRIPTS)]:
        here.put(version, path.name, path)
    print(f"Release {version} at {here.address}: {', '.join(name.rpartition('/')[2] for name in here.files)}", flush=True)
    here.server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
