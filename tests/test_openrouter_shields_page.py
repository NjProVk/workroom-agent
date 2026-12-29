"""The shields in the table of OpenRouter's companies, the card of a shield and the choice "only those who keep nothing"
(provider_picker.js), as the user sees them; what stands behind them is checked in test_openrouter_shields.py."""
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_provider_picker import MODEL, chips, company, open_picker, shown  # noqa: E402

ROWS = [company("calm/fp8", "Calm", 0.03, 0.001, 0.2, 100, "fp8"), company("guard", "Guard", 0.04, 0.002, 0.3, 90), company("keeper", "Keeper", 0.01, 0.0003, 0.1, 80, discount=90),
        company("learner/us", "Learner", 0.05, 0.003, 0.4, 70), company("new", "New", 0.06, 0.004, 0.5, 60)]
RULES = {
    "calm/fp8": {"state": "none", "title": "Calm Inc", "country": "DE", "link": "https://calm.example/privacy", "trains": False, "moderates": False},
    "guard": {"state": "safety", "title": "Guard Inc", "country": "US", "link": "", "trains": False, "moderates": True},
    "keeper": {"state": "keeps", "title": "Keeper Inc", "country": "CN", "link": "https://keeper.example/privacy", "trains": False, "moderates": False, "days": 30},
    "learner/us": {"state": "trains", "title": "Learner Inc", "country": "", "link": "", "trains": True, "moderates": False},
    "new": {"state": "unsure", "title": "", "country": "US", "link": "https://new.example/privacy"}}


def opened(page, rows=ROWS, rules=RULES, **settings):  # noqa: F811
    if settings:
        setting(page, **settings)
    page.evaluate("(rules) => { window.__fixtureRules = rules; }", rules)
    open_picker(page, rows)
    if rules:
        expect(page.locator(".pp-shield")).to_have_count(len(rows))


def shield(page, tag):  # noqa: F811
    return page.locator(f'[data-pp-row="{tag}"] .pp-shield')


def saved(page):  # noqa: F811
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'save_settings')")
    return page.evaluate("window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1).args")


def test_a_shield_says_what_a_company_does_with_a_request(page):  # noqa: F811
    opened(page)
    asked = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'openrouter_privacy').at(-1).args")
    assert asked["model"] == MODEL and asked["tags"] == [row["tag"] for row in ROWS]
    assert page.locator(".pp-shield svg").evaluate_all("signs => signs.map((sign) => sign.classList[1])") == ["none", "safety", "keeps", "trains", "unsure"]
    assert page.locator(".pp-legend li").all_text_contents() == ["ничего не хранит", "хранит только против злоупотреблений", "хранит запросы", "хранит и учится на них", "не подтверждено"]
    expect(page.locator('[data-pp-row="keeper"] .pp-off')).to_have_text("−90%")
    expect(page.locator('[data-pp-row="calm/fp8"] .pp-off')).to_have_count(0)
    card = page.locator(".pp-card")
    shield(page, "keeper").hover()
    expect(card).to_be_visible()
    assert " ".join(card.inner_text().split()) == ("Keeper Inc Китай Хранит запросы да, 30 дней Учится на них нет Проверяет содержание нет, отвечаешь ты "
                                                   "По данным OpenRouter. Правила компании")
    card.locator("dl").hover()  # it stays while the pointer is on it, and its link can be pressed
    page.wait_for_timeout(400)
    card.locator("a").click()
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'open_url')")
    assert page.evaluate("window.__fixture.calls.filter((c) => c.method === 'open_url').at(-1).args.url") == "https://keeper.example/privacy"
    page.locator("#settings-search").hover()
    expect(card).to_have_count(0)
    shield(page, "guard").hover()
    expect(card).to_contain_text("только против злоупотреблений")
    expect(card).to_contain_text("да, может отказать")
    expect(card.locator("a")).to_have_count(0)
    shield(page, "learner/us").hover()
    expect(card).to_contain_text("да, срок не указан")
    shield(page, "new").hover()
    expect(card).to_contain_text("OpenRouter не подтверждает, что эта компания ничего не хранит.")
    expect(card.locator("strong")).to_have_text("New")  # nobody told its full name
    expect(card.locator("dl")).to_have_count(0)


