"""The environment of a program started for the user or the agent. It loads nothing: the app's own process needs it too."""
from __future__ import annotations

import re
from typing import Dict

SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD", re.IGNORECASE)


def without_secrets(environment) -> Dict[str, str]:
    """The environment without the engine's own credentials (AGENT_SIM_API_KEY and the like):
    a command the agent runs never needs them, and printing the environment would show them."""
    return {name: value for name, value in environment.items()
            if not (name.upper().startswith("AGENT_SIM_") and SECRET_NAME.search(name))}
