"""One's own model in one press, without the network: a small server here stands in for GitHub and
Hugging Face, and can break off, lie about a file or stop in the middle as they do."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sim_gui.services import model_servers
from sim_gui.services.own_model import downloads, engines, hardware, models, profile, trial
from sim_gui.services.own_model.downloads import Control, Stopped, Trouble, Web, download, part_of, unpack
from sim_gui.services.own_model.setup import OwnModel
from test_worker_integration import Client, api  # noqa: F401 (a fixture)

GB = 2 ** 30
DATA = bytes(range(256)) * 12000  # 3 MB


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Site(BaseHTTPRequestHandler):
    """GET with Range, like the sites' storage; server.cut: bytes to give before breaking off, once
    each; server.plain: no Range is understood; server.slow: seconds between pieces."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        site = self.server
        site.seen.append((self.path, self.headers.get("Range"), self.headers.get("Authorization")))
        if self.path in site.moved:
            self.send_response(302)
            self.send_header("Location", site.moved[self.path])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = site.files.get(self.path)
        if site.errors:
            code, data = site.errors.pop(0), None
        else:
            code = 404
        if data is None:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        start = int(re.match(r"bytes=(\d+)-", self.headers["Range"])[1]) if self.headers.get("Range") and not site.plain else 0
        body = data[start:]
        self.send_response(206 if start else 200)
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        give = site.cut.pop(0) if site.cut else len(body)
        try:
            for at in range(0, min(give, len(body)), 65536):
                self.wfile.write(body[at:min(at + 65536, give)])
                if site.slow:
                    time.sleep(site.slow)
        except OSError:
            pass
        if give < len(body):
            self.close_connection = True
            self.connection.close()


