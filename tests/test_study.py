"""The course as code keeps it: what a model's map and tasks become, when a thing comes back, what counts as known,
what a lesson is made of, what is offered to change, and what leaves with a shared file."""
from datetime import datetime, timedelta
import json

import pytest

from sim_gui.services import study
from sim_gui.services.study import Progress, Unfit

NOON = datetime(2026, 12, 21, 12, 0).timestamp()  # a Monday
DAY = 86400


def raw_map(**more):
    return {"title": " Математика к экзамену ", "goal": "Сдать экзамен на 14 из 20", "icon": "target", "steps": [
        {"title": "Производная", "can": "найти производную степени", "kind": "understand", "by": ["number", "choose"], "week": 1},
        {"title": "Произведение", "can": "найти производную произведения", "kind": "understand", "needs": [1], "by": ["number"], "week": 1, "about": "(uv)' = u'v + uv'"},
        {"title": "Объяснить другу", "can": "сказать своими словами", "kind": "speak", "needs": [2, 9], "by": ["explain"], "week": 2},
        {"title": "Решить вариант", "can": "решить вариант по часам", "kind": "exam?", "needs": [4, 1], "by": ["do", "magic"], "week": 9},
        {"title": "", "can": "пусто"}], "cannot": ["Доказательства не проверю"], "promise": ["Балл не обещаю"], **more}


@pytest.fixture
def course():
    return study.clean_course(raw_map(), {"goal": "сдать экзамен", "language": "ru", "minutes": 25, "days": 4, "until": "", "level": "some"})


def number(step, answer="6", **more):
    return study.clean_task({"kind": "number", "text": f"Сколько будет 2·3 в задаче {answer}?", "answer": answer, "check": {"kind": "number", "expr": answer, "answer": answer},
                             "steps": ["умножь"], "hints": ["вспомни таблицу", "сложи тройку дважды"], "traps": [{"answer": "5", "say": "Это сумма, а не произведение."}], **more}, step)


def gap(step, answer="since", **more):
    return study.clean_task({"kind": "type", "text": "I have known her ___ 2019.", "answer": answer, "steps": ["Начало: since"], "hints": ["2019 это точка"], **more}, step, {"subject": "en"})


# The map -----------------------------------------------------------------------------------------------------------------
def test_a_map_is_put_in_order_whatever_the_model_wrote(course):
    assert course["title"] == "Математика к экзамену" and course["format"] == study.FORMAT and course["id"].startswith("c")
    steps = course["steps"]
    assert [step["title"] for step in steps] == ["Производная", "Произведение", "Объяснить другу", "Решить вариант"]
    ids = [step["id"] for step in steps]
    # A step leans only on what comes before it, so the map has no circles; what is not there is left out.
    assert steps[1]["needs"] == [ids[0]] and steps[2]["needs"] == [ids[1]] and steps[3]["needs"] == [ids[0]]
    assert steps[3]["kind"] == "understand" and steps[3]["by"] == ["do"] and [step["week"] for step in steps] == [1, 1, 2, 4]
    assert study.who_checks(course) == {"program": 2, "model": 1, "self": 1}


def test_a_map_without_steps_is_refused():
    with pytest.raises(Unfit):
        study.clean_course({"title": "x", "steps": [{"title": "one"}]}, {"goal": "g"})
    with pytest.raises(Unfit):
        study.clean_course("no", {"goal": "g"})


def test_what_is_dangerous_is_theory_whoever_says_so():
    raw = raw_map(steps=[{"title": "Заменить розетку под напряжением 220 В", "by": ["do", "choose"]}, {"title": "Закон Ома", "by": ["number"]},
                         {"title": "Дозы лекарств", "by": ["do"], "risk": "medicine"}, {"title": "Схема", "by": ["choose"]}])
    course = study.clean_course(raw, {"goal": "электрик"})
    assert [step["risk"] for step in course["steps"]] == ["electricity", "", "medicine", ""]
    assert course["steps"][0]["by"] == ["choose"] and course["steps"][2]["by"] == ["choose"]  # nothing to do with one's hands


# Tasks -------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("raw, why", [
    ({"kind": "type", "text": "I ___ here.", "answer": ""}, "noAnswer"), ({"kind": "type", "text": "Hm", "answer": "x"}, "short"), ({"kind": "plot", "text": "Draw a long line"}, "kind"),
    ({"kind": "choose", "text": "Какой город столица?", "options": ["Париж"], "answer": 0}, "options"), ({"kind": "choose", "text": "Какой город столица?", "options": ["Париж", "Рим", "париж."], "answer": 0}, "options"),
    ({"kind": "choose", "text": "Какой город столица?", "options": ["Париж", "Рим"], "answer": 7}, "noAnswer"), ({"kind": "type", "text": "Он пришёл since и впиши ___", "answer": "since"}, "answerInText"),
    ({"kind": "number", "text": "Сколько будет дважды два?", "answer": "4"}, "check"), ({"kind": "order", "text": "Расставь по порядку", "items": ["один"]}, "options"),
    ({"kind": "explain", "text": "Объясни, почему небо голубое", "points": ["одно"]}, "points"), ({"kind": "type", "text": "Впиши 你好 слово ___ сюда", "answer": "да"}, "letters"), ("нет", "kind")])
def test_a_task_that_cannot_be_shown_is_thrown_out_with_its_reason(raw, why):
    with pytest.raises(Unfit) as failed:
        study.clean_task(raw, "s1", {"language": "ru"})
    assert failed.value.key == why


def test_a_task_keeps_only_what_does_not_say_the_answer():
    task = gap("s1", hints=["Подумай про since", "2019 это точка"], traps=[{"answer": "since", "say": "верно"}, {"answer": "for", "say": "for говорит, как долго"}, "мусор"])
    assert task["hints"] == ["2019 это точка"] and task["traps"] == [{"answer": "for", "say": "for говорит, как долго"}]
    shown = study.shown(task)
    assert "answer" not in shown and "since" not in json.dumps(shown, ensure_ascii=False) and shown["hints"] == 1 and shown["solution"] == 1


