"""The demo's scene of Learning: a goal, the plan, a lesson. record.py runs it with the others."""
from __future__ import annotations

import json
from pathlib import Path

from scenes import VIEW_PARK, Scene


class Learning(Scene):
    """A goal typed, its plan by weeks, and a lesson: a guess before the new thing, a mistake that is explained and not
    answered, a question to the Teacher. The course is a real one: the plan, the explanation, the tasks and the words of the
    Teacher were written by a cloud model at work in the app (learning.json), and are only read out here."""
    settings = {"planning_enabled": False, "plan_read": False, "study": True, "study_ahead": False}
    told = json.loads(Path(__file__).with_name("learning.json").read_text(encoding="utf-8"))

    def answer(self, messages, request):
        system, user = str(messages[0].get("content") or ""), str(messages[-1].get("content") or "")
        at_once = lambda value, wait: {"text": value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), "wait": wait, "written": False}  # noqa: E731
        if system.startswith("You draw the map"):
            return at_once(self.told["plan"], 1.8)
        if system.startswith("You explain one small thing"):
            return at_once(self.told["idea"], 0.8)
        if system.startswith("You write tasks"):
            return at_once({"tasks": self.told["tasks"]}, 0.9)
        if system.startswith("You check a task"):
            task = next(one for one in self.told["tasks"] if one["text"].split("\n")[0] in user)
            right = {"build": {"order": task.get("items"), "others": []}, "order": {"order": task.get("items"), "also": False},
                     "choose": {"answer": task.get("answer"), "also": []}, "pick": {"all": task.get("answer")}}[task["kind"]]
            return at_once({**right, "problem": None, "trains": True}, 0.1)
        if "found another one" in system:
            return at_once({"read": "Quiero una habitación: understood, but blunt.", "right": False, "say": self.told["mistake"]}, 0.9)
        if "the teacher in a lesson" in system:
            return at_once(self.told["reply"], 1.1)
        return super().answer(messages, request)

    def ready(self, bridge):
        bridge.ready.activate()

    def run(self, stage):
        page = stage.page
        page.mouse.move(*VIEW_PARK)
        stage.pause(1500)
        stage.record()
        stage.caption("Learn anything: write it in your own words")
        stage.pause(500)
        stage.link("study-tab")
        stage.wait("#study-goal")
        stage.pause(500)
        stage.click("#study-goal")
        stage.type(self.told["goal"], delay=34)
        stage.pause(400)
        stage.click("#study-begin")
        accept = stage.wait('[data-action="study-accept"]', within=2)
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.caption("A plan by weeks: what you will be able to do")
        stage.pause(3400)
        stage.click(accept)
        start = stage.wait('#study-today [data-action="study-start"]', within=2)
        stage.pause(700)
        stage.click(start)
        stage.caption("First a guess, then the new thing")
        seen = stage.wait("#study-seen")
        stage.pause(1500)
        stage.click(seen)
        stage.pause(2600)
        stage.click("#study-next")
        stage.wait("#study-task .st-tiles")
        # The task and what stands beside it, from edge to edge: nothing of the lesson is cut.
        left, top, width, _ = stage.around("#study-task, .st-lesson aside")
        lesson = (left - 1, top - 112, width + 26, (width + 26) * 9 / 16)
        stage.caption("Then practice: this one is built out of pieces")
        stage.focus(lesson, zoom=1.3)
        stage.pause(700)
        tile = lambda text: page.locator(".st-tiles .st-tile", has_text=text)  # noqa: E731
        for piece in ("Quiero", "una", "habitación"):
            stage.click(tile(piece), steps=14, before=120)
            stage.pause(260)
        stage.click("#study-sure", steps=16)
        stage.wait(".st-verdict.wrong")
        stage.caption("A mistake is explained, and the answer is not given away")
        stage.pause(4200)
        stage.click(page.locator(".st-tray .st-tile", has_text="Quiero"), steps=16)
        stage.pause(420)
        stage.click(tile("Quisiera"), steps=14)
        stage.pause(350)
        stage.click("#study-sure", steps=16)
        stage.wait(".st-verdict.right")
        stage.caption("Each thing comes back before you forget it")
        stage.focus(None)
        stage.point("#study-again, .st-lesson aside", steps=18)
        stage.pause(2600)
        stage.caption("The Teacher sees the lesson and answers questions")
        stage.click("#study-talk")
        stage.type(self.told["question"], delay=30)
        page.keyboard.press("Enter")
        stage.wait("aside >> text=perfectly clear Spanish")
        stage.pause(4200)
        stage.stop()


LEARNING = {"learning": Learning}
