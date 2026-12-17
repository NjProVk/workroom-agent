"""Media an answer shows: what a file is by its first bytes, the tickets the page asks files by, the
local server's route for them, and the bridge's call, with a file on the web fetched only when allowed."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import urllib.error
import urllib.request

import pytest

from sim_gui.services import media, research
from sim_gui.services.settings import Settings

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60
GIF = b"GIF89a" + b"\x01\x00\x01\x00" + b"\x00" * 60
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 600


def test_a_file_is_told_by_its_first_bytes():
    for head, name, found in (
            (PNG, "a.png", ("image", "image/png")), (b"\xff\xd8\xff\xe0" + b"0" * 20, "a", ("image", "image/jpeg")),
            (GIF, "a.png", ("gif", "image/gif")), (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "a", ("image", "image/webp")),
            (b"RIFF\x00\x00\x00\x00WAVEfmt ", "a", ("audio", "audio/wav")), (MP4, "a", ("video", "video/mp4")),
            (b"\x00\x00\x00\x14ftypqt  ", "a.mov", ("video", "video/quicktime")), (b"\x00\x00\x00\x1cftypM4A ", "a", ("audio", "audio/mp4")),
            (b"\x00\x00\x00\x1cftypavif", "a", ("image", "image/avif")), (b"\x1a\x45\xdf\xa3rest", "a.webm", ("video", "video/webm")),
            (b"OggS\x00", "a.ogg", ("audio", "audio/ogg")), (b"OggS\x00", "a.ogv", ("video", "video/ogg")),
            (b"ID3\x04", "a.mp3", ("audio", "audio/mpeg")), (b"fLaC\x00", "a", ("audio", "audio/flac")),
            (b'\xef\xbb\xbf<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"/>', "a.svg", ("image", "image/svg+xml")),
            (b"<svg viewBox='0 0 1 1'/>", "a", ("image", "image/svg+xml"))):
        assert media.sniff(head, name) == found, name
    # Its name alone makes nothing a picture, and what a browser does not draw is not offered.
    for head, name in ((b"secret=1\n", "notes.png"), (b"<html><script>1</script></html>", "a.svg"), (b"BM", "a.png"),
                       (b"\x00\x00\x00\x18ftypheic", "a.heic"), (b"MZ\x90\x00", "a.gif"), (b"", "a.gif")):
        assert media.sniff(head, name) is None, name


def test_a_path_in_an_answer_is_found(tmp_path):
    project = tmp_path / "project"
    (project / "docs").mkdir(parents=True)
    (project / "docs" / "shot.png").write_bytes(PNG)
    (project / "notes.png").write_text("not a picture", encoding="utf-8")
    assert media.local_path("docs/shot.png", project) == (project / "docs" / "shot.png").resolve()
    assert media.local_path(str(project / "docs" / "shot.png"), tmp_path) == (project / "docs" / "shot.png").resolve()
    assert media.local_path((project / "docs" / "shot.png").as_uri(), tmp_path) == (project / "docs" / "shot.png").resolve()
    found = media.describe(project / "docs" / "shot.png")
    assert found == {"kind": "image", "mime": "image/png", "size": len(PNG), "name": "shot.png"}
    for path, why in ((project / "gone.png", "missing"), (project / "docs", "missing"), (project / "notes.png", "kind")):
        with pytest.raises(media.Refused, match=why):
            media.describe(path)


@pytest.mark.parametrize("source", ["//attacker.example/s/a.png", r"\\attacker.example\s\a.png",
                                    "file://attacker.example/s/a.png", r"\\?\UNC\attacker.example\s\a.png"])
def test_a_picture_on_another_computer_is_refused_without_contacting_it(tmp_path, monkeypatch, source):
    # Looking at such a path makes Windows contact the host (DNS, then SMB with the user's login):
    # the path is refused before anything touches it.
    touched = []
    original = media.Path.resolve
    monkeypatch.setattr(media.Path, "resolve", lambda self, *a, **k: touched.append(str(self)) or original(self, *a, **k))
    with pytest.raises(media.Refused, match="private"):
        media.local_path(source, tmp_path)
    assert touched == []


def test_tickets_name_one_file_each(tmp_path):
    first, second = tmp_path / "a.png", tmp_path / "b.gif"
    first.write_bytes(PNG)
    second.write_bytes(GIF)
    tickets = media.Tickets(limit=2)
    one = tickets.give(first, "image/png")
    assert tickets.give(first, "image/png") == one and tickets.file(one) == (first, "image/png")
    assert tickets.give(second, "image/gif") != one and len(one) >= 20
    assert tickets.file("nonsense") is None and tickets.file("") is None
    # Changed, the file gets another ticket: the page never shows its old picture under the new name.
    first.write_bytes(PNG + b"more")
    other = tickets.give(first, "image/png")
    assert other != one and tickets.file(one) is None  # the oldest of three went
    second.unlink()
    assert tickets.file(tickets.give(first, "image/png")) and tickets.file(next(iter(tickets.rows))) is None
    assert media.byte_range("bytes=0-9", 100) == (0, 9) and media.byte_range("bytes=90-", 100) == (90, 99)
    assert media.byte_range("bytes=-10", 100) == (90, 99) and media.byte_range("bytes=50-500", 100) == (50, 99)
    assert media.byte_range("", 100) is None and media.byte_range("bytes=-", 100) is None and media.byte_range("items=0-1", 100) is None
    assert media.byte_range("bytes=100-", 100) is False and media.byte_range("bytes=9-2", 100) is False


def get(url, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as answer:
            return answer.status, dict(answer.headers), answer.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def test_the_local_server_gives_a_file_out_by_its_ticket(tmp_path):
    from sim_gui.web_host import static_handler
    root = tmp_path / "frontend"
    root.mkdir()
    (root / "index.html").write_text('<html data-theme="light"></html>', encoding="utf-8")
    clip, drawing = tmp_path / "clip.mp4", tmp_path / "drawing.svg"
    clip.write_bytes(MP4)
    drawing.write_text("<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", encoding="utf-8")
    tickets = media.Tickets()
    server = ThreadingHTTPServer(("127.0.0.1", 0), static_handler(root, "dark", b"icon", tickets.file))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        ticket = tickets.give(clip, "video/mp4")
        status, headers, body = get(f"{base}/media/{ticket}/clip.mp4")
        assert status == 200 and body == MP4 and headers["Content-Type"] == "video/mp4" and headers["Accept-Ranges"] == "bytes"
        assert headers["X-Content-Type-Options"] == "nosniff"
        # A player seeks: a part of the file, and a part that is not there.
        status, headers, body = get(f"{base}/media/{ticket}/clip.mp4", Range="bytes=4-11")
        assert status == 206 and body == b"ftypmp42" and headers["Content-Range"] == f"bytes 4-11/{len(MP4)}"
        status, headers, _body = get(f"{base}/media/{ticket}/clip.mp4", Range=f"bytes={len(MP4)}-")
        assert status == 416 and headers["Content-Range"] == f"bytes */{len(MP4)}"
        # Without a ticket there is no file, whatever the path says.
        wrong = ticket[:-1] + ("y" if ticket.endswith("x") else "x")  # one letter off, never the ticket itself
        for path in ("/media/nonsense/clip.mp4", "/media/", f"/media/{wrong}/clip.mp4", "/media/../clip.mp4"):
            assert get(base + path)[0] == 404, path
        # A drawing opened on its own does not run as a page of this address.
        status, headers, _body = get(f"{base}/media/{tickets.give(drawing, 'image/svg+xml')}/drawing.svg")
        assert status == 200 and "sandbox" in headers["Content-Security-Policy"]
        # The page's own files are served as before.
        status, headers, body = get(base + "/index.html")
        assert status == 200 and b'data-theme="dark"' in body and headers["Cache-Control"] == "no-store"
    finally:
        server.shutdown()
        server.server_close()


class Site(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.server.asked.append(self.path)
        body, kind = {"/cat.gif": (GIF, "image/gif"), "/page.html": (b"<html>no</html>", "text/html")}.get(self.path, (None, ""))
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.asked = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_a_file_from_the_web_is_fetched_once_and_only_from_public_hosts(tmp_path, site, monkeypatch):
    base = f"http://127.0.0.1:{site.server_port}"
    # This computer's own network is not opened for an answer's sake.
    with pytest.raises(media.Refused, match="private"):
        media.fetch(base + "/cat.gif", tmp_path / "cache")
    assert site.asked == []

    async def public(_host):
        return True

    monkeypatch.setattr(research, "public_host", public)
    path = media.fetch(base + "/cat.gif", tmp_path / "cache")
    assert path.read_bytes() == GIF and path.suffix == ".gif" and path.parent == tmp_path / "cache"
    assert media.fetch(base + "/cat.gif", tmp_path / "cache") == path and site.asked == ["/cat.gif"]  # kept, not asked again
    # Only media is kept; what is not there is said so.
    for address, why in (("/page.html", "kind"), ("/gone.png", "fetch")):
        with pytest.raises(media.Refused, match=why):
            media.fetch(base + address, tmp_path / "cache")
    assert [item.name for item in (tmp_path / "cache").iterdir()] == [path.name]


def test_the_bridge_shows_a_file_and_asks_before_the_web(tmp_path, monkeypatch):
    from test_desktop_features import call
    from test_qt_bridge import bridge_with_chat
    app, bridge, session = bridge_with_chat(tmp_path)
    (tmp_path / "shot.png").write_bytes(PNG)
    (tmp_path / "notes.png").write_text("not a picture", encoding="utf-8")
    fetched = []

    def fetch(url, folder, proxy=""):
        fetched.append((url, folder))
        (tmp_path / "from-web.gif").write_bytes(GIF)
        return tmp_path / "from-web.gif"

    monkeypatch.setattr(media, "fetch", fetch)
    try:
        assert bridge.settings.values["media_inline"] is True and bridge.settings.values["media_gif_autoplay"] is True
        shown = call(app, bridge, "media_open", id=session["id"], src="shot.png")
        assert shown["ok"] and shown["kind"] == "image" and shown["name"] == "shot.png" and shown["size"] == len(PNG)
        ticket = shown["url"].split("/")[2]
        assert shown["url"] == f"/media/{ticket}/shot.png" and bridge.media_file(ticket) == ((tmp_path / "shot.png").resolve(), "image/png")
        assert call(app, bridge, "media_open", id=session["id"], src="gone.png") == {"ok": False, "error": "missing"}
        assert call(app, bridge, "media_open", id=session["id"], src="notes.png") == {"ok": False, "error": "kind"}
        # A file on the web: not until the user says so, then through the app, never by the page.
        address = "https://example.org/cat.gif?id=7"
        assert call(app, bridge, "media_open", id=session["id"], src=address) == {"ok": False, "error": "remote"}
        assert fetched == []
        shown = call(app, bridge, "media_open", id=session["id"], src=address, confirmed=True)
        assert shown["ok"] and shown["kind"] == "gif" and fetched == [(address, bridge.settings.directory / "media-cache")]
        call(app, bridge, "save_settings", media_remote="always")
        assert call(app, bridge, "media_open", id=session["id"], src=address)["ok"]
        call(app, bridge, "save_settings", media_remote="never")
        assert call(app, bridge, "media_open", id=session["id"], src=address, confirmed=True) == {"ok": False, "error": "remote"}
        assert len(fetched) == 2
    finally:
        bridge.close()


def test_the_settings_keep_how_media_is_shown(tmp_path):
    settings = Settings(tmp_path)
    assert settings.values["media_remote"] == "ask"
    saved = settings.save({"media_inline": False, "media_gif_autoplay": False, "media_remote": "always"})
    assert (saved["media_inline"], saved["media_gif_autoplay"], saved["media_remote"]) == (False, False, "always")
    with pytest.raises(ValueError):
        settings.save({"media_remote": "sometimes"})
