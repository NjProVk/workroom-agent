"""The learning tab over the app's own code: from a goal to a plan with its team, a lesson with its tasks, and what holds.
Only the models are played here, and they make mistakes (test_study_hub.Models)."""
import json
import re
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services import external_models, study  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_mirror_page import seen  # noqa: E402
from test_qt_bridge import bridge_with_chat, spin_until  # noqa: E402
from test_study_hub import STEPS, Models, Reply  # noqa: E402

DAY = 86400


class World:
    """The page, the app behind it, and the models of the team."""

    def __init__(self, page, app, bridge):  # noqa: F811
        self.page, self.app, self.bridge, self.hub, self.models = page, app, bridge, bridge.study, Models()
        self.told, self.answers, self.since = [], {}, 0
        bridge.changed.connect(lambda raw: self.told.append(json.loads(raw)))
        bridge.response.connect(lambda raw: self.answers.update({json.loads(raw)["id"]: json.loads(raw)}))
        page.expose_function("fixtureAnswer", self.answer)
        # What was pressed and has no answer yet: a slow machine takes its time to bring it here.
        page.evaluate("""() => { const ask = window.fixtureAnswer; window.asking = 0;
          window.fixtureAnswer = async (...asked) => { window.asking += 1; try { return await ask(...asked); } finally { window.asking -= 1; } }; }""")

    def answer(self, method, args):
        self.answers.pop("p", None)
        self.bridge.request(json.dumps({"id": "p", "method": method, "args": json.loads(args)}))
        spin_until(self.app, lambda: "p" in self.answers, timeout=20)
        answer, self.since = self.answers["p"], len(self.told)  # what the app said before that is older than the answer
        return json.dumps({"error": answer.get("error"), "result": answer.get("result"), "wrong": answer.get("wrong")})

    def settle(self):
        self.page.wait_for_function("() => !window.asking")
        spin_until(self.app, lambda: self.hub.worker is None and not self.hub.threads, timeout=30)
        self.app.processEvents()  # the last thing it told, a moment before it was done

    def heard(self):
        """What the app told the page meanwhile."""
        self.settle()
        for event in [one for one in self.told if one["type"] == "study"][-1:]:
            self.page.evaluate("(payload) => window.__fixture.send('study', payload)", event["payload"])

    def show(self, **settings):
        self.page.evaluate("(more) => { window.fixtureAnswers = ['study', 'library']; const f = window.__fixture; Object.assign(f.settings, { study: true, project_library: true, ...more }); f.send('settings', f.settings); }", settings)
        return self.page.locator("#study-link")

    def course(self, begin=True):
        """A course whose first lesson is ready."""
        identifier = self.hub.begin({"goal": "Считать в уме", "level": "new", "minutes": 25, "days": 4})["draft"]
        self.settle()
        if begin:
            self.hub.accept({"id": identifier})
            self.settle()
        return identifier

    def lesson(self, *rows, **course):
        """A lesson of these very tasks, begun."""
        identifier = self.course(begin=False)
        kept = {**self.hub.course(identifier), "state": "going", **course}
        self.hub.save(kept)
        progress = self.hub.progress(kept)
        tasks = [study.clean_task(row, "s1", kept) for row in rows]
        progress.add(tasks)
        progress.save_lesson({"id": study.fresh("l"), "minutes": 25, "made": time.time(), "began": time.time(), "spent": 0.0, "at": {"stage": 0, "task": 0}, "done": {}, "instead": {},
                              "stages": [{"kind": "practice", "step": "s1", "tasks": [task["id"] for task in tasks]}, {"kind": "result"}]}, "going")
        self.show().click()
        self.page.locator(f'[data-id="{identifier}"]').click()
        self.page.locator("#study-today").get_by_role("button", name="Продолжить").click()
        return identifier, tasks

    def last(self, identifier):
        return self.hub.progress(self.hub.course(identifier)).tries()[-1]


@pytest.fixture
def world(page, tmp_path, monkeypatch):  # noqa: F811
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "ru", "ollama_host": "http://127.0.0.1:9/v1", "model": "qwen3.6-27b", "api_provider": "llamacpp", "study_ahead": False})
    bridge.schedule_timer.stop()
    made = World(page, app, bridge)
    monkeypatch.setattr(external_models, "ask", made.models)
    monkeypatch.setattr(external_models, "provider_of", lambda *_args, **_more: "llamacpp")
    yield made
    bridge.close()


def test_from_a_goal_to_a_lesson(world, page):  # noqa: F811
    world.show().click()
    tab = page.locator("#study-tab-content")
    expect(page.locator(".study-tab")).to_have_class("surface-tab agent-tab study-tab active")
    expect(tab.locator("h1")).to_have_text("Чему хочешь научиться?")
    expect(tab.locator("#study-courses")).to_contain_text("Курсов пока нет")
    tab.locator("#study-goal").press("Enter")
    expect(tab.locator(".field-wrong")).to_contain_text("Напиши, чему хочешь научиться")
    tab.locator("#study-goal").fill("Считать в уме")
    tab.locator("#study-goal").press("Enter")
    expect(tab.locator("h1")).to_have_text("Составляю план")
    world.heard()
    expect(tab.locator("h1")).to_have_text("Устный счёт")
    expect(tab.locator(".st-step")).to_have_count(len(STEPS))
    expect(tab.locator(".st-role")).to_have_count(4)
    expect(tab.locator("#study-who")).to_contain_text("само приложение")
    tab.get_by_role("button", name="Начать учиться").click()
    world.heard()
    expect(tab.locator("#study-today")).to_contain_text("Урок готов")
    # What the lesson is about, and what comes of it.
    expect(tab.locator("#study-today h2")).to_have_text("Сложение")
    expect(tab.locator("#study-today")).to_contain_text("Результат: складывает числа")
    expect(tab.locator("#study-today")).to_contain_text("новая тема")
    tab.get_by_role("button", name="Начать урок").click()
    expect(tab.locator("#study-task h1")).to_have_text("Сложение")
    expect(tab.locator("#study-name")).to_have_text("СложениеУстный счёт")
    expect(tab.locator(".st-idea")).to_have_count(0)
    tab.get_by_role("button", name="Открыть объяснение").click()
    expect(tab.locator(".st-idea")).to_contain_text("Сложить значит собрать вместе")


