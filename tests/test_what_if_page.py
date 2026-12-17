"""The sums of "Don't know what it will cost?" in Settings, and what a chat says when OpenRouter hands it
to another company."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_provider_picker import MODEL, ROWS, open_picker, shown  # noqa: E402

PRICES = {"claude-opus-5-5": {"ok": True, "id": "anthropic/claude-opus-5.5", "name": "Claude Opus 5.5", "context": 1000000, "prompt": 4, "completion": 20, "cache_read": 0.2, "cache_write": 5},
          "openai/gpt-5.2": {"ok": True, "id": "openai/gpt-5.2", "name": "GPT-5.2", "context": 400000, "prompt": 1.75, "completion": 14, "cache_read": 0.175}}


def pick(page, value, place="main"):  # noqa: F811
    page.locator(f'[data-what-if="{place}"] [data-wi-pick]').select_option(value, force=True)


def open_connection(page, host, provider, model):  # noqa: F811
    page.evaluate("(prices) => { window.__fixturePrices = prices; }", PRICES)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    page.locator('[data-setting="ollama_host"]').fill(host)
    page.locator('[data-setting="api_provider"]').select_option(provider)
    page.locator('[data-setting="model"]').fill(model)
    page.locator('[data-setting="model"]').blur()


def test_each_company_gets_the_chats_sum(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    open_picker(page)
    expect(page.locator('[data-pp-sort="what_if"]')).to_have_count(0)
    page.locator('[data-what-if="main"] .inline-select-trigger').click()
    menu = page.locator('.inline-select-menu')
    assert menu.locator('.inline-select-group').all_text_contents() == ["Открыт сейчас", "Проекты"]
    menu.get_by_role("option", name="Fixture").click()
    expect(page.locator('[data-pp-sort="what_if"]')).to_have_text("Вышло бы")
    page.locator('[data-pp-sort="what_if"]').click()
    cost = {row["tag"]: (12.3 * row["cache_read"] + 0.34 * row["prompt"] + 0.055 * row["completion"]) for row in ROWS}
    assert shown(page)[:3] == sorted(cost, key=cost.get)[:3]
    # The cheapest stands out in the block too, with what was counted; a smaller context says what it does.
    block = page.locator('[data-what-if="main"]')
    expect(block.locator('.wi-sum')).to_contain_text("дешевле всего")
    expect(block.locator('.wi-facts')).to_contain_text("запросов 214")
    expect(block.locator('.wi-facts')).to_contain_text("субагентов 2")
    expect(page.locator('[data-pp-row="feather/fp8"] td').nth(2)).to_have_attribute("title", "Контекст меньше, лишних сжатий: 3")
    # A company chosen above is the one the chat would go to: its sum comes first.
    page.locator('[data-pp-row="inferact"] .pp-pick label').click()
    expect(block.locator('.wi-sum').first).to_contain_text("Inferact")
    # Looking at sums changes no setting.
    asked = page.evaluate("() => window.__fixture.calls.filter((call) => call.method === 'what_if' && call.args.scope).at(-1).args")
    assert asked["scope"] == "chat" and asked["id"] == "fixture-session" and len(asked["offers"]) == len(ROWS)
    pick(page, "")
    expect(page.locator('[data-pp-sort="what_if"]')).to_have_count(0)


def test_another_provider_is_priced_by_its_model(page):  # noqa: F811
    open_connection(page, "https://api.anthropic.com/v1", "anthropic", "claude-opus-5-5")
    pick(page, "project:C:/work")
    block = page.locator('[data-what-if="main"]')
    expect(block.locator('.wi-sum')).to_contain_text("Claude Opus 5.5")
    expect(block).to_contain_text("anthropic/claude-opus-5.5")
    with_cache = block.locator('.wi-sum b').text_content()
    # Its cache switched off, the chat costs many times more.
    page.locator('[data-setting="claude_prompt_cache"]').evaluate("node => node.click()")
    expect(block.locator('.wi-sum b')).not_to_have_text(with_cache)
    # Another model beside it, and away again.
    block.locator('[data-wi-model]').fill("openai/gpt-5.2")
    block.locator('[data-wi-model]').press("Enter")
    expect(block.locator('.wi-other')).to_contain_text("GPT-5.2")
    expect(block.locator('.wi-other b')).to_contain_text("$")
    block.locator('[data-wi-remove]').click()
    expect(block.locator('.wi-other')).to_have_count(0)


def test_a_model_without_public_prices_takes_typed_ones_and_one_at_home_is_free(page):  # noqa: F811
    open_connection(page, "https://models.example.com/v1", "openai", "my-own")
    pick(page, "all")
    block = page.locator('[data-what-if="main"]')
    expect(block.locator('[data-wi-price]')).to_have_count(3)
    for name, value in (("prompt", "1"), ("cache_read", "0.1"), ("completion", "10")):
        block.locator(f'[data-wi-price="{name}"]').fill(value)
        block.locator(f'[data-wi-price="{name}"]').press("Tab")
    # 12.3M from the cache, 340K anew, 55K written.
    expect(block.locator('.wi-sum b')).to_have_text(re.compile(r"2,12"))
    page.locator('[data-setting="ollama_host"]').fill("http://127.0.0.1:8080/v1")
    page.locator('[data-setting="ollama_host"]').blur()
    expect(page.locator('[data-what-if="main"]')).to_contain_text("Модель работает у тебя")


def test_the_other_models_answer_for_the_same_chat(page):  # noqa: F811
    page.evaluate("([prices, rows]) => { window.__fixturePrices = prices; window.__fixtureOpenRouter = rows; }", [PRICES, ROWS])
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="external"]').click()
    page.locator('[data-action="ext-add"][data-preset="openrouter"]').click()
    first = page.locator('[data-ext-card]').last
    first.locator('[data-ext="model"]').fill(MODEL)
    expect(first.locator('[data-pp-row]')).to_have_count(len(ROWS))
    first.locator('[data-wi-pick]').select_option("all", force=True)
    expect(first.locator('[data-pp-sort="what_if"]')).to_be_visible()
    expect(first.locator('.wi-sum')).to_contain_text("дешевле всего")
    expect(first.locator('[data-wi-model]')).to_have_count(0)  # beside other models: on the Connection page


def test_the_chat_tells_of_another_company(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const message = window.__fixture.session.messages.at(-1); message.complete = true;
      message.blocks = [{type: 'notice', key: 'providerSwitched429', text: '', detail: '', params: {from: 'Morph', to: 'Relace', status: 429, tokens: 180500}},
        {type: 'content', text: 'Готово.'}];
      message.usage = {read: 181000, written: 20, calls: 2, exact: true, provider: 'Relace', quantization: 'fp8',
        switches: [{from: 'Morph', to: 'Relace', status: 429, lost: 180500}],
        cache: {calls: 2, cached: 180000, fresh_first: 500, fresh: 181500, lost: 180500, worst: 181000, cause: 'provider', rows: []}};
      window.__fixture.emit(); }""")
    note = page.locator('.message.assistant .notice-block').last
    expect(note).to_have_text(re.compile(r"Morph перегружена \(429: слишком много запросов\), и OpenRouter передал запрос Relace\. .*: 180.500\."))
    chip = page.locator('.provider-chip').last
    expect(chip).to_have_text("Morph → Relace · FP8")
    expect(chip).to_have_attribute("title", re.compile(r"Morph → Relace \(429\)"))
    expect(page.locator('.cache-chip').last).to_contain_text("OpenRouter передал запрос другой компании")
