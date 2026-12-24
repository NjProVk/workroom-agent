"""Saved connections with real engines and two servers of our own: one plays a cloud, the other the user's model at home."""
from __future__ import annotations

import json
from pathlib import Path
import threading

import pytest

from sim_gui.lock_desk import LockedFiles
from test_connections import second_api  # noqa: F401 (fixture)
from test_qt_bridge import bridge_with_chat, spin_until
from test_worker_integration import api  # noqa: F401 (fixture)

BASE = {"mode": "agent", "use_mcp": False, "planning_enabled": False, "skills_enabled": False, "persistent_memory": False, "engine_ready": False,
        "loop_guard_enabled": False, "api_provider": "llamacpp", "model": "desktop-fixture", "permission_mode": "bypassPermissions"}


def at(server):
    return f"http://127.0.0.1:{server.server_port}/v1"


def said_to(server):
    return json.dumps(server.requests, ensure_ascii=False)


def test_a_closed_file_goes_to_the_model_at_home_and_never_to_the_cloud_that_answers(tmp_path, monkeypatch, api, second_api):  # noqa: F811
    monkeypatch.setenv("AGENT_SIM_HOME", str(tmp_path / "engine"))
    app, bridge, chat = bridge_with_chat(tmp_path, {**BASE, "ollama_host": at(api)})
    try:
        bridge.settings.save({"ollama_host": at(second_api), "model": "desktop-fixture"})
        cloud, home = (row["id"] for row in bridge.settings.values["connections"])
        bridge.settings.values.update(locks_enabled=True, locks_servers={f"127.0.0.1:{api.server_port}": "cloud"})
        project = Path(chat["project"])
        (project / "secret.txt").write_text("the word is PLUM-7741-xkcd-0042", encoding="utf-8")
        bridge.lock_desk.list(project).set_rules([{"rule": "secret.txt"}])
        gate = threading.Event()

        def script(messages):
            if any(message.get("role") == "tool" for message in messages):
                return None
            gate.wait(25)
            return "get_time", {}
        api.main_script = script
        bridge.pick_model({"id": chat["id"], "connection": cloud})
        bridge.send_message({"id": chat["id"], "text": "begin"})
        spin_until(app, lambda: api.requests and chat["status"] == "running", 90)
        bridge.pick_model({"id": chat["id"], "connection": home})
        with pytest.raises(LockedFiles):
            bridge.send_message({"id": chat["id"], "text": "here is a file", "attachments": ["secret.txt"]})
        gate.set()
        spin_until(app, lambda: chat["status"] == "idle", 90)
        assert "PLUM-7741" not in said_to(api) and not second_api.requests
        bridge.send_message({"id": chat["id"], "text": "here is a file", "attachments": ["secret.txt"]})
        spin_until(app, lambda: chat["status"] == "idle", 90)
        assert "PLUM-7741" in said_to(second_api) and "PLUM-7741" not in said_to(api) and chat["locks_read"] == ["secret.txt"]
        for go in (lambda: bridge.pick_model({"id": chat["id"], "connection": cloud}),
                   lambda: bridge.send_message({"id": chat["id"], "text": "on", "connection": cloud})):
            chat.pop("picked", None)
            bridge.settings.use_connection(cloud)
            with pytest.raises(ValueError, match="lockedChat"):
                go()
    finally:
        bridge.close()
