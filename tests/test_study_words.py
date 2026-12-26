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


@pytest.mark.parametrize("typed, answer, told", [
    ("2 3 1", "2, 3, 1", "right"), ("231", "2, 3, 1", "right"), ("2,3,1", "2, 3, 1", "right"), ("2; 3; 1.", "2, 3, 1", "right"), ("b a c", "B, A, C", "right"),
    ("Hi I'm Anna", "Hi! I'm Anna.", "right"), ("red green", "red, green", "right"), ("一、二、三", "一，二，三", "right")])
def test_how_an_answer_is_written_down_is_no_mistake(typed, answer, told):
    assert words.compare(typed, answer) == told


@pytest.mark.parametrize("typed, answer", [("15", "1,5"), ("print x", "print(x)"), ("x = 5", "x == 5"), ("12", "1, 2"), ("1234", "1, 234"), ("213", "2, 3, 1")])
def test_where_the_signs_are_the_answer_they_count(typed, answer):
    assert words.compare(typed, answer) != "right"


def test_a_known_mistake_is_a_mistake_even_one_letter_away():
    assert words.compare("affection", "affecting", traps=["affection"]) == "wrong"
    assert words.compare("practise", "practice") == "almost" and words.compare("practise", "practice", traps=["practise"]) == "wrong"


def test_other_right_answers_count():
    assert words.compare("the", "a", also=["the"]) == "right"


def test_who_solved_it_blind():
    assert words.blind("since", [], "Since", ["since"]) == (True, [])
    assert words.blind("for", [], "for", ["for", "about", "About"]) == (True, ["about"])
    # In a program a space more is no other answer, and neither are other quotes: four of them had thrown good tasks out.
    assert words.blind("{name}", [], "{name}", ["{name }", "{ name}", "{ name }", "{name!r}"], exact=True) == (True, ["{name!r}"])
    assert words.blind("COUNT(*) > 2", [], "COUNT(*)>2", ["COUNT(*) >2", "COUNT(1) > 2", "COUNT(1)>2"], exact=True) == (True, ["COUNT(1) > 2"])
    assert words.blind("'w'", [], '"w"', [], exact=True) == (True, []) and words.blind("6", [], "6 строк", [], exact=True) == (True, [])
    # And the case does count: a key that says Print is wrong.
    assert words.blind("Print", [], "print", [], exact=True) == (False, ["print"])
    assert words.blind("went", [], "has gone", []) == (False, ["has gone"])
    assert words.blind("I'm fine, thanks", [], "I'm fine, thank you!", ["I'm good, thanks", "I'm fine, thanks"]) == (True, ["I'm fine, thank you!", "I'm good, thanks"])
    assert words.blind("have never eaten", [], "have never eaten", ["'ve never eaten"]) == (True, [])


@pytest.mark.parametrize("answer, text, told", [
    ("since", "Подумай, нужно since", True), ("since", "С какого момента это длится?", False), ("since", "Не путай с sincerely", False), ("-", "Здесь - ничего", False), ("a", "Is it a thing?", False),
    ("12", "Сложи 5 и 7: выйдет 12", True), ("12", "Посмотри на 12.5 и 120", False), ("go through", "The card did not Go Through", True), ("北京", "它在北京附近", True), ("еще", "Ещё раз", True)])
def test_a_text_that_names_the_answer(answer, text, told):
    assert words.leaks([answer], text) is told


@pytest.mark.parametrize("answers, text, left", [
    (["at"], "Перед временем по часам ставят at: at seven, At half past ten.", "Перед временем по часам ставят ___: ___ seven, ___ half past ten."),
    (["at"], "Слово 'at' стоит перед часом, а that и atom тут ни при чём.", "Слово '___' стоит перед часом, а that и atom тут ни при чём."),
    (["clock"], "Seven o'clock is no clock.", "Seven o'clock is no ___."), (["is not"], "Можно и коротко: he isn’t here.", "Можно и коротко: he ___ here."), (["еще"], "Скажи: ещё раз", "Скажи: ___ раз"),
    (["go through"], "The card did not Go  Through.", "The card did not ___."), (["I went home"], "Say: I went, home!", "Say: ___!"), (["北京"], "它在北京附近", "它在___附近"), (["我 昨天 回家"], "答案是我昨天回家。", "答案是___。"),
    (["since", "ever since"], "Ever since then, since 2019", "___ then, ___ 2019"), (["12"], "5 + 7 = 12, а не 12.5", "5 + 7 = ___, а не 12.5"), (["कर"], "कर और करें", "___ और करें"),
    (["since"], "С какого момента это длится?", "С какого момента это длится?")])
def test_only_the_answer_is_cut_out_of_a_text(answers, text, left):
    assert words.cut(text, words.places(answers, text)) == left and not words.leaks(answers, left)


@pytest.mark.parametrize("typed, answer, verdict", [
    ("напечатает 8", "8", "right"), ("8 рублей", "8", "right"), ("Ответ: 0,5", "0.5", "right"), ("-3 градуса", "-3", "right"), ("1.5", "1,5", "right"),
    ("8.0", "8", "wrong"), ("3 и 8", "8", "wrong"), ("-8", "8", "wrong"), ("18", "8", "wrong"), ("в 8", "в 9", "wrong"),
])
def test_a_number_may_have_words_around_it(typed, answer, verdict):
    for exact in (False, True):
        assert words.compare(typed, answer, exact=exact) == verdict


def test_the_same_number_in_other_words_is_no_other_answer():
    """A good task on what a program prints was thrown out for "it prints 8", "the number 8" and "8"."""
    assert words.blind("8", [], "8", ["число 8", "программа напечатает 8", "выведет 8"]) == (True, [])
    assert words.blind("8", [], "it prints 8", ["10"]) == (True, ["10"])

