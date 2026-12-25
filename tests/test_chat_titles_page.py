"""The model's title on the page: it takes its place while the answer still comes, the switch is in
Settings -> Agent, and changing a chat's description leaves its title to the model."""
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_settings_choices import draft, tab  # noqa: E402


def test_the_title_comes_into_the_list_and_over_the_chat_with_the_answer(page):  # noqa: F811
    page.locator('.session-row').first.click()
    expect(page.locator('#messages')).to_contain_text('Готово.')  # the chat is open: the news comes after it, as from the app
    page.evaluate("""() => { const s = window.__fixture.session;
      window.__fixture.send('session_delta', { id: s.id, title: 'Ошибка сборки', status: 'running', message_count: s.messages.length + 1,
        tail: { id: 'new', role: 'assistant', complete: false, blocks: [{ type: 'content', text: 'Посмотрим.' }] } }); }""")
    expect(page.locator('.session-row').first).to_contain_text('Ошибка сборки')
    expect(page.locator('#session-title')).to_have_text('Ошибка сборки')
    expect(page.locator('#messages')).to_contain_text('Посмотрим.')


def test_the_switch_is_on_and_can_be_turned_off(page):  # noqa: F811
    tab(page, "agent")
    switch = page.locator('#toggle-chat_titles')
    expect(switch).to_be_checked()
    expect(page.locator('.settings-modal')).to_contain_text('Название чата придумывает модель')
    switch.click()
    assert draft(page, "chat_titles") is False


def test_a_new_description_does_not_make_the_title_the_users(page):  # noqa: F811
    def save(**fields):
        page.evaluate("""() => { const node = document.createElement('button'); node.dataset.action = 'session-edit';
          node.dataset.id = window.__fixture.session.id; node.id = 'edit-now'; document.body.append(node); node.click(); node.remove(); }""")
        for key, value in fields.items():
            page.locator(f'#session-{key}').fill(value)
        page.locator('[data-action="session-save"]').click()
        expect(page.locator('#session-name')).to_have_count(0)
        return page.evaluate("window.__fixture.calls.findLast((row) => row.method === 'session_action').args")
    told = save(description="Про сборку")
    assert told["description"] == "Про сборку" and "title" not in told
    assert save(name="Моё")["title"] == "Моё"