@pytest.fixture
def site(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.daemon_threads = True
    server.files, server.seen, server.cut, server.moved, server.errors, server.plain, server.slow = {}, [], [], {}, [], False, 0
    server.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(downloads, "WAITS", (0, 0, 0))
    monkeypatch.setattr(downloads, "CHUNK", 65536)
    yield server
    server.shutdown()
    server.server_close()


def offer(site, path, data, **values):
    site.files[path] = data
    return {"url": site.url + path, "size": len(data), "sha256": sha(data), **values}


def fetch(file, target, control=None, progress=None):
    with Web() as web:
        return download(web, file, target, control or Control(), progress)


# -- One file ----------------------------------------------------------------------------------------------
def test_a_break_goes_on_from_where_it_was_in_a_folder_with_cyrillic_and_spaces(site, tmp_path):
    file, target = offer(site, "/model.gguf", DATA), tmp_path / "Мои модели и ещё" / "модель один.gguf"
    site.cut = [700_000, 900_000]
    assert fetch(file, target).read_bytes() == DATA
    ranges = [row[1] for row in site.seen]
    assert ranges[0] is None and len(ranges) == 3 and all(re.fullmatch(r"bytes=[1-9]\d*-", row) for row in ranges[1:])
    assert [path.name for path in target.parent.iterdir()] == ["модель один.gguf"]
    # It is there and right: nothing is asked again.
    fetch(file, target)
    assert len(site.seen) == 3


def test_a_part_left_by_the_app_closed_in_the_middle_is_gone_on_with(site, tmp_path):
    file, target = offer(site, "/m", DATA), tmp_path / "m.gguf"
    part_of(target, file).write_bytes(DATA[:1_000_000])
    fetch(file, target)
    assert target.read_bytes() == DATA and [row[1] for row in site.seen] == ["bytes=1000000-"]
    # A part of another version of the file has another name: it is never glued to this one.
    other = offer(site, "/m", DATA[::-1])
    assert part_of(target, other) != part_of(target, file)


def test_a_server_that_cannot_go_on_gives_it_from_the_start(site, tmp_path):
    file, target = offer(site, "/m", DATA), tmp_path / "m.gguf"
    site.plain, site.cut = True, [500_000]
    assert fetch(file, target).read_bytes() == DATA


def test_a_wrong_sum_leaves_nothing_behind(site, tmp_path):
    file = {**offer(site, "/m", DATA), "sha256": sha(b"another")}
    with pytest.raises(Trouble) as said:
        fetch(file, tmp_path / "m.gguf")
    assert said.value.key == "digest" and not list(tmp_path.iterdir())
    # Longer than promised is as wrong as other bytes.
    with pytest.raises(Trouble) as said:
        fetch({**offer(site, "/m", DATA), "size": len(DATA) - 10}, tmp_path / "m.gguf")
    assert said.value.key == "digest" and not list(tmp_path.iterdir())


def test_a_site_that_is_away_is_tried_again_and_then_said(site, tmp_path):
    file = offer(site, "/m", DATA)
    site.errors = [503, 502]
    assert fetch(file, tmp_path / "m.gguf").read_bytes() == DATA
    site.errors = [503] * 20
    with pytest.raises(Trouble) as said:
        fetch({**file, "sha256": sha(DATA[1:])}, tmp_path / "n.gguf")
    assert said.value.key == "offline" and len(site.errors) == 16
    site.errors = [401]
    with pytest.raises(Trouble) as said:
        fetch(file, tmp_path / "o.gguf")
    assert said.value.key == "denied"
    with pytest.raises(Trouble) as said:
        fetch({**file, "url": site.url + "/none"}, tmp_path / "o.gguf")
    assert said.value.key == "gone"


def test_no_room_is_said_before_the_first_byte_and_while_it_goes(site, tmp_path, monkeypatch):
    file = offer(site, "/m", DATA)
    monkeypatch.setattr(downloads, "free_space", lambda _folder: downloads.SPARE + 100)
    with pytest.raises(Trouble) as said:
        fetch(file, tmp_path / "m.gguf")
    assert said.value.key == "space" and not site.seen
    # Another program takes the room meanwhile: the part stays, to go on when there is room again.
    answers = iter([10 * GB, 10 * GB])
    monkeypatch.setattr(downloads, "free_space", lambda _folder: next(answers, 0))
    monkeypatch.setattr(downloads, "LOOK", 1_000_000)
    with pytest.raises(Trouble) as said:
        fetch(file, tmp_path / "m.gguf")
    left = part_of(tmp_path / "m.gguf", file)
    assert said.value.key == "space" and 1_000_000 < left.stat().st_size < len(DATA)
    monkeypatch.setattr(downloads, "free_space", lambda _folder: 10 * GB)
    assert fetch(file, tmp_path / "m.gguf").read_bytes() == DATA


def test_only_https_and_a_key_is_told_to_its_own_host_alone(site, tmp_path):
    with pytest.raises(Trouble) as said:
        fetch({"url": "http://example.com/m", "size": 1, "sha256": sha(b"1")}, tmp_path / "m")
    assert said.value.key == "address"
    site.moved["/start"] = "http://example.com/m"
    with pytest.raises(Trouble) as said:
        fetch({"url": site.url + "/start", "size": 1, "sha256": sha(b"1")}, tmp_path / "m")
    assert said.value.key == "address"
    file = offer(site, "/m", DATA, headers={"Authorization": "Bearer hf_secret"})
    site.moved["/start"] = site.url.replace("127.0.0.1", "localhost") + "/m"
    fetch({**file, "url": site.url + "/start"}, tmp_path / "m")
    assert [row[2] for row in site.seen[-2:]] == ["Bearer hf_secret", None]


def test_downloads_go_through_the_proxy_chosen_in_the_app(tmp_path, monkeypatch):
    seen = []

    class Trap(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_CONNECT(self):
            seen.append(self.path)
            self.send_error(502)
    trap = ThreadingHTTPServer(("127.0.0.1", 0), Trap)
    threading.Thread(target=trap.serve_forever, daemon=True).start()
    monkeypatch.setattr(downloads, "WAITS", (0,))
    try:
        with Web(f"http://127.0.0.1:{trap.server_port}") as web:
            with pytest.raises(Trouble) as said:
                download(web, {"url": "https://huggingface.co/m", "size": 5, "sha256": sha(b"12345")}, tmp_path / "m", Control())
            with pytest.raises(Trouble):
                web.text("https://api.github.com/repos/x/y/releases")
        assert said.value.key == "offline" and set(seen) == {"huggingface.co:443", "api.github.com:443"}
    finally:
        trap.shutdown()
        trap.server_close()


# -- Archives ------------------------------------------------------------------------------------------------
def tar(members, mode="w:gz") -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode=mode) as archive:
        for name, data in members:
            info = tarfile.TarInfo(name)
            if isinstance(data, tuple):
                info.type, info.linkname = data
                archive.addfile(info)
            else:
                info.size, info.mode = len(data), 0o755
                archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


def zipped(members) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members:
            archive.writestr(name, data)
    return out.getvalue()


def test_archives_are_unpacked_side_by_side_without_their_own_folder(tmp_path):
    zstandard = pytest.importorskip("zstandard")
    engine, runtime = tmp_path / "a", tmp_path / "b"
    engine.write_bytes(tar([("llama-b1", (tarfile.DIRTYPE, "")), ("llama-b1/llama-server", b"program"), ("llama-b1/lib/x.so", b"x")]))
    runtime.write_bytes(tar([("cudart-llama-b1-bin-ubuntu-cuda-13.5-x64/libcudart.so.13", b"cuda")]))
    folder = tmp_path / "Движок 1"
    unpack(engine, folder, Control(), "llama-b1-bin-ubuntu-cuda-13.5-x64.tar.gz")
    unpack(runtime, folder, Control(), "cudart-llama-b1-bin-ubuntu-cuda-13.5-x64.tar.gz")
    assert {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()} == {"llama-server", "lib/x.so", "libcudart.so.13"}
    # Ollama's archives keep their folders: "lib" is not the archive's name.
    packed = tmp_path / "c"
    packed.write_bytes(zstandard.compress(tar([("lib/ollama/a.so", b"a")], "w")))
    unpack(packed, folder, Control(), "ollama-linux-amd64-rocm.tar.zst")
    assert (folder / "lib" / "ollama" / "a.so").read_bytes() == b"a"


@pytest.mark.parametrize("name", ["../out.txt", "a/../../out.txt", "/out.txt", "C:/out.txt", "..\\out.txt", "file.txt:hidden"])
def test_an_archive_that_would_write_outside_is_refused(tmp_path, name):
    folder = tmp_path / "in" / "engine"
    for file, data in (("x.zip", zipped([(name, b"bad")])), ("x.tar.gz", tar([(name, b"bad")]))):
        (tmp_path / file).write_bytes(data)
        with pytest.raises(Trouble) as said:
            unpack(tmp_path / file, folder, Control())
        assert said.value.key == "archive"
    assert not [path for path in tmp_path.rglob("*") if path.is_file() and path.name not in ("x.zip", "x.tar.gz")]


def test_a_link_out_of_the_folder_and_a_broken_archive_are_refused(tmp_path):
    (tmp_path / "x.tar.gz").write_bytes(tar([("lib", (tarfile.SYMTYPE, "../../secret"))]))
    (tmp_path / "y.zip").write_bytes(b"not an archive")
    for name in ("x.tar.gz", "y.zip"):
        with pytest.raises(Trouble) as said:
            unpack(tmp_path / name, tmp_path / "engine", Control())
        assert said.value.key == "archive"


# -- The build for this computer -------------------------------------------------------------------------------
def computer(os_name="windows", arch="x64", vendor="nvidia", memory=16, ram=32, driver="621.40", compute=8.9, unified=False):
    card = {"vendor": vendor, "name": "card", "memory": int(memory * GB), "used": 0, "driver": driver, **({"compute": compute} if vendor == "nvidia" else {})}
    return {"os": os_name, "arch": arch, "unified": unified, "memory": {"total": ram * GB, "free": ram * GB}, "cards": [card] if vendor else []}


def order(engine, machine):
    return [row["build"] for row in engines.builds(engine, machine, engines.table()[engine]["assets"])]


@pytest.mark.parametrize(("machine", "first"), [
    (computer(), "cuda13"),
    (computer(driver="566.14"), "cuda12"),                         # an older driver
    (computer(compute=6.1), "cuda12"),                             # Pascal: CUDA 13 left it out
    (computer(compute=12.0), "cuda13"),                            # Blackwell
    (computer(compute=12.0, driver="572.16"), "vulkan"),           # and CUDA 12.4 came before it
    (computer("linux", compute=12.0, driver="570.86"), "cuda12"),  # Linux's build is of 12.8
    (computer(driver="461.40"), "vulkan"),
    (computer(vendor="amd"), "vulkan"),
    (computer("linux", vendor="intel"), "vulkan"),
    (computer(vendor=""), "cpu"),
    (computer("linux", "arm64", vendor=""), "cpu"),
    (computer("linux", "arm64"), "cuda13"),
    (computer("macos", "arm64", vendor="", unified=True), "metal"),
])
def test_the_build_of_llama_cpp_follows_the_system_the_card_and_its_driver(machine, first):
    rows = engines.builds("llamacpp", machine, engines.table()["llamacpp"]["assets"])
    assert rows[0]["build"] == first
    names = " ".join(rows[0]["files"])
    assert ("arm64" in names) == (machine["arch"] == "arm64") and {"windows": "win", "linux": "ubuntu", "macos": "macos"}[machine["os"]] in names
    # A CUDA build comes with the libraries of the same CUDA; when nothing else works there is the processor.
    if first.startswith("cuda"):
        engine, runtime = rows[0]["files"]
        assert runtime.startswith("cudart-") and re.search(r"cuda-([\d.]+)", engine)[1] == re.search(r"cuda-([\d.]+)", runtime)[1]
    if machine["os"] != "macos":
        assert {"vulkan", "cpu"} <= {row["build"] for row in rows}


def test_the_other_engines_have_their_own_files_and_an_intel_mac_gets_ollama():
    assert order("koboldcpp", computer())[0] == "cuda" and order("koboldcpp", computer(vendor="amd")) == ["vulkan", "oldpc"]
    assert order("koboldcpp", computer("linux", "arm64")) == []
    assert order("ollama", computer(vendor="amd")) == ["rocm", "standard"] and order("ollama", computer("linux")) == ["standard"]
    intel = computer("macos", "x64", vendor="", ram=16)
    assert order("llamacpp", intel) == [] and OwnModel.engine_for(intel)["engine"] == "ollama"
    assert OwnModel.engine_for(computer())["engine"] == "llamacpp"


def test_the_cards_are_read_as_the_drivers_tell_them(monkeypatch, tmp_path):
    said = {"compute_cap": "NVIDIA GeForce GTX 1080 Ti, 581.15, 11264, 300, 6.1\nNVIDIA GeForce RTX 5090, 581.15, 32607, 900, 12.0\n"}

    def run(*command, **_values):
        asked = " ".join(command)
        if "compute_cap" in asked:
            return said["compute_cap"]
        return "NVIDIA GeForce GTX 1060 6GB, 471.11, 6144, 0\n" if "memory.used" in asked else ""
    monkeypatch.setattr(hardware, "run", run)
    old, new = hardware.nvidia_cards()
    assert (old["compute"], new["compute"], new["memory"]) == (6.1, 12.0, 32607 * 2 ** 20)
    said["compute_cap"] = ""  # an older driver does not know the question
    assert hardware.nvidia_cards()[0]["compute"] < hardware.TURING
    assert hardware.generation("NVIDIA GeForce RTX 5070 Ti") > hardware.BLACKWELL > hardware.generation("NVIDIA GeForce RTX 4080 SUPER") > hardware.TURING
    for name, values in {"card0": ("0x1002", "17163091968"), "card1": ("0x8086", "")}.items():
        (tmp_path / name / "device").mkdir(parents=True)
        (tmp_path / name / "device" / "vendor").write_text(values[0], encoding="ascii")
        if values[1]:
            (tmp_path / name / "device" / "mem_info_vram_total").write_text(values[1], encoding="ascii")
    assert [(card["vendor"], card["memory"]) for card in hardware.linux_cards(tmp_path)] == [("amd", 17163091968), ("intel", 0)]
    # The graphics built into the processor are not a card to run a model on.
    machine = {"cards": [{"vendor": "amd", "name": "Graphics", "memory": 512 * 2 ** 20}]}
    assert hardware.main_card(machine) is None


def test_the_versions_on_github_start_with_the_stable_one():
    asset = {"name": "llama-b7-bin-win-cpu-x64.zip", "size": 5, "digest": "sha256:" + sha(b"7")}
    pages = {"/releases/latest": {"tag_name": "v2.0.0"}, "nightly-tag.txt": "b7\n",
             "/releases/tags/b7": {"tag_name": "b7", "prerelease": True, "published_at": "2026-12-16T10:00:00Z", "assets": [asset]},
             "?per_page=10": [{"tag_name": "b9", "prerelease": True, "assets": [asset]}, {"tag_name": "v2.0.0", "assets": []},
                              {"tag_name": "b7", "prerelease": True, "assets": [asset]}]}

    def page(url):
        found = next(value for tail, value in pages.items() if url.endswith(tail))
        return found if isinstance(found, str) else json.dumps(found)
    found = engines.releases("llamacpp", page)
    assert [(row["version"], row["label"], row["stable"]) for row in found] == [("b7", "v2.0.0", True), ("b9", "b9", False)]
    assert found[0]["assets"] == {asset["name"]: {"size": 5, "sha256": sha(b"7")}}


# -- The model for this computer ---------------------------------------------------------------------------------
def test_the_table_is_whole_and_each_class_of_computer_gets_a_model_that_fits():
    table = models.table()
    assert all(models.sound(row) and row["license"] and row["license_url"].startswith("https://") and row["sources"] for row in table)
    named = lambda machine: {row["role"]: (row["model"]["id"], row["build"]["name"]) for row in models.pick(machine, table)}
    assert named(computer(memory=8))["best"] == ("spark-x2.6-4b", "Q4_K_M")
    assert named(computer(memory=12))["best"] == ("ornith-1.5-9b", "Q6_K")
    assert named(computer(memory=16)) == {"best": ("inkling-2-mini", "UD-Q3_K_XL"), "smarter": ("qwen4-35b-a3b", "UD-IQ4_XS"), "lighter": ("ornith-1.5-9b", "Q6_K")}
    assert named(computer(memory=24))["best"] == ("qwen4-35b-a3b", "UD-IQ4_XS")
    assert named(computer(vendor="", ram=16))["best"][0] == "spark-x2.6-4b"
    assert named(computer("macos", "arm64", vendor="", ram=16, unified=True))["best"][0] == "ornith-1.5-9b"
    for memory in (6, 8, 10, 12, 16, 20, 24, 32, 48):
        best = models.pick(computer(memory=memory), table)[0]
        assert best["fits"] == "fast" and best["need"] < memory * GB - 2 ** 30
    # Nothing fits: nothing is offered, instead of something that will not start.
    assert models.pick(computer(vendor="", ram=4), table) == []
    # A disk without room for the best one gets what goes there.
    assert models.pick(computer(memory=24), table, room=20 * 10 ** 9)[0]["model"]["id"] == "inkling-2-mini"


def test_a_table_of_ones_own_comes_first_and_a_row_that_says_too_little_is_left_out(site):
    row = {"id": "mine", "name": "Mine", "repo": "me/mine-GGUF", "revision": "main", "active": 4, "kv": 1000,
           "builds": [{"name": "Q4", "files": [{"path": "mine.gguf", "size": 10, "sha256": sha(b"m")}]}]}
    bad = [{**row, "id": "../x"}, {**row, "builds": [{"name": "Q4", "files": [{"path": "../../m.gguf", "size": 10, "sha256": sha(b"m")}]}]}, {"id": "empty"}, 5]
    site.files["/table.json"] = json.dumps({"models": [*bad, row]}).encode()
    with Web() as web:
        own = models.own_table(web, site.url + "/table.json")
        assert [entry["id"] for entry in own] == ["mine"]
        assert [entry["id"] for entry in models.together(own, models.table())][0] == "mine"
        site.files["/table.json"] = b"[]"
        with pytest.raises(Trouble) as said:
            models.own_table(web, site.url + "/table.json")
    assert said.value.key == "table"


def head(template="{% if tools %}", tensors=("token_embd.weight",), name="Some Model", part=None, **keys) -> bytes:
    """The head of a GGUF file: a model with a split's part (number, parts, tensors in all) and any other keys."""
    import struct
    text = lambda value: struct.pack("<Q", len(value.encode())) + value.encode()
    pairs = [("general.architecture", 8, text("qwen35")), ("general.name", 8, text(name)), ("qwen35.context_length", 4, struct.pack("<I", 262144)),
             ("tokenizer.ggml.tokens", 9, struct.pack("<IQ", 8, 2) + text("a") + text("bc")), ("tokenizer.ggml.scores", 9, struct.pack("<IQff", 6, 2, 1, 2)),
             ("tokenizer.chat_template", 8, text(template))]
    for key, value in keys.items():
        pairs.append(("qwen35." + key.replace("__", "."), 9, struct.pack("<IQ", 4, len(value)) + struct.pack(f"<{len(value)}I", *value)) if isinstance(value, list)
                     else ("qwen35." + key.replace("__", "."), 4, struct.pack("<I", value)))
    if part:
        pairs += [("split.no", 2, struct.pack("<H", part[0])), ("split.count", 2, struct.pack("<H", part[1])), ("split.tensors.count", 5, struct.pack("<i", part[2]))]
    rows = b"".join(text(tensor) + struct.pack("<IQIQ", 1, 32, 0, index * 1000) for index, tensor in enumerate(tensors))
    return b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(pairs)) + b"".join(text(key) + struct.pack("<I", kind) + value for key, kind, value in pairs) + rows


