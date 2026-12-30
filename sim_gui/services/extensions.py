"""The user's own blocks for the interface, each in a folder of its own.

    <data folder>/extensions/<id>/extension.json   what it is, where it shows (one place or several), what data it sees
    <data folder>/extensions/<id>/block.js         the block itself
    <data folder>/extensions/<id>/block.css        optional
    <data folder>/extensions/<id>/locales/en.json  optional: the block's texts, one file per language

An extension may offer several views of the same thing, named in its manifest ("views"): each has a
script and styles of its own (<view>.js, <view>.css) that run after what they share, block.js and
block.css. The user picks one in Settings -> Extensions, and only that one is loaded.

A block runs in a sandboxed frame (extension.html) with no way to reach the app, the local
socket or the network; it gets only the data its manifest asks for, and only once the user
has switched it on in Settings -> Extensions. No Python of an extension ever runs.

Built-in extensions ship with the app in sim_gui/builtin_extensions, in the same format: they
are on until the user switches them off, and cannot be removed. Any extension may name in its
manifest the few app actions its buttons need ("actions"); the app runs nothing else for it.
The format is in docs/EXTENSIONS.en.md, written in English to be handed to another AI.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil

from agent_sim.core.own_files import beside

ID = re.compile(r"[a-z0-9][a-z0-9-]{1,59}")
# activity: a block in the Statistics panel; panel: in the side panel's Extensions tab (can be
# pinned beside the chat); tab: its own tab beside Code; composer: a slim line under the composer.
PLACES = {"activity", "panel", "tab", "composer"}
SCOPES = {"session", "stats", "context", "tools", "changes", "messages", "server", "timeline"}
# What a block may ask the app to do for the open chat, when its manifest names it:
# count the context again (estimate or with the server's tokenizer), or compact it now.
ACTIONS = {"context_refresh", "context_exact", "compact"}
VIEW = re.compile(r"[a-z0-9][a-z0-9-]{0,29}")
LANGUAGE = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")
CODE_LIMIT, STYLE_LIMIT, MANIFEST_LIMIT = 512 * 1024, 256 * 1024, 32 * 1024
TEXTS_LIMIT, TEXTS_FILES = 64 * 1024, 60
EXAMPLES = Path(__file__).resolve().parents[1] / "extension_examples"
BUILTIN = Path(__file__).resolve().parents[1] / "builtin_extensions"
DOCS = beside("docs")


def folder_of(directory: Path) -> Path:
    return Path(directory) / "extensions"


def read_manifest(path: Path) -> dict:
    """The manifest as the app uses it; raises ValueError saying what is wrong."""
    raw = path / "extension.json"
    if not raw.is_file():
        raise ValueError("extension.json is missing")
    if raw.stat().st_size > MANIFEST_LIMIT:
        raise ValueError("extension.json is larger than 32 KB")
    try:
        data = json.loads(raw.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"extension.json is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError("extension.json must contain an object")
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("name is required")
    place = data.get("place") or "activity"
    places = [place] if isinstance(place, str) else place
    if not isinstance(places, list) or not places or not all(isinstance(row, str) for row in places):
        raise ValueError("place must be a name or a list of names")
    wrong = sorted(set(places) - PLACES)
    if wrong:
        raise ValueError(f"unknown place: {', '.join(wrong)}; known: {', '.join(sorted(PLACES))}")
    places = list(dict.fromkeys(places))
    scopes = data.get("data") or []
    if not isinstance(scopes, list) or not all(isinstance(scope, str) for scope in scopes):
        raise ValueError("data must be a list of names")
    unknown = sorted(set(scopes) - SCOPES)
    if unknown:
        raise ValueError(f"unknown data: {', '.join(unknown)}; known: {', '.join(sorted(SCOPES))}")
    actions = data.get("actions") or []
    if not isinstance(actions, list) or not all(isinstance(action, str) for action in actions):
        raise ValueError("actions must be a list of names")
    unknown = sorted(set(actions) - ACTIONS)
    if unknown:
        raise ValueError(f"unknown action: {', '.join(unknown)}; known: {', '.join(sorted(ACTIONS))}")
    # A name and description per interface language, beside the plain ones: in the manifest, or as
    # "name" and "description" in the extension's own translations (locales/<language>.json).
    names, descriptions = data.get("names") or {}, data.get("descriptions") or {}
    if not isinstance(names, dict) or not isinstance(descriptions, dict):
        raise ValueError('names and descriptions must be objects such as {"de": "...", "en": "..."}')
    texts = read_texts(path)
    names = {**{language: row["name"] for language, row in texts.items() if row.get("name")}, **names}
    descriptions = {**{language: row["description"] for language, row in texts.items() if row.get("description")},
                    **descriptions}
    try:
        height = int(data.get("height") or 160)
    except (TypeError, ValueError):
        raise ValueError("height must be a number of pixels") from None
    views = data.get("views") or []
    if not isinstance(views, list) or not all(isinstance(view, str) and VIEW.fullmatch(view) and view != "block" for view in views) \
            or len(set(views)) != len(views) or len(views) == 1 or len(views) > 8:
        raise ValueError("views must be a list of two to eight names in lowercase letters, digits and dashes")
    for part in ["block", *views]:
        script, style = path / f"{part}.js", path / f"{part}.css"
        if not script.is_file():
            raise ValueError(f"{script.name} is missing")
        if script.stat().st_size > CODE_LIMIT:
            raise ValueError(f"{script.name} is larger than 512 KB")
        if style.is_file() and style.stat().st_size > STYLE_LIMIT:
            raise ValueError(f"{style.name} is larger than 256 KB")
    return {"name": name[:80], "version": str(data.get("version") or "")[:20],
            "description": str(data.get("description") or "")[:300], "places": places, "views": views,
            "data": sorted(set(scopes)), "actions": sorted(set(actions)), "height": max(40, min(1200, height)),
            "names": {key: str(value).strip()[:80] for key, value in names.items() if LANGUAGE.fullmatch(str(key)) and str(value).strip()},
            "descriptions": {key: str(value).strip()[:300] for key, value in descriptions.items()
                             if LANGUAGE.fullmatch(str(key)) and str(value).strip()},
            "texts": texts}


def read_texts(path: Path) -> dict:
    """The extension's own translations: locales/<language>.json, each an object of strings. The
    block reads them with Workroom.t(key); en.json is the fallback for a key a language lacks."""
    folder, texts = path / "locales", {}
    if not folder.is_dir():
        return texts
    for file in sorted(folder.glob("*.json"))[:TEXTS_FILES]:
        if not LANGUAGE.fullmatch(file.stem):
            continue
        if file.stat().st_size > TEXTS_LIMIT:
            raise ValueError(f"locales/{file.name} is larger than 64 KB")
        try:
            data = json.loads(file.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise ValueError(f"locales/{file.name} is not valid JSON: {exc}") from None
        if not isinstance(data, dict) or not all(isinstance(key, str) and isinstance(value, str) for key, value in data.items()):
            raise ValueError(f"locales/{file.name} must be an object of strings")
        texts[file.stem] = data
    return texts


def builtin_ids() -> list[str]:
    return sorted(path.name for path in BUILTIN.iterdir() if path.is_dir() and ID.fullmatch(path.name)) if BUILTIN.is_dir() else []


def with_code(row: dict, path: Path, picked: str = "") -> dict:
    """The block's script and styles; of several views the one the user picked, the first until then."""
    names = ["block"]
    if row["views"]:
        row["view"] = picked if picked in row["views"] else row["views"][0]
        names.append(row["view"])
    if row["enabled"]:
        styles = [path / f"{name}.css" for name in names]
        row["code"] = "\n".join((path / f"{name}.js").read_text(encoding="utf-8-sig", errors="replace") for name in names)
        row["css"] = "\n".join(style.read_text(encoding="utf-8-sig", errors="replace") for style in styles if style.is_file())
    return row


