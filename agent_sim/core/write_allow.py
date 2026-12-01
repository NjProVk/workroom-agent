"""
Allow-list of directories where file writes skip y/n confirmation.

A path is allowed if the resolved target file/dir is inside any registered root
(including the root itself and all subfolders).
"""
from __future__ import annotations

from pathlib import Path
from agent_sim.core.debug import ignored as _ignored

_ALLOWED_WRITE_ROOTS: list[Path] = []


def list_write_allow() -> list[Path]:
    return list(_ALLOWED_WRITE_ROOTS)


def clear_write_allow() -> None:
    _ALLOWED_WRITE_ROOTS.clear()


def add_write_allow(path: str | Path) -> Path:
    """Register a directory (or file's parent) for confirmation-free writes."""
    target = Path(path).expanduser().resolve()
    if target.is_file():
        target = target.parent
    if not target.exists():
        raise FileNotFoundError(f"Directory does not exist: {target}")
    if not target.is_dir():
        raise NotADirectoryError(f"Not a directory: {target}")

    # Avoid duplicates / nested redundancy: if already covered, keep existing
    for root in _ALLOWED_WRITE_ROOTS:
        try:
            if target == root or target.is_relative_to(root):
                return root
        except (ValueError, AttributeError):
            pass

    # Drop roots that become redundant under the new broader root
    kept: list[Path] = []
    for root in _ALLOWED_WRITE_ROOTS:
        try:
            if root == target or root.is_relative_to(target):
                continue
        except (ValueError, AttributeError):
            pass
        kept.append(root)
    kept.append(target)
    _ALLOWED_WRITE_ROOTS[:] = kept
    return target


def is_write_allowed(path: str | Path) -> bool:
    """
    True if ``path`` (relative to sandbox or absolute) resolves under an allow root.
    """
    if not _ALLOWED_WRITE_ROOTS:
        return False

    try:
        from agent_sim.core.config import get_files_base_path

        base = get_files_base_path().resolve()
        raw = Path(path).expanduser()
        target = raw.resolve() if raw.is_absolute() else (base / raw).resolve()
    except Exception:
        try:
            target = Path(path).expanduser().resolve()
        except Exception as error:
            _ignored("core/write_allow.py:70", error)
            return False

    for root in _ALLOWED_WRITE_ROOTS:
        try:
            if target == root or target.is_relative_to(root):
                return True
        except (ValueError, AttributeError):
            # Python < 3.9 fallback unlikely; keep simple
            try:
                target.relative_to(root)
                return True
            except ValueError:
                continue
    return False


def skip_write_confirmation(ctx: dict) -> bool:
    """Callback for require_confirmation(skip_if=...)."""
    path = ctx.get("path")
    if not path:
        return False
    return is_write_allowed(str(path))