# Each way of trying a thing ------------------------------------------------------------------------------------------------
def test_an_answer_is_chosen_and_the_keys_work_too(world, page):  # noqa: F811
    identifier, [task] = world.lesson({"kind": "choose", "text": "Что больше всего?", "options": ["одна вторая", "две трети", "три четверти"], "answer": 2, "hints": ["Приведи к двенадцатым"], "steps": ["6/12, 8/12, 9/12"]})
    card = page.locator("#study-task")
    expect(card.locator(".st-option")).to_have_count(3)
    # Nothing on the page says which one it is.
    assert "6/12" not in card.inner_html() and "Приведи" not in card.inner_html()
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Сначала ответь")
    card.locator(".st-option", has_text="две трети").click()
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Пока неверно")
    expect(card.locator(".st-verdict")).to_contain_text("Казалось, что точно")
    world.settle()
    expect(card.locator(".st-verdict")).to_contain_text("Посмотри, что стоит в скобках")  # nobody foresaw it: the Teacher
    expect(card.locator(".st-option.wrong")).to_have_text(re.compile("две трети"))
    page.locator("#study-root").press(str(task["options"].index("три четверти") + 1))
    expect(card.locator('.st-option[aria-pressed="true"]')).to_contain_text("три четверти")
    card.get_by_role("button", name="Кажется").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    expect(card.locator(".st-option.right")).to_contain_text("три четверти")
    expect(page.locator("#study-next")).to_be_focused()
    first, second = world.hub.progress(world.hub.course(identifier)).tries()
    assert (first["verdict"], first["first"], first["sure"]) == ("wrong", 1, 1) and (second["verdict"], second["first"], second["sure"]) == ("right", 0, 0)


def test_things_are_put_in_order_and_taken_back(world, page):  # noqa: F811
    identifier, _tasks = world.lesson({"kind": "order", "text": "Расставь действия по порядку", "items": ["скобки", "умножение", "сложение"], "steps": []})
    card = page.locator("#study-task")
    pool, chosen = card.locator(".st-pool .st-option"), card.locator(".st-order .st-option")
    expect(pool).to_have_count(3)
    for name in ("умножение", "скобки", "сложение"):
        pool.filter(has_text=name).click()
    expect(chosen).to_have_text(["умножение", "скобки", "сложение"])
    chosen.first.click()
    expect(chosen).to_have_text(["скобки", "сложение"])
    pool.filter(has_text="умножение").click()  # taken out to stand elsewhere: it does not go back to where it was
    expect(chosen).to_have_text(["скобки", "сложение", "умножение"])
    chosen.last.click()
    chosen.last.click()
    pool.filter(has_text="умножение").click()
    pool.filter(has_text="сложение").click()
    expect(page.locator("#study-sure")).to_be_focused()  # all are placed: Enter answers
    page.keyboard.press("Enter")
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    assert json.loads(world.last(identifier)["typed"]) == ["скобки", "умножение", "сложение"]


PIECES = {
    "things": {"kind": "order", "text": "Расставь по порядку", "items": ["Сначала скобки, потому что в них стоит то, что считается отдельно от остального выражения", "умножение", "сложение и вычитание слева направо", "ответ"]},
    "lines": {"kind": "order", "text": "Расставь строки: программа выводит 0, 1, 2 и слово Готово.", "items": ["for i in range(3):", "    print(i)", 'print("Готово")']},
    "words": {"kind": "build", "text": "Собери фразу: я живу здесь с 2019 года.", "items": ["I", "have", "lived", "here", "since", "2019", "with my brother", "and our two dogs"], "extra": ["for", "am living"]},
    "program": {"kind": "build", "text": "Собери программу, которая выводит 5.", "items": ["a = 2", "b = 3", "print(a + b)"], "extra": ["print(a * b)"]},
}


@pytest.mark.parametrize("width", [1280, 760])
@pytest.mark.parametrize("name", PIECES)
def test_no_piece_moves_while_an_answer_is_put_together(world, page, name, width):  # noqa: F811
    """What was taken leaves its place empty, and the answer has room for all from the start. A double click takes one."""
    steps = [{"id": f"s{n}", "title": f"Шаг {n}", "can": "выводит числа", "about": "", "kind": "computer" if name in ("lines", "program") else "skill", "by": ["order"], "needs": [], "week": 1, "risk": ""} for n in (1, 2, 3)]
    page.set_viewport_size({"width": width, "height": 900})
    world.lesson(PIECES[name], steps=steps)
    pool = page.locator("#study-task :is(.st-pool, .st-tiles) > button")
    expect(pool.first).to_be_visible()
    places = lambda: [one.bounding_box() for one in [*pool.all(), page.locator("#study-sure")]]  # noqa: E731
    before, chosen = places(), page.locator('#study-task [data-action="study-unorder"]')
    for number, at in enumerate(range(pool.count() - 1, -1, -1), 1):
        pool.nth(at).scroll_into_view_if_needed()
        box, seen = pool.nth(at).bounding_box(), places()
        page.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        expect(chosen).to_have_count(number)
        assert places() == seen, (name, number)
        if PIECES[name]["kind"] == "build":  # as high in the answer as it was among the others, however much room there is
            assert chosen.last.bounding_box()["height"] == box["height"]
    assert len(before) == pool.count() + 1


