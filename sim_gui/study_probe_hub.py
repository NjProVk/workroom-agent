"""The check of what a learner knows already, at work: before a new course, or in the middle of one after a break.

Which step is asked about and what the answers amount to is decided by code (services/study_probe.py). The tasks are written
and checked by the models of the course like those of its lessons (study_hub.py), as many as the next answers can call for and
no more; the learner begins as soon as the first is there. Nothing changes in the course before they agree to the outcome.

The check lies in the course's own file (progress.sqlite3, kept "probe") until then, so it goes on after the app was closed:
    {"id", "state": "going" | "done", "made", "ended", "kept", "trusted", "said": step -> "yes" | "hard" | "no",
     "answers": [{"task", "step", "at", "typed", "verdict", "sure", "almost", "light", "seconds", "say", "pardoned", "bad"}],
     "now": {"task", "step", "almost", "light"} | None, "lacked": [steps no task came out for], "swap": [steps the learner turned over]}
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading
import time

from .services import study, study_probe as probe, study_roles as roles
from .services.study import Unfit
from .services.wrong import Wrong

AT_ONCE, OWN = 4, 4  # requests side by side, each for one step, in a cloud; steps in the one request that one's own model takes at a time
AHEAD, OWN_AHEAD = 1, 2  # answers that tasks are made for in advance: in a cloud they are paid for, one's own model works while the learner thinks
ROUNDS, OWN_ROUNDS = 3, 2  # how often a task for a step is asked for before the step is left as it is
HARDER = 1 / 3  # when no more than this part of the plan is new, a harder plan is offered
SWAPPED = {"yes": "new", "likely": "new", "part": "likely", "gone": "held"}  # what a step becomes when the learner turns it over


class ProbeDesk:
    def __init__(self, hub):
        self.hub, self.looking = hub, set()  # the tasks whose answers the Teacher is looking at just now
        self.news = threading.Event()  # an answer, or a request that came back: what is wanted may be something else now

    # The check there is ------------------------------------------------------------------------------------------
    @staticmethod
    def fresh(course, progress) -> dict:
        now = time.time()
        return {"id": study.fresh("p"), "state": "going", "made": now, "ended": 0.0, "kept": progress.remembered(course, now), "said": {}, "answers": [], "now": None, "lacked": [], "swap": [],
                "trusted": [one for one, row in progress.states(course, now).items() if row["state"] == "likely"]}

    @staticmethod
    def look(course, check) -> probe.Look:
        return probe.Look(course, kept=check["kept"], trusted=check["trusted"])

    @staticmethod
    def told(check) -> dict[str, list[str]]:
        out = {}
        for answer in check["answers"]:
            if not answer.get("bad"):
                out.setdefault(answer["step"], []).append(probe.worth(answer))
        return out

    @staticmethod
    def at_hand(course, progress) -> dict[str, list[dict]]:
        """Tasks nobody has seen that the program judges: those made for the check, and those left from lessons. What can be
        guessed comes last."""
        out = {}
        for task in progress.unseen():
            if study.WAYS[task["kind"]] == "program" and task["kind"] != "match" and not task.get("note"):
                out.setdefault(task["step"], []).append(task)
        return {step: sorted(rows, key=lambda task: bool(task.get("light"))) for step, rows in out.items()}

    def open(self, args) -> tuple:
        """(course, its progress, the check that is going on)."""
        course = self.hub.course(args.get("id"))
        progress = self.hub.progress(course)
        check = progress.kept("probe")
        if not check:
            raise Wrong("There is no check under way", "studyNoTask")
        return course, progress, check

    @contextmanager
    def held(self, progress):
        """The check while something in it is changed: the thread that prepares its tasks writes into it too."""
        with self.hub.lock:
            check = progress.kept("probe")
            if not check:
                raise Wrong("There is no check under way", "studyNoTask")
            yield check
            progress.keep("probe", check)

    def go(self, course, more=True):
        """What comes next: a page of questions, a task, a wait for one, or the end. more: what is needed after that is asked
        for; whoever is making tasks already looks for that itself."""
        progress = self.hub.progress(course)
        with self.hub.lock:
            check = progress.kept("probe")
            if not check or check["state"] != "going":
                return
            look, told, have = self.look(course, check), self.told(check), self.at_hand(course, progress)
            if not check["now"] and not look.page(check["said"]):
                what, step = look.now(told, check["said"], {one: len(rows) for one, rows in have.items()}, check["lacked"])
                if what == "ask":
                    task = have[step].pop(0)
                    progress.seen(task["id"])
                    check["now"] = {"task": task["id"], "step": step, "almost": 0, "light": bool(task.get("light"))}
                elif what == "done":
                    check.update(state="done", ended=time.time())
                    self.hub.call_off(course["id"], {"probe"})  # what is still being written would be for nothing
                progress.keep("probe", check)
            wanted = more and check["state"] == "going" and self.wanted(look, told, check, {one: len(rows) for one, rows in have.items()}, self.hub.wide(course, "compose"))
        if wanted:
            self.hub.put(kind="probe", course=course["id"])
        self.news.set()

    @staticmethod
    def wanted(look, told, check, have, many) -> dict[str, int]:
        now = check["now"] or {}
        return look.wanted(told, check["said"], have, check["lacked"], now.get("step"), AHEAD if many else OWN_AHEAD, now.get("light", False))

    # The tasks ------------------------------------------------------------------------------------------------------
    def prepare(self, work):
        """Tasks for what the next answers can lead to, until there are enough for now. In a cloud every step is a request of
        its own, sent as soon as it is needed: nobody waits for the slowest of several. One's own model gets a few steps at a
        time, while there is something before the learner."""
        hub, failed, busy = self.hub, {}, {}  # busy: a request -> its steps
        course = hub.course(work["course"])
        progress, many, steps = hub.progress(course), hub.wide(course, "compose"), {step["id"]: step for step in course["steps"]}
        with ThreadPoolExecutor(AT_ONCE if many else 1) as pool:
            while True:
                hub.going()
                self.news.clear()
                for request in [one for one in busy if one.done()]:
                    batch, made = busy.pop(request), request.result()
                    failed.update({one: failed.get(one, 0) + 1 for one in batch if one not in made})
                    self.passed(course, progress, [one for one, times in failed.items() if times >= (ROUNDS if many else OWN_ROUNDS)], bool(busy))
                with hub.lock:
                    check, making = progress.kept("probe"), [one for batch in busy.values() for one in batch]
                    wanted = {}
                    if check and check["state"] == "going" and (many or not busy):
                        have = self.at_hand(course, progress)
                        wanted = self.wanted(self.look(course, check), self.told(check), check, {one: len(have.get(one, ())) + making.count(one) for one in {*have, *making}}, many)
                    if not wanted and not busy:
                        hub.job["over"] = True  # what is asked for from now on is a work of its own
                        return
                    hub.job.update(own=not many)
                few = OWN if check and check["now"] else 1  # what somebody waits for is not held up by the rest
                for batch in [[one] for one in wanted if one not in making] if many else [list(wanted)[:few]] if wanted else []:
                    request = pool.submit(self.compose, course, progress, [steps[one] for one in batch], many)
                    busy[request] = batch
                    request.add_done_callback(lambda _request: self.news.set())
                while busy and not self.news.wait(.25):
                    hub.going()

    def passed(self, course, progress, none, more):
        """After a request: the steps that no task comes out for are passed over; where nothing comes out at all, that is a
        trouble with the model. more: others are still on their way."""
        with self.hub.lock:
            check = progress.kept("probe")
            if check and len(none) > more and not check["now"] and not check["answers"] and not self.at_hand(course, progress):
                from .study_hub import Trouble  # that one uses this module
                raise Trouble("tasks")
            if check:
                check["lacked"] += [one for one in none if one not in check["lacked"]]
                progress.keep("probe", check)
        self.go(course, more=False)
        self.hub.tell(course["id"], at_once=True)

    def compose(self, course, progress, steps, many) -> set[str]:
        """One request, for a task on each of the steps: those that one came out for. The first of them is asked about first."""
        hub, kinds = self.hub, {step["id"]: probe.kinds(step, course) for step in steps}
        hub.at("compose", step=steps[0]["title"])
        asked = [text for step in steps for text in progress.texts(step["id"])]
        got = hub.ask(course, "compose", roles.ask_probe(course, steps, 1, kinds, asked), ahead=False, thinks="low" if many else "")  # one task at a time is as good that way, and there in half the time
        try:
            written = roles.read_probe(got["text"], course, steps)
        except Unfit:
            return set()
        fit = [task for step, row in written if (task := hub.formed(course, progress, step, row, asked, got["model"], kinds[step["id"]]))]
        fit.sort(key=lambda task: [step["id"] for step in steps].index(task["step"]))
        kept = []
        for part in [fit] if many else [[task] for task in fit]:  # one's own model checks for minutes: the first is given at once
            hub.at("check", step=steps[0]["title"])
            good = hub.solved(course, progress, part, False, guessed=True) if part else []
            progress.add(good)
            kept += good
            with hub.lock:
                if hub.job:
                    hub.job["done"] += len({task["step"] for task in good})
            self.go(course, more=False)
            hub.tell(course["id"], at_once=True)
        with hub.lock:
            progress.counted(got["model"], len(written), len(kept))
            if hub.job:
                hub.job.update(made=hub.job["made"] + len(written), thrown=hub.job["thrown"] + len(written) - len(kept))
        return {task["step"] for task in kept}

    # What the learner does ----------------------------------------------------------------------------------------------
    def begin(self, args) -> dict:
        """A new check, or the same once more with other tasks. What was being made for the next lesson waits: it would be
        made of a plan that may change."""
        course = self.hub.course(args.get("id"))
        progress = self.hub.progress(course)
        with self.hub.lock:
            self.hub.call_off(course["id"], {"lesson"})
            progress.keep("probe", self.fresh(course, progress))
            self.hub.troubles.pop(course["id"], None)
        self.go(course)
        return {"id": course["id"]}

    def onward(self, args) -> dict:
        """After a trouble with the models: once more from where it stopped."""
        course, _progress, _check = self.open(args)
        self.hub.troubles.pop(course["id"], None)
        self.go(course)
        return {"id": course["id"]}

    def say(self, args) -> dict:
        """One page of what the learner tells of themselves."""
        course, progress, check = self.open(args)
        page, told = self.look(course, check).page(check["said"]), args.get("said") if isinstance(args.get("said"), dict) else {}
        if any(told.get(one) not in probe.WORDS for one in page):
            raise Wrong("Answer each question first", "studyProbeSayAll", field="say")
        with self.held(progress) as check:
            check["said"].update({one: told[one] for one in page})
        self.go(course)
        return {"id": course["id"]}

    def back(self, args) -> dict:
        """The questions before these, as they were answered."""
        course, progress, check = self.open(args)
        words = [one for one in self.look(course, check).words if one in check["said"]]
        with self.held(progress) as check:
            for one in words[(len(words) - 1) // probe.PAGE * probe.PAGE:]:
                check["said"].pop(one)
        return {"id": course["id"]}

    def tried(self, args) -> dict:
        """An answer: it counts once, and whether it was right is said at the end. Where it is in the learner's own words and
        the program does not know it, the Teacher looks at it meanwhile."""
        course, progress, check = self.open(args)
        now, typed = check["now"], args.get("typed")
        task = progress.task(now["task"]) if now and now["task"] == args.get("task") else None
        if task is None or check["state"] != "going":
            raise Wrong("This task is not in the check any more", "studyNoTask")
        verdict = "opened" if args.get("dunno") else study.judge(task, typed)
        if verdict == "unread" or verdict == "almost" and not now["almost"]:
            with self.held(progress) as check:
                check["now"]["almost"] += verdict == "almost"
            return {"id": course["id"], "heard": {"task": task["id"], "verdict": verdict}}
        answer = {"task": task["id"], "step": task["step"], "at": time.time(), "typed": "" if verdict == "opened" else typed, "verdict": "right" if verdict == "almost" else verdict,
                  "sure": args.get("sure", True) is not False, "almost": now["almost"], "light": now.get("light", False), "seconds": min(900, float(args.get("seconds") or 0))}
        with self.held(progress) as check:
            check["answers"].append(answer)
            check["now"] = None
        if verdict == "wrong" and task["kind"] in study.FREE:
            self.look_again(course, progress, check["id"], task, typed)
        self.go(course)
        return {"id": course["id"]}

    def look_again(self, course, progress, identifier, task, typed):
        """Whether what the program did not know was a mistake at all."""
        def work():
            thinks = "low" if self.hub.wide(course, "teach") else ""
            return roles.read_say(self.hub.ask(course, "teach", roles.ask_say(task, typed, course), ahead=None, thinks=thinks)["text"], task)

        def finish(told):
            self.looking.discard(task["id"])
            check = progress.kept("probe")
            if check and check["id"] == identifier and told:
                fine, text = told
                with self.held(progress) as check:
                    for answer in check["answers"]:
                        if answer["task"] == task["id"]:
                            answer.update({"verdict": "right", "pardoned": True} if fine else {"say": text})
                if fine:
                    progress.rewrite(study.widened(task, [typed]))
                self.go(course)
            self.hub.tell(course["id"], at_once=True)
        self.looking.add(task["id"])
        self.hub.aside(work, finish)

    def bad(self, args) -> dict:
        """The learner says the task itself is wrong: it proves nothing, whether it is on the screen or was answered."""
        course, progress, _check = self.open(args)
        task = progress.task(str(args.get("task") or ""))
        if task:
            with self.held(progress) as check:
                check["now"] = None if check["now"] and check["now"]["task"] == task["id"] else check["now"]
                for answer in check["answers"]:
                    if answer["task"] == task["id"]:
                        answer["bad"] = True
            progress.drop(task["id"])
            self.hub.throw(progress, task["step"], task["text"], "learner", "", "")
        self.go(course)
        return {"id": course["id"]}

    def end(self, args) -> dict:
        """Enough: the outcome out of what was answered. Without a single answer there is none."""
        course, progress, check = self.open(args)
        if not check["answers"] and not check["said"]:
            return self.drop(args)
        self.hub.call_off(course["id"], {"probe"})
        with self.held(progress) as check:
            check.update(state="done", ended=time.time(), now=None)
        return {"id": course["id"]}

    def turn(self, args) -> dict:
        """A step the learner puts back into the plan, or takes out of it."""
        course, progress, _check = self.open(args)
        step = str(args.get("step") or "")
        with self.held(progress) as check:
            check["swap"] = [one for one in check["swap"] if one != step] + ([step] if step not in check["swap"] else [])
        return {"id": course["id"]}

    def drop(self, args) -> dict:
        """No check, or none of its outcome: the plan stays as it was."""
        course, progress, _check = self.open(args)
        self.hub.call_off(course["id"], {"probe"})
        progress.keep("probe", None)
        self.hub.troubles.pop(course["id"], None)
        if course["state"] == "plan":  # a plan drawn anew does not begin with a check that was declined
            self.hub.save({**course, "level": "some", "given": {**(course.get("given") or {}), "level": "some"}} if course["level"] == "probe" else course)
        return {"id": course["id"]}

    def use(self, args) -> dict:
        """The outcome is agreed to: what is known leaves the plan, what was forgotten comes back, and the lessons go on from there."""
        course, progress, check = self.open(args)
        progress.settle(course, {**check, "answers": [one for one in check["answers"] if not one.get("bad")]}, {one: row["group"] for one, row in self.groups(course, check).items()}, time.time())
        progress.keep("probe", None)
        if course["state"] == "plan":
            return self.hub.accept(args)
        lesson = progress.open_lesson()
        if not lesson or lesson["state"] == "ready":  # it was made for another plan
            self.hub.put(kind="lesson", course=course["id"], anew=bool(lesson))
        return {"id": course["id"]}

    def harder(self, args) -> dict:
        """Nearly all of the plan is known: another one, that begins where this one ends."""
        course, _progress, check = self.open(args)
        groups = self.groups(course, check)
        knows = [step["title"] for step in course["steps"] if groups[step["id"]]["group"] in {"yes", "likely"}]
        given = {**(course.get("given") or {"goal": course["asked"], "language": course["language"]}), "level": "good", "minutes": course["minutes"], "days": course["days"], "until": course["until"], "depth": course.get("depth") or "usual", "knows": knows}
        self.hub.put(kind="map", course=course["id"], given=given, models=course.get("models") or {})
        return {"id": course["id"]}

    # What the page sees ---------------------------------------------------------------------------------------------------
    def groups(self, course, check) -> dict[str, dict]:
        """What the answers amount to, with what the learner turned over: "was" is where the answers had put the step."""
        out = self.look(course, check).groups(self.told(check), check["said"])
        return {one: {**row, "was": row["group"], **({"group": SWAPPED[row["group"]]} if one in check["swap"] and row["group"] in SWAPPED else {})} for one, row in out.items()}

    def view(self, course, progress) -> dict | None:
        check = progress.kept("probe")
        if not check:
            return None
        look, groups, going = self.look(course, check), self.groups(course, check), check["state"] == "going"
        page, now = look.page(check["said"]) if going else [], check["now"] if going else None
        steps, numbers = {step["id"]: step for step in course["steps"]}, {one: at for at, one in enumerate(look.ids, 1)}
        marks = {"yes": "yes", "likely": "likely", "held": "likely", "part": "no", "gone": "no"}
        told = self.told(check)
        asked, count = {**told, **check["said"]}, sum(map(len, told.values()))
        out = {"state": "done" if not going else "words" if page else "task" if now else "wait", "fresh": course["state"] == "plan", "answered": count, "said": len(check["said"]),
               "way": [{"id": one, "title": steps[one]["title"], "mark": "likely" if row["why"] == "light" else marks.get(row["group"]) or ("no" if one in asked else ""), "now": bool(now) and now["step"] == one} for one, row in groups.items()] if look.tasks else []}
        if page:
            before = len([one for one in look.words if one in check["said"]])
            out["words"] = {"rows": [{key: steps[one][key] for key in ("id", "title", "can")} for one in page], "from": before + 1, "to": before + len(page), "all": len(look.words)}
        if now and not page:
            task = progress.task(now["task"])
            out["task"] = {**study.shown(task), "title": steps[now["step"]]["title"], "number": numbers[now["step"]], "of": len(steps), "done": {}}
            out["left"] = probe.MOST - count - 1
        if not going:
            out["result"] = self.result(course, progress, check, groups)
        return out

    def result(self, course, progress, check, groups) -> dict:
        steps, titles = course["steps"], {step["id"]: step["title"] for step in course["steps"]}
        gone, short = ({one for one, row in groups.items() if row["group"] in names} for names in ({"yes", "likely"}, {"part"}))
        weeks, left = probe.weeks(steps, gone, short, progress.depths(course)), [one for one, row in groups.items() if row["group"] in {"new", "part", "gone"}]
        answers = [(one, task) for one in check["answers"] if not one.get("bad") and (task := progress.task(one["task"]))]
        return {"steps": [{"id": one, "title": titles[one], "swapped": row["group"] != row["was"], **row} for one, row in groups.items()], "weeks": weeks, "were": len([one for one in titles if one not in check["kept"]]), "left": len(left), "weeks_was": len(set(probe.weeks(steps, set(), set(), progress.depths(course)).values())),
                "weeks_now": len({weeks[one] for one in left}), "tasks": len(answers), "words": len(check["said"]), "minutes": max(1, round(sum(one["seconds"] for one in check["answers"]) / 60)) if check["answers"] else 0,
                "lacked": [title for one, title in titles.items() if one in check["lacked"] and groups[one]["group"] == "new" and not self.told(check).get(one)], "harder": course["state"] == "plan" and bool(gone) and len([one for one in left if groups[one]["group"] == "new"]) <= HARDER * len(steps),
                "answers": [{**self.hub.task_view(task, {"open": True, "verdict": one["verdict"], "typed": one["typed"], "say": one.get("say", ""), "pardoned": bool(one.get("pardoned"))}, titles), "sure": one["sure"], "looked": one["task"] in self.looking} for one, task in answers]}
