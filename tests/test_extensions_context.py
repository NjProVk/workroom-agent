"""Extensions (the user's blocks) and their manifests; the bundled examples and docs."""
from __future__ import annotations

import json

import pytest

from sim_gui.services import extensions
from sim_gui.services.settings import Settings


def write(folder, manifest, code="AgentSim.onData(() => {});", css=None):
    folder.mkdir(parents=True)
    (folder / "extension.json").write_text(manifest if isinstance(manifest, str) else json.dumps(manifest), encoding="utf-8")
    if code is not None:
        (folder / "block.js").write_text(code, encoding="utf-8")
    if css is not None:
        (folder / "block.css").write_text(css, encoding="utf-8")


def test_extensions_are_listed_with_their_manifest_and_errors(tmp_path):
    root = extensions.folder_of(tmp_path)
    write(root / "good-one", {"name": "Good", "data": ["context", "stats", "context"], "height": 5000}, css=".a{}")
    write(root / "no-code", {"name": "No code"}, code=None)
    write(root / "bad-data", {"name": "Bad", "data": ["secrets"]})
    write(root / "bad-json", "{nope")
    write(root / "BadName", {"name": "Upper"})
    rows = {row["id"]: row for row in extensions.list_extensions(tmp_path, ["good-one", "bad-data"])}
    good = rows["good-one"]
    assert good["name"] == "Good" and good["data"] == ["context", "stats"] and good["height"] == 1200 and good["places"] == ["activity"]
    assert good["enabled"] and good["code"].startswith("AgentSim") and good["css"] == ".a{}"
    assert "block.js is missing" in rows["no-code"]["error"]
    assert "unknown data: secrets" in rows["bad-data"]["error"] and "code" not in rows["bad-data"]
    assert "not valid JSON" in rows["bad-json"]["error"]
    assert "lowercase" in rows["BadName"]["error"]
    # Code is only handed out for blocks that are switched on.
    assert "code" not in {row["id"]: row for row in extensions.list_extensions(tmp_path, [])}["good-one"]
    # Without a folder of the user's only the app's own extensions are listed.
    assert [row["id"] for row in extensions.list_extensions(tmp_path / "nothing", [])] == extensions.builtin_ids()


def test_an_extension_may_take_several_places(tmp_path):
    root = extensions.folder_of(tmp_path)
    write(root / "both", {"name": "Both", "place": ["composer", "tab", "composer"]})
    write(root / "nowhere", {"name": "Nowhere", "place": ["chat-message"]})
    write(root / "empty", {"name": "Empty", "place": []})
    rows = {row["id"]: row for row in extensions.list_extensions(tmp_path, [])}
    assert rows["both"]["places"] == ["composer", "tab"]
    assert "unknown place: chat-message" in rows["nowhere"]["error"]
    assert rows["empty"]["places"] == ["activity"]  # no place given: the default one


def test_an_extension_may_have_several_views_and_only_the_picked_one_is_loaded(tmp_path):
    folder = extensions.folder_of(tmp_path) / "clock"
    write(folder, {"name": "Clock", "views": ["round", "digits"]}, code="const shared = 1;", css=".shared{}")
    listed = lambda **views: {row["id"]: row for row in extensions.list_extensions(tmp_path, ["clock"], views=views)}["clock"]
    assert "round.js is missing" in listed()["error"]
    for name in ("round", "digits"):
        (folder / f"{name}.js").write_text(f"draw('{name}');", encoding="utf-8")
    (folder / "digits.css").write_text(".digits{}", encoding="utf-8")
    usual = listed()
    assert usual["views"] == ["round", "digits"] and usual["view"] == "round"
    assert usual["code"].split("\n") == ["const shared = 1;", "draw('round');"] and usual["css"] == ".shared{}"
    picked = listed(clock="digits")
    assert picked["view"] == "digits" and "round" not in picked["code"] and picked["css"].split("\n") == [".shared{}", ".digits{}"]
    assert listed(clock="gone")["view"] == "round"  # a view the extension no longer has
    for name, views in (("one", ["round"]), ("twice", ["round", "round"]), ("path", ["round", "../x"]), ("own", ["block", "round"]), ("word", "round")):
        write(extensions.folder_of(tmp_path) / name, {"name": name, "views": views})
        assert "views must be" in {row["id"]: row for row in extensions.list_extensions(tmp_path, [])}[name]["error"]
    settings = Settings(tmp_path / "data")
    assert settings.values["extension_views"] == {}
    assert settings.save({"extension_views": {"clock": "digits"}})["extension_views"] == {"clock": "digits"}
    for bad in ({"../x": "digits"}, {"clock": "../x"}, ["clock"], {"clock": 1.5}):
        with pytest.raises(ValueError):
            settings.save({"extension_views": bad})