def test_the_keyboard_goes_on_to_the_next_piece(world, page):  # noqa: F811
    """Enter after Enter takes one after another, and does not answer with half a phrase."""
    world.lesson(PIECES["words"])
    pool, chosen = page.locator("#study-task .st-tiles > button"), page.locator("#study-task .st-tray button")
    names = pool.all_inner_texts()
    pool.nth(2).focus()
    page.keyboard.press("Enter")
    expect(pool.nth(3)).to_be_focused()
    page.keyboard.press("Enter")
    expect(chosen).to_have_text(names[2:4])
    expect(pool.nth(4)).to_be_focused()
    chosen.first.focus()
    page.keyboard.press("Enter")
    expect(pool.nth(2)).to_be_focused()  # put back, it is there to be taken again


def test_pairs_are_found(world, page):  # noqa: F811
    world.lesson({"kind": "match", "text": "Соедини слово и перевод", "pairs": [["cat", "кот"], ["dog", "собака"], ["bird", "птица"]]})
    card = page.locator("#study-task")

    def choose(left, right):
        card.locator(".st-pairs > div", has_text=left).locator(".inline-select-trigger").click()
        page.get_by_role("option", name=right, exact=True).click()
    choose("cat", "кот")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Сначала ответь")
    choose("dog", "птица")
    choose("bird", "собака")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Пока неверно")
    # What was chosen stays in its place for the next try.
    expect(card.locator(".inline-select-trigger")).to_have_text([re.compile("кот"), re.compile("птица"), re.compile("собака")])
    choose("dog", "собака")
    choose("bird", "птица")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")


def test_several_right_ones_are_chosen(world, page):  # noqa: F811
    world.lesson({"kind": "pick", "text": "Какие из этих чисел чётные?", "options": ["2", "3", "4", "5", "7", "9"], "answer": ["2", "4"], "hints": ["Раздели каждое на два."]})
    card = page.locator("#study-task")
    expect(card.locator(".st-eyebrow")).to_have_text("Выбери все верные: 2")
    pick = lambda text: card.locator(".st-option", has=page.locator("span", has_text=re.compile(f"^{text}$"))).click()  # noqa: E731
    pick("2")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Выбери ровно столько: 2")
    pick("3")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Пока неверно")
    expect(card.locator('.st-option[aria-pressed="true"]')).to_have_count(2)  # what was chosen stays for the next try
    pick("3")
    pick("4")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    expect(card.locator(".st-option.right")).to_have_count(2)


def test_gaps_are_filled_where_they_stand(world, page):  # noqa: F811
    world.lesson({"kind": "gaps", "text": "I have ___ here ___ 2019.", "answers": [["been", "lived"], ["since"]], "hints": ["Когда это началось?"]})
    card = page.locator("#study-task")
    gaps = card.locator(".st-gap")
    expect(gaps).to_have_count(2)
    expect(gaps.nth(0)).to_have_accessible_name("Пропуск 1")
    gaps.nth(0).fill("been")
    gaps.nth(0).press("Enter")
    expect(gaps.nth(1)).to_be_focused()
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Сначала ответь")
    gaps.nth(1).fill("for")
    gaps.nth(1).press("Enter")
    # What is right already is seen, and all that was written stays.
    expect(card.locator(".st-verdict")).to_contain_text("Пока неверно")
    expect(gaps.nth(0)).to_have_class(re.compile("right"))
    expect(gaps.nth(1)).to_have_class(re.compile("wrong"))
    expect(gaps.nth(0)).to_have_value("been")
    gaps.nth(1).fill("since")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    expect(card.locator(".st-gap-told b")).to_have_text(["been", "since"])


def test_a_program_looks_like_one(world, page):  # noqa: F811
    """Its lines keep their spaces and stand in letters of one width; what is said about it does not."""
    steps = [{"id": f"s{n}", "title": f"Шаг {n}", "can": "выводит текст", "about": "", "kind": "computer", "by": ["type"], "needs": [], "week": 1, "risk": ""} for n in (1, 2, 3)]
    world.lesson({"kind": "gaps", "text": "Заполни пропуски, чтобы программа вывела числа от 0 до 2.\n\nfor i in ___(3):\n    ___(i)", "answers": [["range"], ["print"]]},
                 {"kind": "choose", "text": "Выбери строку, которая выведет Да.", "options": ['print("Да")', 'Print("Да")', "print(Да)"], "answer": 'print("Да")'}, steps=steps)
    card = page.locator("#study-task")
    expect(card.locator(".st-text p")).to_have_count(2)
    expect(card.locator(".st-text p.code")).to_have_count(1)
    assert "\n    " in card.locator(".st-text p.code").evaluate("(node) => [...node.childNodes].map((one) => one.nodeName === 'BR' ? '\\n' : one.nodeName === 'INPUT' ? '_' : one.textContent).join('')")
    card.locator(".st-gap").nth(0).fill("range")
    card.locator(".st-gap").nth(1).fill("Print")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("посмотри")  # another case: worth another look, and no mistake yet
    card.locator(".st-gap").nth(1).fill("print")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    page.locator("#study-next").click()
    expect(card.locator(".st-option code")).to_have_count(3)


def test_a_number_without_its_point_is_almost_right(world, page):  # noqa: F811
    steps = [{"id": f"s{n}", "title": f"Шаг {n}", "can": "выводит число", "about": "", "kind": "computer", "by": ["number"], "needs": [], "week": 1, "risk": ""} for n in (1, 2, 3)]
    world.lesson({"kind": "number", "text": "Что выведет команда?\n\nprint(12 / 4)", "answer": "3.0", "check": {"kind": "number", "expr": "12/4", "answer": "3.0"},
                  "traps": [{"answer": "3", "say": "Деление всегда даёт число с точкой."}]}, steps=steps)
    card = page.locator("#study-task")
    card.locator("#study-answer").fill("3")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict.almost")).to_contain_text("число верное")  # nothing about letters
    expect(card.locator(".st-verdict")).to_contain_text("Деление всегда даёт число с точкой.")
    card.locator("#study-answer").fill("3.0")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")


