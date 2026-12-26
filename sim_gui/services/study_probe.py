"""What a learner knows already: before a course, or in the middle of one after a break. Which step is asked about next, when
it is enough and what the answers amount to is decided here, by code; the tasks are written by the models of the course and
pass the same check as those of a lesson (sim_gui/study_probe_hub.py).

A plan goes from easy to hard, but often in several lines at once: whoever joins two tables of a database has shown nothing
about test cases. So an answer is certain only for what the step stands on ("needs"); for the rest there is a chance that
follows the order of the plan. Nothing that was not asked is ever called known: it is "likely", and the first lessons ask.
"""
from __future__ import annotations

import math

from .study import ROOM, WAYS, strength, ways

MOST = 10  # tasks in one check
PAGE = 4  # questions about experience on one page
FEW = 3  # with fewer steps than that to give tasks on, all of them are asked by word: nobody waits a minute for one task
HOLD = .85  # from this chance on a step nobody asked about is taken out of the plan
PLAIN = .12  # what is as clear as that is not worth a task
SURPRISE = .45  # a wrong answer where a right one was as likely as that may be a slip
LITTLE = .04  # less doubt than that taken away is not worth a task
ENOUGH = .35  # a task at hand is taken instead of a better one still being made when it tells that part of what the other would
MIDDLE = .3  # the first question is no farther than that part of the plan from where the learner is thought to stand
SPOTS = 31  # places along the plan, and a little beyond both ends, where the learner may stand
SPREAD = .35  # how far from there the learner may well stand, as a part of the plan
BESIDE, KIN = .2, .9  # how much an answer says of a step on another line: with nothing in common below them, and with all of it
LOOSE = .3  # the chance of what stands on a step that was done with a doubt, at most
YES = {"yes": .97, "once": .89}  # done twice, or once: how sure it makes what the step stands on; one task may be too easy
RIGHT = {"light": (.5, .45), "word": (.25, .5), "": (.06, .86)}  # how likely a right answer is without knowing, and how much more with it
WORDS = {"yes": "yes", "hard": "part", "no": "no"}
MARKED = {"yes": .98, "once": .9, "part": .5, "no": .04}  # the chance that a step asked about is known


# Whom to ask, and how ------------------------------------------------------------------------------------------------------
def by_word(step, course) -> bool:
    """Whether only the learner can tell: a chord that rings, a speech that was given. A phrase of a foreign language can be
    written, whatever the plan says about speaking it."""
    if course.get("subject"):
        return False
    return step["kind"] == "hands" or step["kind"] == "speak" and "do" in step["by"] or strength(step) == "self"


def split(course) -> tuple[list[str], list[str]]:
    """(the steps that tasks are given on, those that are asked about by word)."""
    tasks = [step["id"] for step in course["steps"] if not by_word(step, course)]
    if len(tasks) < FEW and len(tasks) < len(course["steps"]):
        tasks = []
    return tasks, [step["id"] for step in course["steps"] if step["id"] not in tasks]


def kinds(step, course) -> list[str]:
    """The kinds of tasks for a check: those that the program judges at once."""
    return [way for way in ways(step, course) if WAYS[way] == "program" and way != "match"] or ["type", "choose"]


# What an answer is worth -----------------------------------------------------------------------------------------------------
def worth(answer) -> str:
    """"good"; "light": right, where whoever thinks a little finds it without having learned anything; "half": right, but "I
    think so" or only at the second look; "wrong", "opened": "I don't know"."""
    if answer["verdict"] != "right":
        return answer["verdict"]
    return "half" if not answer.get("sure", True) or answer.get("almost") else "light" if answer.get("light") else "good"


def standing(worths) -> str:
    """What the answers on one step amount to: "yes" right twice, "once" right the only time, "light" when that proves
    little, "part", "no", "" not asked."""
    solid = [one for one in worths if one != "light"]
    if not solid:
        return "light" if worths else ""
    if set(solid) == {"good"}:
        return "yes" if len(solid) > 1 else "once"
    return "part" if {"good", "half", "light"} & set(worths) else "no"


