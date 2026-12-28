"""The schemes window under a security program (sim_gui/frontend/scheme_program.js), its requests answered by the
app's own code: whose rules the scheme works by, a block's part of them, a loop and what ends it, what a run waits
for, and a strip of runs in which no Stop is ever lost."""
from __future__ import annotations

import re

import pytest

from test_frontend import away, page  # noqa: F401 (fixture)
from playwright.sync_api import expect
from test_program_hub import app, program  # noqa: F401 (fixture)
from test_program_page import ask  # noqa: F401 (fixture)
from test_program_schemes import turn
from test_programs_page import open_bounty, tab, until  # noqa: F401 (fixture)

SCHEME = {"id": "s1", "name": "Проверка с повтором", "blocks": [
    {"id": "a", "name": "Разведка", "prompt": "look", "start": True, "x": 0, "y": 60}, {"id": "b", "name": "Проверка", "prompt": "check", "x": 340, "y": 60},
    {"id": "c", "name": "Повторение", "prompt": "repeat", "x": 680, "y": 60}, {"id": "d", "name": "Отчёт", "prompt": "report", "x": 1020, "y": 60}],
    "links": [{"id": "l1", "from": "a", "to": "b"}, {"id": "l2", "from": "b", "to": "c"}, {"id": "l3", "from": "c", "to": "d", "kind": "confident"},
              {"id": "l4", "from": "c", "to": "b", "kind": "unsure"}]}


@pytest.fixture
def window(tab):  # noqa: F811
    """The page with the scheme's requests answered by the app as well; `open` opens the window on a scheme."""
    tab.evaluate("window.fixtureAnswers.push('schemes', 'scheme_save', 'scheme_run', 'scheme_delete')")
    program(tab.app, targets=["shop.test", "*.shop.test", "203.0.113.0/24"], exclusions=["admin.shop.test"], machines=[{"id": "", "name": "kali-vps"}])

    def show(**more):
        tab.app.schemes.save({**SCHEME, "project": str(tab.app.shop), **more})
        tab.locator('[data-action="schemes-open"]').first.click()
        expect(tab.locator('.schemes-modal')).to_be_visible()
        return tab.locator('.schemes-modal')
    tab.show = show
    return tab


def saved(window):
    window.locator('[data-action="scheme-save"]').click()
    expect(window.locator('.toast').last).to_be_visible()
    until(window, lambda: "•" not in window.locator('[data-action="scheme-save"]').inner_text())
    return window.app.schemes.rows()[0]


def pick(window, block):
    window.locator(f'[data-block="{block}"] .scheme-block-head').click()
    return window.locator('#scheme-inspector')


# Whose rules -------------------------------------------------------------------------------------------------------
def test_the_window_says_whose_rules_the_scheme_works_by(window):
    modal = window.show()
    band = modal.locator('.scheme-band')
    expect(band).to_contain_text('Программа: Shop')
    expect(band).to_contain_text('3 цели · 1 исключение · до 5 в секунду на хост, скорость одна на все блоки')
    expect(modal.locator('[data-block="b"] .scheme-chips')).to_contain_text('все цели')
    band.locator('[data-action="scheme-program-open"]').click()
    expect(window.locator('#bounty-name')).to_have_value('Shop')


def test_a_scheme_of_another_folder_looks_as_before(window):
    window.app.schemes.save({**SCHEME, "project": str(window.app.other)})
    window.locator('[data-action="schemes-open"]').first.click()
    modal = window.locator('.schemes-modal')
    expect(modal.locator('[data-block="b"]')).to_be_visible()
    window.wait_for_timeout(300)
    expect(modal.locator('.scheme-band')).to_have_count(0)
    expect(modal.locator('.scheme-part')).to_have_count(0)
    inspector = pick(window, "b")
    expect(inspector).not_to_contain_text('Часть программы')
    # The folder changed to the program's: the window follows at once.
    window.locator('#scheme-canvas').click(position={"x": 5, "y": 5})
    window.locator('[data-action="scheme-folder"]').click()
    expect(modal.locator('.scheme-band')).to_contain_text('Программа: Shop')


