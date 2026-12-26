"""The check before a course and in the middle of one, at work (sim_gui/study_probe_hub.py): what is prepared for it and when,
what an answer does, what the outcome changes. The models are played, and they make mistakes (test_study_hub.Models)."""
import json
import re
import threading
import time

import pytest

from sim_gui.services import external_models, study, study_probe
from test_qt_bridge import spin_until
from test_study_hub import Models, Reply, desk  # noqa: F401 (fixture)

DAY = 86400


class Many(Models):
    """A plan of twelve steps, each standing on the one before."""
    count, by, kind = 12, ["number"], "understand"

    def map(self, _system, _user):
        rows = [{"title": f"Тема {at}", "can": f"считает по теме {at}", "about": f"Счёт {at}.", "kind": self.kind, "by": self.by, "needs": [at - 1] if at > 1 else [], "week": 1 + (at - 1) // 3} for at in range(1, self.count + 1)]
        return json.dumps({"title": "Устный счёт", "goal": "Считаешь в уме", "icon": "target", "subject": "", "cannot": [], "promise": [], "steps": rows}, ensure_ascii=False)


@pytest.fixture
def many(desk, monkeypatch):  # noqa: F811
    desk.models = Many()
    monkeypatch.setattr(external_models, "ask", desk.models)
    return desk


def begun(desk, level="probe"):  # noqa: F811
    identifier = desk.ask("begin", goal="Считать в уме", level=level, minutes=25, days=4)["draft"]
    desk.settle()
    return identifier


def opened(desk, identifier):  # noqa: F811
    return desk.ask("open", id=identifier)["open"]


def number(task) -> int:
    """The step a task is on."""
    return int(task["step"][1:])


def right(task) -> str:
    return str(int(re.search(r"будет (\d+) \+ 7", task["text"])[1]) + 7)


def answered(desk, identifier, known, sure=True, most=99):  # noqa: F811
    """The check gone through by somebody who knows the first so many steps; the steps that were asked about."""
    asked = []
    while (now := opened(desk, identifier)["probe"]) and now["state"] == "task" and len(asked) < most:
        task = now["task"]
        asked.append(number(task))
        more = {"typed": right(task), "sure": sure} if number(task) <= known else {"dunno": True}
        desk.ask("probe_try", id=identifier, task=task["id"], seconds=30, **more)
        desk.settle()
    return asked


def groups(probe) -> dict[str, list[int]]:
    out = {}
    for row in probe["result"]["steps"]:
        out.setdefault(row["group"], []).append(int(row["id"][1:]))
    return out


# From the goal to the first lesson ----------------------------------------------------------------------------------------
def test_a_course_begins_where_the_learner_stands(many):
    identifier = begun(many)
    told = opened(many, identifier)
    assert "whole way" in next(row for row in many.models.asked if row["role"] == "map")["user"]
    assert told["course"]["state"] == "plan" and told["probe"]["state"] == "task" and told["probe"]["fresh"]
    # Nothing of the answer is on the page, and nothing is prepared for a lesson yet.
    assert not {"answer", "check", "steps", "traps"} & set(told["probe"]["task"]) and "Прибавь три" not in json.dumps(told["probe"], ensure_ascii=False)
    assert not any(row["role"] in {"idea", "tasks"} for row in many.models.asked)
    asked = answered(many, identifier, known=7)
    assert len(asked) <= study_probe.MOST and 5 <= asked[0] <= 8 and asked[-1] == 7
    probe = opened(many, identifier)["probe"]
    assert probe["state"] == "done" and probe["result"]["tasks"] == len(asked) and probe["result"]["left"] == 5
    found = groups(probe)
    assert found["yes"] == [7] and set(found["likely"]) == {1, 2, 3, 4, 5, 6} and found["new"] == [8, 9, 10, 11, 12]
    assert (probe["result"]["weeks_was"], probe["result"]["weeks_now"]) == (4, 2)
    # Until the learner agrees nothing has changed.
    assert {row["state"] for row in opened(many, identifier)["states"].values()} == {"new"}
    many.ask("probe_use", id=identifier)
    many.settle()
    told = opened(many, identifier)
    assert told["course"]["state"] == "going" and told["probe"] is None
    assert [told["states"][f"s{at}"]["state"] for at in range(1, 9)] == ["likely"] * 6 + ["holds", "new"]
    assert told["weeks"]["s7"] == 0 and told["weeks"]["s8"] == 1 and max(told["weeks"].values()) == 2
    lesson = told["lesson"]
    assert next(stage for stage in lesson["stages"] if stage["kind"] == "new")["step"] == "s8"
    # What was not asked is asked now: with what the check had left, so nobody waited for it.
    others = {task["step"] for stage in lesson["stages"] if stage["kind"] == "practice" for task in stage["tasks"]} - {"s8"}
    assert others and others <= {f"s{at}" for at in range(1, 7)} and len(others) <= study.PROOFS


def test_a_beginner_is_told_so_after_a_few_and_keeps_the_whole_plan(many):
    identifier = begun(many)
    assert len(answered(many, identifier, known=0)) <= 4
    result = opened(many, identifier)["probe"]["result"]
    assert result["left"] == 12 and result["weeks_now"] == 4 and not result["harder"] and {row["group"] for row in result["steps"]} == {"new"}


def test_whoever_knows_it_all_gets_a_harder_plan(many):
    identifier = begun(many)
    answered(many, identifier, known=12)
    result = opened(many, identifier)["probe"]["result"]
    assert result["left"] == 0 and result["harder"]
    many.models.asked.clear()
    many.ask("probe_harder", id=identifier)
    many.settle()
    asked = next(row for row in many.models.asked if row["role"] == "map")["user"]
    assert "knows it well and wants more" in asked and "none of it comes again: Тема 1; Тема 2" in asked
    told = opened(many, identifier)
    assert told["course"]["state"] == "plan" and told["probe"] is None  # the new plan is looked at, not checked again


def test_no_more_is_prepared_than_the_answers_can_call_for(many):
    identifier = begun(many)
    first = [row for row in many.models.asked if row["role"] == "probe"]
    # One's own model gets the step that is waited for by itself, and then a few in a request, a task on each.
    assert steps_of(first[0]) == [number(opened(many, identifier)["probe"]["task"])] and max(len(steps_of(row)) for row in first[1:]) > 1
    assert all(len(steps_of(row)) <= 4 and "Write 1 task on" in row["user"] for row in first)
    asked = answered(many, identifier, known=0)
    made = [int(step) for row in many.models.asked if row["role"] == "probe" for step in re.findall(r"^(\d+)\. .+ After it", row["user"], re.M)]
    assert len(made) <= len(asked) + 14
    # After "I don't know" in the middle nothing is written on what is harder still.
    begun_with = {int(step) for row in first for step in re.findall(r"^(\d+)\. .+ After it", row["user"], re.M)}
    assert all(step < asked[0] for step in set(made) - begun_with)


def steps_of(row) -> list[int]:
    """The steps a request for tasks is about."""
    return [int(step) for step in re.findall(r"^(\d+)\. .+ After it", row["user"], re.M)]


@pytest.fixture
def cloud(many, monkeypatch):
    """The same with a server that answers several side by side."""
    monkeypatch.setattr(external_models, "provider_of", lambda *_args, **_more: "openrouter")
    return many


def test_in_a_cloud_each_step_is_asked_for_by_itself_and_only_when_it_is_needed(cloud):
    identifier = begun(cloud)
    rows = [row for row in cloud.models.asked if row["role"] == "probe"]
    assert len(rows) >= 2 and all("Write 1 task on" in row["user"] and len(steps_of(row)) == 1 for row in rows)
    assert {row["body"]["reasoning"]["effort"] for row in rows} == {"low"} and "high" in {row["body"]["reasoning"]["effort"] for row in cloud.models.asked if row["role"] == "blind"}
    assert steps_of(rows[0]) == [number(opened(cloud, identifier)["probe"]["task"])]
    asked = answered(cloud, identifier, known=7)
    made = [steps_of(row)[0] for row in cloud.models.asked if row["role"] == "probe"]
    assert opened(cloud, identifier)["probe"]["state"] == "done" and len(made) <= len(asked) + 8


def test_nobody_waits_for_the_slowest_of_the_requests(cloud):
    """One of them hangs: the tasks for the other steps come all the same, and those that the next answer calls for as well."""
    hangs, free = [], threading.Event()

    class Slow(Many):
        def probe(self, system, user):
            step = int(re.search(r"^(\d+)\. .+ After it", user, re.M)[1])
            if hangs and step == hangs[0]:
                free.wait(60)
            return super().probe(system, user)
    cloud.models.__class__ = Slow
    look = study_probe.Look(cloud.hub.course(begun(cloud)))
    first = look.next({}, {})
    hangs.append(number({"step": look.next({first: ["good"]}, {})}))  # what comes after a right answer
    identifier = cloud.ask("begin", goal="Считать в уме", level="probe", minutes=25, days=4)["draft"]
    now = lambda: (cloud.ask("open", id=identifier).get("open") or {}).get("probe") or {}  # noqa: E731 - at first there is no course yet
    try:
        spin_until(cloud.app, lambda: now().get("state") == "task")
        task = now()["task"]
        cloud.ask("probe_try", id=identifier, task=task["id"], dunno=True)  # and this is a wrong one
        spin_until(cloud.app, lambda: now().get("state") == "task" and now()["task"]["id"] != task["id"])
        assert number(now()["task"]) < number(task) and not free.is_set()
        cloud.ask("probe_try", id=identifier, task=now()["task"]["id"], dunno=True)
        spin_until(cloud.app, lambda: now().get("answered") == 2 and now().get("state") in {"task", "done"}, timeout=8)
        assert not free.is_set()
    finally:
        free.set()
        cloud.settle()


@pytest.mark.parametrize("good", [0, 1])
def test_in_a_cloud_too_steps_without_tasks_are_passed_over_and_a_model_that_writes_none_is_told(cloud, good):
    class Lame(Many):
        def probe(self, system, user):
            return super().probe(system, user) if good and int(re.search(r"^(\d+)\. .+ After it", user, re.M)[1]) not in {6, 7} else '{"tasks": []}'
    cloud.models.__class__ = Lame
    identifier = begun(cloud)
    if good:
        answered(cloud, identifier, known=5)
        assert opened(cloud, identifier)["probe"]["state"] == "done" and set(cloud.hub.progress(cloud.hub.course(identifier)).kept("probe")["lacked"]) <= {"s6", "s7"}
    else:
        assert cloud.ask("open", id=identifier)["troubles"][identifier]["key"] == "tasks" and sum(row["role"] == "probe" for row in cloud.models.asked) <= 12


# What the learner says of themselves ------------------------------------------------------------------------------------------
def test_what_no_screen_can_see_is_asked_by_word_and_without_a_model(many):
    many.models.kind, many.models.by, many.models.count = "hands", ["do"], 6
    identifier = begun(many)
    probe = opened(many, identifier)["probe"]
    assert probe["state"] == "words" and [row["id"] for row in probe["words"]["rows"]] == ["s1", "s2", "s3", "s4"] and (probe["words"]["from"], probe["words"]["to"], probe["words"]["all"]) == (1, 4, 6)
    assert probe["words"]["rows"][0]["can"] == "считает по теме 1" and probe["way"] == []
    assert many.refused("probe_say", id=identifier, said={"s1": "yes"})["key"] == "studyProbeSayAll"
    many.ask("probe_say", id=identifier, said={"s1": "yes", "s2": "yes", "s3": "hard", "s4": "no"})
    assert [row["id"] for row in opened(many, identifier)["probe"]["words"]["rows"]] == ["s5", "s6"]
    many.ask("probe_back", id=identifier)
    assert [row["id"] for row in opened(many, identifier)["probe"]["words"]["rows"]] == ["s1", "s2", "s3", "s4"]
    many.ask("probe_say", id=identifier, said={"s1": "yes", "s2": "yes", "s3": "hard", "s4": "no"})
    probe = many.ask("probe_say", id=identifier, said={"s5": "no", "s6": "no"})["open"]["probe"]
    assert probe["state"] == "done" and groups(probe) == {"likely": [1, 2], "part": [3], "new": [4, 5, 6]}
    assert not any(row["role"] in {"probe", "blind"} for row in many.models.asked)


def test_while_the_learner_tells_of_themselves_the_tasks_are_being_made(many):
    class Both(Many):
        def map(self, system, user):
            told = json.loads(super().map(system, user))
            for row in told["steps"][:2]:
                row.update(kind="hands", by=["do"])
            return json.dumps(told, ensure_ascii=False)
    many.models.__class__ = Both
    identifier = begun(many)
    probe = opened(many, identifier)["probe"]
    assert probe["state"] == "words" and any(row["role"] == "probe" for row in many.models.asked)
    many.ask("probe_say", id=identifier, said={"s1": "yes", "s2": "yes"})
    assert opened(many, identifier)["probe"]["state"] == "task"


# One answer --------------------------------------------------------------------------------------------------------------------
def words(desk, answer="since"):  # noqa: F811
    """The check asks for words to be written."""
    class Written(Many):
        by = ["type"]

        def probe(self, system, user):
            rows = json.loads(super().probe(system, user))["tasks"]
            return json.dumps({"tasks": [{"step": row["step"], "kind": "type", "text": f"Шаг {row['step']}: I have known her ___ the year {2000 + at}.", "answer": answer, "steps": ["Начало."], "hints": []} for at, row in enumerate(rows)]}, ensure_ascii=False)

        def blind(self, _system, _user):
            return json.dumps({"best": answer, "all": [answer], "problem": None})
    desk.models.__class__ = Written


def test_an_answer_counts_once_and_is_not_judged_aloud(many):
    identifier = begun(many)
    task = opened(many, identifier)["probe"]["task"]
    assert many.ask("probe_try", id=identifier, task=task["id"], typed="много")["heard"] == {"task": task["id"], "verdict": "unread"}
    told = many.ask("probe_try", id=identifier, task=task["id"], typed="1", sure=True)
    many.settle()
    assert "heard" not in told and "answer" not in json.dumps(told["open"]["probe"].get("task") or {})
    assert many.refused("probe_try", id=identifier, task=task["id"], typed=right(task))["key"] == "studyNoTask"
    # A wrong answer where a right one was as likely may be a slip: that step is asked about once more.
    asked = answered(many, identifier, known=9)
    assert number(task) in asked
    assert next(row for row in opened(many, identifier)["probe"]["result"]["steps"] if row["id"] == f"s{number(task)}")["group"] == "part"


def test_a_slip_of_a_letter_is_looked_at_once_more(many):
    words(many)
    identifier = begun(many)
    task = opened(many, identifier)["probe"]["task"]
    assert many.ask("probe_try", id=identifier, task=task["id"], typed="sinse")["heard"]["verdict"] == "almost"
    assert opened(many, identifier)["probe"]["task"]["id"] == task["id"]
    many.ask("probe_try", id=identifier, task=task["id"], typed="sinse")
    check = many.hub.progress(many.hub.course(identifier)).kept("probe")
    assert study_probe.worth(check["answers"][0]) == "half"


def test_what_is_right_in_other_words_is_found_out_by_the_teacher_meanwhile(many):
    words(many)
    many.models.fair = True
    identifier = begun(many)
    task = opened(many, identifier)["probe"]["task"]
    many.ask("probe_try", id=identifier, task=task["id"], typed="ever after")
    many.settle()
    progress = many.hub.progress(many.hub.course(identifier))
    [answer] = progress.kept("probe")["answers"]
    assert answer["verdict"] == "right" and answer["pardoned"] and study.judge(progress.task(task["id"]), "ever after") == "right"
    # And of a mistake it says what went wrong: that is read at the end.
    many.models.fair = False
    task = opened(many, identifier)["probe"]["task"]
    many.ask("probe_try", id=identifier, task=task["id"], typed="wrongly")
    many.settle()
    assert progress.kept("probe")["answers"][1]["verdict"] == "wrong"


def test_i_think_so_leaves_the_step_in_the_plan(many):
    identifier = begun(many)
    asked = answered(many, identifier, known=6, sure=False)
    found = groups(opened(many, identifier)["probe"])
    assert "yes" not in found and set(found["part"]) == {step for step in asked if step <= 6}


def test_what_can_be_guessed_is_marked_and_counts_for_little(many):
    class Easy(Many):
        def blind(self, system, user):
            return json.dumps({**json.loads(super().blind(system, user)), "guess": '"guess"' in system})
    many.models.__class__ = Easy
    identifier = begun(many)
    [first] = answered(many, identifier, known=12, most=1)
    way = opened(many, identifier)["probe"]["way"]
    assert way[first - 1]["now"] or way[first - 1]["mark"] == "likely"  # it was right: "not yet" on the strip would be a lie
    answered(many, identifier, known=12)
    assert not any(row["mark"] == "no" for row in opened(many, identifier)["probe"]["way"])
    probe = opened(many, identifier)["probe"]
    assert probe["state"] == "done" and all(row["why"] in {"light", "unasked"} and row["group"] != "yes" for row in probe["result"]["steps"])
    assert len(groups(probe).get("likely", [])) < 12
    check = many.hub.progress(many.hub.course(identifier)).kept("probe")
    assert check["answers"] and all(row["light"] and study_probe.worth(row) == "light" for row in check["answers"])
    # The tasks of a lesson are not asked about that way.
    many.models.asked.clear()
    many.ask("probe_use", id=identifier)
    many.settle()
    blind = [row["system"] for row in many.models.asked if row["role"] == "blind"]
    assert blind and not any('"guess"' in system for system in blind)


def test_of_two_tasks_the_one_that_cannot_be_guessed_comes_first(many):
    identifier = begun(many)
    course = many.hub.course(identifier)
    progress = many.hub.progress(course)
    step = next(one["id"] for one in course["steps"] if one["id"] not in many.hub.probe.at_hand(course, progress))
    task = lambda n, **more: {**study.clean_task({"kind": "number", "text": f"Сколько будет {n} + 7?", "answer": str(n + 7), "check": {"kind": "number", "expr": f"{n}+7", "answer": str(n + 7)}}, step, course), **more}  # noqa: E731
    progress.add([task(501, light=True), task(502)])
    assert [bool(one.get("light")) for one in many.hub.probe.at_hand(course, progress)[step]] == [False, True]


def test_a_wrong_task_proves_nothing(many):
    identifier = begun(many)
    task = opened(many, identifier)["probe"]["task"]
    many.ask("probe_bad", id=identifier, task=task["id"])
    many.settle()
    probe = opened(many, identifier)["probe"]
    assert probe["answered"] == 0 and probe["task"]["id"] != task["id"]
    answered(many, identifier, known=7)
    probe = opened(many, identifier)["probe"]
    last = [row for row in probe["result"]["answers"] if number(row) == 7]
    assert [step["group"] for step in probe["result"]["steps"] if step["id"] == "s7"] == ["yes"]
    for row in last:
        many.ask("probe_bad", id=identifier, task=row["id"])
    assert opened(many, identifier)["probe"]["result"]["steps"][6]["group"] != "yes"


# Leaving off, going on ----------------------------------------------------------------------------------------------------------
def test_enough_is_enough_at_any_moment(many):
    identifier = begun(many)
    answered(many, identifier, known=12, most=1)
    probe = many.ask("probe_end", id=identifier)["open"]["probe"]
    many.settle()
    assert probe["state"] == "done" and probe["result"]["tasks"] == 1
    # The answers are all there with the right one and the way to it.
    [row] = probe["result"]["answers"]
    assert row["answer"] == right(row) and row["steps"] and row["done"]["verdict"] == "right" and row["sure"]


def test_without_an_answer_there_is_no_outcome_and_the_plan_is_looked_at(many):
    identifier = begun(many)
    told = many.ask("probe_end", id=identifier)["open"]
    many.settle()
    assert told["probe"] is None and told["course"]["state"] == "plan"
    # Drawn anew, the plan is not checked again: that was declined.
    many.ask("redraw", id=identifier, wish="покороче")
    many.settle()
    assert opened(many, identifier)["probe"] is None


def test_the_whole_plan_can_be_kept_and_the_check_repeated(many):
    identifier = begun(many)
    first = answered(many, identifier, known=7)
    before = {row["id"] for row in opened(many, identifier)["probe"]["result"]["answers"]}
    many.ask("probe", id=identifier)
    many.settle()
    assert opened(many, identifier)["probe"]["state"] == "task"
    answered(many, identifier, known=7)
    again = opened(many, identifier)["probe"]["result"]
    assert len(again["answers"]) <= len(first) + 1 and not before & {row["id"] for row in again["answers"]}
    told = many.ask("probe_drop", id=identifier)["open"]
    assert told["probe"] is None and {row["state"] for row in told["states"].values()} == {"new"} and told["weeks"] == {step["id"]: step["week"] for step in told["course"]["steps"]}


def test_a_step_is_turned_over_by_hand(many):
    identifier = begun(many)
    answered(many, identifier, known=7)
    result = many.ask("probe_turn", id=identifier, step="s7")["open"]["probe"]["result"]
    row = result["steps"][6]
    assert (row["group"], row["was"], row["swapped"]) == ("new", "yes", True) and result["left"] == 6 and result["weeks"]["s7"] == 1
    result = many.ask("probe_turn", id=identifier, step="s7")["open"]["probe"]["result"]
    assert result["steps"][6]["group"] == "yes" and result["left"] == 5


def test_the_check_goes_on_after_the_app_was_closed(many):
    identifier = begun(many)
    answered(many, identifier, known=7, most=2)
    before = opened(many, identifier)["probe"]
    many.hub.courses, many.hub.progresses = {}, {}  # as after a start
    after = opened(many, identifier)["probe"]
    assert after["task"]["id"] == before["task"]["id"] and after["answered"] == 2
    assert many.ask("state")["courses"][0]["probe"] == "going"
    answered(many, identifier, known=7)
    assert opened(many, identifier)["probe"]["state"] == "done"


def test_a_plan_drawn_anew_takes_nothing_over_from_the_old_one(many):
    """Its steps are called s1, s2 again and are other ones."""
    identifier = begun(many, level="new")
    many.ask("knows", id=identifier, step="s2", on=True)
    assert opened(many, identifier)["states"]["s2"]["state"] == "likely"
    many.ask("redraw", id=identifier, wish="другое")
    many.settle()
    told = opened(many, identifier)
    assert told["states"]["s2"]["state"] == "new" and told["spent"]["read"] > 0


# When something goes wrong --------------------------------------------------------------------------------------------------------
def test_a_server_that_is_off_is_told_and_the_check_goes_on_later(many):
    def off():
        raise external_models_error()

    def external_models_error():
        import httpx
        return httpx.ConnectError("off")
    many.models.before = [None, off]
    identifier = begun(many)
    told = many.ask("open", id=identifier)
    assert told["open"]["probe"]["state"] == "wait" and told["troubles"][identifier]["key"] == "offline"
    many.ask("probe_go", id=identifier)
    many.settle()
    told = many.ask("open", id=identifier)
    assert told["open"]["probe"]["state"] == "task" and identifier not in told["troubles"]


def test_a_composer_that_writes_nothing_of_use_is_told_from_a_check_that_is_over(many):
    many.models.__class__ = type("Empty", (Many,), {"probe": lambda _self, _system, _user: '{"tasks": [{"step": 3, "kind": "number"}]}'})
    identifier = begun(many)
    told = many.ask("open", id=identifier)
    assert told["troubles"][identifier]["key"] == "tasks" and told["open"]["probe"]["state"] == "wait"
    assert sum(row["role"] == "probe" for row in many.models.asked) <= 4


def test_a_step_without_a_task_stays_in_the_plan_and_that_is_said(many):
    class Lame(Many):
        def probe(self, system, user):
            return json.dumps({"tasks": [row for row in json.loads(super().probe(system, user))["tasks"] if row["step"] not in {9, 10}]}, ensure_ascii=False)
    many.models.__class__ = Lame
    identifier = begun(many)
    asked = answered(many, identifier, known=8)
    result = opened(many, identifier)["probe"]["result"]
    assert not {9, 10} & set(asked) and set(result["lacked"]) & {"Тема 9", "Тема 10"}
    assert all(row["group"] == "new" for row in result["steps"][8:])
    # Whoever does what stands on such a step has shown it as well: it is out, and is not named among those that stay.
    other = begun(many)
    answered(many, other, known=12)
    result = opened(many, other)["probe"]["result"]
    assert many.hub.progress(many.hub.course(other)).kept("probe")["lacked"] and result["lacked"] == [] and all(row["group"] in {"yes", "likely"} for row in result["steps"])
    many.ask("probe_turn", id=other, step="s9")  # put back by hand, it is there in full
    assert [step in opened(many, other)["probe"]["result"]["lacked"] for step in ("Тема 9", "Тема 11")] == ["s9" in many.hub.progress(many.hub.course(other)).kept("probe")["lacked"], False]


# In the middle of a course -----------------------------------------------------------------------------------------------------------
def test_a_course_under_way_is_put_right_after_a_break(many):
    identifier = begun(many, level="new")
    many.ask("accept", id=identifier)
    many.settle()
    course = many.hub.course(identifier)
    progress, long_ago = many.hub.progress(course), time.time() - 80 * DAY
    for step in range(1, 6):
        for shift in (0, 1):
            one = study.clean_task({"kind": "number", "text": f"Сколько будет {step} и {shift}, если сложить?", "answer": "3", "check": {"kind": "number", "expr": "3", "answer": "3"}, "hints": [], "steps": []}, f"s{step}", course)
            progress.add([one], now=long_ago)
            progress.tried(one, lesson=f"l{shift}", typed="3", verdict="right", now=long_ago + shift * DAY)
    assert opened(many, identifier)["states"]["s5"]["state"] == "holds"
    before = progress.open_lesson()["id"]
    for left in progress.unseen():  # those of the first step, from the lesson that was made before they learned anything
        progress.seen(left["id"])
    many.ask("probe", id=identifier)
    many.settle()
    probe = opened(many, identifier)["probe"]
    assert probe["state"] == "task" and not probe["fresh"] and 3 <= number(probe["task"]) <= 9  # where they had stopped, about
    answered(many, identifier, known=3)
    found = groups(opened(many, identifier)["probe"])
    assert set(found["gone"]) <= {4, 5} and found["gone"] and found["new"] == [6, 7, 8, 9, 10, 11, 12]
    many.ask("probe_use", id=identifier)
    many.settle()
    told = opened(many, identifier)
    assert told["course"]["state"] == "going" and told["states"][f"s{found['gone'][0]}"]["state"] == "new"
    # The lesson that lay ready was made for another plan.
    assert told["lesson"]["id"] != before


def test_a_lesson_that_was_being_made_gives_way_to_the_check(many):
    identifier = begun(many, level="new")
    many.ask("accept", id=identifier)
    many.ask("probe", id=identifier)
    many.settle()
    assert opened(many, identifier)["probe"]["state"] == "task"
    answered(many, identifier, known=2)
    many.ask("probe_use", id=identifier)
    many.settle()
    assert opened(many, identifier)["lesson"]


def test_the_check_is_the_learners_own(many, tmp_path, monkeypatch):
    """A course goes to another person without a word of it."""
    identifier = begun(many)
    answered(many, identifier, known=7)
    many.ask("probe_use", id=identifier)
    many.settle()
    course = many.hub.course(identifier)
    shared = study.shared(course, many.hub.progress(course))
    assert "marks" not in json.dumps(shared) and [step["week"] for step in shared["course"]["steps"]] == [1 + at // 3 for at in range(12)]



# Two things at once --------------------------------------------------------------------------------------------------------------------
def held(desk):  # noqa: F811
    """The next request to a model waits until it is let go; only then does it see that it was broken off."""
    import threading
    gate = threading.Event()

    def wait():
        gate.wait(20)
        desk.hub.going()
        return Reply('{"tasks": []}')
    return gate, wait


def test_ended_and_begun_again_at_once_the_check_gets_its_tasks(many):
    """The request that is being broken off is still there when the new check asks for its own."""
    identifier = begun(many)
    answered(many, identifier, known=7, most=1)
    progress = many.hub.progress(many.hub.course(identifier))
    for task in progress.unseen():
        progress.seen(task["id"])
    gate, wait = held(many)
    many.models.before = [wait]
    task = opened(many, identifier)["probe"]["task"]
    many.ask("probe_try", id=identifier, task=task["id"], dunno=True)
    spin_until(many.app, lambda: not many.models.before, timeout=10)
    assert opened(many, identifier)["probe"]["state"] == "wait"
    many.ask("probe_end", id=identifier)
    many.ask("probe", id=identifier)
    gate.set()
    many.settle()
    assert progress.kept("probe")["now"]  # without the course having been opened anew


def test_a_lesson_called_off_and_asked_for_again_is_made(many):
    identifier = begun(many, level="new")
    gate, wait = held(many)
    many.models.before = [wait]
    many.ask("accept", id=identifier)
    spin_until(many.app, lambda: not many.models.before, timeout=10)
    many.ask("stop", id=identifier)
    many.ask("start", id=identifier)
    gate.set()
    many.settle()
    assert opened(many, identifier)["lesson"]


def test_the_last_answer_ends_the_work_on_tasks_and_the_lesson_does_not_wait_for_it(many):
    identifier = begun(many)
    gate, wait = held(many)
    answered(many, identifier, known=0, most=1)
    many.models.before = [wait]
    progress = many.hub.progress(many.hub.course(identifier))
    while opened(many, identifier)["probe"]["state"] == "task":
        many.ask("probe_try", id=identifier, task=opened(many, identifier)["probe"]["task"]["id"], dunno=True)
    if many.hub.job:  # a request for tasks that nobody needs any more
        assert many.hub.stop.is_set() and many.hub.job["over"]
    many.models.before = []
    gate.set()
    many.ask("probe_use", id=identifier)
    many.settle()
    assert opened(many, identifier)["lesson"]


def test_only_what_the_teacher_looks_at_is_said_to_be_looked_at(many):
    words(many)
    identifier = begun(many)
    gate, wait = held(many)
    task = opened(many, identifier)["probe"]["task"]
    many.models.before = [wait]
    many.ask("probe_try", id=identifier, task=task["id"], typed="wrongly")
    spin_until(many.app, lambda: not many.models.before, timeout=10)
    task = opened(many, identifier)["probe"]["task"]
    many.ask("probe_try", id=identifier, task=task["id"], dunno=True)
    many.ask("probe_end", id=identifier)
    assert [row["looked"] for row in opened(many, identifier)["probe"]["result"]["answers"]] == [True, False]
    gate.set()  # what comes is no answer at all
    many.settle()
    assert [row["looked"] for row in opened(many, identifier)["probe"]["result"]["answers"]] == [False, False]


def test_a_task_that_was_wrong_itself_does_not_use_up_the_check(many):
    identifier = begun(many)
    task = opened(many, identifier)["probe"]["task"]
    many.ask("probe_try", id=identifier, task=task["id"], dunno=True)
    many.settle()
    many.ask("probe_bad", id=identifier, task=task["id"])
    many.settle()
    probe = opened(many, identifier)["probe"]
    assert (probe["answered"], probe["left"]) == (0, study_probe.MOST - 1)
