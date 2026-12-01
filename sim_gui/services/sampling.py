"""Generation parameters set in the app: the engine's own checks and request fields
(agent_sim/core/sampling.py). An empty field sends nothing, so the server's own default (or the
engine's) stays in effect. The app merges them into every model request (engine/model_gate.py),
so a change applies from the next request on, without restarting the chat's engine."""
from __future__ import annotations

from agent_sim.core.sampling import FIELDS, RESERVED, SERVER_NAMES, clean, extra, request_fields, server_defaults

__all__ = ["FIELDS", "RESERVED", "SERVER_NAMES", "clean", "extra", "request_fields", "server_defaults"]
