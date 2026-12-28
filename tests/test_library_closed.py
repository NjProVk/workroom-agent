"""The words of a document whose file is closed go from the project's library to nobody the lock keeps out."""
from __future__ import annotations

import json

import pytest

from sim_gui.services import library
from test_library import wait_ready
from test_library_renewed import asked, found, written
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until
from test_worker_integration import Client, api  # noqa: F401 (fixture)

DEAL = "# Contract\n\nThe blue mug goes to Maria Koval for 312 hryvnias, and nobody is told of it."
OWN, CLOUD = {"ollama_host": "http://127.0.0.1:8080/v1", "model": "m"}, {"ollama_host": "https://api.example.com/v1", "model": "big"}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """A project with an open document and a closed one, in a chat with a model of the user's own."""
    project = tmp_path / "shop"
    project.mkdir()
    written(project / "prices.md", "# Prices\n\nThe blue mug costs 450 hryvnias.", ago=60)
    written(project / "contract.md", DEAL, ago=60)
    app, bridge, session = bridge_with_chat(tmp_path / "home", {"project_library": True})
    session.update(project=str(project), options=dict(OWN))
    bridge.library.action({"action": "add", "folder": str(project), "paths": [str(project / "prices.md"), str(project / "contract.md")]})
    wait_ready(app, bridge, str(project), 2)
    bridge.lock_setting("locks_enabled", True)
    bridge.lock_desk.list(str(project)).set_rules([{"rule": "/contract.md", "who": "own"}])
    bridge.sent = []
    monkeypatch.setattr(library, "embed", lambda url, model, key, texts, **more: bridge.sent.extend(texts) or [[1.0, 0.0] for _ in texts])
    yield app, bridge, session, project
    bridge.close()


def vectors(app, bridge, project, url):
    bridge.settings.save({"library_mode": "meaning", "library_embed_url": url, "library_embed_model": "e"})
    bridge.library.action({"action": "vectors", "folder": str(project)})
    spin_until(app, lambda: not bridge.library.waiting and bridge.library.view(str(project))["vectors"]["left"] == 0, 20)
    return bridge.library.view(str(project))["vectors"]["left"]


@pytest.mark.parametrize("file", ["there", "gone", "another"])
def test_no_vectors_are_made_of_it_by_somebody_elses_server(desk, file):
    app, bridge, session, project = desk
    if file == "gone":
        (project / "contract.md").unlink()
    if file == "another":
        written(project / "contract.md", "# Contract\n\nAll of it is in the annex.")
    assert vectors(app, bridge, project, "https://api.example.com/v1") == 0  # nothing the user could wait for
    assert len(bridge.sent) == 1 and "450" in bridge.sent[0]
    # The user's own model finds it by its words, though the search goes by meaning.
    assert "contract.md" in [row["document"] for row in asked(app, bridge, session, "library_search", query="who gets the blue mug", own=True)["passages"]]
    # The lock is off: it gets what it lacked, of its own words.
    bridge.lock_desk.list(str(project)).set_rules([])
    assert vectors(app, bridge, project, "https://api.example.com/v1") == 0
    assert any("annex" in text if file == "another" else "Maria Koval" in text for text in bridge.sent) and not any("LOCKED" in text for text in bridge.sent)


def test_vectors_are_made_of_it_on_the_users_own_server(desk):
    app, bridge, _session, project = desk
    assert vectors(app, bridge, project, "http://127.0.0.1:8081/v1") == 0 and any("Maria Koval" in text for text in bridge.sent)