def test_the_sign_stands_evenly_between_the_name_and_what_follows(page):  # noqa: F811
    """No fields of its own inside or around it, also under the pointer; it is easier to hit than it looks."""
    opened(page)
    measure = """(tag) => { const row = document.querySelector(`[data-pp-row="${tag}"]`), words = (node) => { const range = document.createRange(); range.selectNodeContents(node); return range.getBoundingClientRect(); };
      const name = words(row.querySelector('strong')), sign = row.querySelector('.pp-sign').getBoundingClientRect(), next = row.querySelector('.pp-shield').nextElementSibling;
      const after = next && (next.matches('em:not(.pp-off)') ? next.getBoundingClientRect() : words(next));
      return [sign.left - name.right, after ? after.left - sign.right : 7, (sign.top + sign.bottom - name.top - name.bottom) / 2]; }"""
    for tag in ("calm/fp8", "keeper", "learner/us", "new"):
        shield(page, tag).hover()
        before, after, lower = page.evaluate(measure, tag)
        assert abs(before - 7) < 0.6 and abs(after - 7) < 0.6 and abs(lower) < 1, (tag, before, after, lower)
        assert shield(page, tag).evaluate("node => getComputedStyle(node).backgroundColor") == "rgba(0, 0, 0, 0)"
    at = shield(page, "keeper").bounding_box()
    page.mouse.click(at["x"] - 4, at["y"] - 3)
    expect(page.locator(".pp-card")).to_contain_text("Keeper Inc")
    assert chips(page) == []


def test_a_press_leaves_the_card_open_and_chooses_nobody(page):  # noqa: F811
    opened(page)
    card = page.locator(".pp-card")
    page.evaluate("""() => { window.__gone = 0; new MutationObserver((changes) => { for (const change of changes) for (const node of change.removedNodes)
      if (node.classList?.contains("pp-card")) window.__gone += 1; }).observe(document.querySelector(".provider-picker"), { childList: true }); }""")
    shield(page, "keeper").hover()
    expect(card).to_be_visible()
    page.mouse.down()
    page.wait_for_timeout(60)
    assert page.evaluate("window.__gone") == 0  # it does not go out and come back under the finger
    page.mouse.up()
    page.locator("#settings-search").hover()
    page.wait_for_timeout(400)
    expect(card).to_be_visible()
    assert chips(page) == []
    shield(page, "keeper").click()
    expect(card).to_have_count(0)
    shield(page, "keeper").click()
    page.locator(".settings-description").first.click()  # a press anywhere else
    expect(card).to_have_count(0)


def beside(page):  # noqa: F811
    """How far the card stands from its shield, up or down."""
    return page.evaluate("""() => { const card = document.querySelector(".pp-card"), at = document.querySelector(`[data-pp-row="${card.dataset.tag}"] .pp-shield`).getBoundingClientRect(),
      box = card.getBoundingClientRect(); return Math.round(Math.max(box.top - at.bottom, at.top - box.bottom)); }""")


def test_the_card_stays_by_its_shield(page):  # noqa: F811
    opened(page, [*ROWS, *(company(f"more{n}", f"More {n}", 1, 1, 1, n + 1) for n in range(20))], {**RULES, **{f"more{n}": RULES["keeper"] for n in range(20)}})
    card = page.locator(".pp-card")
    shield(page, "keeper").click()
    expect(card).to_be_visible()
    # The chat behind the window goes on: that moves nothing here.
    page.evaluate("document.querySelector('#conversation-scroll').dispatchEvent(new Event('scroll'))")
    page.wait_for_timeout(60)
    assert beside(page) == 7
    page.locator(".pp-scroll").evaluate("node => { node.scrollTop = 30; }")
    page.wait_for_timeout(60)
    assert beside(page) == 7
    page.locator("#settings-main").evaluate("node => { node.scrollTop += 40; }")
    page.wait_for_timeout(60)
    assert beside(page) == 7
    page.locator(".pp-scroll").evaluate("node => { node.scrollTop = 300; }")  # the shield is out of sight
    expect(card).to_have_count(0)
    # The last row in sight: the card reaches over what stands under the table, or stands over its shield.
    page.locator(".pp-scroll").evaluate("node => { node.scrollTop = 1e4; }")
    shield(page, "more19").click()
    expect(card).to_be_visible()
    seen = card.evaluate("""card => { const box = card.getBoundingClientRect(), inside = (x, y) => card.contains(document.elementFromPoint(x, y));
      return [inside(box.left + 8, box.top + 8), inside(box.right - 8, box.bottom - 8)]; }""")
    assert seen == [True, True]


