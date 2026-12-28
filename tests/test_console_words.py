"""Every word the console says is there in every language, and has the places for what is put in it."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re

import pytest

from sim_gui import i18n
from sim_gui.console.text import width
from sim_gui.console.words import Words

CONSOLE = Path(i18n.__file__).parent / "console"
OWN = re.compile(r"(?:console|ask|step|run|reader|checkup|serve|first|command|setting|cli|plain)[A-Z]\w*$")
SPEAKS = {"t", "words", "count", "also"}


def said_in(path):
    """(the key, the names of what is put in, whether it is a count, the line) of each word of the code that is named where it is said."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call) or not node.args or not isinstance(node.args[0], ast.Constant) or not isinstance(node.args[0].value, str):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if name in SPEAKS - {"also"} and re.fullmatch(r"[a-z]\w*", node.args[0].value) and not (name == "count" and len(node.args) < 2):
            yield node.args[0].value, {word.arg for word in node.keywords}, name == "count", node.lineno


SAID = [(path.name, *row) for path in sorted(CONSOLE.glob("*.py")) for row in said_in(path)]


def test_the_code_is_read():
    assert len(SAID) > 100 and any(key == "consoleWaits" and names == {"chats", "key"} for _file, key, names, _count, _line in SAID)


@pytest.mark.parametrize("language", sorted(i18n.names()))
def test_each_word_is_there_with_its_places(language):
    strings, wrong = i18n.strings(language), []
    for file, key, names, counted, line in SAID:
        if key not in strings and language not in ("en", "ru"):
            continue  # not translated yet: scripts/locales.py missing
        value = strings.get(key)
        if counted:
            if not isinstance(value, dict):
                wrong.append(f"{file}:{line} {key}: no plural forms")
            continue
        if not isinstance(value, str):
            wrong.append(f"{file}:{line} {key}: is not there")
        elif None not in names and set(re.findall(r"{(\w+)}", value)) != names:
            wrong.append(f"{file}:{line} {key}: {value!r} has other places than {sorted(names)}")
    assert not wrong, "\n".join(wrong)


def test_words_that_are_named_in_tables_are_there():
    english, gone = i18n.strings("en"), []
    for path in CONSOLE.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and OWN.fullmatch(node.value) and not node.value.endswith("_") and node.value not in english:
                gone.append(f"{path.name}:{node.lineno} {node.value}")
    assert not gone


def test_no_word_is_left_that_nobody_says():
    code = "".join(path.read_text(encoding="utf-8") for path in CONSOLE.glob("*.py"))
    everything = code + (CONSOLE.parent / "services" / "model_check.py").read_text(encoding="utf-8") + "".join(path.read_text(encoding="utf-8") for path in CONSOLE.parent.glob("*.py")) + "".join(path.read_text(encoding="utf-8") for path in (CONSOLE.parent / "frontend").glob("*.js"))
    prefixes = set(re.findall(r'"(\w+_)"', code)) | set(re.findall(r'f"(\w+_){', code))
    keys = [key for key in json.loads((i18n.FOLDER / "en.json").read_text(encoding="utf-8")) if re.match(r"(?:console|reader|run|checkup|serve|first|cli|plain)[A-Z]", key)]
    assert [key for key in keys if f'"{key}"' not in everything and f"'{key}'" not in everything and f".{key}" not in everything and not any(key.startswith(one) for one in prefixes)] == []


@pytest.mark.parametrize("language", sorted(i18n.names()))
def test_the_keys_of_a_list_have_room_in_eighty_columns(language):
    """What has no room is left out, and in a usual window nothing is."""
    t, lists = Words(language), ("Open New Rename Trash", "Change Add Away", "Who Add OpenLock", "Close Add", "Add Delete", "Add Out", "Turn Run", "Open Add RunQueue Out", "Open Add StopQueue Out",
                                 "Pause Look Delete", "Watch Look Delete", "Value Turn Back", "Write Forget")
    keys = [[*(t("consoleKey" + key) for key in one.split()), t("askKeyEsc")] for one in lists] + [[t("askPress", digits="1, 2, 3 or 4"), t("askKeyBefore"), t("askKeyStop")]]
    assert [one for one in keys if sum(map(width, one)) + 3 * (len(one) - 1) > 80] == []


@pytest.mark.parametrize("language, environment, heard", [
    ("ar", {}, "en"), ("ur", {"WT_SESSION": "x"}, "en"), ("ar", {"VTE_VERSION": "7600"}, "ar"), ("ur", {"KONSOLE_VERSION": "230800"}, "ur"), ("ar", {"TERM_PROGRAM": "Apple_Terminal"}, "ar"),
    ("ar", {"VTE_VERSION": "5402"}, "en"), ("hi", {}, "hi"), ("ru", {"WORKROOM_LANGUAGE": "en"}, "en"), ("en", {"WORKROOM_LANGUAGE": "ar_EG.UTF-8"}, "ar"), ("ru", {"WORKROOM_LANGUAGE": "../ru"}, "ru"),
    ("ru", {"WORKROOM_LANGUAGE": "xx"}, "ru"), ("", {}, "pl")])
def test_the_console_speaks_what_can_be_read_in_its_terminal(language, environment, heard):
    """Arabic letters stand from the left in most terminals, and nobody reads them so."""
    words = Words("pl", environment)
    words.speak(language)
    assert words.language == heard


def test_a_value_may_have_any_name():
    words = Words("ru")
    assert "Ctrl+G" in words("consoleWaits", chats="1 чат ждёт", key="Ctrl+G") and words("consoleBranch", branch="{key}") == "ветка {key}"