def test_a_choice_is_shuffled_the_same_way_each_time_and_answered_by_its_words():
    task = study.clean_task({"kind": "choose", "text": "Какой город столица Франции?", "options": ["Париж", "Рим", "Мадрид", "Берлин"], "answer": "Париж"}, "s1")
    assert task["options"][task["answer"]] == "Париж" and study.clean_task({**task, "id": task["id"]}, "s1")["options"] == task["options"]
    assert study.judge(task, "Париж") == "right" and study.judge(task, "Рим") == "wrong" and study.judge(task, "") == "unread"


def test_order_and_pairs():
    order = study.clean_task({"kind": "order", "text": "Расставь шаги по порядку", "items": ["вскипяти", "засыпь", "подожди", "перемешай"]}, "s1")
    assert sorted(order["options"]) == sorted(order["items"]) and order["options"] != order["items"] and study.judge(order, order["items"]) == "right" and study.judge(order, order["options"]) == "wrong"
    pairs = study.clean_task({"kind": "match", "text": "Соедини страну и столицу", "pairs": [["Франция", "Париж"], ["Италия", "Рим"], ["Испания", "Мадрид"]]}, "s1")
    assert study.judge(pairs, {"Франция": "Париж", "Италия": "Рим", "Испания": "Мадрид"}) == "right" and study.judge(pairs, {"Франция": "Рим"}) == "wrong"


def test_an_answer_is_judged_by_the_program():
    task = number("s1", "1.2")
    assert [study.judge(task, typed) for typed in ("6/5", "1,2", "1.3", "не знаю", "")] == ["right", "right", "wrong", "unread", "unread"]
    assert study.trap_of(number("s1"), "5,0") == "Это сумма, а не произведение." and study.trap_of(number("s1"), "9") == ""
    assert [study.judge(gap("s1"), typed) for typed in ("Since", "sicne", "for")] == ["right", "almost", "wrong"]


# When it comes back ------------------------------------------------------------------------------------------------------
def test_what_is_known_comes_back_later_and_later_and_what_is_not_tomorrow():
    card, gaps = study.review(None, 3, NOON), []
    for _ in range(5):
        gaps.append(round((card["due"] - study.dawn(card["last"])) / DAY))
        card = study.review(card, 3, card["due"] + 3600)
    assert gaps[0] == 3 and gaps == sorted(gaps) and gaps[-1] > 60
    missed = study.review(card, 1, card["due"] + 3600)
    assert missed["due"] - study.dawn(missed["last"]) == DAY * round((missed["due"] - study.dawn(missed["last"])) / DAY) and missed["stability"] < card["stability"] and missed["lapses"] == 1
    assert study.review(None, 1, NOON)["due"] == study.dawn(NOON) + DAY and study.review(None, 2, NOON)["due"] == study.dawn(NOON) + DAY
    ahead = study.ahead(study.review(None, 3, NOON), NOON)
    assert ahead[0] == 3 and ahead == sorted(ahead) and len(ahead) == 4


def test_a_night_owl_studies_on_the_same_day():
    late = datetime(2026, 12, 22, 1, 30).timestamp()
    assert study.day_of(late) == "2026-12-21" and study.day_of(datetime(2026, 12, 22, 5, 0).timestamp()) == "2026-12-22"


@pytest.fixture
def progress(tmp_path):
    return Progress(tmp_path)


def tried(progress, task, at, verdict="right", sure=True, help_=0, first=True, lesson="l1"):
    return progress.tried(task, lesson=lesson, typed="?", verdict=verdict, sure=sure, help_=help_, first=first, seconds=20, now=at)


def test_known_means_right_on_two_days_by_two_tasks_without_help(course, progress):
    step = course["steps"][0]["id"]
    one, two, three = number(step), number(step, "8"), number(step, "10")
    progress.add([one, two, three])
    state = lambda at: progress.states(course, at)[step]["state"]  # noqa: E731
    assert state(NOON) == "new"
    tried(progress, one, NOON)
    tried(progress, two, NOON + 60)
    assert state(NOON) == "begun"  # one day is not enough, however many were right
    tried(progress, one, NOON + DAY)
    assert state(NOON + DAY) == "holds"
    tried(progress, three, NOON + 8 * DAY)
    assert state(NOON + 8 * DAY) == "firm"
    tried(progress, one, NOON + 9 * DAY, "wrong")
    tried(progress, two, NOON + 9 * DAY, "wrong")
    assert state(NOON + 9 * DAY) == "shaky"


def test_a_guess_that_hits_is_not_known(course, progress):
    """Picked from a few answers with "I think so": one in three is right by chance."""
    step = course["steps"][0]["id"]
    made = [study.clean_task({"kind": "choose", "text": f"Which one is {n}?", "options": [f"{n}", f"{n}0", f"{n}5"], "answer": 0, "hints": ["Look."]}, step, course) for n in (3, 4, 6)]
    progress.add(made)
    state = lambda at: progress.states(course, at)[step]  # noqa: E731
    for shift, task in enumerate(made):
        tried(progress, task, NOON + shift * DAY, sure=False)
    assert state(NOON + 3 * DAY)["state"] == "begun" and state(NOON + 3 * DAY)["right"] == 0
    tried(progress, made[0], NOON + 4 * DAY)
    tried(progress, made[1], NOON + 5 * DAY)
    assert state(NOON + 5 * DAY)["state"] == "holds"
    # What was typed was no guess, however shy.
    other = course["steps"][1]["id"]
    written = [number(other, "11"), number(other, "12")]
    progress.add(written)
    tried(progress, written[0], NOON, sure=False)
    tried(progress, written[1], NOON + DAY, sure=False)
    assert progress.states(course, NOON + DAY)[other]["state"] == "holds"