class Look:
    """A course as the check sees it. kept: the steps learned in this very course, each with the chance that it is still
    remembered; then the check begins at the border of what was learned. trusted: steps that count as known already, by the
    learner's word or by an earlier check: they stay so unless something speaks against it."""

    def __init__(self, course, kept=None, trusted=()):
        self.ids = [step["id"] for step in course["steps"]]
        self.at, self.kept, self.trusted = {one: at for at, one in enumerate(self.ids)}, kept or {}, set(trusted)
        self.tasks, words = split(course)
        self.words = [one for one in words if self.kept.get(one, 0) < HOLD]
        self.below = {}
        for step in course["steps"]:
            near = [one for one in step["needs"] if one in self.below]
            self.below[step["id"]] = set(near).union(*(self.below[one] for one in near))
        self.above = {one: {other for other in self.ids if one in self.below[other]} for one in self.ids}
        count, wide = len(self.ids), max(.6, len(self.ids) * .12)
        spots = [(-.25 + 1.5 * at / (SPOTS - 1)) * count for at in range(SPOTS)]
        self.curve = [[1 / (1 + math.exp(-(spot - at) / wide)) for at in range(count)] for spot in spots]
        # Whoever asks to be checked knows something of it: about the middle of a plan, or as far as they have got in a course.
        self.border = next((at for at, one in enumerate(self.ids) if one not in self.kept), count) if self.kept else count / 2
        self.first = [math.exp(-((spot - self.border) / (count * SPREAD)) ** 2 / 2) for spot in spots]
        self.kin = {one: {other: self.akin(one, other) for other in self.ids} for one in self.tasks}

    def akin(self, one, other) -> float:
        """How much an answer on the one says of the other: all of it along a line of the plan; beside each other the more, the
        more of what they stand on is the same."""
        if one == other or other in self.below[one] or other in self.above[one]:
            return 1.0
        mine, theirs = self.below[one], self.below[other]
        return BESIDE + (KIN - BESIDE) * len(mine & theirs) / max(1, len(mine | theirs))

    # The chances -------------------------------------------------------------------------------------------
    @staticmethod
    def marks(told) -> tuple[dict, list]:
        """(step -> what its answers amount to, the steps done only in a way that proves little: they stay open)."""
        found = {one: standing(rows) for one, rows in told.items() if rows}
        return {one: mark for one, mark in found.items() if mark != "light"}, [one for one, mark in found.items() if mark == "light" for _row in told[one]]

    def shares(self, one, mark, how="") -> list[float]:
        """How well each spot goes with an answer. People tell of themselves less exactly than a task does."""
        column, (least, span) = self.at[one], RIGHT[how]
        found = [least + span * row[column] for row in self.curve]
        return [1 - share for share in found] if mark == "no" else [math.sqrt(share * (1 - share)) for share in found] if mark == "part" else found

    def weights(self, marks, said, light=()) -> dict[str, list[float]]:
        """For each step the weight of every spot where the learner may stand, by all the answers there are."""
        heard = [(one, self.shares(one, mark)) for one, mark in marks.items()] + [(one, self.shares(one, "yes", "light")) for one in light] + \
                [(one, self.shares(one, WORDS[word], "word")) for one, word in said.items() if one in self.at]
        out = {}
        for one in self.tasks:
            weight = self.first
            for other, shares in heard:
                weight = self.tilted(weight, one, other, shares)
            out[one] = weight
        return out

    def tilted(self, weight, one, other, shares) -> list[float]:
        """The same with one answer more, on that other step."""
        kin = self.kin[one][other]
        return [part * share ** kin for part, share in zip(weight, shares)]

    def bounds(self, marks) -> tuple[dict, dict]:
        """What the marks say of the steps bound to those asked: what is known with them, at the least, and what can be
        without them, at the most."""
        least, most = {}, {}
        for one, mark in marks.items():
            for other in self.below[one] if mark in YES else ():
                least[other] = max(least.get(other, 0), YES[mark])
            for other in self.above[one] if mark not in YES else ():
                most[other] = min(most.get(other, 1), .6 if other in self.kept else .05 if mark == "no" else LOOSE)
        return least, most

    def chance(self, one, weight, least, most) -> float:
        column = self.at[one]
        found = self.kept[one] if one in self.kept else sum(part * row[column] for part, row in zip(weight, self.curve)) / sum(weight)
        found = max(found, HOLD) if one in self.trusted else found
        if one in least:  # done with something harder; a failure below it leaves it open
            return found if most.get(one, 1) < LOOSE else max(found, least[one])
        return min(found, most.get(one, 1))

    def chances(self, told, said) -> dict[str, float]:
        """For each step that tasks are given on, how likely it is known."""
        marks, light = self.marks(told)
        weights, bounds = self.weights(marks, said, light), self.bounds(marks)
        return {one: MARKED[marks[one]] if one in marks else self.chance(one, weights[one], *bounds) for one in self.tasks}

    # What is asked next --------------------------------------------------------------------------------------
    def gains(self, told, said, barred=()) -> dict[str, float]:
        """What a task on each step would tell: how much doubt about the plan it takes away. A first task where the answer is
        open, a second one on the hardest things done once: the rest is judged by them."""
        marks, light = self.marks(told)
        weights, bounds, out = self.weights(marks, said, light), self.bounds(marks), {}
        found = {one: self.chance(one, weights[one], *bounds) for one in self.tasks if one not in marks}
        doubt = sum(one * (1 - one) for one in found.values())

        def after(asked, mark):
            """The doubt that is left when a step turns out to be so."""
            now, shares = {**marks, asked: mark}, self.shares(asked, mark)
            bounds, told_anew = self.bounds(now), self.weights(now, said, light) if asked in marks else None
            likely = [self.chance(one, told_anew[one] if told_anew else self.tilted(weights[one], one, asked, shares), *bounds) for one in found if one != asked]
            return sum(one * (1 - one) for one in likely)
        for one, chance in found.items():
            if one not in barred and min(chance, 1 - chance) >= PLAIN and light.count(one) < 2:
                out[one] = doubt - chance * after(one, "once") - (1 - chance) * after(one, "no")
        good = [one for one, mark in marks.items() if mark in YES]
        for one in good:
            if marks[one] == "once" and one not in barred and one not in self.kept and not any(one in self.below[other] for other in good):
                out[one] = doubt + LITTLE - .9 * after(one, "yes") - .1 * after(one, "part")
        return {one: gain for one, gain in out.items() if gain >= LITTLE}

    def again(self, told, said, barred=()) -> str | None:
        """A step whose only answer was wrong though a right one was likely: anybody slips."""
        for one, rows in told.items():
            if rows == ["wrong"] and one not in barred and self.chances({key: row for key, row in told.items() if key != one}, said)[one] >= SURPRISE:
                return one
        return None

    def next(self, told, said, barred=()) -> str | None:
        """The step to ask about, or None: nothing more is worth a task. told: step -> what its answers were worth, in
        order; said: step -> "yes", "hard", "no"; barred: steps that no task came out for."""
        if sum(map(len, told.values())) >= MOST:
            return None
        if one := self.again(told, said, barred):
            return one
        gains = self.gains(told, said, barred)
        return max(gains, key=gains.get) if gains else None

    def now(self, told, said, have, barred=(), coming=True) -> tuple[str, str]:
        """("ask", step), ("wait", step) or ("done", ""). have: step -> how many tasks are at hand; coming: whether more are
        being made. Nobody waits for the best question while one that is of use lies there."""
        barred = set(barred)
        while one := self.next(told, said, barred):
            if have.get(one):
                return "ask", one
            if coming:
                gains = self.gains(told, said, barred)
                near = max((other for other in gains if have.get(other) and (told or abs(self.at[other] - self.border) <= MIDDLE * len(self.ids))), key=gains.get, default=None)
                return ("ask", near) if near and gains[near] >= ENOUGH * gains.get(one, max(gains.values())) else ("wait", one)
            barred.add(one)
        return "done", ""

    def wanted(self, told, said, have, barred=(), asked=None, deep=1, light=False) -> dict[str, int]:
        """The steps that a task is needed for, the soonest and likeliest first, each with how many: the next one to be asked
        about and, whatever is answered there, the one after it, so many answers deep. asked: the step whose task is before
        the learner already, light when that one can be guessed; have: what is at hand. The second task that a slip calls for
        is made when there was one."""
        out, level = {}, [told]
        for ahead in range(deep + 1):
            later = []
            for rows in level:
                one = asked if asked and not ahead else self.next(rows, said, barred)
                if one is None:
                    continue
                lack = len(rows.get(one, ())) - len(told.get(one, ())) + (one != asked) - have.get(one, 0)
                if lack > 0:
                    out[one] = max(out.get(one, 0), lack)
                likely, right = rows.get(one) or self.chances(rows, said)[one] >= .5, "light" if light and not ahead else "good"
                later += [{**rows, one: [*rows.get(one, ()), word]} for word in ((right, "opened") if likely else ("opened", right))] if ahead < deep else []
            level = later
        return out

    def page(self, said) -> list[str]:
        """The next questions about experience. After a whole page of "no" the harder ones are not asked."""
        done = [one for one in self.words if one in said]
        if len(done) >= PAGE and all(said[one] == "no" for one in done[-PAGE:]):
            return []
        return [one for one in self.words if one not in said][:PAGE]

    # What it amounts to ---------------------------------------------------------------------------------------
    def groups(self, told, said) -> dict[str, dict]:
        """step -> {"group", "why", "right", "all"}. "yes": known; "likely": the first lessons ask; "part": stays, and is gone
        through in half the time; "new"; of what was learned in this course, "held" and "gone". why: "count" of the answers,
        "unsure", "light": right, but it can be guessed, "unasked", by the learner's "word", with difficulty ("hard")."""
        found, out = self.chances(told, said), {}
        for one in self.ids:
            rows, word = told.get(one) or [], said.get(one)
            mark = standing(rows)
            row = {"why": "unsure" if set(rows) == {"half"} else "light" if mark == "light" else "count" if rows else "unasked", "right": sum(row in {"good", "half", "light"} for row in rows), "all": len(rows)}
            if one in self.kept:
                row["group"] = "gone" if "no" in {mark, word} else "held"
            elif one not in self.tasks:
                row.update(group={"yes": "likely", "hard": "part"}.get(word, "likely" if one in self.trusted and not word else "new"), why={"yes": "word", "hard": "hard"}.get(word, "count" if word else "unasked"))
            else:
                row["group"] = {"yes": "yes", "once": "likely", "part": "part", "no": "new"}.get(mark) or ("likely" if found.get(one, 0) >= HOLD else "part" if mark else "new")
            out[one] = row
        return out


def weeks(steps, out, short, depths=None) -> dict[str, int]:
    """The weeks once some of the plan is known, at the pace it had: a step gone through in half the time takes half the
    room, and so does one that is gone into briefly. 0 for what went out. depths: step -> its depth."""
    rooms = {step["id"]: ROOM[(depths or {}).get(step["id"], "usual")] * (.5 if step["id"] in short else 1) for step in steps}
    if not out and set(rooms.values()) == {1}:
        return {step["id"]: step["week"] for step in steps}
    pace, room, told = len(steps) / max(1, len({step["week"] for step in steps})), 0.0, {}
    for step in steps:
        told[step["id"]] = 0 if step["id"] in out else 1 + int(room / pace + 1e-9)
        room += 0 if step["id"] in out else rooms[step["id"]]
    return told
