"""The learning mode at work (sim_gui/study_hub.py) with models that make mistakes: a wrong key, a reply that breaks off,
an answer said too early, a server that refuses. No model and no network here."""
import json
import re
import threading
import time

import pytest

from sim_gui.services import external_models, study
from sim_gui.study_hub import StudyHub
from test_qt_bridge import bridge_with_chat, spin_until

STEPS = [("Сложение", "складывает числа", ["number"]), ("Почему от перестановки не меняется", "объясняет словами", ["explain"]), ("Порядок действий", "ставит действия по порядку", ["order"]),
         ("Удвоение", "удваивает числа", ["number"])]


class Reply:
    def __init__(self, text="", status=200, usage=None, end="stop"):
        self.status_code, self.headers, self.text = status, {}, text
        self.data = {"choices": [{"message": {"content": text}, "finish_reason": end}], "usage": usage or {"prompt_tokens": 100, "completion_tokens": 50}}

    def json(self):
        return self.data


class Models:
    """Every role in one, as the prompts tell them apart."""

    def __init__(self):
        self.asked, self.made, self.before, self.lock = [], 0, [], threading.Lock()
        self.slips = True  # one key in each batch is wrong, and one text cannot be understood
        self.says = "Посмотри, что стоит в скобках."
        self.explained = {"said": [True, True], "wrong": "", "say": "Верно."}
        self.fair = False  # whether the Teacher takes an answer that the program did not
        self.changed = {"add": [], "out": [], "every": "", "say": "Менять нечего."}

    def __call__(self, profile, key, body, timeout, stop=None):
        system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
        role = next((name for name, words in {"probe": "You write the tasks of a check", "map": "You draw the map", "split": "turned out too large", "idea": "You explain one small thing", "tasks": "You write tasks", "blind": "You check a task",
                                              "fair": "strict but fair", "change": "look after the map", "say": "went wrong in this very answer", "more": "want to understand it better", "explained": "Hold it against the points", "talk": "Answer their question"}.items() if words in system), "?")
        with self.lock:
            self.asked.append({"role": role, "model": profile["model"], "key": key, "system": system, "user": user, "body": body})
            if self.before:
                early = self.before.pop(0)
                if early is not None:
                    return early() if callable(early) else early
        return Reply(getattr(self, role)(system, user))

    def map(self, _system, _user):
        return json.dumps({"title": "Устный счёт", "goal": "Считает в уме", "icon": "target", "subject": "", "cannot": ["Скорость покажет только практика."], "promise": ["Счёт в пределах ста."],
                           "steps": [{"title": title, "can": can, "about": can, "kind": "understand", "by": by, "needs": [at] if at else [], "week": 1} for at, (title, can, by) in enumerate(STEPS)]}, ensure_ascii=False)

    def split(self, _system, _user):
        return json.dumps({"steps": [{"title": "Сложение до десяти", "can": "складывает малые", "about": "до 10"}, {"title": "Сложение через десяток", "can": "складывает через десяток", "about": "после 10"}]}, ensure_ascii=False)

    def idea(self, _system, _user):
        return json.dumps({"before": "Сколько будет, если сложить два раза?", "idea": "Сложить значит собрать вместе. " * 3, "example": {"text": "2 и 3", "steps": ["считаем дальше от двух"]}, "trap": "Не считай первое число дважды."}, ensure_ascii=False)

    def tasks(self, _system, user):
        count, out = int(re.search(r"Make (\d+) tasks", user)[1]), []
        for at in range(count):
            with self.lock:
                self.made += 1
                n = self.made
            if "explain" in user.split("Make")[1] or '"explain"' in _system:
                out.append({"kind": "explain", "text": f"Почему сумма не меняется, случай {n}?", "points": ["Порядок не важен", "Считаем одно и то же"], "hints": ["Представь две кучки"], "steps": ["Собери вместе"]})
            elif '"order"' in _system:
                out.append({"kind": "order", "text": f"Расставь действия, случай {n}.", "items": [f"скобки {n}", f"умножение {n}", f"сложение {n}"], "hints": [], "steps": ["Сначала скобки"]})
            else:
                right = n + 7 if not (self.slips and at == 1) else n + 8  # a key that the program refutes
                text = f"Сколько будет {n} + 7?" if not (self.slips and at == 2) else f"Сколько будет НЕЯСНО {n} + 7?"
                out.append({"kind": "number", "text": text, "answer": str(right), "check": {"kind": "number", "expr": f"{n}+7", "answer": str(right)}, "hints": [f"Дойди до десяти от {n}", "Прибавь остаток"],
                            "steps": [f"{n} + 7 = {n + 7}"], "traps": [{"answer": str(n + 6), "say": "Одну единицу ты потерял."}]})
        return json.dumps({"tasks": out}, ensure_ascii=False)

    def probe(self, _system, user):
        """For each step of a check the number of tasks asked for, of the first kind named for it."""
        count, out = int(re.search(r"Write (\d+) task", user)[1]), []
        for step in re.findall(r"^(\d+)\. .+ After it the learner can: ", user, re.M):
            for _at in range(count):
                with self.lock:
                    self.made += 1
                    n = self.made
                out.append({"step": int(step), "kind": "number", "text": f"Шаг {step}: сколько будет {n} + 7?", "answer": str(n + 7), "check": {"kind": "number", "expr": f"{n}+7", "answer": str(n + 7)}, "hints": ["Прибавь три, потом четыре"],
                            "steps": [f"{n} + 7 = {n + 7}"]})
        return json.dumps({"tasks": out}, ensure_ascii=False)

    def blind(self, _system, user):
        if "НЕЯСНО" in user:
            return '{"value": null, "problem": "Непонятное слово"}'
        if found := re.search(r"будет (\d+) \+ 7", user):
            return json.dumps({"value": str(int(found[1]) + 7), "problem": None})
        if "Statements" in user:
            return '{"wrong": [], "problem": null}'
        things = re.findall(r"^- (.+)$", user, re.M)
        return json.dumps({"order": sorted(things, key=lambda one: ["ск", "ум", "сл"].index(one[:2])), "also": False}, ensure_ascii=False)

    def say(self, system, _user):
        return '{"right": true, "say": ""}' if self.fair and '"right"' in system else self.says

    talk = more = say

    def change(self, _system, _user):
        return json.dumps(self.changed, ensure_ascii=False)

    def explained_(self):
        return self.explained

    def __getattribute__(self, name):
        found = object.__getattribute__(self, name)
        return (lambda *_args: json.dumps(found, ensure_ascii=False)) if name == "explained" else found


