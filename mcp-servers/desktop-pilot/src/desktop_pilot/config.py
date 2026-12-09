"""Runtime settings (environment variables ``DESKTOP_PILOT_*`` and CLI flags)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from typing import Any


def _env(name: str, default: Any, cast: type) -> Any:
    raw = os.environ.get(f"DESKTOP_PILOT_{name}")
    if raw is None or raw == "":
        return default
    if cast is bool:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    try:
        return cast(raw)
    except (TypeError, ValueError):
        return default


@dataclass
class Settings:
    # --- observation -------------------------------------------------------------------------
    #: Default limits for images sent to the model. 1568 px / 1.15 MP is what common vision
    #: models take in without resizing on their side, so our coordinate mapping stays exact.
    max_image_edge: int = 1568
    max_image_pixels: int = 1_150_000
    image_format: str = "auto"  # auto | png | jpeg
    jpeg_quality: int = 85
    #: PNG larger than this (bytes) is re-encoded as JPEG when image_format == auto.
    png_max_bytes: int = 1_200_000
    observation_history: int = 200
    image_history: int = 12

    # --- verification --------------------------------------------------------------------------
    verify_by_default: bool = True
    settle_timeout_ms: int = 1500
    settle_quiet_ms: int = 150
    diff_threshold: int = 24  # per-channel intensity difference counted as "changed"
    diff_min_pixels: int = 12  # changed pixels (on the reduced diff image) below this are noise

    # --- input ---------------------------------------------------------------------------------
    type_chunk_chars: int = 16
    type_char_delay_ms: int = 4
    double_click_interval_ms: int = 0  # 0 = take half of the OS double-click time
    max_hold_seconds: float = 60.0
    user_interrupt: bool = True
    user_interrupt_px: int = 12
    clipboard_restore_delay_ms: int = 400

    # --- safety --------------------------------------------------------------------------------
    estop_hotkey: str = "ctrl+alt+end"
    enable_hotkey: bool = True
    allow_agent_resume: bool = False
    #: Process ids (comma-separated) whose windows are never operated: the program that runs the
    #: agent passes its own, so that the agent cannot press "Allow" on its approval cards or
    #: change its settings. Reading them (screenshots) stays possible.
    protected_pids: str = ""

    # --- limits --------------------------------------------------------------------------------
    max_sequence_steps: int = 30
    max_wait_ms: int = 120_000
    max_text_chars: int = 20_000
    uia_timeout_ms: int = 5000

    # --- diagnostics ---------------------------------------------------------------------------
    log_level: str = "INFO"
    log_file: str | None = None
    #: Debug only: if set, every screenshot is ALSO written to this directory. Off by default
    #: because screenshots may contain private data.
    debug_save_dir: str | None = None

    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "Settings":
        s = cls()
        for f in fields(cls):
            if f.name == "extra":
                continue
            current = getattr(s, f.name)
            cast: type = type(current) if current is not None else str
            setattr(s, f.name, _env(f.name.upper(), current, cast))
        return s

    def public(self) -> dict[str, Any]:
        return {
            "max_image_edge": self.max_image_edge,
            "max_image_pixels": self.max_image_pixels,
            "estop_hotkey": self.estop_hotkey if self.enable_hotkey else None,
            "verify_by_default": self.verify_by_default,
            "max_hold_seconds": self.max_hold_seconds,
            "user_interrupt": self.user_interrupt,
        }
