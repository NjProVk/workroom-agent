"""A course of the learning mode, as plain code keeps it (sim_gui/study_hub.py runs it, study_roles.py is what models are
asked).

The course is run by code and not by a model: what was gone through, when a thing comes back, what counts as known, what
today's lesson is made of. Models draw the map, compose, solve blind and explain; whatever they send passes through
clean_course() and clean_task() first, and so does a course from another person's file.

    <data>/study/<course>/course.json          the map, the team, the goal: what may be shared
    <data>/study/<course>/progress.sqlite3     tasks, cards, tries, lessons: stays with the learner
    <data>/study/<course>/library/             the learner's own books, files and pages (services/library.py)
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import unicodedata
import uuid

from . import study_math, study_words

FORMAT = "workroom-course"
VERSION = 1
RULES = 2  # by which tasks are asked for and checked: what is left from older ones and was not seen yet is made anew
KINDS = ("remember", "understand", "computer", "hands", "speak")
# Ways to try a thing, and who says whether it was right. Nobody but the program ever says "known".
WAYS = {"choose": "program", "pick": "program", "type": "program", "gaps": "program", "number": "program", "order": "program", "build": "program", "match": "program", "explain": "model", "write": "model", "do": "self"}
MINUTES = {"choose": 0.7, "pick": 1.0, "type": 0.9, "gaps": 1.4, "number": 2.0, "order": 1.0, "build": 0.9, "match": 1.2, "explain": 2.5, "write": 4.0, "do": 1.0}
BESIDE = {"choose": "pick", "type": "gaps", "order": "build", "explain": "write"}  # the map names the plain ways; each brings a richer one
DEPTHS = ("brief", "usual", "thorough")  # how much is made of a step: words, examples, tasks; never how strictly a task is checked
IDEA = {"brief": 1.5, "usual": 2.5, "thorough": 5.0}  # minutes of the new thing itself
ROOM = {"brief": 0.5, "usual": 1.0, "thorough": 1.5}  # the time a step takes, beside one of the usual depth
OWN_WORDS = 2  # of the tasks for a thorough step, those that are answered in one's own words
LEVELS = ("new", "some", "good", "probe")  # "probe": a check finds out (study_probe.py)
ICONS = ("spark", "target", "code", "layers", "mic", "palette", "speaker", "book", "globe", "edit", "activity", "star")
WEEKS = 4
MOST_STEPS, MOST_NEW, MOST_AGAIN = 40, 8, 18  # steps of a course; in one lesson, tasks for a new step and tasks that come back
PARTLY, PROOFS = {"brief": 3, "usual": 4, "thorough": 6}, 3  # tasks for a new step that is known in part; steps taken for known that one lesson asks about
AGAIN = 7  # days until a thing proved in a check is asked once more
# What must not be learned by trying alone at home: theory only, and a word about it. A model may add to this, never take away.
RISKS = {
    "electricity": r"\b(?:220|230|380|400|110)\s*(?:v|в|volts?|вольт\w*)\b|розетк|электропровод|проводк|электрощит|outlet|socket wiring|\bmains\b|electrical (?:wiring|panel)|steckdose|enchufe|prise électrique|gniazdk",
    "gas": r"газов\w+ (?:плит|котл|баллон|труб)|gas (?:stove|boiler|pipe|cylinder)|gasherd|cocina de gas",
    "medicine": r"дозиров|доз\w* лекарств|инъекци|укол\w* (?:внутр|в вену)|\bинтубац|\bскальпел|(?:drug|medicine) dos|injections?\b|suturing|intubat",
    "chemistry": r"взрывчат|пиротехни|синтез (?:нарко|взрыв)|explosive|pyrotechn|sprengstoff",
    "weapons": r"огнестрел|стрельб\w* из|firearm|shooting range|schusswaffe",
    "driving": r"вождени[ея] (?:по|на) дорог|практик\w* вождени|on-road driving|driving on the road",
    "height": r"альпинизм|скалолаз|дайвинг|фридайв|высотн\w+ работ|rock climbing|scuba|free ?diving|working at height",
    "foraging": r"сбор\w* гриб|дикорастущ|съедобн\w+ (?:гриб|растени)|mushroom (?:hunting|picking)|foraging|wild plants",
}
STRAY = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")  # letters a small model drops into another language's words
DAY_BEGINS = 4  # o'clock: a lesson at one at night is still today's
HIDDEN = 7  # days an offer that was turned down does not come back
DAY = 86400


class Unfit(ValueError):
    """What came is no map or no task. key: why, for the page to say (studyOut_<key>)."""

    def __init__(self, key, detail=""):
        super().__init__(f"{key} {detail}".strip())
        self.key, self.detail = key, str(detail)[:200]


def fresh(kind: str) -> str:
    return kind + uuid.uuid4().hex[:12]


def cut(text, most) -> str:
    """No longer than that, and never ended in the middle of a word."""
    if len(text) <= most:
        return text
    short = text[:most - 1]
    return re.sub(r"\s+\S{0,40}$", "", short).rstrip(" ,;:-") + "…"


def line(value, most=200) -> str:
    return cut(" ".join(str(value if isinstance(value, (str, int, float)) and not isinstance(value, bool) else "").split()), most)


def key(value, most) -> str:
    """An answer to compare with is whole, or it is none."""
    said_ = line(value, 10 ** 6)
    return said_ if len(said_) <= most else ""


def block(value, most=1500) -> str:
    return cut(re.sub(r"\n{3,}", "\n\n", str(value if isinstance(value, (str, int, float)) else "").replace("\r\n", "\n")).strip(), most)


def as_written(value, most=300) -> str:
    """A piece of a program: its line breaks, and the spaces each line begins with, are part of what it says."""
    text = str(value if isinstance(value, (str, int, float)) and not isinstance(value, bool) else "").replace("\r\n", "\n").expandtabs(4)
    return "\n".join(row.rstrip() for row in text.split("\n")).strip("\n")[:most].rstrip()


def lines(value, count, most=300, code=False) -> list[str]:
    clean = as_written if code else line
    return [one for one in (clean(row, most) for row in (value if isinstance(value, list) else [value] if value else [])) if one][:count]


# The map ---------------------------------------------------------------------------------------------------------------
def risk_of(step, told="") -> str:
    said = " ".join((step["title"], step["can"], step["about"])).casefold()
    return next((name for name, words in RISKS.items() if re.search(words, said)), told if told in RISKS else "")


def clean_step(raw, number, before) -> dict | None:
    """One step; before: the steps ahead of it, which are all it may lean on."""
    if not isinstance(raw, dict) or not line(raw.get("title")):
        return None
    step = {"id": f"s{number}", "title": line(raw["title"], 80), "can": line(raw.get("can"), 160), "about": line(raw.get("about"), 500),
            "kind": raw.get("kind") if raw.get("kind") in KINDS else "understand"}
    places = {**{one["id"]: one["id"] for one in before}, **{one["title"].casefold(): one["id"] for one in before}, **{str(at): one["id"] for at, one in enumerate(before, 1)}}
    needs = raw.get("needs") if isinstance(raw.get("needs"), list) else []
    step["needs"] = list(dict.fromkeys(places[key] for key in (str(one).strip().casefold() for one in needs) if key in places))[:4]
    ways = [way for way in lines(raw.get("by"), 7, 20) if way in WAYS]
    step["risk"] = risk_of(step, raw.get("risk"))
    if step["risk"]:
        ways = [way for way in ways if way != "do"]
    step["by"] = ways or ["choose", *([] if step["risk"] else ["type"])]
    try:
        week = int(raw.get("week") or 0)
    except (TypeError, ValueError):
        week = 0
    step["week"] = min(WEEKS, max(week, before[-1]["week"] if before else 1))
    return step


def clean_course(raw, given) -> dict:
    """The map a model drew, or another person's file, as a course. given: what the learner said."""
    rows = raw.get("steps") if isinstance(raw, dict) else None
    steps = []
    for row in rows if isinstance(rows, list) else []:
        step = clean_step(row, len(steps) + 1, steps)
        if step and step["title"].casefold() not in {one["title"].casefold() for one in steps}:
            steps.append(step)
    if len(steps) < 3:
        raise Unfit("map")
    if len({step["week"] for step in steps}) == 1 and len(steps) >= 2 * WEEKS:  # no weeks were told: the steps are shared out
        for at, step in enumerate(steps):
            step["week"] = 1 + at * WEEKS // len(steps)

    def number(name, usual, least, most):
        try:
            return min(most, max(least, int(given.get(name) or usual)))
        except (TypeError, ValueError):
            return usual
    until = str(given.get("until") or "")
    return {"format": FORMAT, "version": VERSION, "id": fresh("c"), "title": line(raw.get("title") or given.get("goal"), 70) or "…", "goal": line(raw.get("goal") or given.get("goal"), 240),
            "asked": line(given.get("goal"), 400), "language": line(given.get("language"), 12) or "en", "subject": subject(raw.get("subject")),
            "icon": raw.get("icon") if raw.get("icon") in ICONS else "spark", "level": given.get("level") if given.get("level") in LEVELS else "new",
            "depth": given.get("depth") if given.get("depth") in DEPTHS else "usual",
            "minutes": number("minutes", 25, 5, 90), "days": number("days", 4, 1, 7), "until": until if re.fullmatch(r"\d{4}-\d\d-\d\d", until) else "",
            "steps": steps[:MOST_STEPS], "cannot": lines(raw.get("cannot"), 4, 220), "promise": lines(raw.get("promise"), 3, 220), "models": {}, "ahead": True}


