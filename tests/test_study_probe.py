"""What a check before a course asks, when it stops, and what it takes out of the plan (sim_gui/services/study_probe.py)."""
import random

import pytest

from sim_gui.services import study, study_probe as probe, study_roles as roles


def plan(*rows, subject=""):
    """A course out of rows (needs, kind, by): the steps are s1, s2, …"""
    steps = [{"title": f"Step {at}", "can": f"does thing {at}", "kind": kind, "by": list(by), "needs": needs, "week": 1 + (at - 1) * 4 // len(rows)} for at, (needs, kind, by) in enumerate(rows, 1)]
    return study.clean_course({"title": "T", "goal": "G", "subject": subject, "steps": steps}, {"goal": "Learn", "language": "en"})


def chain(count, kind="understand", by=("type",)):
    return plan(*[([at - 1] if at > 1 else [], kind, by) for at in range(1, count + 1)])


def two_lines(each=6):
    """Two things learned side by side, neither of which stands on the other."""
    return plan(*[([at - 2] if at > 2 else [], "understand", ["type"]) for at in range(1, 2 * each + 1)])


def walk(course, answers, **more):
    """The steps asked one after another. answers: what is said to a step, by its number: a word, or one for each time."""
    look, told, asked = probe.Look(course, **more), {}, []
    while step := look.next(told, {}):
        number = int(step[1:])
        said = answers(number) if callable(answers) else answers.get(number, "opened")
        told.setdefault(step, []).append(said[len(told.get(step, []))] if isinstance(said, (list, tuple)) else said)
        asked.append(number)
        assert len(asked) <= probe.MOST
    return look, told, asked


# Whom to ask, and how ------------------------------------------------------------------------------------------------------
def test_what_the_screen_cannot_see_is_asked_by_word():
    course = plan(([], "hands", ["do", "number"]), ([1], "understand", ["choose"]), ([1], "speak", ["do"]), ([2], "understand", ["type"]), ([2], "remember", ["choose", "do"]), ([], "speak", ["choose", "explain"]))
    tasks, words = probe.split(course)
    assert (tasks, words) == (["s2", "s4", "s5", "s6"], ["s1", "s3"])


def test_a_phrase_of_a_foreign_language_is_written_and_not_taken_on_trust():
    course = plan(([], "speak", ["choose", "type", "do"]), ([1], "speak", ["do"]), ([2], "remember", ["match"]), subject="es")
    assert probe.split(course) == (["s1", "s2", "s3"], [])


def test_for_a_task_or_two_nobody_waits():
    course = plan(*[([], "hands", ["do"])] * 6, ([], "understand", ["choose"]), ([], "remember", ["match"]))
    assert probe.split(course) == ([], [f"s{at}" for at in range(1, 9)])


def test_only_what_the_program_can_judge_is_asked():
    course = plan(([], "understand", ["explain"]), ([], "computer", ["type"]), ([], "understand", ["number"]), ([], "understand", ["choose"]), subject="")
    kinds = {step["id"]: probe.kinds(step, course) for step in course["steps"]}
    assert all(study.WAYS[kind] == "program" for row in kinds.values() for kind in row)
    assert "write" not in kinds["s2"] and kinds["s1"] == ["type", "choose"] and kinds["s3"] == ["number"]


# What is asked next ----------------------------------------------------------------------------------------------------------
def test_it_begins_in_the_middle_and_goes_where_the_answer_points():
    course = chain(12)
    look = probe.Look(course)
    first = int(look.next({}, {})[1:])
    assert 5 <= first <= 8
    assert int(look.next({f"s{first}": ["good"]}, {})[1:]) > first
    assert int(look.next({f"s{first}": ["opened"]}, {})[1:]) < first


@pytest.mark.parametrize("known", range(13))
def test_the_border_is_found_wherever_it_is(known):
    course = chain(12)
    look, told, asked = walk(course, lambda number: "good" if number <= known else "opened")
    groups = look.groups(told, {})
    out = {int(step[1:]) for step, row in groups.items() if row["group"] in {"yes", "likely"}}
    assert out == set(range(1, known + 1)), asked
    assert len(asked) <= 6


def test_a_beginner_is_let_go_soon():
    _look, _told, asked = walk(chain(16), {})
    assert len(asked) <= 5


@pytest.mark.parametrize("course", [chain(12), two_lines(), plan(*[([1] if at > 1 else [], "understand", ["type"]) for at in range(1, 17)])], ids=["a line", "two lines", "a bush"])
def test_the_first_question_is_none_of_the_simplest_and_none_of_the_hardest(course):
    """Whoever asks to be checked knows something: a question about the very first thing would be wasted on them."""
    first, count = int(probe.Look(course).next({}, {})[1:]), len(course["steps"])
    assert count * .2 < first < count * .8


def test_what_stands_on_the_same_things_is_judged_together():
    """A discount and a mark-up both stand on the part of a number: who does the one can mostly do the other."""
    course = plan(([], "understand", ["type"]), ([1], "understand", ["type"]), ([2], "understand", ["type"]), ([2], "understand", ["type"]), ([], "understand", ["type"]), ([5], "understand", ["type"]))
    look = probe.Look(course)
    before, after = look.chances({}, {}), look.chances({"s3": ["good", "good"]}, {})
    assert after["s4"] - before["s4"] > 2 * (after["s6"] - before["s6"]) > 0


def test_one_line_of_a_plan_says_nothing_of_the_other():
    """Tables of a database and test cases: whoever knows the first has not shown the second."""
    course = two_lines()
    look, told, asked = walk(course, lambda number: "good" if number % 2 else "opened")
    groups = look.groups(told, {})
    assert {int(step[1:]) for step, row in groups.items() if row["group"] in {"yes", "likely"}} == {1, 3, 5, 7, 9, 11}, asked


def test_a_slip_where_it_was_not_expected_is_asked_once_more():
    course = chain(12)
    look = probe.Look(course)
    assert look.next({"s9": ["good"], "s4": ["wrong"]}, {}) == "s4"
    # Where nobody expected it to be known, a wrong answer is enough.
    assert look.next({"s4": ["opened"], "s2": ["good"], "s11": ["wrong"]}, {}) != "s11"
    # "I don't know" is never asked twice.
    assert look.next({"s9": ["good"], "s4": ["opened"]}, {}) != "s4"


def test_the_hardest_thing_that_is_known_is_proved_twice():
    look, told, _asked = walk(chain(12), lambda number: "good" if number <= 7 else "opened")
    assert told["s7"] == ["good", "good"]
    assert look.groups(told, {})["s7"]["group"] == "yes"


def test_a_step_no_task_came_out_for_is_passed_over():
    look = probe.Look(chain(12))
    first = look.next({}, {})
    assert look.next({}, {}, barred={first}) not in {first, None}
    assert look.next({}, {}, barred={f"s{at}" for at in range(1, 13)}) is None


def test_whoever_answers_does_not_wait_when_something_as_good_is_at_hand():
    look = probe.Look(chain(12))
    first = look.next({}, {})
    beside = f"s{int(first[1:]) + 1}"
    assert look.now({}, {}, {first: 1}) == ("ask", first)
    assert look.now({}, {}, {beside: 1}) == ("ask", beside)
    assert look.now({}, {}, {"s1": 1}) == ("wait", first)  # that they greet each other says next to nothing
    assert look.now({}, {}, {"s2": 1}) == ("wait", first) and look.now({"s8": ["good"]}, {}, {"s10": 1})[0] == "ask"  # it begins in the middle, as it says
    assert look.now({}, {}, {}, coming=False) == ("done", "")
    assert look.now({}, {}, {"s3": 1}, coming=False) == ("ask", "s3")


def test_what_is_prepared_covers_whatever_is_answered():
    look = probe.Look(chain(12))
    first = look.next({}, {})
    soon = look.wanted({}, {}, {})
    assert list(soon)[0] == first and soon == dict.fromkeys([first, *(look.next({first: [said]}, {}) for said in ("good", "opened"))], 1)
    # What is there already is not made again, and what is before the learner is there.
    assert look.wanted({}, {}, {one: 1 for one in soon}) == {}
    assert look.wanted({}, {}, {}, asked=first).get(first, 0) == soon[first] - 1
    # The one before the learner need not be the best one: what comes after it is what is needed.
    assert set(look.wanted({}, {}, {}, asked="s4")) == {look.next({"s4": [said]}, {}) for said in ("good", "opened")}
    # The second task on a step where a slip was likely is asked for after the slip, and meanwhile there is something else to do.
    slipped = {first: ["wrong"]}
    assert look.next(slipped, {}) == first and look.wanted(slipped, {}, {}).get(first) == 1
    assert look.now(slipped, {}, dict.fromkeys(set(soon) - {first}, 1))[0] == "ask"
    # Two answers ahead: what is needed sooner goes first.
    farther = list(look.wanted({}, {}, {}, deep=2))
    assert farther[:len(soon)] == list(soon) and len(soon) < len(farther) <= 9
    # At the end nothing more is needed.
    _look, told, _asked = walk(chain(12), lambda number: "good" if number <= 7 else "opened")
    assert look.wanted(told, {}, {}) == {}


# What the answers amount to ----------------------------------------------------------------------------------------------------
def test_what_can_be_guessed_proves_little():
    """Half the tasks a model writes on some subjects are done by anybody who thinks a little."""
    assert [probe.worth({"verdict": "right", **more}) for more in ({}, {"light": True}, {"light": True, "sure": False}, {"light": True, "almost": 1})] == ["good", "light", "half", "half"]
    assert probe.worth({"verdict": "wrong", "light": True}) == "wrong"
    assert [probe.standing(rows) for rows in (["light"], ["light", "light"], ["light", "good"], ["good", "good", "light"], ["wrong", "light"], ["half", "light"])] == ["light", "light", "once", "yes", "part", "part"]
    course = chain(12)
    look = probe.Look(course)
    before, light, good = (look.chances(told, {}) for told in ({}, {"s7": ["light"]}, {"s7": ["good"]}))
    assert all(before[one] < light[one] < good[one] for one in ("s2", "s5", "s8"))
    groups = look.groups({"s7": ["light"]}, {})
    assert groups["s7"] == {"group": "part", "why": "light", "right": 1, "all": 1}  # it was done, so it is gone through in half the time
    assert sum(row["group"] == "likely" for row in groups.values()) < sum(row["group"] == "likely" for row in look.groups({"s7": ["good"]}, {}).values())


def test_what_is_prepared_reckons_with_a_task_that_can_be_guessed():
    """After it the check asks elsewhere than after one that proves something: that task has to be there as well."""
    for course in (chain(12), two_lines(), chain(16)):
        look = probe.Look(course)
        first = look.next({}, {})
        wanted = look.wanted({}, {}, {}, asked=first, light=True)
        assert {look.next({first: [word]}, {}) for word in ("light", "opened")} - {None} == set(wanted)


def test_a_step_done_by_common_sense_stays_open_but_not_for_ever():
    look = probe.Look(chain(3))
    assert "s2" in look.gains({"s2": ["light"]}, {}) and "s2" not in look.gains({"s2": ["light", "light"]}, {})


def test_whoever_gets_by_on_common_sense_keeps_most_of_the_plan():
    """Nothing learned, but whatever can be guessed is guessed: every second task."""
    def outcome(right):
        course = chain(16)
        look, told, _asked = walk(course, lambda number: [right if number % 2 else "opened"] * 3)
        return sum(row["group"] in {"yes", "likely"} for row in look.groups(told, {}).values())
    assert outcome("light") < outcome("good")
    assert outcome("light") <= 2


def test_a_guess_and_a_doubt_leave_the_step_in_the_plan():
    assert probe.worth({"verdict": "right", "sure": True}) == "good"
    assert probe.worth({"verdict": "right", "sure": False}) == "half"
    assert probe.worth({"verdict": "right", "sure": True, "almost": 1}) == "half"
    assert probe.worth({"verdict": "wrong", "sure": True}) == "wrong" and probe.worth({"verdict": "opened"}) == "opened"
    assert [probe.standing(rows) for rows in ([], ["good"], ["good", "good"], ["half"], ["wrong", "good"], ["wrong"], ["wrong", "opened"])] == ["", "once", "yes", "part", "part", "no", "no"]


def test_each_step_says_why_it_is_where_it_is():
    course = chain(8)
    look = probe.Look(course)
    groups = look.groups({"s5": ["good", "good"], "s3": ["wrong", "good"], "s6": ["half"], "s7": ["opened"]}, {})
    assert {step: (row["group"], row["why"]) for step, row in groups.items()} == {
        "s1": ("likely", "unasked"), "s2": ("likely", "unasked"), "s3": ("part", "count"), "s4": ("likely", "unasked"), "s5": ("yes", "count"), "s6": ("part", "unsure"), "s7": ("new", "count"), "s8": ("new", "unasked")}
    assert (groups["s3"]["right"], groups["s3"]["all"]) == (1, 2)


def test_words_are_taken_for_words():
    course = plan(*[([at - 1] if at > 1 else [], "hands", ["do"]) for at in range(1, 7)])
    look = probe.Look(course)
    assert look.next({}, {}) is None and look.words == [f"s{at}" for at in range(1, 7)]
    groups = look.groups({}, {"s1": "yes", "s2": "yes", "s3": "hard", "s4": "no"})
    assert [groups[f"s{at}"]["group"] for at in range(1, 7)] == ["likely", "likely", "part", "new", "new", "new"]
    assert groups["s1"]["why"] == "word" and groups["s3"]["why"] == "hard"


def test_questions_end_where_nothing_is_known_any_more():
    course = plan(*[([], "hands", ["do"])] * 11)
    look = probe.Look(course)
    assert look.page({}) == ["s1", "s2", "s3", "s4"]
    some = {"s1": "yes", "s2": "no", "s3": "no", "s4": "no"}
    assert look.page(some) == ["s5", "s6", "s7", "s8"]
    assert look.page({**some, "s5": "hard", "s6": "no", "s7": "no", "s8": "no"}) == ["s9", "s10", "s11"]
    assert look.page({**some, "s5": "no", "s6": "no", "s7": "no", "s8": "no"}) == []  # the rest is harder still
    assert look.page({f"s{at}": "yes" for at in range(1, 12)}) == []


# In the middle of a course -----------------------------------------------------------------------------------------------------
def test_under_way_it_begins_where_the_learner_is():
    course = chain(16)
    kept = {f"s{at}": .8 for at in range(1, 9)}
    first = int(probe.Look(course, kept=kept).next({}, {})[1:])
    assert 6 <= first <= 13


def test_what_was_forgotten_comes_back_and_what_was_learned_elsewhere_goes():
    course = chain(12)
    kept = {f"s{at}": .55 for at in range(1, 7)}
    # Learned elsewhere: up to the ninth.
    look, told, asked = walk(course, lambda number: "good" if number <= 9 else "opened", kept=kept)
    groups = look.groups(told, {})
    assert {step for step, row in groups.items() if row["group"] in {"yes", "likely"}} == {"s7", "s8", "s9"}, asked
    assert all(groups[f"s{at}"]["group"] == "held" for at in range(1, 7))
    # Forgotten after a break: all but the first two.
    look, told, asked = walk(course, lambda number: "good" if number <= 2 else "opened", kept=kept)
    groups = look.groups(told, {})
    gone = {step for step, row in groups.items() if row["group"] == "gone"}
    assert gone and gone <= {"s3", "s4", "s5", "s6"} and all(told[step][0] == "opened" for step in gone), asked
    assert all(groups[f"s{at}"]["group"] == "new" for at in range(7, 13))


# The weeks ---------------------------------------------------------------------------------------------------------------------
def test_the_weeks_are_shared_out_anew_at_the_same_pace():
    course = chain(12)
    assert probe.weeks(course["steps"], set(), set()) == {step["id"]: step["week"] for step in course["steps"]}
    told = probe.weeks(course["steps"], {"s1", "s2", "s4", "s6"}, {"s3", "s7"})
    assert [told[f"s{at}"] for at in range(1, 13)] == [0, 0, 1, 0, 1, 0, 1, 1, 2, 2, 2, 3]
    assert set(probe.weeks(course["steps"], {step["id"] for step in course["steps"]}, set()).values()) == {0}


# Whether it is worth anything ----------------------------------------------------------------------------------------------------
def test_people_who_slip_and_guess_are_told_apart_all_the_same():
    """Two hundred made-up learners, each with a border of their own; some slip, some hit by chance."""
    chance, asked, wrong, missed, known = random.Random(7), 0, 0, 0, 0
    for course in (chain(12), two_lines(8), chain(20), two_lines(5)):
        count = len(course["steps"])
        for _one in range(50):
            borders = [chance.randint(0, count), chance.randint(0, count)]
            lines = [chance.choice(borders) for _line in range(2)]
            knows = {step["id"]: at < lines[at % 2] if course["steps"][1]["needs"] == [] else at < lines[0] for at, step in enumerate(course["steps"])}

            def said(number):
                luck = chance.random()
                return ("good" if luck < .88 else "half" if luck < .93 else "wrong") if knows[f"s{number}"] else "opened" if luck < .5 else "wrong" if luck < .92 else "good"
            look, told = probe.Look(course), {}
            while step := look.next(told, {}):
                told.setdefault(step, []).append(said(int(step[1:])))
            groups = look.groups(told, {})
            out = {step for step, row in groups.items() if row["group"] in {"yes", "likely"}}
            asked, known = asked + sum(map(len, told.values())), known + sum(knows.values())
            wrong, missed = wrong + sum(not knows[step] for step in out), missed + sum(knows[step] and groups[step]["group"] == "new" for step in knows)
    assert asked / 200 < 9 and wrong / 200 < .6 and missed / known < .15, (asked / 200, wrong / 200, missed / known)


def test_what_counted_as_known_stays_so_unless_an_answer_speaks_against_it():
    look = probe.Look(chain(12), trusted={"s9"})
    assert look.groups({}, {})["s9"]["group"] == "likely"
    assert look.groups({"s7": ["opened"]}, {})["s9"]["group"] == "new"
    hands = plan(*[([], "hands", ["do"])] * 4)
    look = probe.Look(hands, trusted={"s2", "s3"})
    assert [row["group"] for row in look.groups({}, {"s3": "no"}).values()] == ["new", "likely", "new", "new"]


def test_a_thing_done_by_hand_is_asked_about_again_only_after_a_while():
    hands = plan(*[([], "hands", ["do"])] * 4)
    look = probe.Look(hands, kept={"s1": .95, "s2": .5})
    assert look.words == ["s2", "s3", "s4"]
    assert [row["group"] for row in look.groups({}, {"s2": "no", "s3": "yes"}).values()] == ["held", "gone", "likely", "new"]


# What the course keeps of it -----------------------------------------------------------------------------------------------------
NOON = 1_760_000_000 // 86400 * 86400 + 12 * 3600.0
DAY = 86400


@pytest.fixture
def course():
    return chain(8)


@pytest.fixture
def progress(tmp_path):
    return study.Progress(tmp_path / "c")


def task(step, number, course):
    return study.clean_task({"kind": "type", "text": f"Write the word number {number} for {step}: ___", "answer": f"word{number}", "steps": ["Look."], "hints": ["Think."]}, step, course)


def checked(progress, course, *answers, said=None, kept=None, swap=None, at=NOON):
    """A check with these answers (step, verdict, sure), put into effect."""
    rows = []
    for number, (step, verdict, *sure) in enumerate(answers):
        one = task(step, 100 + number, course)
        progress.add([one])
        rows.append({"task": one["id"], "step": step, "at": at - 600 + number, "typed": one["answer"] if verdict == "right" else "wordy" if verdict == "wrong" else "", "verdict": verdict, "sure": not sure or sure[0], "seconds": 20})
    told = {}
    for row in rows:
        told.setdefault(row["step"], []).append(probe.worth(row))
    groups = probe.Look(course, kept=kept).groups(told, said or {})
    groups = {step: {**row, "group": (swap or {}).get(step, row["group"])} for step, row in groups.items()}
    progress.settle(course, {"id": study.fresh("p"), "answers": rows}, {step: row["group"] for step, row in groups.items()}, at)
    return rows


def answer(progress, course, step, verdict, at, lesson="l1", sure=True):
    one = task(step, int(at) % 100_000 + len(progress.tries()), course)
    progress.add([one])
    return progress.tried(one, lesson=lesson, typed="x", verdict=verdict, sure=sure, now=at)


def test_after_a_check_the_plan_begins_at_what_is_not_known(course, progress):
    checked(progress, course, ("s4", "right"), ("s6", "opened"), ("s5", "right", False), ("s4", "right"))
    states = progress.states(course, NOON)
    assert [states[f"s{at}"]["state"] for at in range(1, 9)] == ["likely", "likely", "likely", "holds", "new", "new", "new", "new"]
    assert states["s5"]["part"] and not states["s6"].get("part")
    planned = progress.plan(course, 25, NOON)
    # What is known in part is gone through in a part of the time, which leaves some for the step after it.
    assert [part["step"] for part in planned["parts"]] == ["s5", "s6"] and planned["practice"] <= study.PARTLY["usual"]
    # What was not asked is asked now, one task on each, and what was proved is left alone.
    assert planned["proofs"] == ["s1", "s2", "s3"] and [planned["missing"][one] for one in planned["proofs"]] == [1, 1, 1] and "s4" not in planned["missing"]
    assert not {"s1", "s2", "s3"} & set(progress.plan(course, 25, NOON, quick=True)["missing"])  # nobody waits for these


def test_what_is_likely_becomes_known_or_goes_back_by_one_answer(course, progress):
    checked(progress, course, ("s4", "right"), ("s6", "opened"), ("s5", "opened"), ("s4", "right"))
    answer(progress, course, "s1", "right", NOON + DAY)
    answer(progress, course, "s2", "wrong", NOON + DAY)
    states = progress.states(course, NOON + DAY)
    assert (states["s1"]["state"], states["s2"]["state"], states["s3"]["state"]) == ("holds", "new", "likely")
    assert progress.plan(course, 25, NOON + 2 * DAY)["step"] == "s2"  # it is explained from the beginning
    # Taught, it is a step like any other.
    answer(progress, course, "s2", "right", NOON + 2 * DAY, "l2")
    assert progress.states(course, NOON + 2 * DAY)["s2"]["state"] == "begun"
    answer(progress, course, "s2", "right", NOON + 3 * DAY, "l3")
    assert progress.states(course, NOON + 3 * DAY)["s2"]["state"] == "holds"


def test_an_answer_that_was_right_after_all_does_not_send_a_step_back(course, progress):
    checked(progress, course, ("s4", "right"), ("s6", "opened"), ("s5", "opened"), ("s4", "right"))
    one = task("s2", 7, course)
    progress.add([one])
    progress.tried(one, lesson="l1", typed="x", verdict="wrong", now=NOON + DAY)
    assert progress.states(course, NOON + DAY)["s2"]["state"] == "new"
    progress.pardon(one["id"], "l1")
    assert progress.states(course, NOON + DAY)["s2"]["state"] == "holds"


def test_what_was_proved_comes_back_in_a_week_and_then_it_is_firm(course, progress):
    rows = checked(progress, course, ("s4", "right"), ("s6", "opened"), ("s5", "opened"), ("s4", "right"))
    assert progress.due(NOON + 6 * DAY) == [] and progress.due(NOON + 7 * DAY) == [rows[-1]["task"]]
    assert progress.states(course, NOON)["s4"]["checked"] == [2, 2]
    progress.tried(progress.task(rows[-1]["task"]), lesson="l1", typed="x", verdict="right", now=NOON + 7 * DAY)
    assert progress.states(course, NOON + 7 * DAY)["s4"]["state"] == "firm"


def test_one_slip_does_not_undo_what_was_proved_and_two_do(course, progress):
    checked(progress, course, ("s4", "right"), ("s6", "opened"), ("s5", "opened"), ("s4", "right"))
    answer(progress, course, "s4", "wrong", NOON + 7 * DAY)
    assert progress.states(course, NOON + 7 * DAY)["s4"]["state"] == "holds"
    answer(progress, course, "s4", "opened", NOON + 8 * DAY, "l2")
    assert progress.states(course, NOON + 8 * DAY)["s4"]["state"] == "new"


def test_a_check_is_no_lesson(course, progress):
    """It goes on to where nothing is known any more: its mistakes are none of the course, and its share of right answers says
    nothing of how the lessons go."""
    checked(progress, course, ("s4", "right"), ("s6", "wrong"), ("s6", "wrong"), ("s5", "opened"))
    assert progress.tries() == [] and progress.mistakes(course, NOON) == [] and progress.offers(course, NOON) == []
    assert not any(day["on"] for day in progress.week(NOON))
    missed = progress.missed_in_check("s6")
    assert [(one["typed"], one["answer"]) for one in missed] == [("wordy", "word101"), ("wordy", "word102")] and progress.missed_in_check("s5") == []


def test_the_teacher_is_told_what_was_written_and_where(course, progress):
    """Gaps, pieces, several options: an answer that is a list, and a program whose answer has semicolons of its own."""
    def made(step, **raw):
        one = study.clean_task({"hints": [], "steps": ["Look."], **raw}, step, course)
        progress.add([one])
        return one
    gaps = made("s1", kind="gaps", text="Fill in: SELECT name FROM staff ORDER BY ___, ___;", answers=[["salary DESC"], ["name ASC;"]])
    build = made("s2", kind="build", text="Say that you went home.", items=["I", "went", "home"], extra=["go"])
    order = made("s3", kind="order", text="What comes first?", items=["wake up", "have breakfast", "go out"])
    pick = made("s4", kind="pick", text="Which of them are fruit?", options=["pear", "plum", "carrot", "bread"], answer=["pear", "plum"])
    wrong = lambda one, typed: {"task": one["id"], "step": one["step"], "at": NOON, "typed": typed, "verdict": "wrong", "sure": True, "almost": 0, "seconds": 9}  # noqa: E731
    progress.settle(course, {"id": "p1", "said": {}, "swap": [], "answers": [wrong(gaps, ["salary", ""]), wrong(build, ["I", "go", "home"]), wrong(order, ["go out", "wake up", "have breakfast"]), wrong(pick, ["pear", "bread"])]}, {}, NOON)
    told = [progress.missed_in_check(f"s{at}")[0] for at in range(1, 5)]
    assert [(one["typed"], one["answer"]) for one in told] == [("1: salary, 2: (nothing)", "1: salary DESC, 2: name ASC;"), ("I go home", "I went home"),
                                                              ("go out → wake up → have breakfast", "wake up → have breakfast → go out"), ("pear; bread", "; ".join(pick["answer"]))]
    asked = roles.ask_idea(course, course["steps"][0], part=True, wrong=progress.missed_in_check("s1"))[1]["content"]
    assert "In “Fill in: SELECT name FROM staff ORDER BY ___, ___;” they wrote: 1: salary, 2: (nothing); right: 1: salary DESC, 2: name ASC;" in asked


def test_how_long_the_answers_took_sizes_the_first_lesson(course, progress):
    checked(progress, course, *[(f"s{at}", "right") for at in range(1, 8)])
    assert progress.tempo() == pytest.approx(20 / 60 / study.MINUTES["type"], abs=.01)


def test_the_learners_own_word_is_asked_about_like_a_guess(course, progress):
    progress.keep("known:s1", True)
    assert progress.states(course, NOON)["s1"]["state"] == "likely"
    assert progress.plan(course, 25, NOON)["step"] == "s2" and progress.plan(course, 25, NOON)["missing"]["s1"] == 1
    # A check that has asked knows better.
    checked(progress, course, ("s1", "opened"))
    assert progress.states(course, NOON)["s1"]["state"] == "new"


def test_what_the_learner_put_back_is_learned_and_what_they_took_out_is_not(course, progress):
    checked(progress, course, ("s4", "right"), ("s6", "opened"), ("s5", "right", False), ("s4", "right"), swap={"s4": "new", "s5": "likely"})
    states = progress.states(course, NOON)
    assert (states["s4"]["state"], states["s5"]["state"]) == ("new", "likely")


def test_what_was_forgotten_is_taught_anew(course, progress):
    for day, step in enumerate(("s1", "s1", "s2", "s2", "s3", "s3")):
        answer(progress, course, step, "right", NOON + day * DAY, f"l{day}")
    later = NOON + 90 * DAY
    kept = progress.remembered(course, later)
    assert set(kept) == {"s1", "s2", "s3"} and all(0 < chance < .9 for chance in kept.values())
    assert progress.remembered(course, NOON + 6 * DAY)["s3"] > kept["s3"]
    checked(progress, course, ("s3", "opened"), ("s2", "right"), kept=kept, at=later)
    states = progress.states(course, later)
    assert (states["s2"]["state"], states["s3"]["state"], states["s1"]["state"]) == ("firm", "new", "holds")
    assert progress.plan(course, 25, later)["step"] in {"s3", ""}
    # What was right moves the thing that had been due.
    assert min(progress.card(one["task"])["due"] for one in progress.tries() if one["step"] == "s2" and progress.card(one["task"])) < later
    answer(progress, course, "s3", "right", later + DAY, "l9")
    assert progress.states(course, later + DAY)["s3"]["state"] == "begun"


def test_in_a_short_lesson_what_is_likely_is_asked_all_the_same(course, progress):
    checked(progress, course, ("s4", "right"), ("s6", "opened"), ("s5", "opened"), ("s4", "right"))
    progress.add([task(step, number, course) for number, step in enumerate(("s1", "s2", "s3", "s5", "s5", "s5", "s5"))])
    planned = progress.plan(course, 10, NOON)
    assert planned["proofs"] == ["s1", "s2", "s3"] and not planned["mixed"]
    lesson = progress.lesson(course, planned, NOON)
    [practice] = [stage for stage in lesson["stages"] if stage["kind"] == "practice"]
    assert {progress.task(one)["step"] for one in practice["tasks"]} == {"s1", "s2", "s3", "s5"}


def test_the_plan_of_a_course_after_a_check_leaves_no_room_for_what_is_known(course, progress):
    checked(progress, course, ("s4", "right"), ("s6", "opened"), ("s5", "opened"), ("s4", "right"))
    pace = study.pace({**course, "until": study.date.fromisoformat(study.day_of(NOON + 28 * DAY)).isoformat()}, progress.states(course, NOON), NOON)
    assert pace["left"] == 4