def test_the_card_comes_with_the_keyboard(page):  # noqa: F811
    opened(page)
    row, card = page.locator('[data-or-tag="calm/fp8"]'), page.locator(".pp-card")
    expect(page.locator('[data-or-tag="keeper"]')).to_have_attribute("aria-label", "Keeper (keeper), хранит запросы")
    expect(shield(page, "keeper")).to_have_attribute("aria-label", "Keeper (keeper): хранит запросы")
    page.locator('[data-pp-sort="context"]').focus()
    page.keyboard.press("Tab")
    expect(row).to_be_focused()
    expect(card).to_contain_text("Calm Inc")
    page.keyboard.press("Enter")
    expect(card.locator("a")).to_be_focused()
    expect(card.locator("a")).to_have_attribute("aria-describedby", "pp-card-text")
    page.keyboard.press("Escape")
    expect(card).to_have_count(0)
    expect(row).to_be_focused()
    expect(page.locator(".settings-modal")).to_be_visible()
    page.keyboard.press("Tab")
    expect(card).to_contain_text("Guard Inc")
    page.keyboard.press("Enter")  # no address of its rules is known: the card itself takes the keyboard
    expect(card).to_be_focused()
    page.keyboard.press("Tab")
    expect(card).to_have_count(0)
    # Shown by the pointer, with the keyboard somewhere else: Escape takes it away, and not the window under it.
    page.locator("#settings-search").focus()
    shield(page, "keeper").hover()
    expect(card).to_be_visible()
    page.keyboard.press("Escape")
    expect(card).to_have_count(0)
    expect(page.locator(".settings-modal")).to_be_visible()


def test_only_those_who_keep_nothing_are_asked(page):  # noqa: F811
    opened(page)
    asking, wrong = page.locator(".pp-asking"), page.locator(".pp-wrong")
    expect(asking.locator('[data-pp-zdr="off"]')).to_be_checked()
    expect(asking).to_contain_text("zdr")
    expect(asking).to_contain_text("openrouter.ai")  # somebody here keeps requests against abuse: that is told
    expect(page.locator("tr.barred")).to_have_count(0)
    for tag in ("keeper", "calm/fp8"):
        page.locator(f'[data-pp-row="{tag}"] .pp-number').first.click()
    asking.locator('[data-pp-zdr="on"]').check()
    expect(asking.locator('[data-pp-zdr="on"]')).to_be_focused()  # the arrows go on from here
    assert page.locator("tr.barred").evaluate_all("rows => rows.map((row) => row.dataset.ppRow)") == ["keeper", "learner/us", "new"]
    assert page.locator(".pp-chip.barred").evaluate_all("rows => rows.map((row) => row.dataset.ppChip)") == ["keeper"]
    expect(wrong).to_have_text("При таком выборе не спросят: Keeper.")
    page.locator('[data-pp-remove="calm/fp8"]').click()
    page.locator('[data-pp-fallbacks="off"]').check()
    expect(wrong).to_contain_text("Из выбранных никто не подходит, а других спрашивать нельзя")
    page.locator('[data-pp-fallbacks="on"]').check()
    expect(wrong).to_have_text("При таком выборе не спросят: Keeper.")
    # Not as it comes, and can be put back.
    expect(asking.locator(".setting-changed")).to_be_visible()
    asking.locator('[data-action="setting-reset"]').click()
    expect(page.locator('[data-pp-zdr="off"]')).to_be_checked()
    expect(wrong).to_have_count(0)
    page.locator('[data-pp-zdr="on"]').check()
    kept = saved(page)
    assert kept["openrouter_zdr"] is True and kept["openrouter_order"] == ["keeper"] and kept["openrouter_fallbacks"] is True


def test_a_model_nobody_offers_like_that_is_told_at_once(page):  # noqa: F811
    opened(page, ROWS[2:], {tag: RULES[tag] for tag in ("keeper", "learner/us", "new")}, openrouter_zdr=True)
    expect(page.locator('[data-pp-zdr="on"]')).to_be_checked()
    expect(page.locator(".pp-wrong")).to_contain_text("Ни одна компания с этой моделью не подходит")
    expect(page.locator("[data-pp-quiet]")).to_have_count(0)  # a filter that would leave nobody


def test_the_table_is_narrowed_to_those_who_keep_nothing(page):  # noqa: F811
    opened(page)
    page.locator("[data-pp-quiet]").select_option("none")
    assert shown(page) == ["calm/fp8"]
    expect(page.locator(".pp-count")).to_have_text("1 из 5")
    expect(page.locator(".pp-legend li")).to_have_count(5)  # what the signs mean is told all the same
    page.locator("[data-pp-quiet]").select_option("")
    assert len(shown(page)) == 5


