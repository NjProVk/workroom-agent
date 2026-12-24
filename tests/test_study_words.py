"""Answers in words: the same, a letter off, wrong; and texts that give the answer away."""
import pytest

from sim_gui.services import study_words as words

SAME = [("Since", "since"), ("didn’t see", "did not see"), ("I've never eaten", "I have never eaten"), ("'d booked", "had booked"), ("'d booked", "would booked"), ("", "-"), ("no article", "—"),
        (" ещё ", "еще"), ("«дом»", "дом."), ("Paris.", "paris"), ("ＡＢＣ", "abc"), ("cannot", "can't"), ("go  through", "go through")]


@pytest.mark.parametrize("typed, answer", SAME)
def test_the_same_answer_written_another_way(typed, answer):
    assert words.compare(typed, answer) == "right"


@pytest.mark.parametrize("typed, answer, told", [
    ("recieve", "receive", "almost"), ("neccessary", "necessary", "almost"), ("cafe", "café", "almost"), ("photograhpy", "photography", "almost"),
    ("arrived", "arrive", "wrong"), ("began", "begun", "wrong"), ("for", "since", "wrong"), ("sing", "sang", "wrong"), ("form", "from", "wrong"), ("the", "a", "wrong")])
def test_a_letter_off_is_worth_another_look_and_another_form_is_a_mistake(typed, answer, told):
    assert words.compare(typed, answer) == told


def test_a_known_mistake_is_a_mistake_even_one_letter_away():
    assert words.compare("affection", "affecting", traps=["affection"]) == "wrong"
    assert words.compare("practise", "practice") == "almost" and words.compare("practise", "practice", traps=["practise"]) == "wrong"


def test_other_right_answers_count():
    assert words.compare("the", "a", also=["the"]) == "right"


def test_who_solved_it_blind():
    assert words.blind("since", [], "Since", ["since"]) == (True, [])
    assert words.blind("for", [], "for", ["for", "about", "About"]) == (True, ["about"])
    assert words.blind("went", [], "has gone", []) == (False, ["has gone"])
    assert words.blind("have never eaten", [], "have never eaten", ["'ve never eaten"]) == (True, [])


@pytest.mark.parametrize("answer, text, told", [
    ("since", "Подумай, нужно since", True), ("since", "С какого момента это длится?", False), ("since", "Не путай с sincerely", False), ("-", "Здесь - ничего", False), ("a", "Is it a thing?", False),
    ("12", "Сложи 5 и 7: выйдет 12", True), ("12", "Посмотри на 12.5 и 120", False), ("go through", "The card did not Go Through", True), ("北京", "它在北京附近", True), ("еще", "Ещё раз", True)])
def test_a_text_that_names_the_answer(answer, text, told):
    assert words.leaks([answer], text) is told