# A block's part ------------------------------------------------------------------------------------------------------
def test_a_block_is_given_a_part_of_the_program(window):
    modal = window.show()
    inspector = pick(window, "b")
    part = inspector.locator('.scheme-program-part')
    expect(part.locator('input[value="all"]')).to_be_checked()
    part.locator('label', has_text='Выбранные').click()
    expect(part).to_contain_text('Пока ничего не отмечено')
    part.locator('[data-part-target="shop.test"]').check()
    chips = modal.locator('[data-block="b"] .scheme-chips')
    expect(chips).to_contain_text('shop.test')
    # A narrower address goes under the line it lies inside; one the program does not have is refused.
    part.locator('[data-action="scheme-part-narrow"]').click()
    field = part.locator('#scheme-part-address')
    expect(field).to_be_focused()
    field.fill('evil.test')
    field.press('Enter')
    expect(part.locator('[role="alert"]')).to_contain_text('шире неё блок не станет: evil.test')
    field.fill('api.shop.test')
    field.press('Enter')
    expect(part).to_contain_text('внутри *.shop.test')
    expect(part.locator('[data-part-target="api.shop.test"]')).to_be_checked()
    expect(chips).to_contain_text('shop.test +1')
    part.locator('[data-part-target="shop.test"]').uncheck()
    # And where from: this computer off, the other machine left.
    part.locator('[data-part-here]').uncheck()
    expect(chips).to_contain_text('kali-vps')
    kept = {block["name"]: block["program"] for block in saved(window)["blocks"]}
    assert kept["Проверка"] == {"targets": ["api.shop.test"], "machines": None, "here": False} and kept["Разведка"] is None


def test_a_block_without_targets_and_the_whole_program_again(window):
    window.show()
    inspector = pick(window, "d")
    part = inspector.locator('.scheme-program-part')
    part.locator('label', has_text='Без целей').click()
    expect(window.locator('[data-block="d"] .scheme-chips')).to_contain_text('без целей')
    assert next(block for block in saved(window)["blocks"] if block["id"] == "d")["program"] == {"targets": [], "machines": None, "here": True}
    part.locator('label', has_text='Все').first.click()
    assert next(block for block in saved(window)["blocks"] if block["id"] == "d")["program"] is None


def test_a_line_the_program_has_no_more_is_marked(window):
    blocks = [{**SCHEME["blocks"][0], "program": {"targets": ["api.shop.test", "pay.test"], "machines": ["nas"]}}, *SCHEME["blocks"][1:]]
    modal = window.show(blocks=blocks)
    expect(modal.locator('[data-block="a"] .scheme-part.wrong')).to_have_count(2)  # what it tests, and where from
    part = pick(window, "a").locator('.scheme-program-part')
    expect(part.locator('.wrong')).to_have_count(2)
    expect(part.locator('.wrong').first).to_contain_text('в программе этого нет')
    # Unticked, a line the program does not have is gone from the form as well.
    part.locator('[data-part-target="pay.test"]').click()
    part.locator('[data-part-machine="nas"]').click()
    expect(part.locator('.wrong')).to_have_count(0)
    expect(modal.locator('.scheme-part.wrong')).to_have_count(0)


# A loop ------------------------------------------------------------------------------------------------------------------
def test_a_loop_says_how_far_it_goes_and_what_ends_it(window):
    modal = window.show(loop={"rounds": 5, "repeated": True, "quiet": 2})
    label = modal.locator('#scheme-words [data-link-label="l4"]')
    expect(label).to_contain_text('до 5 кругов')
    expect(label).to_contain_text('4. если не уверен')
    expect(label).to_contain_text('конец: находки повторены, кругов без нового: 2')
    expect(modal.locator('#scheme-words [data-link-label="l3"]')).to_have_text('3. если уверен')
    modal.locator('#scheme-links [data-link="l4"] .hit').dispatch_event('pointerdown')
    form = modal.locator('#scheme-inspector')
    expect(form.locator('h3')).to_have_text('Петля')
    expect(form).to_contain_text('Повторение → Проверка')
    expect(form).to_contain_text('Шаги всех кругов входят и в общий предел схемы: 20.')
    form.locator('[data-loop="rounds"]').fill('3')
    form.locator('[data-loop-on="quiet"]').uncheck()
    form.locator('[data-loop-on="minutes"]').check()
    expect(form.locator('[data-loop="minutes"]')).to_have_value('60')
    form.locator('[data-loop="minutes"]').fill('90')
    form.locator('[data-loop-on="cost"]').check()
    form.locator('[data-loop="cost"]').fill('2.5')
    expect(label).to_contain_text('до 3 кругов')
    expect(label).to_contain_text('90 мин')
    assert saved(window)["loop"] == {"rounds": 3, "repeated": True, "quiet": 0, "minutes": 90, "cost": 2.5}


