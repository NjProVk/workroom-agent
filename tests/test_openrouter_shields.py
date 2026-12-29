"""What the companies behind a model on OpenRouter do with a request: the shields in the table of Settings (openrouter_privacy.py,
provider_picker.js), and the rule "only those who keep nothing", which goes with every request of the app's, whoever asks."""
from __future__ import annotations

import gzip
import json
from pathlib import Path
import time
from types import SimpleNamespace as Values

import httpx
import pytest

from agent_sim.core import sampling
from sim_gui.bridge import OVERRIDABLE
from sim_gui.engine import model_gate
from sim_gui.services import connections, external_models, openrouter_privacy, refusals, settings_transfer
from sim_gui.services.settings import PROFILE_KEYS, Settings
from test_qt_bridge import bridge_with_chat, spin_until

ROOT = Path(__file__).resolve().parents[1]
ROUTER = "https://openrouter.ai/api/v1"
OWN = {"ollama_host": ROUTER, "api_provider": "openrouter", "model": "a/one", "openrouter_order": ["z-ai"], "openrouter_fallbacks": False, "openrouter_zdr": True}


# The rule goes with the request ------------------------------------------------------------------------------------------
def test_the_rule_is_a_word_of_the_request_and_off_by_itself(tmp_path):
    from agent_sim.core.config import openrouter_provider
    assert external_models.openrouter_routing({"openrouter_zdr": True}) == {"zdr": True} == openrouter_provider(Values(openrouter_zdr=True))
    chosen = {"openrouter_order": ["z-ai"], "openrouter_fallbacks": False, "openrouter_sort": "price", "openrouter_zdr": True}
    assert external_models.openrouter_routing(chosen) == {"order": ["z-ai"], "allow_fallbacks": False, "sort": "price", "zdr": True} == openrouter_provider(Values(**chosen))
    assert "zdr" not in external_models.openrouter_routing({"openrouter_zdr": False}) and openrouter_provider(Values()) == {}
    settings = Settings(tmp_path / "data")
    assert settings.values["openrouter_zdr"] is False
    assert settings.save({"openrouter_zdr": True})["openrouter_zdr"] is True
    with pytest.raises(ValueError):
        settings.save({"openrouter_zdr": "yes"})
    assert "openrouter_zdr" in PROFILE_KEYS and "openrouter_zdr" in OVERRIDABLE and "openrouter_zdr" in connections.KEYS


def test_an_other_model_has_the_rule_of_its_own(tmp_path):
    settings = Settings(tmp_path / "data")
    row = {"id": "one", "name": "One", "host": ROUTER, "model": "a/one", "api_provider": "openrouter"}
    kept = settings.save({"external_agents": [{**row, "openrouter_zdr": True}, {**row, "id": "two", "name": "Two"}]})["external_agents"]
    assert [one["openrouter_zdr"] for one in kept] == [True, False]
    assert external_models.as_chat_model(kept[0])["openrouter_zdr"] is True and external_models.as_chat_model(kept[1])["openrouter_zdr"] is False


def test_another_model_in_the_chat_leaves_the_companies_and_keeps_the_rule(tmp_path):
    _app, bridge, session = bridge_with_chat(tmp_path, OWN)
    try:
        same, other = (bridge.chosen_options(session, {"model": model}) for model in ("a/one", "b/two"))
        assert same["openrouter_order"] == ["z-ai"] and same["openrouter_zdr"] is True
        assert other["openrouter_order"] == [] and other["openrouter_fallbacks"] is True and other["openrouter_zdr"] is True
    finally:
        bridge.close()


def test_the_rule_stays_when_the_address_is_another_servers(tmp_path):
    settings = Settings(tmp_path / "data")
    settings.save(OWN)
    settings.save({"ollama_host": "http://127.0.0.1:8080/v1"})
    assert settings.values["openrouter_order"] == [] and settings.values["openrouter_zdr"] is True


