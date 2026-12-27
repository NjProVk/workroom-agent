"""The learning mode at work (Settings -> Schedule, "Learning"): the courses, the models that prepare the lessons, and what
the page asks in one.

The course is run by code (services/study.py), models only draw the map, compose, solve blind and explain
(services/study_roles.py). A task reaches the learner after its form was looked at, the program counted it where it can, and
a model with a clean page came to the same answer without the key; what did not pass is kept with the reason, for the team's
page. Lessons are prepared on a thread, the next one while the learner is away; the chats go first at a server that
answers one at a time.

    <data>/study/<course>/            course.json, progress.sqlite3
    <data>/library/<folder's key>/    the learner's own books of the course: the project library of that folder
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QFileDialog

from agent_sim.core import folders
from .services import connections, external_models, kept_file, library, strong_model, study, study_probe, study_roles as roles
from .services.research import quote_found
from .services.settings import atomic_json
from .services.study import Unfit
from .services.wrong import Wrong, said
from .study_probe_hub import ProbeDesk

ROLES = ("map", "compose", "check", "teach")
THINKS = {"map": "high", "compose": "high", "check": "high", "teach": "off"}
WAIT = 900  # seconds for one answer of a model that thinks
ROUNDS = 4  # times the composer is asked for what is still missing
SPARE = 2
AT_ONCE = 4  # tasks solved blind side by side in a cloud
THROWN = 60  # of what did not pass, how many are kept to be shown
NOTES, NOTE = 300, 1000  # how many notes a course keeps, and how long one is
QUIET = 45  # seconds without a chat at work before a lesson is prepared ahead
GONE = 30  # days a deleted course stays in the trash
PLAIN_COURSE = re.compile(r"c[0-9a-f]{12}")


class Trouble(ValueError):
    """The preparing cannot go on. key: why, for the page to say (studyTrouble_<key>) and to offer what helps."""

    def __init__(self, key, detail=""):
        super().__init__(f"{key} {detail}".strip())
        self.key, self.detail = key, str(detail)[:300]


class Stopped(Exception):
    pass


class StudyHub(QObject):
    came = Signal(object)

    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.folder = Path(bridge.settings.directory) / "study"
        self.lock = threading.RLock()
        self.courses, self.progresses = {}, {}
        self.held = set()  # files of courses that another program did not let be read
        self.probe = ProbeDesk(self)
        self.line = deque()        # what is to be prepared: {"kind": "map" | "lesson" | "notes" | "probe", "course", …}
        self.job = None            # what is being prepared, for the page
        self.troubles = {}         # course -> {"key", "detail"}: why the last preparing ended
        self.worker, self.threads = None, set()
        self.stop, self.closing = threading.Event(), threading.Event()
        self.told_at = 0.0
        self.came.connect(lambda back: back())

    # Courses on the disk -------------------------------------------------------------------------------------
    @property
    def values(self):
        return self.bridge.settings.values

    def enabled(self) -> bool:
        return bool(self.values.get("study"))

    def load(self):
        """All there are, read once. A damaged file is left where it lies and does not take the others along; one that another
        program holds is looked at again the next time."""
        with self.lock:
            if self.courses and not self.held or not self.folder.is_dir():
                return self.courses
            again, self.held = self.held, set()
            for left in [path for path in self.folder.glob("c*") if path.is_dir() and time.time() - path.stat().st_mtime > study.DAY and not any(path.iterdir())]:
                left.rmdir()
            for path in sorted(again or self.folder.glob("c*/course.json")):
                try:
                    course = json.loads(kept_file.text(path, 0 if again else 1))
                    if PLAIN_COURSE.fullmatch(course["id"]) and course["id"] == path.parent.name and course["steps"]:
                        self.courses[course["id"]] = course
                except kept_file.Held:
                    self.held.add(path)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
            return self.courses

    def course(self, identifier) -> dict:
        found = self.load().get(str(identifier or ""))
        if found is None:
            raise Wrong("There is no such course", "studyNoCourse")
        return found

    def save(self, course):
        with self.lock:
            self.load()
            self.courses[course["id"]] = course
            (self.folder / course["id"]).mkdir(parents=True, exist_ok=True)
            atomic_json(self.folder / course["id"] / "course.json", course)

    def progress(self, course) -> study.Progress:
        with self.lock:
            if course["id"] not in self.progresses:
                self.progresses[course["id"]] = study.Progress(self.folder / course["id"])
                self.progresses[course["id"]].reconsider()
                self.progresses[course["id"]].tidy(course)
            return self.progresses[course["id"]]

    def books(self, course) -> library.Shelf | None:
        """The learner's own books. They are a bonus: without the library a course goes on as it would without them."""
        try:
            return self.bridge.library.shelf(str(self.folder / course["id"])) if self.bridge.library.enabled() else None
        except ValueError:
            return None

    def passages(self, course, query, limit=5) -> list[dict]:
        shelf = self.books(course)
        if shelf is None or not any(row["status"] == "ready" for row in shelf.docs()):
            return []
        rows = self.bridge.library.search(str(self.folder / course["id"]), query[:500], limit)
        return [{"name": row["name"], "page": row["page"], "text": row["text"]} for row in rows]

    # Models -------------------------------------------------------------------------------------------------------
    def model(self, course, role) -> tuple[dict, str]:
        """(the model of a role with its address, that address's key): the one chosen for the course, else the app's own."""
        chosen = (course.get("models") or {}).get(role) or (course.get("models") or {}).get("all") or {}
        profile, key = self.bridge.watchers.steps.model({"model": chosen.get("model") or "", "connection": chosen.get("connection") or ""})
        if profile is None:
            raise Trouble("connection", chosen.get("model"))
        if not profile.get("model") or not profile.get("host"):
            raise Trouble("noModel")
        return {**profile, "reasoning": chosen.get("reasoning") or THINKS[role], "told": bool(chosen.get("reasoning"))}, key

    def team(self, course) -> list[dict]:
        rows = []
        for role in ROLES:
            chosen = (course.get("models") or {}).get(role) or (course.get("models") or {}).get("all") or {}
            try:
                profile, _key = self.model(course, role)
                named = {"model": profile["model"], "own": bool(self.bridge.lock_desk.own({"ollama_host": profile["host"], "model": profile["model"]}))}
            except Trouble as trouble:
                named = {"model": chosen.get("model") or "", "trouble": trouble.key}
            row = connections.find(self.values, chosen.get("connection")) if chosen.get("connection") else None
            rows.append({"role": role, "chosen": bool(chosen.get("model")), "connection": row["name"] if row else "", **named})
        return rows

    def turn(self, profile, provider, ahead):
        """This request's turn at a server that answers one at a time; what is prepared ahead lets the chats go first."""
        from .engine.model_gate import Gate
        from .engine.worker import one_at_a_time
        while ahead and self.chats_at_work():
            if self.stop.wait(1):
                raise Stopped
        if not one_at_a_time(self.values, provider):
            return lambda: None
        server = hashlib.sha256(str(profile["host"]).rstrip("/").encode()).hexdigest()[:10]
        return Gate(Path(self.bridge.settings.directory) / f"model-request-{server}.lock").acquire()

    def chats_at_work(self) -> bool:
        try:
            return any(row.get("status") in {"starting", "running", "waiting"} for row in list(self.bridge.sessions.values()))
        except RuntimeError:  # one was added at this very moment
            return True

    def ask(self, course, role, messages, *, ahead=False, spent=None, thinks="") -> dict:
        """{"text", "cut", "model"} of a role's model. What is asked goes the way everything of the app's goes out: through
        the locks, in the server's turn, with that connection's own key."""
        import httpx
        from .services.goals import strip_thinking
        profile, key = self.model(course, role)
        if thinks and not profile.pop("told", None):  # what the learner chose for the role goes first
            profile["reasoning"] = thinks
        way, place = self.bridge.help.exit, {"id": "", "project": ""}
        if closed := way.closed(place, profile):
            raise Trouble("closed", closed)
        messages = [{**row, "content": way.clean(place, profile, row["content"])} for row in messages]
        provider = external_models.provider_of(profile, key)
        body = {"model": profile["model"], "stream": True, "messages": messages, **external_models.extra_body(provider, profile["reasoning"], external_models.openrouter_routing(profile))}
        for attempt in range(4):
            if self.stop.is_set() and ahead is not None:
                raise Stopped
            release = self.turn(profile, provider, ahead)
            try:
                response = external_models.ask(profile, key, body, httpx.Timeout(WAIT, connect=20), stop=self.going if ahead is not None else None)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.InvalidURL) as exc:
                raise Trouble("offline", profile["host"]) from exc
            except httpx.HTTPError as exc:
                if attempt < 2:
                    continue
                raise Trouble("silent", type(exc).__name__) from exc
            finally:
                release()
            if response.status_code == 429 or response.status_code >= 500 and attempt < 2:
                wait = re.fullmatch(r"\d{1,3}", response.headers.get("retry-after", "").strip())
                if attempt < 3:
                    if self.closing.wait(min(60, int(wait[0]) if wait else 4 * 2 ** attempt)):
                        raise Stopped
                    continue
            break
        if response.status_code != 200:
            raise Trouble({401: "key", 403: "key", 402: "money", 404: "model", 429: "busy"}.get(response.status_code, "refused"), f"HTTP {response.status_code}: {response.text[:200]}")
        try:
            data = response.json()
            choice = data["choices"][0]
            text = strip_thinking((choice.get("message") or {}).get("content"))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise Trouble("refused", "the server's answer is not the JSON it should be") from exc
        self.count(course, profile, data.get("usage") if isinstance(data.get("usage"), dict) else {}, spent)
        return {"text": text or "", "cut": choice.get("finish_reason") == "length", "model": profile["model"]}

    def count(self, course, profile, usage, spent=None):
        read, written, paid = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0), usage.get("cost")
        if not isinstance(paid, (int, float)) or isinstance(paid, bool):
            paid = strong_model.cost(strong_model.price(profile), read, written) or 0
        with self.lock:
            progress = self.progress(course) if course["id"] in self.courses else None
            for book in filter(lambda one: one is not None, (spent, progress and (progress.kept("spent") or {}))):
                book.update(read=book.get("read", 0) + read, written=book.get("written", 0) + written, cost=round(book.get("cost", 0) + float(paid), 6))
                if progress and book is not spent:
                    progress.keep("spent", book)

    # Preparing ------------------------------------------------------------------------------------------------------
    def put(self, **work):
        """Something to prepare: once in the line, whoever asks for it."""
        with self.lock:
            # A check and a lesson are two works, and a check waits for no lesson; more tasks for the lesson that is going on are a work beside both.
            other = lambda one: one["kind"] != work["kind"] and bool({"probe", "depth"} & {one["kind"], work["kind"]})  # noqa: E731
            same = [one for one in self.line if one["course"] == work["course"] and not (other(one) and "depth" in {one["kind"], work["kind"]})]
            if same and other(same[0]):
                self.line[self.line.index(same[0])] = work
            elif same:
                same[0].update(work, ahead=same[0].get("ahead", False) and work.get("ahead", False))
            elif not (self.job and self.job["course"] == work["course"]) or self.job.get("over") or other(self.job):
                self.line.append(work)
            elif self.job.get("ahead") and not work.get("ahead"):
                self.job["ahead"] = False  # the learner has come: it does not wait for the chats any more
            self.troubles.pop(work["course"], None)
            if self.worker is None:
                self.stop.clear()
                self.worker = threading.Thread(target=self.work, daemon=True, name="study")
                self.worker.start()
        self.tell(work["course"], at_once=True)

    def work(self):
        while True:
            with self.lock:
                if not self.line or self.closing.is_set():
                    self.worker = self.job = None
                    break
                work = self.line.popleft()
                self.job = {"course": work["course"], "kind": work["kind"], "role": "", "step": "", "done": 0, "need": 0, "made": 0, "thrown": 0, "began": time.time(), "ahead": work.get("ahead", False)}
                self.stop.clear()
            trouble = None
            try:
                {"map": self.draw_map, "notes": self.practise, "probe": self.probe.prepare, "depth": self.deepen}.get(work["kind"], self.prepare)(work)
            except Stopped:
                trouble = None
            except Trouble as exc:
                trouble = {"key": exc.key, "detail": exc.detail}
            except Exception as exc:
                trouble = {"key": "failed", "detail": f"{type(exc).__name__}: {exc}"[:300]}
                print("Study: " + trouble["detail"])
            with self.lock:
                self.job = None
                if trouble and not (work.get("ahead") and trouble["key"] in {"offline", "busy", "silent"}):
                    self.troubles[work["course"]] = trouble
            self.tell(work["course"], at_once=True)

    def at(self, role, **more):
        """Who is at work now, and on what."""
        with self.lock:
            if self.job is not None:
                self.job.update(role=role, **more)
        self.tell(self.job["course"] if self.job else "")

    def going(self):
        if self.stop.is_set() or self.closing.is_set():
            raise Stopped

    def draw_map(self, work):
        """The map of a new course, or a new one instead of the one the learner did not like."""
        given, spent, identifier = work["given"], {}, work["course"]
        draft = {"id": identifier, "models": work.get("models") or {}, "language": given["language"]}
        self.read_books(draft)
        self.at("map")
        passages = self.passages(draft, given["goal"], 8)
        reason = None
        for _attempt in range(3):
            self.going()
            got = self.ask(draft, "map", thinks=self.depth(draft, "map"), messages=roles.ask_map(given, study.day_of(time.time()), passages, self.bridge.settings.text("studyStepCan")), spent=spent)
            try:
                course = roles.read_map(got["text"], given)
                break
            except Unfit as unfit:
                reason = unfit
        else:
            raise Trouble("map", reason.detail if reason else "")
        self.save({**course, "id": identifier, "models": draft["models"], "state": "plan", "given": given, "made": time.time()})
        progress = self.progress(self.courses[identifier])
        progress.clear()
        progress.keep("spent", {key: spent.get(key, 0) + (progress.kept("spent") or {}).get(key, 0) for key in ("read", "written", "cost")})
        if given["level"] == "probe":
            with self.lock:
                self.job.update(kind="probe", role="", step="", began=time.time())
                progress.keep("probe", self.probe.fresh(self.courses[identifier], progress))
            self.probe.go(self.courses[identifier])
            self.tell(identifier, at_once=True)
            self.probe.prepare(work)

    def read_books(self, course):
        """The map follows the learner's own books: it waits until they are read."""
        while (shelf := self.books(course)) is not None:
            left = [row for row in shelf.docs() if row["status"] not in {"ready", "failed"}]
            if not left:
                return
            self.at("books", step=left[0]["name"], done=round(100 * float(left[0].get("progress") or 0)), need=100)
            if self.stop.wait(1):
                raise Stopped

    def prepare(self, work):
        """The next lesson: what comes back, one new step with its explanation, tasks for it that passed the check."""
        course = self.course(work["course"])
        progress, now, ahead = self.progress(course), time.time(), work.get("ahead", False)
        if (progress.open_lesson() or {}).get("state") == "going" or not work.get("anew") and progress.open_lesson():
            return
        minutes = work.get("minutes") or course["minutes"]
        progress.weed(course)
        chosen, wish, left = work.get("step", ""), work.get("wish", ""), progress.open_lesson()
        if work.get("anew") and left and not work.get("same"):
            progress.put_aside([one for stage in left["stages"] for one in stage.get("tasks", ()) if one])
        if wish:  # what there is was made without it
            progress.put_aside([task["id"] for task in progress.unseen()])
        self.from_notes(course, progress, ahead)
        # The very first lesson is not kept waiting for more than one step, and one's own model, which takes the tasks one by
        # one and thinks over each, for more than a few of them. What is made ahead has the time. Of steps that are gone into
        # briefly one alone would make no lesson.
        waited = not ahead and not self.wide(course, "compose")
        few = 1 if course.get("depth") != "brief" else 2 if waited else 3
        plan = progress.plan(course, minutes, study.dawn(now, 1) + 1 if ahead and progress.lessons() and study.day_of(progress.lessons()[-1]["ended"]) == study.day_of(now) else now, chosen,
                             few if waited or not progress.lessons() else 0, 4 if waited else study.MOST_NEW, quick=waited)
        steps = {step["id"]: step for step in course["steps"]}
        with self.lock:
            if self.job:
                self.job.update(need=sum(plan["missing"].values()), own=not self.wide(course, "compose"))  # one's own model takes minutes
        told = [part["step"] for part in plan["parts"] if part["fresh"] and (wish or not self.fits(course, progress, part["step"]))]

        def work_out(identifier):
            if identifier in told:
                self.explain(course, progress, steps[identifier], ahead, wish)
            if identifier in plan["missing"]:
                self.compose(course, progress, steps[identifier], plan["missing"][identifier], ahead, wish=wish)
        self.side_by_side(course, work_out, dict.fromkeys([*told, *plan["missing"]]))
        lesson = progress.lesson(course, plan, now)
        if lesson is None:
            raise Trouble("nothing" if not plan["missing"] else "tasks")
        with self.lock:
            left = progress.open_lesson()
            if left and left["state"] == "ready":
                progress.save_lesson({key: value for key, value in left.items() if key != "state"}, "out")
            progress.save_lesson(lesson, "ready")

    # How deep a step is gone into ------------------------------------------------------------------------------------
    @staticmethod
    def fits(course, progress, step) -> bool:
        """Whether there is an explanation at the depth that is wanted. One that was written earlier becomes the present one."""
        idea = progress.idea(step, progress.depths(course)[step])
        if idea and idea != progress.idea(step):
            progress.keep_idea(step, idea)
        return bool(idea)

    def later_depth(self, args):
        """The step before the learner, briefly or thoroughly: the explanation at once, the tasks while it is read. The choice
        holds for this step alone; nothing changes when the Teacher has no answer."""
        course, step, depth = self.course(args.get("id")), str(args.get("step") or ""), args.get("depth")
        progress, steps = self.progress(course), {one["id"]: one for one in course["steps"]}
        if step not in steps or depth not in study.DEPTHS:
            raise ValueError("Unknown depth")

        def work():
            return progress.idea(step, depth) or self.explained(course, progress, steps[step], depth, guess=(progress.idea(step) or {}).get("before", ""))

        def finish(idea):
            with self.lock:
                progress.keep("depths", {**(progress.kept("depths") or {}), step: depth})
                progress.keep_idea(step, idea)
            if self.resize(course, progress, step):
                self.put(kind="depth", course=course["id"])
            return self.news(course["id"])
        return work, finish

    def resize(self, course, progress, step) -> int:
        """The open lesson gets as many tasks on a step as its depth wants, out of what is there. What was not tried yet and is
        too much stays for later lessons. How many are missing."""
        with self.lock:
            lesson = progress.open_lesson()
            stage = next((one for one in (lesson or {"stages": ()})["stages"] if one["kind"] == "practice" and one["step"] == step), None)
            if stage is None:
                return 0
            most, liked = study.tasks_for(progress.depths(course)[step]), [task["id"] for task in progress.fit(course, step)]
            theirs = [one for one in stage["tasks"] if (progress.task(one) or {}).get("step") == step]
            # Out go those that only another depth asks for, and then the last ones.
            spare = sorted((one for one in theirs if one not in lesson["done"]), key=lambda one: liked.index(one) if one in liked else -1, reverse=True)[:max(0, len(theirs) - most)]
            taken = {one for row in lesson["stages"] for one in row.get("tasks", ())}
            more = [one for one in liked if one not in taken][:max(0, most - len(theirs))]
            stage["tasks"] = [one for one in stage["tasks"] if one not in spare] + more
            progress.save_lesson({**{key: value for key, value in lesson.items() if key != "state"}, "takes": progress.takes(course, lesson["stages"])}, lesson["state"])
            return max(0, most - len(theirs) - len(more))

    def deepen(self, work):
        """More tasks for the lesson that is going on: for each of its steps whose depth was chosen in it, until none lacks any."""
        tried = set()
        while True:
            self.going()
            course = self.course(work["course"])
            progress, steps = self.progress(course), {step["id"]: step for step in course["steps"]}
            with self.lock:
                chosen, lesson = progress.kept("depths") or {}, progress.open_lesson()
                fresh = [stage["step"] for stage in (lesson or {"stages": ()})["stages"] if stage["kind"] == "new" and stage["step"] in chosen and stage["step"] in steps]
                step, lack = next(((one, lack) for one in fresh if (one, chosen[one]) not in tried and (lack := self.resize(course, progress, one))), ("", 0))
                if not lack:
                    self.job["over"] = True  # what is asked for from now on is a work of its own
                    return
                self.job.update(need=lack, done=0, step=steps[step]["title"], own=not self.wide(course, "compose"))
            tried.add((step, chosen[step]))
            self.compose(course, progress, steps[step], lack, False)
            self.resize(course, progress, step)

    def side_by_side(self, course, what, rows) -> list:
        """The same for each of them: at once where the servers take it, one after another on one's own model."""
        rows = list(rows)
        with ThreadPoolExecutor(max(1, len(rows)) if self.wide(course, "compose") else 1) as pool:
            return list(pool.map(what, rows))

    # The learner's own notes ------------------------------------------------------------------------------------------
    def from_notes(self, course, progress, ahead) -> list[str]:
        """Tasks on the notes the learner wants to practise. A note stays wanted until something passed the check."""
        steps = {step["id"]: step for step in course["steps"]}

        def work_out(note):
            tried = [one["step"] for one in progress.tries()[-1:]]
            step = steps.get(note.get("step") or "") or steps.get(tried[0] if tried else "") or course["steps"][0]
            before = {task["id"] for task in progress.unseen()}
            self.compose(course, progress, step, 2, ahead, note=note)
            tasks = [task["id"] for task in progress.unseen() if task["id"] not in before and task.get("note") == note["id"]]
            if tasks:
                self.change_note(progress, note["id"], work="made", tasks=tasks)
            return tasks
        return sum(self.side_by_side(course, work_out, [row for row in progress.kept("notes") or [] if row.get("work") == "wanted"][:study.NOTED // 2]), [])

    def practise(self, work):
        """A note goes into the lesson that is ready already; without one it waits for the next."""
        course = self.course(work["course"])
        progress = self.progress(course)
        made = self.from_notes(course, progress, False)
        with self.lock:
            lesson = progress.open_lesson()
            if not made or not lesson or lesson["state"] != "ready":
                return
            stage = next((one for one in reversed(lesson["stages"]) if one["kind"] == "practice"), None)
            if stage is None:
                stage = {"kind": "practice", "step": "", "tasks": []}
                lesson["stages"].insert(-1, stage)
            stage["tasks"] += [one for one in made if one not in stage["tasks"]]
            progress.save_lesson({key: value for key, value in lesson.items() if key != "state"}, "ready")

    def change_note(self, progress, identifier, **more):
        with self.lock:
            progress.keep("notes", [{**row, **more} if row["id"] == identifier else row for row in progress.kept("notes") or []])

    def note(self, args) -> dict:
        """What the learner wants to keep: picked out of a lesson, with the words around it, or written by themselves."""
        course = self.course(args.get("id"))
        progress, text = self.progress(course), study.block(args.get("text"), NOTE)
        if len(text) < 2:
            raise Wrong("Write the note first", "studyNoteEmpty", field="note")
        near = study.block(args.get("near"), 400)
        with self.lock:
            rows = progress.kept("notes") or []
            if not any(row["text"] == text for row in rows):
                step = args.get("step") if args.get("step") in {step["id"] for step in course["steps"]} else ""
                progress.keep("notes", [{"id": study.fresh("n"), "text": text, "near": near if near != text else "", "step": step, "at": time.time(), "work": ""}, *rows][:NOTES])
        return {"id": course["id"]}

    def note_edit(self, args) -> dict:
        course, text = self.course(args.get("id")), study.block(args.get("text"), NOTE)
        if len(text) < 2:
            raise Wrong("Write the note first", "studyNoteEmpty", field="note-edit")
        self.change_note(self.progress(course), str(args.get("note")), text=text)
        return {"id": course["id"]}

    def note_remove(self, args) -> dict:
        course = self.course(args.get("id"))
        progress = self.progress(course)
        with self.lock:
            progress.keep("notes", [row for row in progress.kept("notes") or [] if row["id"] != args.get("note")])
        return {"id": course["id"]}

    def note_work(self, args) -> dict:
        """Into the next lesson, or not after all."""
        course = self.course(args.get("id"))
        self.change_note(self.progress(course), str(args.get("note")), work="wanted" if args.get("on") else "", tasks=[])
        if args.get("on"):
            self.put(kind="notes", course=course["id"])
        return {"id": course["id"]}

    @staticmethod
    def notes_view(course, progress) -> list[dict]:
        """work: "coming" into the next lesson, or "was" in one."""
        titles, unseen = {step["id"]: step["title"] for step in course["steps"]}, {task["id"] for task in progress.unseen()}
        going = {identifier for stage in (progress.open_lesson() or {}).get("stages", ()) for identifier in stage.get("tasks", ())}
        return [{**{key: row.get(key) for key in ("id", "text", "near", "at")}, "title": titles.get(row.get("step"), ""),
                 "work": "" if not row.get("work") else "coming" if row["work"] == "wanted" or set(row.get("tasks") or ()) & (unseen | going) else "was"} for row in progress.kept("notes") or []]

    def explain(self, course, progress, step, ahead, wish=""):
        self.at("teach", step=step["title"])
        progress.keep_idea(step["id"], self.explained(course, progress, step, progress.depths(course)[step["id"]], ahead, wish), anew=bool(wish))

    def explained(self, course, progress, step, depth, ahead=None, wish="", guess="") -> dict:
        """What the Teacher says of a step. ahead: None when the learner looks at it and waits, which is no work of the line;
        guess: the question before it, which they have seen already."""
        passages = self.passages(course, f"{step['title']} {step['about']}")
        states = progress.states(course, time.time())
        before = [one["title"] for one in course["steps"] if states[one["id"]]["state"] != "new"][-12:]
        part = bool(states[step["id"]].get("part"))
        for _attempt in range(3):
            if ahead is not None:
                self.going()
            got = self.ask(course, "teach", roles.ask_idea(course, step, passages, before, wish, part, progress.missed_in_check(step["id"]), depth, guess), ahead=ahead, thinks="high")
            try:
                idea = roles.read_idea(got["text"], course)
            except Unfit:
                continue
            if quote := idea.pop("quote", ""):
                number = idea.pop("doc", 1)
                source = passages[number - 1] if 0 < number <= len(passages) else None
                if source and quote_found(source["text"], quote):  # a quotation that is not there says nothing at all
                    idea["source"] = {"name": source["name"], "page": source["page"], "quote": quote}
            return {**idea, **({"before": guess} if guess else {}), "model": got["model"], "depth": depth}
        raise Trouble("idea", step["title"])

    def compose(self, course, progress, step, need, ahead, note=None, wish=""):
        """Tasks for a step until there are enough that passed, or until the composer has shown that it cannot. note: on what
        the learner wrote down, and on nothing else. Where the server answers several at once, each few kinds of tasks are
        asked for by themselves: the same words, in half the time."""
        kept, many, depth = 0, self.wide(course, "compose"), progress.depths(course).get(step["id"], "usual")
        kinds, there = study.ways(step, course), progress.unseen(step["id"])
        spoken = 0 if note or "explain" in kinds or "explain" not in study.ways(step, course, depth) else max(0, study.OWN_WORDS - sum(task["kind"] == "explain" for task in there))
        more = {"depth": depth, "wrong": [] if note else [*(row for row in progress.mistakes(course, time.time()) if row["step"] == step["id"]), *progress.missed_in_check(step["id"])], "harder": bool(progress.kept("harder")), "note": note, "wish": wish,
                "idea": None if note else progress.kept("idea:" + step["id"]), "passages": self.passages(course, f"{step['title']} {step['about']}", 3)}

        def some(count, kinds, began) -> bool:
            nonlocal kept
            got = self.ask(course, "compose", roles.ask_tasks(course, step, count, asked=asked, kinds=kinds, **more), ahead=ahead)
            try:
                rows = roles.read_tasks(got["text"])
            except Unfit:
                return False
            fit = [task for task in (self.formed(course, progress, step, row, asked, got["model"], study.ways(step, course, depth)) for row in rows) if task]
            self.at("check", step=step["title"])
            good = [{**task, **({"note": note["id"]} if note else {})} for task in self.solved(course, progress, fit, ahead)]
            for at, task in enumerate(good):  # each part goes from easy to hard, and so does the lesson
                progress.add([task], now=began + at / 100)
            with self.lock:
                progress.counted(got["model"], len(rows), len(good))
                before, kept = min(kept, need), kept + len(good)
                if self.job:
                    self.job.update(done=self.job["done"] + min(kept, need) - before, made=self.job["made"] + len(rows), thrown=self.job["thrown"] + len(rows) - len(good))
            return True
        spare = 0 if not many else SPARE if need > 4 else 1
        count, enough = need + spare, need if many or ahead or need < 4 else need - 1  # another round of one's own model is minutes
        for turn in range(ROUNDS if many else 2 * ROUNDS):
            if kept >= enough:
                return
            self.going()
            self.at("compose", step=step["title"])
            asked, began, plain = progress.texts(step["id"]), time.time(), max(1, count - spoken)
            parts = max(1, min(len(kinds), -(-plain // 4))) if many else 1
            wants = [(min(plain // parts + (part < plain % parts), 8 if many else 4), kinds[part::parts]) for part in range(parts)]
            # Of three tasks "of each kind" with four kinds a model makes twelve: no more kinds than tasks, others in the next round.
            wants = [(n, [*ways[turn % len(ways):], *ways[:turn % len(ways)]][:n]) for n, ways in wants] + ([(spoken, ["explain"])] if spoken else [])
            read, spoken = self.side_by_side(course, lambda at: some(*wants[at], began + at / 1000), range(len(wants))), 0
            count = max(2, need - kept + spare) if any(read) else max(2, count // 2)  # too much for it at once
            self.tell(course["id"])

    def formed(self, course, progress, step, row, asked, model, kinds=()) -> dict | None:
        """A task whose form holds and whose key the program does not refute."""
        try:
            if row.get("kind") not in (kinds or study.ways(step, course)):
                raise Unfit("kind", row.get("kind"))
            task = study.clean_task(row, step["id"], course)
            plain = " ".join(task["text"].casefold().split())
            if any(plain == " ".join(one.casefold().split()) for one in asked):
                raise Unfit("repeat")
            if task["kind"] == "number":
                from .services import study_math
                verdict, why, what = study_math.program(task["check"])
                if verdict != "ok":
                    raise Unfit("counted" if verdict == "wrong" else "check", what or why)
            asked.append(task["text"])
            return task
        except Unfit as unfit:
            self.throw(progress, step["id"], row.get("text") or row.get("sentence"), unfit.key, unfit.detail, model)
            return None

    def solved(self, course, progress, tasks, ahead, guessed=False) -> list[dict]:
        """Those a model with a clean page solves to the same answer. An answer it holds right as well joins the key when a
        fair teacher would take it. guessed: a task that needs nothing learned is marked "light"."""
        def look(task):
            for _attempt in range(2):
                if self.stop.is_set() or self.closing.is_set():
                    return task, None, ""
                got = self.ask(course, "check", roles.ask_blind(task, course, guessed), ahead=ahead)
                try:
                    told = roles.read_blind(got["text"], task)
                except Unfit:
                    continue
                task = {**task, "light": True} if guessed and roles.light(got["text"]) else task
                task = {**task, "point": False} if told.get("loose") else task
                if told["say"] == "ask":
                    try:
                        fair = roles.read_fair(self.ask(course, "check", roles.ask_fair(task, told["others"], course), ahead=ahead)["text"], told["others"])
                    except Unfit:
                        fair = told["others"]
                    if len(fair) > 3:
                        return task, {"say": "out", "why": "several", "detail": ", ".join(fair)}, got["model"]
                    # A trap that is a right answer after all is none.
                    wide = study.widened(task, fair)
                    task = {**wide, "traps": [trap for trap in task["traps"] if task["kind"] != "type" or study.judge({**wide, "traps": []}, trap["answer"]) == "wrong"]}
                    return task, {"say": "ok"}, got["model"]
                return task, told, got["model"]
            return task, {"say": "out", "why": "unread", "detail": ""}, ""
        good = []
        with ThreadPoolExecutor(AT_ONCE if self.wide(course) else 1) as pool:
            for task, told, model in pool.map(look, tasks):
                if told and told["say"] == "ok":
                    good.append({**task, "checked": model})
                elif told:
                    self.throw(progress, task["step"], task["text"], told["why"], told.get("detail"), model)
        self.going()
        return good

    def depth(self, course, role) -> str:
        """One's own model may think over a thing for minutes. A plan, which somebody waits for, is as good without that; tasks
        and their checks are not: what is thrown out for nothing costs more than the thought."""
        return "off" if not self.wide(course, role) else ""

    def wide(self, course, role="check") -> bool:
        """Whether a role's server answers several at once: one's own model takes them one by one."""
        from .engine.worker import one_at_a_time
        profile, key = self.model(course, role)
        return not one_at_a_time(self.values, external_models.provider_of(profile, key))

    def throw(self, progress, step, text, why, detail, model):
        with self.lock:
            rows = progress.kept("thrown") or []
            progress.keep("thrown", [*rows, {"at": time.time(), "step": step, "text": study.line(text, 240), "why": why, "detail": study.line(detail, 200), "model": model}][-THROWN:])

    # What the page sees ---------------------------------------------------------------------------------------------------
    def tell(self, identifier="", at_once=False):
        """The page hears of it, from whatever thread; not more often than twice a second."""
        now = time.monotonic()
        if not at_once and now - self.told_at < 0.5:
            return
        self.told_at = now
        try:
            self.came.emit(lambda: self.bridge.notify("study", self.news(identifier)))
        except RuntimeError:
            pass  # the window's side is gone

    def news(self, identifier="") -> dict:
        course = self.load().get(identifier)
        return {"courses": self.listed(), "job": self.shown_job(), "waiting": [one["course"] for one in list(self.line) if one["kind"] != "notes"], "troubles": dict(self.troubles), **({"open": self.view(course)} if course else {})}

    def shown_job(self) -> dict | None:
        with self.lock:
            return dict(self.job) if self.job else None

    def listed(self) -> list[dict]:
        now, rows = time.time(), []
        for course in sorted(self.load().values(), key=lambda one: -float(one.get("made") or 0)):
            progress = self.progress(course)
            states, lesson = progress.states(course, now), progress.open_lesson()
            following = next((step["title"] for step in course["steps"] if states[step["id"]]["state"] == "new"), "")
            rows.append({**{key: course.get(key) for key in ("id", "title", "icon", "state", "minutes")}, "steps": len(course["steps"]), "holds": sum(row["state"] in {"holds", "firm"} for row in states.values()),
                         "begun": sum(row["state"] != "new" for row in states.values()), "next": following, "due": len(progress.due(now)), "week": progress.week(now), "lesson": lesson["state"] if lesson else "",
                         "probe": (progress.kept("probe") or {}).get("state", "")})
        return rows

    def view(self, course) -> dict:
        now, progress = time.time(), self.progress(course)
        states, lesson, shelf = progress.states(course, now), progress.open_lesson(), self.books(course)
        lessons = progress.lessons()
        return {"course": {key: value for key, value in course.items() if key not in {"given", "models"}}, "states": states, "who": study.who_checks(course), "team": self.team(course),
                "lesson": self.lesson_view(course, progress, lesson) if lesson else None, "due": len(progress.due(now)), "week": progress.week(now), "offers": progress.offers(course, now),
                "pace": study.pace(course, states, now), "models": progress.kept("models") or {}, "thrown": (progress.kept("thrown") or [])[-20:][::-1], "spent": progress.kept("spent") or {},
                "ready": [step["id"] for step in course["steps"] if progress.unseen(step["id"])], "books": shelf.docs() if shelf else None, "folder": str(self.folder / course["id"]),
                "lessons": len(lessons), "last": lessons[-1]["result"] if lessons and lessons[-1].get("result") else None, "mistakes": progress.mistakes(course, now), "progress": self.numbers(progress, now),
                "notes": self.notes_view(course, progress), "change": self.change_view(course, progress), "weeks": self.weeks(course, progress, states), "probe": self.probe.view(course, progress)}

    @staticmethod
    def weeks(course, progress, states) -> dict[str, int]:
        """The week of each step. What a check has taken out makes room; what turned out not to be known has its place again."""
        marks = {one: mark["how"] for one, mark in (progress.kept("marks") or {}).items()}
        return study_probe.weeks(course["steps"], {one for one, how in marks.items() if how in {"shown", "likely"} and one in states and states[one]["state"] != "new"}, {one for one, how in marks.items() if how == "part"}, progress.depths(course))

    @staticmethod
    def numbers(progress, now) -> list[dict]:
        """Week by week: what was right at the first try and without help. Only that says what is known."""
        weeks = {}
        for one in progress.tries():
            if one["first"]:
                day = datetime.fromtimestamp(study.dawn(one["at"]))
                week = weeks.setdefault((day.date().toordinal() - day.weekday()), {"tries": 0, "right": 0, "seconds": 0.0})
                week["tries"], week["right"], week["seconds"] = week["tries"] + 1, week["right"] + (one["verdict"] in {"right", "said"} and not one["help"]), week["seconds"] + min(600, one["seconds"] or 0)
        return [{"from": datetime.fromordinal(key).date().isoformat(), "tries": row["tries"], "right": row["right"], "minutes": round(row["seconds"] / 60)} for key, row in sorted(weeks.items())][-12:]

    def lesson_view(self, course, progress, lesson) -> dict:
        titles, depths = {step["id"]: step["title"] for step in course["steps"]}, progress.depths(course)
        stages = []
        for stage in lesson["stages"]:
            row = {"kind": stage["kind"], "step": stage.get("step", ""), "title": titles.get(stage.get("step"), "")}
            if stage["kind"] == "new":
                row.update(idea=progress.idea(stage["step"]), depth=depths.get(stage["step"], "usual"))
            if "tasks" in stage:
                row["tasks"] = [self.task_view(task, lesson["done"].get(task["id"]), titles) for task in filter(None, map(progress.task, stage["tasks"]))]
            stages.append(row)
        return {**{key: lesson.get(key) for key in ("id", "minutes", "takes", "state", "at", "began")}, "stages": stages, "talk": self.talk_view(progress, lesson)}

    def talk_view(self, progress, lesson) -> list[dict]:
        """The talk with the teacher. Before an answer is open a gap stands in its place, and is filled once it is."""
        out, rows = [], self.talk(progress, lesson)
        ahead = [one for one in (progress.task(identifier) for stage in lesson["stages"] for identifier in stage.get("tasks", ()) if not lesson["done"].get(identifier, {}).get("open")) if one and one["kind"] in study.FREE] if rows else []
        for row in rows:
            told, task = {"role": row["role"], "content": row["content"]}, progress.task(row["task"]) if row["role"] == "assistant" and row.get("task") else None
            done = lesson["done"].get(row.get("task"), {})
            if task and not done.get("open"):
                theirs = [study.in_words(done.get("typed")), *(f"{one['content']}\n{one.get('written') or ''}" for one in rows if one["role"] == "user" and one.get("task") == task["id"])]
                told["content"], cut = roles.veiled(row["content"], task, "\n".join(theirs))
                # Nor does it give away the tasks still ahead; a single word of theirs is needed for too many other things.
                for other in ahead:
                    if other["id"] != task["id"] and len(study.said(other).split()) > 1:
                        told["content"], more = roles.veiled(told["content"], other, "\n".join(theirs))
                        cut = cut or more
                told.update({"veiled": True} if cut else {})
            out.append(told)
        return out

    @staticmethod
    def talk(progress, lesson) -> list[dict]:
        kept = progress.kept("talk") or {}
        return kept["rows"] if lesson and kept.get("lesson") == lesson["id"] else []

    @staticmethod
    def task_view(task, done, titles) -> dict:
        """Before the answer is open, nothing in it says the answer (study.shown)."""
        done = done or {}
        more = {"answer": study.said(task), "steps": task["solution"], **({"source_quote": task["source"]["quote"]} if task.get("source") else {}),
                **({"pairs": dict(task["pairs"])} if task["kind"] == "match" else {"right": task["answer"]} if task["kind"] == "pick" else {"right": [row[0] for row in task["gaps"]]} if task["kind"] == "gaps" else {"points": task["points"]} if task["kind"] == "write" else {})} if done.get("open") else {}
        return {**study.shown(task), "title": titles.get(task["step"], ""), "done": {key: done.get(key) for key in ("verdict", "tries", "help", "open", "typed", "say", "more", "shown_hints", "next", "marks", "pardoned") if key in done}, **more}

    # What the page asks -----------------------------------------------------------------------------------------------------------
    def request(self, identifier, args):
        action = str(args.get("action") or "state")
        if not self.enabled() and action != "state":
            raise ValueError("The learning mode is switched off in Settings")
        if action in {"say", "more", "talk", "try", "answer_offer", "wish", "depth"} and (later := getattr(self, "later_" + action)(args)):
            work, finish = later
            self.answer_later(identifier, work, finish)
            return
        work = {"state": lambda _args: None, "open": self.opened, "begin": self.begin, "redraw": self.redraw, "accept": self.accept, "edit": self.edit, "remove": self.remove, "team": self.choose,
                "start": self.start, "anew": self.anew, "stop": self.halt, "try": self.tried, "hint": self.hint, "solution": self.solution, "bad": self.bad, "at": self.moved, "finish": self.finish,
                "answer_offer": self.answer_offer, "save_file": self.save_file, "open_file": self.open_file, "knows": self.knows,
                "note": self.note, "note_edit": self.note_edit, "note_remove": self.note_remove, "note_work": self.note_work,
                "wish_answer": self.wish_answer, "wish_out": self.wish_out,
                "probe": self.probe.begin, "probe_go": self.probe.onward, "probe_say": self.probe.say, "probe_back": self.probe.back, "probe_try": self.probe.tried, "probe_bad": self.probe.bad, "probe_end": self.probe.end,
                "probe_turn": self.probe.turn, "probe_drop": self.probe.drop, "probe_use": self.probe.use, "probe_harder": self.probe.harder}.get(action)
        if work is None:
            raise ValueError("Unknown request")
        told = work(args) or {}
        self.bridge.reply(identifier, {**self.news(told.pop("id", None) or str(args.get("id") or "")), **told})

    def opened(self, args):
        """A course that is under way has its next lesson ready, or being made: also where the last one was put away as made
        by older rules, or the app was closed too early."""
        course = self.load().get(str(args.get("id") or ""))
        if course and course["id"] not in self.troubles:
            self.probe.go(course)
        if not course or course.get("state") != "going" or self.progress(course).kept("probe") or course["id"] in self.troubles or not (course.get("ahead", True) and self.values.get("study_ahead", True)):
            return
        progress = self.progress(course)
        if progress.lessons() and not progress.open_lesson():
            self.put(kind="lesson", course=course["id"], ahead=True)

    def aside(self, work, finish):
        """A question to a model that nobody waits for: finish gets its answer on the window's thread, or None for none."""
        def go():
            try:
                value = work()
            except Exception:
                value = None

            def back():
                self.threads.discard(thread)
                if not self.closing.is_set():
                    finish(value)
            try:
                self.came.emit(back)
            except RuntimeError:
                pass
        thread = threading.Thread(target=go, daemon=True, name="study-aside")
        self.threads.add(thread)
        thread.start()

    def answer_later(self, identifier, work, finish):
        """A request that asks a model: its answer goes back when the model has said its word."""
        from .bridge import LONG_WORK

        def go():
            try:
                value, error = work(), None
            except Trouble as exc:
                value, error = None, Wrong(str(exc), "studyTrouble_" + exc.key, detail=exc.detail)
            except Exception as exc:
                value, error = None, exc

            def back():
                self.threads.discard(thread)
                if self.closing.is_set():
                    return
                try:
                    self.bridge.reply(identifier, finish(value) if error is None else None, said(error) if error else None)
                except Exception as exc:
                    self.bridge.reply(identifier, None, said(exc))
            try:
                self.came.emit(back)
            except RuntimeError:
                pass
        thread = threading.Thread(target=go, daemon=True, name="study-ask")
        self.threads.add(thread)
        thread.start()
        QTimer.singleShot(LONG_WORK, lambda: self.bridge.under_way(identifier) if thread in self.threads else None)

    # A course --------------------------------------------------------------------------------------------------------------------------
    def given(self, args) -> dict:
        goal = study.line(args.get("goal"), 400)
        if len(goal) < 3:
            raise Wrong("Say what you want to learn", "studySayGoal", field="goal")
        return {"goal": goal, "level": args.get("level") if args.get("level") in study.LEVELS else "new", "minutes": args.get("minutes") or 25, "days": args.get("days") or 4, "depth": args.get("depth") if args.get("depth") in study.DEPTHS else "usual",
                "until": study.line(args.get("until"), 10), "language": self.values.get("language") or "en"}

    def begin(self, args) -> dict:
        """books: the learner has their own; the course's folder is made first, the map is drawn once they are read (accept)."""
        given = self.given(args)
        identifier = args["id"] if PLAIN_COURSE.fullmatch(str(args.get("id") or "")) and args["id"] not in self.load() else study.fresh("c")
        (self.folder / identifier).mkdir(parents=True, exist_ok=True)
        if args.get("wait"):  # its library is filled first
            return {"folder": str(self.folder / identifier), "draft": identifier}
        self.put(kind="map", course=identifier, given=given, models=self.models_of(args.get("models")))
        return {"draft": identifier}

    def redraw(self, args) -> dict:
        course = self.course(args.get("id"))
        given = {**(course.get("given") or {"goal": course["asked"], "level": course["level"], "language": course["language"]}), **{key: args[key] for key in ("minutes", "days", "until", "level", "depth") if key in args}}
        if wish := study.line(args.get("wish"), 300):
            given["goal"] = study.line(f"{course['asked']}. {wish}", 400)
        self.put(kind="map", course=course["id"], given=given, models=course.get("models") or {})
        return {"id": course["id"]}

    def accept(self, args) -> dict:
        course = {**self.course(args.get("id")), "state": "going"}
        self.save(course)
        self.progress(course).keep("probe", None)
        self.put(kind="lesson", course=course["id"])
        return {"id": course["id"]}

    def edit(self, args) -> dict:
        """The learner's own hand on the map: a step out, another title, other times."""
        course = json.loads(json.dumps(self.course(args.get("id"))))
        depth = course.get("depth") or "usual"
        if isinstance(args.get("steps"), list):
            kept = [step for step in course["steps"] if step["id"] in args["steps"]]
            if len(kept) < 3:
                raise Wrong("A course has three steps at least", "studyFewSteps")
            there = {step["id"] for step in kept}
            course["steps"] = [{**step, "needs": [one for one in step["needs"] if one in there]} for step in kept]
        for key, clean in (("title", lambda value: study.line(value, 70)), ("minutes", lambda value: min(90, max(5, int(value)))), ("days", lambda value: min(7, max(1, int(value)))),
                           ("until", lambda value: value if re.fullmatch(r"\d{4}-\d\d-\d\d", str(value)) else ""), ("ahead", bool), ("depth", lambda value: value if value in study.DEPTHS else depth)):
            if key in args:
                course[key] = clean(args[key]) or course[key] if key == "title" else clean(args[key])
        self.save(course)
        if (course.get("depth") or "usual") != depth:
            lesson = self.progress(course).open_lesson()
            with self.lock:
                making = any(one["course"] == course["id"] and one["kind"] == "lesson" for one in (*self.line, *([self.job] if self.job else ())))
            if lesson and lesson["state"] == "ready" or making and not lesson:  # made for the depth before; what fits goes into the new one
                self.call_off(course["id"], {"lesson"})
                self.put(kind="lesson", course=course["id"], anew=True, same=True, step=next((one["step"] for one in (lesson or {"stages": ()})["stages"] if one.get("step")), ""))
        return {"id": course["id"]}

    def remove(self, args) -> dict:
        """To the trash of the learning folder, for a month."""
        course = self.course(args.get("id"))
        with self.lock:
            self.line = deque(one for one in self.line if one["course"] != course["id"])
            if self.job and self.job["course"] == course["id"]:
                self.stop.set()
            self.courses.pop(course["id"], None)
            self.progresses.pop(course["id"], None)
        trash = self.folder / ".trash"
        trash.mkdir(exist_ok=True)
        shutil.move(str(self.folder / course["id"]), str(trash / f"{course['id']}-{int(time.time())}"))
        self.sweep()
        return {}

    def sweep(self):
        for path in (self.folder / ".trash").glob("c*-*"):
            made = path.name.rpartition("-")[2]
            if made.isdigit() and time.time() - int(made) > GONE * study.DAY:
                folders.remove(path)

    def models_of(self, given) -> dict:
        """role -> the model with the connection it was chosen with."""
        out = {}
        for role, row in (given or {}).items() if isinstance(given, dict) else ():
            if role in {*ROLES, "all"} and isinstance(row, dict) and str(row.get("model") or "").strip():
                part = {"model": str(row["model"])[:200], "connection": str(row.get("connection") or "now")[:40], **({"reasoning": row["reasoning"]} if row.get("reasoning") in {"off", "low", "medium", "high"} else {})}
                others = {one.get("id") for one in self.values.get("external_agents") or []}
                part["connection"] = "" if part["model"] in others else connections.chosen_with(self.values, part)
                out[role] = part
        return out

    def choose(self, args) -> dict:
        course = self.course(args.get("id"))
        role, chosen = str(args.get("role") or "all"), self.models_of({str(args.get("role") or "all"): args.get("chosen") or {}})
        models = {key: value for key, value in (course.get("models") or {}).items() if key != role}
        self.save({**course, "models": {} if role == "all" and not chosen else {**({} if role == "all" else models), **chosen}})
        self.troubles.pop(course["id"], None)
        return {"id": course["id"]}

    def knows(self, args) -> dict:
        """The learner says a step is known already, or takes that back: a task on it comes all the same and tells."""
        course = self.course(args.get("id"))
        if args.get("step") in {step["id"] for step in course["steps"]}:
            self.progress(course).knows(args["step"], bool(args.get("on", True)), time.time())
        return {"id": course["id"]}

    # A lesson ----------------------------------------------------------------------------------------------------------------------------
    def start(self, args) -> dict:
        """The lesson that is ready, or the one left in the middle; without one it is made first."""
        course = self.course(args.get("id"))
        progress, lesson = self.progress(course), None
        minutes = int(args.get("minutes") or 0)
        with self.lock:
            lesson = progress.open_lesson()
            if minutes and (not lesson or lesson["state"] == "ready" and lesson["minutes"] != minutes):
                # A short day: out of what is there, at once.
                made = progress.lesson(course, {**progress.plan(course, minutes, time.time()), "missing": {}}, time.time())
                if made:
                    if lesson:
                        progress.save_lesson({key: value for key, value in lesson.items() if key != "state"}, "out")
                    lesson = {**made, "state": "ready"}
            if lesson:
                state = {**{key: value for key, value in lesson.items() if key != "state"}, "began": lesson["began"] or time.time()}
                progress.save_lesson(state, "going")
        if not lesson:
            self.put(kind="lesson", course=course["id"], **({"minutes": minutes} if minutes else {}))
        return {"id": course["id"]}

    def anew(self, args) -> dict:
        """Another lesson instead of the one that is ready: about the step the learner picks, with what they ask of it."""
        course = self.course(args.get("id"))
        step = args.get("step") if args.get("step") in {one["id"] for one in course["steps"]} else ""
        self.put(kind="lesson", course=course["id"], anew=True, step=step, wish=study.line(args.get("wish"), 300))
        return {"id": course["id"]}

    # What the learner would like otherwise in a course under way ------------------------------------------------------------
    def later_wish(self, args):
        """The one who drew the map says what would change. Nothing does before the learner agrees."""
        course, wish = self.course(args.get("id")), study.block(args.get("text"), 600)
        if len(wish) < 3:
            raise Wrong("Write what to change", "studyWishEmpty", field="wishes")
        progress = self.progress(course)
        states = progress.states(course, time.time())

        def work():
            for _attempt in range(2):
                try:
                    return roles.read_change(self.ask(course, "map", roles.ask_change(course, states, wish, self.bridge.settings.text("studyStepCan")), ahead=None)["text"], course, states)
                except Unfit:
                    continue
            raise Trouble("unread")

        def finish(change):
            progress.keep("change", {**change, "wish": wish})
            return self.news(course["id"])
        return work, finish

    def wish_answer(self, args) -> dict:
        course = self.course(args.get("id"))
        progress = self.progress(course)
        change = progress.kept("change")
        progress.keep("change", None)
        if change and args.get("yes"):
            course = study.changed(course, change)
            self.save(course)
            if change["every"]:  # the tasks there are were made without it
                progress.put_aside([task["id"] for task in progress.unseen()])
            lesson = progress.open_lesson()
            step = next((stage["step"] for stage in (lesson or {"stages": ()})["stages"] if stage["kind"] == "new"), "")
            if lesson and lesson["state"] == "ready" and (change["every"] or progress.plan(course, course["minutes"], time.time())["step"] != step):
                self.put(kind="lesson", course=course["id"], anew=True)
        return {"id": course["id"]}

    def wish_out(self, args) -> dict:
        course = self.course(args.get("id"))
        self.save({**course, "wishes": [one for one in course.get("wishes") or [] if one != args.get("wish")]})
        return {"id": course["id"]}

    @staticmethod
    def change_view(course, progress) -> dict | None:
        change = progress.kept("change")
        if not change:
            return None
        titles = {step["id"]: step["title"] for step in course["steps"]}
        return {**{key: change[key] for key in ("wish", "say", "every")}, "add": [{"title": step["title"], "after": titles.get(step["after"], "")} for step in change["add"]], "out": [titles[one] for one in change["out"] if one in titles]}

    def halt(self, args) -> dict:
        self.call_off(str(args.get("id") or ""))
        return {"id": str(args.get("id") or "")}

    def call_off(self, identifier, kinds=()):
        """What is being prepared for a course, or waits for it: all of it, or only works of these kinds. It takes a moment to
        break off; what is asked for meanwhile is a work of its own (put)."""
        with self.lock:
            ours = lambda one: one["course"] == identifier and (not kinds or one["kind"] in kinds)  # noqa: E731
            self.line = deque(one for one in self.line if not ours(one))
            if self.job and ours(self.job):
                self.job["over"] = True
                self.stop.set()

    def current(self, args) -> tuple:
        """(course, progress, the open lesson, the task, what was done with it)."""
        course = self.course(args.get("id"))
        progress = self.progress(course)
        lesson = progress.open_lesson()
        identifier = str(args.get("task") or "")
        if not lesson or lesson["state"] != "going" or not any(identifier in stage.get("tasks", ()) for stage in lesson["stages"]):
            raise Wrong("This task is not in the lesson any more", "studyNoTask")
        task = progress.task(identifier)
        if task is None:
            raise Wrong("This task is not in the lesson any more", "studyNoTask")
        return course, progress, lesson, task, lesson["done"].setdefault(identifier, {"tries": 0, "help": 0})

    def keep_lesson(self, progress, lesson):
        progress.save_lesson({key: value for key, value in lesson.items() if key != "state"}, "going")

    def later_try(self, args):
        """An explanation in one's own words is held against its points by a model."""
        course, _progress, _lesson, task, _done = self.current(args)
        if study.judge(task, args.get("typed")) != "model":
            return None

        def work():
            for _attempt in range(2):
                try:
                    return roles.read_explained(self.ask(course, "teach", roles.ask_explained(task, args.get("typed"), course), ahead=None)["text"], task)
                except Unfit:
                    continue
            raise Trouble("unread")

        def finish(told):
            heard = self.verdict(args, told["verdict"], told["say"])  # first: the page is told how it is after it
            return {**self.news(course["id"]), **heard}
        return work, finish

    def tried(self, args) -> dict:
        _course, _progress, _lesson, task, _done = self.current(args)
        verdict = study.judge(task, args.get("typed"))
        if verdict == "opened":
            return self.solution(args)
        if verdict == "self":
            verdict = "said" if args.get("typed") == "yes" else "wrong"
        return self.verdict(args, verdict, "")

    def verdict(self, args, verdict, say) -> dict:
        """What a try amounts to. Only the first one counts; a slip of one letter is looked at again and counts as none."""
        course, progress, lesson, task, done = self.current(args)
        if done.get("open"):
            return {"id": course["id"]}
        if verdict == "unread":
            return {"id": course["id"], "heard": {"task": task["id"], "verdict": "unread"}}
        if verdict == "almost" and done.get("almost", 0) < 2:
            done["almost"] = done.get("almost", 0) + 1
            self.keep_lesson(progress, lesson)
            return {"id": course["id"], "heard": {"task": task["id"], "verdict": "almost", "say": say or (study.trap_of(task, args.get("typed")) if task["kind"] == "number" else "")}}
        help_ = done["help"]
        if verdict == "almost":  # the thought was there, and not the whole of it
            verdict, help_ = "right", max(1, help_)
        first = not done["tries"]
        card = progress.tried(task, lesson=lesson["id"], typed=args.get("typed"), verdict=verdict, sure=args.get("sure", True) is not False, help_=help_, first=first,
                              seconds=min(3600, float(args.get("seconds") or 0)), now=time.time(), stands_for=lesson["instead"].get(task["id"], ""))
        trap = "" if verdict in {"right", "said"} else study.trap_of(task, args.get("typed")) or say
        done.update({"marks": study.filled(task, args.get("typed"))} if task["kind"] == "gaps" else {})
        done.update(tries=done["tries"] + 1, typed=args.get("typed"), verdict=verdict, say=trap or (say if verdict == "right" else ""), more="")
        if first:
            done["first"] = verdict
        if verdict in {"right", "said"} or task["kind"] == "do":
            done.update(open=True, next=study.ahead(card, time.time()) if card else [1])
        self.keep_lesson(progress, lesson)
        return {"id": course["id"], "heard": {"task": task["id"], "verdict": verdict, "say": trap, "ask": not trap and verdict == "wrong" and task["kind"] != "do"}}

    def hint(self, args) -> dict:
        course, progress, lesson, task, done = self.current(args)
        given = done.setdefault("shown_hints", [])
        if len(given) < len(task["hints"]) and not done.get("open"):
            given.append(task["hints"][len(given)])
            done["help"] = len(given)
            self.keep_lesson(progress, lesson)
        return {"id": course["id"]}

    def solution(self, args) -> dict:
        """It can always be opened, and "I don't know" opens it. What was opened is not known yet, and comes back tomorrow.
        typed: of the pairs, those that the learner did know."""
        course, progress, lesson, task, done = self.current(args)
        if not done.get("open"):
            typed = args["typed"] if task["kind"] == "match" and isinstance(args.get("typed"), dict) else ""
            done.update({"typed": typed} if typed else {})
            card = progress.tried(task, lesson=lesson["id"], typed=typed, verdict="opened", first=not done["tries"], now=time.time(), stands_for=lesson["instead"].get(task["id"], ""))
            done.update(open=True, verdict=done.get("verdict") or "opened", tries=done["tries"] + 1, next=study.ahead(card, time.time()) if card else [1])
            done.setdefault("first", "opened")
            self.keep_lesson(progress, lesson)
        return {"id": course["id"]}

    def bad(self, args) -> dict:
        """The learner says the task itself is wrong: it goes, proves nothing, and the composer's count knows."""
        course, progress, lesson, task, _done = self.current(args)
        for stage in lesson["stages"]:
            if task["id"] in stage.get("tasks", ()):
                stage["tasks"].remove(task["id"])
        lesson["done"].pop(task["id"], None)
        progress.drop(task["id"])
        self.throw(progress, task["step"], task["text"], "learner", study.line(args.get("why"), 200), "")
        self.keep_lesson(progress, lesson)
        return {"id": course["id"]}

    def moved(self, args) -> dict:
        """Where the learner stands: the lesson goes on from there after a break."""
        course = self.course(args.get("id"))
        progress = self.progress(course)
        lesson, at = progress.open_lesson(), args.get("at") if isinstance(args.get("at"), dict) else {}
        if lesson and lesson["state"] == "going":
            stage = min(len(lesson["stages"]) - 1, max(0, int(at.get("stage") or 0)))
            lesson["at"] = {"stage": stage, "task": max(0, int(at.get("task") or 0))}
            self.keep_lesson(progress, lesson)
        return {"id": course["id"]}

    def finish(self, args) -> dict:
        course = self.course(args.get("id"))
        progress, now = self.progress(course), time.time()
        lesson = progress.open_lesson()
        if not lesson or lesson["state"] != "going":
            return {"id": course["id"]}
        done = [row for row in lesson["done"].values() if row.get("first")]
        new = [stage["step"] for stage in lesson["stages"] if stage["kind"] == "new"]
        cards = [card for card in map(progress.card, lesson["done"]) if card]
        soon = study.dawn(now, 1) + 1
        result = {"at": now, "tasks": len(done), "right": sum(row["first"] in {"right", "said"} and not row["help"] for row in done), "helped": sum(row["first"] in {"right", "said"} and row["help"] > 0 for row in done),
                  "wrong": sum(row["first"] in {"wrong", "opened"} for row in done), "step": ", ".join(one["title"] for one in course["steps"] if one["id"] in new), "minutes": max(1, round((now - lesson["began"]) / 60)) if lesson["began"] else 0,
                  "tomorrow": sum(card["due"] <= soon for card in cards), "later": sum(card["due"] > soon for card in cards)}
        if done:
            progress.save_lesson({**{key: value for key, value in lesson.items() if key != "state"}, "ended": now, "result": result}, "done")
            if new:
                progress.keep("last_new", study.day_of(now))
        else:  # nothing was tried: it stays as it was
            progress.save_lesson({**{key: value for key, value in lesson.items() if key != "state"}, "began": 0.0, "at": {"stage": 0, "task": 0}}, "ready")
        if done:
            progress.put_aside([])
        if done and course.get("ahead", True) and self.values.get("study_ahead", True):
            self.put(kind="lesson", course=course["id"], ahead=True)
        return {"id": course["id"], "result": result if done else None}

    # The teacher ------------------------------------------------------------------------------------------------------------------------------
    def later_say(self, args):
        """What went wrong in this very answer, without the right one. Said aloud all the same, the prepared hint stands in.
        And whether anything did: what is right in other words is taken, and is no mistake."""
        course, progress, _lesson, task, done = self.current(args)
        typed, idea = done.get("typed"), progress.kept("idea:" + task["step"])
        # A short thought makes this judgement right (of 32 known answers 32, without it 29) and takes a cloud a second more;
        # one's own model would think for a minute, with the learner waiting.
        thinks = "low" if task["kind"] in study.FREE and self.wide(course, "teach") else ""

        def work():
            fine, text = roles.read_say(self.ask(course, "teach", roles.ask_say(task, typed, course, idea), ahead=None, thinks=thinks)["text"], task)
            if fine:
                return None
            text, cut = roles.veiled(text, task, study.in_words(typed))
            return "" if cut and len(re.findall(r"[^\W_]", text)) < 30 else text  # nothing but the answer was in it

        def finish(text):
            _course, progress, lesson, _task, now = self.current(args)
            if now.get("open"):  # answered right meanwhile
                return self.news(course["id"])
            if text is None:
                self.pardon(progress, lesson, task, now, typed)
                return self.news(course["id"])
            if text and not now.get("say"):
                now["say"] = text
                self.keep_lesson(progress, lesson)
            elif not text:
                self.hint(args)
            return self.news(course["id"])
        return work, finish

    def pardon(self, progress, lesson, task, done, typed):
        """The answer was right after all: it counts as such from the beginning, and next time the program knows it itself."""
        progress.pardon(task["id"], lesson["id"])
        progress.rewrite(study.widened(task, [typed]))
        card = progress.card(task["id"])
        done.update(open=True, verdict="right", say="", pardoned=True, next=study.ahead(card, time.time()) if card else [1])
        done.update({"first": "right"} if done["tries"] == 1 else {})
        self.keep_lesson(progress, lesson)

    def later_more(self, args):
        """The same mistake in more words, at the learner's asking: what lies behind it, and still not the answer."""
        course, progress, _lesson, task, done = self.current(args)
        typed, before, idea = done.get("typed"), done.get("say") or "", progress.kept("idea:" + task["step"])

        def work():
            if text := study.block(self.ask(course, "teach", roles.ask_more(task, typed, before, course, idea), ahead=None)["text"], 2400):
                return text
            raise Trouble("unread")

        def finish(text):
            _course, progress, lesson, _task, now = self.current(args)
            if not now.get("open") and now.get("typed") == typed:
                now["more"] = roles.veiled(text, task, study.in_words(typed))[0]
                self.keep_lesson(progress, lesson)
            return self.news(course["id"])
        return work, finish

    def later_talk(self, args):
        course = self.course(args.get("id"))
        progress = self.progress(course)
        lesson, question = progress.open_lesson() or {"id": "", "stages": [], "done": {}}, study.block(args.get("text"), 2000)
        if not question:
            raise Wrong("Write your question", "studyAskSomething", field="talk")
        task = progress.task(str(args.get("task") or "")) if args.get("task") else None
        step = next((one for one in course["steps"] if one["id"] == (task["step"] if task else args.get("step"))), course["steps"][0])
        at, written, name = {"task": task["id"]} if task else {}, study.in_words(args.get("written")), self.bridge.settings.text
        words = [*self.talk(progress, lesson), {"role": "user", "content": question, "written": written, **at}]
        titles = {one["id"]: one["title"] for one in course["steps"]}
        several = sum(stage["kind"] == "practice" for stage in lesson["stages"]) > 1
        stages = [(name("studyStage_" + stage["kind"]) + (f" «{titles[stage['step']]}»" if several and stage.get("step") in titles else ""), [(row, lesson["done"].get(row["id"], {})) for row in filter(None, map(progress.task, stage["tasks"]))]) for stage in lesson["stages"] if stage.get("tasks")]

        def work():
            asked = roles.ask_talk(course, step, words, idea=progress.kept("idea:" + step["id"]), task=task, stages=stages, written=written, solution=name("studySolution"), wishes=name("studyWishes"))
            for _attempt in range(2):
                if text := study.block(self.ask(course, "teach", asked, ahead=None)["text"], 3000):
                    return text
            raise Trouble("unread")

        def finish(text):
            progress.keep("talk", {"lesson": lesson["id"], "rows": [*words, {"role": "assistant", "content": text, **at}][-40:]})
            return self.news(course["id"])
        return work, finish

    # What the numbers offer to change ---------------------------------------------------------------------------------------------------------------
    def later_answer_offer(self, args):
        course = self.course(args.get("id"))
        kind, _, step_id = str(args.get("offer") or "").partition(":")
        step = next((one for one in course["steps"] if one["id"] == step_id), None)
        if kind != "split" or not args.get("yes") or step is None:
            return None
        progress = self.progress(course)
        wrong = [row for row in progress.mistakes(course, time.time()) if row["step"] == step_id]

        def work():
            for _attempt in range(2):
                try:
                    return roles.read_split(self.ask(course, "map", roles.ask_split(course, step, wrong), ahead=None)["text"])
                except Unfit:
                    continue
            raise Trouble("map")

        def finish(parts):
            self.split(self.course(course["id"]), step_id, parts)
            progress.answer_offer(str(args.get("offer")), True, time.time())
            return self.news(course["id"])
        return work, finish

    def split(self, course, step_id, parts):
        """The smaller steps stand where the large one stood; whatever leaned on it leans on the last of them."""
        steps, made = [], []
        for step in course["steps"]:
            if step["id"] != step_id:
                steps.append({**step, "needs": [made[-1]["id"] if one == step_id and made else one for one in step["needs"]]})
                continue
            for at, part in enumerate(parts, 1):
                new = study.clean_step({**part, "needs": [], "week": step["week"], "by": part.get("by") or step["by"], "kind": part.get("kind") or step["kind"]}, 0, [])
                if new:
                    made.append({**new, "id": f"{step_id}-{at}", "needs": [made[-1]["id"]] if made else step["needs"], "week": step["week"]})
            steps += made
        if len(made) >= 2:
            self.save({**course, "steps": steps})

    def answer_offer(self, args) -> dict:
        course = self.course(args.get("id"))
        progress, yes = self.progress(course), bool(args.get("yes"))
        kind, _, step = str(args.get("offer") or "").partition(":")
        if yes and kind == "back":
            progress.keep("focus", [*dict.fromkeys([step, *(progress.kept("focus") or [])])][:6])
            self.put(kind="lesson", course=course["id"], anew=True, ahead=True)
        elif yes and kind == "slower":
            progress.keep("tempo", {"slow": True})
        elif yes and kind == "harder":
            progress.keep("harder", True)
        progress.answer_offer(str(args.get("offer") or ""), yes, time.time())
        return {"id": course["id"]}

    # A file for another person -------------------------------------------------------------------------------------------------------------------------
    def save_file(self, args) -> dict:
        course = self.course(args.get("id"))
        name = re.sub(r'[\\/:*?"<>|\n]+', " ", course["title"]).strip() or "course"
        path = QFileDialog.getSaveFileName(self.bridge.dialog_parent(), self.bridge.settings.text("studyToFile"), str(Path.home() / f"{name}.course.json"), "JSON (*.json)")[0]
        if not path:
            return {"id": course["id"]}
        Path(path).write_text(json.dumps(study.shared(course, self.progress(course)), ensure_ascii=False, indent=1), encoding="utf-8")
        return {"id": course["id"], "saved": path}

    def open_file(self, _args) -> dict:
        """Another person's course: a map and tasks, and nothing in it that could be run or opened."""
        path = QFileDialog.getOpenFileName(self.bridge.dialog_parent(), self.bridge.settings.text("studyFromFile"), str(Path.home()), "JSON (*.json);;All files (*)")[0]
        if not path:
            return {}
        try:
            if Path(path).stat().st_size > 30_000_000:
                raise ValueError("too large")
            course, tasks = study.arrived(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            raise Wrong("This is no course", "studyFileWrong") from exc
        self.save({**course, "state": "plan", "made": time.time(), "foreign": True})
        self.progress(course).add(tasks)
        return {"id": course["id"], "draft": course["id"]}

    def close(self):
        self.closing.set()
        self.stop.set()