def gguf(path, size=0, **values):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = head(**values)
    with path.open("wb") as out:
        out.write(data)
        out.truncate(max(size, len(data)))
    return path


PAIRS = "per_layer_token_embd.weight"
BARE, FULL, ONLY = {"ple__layers": [1]}, {"ple__layers": [1], "tensors": ("a", PAIRS, "b")}, {"tensors": (PAIRS,)}


@pytest.fixture
def hub(site, tmp_path, monkeypatch):
    """hub({path: the file's head or bytes}): a repository org/M laid out so, read by the app."""
    monkeypatch.setattr(models, "SMALL", 0)

    def offered(files, computer_=None):
        rows = {path: value if isinstance(value, bytes) else head(**value) for path, value in files.items()}
        site.files["/api/models/org/M?expand%5B%5D=sha&expand%5B%5D=gguf&expand%5B%5D=cardData&expand%5B%5D=gated"] = json.dumps(
            {"sha": "abc", "gated": "manual", "cardData": {"license": "other", "license_name": "lfm1.0"}, "gguf": {"total": 9 * 10 ** 9}}).encode()
        site.files["/api/models/org/M/tree/abc?recursive=true"] = json.dumps(
            [{"path": path, "size": len(data), "lfs": {"oid": sha(data)}} for path, data in rows.items()] + [{"path": "README.md", "size": 1}]).encode()
        site.files |= {"/org/M/resolve/abc/" + path: data for path, data in rows.items()}
        app = OwnModel(tmp_path / "app", computer=computer_ or computer())
        app.options({"mirror": site.url, "models_dir": str(tmp_path / "models"), "token": ""})

        def takes(build="", table="", **more):
            row = app.look("org/M", build, table)
            plan = app.plan({"engine": "llamacpp", "repo": "org/M", "model_build": row["build"], "vision": False, **more})
            return [item["name"] for item in plan["items"] if item["kind"] == "model"], plan, row
        return app, takes
    return offered


def test_builds_side_by_side_in_one_folder_are_never_mixed(hub, site):
    app, takes = hub({"M-Q4_K_M.gguf": {}, "M-Q8_0-00001-of-00002.gguf": {"part": (0, 2, 2)}, "M-Q8_0-00002-of-00002.gguf": {"part": (1, 2, 2), "tensors": ("z",)},
                      "M-UD-Q4_K_XL.gguf": {}, "M-Q2_K-00002-of-00003.gguf": {}, "mmproj-F16.gguf": {}, "mtp-M-Q4_0.gguf": {}, "M-lora.gguf": {}, "M-imatrix.gguf": {}})
    assert takes("Q4_K_M")[0] == ["M-Q4_K_M.gguf"]
    assert takes("Q8_0")[0] == ["M-Q8_0-00001-of-00002.gguf", "M-Q8_0-00002-of-00002.gguf"]
    names, plan, row = takes("UD-Q4_K_XL", vision=True)
    assert names == ["M-UD-Q4_K_XL.gguf", "mmproj-F16.gguf"] and {build["name"] for build in row["builds"]} == {"Q4_K_M", "Q8_0", "UD-Q4_K_XL"}
    assert row["license"] == "lfm1.0" and row["tools"] and row["gated"] and row["tables"] == []
    assert next(item["url"] for item in plan["items"] if item["kind"] == "model") == site.url + "/org/M/resolve/abc/M-UD-Q4_K_XL.gguf"
    # A build whose parts do not add up is an upload not finished.
    _app, takes = hub({"M-Q8_0-00001-of-00002.gguf": {"part": (0, 2, 5)}, "M-Q8_0-00002-of-00002.gguf": {"part": (1, 2, 5), "tensors": ("z",)}})
    with pytest.raises(Trouble) as said:
        takes()
    assert said.value.key == "broken_build"


def test_a_build_without_its_table_of_word_pairs_brings_the_one_table_it_needs(hub, tmp_path):
    tables = {"ngram/M-ngram-BF16.gguf": {**ONLY, "name": "x" * 90}, "ngram/M-ngram-Q8_0.gguf": {**ONLY, "name": "x" * 60}, "ngram/M-ngram-IQ4_NL.gguf": ONLY}
    # The table is the split's second part and lies in a folder of its own: one for every build.
    app, takes = hub({"M-Q4_K_S-00001-of-00002.gguf": {**BARE, "part": (0, 2, 2)}, "M-Q6_K-00001-of-00002.gguf": {**BARE, "part": (0, 2, 2)}, **tables})
    names, plan, row = takes("Q4_K_S")
    assert names == ["M-Q4_K_S-00001-of-00002.gguf", "M-ngram-IQ4_NL.gguf"] and plan["model"]["table"].endswith("M-ngram-IQ4_NL.gguf")
    assert next(build["size"] for build in row["builds"] if build["name"] == "Q4_K_S") == plan["download"] - sum(item["size"] for item in plan["items"] if item["kind"] == "engine")
    assert takes("Q6_K")[0][1] == "M-ngram-Q8_0.gguf"  # a finer build, a finer table
    assert takes("Q4_K_S", "ngram/M-ngram-BF16.gguf")[0][1] == "M-ngram-BF16.gguf"  # or the one the user picks
    # All in one heap, whole builds beside bare ones: each takes only what it lacks.
    _app, takes = hub({"M-S-Q4_0-noPLE.gguf": BARE, "M-S-Q4_0.gguf": FULL, "M-PLE-IQ4_NL.gguf": {**ONLY, **BARE}})
    assert takes("Q4_0-noPLE")[0] == ["M-S-Q4_0-noPLE.gguf", "M-PLE-IQ4_NL.gguf"] and takes("Q4_0")[0] == ["M-S-Q4_0.gguf"]
    # Tables to swap, and builds that say nothing in their names but have one: the file itself is asked.
    _app, takes = hub({"M-Q4_K_M.gguf": FULL, "M-Q6_K.gguf": BARE, "engram/M-engram-Q8_0.gguf": ONLY})
    assert takes("Q4_K_M")[0] == ["M-Q4_K_M.gguf"] and takes("Q6_K")[0] == ["M-Q6_K.gguf", "M-engram-Q8_0.gguf"]


def test_a_name_alone_makes_no_table_and_a_table_that_is_nowhere_is_said(hub):
    _app, takes = hub({"Writer-ngram-v2.Q4_K_M.gguf": {}, "Writer-ngram-v2.Q8_0.gguf": {}})
    assert takes("Q4_K_M")[0] == ["Writer-ngram-v2.Q4_K_M.gguf"]
    _app, takes = hub({"M-Q4_0-noPLE.gguf": BARE})
    with pytest.raises(Trouble) as said:
        takes()
    assert said.value.key == "no_table"
    _app, takes = hub({"M-ngram-Q4_0.gguf": ONLY})
    with pytest.raises(Trouble) as said:
        takes()
    assert said.value.key == "no_models"


def test_the_key_of_hugging_face_is_never_told_to_a_mirror(hub, site):
    app, takes = hub({"M-Q4_0.gguf": {}})
    app.token = lambda: "hf_secret"
    takes()
    assert site.seen and all(row[2] is None for row in site.seen)
    row = models.table()[0]
    assert models.files_of(row, row["builds"][0], token="hf_secret")[0]["headers"] == {"Authorization": "Bearer hf_secret"}


def test_the_cache_is_counted_from_the_layers_the_file_has():
    from sim_gui.services.own_model import gguf as heads
    keys = {"block_count": 5, "nextn_predict_layers": 1, "attention__head_count": 8, "attention__head_count_kv": 2, "attention__key_length": 64, "attention__value_length": 64}
    about = lambda **values: heads.about(heads.parse(head(**values)))
    assert about(**keys)["kv"] == 4 * 2 * 128 * 2
    assert about(**keys, tensors=("blk.0.ssm_a", "blk.1.ssm_a", "blk.2.attn_k"))["kv"] == 2 * 2 * 128 * 2  # two layers keep a state instead
    slides = about(**keys, attention__sliding_window=1024, attention__sliding_window_pattern=[1, 1, 1, 0, 0])
    assert slides["kv"] == 2 * 128 * 2 and slides["fixed"] == 3 * 2 * 128 * 2 * 1536
    assert about(**keys, loop__count=3, loop__start=1, loop__end=3)["kv"] == (2 + 2 * 3) * 2 * 128 * 2


def test_a_model_file_says_what_it_is_and_only_ones_that_call_tools_are_offered(tmp_path):
    from sim_gui.services.own_model import gguf as heads
    good, plain, bare = gguf(tmp_path / "good.gguf"), gguf(tmp_path / "plain.gguf", template="no"), gguf(tmp_path / "bare.gguf", **BARE)
    said = heads.local(good)
    assert (said["architecture"], said["name"], said["context"], said["tools"], said["table"]) == ("qwen35", "Some Model", 262144, True, "")
    (tmp_path / "broken.gguf").write_bytes(good.read_bytes()[:80])
    assert heads.local(tmp_path / "broken.gguf") == {} and heads.local(tmp_path / "none.gguf") == {}
    row = lambda path, size: {"value": str(path), "label": path.stem, "size": size}
    known = models.table()[3]
    file = gguf(tmp_path / known["builds"][0]["files"][0]["path"])
    found = models.at_hand([row(good, 5 * GB), row(plain, 6 * GB), row(bare, 6 * GB), row(good, 90 * GB), row(file, known["builds"][0]["files"][0]["size"])],
                           models.table(), models.budget(computer(memory=12)))
    assert [(entry["name"], entry["known"]) for entry in found] == [(known["name"], known["name"]), ("Some Model", "")]


