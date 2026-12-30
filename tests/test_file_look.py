"""What the changes and the files of a project show of a file that is no text: the picture, the sound or the clip itself, the
version before beside it, an array of NumPy drawn and told in words, the head of a table (sim_gui/file_desk.py)."""
from __future__ import annotations

import os
from pathlib import Path
import struct
import subprocess
from types import SimpleNamespace
import urllib.error
import urllib.request
import zlib

import pytest

from sim_gui.file_desk import FileDesk
from sim_gui.lock_desk import LockDesk
from sim_gui.services import file_look, media, turns, workspace
from sim_gui.services.changes import MAX_BYTES, ChangeTracker

PNG, JPG, WAV = b"\x89PNG\r\n\x1a\n" + b"\0" * 40, b"\xff\xd8\xff\xe0" + b"\0" * 60, b"RIFF\0\0\0\0WAVEfmt " + b"\0" * 30


def array(shape, kind="|u1", data=None, columns=False, version=1):
    """A .npy file as NumPy writes it, made without it: the app has none."""
    said = f"{{'descr': {kind!r}, 'fortran_order': {columns}, 'shape': {tuple(shape)!r}, }}"
    long = 2 if version == 1 else 4
    said += " " * (64 - (8 + long + len(said) + 1) % 64) + "\n"
    count = 1
    for one in shape:
        count *= one
    body = data if data is not None else bytes(index * 7 % 256 for index in range(count))
    return b"\x93NUMPY" + bytes([version, 0]) + len(said).to_bytes(long, "little") + said.encode("latin-1") + body


def pixels(png):
    """(width, height, channels, the rows) of a PNG the app has made."""
    at, found = 8, {}
    while at < len(png):
        size, kind = struct.unpack(">I4s", png[at:at + 8])
        assert zlib.crc32(png[at + 4:at + 8 + size]) == struct.unpack(">I", png[at + 8 + size:at + 12 + size])[0]
        found[kind] = png[at + 8:at + 8 + size]
        at += 12 + size
    width, height, depth, colour = struct.unpack(">IIBB", found[b"IHDR"][:10])
    channels, lines = {0: 1, 2: 3, 6: 4}[colour], zlib.decompress(found[b"IDAT"])
    stride = width * channels + 1
    assert depth == 8 and len(lines) == stride * height and set(lines[::stride]) <= {0}
    return width, height, channels, b"".join(lines[row * stride + 1:(row + 1) * stride] for row in range(height))


def given(tickets, url):
    """What the app's server gives out for this address."""
    source, _kind = tickets.file(url.split("/")[2])
    return source if isinstance(source, bytes) else source.read_bytes()


# What a file looks like ---------------------------------------------------------------------------------------------

def test_a_file_is_told_by_what_is_in_it(tmp_path):
    tickets = media.Tickets()
    for name, body, kind in (("0.jpg", JPG, "image"), ("photo.dat", PNG, "image"), ("a.gif", b"GIF89a\0\0", "gif"), ("v.wav", WAV, "audio"),
                             ("icon.ico", b"\0\0\1\0\1\0" + b"\0" * 20, "image"), ("c.mp4", b"\0\0\0\x18ftypisom" + b"\0" * 20, "video")):
        path = tmp_path / name
        path.write_bytes(body)
        seen = file_look.look(tickets, path, path)
        assert (seen["kind"], seen["name"], seen["size"]) == (kind, name, len(body)), name
        assert given(tickets, seen["url"]) == body and seen["url"].endswith("/" + name)
    for name, body in (("a.txt", b"words"), ("fake.png", b"not a picture"), ("x.bin", b"\0\1\2"), ("empty.jpg", b"")):
        path = tmp_path / name
        path.write_bytes(body)
        assert file_look.look(tickets, path, path) is None, name
    assert file_look.look(tickets, tmp_path / "gone.png", tmp_path / "gone.png") is None


def test_a_version_that_lies_in_no_file_is_given_out_too(tmp_path):
    tickets = media.Tickets()
    seen = file_look.look(tickets, PNG, tmp_path / "logo.png")
    assert given(tickets, seen["url"]) == PNG and seen["size"] == len(PNG)
    assert file_look.look(tickets, PNG, tmp_path / "logo.png")["url"] == seen["url"]  # the same bytes: the picture on the page stays


