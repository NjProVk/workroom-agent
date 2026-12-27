"""The card of an approval has the whole change of a file, as the real engine sends it."""
from __future__ import annotations

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE
from test_worker_integration import Client, api  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def test_a_long_new_file_is_read_to_its_end_before_it_is_approved(tmp_path, api):  # noqa: F811
    text = "\n".join(f"row {n}: the price of a cup of tea, in hryvnias" for n in range(600)) + "\n"
    api.main_script = lambda messages: None if any(message.get("role") == "tool" for message in messages) else ("write_file", {"path": "prices.txt", "content": text})
    client = Client(tmp_path, api, mode="agent", permission="default")
    try:
        client.send(type="send", text="Write the prices", planning=False)
        question = client.until("question", timeout=90)["payload"]
        lines = question["view"]["diff"]
        assert lines[0].startswith("@@ -0,0 ") and lines[1] == "+row 0: the price of a cup of tea, in hryvnias" and lines[-1].startswith("+row 599:") and len(lines) == 601
        client.send(type="answer", id=question["id"], value="y")
        client.until("turn_finished", timeout=90)
    finally:
        client.close()
