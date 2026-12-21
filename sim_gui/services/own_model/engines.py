"""Engines the app can fetch: which files of a release run on this computer, and what is installed.

A build is one way an engine was compiled ("cuda13", "vulkan", "cpu"...). builds() gives the ones that
start here, the best first: when the first does not start, the next one is offered. Only names of
files are matched here, so a release with another minor version of CUDA needs no change."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from .hardware import BLACKWELL, TURING, main_card, number

GITHUB, API = "https://github.com", "https://api.github.com"
TABLE = Path(__file__).with_name("engines.json")
RECORD = "workroom-engine.json"  # in an engine's folder: what it is, written once it is whole
PROGRAMS = {"llamacpp": "llama-server", "koboldcpp": "koboldcpp", "ollama": "ollama"}
# Engines the app does not fetch: where their makers give them.
SITES = {"lmstudio": "https://lmstudio.ai/download", "strata": "https://github.com/Niko1221/Strata/releases/latest"}
# The oldest NVIDIA drivers that run programs of each CUDA generation.
CUDA13_DRIVER, CUDA12_DRIVER = 580, {"windows": 528, "linux": 525}


def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))["engines"]


def cuda_of(computer: dict) -> str:
    """"13", "12", or "" when neither CUDA build would run: by the driver and the card's generation."""
    card = main_card(computer)
    if not card or card["vendor"] != "nvidia":
        return ""
    driver, compute = int(number(card["driver"].split(".")[0])), card.get("compute", TURING)
    if driver >= CUDA13_DRIVER and compute >= TURING:
        return "13"
    if driver >= CUDA12_DRIVER.get(computer["os"], 10 ** 6) and (compute < BLACKWELL or computer["os"] == "linux"):
        return "12"
    return ""


def patterns(engine: str, computer: dict) -> list[tuple[str, list[str]]]:
    """(build, its files' names as patterns) for this system, every one that exists for it; the ones
    that suit the card first."""
    where, arch = computer["os"], computer["arch"]
    card = main_card(computer)
    vendor, cuda = (card or {}).get("vendor", ""), cuda_of(computer)
    if engine == "llamacpp":
        if where == "macos":
            return [("metal", [r"llama-[^-]+-bin-macos-arm64\.tar\.gz"])] if arch == "arm64" else []
        name, tail = {"windows": ("win", r"\.zip"), "linux": ("ubuntu", r"\.tar\.gz")}[where]
        one = lambda kind: [rf"llama-[^-]+-bin-{name}-{kind}{arch}{tail}"]
        rows = {f"cuda{major}": [rf"llama-[^-]+-bin-{name}-cuda-{major}[\d.]*-{arch}{tail}",
                                 rf"cudart-llama-(?:[^-]+-)?bin-{name}-cuda-{major}[\d.]*-{arch}{tail}"] for major in ("13", "12")}
        rows |= {"vulkan": one("vulkan-"), "rocm": one(r"rocm-[\d.]+-"), "sycl": one("sycl-(?:fp16-)?"),
                 "cpu": one("cpu-" if where == "windows" else "")}
        first = [f"cuda{cuda}"] if cuda else []
        first += ["vulkan", "cpu"] if vendor else ["cpu", "vulkan"]
        # The makers' own ways for AMD and Intel are there to choose; Vulkan needs nothing installed.
        extra = {"nvidia": ["cuda13", "cuda12"], "amd": ["rocm"], "intel": ["sycl"]}.get(vendor, [])
        return [(build, rows[build]) for build in dict.fromkeys(first + extra)]
    if engine == "koboldcpp":
        if where == "macos":
            return [("metal", [r"koboldcpp-mac-arm64"])] if arch == "arm64" else []
        if arch != "x64":
            return []
        name = {"windows": ("koboldcpp{}\\.exe"), "linux": "koboldcpp-linux-x64{}"}[where]
        order = (["cuda", "vulkan", "oldpc"] if cuda == "13" else ["oldpc", "vulkan", "cuda"] if cuda else ["vulkan", "oldpc"])
        kinds = {"cuda": "", "vulkan": "-nocuda", "oldpc": "-oldpc"}
        return [(build, [name.format(kinds[build])]) for build in order]
    if engine == "ollama":
        if where == "macos":
            return [("standard", [r"ollama-darwin\.tgz"])]
        name, tail = {"windows": ("windows", r"\.zip"), "linux": ("linux", r"\.tar\.zst")}[where]
        cpu = {"x64": "amd64", "arm64": "arm64"}.get(arch, arch)
        standard = ("standard", [rf"ollama-{name}-{cpu}{tail}"])
        rocm = ("rocm", [rf"ollama-{name}-{cpu}{tail}", rf"ollama-{name}-{cpu}-rocm{tail}"])
        return [rocm, standard] if vendor == "amd" and arch == "x64" else [standard]
    return []


