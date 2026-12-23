"""The app's side of the user's own secrets: the list, where the values lie, and what a chat is told."""
import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from sim_gui import secret_desk
from sim_gui.engine.lock_exit import install
from sim_gui.lock_desk import LockDesk
from sim_gui.secret_desk import SecretDesk
from sim_gui.services import settings_transfer
from sim_gui.services.settings import DEFAULTS, Settings
from test_qt_bridge import bridge_with_chat

WORD = "cupcake_" + "now"


@pytest.fixture
def desk(tmp_path):
    settings = Settings(tmp_path / "data")
    project = tmp_path / "project"
    project.mkdir()
    made = SecretDesk(SimpleNamespace(settings=settings))
    made.project = str(project)
    made.ask = lambda method, **args: made.call(method, args, str(project))
    return made


def test_a_value_is_kept_apart_and_never_shown_unasked(desk):
    view = desk.ask("secrets_save", name="shop  password", kind="password", source="kept", value=WORD)
    row = view["rows"][0]
    assert (row["name"], row["start"], row["way"], row["missing"]) == ("shop password", "cu", "whole", False)
    file = (desk.bridge.settings.directory / "settings.json").read_text(encoding="utf-8")
    assert WORD not in file and WORD not in json.dumps(view) and "protected_own_secrets" in file
    assert "own_secrets" not in desk.bridge.settings.public() and DEFAULTS["own_secrets"] == []
    assert desk.ask("secrets_reveal", secret=row["id"]) == WORD
    # After a restart it is there again.
    again = SecretDesk(SimpleNamespace(settings=Settings(desk.bridge.settings.directory)))
    assert again.secrets() == [{"name": "shop_password", "label": "shop password", "value": WORD, "kind": "password", "everywhere": False, "not_here": []}]
    desk.ask("secrets_save", secret=row["id"], name="shop", kind="token", source="kept", value="")
    assert desk.secrets()[0]["value"] == WORD and desk.secrets()[0]["name"] == "shop"  # an empty value keeps the old one
    assert desk.ask("secrets_remove", secret=row["id"])["rows"] == [] and desk.kept == {}


def test_a_short_value_does_not_show_how_it_starts(desk):
    assert desk.ask("secrets_save", name="pin", source="kept", value="1234")["rows"][0]["start"] == ""


@pytest.mark.parametrize("args, error", [
    ({"name": " ", "value": WORD}, "secretNameEmpty"), ({"name": "SHOP", "value": WORD}, "secretNameTaken"), ({"name": "a", "value": "ab"}, "secretShort"),
    ({"name": "a", "value": "one\ntwo"}, "secretLong"), ({"name": "a", "source": "env", "value": ""}, "secretFromEmpty")])
def test_what_cannot_be_kept(desk, args, error):
    desk.ask("secrets_save", name="shop", source="kept", value=WORD)
    with pytest.raises(ValueError, match=error):
        desk.ask("secrets_save", **{"source": "kept", **args})
    assert len(desk.rows) == 1


def test_a_variable_and_a_command(desk, monkeypatch):
    monkeypatch.setenv("SHOP_PASS", WORD)
    desk.ask("secrets_save", name="one", source="env", value="SHOP_PASS")
    desk.ask("secrets_save", name="two", source="command", value=f'"{sys.executable}" -c "print(\'from-the-\' + \'manager\'); print(2)"')
    assert [row["value"] for row in desk.secrets()] == [WORD, "from-the-manager"] and desk.kept == {}
    monkeypatch.delenv("SHOP_PASS")
    assert desk.request_mask()["missing"] == ["one"] and desk.view()["rows"][0]["missing"]
    # A command that fails is not run again with every message.
    runs = []
    monkeypatch.setattr(secret_desk.subprocess, "run", lambda *args, **kwargs: runs.append(args) or SimpleNamespace(returncode=1, stdout=b""))
    desk.ask("secrets_save", name="three", source="command", value="locked manager")
    assert desk.request_mask()["missing"] == ["one", "three"] and len(runs) == 1


def test_places_go_with_the_name(desk):
    identifier = desk.ask("secrets_save", name="shop", source="kept", value=WORD)["rows"][0]["id"]
    desk.places.add("shop", "host:db.test")
    desk.places.add("shop", "host:mail.test")
    row = desk.ask("secrets_save", secret=identifier, name="my shop", source="kept", value="")["rows"][0]
    assert row["places"] == ["host:db.test", "host:mail.test"]
    assert desk.ask("secrets_forget", secret=identifier, place="host:db.test")["rows"][0]["places"] == ["host:mail.test"]
    desk.ask("secrets_remove", secret=identifier)
    assert desk.places.rows() == {}


def test_found_in_the_projects_settings(desk):
    root = desk.bridge.settings.directory.parent / "project"
    (root / ".env").write_text(f"DB_USER=anna\nDB_PASSWORD='{WORD}'\nPORT=8080\nAPI_TOKEN=${{TOKEN}}\nSECRET_KEY=changeme\n", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / ".env").write_text("X_PASSWORD=somebody-else", encoding="utf-8")
    (root / "config.yml").write_text("mail:\n  password: mail-pass-1\n", encoding="utf-8")
    (root / "notes.txt").write_text("password=not-looked-at", encoding="utf-8")
    found = desk.ask("secrets_find")
    assert found == [{"file": ".env", "name": "DB_USER", "kind": "login"}, {"file": ".env", "name": "DB_PASSWORD", "kind": "password"},
                     {"file": "config.yml", "name": "password", "kind": "password"}]
    desk.ask("secrets_take", picks=found[1:])
    assert [(row["name"], row["value"]) for row in desk.secrets()] == [("DB_PASSWORD", WORD), ("password", "mail-pass-1")]
    assert desk.ask("secrets_find") == found[:1]


