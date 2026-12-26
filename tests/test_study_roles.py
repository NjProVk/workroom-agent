"""What the models of a course are asked and how their replies are read (sim_gui/services/study_roles.py). No model here:
the replies are what models of several sizes have really sent, broken in the ways they break them."""
import json
import re

import pytest

from sim_gui.services import study, study_roles as roles
from sim_gui.services.study import Unfit

GIVEN = {"goal": "Сдать профильную математику", "level": "some", "minutes": 25, "days": 4, "language": "ru"}
MAP = {"title": "Профильная математика", "goal": "Решает задания второй части", "subject": "", "icon": "target", "steps": [
    {"title": "Производная произведения", "can": "находит производную произведения", "about": "Правило и три примера.", "kind": "understand", "by": ["number", "explain"], "needs": [], "week": 1},
    {"title": "Сложная функция", "can": "находит производную сложной функции", "about": "Что внутри, что снаружи.", "kind": "understand", "by": ["number"], "needs": [1], "week": 1},
    {"title": "Замена розетки", "can": "меняет розетку", "about": "Сеть 220 В.", "kind": "hands", "by": ["do", "choose"], "needs": [], "week": 2}], "cannot": ["Оформление проверит только учитель."], "promise": ["Двенадцать заданий первой части."]}


def course(**more):
    return {**study.clean_course(MAP, GIVEN), **more}


def said(messages):
    return "\n".join(row["content"] for row in messages)


# Reading what came ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    '{"tasks": [{"a": 1}]}', '```json\n{"tasks": [{"a": 1}]}\n```', 'Вот задания:\n{"tasks": [{"a": 1}]}\nУдачи!', '<think>{"no": 1}</think>\n{"tasks": [{"a": 1}]}',
    '{"tasks": [{"a": 1},]}', '[{"a": 1}]', '{"tasks": [{"a": 1}, {"a": 2, "text": "Реши ура'])
def test_the_tasks_of_a_reply_are_found_however_it_is_wrapped_or_cut(text):
    assert roles.read_tasks(text) == [{"a": 1}]


def test_signs_of_a_formula_do_not_break_the_reply():
    [task] = roles.read_tasks(r'{"tasks": [{"text": "Найди \(\frac{1}{2} \times 4\) и \sqrt{9}", "answer": "2"}]}')
    assert task["text"] == "Найди (1/2) × 4 и √(9)"
    assert roles.plain_signs(r"x^{2} \leq 5 \cdot \pi, \alpha \neq \beta") == "x^2 ≤ 5 · π, α ≠ β"
    assert roles.plain_signs("C:\\temp\\new и 50 $") == "C:\\temp\\new и 50 $"  # no formula at all


@pytest.mark.parametrize("text", ["", "Не могу помочь.", "<think>только мысли", '{"tasks": "нет"}', '{"tasks": [1, 2]}', '{"other": {}}'])
def test_a_reply_without_tasks_is_said_to_be_unread(text):
    with pytest.raises(Unfit) as told:
        roles.read_tasks(text)
    assert told.value.key == "unread"


def test_the_map_becomes_a_course_and_a_broken_one_does_not():
    made = roles.read_map("```\n" + json.dumps(MAP, ensure_ascii=False) + "\n```", GIVEN)
    assert [step["title"] for step in made["steps"]] == ["Производная произведения", "Сложная функция", "Замена розетки"]
    assert made["steps"][1]["needs"] == ["s1"] and made["steps"][2]["by"] == ["choose"] and made["minutes"] == 25
    for text, key in (("нет", "unread"), ('{"title": "x", "steps": [{"title": "one"}]}', "map")):
        with pytest.raises(Unfit) as told:
            roles.read_map(text, GIVEN)
        assert told.value.key == key


def test_an_idea_is_read_whole_or_not_at_all():
    told = {"before": "Как думаешь, почему?", "idea": "Производная показывает, как быстро растёт величина. " * 2, "example": {"text": "f = x²", "steps": ["2x"]}, "trap": "Не путай с самой функцией.", "quote": "", "doc": 0}
    idea = roles.read_idea(json.dumps(told, ensure_ascii=False), course())
    assert idea["before"] == told["before"] and idea["example"] == {"text": "f = x²", "steps": ["2x"]} and "quote" not in idea
    for broken in ({"idea": "Коротко."}, {**told, "idea": "日本語の説明がここに入ります。" * 5}):
        with pytest.raises(Unfit):
            roles.read_idea(json.dumps(broken, ensure_ascii=False), course())