def test_several_right_ones_are_chosen_among_others(course, progress):
    step = course["steps"][0]["id"]
    raw = {"kind": "pick", "text": "Which of these numbers are even?", "options": ["2", "3", "4", "5", "7", "9"], "answer": ["2", "4"], "hints": ["Divide each by two."]}
    task = study.clean_task(raw, step, course)
    assert sorted(task["options"]) == raw["options"] and sorted(task["answer"]) == ["2", "4"] and study.said(task) in {"2; 4", "4; 2"}
    seen = study.shown(task)
    assert seen["pick"] == 2 and "answer" not in seen
    for typed, verdict in ((["4", "2"], "right"), (["2"], "wrong"), (["2", "4", "5"], "wrong"), (["2", "3"], "wrong"), ([], "unread"), ("2", "unread")):
        assert study.judge(task, typed) == verdict, typed
    assert sorted(study.clean_task({**raw, "answer": [0, 2]}, step, course)["answer"]) == ["2", "4"] == sorted(study.clean_task({**raw, "answer": ["A", "c"]}, step, course)["answer"])
    for wrong, why in (({"answer": ["2"]}, "noAnswer"), ({"answer": ["2", "4", "3", "5", "7"]}, "noAnswer"), ({"answer": ["2", "8"]}, "noAnswer"), ({"options": ["2", "3", "4"]}, "options")):
        with pytest.raises(study.Unfit) as told:
            study.clean_task({**raw, **wrong}, step, course)
        assert told.value.key == why
    # Two of six by "I think so" may be a guess as well.
    progress.add([task])
    tried(progress, task, NOON, sure=False)
    assert progress.states(course, NOON)[step]["right"] == 0


def test_an_answer_that_can_be_copied_out_of_the_text_is_none(course):
    """A short word stands in many an honest text; what gives it away is that it stands there among the same words."""
    step = course["steps"][0]["id"]
    make = lambda text, answer, **more: study.clean_task({"kind": "type", "text": text, "answer": answer, **more}, step, course)  # noqa: E731
    for text, answer in (("Вставь в пропуск нужное слово из образца. Вопрос: What is your favourite drink? Образец: My favourite drink is tea. Ответ: My favourite drink ____ tea.", "is"),
                         ("He is at home. Fill in: He ___ at home.", "is"), ("We go to school. They ___ to school every day.", "go")):
        with pytest.raises(study.Unfit) as told:
            make(text, answer)
        assert told.value.key == "answerInText", text
    for text, answer in (("What is your favourite drink? My favourite drink ___ tea.", "is"), ("She is a doctor. He ___ a teacher.", "is"), ("I go to school by bus. She ___ to work by car.", "goes")):
        assert make(text, answer)["answer"] == answer
    with pytest.raises(study.Unfit):
        study.clean_task({"kind": "gaps", "text": "It is a cat. It ___ a cat and ___ is black.", "answers": ["is", "it"]}, step, course)


IDLE = {"kind": "type", "text": "Короткое приветствие в чате это 2–3 маленьких предложения. Какое самое большое число предложений? Ответь одним числом.", "answer": "3"}


def test_a_task_of_a_language_course_has_that_language_in_it(course):
    """The number of sentences in a greeting is no English."""
    step, english = course["steps"][0]["id"], {**course, "subject": "en"}
    with pytest.raises(study.Unfit) as told:
        study.clean_task(IDLE, step, english)
    assert told.value.key == "idle"
    for text, answer in (("Напиши по-английски слово «кошка»", "cat"), ("Запиши цифрами: seventeen", "17")):
        assert study.clean_task({"kind": "type", "text": text, "answer": answer}, step, english)
    # Where the letters cannot tell, or no language is learned, it is not for the program to judge.
    for other in (course, {**course, "subject": "uk"}, {**course, "language": "de", "subject": "en"}):
        assert study.clean_task(IDLE, step, other)


def test_steps_to_choose_from_stand_as_they_are_counted(course):
    step = course["steps"][0]["id"]
    for _again in range(6):  # whatever the draw
        one = study.clean_task({"kind": "choose", "text": "В каком шаге ошибка?", "options": ["Шаг 3", "Шаг 1", "Шаг 10", "Шаг 2"], "answer": "Шаг 10"}, step, course)
        assert one["options"] == ["Шаг 1", "Шаг 2", "Шаг 3", "Шаг 10"] and study.said(one) == "Шаг 10"
    several = {tuple(study.clean_task({"kind": "choose", "text": "Когда основан Рим?", "options": ["753 год до н.э.", "509 год до н.э.", "753 год н.э."], "answer": 0}, step, course)["options"]) for _again in range(12)}
    assert len(several) > 1


def test_what_a_program_prints_has_its_point(course):
    """print(12 / 4) shows 3.0. Who writes 3 has counted right and not said what stands on the screen: a lesson that had just
    taught this took it for right."""
    code = {**course, "steps": [{**step, "kind": "computer"} for step in course["steps"]]}
    step, say = course["steps"][0]["id"], "Деление всегда даёт число с точкой."
    make = lambda course, key="3.0": study.clean_task({"kind": "number", "text": "Что выведет команда?\n\nprint(12 / 4)", "answer": key, "check": {"kind": "number", "expr": "12/4", "answer": key},  # noqa: E731
                                                       "traps": [{"answer": "3", "say": say}, {"answer": "8", "say": "Это разность."}]}, step, course)
    tried = lambda task: [study.judge(task, typed) for typed in ("3.0", "3,0", "3", " 3 ", "6/2", "8")]  # noqa: E731
    assert tried(make(code)) == ["right", "right", "almost", "almost", "right", "wrong"]
    assert study.trap_of(make(code), "3") == say and study.trap_of(make(code), "8") == "Это разность."
    # In sums it is one and the same, and a key without a point may be a slip of the model's: 3.0 is right then.
    assert tried(make(course)) == tried(make(code, "3")) == ["right"] * 5 + ["wrong"]
    assert [trap["answer"] for trap in make(course)["traps"]] == ["8"]
    assert "point" not in study.shown(make(code))  # the page is not told what the key looks like