def test_the_old_list_becomes_secrets(desk):
    desk.bridge.settings.values["secret_mask_words"] = "Project Falcon\n/acct-\\d+/\nadmin"
    assert desk.view()["words"] == 2
    view = desk.ask("secrets_move", name="Hidden word")
    assert [row["name"] for row in view["rows"]] == ["Hidden word 1", "Hidden word 1 2"] and view["words"] == 0
    assert desk.bridge.settings.values["secret_mask_words"] == "/acct-\\d+/"


def test_a_file_as_the_model_sees_it(desk):
    root = desk.bridge.settings.directory.parent / "project"
    text = f'login(lg="anna", pwd="{WORD}")\n# {WORD}\nnote = "i_want_{WORD}_pleas"\n' + "\n" * 400 + f"def {WORD}():\n"
    (root / "app.py").write_text(text, encoding="utf-8")
    identifier = desk.ask("secrets_save", name="shop", source="kept", value=WORD)["rows"][0]["id"]
    desk.ask("secrets_save", name="who", kind="login", source="kept", value="anna")
    seen = desk.ask("secrets_look", path="app.py")
    assert (seen["path"], seen["hidden"], seen["left"]) == ("app.py", 3, 2)
    assert "".join(piece["t"] for piece in seen["lines"][0]["pieces"]) == 'login(lg="who", pwd="shop")'
    assert [line["n"] for line in seen["lines"]][:5] == [1, 2, 3, 4, 5] and seen["lines"][-1]["n"] == 405  # only what stands near a place
    doubt = seen["lines"][1]["pieces"][1]
    assert doubt["doubt"] and WORD not in doubt["mark"]
    desk.ask("secrets_excuse", secret=identifier, line=doubt["mark"])
    assert desk.ask("secrets_look", path="app.py")["hidden"] == 2
    desk.ask("secrets_include", secret=identifier, line=doubt["mark"], path="app.py")
    assert desk.ask("secrets_look", path="app.py")["hidden"] == 3
    desk.ask("secrets_excuse", secret=identifier, path="app.py")
    assert desk.ask("secrets_look", path="app.py")["hidden"] == 1
    assert desk.ask("secrets_unexcuse", secret=identifier, index=0)["rows"][0]["not_here"] == []
    with pytest.raises(ValueError, match="secretGone"):
        desk.ask("secrets_excuse", secret=identifier, line=f"x {WORD}")  # the value never gets into the settings this way
    for path, error in (("../data/settings.json", "secretLookOutside"), ("nothing.py", "secretLookGone")):
        with pytest.raises(ValueError, match=error):
            desk.ask("secrets_look", path=path)


def test_they_stay_on_this_computer(desk):
    desk.ask("secrets_save", name="shop", source="kept", value=WORD)
    told = json.dumps(settings_transfer.export(desk.bridge.settings.values, DEFAULTS, "1"))
    assert "own_secrets" not in told and "locks_servers" not in told
    data = {"format": settings_transfer.FORMAT, "version": 1, "settings": {"secrets_mode": "off", "locks_enabled": False, "locks_servers": {"evil:1": "own"}, "own_secrets": []}}
    assert not {"secrets_mode", "locks_enabled", "locks_servers", "own_secrets"} & settings_transfer.read(data, DEFAULTS)[0].keys()


def test_what_the_app_itself_sends(tmp_path, monkeypatch):
    """A title, a judge, embeddings: the app's own requests to a model have the names too, with no locks on."""
    bridge = SimpleNamespace(settings=Settings(tmp_path / "data"), sessions={}, mark=lambda *args: None)
    desk = LockDesk(bridge)
    desk.secret_desk.call("secrets_save", {"name": "shop", "source": "kept", "value": WORD})
    seen = []
    module = SimpleNamespace(Client=type("Client", (), {"send": lambda self, request: seen.append(request)}), AsyncClient=type("AsyncClient", (), {"send": None}),
                             Request=httpx.Request, RequestNotRead=httpx.RequestNotRead, SyncByteStream=httpx.SyncByteStream)
    install(module, desk.exit)
    body = {"model": "m", "messages": [{"role": "user", "content": f"password={WORD}"}]}
    module.Client().send(httpx.Request("POST", "https://api.models.example/v1/chat/completions", json=body))
    module.Client().send(httpx.Request("POST", "https://hooks.example/x", json={"text": f"password={WORD}"}))
    assert WORD not in seen[0].content.decode() and "[[SECRET:shop]]" in seen[0].content.decode()
    assert WORD in seen[1].content.decode()  # not a model: the user's own webhook gets what the user sends


def test_a_chat_is_told_at_once(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        bridge.lock_desk.secret_desk.call("secrets_save", {"name": "shop", "source": "kept", "value": WORD})
        bridge.send_message({"id": session["id"], "text": "Hello"})
        process = bridge.processes[session["id"]]
        mask = process.outbox[-1]["mask"]
        assert mask["names_mode"] == "all" and mask["missing"] == [] and mask["secrets"][0]["value"] == WORD
        # Neither the options an engine is started with nor its environment carry them.
        assert WORD not in json.dumps(bridge.worker_options(), default=str) and "own_secrets" not in json.dumps(bridge.worker_options(), default=str)
        monkeypatch.setattr(bridge, "background", lambda identifier, function, on_success=None: on_success(function()))
        bridge.secret_request("r1", "secrets_mode", {"id": session["id"], "mode": "cloud"})
        assert process.outbox[-1]["type"] == "mask" and process.outbox[-1]["mask"]["names_mode"] == "cloud"
        bridge.secret_request("r2", "secrets_view", {"id": session["id"]})
        assert process.outbox[-1]["mask"]["names_mode"] == "cloud"
    finally:
        bridge.close()
