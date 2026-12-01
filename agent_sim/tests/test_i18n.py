"""The console's translations: every key the code uses exists, and every language matches English."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

from agent_sim.core import i18n

ENGINE = Path(__file__).resolve().parents[1]
KEY = re.compile(r"^[a-z][A-Za-z]*(\.[A-Za-z][A-Za-z0-9]*)?$")


def code_files():
    for path in ENGINE.rglob("*.py"):
        parts = set(path.relative_to(ENGINE).parts)
        if parts & {"tests", "skills", "mcp_tools", "__pycache__", ".test-deps"}:
            continue
        yield path


def keys_in(node):
    """The constants an argument can be: itself, or either branch of a conditional."""
    if isinstance(node, ast.Constant):
        return [node]
    if isinstance(node, ast.IfExp):
        return keys_in(node.body) + keys_in(node.orelse)
    return []


def used_keys():
    """String constants handed to t(), say(), text_of() and require_confirmation's message/title."""
    found = {}
    for path in code_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            values = []
            if name in {"t", "say", "text_of"} and node.args:
                values = keys_in(node.args[0])
            elif name == "require_confirmation":
                values = [n for arg in [*node.args[:1], *(k.value for k in node.keywords if k.arg in {"message", "title"})]
                          for n in keys_in(arg)]
            for constant in values:
                if isinstance(constant.value, str) and KEY.match(constant.value):
                    found.setdefault(constant.value, f"{path.relative_to(ENGINE)}:{constant.lineno}")
    from agent_sim.ui.slash_commands import COMMANDS
    for key in COMMANDS.values():
        found.setdefault(key, "ui/slash_commands.py COMMANDS")
    return found


def test_every_key_the_code_uses_is_in_english():
    english = i18n.table("en")
    missing = {key: where for key, where in used_keys().items() if key not in english}
    assert not missing, missing


def test_no_key_like_string_is_misspelt():
    """Keys picked by a condition or kept in a table are not inside t() itself; any string that
    looks like one of the console's keys (a known prefix, a dot, a name) must be a real key."""
    english = i18n.table("en")
    prefixes = {key.split(".")[0] for key in english if "." in key}
    pattern = re.compile(rf"^({'|'.join(sorted(prefixes))})\.[A-Za-z][A-Za-z0-9]*$")
    wrong = {}
    for path in code_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and pattern.match(node.value):
                if node.value not in english:
                    wrong[node.value] = f"{path.relative_to(ENGINE)}:{node.lineno}"
    assert not wrong, wrong


def test_languages_match_english():
    sys.path.insert(0, str(ENGINE.parent / "scripts"))
    import locales
    report = locales.check(locales.ENGINE)
    assert {language: lines for language, lines in report.items() if lines} == {}


def test_language_choice_and_fallback(monkeypatch):
    monkeypatch.delenv("AGENT_SIM_LANGUAGE", raising=False)
    i18n.set_language("ru")
    try:
        assert i18n.language() == "ru"
        assert i18n.t("confirm.ask") == "Выполнить?"
        assert i18n.t("no.such.key") == "no.such.key"
        assert i18n.t("cmd.unknown", command="/x").startswith("Неизвестная команда: /x")
    finally:
        i18n.set_language("en")
    assert i18n.t("cmd.unknown", command="/x").startswith("Unknown command: /x")
    i18n.set_language("xx")  # not a language the console has
    assert i18n.language() in i18n.LANGUAGES


def test_slash_commands_speak_the_chosen_language(capsys):
    from agent_sim.ui.slash_commands import handle_slash

    assert handle_slash("/no-such-command", object(), "agent", lambda: None) is True
    assert "Unknown command: /no-such-command" in capsys.readouterr().out
    handle_slash("/help", object(), "agent", lambda: None)
    out = capsys.readouterr().out
    assert "/set-project" in out and "While the agent works:" in out


@pytest.mark.parametrize("value, expected", [("y", "y"), ("Yes", "y"), ("да", "y"), ("н", "n"), ("allowed", "a"), ("r", "r")])
def test_answers_in_any_language(value, expected):
    from agent_sim.core.confirmation import normalize_answer
    assert normalize_answer(value) == expected