# Asking ----------------------------------------------------------------------------------------------------------------
def test_the_map_is_asked_for_in_the_time_there_is_and_the_learners_language():
    asked = said(roles.ask_map({**GIVEN, "until": "2027-06-01"}, today="2026-12-24", passages=[{"name": "Учебник", "text": "Глава 1. Производная"}]))
    assert "Сдать профильную математику" in asked and "Russian" in asked and "Глава 1. Производная" in asked and "2027-06-01" in asked and '"ты"' in asked
    assert "nothing that anybody at this screen can do anyway" in asked
    assert "«После него умеешь:»" not in asked and '"После него умеешь:"' in said(roles.ask_map(GIVEN, today="2026-12-24", after="После него умеешь:"))
    few, many = (said(roles.ask_map({**GIVEN, "days": days}, today="2026-12-24")) for days in (1, 7))
    assert few != many and "Between 8 and" in few


def test_tasks_are_asked_only_in_the_ways_the_step_allows():
    made = course()
    asked = said(roles.ask_tasks(made, made["steps"][0], 5, asked=["Найди производную x·sin x"], wrong=[{"typed": "2x·cos x", "answer": "2x·sin x + x²·cos x"}]))
    assert '"kind":"number"' in asked and '"kind":"explain"' in asked and '"kind":"choose"' not in asked and '"kind":"do"' not in asked
    assert "Найди производную x·sin x" in asked and "2x·cos x" in asked and "Make 5 tasks" in asked
    risky = said(roles.ask_tasks(made, made["steps"][2], 3))
    assert '"kind":"do"' not in risky and "Theory only" in risky
    english = said(roles.ask_tasks({**made, "subject": "en"}, {**made["steps"][0], "by": ["type"]}, 4))
    assert "is in English" in english and "explanations are in Russian" in english


KEYS = {
    "choose": {"kind": "choose", "text": "Что показывает производная?", "options": ["Скорость роста", "Площадь", "Длину дуги"], "answer": "Скорость роста", "hints": ["ПОДСКАЗКА"], "steps": ["РЕШЕНИЕ"], "traps": [{"answer": "Площадь", "say": "ЛОВУШКА"}]},
    "type": {"kind": "type", "text": "I have known her ___ 2019.", "answer": "since", "also": ["ever since"], "hints": ["ПОДСКАЗКА"], "steps": ["РЕШЕНИЕ"], "traps": [{"answer": "for", "say": "ЛОВУШКА"}]},
    "number": {"kind": "number", "text": "Реши уравнение x² = 49, запиши больший корень.", "answer": "7", "check": {"kind": "number", "expr": "sqrt(49)", "answer": "7"}, "hints": ["ПОДСКАЗКА"], "steps": ["РЕШЕНИЕ"]},
    "order": {"kind": "order", "text": "Расставь по порядку.", "items": ["Первый", "Второй", "Третий"], "steps": ["РЕШЕНИЕ"]},
    "match": {"kind": "match", "text": "Соедини пары.", "pairs": [["dog", "собака"], ["cat", "кошка"], ["cow", "корова"]], "steps": ["РЕШЕНИЕ"]},
    "explain": {"kind": "explain", "text": "Почему производная константы равна нулю?", "points": ["Константа не меняется", "Производная показывает изменение"], "steps": ["РЕШЕНИЕ"]},
}


def task(kind, **more):
    return study.clean_task({**KEYS[kind], **more}, "s1")


@pytest.mark.parametrize("kind", KEYS)
def test_the_one_who_solves_blind_sees_no_key(kind):
    asked = said(roles.ask_blind(task(kind), course()))
    assert KEYS[kind]["text"] in asked and not any(word in asked for word in ("ПОДСКАЗКА", "РЕШЕНИЕ", "ЛОВУШКА"))
    if kind == "type":
        assert "since" not in asked
    if kind == "number":
        assert "sqrt(49)" not in asked and '"7"' not in asked
    if kind == "order":
        assert re.findall(r"^- (.+)$", asked, re.M) != KEYS[kind]["items"]
    if kind == "match":
        assert "dog = собака" not in asked