# -- The profile and the trial ----------------------------------------------------------------------------------------
def test_the_profile_leaves_the_layers_and_the_context_to_the_engine(monkeypatch):
    monkeypatch.setattr(profile, "free_port", lambda wanted, taken=(): wanted + len(taken))
    made = profile.make("llamacpp", r"F:\Мои движки\llama-server.exe", r"F:\m\a.gguf", name="A", memory="card", vision=r"F:\m\v.gguf", sees="cpu",
                        profiles=[{"url": "http://127.0.0.1:8080/v1"}])
    assert made["command"] == r'"F:\Мои движки\llama-server.exe" -m F:\m\a.gguf --mmproj F:\m\v.gguf --host 127.0.0.1 --port 8081 -np 1 --jinja --fit-ctx 32768 --no-mmproj-offload --alias A'
    # A table kept apart is named to both engines that take one, and follows a folder moved to a place with a space.
    for engine in ("llamacpp", "koboldcpp"):
        apart = profile.make(engine, "server", "/m/a.gguf", name="A", memory="card", table="/m/ngram.gguf")
        assert apart["command"].endswith(' --ple "/m/ngram.gguf"')
        assert ' --ple "/мои модели/ngram.gguf"' in profile.repoint([apart], "/m", "/мои модели")[0]["command"]
    cpu = profile.make("llamacpp", "llama-server", "a.gguf", name="A", memory="processor")["command"]
    assert " -c 32768 " in cpu and "--fit" not in cpu and "-ngl" not in cpu
    assert "--fit-target 4096" in profile.make("llamacpp", "llama-server", "a.gguf", name="A", memory="unified")["command"]
    ollama = profile.make("ollama", "ollama", "qwen3.5:4b", name="Q", memory="card", folder=r"F:\Мои модели\ollama")
    assert ollama["env"].splitlines()[0] == r"OLLAMA_MODELS=F:\Мои модели\ollama" and ollama["ready_command"] == 'ollama run qwen3.5:4b ""'
    kept = model_servers.clean([{**made, "id": "srv-one"}, {**ollama, "id": "srv-two"}])
    assert [row["command"] for row in kept] == [made["command"], ollama["command"]] and not kept[0]["manual"]