def test_bytes_kept_for_the_page_do_not_grow_without_end(monkeypatch):
    monkeypatch.setattr(media, "KEPT", 100)
    tickets = media.Tickets()
    first, second, third = (tickets.keep(bytes([one]) * 40, "image/png") for one in (1, 2, 3))
    assert tickets.file(first) is None and tickets.file(second)[0] == b"\2" * 40 and tickets.file(third)[0] == b"\3" * 40
    assert tickets.file(tickets.keep(b"\4" * 500, "image/png"))[0] == b"\4" * 500  # one that is larger alone: shown all the same


@pytest.mark.parametrize("version", [1, 2])
def test_an_array_is_told_in_words_and_drawn(tmp_path, version):
    tickets, path = media.Tickets(), tmp_path / "0.npy"
    path.write_bytes(array((20, 10, 3), version=version))
    seen = file_look.look(tickets, path, path)
    assert (seen["kind"], seen["shape"], seen["type"], seen["low"], seen["high"], seen["order"]) == ("array", [20, 10, 3], "uint8", 0, 255, "RGB")
    raw = path.read_bytes()[-600:]
    assert pixels(given(tickets, seen["pictures"]["RGB"])) == (10, 20, 3, raw)
    # OpenCV keeps blue first: the other way of reading is one press away.
    turned = pixels(given(tickets, seen["pictures"]["BGR"]))[3]
    assert turned[:6] == bytes([raw[2], raw[1], raw[0], raw[5], raw[4], raw[3]])


def test_a_copy_that_training_keeps_beside_its_picture_has_its_colours(tmp_path):
    """0.npy beside 0.jpg is what YOLO's cache leaves: the picture as OpenCV read it, blue first."""
    (tmp_path / "0.jpg").write_bytes(JPG)
    path = tmp_path / "0.npy"
    path.write_bytes(array((16, 16, 3)))
    assert file_look.look(media.Tickets(), path, path)["order"] == "BGR"


def test_other_arrays_that_are_pictures(tmp_path):
    tickets, path = media.Tickets(), tmp_path / "a.npy"
    planes = bytes([1] * 144 + [2] * 144 + [3] * 144)
    path.write_bytes(array((1, 3, 12, 12), data=planes))  # a batch of one, the channels first
    assert pixels(given(tickets, file_look.look(tickets, path, path)["pictures"]["RGB"])) == (12, 12, 3, bytes([1, 2, 3]) * 144)
    # A mask of classes 0..2 would be black: it is drawn brighter, and the words say what is in it.
    path.write_bytes(array((12, 12), data=bytes([0, 1, 2] * 48)))
    seen = file_look.look(tickets, path, path)
    assert (seen["low"], seen["high"]) == (0, 2) and pixels(given(tickets, seen["url"]))[3][:3] == bytes([0, 127, 254])
    path.write_bytes(array((12, 12), kind="|b1", data=bytes([0, 1] * 72)))
    assert pixels(given(tickets, file_look.look(tickets, path, path)["url"]))[3][:2] == bytes([0, 255])


@pytest.mark.parametrize("shape,kind,columns,words", [
    ((120, 5), "<f4", False, "float32"), ((3,), "<i8", False, "int64"), ((), "<f8", False, "float64"), ((40, 40, 3), "|u1", True, "uint8"),
    ((60000, 8), "|u1", False, "uint8"), ((4, 4), "|u1", False, "uint8"), ((2, 3), "|S10", False, "bytes"), ((2,), "<U7", False, "str"),
    ((5,), "|O", False, "object"), ((5,), "<M8[ns]", False, "datetime64[ns]"), ((5, 5), "<c16", False, "complex128")])
def test_an_array_that_is_no_picture_is_told_in_words_alone(tmp_path, shape, kind, columns, words):
    path = tmp_path / "a.npy"
    path.write_bytes(array(shape, kind, b"\0" * 8, columns))
    seen = file_look.look(media.Tickets(), path, path)
    assert (seen["shape"], seen["type"]) == (list(shape), words) and "url" not in seen and "pictures" not in seen


