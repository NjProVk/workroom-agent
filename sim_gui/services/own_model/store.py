"""The folder where Ollama keeps the models the app had it fetch: which are there, and emptying it.

Models share blobs there, and versions of Ollama lay their manifests out differently, so one model of
several is deleted by Ollama itself (trial.forget). Read here are only the names, which are the paths of
the manifests in every version: host/namespace/model/tag."""
from __future__ import annotations

from pathlib import Path

from .belongings import drop, prune

TREES = ("manifests", "manifests-v2")  # before Ollama 0.40 and since
PUBLIC = {"registry.ollama.ai", "ollama.com"}  # one library under two names


def identity(name: str) -> tuple:
    """A model's name as (host, namespace, model, tag): "qwen3.5:4b", "inkling-2-mini", "hf.co/org/M-GGUF:Q4"."""
    path, tag = str(name).strip().lower(), "latest"
    if ":" in path.rsplit("/", 1)[-1]:
        path, tag = path.rsplit(":", 1)
    parts = path.split("/")
    return known((["ollama.com", "library"][:3 - len(parts)] + parts)[-3:], tag)


def known(parts, tag) -> tuple:
    host, space, model = parts
    return "" if host in PUBLIC else host, space, model, tag


def present(folder) -> set[tuple]:
    """The models whose manifests are in the folder."""
    found = set()
    for tree in TREES:
        for path in (Path(folder) / tree).glob("*/*/*/*"):
            *parts, tag = (part.lower() for part in path.parts[-4:])
            found.add(known(parts, tag))
    return found


def files(folder) -> list[Path]:
    """Everything in it, the largest first: that is what a running Ollama would hold."""
    rows = [path for path in Path(folder).rglob("*") if path.is_symlink() or path.is_file()]
    return sorted(rows, key=lambda path: -path.lstat().st_size)


def clear(folder, stop) -> None:
    """The folder with all that is in it; it is the app's own, made for Ollama."""
    folder = Path(folder)
    drop(files(folder), stop)
    for left in sorted((path for path in folder.rglob("*") if path.is_dir()), reverse=True):
        prune(left, folder)
    prune(folder, stop)


def sweep(folder, stop) -> None:
    """After a pull given up: what it left, which no model can use."""
    if not present(folder):
        clear(folder, stop)
    else:
        drop([path for path in files(folder) if "-partial" in path.name], stop)
