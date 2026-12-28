"""The settings in a terminal: found by any word, changed with the arrows or typed in, marked when they were changed, and put back."""
from __future__ import annotations

import re

import pytest

from a_desk import SETTINGS, Desk
from sim_gui import i18n
from sim_gui.console.link import Refused
from sim_gui.console.settings_page import SETTINGS as TABLE
from sim_gui.console.settings_page import Settings, number_of, told
from sim_gui.console.settings_table import PAGES, ROWS
from sim_gui.console.words import Words
from sim_gui.services import sampling
from sim_gui.services.settings import DEFAULTS

SIMPLE = {key: value for key, value in DEFAULTS.items() if isinstance(value, (bool, int, float, str))}


@pytest.fixture
def desk(monkeypatch):
    def begin(query="", at="", settings=None, **about):
        one = Desk(monkeypatch, settings={**DEFAULTS, **SETTINGS, "connections": [], **(settings or {})}, defaults=SIMPLE, **{"columns": 90, "rows": 30, **about})
        one.talk.page = Settings(one.talk, query, at)
        one.draw()
        return one
    return begin


def test_the_table_speaks_words_that_are_there():
    english = i18n.strings("en")
    for row in ROWS:
        for text in (row[2], row[3], row[4], *(words for _value, words in row[6])):
            for key in re.findall(r"@(\w+)", text):
                assert isinstance(english.get(key), str), (row[0], key)
        assert row[0] in SIMPLE or row[0] in sampling.FIELDS or row[5] in ("secret", "window"), row[0]
        assert row[5] in ("switch", "choice", "number", "sampling", "text", "long", "secret", "window", "language", "rights") and row[3], row
        assert not row[7] or row[7] in DEFAULTS, row
    assert all(i18n.strings("en").get(page) for page, _help in PAGES) and len({row[0] for row in ROWS}) == len(ROWS) > 200


def test_what_the_table_offers_the_app_takes(tmp_path):
    """Each value of a choice is one the settings may have, and each of a switch, too."""
    from sim_gui.services.settings import Settings as Kept
    kept = Kept(tmp_path)
    for one in TABLE.values():
        for value, _words in one.options:
            usual = DEFAULTS[one.key]
            kept.save({one.key: type(usual)(value) if isinstance(usual, int) else value})
        if one.kind == "switch":
            kept.save({one.key: not DEFAULTS[one.key]})
            kept.save({one.key: DEFAULTS[one.key]})


def test_words_with_a_number_in_them():
    assert told(Words("ru"), "@askUserAfter|5") == Words("ru")("askUserAfter", minutes=5)
    assert told(Words("ru"), "0.5 @secondsShort").startswith("0,5") and told(Words("en"), "0.5 @secondsShort").startswith("0.5") and told(Words("ru"), "OpenRouter") == "OpenRouter"
    assert number_of("0,7") == 0.7 and number_of("128 000") == 128000 and number_of("много") is None


def test_the_settings_of_the_mockup(desk):
    one = desk("уведом", settings={"notifications_enabled": True, "telegram_answers": False})
    said = one.lines
    assert said[0].startswith("Настройки   найти: уведом") and said[0].endswith(f"из {len(ROWS)}")
    assert said[2] == "  Уведомления" and said[3].startswith(" › Показывать уведомления") and "‹ включено ›" in said[3]
    assert [line for line in said if "Уведомления в Telegram" in line][0].endswith("включено                         изменено")
    assert said[29].startswith("←→ значение   Enter включить или выключить") and one.shows("Главный переключатель")


def test_the_arrows_change_a_value_once_they_rest(desk):
    one = desk(at="worktree_mode")
    assert one.shows("Можно:")
    before = one.talk.page.said(TABLE["worktree_mode"], "off")[0]
    one.press("\x1b[C", "\x1b[C")
    assert one.wanted("save_settings") == [] and not one.shows(f"‹ {before} ›")
    one.wait(1)
    assert one.wanted("save_settings") == [{"worktree_mode": "shared"}]
    one.answer("save_settings", {**one.talk.settings, "worktree_mode": "shared"})
    line = next(line for line in one.lines if line.startswith(" › "))
    assert line.endswith("изменено") and one.shows("По умолчанию: " + before)
    one.press("\x1b[3~")
    assert one.wanted("save_settings")[-1] == {"worktree_mode": "off"}


def test_what_was_changed_is_kept_when_the_row_or_the_page_is_left(desk):
    one = desk(at="composer_history")
    one.press("\x1b[C", "\x1b[B")
    assert one.wanted("save_settings") == [{"composer_history": False}]
    one = desk(at="composer_history")
    one.press(" ", "\x1b")
    one.wait(0.1)
    assert one.wanted("save_settings") == [{"composer_history": False}] and one.talk.page is None
    # There and back: nothing to keep.
    one = desk(at="composer_history")
    one.press("\x1b[C", "\x1b[D")
    one.wait(1)
    assert one.wanted("save_settings") == []


