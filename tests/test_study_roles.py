"""What the models of a course are asked and how their replies are read (sim_gui/services/study_roles.py). No model here:
the replies are what models of several sizes have really sent, broken in the ways they break them."""
import json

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
    assert "in English" in english and "explanations in Russian" in english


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
        assert "Первый, Второй, Третий" not in asked and asked.index("Третий") < asked.rindex("Первый") or task(kind)["options"][0] != "Первый"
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
def test_the_teacher_is_told_what_not_to_say_and_is_caught_when_it_does():
    one = task("type")
    asked = said(roles.ask_say(one, "for", course()))
    assert "for" in asked and "never" in asked.casefold() and '"ты"' in asked
    assert roles.quiet("Подумай, что здесь: длительность или момент.", one) and not roles.quiet("Здесь нужно «since», ведь это момент.", one)
    assert not roles.quiet("Верный вариант: скорость роста.", task("choose"))
    assert roles.quiet("Это не площадь: посмотри на смысл слова.", task("choose"))  # a wrong option may be named


def test_an_explanation_is_held_against_the_points():
    one = task("explain")
    assert "Константа не меняется" in said(roles.ask_explained(one, "потому что она постоянна", course()))
    for reply, verdict in (({"said": [True, True], "wrong": "", "say": "Да."}, "right"), ({"said": [True, False], "wrong": "", "say": "Что показывает производная?"}, "almost"),
                           ({"said": [False, False], "wrong": "", "say": "Ещё раз."}, "wrong"), ({"said": [True, True], "wrong": "производная это площадь", "say": "Нет."}, "wrong")):
        told = roles.read_explained(json.dumps(reply, ensure_ascii=False), one)
        assert told["verdict"] == verdict and told["say"]


def test_a_question_before_the_try_is_answered_without_the_key():
    one, made = task("number"), course()
    before = said(roles.ask_talk(made, made["steps"][0], [{"role": "user", "content": "Какой ответ?"}], idea={"idea": "Корень квадратного уравнения."}, task=one, tried=False))
    after = said(roles.ask_talk(made, made["steps"][0], [{"role": "user", "content": "Почему 7?"}], task=one, tried=True))
    assert "has not tried" in before and "The right answer: 7" not in before and "The right answer: 7" in after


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
    # The Teacher may speak of one of them, and must not name them all.
    task = study.clean_task({"kind": "pick", "text": "Which of these are animals?", "options": ["horse", "eagle", "granite", "poplar", "copper"], "answer": ["horse", "eagle"]}, step["id"], course)
    assert roles.quiet("Think of what a horse does and a stone does not.", task) and not roles.quiet("These are the horse and the eagle.", task)


def test_gaps_pieces_and_texts_are_checked_blind():
    course = study.clean_course({"title": "English", "subject": "en", "steps": [{"title": f"Step {n}", "can": "says it", "about": "Present Perfect", "by": ["type", "explain"]} for n in range(4)]}, {"goal": "English", "language": "en"})
    step = course["steps"][0]
    asked = roles.ask_tasks(course, step, 3)[0]["content"]
    assert all(f'"kind":"{kind}"' in asked for kind in ("type", "gaps", "build", "explain", "write"))
    gaps = study.clean_task({"kind": "gaps", "text": "I have ___ here ___ 2019.", "answers": [["been"], ["since"]]}, step["id"], course)
    assert roles.read_blind('{"gaps": [["been"], ["since"]], "problem": null}', gaps) == {"say": "ok"}
    assert roles.read_blind('{"gaps": [["been", "lived"], ["since"]], "problem": null}', gaps) == {"say": "ask", "others": ["1: lived"]}
    assert roles.read_blind('{"gaps": [["been"], ["for"]], "problem": null}', gaps)["why"] == "another" and roles.read_blind('{"gaps": [["been"]], "problem": null}', gaps)["why"] == "another"
    build = study.clean_task({"kind": "build", "text": "Say it in English: я пошёл домой", "items": ["I", "went", "home"], "extra": ["go"]}, step["id"], course)
    assert "Pieces:" in roles.ask_blind(build, course)[1]["content"] and roles.read_blind('{"order": ["I", "went", "home"], "others": [], "problem": null}', build) == {"say": "ok"}
    assert roles.read_blind('{"order": ["I", "go", "home"], "others": [], "problem": null}', build)["why"] == "another"
    write = study.clean_task({"kind": "write", "text": "Write two sentences about yesterday", "points": ["two sentences", "the past"], "sample": "I went home. I slept."}, step["id"], course)
    assert "I slept" in roles.ask_blind(write, course)[1]["content"] and roles.read_blind('{"wrong": [2], "problem": null}', write)["why"] == "untrue"
    told = roles.ask_explained(write, "I goed home.", course)
    assert "nobody has to write its words" in told[0]["content"] and "I goed home." in told[1]["content"]
    assert not roles.quiet("It is: been.", gaps) and not roles.quiet("Say: I went home!", build) and roles.quiet("Look at the time.", gaps)
