"""The table of the companies that serve a model on OpenRouter: compared, searched, chosen and put in order,
for the chat's own model and for one of the other models."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)

MODEL = "deepseek/deepseek-v4.1-flash"


def company(tag, name, prompt, cached, completion, speed, quantization="unknown", context=1048576, **more):
    return {"tag": tag, "name": name, "quantization": quantization, "context": context, "prompt": prompt, "completion": completion,
            "cache_read": cached, "cache_write": None, "uptime": 100, "throughput": speed, "latency": 1.2, "tools": True, **more}


ROWS = [company("inferact", "Inferact", 0.034, 0.009, 0.46, 155), company("modelrun/fp4", "ModelRun", 0.035, 0.001, 0.22, 90, "fp4"),
        company("sail/fp4/us", "Sail", 0.09, 0.0006, 0.3, None, "fp4"), company("feather/fp8", "Feather", 0.07, 0.0028, 0.42, 30, "fp8", 262144, tools=False),
        *[company(f"more{n}/fp8", f"More {n}", 0.2 + n / 100, 0.01 + n / 1000, 1 + n, 50 + n, "fp8") for n in range(30)]]


def open_picker(page, rows=ROWS):  # noqa: F811
    page.evaluate("(rows) => { window.__fixtureOpenRouter = rows; }", rows)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    page.locator('[data-setting="model"]').fill(MODEL)
    page.locator('[data-setting="api_provider"]').select_option("openrouter")
    expect(page.locator('[data-pp-row]')).to_have_count(len(rows))


def shown(page):  # noqa: F811
    return page.locator('[data-pp-row]').evaluate_all("rows => rows.map((row) => row.dataset.ppRow)")


def chips(page):  # noqa: F811
    return page.locator('[data-pp-chip]').evaluate_all("rows => rows.map((row) => row.dataset.ppChip)")


def test_the_companies_are_compared_by_a_press_on_a_column(page):  # noqa: F811
    open_picker(page)
    assert shown(page)[:4] == [row["tag"] for row in ROWS[:4]]
    # The best of each column stands out; the price of the cache has its own column.
    best = page.locator('[data-pp-row] .best').evaluate_all("cells => cells.map((cell) => [cell.closest('tr').dataset.ppRow, cell.textContent])")
    assert ["inferact", "0,034"] in best and ["sail/fp4/us", "0,0006"] in best and ["modelrun/fp4", "0,22"] in best and ["inferact", "155"] in best
    expect(page.locator('[data-pp-row="feather/fp8"]')).to_contain_text("без вызова инструментов")
    expect(page.locator('[data-pp-row="feather/fp8"] .warn')).to_have_text("262K")
    page.locator('.pp-scroll').evaluate("node => { node.scrollTop = 300; }")
    page.locator('[data-pp-sort="cache_read"]').click()
    assert shown(page)[:3] == ["sail/fp4/us", "modelrun/fp4", "feather/fp8"]
    assert page.locator('.pp-scroll').evaluate("node => node.scrollTop") == 0
    # Speed: the fastest first; a company that does not say is last either way.
    page.locator('[data-pp-sort="throughput"]').click()
    assert shown(page)[0] == "inferact" and shown(page)[-1] == "sail/fp4/us"
    page.locator('[data-pp-sort="throughput"]').click()
    assert shown(page)[0] == "feather/fp8" and shown(page)[-1] == "sail/fp4/us"
    page.locator('[data-pp-sort="throughput"]').click()
    assert shown(page)[0] == "inferact" and page.locator('[data-pp-sort="throughput"] i').count() == 0


def test_a_search_and_a_precision_narrow_the_list(page):  # noqa: F811
    open_picker(page)
    search = page.locator('[data-pp-search]')
    search.press_sequentially("sail")
    assert shown(page) == ["sail/fp4/us"]
    expect(page.locator('.pp-count')).to_have_text(f"1 из {len(ROWS)}")
    search.press("Enter")  # the only one left
    assert chips(page) == ["sail/fp4/us"]
    search.press("Escape")
    expect(search).to_have_value("")
    expect(page.locator('.settings-modal')).to_be_visible()  # Escape emptied the search, the window stays
    page.locator('[data-pp-precision]').select_option("fp4")
    assert shown(page) == ["modelrun/fp4", "sail/fp4/us"]


def test_the_chosen_ones_are_put_in_order_and_saved(page):  # noqa: F811
    open_picker(page)
    expect(page.locator('.pp-none')).to_contain_text("OpenRouter выбирает сам")
    expect(page.locator('[data-pp-fallbacks]')).to_have_count(0)  # nothing chosen: nothing to fall back from
    page.locator('.pp-scroll').evaluate("node => { node.scrollTop = 120; }")
    for tag in ("inferact", "modelrun/fp4", "sail/fp4/us"):
        page.locator(f'[data-pp-row="{tag}"]').evaluate("row => row.click()")
    assert page.locator('.pp-scroll').evaluate("node => node.scrollTop") == 120  # the list stays where it was
    assert chips(page) == ["inferact", "modelrun/fp4", "sail/fp4/us"]
    # With the keyboard, and the focus stays on the moved one.
    page.locator('[data-pp-chip="sail/fp4/us"]').focus()
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    assert chips(page) == ["sail/fp4/us", "inferact", "modelrun/fp4"]
    assert page.evaluate("document.activeElement.dataset.ppChip") == "sail/fp4/us"
    # With the mouse: the first one dragged to the end.
    page.locator('[data-pp-chip="sail/fp4/us"]').drag_to(page.locator('[data-pp-chip="modelrun/fp4"]'), target_position={"x": 100, "y": 12})
    assert chips(page) == ["inferact", "modelrun/fp4", "sail/fp4/us"]
    page.locator('[data-pp-remove="modelrun/fp4"]').click()
    # What to do when none of them can answer belongs to the chosen ones, not to the table under them,
    # and says both ways and the request's own word.
    choice = page.locator('.pp-order .pp-fallbacks')
    expect(choice.locator('[data-pp-fallbacks="on"]')).to_be_checked()
    expect(choice).to_contain_text("другим компаниям")
    expect(choice).to_contain_text("закончить ход ошибкой")
    expect(choice).to_contain_text("allow_fallbacks")
    expect(page.locator('.provider-picker .setting-toggle')).to_have_count(0)
    expect(choice.locator('.setting-changed')).to_be_hidden()
    choice.locator('[data-pp-fallbacks="off"]').check()
    expect(choice.locator('.setting-changed')).to_be_visible()  # not as it comes, and can be put back
    choice.locator('[data-action="setting-reset"]').click()
    expect(page.locator('.pp-order [data-pp-fallbacks="on"]')).to_be_checked()
    page.locator('.pp-order [data-pp-fallbacks="off"]').check()
    page.locator('[data-pp-row="feather/fp8"]').evaluate("row => row.click()")  # drawn anew: the choice stays
    expect(page.locator('[data-pp-fallbacks="off"]')).to_be_checked()
    # Requests name the app to OpenRouter unless switched off.
    signed = page.locator('#openrouter-routing ~ .setting-toggle [data-setting="openrouter_attribution"]')
    expect(signed).to_be_checked()
    signed.uncheck()
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'save_settings')")
    saved = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1).args")
    assert saved["openrouter_order"] == ["inferact", "sail/fp4/us", "feather/fp8"] and saved["openrouter_fallbacks"] is False
    assert saved["openrouter_attribution"] is False


def test_an_other_model_has_the_same_picker_of_its_own(page):  # noqa: F811
    page.evaluate("(rows) => { window.__fixtureOpenRouter = rows; }", ROWS)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="external"]').click()
    page.locator('[data-action="ext-add"][data-preset="openrouter"]').click()
    card = page.locator('[data-ext-card]').last
    expect(card.locator('.pp-waits')).to_contain_text("Когда выберешь модель")
    card.locator('[data-ext="model"]').press_sequentially(MODEL)
    expect(card.locator('[data-pp-row]')).to_have_count(len(ROWS))
    asked = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'openrouter_endpoints').at(-1).args")
    assert asked["model"] == MODEL and asked["profile"]["host"] == "https://openrouter.ai/api/v1"
    card.locator('[data-pp-row="modelrun/fp4"]').click()
    card.locator('.pp-order [data-pp-fallbacks="off"]').check()
    card.locator('[data-pp-row="inferact"]').click()
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'save_settings')")
    row = page.evaluate("window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1).args.external_agents").pop()
    assert row["openrouter_order"] == ["modelrun/fp4", "inferact"] and row["openrouter_fallbacks"] is False and row["model"] == MODEL


def test_a_list_openrouter_does_not_give_says_why_and_keeps_the_choice(page):  # noqa: F811
    open_picker(page)
    page.locator('[data-pp-row="inferact"]').click()
    page.locator('[data-setting="model"]').fill("just-a-name")
    expect(page.locator('.pp-needs')).to_contain_text("не похоже на ID модели OpenRouter")
    assert chips(page) == ["inferact"]


def test_the_first_token_is_counted_in_seconds_as_the_user_reads_them(page):  # noqa: F811
    open_picker(page, [company("quick", "Quick", 0.1, 0.01, 0.2, 100, latency=0.667), company("calm", "Calm", 0.1, 0.01, 0.2, 90, latency=2.5),
                       company("slow", "Slow", 0.1, 0.01, 0.2, 80, latency=12.4)])
    at = page.locator("th").evaluate_all("cells => cells.findIndex((cell) => cell.querySelector('[data-pp-sort=\"latency\"]'))")
    cells = [page.locator(f'[data-pp-row="{tag}"] td').nth(at).text_content() for tag in ("quick", "calm", "slow")]
    assert cells == ["0,67 с", "2,5 с", "12 с"]