@pytest.mark.parametrize("kind,reply,verdict", [
    ("choose", {"answer": "Скорость роста", "also": [], "problem": None}, ("ok", "")),
    ("choose", {"answer": "Площадь"}, ("out", "another")),
    ("choose", {"answer": "Скорость роста", "also": ["Площадь"]}, ("out", "several")),
    ("type", {"best": "since", "all": ["since"]}, ("ok", "")),
    ("type", {"best": "for", "all": ["for"]}, ("out", "another")),
    ("type", {"best": "since", "all": ["since", "from"]}, ("ask", ["from"])),
    ("number", {"value": "7", "problem": None}, ("ok", "")),
    ("number", {"value": "-7"}, ("out", "another")),
    ("number", {"value": "7", "problem": "Данных не хватает"}, ("out", "problem")),
    ("order", {"order": ["Первый", "Второй", "Третий"], "also": False}, ("ok", "")),
    ("order", {"order": ["Второй", "Первый", "Третий"]}, ("out", "another")),
    ("order", {"order": ["Первый", "Второй", "Третий"], "also": True}, ("out", "several")),
    ("match", {"pairs": [["cat", "кошка"], ["dog", "собака"], ["cow", "корова"]]}, ("ok", "")),
    ("match", {"pairs": [["cat", "собака"], ["dog", "кошка"], ["cow", "корова"]]}, ("out", "another")),
    ("explain", {"wrong": [], "problem": None}, ("ok", "")),
    ("explain", {"wrong": [2], "problem": None}, ("out", "untrue")),
])
def test_the_blind_solution_decides(kind, reply, verdict):
    told = roles.read_blind(json.dumps(reply, ensure_ascii=False), task(kind))
    assert (told["say"], told.get("why") or told.get("others") or "") == verdict


def test_a_blind_reply_that_cannot_be_read_is_no_verdict():
    with pytest.raises(Unfit) as told:
        roles.read_blind("Ответ: семь", task("number"))
    assert told.value.key == "unread"


def test_other_answers_are_counted_one_by_one():
    asked = said(roles.ask_fair(task("type"), ["from", "after"], course()))
    assert "from" in asked and "after" in asked and "since" in asked
    assert roles.read_fair('{"count": [true, false]}', ["from", "after"]) == ["from"]
    assert roles.read_fair('{"count": {"from": false, "after": true}}', ["from", "after"]) == ["after"]
    with pytest.raises(Unfit):
        roles.read_fair("да", ["from"])


# In the lesson -----------------------------------------------------------------------------------------------------------
def test_an_explanation_stays_whole_but_for_the_answer():
    one = task("type")
    asked = said(roles.ask_say(one, "for", course()))
    assert "for" in asked and "never" in asked.casefold() and '"ты"' in asked
    assert roles.veiled("Подумай, что здесь: длительность или момент.", one) == ("Подумай, что здесь: длительность или момент.", False)
    assert roles.veiled("Здесь нужно «since», ведь это момент.", one) == ("Здесь нужно «___», ведь это момент.", True)
    assert roles.veiled("Верно, since стоит перед моментом.", one, "почему именно since?")[1] is False  # the learner's own word is no secret from them


@pytest.mark.parametrize("row, text, left", [
    # An answer that no English sentence does without: the explanation is there all the same.
    ({"kind": "type", "text": "What time do you get up? I get up ___ seven.", "answer": "at"}, "Вопрос значит «Во сколько ты встаёшь?». Перед часом ставят at: at six, at noon.", "Вопрос значит «Во сколько ты встаёшь?». Перед часом ставят ___: ___ six, ___ noon."),
    # What the task itself says may be read out.
    ({"kind": "type", "text": "She is a doctor. He ___ a teacher.", "answer": "is"}, "She is a doctor значит «Она врач». Значит, He is a teacher.", "She is a doctor значит «Она врач». Значит, He ___ a teacher."),
    (KEYS["choose"], "Верный вариант: скорость роста.", "Верный вариант: ___."), (KEYS["choose"], "Это не площадь: посмотри на смысл слова.", "Это не площадь: посмотри на смысл слова."),
    (KEYS["choose"], "Сравни: площадь, длину дуги и скорость роста меряют по-разному.", "Сравни: площадь, длину дуги и скорость роста меряют по-разному."),
    (KEYS["number"], "Корень из 49 = 7, проверь: 7² = 49.", "Корень из 49 = ___, проверь: 7² = 49."), (KEYS["order"], "Сначала Первый, потом Второй, потом Третий.", "Сначала Первый, потом ___, потом ___."),
    (KEYS["order"], "Третий идёт позже, чем Первый.", "Третий идёт позже, чем Первый."), (KEYS["match"], "dog это собака", "dog это собака"), (KEYS["match"], "dog это собака, а cat это кошка", "dog это собака, а cat это ___"),
    (KEYS["explain"], "Константа не меняется.", "Константа не меняется.")])