def list_extensions(directory: Path, enabled, builtin_off=(), views=None) -> list[dict]:
    """The app's own extensions first (on unless switched off), then every folder in
    extensions/: valid ones with their manifest (and code, when switched on), broken ones with
    what is wrong, so the settings page can say it. views: the view picked for each id."""
    rows, builtins, views = [], builtin_ids(), views or {}
    for name in builtins:
        row = {"id": name, "builtin": True, "enabled": name not in set(builtin_off or [])}
        try:
            row.update(read_manifest(BUILTIN / name))
        except (ValueError, OSError) as exc:
            row["error"] = str(exc)
            rows.append(row)
            continue
        rows.append(with_code(row, BUILTIN / name, views.get(name, "")))
    root = folder_of(directory)
    if not root.is_dir():
        return rows
    for path in sorted(root.iterdir(), key=lambda item: item.name.lower()):
        if not path.is_dir() or path.name.startswith("."):
            continue
        row = {"id": path.name, "enabled": path.name in set(enabled or [])}
        if path.name in builtins:
            row["error"] = "This name belongs to a built-in extension; rename the folder"
            rows.append(row)
            continue
        if not ID.fullmatch(path.name):
            row["error"] = "The folder name must be 2-60 lowercase letters, digits or dashes"
            rows.append(row)
            continue
        try:
            row.update(read_manifest(path))
        except (ValueError, OSError) as exc:
            row["error"] = str(exc)
            rows.append(row)
            continue
        rows.append(with_code(row, path, views.get(path.name, "")))
    return rows


def examples() -> list[str]:
    return sorted(path.name for path in EXAMPLES.iterdir() if path.is_dir()) if EXAMPLES.is_dir() else []


def install_example(directory: Path, name: str) -> str:
    """Copies a bundled example into extensions/; an existing folder is never overwritten."""
    if name not in examples():
        raise ValueError("There is no such example")
    target = folder_of(directory) / name
    if target.exists():
        raise ValueError("An extension with this name is already in the folder")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(EXAMPLES / name, target)
    return name


def docs(language: str = "en") -> str:
    """The format for another AI: in English whatever the interface's language, like the guides to
    channels, webhooks, schemes and themes."""
    return (DOCS / "EXTENSIONS.en.md").read_text(encoding="utf-8")