def test_what_the_app_asks_by_itself_goes_by_the_same_choice(tmp_path):
    """The watchers, the shown actions, the learning and the notes ask the model outside of a chat's engine: they went to OpenRouter
    without the companies chosen in Settings."""
    _app, bridge, session = bridge_with_chat(tmp_path, OWN)
    try:
        asked = {"a watcher": bridge.watchers.steps.model({"model": "", "connection": ""})[0], "a shown action": bridge.shown.model()[0],
                 "the notes": bridge.memory.model(session, {})[0]}
        whole = {"order": ["z-ai"], "allow_fallbacks": False, "zdr": True}
        assert {who: external_models.openrouter_routing(profile) for who, profile in asked.items()} == dict.fromkeys(asked, whole)
        # Another model is served by other companies: of the choice only the rule goes with it.
        other = bridge.watchers.steps.model({"model": "b/two", "connection": ""})[0]
        assert other["model"] == "b/two" and external_models.openrouter_routing(other) == {"zdr": True}
    finally:
        bridge.close()


def test_the_library_asks_for_vectors_by_the_same_rule(tmp_path, monkeypatch):
    """A search by meaning sends the words of the project's documents to whoever makes the vectors: at OpenRouter that is a company too."""
    sent = []
    monkeypatch.setattr(httpx, "post", lambda _url, json, **_more: sent.append(json) or httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]}))
    _app, bridge, _session = bridge_with_chat(tmp_path, {**OWN, "project_library": True, "library_mode": "both", "library_embed_url": ROUTER, "library_embed_model": "a/embed"})
    try:
        def asked(**values):
            bridge.settings.values.update(values)
            bridge.library.embed(bridge.library.embedder(), ["a refund"])
            return sent[-1].get("provider")
        assert asked() == {"zdr": True} and sent[-1]["model"] == "a/embed" and sent[-1]["input"] == ["a refund"]
        assert asked(library_embed_url="http://127.0.0.1:8081/v1") is None  # no other server knows the word
        # The chats go on with another server: the connection to OpenRouter that is kept has its say.
        kept = {"id": "router", "name": "Router", "values": {"ollama_host": ROUTER, "openrouter_zdr": True}}
        assert asked(library_embed_url=ROUTER, ollama_host="http://127.0.0.1:8080/v1", openrouter_zdr=False, connections=[kept]) == {"zdr": True}
        assert asked(connections=[{**kept, "values": {**kept["values"], "openrouter_zdr": False}}]) is None
        assert asked(external_agents=[{"id": "x", "host": ROUTER, "openrouter_zdr": True}]) == {"zdr": True}
    finally:
        bridge.close()


def test_the_users_own_fields_leave_the_rule_in_its_place(monkeypatch):
    """Own parameters of a request ({"provider": {"only": [...]}}) go over the choice in Settings word by word, and not over all of it."""
    own, chosen = {"provider": {"only": ["azure"]}, "top_k": 7}, {"order": ["z-ai"], "zdr": True}
    monkeypatch.setattr(model_gate, "OVERRIDES", own)
    request = httpx.Request("POST", ROUTER + "/chat/completions", json={"model": "a/one", "messages": [], "provider": chosen})
    _request, body = model_gate.with_overrides(httpx, request, json.loads(request.content))
    assert body["provider"] == {**chosen, "only": ["azure"]} and body["top_k"] == 7 and json.loads(_request.content) == body
    # The console, with the same line in its config.ini.
    written = Values(sampling_extra=json.dumps(own))
    assert sampling.for_agent(written, {"provider": chosen})["extra_body"]["provider"] == {**chosen, "only": ["azure"]}
    assert sampling.for_agent(Values(sampling_extra=json.dumps({"provider": {"zdr": False}})), {"provider": chosen})["extra_body"]["provider"]["zdr"] is False  # said in so many words


def test_a_file_of_settings_says_that_it_brings_the_rule():
    row = next(one for one in settings_transfer.ASKED if "ollama_host" in one.settings)
    assert "openrouter_zdr" in row.settings


@pytest.mark.parametrize("text", ["Error code: 404 - {'error': {'message': 'No endpoints found matching your data policy (Zero data retention). Configure: https://openrouter.ai/settings/privacy', 'code': 404}}",
                                  "Error code: 404 - {'error': {'message': 'No allowed providers are available for the selected model with zero data retention', 'code': 404}}"])
def test_nobody_left_to_ask_is_no_missing_model(tmp_path, text):
    """The chat says that the rule leaves no company; no card comes that the server has no such model."""
    gone = "Error code: 404 - {'error': {'message': 'No endpoints found for a/one.', 'code': 404}}"
    assert refusals.block_of(text)["key"] == "modelNoCompany" and refusals.key_of(gone) == "modelUnknown"
    _app, bridge, session = bridge_with_chat(tmp_path, OWN)
    try:
        assert bridge.server_wait.refused(session, gone) is True and session.pop("server")["state"] == "model"
        assert bridge.server_wait.refused(session, text) is False and "server" not in session
    finally:
        bridge.close()