def test_examples_install_once_and_are_valid(tmp_path):
    assert {"context-bars", "tool-usage", "context-line"} <= set(extensions.examples())
    for name in extensions.examples():
        extensions.install_example(tmp_path, name)
    rows = {row["id"]: row for row in extensions.list_extensions(tmp_path, extensions.examples())}
    assert all("error" not in row and row["code"] for row in rows.values())
    assert rows["context-bars"]["data"] == ["context"] and rows["tool-usage"]["data"] == ["tools"]
    assert rows["context-line"]["places"] == ["composer", "tab"] and rows["context-line"]["data"] == ["context", "stats"]
    with pytest.raises(ValueError, match="already"):
        extensions.install_example(tmp_path, "context-bars")
    with pytest.raises(ValueError, match="no such"):
        extensions.install_example(tmp_path, "../settings")


def test_the_docs_for_an_ai_are_english_in_every_language_and_describe_the_format():
    assert extensions.docs("ru") == extensions.docs("de") == extensions.docs("en")
    for language in ("en",):
        text = extensions.docs(language)
        for word in ("extension.json", "block.js", "Workroom.onData", '"activity"', "--ctx-messages", "fetch", "localStorage",
                     "Workroom.place", "Workroom.openTab()", "`composer`", "`panel`", "`tab`", "Workroom.action",
                     "`context-breakdown`", "builtin_extensions"):
            assert word in text, (language, word)
        for scope in extensions.SCOPES | extensions.ACTIONS:
            assert f"`{scope}`" in text, (language, scope)


def test_the_list_of_switched_on_extensions_is_checked(tmp_path):
    settings = Settings(tmp_path)
    settings.save({"extensions_enabled": ["context-bars", "context-bars", "tool-usage"]})
    assert settings.values["extensions_enabled"] == ["context-bars", "tool-usage"]
    for bad in (["../x"], "context-bars", [1], ["A"] ):
        with pytest.raises(ValueError):
            settings.save({"extensions_enabled": bad})


def test_the_apps_own_extensions_are_on_until_switched_off(tmp_path):
    rows = {row["id"]: row for row in extensions.list_extensions(tmp_path, [])}
    built = rows["context-breakdown"]
    assert built["builtin"] and built["enabled"] and "error" not in built and built["code"]
    assert built["places"] == ["activity"] and built["data"] == ["context", "session", "stats"]
    assert built["actions"] == ["compact", "context_exact", "context_refresh"]
    assert built["names"]["ru"] == "Из чего состоит контекст" and built["names"]["en"] == "Context breakdown"
    off = {row["id"]: row for row in extensions.list_extensions(tmp_path, [], ["context-breakdown"])}["context-breakdown"]
    assert not off["enabled"] and "code" not in off
    # A folder of the user's cannot take a built-in's name.
    write(extensions.folder_of(tmp_path) / "context-breakdown", {"name": "Mine"})
    mine = [row for row in extensions.list_extensions(tmp_path, ["context-breakdown"]) if not row.get("builtin")]
    assert "built-in" in mine[0]["error"] and "code" not in mine[0]
    settings = Settings(tmp_path / "data")
    assert settings.save({"builtin_extensions_off": ["context-breakdown"]})["builtin_extensions_off"] == ["context-breakdown"]
    with pytest.raises(ValueError):
        settings.save({"builtin_extensions_off": ["../x"]})


def test_a_manifest_names_its_actions_and_names_per_language(tmp_path):
    root = extensions.folder_of(tmp_path)
    write(root / "counter", {"name": "Counter", "names": {"ru": "Счётчик", "EN": "x", "en": "Counter"},
                             "actions": ["context_refresh", "context_refresh"]})
    write(root / "greedy", {"name": "Greedy", "actions": ["delete_everything"]})
    write(root / "odd", {"name": "Odd", "names": ["ru"]})
    rows = {row["id"]: row for row in extensions.list_extensions(tmp_path, ["counter"])}
    assert rows["counter"]["actions"] == ["context_refresh"] and rows["counter"]["names"] == {"ru": "Счётчик", "en": "Counter"}
    assert "unknown action: delete_everything" in rows["greedy"]["error"]
    assert "names and descriptions must be objects" in rows["odd"]["error"]