def test_a_program_is_put_together_line_by_line(world, page):  # noqa: F811
    """One line under another, each with the spaces it begins with; and so is the answer, under its name."""
    steps = [{"id": f"s{n}", "title": f"Шаг {n}", "can": "выводит числа", "about": "", "kind": "computer", "by": ["order"], "needs": [], "week": 1, "risk": ""} for n in (1, 2, 3)]
    rows = ["for i in range(3):", "    print(i)", 'print("Готово")']
    world.lesson({"kind": "order", "text": "Расставь строки: программа выводит 0, 1, 2 и слово Готово.", "items": rows},
                 {"kind": "build", "text": "Собери программу, которая выводит 5.", "items": ["a = 2", "b = 3", "print(a + b)"], "extra": ["print(a * b)"]},
                 {"kind": "choose", "text": "Какая программа выведет 0, 1 и 2?\n\nСравни начала строк. Вот как выглядит вызов:\nprint(5)\nОн выводит пять.", "options": ["for i in range(3):\nprint(i)", "for i in range(3):\n    print(i)"], "answer": 1}, steps=steps)
    card = page.locator("#study-task")
    places = lambda look: [(round(box["x"]), round(box["y"])) for box in (one.bounding_box() for one in card.locator(look).all())]  # noqa: E731
    pool = places(".st-pool .st-option")
    assert len({x for x, _y in pool}) == 1 and len({y for _x, y in pool}) == 3
    for row in rows:
        card.locator(".st-pool .st-option", has_text=row.strip()).first.click()
    assert card.locator(".st-order code").all_text_contents() == rows
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    page.locator("#study-next").click()
    assert len({x for x, _y in places(".st-tiles .st-tile")}) == 1
    page.locator("#study-dunno").click()
    expect(card.locator(".st-answer pre")).to_have_text("a = 2\nb = 3\nprint(a + b)")
    page.locator("#study-next").click()
    assert card.locator(".st-option code").all_text_contents().count("for i in range(3):\n    print(i)") == 1
    # A line of a program among the words about it stands by itself.
    expect(card.locator(".st-text p.code")).to_have_text("print(5)")
    expect(card.locator(".st-text p")).to_have_count(4)


@pytest.mark.parametrize("text, parts", [
    ('Что покажет страница?\n\n<p id="greeting">Hello</p>\n<script>\n  document.title = "Bye";\n</script>', ["", "code"]),
    ("Кого вернёт запрос?\n\nSELECT name\nFROM users\nWHERE age > 18", ["", "code"]),
    ("Запусти команду:\ngit commit -m first\nЧто она сделает?", ["", "code", ""]),
    ("Из таблицы выбери имена.\nОтвет запиши сам: одно слово.", [""]),
    ("Example:\nprint(5)", ["", "code"]),
    ("Что покажет программа?\n\nfor i in range(2):\n    if i:\n        print(i)\n    else:\n        print(\"нет\")", ["", "code"]),
])
def test_tags_queries_and_commands_are_told_from_words(world, page, text, parts):  # noqa: F811
    steps = [{"id": f"s{n}", "title": f"Шаг {n}", "can": "", "about": "", "kind": "computer", "by": ["type"], "needs": [], "week": 1, "risk": ""} for n in (1, 2, 3)]
    world.lesson({"kind": "type", "text": text, "answer": "ответ"}, steps=steps)
    expect(page.locator("#study-task .st-text p").first).to_be_visible()
    assert page.locator("#study-task .st-text p").evaluate_all("(rows) => rows.map((one) => one.className)") == parts


def test_a_phrase_is_built_out_of_pieces(world, page):  # noqa: F811
    world.lesson({"kind": "build", "text": "Скажи по-английски: я пошёл домой", "items": ["I", "went", "home"], "extra": ["go", "house"], "hints": ["Это уже было."]})
    card = page.locator("#study-task")
    tap = lambda text: card.locator(".st-tiles .st-tile", has_text=re.compile(f"^{text}$")).click()  # noqa: E731
    for piece in ("I", "go", "home"):
        tap(piece)
    expect(card.locator(".st-tray .st-tile")).to_have_text(["I", "go", "home"])
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Пока неверно")
    # One piece is changed for another where it stood: the phrase is not taken apart.
    card.locator(".st-tray .st-tile", has_text=re.compile("^go$")).click()
    expect(card.locator(".st-tray .st-hole")).to_have_count(1)
    tap("went")
    expect(card.locator(".st-tray .st-tile")).to_have_text(["I", "went", "home"])
    # Two side by side leave two places, and the last one none.
    card.locator(".st-tray .st-tile", has_text=re.compile("^went$")).click()
    card.locator(".st-tray .st-tile", has_text=re.compile("^I$")).click()
    tap("I")
    tap("went")
    card.locator(".st-tray .st-tile", has_text="home").click()
    expect(card.locator(".st-tray .st-hole")).to_have_count(0)
    tap("home")
    expect(card.locator(".st-tray .st-tile")).to_have_text(["I", "went", "home"])
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    expect(card.locator(".st-tiles")).to_have_count(0)


def test_a_whole_answer_is_written_and_a_sample_is_shown(world, page):  # noqa: F811
    world.lesson({"kind": "write", "text": "Напиши функцию, которая удваивает число", "points": ["принимает число", "отдаёт вдвое больше"], "sample": "def twice(n):\n    return 2 * n", "code": True, "hints": ["Умножь на два."]})
    card = page.locator("#study-task")
    field = card.locator("#study-answer")
    expect(field).to_have_class(re.compile("code"))
    field.fill("def f(x):\n    return x + x")
    card.get_by_role("button", name="Точно").click()
    world.settle()
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    expect(card.locator("pre.st-sample")).to_have_text("def twice(n):\n    return 2 * n")
    assert world.models.asked[-1]["role"] == "explained" and "return x + x" in world.models.asked[-1]["user"]