def test_the_refusal_names_both_places_a_rule_may_stand_in():
    """OpenRouter says the same when the rule is not the app's, but one of the account's privacy settings there."""
    theirs = "Error code: 404 - {'error': {'message': 'No endpoints found matching your data policy (Paid model training). Configure: https://openrouter.ai/settings/privacy', 'code': 404}}"
    assert refusals.key_of(theirs) == "modelNoCompany"
    for folder, key in (("sim_gui/frontend/locales", "modelNoCompany"), ("agent_sim/locales", "refused.companies")):
        for path in sorted((ROOT / folder).glob("*.json")):
            assert "openrouter.ai" in json.loads(path.read_text(encoding="utf-8"))[key], path


def test_the_fallback_does_not_lift_the_rule_of_the_chat(tmp_path):
    spare = {"id": "spare", "name": "Spare", "host": ROUTER, "model": "c/three", "api_provider": "openrouter"}
    _app, bridge, session = bridge_with_chat(tmp_path, {**OWN, "external_agents": [spare], "external_agents_enabled": True, "fallback_model": "spare"})
    try:
        bridge.fallback_chats.add(session["id"])
        current = bridge.options_now(session)
        assert current["model"] == "c/three" and current["openrouter_order"] == [] and current["openrouter_zdr"] is True
    finally:
        bridge.close()


# The lists -------------------------------------------------------------------------------------------------------------------
def policy(slug, name, days=None, provisional=False, moderates=False, country="US", **said):
    return {"slug": slug, "name": name, "displayName": name + " Inc", "headquarters": country, "isProvisional": provisional, "moderationRequired": moderates,
            "dataPolicy": {"training": False, "retainsPrompts": False, "safetyRetention": False, "privacyPolicyURL": f"https://{slug}.example/privacy", **said,
                           **({"retentionDays": days} if days else {})}}


PLAYED = {
    "/v1/endpoints/zdr": [{"model_id": "a/one", "tag": "calm/fp8", "safety_retention": False}, {"model_id": "a/one", "tag": "guard", "safety_retention": True},
                          {"model_id": "b/two", "tag": "keeper", "safety_retention": False}],
    "/v1/providers": [{"slug": slug, "name": slug.title(), "headquarters": "DE", "privacy_policy_url": f"https://{slug}.example/official"} for slug in ("calm", "guard", "keeper", "learner", "new")],
    "/frontend/v1/all-providers": [policy("calm", "Calm"), policy("guard", "Guard", moderates=True, safetyRetention=True), policy("keeper", "Keeper", 30, retainsPrompts=True, country="CN"),
                                   policy("learner", "Learner", retainsPrompts=True, training=True), policy("new", "New", provisional=True, retainsPrompts=True)]}
TAGS = ["calm/fp8", "guard", "keeper", "learner/us", "new", "nobody"]


@pytest.fixture
def router(monkeypatch):
    """OpenRouter as it answers: which lists it gives, and what was asked of it."""
    played = {"lists": dict(PLAYED), "asked": []}

    def asked(path, _timeout):
        played["asked"].append(path)
        rows = played["lists"].get(path)
        if rows is None:
            raise OSError("HTTP 404")
        return rows
    monkeypatch.setattr(openrouter_privacy, "_asked", asked)
    monkeypatch.setattr(openrouter_privacy, "_kept", {})
    return played


def test_a_shield_says_what_the_offer_does_with_a_request(router):
    found = openrouter_privacy.rules("a/one", TAGS)
    assert found["ok"] and {tag: row["state"] for tag, row in found["offers"].items()} == {
        "calm/fp8": "none", "guard": "safety", "keeper": "keeps", "learner/us": "trains", "new": "unsure", "nobody": "unsure"}
    assert found["offers"]["keeper"] == {"state": "keeps", "title": "Keeper Inc", "country": "CN", "link": "https://keeper.example/privacy", "trains": False, "moderates": False, "days": 30}
    assert found["offers"]["learner/us"]["trains"] is True and "days" not in found["offers"]["learner/us"] and found["offers"]["guard"]["moderates"] is True
    # Of a company OpenRouter is not sure of yet nothing is told but where it is.
    assert found["offers"]["new"] == {"state": "unsure", "title": "New Inc", "country": "US", "link": "https://new.example/privacy"}
    # The same company, another model: this offer is in the list.
    assert openrouter_privacy.rules("b/two", ["keeper"])["offers"]["keeper"]["state"] == "none"
    assert len(router["asked"]) == 3  # one question for each list, whatever the model