def test_a_link_drawn_back_in_a_programs_folder_gets_an_end_at_once(window):
    modal = window.show(links=SCHEME["links"][:3])
    source, target = modal.locator('[data-port="c"]').bounding_box(), modal.locator('[data-block="b"]').bounding_box()
    window.mouse.move(source["x"] + source["width"] / 2, source["y"] + source["height"] / 2)
    window.mouse.down()
    window.mouse.move(target["x"] + 60, target["y"] + 40, steps=6)
    window.mouse.up()
    expect(modal.locator('#scheme-inspector h3')).to_have_text('Петля')
    expect(modal.locator('#scheme-words')).to_contain_text('до 5 кругов')
    assert saved(window)["loop"] == {"rounds": 5, "repeated": True, "quiet": 2, "minutes": 0, "cost": 0}


def test_a_loop_outside_a_program_keeps_its_look_and_offers_no_findings(window):
    window.app.schemes.save({**SCHEME, "project": str(window.app.other)})
    window.locator('[data-action="schemes-open"]').first.click()
    modal = window.locator('.schemes-modal')
    expect(modal.locator('#scheme-words [data-link-label="l4"]')).to_have_text('4. если не уверен')
    modal.locator('#scheme-links [data-link="l4"] .hit').dispatch_event('pointerdown')
    form = modal.locator('#scheme-inspector')
    expect(form.locator('h3')).to_have_text('Петля')
    expect(form.locator('[data-loop-on="repeated"]')).to_have_count(0)
    expect(form.locator('[data-loop-on="quiet"]')).to_have_count(0)
    form.locator('[data-loop="rounds"]').fill('4')
    expect(modal.locator('#scheme-words [data-link-label="l4"]')).to_contain_text('до 4 кругов')


# A run ---------------------------------------------------------------------------------------------------------------------
def going(window, task="Заказы", **more):
    run = window.app.schemes.start("s1", task)["run"]
    return window.app.schemes.runs[run]


def refresh(window):
    window.evaluate("(data) => window.__fixture.send('schemes', data)", window.app.schemes.public())


def test_the_round_is_counted_on_the_line_and_the_end_is_told(window):
    modal = window.show(loop={"rounds": 2, "repeated": True, "quiet": 0})
    run = going(window)
    for block, sure in (("a", True), ("b", True), ("c", False)):
        turn(window.app, run["chats"][block], confident=sure)
    refresh(window)
    label = modal.locator('#scheme-words [data-link-label="l4"]')
    expect(label).to_contain_text('круг 2 из 2')
    modal.locator('#scheme-links [data-link="l4"] .hit').dispatch_event('pointerdown')
    expect(modal.locator('#scheme-inspector')).to_contain_text('Сейчас круг 2 из 2.')
    turn(window.app, run["chats"]["b"])
    turn(window.app, run["chats"]["c"], confident=False)
    refresh(window)
    why = modal.locator('.scheme-why')
    expect(why).to_contain_text('Петля закончилась')
    expect(why).to_contain_text('Прошли все круги: 2.')
    expect(why).to_contain_text('Дальше «Отчёт»')


def test_a_scheme_that_waits_for_the_user_says_so_and_opens_the_card(window):
    modal = window.show()
    run = going(window)
    chat = window.app.sessions[run["chats"]["a"]]
    chat.update(status="waiting", question={"id": "q", "kind": "program", "message": "run_command", "view": {"title": "Around", "rows": [["$", "curl https://shop.test/orders/1"]]}})
    refresh(window)
    why = modal.locator('.scheme-why')
    expect(why).to_contain_text('Схема ждёт тебя.')
    expect(why).to_contain_text('«Разведка»: curl https://shop.test/orders/1')
    frame = modal.locator('.scheme-live')
    expect(frame).to_contain_text('Ждёт тебя')
    why.locator('[data-action="scheme-open-chat"]').click()
    expect(modal).to_have_count(0)
    asked = window.evaluate("() => window.__fixture.calls.filter((c) => c.method === 'get_session').map((c) => c.args.id)")
    assert chat["id"] in asked


def test_a_pause_of_a_target_is_told_with_the_time_left(window):
    modal = window.show()
    run = going(window)
    pace = window.app.program_hub.desk.pace(window.app.program_hub.programs.rows[0])
    pace.pause = 40
    for _ in range(5):
        pace.answered("shop.test", 503)
    turn(window.app, run["chats"]["a"])
    refresh(window)
    expect(modal.locator('.scheme-why')).to_contain_text(re.compile(r'Пауза, ещё \d+ с'))
    expect(modal.locator('.scheme-why')).to_contain_text('shop.test отвечает ошибками')
    expect(modal.locator('.scheme-live')).to_contain_text(re.compile(r'Пауза, ещё \d+ с'))