def test_in_a_program_every_sign_counts(course):
    """Of real tasks seven good ones were thrown out, and Print("x") would have been as right as print("x")."""
    course = {**course, "steps": [{**step, "kind": "computer"} for step in course["steps"]]}
    step = course["steps"][0]["id"]
    make = lambda **raw: study.clean_task(raw, step, course)  # noqa: E731
    one = make(kind="choose", text="Выбери строку, которая выведет Добрый день.", options=['print("Добрый день")', "print(Добрый день)", 'print "Добрый день"', 'Print("Добрый день")'], answer='print("Добрый день")')
    assert study.judge(one, 'print("Добрый день")') == "right" and all(study.judge(one, option) == "wrong" for option in one["options"] if option != 'print("Добрый день")')
    many = make(kind="pick", text="Отметь все строки, которые выведут Да.", options=['print("Да")', "print('Да')", "print(Да)", 'print("да")', 'print("Да"'], answer=['print("Да")', "print('Да')"])
    assert study.judge(many, ["print('Да')", 'print("Да")']) == "right" and study.judge(many, ['print("Да")', 'print("да")']) == "wrong"
    gap = make(kind="type", text='Впиши название команды:\n\n___("Стоп")', answer="print")
    # Another case is worth another look; spaces and the kind of quotes are nothing.
    assert [study.judge(gap, typed) for typed in ("print", "Print", "input")] == ["right", "almost", "wrong"]
    whole = make(kind="type", text="Выведи на экран слово Ура!", answer='print("Ура!")')
    assert [study.judge(whole, typed) for typed in ("print('Ура!')", 'print( "Ура!" )', 'print("ура!")', "print(Ура!)")] == ["right", "right", "almost", "wrong"]
    # What is to be shown on the screen may stand in the text: the program around it is what is asked for.
    assert make(kind="gaps", text='Выведи Утро и День:\n\nprint("Утро")\n___("___")', answers=[["print"], ["День"]])


def test_lines_of_a_program_keep_their_breaks_and_spaces(course):
    """A line without the spaces it begins with is another program, and two lines in one are none."""
    course = {**course, "steps": [{**step, "kind": "computer"} for step in course["steps"]]}
    step = course["steps"][0]["id"]
    make = lambda **raw: study.clean_task(raw, step, course)  # noqa: E731
    loop, flat = "for i in range(3):\n    print(i)", "for i in range(3):\nprint(i)"
    one = make(kind="choose", text="Какая программа выведет 0, 1 и 2?", options=[flat, loop, "for i in range(3)\n    print(i)"], answer=loop)
    assert [study.judge(one, option) for option in (loop, flat)] == ["right", "wrong"]
    many = make(kind="pick", text="Какие программы выведут 0, 1 и 2?", options=[flat, loop, loop.replace("    ", "  "), loop.replace("(3)", "(2)")], answer=[loop, loop.replace("    ", "  ")])
    assert study.judge(many, many["answer"]) == "right" and study.judge(many, [loop, flat]) == "wrong"
    order = make(kind="order", text="Расставь строки: программа выводит 0, 1, 2 и слово Готово.", items=["for i in range(3):", "\tprint(i)", 'print("Готово")'])
    assert study.shown(order)["code"] and study.judge(order, ["for i in range(3):", "    print(i)", 'print("Готово")']) == "right"
    assert study.said(order) == 'for i in range(3):\n    print(i)\nprint("Готово")'
    steps = make(kind="order", text="Расставь шаги проверки программы.", items=["Запусти  файл.", "Введи число.", "Сравни с суммой."])
    assert "code" not in study.shown(steps) and study.said(steps) == "Запусти файл. → Введи число. → Сравни с суммой."
    query = make(kind="order", text="Расставь части запроса.", items=["SELECT name", "FROM users", "WHERE age > 18", "ORDER BY name"])
    assert study.shown(query)["lines"] and study.said(query).split("\n") == query["items"]
    built = make(kind="build", text="Собери программу, которая выводит Да.", items=["x = 1", "if x:", '    print("Да")'], extra=['    Print("Да")'])
    assert [study.judge(built, typed) for typed in (built["items"], ["x = 1", "if x:", '    Print("Да")'])] == ["right", "wrong"]
    assert study.said(built) == 'x = 1\nif x:\n    print("Да")'


def test_nothing_is_cut_in_the_middle_of_a_word(course):
    """A pair ended in "the catalogue and the login of the a"."""
    step, long = course["steps"][0]["id"], "Перед глубоким тестированием новой сборки разработчик просит за пять минут убедиться, что открывается каталог и вход в аккаунт"
    pairs = [[long, "Smoke"], ["Кнопка видна", "UI"], ["Заказ сохраняется", "Функциональное"]]
    assert study.clean_task({"kind": "match", "text": "Соотнеси проверки с видами.", "pairs": pairs}, step, course)["pairs"] == pairs
    assert study.line("один два три четыре", 12) == "один два…" and study.block("Первая строка.\n\nВторая строка", 22) == "Первая строка.…" and len(study.line("щ" * 50, 12)) == 12
    # An answer is compared: it is whole, or it is none.
    with pytest.raises(study.Unfit) as told:
        study.clean_task({"kind": "type", "text": "Что скажет продавец в конце?", "answer": "слово " * 40}, step, course)
    assert told.value.key == "noAnswer"