def test_without_the_table_of_the_site_the_shields_stand_on_the_official_list(router):
    router["lists"].pop("/frontend/v1/all-providers")
    found = openrouter_privacy.rules("a/one", TAGS)["offers"]
    assert [found[tag]["state"] for tag in TAGS] == ["none", "safety", "unsure", "unsure", "unsure", "unsure"]
    assert found["keeper"] == {"state": "unsure", "title": "Keeper", "country": "DE", "link": "https://keeper.example/official"}


def test_without_the_official_list_there_are_no_shields(router):
    router["lists"].pop("/v1/endpoints/zdr")
    assert openrouter_privacy.rules("a/one", TAGS) == {"ok": False, "offers": {}}


def test_a_list_serves_for_an_hour_and_the_last_one_when_openrouter_is_away(router, monkeypatch):
    openrouter_privacy.rules("a/one", TAGS)
    now = time.time()
    monkeypatch.setattr(openrouter_privacy.time, "time", lambda: now + 1800)
    openrouter_privacy.rules("a/one", TAGS)
    assert len(router["asked"]) == 3
    router["lists"].clear()
    monkeypatch.setattr(openrouter_privacy.time, "time", lambda: now + 7200)
    assert openrouter_privacy.rules("a/one", ["calm/fp8"])["offers"]["calm/fp8"]["state"] == "none" and len(router["asked"]) == 6
    monkeypatch.setattr(openrouter_privacy.time, "time", lambda: now + 2 * 86400)
    assert openrouter_privacy.rules("a/one", ["calm/fp8"])["ok"] is False


def test_odd_lists_break_nothing(router):
    router["lists"]["/frontend/v1/all-providers"] = [{"slug": "keeper"}, {"slug": "calm", "dataPolicy": {"retentionDays": "many", "privacyPolicyURL": "javascript:alert(1)"}, "headquarters": ["US"]}]
    router["lists"]["/v1/providers"] = [{"slug": None}]
    found = openrouter_privacy.rules("a/one", ["calm/fp8", "keeper"])["offers"]
    assert found["calm/fp8"] == {"state": "none", "title": "", "country": "", "link": "", "trains": False, "moderates": False} and found["keeper"]["state"] == "unsure"


class Answer:
    """An answer of a web server, packed or not."""

    def __init__(self, data, packed):
        raw = json.dumps(data).encode()
        self.raw, self.headers = gzip.compress(raw) if packed else raw, {"Content-Encoding": "gzip"} if packed else {}

    def read(self, _most):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        return False


@pytest.mark.parametrize("packed", [True, False])
def test_the_lists_are_asked_for_without_a_key(monkeypatch, packed):
    seen, told = [], []
    monkeypatch.setattr(openrouter_privacy.providers.KEYED, "open", lambda request, timeout: seen.append(request) or Answer({"data": [{"slug": "a"}, 5]}, packed))
    monkeypatch.setattr(openrouter_privacy.app_requests, "told", told.append)
    assert openrouter_privacy._asked("/v1/providers", 5) == [{"slug": "a"}]
    assert seen[0].full_url == "https://openrouter.ai/api/v1/providers" == told[0]
    assert {name.lower() for name in seen[0].headers} == {"accept", "accept-encoding", "user-agent"}  # nothing of the user's goes along


def test_the_page_asks_for_the_offers_it_shows(tmp_path, router):
    app, bridge, _session = bridge_with_chat(tmp_path)
    heard = {}
    bridge.response.connect(lambda raw: heard.update({json.loads(raw)["id"]: json.loads(raw)}))
    try:
        bridge.request(json.dumps({"id": "p", "method": "openrouter_privacy", "args": {"model": "a/one", "tags": ["guard", 7]}}))
        spin_until(app, lambda: "p" in heard)
        assert heard["p"]["result"]["ok"] and list(heard["p"]["result"]["offers"]) == ["guard"]
    finally:
        bridge.close()