def test_i_dont_know_is_an_answer_too(world, page):  # noqa: F811
    """Without it one had to guess, and a guess that hit counted as learned."""
    identifier, tasks = world.lesson({"kind": "match", "text": "Соедини слово и перевод", "pairs": [["cat", "кот"], ["dog", "собака"], ["bird", "птица"]]},
                                     {"kind": "choose", "text": "Что больше всего?", "options": ["одна вторая", "две трети", "три четверти"], "answer": 2, "hints": ["Приведи к двенадцатым."]})
    card = page.locator("#study-task")

    def choose(left, right):
        card.locator(".st-pairs > div", has_text=left).locator(".inline-select-trigger").click()
        page.get_by_role("option", name=right, exact=True).click()
    choose("cat", "кот")
    choose("dog", "Не знаю")
    choose("bird", "собака")
    card.get_by_role("button", name="Точно").click()
    # What was known stands apart from what was not, and from what was mixed up.
    expect(card.locator(".st-verdict")).to_contain_text("Вот решение. Задание вернётся.")
    expect(card.locator(".st-verdict")).to_contain_text("Знаешь 1 из 3.")
    rows = card.locator(".st-pairs > div")
    expect(rows.locator("b")).to_have_text(["кот", "собака", "птица"])
    expect(rows.nth(0)).to_have_class("right")
    expect(rows.locator("del")).to_have_text(["собака"])
    expect(card.locator(".inline-select-trigger")).to_have_count(0)
    page.locator("#study-next").click()
    card.get_by_role("button", name="Не знаю").click()
    expect(card.locator(".st-verdict")).to_contain_text("Вот решение. Задание вернётся.")
    expect(card.locator(".st-option.right")).to_contain_text("три четверти")
    assert [(one["verdict"], one["first"]) for one in world.hub.progress(world.hub.course(identifier)).tries()] == [("opened", 1), ("opened", 1)]
    assert world.hub.progress(world.hub.course(identifier)).states(world.hub.course(identifier), time.time())["s1"]["right"] == 0


def test_a_formula_in_an_arabic_lesson_is_not_turned_round(world, page):  # noqa: F811
    world.lesson({"kind": "choose", "text": "حل المعادلة 5 + 2x = 9 الآن.", "options": ["الحل 1 - 2x = 3", "الحل 7 + x = 8", "لا شيء"], "answer": 1, "hints": ["اطرح 5 أولًا: 5 - 5 + 2x = 4"], "steps": ["ثم 4 / 2 = 2"], "why": "x = 2"})
    card = page.locator("#study-task")
    assert "5 + 2x = 9" in seen(card.locator(".st-text p")) and card.locator(".st-text p").text_content() == "حل المعادلة 5 + 2x = 9 الآن."
    whole = {one.text_content(): seen(one) for one in card.locator(".st-option span").all()}
    assert "1 - 2x = 3" in whole["الحل 1 - 2x = 3"] and "7 + x = 8" in whole["الحل 7 + x = 8"]


def test_a_word_with_a_slip_a_number_that_is_none_and_the_whole_solution(world, page):  # noqa: F811
    identifier, _tasks = world.lesson(
        {"kind": "type", "text": "Впиши перевод слова «кошка» на английский", "answer": "kitten", "steps": ["Просто слово"]},
        {"kind": "number", "text": "Сколько будет 40 + 2?", "answer": "42", "check": {"kind": "number", "expr": "40+2", "answer": "42"}, "hints": ["Сначала десятки"], "steps": ["40 + 2 = 42"]})
    card = page.locator("#study-task")
    page.locator("#study-answer").fill("kiten")
    page.keyboard.press("Enter")
    expect(card.locator(".st-verdict")).to_contain_text("посмотри ещё раз на буквы")
    assert not world.hub.progress(world.hub.course(identifier)).tries()  # a slip of a letter is no try
    page.locator("#study-answer").fill("kitten")
    page.keyboard.press("Enter")
    expect(card.locator(".st-verdict")).to_contain_text("Верно")
    expect(page.locator("#study-again")).to_contain_text("Когда это вернётся")
    page.keyboard.press("Enter")  # the focus is on "next"
    expect(card.locator(".st-text")).to_contain_text("40 + 2")
    expect(page.locator("#study-answer")).to_be_focused()
    page.keyboard.type("сорок два")
    page.keyboard.press("Enter")
    expect(card.locator(".st-verdict")).to_contain_text("Тут нужно число")
    card.locator("#study-hint").click()
    expect(card.locator(".st-help .open")).to_contain_text("Сначала десятки")
    card.locator("#study-solution").click()
    expect(card.locator(".st-verdict")).to_contain_text("Вот решение")
    expect(card.locator(".st-solution li")).to_have_text(["40 + 2 = 42"])
    expect(card.locator(".st-answer")).to_contain_text("42")
    page.get_by_role("button", name="Закончить урок").click()
    result = page.locator("#study-result")
    expect(result).to_contain_text("Урок пройден")
    expect(result.locator("dd")).to_have_text(["1", "0", "1", "1", "1"])
    page.keyboard.press("Enter")
    expect(page.locator("#study-numbers")).to_contain_text("50 %")
    expect(page.locator("#study-mistakes")).to_contain_text("Сложение")