def test_a_gap_that_takes_almost_anything_teaches_nothing(course):
    step = course["steps"][0]["id"]
    make = lambda *row: study.clean_task({"kind": "gaps", "text": "Открывается ___. Письмо уходит на ___.", "answers": [list(row), ["почту"]]}, step, course)  # noqa: E731
    assert make("кабинет", "личный кабинет")
    with pytest.raises(study.Unfit) as told:
        make("личный кабинет", "кабинет", "профиль", "страница профиля", "следующая страница", "главная страница")
    assert told.value.key == "several"


def test_a_valence_may_be_written_as_the_lesson_writes_it(course):
    """Chemistry writes it as II, and so does whoever learns it. Where the numeral is the very thing to be read, it is no answer."""
    step = course["steps"][0]["id"]
    make = lambda text, answer: study.clean_task({"kind": "number", "text": text, "answer": answer, "check": {"kind": "number", "expr": answer, "answer": answer}}, step, course)  # noqa: E731
    iron = make("Найди валентность железа в Fe₂O₃.", "3")
    assert [study.judge(iron, typed) for typed in ("III", "Ⅲ", "ІІІ", "iii", "3", "II", "IIII", "abc")] == ["right"] * 5 + ["wrong", "unread", "unread"]
    assert study.judge(make("Какое число записано: XIV?", "14"), "XIV") == "unread"


def test_things_to_be_put_in_order_do_not_stand_in_order_in_the_text(course):
    step = course["steps"][0]["id"]
    lines = ["— Buenos días. Me llamo Ana.", "— Buenos días, Ana. Me llamo Rosa.", "— Mucho gusto, Rosa."]
    make = lambda text, items=lines: study.clean_task({"kind": "order", "text": text, "items": items}, step, course)  # noqa: E731
    assert make("Put the lines in the right order.\n\n" + "\n".join(lines))["text"] == "Put the lines in the right order."
    with pytest.raises(study.Unfit) as told:
        make("Расставь действия: скобки, умножение, сложение", ["скобки", "умножение", "сложение"])
    assert told.value.key == "answerInText"
    assert make("Расставь действия: сложение, скобки, умножение", ["скобки", "умножение", "сложение"]) and make("Расставь по росту: 3, 1, 2", ["1", "2", "3"])
    with pytest.raises(study.Unfit):
        study.clean_task({"kind": "build", "text": "Собери фразу: I like tea", "items": ["I", "like", "tea"], "extra": ["likes"]}, step, course)


def test_what_was_made_before_is_looked_through_again(course, progress):
    step, course = course["steps"][0]["id"], {**course, "subject": "en"}
    good = study.clean_task({"kind": "type", "text": "She is a doctor. He ___ a teacher.", "answer": "is"}, step, course)
    bad = {**good, "id": study.fresh("t"), "text": "He is at home. Fill in: He ___ at home."}
    idle = {**good, "id": study.fresh("t"), **IDLE}
    old = {key: value for key, value in {**good, "id": study.fresh("t"), "text": "They ___ at home now.", "answer": "are"}.items() if key != "rules"}
    known = {**bad, "id": study.fresh("t")}
    progress.add([good, bad, idle, old, known])
    progress.tried(known, now=NOON - DAY)
    lesson = {"id": "l1", "minutes": 25, "made": NOON, "began": 0.0, "done": {known["id"]: {"tries": 1}}, "instead": {}, "stages": [{"kind": "practice", "step": step, "tasks": [known["id"], idle["id"], good["id"]]}, {"kind": "result"}]}
    progress.save_lesson(lesson, "going")
    progress.tidy(course)
    # What nobody has seen is made anew by today's rules; what teaches nothing does not come back, and what was done with it stays.
    assert [task["id"] for task in progress.unseen()] == [good["id"]] and progress.card(known["id"]) is None and len(progress.tries()) == 1
    assert progress.open_lesson()["stages"][0]["tasks"] == [known["id"], good["id"]]
    # A new thing with no task left to it waits for the next lesson.
    progress.save_lesson({**lesson, "stages": [{"kind": "recall", "tasks": [known["id"]]}, {"kind": "new", "step": step}, {"kind": "practice", "step": step, "tasks": [idle["id"]]}, {"kind": "result"}]}, "going")
    progress.add([idle])
    progress.tidy(course)
    assert [stage["kind"] for stage in progress.open_lesson()["stages"]] == ["recall", "result"]
    # One that was not begun is put away as a whole.
    progress.add([bad])
    progress.save_lesson({**lesson, "done": {}, "stages": [{"kind": "practice", "step": step, "tasks": [bad["id"], good["id"]]}, {"kind": "result"}]}, "ready")
    progress.tidy(course)
    assert progress.open_lesson() is None