def builds(engine: str, computer: dict, assets: dict) -> list[dict]:
    """The builds of a release for this computer, the best first: {"build", "files": [names], "size"}.
    A build with any of its files missing from the release is not there."""
    rows = []
    for build, wanted in patterns(engine, computer):
        found = [next((name for name in sorted(assets) if re.fullmatch(pattern, name)), "") for pattern in wanted]
        if all(found):
            rows.append({"build": build, "files": found, "size": sum(assets[name]["size"] for name in found)})
    return rows


def release_files(engine: str, version: str, build: dict, assets: dict, repo: str = "") -> list[dict]:
    """What to download for a build: address, name, size, SHA-256."""
    repo = repo or table()[engine]["repo"]
    return [{"url": f"{GITHUB}/{repo}/releases/download/{version}/{name}", "name": name, "size": assets[name]["size"],
             "sha256": assets[name]["sha256"]} for name in build["files"]]


def assets_of(release: dict) -> dict:
    """GitHub's list of a release's files as the table keeps it; one without a digest is left out."""
    return {row["name"]: {"size": int(row.get("size") or 0), "sha256": str(row["digest"]).partition(":")[2].lower()}
            for row in release.get("assets") or [] if str(row.get("digest") or "").startswith("sha256:")}


def releases(engine: str, fetch, limit=10) -> list[dict]:
    """The engine's versions on GitHub, newest first: {"version", "label", "published", "assets",
    "stable"}. fetch(url) gives a page's text. llama.cpp numbers every build; its stable release only
    names the build it was made from, and that one comes first."""
    repo = table()[engine]["repo"]
    base = f"{API}/repos/{repo}/releases"
    row = lambda release, **more: {"version": release["tag_name"], "label": release["tag_name"], "stable": not release.get("prerelease"),
                                   "published": str(release.get("published_at") or "")[:10], "assets": assets_of(release), **more}
    found = []
    if engine == "llamacpp":
        stable = json.loads(fetch(base + "/latest"))
        tag = fetch(f"{GITHUB}/{repo}/releases/download/{stable['tag_name']}/nightly-tag.txt").strip()
        if not re.fullmatch(r"b\d+", tag):
            raise ValueError("llama.cpp's stable release did not name its build")
        found.append(row(json.loads(fetch(f"{base}/tags/{tag}")), label=stable["tag_name"], stable=True))
    listed = [row(release) for release in json.loads(fetch(f"{base}?per_page={limit}")) if release.get("tag_name")]
    return found + [release for release in listed if release["assets"] and release["version"] not in {known["version"] for known in found}]


# -- What is installed ---------------------------------------------------------------------------------
def folder_name(engine: str, version: str, build: str) -> str:
    return re.sub(r"[^\w.-]", "_", f"{engine}-{version}-{build}")


def program_in(folder: Path, engine: str) -> Path | None:
    """The engine's program in an unpacked folder, the one nearest the top. A single-file engine keeps
    the name of its release (koboldcpp-nocuda.exe)."""
    name = PROGRAMS.get(engine, "")
    tail = ".exe" if os.name == "nt" else ""
    found = [path for path in folder.rglob("*") if path.is_file() and
             (path.name.lower() == name + tail or (engine == "koboldcpp" and path.name.lower().startswith(name) and path.suffix.lower() == tail))]
    return min(found, key=lambda path: (len(path.parts), path.name), default=None)


def record(folder: Path, **values) -> None:
    (folder / RECORD).write_text(json.dumps(values, ensure_ascii=False, indent=1), encoding="utf-8")


def size_of(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file() and not path.is_symlink())


def installed(root) -> list[dict]:
    """The engines the app fetched into this folder, the newest installed first."""
    rows = []
    for mark in Path(root).glob(f"*/{RECORD}") if Path(root).is_dir() else []:
        try:
            row = json.loads(mark.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        program = mark.parent / str(row.get("program") or "")
        if row.get("engine") and program.is_file():
            rows.append({**row, "program": str(program), "folder": str(mark.parent), "size": size_of(mark.parent)})
    return sorted(rows, key=lambda row: -float(row.get("installed") or 0))


def remove(root, folder) -> None:
    """An engine the app fetched, and only such: a folder right inside its own, with its record."""
    root, folder = Path(root).resolve(), Path(folder).resolve()
    if folder.parent != root or not (folder / RECORD).is_file():
        raise ValueError("This is not an engine the app installed")
    (folder / RECORD).unlink()  # first: a folder left half deleted is no engine any more
    shutil.rmtree(folder)
