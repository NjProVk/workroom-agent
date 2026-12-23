"""What Settings refuses to keep: the page is told which card and which field, in its own words, and other readers
of the error still get the sentence they always did."""
import json

import pytest

from sim_gui.services import commands, external_models, mcp, research, schedules
from sim_gui.services.settings import DEFAULT_ENGINE, Settings, clean_hooks
from sim_gui.services.wrong import Wrong, said

TASK = {"id": "nightly", "name": "Nightly", "prompt": "build it", "repeat": "daily", "time": "03:00"}
MODEL = {"id": "m-one", "name": "One", "host": "http://127.0.0.1:8080/v1", "model": "one"}
HOOK = {"id": "hook-1", "event": "pre_tool_use", "match": "", "command": "true", "timeout": 30, "enabled": True}
RULE = {"server": "browser", "tool": "browser_click", "args": None}


@pytest.mark.parametrize("check, rows, text, key, place", [
    (schedules.clean, [TASK, {**TASK, "id": "second", "prompt": " "}], "needs a name and a prompt", "wrongTaskPrompt", ("schedules", 1, "prompt")),
    (schedules.clean, [{**TASK, "time": "25:00"}], "HH:MM", "wrongTaskTime", ("schedules", 0, "time")),
    (schedules.clean, [{**TASK, "repeat": "weekdays"}], "at least one day", "wrongTaskDays", ("schedules", 0, "day")),
    (external_models.clean, [MODEL, {**MODEL, "id": "m-two", "name": "Two", "model": ""}], "a name, an address and a model", "wrongNoModel", ("external", 1, "model")),
    (external_models.clean, [{**MODEL, "host": "ftp://x"}], "HTTP", "wrongAddress", ("external", 0, "host")),
    (clean_hooks, [HOOK, {**HOOK, "id": "hook-2", "command": ""}], "enter the command", "wrongHookCommand", ("hooks", 1, "command")),
    (clean_hooks, [{**HOOK, "match": "("}], "not a valid expression", "wrongHookRule", ("hooks", 0, "match")),
    (mcp.approval_rules, [RULE, {**RULE, "tool": ""}], "exact MCP tool name", "wrongMcpRule", ("mcp", 1, "")),
    (commands.clean, [{"name": "compact", "text": "x"}], "of the app itself", "wrongCommandReserved", ("commands", 0, "")),
    (research.clean_services, [{"name": "Mine", "url": "https://example.com/"}], "where the search words go", "wrongNoQuery", ("research", 0, "url")),
])
def test_a_refusal_names_the_card_and_the_field(check, rows, text, key, place):
    with pytest.raises(ValueError, match=text) as refused:
        check(rows)
    assert isinstance(refused.value, Wrong) and refused.value.told["key"] == key
    assert (refused.value.told["tab"], refused.value.told["row"], refused.value.told["field"]) == place
    # On its way to the page the text is the same, and what the page needs goes beside it.
    assert said(refused.value) == str(refused.value) and said(refused.value).told is refused.value.told


def test_an_ordinary_error_has_nothing_beside_its_text():
    assert said(ValueError("no")) == "no" and said(ValueError("no")).told is None


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_a_number_out_of_its_range_is_told_by_its_setting(tmp_path):
    with pytest.raises(Wrong, match="terminal_timeout: expected 5") as refused:
        Settings(tmp_path / "data").save({"terminal_timeout": 1})
    assert refused.value.told == {"key": "wrongNumber", "values": {"low": 5, "high": 86400}, "tab": "", "row": None, "field": "terminal_timeout"}


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_whatever_can_be_typed_wrong_in_settings_has_its_place_and_words(tmp_path):
    from pathlib import Path

    settings = Settings(tmp_path / "data")
    told = {language: json.loads((Path(__file__).resolve().parents[1] / "sim_gui" / "frontend" / "locales" / f"{language}.json").read_text(encoding="utf-8"))
            for language in ("ru", "en")}
    item = {"id": "item-1", "label": "a", "action": "url", "value": "https://a.b"}
    for change, place in (
            ({"voice_url": "127.0.0.1:8178"}, "voice_url"), ({"speech_url": "localhost:1"}, "speech_url"), ({"library_embed_url": "localhost:1"}, "library_embed_url"),
            ({"web_render_url": "localhost:1"}, "web_render_url"), ({"web_render_key": "a b"}, "web_render_key"), ({"telegram_chat_id": "my chat"}, "telegram_chat_id"),
            ({"telegram_token": "abc"}, "telegram_token"), ({"ollama_host": "localhost:8080"}, "ollama_host"), ({"sampling_extra": "{bad"}, "sampling_extra"),
            ({"sampling_extra": '{"model": "x"}'}, "sampling_extra"), ({"sampling": {"top_p": 0.5, "temperature": 99}}, "temperature"), ({"sampling": {"top_k": "x"}}, "top_k"),
            ({"strong_help_day_limit": -1}, "strong_help_day_limit"), ({"fallback_model": "zzz"}, "fallback_model"), ({"ask_user_timeout": 5}, "ask_user_timeout"),
            ({"engine_path": str(tmp_path)}, "engine_path"), ({"compact_instructions": "x" * 4001}, "compact_instructions"), ({"thinking_stop_note": "x" * 4001}, "thinking_stop_note"),
            ({"script_guard_words": "\n".join(f"{n:079d}" for n in range(200))}, "script_guard_words"), ({"secret_mask_words": "\n".join(f"{n:079d}" for n in range(200))}, "secret_mask_words"),
            ({"tray_items": [item, {**item, "id": "item-2", "label": ""}]}, ("tray", 1, "label")), ({"tray_items": [{**item, "value": "example.com"}]}, ("tray", 0, "value")),
            ({"tray_items": [{**item, "action": "prompt", "value": ""}]}, ("tray", 0, "value")), ({"web_allow_hosts": ["http://x/y"]}, ("permissions", None, ""))):
        with pytest.raises(Wrong) as refused:
            settings.save(change)
        said_ = refused.value.told
        assert (said_["tab"], said_["row"], said_["field"]) == (place if isinstance(place, tuple) else ("", None, place)), change
        assert (said_["key"] in told["ru"] and said_["key"] in told["en"]) if said_["key"] else str(refused.value) in told["ru"]["errors"], change


def test_every_sentence_of_a_refusal_is_there_in_both_languages():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "sim_gui"
    keys = {key for path in [*(root / "services").glob("*.py"), root / "webhooks.py", root / "bridge.py"]
            for call in re.findall(r"raise Wrong\((.*)", path.read_text(encoding="utf-8")) for key in re.findall(r'"(wrong\w+|command\w+|prompt\w+)"', call)}
    assert len(keys) > 30
    for language in ("ru", "en"):
        texts = json.loads((root / "frontend" / "locales" / f"{language}.json").read_text(encoding="utf-8"))
        assert not keys - set(texts), language