def test_without_the_lists_the_table_is_as_it_was(page):  # noqa: F811
    opened(page, rules=None, openrouter_zdr=True)
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'openrouter_privacy')")
    page.wait_for_timeout(100)
    for one in (".pp-shield", ".pp-legend", "[data-pp-quiet]", ".pp-wrong", "tr.barred"):
        expect(page.locator(one)).to_have_count(0)
    expect(page.locator('[data-pp-zdr="on"]')).to_be_checked()  # the rule needs no list of ours: OpenRouter keeps to it
    # OpenRouter answers again: the next time the page is opened the shields are there, and are asked for no more.
    page.evaluate("(rules) => { window.__fixtureRules = rules; }", RULES)
    asked = "window.__fixture.calls.filter((c) => c.method === 'openrouter_privacy').length"
    for count in (2, 2):
        page.locator('[data-action="settings-tab"][data-tab="general"]').click()
        page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
        expect(page.locator(".pp-shield")).to_have_count(len(ROWS))
        page.wait_for_timeout(100)
        assert page.evaluate(asked) == count


def test_an_other_model_begins_with_the_rule_of_the_chat(page):  # noqa: F811
    setting(page, openrouter_zdr=True)
    page.evaluate("([rows, rules]) => { window.__fixtureOpenRouter = rows; window.__fixtureRules = rules; }", [ROWS, RULES])
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="external"]').click()
    page.locator('[data-action="ext-add"][data-preset="openrouter"]').click()
    card = page.locator("[data-ext-card]").last
    expect(card.locator('[data-pp-zdr="on"]')).to_be_checked()
    card.locator('[data-ext="model"]').press_sequentially(MODEL)
    expect(card.locator("tr.barred")).to_have_count(3)
    card.locator('[data-pp-zdr="off"]').check()
    expect(card.locator("tr.barred")).to_have_count(0)
    kept = saved(page)
    assert kept["external_agents"][-1]["openrouter_zdr"] is False and kept.get("openrouter_zdr", True) is True


def test_other_models_without_the_rule_are_named_and_get_it_in_one_press(page):  # noqa: F811
    """They go to OpenRouter too, with a choice of their own, which nobody remembers on this page."""
    model = {"model": "a/b", "api_provider": "auto", "host": "https://openrouter.ai/api/v1", "access": "read"}
    setting(page, external_agents=[{**model, "id": "one", "name": "Helper"}, {**model, "id": "two", "name": "Judge", "openrouter_zdr": True},
                                   {**model, "id": "three", "name": "Mine", "host": "http://127.0.0.1:8080/v1"}, {**model, "id": "four", "name": "Painter"}])
    opened(page)
    others = page.locator(".pp-others")
    expect(others).to_have_count(0)
    page.locator('[data-pp-zdr="on"]').check()
    expect(others).to_contain_text("Другие модели на OpenRouter всё ещё спрашивают любые компании: Helper и Painter.")
    others.locator("button").click()
    expect(others).to_have_count(0)
    expect(page.locator('[data-pp-zdr="on"]')).to_be_focused()
    assert [(row["name"], bool(row.get("openrouter_zdr"))) for row in saved(page)["external_agents"]] == [("Helper", True), ("Judge", True), ("Mine", False), ("Painter", True)]


def test_the_rule_is_found_by_the_words_people_use(page):  # noqa: F811
    setting(page, api_provider="openrouter", model=MODEL)
    page.evaluate("([rows, rules]) => { window.__fixtureOpenRouter = rows; window.__fixtureRules = rules; }", [ROWS, RULES])
    page.locator('[data-action="settings"]').click()
    page.locator("#settings-search").fill("приватность")
    page.locator(".settings-hit", has_text="Только те, кто ничего не хранит").click()
    expect(page.locator('[data-pp-zdr="on"]')).to_be_focused()
    expect(page.locator('[data-pp-zdr="on"]')).to_be_in_viewport()
    expect(page.locator('[data-pp-zdr="off"]')).to_be_checked()  # looked at, not chosen


def test_in_a_narrow_window_nothing_of_a_company_is_cut(page):  # noqa: F811
    page.set_viewport_size({"width": 700, "height": 860})
    rows = [company("pareto-inference/fp8/eu", "Pareto Inference", 0.05, 0.001, 0.2, 90, "fp8", discount=75), *ROWS]
    opened(page, rows, {**RULES, "pareto-inference/fp8/eu": RULES["keeper"]})
    cut = page.locator("td.pp-company").evaluate_all("cells => cells.filter((cell) => cell.scrollWidth > cell.clientWidth + 1).map((cell) => cell.textContent)")
    assert cut == []
    shield(page, "pareto-inference/fp8/eu").click()
    inside = page.evaluate("""() => { const card = document.querySelector(".pp-card").getBoundingClientRect(), all = document.querySelector(".provider-picker").getBoundingClientRect();
      return card.left >= all.left - 1 && card.right <= all.right + 1; }""")
    assert inside