def test_of_every_kind_only_the_answer_is_cut_out(row, text, left):
    assert roles.veiled(text, study.clean_task(row, "s1")) == (left, left != text)


def test_an_explanation_is_held_against_the_points():
    one = task("explain")
    assert "Константа не меняется" in said(roles.ask_explained(one, "потому что она постоянна", course()))
    for reply, verdict in (({"said": [True, True], "wrong": "", "say": "Да."}, "right"), ({"said": [True, False], "wrong": "", "say": "Что показывает производная?"}, "almost"),
                           ({"said": [False, False], "wrong": "", "say": "Ещё раз."}, "wrong"), ({"said": [True, True], "wrong": "производная это площадь", "say": "Нет."}, "wrong")):
        told = roles.read_explained(json.dumps(reply, ensure_ascii=False), one)
        assert told["verdict"] == verdict and told["say"]


def test_the_teacher_sees_what_the_learner_sees():
    one, two, made = task("number"), task("choose"), course()
    talk = lambda question, stages, **more: roles.ask_talk(made, made["steps"][0], [{"role": "user", "content": "А это как?", "task": two["id"]}, {"role": "assistant", "content": "Смотри на рост."},  # noqa: E731
                                                          {"role": "user", "content": question, "task": one["id"]}], stages=stages, solution="Решение целиком", **more)
    told = talk("Какой ответ?", [("Практика", [(two, {"open": True, "typed": "Площадь"}), (one, {"shown_hints": ["Вспомни квадраты"], "typed": "-7"})])], task=one, written="49",
                idea={"before": "Что в квадрате даёт 49?", "idea": "Корень квадратного уравнения.", "example": {"text": "x² = 4", "steps": ["2 и -2"]}, "trap": "Их два."})
    system, last = told[0]["content"], told[-1]["content"]
    # The lesson by the numbers on the screen, with what was answered; what is not open yet has no key.
    assert "Практика:\n1. Что показывает производная?" in system and "they answered: Площадь; the right answer: Скорость роста" in system and "2. Реши уравнение" in system and "on the screen now" in system
    assert all(word in system for word in ("Корень квадратного уравнения", "Что в квадрате", "2 и -2", "Их два", "Решение целиком", "not open to them yet", "You are an AI"))
    assert all(word in last for word in ("Реши уравнение", "Вспомни квадраты", "-7", "49", "Какой ответ?")) and "The right answer" not in last and '"7"' not in system
    # Each earlier question says what it was about.
    assert told[1]["content"] == "[Практика, 1] А это как?" and told[2] == {"role": "assistant", "content": "Смотри на рост."}
    after = talk("Почему 7?", [("Практика", [(two, {}), (one, {"open": True, "typed": "7"})])], task=one)
    assert "The right answer: 7" in after[-1]["content"] and "not open to them yet" not in after[0]["content"]
    # Of what is to be chosen, put in order or matched the teacher sees every part.
    for kind, parts in (("choose", ["Площадь", "Длину дуги", "Скорость роста"]), ("order", ["Первый", "Второй", "Третий"]), ("match", ["cow", "корова"])):
        assert all(part in roles.on_screen(task(kind), {}) for part in parts)


def test_every_language_of_the_app_has_its_name_and_its_way_to_address():
    from pathlib import Path
    for path in (Path(roles.__file__).parents[1] / "frontend" / "locales").glob("*.json"):
        assert path.stem in roles.LANGUAGES, path.stem
    assert roles.language("ka") == "Georgian" and "xx" in roles.language("xx")


