"""How deep a step is gone into, at the screen: the choice for a course, the switch in a lesson, and what is shown meanwhile."""
import threading

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services import external_models  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_study_depth import Deep  # noqa: E402
from test_study_page import world  # noqa: F401,E402 (fixture)


@pytest.fixture
def deep(world, monkeypatch):  # noqa: F811
    world.models = Deep()
    world.models.slips = False
    monkeypatch.setattr(external_models, "ask", world.models)
    monkeypatch.setattr(external_models, "provider_of", lambda *_args, **_more: "openrouter")
    return world


def choose(page, field, name):  # noqa: F811
    page.locator(f'.inline-select-trigger[data-select="{field}"]').click()
    page.get_by_role("option", name=name).click()


def in_lesson(deep, page, depth="usual"):  # noqa: F811
    """A lesson at the screen, its explanation open."""
    identifier = deep.hub.begin({"goal": "Считать в уме", "level": "new", "minutes": 25, "days": 4, "depth": depth})["draft"]
    deep.settle()
    deep.hub.accept({"id": identifier})
    deep.settle()
    deep.show().click()
    page.locator(f'[data-id="{identifier}"]').first.click()
    page.locator('[data-action="study-start"]').first.click()
    page.locator("#study-seen").click()
    return identifier


def test_the_depth_is_chosen_with_the_goal_and_stands_in_the_plan(deep, page):  # noqa: F811
    deep.show().click()
    trigger = page.locator('.inline-select-trigger[data-select="study-goal-depth"]')
    expect(trigger).to_have_text("Глубина: обычно")  # "Обычно" alone would say nothing
    assert trigger.get_attribute("aria-label") == "Глубина: обычно"
    trigger.click()
    expect(page.get_by_role("option")).to_have_count(3)
    expect(page.get_by_role("option", name="Подробно")).to_contain_text("до 12 заданий")
    page.get_by_role("option", name="Кратко").click()
    expect(trigger).to_have_text("Глубина: кратко")
    page.locator("#study-goal").fill("Считать в уме")
    page.locator("#study-goal").press("Enter")
    deep.heard()
    expect(page.locator("#study-top .st-facts")).to_contain_text("Кратко")
    [course] = deep.hub.load().values()
    assert course["depth"] == "brief"
    expect(page.locator("#study-road .st-road > li")).to_have_count(2)  # four weeks of the usual depth
    page.locator('[data-action="study-accept"]').click()
    deep.heard()
    expect(page.locator("#study-today, .st-today").first).to_contain_text("Тема 1")
    # In the course it can be changed, and the lesson that waits follows.
    choose(page, "study-course-depth", "Подробно")
    deep.heard()
    assert deep.hub.course(course["id"])["depth"] == "thorough"
    expect(page.locator(".st-today .st-parts")).to_contain_text("12")


def test_the_plan_of_the_usual_depth_says_nothing_of_it(deep, page):  # noqa: F811
    deep.show().click()
    page.locator("#study-goal").fill("Считать в уме")
    page.locator("#study-goal").press("Enter")
    deep.heard()
    expect(page.locator("#study-top .st-facts")).to_be_visible()
    expect(page.locator("#study-top .st-facts")).not_to_contain_text("Глубина")


def test_in_a_lesson_the_step_is_made_brief_or_thorough(deep, page):  # noqa: F811
    in_lesson(deep, page)
    card, line = page.locator("#study-task"), page.locator("#study-task .st-takes")
    expect(line).to_have_text("8 заданий на эту тему")
    expect(page.locator("#study-depth-usual")).to_have_attribute("aria-pressed", "true")
    page.locator("#study-depth-brief").click()
    expect(card).to_contain_text("Кратко. Сложить")
    expect(line).to_have_text("4 задания на эту тему")
    expect(page.locator("#study-depth-brief")).to_be_focused()  # the keyboard stays where it was
    expect(card.locator(".st-before")).to_contain_text("Сколько будет, если сложить два раза?")
    page.locator("#study-depth-thorough").click()
    expect(card).to_contain_text("Подробно. Сложить")
    expect(card.locator(".st-example")).to_have_count(2)
    expect(card.locator(".st-example").nth(1)).to_contain_text("Сравни")
    deep.heard()
    expect(line).to_have_text("12 заданий на эту тему · своими словами: 2")
    # Pressed once more, it asks nothing.
    asked = len(deep.models.asked)
    page.locator("#study-depth-thorough").click()
    page.wait_for_timeout(150)
    assert len(deep.models.asked) == asked


def test_while_the_teacher_writes_the_old_explanation_stays_and_that_is_said(deep, page):  # noqa: F811
    in_lesson(deep, page)
    page.evaluate("() => { window.held = new Promise((done) => { window.release = done; }); }")
    hold, real = threading.Event(), deep.hub.explained

    def slow(*args, **more):
        hold.wait(20)
        return real(*args, **more)
    deep.hub.explained = slow
    # The page asks, and its answer comes when the Teacher is ready: meanwhile the page is looked at.
    page.evaluate("() => { const was = window.fixtureAnswer; window.fixtureAnswer = async (method, args) => { if (JSON.parse(args).action === 'depth') await window.held; return was(method, args); }; }")
    page.locator("#study-depth-thorough").click()
    expect(page.locator("#study-task .st-takes")).to_contain_text("Учитель пишет объяснение")
    expect(page.locator("#study-task .st-idea")).to_contain_text("Обычно. Сложить")
    expect(page.locator("#study-depth-thorough")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#study-depth-brief")).to_be_disabled()
    hold.set()
    page.evaluate("window.release()")
    expect(page.locator("#study-task .st-idea")).to_contain_text("Подробно. Сложить")


def test_a_lesson_can_be_gone_on_with_while_more_tasks_are_made_for_it(deep, page):  # noqa: F811
    identifier = in_lesson(deep, page)
    page.locator('[data-action="study-pause"]').click()
    expect(page.locator('[data-action="study-start"]')).to_be_visible()
    busy = {**deep.hub.news(identifier), "job": {"course": identifier, "kind": "depth", "role": "compose", "step": "", "done": 0, "need": 4, "made": 0, "thrown": 0, "began": 0, "ahead": False}}
    tell = lambda: page.evaluate("(payload) => window.__fixture.send('study', payload)", busy)  # noqa: E731
    tell()
    expect(page.locator('[data-action="study-start"]')).to_have_text("Продолжить")
    page.locator('[data-action="study-start"]').click()
    expect(page.locator("#study-task .st-takes")).to_have_text("8 заданий на эту тему")
    tell()
    expect(page.locator("#study-task .st-takes")).to_have_text("8 заданий на эту тему · ещё готовятся")