def change(raw, course, states) -> dict:
    """What a wish would change in a course under way, before the learner has agreed: {"say", "every": what all lessons follow
    from now on, "out": steps that go, "add": new ones, each with the step it comes "after"}."""
    raw, steps, out, add = raw if isinstance(raw, dict) else {}, course["steps"], [], []
    number = lambda value: int(str(value).strip()) if str(value).strip().isdigit() else -1  # noqa: E731
    for one in raw.get("out") if isinstance(raw.get("out"), list) else []:
        at = number(one)
        if 0 < at <= len(steps) and states[steps[at - 1]["id"]]["state"] in {"new", "likely"} and steps[at - 1]["id"] not in out and len(steps) - len(out) > 3:
            out.append(steps[at - 1]["id"])
    for row in (raw.get("add") if isinstance(raw.get("add"), list) else [])[:max(0, min(6, MOST_STEPS - len(steps)))]:
        at = number(row.get("after")) if isinstance(row, dict) else -1
        before = steps[:at] if 0 <= at <= len(steps) else steps
        step = clean_step(row, 0, before)
        if step and step["title"].casefold() not in {one["title"].casefold() for one in [*steps, *add]}:
            add.append({**step, "id": fresh("s"), "week": (before or steps)[-1 if before else 0]["week"], "after": before[-1]["id"] if before else ""})
    told = {"say": block(raw.get("say"), 500), "every": line(raw.get("every"), 200), "out": out, "add": add}
    if not any(told.values()):
        raise Unfit("unread")
    return told


def changed(course, change) -> dict:
    """The course with that change made."""
    steps, out = [], set(change["out"])
    for step in [{"id": ""}, *course["steps"]]:
        steps += [step] if step["id"] and step["id"] not in out else []
        steps += [{key: value for key, value in new.items() if key != "after"} for new in change["add"] if new["after"] == step["id"]]
    steps = [{**step, "needs": [one for one in step["needs"] if one not in out]} for step in steps]
    every = [change["every"]] if change["every"] and change["every"] not in (course.get("wishes") or []) else []
    return {**course, "steps": steps, "wishes": [*(course.get("wishes") or []), *every][-12:]}


def subject(value) -> str:
    """The language that is being learned, by its code; "" for any other subject."""
    code = line(value, 12).casefold()
    return code if re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})?", code) else ""


def strength(step) -> str:
    """Who can tell that the step is known: the program when any of its ways lets it."""
    return next((who for who in ("program", "model", "self") if who in {WAYS[way] for way in step["by"]}), "self")


def who_checks(course) -> dict:
    told = [strength(step) for step in course["steps"]]
    return {who: told.count(who) for who in ("program", "model", "self")}


