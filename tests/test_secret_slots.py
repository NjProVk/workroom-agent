"""On Linux and macOS secrets live in the system keyring. Every secret has a slot of its own there: a
key saved for another model, a search service or a profile never lands in the main key's slot."""
from __future__ import annotations

import pytest

from sim_gui.services import secrets


class FakeKeyring:
    def __init__(self):
        self.slots = {}

    def set_password(self, service, name, value):
        self.slots[(service, name)] = value

    def get_password(self, service, name):
        return self.slots.get((service, name))

    def delete_password(self, service, name):
        self.slots.pop((service, name), None)


@pytest.fixture
def keyring(monkeypatch):
    store = FakeKeyring()
    monkeypatch.setattr(secrets.os, "name", "posix")
    monkeypatch.setattr(secrets, "_keyring", lambda: store)
    return store


def test_secrets_without_a_name_never_share_the_main_keys_slot(keyring):
    main = secrets.protect("sk-main", secrets.KEYRING_USER)
    other = secrets.protect("sk-other-model")
    search = secrets.protect("search-key")
    assert main == "keyring:"  # the main key keeps its old marker
    assert len({main, other, search}) == 3
    assert [secrets.unprotect(value) for value in (main, other, search)] == ["sk-main", "sk-other-model", "search-key"]
    secrets.forget_key(other)  # forgetting another model's key leaves the main one
    assert secrets.unprotect(main) == "sk-main" and secrets.unprotect(other) == ""


def test_a_profile_takes_its_own_copy_and_gives_it_back(keyring):
    main = secrets.protect("sk-first", secrets.KEYRING_USER)
    profile = secrets.protect(secrets.unprotect(main))  # what saving a profile does
    main = secrets.protect("sk-second", secrets.KEYRING_USER)  # the user types another key
    # Switching back to the profile: its key is read before the main slot is forgotten.
    key = secrets.unprotect(profile)
    secrets.forget_key(main)
    main = secrets.protect(key, secrets.KEYRING_USER)
    assert secrets.unprotect(main) == "sk-first" and secrets.unprotect(profile) == "sk-first"


def test_the_page_is_told_where_keys_are_kept(monkeypatch, tmp_path):
    from sim_gui.services import settings as settings_module
    with monkeypatch.context() as patch:  # Linux or macOS, with a keyring and without one
        patch.setattr(secrets.os, "name", "posix")
        patch.setattr(secrets, "_keyring", lambda: FakeKeyring())
        assert secrets.storage() == "keyring"
        patch.setattr(secrets, "_keyring", lambda: None)
        assert secrets.storage() == "file"
        plain = secrets.protect("sk-saved-without-a-keyring")
    assert plain.startswith("plain:")
    settings = settings_module.Settings(tmp_path / "data")
    monkeypatch.setattr(settings_module, "storage", lambda: "keyring")
    assert settings.public()["key_storage"] == "keyring"
    # A key saved without a keyring stays in settings.json once a keyring is there, until it is
    # entered again: the page still says where it is.
    settings.values["protected_key"] = plain
    assert settings.public()["key_storage"] == "file"