def test_a_number_is_typed_and_a_wrong_one_is_refused(desk):
    one = desk(at="model_silence_timeout")
    one.press("\r")
    assert one.shows("Enter записать") and one.shows("› 600")
    one.press("\x15", *"много", "\r")
    assert one.shows("✗ Нужно число.") and one.wanted("save_settings") == []
    one.press("\r", "\x15", *"9999999", "\r")
    assert one.wanted("save_settings") == [{"model_silence_timeout": 9999999}]
    one.answer("save_settings", refused=Refused("model_silence_timeout: expected 0–3600", {"key": "wrongNumber", "values": {"field": "model_silence_timeout", "low": 0, "high": 3600}}))
    assert one.shows("✗ Нужно число от 0 до 3600.") and one.shows("‹ 600 ›")
    one.press("\x1b[C")
    one.wait(1)
    assert one.wanted("save_settings")[-1] == {"model_silence_timeout": 650}


def test_what_the_server_decides_by_itself(desk):
    one = desk(at="temperature", settings={"sampling": {"top_p": 0.9}})
    assert one.shows("как решит сервер") and not one.shows("‹")  # the arrows turn nothing here
    one.press("\r", *"0,7", "\r")
    assert one.wanted("save_settings") == [{"sampling": {"top_p": 0.9, "temperature": 0.7}}]
    one.answer("save_settings", {**one.talk.settings, "sampling": {"top_p": 0.9, "temperature": 0.7}})
    assert next(line for line in one.lines if line.startswith(" › ")).split()[-1] == "изменено"
    one.press("\x1b[3~")
    assert one.wanted("save_settings")[-1] == {"sampling": {"top_p": 0.9}}


def test_a_secret_is_typed_unseen_and_deleted_only_when_asked_twice(desk):
    one = desk(at="telegram_token", settings={"notifications_enabled": True, "has_telegram_token": True})
    assert one.shows("сохранён")
    one.press("\r", *"123:abc")
    assert not one.shows("123:abc") and one.shows("•••••••")
    one.press("\r")
    assert one.wanted("save_settings") == [{"telegram_token": "123:abc"}]
    one.answer("save_settings", {**one.talk.settings})
    one.press("\x1b[3~")
    assert one.shows("Нажми Del ещё раз") and len(one.wanted("save_settings")) == 1
    one.press("\x1b[B", "\x1b[A", "\x1b[3~")
    assert len(one.wanted("save_settings")) == 1
    one.press("\x1b[3~")
    assert one.wanted("save_settings")[-1] == {"clear_telegram_token": True}


def test_what_works_only_with_something_else_says_so(desk):
    one = desk(at="telegram_answers", settings={"notifications_enabled": False})
    assert one.shows("Действует, когда включено «Уведомления в Telegram».")


def test_full_access_is_said_in_words_before_it_is_kept(desk):
    one = desk(at="permission_mode")
    one.press("\x1b[D")
    assert one.shows("‹ полный доступ ›") and one.shows("Все инструменты выполняются без подтверждения")


def test_what_is_easier_on_the_page_is_told_so(desk):
    one = desk("вебхук")
    assert one.shows("› Вебхуки") and one.shows("Это удобнее на странице: workroom serve")
    one = desk("mcp")
    assert one.shows("/mcp")
    one.talk.page.at = ("page", "mcp")
    one.press("\r")
    assert one.lines[0].startswith("MCP-серверы")
    one = desk(at="theme")
    one.press("\r")
    assert one.shows("Это удобнее на странице: workroom serve")


@pytest.mark.parametrize("words, key", [("чтоб не спрашивал", "permission_mode"), ("telegram", "notifications_enabled"), ("loop_guard_warn", "loop_guard_warn"), ("ключ", "api_key")])
def test_a_setting_is_found_in_a_persons_words(desk, words, key):
    assert key in [row.key for row in desk(words).talk.page.shown][:6]


def test_another_language_at_once(desk):
    one = desk(at="language")
    one.press("\x1b[C")
    one.wait(1)
    kept = one.wanted("save_settings")[-1]["language"]
    one.news("settings", {**one.talk.settings, "language": "en"})
    assert kept != "ru" and one.lines[0].startswith("Settings   find:")
    one.press("\x1b")
    one.wait(1)
    assert one.lines[0].startswith("New chat") and not one.shows("Новый чат")  # what stood there before the settings were opened


def test_a_language_this_terminal_cannot_write_is_told_of(desk):
    one = desk(at="language")
    one.news("settings", {**one.talk.settings, "language": "ar"})
    assert one.lines[0].startswith("Settings   find:") and one.shows("This terminal writes from left to right only") and one.shows("WORKROOM_LANGUAGE=ar")
    one.news("settings", {**one.talk.settings, "language": "de"})
    assert one.lines[0].startswith("Einstellungen   suchen:") and not one.shows("WORKROOM_LANGUAGE")
    one.talk.words.environment = {"WORKROOM_LANGUAGE": "en"}
    one.news("settings", {**one.talk.settings, "language": "ru"})
    assert one.lines[0].startswith("Settings   find:") and one.shows("The language of this terminal is set by WORKROOM_LANGUAGE.")


@pytest.mark.parametrize("columns, height", [(50, 14), (60, 20), (120, 40), (200, 60)])
def test_the_settings_fit_any_window(desk, columns, height):
    one = desk(columns=columns, rows=height)
    for _ in range(60):
        one.press("\x1b[B")
        assert sum(line.startswith(" › ") for line in one.lines) == 1 and one.lines[height - 1].rstrip().endswith("Esc назад")
