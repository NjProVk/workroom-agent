"""The check of what a learner knows already, at work: before a new course, or in the middle of one after a break.

Which step is asked about and what the answers amount to is decided by code (services/study_probe.py). The tasks are written
and checked by the models of the course like those of its lessons (study_hub.py), as many as the next answers can call for and
no more; the learner begins as soon as the first is there. Nothing changes in the course before they agree to the outcome.

The check lies in the course's own file (progress.sqlite3, kept "probe") until then, so it goes on after the app was closed:
    {"id", "state": "going" | "done", "made", "ended", "kept", "trusted", "said": step -> "yes" | "hard" | "no",
     "answers": [{"task", "step", "at", "typed", "verdict", "sure", "almost", "seconds", "say", "pardoned", "bad"}],
     "now": {"task", "step", "almost"} | None, "lacked": [steps no task came out for], "swap": [steps the learner turned over]}
"""
from __future__ import annotations

import time

from .services import study, study_probe as probe, study_roles as roles
from .services.study import Unfit
from .services.wrong import Wrong

SOON, SOON_OWN = 6, 3  # steps that tasks are made for at once; by one's own model, which takes them one by one
TOGETHER = 2  # steps in one request, where a server answers several requests side by side
ROUNDS = 2  # how often tasks for a step are asked for before it is left as it is
HARDER = 1 / 3  # when no more than this part of the plan is new, a harder plan is offered
SWAPPED = {"yes": "new", "likely": "new", "part": "likely", "gone": "held"}  # what a step becomes when the learner turns it over