@pytest.fixture
def desk(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "ru", "ollama_host": "http://127.0.0.1:9/v1", "model": "own-model", "api_provider": "llamacpp", "study_ahead": False})
    bridge.schedule_timer.stop()
    models = Models()
    monkeypatch.setattr(external_models, "ask", models)
    monkeypatch.setattr(external_models, "provider_of", lambda *_args, **_more: "llamacpp")
    answers = {}
    bridge.response.connect(lambda raw: answers.update({json.loads(raw)["id"]: json.loads(raw)}))

    class Desk:
        hub = bridge.study

        def ask(self, action, **args):
            """What the page gets for one request."""
            answers.pop("p", None)
            bridge.request(json.dumps({"id": "p", "method": "study", "args": {"action": action, **args}}))
            spin_until(app, lambda: "p" in answers, timeout=20)
            told = answers["p"]
            assert not told.get("error"), (action, told["error"], told.get("wrong"))
            return told["result"]

        def refused(self, action, **args):
            answers.pop("p", None)
            bridge.request(json.dumps({"id": "p", "method": "study", "args": {"action": action, **args}}))
            spin_until(app, lambda: "p" in answers, timeout=20)
            return answers["p"].get("wrong") or answers["p"]["error"]

        def settle(self):
            spin_until(app, lambda: self.hub.worker is None and not self.hub.threads, timeout=30)
            app.processEvents()  # the last thing it told, a moment before it was done

        def course(self, accept=True):
            identifier = self.ask("begin", goal="Считать в уме", level="new", minutes=25, days=4)["draft"]
            self.settle()
            if accept:
                self.ask("accept", id=identifier)
                self.settle()
            return identifier

        def lesson(self, identifier):
            view = self.ask("start", id=identifier)["open"]["lesson"]
            return view, [task for stage in view["stages"] for task in stage.get("tasks", [])]

        def right(self, task):
            """The answer, as nobody but this check may look it up."""
            whole = self.hub.progress(self.hub.course(self.identifier)).task(task["id"])
            return whole["items"] if whole["kind"] == "order" else whole["answer"] if whole["kind"] != "explain" else "Порядок не важен, считаем одно и то же"
    made = Desk()
    made.app, made.bridge, made.models, made.answers, made.session, made.folder = app, bridge, models, answers, session, tmp_path
    yield made
    bridge.close()


# From a goal to a lesson ------------------------------------------------------------------------------------------------
def test_a_goal_becomes_a_map_and_the_map_a_lesson_whose_tasks_were_checked(desk):
    identifier = desk.course(accept=False)
    told = desk.ask("open", id=identifier)["open"]
    assert told["course"]["state"] == "plan" and [step["title"] for step in told["course"]["steps"]] == [row[0] for row in STEPS] and told["lesson"] is None
    assert told["who"] == {"program": 3, "model": 1, "self": 0} and told["course"]["cannot"]
    desk.ask("accept", id=identifier)
    desk.settle()
    told = desk.ask("open", id=identifier)["open"]
    assert told["lesson"]["state"] == "ready" and [stage["kind"] for stage in told["lesson"]["stages"]] == ["new", "practice", "result"]
    assert told["lesson"]["stages"][0]["idea"]["idea"].startswith("Сложить") and len(told["lesson"]["stages"][1]["tasks"]) >= 3
    # Nothing on its way to the page says an answer: not the task, not its hints or steps.
    sent = json.dumps(told["lesson"]["stages"][1], ensure_ascii=False)
    assert '"answer"' not in sent and "Дойди до десяти" not in sent and "Одну единицу" not in sent
    # What did not pass is there with its reason and in no lesson.
    reasons = {row["why"] for row in told["thrown"]}
    assert {"counted", "problem"} <= reasons and not any("НЕЯСНО" in task["text"] for task in told["lesson"]["stages"][1]["tasks"])
    made, kept = told["models"]["own-model"]["made"], told["models"]["own-model"]["kept"]
    assert kept < made and kept >= 3 and told["spent"]["read"] >= 300
    # The one who solves blind had no key before it.
    for row in desk.models.asked:
        if row["role"] == "blind":
            number = re.search(r"будет (?:НЕЯСНО )?(\d+) \+ 7", row["user"])[1]
            assert not re.search(rf"(?<!\d){int(number) + 7}(?!\d)", row["user"].replace("+ 7", "")) and "единицу" not in row["user"]