# Tasks -----------------------------------------------------------------------------------------------------------------
def tasks_for(depth, usual=MOST_NEW) -> int:
    """How many tasks a new step gets at most, where one of the usual depth gets so many."""
    return {"brief": min(4, usual), "thorough": usual * 3 // 2}.get(depth, usual)


def ways(step, course=None, depth="usual") -> list[str]:
    """The kinds of tasks for a step. In a foreign language phrases are built, and written wherever more than words is learned.
    Whoever wants to know a thing thoroughly says it in their own words as well."""
    found = [way for one in step["by"] for way in (one, BESIDE.get(one)) if way]
    if step.get("kind") == "computer" and "type" in found:
        found.append("write")  # a program is learned by writing one
    if (course or {}).get("subject") and {"type", "choose"} & set(step["by"]):
        found += ["build", "order"] if step["kind"] == "remember" else ["build", "order", "write"]
    if depth == "thorough" and step.get("kind") != "hands":
        found.append("explain")
    return list(dict.fromkeys(found))


def squeezed(pieces, exact=False) -> str:
    """What was built out of pieces, whatever stands between them."""
    return study_words.as_code("".join(pieces)) if exact else re.sub(r"\s+", "", study_words.plain(" ".join(pieces)))


def shuffled(rows, seed, choice=False) -> list:
    """In an order of their own that stays the same: the page may be drawn anew at any moment. choice: options that differ in
    their number only, such as "Step 2", stand as they are counted."""
    numbers = [re.search(r"\d+", row) for row in rows] if choice else []
    if numbers and all(numbers) and len({row[:found.start()] + row[found.end():] for row, found in zip(rows, numbers)}) == 1:
        return sorted(rows, key=lambda row: int(re.search(r"\d+", row)[0]))
    return sorted(rows, key=lambda row: hashlib.sha1(f"{seed}\0{row}".encode()).hexdigest())


def stray(text, course) -> bool:
    codes = {str((course or {}).get(key) or "")[:2] for key in ("language", "subject")}
    return bool(course) and not codes & {"zh", "ja", "ko"} and bool(STRAY.search(text))


# Languages that are not written in Latin letters, as unicodedata names theirs.
SCRIPTS = {**dict.fromkeys(("ru", "uk", "be", "bg", "sr", "mk", "kk", "ky", "mn", "tg"), "CYRILLIC"), **dict.fromkeys(("ar", "fa", "ur", "ps"), "ARABIC"), **dict.fromkeys(("hi", "mr", "ne", "sa"), "DEVANAGARI"),
           **dict.fromkeys(("zh", "ja"), "CJK"), "bn": "BENGALI", "ko": "HANGUL", "el": "GREEK", "he": "HEBREW", "th": "THAI", "ka": "GEORGIAN", "hy": "ARMENIAN"}


def without_its_language(course, *words) -> bool:
    """Whether a task of a language course has nothing of that language in it, as far as the letters can tell: how many
    sentences a greeting has is no English."""
    own, other = (SCRIPTS.get(str((course or {}).get(key) or "")[:2], "LATIN") for key in ("language", "subject"))
    if not (course or {}).get("subject") or own in {other, "LATIN"}:
        return False
    return not any(letter.isalpha() and not unicodedata.name(letter, "").startswith(own) for letter in "".join(words))


def copied(text, answers) -> bool:
    """Whether a gap can be filled by copying: the answer stands elsewhere in the text among the very same words, as in
    "My favourite drink is tea. My favourite drink ___ tea." answers: of each gap those that are right."""
    words = [word.casefold() for word in re.findall(r"_{3,}|[\w'’-]+", text)]
    joined = lambda some: "\0" + "\0".join(some) + "\0"  # noqa: E731
    gaps = [at for at, word in enumerate(words) if word.startswith("___")]
    for at, right in zip(gaps, answers):
        before, after = words[max(0, at - 2):at], words[at + 1:at + 3]
        for answer in right:
            said = re.findall(r"[\w'’-]+", answer.casefold())
            if said and any(len(left) + len(behind) > 1 and joined([*left, *said, *behind]) in joined(words) for left, behind in ((before, after), (before, []), ([], after))):
                return True
    return False


def programs(rows) -> bool:
    """Whether every one of them is a line of a program, and none a step in words."""
    return all(re.search(r"""[()\[\]{}=<>;\\]|^\s|:$|^(else|try|finally|return|break|continue|pass|end|SELECT|FROM|WHERE|(LEFT |INNER )?JOIN|GROUP BY|ORDER BY|HAVING|LIMIT|SET|VALUES)\b""", one) for one in rows)


def alike(options) -> bool:
    """Whether two options are one and the same. Among pieces of a program one sign is a difference, and so is the case."""
    code = any(re.search(r"""[()\[\]{}=<>"';\\]""", one) for one in options)
    return len({one if code else study_words.plain(one) for one in options}) != len(options)


def place(told, options) -> int:
    """Which of the options a model means: by its words, its number or its letter. -1 for none."""
    if isinstance(told, str) and re.fullmatch(r"[A-Ga-g]", told.strip()) and told.strip() not in options:
        told = "abcdefg".index(told.strip().casefold())
    if isinstance(told, str):
        same = next((one for one in (as_written(told), line(told, 300)) if one in options), None)
        alike = [at for at, one in enumerate(options) if study_words.plain(one) == study_words.plain(told)]
        told = options.index(same) if same else alike[0] if len(alike) == 1 else -1  # print("a") is not Print("a")
    return told if isinstance(told, int) and not isinstance(told, bool) and 0 <= told < len(options) else -1


def clean_task(raw, step, course=None) -> dict:
    """A task as it may be shown, or Unfit with the reason it is thrown out."""
    kind = raw.get("kind") if isinstance(raw, dict) else None
    if kind not in WAYS:
        raise Unfit("kind", kind or "")
    text = block(raw.get("text"))
    if len(text) < 8:
        raise Unfit("short")
    task = {"id": raw["id"] if re.fullmatch(r"t[0-9a-f]{12}", str(raw.get("id") or "")) else fresh("t"), "step": step, "kind": kind, "text": text, "rules": RULES}
    answers, code = [], any(one["id"] == step and one["kind"] == "computer" for one in (course or {}).get("steps") or [])
    if kind in FREE and code:
        task["exact"] = True  # a piece of a program
    if kind == "choose":
        options = lines(raw.get("options"), 8, code=code)
        if not 2 <= len(options) <= 6 or alike(options):
            raise Unfit("options")
        told = place(raw.get("answer"), options)
        if told < 0:
            raise Unfit("noAnswer")
        right = options[told]
        task["options"] = shuffled(options, task["id"], choice=True)
        task["answer"] = task["options"].index(right)
        # Names of the options stand in any hint; what must not is a word that says which.
    elif kind == "pick":
        options, told = lines(raw.get("options"), 8, code=code), raw.get("answer") if isinstance(raw.get("answer"), list) else []
        if not 4 <= len(options) <= 7 or alike(options):
            raise Unfit("options")
        right = {place(one, options) for one in told}
        if -1 in right or not 2 <= len(right) <= len(options) - 2:
            raise Unfit("noAnswer")
        task["options"] = shuffled(options, task["id"], choice=True)
        task["answer"] = [one for one in task["options"] if options.index(one) in right]
    elif kind == "type":
        task["answer"], task["also"] = key(raw.get("answer"), 160), [one for one in lines(raw.get("also"), 8, 161) if key(one, 160)]
        if not task["answer"]:
            raise Unfit("noAnswer")
        answers = [task["answer"], *task["also"]]
        outside = re.sub(r"\([^)]*\)", " ", text)  # the verb in brackets may be the very form that is asked for
        if not task.get("exact") and len(study_words.plain(task["answer"])) > 2 and study_words.leaks([task["answer"]], outside) or copied(text, [answers]):
            raise Unfit("answerInText")
    elif kind == "gaps":
        task["text"] = text = re.sub(r"_{3,}", "___", text)
        rows = raw.get("answers") if isinstance(raw.get("answers"), list) else []
        task["gaps"] = [[one for one in (key(word, 80) for word in (row if isinstance(row, list) else [row])) if one] for row in rows]
        if any(len(row) > 5 for row in task["gaps"]):
            raise Unfit("several")
        if not 2 <= len(task["gaps"]) <= 6 or text.count("___") != len(task["gaps"]) or not all(task["gaps"]):
            raise Unfit("noAnswer")
        answers = [row[0] for row in task["gaps"]]
        if not task.get("exact") and any(len(study_words.plain(one)) > 2 and study_words.leaks([one], re.sub(r"\([^)]*\)", " ", text)) for one in answers) or copied(text, task["gaps"]):
            raise Unfit("answerInText")
    elif kind == "build":
        task["items"], task["extra"], task["also"] = lines(raw.get("items"), 12, 160, code), lines(raw.get("extra"), 5, 160, code), lines(raw.get("also"), 4, 300, code)
        pieces = [*task["items"], *task["extra"]]
        if len(task["items"]) < 3 or len({one if code else study_words.plain(one) for one in pieces}) != len(pieces):
            raise Unfit("options")
        if squeezed(task["items"], code) in squeezed([text], code):
            raise Unfit("answerInText")
        mixed = shuffled(pieces, task["id"])
        task["options"] = mixed if mixed[:len(task["items"])] != task["items"] else mixed[1:] + mixed[:1]
    elif kind == "number":
        task["answer"] = key(raw.get("answer"), 200)
        if not isinstance(raw.get("check"), dict) or not raw["check"].get("kind"):
            raise Unfit("check")
        task["check"] = {str(key)[:12]: [line(one, 200) for one in value[:12]] if isinstance(value, list) else None if value is None else line(value, 220)
                         for key, value in list(raw["check"].items())[:10]}
        if not task["answer"]:
            raise Unfit("noAnswer")
        if code and study_math.pointed(task["answer"]):
            task["point"] = raw.get("point") is not False  # a program prints 3.0, and 3 is not what stands on the screen
        answers = [task["answer"]]
    elif kind == "order":
        task["items"] = lines(raw.get("items"), 8, code=code)
        if not 3 <= len(task["items"]) or len(set(task["items"])) != len(task["items"]):
            raise Unfit("options")
        if code and programs(task["items"]):
            task["exact"] = True
        else:
            task["items"] = lines(task["items"], 8)
        # The things stand below the text, in no order; written out in it as well, they would tell the right one.
        same = {study_words.plain(one) for one in task["items"]}
        task["text"] = text = block("\n".join(row for row in text.split("\n") if study_words.plain(row) not in same))
        said_, places_ = study_words.plain_line(text), []
        for one in task["items"]:
            places_.append(said_.find(study_words.plain(one), places_[-1] + 1 if places_ else 0) if len(study_words.plain(one)) > 1 else -1)
            if places_[-1] < 0:
                break
        if len(text) < 8 or min(places_) >= 0:
            raise Unfit("answerInText")
        mixed = shuffled(task["items"], task["id"])
        task["options"] = mixed if mixed != task["items"] else mixed[1:] + mixed[:1]
    elif kind == "match":
        pairs = [[line(one, 300) for one in pair[:2]] for pair in raw.get("pairs") or [] if isinstance(pair, (list, tuple)) and len(pair) >= 2][:7]
        if not 3 <= len(pairs) or any(not all(pair) for pair in pairs) or len({pair[0] for pair in pairs}) != len(pairs) or len({pair[1] for pair in pairs}) != len(pairs):
            raise Unfit("options")
        task["pairs"], task["options"] = pairs, shuffled([pair[1] for pair in pairs], task["id"])
    elif kind in {"explain", "write"}:
        task["points"] = lines(raw.get("points"), 5, 240)
        if len(task["points"]) < 2:
            raise Unfit("points")
        if kind == "write":
            task["sample"], task["code"] = str(raw.get("sample") or "").strip()[:3000], raw.get("code") is True
            if len(task["sample"]) < 3:
                raise Unfit("noAnswer")
    task["solution"] = [one for one in (block(row, 600) for row in (raw.get("steps") if isinstance(raw.get("steps"), list) else raw.get("solution") if isinstance(raw.get("solution"), list) else [])) if one][:8]
    if kind not in {"explain", "do"} and without_its_language(course, text, *task.get("options", ()), said(task)):
        raise Unfit("idle")
    task["hints"] = [hint for hint in (block(row, 400) for row in (raw.get("hints") if isinstance(raw.get("hints"), list) else [])) if hint and not study_words.leaks(answers, hint)][:3]
    task["traps"] = []
    for trap in raw.get("traps") if isinstance(raw.get("traps"), list) else []:
        if not isinstance(trap, dict) or not line(trap.get("answer")) or not line(trap.get("say")):
            continue
        wrong, say = line(trap["answer"], 120), block(trap["say"], 400)
        if judge(task, wrong) in {"wrong", "almost" if kind == "number" else "wrong"} and not study_words.leaks(answers, say):
            task["traps"].append({"answer": wrong, "say": say})
    del task["traps"][4:]
    source = raw.get("source")
    if isinstance(source, dict) and line(source.get("quote")):
        task["source"] = {"doc": line(source.get("doc"), 60), "name": line(source.get("name"), 160), "page": source["page"] if isinstance(source.get("page"), int) else 0, "quote": block(source["quote"], 500)}
    everything = json.dumps({key: value for key, value in task.items() if key != "source"}, ensure_ascii=False)
    if stray(everything, course):
        raise Unfit("letters")
    return task


def by_lines(task) -> bool:
    """Whether what is put together is a program, one line under another, and not one line out of its words."""
    return bool(task.get("exact") and task.get("items") and programs(task["items"]))


def said(task) -> str:
    """The right answer in words, for whoever has tried."""
    return {"choose": lambda: task["options"][task["answer"]], "pick": lambda: "; ".join(task["answer"]), "order": lambda: ("\n" if by_lines(task) else " → ").join(task["items"]), "match": lambda: "; ".join(" = ".join(pair) for pair in task["pairs"]),
            "gaps": lambda: "; ".join(row[0] for row in task["gaps"]), "build": lambda: ("\n" if by_lines(task) else " ").join(task["items"]), "write": lambda: task["sample"],
            "explain": lambda: "; ".join(task["points"]), "do": lambda: ""}.get(task["kind"], lambda: task["answer"])()


def in_words(typed) -> str:
    """An answer of any kind as one line."""
    if isinstance(typed, dict):
        return "; ".join(f"{left} = {right}" for left, right in typed.items() if right and right != DUNNO)
    return "; ".join(str(one) for one in typed if one) if isinstance(typed, list) else line(typed, 400)


def shown(task) -> dict:
    """What the page may have before a try: nothing in it says the answer, or how it is found."""
    out = {key: task[key] for key in ("id", "step", "kind", "text", "options") if key in task}
    if task["kind"] == "match":
        out["left"] = [pair[0] for pair in task["pairs"]]
    if task["kind"] == "pick":
        out["pick"] = len(task["answer"])
    if task["kind"] == "gaps":
        out["gaps"] = len(task["gaps"])
    if task.get("code") or task.get("exact"):
        out["code"] = True
    if by_lines(task):
        out["lines"] = True
    if task["kind"] == "number":
        out["asks"] = {"equation": "roots", "derivative": "formula", "same": "formula"}.get(task["check"].get("kind"), "number")
    if task.get("source"):
        out["source"] = {key: task["source"][key] for key in ("doc", "name", "page")}
    return {**out, "hints": len(task["hints"]), "solution": len(task["solution"])}


NOTED = 4  # tasks on the learner's own notes in one lesson
FREE = {"type", "gaps", "build"}  # answers in one's own words, which may be right in another way than the key
GUESSED = {"choose", "pick", "order", "match"}  # ways in which a guess may hit
DUNNO = "?dunno"  # in the place of an answer to one of the pairs: "I don't know"


def judge(task, typed) -> str:
    """"right", "almost", "wrong", "unread"; "model" and "self" for what the program cannot tell; "opened" where the
    learner says of a part that they do not know it."""
    kind = task["kind"]
    if kind in {"explain", "write"}:
        return "model" if len(str(typed or "").strip()) > 2 else "unread"
    if kind == "gaps":
        if not isinstance(typed, list) or len(typed) != len(task["gaps"]) or not all(str(one or "").strip() for one in typed):
            return "unread"
        told = {study_words.compare(one, row[0], row[1:], exact=task.get("exact", False)) for one, row in zip(typed, task["gaps"])}
        return "wrong" if "wrong" in told else "almost" if "almost" in told else "right"
    if kind == "build":
        if not isinstance(typed, list) or not typed:
            return "unread"
        exact = task.get("exact", False)
        return "right" if squeezed(map(str, typed), exact) in {squeezed(task["items"], exact), *(squeezed([one], exact) for one in task.get("also") or ())} else "wrong"
    if kind == "do":
        return "self"
    if kind == "order":
        return "unread" if not isinstance(typed, list) or sorted(typed) != sorted(task["items"]) else "right" if typed == task["items"] else "wrong"
    if kind == "match":
        if not isinstance(typed, dict) or not typed:
            return "unread"
        return "opened" if DUNNO in typed.values() else "right" if typed == dict(task["pairs"]) else "wrong"
    if kind == "pick":
        return "unread" if not isinstance(typed, list) or not typed else "right" if {one if one in task["options"] else line(one, 300) for one in map(str, typed)} == set(task["answer"]) else "wrong"
    if not str(typed if typed is not None else "").strip():
        return "unread"
    if kind == "choose":
        return "right" if task["options"][task["answer"]] in {str(typed), line(typed, 300)} else "wrong"
    if kind == "number":
        told = study_math.answered(task["check"], typed)
        if told is None and str(typed).strip() not in task["text"] and (value := study_math.roman(typed)):
            told = study_math.answered(task["check"], str(value))
        if told and task.get("point") and study_math.pointed(typed) is False:
            return "almost"
        return {True: "right", False: "wrong", None: "unread"}[told]
    return study_words.compare(typed, task["answer"], task.get("also") or (), [trap["answer"] for trap in task.get("traps") or []], task.get("exact", False))


def filled(task, typed) -> list[bool]:
    """Which of the gaps are right: the rest of the text need not be thought over again."""
    return [study_words.compare(one, row[0], row[1:], exact=task.get("exact", False)) == "right" for one, row in zip(typed, task["gaps"])] if task["kind"] == "gaps" and isinstance(typed, list) else []


def widened(task, others) -> dict:
    """The task with other answers that are right as well. Of gaps each is written as "2: word", or all of them as a list."""
    others = [told for one in others for told in ([f"{at}: {word}" for at, word in enumerate(one, 1)] if isinstance(one, list) and task["kind"] == "gaps" else [" ".join(one) if isinstance(one, list) else one])]
    if task["kind"] != "gaps":
        return {**task, "also": [*task.get("also", []), *others]}
    rows = [list(row) for row in task["gaps"]]
    for one in others:
        at, _, word = str(one).partition(": ")
        if at.isdigit() and 0 < int(at) <= len(rows) and word and study_words.compare(word, rows[int(at) - 1][0], rows[int(at) - 1][1:]) != "right":
            rows[int(at) - 1].append(word)
    return {**task, "gaps": rows}


def trap_of(task, typed) -> str:
    """What was written beforehand for this very mistake."""
    for trap in task.get("traps") or []:
        if task["kind"] == "number":
            same = study_math.answered({"kind": "number", "answer": trap["answer"]}, typed) if task["check"].get("kind") != "equation" \
                else study_math.answered({"kind": "equation", "roots": re.split(r"[;,]\s*", trap["answer"])}, typed)
            if same:
                return trap["say"]
        if study_words.plain(trap["answer"]) == study_words.plain(typed if isinstance(typed, str) else ""):
            return trap["say"]
    return ""


# When a thing comes back: FSRS-5, open-spaced-repetition (MIT) ------------------------------------------------------------
W = (0.40255, 1.18385, 3.173, 15.69105, 7.1949, 0.5345, 1.4604, 0.0046, 1.54575, 0.1192, 1.01925, 1.9395, 0.11, 0.29605, 2.2698, 0.2315, 2.9898, 0.51655, 0.6621)
DECAY, FACTOR = -0.5, 19 / 81
LONGEST = 365


def day_of(now) -> str:
    return (datetime.fromtimestamp(now) - timedelta(hours=DAY_BEGINS)).date().isoformat()


def dawn(now, days=0) -> float:
    """When the study day of a moment began, or one so many days after it."""
    first = (datetime.fromtimestamp(now) - timedelta(hours=DAY_BEGINS)).date() + timedelta(days=days)
    return datetime(first.year, first.month, first.day, DAY_BEGINS).timestamp()


def graded(verdict, help_, sure) -> int:
    return 1 if verdict in {"wrong", "opened"} or help_ > 1 else 2 if help_ or not sure else 3


def review(card, grade, now) -> dict:
    """The card after a try. grade: 1 forgotten, 2 with doubt or a hint, 3 known, 4 at once."""
    first = lambda one: min(10.0, max(1.0, W[4] - math.exp(W[5] * (one - 1)) + 1))  # noqa: E731
    if card is None:
        stable, hard, reps, lapses = W[grade - 1], first(grade), 1, 0
    else:
        before, hard = max(0.1, card["stability"]), card["difficulty"]
        kept = (1 + FACTOR * max(0.0, now - card["last"]) / DAY / before) ** DECAY
        if grade == 1:
            stable = min(before, W[11] * hard ** -W[12] * ((before + 1) ** W[13] - 1) * math.exp(W[14] * (1 - kept)))
        else:
            stable = before * (1 + math.exp(W[8]) * (11 - hard) * before ** -W[9] * (math.exp(W[10] * (1 - kept)) - 1) * (W[15] if grade == 2 else W[16] if grade == 4 else 1))
        hard = min(10.0, max(1.0, W[7] * first(4) + (1 - W[7]) * (hard - W[6] * (grade - 3) * (10 - hard) / 9)))
        reps, lapses = card["reps"] + 1, card["lapses"] + (grade == 1)
    return {"stability": stable, "difficulty": hard, "reps": reps, "lapses": lapses, "last": now, "due": dawn(now, min(LONGEST, max(1, round(stable))) if grade > 1 else 1)}


def ahead(card, now, count=4) -> list[int]:
    """In how many days the thing comes back, and the times after that if it is known each time."""
    out = []
    while len(out) < count:
        out.append(max(1, round((card["due"] - dawn(now)) / DAY)))
        card = review(card, 3, card["due"] + 3600)
    return out


# The learner's side --------------------------------------------------------------------------------------------------------
SCHEMA = """
create table if not exists tasks (id text primary key, step text, kind text, data text, made real, shown integer default 0, state text default 'ready');
create table if not exists cards (task text primary key, step text, due real, last real, stability real, difficulty real, reps integer, lapses integer);
create table if not exists tries (id integer primary key autoincrement, at real, day text, lesson text, task text, step text, typed text, verdict text, sure integer, help integer, first integer, seconds real);
create table if not exists lessons (id text primary key, data text, state text, made real, ended real default 0);
create table if not exists kept (name text primary key, data text);
create index if not exists tries_step on tries (step, at);
"""


class Progress:
    def __init__(self, folder):
        self.path = Path(folder) / "progress.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.open() as base:
            base.executescript(SCHEMA)

    @contextmanager
    def open(self):
        """A connection of its own for each piece of work: the page and the preparing thread both come here."""
        base = sqlite3.connect(self.path, timeout=20)
        base.row_factory = sqlite3.Row
        try:
            with base:
                yield base
        finally:
            base.close()

    # Notes of any shape ----------------------------------------------------------------------------------
    def keep(self, name, value):
        with self.open() as base:
            base.execute("insert or replace into kept values (?, ?)", (name, json.dumps(value, ensure_ascii=False)))

    def kept(self, name, empty=None):
        with self.open() as base:
            row = base.execute("select data from kept where name = ?", (name,)).fetchone()
        return json.loads(row["data"]) if row else empty

    # Tasks -----------------------------------------------------------------------------------------------
    def add(self, tasks, now=None):
        with self.open() as base:
            for task in tasks:
                base.execute("insert or replace into tasks (id, step, kind, data, made) values (?, ?, ?, ?, ?)",
                             (task["id"], task["step"], task["kind"], json.dumps(task, ensure_ascii=False), now or datetime.now().timestamp()))

    def task(self, identifier) -> dict | None:
        with self.open() as base:
            row = base.execute("select data from tasks where id = ?", (identifier,)).fetchone()
        return json.loads(row["data"]) if row else None

    def texts(self, step=None) -> list[str]:
        """What has been asked already: the composer is told, and what it repeats is thrown out."""
        with self.open() as base:
            rows = base.execute("select data from tasks" + (" where step = ?" if step else "") + " order by made desc limit 60", (step,) if step else ()).fetchall()
        return [json.loads(row["data"])["text"] for row in rows]

    def put_aside(self, identifiers):
        """Tasks that were offered and not wanted now. Lessons are made without them until the next one is over."""
        self.keep("aside", sorted({*(self.kept("aside") or []), *identifiers}) if identifiers else [])

    def unseen(self, step=None) -> list[dict]:
        aside = set(self.kept("aside") or [])
        with self.open() as base:
            rows = base.execute("select data from tasks where shown = 0 and state = 'ready'" + (" and step = ?" if step else "") + " order by made, id", (step,) if step else ()).fetchall()
        return [task for task in (json.loads(row["data"]) for row in rows) if task["id"] not in aside]

    def seen(self, identifier):
        """It was shown: whatever comes of it, it is no new one any more."""
        with self.open() as base:
            base.execute("update tasks set shown = 1 where id = ?", (identifier,))

    def weed(self, course) -> list[str]:
        """What an earlier version made and this one would not. Tasks nobody has seen yet are made anew by today's rules;
        those that teach nothing do not come back either, while what was done with them stays."""
        idle = lambda task: task["kind"] == "type" and copied(task["text"], [[task["answer"], *task.get("also", ())]]) \
            or task["kind"] not in {"explain", "do"} and without_its_language(course, task["text"], *task.get("options", ()), said(task))  # noqa: E731
        with self.open() as base:
            rows = [(row["id"], row["shown"], json.loads(row["data"])) for row in base.execute("select id, shown, data from tasks where state = 'ready'")]
            gone = [identifier for identifier, seen, task in rows if idle(task) or not seen and task.get("rules", 0) < RULES]
            for identifier in gone:
                base.execute("update tasks set state = 'out' where id = ?", (identifier,))
                base.execute("delete from cards where task = ?", (identifier,))
        return gone

    def tidy(self, course):
        """The lesson there is, without what has gone. One that was not begun yet is made anew; of one left in the middle
        nothing that was done is taken away."""
        gone, lesson = set(self.weed(course)), self.open_lesson()
        if not lesson or not gone & {one for stage in lesson["stages"] for one in stage.get("tasks", ())}:
            return
        for stage in lesson["stages"]:
            if "tasks" in stage:
                stage["tasks"] = [one for one in stage["tasks"] if one not in gone or lesson["done"].get(one, {}).get("tries")]
        # A new thing whose tasks have all gone is told in the next lesson, with tasks to it.
        bare = {stage.get("step") for stage in lesson["stages"] if stage.get("tasks") == []}
        lesson["stages"] = [stage for stage in lesson["stages"] if stage.get("tasks") != [] and not (stage["kind"] == "new" and stage["step"] in bare)]
        self.save_lesson({key: value for key, value in lesson.items() if key != "state"}, "out" if lesson["state"] == "ready" else lesson["state"])

    def drop(self, identifier):
        """The learner says the task itself is wrong: it is never shown again, and proves nothing."""
        with self.open() as base:
            base.execute("update tasks set state = 'out' where id = ?", (identifier,))
            base.execute("delete from cards where task = ?", (identifier,))
            base.execute("delete from tries where task = ?", (identifier,))

    # Tries -----------------------------------------------------------------------------------------------
    def card(self, identifier) -> dict | None:
        with self.open() as base:
            row = base.execute("select * from cards where task = ?", (identifier,)).fetchone()
        return dict(row) if row else None

    def tried(self, task, *, lesson="", typed="", verdict="right", sure=True, help_=0, first=True, seconds=0, now, stands_for="", card=True):
        """A try written down. Only the first one of a day moves the card: what is right after a hint is not yet known.
        stands_for: the task that was due, when another of its step was shown in its place; card: whether it comes back."""
        grade = graded(verdict, help_, sure)
        with self.open() as base:
            base.execute("insert into tries (at, day, lesson, task, step, typed, verdict, sure, help, first, seconds) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (now, day_of(now), lesson, task["id"], task["step"], typed if isinstance(typed, str) else json.dumps(typed, ensure_ascii=False), verdict, bool(sure), int(help_), bool(first), float(seconds)))
            base.execute("update tasks set shown = 1 where id = ?", (task["id"],))
            if first and card:
                for identifier in dict.fromkeys((task["id"], stands_for or task["id"])):
                    row = base.execute("select * from cards where task = ?", (identifier,)).fetchone()
                    if row and day_of(row["last"]) == day_of(now) and grade > 1:
                        continue  # the same thing twice in a day says nothing about tomorrow
                    new = review(dict(row) if row else None, grade, now)
                    base.execute("insert or replace into cards (task, step, due, last, stability, difficulty, reps, lapses) values (?, ?, ?, ?, ?, ?, ?, ?)",
                                 (identifier, task["step"], new["due"], new["last"], new["stability"], new["difficulty"], new["reps"], new["lapses"]))
        return self.card(task["id"])

    def pardon(self, identifier, lesson):
        """The last answer to a task in a lesson was right after all and only written otherwise: it is right, and the cards are
        as if it had been from the beginning."""
        with self.open() as base:
            row = base.execute("select id, first, verdict from tries where task = ? and lesson = ? order by id desc limit 1", (identifier, lesson)).fetchone()
            if not row or row["verdict"] != "wrong":
                return
            base.execute("update tries set verdict = 'right' where id = ?", (row["id"],))
            if row["first"]:
                told = base.execute("select data from lessons where id = ?", (lesson,)).fetchone()
                for one in filter(None, (identifier, (json.loads(told["data"]).get("instead") or {}).get(identifier) if told else None)):
                    self.recount(base, one)

    @staticmethod
    def recount(base, identifier):
        """A card out of all the tries it has seen: those of its task, and those of tasks that were shown in its place."""
        stood = {(row["id"], other) for row in base.execute("select id, data from lessons") for other, was in (json.loads(row["data"]).get("instead") or {}).items() if was == identifier}
        card, step = None, base.execute("select step from tasks where id = ?", (identifier,)).fetchone()
        for one in base.execute("select * from tries where first = 1 order by at, id"):
            grade = graded(one["verdict"], one["help"], one["sure"])
            if (one["task"] == identifier or (one["lesson"], one["task"]) in stood) and not (card and day_of(card["last"]) == day_of(one["at"]) and grade > 1):
                card = review(card, grade, one["at"])
        if card and step:
            base.execute("insert or replace into cards (task, step, due, last, stability, difficulty, reps, lapses) values (?, ?, ?, ?, ?, ?, ?, ?)",
                         (identifier, step["step"], card["due"], card["last"], card["stability"], card["difficulty"], card["reps"], card["lapses"]))

    def reconsider(self):
        """What an earlier version took for a mistake and the program knows better by now."""
        with self.open() as base:
            rows = [dict(row) for row in base.execute("select tries.*, tasks.data from tries join tasks on tasks.id = tries.task where verdict = 'wrong' and lesson not like 'p%'")]
            for row in rows:
                task, typed = json.loads(row["data"]), row["typed"]
                if task["kind"] in {"gaps", "build"}:
                    try:
                        typed = json.loads(typed)
                    except ValueError:
                        continue
                if task["kind"] in FREE and judge(task, typed) == "right":
                    base.execute("update tries set verdict = 'right' where id = ?", (row["id"],))
                    if row["first"]:
                        self.recount(base, row["task"])

    def rewrite(self, task):
        """The task itself as it is now; what was done with it stays."""
        with self.open() as base:
            base.execute("update tasks set data = ? where id = ?", (json.dumps(task, ensure_ascii=False), task["id"]))

    def due(self, now) -> list[str]:
        """What comes back today, the forgotten first."""
        with self.open() as base:
            rows = base.execute("select c.task from cards c join tasks t on t.id = c.task where c.due <= ? and t.state = 'ready' order by c.lapses desc, c.due, c.task", (dawn(now) + 1,)).fetchall()
        return [row["task"] for row in rows]

    def tries(self, since=0.0) -> list[dict]:
        """What was tried in the lessons. The answers of a check are told apart (its id begins with "p"): it goes on to where
        nothing is known any more, and says nothing of how the lessons go."""
        with self.open() as base:
            return [dict(row) for row in base.execute("select * from tries where at >= ? and lesson not like 'p%' order by at, id", (since,))]

    def checks(self) -> list[dict]:
        with self.open() as base:
            return [dict(row) for row in base.execute("select * from tries where lesson like 'p%' order by at, id")]

    def missed_in_check(self, step) -> list[dict]:
        """What the learner wrote there, in which task, and what was right: the lesson on that step begins from it."""
        def told(task, parts):
            """Gaps go by their numbers: a program may have semicolons of its own."""
            return ", ".join(f"{at}: {one or '(nothing)'}" for at, one in enumerate(parts, 1)) if task["kind"] == "gaps" else said({**task, "answer" if task["kind"] == "pick" else "items": parts})

        def written(task, typed):
            try:
                parts = json.loads(typed) if task["kind"] in {"gaps", "build", "order", "pick"} else None
            except ValueError:
                parts = None
            return told(task, parts) if isinstance(parts, list) else typed
        rows = [(one["typed"], self.task(one["task"])) for one in self.checks() if one["step"] == step and one["verdict"] == "wrong" and one["typed"]]
        return [{"typed": written(task, typed), "text": task["text"], "check": True, "answer": told(task, [row[0] for row in task["gaps"]]) if task["kind"] == "gaps" else said(task)} for typed, task in rows if task]

    # What a check has shown ----------------------------------------------------------------------------------
    def marks(self) -> dict[str, dict]:
        """What is held of a step beside its tries: {"how", "at", "check"}. "shown": proved in a check; "likely": something
        harder was done, or the learner says that it is known; "part": it is, in part; "back": it had been learned and was
        forgotten, or it is to begin anew. Tries before "at" do not count any more."""
        with self.open() as base:
            rows = {row["name"]: json.loads(row["data"]) for row in base.execute("select name, data from kept where name = 'marks' or name like 'known:%'")}
        out = rows.pop("marks", None) or {}
        return {**out, **{name.partition(":")[2]: {"how": "likely", "at": 0.0 if at is True else float(at)} for name, at in rows.items() if at}}

    def knows(self, step, on, now):
        """The learner says that a step is known already, or takes that back, whatever was said of it before."""
        self.keep("marks", {one: mark for one, mark in (self.kept("marks") or {}).items() if one != step})
        self.keep("known:" + step, now if on else False)

    def settle(self, course, check, groups, now):
        """A check put into effect. check: {"id", "answers"}; groups: step -> its group (study_probe.Look.groups), with what
        the learner changed in them. One thing of each step that was proved comes back in a week."""
        met, marks = {one["step"] for one in self.tries()}, {one: mark for one, mark in (self.kept("marks") or {}).items() if groups.get(one, "held") == "held"}
        for one, group in groups.items():
            how = {"yes": "shown", "likely": "likely", "part": "part", "gone": "back"}.get(group, "back" if group == "new" and one in met else "")
            if how:
                marks[one] = {"how": how, "at": now, "check": check["id"]}
        rows = [(row, task) for row in check["answers"] if (task := self.task(row["task"]))]
        proved = {row["step"]: task for row, task in rows if groups.get(row["step"]) == "yes" and row["verdict"] == "right"}
        for row, task in rows:
            more = {"lesson": check["id"], "typed": row.get("typed", ""), "verdict": row["verdict"], "sure": row.get("sure", True), "seconds": row.get("seconds", 0), "now": row["at"]}
            if groups.get(row["step"]) in {"held", "gone"}:  # learned here: it moves what was due as an answer in a lesson does
                self.tried(task, **more, stands_for=self.first_due(row["step"]))
            else:
                self.tried(task, **more, card=proved.get(row["step"]) is task)
        with self.open() as base:
            base.executemany("delete from kept where name = ?", [("known:" + one,) for one, group in groups.items() if group != "held"])
            for task in proved.values():
                base.execute("update cards set stability = ?, due = ? where task = ?", (float(AGAIN), dawn(now, AGAIN), task["id"]))
        self.keep("marks", marks)

    def first_due(self, step) -> str:
        with self.open() as base:
            row = base.execute("select c.task from cards c join tasks t on t.id = c.task where c.step = ? and t.state = 'ready' order by c.due, c.task", (step,)).fetchone()
        return row["task"] if row else ""

    def remembered(self, course, now) -> dict[str, float]:
        """The steps learned in this course, each with the chance that it still holds, as its cards tell."""
        states, cards = self.states(course, now), {}
        with self.open() as base:
            for row in base.execute("select step, last, stability from cards"):
                cards.setdefault(row["step"], []).append((1 + FACTOR * max(0.0, now - row["last"]) / DAY / max(.1, row["stability"])) ** DECAY)
        return {one: sum(cards.get(one) or [.5]) / len(cards.get(one) or [.5]) * {"begun": .7, "shaky": .5}.get(row["state"], 1) for one, row in states.items() if row["state"] not in {"new", "likely"}}

    def clear(self):
        """The plan was drawn anew: its steps have the names of the old ones and are others. Nothing made or marked for those
        may pass to them; what was spent stays."""
        with self.open() as base:
            for name in ("tasks", "cards", "tries", "lessons"):
                base.execute(f"delete from {name}")
            base.execute("delete from kept where name not in ('spent', 'models')")

    # What is known -----------------------------------------------------------------------------------------
    def states(self, course, now) -> dict:
        """new, begun, shaky, likely (taken for known, and not asked about yet), holds (right on two days, by two tasks, without
        help, or proved in a check), firm (and once more a week later)."""
        rows, coming, marks, checks = {}, {}, self.marks(), self.checks()
        for one in self.tries():
            rows.setdefault(one["step"], []).append(one)
        for one in checks:  # of what was learned here, an answer in a check is as good as one in a lesson
            if (rows.get(one["step"]) or [one])[0]["at"] < one["at"] or marks.get(one["step"], {"at": one["at"]})["at"] < one["at"]:
                rows.setdefault(one["step"], []).append(one)
        with self.open() as base:
            for row in base.execute("select step, min(due) as due from cards group by step"):
                coming[row["step"]] = row["due"]
            chosen = {row["id"] for row in base.execute("select id, kind from tasks") if row["kind"] in GUESSED}
        out = {}
        for step in course["steps"]:
            mark, told = self.since(marks.get(step["id"]), sorted((one for one in rows.get(step["id"], []) if one["first"]), key=lambda one: (one["at"], one["id"])))
            how = mark["how"] if mark else ""
            proofs = [one for one in checks if one["step"] == step["id"] and one["lesson"] == mark.get("check") and one["verdict"] == "right"] if how == "shown" else []
            # Right by a guess is not known: where the answer is picked from a few, "I think so" proves nothing.
            good = [*proofs, *(one for one in told if one["verdict"] in {"right", "said"} and not one["help"] and (one["sure"] or one["task"] not in chosen))]
            last = told[-3:]
            state = "new" if not told else "begun"
            if len({one["day"] for one in good}) >= 2 and len({one["task"] for one in good}) >= (1 if step["kind"] == "remember" else 2):
                state = "firm" if good[-1]["at"] - good[0]["at"] >= 6.5 * DAY else "holds"
            if sum(one["verdict"] in {"wrong", "opened"} for one in last) >= 2 and state != "begun":
                state = "shaky"
            if how in {"shown", "likely"} and state in {"new", "begun"}:
                state = "holds" if good else "likely"
            out[step["id"]] = {"state": state, "tries": len(told), "right": len(good) - len(proofs), "next": coming.get(step["id"], 0.0), "self": bool(good) and all(one["verdict"] == "said" for one in good),
                               **({"part": True} if how == "part" and state == "new" else {}), **({"checked": [len(proofs)] * 2} if proofs else {})}
        return out

    @staticmethod
    def since(mark, told) -> tuple[dict | None, list[dict]]:
        """The mark of a step as long as the answers do not speak against it, with the tries that count. What was not known
        after all goes back into the plan and begins anew: at the first wrong answer where nothing had been right yet, at the
        second one otherwise."""
        if not mark:
            return None, told
        told = [one for one in told if one["at"] > mark["at"]]
        if mark["how"] in {"shown", "likely"}:
            wrong = [one for one in told if one["verdict"] in {"wrong", "opened"}]
            most = 2 if mark["how"] == "shown" or wrong and any(one["verdict"] in {"right", "said"} for one in told[:told.index(wrong[0])]) else 1
            if len(wrong) >= most:
                last = wrong[most - 1]
                return None, [one for one in told if one["at"] > last["at"] and one["lesson"] != last["lesson"]]
        return mark, told

    # A lesson ----------------------------------------------------------------------------------------------
    def tempo(self) -> float:
        """How long the learner takes beside what a task takes usually: that is what a lesson's minutes are worth to them."""
        with self.open() as base:
            rows = base.execute("select kind, seconds from tries join tasks on tasks.id = tries.task where first = 1 and seconds between 2 and 900 order by at desc limit 40").fetchall()
        told = sorted(row["seconds"] / 60 / MINUTES[row["kind"]] for row in rows if row["kind"] in MINUTES)
        return min(2.0, max(0.25, told[len(told) // 2])) if len(told) >= 6 else 0.6

    def plan(self, course, minutes, now, chosen="", parts=0, most_new=MOST_NEW, quick=False) -> dict:
        """What the next lesson is to be made of, and how many tasks it still lacks: {"recall", "parts": [{"step", "fresh",
        "practice"}], "proofs", "mixed", "missing", "debt"}; "step", "fresh" and "practice" are those of the first part.
        Repeating comes first; a large debt is shared out over days, with nothing new. "proofs": steps taken for known that
        are asked about now, each by one task. chosen: the step the learner picked for this lesson themselves; parts: no more
        new steps than that, else as many as the minutes hold; most_new: nor more tasks for one; quick: somebody waits, and
        nothing is composed only to prove."""
        states, due, speed = self.states(course, now), self.due(now), self.tempo()
        tasks = {identifier: self.task(identifier) for identifier in due}
        cost = lambda task: MINUTES[task["kind"]] * speed  # noqa: E731
        debt = sum(cost(task) for task in tasks.values())
        slow = (self.kept("tempo") or {}).get("slow") and (self.kept("last_new") or "") == day_of(now - DAY)
        depths, whole = self.depths(course), course.get("depth") or "usual"
        order = [step for step in course["steps"] if step["id"] in (self.kept("focus") or [])] + course["steps"]
        started = {identifier for identifier, row in states.items() if row["state"] != "new"}
        step = chosen if chosen in states else "" if debt > minutes * 0.6 or slow else next((one["id"] for one in order if states[one["id"]]["state"] == "new" and set(one["needs"]) <= started), "")
        room, recall = minutes * (0.4 if step else 0.75), []
        for identifier in due:
            if recall and room < cost(tasks[identifier]) or len(recall) == MOST_AGAIN:
                break
            recall.append(identifier)
            room -= cost(tasks[identifier])
        usual = {one["id"]: speed * sum(MINUTES[way] for way in ways(one, course)) / len(ways(one, course)) for one in course["steps"]}
        likely = [one["id"] for one in course["steps"] if states[one["id"]]["state"] == "likely" and one["id"] != step]
        proofs = [one for one in sorted(likely, key=lambda one: not self.unseen(one)) if not quick or self.unseen(one)][:PROOFS]
        left, plans = minutes - sum(cost(tasks[identifier]) for identifier in recall) - sum(usual[one] for one in proofs), []
        most, following = parts or max(1, round((1 if minutes <= 12 else 2 if minutes <= 35 else 3) / ROOM[whole] - 0.1)), step
        while following and len(plans) < most and (not plans or left >= IDEA[depths[following]] + 4 * usual[following]):
            fresh_, idea = states[following]["state"] == "new", IDEA[depths[following]]
            limit = tasks_for(depths[following], most_new)
            count = min(PARTLY[depths[following]] if states[following].get("part") else limit, limit, max(3, round((left - (idea if fresh_ else 0)) / usual[following] * 0.9)))
            plans.append({"step": following, "fresh": fresh_, "practice": count})
            left -= count * usual[following] + (idea if fresh_ else 0)
            started.add(following)
            following = next((one["id"] for one in order if states[one["id"]]["state"] == "new" and one["id"] not in {row["step"] for row in plans} and set(one["needs"]) <= started), "")
        taught = {row["step"] for row in plans}
        # Something older in between, so that the way has to be chosen each time and not only followed.
        weak = sorted((one["id"] for one in course["steps"] if states[one["id"]]["state"] in {"begun", "shaky", "holds"} and states[one["id"]]["tries"] and one["id"] not in taught), key=lambda one: {"shaky": 0, "begun": 1}.get(states[one]["state"], 2))
        mixed = [task["id"] for one in weak for task in self.unseen(one)[:1]][:4 if not step else min(4, max(2, int(left / speed))) if minutes > 10 else 0]
        # What the learner asked for with a note of their own comes first.
        noted = [task["id"] for task in self.unseen() if task.get("note")][:NOTED]
        mixed = [*noted, *(one for one in mixed if one not in noted)]
        missing = {row["step"]: row["practice"] - have for row in plans if (have := len(self.unseen(row["step"]))) < row["practice"]}
        # What was missed is to come back in another form, not word for word.
        for one in dict.fromkeys(tasks[identifier]["step"] for identifier in recall if (self.card(identifier) or {}).get("reps", 0) and self.missed(identifier)):
            if not self.unseen(one):
                missing[one] = missing.get(one, 0) + 2
        for one in proofs:
            if not self.unseen(one):
                missing[one] = missing.get(one, 0) + 1
        if not step and not recall and not mixed and not proofs and weak:
            missing[weak[0]] = 4
        return {"recall": recall, "parts": plans, **(plans[0] if plans else {"step": "", "fresh": False, "practice": 0}), "proofs": proofs, "mixed": mixed, "missing": missing, "debt": len(due), "minutes": minutes}

    def missed(self, identifier) -> bool:
        with self.open() as base:
            row = base.execute("select verdict from tries where task = ? and first = 1 order by at desc limit 1", (identifier,)).fetchone()
        return bool(row) and row["verdict"] in {"wrong", "opened"}

    # How deep a step is gone into ----------------------------------------------------------------------------
    def depths(self, course) -> dict[str, str]:
        """step -> its depth: the one the learner chose for this very step, else that of the course."""
        own, whole = self.kept("depths") or {}, course.get("depth") or "usual"
        return {step["id"]: own.get(step["id"], whole) for step in course["steps"]}

    def idea(self, step, depth="") -> dict | None:
        """How a step was explained last; or at that depth, if it ever was."""
        last = self.kept("idea:" + step)
        if not depth or last and (last.get("depth") or "usual") == depth:
            return last
        return (self.kept("ideas:" + step) or {}).get(depth)

    def keep_idea(self, step, idea, anew=False):
        """The explanation the lesson shows from now on. The one before it stays, for whoever goes back to that depth; not when
        all of them were asked for anew."""
        last, others = self.kept("idea:" + step), {} if anew else self.kept("ideas:" + step) or {}
        if last and not anew:
            others[last.get("depth") or "usual"] = last
        self.keep("ideas:" + step, others)
        self.keep("idea:" + step, idea)

    def lesson(self, course, plan, now) -> dict | None:
        """The lesson itself, out of tasks that are there. None when there is nothing to show."""
        taken, instead, recall, parts = set(), {}, [], []

        def another(step):
            return next((task["id"] for task in self.unseen(step) if task["id"] not in taken), None)
        for part in plan["parts"]:
            new = [task["id"] for task in self.fit(course, part["step"])][:part["practice"]]
            if len(new) >= min(2, part["practice"]):
                parts.append((part, new))
                taken.update(new)
        for identifier in plan["recall"]:
            task = self.task(identifier)
            other = another(task["step"]) if self.missed(identifier) else None
            if other:
                instead[other] = identifier
            recall.append(other or identifier)
            taken.add(recall[-1])
        mixed = [identifier for identifier in dict.fromkeys([*filter(None, map(another, plan["proofs"])), *plan["mixed"]]) if identifier not in taken]
        if plan["parts"] and not parts and not recall and not plan["mixed"]:
            return None  # a question or two about what is known already make no lesson when nothing came out for the new step
        stages = [{"kind": "recall", "tasks": recall}] if recall else []
        for number, (part, new) in enumerate(parts):
            stages += [{"kind": "new", "step": part["step"]}] if part["fresh"] else []
            # The older ones go in between, never first and never two in a row.
            for at, identifier in enumerate(mixed[number::len(parts)], 1):
                new.insert(min(len(new), at * 3 - 1), identifier)
            stages.append({"kind": "practice", "step": part["step"], "tasks": new})
        if mixed and not parts:
            stages.append({"kind": "practice", "step": "", "tasks": mixed})
        if not stages:
            return None
        return {"id": fresh("l"), "minutes": plan["minutes"], "takes": self.takes(course, stages), "made": now, "began": 0.0, "spent": 0.0, "at": {"stage": 0, "task": 0}, "done": {}, "instead": instead, "stages": [*stages, {"kind": "result"}]}

    def fit(self, course, step) -> list[dict]:
        """The tasks on a step nobody has seen; those that only another depth asks for come last."""
        kinds = ways(next(one for one in course["steps"] if one["id"] == step), course, self.depths(course)[step])
        return sorted(self.unseen(step), key=lambda task: task["kind"] not in kinds)

    def takes(self, course, stages) -> int:
        """The minutes of a lesson, at this learner's pace."""
        kinds, depths = [self.task(identifier)["kind"] for stage in stages for identifier in stage.get("tasks", ())], self.depths(course)
        return max(1, round(self.tempo() * sum(MINUTES[kind] for kind in kinds) + sum(IDEA[depths.get(stage["step"], "usual")] for stage in stages if stage["kind"] == "new")))

    def save_lesson(self, lesson, state):
        with self.open() as base:
            base.execute("insert or replace into lessons (id, data, state, made, ended) values (?, ?, ?, ?, ?)",
                         (lesson["id"], json.dumps(lesson, ensure_ascii=False), state, lesson["made"], lesson.get("ended") or 0.0))

    def open_lesson(self) -> dict | None:
        """The lesson that is ready or that was left in the middle."""
        with self.open() as base:
            row = base.execute("select data, state from lessons where state in ('going', 'ready') order by state, made desc limit 1").fetchone()
        return {**json.loads(row["data"]), "state": row["state"]} if row else None

    def lessons(self) -> list[dict]:
        with self.open() as base:
            return [json.loads(row["data"]) for row in base.execute("select data from lessons where state = 'done' order by ended")]

    # What the learner sees -------------------------------------------------------------------------------------
    def week(self, now) -> list[dict]:
        """Monday to Sunday: on which days there was a lesson. A day left out burns nothing."""
        today = date.fromisoformat(day_of(now))
        first = today - timedelta(days=today.weekday())
        on = {one["day"] for one in self.tries(now - 8 * DAY)}
        days = [first + timedelta(days=shift) for shift in range(7)]
        return [{"date": day.isoformat(), "on": day.isoformat() in on, "today": day == today, "ahead": day > today} for day in days]

    def mistakes(self, course, now) -> list[dict]:
        """What was mixed up, by step: how often in the first week it happened, how often in the last one."""
        states, found, told = self.states(course, now), [], [one for one in self.tries() if one["first"] and one["verdict"] in {"wrong", "opened"}]
        for step in course["steps"]:
            wrong = [one for one in told if one["step"] == step["id"]]
            if not wrong:
                continue
            task, state = self.task(wrong[-1]["task"]), states[step["id"]]
            found.append({"step": step["id"], "title": step["title"], "typed": wrong[-1]["typed"][:120], "answer": said(task)[:160] if task else "", "text": task["text"][:300] if task else "", "count": len(wrong),
                          "was": sum(one["at"] < wrong[0]["at"] + 7 * DAY for one in wrong), "now": sum(one["at"] > now - 7 * DAY for one in wrong), "sure": sum(one["sure"] for one in wrong),
                          "closed": state["state"] in {"holds", "firm"}, "next": state["next"], "at": wrong[-1]["at"]})
        return sorted(found, key=lambda row: (row["closed"], -row["now"], -row["at"]))

    # What the numbers offer to change ------------------------------------------------------------------------------
    def counted(self, model, made, kept):
        """Of so many tasks of a model, so many passed the check: that, and no list of good and bad models, is what it is worth here."""
        told = self.kept("models") or {}
        row = told.setdefault(str(model)[:200], {"made": 0, "kept": 0})
        row["made"], row["kept"] = row["made"] + made, row["kept"] + kept
        self.keep("models", told)

    def offers(self, course, now) -> list[dict]:
        states, recent, out = self.states(course, now), [one for one in self.tries(now - 7 * DAY) if one["first"]], []
        hidden = self.kept("turned_down") or {}

        def offer(kind, step="", count=0, **values):
            identifier = f"{kind}:{step}"
            if now - hidden.get(identifier, 0) > HIDDEN * DAY:
                title = next((one["title"] for one in course["steps"] if one["id"] == step), "")
                out.append({"id": identifier, "kind": kind, "step": step, "title": title, "count": count, "values": values})
        wrong = {}
        for one in recent:
            if one["verdict"] in {"wrong", "opened"}:
                wrong[one["step"]] = wrong.get(one["step"], 0) + 1
        for step in sorted(course["steps"], key=lambda one: -wrong.get(one["id"], 0)):
            count = wrong.get(step["id"], 0)
            if count >= 4 and states[step["id"]]["state"] not in {"holds", "firm"}:
                offer("split", step["id"], count)
                if base := next((one for one in step["needs"] if states[one]["state"] not in {"holds", "firm"} and one not in (self.kept("focus") or [])), ""):
                    offer("back", base, count)
        if len(self.due(now)) > 30:
            offer("slower", count=len(self.due(now)))
        if len(recent) >= 20 and sum(one["verdict"] == "right" and not one["help"] for one in recent) >= 0.95 * len(recent):
            offer("harder", count=len(recent))
        for model, row in (self.kept("models") or {}).items():
            if row["made"] >= 10 and row["kept"] * 2 < row["made"]:
                offer("model", model=model, kept=row["kept"], made=row["made"])
        return out[:3] if not any(one["kind"] == "model" for one in out[3:]) else [*out[:2], next(one for one in out if one["kind"] == "model")]

    def answer_offer(self, identifier, yes, now):
        """Turned down it stays away for a week; what a yes does is the hub's work."""
        self.keep("turned_down", {**(self.kept("turned_down") or {}), identifier: now})


def pace(course, states, now) -> dict | None:
    """Whether the way fits into the days that are left."""
    if not course["until"]:
        return None
    days = (date.fromisoformat(course["until"]) - date.fromisoformat(day_of(now))).days
    left = sum(states[step["id"]]["state"] not in {"likely", "holds", "firm"} for step in course["steps"])
    lessons = max(0, days) * course["days"] // 7
    return {"days": days, "left": left, "lessons": lessons, "fits": left * ROOM[course.get("depth") or "usual"] <= lessons * 0.8}


# A file for another person ---------------------------------------------------------------------------------------------------
def shared(course, progress) -> dict:
    """The map and the tasks. Not the learner's: no tries, no models and connections, no word of their own books."""
    own = {"id", "models", "ahead", "asked", "given", "made", "state", "foreign", "wishes"}
    with progress.open() as base:
        tasks = [json.loads(row["data"]) for row in base.execute("select data from tasks where state = 'ready' order by step, made")]
    ideas = {step["id"]: {key: value for key, value in idea.items() if key not in {"source", "model"}} for step in course["steps"] if (idea := progress.kept("idea:" + step["id"]))}
    return {"format": FORMAT, "version": VERSION, "course": {key: value for key, value in course.items() if key not in own},
            "tasks": [{key: value for key, value in task.items() if key not in {"id", "source", "checked", "rules"}} for task in tasks[:2000] if not task.get("note")], "ideas": ideas}


def arrived(data) -> tuple[dict, list[dict]]:
    """Another person's file as a course of one's own: nothing but what the two cleaners let through."""
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("course"), dict):
        raise Unfit("file")
    raw = data["course"]
    course = {**clean_course(raw, raw), "ahead": False}
    places, tasks = {str(old.get("id")): new["id"] for old, new in zip([row for row in raw["steps"] if isinstance(row, dict) and line(row.get("title"))], course["steps"])}, []
    for row in (data.get("tasks") if isinstance(data.get("tasks"), list) else [])[:2000]:
        try:
            task = clean_task({key: value for key, value in row.items() if key != "source"}, places[str(row.get("step"))], course)
            if task["kind"] != "number" or study_math.program(task["check"])[0] == "ok":
                tasks.append(task)
        except (Unfit, KeyError, AttributeError):
            continue
    return course, tasks