class ProbeDesk:
    def __init__(self, hub):
        self.hub = hub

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
        """Tasks nobody has seen that the program judges: those made for the check, and those left from lessons."""
        out = {}
        for task in progress.unseen():
            if study.WAYS[task["kind"]] == "program" and task["kind"] != "match" and not task.get("note"):
                out.setdefault(task["step"], []).append(task)
        return out

    def open(self, args) -> tuple:
        """(course, its progress, the check that is going on)."""
        course = self.hub.course(args.get("id"))
        progress = self.hub.progress(course)
        check = progress.kept("probe")
        if not check:
            raise Wrong("There is no check under way", "studyNoTask")
        return course, progress, check

    def go(self, course):
        """What comes next: a page of questions, a task, a wait for one, or the end; and what is needed after that is asked for."""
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
                    check["now"] = {"task": task["id"], "step": step, "almost": 0}
                elif what == "done":
                    check.update(state="done", ended=time.time())
                progress.keep("probe", check)
            wanted = check["state"] == "going" and self.wanted(look, told, check, have, 1)
        if wanted:
            self.hub.put(kind="probe", course=course["id"])

    @staticmethod
    def wanted(look, told, check, have, most) -> dict[str, int]:
        there = {one: len(rows) for one, rows in have.items()}
        if check["now"]:
            there[check["now"]["step"]] = there.get(check["now"]["step"], 0) + 1
        return look.wanted(told, check["said"], there, most, check["lacked"])

    # The tasks ------------------------------------------------------------------------------------------------------
    def prepare(self, work):
        """Tasks for what the next answers can lead to, round after round, until there are enough for now."""
        hub, failed = self.hub, {}
        course = hub.course(work["course"])
        progress, many = hub.progress(course), hub.wide(course, "compose")
        while True:
            hub.going()
            with hub.lock:
                check = progress.kept("probe")
                wanted = self.wanted(self.look(course, check), self.told(check), check, self.at_hand(course, progress), SOON if many else SOON_OWN) if check and check["state"] == "going" else {}
                if not wanted:
                    hub.job["over"] = True  # what is asked for from now on is a work of its own
                    return
                hub.job.update(need=hub.job["done"] + len(wanted), own=not many)
            made = self.compose(course, progress, [step for step in course["steps"] if step["id"] in wanted], many, check)
            failed.update({one: failed.get(one, 0) + 1 for one in wanted if one not in made})
            none = [one for one, times in failed.items() if times >= ROUNDS]
            with hub.lock:
                check = progress.kept("probe")
                if check and none and not check["now"] and not check["answers"] and not self.at_hand(course, progress):
                    from .study_hub import Trouble  # that one uses this module
                    raise Trouble("tasks")
                if check:
                    check["lacked"] += [one for one in none if one not in check["lacked"]]
                    progress.keep("probe", check)
            self.go(course)
            hub.tell(course["id"], at_once=True)

    def compose(self, course, progress, steps, many, check) -> set[str]:
        """The steps that a task came out for. Those that are asked about first are written and checked first."""
        hub, kinds = self.hub, {step["id"]: probe.kinds(step, course) for step in steps}
        first = list(self.wanted(self.look(course, check), self.told(check), check, self.at_hand(course, progress), len(steps)))
        steps = sorted(steps, key=lambda step: first.index(step["id"]) if step["id"] in first else len(first))

        def some(rows) -> set[str]:
            hub.at("compose", step=rows[0]["title"])
            asked = [text for step in rows for text in progress.texts(step["id"])]
            got = hub.ask(course, "compose", roles.ask_probe(course, rows, 2 if many else 1, kinds, asked), ahead=False)
            try:
                written = roles.read_probe(got["text"], course, rows)
            except Unfit:
                return set()
            fit = [task for step, row in written if (task := hub.formed(course, progress, step, row, asked, got["model"], kinds[step["id"]]))]
            fit.sort(key=lambda task: next(at for at, step in enumerate(rows) if step["id"] == task["step"]))
            kept = []
            for part in [fit] if many else [[task] for task in fit]:  # one's own model checks for minutes: the first is given at once
                hub.at("check", step=rows[0]["title"])
                good = hub.solved(course, progress, part, False) if part else []
                progress.add(good)
                kept += good
                with hub.lock:
                    if hub.job:
                        hub.job["done"] += len({task["step"] for task in good})
                self.go(course)
                hub.tell(course["id"], at_once=True)
            with hub.lock:
                progress.counted(got["model"], len(written), len(kept))
                if hub.job:
                    hub.job.update(made=hub.job["made"] + len(written), thrown=hub.job["thrown"] + len(written) - len(kept))
            return {task["step"] for task in kept}
        return set().union(*hub.side_by_side(course, some, [steps[at:at + TOGETHER] for at in range(0, len(steps), TOGETHER)] if many else [steps]))

    # What the learner does ----------------------------------------------------------------------------------------------
    def begin(self, args) -> dict:
        """A new check, or the same once more with other tasks. What was being made for the next lesson waits: it would be
        made of a plan that may change."""
        course = self.hub.course(args.get("id"))
        with self.hub.lock:
            job = self.hub.job
            if job and job["course"] == course["id"] and job["kind"] == "lesson":
                self.hub.stop.set()
            progress = self.hub.progress(course)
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
        with self.hub.lock:
            check = progress.kept("probe")
            check["said"].update({one: told[one] for one in page})
            progress.keep("probe", check)
        self.go(course)
        return {"id": course["id"]}

    def back(self, args) -> dict:
        """The questions before these, as they were answered."""
        course, progress, check = self.open(args)
        words = [one for one in self.look(course, check).words if one in check["said"]]
        with self.hub.lock:
            for one in words[(len(words) - 1) // probe.PAGE * probe.PAGE:]:
                check["said"].pop(one)
            progress.keep("probe", check)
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
            with self.hub.lock:
                now["almost"] += verdict == "almost"
                progress.keep("probe", check)
            return {"id": course["id"], "heard": {"task": task["id"], "verdict": verdict}}
        answer = {"task": task["id"], "step": task["step"], "at": time.time(), "typed": "" if verdict == "opened" else typed, "verdict": "right" if verdict == "almost" else verdict,
                  "sure": args.get("sure", True) is not False, "almost": now["almost"], "seconds": min(900, float(args.get("seconds") or 0))}
        with self.hub.lock:
            check["answers"].append(answer)
            check["now"] = None
            progress.keep("probe", check)
        if verdict == "wrong" and task["kind"] in study.FREE:
            self.look_again(course, progress, check["id"], task, typed)
        self.go(course)
        return {"id": course["id"]}

    def look_again(self, course, progress, identifier, task, typed):
        """Whether what the program did not know was a mistake at all."""
        thinks = "low" if self.hub.wide(course, "teach") else ""

        def work():
            return roles.read_say(self.hub.ask(course, "teach", roles.ask_say(task, typed, course), ahead=None, thinks=thinks)["text"], task)

        def finish(told):
            with self.hub.lock:
                check = progress.kept("probe")
                answer = next((one for one in check["answers"] if one["task"] == task["id"]), None) if check and check["id"] == identifier else None
                if answer is None:
                    return
                fine, text = told
                answer.update({"verdict": "right", "pardoned": True} if fine else {"say": text})
                progress.keep("probe", check)
            if fine:
                progress.rewrite(study.widened(task, [typed]))
            self.go(course)
            self.hub.tell(course["id"], at_once=True)
        self.hub.aside(work, finish)

    def bad(self, args) -> dict:
        """The learner says the task itself is wrong: it proves nothing, whether it is on the screen or was answered."""
        course, progress, check = self.open(args)
        task = progress.task(str(args.get("task") or ""))
        with self.hub.lock:
            if task and check["now"] and check["now"]["task"] == task["id"]:
                check["now"] = None
            for answer in check["answers"]:
                if task and answer["task"] == task["id"]:
                    answer["bad"] = True
            progress.keep("probe", check)
        if task:
            progress.drop(task["id"])
            self.hub.throw(progress, task["step"], task["text"], "learner", "", "")
        self.go(course)
        return {"id": course["id"]}

    def end(self, args) -> dict:
        """Enough: the outcome out of what was answered. Without a single answer there is none."""
        course, progress, check = self.open(args)
        if not check["answers"] and not check["said"]:
            return self.drop(args)
        self.quiet(course)
        with self.hub.lock:
            check.update(state="done", ended=time.time(), now=None)
            progress.keep("probe", check)
        return {"id": course["id"]}

    def turn(self, args) -> dict:
        """A step the learner puts back into the plan, or takes out of it."""
        course, progress, check = self.open(args)
        step = str(args.get("step") or "")
        with self.hub.lock:
            check["swap"] = [one for one in check["swap"] if one != step] + ([step] if step not in check["swap"] else [])
            progress.keep("probe", check)
        return {"id": course["id"]}

    def drop(self, args) -> dict:
        """No check, or none of its outcome: the plan stays as it was."""
        course, progress, _check = self.open(args)
        self.quiet(course)
        progress.keep("probe", None)
        self.hub.troubles.pop(course["id"], None)
        if course["state"] == "plan":  # a plan drawn anew does not begin with a check that was declined
            self.hub.save({**course, "level": "some", "given": {**(course.get("given") or {}), "level": "some"}} if course["level"] == "probe" else course)
        return {"id": course["id"]}

    def quiet(self, course):
        """Nothing more is prepared for the check."""
        with self.hub.lock:
            self.hub.line = type(self.hub.line)(one for one in self.hub.line if not (one["course"] == course["id"] and one["kind"] == "probe"))
            if self.hub.job and self.hub.job["course"] == course["id"] and self.hub.job["kind"] == "probe":
                self.hub.stop.set()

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
        knows = [step["title"] for step in course["steps"] if self.groups(course, check)[step["id"]]["group"] in {"yes", "likely"}]
        given = {**(course.get("given") or {"goal": course["asked"], "language": course["language"]}), "level": "good", "minutes": course["minutes"], "days": course["days"], "until": course["until"], "knows": knows}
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
        asked = {**self.told(check), **check["said"]}
        out = {"state": "done" if not going else "words" if page else "task" if now else "wait", "fresh": course["state"] == "plan", "answered": len(check["answers"]), "said": len(check["said"]),
               "way": [{"id": one, "title": steps[one]["title"], "mark": marks.get(row["group"]) or ("no" if one in asked else ""), "now": bool(now) and now["step"] == one} for one, row in groups.items()] if look.tasks else []}
        if page:
            before = len([one for one in look.words if one in check["said"]])
            out["words"] = {"rows": [{key: steps[one][key] for key in ("id", "title", "can")} for one in page], "from": before + 1, "to": before + len(page), "all": len(look.words)}
        if now and not page:
            task = progress.task(now["task"])
            out["task"] = {**study.shown(task), "title": steps[now["step"]]["title"], "number": numbers[now["step"]], "of": len(steps), "done": {}}
            out["left"] = probe.MOST - len(check["answers"]) - 1
        if not going:
            out["result"] = self.result(course, progress, check, groups)
        return out

    def result(self, course, progress, check, groups) -> dict:
        steps, titles = course["steps"], {step["id"]: step["title"] for step in course["steps"]}
        gone, short = ({one for one, row in groups.items() if row["group"] in names} for names in ({"yes", "likely"}, {"part"}))
        weeks, left = probe.weeks(steps, gone, short), [one for one, row in groups.items() if row["group"] in {"new", "part", "gone"}]
        answers = [(one, task) for one in check["answers"] if not one.get("bad") and (task := progress.task(one["task"]))]
        waits = {one["task"] for one in check["answers"] if one["verdict"] == "wrong" and "say" not in one} if self.hub.threads else set()
        return {"steps": [{"id": one, "title": titles[one], "swapped": row["group"] != row["was"], **row} for one, row in groups.items()], "weeks": weeks, "were": len([one for one in titles if one not in check["kept"]]), "left": len(left), "weeks_was": len({step["week"] for step in steps}),
                "weeks_now": len({weeks[one] for one in left}), "tasks": len(check["answers"]), "words": len(check["said"]), "minutes": max(1, round(sum(one["seconds"] for one in check["answers"]) / 60)) if check["answers"] else 0,
                "lacked": [titles[one] for one in check["lacked"] if one in titles and not self.told(check).get(one)], "harder": course["state"] == "plan" and bool(gone) and len([one for one in left if groups[one]["group"] == "new"]) <= HARDER * len(steps),
                "answers": [{**self.hub.task_view(task, {"open": True, "verdict": one["verdict"], "typed": one["typed"], "say": one.get("say", ""), "pardoned": bool(one.get("pardoned"))}, titles), "sure": one["sure"], "looked": one["task"] in waits} for one, task in answers]}
