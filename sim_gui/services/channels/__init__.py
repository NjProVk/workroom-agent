"""Notification channels: the services that come with the app, and your own.

Your own channel is a .py file in the data folder's `channels` folder (Settings -> Notifications ->
Open the folder) holding a subclass of `Channel` with its own `kind`. The app loads it next time
the channel list is read; a file that fails to load is listed with its error, the others still work.
docs/CHANNELS.en.md describes the interface, with a complete example.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from urllib.parse import urlparse

from .base import (EVENTS, Card, Channel, ChannelError, Context, Field, Note, Reply, approval_word, card_lines,
                   choice_of, localized, render_template)
from .services import BUILTIN

__all__ = ["BUILTIN", "EVENTS", "Card", "Channel", "ChannelError", "Context", "Field", "Note", "Reply",
           "approval_word", "card_lines", "choice_of", "kinds", "render_template", "schema", "clean_config"]

KIND = re.compile(r"[a-z][a-z0-9_-]{1,39}")
_loaded: dict[str, tuple[float, list, str]] = {}


def load_plugins(folder: Path | None, base: type = Channel, what: str = "channel") -> tuple[list[type], list[str]]:
    """The user's own classes in folder/*.py (channels, or a watcher's sources), and an error line for each file that failed."""
    found, errors = [], []
    if folder is None or not folder.is_dir():
        return found, errors
    for path in sorted(folder.glob("*.py")):
        stamp = path.stat().st_mtime
        cached = _loaded.get(str(path))
        if cached and cached[0] == stamp:
            found += cached[1]
            if cached[2]:
                errors.append(cached[2])
            continue
        classes, error = [], ""
        try:
            name = f"workroom_{what}_" + re.sub(r"\W", "_", path.stem)
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            classes = [value for value in vars(module).values()
                       if isinstance(value, type) and issubclass(value, base) and value.__module__ == name]
            if not classes:
                error = f"{path.name}: no {base.__name__} subclass in it"
        except Exception as exc:  # a broken plugin never stops the others
            error = f"{path.name}: {type(exc).__name__}: {exc}"
        for cls in classes:
            cls.plugin = path.name
        _loaded[str(path)] = (stamp, classes, error)
        found += classes
        if error:
            errors.append(error)
    return found, errors


def kinds(folder: Path | None = None) -> tuple[dict[str, type[Channel]], list[str]]:
    """Every channel kind: the built-in ones, then plugins (a plugin never replaces a built-in kind)."""
    result = {cls.kind: cls for cls in BUILTIN}
    plugins, errors = load_plugins(folder)
    for cls in plugins:
        if not KIND.fullmatch(str(cls.kind or "")):
            errors.append(f"{getattr(cls, 'plugin', '?')}: kind must be lowercase letters, digits, - or _")
        elif cls.kind in result:
            errors.append(f"{getattr(cls, 'plugin', '?')}: the kind {cls.kind!r} is taken")
        else:
            result[cls.kind] = cls
    return result, errors


def schema(cls: type[Channel], language: str = "en") -> dict:
    return {"kind": cls.kind, "title": localized(cls.title or cls.kind, language),
            "description": localized(cls.description, language),
            "interactive": bool(cls.interactive), "plugin": getattr(cls, "plugin", ""),
            "fields": [row.public(language) for row in cls.fields]}


def clean_config(cls: type[Channel], config: dict, has_secret) -> dict:
    """The non-secret settings of a channel, checked. has_secret(name) says whether a secret field
    is saved already (or comes with this save). Raises ValueError naming the field."""
    config = config if isinstance(config, dict) else {}
    result = {}
    for row in cls.fields:
        label = row.public("en")["label"]
        if row.secret:
            if row.required and not has_secret(row.name):
                raise ValueError(f"{cls.title}: {label} is required")
            continue
        value = config.get(row.name, row.default)
        if row.kind == "toggle":
            value = bool(value)
        elif row.kind == "number":
            try:
                value = int(value) if str(value).strip() != "" else row.default
            except (TypeError, ValueError):
                raise ValueError(f"{cls.title}: {label} must be a number") from None
        elif row.kind == "select":
            value = str(value or row.default)
            if value not in {str(choice) for choice, _label in row.choices}:
                raise ValueError(f"{cls.title}: choose {label}")
        else:
            value = str(value if value is not None else "").strip()[:20000 if row.kind == "textarea" else 2000]
            if row.kind == "url" and value:
                parsed = urlparse(value)
                if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
                    raise ValueError(f"{cls.title}: {label} must be an http(s) address without a password in it")
        if row.required and value in ("", None):
            raise ValueError(f"{cls.title}: {label} is required")
        result[row.name] = value
    return result
