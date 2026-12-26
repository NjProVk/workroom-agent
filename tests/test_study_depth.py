"""How deep a step is gone into (brief, usual, thorough): what a lesson is made of then, how the plan is spread over the weeks,
and what a change does to the lesson there is. The models are played (test_study_hub.Models)."""
import json
import re
import threading

import pytest

from sim_gui.services import external_models, study, study_probe as probe, study_roles as roles
from sim_gui.services.study import Progress
from test_qt_bridge import spin_until
from test_study_hub import Models, Reply, desk  # noqa: F401 (fixture)

NOON = 1766311200.0


def plan(count=16, depth="usual", **step):
    """A course of steps none of which stands on another."""
    rows = [{"title": f"Step {at}", "can": f"does thing {at}", "kind": "understand", "by": ["type"], "needs": [], "week": 1 + (at - 1) * 4 // count, **step} for at in range(1, count + 1)]
    return study.clean_course({"title": "T", "goal": "G", "steps": rows}, {"goal": "Learn", "language": "en", "depth": depth})


@pytest.fixture
def progress(tmp_path):
    return Progress(tmp_path / "progress.sqlite3")


# What a lesson is made of ----------------------------------------------------------------------------------------------------
def test_a_lesson_holds_more_steps_when_they_are_brief_and_one_when_it_is_thorough(progress):
    def parts(depth, minutes=25):
        return [row["practice"] for row in progress.plan(plan(depth=depth), minutes, NOON)["parts"]]
    assert parts("brief") == [4, 4, 4, 4] and parts("usual") == [8, 8] and parts("thorough") == [12]
    assert len(parts("brief", 10)) == 2 and len(parts("usual", 10)) == len(parts("thorough", 10)) == 1
    assert len(parts("thorough", 60)) == 2 and all(3 <= one <= 12 for one in parts("thorough", 10))
    # One's own model is not waited for so long, and a thorough step still gets more than a usual one.
    assert [progress.plan(plan(depth=depth), 25, NOON, parts=1, most_new=4)["practice"] for depth in study.DEPTHS] == [4, 4, 6]


def test_one_step_may_be_gone_into_otherwise_than_the_course(progress):
    course = plan(depth="brief")
    progress.keep("depths", {"s1": "thorough"})
    assert progress.depths(course) == {**dict.fromkeys((step["id"] for step in course["steps"]), "brief"), "s1": "thorough"}
    assert [(row["step"], row["practice"]) for row in progress.plan(course, 25, NOON)["parts"]][0] == ("s1", 12)
    # A course that was made before there was a choice is of the usual depth.
    course.pop("depth")
    assert set(progress.depths({**course, "steps": course["steps"][1:]}).values()) == {"usual"}


def test_whoever_wants_it_thoroughly_says_it_in_their_own_words_too():
    [step] = plan(3)["steps"][:1]
    assert "explain" in study.ways(step, None, "thorough") and "explain" not in study.ways(step) and "explain" not in study.ways(step, None, "brief")
    assert "explain" not in study.ways({**step, "kind": "hands", "by": ["do"]}, None, "thorough")  # a chord is played, not told of


def test_the_weeks_follow_the_depth():
    course, usual = plan(16), {f"s{at}": 1 + (at - 1) // 4 for at in range(1, 17)}
    told = lambda depth, out=(), short=(): probe.weeks(course["steps"], set(out), set(short), dict.fromkeys(usual, depth))  # noqa: E731
    assert told("usual") == usual == probe.weeks(course["steps"], set(), set())
    assert max(told("brief").values()) == 2 and max(told("thorough").values()) == 6
    known = [f"s{at}" for at in range(1, 9)]
    assert max(told("brief", known).values()) == 1 and max(told("thorough", known).values()) == 3 and {told("thorough", known)[one] for one in known} == {0}
    assert max(told("thorough", short=usual).values()) == 3  # known in part: half of one and a half


def test_a_date_is_kept_more_easily_when_it_is_brief(progress):
    course = {**plan(16), "until": "2025-12-28", "days": 7}
    states = {step["id"]: {"state": "new"} for step in course["steps"]}
    fits = {depth: study.pace({**course, "depth": depth}, states, 1766311200 - 7 * study.DAY)["fits"] for depth in study.DEPTHS}
    assert fits == {"brief": True, "usual": False, "thorough": False}


def test_a_shared_course_keeps_its_depth_and_a_word_nobody_knows_is_the_usual_one(progress):
    course = plan(depth="thorough")
    arrived, _tasks = study.arrived(json.loads(json.dumps(study.shared(course, progress))))
    assert arrived["depth"] == "thorough"
    assert plan(depth="bottomless")["depth"] == "usual" == study.clean_course({"title": "T", "steps": course["steps"]}, {"goal": "G"})["depth"]


def test_an_explanation_at_another_depth_is_kept_for_whoever_goes_back(progress):
    usual, brief = {"idea": "as ever"}, {"idea": "short", "depth": "brief"}
    progress.keep_idea("s1", usual)
    assert progress.idea("s1", "usual") == usual and progress.idea("s1", "brief") is None
    progress.keep_idea("s1", brief)
    assert progress.idea("s1") == brief and progress.idea("s1", "usual") == usual and progress.idea("s1", "brief") == brief
    progress.keep_idea("s1", usual)
    assert progress.idea("s1") == usual and progress.idea("s1", "brief") == brief
    progress.keep_idea("s1", {"idea": "with a wish"}, anew=True)  # what was said without the wish is out of date
    assert progress.idea("s1", "brief") is None


# What the models are asked for -------------------------------------------------------------------------------------------------
def test_the_models_are_told_how_deep_and_nothing_when_it_is_the_usual_depth():
    course, given = plan(), {"goal": "Learn", "language": "en", "level": "new", "minutes": 25, "days": 4}
    step, text = course["steps"][0], lambda rows: "\n".join(row["content"] for row in rows)
    drawn = {depth: text(roles.ask_map({**given, "depth": depth}, "2026-12-26")) for depth in study.DEPTHS}
    assert drawn["usual"] == text(roles.ask_map(given, "2026-12-26")) and "essentials only" in drawn["brief"] and "thoroughly" in drawn["thorough"]
    told = {depth: text(roles.ask_idea(course, step, depth=depth)) for depth in study.DEPTHS}
    assert told["usual"] == text(roles.ask_idea(course, step)) and "30 to 80 words" in told["brief"] and "180 to 320 words" in told["thorough"]
    assert '"second"' in told["thorough"] and '"second"' not in told["brief"] + told["usual"]
    asked = {depth: text(roles.ask_tasks(course, step, 4, depth=depth)) for depth in study.DEPTHS}
    assert asked["usual"] == text(roles.ask_tasks(course, step, 4)) and "essentials only" in asked["brief"] and '"kind":"explain"' in asked["thorough"] and '"kind":"explain"' not in asked["usual"]
    # What is known in part is said in half the words, but not to somebody who asked for all of them.
    assert "half the words" in text(roles.ask_idea(course, step, part=True)) and "half the words" not in text(roles.ask_idea(course, step, part=True, depth="thorough"))
    assert "“Will he come?”" in text(roles.ask_idea(course, step, depth="thorough", guess="Will he come?"))


def test_the_second_case_is_read_where_there_is_one():
    row = {"before": "Will he come?", "idea": "The past after if says that a thing is not so. " * 3, "example": {"text": "If I had time", "steps": ["there is none"]}, "trap": "No would after if."}
    assert "second" not in roles.read_idea(json.dumps(row), plan())
    assert roles.read_idea(json.dumps({**row, "second": {"text": "If I have time", "steps": ["there may be some"]}}), plan())["second"] == {"text": "If I have time", "steps": ["there may be some"]}
    assert "second" not in roles.read_idea(json.dumps({**row, "second": {"text": "", "steps": []}}), plan()) and "second" not in roles.read_idea(json.dumps({**row, "second": "none"}), plan())


# At work ----------------------------------------------------------------------------------------------------------------------------
class Deep(Models):
    """Twelve steps, and explanations that say how deep they are."""
    def map(self, _system, _user):
        rows = [{"title": f"Тема {at}", "can": f"считает по теме {at}", "about": f"Счёт {at}.", "kind": "understand", "by": ["number"], "needs": [], "week": 1 + (at - 1) // 3} for at in range(1, 13)]
        return json.dumps({"title": "Устный счёт", "goal": "Считаешь в уме", "icon": "target", "subject": "", "cannot": [], "promise": [], "steps": rows}, ensure_ascii=False)

    def idea(self, system, user):
        told = json.loads(super().idea(system, user))
        depth = "Кратко. " if "30 to 80 words" in system else "Подробно. " if "180 to 320 words" in system else "Обычно. "
        return json.dumps({**told, "idea": depth + told["idea"], **({"second": {"text": "Сравни 2 + 3 и 3 + 2", "steps": ["Сумма та же."]}} if '"second"' in system else {})}, ensure_ascii=False)

    def explained(self, _system, _user):
        return '{"said": [true, true], "wrong": "", "say": "Верно."}'


@pytest.fixture
def deep(desk, monkeypatch):  # noqa: F811
    """A server that answers several side by side, and models that make no mistakes."""
    desk.models = Deep()
    desk.models.slips = False
    monkeypatch.setattr(external_models, "ask", desk.models)
    monkeypatch.setattr(external_models, "provider_of", lambda *_args, **_more: "openrouter")
    return desk


def begun(desk, depth="usual"):  # noqa: F811
    identifier = desk.ask("begin", goal="Считать в уме", level="new", minutes=25, days=4, depth=depth)["draft"]
    desk.settle()
    desk.ask("accept", id=identifier)
    desk.settle()
    return identifier


def lesson(desk, identifier):  # noqa: F811
    return desk.ask("open", id=identifier)["open"]["lesson"]


def of(told, step):
    """The tasks of the lesson that are on a step."""
    return [task for stage in told["stages"] for task in stage.get("tasks", ()) if task["step"] == step]


def asked(desk, role):  # noqa: F811
    return sum(row["role"] == role for row in desk.models.asked)


@pytest.mark.parametrize("depth,steps,tasks,word", [("brief", 3, 4, "Кратко"), ("usual", 1, 8, "Обычно"), ("thorough", 1, 12, "Подробно")])
def test_the_first_lesson_is_as_deep_as_was_asked(deep, depth, steps, tasks, word):
    identifier = begun(deep, depth)
    told, course = lesson(deep, identifier), deep.ask("open", id=identifier)["open"]
    new = [stage for stage in told["stages"] if stage["kind"] == "new"]
    assert course["course"]["depth"] == depth and [stage["depth"] for stage in new] == [depth] * steps
    assert all(stage["idea"]["idea"].startswith(word) and bool(stage["idea"].get("second")) == (depth == "thorough") for stage in new)
    assert [len(of(told, stage["step"])) for stage in new] == [tasks] * steps
    kinds = [task["kind"] for stage in new for task in of(told, stage["step"])]
    assert kinds.count("explain") == (study.OWN_WORDS if depth == "thorough" else 0) and kinds[0] != "explain"  # never the first of them
    assert max(course["weeks"].values()) == {"brief": 2, "usual": 4, "thorough": 6}[depth]


@pytest.mark.parametrize("depth", ["brief", "usual", "thorough"])
def test_no_more_kinds_of_tasks_are_asked_for_than_tasks(deep, depth):
    """"3 tasks, of each kind about as many" with four kinds after it: a model wrote twelve, and all of them were paid for."""
    class Rich(Deep):
        def map(self, system, user):
            told = json.loads(super().map(system, user))
            for row in told["steps"]:
                row["by"] = ["choose", "type", "order"]
            return json.dumps({**told, "subject": "en"}, ensure_ascii=False)

        def tasks(self, system, _user):
            return '{"tasks": []}'
    deep.models.__class__ = Rich
    begun(deep, depth)
    rows = [(int(re.search(r"Make (\d+) task", row["user"])[1]), row["system"].count('- {"kind":"')) for row in deep.models.asked if row["role"] == "tasks"]
    assert len(rows) > 3 and all(1 <= kinds <= count for count, kinds in rows), rows
    # A few to spare, and fewer of them where only a few are wanted.
    if depth == "brief":
        assert all(sum(count for count, _kinds in rows[at:at + 2]) <= 5 for at in (0, 2, 4))


def test_the_step_before_the_learner_can_be_made_brief_or_thorough_and_back(deep):
    identifier = begun(deep)
    deep.ask("start", id=identifier)
    told = lesson(deep, identifier)
    step, first = told["stages"][0]["step"], told["stages"][1]["tasks"][0]
    before = told["stages"][0]["idea"]["before"]
    # One task is done already: it stays, whatever is chosen.
    deep.ask("solution", id=identifier, task=first["id"])
    ideas = asked(deep, "idea")
    told = deep.ask("depth", id=identifier, step=step, depth="brief")["open"]["lesson"]
    assert told["stages"][0]["idea"]["idea"].startswith("Кратко") and told["stages"][0]["depth"] == "brief" and told["stages"][0]["idea"]["before"] == before
    assert len(of(told, step)) == 4 and of(told, step)[0]["id"] == first["id"] and asked(deep, "idea") == ideas + 1
    # More of them: what was put away comes back, and only the rest is written.
    made = asked(deep, "tasks")
    told = deep.ask("depth", id=identifier, step=step, depth="thorough")["open"]["lesson"]
    assert told["stages"][0]["idea"]["second"] and len(of(told, step)) >= 8
    deep.settle()
    told = lesson(deep, identifier)
    assert len(of(told, step)) == 12 and len({task["id"] for task in of(told, step)}) == 12 and asked(deep, "tasks") > made and [task["kind"] for task in of(told, step)].count("explain") == study.OWN_WORDS
    # Back again costs nothing.
    everything = len(deep.models.asked)
    told = deep.ask("depth", id=identifier, step=step, depth="usual")["open"]["lesson"]
    assert told["stages"][0]["idea"]["idea"].startswith("Обычно") and len(of(told, step)) == 8 and len(deep.models.asked) == everything
    assert "explain" not in {task["kind"] for task in of(told, step)}  # those are what only the other depth asked for
    # It was said of this step alone.
    course = deep.hub.course(identifier)
    assert course["depth"] == "usual" and deep.hub.progress(course).kept("depths") == {step: "usual"}


def test_when_the_teacher_has_no_answer_everything_stays_as_it_was(deep):
    identifier = begun(deep)
    deep.ask("start", id=identifier)
    told = lesson(deep, identifier)
    deep.models.before = [Reply("no", 503)] * 8
    assert deep.refused("depth", id=identifier, step=told["stages"][0]["step"], depth="thorough")["key"].startswith("studyTrouble_")
    deep.models.before = []
    again = lesson(deep, identifier)
    assert again["stages"][0]["depth"] == "usual" and again["stages"][0]["idea"] == told["stages"][0]["idea"] and len(of(again, told["stages"][0]["step"])) == 8


def test_a_lesson_that_waits_is_put_together_anew_out_of_what_there_is(deep):
    identifier = begun(deep)
    first = [task["id"] for task in lesson(deep, identifier)["stages"][1]["tasks"]]
    deep.ask("edit", id=identifier, depth="thorough")
    deep.settle()
    told = lesson(deep, identifier)
    step = told["stages"][0]["step"]
    assert told["state"] == "ready" and told["stages"][0]["depth"] == "thorough" and len(of(told, step)) == 12 and set(first) <= {task["id"] for task in of(told, step)}
    # The same depth once more is no change at all.
    everything = len(deep.models.asked)
    deep.ask("edit", id=identifier, depth="thorough")
    deep.ask("edit", id=identifier, depth="nonsense")
    deep.settle()
    assert len(deep.models.asked) == everything and deep.hub.course(identifier)["depth"] == "thorough"


def test_a_lesson_that_is_just_being_made_is_made_for_the_new_depth(deep):
    """Changed while the team is at work: what they have made already goes into the lesson all the same."""
    identifier = deep.ask("begin", goal="Считать в уме", level="new", minutes=25, days=4)["draft"]
    deep.settle()
    hold, real = threading.Event(), deep.models.idea

    def slow(system, user):
        hold.wait(20)
        return real(system, user)
    deep.models.idea = slow
    deep.ask("accept", id=identifier)
    spin_until(deep.app, lambda: asked(deep, "idea") == 1)
    assert deep.hub.progress(deep.hub.course(identifier)).open_lesson() is None
    deep.ask("edit", id=identifier, depth="thorough")
    hold.set()
    deep.settle()
    told = lesson(deep, identifier)
    assert told["stages"][0]["depth"] == "thorough" and told["stages"][0]["idea"]["idea"].startswith("Подробно") and len(of(told, told["stages"][0]["step"])) == 12


def test_a_lesson_that_is_going_on_is_left_alone_and_the_next_one_follows(deep):
    identifier = begun(deep)
    deep.ask("start", id=identifier)
    told, everything = lesson(deep, identifier), len(deep.models.asked)
    deep.ask("edit", id=identifier, depth="brief")
    deep.settle()
    assert [stage["kind"] for stage in lesson(deep, identifier)["stages"]] == [stage["kind"] for stage in told["stages"]] and len(deep.models.asked) == everything
    deep.ask("solution", id=identifier, task=told["stages"][1]["tasks"][0]["id"])
    deep.ask("finish", id=identifier)
    deep.hub.put(kind="lesson", course=identifier, ahead=True)
    deep.settle()
    new = [stage for stage in lesson(deep, identifier)["stages"] if stage["kind"] == "new"]
    assert len(new) >= 2 and {stage["depth"] for stage in new} == {"brief"}


def test_a_plan_that_is_drawn_anew_keeps_the_depth_unless_another_is_named(deep):
    identifier = begun(deep, "brief")
    for more, depth in (({}, "brief"), ({"depth": "thorough"}, "thorough")):
        deep.ask("redraw", id=identifier, **more)
        deep.settle()
        assert deep.hub.course(identifier)["depth"] == depth
    assert deep.refused("depth", id=identifier, step="s99", depth="brief") and deep.refused("depth", id=identifier, step="s1", depth="none")


def held(deep):
    """The composer waits until it is let go."""
    hold, real = threading.Event(), deep.models.tasks

    def slow(system, user):
        hold.wait(20)
        return real(system, user)
    deep.models.tasks = slow
    return hold


def test_two_steps_made_thorough_one_after_the_other_both_get_their_tasks(deep):
    identifier = begun(deep, "brief")
    deep.ask("start", id=identifier)
    first, second, third = [stage["step"] for stage in lesson(deep, identifier)["stages"] if stage["kind"] == "new"]
    hold = held(deep)
    deep.ask("depth", id=identifier, step=first, depth="thorough")
    deep.ask("depth", id=identifier, step=second, depth="thorough")  # while the tasks of the first are being made
    hold.set()
    deep.settle()
    told = lesson(deep, identifier)
    assert [len(of(told, step)) for step in (first, second, third)] == [12, 12, 4]


def test_a_lesson_that_ends_meanwhile_does_not_hold_up_the_next_one(deep):
    deep.bridge.settings.save({"study_ahead": True})
    identifier = begun(deep)
    deep.ask("start", id=identifier)
    told = lesson(deep, identifier)
    hold = held(deep)
    deep.ask("depth", id=identifier, step=told["stages"][0]["step"], depth="thorough")
    deep.ask("solution", id=identifier, task=told["stages"][1]["tasks"][0]["id"])
    deep.ask("finish", id=identifier)
    hold.set()
    deep.settle()
    assert lesson(deep, identifier)["state"] == "ready" and lesson(deep, identifier)["id"] != told["id"]


def test_while_the_tasks_are_being_made_the_learner_goes_on(deep):
    """They come into the lesson when they are there; what was answered meanwhile stays answered."""
    identifier = begun(deep)
    deep.ask("start", id=identifier)
    told = lesson(deep, identifier)
    step = told["stages"][0]["step"]
    deep.ask("depth", id=identifier, step=step, depth="thorough")
    deep.ask("solution", id=identifier, task=told["stages"][1]["tasks"][0]["id"])
    deep.settle()
    spin_until(deep.app, lambda: len(of(lesson(deep, identifier), step)) == 12)
    again = lesson(deep, identifier)
    assert of(again, step)[0]["done"]["open"] and again["state"] == "going" and re.fullmatch(r"\d+", str(again["takes"]))