def test_a_text_with_gaps_and_a_phrase_out_of_pieces(course):
    step = course["steps"][0]["id"]
    task = study.clean_task({"kind": "gaps", "text": "I have ______ here ___ 2019.", "answers": [["been", "lived"], "since"]}, step, course)
    assert task["text"] == "I have ___ here ___ 2019." and task["gaps"] == [["been", "lived"], ["since"]] and study.shown(task)["gaps"] == 2 and "answers" not in study.shown(task)
    for typed, verdict in ((["been", "since"], "right"), (["Lived", " since "], "right"), (["been", "for"], "wrong"), (["been", ""], "unread"), (["been"], "unread")):
        assert study.judge(task, typed) == verdict, typed
    assert study.filled(task, ["been", "for"]) == [True, False] and study.said(task) == "been; since"
    assert study.judge(study.widened(task, ["2: from"]), ["been", "from"]) == "right"
    task = study.clean_task({"kind": "build", "text": "Say it in English: я пошёл домой вчера", "items": ["I", "went", "home", "yesterday"], "extra": ["go", "house"], "also": ["Yesterday I went home."]}, step, course)
    assert sorted(task["options"]) == ["I", "go", "home", "house", "went", "yesterday"] and task["options"][:4] != task["items"]
    for typed, verdict in ((["I", "went", "home", "yesterday"], "right"), (["yesterday", "I", "went", "home"], "right"), (["I", "go", "home", "yesterday"], "wrong"), (["I", "went", "home"], "wrong"), ([], "unread")):
        assert study.judge(task, typed) == verdict, typed
    task = study.clean_task({"kind": "write", "text": "Write a function that doubles a number", "points": ["it takes one number", "it gives twice as much"], "sample": "def twice(n):\n    return 2 * n", "code": True}, step, course)
    assert study.judge(task, "def f(x): return x + x") == "model" and "    return" in study.said(task) and study.shown(task)["code"] is True
    for raw, why in (({"kind": "gaps", "text": "Only one ___ is here now", "answers": ["gap"]}, "noAnswer"), ({"kind": "gaps", "text": "Take ___ of ___, the salt", "answers": ["some", "salt"]}, "answerInText"),
                     ({"kind": "build", "text": "Put it together", "items": ["the", "cat", "the"], "extra": []}, "options"), ({"kind": "write", "text": "Write something short", "points": ["one", "two"]}, "noAnswer")):
        with pytest.raises(study.Unfit) as told:
            study.clean_task(raw, step, course)
        assert told.value.key == why, raw


def test_each_plain_way_brings_a_richer_one(course):
    assert study.ways({"by": ["choose", "number"]}) == ["choose", "pick", "number"] and study.ways({"by": ["type", "order"]}) == ["type", "gaps", "order", "build"]
    assert study.ways({"by": ["type", "choose"], "kind": "computer"}) == ["type", "gaps", "choose", "pick", "write"]  # a program is learned by writing one
    # In a foreign language phrases are built and written, not only words filled in.
    assert study.ways({"by": ["type"], "kind": "understand"}, {"subject": "en"}) == ["type", "gaps", "build", "order", "write"] and study.ways({"by": ["explain", "do"]}) == ["explain", "write", "do"]
    assert study.ways({"by": ["type"], "kind": "remember"}, {"subject": "en"}) == ["type", "gaps", "build", "order"]


def test_of_the_pairs_some_may_be_unknown(course):
    task = study.clean_task({"kind": "match", "text": "Match each word with its translation", "pairs": [["cat", "кот"], ["dog", "собака"], ["bird", "птица"]]}, course["steps"][0]["id"], course)
    assert study.judge(task, {"cat": "кот", "dog": study.DUNNO, "bird": "птица"}) == "opened"
    assert study.judge(task, {"cat": "кот", "dog": "птица", "bird": "собака"}) == "wrong" and study.judge(task, {}) == "unread"


def test_help_and_the_same_task_twice_prove_nothing(course, progress):
    step = course["steps"][0]["id"]
    one, two = number(step), number(step, "8")
    progress.add([one, two])
    tried(progress, one, NOON, help_=1)
    tried(progress, two, NOON + DAY, help_=2)
    assert progress.states(course, NOON + DAY)[step]["state"] == "begun"
    tried(progress, one, NOON + 2 * DAY)
    tried(progress, one, NOON + 3 * DAY)
    assert progress.states(course, NOON + 3 * DAY)[step]["state"] == "begun"
    tried(progress, two, NOON + 4 * DAY)
    assert progress.states(course, NOON + 4 * DAY)[step]["state"] == "holds"


def test_the_card_follows_the_first_try_only(course, progress):
    task = number(course["steps"][0]["id"])
    progress.add([task])
    card = tried(progress, task, NOON, "wrong", sure=True)
    assert card["due"] == study.dawn(NOON) + DAY
    again = tried(progress, task, NOON + 30, "right", first=False)
    assert again["due"] == card["due"]
    assert progress.due(NOON) == [] and progress.due(NOON + DAY) == [task["id"]]


# A lesson ------------------------------------------------------------------------------------------------------------------
def test_a_mistake_that_was_none_is_taken_back(course, progress):
    step = course["steps"][0]["id"]
    one, other, due = gap(step), gap(step, text="I have lived here ___ May."), gap(step, text="He has been ill ___ Monday.")
    progress.add([one, other, due])
    progress.tried(due, now=NOON - 3 * DAY)
    progress.save_lesson({"id": "l1", "made": NOON, "stages": [], "instead": {one["id"]: due["id"]}}, "going")
    progress.tried(one, lesson="l1", typed="ever since then", verdict="wrong", now=NOON, stands_for=due["id"])
    assert progress.mistakes(course, NOON) and progress.card(one["id"])["lapses"] == 0 and progress.card(due["id"])["lapses"] == 1
    progress.pardon(one["id"], "l1")
    # The try is right, and both cards are as if it had been from the beginning.
    assert not progress.mistakes(course, NOON) and progress.tries()[-1]["verdict"] == "right"
    progress.tried(other, lesson="l1", typed="since", now=NOON)
    assert progress.card(one["id"])["due"] == progress.card(other["id"])["due"] and progress.card(due["id"])["lapses"] == 0 and progress.card(due["id"])["reps"] == 2


def test_what_an_earlier_version_took_for_a_mistake_is_looked_at_again(course, progress):
    step = course["steps"][0]["id"]
    listed, one = gap(step, answer="2, 3, 1", text="Расставь по порядку: 1) tea 2) Hi 3) Anna"), gap(step)
    progress.add([listed, one])
    progress.tried(listed, typed="231", verdict="wrong", now=NOON)
    progress.tried(one, typed="for", verdict="wrong", now=NOON)
    progress.reconsider()
    assert [one["verdict"] for one in progress.tries()] == ["right", "wrong"]