def test_a_thought_in_ones_own_words_and_a_thing_done_away_from_the_screen(world, page):  # noqa: F811
    identifier, _tasks = world.lesson({"kind": "explain", "text": "Почему от перестановки сумма не меняется?", "points": ["Порядок не важен", "Считаем одно и то же"]},
                                      {"kind": "do", "text": "Сосчитай ступеньки до своей двери", "steps": []})
    card = page.locator("#study-task")
    world.models.explained = {"said": [True, False], "wrong": "", "say": "А что именно мы считаем?"}
    page.locator("#study-answer").fill("Потому что порядок не важен")
    page.locator("#study-answer").press("Control+Enter")
    expect(card.locator(".st-verdict")).to_contain_text("чего-то не хватает")
    expect(card.locator(".st-verdict")).to_contain_text("А что именно мы считаем?")
    world.models.explained = {"said": [True, True], "wrong": "", "say": "Верно, и коротко."}
    page.locator("#study-answer").fill("Порядок не важен: считаем одно и то же")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text("Верно, и коротко.")
    expect(card.locator(".st-answer")).to_contain_text("Считаем одно и то же")
    page.locator("#study-next").click()
    expect(card.locator(".st-row button").first).to_have_text("Получилось")
    card.get_by_role("button", name="Получилось").click()
    expect(card.locator(".st-verdict")).to_contain_text("Отмечено")
    assert world.last(identifier)["verdict"] == "said"


def test_a_wrong_task_is_thrown_out_and_the_lesson_goes_on(world, page):  # noqa: F811
    row = {"kind": "type", "text": "Впиши перевод слова «кошка»", "answer": "cat"}
    world.lesson(row, {**row, "text": "Впиши перевод слова «собака»", "answer": "dog"})
    page.locator("#study-task").get_by_role("button", name="В задании ошибка").click()
    page.get_by_role("button", name="Выбросить").click()
    expect(page.locator("#study-task .st-text")).to_contain_text("собака")
    page.get_by_role("button", name="Пауза").click()
    expect(page.locator("#study-thrown")).to_contain_text("Не прошло проверку")
    expect(page.locator("#study-today")).to_contain_text("Урок не закончен")


def test_the_teacher_is_asked_and_gives_nothing_away(world, page):  # noqa: F811
    world.lesson({"kind": "type", "text": "Впиши перевод слова «кошка» на английский", "answer": "kitten"})
    world.models.says = "Это слово kitten."
    page.locator("#study-talk").fill("Просто скажи")
    page.locator("#study-talk").press("Enter")
    lines = page.locator("#study-lines")
    expect(lines).to_contain_text("Просто скажи")
    world.settle()
    # The explanation stays, and the word itself opens with the answer.
    expect(lines).to_contain_text("Это слово ___.")
    expect(lines).to_contain_text("Вместо ответа здесь ___")
    expect(lines).not_to_contain_text("kitten")
    expect(page.locator("#study-talk")).to_have_value("")
    # What was being typed as the answer stays while the Teacher talks.
    page.locator("#study-answer").fill("kit")
    page.locator("#study-talk").fill("А на что похоже?")
    page.locator("#study-talk").press("Enter")
    world.settle()
    expect(lines.locator(".mine")).to_have_count(2)
    expect(page.locator("#study-answer")).to_have_value("kit")
    assert "kit\n" in world.models.asked[-1]["user"]  # the teacher sees what is written and not sent yet
    page.locator("#study-answer").fill("kitten")
    page.locator("#study-task").get_by_role("button", name="Точно").click()
    expect(lines).to_contain_text("Это слово kitten.")
    expect(lines).not_to_contain_text("___")


def test_what_is_right_in_other_words_is_taken_by_the_teacher(world, page):  # noqa: F811
    world.lesson({"kind": "type", "text": "Поздоровайся по-английски одним словом", "answer": "Hello"})
    world.models.fair = True
    page.evaluate("""() => { window.__said = []; new MutationObserver(() => window.__said.push(document.querySelector("#study-task .st-verdict")?.innerText || "")).observe(document.getElementById("study-task"), { childList: true, subtree: true }); }""")
    page.locator("#study-answer").fill("Hi")
    page.locator("#study-task").get_by_role("button", name="Точно").click()
    verdict = page.locator("#study-task .st-verdict")
    expect(verdict).to_contain_text("Верно")
    expect(verdict).to_contain_text("Ошибкой не считается")
    # It was not called wrong for a moment before somebody had looked.
    seen = page.evaluate("window.__said")
    assert any("Учитель смотрит" in one for one in seen) and not any("Пока неверно" in one for one in seen), seen


def test_a_mistake_is_explained_further_at_a_press(world, page):  # noqa: F811
    world.lesson({"kind": "type", "text": "Впиши перевод слова «кошка» на английский", "answer": "kitten"})
    card = page.locator("#study-task")
    page.locator("#study-answer").fill("dog")
    card.get_by_role("button", name="Точно").click()
    expect(card.locator(".st-verdict")).to_contain_text(world.models.says)
    world.models.says = "Это детёныш, а не любой зверь: puppy и kitten."
    card.get_by_role("button", name="Подробнее").click()
    expect(card.locator(".st-more")).to_contain_text("Это детёныш, а не любой зверь: puppy и ___.")
    expect(card.locator(".st-more")).to_contain_text("Вместо ответа здесь ___")
    expect(card.get_by_role("button", name="Подробнее")).to_have_count(0)


def test_a_question_leaves_its_field_at_once_and_comes_back_only_unanswered(world, page):  # noqa: F811
    world.lesson({"kind": "type", "text": "Впиши перевод слова «кошка» на английский", "answer": "kitten"})
    watch = """() => { window.__at = []; new MutationObserver(() => { const field = document.getElementById("study-talk");
        window.__at.push({ field: field.value, off: field.disabled, mine: document.querySelector("#study-lines .mine:last-of-type")?.innerText || "", waits: !!document.querySelector("#study-lines .spinner") }); })
        .observe(document.getElementById("study-teacher"), { childList: true, subtree: true }); }"""
    page.evaluate(watch)
    page.locator("#study-talk").fill("Ты человек?")
    page.locator("#study-talk").press("Enter")
    expect(page.locator("#study-lines")).to_contain_text(world.models.says)
    # While the answer is awaited the question stands in the talk, and the field is free for the next one.
    first = page.evaluate("window.__at[0]")
    assert first == {"field": "", "off": False, "mine": "Ты человек?", "waits": True}, first
    world.models.before = [Reply(status=401)] * 4
    page.locator("#study-talk").fill("А почему?")
    page.locator("#study-talk").press("Enter")
    expect(page.locator("#study-talk")).to_have_value("А почему?")
    expect(page.locator("#study-lines .mine")).to_have_count(1)


