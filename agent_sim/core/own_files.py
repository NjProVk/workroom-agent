"""Where this copy of the app has what lies beside its code, and who has put it here.

A checkout and the builds have docs/, mcp-servers/ and main.py next to the two packages of code. A copy that uv, pipx or pip has
installed is these packages alone: the folders lie in sim_gui/beside/ there (packaging/build_bundle.py wheel)."""
from __future__ import annotations

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "workroom"  # its name on PyPI
LINE = "curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh"  # packaging/install


def beside(name: str, root: Path = ROOT) -> Path:
    packed = root / "sim_gui" / "beside" / name
    return packed if packed.exists() else root / name


def installer(root: Path = ROOT, prefix="") -> str:
    """Who has installed this copy as a package of Python: "uv", "uvx" (for this once), "pipx" or "pip"; "": it is no package."""
    if (root / "main.py").is_file():
        return ""
    prefix = Path(prefix or sys.prefix)
    if (prefix / "uv-receipt.toml").is_file():
        return "uv"
    if (prefix / "pipx_metadata.json").is_file():
        return "pipx"
    return "uvx" if any(part.startswith("archive-v") for part in prefix.parts) else "pip"


def upgrade(root: Path = ROOT, prefix="") -> str:
    """What is typed in a terminal to bring this copy up to date; "" for one that is not updated so. Who has packed the app for a place
    of their own (a container) says it in WORKROOM_UPGRADE."""
    from .own_command import own_pip
    if said := os.environ.get("WORKROOM_UPGRADE"):
        return said
    if (root / "BUNDLE.json").is_file():  # a build where the line for the terminal puts it: the line brings the next one too
        return LINE if "/Applications/" in root.as_posix() or root.parent == Path.home() / ".local/share/workroom-agent" else ""
    tool = Path(prefix or sys.prefix).name  # the folder has the name it was asked for by: workroom, or workroom-agent
    by = installer(root, prefix)
    return {"uv": f"uv tool upgrade {tool}", "pipx": f"pipx upgrade {tool}", "uvx": f"uvx {PACKAGE}@latest"}.get(by, "") \
        or (own_pip(f"install --upgrade {PACKAGE}") if by else "")


def with_window(root: Path = ROOT, prefix="") -> str:
    """What brings the app's own window to such a copy, for a computer without Chrome or Edge; "" for any other."""
    from .own_command import own_pip
    wanted, by = f'"{PACKAGE}[window]"', installer(root, prefix)
    return {"uv": f"uv tool install {wanted}", "pipx": f"pipx install --force {wanted}", "uvx": f"uvx --from {wanted} workroom-agent"}.get(by, "") \
        or (own_pip(f"install {wanted}") if by else "")


def start(root: Path = ROOT) -> list[str]:
    """What Python is given to start this copy. -P: no file of the folder it is started in is taken for a module."""
    main = root / "main.py"
    return [str(main)] if main.is_file() else ["-P", "-m", "sim_gui"]