def test_the_first_lesson_asks_for_tasks_and_is_built_of_what_there_is(course, progress):
    first = course["steps"][0]["id"]
    plan = progress.plan(course, 25, NOON)
    assert plan["step"] == first and not plan["recall"] and plan["missing"][first] >= 6
    lesson = progress.lesson(course, plan, NOON)
    assert lesson is None  # nothing to show yet
    progress.add([number(first, str(answer)) for answer in range(20, 28)])
    progress.keep("idea:" + first, {"ask": "Как меняется путь?", "say": "Производная это скорость.", "example": []})
    lesson = progress.lesson(course, progress.plan(course, 25, NOON, parts=1), NOON)
    assert [stage["kind"] for stage in lesson["stages"]] == ["new", "practice", "result"]
    assert 4 <= len(lesson["stages"][1]["tasks"]) <= 8
    assert progress.plan(course, 25, NOON, parts=1)["missing"] == {}


def test_the_next_lesson_begins_with_what_is_due_and_goes_one_step_on(course, progress):
    one, two = course["steps"][0]["id"], course["steps"][1]["id"]
    done = [number(one, str(answer)) for answer in range(20, 24)]
    progress.add(done + [number(two, str(answer)) for answer in range(30, 38)] + [number(one, str(answer)) for answer in range(40, 44)])
    for task in done:
        tried(progress, task, NOON, "wrong" if task is done[0] else "right")
    plan = progress.plan(course, 25, NOON + DAY)
    assert plan["step"] == two and plan["recall"]
    stages = {stage["kind"]: stage for stage in progress.lesson(course, plan, NOON + DAY)["stages"]}
    # What was missed yesterday comes back in another form: a task of the same step not seen before.
    back = [progress.task(identifier) for identifier in stages["recall"]["tasks"]]
    assert back[0]["step"] == one and back[0]["id"] not in {task["id"] for task in done}
    shown = [identifier for stage in stages.values() for identifier in stage.get("tasks", [])]
    assert len(shown) == len(set(shown))


def test_another_lesson_has_other_tasks_and_may_be_about_what_the_learner_picks(course, progress):
    first, second = (step["id"] for step in course["steps"][:2])
    progress.add([number(first, str(n)) for n in range(20, 32)])
    plan = progress.plan(course, 25, NOON)
    shown = {one for stage in progress.lesson(course, plan, NOON)["stages"] for one in stage.get("tasks", ())}
    progress.put_aside(shown)
    again = progress.lesson(course, progress.plan(course, 25, NOON), NOON)
    other = {one for stage in again["stages"] for one in stage.get("tasks", ())}
    assert other and not other & shown
    # The learner's own choice goes before the order of the map, whatever it leans on.
    plan = progress.plan(course, 25, NOON, chosen=second)
    assert plan["step"] == second and plan["fresh"] and plan["missing"][second] == plan["practice"]
    # What was begun already is practised further, and is not told as new.
    progress.tried(progress.task(next(iter(shown))), now=NOON)
    plan = progress.plan(course, 25, NOON + DAY, chosen=first)
    assert plan["step"] == first and not plan["fresh"]
    lesson = progress.lesson(course, plan, NOON + DAY)
    assert [stage["kind"] for stage in lesson["stages"] if stage["kind"] != "recall"] == ["practice", "result"] and next(stage for stage in lesson["stages"] if stage["kind"] == "practice")["step"] == first
    progress.put_aside([])
    assert shown - {one["task"] for one in progress.tries()} <= {task["id"] for task in progress.unseen()}


def test_a_wish_changes_the_map_of_a_course_under_way(course, progress):
    ids = [step["id"] for step in course["steps"]]
    progress.add([number(ids[0])])
    progress.tried(progress.unseen()[0], now=NOON)
    states = progress.states(course, NOON)
    change = study.change({"add": [{"after": 1, "title": "Корни", "can": "считает корни", "by": ["number"], "needs": [1, 3]}, {"after": "", "title": "Производная"}, {"title": "В конце", "after": 99, "by": ["choose"]}, "x"],
                           "out": [1, "3", 77, "нет"], "every": " Побольше  про игры ", "say": "Добавлю корни."}, course, states)
    # Only what is not begun goes; what is there already is not added again.
    assert change["out"] == [ids[2]] and [step["title"] for step in change["add"]] == ["Корни", "В конце"] and change["every"] == "Побольше про игры" and change["say"] == "Добавлю корни."
    assert change["add"][0]["needs"] == [ids[0]] and change["add"][0]["after"] == ids[0]
    made = study.changed(course, change)
    assert [step["title"] for step in made["steps"]] == ["Производная", "Корни", "Произведение", "Решить вариант", "В конце"] and made["wishes"] == ["Побольше про игры"]
    assert len({step["id"] for step in made["steps"]}) == 5 and all("after" not in step for step in made["steps"]) and [step["week"] for step in made["steps"]] == sorted(step["week"] for step in made["steps"])
    assert not any(ids[2] in step["needs"] for step in made["steps"]) and [step["title"] for step in course["steps"]][1] == "Произведение"
    # A course keeps three steps at least.
    assert len(study.change({"out": [2, 3, 4], "say": "Уберу."}, course, states)["out"]) == 1
    with pytest.raises(Unfit):
        study.change({"add": [], "out": [], "every": "", "say": ""}, course, states)
    assert "wishes" not in study.shared(made, progress)["course"]