def test_the_next_question_is_written_while_the_teacher_answers(world, page):  # noqa: F811
    world.lesson({"kind": "gaps", "text": "I have ___ here ___ 2019.", "answers": [["been", "lived"], ["since"]], "hints": ["Когда это началось?"]})
    page.evaluate("""() => { const ask = window.fixtureAnswer; window.held = [];
      window.fixtureAnswer = (method, args) => { const told = ask(method, args); return new Promise((go) => window.held.push(() => told.then(go))); }; }""")
    field, later = page.locator("#study-talk"), lambda: (page.wait_for_function("window.held.length === 1"), page.evaluate("window.held.shift()()"))
    field.fill("Почему так?")
    field.press("Enter")
    page.keyboard.type("А ещё")
    page.keyboard.press("Control+a")
    later()
    expect(page.locator("#study-lines")).to_contain_text(world.models.says)
    page.keyboard.type("Почему нет?")
    expect(field).to_have_value("Почему нет?")
    # A gap is written over as well while the hint asked for before it comes.
    gap = page.locator('[data-study-gap="1"]')
    gap.fill("for")
    page.locator('#study-task [data-action="study-hint"]').click()
    gap.click()
    page.keyboard.press("Control+a")
    later()
    expect(page.locator("#study-task")).to_contain_text("Когда это началось?")
    page.keyboard.type("since")
    expect(gap).to_have_value("since")
    # Asked, and back to the task: the teacher's answer does not take the learner from it.
    field.fill("Ты здесь?")
    field.press("Enter")
    gap.click()
    page.keyboard.press("Control+a")
    page.keyboard.type("fo")
    later()
    expect(page.locator("#study-lines .mine")).to_have_count(2)
    page.wait_for_timeout(100)
    page.keyboard.type("r")
    expect(gap).to_have_value("for")
    expect(field).to_have_value("")


# The course in the learner's hands ----------------------------------------------------------------------------------------------
def test_the_plan_is_changed_by_hand_and_gets_other_models(world, page):  # noqa: F811
    identifier = world.course(begin=False)
    world.show(external_agents=[{"id": "strict", "name": "Строгая модель", "model": "strict-7b", "host": "https://cloud.example/v1"}]).click()
    page.locator(f'[data-id="{identifier}"]').click()
    steps = page.locator(".st-step")
    steps.nth(3).click()
    page.get_by_role("button", name="Убрать из плана").click()
    expect(steps).to_have_count(3)
    steps.first.click()
    page.get_by_role("button", name="Убрать из плана").click()
    expect(page.locator(".toast")).to_contain_text(["хотя бы три шага"])
    page.get_by_role("button", name="Это я уже знаю").click()
    expect(page.get_by_role("button", name="Вернуть в уроки")).to_be_visible()
    world.bridge.settings.values["external_agents"] = [{"id": "strict", "name": "Строгая модель", "model": "strict-7b", "host": "https://cloud.example/v1"}]
    role = page.locator(".st-role").nth(2)
    role.locator(".inline-select-trigger").click()
    page.get_by_role("option", name="Строгая модель").click()
    expect(role).to_contain_text("strict-7b · Облачная модель")
    expect(page.locator(".st-role").nth(1)).to_contain_text("qwen3.6-27b")
    page.get_by_role("button", name="Переделать план").click()
    page.locator("#study-wish").fill("больше практики")
    page.locator("#study-wish").press("Enter")
    world.heard()
    expect(steps).to_have_count(len(STEPS))
    assert "больше практики" in world.models.asked[-1]["user"]


def test_another_lesson_is_picked_by_its_topic(world, page):  # noqa: F811
    identifier = world.course()
    world.show().click()
    page.locator(f'[data-id="{identifier}"]').click()
    today = page.locator("#study-today")
    today.get_by_role("button", name="Собрать другой").click()
    expect(today.locator(".inline-select-trigger")).to_contain_text("Сложение")
    today.locator(".inline-select-trigger").click()
    page.get_by_role("option", name="Удвоение").click()
    page.locator("#study-lesson-wish").fill("про деньги")
    today.get_by_role("button", name="Собрать урок").click()
    world.heard()
    expect(today.locator("h2")).to_have_text("Удвоение")
    expect(today.locator("form")).to_have_count(0)
    assert any("про деньги" in row["user"] for row in world.models.asked if row["role"] == "tasks")


def test_a_wish_changes_a_course_that_is_under_way(world, page):  # noqa: F811
    identifier = world.course()
    world.show().click()
    page.locator(f'[data-id="{identifier}"]').click()
    card, steps = page.locator("#study-wishes"), page.locator(".st-step")
    card.get_by_role("button", name="Отправить").click()
    expect(card.locator(".field-wrong")).to_contain_text("Напиши, что изменить")
    world.models.changed = {"add": [{"after": 1, "title": "Вычитание", "can": "вычитает", "about": "до ста", "by": ["number"]}], "out": [4], "every": "Больше про деньги", "say": "Добавлю вычитание."}
    card.locator("textarea").fill("Хочу вычитание и про деньги")
    card.locator("textarea").press("Enter")
    # First it is said what would change; nothing has yet.
    for words in ("Хочу вычитание и про деньги", "Добавлю вычитание.", "добавить шаг «Вычитание»", "убрать шаг «Удвоение»", "в каждом уроке: Больше про деньги"):
        expect(card).to_contain_text(words)
    expect(steps).to_have_text([re.compile(row[0]) for row in STEPS])
    card.get_by_role("button", name="Применить").click()
    world.heard()
    expect(steps).to_have_text([re.compile(one) for one in ("Сложение", "Вычитание", "Почему от перестановки", "Порядок действий")])
    expect(card).to_contain_text("Учитывается в каждом уроке")
    card.locator("li", has_text="Больше про деньги").get_by_role("button").click()
    expect(card).not_to_contain_text("Больше про деньги")
    expect(card.locator("textarea")).to_have_value("")