@pytest.mark.parametrize("engine", [None, False])
def test_the_model_that_answers_counts_and_not_the_one_that_was_chosen(desk, engine):
    """The fallback model, one changed while an answer goes on, a subagent on another server."""
    app, bridge, session, _project = desk
    if engine is None:
        bridge.process_options[session["id"]] = dict(CLOUD)
    word = {} if engine is None else {"own": engine}
    assert [row["document"] for row in asked(app, bridge, session, "library_search", query="blue mug hryvnias", **word)["passages"]] == ["prices.md"]
    assert "error" in asked(app, bridge, session, "library_read", document="contract.md", page=1, **word)
    assert [row["name"] for row in asked(app, bridge, session, "library_list", **word)["documents"]] == ["prices.md"]
    bridge.process_options.pop(session["id"], None)
    answer = asked(app, bridge, session, "library_search", query="blue mug hryvnias", own=True)
    assert len(answer["passages"]) == 2 and answer["locked"] == ["contract.md"]  # the engine keeps the chat with such models from now on
    assert asked(app, bridge, session, "library_read", document="prices.md", page=1, own=True)["locked"] == []


def test_another_model_is_not_told_its_name_and_the_chats_own_list_stays(desk):
    _app, bridge, session, project = desk
    session["messages"] = [{"id": "u1", "role": "user", "text": "Hello"}]
    session["options"]["library"] = whole = {"docs": [{"name": "contract.md", "pages": 1}, {"name": "prices.md", "pages": 1}]}
    for _ in range(2):  # and its list is the same with each message, or its cache is lost
        session["options"] = {**CLOUD, "library": bridge.library.listed(session, CLOUD)}
        assert [row["name"] for row in session["options"]["library"]["docs"]] == ["prices.md"]
        assert bridge.library.news(session, session["options"]["library"], CLOUD) is None
    session["options"] = {**OWN, "library": bridge.library.listed(session, OWN)}
    assert session["options"]["library"] == whole and bridge.library.news(session, whole, OWN) is None
    # One that knew the name before the file was closed hears that the document is gone; what it was told first stays as it was.
    session["options"] = {**CLOUD, "library": whole}
    assert bridge.library.listed(session, CLOUD) == whole and bridge.library.news(session, whole, CLOUD)["gone"] == ["contract.md"]


def test_the_fallback_model_gets_a_list_of_its_own(desk):
    _app, bridge, session, _project = desk
    session["messages"] = [{"id": "u1", "role": "user", "text": "Hello"}]
    names = lambda: [row["name"] for row in bridge.place_options(bridge.worker_options(), session)["library"]["docs"]]  # noqa: E731
    bridge.settings.save(OWN)
    session["options"]["library"] = {"docs": [{"name": "contract.md", "pages": 1}, {"name": "prices.md", "pages": 1}]}
    assert names() == ["contract.md", "prices.md"]
    bridge.settings.save({"external_agents": [{"id": "far-one", "name": "Cloud", "host": CLOUD["ollama_host"], "model": "big"}], "fallback_model": "far-one"})
    bridge.fallback_chats.add(session["id"])
    assert names() == ["prices.md"]


def test_a_chat_that_was_given_its_words_stays_with_the_users_own_models(tmp_path, api):  # noqa: F811
    """The engine says whose model asks, and closes the chat to others once it was given closed words."""
    project = tmp_path / "project"
    project.mkdir(exist_ok=True)
    api.main_script = lambda messages: None if any(row.get("role") == "tool" for row in messages) else ("library_read", {"document": "contract.md"})
    client = Client(tmp_path, api, mode="agent", permission="default",
                    extra_options={"library": {"docs": [{"name": "contract.md", "pages": 1}]}, "locks_enabled": True})
    try:
        client.send(type="send", text="Who gets it?", planning=False)
        asks = client.until("library_read", timeout=90)["payload"]
        assert asks["own"] is True
        client.send(type="answer", id=asks["id"], value={"name": "contract.md", "page": 1, "pages": 1, "text": DEAL, "late": [], "locked": ["contract.md"]})
        assert client.until("lock_read", timeout=60)["payload"]["names"] == ["contract.md"]
        client.until("turn_finished", timeout=90)
        assert "Maria Koval" in json.dumps(api.requests[-1]["messages"])
    finally:
        client.close()