def test_fields_of_a_record_are_named(tmp_path):
    path, kind = tmp_path / "a.npy", [("time", "<f8"), ("speed", "<f4")]
    path.write_bytes(array((9,), data=b"\0" * 8).replace(b"'|u1'", repr(kind).encode()).replace(b"\x76\0", b"\x76\0", 1))
    head = path.read_bytes()
    size = head.index(b"\n") + 1 - 10
    path.write_bytes(head[:8] + size.to_bytes(2, "little") + head[10:])
    seen = file_look.look(media.Tickets(), path, path)
    assert seen["type"] == "time float64, speed float32"


@pytest.mark.parametrize("body", [
    b"\x93NUMPY", b"\x93NUMPY\1\0\xff\xff{", b"\x93NUMPY\1\0\x10\0" + b"__import__('os')", b"\x93NUMPY\1\0\x20\0" + b"{'shape': (9999999999999999999,)} ",
    array((20, 20, 3))[:200], array((20, 20)).replace(b"(20, 20)", b"(-1, 20)"), array((20, 20)).replace(b"'|u1'", b"'zzz'"), b"\x93NUMPY\2\0\xff\xff\xff\x7f{}"])
def test_a_broken_array_breaks_nothing(tmp_path, body):
    path = tmp_path / "a.npy"
    path.write_bytes(body)
    seen = file_look.look(media.Tickets(), path, path)
    assert seen is None or "url" not in seen and "pictures" not in seen


# The server gives out what lies in no file ---------------------------------------------------------------------------

def test_the_server_gives_kept_bytes_whole_and_in_parts(tmp_path):
    from http.server import ThreadingHTTPServer
    import threading
    from sim_gui.web_host import static_handler
    (tmp_path / "index.html").write_text("page", encoding="utf-8")
    tickets = media.Tickets()
    server = ThreadingHTTPServer(("127.0.0.1", 0), static_handler(tmp_path, "dark", b"icon", tickets.file))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        address = f"http://127.0.0.1:{server.server_port}/media/{tickets.keep(WAV, 'audio/wav')}/v.wav"
        with urllib.request.urlopen(address, timeout=10) as answer:
            assert answer.status == 200 and answer.headers["Content-Type"] == "audio/wav" and answer.read() == WAV
        with urllib.request.urlopen(urllib.request.Request(address, headers={"Range": "bytes=4-11"}), timeout=10) as answer:
            assert answer.status == 206 and answer.read() == WAV[4:12]
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(urllib.request.Request(address, headers={"Range": f"bytes={len(WAV)}-"}), timeout=10)
        assert refused.value.code == 416
    finally:
        server.shutdown()
        server.server_close()


# The changes --------------------------------------------------------------------------------------------------------