def test_the_checker_has_to_find_the_very_same_several():
    course = study.clean_course({"title": "Numbers", "steps": [{"title": f"Step {n}", "can": "counts", "about": "counting", "by": ["choose"]} for n in range(4)]}, {"goal": "count", "language": "en"})
    step = course["steps"][0]
    task = study.clean_task({"kind": "pick", "text": "Which of these numbers are even?", "options": ["2", "3", "4", "5", "7", "9"], "answer": ["2", "4"]}, step["id"], course)
    assert '"kind":"pick"' in roles.ask_tasks(course, step, 3)[0]["content"]  # wherever one answer may be chosen, several may
    asked = roles.ask_blind(task, course)
    assert "every option that is right" in asked[0]["content"] and "- 7" in asked[1]["content"] and "2; 4" not in asked[1]["content"]
    assert roles.read_blind('{"all": ["4", "2"], "problem": null}', task) == {"say": "ok"}
    for text in ('{"all": ["2"], "problem": null}', '{"all": ["2", "4", "9"], "problem": null}'):
        assert roles.read_blind(text, task)["why"] == "another"
    # The Teacher may speak of one of them, or of everything there is, and does not name just the right ones.
    task = study.clean_task({"kind": "pick", "text": "Which of these are animals?", "options": ["horse", "eagle", "granite", "poplar", "copper"], "answer": ["horse", "eagle"]}, step["id"], course)
    assert roles.veiled("Think of what a horse does and a stone does not.", task)[1] is False and roles.veiled("These are the horse and the eagle.", task) == ("These are the ___ and the ___.", True)


def test_gaps_pieces_and_texts_are_checked_blind():
    course = study.clean_course({"title": "English", "subject": "en", "steps": [{"title": f"Step {n}", "can": "says it", "about": "Present Perfect", "by": ["type", "explain"]} for n in range(4)]}, {"goal": "English", "language": "en"})
    step = course["steps"][0]
    asked = roles.ask_tasks(course, step, 3)[0]["content"]
    assert all(f'"kind":"{kind}"' in asked for kind in ("type", "gaps", "build", "explain", "write"))
    gaps = study.clean_task({"kind": "gaps", "text": "I have ___ here ___ 2019.", "answers": [["been"], ["since"]]}, step["id"], course)
    assert roles.read_blind('{"gaps": [["been"], ["since"]], "problem": null}', gaps) == {"say": "ok"}
    assert roles.read_blind('{"gaps": [["been", "lived"], ["since"]], "problem": null}', gaps) == {"say": "ask", "others": ["1: lived"]}
    assert roles.read_blind('{"gaps": [["been; lived"], ["since"]], "problem": null}', gaps) == {"say": "ask", "others": ["1: lived"]}
    assert roles.read_blind('{"gaps": [["been"], ["for"]], "problem": null}', gaps)["why"] == "another" and roles.read_blind('{"gaps": [["been"]], "problem": null}', gaps)["why"] == "another"
    build = study.clean_task({"kind": "build", "text": "Say it in English: я пошёл домой", "items": ["I", "went", "home"], "extra": ["go"]}, step["id"], course)
    assert "Pieces:" in roles.ask_blind(build, course)[1]["content"] and roles.read_blind('{"order": ["I", "went", "home"], "others": [], "problem": null}', build) == {"say": "ok"}
    assert roles.read_blind('{"order": ["I", "go", "home"], "others": [], "problem": null}', build)["why"] == "another"
    write = study.clean_task({"kind": "write", "text": "Write two sentences about yesterday", "points": ["two sentences", "the past"], "sample": "I went home. I slept."}, step["id"], course)
    assert "I slept" in roles.ask_blind(write, course)[1]["content"] and roles.read_blind('{"wrong": [2], "problem": null}', write)["why"] == "untrue"
    told = roles.ask_explained(write, "I goed home.", course)
    assert "nobody has to write its words" in told[0]["content"] and "I goed home." in told[1]["content"]
    assert roles.veiled("It is: been.", gaps)[0] == "It is: ___." and roles.veiled("Say: I went home!", build)[0] == "Say: ___!" and roles.veiled("Look at the time.", gaps)[1] is False


