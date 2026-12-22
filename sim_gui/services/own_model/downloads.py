"""Large files that arrive whole or not at all.

A file is written beside its place under a name that holds the start of its SHA-256, so what is
there after a break, a pause or a restart of the app is known to be a part of this very file, and
the download goes on from it. It gets its own name only once the whole digest is right.

Only https, through the proxy the user chose; plain http is taken from this computer alone."""
from __future__ import annotations

import errno
import hashlib
import os
import re
import shutil
import stat
import tarfile
import threading
import time
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin, urlsplit

from ..proxy_relay import loopback
from ..research import near
from .hardware import free_space

AGENT = "WorkroomAgent"
CHUNK = 1 << 20
SPARE = 2 ** 30              # stays free on the disk whatever is downloaded
LOOK = 64 * 2 ** 20          # bytes between two looks at the free space
WAITS = (1, 2, 4, 8, 16, 30)  # seconds before the next try; as many tries in a row without a byte
UNPACKED_LIMIT = 16 * 2 ** 30


class Trouble(Exception):
    """What went wrong, as a key the page has words for, and the detail those words may name."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, str(detail)[:400]


class Stopped(Exception):
    """The user pressed Pause or Cancel."""


class Control:
    """The user's hand on a running job, looked at between two pieces of work."""

    def __init__(self):
        self.stop = threading.Event()

    def check(self):
        if self.stop.is_set():
            raise Stopped()

    def wait(self, seconds):
        if self.stop.wait(seconds):
            raise Stopped()


class Web:
    """Requests of the app itself, redirects followed by hand: every hop is https, and the key given
    for one host is not told to another."""

    def __init__(self, proxy: str = ""):
        import httpx
        limits = httpx.Timeout(25, connect=15)
        self.direct = httpx.Client(timeout=limits, trust_env=False)
        # Without a proxy of the app's own the system's settings count, as in its other requests.
        self.through = httpx.Client(timeout=limits, proxy=proxy, trust_env=False) if proxy else httpx.Client(timeout=limits)

    def close(self):
        self.direct.close()
        self.through.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def open(self, url, headers=None):
        """The answer, its body not read yet. The caller closes it."""
        import httpx
        headers = {"User-Agent": AGENT, "Accept-Encoding": "identity", **(headers or {})}
        for _hop in range(8):
            parts = urlsplit(url)
            host = parts.hostname or ""
            if parts.scheme != "https" and not (parts.scheme == "http" and loopback(host)):
                raise Trouble("address", url)
            client = self.direct if near(host) else self.through
            try:
                answer = client.send(client.build_request("GET", url, headers=headers), stream=True)
            except httpx.InvalidURL as error:
                raise Trouble("address", url) from error
            if answer.status_code not in (301, 302, 303, 307, 308) or not answer.headers.get("location"):
                return answer
            answer.close()
            url = urljoin(url, answer.headers["location"])
            if (urlsplit(url).hostname or "") != host:
                headers.pop("Authorization", None)
        raise Trouble("address", "too many redirects")

    def text(self, url, headers=None, limit=20 * 2 ** 20) -> str:
        import httpx
        try:
            answer = self.open(url, {"Accept": "application/json, text/plain, */*", **(headers or {})})
            try:
                refuse(answer)
                body = b""
                for chunk in answer.iter_bytes():
                    body += chunk
                    if len(body) > limit:
                        raise Trouble("http", "the answer is too large")
            finally:
                answer.close()
        except httpx.HTTPError as error:
            raise Trouble("offline", f"{urlsplit(url).hostname}: {type(error).__name__}") from error
        return body.decode("utf-8", "replace")


    def start(self, url, count: int, headers=None) -> bytes:
        """The first bytes of a file."""
        import httpx
        try:
            answer = self.open(url, {**(headers or {}), "Range": f"bytes=0-{count - 1}"})
            try:
                refuse(answer)
                body = bytearray()
                for chunk in answer.iter_raw(65536):  # a site that knows no Range is left in the middle
                    body += chunk
                    if len(body) >= count:
                        break
            finally:
                answer.close()
        except httpx.HTTPError as error:
            raise Trouble("offline", f"{urlsplit(url).hostname}: {type(error).__name__}") from error
        return bytes(body[:count])