def page_builder(code: str, given=None):
    """What the page's own builder of commands (servers.js) answers, run by Node.js."""
    if not shutil.which("node"):
        pytest.skip("Node.js runs the page's builder")
    script = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend" / "servers.js"
    code = ("globalThis.window = globalThis; require(process.argv[1]); const given = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            f"console.log(JSON.stringify({code}));")
    done = subprocess.run(["node", "-e", code, str(script)], input=json.dumps(given), capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def test_the_page_writes_the_same_command_from_the_same_fields():
    made = [profile.make(engine, r"F:\Мои движки (1)\server.exe", r"F:\m & n\a.gguf", name="A", memory=memory, vision=vision, sees="cpu")
            for engine in engines.PROGRAMS for memory in ("card", "unified", "processor") for vision in ("", r"F:\m & n\v.gguf")]
    keys = ("command", "env", "ready_command", "stop_command", "url")
    assert page_builder("given.map((row) => ModelServers.build(row.engine, row.fields))", made) == [{key: row[key] for key in keys} for row in made]


# How each engine is kept to this computer. None: it listens here alone unless told otherwise, by its
# own help (lms server start --bind, strata launch --access), so nothing is said and an older version of
# it still starts. An engine added to the builder has to be added here.
KEPT_HERE = {"llamacpp": "--host 127.0.0.1 ", "koboldcpp": "--host 127.0.0.1 ", "vllm": "--host 127.0.0.1 ", "ollama": "OLLAMA_HOST=127.0.0.1:",
             "lmstudio": None, "strata": None}
OPENED = re.compile(r"0\.0\.0\.0|\[::\]|--(?:bind|access|listen|lan|remotetunnel|share)\b")


def test_no_command_the_app_writes_lets_the_network_in():
    built = page_builder("Object.entries(ModelServers.ENGINES).filter(([, kind]) => kind.fields.length).flatMap(([engine]) =>"
                         " ['', ...Object.keys(ModelServers.PRESETS[engine] || {})].map((preset) => [engine, ModelServers.build(engine,"
                         " { model: 'a.gguf', vision: 'v.gguf', context: '32768', ...(ModelServers.PRESETS[engine] || {})[preset], preset })]))")
    assert {engine for engine, _row in built} == set(KEPT_HERE)
    built += [[engine, profile.make(engine, "server", "a.gguf", name="A", memory=memory)] for engine in engines.PROGRAMS for memory in ("card", "unified", "processor")]
    for engine, row in built:
        said = f"{row['command']} \n{row['env']}\n{row['ready_command']}"
        assert (KEPT_HERE[engine] or "") in said and not OPENED.search(said) and row["url"].startswith("http://127.0.0.1:"), said
    # Asked for by the user among the extra flags, it comes after the app's own and wins.
    for engine in ("llamacpp", "koboldcpp"):
        line = page_builder(f"ModelServers.build('{engine}', {{ extra: '--host 0.0.0.0' }})")["command"]
        assert line.index("--host 127.0.0.1") < line.index("--host 0.0.0.0")


def test_profiles_follow_another_version_and_a_moved_folder():
    made = profile.make("llamacpp", "/e/llamacpp-b1/llama-server", "/m/a.gguf", name="A", memory="card")
    hand = {**made, "manual": True, "command": "/e/llamacpp-b1/llama-server -m /m/a.gguf --own"}
    other = {**made, "command": "/e/llamacpp-b12/llama-server", "fields": {**made["fields"], "program": "/e/llamacpp-b12/llama-server"}}
    rows = profile.repoint([made, hand, other], "/e/llamacpp-b1", "/e/llamacpp-b2")
    assert rows[0]["fields"]["program"] == "/e/llamacpp-b2/llama-server" and rows[0]["command"].startswith("/e/llamacpp-b2/llama-server -m ")
    assert rows[1]["command"] == "/e/llamacpp-b2/llama-server -m /m/a.gguf --own" and "/e/llamacpp-b12/" in rows[2]["command"]
    rows = profile.repoint([made, hand], "/m", "/мои модели")
    assert ' -m "/мои модели/a.gguf" ' in rows[0]["command"] and rows[1]["command"] == hand["command"]
    # A line an earlier version of the app wrote keeps all but the path: here, that others may reach it.
    kobold = {"engine": "koboldcpp", "manual": False, "command": "/e/k1/koboldcpp --model /m/a.gguf --port 5001", "fields": {"program": "/e/k1/koboldcpp", "model": "/m/a.gguf"}}
    assert profile.repoint([kobold], "/m", "/мои модели")[0]["command"] == '/e/k1/koboldcpp --model "/мои модели/a.gguf" --port 5001'


def script(folder: Path, lines: str, code=0) -> Path:
    """A program that prints and ends: what an engine looks like from outside."""
    if os.name == "nt":
        path = folder / "engine.cmd"
        path.write_text("@echo off\r\n" + "".join(f"echo {line}\r\n" for line in lines.splitlines()) + f"exit /b {code}\r\n", encoding="ascii")
    else:
        path = folder / "engine"
        path.write_text(f"#!/bin/sh\ncat <<'END'\n{lines}\nEND\nexit {code}\n", encoding="ascii")
        path.chmod(0o755)
    return path


def test_an_engine_is_tried_before_the_model_is_fetched(tmp_path):
    good = script(tmp_path, "Available devices:\n  CUDA0: NVIDIA GeForce RTX 4080 SUPER (16375 MiB, 15000 MiB free)")
    assert trial.try_engine("llamacpp", good, "cuda13")["devices"][0].startswith("CUDA0:")
    none = script(tmp_path, "Available devices:")
    assert trial.try_engine("llamacpp", none, "cuda13")["key"] == "no_card" and trial.try_engine("llamacpp", none, "cpu")["ok"]
    assert trial.try_engine("llamacpp", script(tmp_path, "cannot run", 1), "cpu") == {"ok": False, "key": "build", "next": "build", "line": "cannot run"}
    assert trial.try_engine("llamacpp", tmp_path / "none.exe", "cpu")["next"] == "build"


@pytest.mark.parametrize(("output", "code", "said"), [
    ("load: error loading model: unknown model architecture: 'new5'", 1, ("old_engine", "engine")),
    ("error: invalid argument: --fit-ctx", 1, ("old_engine", "engine")),
    ("ggml_vulkan: Device memory allocation failed\nggml_vulkan: vk::Device::allocateMemory: ErrorOutOfDeviceMemory", 1, ("memory", "smaller")),
    ("tensor 'blk.3' data is not within the file bounds, model is corrupted or incomplete", 1, ("file", "again")),
    ("couldn't bind HTTP server socket, hostname: 127.0.0.1, port: 8080", 1, ("port", "port")),
    ("", 0xC0000135, ("build", "build")), ("", -1073741515, ("build", "build")),
    ("something new\nerror: it broke", 1, ("unknown", "log")),
])
def test_a_server_that_did_not_start_says_why_and_what_next(output, code, said):
    found = trial.diagnose(output, code)
    assert (found["key"], found["next"]) == said and (not output or found["line"])


def test_the_running_server_is_asked_for_a_word_and_a_tool_call():
    class Model(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, value):
            body = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.reply({"data": [{"id": "a.gguf"}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append(body["model"])
            if body.get("tools") and tools[0]:
                self.reply({"choices": [{"message": {"tool_calls": [{"function": {"name": "read_file", "arguments": '{"path": "notes.txt"}'}}]}}]})
            else:
                self.reply({"choices": [{"message": {"content": "", "reasoning_content": "Paris."}}], "timings": {"predicted_per_second": 61.234}})
    server, asked, tools = ThreadingHTTPServer(("127.0.0.1", 0), Model), [], [True]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    try:
        assert trial.try_server(url) == {"answer": True, "tool": True, "speed": 61.2, "model": "a.gguf"} and asked == ["a.gguf"] * 2
        tools[0] = False
        assert trial.try_server(url)["key"] == "no_tool"
    finally:
        server.shutdown()
        server.server_close()
    assert trial.try_server(url, "a", timeout=3)["key"] == "no_answer"


SERVER = """
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
if sys.argv[1] == "fail":
    print("load_tensors: loading\\nggml_backend_cuda_buffer_type_alloc_buffer: failed to allocate CUDA0 buffer")
    sys.exit(1)
class Model(BaseHTTPRequestHandler):
    def reply(self, value):
        body = json.dumps(value).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self): self.reply({"data": [{"id": "m"}]})
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        call = {"function": {"name": "read_file", "arguments": json.dumps({"path": "notes.txt"})}}
        self.reply({"choices": [{"message": {"content": "Paris.", "tool_calls": [call]}}], "timings": {"predicted_per_second": 40}})
HTTPServer(("127.0.0.1", int(sys.argv[1])), Model).serve_forever()
"""


def test_a_server_is_started_asked_and_a_failure_names_who_holds_the_memory(tmp_path, monkeypatch):
    program = tmp_path / "Мой сервер" / "server.py"
    program.parent.mkdir()
    program.write_text(SERVER, encoding="utf-8")
    port = profile.free_port(18600)
    runner = model_servers.Runner(tmp_path / "logs")
    row = {"id": "srv-one", "engine": "llamacpp", "fields": {"model": "m"}, "url": f"http://127.0.0.1:{port}/v1", "command": f'"{sys.executable}" "{program}" {port}'}
    steps = []
    try:
        assert trial.launch(runner, row, Control(), steps.append) == {"answer": True, "tool": True, "speed": 40.0, "model": "m"}
        assert steps == ["start", "answer", "tool"]
    finally:
        runner.close()
    monkeypatch.setattr(hardware, "holders", lambda: [{"pid": 5, "name": "game.exe", "memory": 9 * GB}])
    said = trial.launch(runner, {**row, "command": f'"{sys.executable}" "{program}" fail'}, Control())
    assert (said["key"], said["next"], said["holders"][0]["name"]) == ("memory", "smaller", "game.exe") and "CUDA0" in said["line"]


# -- The whole job --------------------------------------------------------------------------------------------------
TAIL = ".exe" if os.name == "nt" else ""


@pytest.fixture
def world(site, tmp_path, monkeypatch):
    """GitHub and Hugging Face in one small server, a computer with an NVIDIA card, and engines that
    start (or not: world.starts)."""
    def pack(build):
        name = f"llama-b1-bin-win-{build}-x64.zip"
        data = zipped([("llama-server" + TAIL, b"program " + build.encode()), ("ggml.dll", b"library")])
        site.files[f"/ggml-org/llama.cpp/releases/download/b1/{name}"] = data
        return name, {"size": len(data), "sha256": sha(data)}
    runtime = zipped([("cudart64_13.dll", b"cuda")])
    site.files["/ggml-org/llama.cpp/releases/download/b1/cudart-llama-bin-win-cuda-13.5-x64.zip"] = runtime
    assets = dict([pack("cuda-13.5"), pack("vulkan"), pack("cpu"), ("cudart-llama-bin-win-cuda-13.5-x64.zip", {"size": len(runtime), "sha256": sha(runtime)})])
    table = {**engines.table(), "llamacpp": {**engines.table()["llamacpp"], "version": "b1", "assets": assets}}
    sight = b"sight" * 1000
    site.files |= {"/org/M/resolve/r1/M-Q4.gguf": DATA, "/org/M/resolve/r1/mmproj.gguf": sight}
    row = {"id": "m", "name": "M", "repo": "org/M", "revision": "r1", "license": "MIT", "license_url": "https://x", "active": 4, "billions": 4, "kv": 100,
           "fixed": 0, "moe": False, "rank": 9, "context": 4096, "ollama": None, "vision": {"path": "mmproj.gguf", "size": len(sight), "sha256": sha(sight)},
           "sources": [], "builds": [{"name": "Q4", "files": [{"path": "M-Q4.gguf", "size": len(DATA), "sha256": sha(DATA)}]}]}
    monkeypatch.setattr(engines, "GITHUB", site.url)
    monkeypatch.setattr(engines, "table", lambda: table)
    monkeypatch.setattr(models, "table", lambda: [row])
    monkeypatch.setattr(downloads, "SPARE", 0)

    class World:
        starts = True
        tried: list = []
        folder = tmp_path / "данные"

        def app(self):
            made = OwnModel(self.folder, computer=computer())
            made.options({"mirror": site.url, "engines_dir": str(tmp_path / "Мои движки"), "models_dir": str(tmp_path / "Мои модели")})
            return made

        def choice(self, **values):
            return {"engine": "llamacpp", "build": "cuda13", "model": "m", "model_build": "Q4", **values}

    def try_engine(_engine, program, build, **_values):
        World.tried.append(build)
        return {"ok": True, "devices": []} if World.starts or build == "vulkan" else {"ok": False, "key": "no_card", "next": "build", "line": "none"}
    World.tried = []
    monkeypatch.setattr(trial, "try_engine", try_engine)
    World.site = site
    return World()


def until(app, *states, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        view = app.view()
        if view and view["state"] in states:
            app.halt(5)
            return view
        time.sleep(0.02)
    raise AssertionError(app.view())


def test_from_one_press_to_a_profile(world, tmp_path):
    app = world.app()
    plan = app.plan(world.choice())
    assert [item["kind"] for item in plan["items"]] == ["engine", "engine", "model", "model"]
    assert plan["download"] == sum(item["size"] for item in plan["items"]) and plan["hosts"] == ["127.0.0.1"]
    assert plan["disks"][0]["left"] < plan["disks"][0]["free"] and not plan["disks"][0]["short"] and not world.site.seen
    app.start(plan)
    view = until(app, "ready", "failed")
    assert view["state"] == "ready" and view["done"] == view["size"], view
    home = tmp_path / "Мои движки" / "llamacpp-b1-cuda13"
    assert {path.name for path in home.iterdir()} == {"llama-server" + TAIL, "ggml.dll", "cudart64_13.dll", engines.RECORD}
    assert (tmp_path / "Мои модели" / "org" / "M" / "M-Q4.gguf").read_bytes() == DATA and not list((tmp_path / "Мои движки" / ".downloads").iterdir())
    made = app.profile()
    assert made["fields"]["program"] == str(home / ("llama-server" + TAIL)) and made["fields"]["vision"].endswith("mmproj.gguf")
    assert model_servers.clean([{**made, "id": "srv-one"}])
    # Everything is here now: the same choice downloads nothing.
    app.forget()
    again = app.plan(world.choice())
    assert [item["kind"] for item in again["items"]] == ["model", "model"] and again["download"] == 0 and again["engine"]["program"]


def test_a_card_held_by_another_program_is_told_before_the_start(world, tmp_path, monkeypatch):
    app = world.app()
    plan = app.plan(world.choice())
    assert plan["model"]["need"] > 0 and app.plan(world.choice(build="cpu"))["model"]["need"] == 0
    app.start(plan)
    until(app, "ready")
    monkeypatch.setattr(hardware, "nvidia_cards", lambda: [{**computer()["cards"][0], "used": int(15.8 * GB)}])
    held = [{"pid": 1, "name": "dwm.exe", "memory": 2 * GB}, {"pid": 2, "name": "strata.exe", "memory": 13 * GB}]
    monkeypatch.setattr(hardware, "holders", lambda _least=0: held)
    said = app.crowded()
    assert [row["name"] for row in said["holders"]] == ["strata.exe"] and said["free"] < said["need"]
    # Only Windows' own desktop there, or room enough: there is nobody to name.
    del held[1]
    assert app.crowded() is None
    monkeypatch.setattr(hardware, "nvidia_cards", lambda: [{**computer()["cards"][0], "used": GB}])
    assert app.crowded() is None


def test_the_folders_of_a_download_stay_when_another_disk_becomes_the_roomiest(world, tmp_path, monkeypatch):
    app = world.app()
    app.options({"engines_dir": "", "models_dir": ""})
    monkeypatch.setattr(hardware, "places", lambda: [{"folder": str(tmp_path / "one"), "free": 9 * GB}])
    app.start(app.plan(world.choice()))
    until(app, "ready")
    monkeypatch.setattr(hardware, "places", lambda: [{"folder": str(tmp_path / "two"), "free": 90 * GB}])
    assert OwnModel(world.folder, computer=computer()).folders() == {"engines": str(tmp_path / "one" / "engines"), "models": str(tmp_path / "one" / "models")}


def test_paused_closed_and_opened_again_it_goes_on(world):
    app = world.app()
    world.site.slow = 0.02
    app.start(app.plan(world.choice(vision=False)))
    while app.view()["item"] != "M-Q4.gguf" or app.view()["done"] < app.view()["size"] / 3:
        time.sleep(0.01)
    app.pause()
    there = app.view()
    assert there["state"] == "paused" and 0 < there["done"] < there["size"]
    app.resume()
    app.close()  # the app closed in the middle
    world.site.slow = 0
    fresh = world.app()
    seen = fresh.view()
    assert seen["state"] == "paused" and seen["interrupted"] and seen["done"] >= there["done"]
    asked = len(world.site.seen)
    time.sleep(0.1)
    assert len(world.site.seen) == asked  # nothing goes on without a press
    fresh.resume()
    assert until(fresh, "ready", "failed")["state"] == "ready"
    assert [row for row in world.site.seen[asked:]][0][1].startswith("bytes=")


def test_a_cancelled_job_takes_its_files_with_it_and_leaves_the_others(world, tmp_path):
    app = world.app()
    kept = tmp_path / "Мои модели" / "org" / "M" / "mmproj.gguf"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"sight" * 1000)
    world.site.slow = 0.02
    app.start(app.plan(world.choice()))
    while app.view()["item"] != "M-Q4.gguf":
        time.sleep(0.01)
    app.cancel()
    assert app.view() is None and world.app().view() is None
    assert [path.name for path in (tmp_path / "Мои модели").rglob("*") if path.is_file()] == ["mmproj.gguf"]


def test_a_build_that_does_not_start_is_found_before_the_model_and_the_next_is_offered(world, tmp_path):
    type(world).starts = False
    app = world.app()
    app.start(app.plan(world.choice()))
    view = until(app, "ready", "failed")
    assert view["error"] == {"key": "no_card", "detail": "none", "next": "build", "builds": ["vulkan", "cpu"]}
    assert not any(".gguf" in row[0] for row in world.site.seen) and not engines.installed(tmp_path / "Мои движки")
    app.start(app.plan(world.choice(build="vulkan")))
    assert until(app, "ready", "failed")["state"] == "ready" and world.tried == ["cuda13", "vulkan"]
    # The archives of the build that was given up are gone.
    assert [path.name for path in (tmp_path / "Мои движки").iterdir() if path.name != ".downloads"] == ["llamacpp-b1-vulkan"]
    assert not list((tmp_path / "Мои движки" / ".downloads").iterdir())


def test_an_engine_and_a_model_that_are_here_need_no_site(world, tmp_path):
    program, file = tmp_path / ("llama-server" + TAIL), gguf(tmp_path / "свой файл.gguf", name="Own")
    program.write_bytes(b"program")
    app = world.app()
    plan = app.plan({"engine": "llamacpp", "program": str(program), "file": str(file)})
    assert plan["items"] == [] and plan["download"] == 0
    app.start(plan)
    assert until(app, "ready", "failed")["state"] == "ready" and not world.site.seen and not world.tried
    assert app.profile()["name"] == "Own" and str(file) in app.profile()["command"]


def test_a_short_disk_is_said_before_anything_is_asked(world, monkeypatch):
    app = world.app()
    monkeypatch.setattr(hardware, "free_space", lambda _folder: 1000)
    plan = app.plan(world.choice())
    assert plan["disks"][0]["short"]
    with pytest.raises(Trouble) as said:
        app.start(plan)
    assert said.value.key == "space" and not world.site.seen and app.view() is None


def test_an_engine_from_an_address_of_ones_own(world):
    data = zipped([("bin/llama-server" + TAIL, b"own build")])
    world.site.files["/my/llama-own.zip"] = data
    app = world.app()
    app.start(app.plan(world.choice(archive={"url": world.site.url + "/my/llama-own.zip", "sha256": "sha256:" + sha(data)})))
    view = until(app, "ready", "failed")
    assert view["state"] == "ready" and Path(view["engine"]["program"]).read_bytes() == b"own build"
    with pytest.raises(Trouble):
        app.plan(world.choice(archive={"url": "http://example.com/x.zip"}))


def follow(rows, moved):
    """The profiles after a move, as the app points them (own_model_hub.point)."""
    for old, new in moved["pairs"]:
        rows = profile.repoint(rows, old, new)
    return rows


def lies(folder: Path) -> dict:
    """Every file under a folder with what is in it."""
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


@pytest.fixture
def shared(world, tmp_path, monkeypatch):
    """A folder with the user's own things in it, chosen for the app's downloads too; the model and the
    engine are downloaded there. shared.theirs: what must stay as it is, whatever the app does."""
    from sim_gui.services import model_catalog
    monkeypatch.setattr(model_catalog, "SMALL", 0)
    mine = tmp_path / "AI, моё"
    gguf(mine / "lmstudio" / "qwen" / "qwen.gguf", size=5000)
    gguf(mine / "org" / "Other" / "other.gguf", size=5000)
    (mine / "photos").mkdir()
    (mine / "photos" / "cat.jpg").write_bytes(b"cat")
    (mine / "notes.txt").write_text("mine", encoding="utf-8")
    world.theirs, world.mine = lies(mine), mine
    app = world.app()
    app.options({"models_dir": str(mine), "engines_dir": str(mine)})
    app.start(app.plan(world.choice()))
    assert until(app, "ready", "failed")["state"] == "ready"
    world.own = app
    return world


@pytest.fixture(params=["the same disk", "another disk"])
def disks(request, monkeypatch):
    """Moving within a disk renames; to another one it copies, and deletes only once all is there."""
    from sim_gui.services.own_model import belongings
    if request.param == "another disk":
        monkeypatch.setattr(belongings, "same_disk", lambda _one, _two: False)
    return request.param


def test_a_move_takes_what_the_app_brought_and_nothing_of_the_users(shared, tmp_path, disks):
    app, mine, new = shared.own, shared.mine, tmp_path / "Новое" / "место"
    (new / "work").mkdir(parents=True)  # a folder with something in it is as good as an empty one
    (new / "work" / "plan.txt").write_text("plan", encoding="utf-8")
    row, foreign = app.profile(), {"engine": "llamacpp", "manual": True, "fields": {"model": str(mine / "lmstudio" / "qwen" / "qwen.gguf")},
                                   "command": f'server -m "{mine / "lmstudio" / "qwen" / "qwen.gguf"}"'}
    # A server that runs the user's own model does not stand in the way.
    after, still = follow([row, foreign], app.move("models", new, [foreign["command"]]))
    assert lies(new) == {"work/plan.txt": b"plan", "org/M/M-Q4.gguf": DATA, "org/M/mmproj.gguf": b"sight" * 1000}
    assert after["fields"]["model"] == str(new / "org" / "M" / "M-Q4.gguf") and str(new / "org" / "M" / "mmproj.gguf") in after["command"]
    assert (still["command"], still["fields"]) == (foreign["command"], foreign["fields"])
    after = follow([after], app.move("engines", tmp_path / "Движки"))[0]
    assert Path(after["fields"]["program"]).is_file() and str(tmp_path / "Движки") in after["command"]
    assert lies(mine) == shared.theirs and not (mine / "org" / "M").exists() and (mine / "org" / "Other").is_dir()
    # Made again from the job, the profile names the files where they are now; and the page lists them there.
    assert app.profile()["fields"]["model"] == after["fields"]["model"] and app.profile()["fields"]["program"] == after["fields"]["program"]
    shelf = OwnModel(shared.folder, computer=computer()).shelf()
    assert [entry["value"] for entry in shelf["models"]] == [after["fields"]["model"]] and [entry["program"] for entry in shelf["engines"]] == [after["fields"]["program"]]


def test_only_what_the_app_brought_is_listed_and_deleted(shared):
    app, mine = shared.own, shared.mine
    assert [entry["label"] for entry in app.shelf()["models"]] == ["M-Q4"]
    for path in (mine / "lmstudio" / "qwen" / "qwen.gguf", mine / "org" / "Other" / "other.gguf"):
        with pytest.raises(Trouble) as said:
            app.remove_model(path)
        assert said.value.key == "not_ours"
    # The user's models are still found, to be started from where they lie.
    assert {Path(row["value"]).name for row in app.overview()["files"]} >= {"qwen.gguf", "other.gguf"}
    # A model of the user's beside the app's one sees by the same vision part: that part stays.
    gguf(mine / "org" / "M" / "M-Q8-mine.gguf")
    app.remove_model(mine / "org" / "M" / "M-Q4.gguf")
    assert {path.name for path in (mine / "org" / "M").iterdir()} == {"M-Q8-mine.gguf", "mmproj.gguf"}
    app.remove_engine(app.shelf()["engines"][0]["folder"])
    assert {name: data for name, data in lies(mine).items() if not name.startswith("org/M/")} == shared.theirs
    assert app.shelf()["models"] == [] and app.shelf()["engines"] == []


def test_a_file_put_into_the_engines_own_folder_outlives_the_engine(shared, tmp_path, disks):
    app = shared.own
    home = Path(app.shelf()["engines"][0]["folder"])
    (home / "my model.gguf").write_bytes(b"mine")
    (home / "logs").mkdir()
    app.move("engines", tmp_path / "Движки")
    assert lies(home) == {"my model.gguf": b"mine"}
    there = Path(app.shelf()["engines"][0]["folder"])
    (there / "my model.gguf").write_bytes(b"mine too")
    app.remove_engine(there)
    assert lies(there) == {"my model.gguf": b"mine too"}
    # What is left is no engine, and its place is the user's now: nothing is unpacked over it.
    with pytest.raises(Trouble) as said:
        app.plan(shared.choice(engines_dir=str(tmp_path / "Движки")))
    assert said.value.key == "taken"


def test_a_file_of_the_same_name_is_never_written_over(world, tmp_path):
    app = world.app()
    theirs = tmp_path / "Мои модели" / "org" / "M" / "M-Q4.gguf"
    theirs.parent.mkdir(parents=True)
    theirs.write_bytes(b"another model")
    with pytest.raises(Trouble) as said:
        app.plan(world.choice())
    assert said.value.key == "taken" and "M-Q4.gguf" in said.value.detail
    theirs.unlink()
    plan = app.plan(world.choice())
    theirs.write_bytes(b"x" * len(DATA))  # it came between the plan and the download, and is as long
    app.start(plan)
    assert until(app, "ready", "failed")["error"]["key"] == "taken" and theirs.read_bytes() == b"x" * len(DATA)
    app.cancel()
    assert theirs.is_file()
    # To a place where one of the names is taken nothing goes, not even the other files.
    theirs.unlink()
    app.start(app.plan(world.choice()))
    until(app, "ready")
    (tmp_path / "there" / "org" / "M").mkdir(parents=True)
    (tmp_path / "there" / "org" / "M" / "mmproj.gguf").write_bytes(b"theirs")
    before = lies(tmp_path / "Мои модели")
    with pytest.raises(Trouble) as said:
        app.move("models", tmp_path / "there")
    assert said.value.key == "taken" and lies(tmp_path / "Мои модели") == before and lies(tmp_path / "there") == {"org/M/mmproj.gguf": b"theirs"}


def test_the_users_own_copy_of_the_model_is_used_and_stays_theirs(world, tmp_path):
    app = world.app()
    theirs = tmp_path / "Мои модели" / "org" / "M" / "M-Q4.gguf"
    theirs.parent.mkdir(parents=True)
    theirs.write_bytes(DATA)
    app.start(app.plan(world.choice()))
    until(app, "ready")
    assert not any("M-Q4" in row[0] for row in world.site.seen)
    app.move("models", tmp_path / "there")
    assert theirs.read_bytes() == DATA and lies(tmp_path / "there") == {"org/M/mmproj.gguf": b"sight" * 1000}
    fields = app.profile()["fields"]
    assert fields["model"] == str(theirs) and fields["vision"] == str(tmp_path / "there" / "org" / "M" / "mmproj.gguf")


def test_a_move_that_fails_or_is_cut_off_leaves_everything_where_it_was(shared, tmp_path, monkeypatch):
    from sim_gui.services.own_model import belongings
    app, new = shared.own, tmp_path / "there"
    before, copy = lies(shared.mine), shutil.copy2
    monkeypatch.setattr(belongings, "same_disk", lambda _one, _two: False)

    def breaks(source, target, **values):
        if "mmproj" in str(source):
            raise OSError("the disk was taken out")
        return copy(source, target, **values)
    monkeypatch.setattr(belongings.shutil, "copy2", breaks)
    with pytest.raises(Trouble) as said:
        app.move("models", new)
    assert said.value.key == "write" and lies(shared.mine) == before and not new.exists() and app.folders()["models"] == str(shared.mine)

    def dies(source, target, **values):
        if "mmproj" in str(source):
            raise KeyboardInterrupt  # the app is gone: nothing after this line runs
        return copy(source, target, **values)
    monkeypatch.setattr(belongings.shutil, "copy2", dies)
    with pytest.raises(KeyboardInterrupt):
        app.move("models", new)
    assert (new / "org" / "M" / "M-Q4.gguf").is_file()
    monkeypatch.setattr(belongings.shutil, "copy2", copy)
    fresh = OwnModel(shared.folder, computer=computer())
    assert lies(shared.mine) == before and lies(new) == {} and [entry["label"] for entry in fresh.shelf()["models"]] == ["M-Q4"]
    fresh.move("models", new)
    assert lies(new)["org/M/M-Q4.gguf"] == DATA


def test_files_renamed_before_one_that_cannot_be_return(tmp_path, monkeypatch):
    from sim_gui.services.own_model import belongings
    old, new = tmp_path / "old", tmp_path / "new"
    for name in ("a", "b", "c"):
        (old / name).mkdir(parents=True)
        (old / name / "file").write_text(name, encoding="utf-8")
    pairs, settle = [(old / name / "file", new / name / "file") for name in ("a", "b", "c")], belongings.settle

    def held(source, target):
        if source == old / "b" / "file":
            raise Trouble("write", "held by a program")
        settle(source, target)
    monkeypatch.setattr(belongings, "settle", held)
    before = lies(old)
    with pytest.raises(Trouble):
        belongings.carry(pairs, tmp_path)
    assert lies(old) == before and not new.exists()


def test_a_paused_download_moves_with_the_folder_and_goes_on_there(world, tmp_path, disks):
    app = world.app()
    world.site.slow = 0.02
    app.start(app.plan(world.choice()))
    while app.view()["item"] != "M-Q4.gguf" or app.view()["done"] < app.view()["size"] / 3:
        time.sleep(0.01)
    app.pause()
    there = app.view()["done"]
    app.move("models", tmp_path / "there")
    world.site.slow = 0
    assert app.view()["state"] == "paused" and app.view()["done"] == there and not lies(tmp_path / "Мои модели")
    asked = len(world.site.seen)
    app.resume()
    assert until(app, "ready", "failed")["state"] == "ready"
    assert world.site.seen[asked][1].startswith("bytes=") and lies(tmp_path / "there")["org/M/M-Q4.gguf"] == DATA
    assert Path(app.profile()["fields"]["model"]) == tmp_path / "there" / "org" / "M" / "M-Q4.gguf"


def stored(folder: Path, name: str, tree="manifests-v2", weights=b"weights"):
    """A model as Ollama lays it out: a manifest by the model's name (in either of its trees) and blobs by their sums."""
    host, space, model, tag = {"m:4b": ("ollama.com", "library", "m", "4b"), "n:latest": ("registry.ollama.ai", "library", "n", "latest"),
                               "hf.co/org/M-GGUF:Q4_K_M": ("hf.co", "org", "M-GGUF", "Q4_K_M")}[name]
    blob = folder / "blobs" / f"sha256-{sha(weights)}"
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(weights)
    manifest = folder / tree / host / space / model / tag
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"layers": [{"digest": "sha256:" + sha(weights), "size": len(weights)}]}), encoding="utf-8")


@pytest.fixture
def pulled(world, tmp_path, monkeypatch):
    """pulled(name): a model the app has had Ollama fetch, into a folder beside the user's own Ollama one."""
    root, app = tmp_path / "Мои модели", world.app()
    (root / "ollama" / "blobs").mkdir(parents=True)
    (root / "ollama" / "blobs" / "sha256-1").write_bytes(b"theirs")
    row = models.table()[0]
    names = []
    monkeypatch.setattr(models, "table", lambda: [{**row, "ollama": {"name": names[-1], "size": 10, "vision": 0}}])

    def pull(_program, name, folder, _proxy, _port, _control, progress):
        progress(3 * len(name), 3 * len(name))
        stored(Path(folder), "n:latest" if name == "n" else name, "manifests" if name == "n" else "manifests-v2", name.encode() * 3)
    monkeypatch.setattr(trial, "pull", pull)

    def get(name):
        names.append(name)
        app.start(app.plan({"engine": "ollama", "program": str(gguf(tmp_path / "ollama.exe")), "model": "m"}))
        assert until(app, "ready", "failed")["state"] == "ready", app.view()
        return app
    return get


def test_what_ollama_fetched_for_the_app_moves_and_the_users_ollama_stays(pulled, tmp_path, disks):
    app, root = pulled("m:4b"), tmp_path / "Мои модели"
    ours = lies(root / "workroom-ollama")
    row = follow([app.profile()], app.move("models", tmp_path / "there"))[0]
    assert lies(root) == {"ollama/blobs/sha256-1": b"theirs"} and lies(tmp_path / "there" / "workroom-ollama") == ours
    assert row["env"].splitlines()[0] == f"OLLAMA_MODELS={tmp_path / 'there' / 'workroom-ollama'}" == app.profile()["env"].splitlines()[0]
    assert [entry["ollama"] for entry in app.shelf()["models"]] == ["m:4b"]


def test_ollamas_models_are_listed_and_the_last_one_takes_the_folder_with_it(pulled, tmp_path):
    app, root = pulled("m:4b"), tmp_path / "Мои модели"
    folder = str(root / "workroom-ollama")
    shelf = app.shelf()["models"]
    assert [(row["ollama"], row["label"], row["size"], row["value"], row["used"]) for row in shelf] == [("m:4b", "m:4b", 12, folder, False)]
    env = app.profile()["env"]
    assert app.shelf([env])["models"][0]["used"]
    with pytest.raises(Trouble) as said:
        app.remove_ollama(folder, "m:4b", [env])
    assert said.value.key == "in_use"
    for wrong in ((folder, "other"), (str(root / "ollama"), "m:4b")):
        with pytest.raises(Trouble) as said:
            app.remove_ollama(*wrong)
        assert said.value.key == "not_ours"
    (Path(folder) / "blobs" / "sha256-9-partial").write_bytes(b"left by a break")
    app.remove_ollama(folder, "m:4b")
    assert lies(root) == {"ollama/blobs/sha256-1": b"theirs"} and not Path(folder).exists() and app.shelf()["models"] == []
    # The models of the user's own Ollama are none of the page's business.
    stored(root / "ollama", "m:4b")
    assert app.shelf()["models"] == []


def test_ollamas_names_mean_the_same_however_they_are_written(tmp_path):
    from sim_gui.services.own_model import store
    assert store.identity("m") == store.identity("M:latest") == store.identity("library/m") == store.identity("registry.ollama.ai/library/m:latest")
    assert store.identity("someone/m:4b") == ("", "someone", "m", "4b") == store.identity("ollama.com/someone/m:4b")
    assert store.identity("hf.co/org/M-GGUF:Q4_K_M") == ("hf.co", "org", "m-gguf", "q4_k_m")
    for name, tree in (("m:4b", "manifests-v2"), ("n:latest", "manifests"), ("hf.co/org/M-GGUF:Q4_K_M", "manifests")):
        stored(tmp_path, name, tree)
        assert store.identity(name) in store.present(tmp_path)


def test_one_of_several_is_deleted_by_ollama_itself(pulled, tmp_path, monkeypatch):
    pulled("m:4b")
    app, folder = pulled("n"), tmp_path / "Мои модели" / "workroom-ollama"
    stored(folder, "hf.co/org/M-GGUF:Q4_K_M")  # the user had this server fetch one more: not the app's to list
    assert {row["ollama"] for row in app.shelf()["models"]} == {"m:4b", "n"}
    asked = []
    monkeypatch.setattr(trial, "forget", lambda program, name, where, port: asked.append((Path(program).name, name, where)) or
                        (folder / "manifests" / "registry.ollama.ai" / "library" / "n" / "latest").unlink())
    app.remove_ollama(str(folder), "n")
    assert asked == [("ollama.exe", "n", str(folder))] and [row["ollama"] for row in app.shelf()["models"]] == ["m:4b"]
    # Taken away in Ollama itself, a model is off the list; and Ollama gone, the page says so and touches nothing.
    (tmp_path / "ollama.exe").unlink()
    monkeypatch.setattr(OwnModel, "ollama_program", lambda _self, _row: "")
    before = lies(folder)
    with pytest.raises(Trouble) as said:
        app.remove_ollama(str(folder), "m:4b")
    assert said.value.key == "gone" and lies(folder) == before
    (folder / "manifests-v2" / "ollama.com" / "library" / "m" / "4b").unlink()
    assert app.shelf()["models"] == []


def test_a_cancelled_pull_leaves_nothing_of_itself(world, tmp_path, monkeypatch):
    app, root = world.app(), tmp_path / "Мои модели"
    row = {**models.table()[0], "ollama": {"name": "m:4b", "size": 10, "vision": 0}}
    monkeypatch.setattr(models, "table", lambda: [row])

    def pull(_program, _name, folder, _proxy, _port, control, progress):
        (Path(folder) / "blobs").mkdir(exist_ok=True)
        (Path(folder) / "blobs" / "sha256-5-partial").write_bytes(b"half")
        progress(4, 10)
        control.wait(30)
    monkeypatch.setattr(trial, "pull", pull)
    app.start(app.plan({"engine": "ollama", "program": str(gguf(tmp_path / "ollama.exe")), "model": "m"}))
    while app.view()["done"] < 4:
        time.sleep(0.01)
    app.pause()
    assert (root / "workroom-ollama" / "blobs" / "sha256-5-partial").is_file()  # to go on from
    app.cancel()
    assert not (root / "workroom-ollama").exists()


def test_an_ollama_that_never_answers_is_given_up(monkeypatch):
    from sim_gui.services import model_servers
    stopped = []

    class Silent:
        returncode = None

        def poll(self):
            return None
    monkeypatch.setattr(trial.subprocess, "Popen", lambda *_args, **_kwargs: Silent())
    monkeypatch.setattr(model_servers, "answers", lambda *_args: False)
    monkeypatch.setattr(model_servers, "stop_tree", stopped.append)
    monkeypatch.setattr(trial, "OLLAMA_WAIT", 0.2)
    with pytest.raises(Trouble) as said, trial.ollama("ollama", "/models", 11500, Control()):
        raise AssertionError("it was never there")
    assert said.value.key == "build" and len(stopped) == 1


def test_ollama_is_asked_to_delete_by_a_server_of_the_apps_own(monkeypatch):
    from contextlib import contextmanager
    asked, answers = [], [200, 404, 500]

    class Ollama(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_DELETE(self):
            asked.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(answers.pop(0))
            self.send_header("Content-Length", "0")
            self.end_headers()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    @contextmanager
    def serve(program, folder, port, control, proxy=""):
        asked.append((program, folder, port))
        yield f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(trial, "ollama", serve)
    try:
        trial.forget("ollama", "m:4b", "/models", 11500)
        trial.forget("ollama", "m:4b", "/models", 11500)  # gone already: as good as deleted
        with pytest.raises(Trouble):
            trial.forget("ollama", "m:4b", "/models", 11500)
    finally:
        server.shutdown()
        server.server_close()
    assert asked[:2] == [("ollama", "/models", 11500), ("/api/delete", {"model": "m:4b"})]


def test_what_a_given_up_job_brought_belongs_to_the_next_one(world, tmp_path):
    app = world.app()
    sight = world.site.files.pop("/org/M/resolve/r1/mmproj.gguf")  # the model comes, its vision part does not
    app.start(app.plan(world.choice()))
    assert until(app, "ready", "failed")["error"]["key"] == "gone"
    world.site.files["/org/M/resolve/r1/mmproj.gguf"] = sight
    app.start(app.plan(world.choice(build="vulkan")))
    assert until(app, "ready", "failed")["state"] == "ready"
    assert app.owns(tmp_path / "Мои модели" / "org" / "M" / "M-Q4.gguf") and len([row for row in world.site.seen if "M-Q4" in row[0]]) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows keeps a file that is open")
def test_a_model_held_by_a_running_program_is_not_deleted_by_halves(shared):
    app, folder = shared.own, shared.mine / "org" / "M"
    with (folder / "M-Q4.gguf").open("rb"):
        with pytest.raises(Trouble) as said:
            app.remove_model(folder / "M-Q4.gguf")
    assert said.value.key == "in_use" and {path.name for path in folder.iterdir()} == {"M-Q4.gguf", "mmproj.gguf"}
    assert app.remove_model(folder / "M-Q4.gguf") > 0


def test_a_new_folder_is_for_new_downloads_and_the_old_ones_are_still_looked_after(shared, tmp_path):
    app = shared.own
    app.options({"models_dir": str(tmp_path / "new"), "engines_dir": str(tmp_path / "new")})
    shelf = app.shelf()
    assert [entry["label"] for entry in shelf["models"]] == ["M-Q4"] and len(shelf["engines"]) == 1
    # The engine that is here serves the new choice too: it is not downloaded a second time.
    assert not [item for item in app.plan(shared.choice())["items"] if item["kind"] == "engine"]
    app.move("models", tmp_path / "new")
    app.move("engines", tmp_path / "new")
    assert lies(shared.mine) == shared.theirs and "org/M/M-Q4.gguf" in lies(tmp_path / "new")


def test_what_was_downloaded_is_listed_moved_and_deleted_and_nothing_else_is(world, tmp_path, monkeypatch):
    from sim_gui.services import model_catalog
    monkeypatch.setattr(model_catalog, "SMALL", 0)
    app = world.app()
    app.start(app.plan(world.choice()))
    until(app, "ready")
    row = app.profile()
    shelf = app.shelf([row["command"]])
    assert [(entry["engine"], entry["version"], entry["build"], entry["used"]) for entry in shelf["engines"]] == [("llamacpp", "b1", "cuda13", True)]
    assert [(entry["label"], entry["used"]) for entry in shelf["models"]] == [("M-Q4", True)]
    engine, model = shelf["engines"][0]["folder"], shelf["models"][0]["value"]
    for ask in (lambda: app.remove_engine(engine, [row["command"]]), lambda: app.remove_model(model, [row["command"]]),
                lambda: app.move("models", tmp_path / "new", [row["command"]])):
        with pytest.raises(Trouble) as said:
            ask()
        assert said.value.key == "in_use"
    after = follow([row], app.move("models", tmp_path / "Новое место"))[0]
    assert Path(after["fields"]["model"]).read_bytes() == DATA and after["fields"]["model"] in after["command"] and not Path(model).exists()
    other = gguf(tmp_path / "elsewhere" / "other.gguf")
    for path in (other, tmp_path / "Новое место" / ".." / "elsewhere" / "other.gguf"):
        with pytest.raises(Trouble):
            app.remove_model(path)
    with pytest.raises(Trouble):
        app.remove_engine(tmp_path / "elsewhere")
    assert app.remove_model(after["fields"]["model"]) == len(DATA) + 5000 and other.is_file()
    assert list((tmp_path / "Новое место").iterdir()) == []
    app.remove_engine(engine)
    assert app.shelf()["engines"] == [] and app.shelf()["models"] == []


def test_the_apps_own_folders_go_when_they_are_empty_and_the_users_stay(tmp_path):
    for name in ("Workroom Agent", "Мои модели"):
        for kind in ("engines", "models"):
            (tmp_path / name / kind / ".downloads").mkdir(parents=True)
    (tmp_path / "Workroom Agent" / "models" / "note.txt").write_text("mine", encoding="utf-8")
    for name in ("Workroom Agent", "Мои модели"):
        for kind in ("engines", "models"):
            OwnModel.tidy(tmp_path / name / kind)
    left = {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*")}
    assert left == {"Workroom Agent", "Workroom Agent/models", "Workroom Agent/models/note.txt", "Мои модели", "Мои модели/engines", "Мои модели/models"}


def test_the_key_of_hugging_face_is_kept_protected_and_never_shown(world, monkeypatch):
    from sim_gui.services.own_model import setup
    monkeypatch.setattr(setup, "protect", lambda value, name: "protected:" + value[::-1])
    monkeypatch.setattr(setup, "unprotect", lambda value, name: value[len("protected:"):][::-1])
    monkeypatch.setattr(setup, "forget_key", lambda value, name: None)
    app = world.app()
    assert app.options({"token": "hf_secret"})["token"] is True and app.token() == "hf_secret"
    assert "hf_secret" not in app.path.read_text(encoding="utf-8") and "hf_secret" not in json.dumps(app.options({}))
    app.options({"token": ""})
    assert app.token() == "" and app.options({})["token"] is False
    with pytest.raises(Trouble):
        app.options({"models_dir": "relative/folder"})
    with pytest.raises(Trouble):
        app.options({"mirror": "ftp://x"})


def test_pause_is_heard_while_a_file_is_read_over(tmp_path):
    (tmp_path / "m.gguf").write_bytes(DATA)
    control = Control()
    control.stop.set()
    with pytest.raises(Stopped):
        fetch({"url": "https://example.com/m", "size": len(DATA), "sha256": sha(DATA)}, tmp_path / "m.gguf", control)
    assert (tmp_path / "m.gguf").is_file()


@pytest.mark.skipif(sys.platform != "win32", reason="the registry of Windows")
def test_windows_own_word_on_a_card_gives_the_same_build_when_nvidias_tool_is_silent(monkeypatch):
    told, own = hardware.nvidia_cards(), [card for card in hardware.windows_cards() if card["vendor"] == "nvidia"]
    if not told or not own:
        pytest.skip("no NVIDIA card here")
    where = {"os": "windows", "arch": "x64"}
    assert own[0]["driver"] == told[0]["driver"] and engines.cuda_of({**where, "cards": own}) == engines.cuda_of({**where, "cards": told})


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own counter")
def test_windows_names_who_holds_the_graphics_memory():
    assert all(isinstance(pid, int) and used >= 0 for pid, used in hardware.windows_holders().items())


def test_the_agent_reads_the_offer_and_passes_the_size_and_folder_the_card_shows():
    from langchain_core.tools import StructuredTool

    from sim_gui.engine.desktop_tools import DesktopTools
    asked = []

    class Worker:
        def request(self, kind, payload, timeout=0):
            asked.append((kind, payload))
            if kind == "own_model_download":
                return {"job": {"name": "M Q4", "size_gb": 13.9}} if payload["size_gb"] == 13.9 else {"error": "size_gb and folder do not match"}
            return {"computer": {"card": "RTX", "card_gb": 16.0, "memory_gb": 63.1}, "files": [], "engines": [], "job": None,
                    "models": [{"model": "m", "build": "Q4", "name": "M", "role": "best", "license": "MIT", "fits": "fast", "size_gb": 13.9, "folder": "F:/models", "short": False}]}
    tools = {tool.name: tool for tool in DesktopTools.model_tools(type("Desk", (), {"worker": Worker(), "options": {}})(), StructuredTool)}
    assert "model=m, build=Q4, size_gb=13.9, folder=F:/models" in tools["own_models"].invoke({})
    assert tools["own_model_download"].invoke({"model": "m", "build": "Q4", "size_gb": 13.9, "folder": "F:/models"}).startswith("Started: M Q4")
    assert tools["own_model_download"].invoke({"model": "m", "build": "Q4", "size_gb": 1, "folder": "F:/models"}).startswith("Error: size_gb")


def test_a_download_asked_by_the_agent_waits_for_the_users_approval(tmp_path, api):  # noqa: F811
    wanted = {"model": "m", "build": "Q4", "size_gb": 13.9, "folder": "F:/models"}
    api.main_script = lambda messages: None if any(row.get("role") == "tool" for row in messages) else ("own_model_download", wanted)
    client = Client(tmp_path, api, mode="agent", permission="default", extra_options={"chat_model_tools": True})
    try:
        client.send(type="send", text="Get me a local model", planning=False)
        card = client.until("question", timeout=90)["payload"]
        assert "13.9" in json.dumps(card) and "F:/models" in json.dumps(card)
        assert not [event for event in client.seen if event["type"] == "own_model_download"]  # nothing has been asked of the app yet
    finally:
        client.close()
