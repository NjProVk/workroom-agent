"""The check of what is known already, as the learner goes through it: over the app's own code, only the models are played
(test_study_probe_hub.Many)."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services import external_models  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_study_page import world  # noqa: F401,E402 (fixture)
from test_study_probe_hub import Many  # noqa: E402


def follow(world, page):  # noqa: F811
    """The page asks and is told in the order in which it happens: what the app has said since the last time, and no older word."""
    told = [0]

    def heard():
        page.wait_for_timeout(40)  # what was pressed is on its way
        world.settle()
        news, told[0] = [one for one in world.told[max(told[0], world.since):] if one["type"] == "study"][-1:], len(world.told)
        for event in news:
            page.evaluate("(payload) => window.__fixture.send('study', payload)", event["payload"])
        page.wait_for_timeout(20)
    world.heard = heard


@pytest.fixture
def many(world, page, monkeypatch):  # noqa: F811
    world.models = Many()
    monkeypatch.setattr(external_models, "ask", world.models)
    follow(world, page)
    return world


def begin(world, page, goal="Считать в уме"):  # noqa: F811
    """A course whose learner wants to be checked, chosen by hand."""
    world.show().click()
    page.locator("#study-choices .inline-select-trigger").first.click()
    page.get_by_role("option", name=re.compile("Проверь меня")).click()
    page.locator("#study-goal").fill(goal)
    page.locator("#study-goal").press("Enter")
    world.heard()


def solve(world, page, known, most=99):  # noqa: F811
    """The check gone through at the screen by somebody who knows the first so many steps; how many tasks it took."""
    count = 0
    while count < most and page.locator("#study-dunno").count():
        step = int(re.search(r"Шаг (\d+) из", page.locator(".st-task-head").inner_text())[1])
        if step <= known:
            page.locator("#study-answer").fill(str(int(re.search(r"будет (\d+) \+ 7", page.locator(".st-text").inner_text())[1]) + 7))
            page.locator("#study-sure").click()
        else:
            page.locator("#study-dunno").click()
        count += 1
        world.heard()
    return count


def test_from_the_level_to_the_first_lesson(many, page):  # noqa: F811
    many.show().click()
    page.locator("#study-choices .inline-select-trigger").first.click()
    choice = page.get_by_role("option", name=re.compile("Проверь меня"))
    expect(choice).to_contain_text("Уберу из плана то, что ты уже знаешь")
    choice.click()
    expect(page.locator("#study-choices .inline-select-trigger").first).to_have_text("Проверь меня")
    page.locator("#study-goal").fill("Считать в уме")
    page.locator("#study-goal").press("Enter")
    many.heard()
    root = page.locator("#study-root")
    expect(root.locator("h1")).to_have_text("Проверка перед курсом")
    expect(root.locator("#study-probe-end")).to_have_text("Без проверки")
    expect(root.locator(".st-key b")).to_have_text("Задание 1, осталось не больше 9")
    expect(page.locator("#study-answer")).to_be_focused()
    solve(many, page, known=7, most=1)
    # Whether it was right is not said, and the way of the check shows it goes on to something harder.
    expect(root.locator("#study-probe-end")).to_have_text("Хватит, покажи итог")
    expect(root.locator("#study-task .st-verdict")).to_have_count(0)
    expect(root.locator(".st-way")).to_have_attribute("aria-label", re.compile(r"знаешь: 0, скорее всего знаешь: [5-7], пока нет: 0, [5-7] из 12"))
    expect(page.locator("#study-answer")).to_be_focused()
    solve(many, page, known=7)
    expect(root.locator("h1")).to_have_text("Вот с чего начнём")
    expect(root.locator(".st-facts")).to_contain_text(re.compile(r"12\s*5"))
    found = root.locator("#study-found")
    expect(found.locator("h3")).to_have_text(["Знаешь · 1", "Скорее всего знаешь · 6", "Новое · 5"])
    expect(found.locator("li", has_text="Тема 7")).to_contain_text("верно 2 из 2")
    expect(found.locator("li", has_text="Тема 3")).to_contain_text("не проверено")
    expect(root.locator("#study-road .st-step")).to_have_text(["Тема 8", "Тема 9", "Тема 10", "Тема 11", "Тема 12"])
    root.get_by_role("button", name="Начать учиться").click()
    many.heard()
    expect(root.locator("#study-today")).to_contain_text("Тема 8")
    # What was known before the course stands by itself, and is not called proved where nobody asked.
    first = root.locator("#study-road li").first
    expect(first.locator("b")).to_have_attribute("title", "Знаешь и так")
    expect(first.locator(".st-step.likely")).to_have_count(6)
    expect(first.locator(".st-step.holds")).to_have_text(re.compile("Тема 7"))
    expect(root.locator("#study-numbers .st-bar")).to_contain_text("6скорее всего знаешь")


def test_the_outcome_is_the_learners_to_change(many, page):  # noqa: F811
    begin(many, page)
    solve(many, page, known=7)
    row = page.locator("#study-found li", has_text="Тема 7")
    row.get_by_role("button", name="Вернуть").click()
    many.heard()
    expect(row).to_contain_text("снова в плане")
    expect(page.locator("#study-road .st-step").first).to_have_text("Тема 7")
    row.get_by_role("button", name="Убрать").click()
    many.heard()
    expect(row).to_contain_text("верно 2 из 2")
    # Every answer with the right one and the way to it; a wrong task proves nothing.
    page.get_by_role("button", name="Открыть разбор").click()
    answers = page.locator(".st-answers > li")
    expect(answers.first).to_be_visible()
    unknown = page.locator(".st-answers > .opened").first
    expect(unknown).to_contain_text("Верно")
    expect(unknown.locator("details")).to_have_attribute("open", "")
    before = answers.count()
    page.locator(".st-answers > .right", has_text="Шаг 7").first.get_by_role("button", name="В задании ошибка").click()
    page.get_by_role("button", name="Выбросить").click()
    many.heard()
    expect(answers).to_have_count(before - 1)
    expect(page.locator("#study-found h3").first).to_have_text("Скорее всего знаешь · 7")
    page.get_by_role("button", name="Оставить весь план").click()
    many.heard()
    expect(page.locator("#study-road .st-step")).to_have_count(12)
    expect(page.get_by_role("button", name="Начать учиться")).to_be_visible()


def test_things_done_by_hand_are_asked_by_word(many, page):  # noqa: F811
    many.models.kind, many.models.by, many.models.count = "hands", ["do"], 6
    begin(many, page, "Гитара")
    card = page.locator("#study-task")
    expect(card).to_contain_text("Вопросы 1–4 из 6")
    expect(page.locator("#study-probe-how")).to_contain_text("верит тебе на слово")
    expect(page.locator(".st-way")).to_have_count(0)
    for step, name in ((1, "Да, легко"), (2, "Да, легко"), (3, "С трудом")):
        card.locator("fieldset").nth(step - 1).locator("label", has_text=name).click()
    page.get_by_role("button", name="Далее").click()
    # What is missing is said where it is missing, and nothing that was ticked is lost.
    expect(card.locator("fieldset").nth(3)).to_contain_text("Ответь и на этот вопрос")
    expect(page.locator(".toast")).to_have_count(0)
    expect(card.locator("input:checked")).to_have_count(3)
    # By the keyboard: the arrows go through the three answers.
    page.locator("#study-say-s4-yes").focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(page.locator("#study-say-s4-no")).to_be_checked()
    expect(card.locator(".field-wrong")).to_have_count(0)
    page.get_by_role("button", name="Далее").click()
    many.heard()
    expect(card).to_contain_text("Вопросы 5–6 из 6")
    card.get_by_role("button", name="Назад").click()
    many.heard()
    expect(card.locator("input:checked")).to_have_count(4)
    page.get_by_role("button", name="Далее").click()
    many.heard()
    for step in (5, 6):
        page.locator(f"#study-say-s{step}-no").check(force=True)
    page.get_by_role("button", name="Далее").click()
    many.heard()
    expect(page.locator("#study-found h3")).to_have_text(["Скорее всего знаешь · 2", "Шатко · 1", "Новое · 3"])
    expect(page.locator("#study-found")).to_contain_text("по твоим словам")
    expect(page.locator("#study-road .st-step.short")).to_have_text(re.compile("Тема 3"))


def test_without_a_model_the_check_can_be_left_out_and_begun_later(many, page):  # noqa: F811
    import httpx

    def off():
        raise httpx.ConnectError("off")
    many.models.before = [None, off]
    begin(many, page)
    making = page.locator("#study-making")
    expect(making).to_contain_text("Проверка не получилась")
    expect(making).to_contain_text("Сервер модели не отвечает")
    making.get_by_role("button", name="Без проверки").click()
    many.heard()
    offer = page.locator("#study-road .st-offer")
    expect(offer).to_contain_text("Часть этого уже знаешь?")
    offer.get_by_role("button", name="Проверить, что я знаю").click()
    many.heard()
    expect(page.locator(".st-key b")).to_have_text("Задание 1, осталось не больше 9")


def test_a_check_that_was_left_waits_on_the_start_page(many, page):  # noqa: F811
    begin(many, page)
    solve(many, page, known=7, most=2)
    identifier = next(iter(many.hub.load()))
    page.reload()
    many.show().click()
    card = page.locator(".st-course")
    expect(card).to_contain_text("Проверка не закончена")
    card.get_by_role("button", name="Продолжить").click()
    expect(page.locator(".st-key b")).to_have_text("Задание 3, осталось не больше 7")
    assert many.hub.progress(many.hub.course(identifier)).kept("probe")["state"] == "going"


def test_whoever_knows_all_of_it_is_offered_a_harder_plan(many, page):  # noqa: F811
    begin(many, page)
    solve(many, page, known=12)
    root = page.locator("#study-root")
    expect(root.locator("h1")).to_have_text("Ты это уже знаешь")
    expect(root.locator("#study-actions .primary")).to_have_text("Составить план труднее")
    expect(root.get_by_role("button", name="Начать учиться")).to_have_count(0)
    root.locator("#study-actions .primary").click()
    many.heard()
    expect(root.locator("#study-road .st-step")).to_have_count(12)
    expect(root.get_by_role("button", name="Начать учиться")).to_be_visible()


def test_in_the_middle_of_a_course_the_check_is_asked_for_and_changes_nothing_by_itself(many, page):  # noqa: F811
    identifier = many.course()
    many.show().click()
    page.locator(f'[data-id="{identifier}"]').click()
    page.get_by_role("button", name="Проверить, где я сейчас").click()
    many.heard()
    root = page.locator("#study-root")
    expect(root.locator("h1")).to_have_text("Проверка: где ты сейчас")
    expect(page.locator("#study-probe-how")).to_contain_text("Начинаем там, где ты сейчас")
    expect(root.locator("#study-probe-end")).to_have_text("Отмена")
    solve(many, page, known=5)
    expect(root.locator("h1")).to_have_text("Вот где ты сейчас")
    expect(root.locator(".st-facts")).to_contain_text(re.compile(r"Шагов впереди\s*12\s*7"))
    root.get_by_role("button", name="Оставить как было").click()
    many.heard()
    expect(root.locator("#study-today")).to_contain_text("Тема 1")
    expect(root.locator(".st-step.likely, .st-step.holds")).to_have_count(0)
    page.get_by_role("button", name="Проверить, где я сейчас").click()
    many.heard()
    solve(many, page, known=5)
    root.get_by_role("button", name="Учиться дальше").click()
    many.heard()
    expect(root.locator("#study-today")).to_contain_text("Тема 6")


def test_a_choice_is_answered_with_the_keys_and_an_empty_answer_is_none(many, page):  # noqa: F811
    import json

    class Choosing(Many):
        by = ["choose"]

        def probe(self, system, user):
            rows = json.loads(super().probe(system, user))["tasks"]
            return json.dumps({"tasks": [{"step": row["step"], "kind": "choose", "text": f"Шаг {row['step']}, {row['text'][-9:]} Сколько?", "options": ["один", "два", "три", "четыре"], "answer": "три", "steps": ["Три."], "hints": []} for row in rows]}, ensure_ascii=False)

        def blind(self, _system, _user):
            return '{"answer": "три", "also": [], "problem": null}'
    many.models.__class__ = Choosing
    begin(many, page)
    card = page.locator("#study-task")
    page.locator("#study-sure").click()
    expect(card.locator(".st-verdict")).to_contain_text("Сначала ответь")
    expect(page.locator(".st-key b")).to_have_text("Задание 1, осталось не больше 9")
    page.keyboard.press("3")
    expect(card.locator(".st-option").nth(2)).to_have_attribute("aria-pressed", "true")
    page.locator("#study-sure").click()
    many.heard()
    expect(page.locator(".st-key b")).to_have_text("Задание 2, осталось не больше 8")