def refuse(answer) -> None:
    """An answer that is no file: said by what the user can do about it."""
    code, host = answer.status_code, answer.request.url.host
    if code < 400:
        return
    if code == 403 and answer.headers.get("x-ratelimit-remaining") == "0":
        raise Trouble("limit", host)  # GitHub: 60 questions an hour from one address
    raise Trouble({401: "denied", 403: "denied", 404: "gone", 429: "limit"}.get(code, "http"), f"{host}: {code}")


# -- One file -------------------------------------------------------------------------------------------
def part_of(target: Path, file: dict) -> Path:
    known = file.get("sha256") or hashlib.sha256(file["url"].encode()).hexdigest()
    return target.with_name(f"{target.name}.{known[:12]}.part")


def digest_of(path: Path, control: Control, progress=None):
    """The running SHA-256 of what a file holds."""
    digest, done = hashlib.sha256(), 0
    with path.open("rb") as source:
        while chunk := source.read(4 * CHUNK):
            control.check()
            digest.update(chunk)
            done += len(chunk)
            if progress:
                progress(done)
    return digest


def room(folder: Path, needed: int) -> None:
    free = free_space(folder)
    if free < needed + SPARE:
        raise Trouble("space", f"{folder}|{needed + SPARE - free}")


def download(web: Web, file: dict, target: Path, control: Control, progress=None, replace=False) -> Path:
    """file ({"url", "size", "sha256", "headers"}) at target. progress(state, bytes there) follows it:
    "check" while what is there is read over, "load" as it grows, "wait" between tries. Another file under
    this name is somebody's: it is left alone, unless replace says it is the app's own."""
    import httpx
    tell = progress or (lambda state, done: None)
    size, wanted = int(file.get("size") or 0), str(file.get("sha256") or "").lower()
    if wanted and not re.fullmatch(r"[0-9a-f]{64}", wanted):
        raise Trouble("digest", target.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and wanted and (not size or target.stat().st_size == size):
        if digest_of(target, control, lambda done: tell("check", done)).hexdigest() == wanted:
            return target
    if os.path.lexists(target) and not replace:
        raise Trouble("taken", str(target))
    part, failures = part_of(target, file), 0
    digest, done = hashlib.sha256(), 0
    if part.is_file():
        digest = digest_of(part, control, lambda count: tell("check", count))
        done = part.stat().st_size
    while not size or done < size:
        control.check()
        room(target.parent, max(0, size - done))
        before = done
        try:
            answer = web.open(file["url"], {**(file.get("headers") or {}), **({"Range": f"bytes={done}-"} if done else {})})
            try:
                if answer.status_code == 416 or (done and answer.status_code == 206 and
                                                 not answer.headers.get("content-range", "").startswith(f"bytes {done}-")):
                    raise Restart()
                if answer.status_code in (429, 500, 502, 503, 504):
                    raise Again(answer.status_code, answer.headers.get("retry-after", ""))
                refuse(answer)
                if done and answer.status_code != 206:
                    digest, done = hashlib.sha256(), 0  # a server that cannot go on gives it all anew
                expected = done + int(answer.headers.get("content-length") or 0)
                looked = done
                with part.open("ab" if done else "wb") as out:
                    for chunk in answer.iter_raw(CHUNK):
                        out.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        tell("load", done)
                        control.check()
                        if size and done > size:
                            raise Restart()
                        if done - looked >= LOOK:
                            looked = done
                            room(target.parent, 0 if not size else min(size - done, LOOK))
            finally:
                answer.close()
            if done < (size or expected):
                raise Again("the connection ended early")
            if not size:
                break
        except Restart:
            part.unlink(missing_ok=True)
            digest, done, failures = hashlib.sha256(), 0, failures + 1
            if failures >= len(WAITS):
                raise Trouble("digest", target.name) from None
        except (httpx.HTTPError, Again) as error:
            failures = 0 if done > before else failures
            if failures >= len(WAITS):
                raise Trouble("limit" if getattr(error, "code", 0) == 429 else "offline",
                              f"{urlsplit(file['url']).hostname}: {error or type(error).__name__}") from error
            tell("wait", done)
            control.wait(max(WAITS[failures], min(120, int(error.after)) if getattr(error, "after", "").isdigit() else 0))
            failures += 1
        except OSError as error:
            if error.errno == errno.ENOSPC or getattr(error, "winerror", 0) in (39, 112):
                raise Trouble("space", f"{target.parent}|{SPARE}") from error
            raise Trouble("write", str(error)) from error
    if wanted and digest.hexdigest() != wanted:
        part.unlink(missing_ok=True)
        raise Trouble("digest", target.name)
    if os.path.lexists(target) and not replace:  # it came while this one was on its way
        raise Trouble("taken", str(target))
    settle(part, target)
    return target


class Restart(Exception):
    """What is there is of no use: from the first byte."""


class Again(Exception):
    def __init__(self, code, after=""):
        super().__init__(str(code))
        self.code, self.after = code, after


def settle(source: Path, target: Path) -> None:
    """Under its own name. Windows' virus scanner may hold a fresh file or folder for a moment."""
    for left in range(20, -1, -1):
        try:
            os.replace(source, target)
            return
        except PermissionError as error:
            if not left:
                raise Trouble("write", str(error)) from error
            time.sleep(0.25)


# -- Archives ---------------------------------------------------------------------------------------------
def inside(name: str) -> PurePosixPath:
    """An archive's name for a file as a path that stays in the folder it is unpacked to."""
    path = PurePosixPath(name.replace("\\", "/"))
    # A colon is a drive or a hidden stream of another file on Windows.
    if path.is_absolute() or ".." in path.parts or ":" in name or "\0" in name:
        raise Trouble("archive", name)
    return path


def bare(path: PurePosixPath, archive: str) -> PurePosixPath:
    """Without the folder that repeats the archive's own name (llama-b13368/llama-server): the parts
    of one engine come in archives with different ones and belong side by side."""
    return PurePosixPath(*path.parts[1:]) if path.parts and len(path.parts[0]) > 3 and archive.startswith(path.parts[0]) else path


def unpack(archive: Path, folder: Path, control: Control, name: str = "") -> None:
    """An archive into folder. One that would write anywhere else is refused whole: nothing of it is run."""
    name = name or archive.name
    folder.mkdir(parents=True, exist_ok=True)
    try:
        if name.endswith(".zip"):
            unzip(archive, folder, control, name)
        elif name.endswith((".tar.gz", ".tgz")):
            with tarfile.open(archive, "r|gz") as source:
                untar(source, folder, control, name)
        elif name.endswith(".tar.zst"):
            with zstd(archive) as stream, tarfile.open(fileobj=stream, mode="r|") as source:
                untar(source, folder, control, name)
        else:  # the engine is this one file
            shutil.copy2(archive, folder / inside(name).name)
            (folder / inside(name).name).chmod(0o755)
    except (tarfile.TarError, zipfile.BadZipFile, EOFError) as error:
        raise Trouble("archive", f"{name}: {error}") from error
    except OSError as error:
        if error.errno == errno.ENOSPC or getattr(error, "winerror", 0) in (39, 112):
            raise Trouble("space", f"{folder}|{SPARE}") from error
        raise Trouble("write", str(error)) from error


def zstd(archive: Path):
    try:
        from compression import zstd as native  # Python 3.14
        return native.open(archive, "rb")
    except ImportError:
        pass
    try:
        import zstandard
    except ImportError as error:
        raise Trouble("archive", "zstandard is not installed") from error
    return zstandard.open(archive, "rb")


def unzip(archive, folder, control, name):
    with zipfile.ZipFile(archive) as source:
        members = [(member, bare(inside(member.filename), name)) for member in source.infolist()]
        whole = sum(member.file_size for member, _path in members)
        if whole > UNPACKED_LIMIT or any(stat.S_ISLNK(member.external_attr >> 16) for member, _path in members):
            raise Trouble("archive", name)
        room(folder, whole)
        for member, path in members:
            target = folder / path
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open(member) as piece, target.open("wb") as out:
                while chunk := piece.read(CHUNK):
                    control.check()
                    out.write(chunk)
            if member.external_attr >> 16 & 0o111:
                target.chmod(0o755)


def untar(source, folder, control, name):
    if not hasattr(tarfile, "data_filter"):
        raise Trouble("archive", "Python 3.11.4 or newer is needed")
    whole = 0
    for member in source:
        control.check()
        path = bare(inside(member.name), name)
        if not path.parts:
            continue
        member = member.replace(name=str(path), linkname=str(bare(inside(member.linkname), name)) if member.islnk() else member.linkname, deep=False)
        whole += member.size
        if whole > UNPACKED_LIMIT:
            raise Trouble("archive", name)
        room(folder, member.size)
        # Refuses links, absolute names and devices that lead out of the folder.
        source.extract(member, folder, filter="data")
