"""The environment of a program started for the user or the agent. It loads nothing: the app's own process needs it too."""
from __future__ import annotations

import os
import re
from typing import Dict

SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD", re.IGNORECASE)
PATH_ONLY = "NoDefaultCurrentDirectoryInExePath"
_ours: set = set()


def programs_from_path_only() -> None:
    """The engine works in the user's project, and Windows looks for a program named without its folder in the current one
    first: a git.exe or an npx.cmd lying in the project would be run at the start of a chat. This is for what the engine
    calls by itself. What the user or the agent starts finds programs as in the user's own terminal (without_secrets)."""
    if os.name == "nt" and PATH_ONLY not in os.environ:
        os.environ[PATH_ONLY] = "1"
        _ours.add(PATH_ONLY.upper())


def without_secrets(environment) -> Dict[str, str]:
    """The environment without the engine's own credentials (AGENT_SIM_API_KEY and the like):
    a command the agent runs never needs them, and printing the environment would show them."""
    return {name: value for name, value in environment.items()
            if not (name.upper().startswith("AGENT_SIM_") and SECRET_NAME.search(name)) and name.upper() not in _ours}