def test_a_lesson_is_as_long_as_it_says_for_whoever_learns_it(course, progress):
    """What a lesson holds goes by the learner's own pace, and what it says of its length is true."""
    ids = [step["id"] for step in course["steps"]]
    assert [row["step"] for row in progress.plan(course, 10, NOON)["parts"]] == ids[:1] and progress.tempo() == 0.6
    plan = progress.plan(course, 25, NOON)
    assert [row["step"] for row in plan["parts"]] == ids[:2] and set(plan["missing"]) == set(ids[:2])
    assert len(progress.plan(course, 25, NOON, parts=1)["parts"]) == 1
    progress.add([number(ids[0], str(n)) for n in range(20, 40)] + [number(ids[1], str(n)) for n in range(40, 60)])
    usual = progress.lesson(course, plan, NOON)
    assert [stage["kind"] for stage in usual["stages"]] == ["new", "practice", "new", "practice", "result"] and 15 <= usual["takes"] <= 27
    # A quick learner is told that the same takes them less.
    for task in [number(ids[0], str(n)) for n in range(60, 70)]:
        progress.add([task])
        progress.tried(task, seconds=30, now=NOON - 9 * DAY)
    quick = progress.lesson(course, {**plan, "recall": [], "mixed": []}, NOON)
    assert progress.tempo() == 0.25 and quick["takes"] < usual["takes"]


def test_after_a_break_nothing_new_until_the_debt_is_small(course, progress):
    one = course["steps"][0]["id"]
    done = [number(one, str(answer)) for answer in range(20, 60)]
    progress.add(done)
    for task in done:
        tried(progress, task, NOON)
    plan = progress.plan(course, 25, NOON + 20 * DAY)
    assert plan["step"] == "" and plan["debt"] == 40 and 0 < len(plan["recall"]) < 20  # as much as fits the minutes, never the whole wall


def test_a_short_day_is_short_and_a_trial_too(course, progress):
    first = course["steps"][0]["id"]
    progress.add([number(first, str(answer)) for answer in range(20, 30)])
    lesson = progress.lesson(course, progress.plan(course, 5, NOON), NOON)
    assert len(lesson["stages"][[stage["kind"] for stage in lesson["stages"]].index("practice")]["tasks"]) <= 3


# What it shows ---------------------------------------------------------------------------------------------------------------
def test_the_week_and_the_journal(course, progress):
    one = course["steps"][0]["id"]
    task = number(one)
    progress.add([task])
    for shift in (0, 1, 3):
        tried(progress, task, NOON + shift * DAY, "wrong" if shift < 3 else "right", lesson=f"l{shift}")
    week = progress.week(NOON + 4 * DAY)
    assert [day["on"] for day in week] == [True, True, False, True, False, False, False] and week[4]["today"] and [day["ahead"] for day in week][5:] == [True, True]
    row = progress.mistakes(course, NOON + 4 * DAY)[0]
    assert row["title"] == "Производная" and row["typed"] == "?" and row["answer"] == "6" and row["count"] == 2


def test_what_the_numbers_offer_to_change(course, progress):
    one, two = course["steps"][0]["id"], course["steps"][1]["id"]
    assert progress.offers(course, NOON) == []
    tasks = [number(two, str(answer)) for answer in range(20, 26)]
    progress.add(tasks)
    for index, task in enumerate(tasks):
        tried(progress, task, NOON + index, "wrong")
    kinds = {offer["kind"]: offer for offer in progress.offers(course, NOON + 60)}
    assert kinds["split"]["step"] == two and kinds["split"]["count"] == 6 and kinds["back"]["step"] == one
    progress.answer_offer(kinds["split"]["id"], False, NOON + 60)
    assert "split" not in {offer["kind"] for offer in progress.offers(course, NOON + 120)}
    # What a model is worth here is counted, not supposed: of its tasks, how many passed.
    progress.counted("cheap-model", made=14, kept=4)
    assert next(offer for offer in progress.offers(course, NOON + 200) if offer["kind"] == "model")["values"] == {"model": "cheap-model", "kept": 4, "made": 14}


def test_the_way_to_a_day(course):
    course["until"] = (datetime.fromtimestamp(NOON) + timedelta(days=28)).date().isoformat()
    pace = study.pace(course, {step["id"]: {"state": "new"} for step in course["steps"]}, NOON)
    assert pace == {"days": 28, "left": 4, "lessons": 16, "fits": True}
    course["until"] = (datetime.fromtimestamp(NOON) + timedelta(days=5)).date().isoformat()
    assert study.pace(course, {step["id"]: {"state": "new"} for step in course["steps"]}, NOON)["fits"] is False


# A file for another person ------------------------------------------------------------------------------------------------------
def test_a_shared_course_carries_nothing_of_its_owner(course, progress):
    course["models"] = {"": {"connection": "c1", "model": "secret-model"}}
    task = number(course["steps"][0]["id"], source={"doc": "d1", "name": "Мой учебник.pdf", "page": 41, "quote": "производная это скорость"})
    progress.add([task])
    tried(progress, task, NOON, "wrong")
    text = json.dumps(study.shared(course, progress), ensure_ascii=False)
    for own in ("secret-model", "c1", "typed", "Мой учебник", "attempts"):
        assert own not in text
    arrived, tasks = study.arrived(json.loads(text))
    assert arrived["title"] == course["title"] and arrived["id"] != course["id"] and len(tasks) == 1 and tasks[0]["step"] == arrived["steps"][0]["id"]


@pytest.mark.parametrize("data", ["text", {}, {"format": "something else", "course": {}}, {"format": study.FORMAT, "course": {"steps": []}}])
def test_a_file_that_is_no_course_is_refused(data):
    with pytest.raises(Unfit):
        study.arrived(data)


def test_a_course_from_elsewhere_brings_no_more_than_a_course(course, progress):
    data = study.shared(course, progress)
    data["course"].update(models={"": {"model": "x"}}, command="rm -rf", ahead=True)
    data["tasks"] = [{"kind": "type", "text": "Впиши слово ___ сюда", "answer": "да", "run": "calc.exe", "step": data["course"]["steps"][0]["id"]}, {"kind": "bad"}]
    arrived, tasks = study.arrived(data)
    assert "command" not in arrived and arrived["models"] == {} and arrived["ahead"] is False and len(tasks) == 1 and "run" not in tasks[0]