@pytest.fixture
def desk(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    session = {"id": "c1", "project": str(project), "title": "A chat", "messages": [{"role": "assistant", "blocks": []}]}
    bridge = SimpleNamespace(settings=SimpleNamespace(directory=tmp_path / "data", values={"locks_enabled": True, "locks_servers": {}}),
                             sessions={"c1": session}, mark=lambda *_args: None, media_tickets=media.Tickets())
    bridge.lock_desk = LockDesk(bridge)
    made = FileDesk(bridge)
    made.session, made.project, made.runtime = session, project, tmp_path / "runtime"
    made.change = lambda path: made.of_chat(session, made.runtime, path)
    made.bytes = lambda side: given(bridge.media_tickets, side["url"])
    return made


def git(project, *args):
    subprocess.run(["git", "-C", str(project), "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.autocrlf=false", *args], check=True, capture_output=True, stdin=subprocess.DEVNULL)


@pytest.mark.parametrize("repository", [False, True])
def test_a_picture_the_chat_changed_is_shown_before_and_after(desk, repository):
    for name in ("changed.png", "gone.png"):
        (desk.project / name).write_bytes(PNG)
    if repository:
        git(desk.project, "init", "-q")
        git(desk.project, "add", ".")
        git(desk.project, "commit", "-qm", "first")
    ChangeTracker(desk.project, desk.runtime)
    (desk.project / "changed.png").write_bytes(JPG)
    (desk.project / "gone.png").unlink()
    (desk.project / "new.wav").write_bytes(WAV)
    changed = desk.change("changed.png")
    assert changed["binary"] and changed["content"] == "" and (changed["old_bytes"], changed["new_bytes"]) == (len(PNG), len(JPG))
    assert desk.bytes(changed["was"]) == PNG and desk.bytes(changed["now"]) == JPG
    gone = desk.change("gone.png")
    assert desk.bytes(gone["was"]) == PNG and "now" not in gone
    new = desk.change("new.wav")
    assert new["now"]["kind"] == "audio" and "was" not in new and new["old_bytes"] == 0


def test_what_is_no_picture_stays_as_it_was(desk):
    (desk.project / "a.py").write_text("one\n", encoding="utf-8")
    ChangeTracker(desk.project, desk.runtime)
    (desk.project / "a.py").write_text("one\ntwo\n", encoding="utf-8")
    (desk.project / "x.bin").write_bytes(b"\0\1\2")
    text, binary = desk.change("a.py"), desk.change("x.bin")
    assert "+two" in text["content"] and not {"was", "now", "binary", "large", "head"} & set(text)
    assert binary["binary"] and not {"was", "now"} & set(binary)


def test_a_large_file_is_shown_and_its_lost_version_told(desk):
    """Over 2 MB no copy is kept: the picture there is now is shown, what it was is only told by its size."""
    (desk.project / "big.png").write_bytes(PNG + b"\1" * MAX_BYTES)
    (desk.project / "log.txt").write_bytes(b"line\n" * 10)
    tracker = ChangeTracker(desk.project, desk.runtime)
    was = (desk.project / "big.png").stat().st_size
    (desk.project / "big.png").write_bytes(PNG + b"\2" * (MAX_BYTES + 9))
    (desk.project / "log.txt").write_bytes(b"line\n" * (MAX_BYTES // 5 + 1))
    big = desk.change("big.png")
    assert big["now"]["size"] == was + 9 and "was" not in big and (big["old_bytes"], big["lost"]) == (was, True)
    log = desk.change("log.txt")
    assert log["large"] and log["content"] == "" and (log["old_bytes"], log["new_bytes"]) == (50, MAX_BYTES // 5 * 5 + 5)
    row = next(row for row in tracker.summary()["files"] if row["path"] == "big.png")
    assert row["binary"] and row["old_bytes"] == was


def test_a_drawing_in_words_is_shown_both_ways(desk):
    ChangeTracker(desk.project, desk.runtime)
    (desk.project / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>\n', encoding="utf-8")
    change = desk.change("logo.svg")
    assert change["now"]["kind"] == "image" and "+<svg" in change["content"] and "binary" not in change


def test_a_table_brings_the_names_of_its_columns(desk):
    rows = "time,mode,\"what, exactly\"\n" + "".join(f"{one},manual,hit\n" for one in range(40))
    (desk.project / "bench.csv").write_text(rows, encoding="utf-8")
    ChangeTracker(desk.project, desk.runtime)
    (desk.project / "bench.csv").write_text(rows + "40,auto,miss\n", encoding="utf-8")
    change = desk.change("bench.csv")
    assert change["head"] == 'time,mode,"what, exactly"' and "time,mode" not in change["content"]
    (desk.project / "bench.csv").unlink()
    assert desk.change("bench.csv")["head"] == 'time,mode,"what, exactly"'
    # A name of a column over two lines is one record still.
    (desk.project / "two.csv").write_text('a,"b\nc",d\n1,2,3\n', encoding="utf-8")
    assert desk.change("two.csv")["head"] == 'a,"b\nc",d'


def test_a_closed_picture_is_not_shown(desk):
    """Settings -> Locks: of a closed file's change only what was added is on the screen; a picture has no such part."""
    (desk.project / "passport.png").write_bytes(PNG)
    ChangeTracker(desk.project, desk.runtime)
    (desk.project / "passport.png").write_bytes(JPG)
    desk.locks.list(desk.project).set_rules([{"rule": "passport.png"}])
    change = desk.change("passport.png")
    assert change["closed"] and not {"was", "now"} & set(change) and change["new_bytes"] == len(JPG)
    desk.locks.bridge.settings.values["locks_enabled"] = False
    assert "now" in desk.change("passport.png")


def test_a_turn_shows_its_picture_before_and_after(desk, tmp_path):
    path, before = desk.project / "a.png", tmp_path / "1.bak"
    path.write_bytes(JPG)
    before.write_bytes(PNG)
    change = desk.of_turn(desk.session, {"path": str(path), "backup": str(before)})
    assert desk.bytes(change["was"]) == PNG and desk.bytes(change["now"]) == JPG and (change["old_bytes"], change["new_bytes"]) == (len(PNG), len(JPG))
    assert "was" not in desk.of_turn(desk.session, {"path": str(path), "backup": ""})
    (desk.project / "t.py").write_text("x\n", encoding="utf-8")
    assert desk.of_turn(desk.session, {"path": str(desk.project / "t.py"), "backup": ""}) == turns.diff({"path": str(desk.project / "t.py"), "backup": ""})


# Git ----------------------------------------------------------------------------------------------------------------

def test_git_shows_pictures_too(desk):
    git(desk.project, "init", "-q")
    for name in ("a.png", "gone.png"):
        (desk.project / name).write_bytes(PNG)
    (desk.project / "a.py").write_text("one\n", encoding="utf-8", newline="\n")
    git(desk.project, "add", ".")
    git(desk.project, "commit", "-qm", "first")
    (desk.project / "a.png").write_bytes(JPG)
    (desk.project / "gone.png").unlink()
    (desk.project / "снимок.png").write_bytes(PNG)
    (desk.project / "a.py").write_text("one\nдва\n", encoding="utf-8", newline="\n")
    (desk.project / "новый.txt").write_text("раз\nдва\n", encoding="utf-8", newline="\n")
    rows = {row["path"]: row for row in workspace.git_status(str(desk.project))["files"]}
    assert rows["a.png"] == {"path": "a.png", "status": "M", "binary": True, "old_bytes": len(PNG), "new_bytes": len(JPG)}
    assert rows["gone.png"]["binary"] and rows["gone.png"]["old_bytes"] == len(PNG) and rows["gone.png"]["new_bytes"] == 0
    assert rows["снимок.png"] == {"path": "снимок.png", "status": "??", "binary": True, "old_bytes": 0, "new_bytes": len(PNG)}
    assert (rows["a.py"]["added"], rows["a.py"]["removed"]) == (1, 0) and (rows["новый.txt"]["added"], rows["новый.txt"]["removed"]) == (2, 0)
    changed = desk.of_git(str(desk.project), "a.png")
    assert desk.bytes(changed["was"]) == PNG and desk.bytes(changed["now"]) == JPG and changed["content"] == ""
    assert desk.bytes(desk.of_git(str(desk.project), "gone.png")["was"]) == PNG
    new = desk.of_git(str(desk.project), "снимок.png")
    assert desk.bytes(new["now"]) == PNG and "was" not in new
    assert "+два" in desk.of_git(str(desk.project), "a.py")["content"] and "+раз" in desk.of_git(str(desk.project), "новый.txt")["content"]


def test_a_change_too_long_to_show_whole_says_so(desk):
    """It ended in the middle of a line without a word."""
    git(desk.project, "init", "-q")
    line = "one more line of a log\n"
    (desk.project / "run.log").write_text(line * 20000, encoding="utf-8", newline="\n")
    seen = desk.of_git(str(desk.project), "run.log")
    assert "cut" not in seen and seen["content"].count("\n+one more") == 20000  # as long a file as is read is shown whole
    git(desk.project, "add", "run.log")
    git(desk.project, "commit", "-qm", "log")
    (desk.project / "run.log").write_text(line * 90000, encoding="utf-8", newline="\n")
    git(desk.project, "commit", "-qam", "longer")
    (desk.project / "run.log").write_text("short\n", encoding="utf-8", newline="\n")
    seen = desk.of_git(str(desk.project), "run.log")
    assert seen["cut"] and seen["size"] > 90000 * len(line) > len(seen["content"]) > 1_500_000 and seen["content"].endswith("\n-" + line)


def test_the_files_of_a_new_folder_are_listed_one_by_one(desk):
    """Git tells of a new folder as one thing, "data/", and there was nothing to open in it."""
    git(desk.project, "init", "-q")
    for name in ("data/0.png", "data/more/1.png"):
        (desk.project / name).parent.mkdir(parents=True, exist_ok=True)
        (desk.project / name).write_bytes(PNG)
    told = workspace.git_status(str(desk.project))
    assert [row["path"] for row in told["files"]] == ["data/0.png", "data/more/1.png"] and "more" not in told
    for n in range(workspace.MAX_ROWS + 20):
        (desk.project / "data" / f"{n + 10}.txt").write_text("x\n", encoding="utf-8")
    told = workspace.git_status(str(desk.project))
    assert len(told["files"]) == workspace.MAX_ROWS and told["more"] == 22


def test_a_project_that_is_a_folder_of_a_repository(desk):
    """Git tells the paths from the repository's own folder: the files were listed so, and every one of them opened empty."""
    git(desk.project, "init", "-q")
    inner = desk.project / "app"
    inner.mkdir()
    (inner / "a.py").write_text("one\n", encoding="utf-8", newline="\n")
    (desk.project / "other.py").write_text("one\n", encoding="utf-8", newline="\n")
    git(desk.project, "add", ".")
    git(desk.project, "commit", "-qm", "first")
    for path in (inner / "a.py", desk.project / "other.py"):
        path.write_text("one\ntwo\n", encoding="utf-8", newline="\n")
    (inner / "0.png").write_bytes(PNG)
    rows = {row["path"]: row for row in workspace.git_status(str(inner))["files"]}
    assert set(rows) == {"a.py", "0.png"} and rows["a.py"]["added"] == 1
    assert "+two" in desk.of_git(str(inner), "a.py")["content"] and "now" in desk.of_git(str(inner), "0.png")


def test_a_repository_without_a_commit_yet(desk):
    git(desk.project, "init", "-q")
    (desk.project / "a.png").write_bytes(PNG)
    (desk.project / "a.py").write_text("one\n", encoding="utf-8")
    git(desk.project, "add", "a.py")
    rows = {row["path"]: row for row in workspace.git_status(str(desk.project))["files"]}
    assert rows["a.png"]["binary"] and set(rows) == {"a.png", "a.py"}
    assert "now" in desk.of_git(str(desk.project), "a.png") and "+one" in desk.of_git(str(desk.project), "a.py")["content"]


# The files of the project -------------------------------------------------------------------------------------------

def test_a_file_of_the_project_opens_whatever_it_is(desk):
    """The list of files answered "Binary file: open it in its associated application" to a press on a picture."""
    project = str(desk.project)
    (desk.project / "0.jpg").write_bytes(JPG)
    (desk.project / "x.bin").write_bytes(b"\0\1\2")
    (desk.project / "a.py").write_text("one\nдва\n", encoding="utf-8", newline="\n")
    (desk.project / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    picture = desk.read(project, "0.jpg")
    assert desk.bytes(picture["now"]) == JPG and picture["content"] == "" and picture["size"] == len(JPG)
    assert desk.read(project, "x.bin") == {"path": "x.bin", "content": "", "size": 3, "binary": True}
    assert desk.read(project, "a.py") == {"path": "a.py", "content": "one\nдва\n", "size": 11}
    drawing = desk.read(project, "logo.svg")
    assert drawing["now"]["kind"] == "image" and drawing["content"].startswith("<svg")
    (desk.project.parent / "outside.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        desk.read(project, "../outside.txt")
    with pytest.raises(OSError):
        desk.read(project, "missing.py")


def test_a_log_of_powershell_is_text(desk):
    (desk.project / "run.log").write_text("готово\r\n", encoding="utf-16")
    (desk.project / "noise.log").write_bytes(b"\xff\xfe" + bytes(range(256)) * 20)
    assert desk.read(str(desk.project), "run.log")["content"].strip() == "готово" and desk.read(str(desk.project), "noise.log")["binary"]
    ChangeTracker(desk.project, desk.runtime)
    (desk.project / "run.log").write_text("готово\r\nещё\r\n", encoding="utf-16")
    assert "+ещё" in desk.change("run.log")["content"]


def test_the_beginning_of_a_long_file_is_shown(desk):
    line = "строка номер один\n"
    (desk.project / "log.txt").write_text(line * 60000, encoding="utf-8", newline="\n")
    seen = desk.read(str(desk.project), "log.txt")
    assert seen["cut"] and seen["size"] == len(line.encode()) * 60000 and set(seen["content"].splitlines()) == {line.strip()}
    assert 400_000 < len(seen["content"].encode()) <= workspace.MAX_FILE


def test_a_long_log_of_powershell_ends_with_a_whole_line(desk):
    line = "строка журнала\r\n"
    (desk.project / "run.log").write_bytes(b"\xff\xfe" + (line * 20000).encode("utf-16-le"))
    seen = desk.read(str(desk.project), "run.log")
    assert seen["cut"] and set(seen["content"].splitlines()) == {line.strip()}
    (desk.project / "one.txt").write_text("a" + "ж" * workspace.MAX_FILE, encoding="utf-8")  # a line without an end, cut inside of a letter
    assert desk.read(str(desk.project), "one.txt")["content"].strip("aж") == ""


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="Windows keeps its pipes elsewhere")
def test_a_pipe_in_the_project_is_not_waited_for(desk):
    os.mkfifo(desk.project / "pipe")
    assert desk.read(str(desk.project), "pipe") == {"path": "pipe", "content": "", "size": 0, "binary": True}


def link(at, to):
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], check=True, capture_output=True)
    else:
        at.symlink_to(to, target_is_directory=True)


def test_the_search_does_not_go_where_a_link_leads(desk, tmp_path):
    """One that led back to the project gave the same file a hundred times, one that led elsewhere files that do not open."""
    other = tmp_path / "other"
    for folder in (other, desk.project / "src"):
        folder.mkdir()
        (folder / "note.txt").write_text("x")
    for name, to in (("back", desk.project), ("outside", other)):
        link(desk.project / name, to)
    try:
        assert [row["path"] for row in workspace.find_files(str(desk.project), "note")["files"]] == ["src/note.txt"]
        with pytest.raises(ValueError, match="outside the selected project") as wrong:
            workspace.list_directory(str(desk.project), "outside")
        assert wrong.value.told["key"] == "pathOutside"
    finally:
        for name in ("back", "outside"):
            (os.rmdir if os.name == "nt" else os.unlink)(desk.project / name)


def test_a_folder_is_listed_with_sizes_folders_first(desk):
    (desk.project / "b").mkdir()
    (desk.project / "node_modules").mkdir()
    (desk.project / "a.txt").write_bytes(b"12345")
    (desk.project / "B.txt").write_bytes(b"")
    assert workspace.list_directory(str(desk.project)) == [{"name": "b", "path": "b", "directory": True},
                                                          {"name": "a.txt", "path": "a.txt", "directory": False, "size": 5},
                                                          {"name": "B.txt", "path": "B.txt", "directory": False, "size": 0}]


def test_a_long_folder_comes_in_parts(desk):
    for n in range(620):
        (desk.project / f"{n}.jpg").write_bytes(b"")
    first = workspace.list_directory(str(desk.project))
    assert [row["name"] for row in first[8:12]] == ["8.jpg", "9.jpg", "10.jpg", "11.jpg"] and len(first) == 501 and first[-1] == {"more": 120}
    assert len(workspace.list_directory(str(desk.project), "", 610)) == 611 and len(workspace.list_directory(str(desk.project), "", 5000)) == 620


def test_a_file_is_found_by_a_part_of_its_name(desk):
    for name in ("src/app/search.py", "src/app/view.py", "docs/search.md", "tests/test_search.py", "node_modules/search/x.js", "Снимки/поиск.png"):
        path = desk.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    found = lambda words: [row["path"] for row in workspace.find_files(str(desk.project), words)["files"]]
    assert found("search") == ["docs/search.md", "src/app/search.py", "tests/test_search.py"]  # by a name that begins so first, then by the path
    assert found("src search") == ["src/app/search.py"] and found("app/v") == ["src/app/view.py"] and found("ПОИСК") == ["Снимки/поиск.png"]
    assert found("nothing") == [] and found("  ") == []
    assert workspace.find_files(str(desk.project), "s", limit=2)["more"]