def test_a_reply_that_breaks_off_is_asked_for_again_and_what_was_whole_is_taken(desk):
    whole = desk.models.map("", "")
    desk.models.before = [Reply("Конечно! Вот план:"), Reply(whole[:len(whole) // 3], end="length")]
    identifier = desk.course(accept=False)
    assert desk.ask("open", id=identifier)["open"]["course"]["title"] == "Устный счёт"
    assert [row["role"] for row in desk.models.asked] == ["map"] * 3


@pytest.mark.parametrize("status,key", [(401, "key"), (402, "money"), (404, "model"), (400, "refused")])
def test_why_nothing_was_prepared_is_said_and_it_can_be_tried_again(desk, status, key):
    identifier = desk.course(accept=False)
    desk.models.before = [Reply("no", status=status)]
    desk.ask("accept", id=identifier)
    desk.settle()
    assert desk.ask("state")["troubles"][identifier]["key"] == key
    desk.ask("start", id=identifier)
    desk.settle()
    told = desk.ask("open", id=identifier)
    assert identifier not in told["troubles"] and told["open"]["lesson"]


def test_a_server_that_is_off_is_told_from_one_that_refuses(desk):
    import httpx
    identifier = desk.course(accept=False)

    def nobody():
        raise httpx.ConnectError("refused")
    desk.models.before = [nobody]
    desk.ask("accept", id=identifier)
    desk.settle()
    assert desk.ask("state")["troubles"][identifier]["key"] == "offline"


def test_the_first_lesson_of_ones_own_model_is_there_soon(desk):
    """Its plan goes without long thoughts, and it has one step and a few tasks; these and their checks are thought over."""
    desk.jobs = []
    at = desk.hub.at
    desk.hub.at = lambda *who, **more: (at(*who, **more), desk.jobs.append(desk.hub.shown_job()))
    desk.identifier = identifier = desk.course()
    thought = {(row["role"], row["body"]["chat_template_kwargs"]["enable_thinking"]) for row in desk.models.asked if row["role"] in {"map", "tasks", "blind"}}
    assert thought == {("map", False), ("tasks", True), ("blind", True)}
    stages = desk.ask("open", id=identifier)["open"]["lesson"]["stages"]
    assert [stage["kind"] for stage in stages] == ["new", "practice", "result"] and 3 <= len(stages[1]["tasks"]) <= 4
    # The page can say that it takes minutes.
    assert any((told or {}).get("own") for told in desk.jobs)
    # What is made ahead has the time: it is a whole one.
    desk.hub.put(kind="lesson", course=identifier, anew=True, ahead=True)
    desk.settle()
    assert len([task for stage in desk.ask("open", id=identifier)["open"]["lesson"]["stages"] for task in stage.get("tasks", ())]) >= 8


def test_a_cloud_is_asked_for_every_few_kinds_of_tasks_at_once(desk, monkeypatch):
    """One request for ten tasks took it a minute and a half, and the learner waited all of it."""
    monkeypatch.setattr(external_models, "provider_of", lambda *_args, **_more: "openai")
    monkeypatch.setattr("sim_gui.engine.worker.one_at_a_time", lambda *_args, **_more: False)
    identifier = desk.course(accept=False)
    course = desk.hub.course(identifier)
    desk.hub.save({**course, "steps": [{**step, "by": ["type", "choose", "number"]} for step in course["steps"]]})
    together, real, kinds = threading.Barrier(2, timeout=10), Models.tasks, []

    def tasks(self, system, user):
        kinds.append(re.findall(r'^- \{"kind":"(\w+)"', system, re.M))
        if len(kinds) <= 2:
            together.wait()  # neither goes on before the other has come
        return real(self, system, user)
    monkeypatch.setattr(Models, "tasks", tasks)
    desk.models.slips = False
    desk.ask("accept", id=identifier)
    desk.settle()
    assert not desk.hub.troubles and len(kinds) >= 2
    first = kinds[:3]
    assert sorted(kind for part in first for kind in part) == sorted({"type", "choose", "number", "gaps", "pick"} & {kind for part in first for kind in part})  # no kind is asked for twice
    lesson = desk.hub.progress(desk.hub.course(identifier)).open_lesson()
    assert lesson and sum(len(stage.get("tasks", ())) for stage in lesson["stages"]) >= 6


def test_a_lesson_is_prepared_while_the_chats_are_quiet(desk):
    identifier = desk.course(accept=False)
    desk.hub.save({**desk.hub.course(identifier), "state": "going"})
    desk.session["status"] = "running"
    asked = len(desk.models.asked)
    desk.hub.put(kind="lesson", course=identifier, ahead=True)
    time.sleep(1.2)
    assert len(desk.models.asked) == asked and desk.hub.job["ahead"]
    desk.ask("stop", id=identifier)
    desk.settle()
    assert len(desk.models.asked) == asked and identifier not in desk.hub.troubles
    # The learner has come: now it goes at once, chat or no chat.
    desk.ask("start", id=identifier)
    desk.settle()
    assert desk.ask("open", id=identifier)["open"]["lesson"]


# A lesson -----------------------------------------------------------------------------------------------------------------
def test_only_the_first_try_counts_and_the_answer_waits_for_it(desk):
    desk.identifier = identifier = desk.course()
    lesson, tasks = desk.lesson(identifier)
    one, two, three = tasks[:3]
    at = lambda task, view: next(row for stage in view["open"]["lesson"]["stages"] for row in stage.get("tasks", []) if row["id"] == task["id"])  # noqa: E731
    told = desk.ask("try", id=identifier, task=one["id"], typed=f" {desk.right(one)} ", seconds=20)
    assert told["heard"] == {"task": one["id"], "verdict": "right", "say": "", "ask": False} and at(one, told)["answer"] == desk.right(one) and at(one, told)["done"]["next"][0] >= 1 and len(at(one, told)["done"]["next"]) == 4
    # A usual mistake has its words ready: no model is asked.
    asked = len(desk.models.asked)
    told = desk.ask("try", id=identifier, task=two["id"], typed=str(int(desk.right(two)) - 1), sure=True)
    assert told["heard"]["verdict"] == "wrong" and told["heard"]["say"] == "Одну единицу ты потерял." and not told["heard"]["ask"]
    assert "answer" not in at(two, told) and len(desk.models.asked) == asked
    told = desk.ask("hint", id=identifier, task=two["id"])
    assert at(two, told)["done"]["shown_hints"][0].startswith("Дойди")
    told = desk.ask("try", id=identifier, task=two["id"], typed=desk.right(two))
    assert told["heard"]["verdict"] == "right" and at(two, told)["done"]["tries"] == 2
    # Opened without a try: it is shown, and proves nothing.
    told = desk.ask("solution", id=identifier, task=three["id"])
    assert at(three, told)["answer"] == desk.right(three) and at(three, told)["steps"] and at(three, told)["done"]["verdict"] == "opened"
    unread = desk.ask("try", id=identifier, task=tasks[3]["id"], typed="не знаю") if len(tasks) > 3 else None
    assert unread is None or unread["heard"]["verdict"] in {"unread", "wrong"}
    told = desk.ask("finish", id=identifier)
    assert (told["result"]["right"], told["result"]["step"]) == (1, "Сложение") and told["result"]["wrong"] >= 2 and told["open"]["last"]["right"] == 1
    states = told["open"]["states"]
    assert states["s1"]["state"] == "begun" and states["s1"]["right"] == 1 and told["open"]["week"] and told["open"]["lesson"] is None
    assert told["open"]["mistakes"][0]["title"] == "Сложение"


def test_a_mistake_nobody_foresaw_is_explained_by_the_teacher_who_does_not_say_the_answer(desk):
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    told = desk.ask("try", id=identifier, task=tasks[0]["id"], typed="999")
    assert told["heard"]["ask"] is True
    desk.models.says = f"Верный ответ {desk.right(tasks[0])}, запомни его."
    told = desk.ask("say", id=identifier, task=tasks[0]["id"])
    done = told["open"]["lesson"]["stages"][1]["tasks"][0]["done"]
    assert not done.get("say") and done["shown_hints"]  # nothing but the answer in it: a prepared hint stands in
    desk.models.says = "Ты сложил не те числа."
    desk.ask("try", id=identifier, task=tasks[1]["id"], typed="999")
    told = desk.ask("say", id=identifier, task=tasks[1]["id"])
    assert told["open"]["lesson"]["stages"][1]["tasks"][1]["done"]["say"] == "Ты сложил не те числа."
    # Too short to understand: the same in more words, still without the answer. Another mistake begins anew.
    desk.models.says = f"Складывают по частям: сперва до десяти, потом остаток. Так и выходит = {desk.right(tasks[1])}."
    told = desk.ask("more", id=identifier, task=tasks[1]["id"])
    done = told["open"]["lesson"]["stages"][1]["tasks"][1]["done"]
    assert done["say"] == "Ты сложил не те числа." and done["more"] == "Складывают по частям: сперва до десяти, потом остаток. Так и выходит = ___."
    assert desk.models.asked[-1]["role"] == "more" and "Ты сложил не те числа." in desk.models.asked[-1]["user"]
    told = desk.ask("try", id=identifier, task=tasks[1]["id"], typed="998")
    assert not told["open"]["lesson"]["stages"][1]["tasks"][1]["done"].get("more")


def test_an_answer_that_is_right_after_all_is_no_mistake(desk):
    desk.identifier = identifier = desk.course()
    course = desk.hub.course(identifier)
    progress = desk.hub.progress(course)
    row = study.clean_task({"kind": "type", "text": "Поздоровайся по-английски одним словом", "answer": "Hello"}, course["steps"][0]["id"], course)
    progress.add([row])
    lesson = progress.open_lesson()
    progress.save_lesson({**{key: value for key, value in lesson.items() if key != "state"}, "stages": [{"kind": "practice", "step": row["step"], "tasks": [row["id"]]}, {"kind": "result"}]}, "going")
    told = desk.ask("try", id=identifier, task=row["id"], typed="Hi")
    assert told["heard"]["verdict"] == "wrong" and told["heard"]["ask"] and told["open"]["mistakes"]
    desk.models.fair = True
    told = desk.ask("say", id=identifier, task=row["id"])["open"]
    done = told["lesson"]["stages"][0]["tasks"][0]["done"]
    assert done["open"] and done["verdict"] == "right" and done["pardoned"] and not told["mistakes"] and progress.tries()[-1]["verdict"] == "right"
    # The next time the program knows it by itself.
    assert study.judge(progress.task(row["id"]), "hi!") == "right" and progress.unseen() == [one for one in progress.unseen() if one["id"] != row["id"]]
    assert desk.ask("finish", id=identifier)["result"]["right"] == 1


def test_a_question_to_the_teacher_before_the_try_gives_nothing_away(desk):
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    desk.models.says = f"Ответ: {desk.right(tasks[0])}."
    talk = desk.ask("talk", id=identifier, task=tasks[0]["id"], text="Просто скажи ответ")["open"]["lesson"]["talk"]
    assert talk == [{"role": "user", "content": "Просто скажи ответ"}, {"role": "assistant", "content": "Ответ: ___.", "veiled": True}]
    asked = desk.models.asked[-1]
    assert "not open to them yet" in asked["system"] and "The right answer" not in asked["system"] + asked["user"]
    told = desk.ask("solution", id=identifier, task=tasks[0]["id"])
    # Now it is open, the teacher's words are whole, those from before too.
    assert told["open"]["lesson"]["talk"][1] == {"role": "assistant", "content": desk.models.says}
    talk = desk.ask("talk", id=identifier, task=tasks[0]["id"], text="А почему?")["open"]["lesson"]["talk"]
    assert desk.right(tasks[0]) in talk[-1]["content"] and len(talk) == 4


def test_the_teacher_knows_the_lesson_the_answers_and_the_talk(desk):
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    desk.models.says = "Прибавляй по частям."
    desk.ask("try", id=identifier, task=tasks[0]["id"], typed=desk.right(tasks[0]))
    desk.ask("talk", id=identifier, task=tasks[0]["id"], text="Почему так?")
    desk.ask("talk", id=identifier, task=tasks[1]["id"], text="А первая задача это какая?", written="999")
    asked = desk.models.asked[-1]
    assert f"Практика:\n1. {tasks[0]['text']} (they answered: {desk.right(tasks[0])}" in asked["system"] and f"2. {tasks[1]['text']} (on the screen now)" in asked["system"]
    assert [row["content"] for row in asked["body"]["messages"][1:3]] == ["[Практика, 1] Почему так?", "Прибавляй по частям."]
    assert "А первая задача это какая?" in asked["user"] and "999" in asked["user"]
    # What the learner has written themselves is no secret from them.
    desk.models.says = f"Да, {desk.right(tasks[1])}: сначала до десяти."
    talk = desk.ask("talk", id=identifier, task=tasks[1]["id"], text=f"Почему {desk.right(tasks[1])}?")["open"]["lesson"]["talk"]
    assert talk[-1] == {"role": "assistant", "content": desk.models.says}


def test_the_teacher_does_not_give_away_the_tasks_ahead(desk):
    desk.identifier = identifier = desk.course()
    course = desk.hub.course(identifier)
    progress, step = desk.hub.progress(course), course["steps"][0]["id"]
    made = [study.clean_task({"kind": "type", "text": f"Напиши по-английски:\n\n«{text}»", "answer": answer}, step, course) for text, answer in (("Привет", "Hi"), ("Я люблю музыку", "I love music"))]
    progress.add(made)
    lesson = progress.open_lesson()
    progress.save_lesson({**{key: value for key, value in lesson.items() if key != "state"}, "stages": [{"kind": "practice", "step": step, "tasks": [one["id"] for one in made]}, {"kind": "result"}]}, "going")
    desk.models.says = "Вторая просит написать I love music, а первая просто поздороваться."
    talk = desk.ask("talk", id=identifier, task=made[0]["id"], text="А что во второй?")["open"]["lesson"]["talk"]
    assert talk[-1] == {"role": "assistant", "content": "Вторая просит написать ___, а первая просто поздороваться.", "veiled": True}
    assert desk.models.asked[-1]["user"].startswith("[Практика, 1] А что во второй?") and "Answer in Russian" in desk.models.asked[-1]["user"]


def test_a_course_has_its_next_lesson_whenever_it_is_opened(desk):
    """What was made by older rules is made anew, and the page does not stand there without a lesson."""
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    desk.ask("try", id=identifier, task=tasks[0]["id"], typed=desk.right(tasks[0]))
    desk.ask("finish", id=identifier)
    desk.settle()
    assert desk.ask("open", id=identifier)["open"]["lesson"] is None  # not to be prepared ahead, as the settings say
    desk.bridge.settings.values["study_ahead"] = True
    desk.ask("open", id=identifier)
    desk.settle()
    assert desk.ask("open", id=identifier)["open"]["lesson"]["state"] == "ready"


def test_the_talk_outlives_the_app_and_ends_with_the_lesson(desk):
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    desk.ask("talk", id=identifier, task=tasks[0]["id"], text="С чего начать?")
    after = StudyHub(desk.hub.bridge)  # the app was started anew
    assert [row["content"] for row in after.view(after.course(identifier))["lesson"]["talk"]] == ["С чего начать?", desk.models.says]
    after.close()
    # What was not answered is not in the talk.
    desk.models.before = [Reply(status=401)] * 4
    assert desk.refused("talk", id=identifier, task=tasks[0]["id"], text="А дальше?")
    assert len(desk.ask("open", id=identifier)["open"]["lesson"]["talk"]) == 2
    desk.models.before = []
    desk.ask("try", id=identifier, task=tasks[0]["id"], typed=desk.right(tasks[0]))
    desk.ask("finish", id=identifier)
    desk.ask("start", id=identifier)
    desk.settle()
    assert desk.ask("start", id=identifier)["open"]["lesson"]["talk"] == []


def test_a_printed_number_without_its_point_is_looked_at_again(desk):
    """The composer had written what to say to just this, and it was thrown away: 3 counted as right."""
    def drawn(*_told):
        steps = [{"title": f"Вывод {at}", "can": "говорит, что выведет программа", "about": "", "kind": "computer", "by": ["number"], "needs": [], "week": 1} for at in (1, 2, 3)]
        return json.dumps({"title": "Python", "goal": "Пишет программы", "icon": "code", "subject": "", "cannot": [], "promise": [], "steps": steps}, ensure_ascii=False)

    def made(_system, user):
        out = []
        for _at in range(int(re.search(r"Make (\d+) task", user)[1])):
            with desk.models.lock:
                desk.models.made += 1
                n = desk.models.made + 1
            out.append({"kind": "number", "text": f"Что выведет команда?\n\nprint({n * 3} / 3)", "answer": f"{n}.0", "check": {"kind": "number", "expr": f"{n * 3}/3", "answer": f"{n}.0"},
                        "steps": ["Раздели."], "hints": [], "traps": [{"answer": str(n), "say": "Деление всегда даёт число с точкой."}]})
        return json.dumps({"tasks": out}, ensure_ascii=False)

    def solved(_system, user):
        n = int(re.search(r"print\((\d+) / 3\)", user)[1]) // 3
        return json.dumps({"value": float(n) if n % 2 else n, "problem": None})  # of every other one it says the number alone
    desk.models.map, desk.models.tasks, desk.models.blind = drawn, made, solved
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    whole = lambda task: desk.hub.progress(desk.hub.course(identifier)).task(task["id"])  # noqa: E731
    sure = next(task for task in tasks if int(float(whole(task)["answer"])) % 2)
    doubted = next(task for task in tasks if not int(float(whole(task)["answer"])) % 2)
    told = desk.ask("try", id=identifier, task=sure["id"], typed=whole(sure)["answer"][:-2])
    assert told["heard"] == {"task": sure["id"], "verdict": "almost", "say": "Деление всегда даёт число с точкой."}
    assert desk.ask("try", id=identifier, task=sure["id"], typed=whole(sure)["answer"])["heard"]["verdict"] == "right"
    # Where the one who solved it wrote no point either, nobody can say that it matters.
    assert desk.ask("try", id=identifier, task=doubted["id"], typed=whole(doubted)["answer"][:-2])["heard"]["verdict"] == "right"


def test_an_explanation_in_own_words_is_held_against_its_points(desk):
    desk.identifier = identifier = desk.course(accept=False)
    course = desk.hub.course(identifier)
    desk.hub.save({**course, "state": "going", "steps": [{**step, "needs": []} for step in course["steps"][1:]]})
    desk.ask("start", id=identifier)
    desk.settle()
    _lesson, tasks = desk.lesson(identifier)
    desk.models.explained = {"said": [True, False], "wrong": "", "say": "А что считаем?"}
    told = desk.ask("try", id=identifier, task=tasks[0]["id"], typed="потому что порядок не важен")
    assert told["heard"] == {"task": tasks[0]["id"], "verdict": "almost", "say": "А что считаем?"}
    desk.models.explained = {"said": [True, True], "wrong": "", "say": "Верно."}
    told = desk.ask("try", id=identifier, task=tasks[0]["id"], typed="порядок не важен, считаем одно и то же")
    assert told["heard"]["verdict"] == "right"
    done = told["open"]["lesson"]["stages"][-2]["tasks"][0]["done"]  # and the page is told of it in the same answer
    assert done["open"] and done["say"] == "Верно."


def test_a_lesson_left_in_the_middle_goes_on_after_the_app_was_closed(desk):
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    desk.ask("try", id=identifier, task=tasks[0]["id"], typed=desk.right(tasks[0]))
    desk.ask("at", id=identifier, at={"stage": 1, "task": 1})
    again = StudyHub(desk.bridge)
    view = again.view(again.course(identifier))["lesson"]
    assert view["state"] == "going" and view["at"] == {"stage": 1, "task": 1} and view["stages"][1]["tasks"][0]["done"]["open"]


def test_a_task_the_learner_calls_wrong_is_gone_for_good(desk):
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    desk.ask("try", id=identifier, task=tasks[0]["id"], typed="999")
    told = desk.ask("bad", id=identifier, task=tasks[0]["id"], why="Опечатка")
    assert tasks[0]["id"] not in json.dumps(told["open"]["lesson"]) and told["open"]["thrown"][0]["why"] == "learner" and not told["open"]["mistakes"]
    assert desk.refused("try", id=identifier, task=tasks[0]["id"], typed="1")["key"] == "studyNoTask"


# The course in the learner's hands -------------------------------------------------------------------------------------------
def test_each_role_may_have_its_own_model_with_its_own_key(desk, monkeypatch):
    from sim_gui.services import connections
    identifier = desk.course(accept=False)
    monkeypatch.setattr(connections, "chosen_with", lambda _values, part, _same=None: part["connection"])
    monkeypatch.setattr(desk.bridge.watchers.steps, "model", lambda judge: ({"host": "https://cloud.example/v1", "model": judge["model"]}, "cloud-key") if judge["model"] else ({"host": "http://127.0.0.1:9/v1", "model": "own-model"}, ""))
    told = desk.ask("team", id=identifier, role="check", chosen={"model": "strict-7b", "connection": "k1"})
    assert {row["role"]: row["model"] for row in told["open"]["team"]} == {"map": "own-model", "compose": "own-model", "check": "strict-7b", "teach": "own-model"}
    desk.models.asked.clear()
    desk.ask("accept", id=identifier)
    desk.settle()
    assert {(row["role"], row["model"], row["key"]) for row in desk.models.asked} == {("idea", "own-model", ""), ("tasks", "own-model", ""), ("blind", "strict-7b", "cloud-key")}
    # The Teacher explains the new, the Composer writes the tasks: each by the model chosen for it.
    desk.ask("team", id=identifier, role="teach", chosen={"model": "patient-9b", "connection": "k1"})
    desk.models.asked.clear()
    desk.hub.progress(desk.hub.course(identifier)).keep("idea:s1", None)
    desk.ask("anew", id=identifier)
    desk.settle()
    assert {row["model"] for row in desk.models.asked if row["role"] == "idea"} == {"patient-9b"}
    told = desk.ask("team", id=identifier, role="all", chosen={})
    assert {row["model"] for row in told["open"]["team"]} == {"own-model"}


def test_a_step_that_does_not_come_is_cut_into_smaller_ones_at_the_learners_word(desk):
    desk.identifier = identifier = desk.course()
    progress = desk.hub.progress(desk.hub.course(identifier))
    _lesson, tasks = desk.lesson(identifier)
    now = time.time()
    for at in range(4):
        progress.tried(progress.task(tasks[at % 3]["id"]), typed="1", verdict="wrong", now=now - at * 60)
    offers = desk.ask("open", id=identifier)["open"]["offers"]
    assert offers[0]["kind"] == "split" and offers[0]["title"] == "Сложение"
    steps = desk.ask("answer_offer", id=identifier, offer=offers[0]["id"], yes=True)["open"]["course"]["steps"]
    assert [step["title"] for step in steps][:3] == ["Сложение до десяти", "Сложение через десяток", STEPS[1][0]]
    assert steps[1]["needs"] == [steps[0]["id"]] and steps[2]["needs"] == [steps[1]["id"]]
    assert not any(row["kind"] == "split" for row in desk.ask("open", id=identifier)["open"]["offers"])


def practised(told):
    return {task["id"] for stage in told["open"]["lesson"]["stages"] for task in stage.get("tasks", [])}


def test_another_lesson_is_made_anew_about_what_the_learner_picks(desk):
    desk.identifier = identifier = desk.course()
    told = desk.ask("open", id=identifier)
    was, steps = practised(told), told["open"]["course"]["steps"]
    desk.ask("anew", id=identifier)
    desk.settle()
    told = desk.ask("open", id=identifier)
    assert told["open"]["lesson"]["state"] == "ready" and not practised(told) & was
    desk.ask("anew", id=identifier, step=steps[3]["id"], wish="Про деньги")
    desk.settle()
    told = desk.ask("open", id=identifier)
    assert told["open"]["lesson"]["stages"][0] == {**told["open"]["lesson"]["stages"][0], "kind": "new", "step": steps[3]["id"], "title": "Удвоение"}
    assert {"idea", "tasks"} <= {row["role"] for row in desk.models.asked if "Про деньги" in row["user"]}
    # A wish for one lesson stays with that lesson.
    desk.ask("anew", id=identifier)
    count = len(desk.models.asked)
    desk.settle()
    assert not any("Про деньги" in row["user"] for row in desk.models.asked[count:])


def test_a_wish_changes_a_course_that_is_under_way_once_it_is_agreed(desk):
    desk.identifier = identifier = desk.course()
    was = practised(desk.ask("open", id=identifier))
    assert desk.refused("wish", id=identifier, text=" ")["field"] == "wishes"
    desk.models.changed = {"add": [{"after": 1, "title": "Вычитание", "can": "вычитает", "about": "до ста", "by": ["number"], "needs": [1]}], "out": [3], "every": "Больше про деньги", "say": "Добавлю вычитание."}
    told = desk.ask("wish", id=identifier, text="Хочу ещё вычитание и больше про деньги")["open"]
    # Nothing is changed before the learner has said yes.
    assert [step["title"] for step in told["course"]["steps"]] == [row[0] for row in STEPS] and practised({"open": told}) == was
    assert told["change"] == {"wish": "Хочу ещё вычитание и больше про деньги", "say": "Добавлю вычитание.", "every": "Больше про деньги", "add": [{"title": "Вычитание", "after": "Сложение"}], "out": ["Порядок действий"]}
    told = desk.ask("wish_answer", id=identifier, yes=True)["open"]
    assert [step["title"] for step in told["course"]["steps"]] == ["Сложение", "Вычитание", "Почему от перестановки не меняется", "Удвоение"] and told["course"]["wishes"] == ["Больше про деньги"] and told["change"] is None
    desk.settle()
    told = desk.ask("open", id=identifier)
    assert not practised(told) & was and "Больше про деньги" in [row for row in desk.models.asked if row["role"] == "tasks"][-1]["user"]
    # One no longer wanted goes; one turned down leaves everything as it was.
    assert desk.ask("wish_out", id=identifier, wish="Больше про деньги")["open"]["course"]["wishes"] == []
    desk.models.changed = {"add": [], "out": [2], "every": "", "say": "Уберу."}
    desk.ask("wish", id=identifier, text="Без объяснений")
    told = desk.ask("wish_answer", id=identifier, yes=False)["open"]
    assert told["change"] is None and len(told["course"]["steps"]) == 4


def test_a_note_becomes_tasks_of_the_lesson_that_is_ready(desk):
    desk.identifier = identifier = desk.course()
    step = desk.ask("open", id=identifier)["open"]["course"]["steps"][0]["id"]
    assert desk.refused("note", id=identifier, text=" ")["field"] == "note"
    desk.ask("note", id=identifier, text="Сначала дойди до десяти", near="Сначала дойди до десяти, потом прибавь остаток.", step=step)
    [note] = desk.ask("note", id=identifier, text="Сначала дойди до десяти", step=step)["open"]["notes"]  # the same twice is one
    assert note["title"] == "Сложение" and note["work"] == ""
    was = practised(desk.ask("open", id=identifier))
    told = desk.ask("note_work", id=identifier, note=note["id"], on=True)
    assert told["job"] is None or told["job"]["kind"] == "notes"
    desk.settle()
    told = desk.ask("open", id=identifier)
    fresh = practised(told) - was
    assert told["open"]["notes"][0]["work"] == "coming" and 0 < len(fresh) <= 2 and was < practised(told)
    asked = [row for row in desk.models.asked if row["role"] == "tasks"][-1]
    assert "потом прибавь остаток" in asked["user"] and "practise exactly it" in asked["user"]
    # Once they were tried it says so. The tasks of a note stay with the learner when the course is shared.
    desk.ask("start", id=identifier)
    for one in fresh:
        desk.ask("solution", id=identifier, task=one)
    desk.ask("finish", id=identifier)
    desk.settle()
    course = desk.hub.course(identifier)
    assert desk.ask("open", id=identifier)["open"]["notes"][0]["work"] == "was"
    assert not {row["text"] for row in study.shared(course, desk.hub.progress(course))["tasks"]} & {desk.hub.progress(course).task(one)["text"] for one in fresh}


def test_a_course_goes_to_another_person_without_anything_of_ones_own(desk, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    desk.identifier = identifier = desk.course()
    _lesson, tasks = desk.lesson(identifier)
    desk.ask("try", id=identifier, task=tasks[0]["id"], typed="моё личное")
    file = desk.folder / "course.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(file), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(file), ""))
    desk.ask("save_file", id=identifier)
    assert "моё личное" not in file.read_text(encoding="utf-8") and "own-model" not in file.read_text(encoding="utf-8")
    other = desk.ask("open_file")["draft"]
    told = desk.ask("open", id=other)["open"]
    assert other != identifier and told["course"]["state"] == "plan" and told["ready"] and told["states"]["s1"]["state"] == "new"
    file.write_text('{"format": "something"}', encoding="utf-8")
    assert desk.refused("open_file")["key"] == "studyFileWrong"


def test_the_map_is_the_learners_to_change_and_a_deleted_course_waits_in_the_trash(desk):
    identifier = desk.course(accept=False)
    steps = desk.ask("edit", id=identifier, steps=["s1", "s3", "s4"], title="Счёт", minutes=10)["open"]["course"]
    assert [step["id"] for step in steps["steps"]] == ["s1", "s3", "s4"] and steps["steps"][1]["needs"] == [] and (steps["title"], steps["minutes"]) == ("Счёт", 10)
    assert desk.refused("edit", id=identifier, steps=["s1"])["key"] == "studyFewSteps"
    assert desk.ask("remove", id=identifier)["courses"] == [] and list((desk.hub.folder / ".trash").iterdir())
    assert desk.refused("open_nothing")


def test_switched_off_it_answers_nothing_but_that(desk):
    desk.bridge.settings.values["study"] = False
    assert desk.ask("state")["courses"] == [] and "switched off" in str(desk.refused("begin", goal="Счёт"))
