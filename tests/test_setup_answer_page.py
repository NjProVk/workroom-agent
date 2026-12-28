"""The first run: what the server answered stands under the button that asked it, in sight without scrolling, whatever the
window's height; so do the models it has, to choose one."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)

SEEN = """(where) => { const body = document.querySelector('.setup-body').getBoundingClientRect(), box = document.querySelector(where).getBoundingClientRect();
  return box.height > 0 && box.top >= body.top - 0.5 && box.bottom <= body.bottom + 0.5; }"""


@pytest.fixture
def model_step(page):  # noqa: F811
    page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    page.evaluate("sessionStorage.setItem('fixtureSettings', JSON.stringify({ language: 'ru' }))")
    return page


@pytest.mark.parametrize("size", [(1820, 960), (1280, 800), (1000, 620)])
def test_the_answer_is_seen_where_it_was_asked(model_step, size):
    page = model_step
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.reload()
    page.wait_for_function("window.agentSimReady === true")
    page.locator('[data-action="setup-next"]').click()
    page.locator('[data-action="setup-cloud"][data-id="custom"]').click()
    ask = page.locator('[data-action="setup-check"]')
    for key, said in (("bad-key", "failed"), ("good-key", "connected")):
        page.locator('[data-setup="url"]').fill("http://192.168.1.77:8080/v1")
        page.locator('[data-setup="key"]').fill(key)
        ask.scroll_into_view_if_needed()
        ask.click()
        expect(page.locator(".setup-status")).to_have_class(f"setup-status {said}")
        assert page.evaluate(SEEN, ".setup-status"), said
        # Under its button, in the same column.
        button, answer = ask.bounding_box(), page.locator(".setup-status").bounding_box()
        assert answer["y"] >= button["y"] + button["height"] and abs(answer["x"] - button["x"]) < 2
    assert page.evaluate(SEEN, ".setup-answer .setup-model")


def test_a_server_of_this_computer_shows_its_models_at_once(model_step):
    page = model_step
    page.set_viewport_size({"width": 1000, "height": 620})
    page.reload()
    page.wait_for_function("window.agentSimReady === true")
    page.locator('[data-action="setup-next"]').click()
    page.locator('[data-action="setup-server"]').click()
    expect(page.locator(".setup-status")).to_have_class("setup-status connected")
    assert page.evaluate(SEEN, ".setup-answer")