def test_a_task_that_trains_nothing_is_thrown_out():
    made = course()
    step, one = made["steps"][0], task("type")
    asked = roles.ask_blind(one, made)
    assert step["can"] in asked[1]["content"] and '"trains":true' in asked[0]["content"] and '"best"' in asked[0]["content"]
    assert roles.read_blind('{"best": "since", "all": ["since"], "problem": null, "trains": false}', one) == {"say": "out", "why": "idle", "detail": ""}
    assert roles.read_blind('{"best": "since", "all": ["since"], "problem": null, "trains": true}', one) == {"say": "ok"}
    # A task that does not say its kind is told by what it is made of; a kind of its own invention is put right the same way.
    rows = [{"options": ["a", "b"], "answer": "a"}, {"options": ["a", "b"], "answer": ["a"]}, {"answers": [["a"]]}, {"items": ["a"], "extra": []}, {"items": ["a"]}, {"answer": "1", "check": {}}, {"answer": "a"}, {"text": "?"}, {"kind": "quiz", "options": [], "answer": "a"}, {"kind": "type", "items": []}]
    assert [row.get("kind") for row in roles.read_tasks(json.dumps({"tasks": rows}))] == ["choose", "pick", "gaps", "build", "order", "number", "type", None, "choose", "type"]
    # Whether it can be guessed is asked only in a check of what is known already.
    assert '"guess"' not in asked[0]["content"]
    guessed = roles.ask_blind(one, made, guessed=True)
    assert guessed[0]["content"].rstrip().endswith('"trains":true,"guess":false}') and guessed[1] == asked[1]
    assert [roles.light(text) for text in ('{"best": "since", "guess": true}', '```json\n{"best": "since", "guess": "true"}\n```', '{"best": "since", "guess": false}', '{"best": "since"}', "no idea", "[1, 2]")] == [True, True, False, False, False, False]
    composed = roles.ask_tasks(made, step, 3)[0]["content"]
    assert "makes the learner do the thing itself" in composed and step["can"] in composed


def test_the_teacher_may_find_that_it_was_no_mistake():
    one = task("type")
    asked = said(roles.ask_say(one, "ever since", course()))
    assert '"right"' in asked and "another way" in asked and '"right"' not in said(roles.ask_say(task("choose"), "Площадь", course()))
    assert roles.read_say('{"right": true, "say": ""}', one) == (True, "") and roles.read_say('{"right": false, "say": "Это длительность."}', one) == (False, "Это длительность.")
    assert roles.read_say("Это длительность.", one) == (False, "Это длительность.") and roles.read_say('{"right": tr', one) == (False, "")
    # Where there is nothing to be written another way it is not for a model to say.
    assert roles.read_say('{"right": true, "say": ""}', task("choose"))[0] is False
    assert "never tells how to write it down" in said(roles.ask_tasks(course(), course()["steps"][0], 3))


def test_more_about_a_mistake_is_the_thing_behind_it():
    asked = said(roles.ask_more(task("type"), "for", "Это точка на оси, а не отрезок.", course(), {"idea": "Момент и длительность."}))
    assert all(word in asked for word in ("for", "Это точка на оси", "Момент и длительность", "since", "an example of your own"))


def test_what_the_learner_asks_of_the_lessons_reaches_whoever_makes_them():
    made = {**course(), "wishes": ["Побольше про игры"]}
    step = made["steps"][0]
    for asked in (roles.ask_tasks(made, step, 3, wish="посложнее"), roles.ask_idea(made, step, wish="посложнее")):
        assert "Побольше про игры" in said(asked) and "посложнее" in said(asked)
    assert "Побольше про игры" in said(roles.ask_talk(made, step, [{"role": "user", "content": "Что дальше?"}]))
    states = {one["id"]: {"state": "begun" if at == 0 else "new"} for at, one in enumerate(made["steps"])}
    asked = said(roles.ask_change(made, states, "Добавь тему про корни"))
    assert f"1. {step['title']}" in asked and "(begun)" in asked and "(not begun)" in asked and all(word in asked for word in ("Добавь тему про корни", "Побольше про игры", '"every"', "2 to 6 words", "theory only"))
    assert roles.read_change('{"add": [], "out": [], "every": "Короче", "say": "Хорошо."}', made, states)["every"] == "Короче"
    with pytest.raises(Unfit):
        roles.read_change("Хорошо, сделаю.", made, states)


def test_the_second_look_knows_what_the_lesson_teaches():
    """In a lesson on the polite "Quisiera" the blunt "Quiero", a piece put there to tempt, was taken for right."""
    learned = course()
    one = study.clean_task({"kind": "build", "text": "Ask for a room, politely.", "items": ["Quisiera", "una", "habitación"], "extra": ["Quiero"]}, learned["steps"][0]["id"], learned)
    asked = said(roles.ask_say(one, ["Quiero", "una", "habitación"], learned, {"trap": "Quiero sounds blunt at a desk."}))
    assert "The lesson warns of: Quiero sounds blunt at a desk." in asked and "Pieces that do not belong, for you only: Quiero" in asked
    assert learned["steps"][0]["can"] in asked and "misses the very thing this lesson teaches" in asked
    assert learned["steps"][0]["can"] in said(roles.ask_fair(one, ["Quiero una habitación"], learned))
