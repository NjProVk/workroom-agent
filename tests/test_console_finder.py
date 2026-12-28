"""The search of the console: the window's (frontend/finder.js), and a sentence in a person's words."""
from __future__ import annotations

from sim_gui.console.finder import Finder

ROWS = [("Тема", "тёмная светлая ночная", "Цвета окна"), ("Подтверждения", "без вопросов не спрашивать согласие", "Когда агент спрашивает"), ("Система", "", "О компьютере"),
        ("Проверять обновления", "", ""), ("Модель", "дешевле подешевле дороже умнее", "Кто отвечает"), ("Chủ đề", "", ""), ("Chu de", "", "")]


def found(query, minor="чтоб мне хочу"):
    return [row[0] for row in Finder(ROWS, lambda row: row, minor).pick(query)]


def test_a_thing_is_found_by_its_name_first_and_then_by_what_is_said_of_it():
    assert found("тема") == ["Тема", "Система"]
    assert found("темная") == ["Тема"] and found("тёмная") == ["Тема"]
    assert found("") == [row[0] for row in ROWS] and found("xyz") == []


def test_other_endings_and_the_small_words_of_a_sentence():
    assert found("обновлений") == ["Проверять обновления"]
    assert found("подешевле") == ["Модель"]
    assert found("чтоб не спрашивал") == ["Подтверждения"] and found("хочу подешевле") == ["Модель"]
    assert found("чтоб не спрашивал", minor="") == []
    assert found("чтоб") == []  # nothing is left of it


def test_a_word_typed_with_its_marks_is_that_word_first():
    assert found("chủ đề") == ["Chủ đề", "Chu de"] and found("chu de") == ["Chủ đề", "Chu de"]