def select(page, selector):  # noqa: F811
    """What a mouse drawn over it does."""
    page.evaluate("(selector) => { const range = document.createRange(); range.selectNodeContents(document.querySelector(selector)); getSelection().removeAllRanges(); getSelection().addRange(range); }", selector)


def test_what_is_picked_out_of_a_lesson_becomes_a_note(world, page):  # noqa: F811
    identifier, _tasks = world.lesson({"kind": "type", "text": "Впиши перевод слова «кошка» на английский", "answer": "kitten"})
    select(page, "#study-task .st-text p")
    page.get_by_role("button", name="В заметки").click()
    expect(page.locator(".toast")).to_contain_text(["Сохранено в заметках курса"])
    notes = page.locator("#study-notes")
    expect(notes.locator("li")).to_contain_text(["Впиши перевод слова «кошка»"])
    expect(page.locator("#study-note-pick")).to_be_hidden()
    # Written by hand, too; an empty one is none.
    notes.get_by_role("button", name="Добавить").click()
    expect(notes.locator(".field-wrong")).to_contain_text("Сначала напиши заметку")
    notes.locator("#study-note").fill("kitten это котёнок")
    notes.locator("#study-note").press("Enter")
    expect(notes.locator("li")).to_have_count(2)
    expect(notes.locator("#study-note")).to_have_value("")
    page.get_by_role("button", name="Пауза").click()
    first = notes.locator("li").first
    expect(first).to_contain_text("kitten это котёнок")
    expect(first).to_contain_text("Сложение")  # the step it was written at
    first.get_by_role("button", name="Изменить").click()
    page.locator("#study-noted").fill("kitten: котёнок, cat: кошка")
    notes.get_by_role("button", name="Сохранить").click()
    expect(first).to_contain_text("cat: кошка")
    # Into a lesson, and not after all.
    first.get_by_role("button", name="Взять в урок").click()
    world.heard()
    expect(first.get_by_role("button", name="Будет в уроке")).to_have_attribute("aria-pressed", "true")
    assert "kitten: котёнок, cat: кошка" in [row for row in world.models.asked if row["role"] == "tasks"][-1]["user"]
    first.get_by_role("button", name="Будет в уроке").click()
    expect(first.get_by_role("button", name="Взять в урок")).to_be_visible()
    first.get_by_role("button", name="Обсудить").click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'send' && call.args.text.startsWith('Моя заметка из курса «Устный счёт»: kitten: котёнок, cat: кошка'))")
    page.locator("#study-link").click()
    first.get_by_role("button", name="Удалить").click()
    page.locator("#modal-root").get_by_role("button", name="Удалить").click()
    expect(notes.locator("li")).to_have_count(1)
    assert [row["text"][:5] for row in world.hub.progress(world.hub.course(identifier)).kept("notes")] == ["Впиши"]


def test_what_went_wrong_is_said_with_what_helps(world, page):  # noqa: F811
    from test_study_hub import Reply
    world.models.before = [Reply("no", status=401)]
    world.show().click()
    page.locator("#study-goal").fill("Считать в уме")
    page.locator("#study-goal").press("Enter")
    world.heard()
    making = page.locator("#study-making")
    expect(making).to_contain_text("План не получился")
    expect(making).to_contain_text("Сервер не принял ключ API")
    making.get_by_role("button", name="Настройки подключения").click()
    expect(page.locator("#settings-main h3").first).to_have_text("Подключение")
    expect(page.locator("#setting-ollama_host")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".settings-modal")).to_have_count(0)
    making.get_by_role("button", name="Попробовать ещё раз").click()
    world.heard()
    expect(page.locator("#study-tab-content h1")).to_have_text("Устный счёт")


def test_the_tab_stays_where_it_was_and_the_chat_is_a_click_away(world, page):  # noqa: F811
    identifier = world.course()
    world.show().click()
    page.locator(f'[data-id="{identifier}"]').click()
    expect(page.locator("#study-numbers")).to_be_visible()
    page.locator("#code-tab").click()
    expect(page.locator("#study-tab-content")).to_be_hidden()
    expect(page.locator("#composer")).to_be_visible()
    page.locator('.study-tab [data-action="study-tab"]').click()
    expect(page.locator("#study-numbers")).to_be_visible()
    page.locator('.study-tab [data-action="study-tab-close"]').click()
    expect(page.locator(".study-tab")).to_have_count(0)
    expect(page.locator("#composer")).to_be_visible()
    # Switched off, there is neither the tab nor the link.
    page.locator("#study-link").click()
    world.show(study=False)
    expect(page.locator("#study-link")).to_be_hidden()
    expect(page.locator(".study-tab")).to_have_count(0)
    expect(page.locator("#composer")).to_be_visible()


def test_the_books_of_a_course_are_its_own(world, page):  # noqa: F811
    identifier = world.course(begin=False)
    world.bridge.settings.values["project_library"] = True
    world.show().click()
    page.locator(f'[data-id="{identifier}"]').click()
    page.locator("#study-books").get_by_role("button", name="Добавить").click()
    window = page.locator(".library-modal")
    expect(window.locator("#library-project")).to_have_text("Устный счёт")
    folder = str(world.hub.folder / identifier)
    world.bridge.library.shelf(folder).add_file(__file__.replace("test_study_page.py", "layout_probe.js"))
    page.evaluate("(payload) => window.__fixture.send('library', payload)", world.bridge.library.view(folder))
    expect(window.locator(".library-row")).to_have_count(1)
    window.locator('[data-action="close-modal"]').click()
    expect(page.locator("#study-books")).to_contain_text("layout_probe.js")
