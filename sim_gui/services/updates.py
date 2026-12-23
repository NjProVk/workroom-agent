"""A newer Workroom Agent in GitHub Releases: whether there is one, and its file for this computer.

The app asks at most once a day (Settings -> About: the switch and "Check now"); the request is a
plain GET to api.github.com with nothing of yours in it. How an update is put in depends on how the
app was installed, which the build writes beside the app (BUNDLE.json): the Windows installer is
downloaded, checked against the digest GitHub gives for it, and started; a portable folder, the Mac
disk image, the AppImage and a source checkout get the release's page.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
import urllib.request
from pathlib import Path

from sim_gui.services import app_requests

REPOSITORY = "NjProVk/workroom-agent"
API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
ROOT = Path(__file__).resolve().parents[2]


def version_key(text: str) -> tuple:
    """1.2.10 after 1.2.9; a pre-release (1.3.0-beta.1) before its release."""
    main, _, pre = str(text or "").strip().lstrip("vV").partition("-")
    numbers = tuple(int(part) for part in re.findall(r"\d+", main)[:4])
    return numbers + ((1,) if not pre else (0, pre))


def newer(candidate: str, current: str) -> bool:
    return version_key(candidate) > version_key(current)


def bundle() -> dict:
    """How this copy was installed: written by the build; a checkout has none."""
    try:
        data = json.loads((ROOT / "BUNDLE.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"kind": "source"}
    except (OSError, ValueError):
        return {"kind": "source"}


def latest(timeout: float = 8.0) -> dict:
    request = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json", "User-Agent": "WorkroomAgent"})
    app_requests.told(request.full_url)
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        data = json.loads(answer.read(2_000_000))
    assets = [{"name": row.get("name", ""), "url": row.get("browser_download_url", ""), "size": row.get("size", 0),
               "digest": row.get("digest") or ""} for row in data.get("assets") or []]
    return {"version": str(data.get("tag_name") or "").lstrip("vV"), "page": data.get("html_url") or "",
            "notes": str(data.get("body") or "")[:6000], "published": data.get("published_at") or "", "assets": assets}


def installer_for(release: dict) -> dict | None:
    """The file that updates this copy in place, when there is one: the Windows installer."""
    if bundle().get("kind") != "installer" or sys.platform != "win32":
        return None
    arch = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "x64"
    return next((row for row in release.get("assets") or []
                 if row["name"].lower().endswith(f"windows-{arch}-setup.exe") and row["digest"].startswith("sha256:")), None)


def download(asset: dict, folder: Path, progress=None) -> Path:
    """The asset into folder, checked against GitHub's sha256; a mismatch leaves nothing behind."""
    # This repository's own releases only: an address of another repository on github.com is not
    # an update of this app, whatever the release list says.
    if not str(asset.get("url", "")).startswith(f"https://github.com/{REPOSITORY}/releases/download/"):
        raise ValueError("The update is not among this app's releases on github.com")
    expected = str(asset.get("digest", "")).partition(":")[2].lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("GitHub gave no digest for this file")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / re.sub(r"[^\w.-]", "_", asset["name"])
    partial = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    request = urllib.request.Request(asset["url"], headers={"User-Agent": "WorkroomAgent"})
    app_requests.told(request.full_url)
    with urllib.request.urlopen(request, timeout=30) as answer, partial.open("wb") as out:
        done = 0
        while chunk := answer.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, asset.get("size") or 0)
    if digest.hexdigest() != expected:
        partial.unlink(missing_ok=True)
        raise ValueError("The downloaded file does not match its digest; nothing was installed")
    partial.replace(target)
    return target