def test_every_run_that_goes_on_has_its_stop_in_its_own_frame(window):
    modal = window.show()
    first = going(window, "Заказы: чужие и отменённые")
    for number in range(8):  # over, and later than the first one
        window.app.schemes.runs[f"over-{number}"] = {**first, "id": f"over-{number}", "status": "done", "task": f"Корзина {number}", "chats": {}}
    second = going(window, "Поиск и фильтры")
    refresh(window)
    frames = modal.locator('.scheme-live')
    expect(frames).to_have_count(2)
    expect(frames.nth(0)).to_contain_text('Заказы: чужие и отменённые')
    expect(frames.nth(1)).to_contain_text('Поиск и фильтры')
    expect(modal.locator('.scheme-earlier')).to_contain_text('Корзина 7')
    # Each frame stops its own run and no other.
    frames.nth(0).locator('[data-action="scheme-stop"]').click()
    expect(frames).to_have_count(1)
    expect(frames).to_contain_text('Поиск и фильтры')
    assert first["status"] == "stopped" and second["status"] == "running"


def test_in_a_narrow_window_a_live_run_takes_the_whole_row(window):
    modal = window.show()
    going(window, "Заказы")
    going(window, "Поиск")
    refresh(window)
    window.set_viewport_size({"width": 760, "height": 900})
    strip, frames = modal.locator('#scheme-runs').bounding_box(), modal.locator('.scheme-live')
    boxes = [frames.nth(index).bounding_box() for index in range(2)]
    assert boxes[0]["y"] + boxes[0]["height"] <= boxes[1]["y"] and all(box["width"] > strip["width"] * 0.9 for box in boxes)
    for index in range(2):
        stop = frames.nth(index).locator('[data-action="scheme-stop"]').bounding_box()
        assert stop["x"] + stop["width"] <= strip["x"] + strip["width"] + 1


def test_the_list_of_schemes_says_which_of_them_work(window):
    modal = window.show()
    window.app.schemes.save({**SCHEME, "id": "s2", "name": "Обход", "project": str(window.app.shop)})
    window.app.schemes.start("s2", "Каталог")
    going(window)
    window.keyboard.press('Escape')
    window.locator('[data-action="schemes-open"]').first.click()
    # Of the one on the canvas its strip says that; of the others the list does.
    expect(modal.locator('#scheme-pick option')).to_have_text(['Проверка с повтором', 'Обход (работает)'])


# Ready schemes -----------------------------------------------------------------------------------------------------------------
def test_a_ready_scheme_is_made_in_the_programs_folder_and_opened(window):
    root = open_bounty(window)
    root.locator('[data-action="bounty-edit"]').click()
    ready = root.locator('.bounty-ready .bounty-scheme')
    expect(ready).to_have_count(3)
    expect(ready.nth(2)).to_contain_text('Чеклист WSTG')
    ready.nth(1).locator('[data-action="bounty-ready"]').click()
    modal = window.locator('.schemes-modal')
    expect(modal).to_be_visible()
    expect(modal.locator('.scheme-band')).to_contain_text('Программа: Shop')
    expect(modal.locator('#scheme-words')).to_contain_text('до 5 кругов')
    (scheme,) = window.app.schemes.rows()
    assert scheme["project"] == str(window.app.shop) and scheme["loop"] == {"rounds": 5, "repeated": True, "quiet": 2, "minutes": 0, "cost": 0}
    assert [block["name"] for block in scheme["blocks"]] == ["Разведка", "Проверка", "Повторение", "Отчёт"] and all("finding" in block["prompt"] or "map.md" in block["prompt"] for block in scheme["blocks"])
    assert scheme["permission_mode"] == "acceptEdits" and all(block["mcp"] for block in scheme["blocks"][:3])


@pytest.mark.parametrize("kind, blocks, rounds", [("chain", 3, 0), ("wstg", 3, 12)])
def test_the_other_ready_schemes_are_whole(window, kind, blocks, rounds):
    root = open_bounty(window)
    root.locator('[data-action="bounty-edit"]').click()
    away(window)
    root.locator(f'[data-action="bounty-ready"][data-kind="{kind}"]').click()
    expect(window.locator('.schemes-modal')).to_be_visible()
    (scheme,) = window.app.schemes.rows()
    assert len(scheme["blocks"]) == blocks and scheme["loop"]["rounds"] == rounds and sum(block["start"] for block in scheme["blocks"]) == 1
    # It starts as it is, and goes along to its last block.
    run = window.app.schemes.runs[window.app.schemes.start(scheme["id"], "Магазин")["run"]]
    assert run["status"] == "running"
