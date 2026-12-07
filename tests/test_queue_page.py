"""On the page: a waiting message's buttons in the open and what comes back with it, and a running
subagent asked for its answer now."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)

PIXEL = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#session-topline')).to_be_visible()


def test_a_waiting_message_shows_its_buttons_and_comes_back_with_what_it_had(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""(pixel) => { const s = window.__fixture.session; s.status = 'running';
      s.messages.push({ id: 'wait-1', role: 'steering', text: 'посмотри на это', attachments: [], pending: true,
        images: [{ name: 'shot.png', thumb: pixel }],
        sent_images: [{ name: 'shot.png', thumb: pixel, data: pixel }],
        sent_files: [{ name: 'log.txt', size: 5, data: 'data:text/plain;base64,aGVsbG8=' }] });
      window.__fixture.emit(); }""", PIXEL)
    waiting = page.locator('.message.steering')
    take = waiting.locator('.pending-actions [data-action="steering-take"]')
    # In the open, with words on them: nothing to point at first, nothing to guess.
    expect(take).to_be_visible()
    expect(take).to_have_text('Забрать')
    assert take.evaluate("node => getComputedStyle(node.parentNode).opacity") == "1"
    expect(waiting.locator('.pending-actions [data-action="steering-now"]')).to_have_text('Отправить сейчас')
    take.click()
    # Back in the field as it was written: the text, the picture and the dropped file.
    expect(page.locator('#prompt')).to_have_value('посмотри на это')
    expect(page.locator('#attachments .image-chip')).to_have_count(1)
    expect(page.locator('#attachments .dropped-chip')).to_contain_text('log.txt')
    expect(page.locator('.message.steering')).to_have_count(0)
    # Delivered: no such buttons, and its own icons (copy) show inside it when pointed at.
    page.evaluate("""() => { const s = window.__fixture.session;
      s.messages.push({ id: 'done-1', role: 'steering', text: 'доставлено', attachments: [] }); window.__fixture.emit(); }""")
    done = page.locator('.message.steering')
    expect(done.locator('.pending-actions')).to_be_hidden()
    done.hover()
    expect(done.locator('.user-actions')).to_have_css('opacity', '1')
    box, inner = done.bounding_box(), done.locator('[data-action="copy-message"]').bounding_box()
    assert box["x"] <= inner["x"] and inner["x"] + inner["width"] <= box["x"] + box["width"]
    assert page.evaluate("window.uiErrors") == []


def test_a_running_subagent_is_asked_for_its_answer_now(page):  # noqa: F811
    open_chat(page)
    page.evaluate("""() => { window.__fixture.session.subagents = {worker: {id: 'worker', name: 'Проверка', agent: 'verification',
      run: 1, status: 'running', task: 'Проверить сборку', messages: [{id: 'm', role: 'assistant', complete: false, blocks: [
        {type: 'tool', name: 'run_command', args: {cmd_command: 'npm run build'}, state: 'running', result: ''}]}]}};
      window.__fixture.emit(); }""")
    page.locator('#agent-tabs [data-action="agent-tab"]').click()
    now = page.locator('#agent-tab-content [data-action="subagent-answer-now"]')
    expect(now).to_have_text('Ответить сейчас')
    expect(now).to_have_attribute('title', re.compile('Задача не отменяется'))
    # Beside stopping the subagent, not in its place.
    expect(page.locator('#agent-tab-content [data-action="cancel-subagent"]')).to_be_visible()
    now.click()
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'subagent_answer_now')")
    call = [row for row in page.evaluate("window.__fixture.calls") if row["method"] == "subagent_answer_now"][-1]["args"]
    assert call == {"id": "fixture-session", "subagent_id": "worker"}
    # Asked already: it stays so while this run goes on, whatever else is drawn again.
    page.evaluate("""() => { const block = window.__fixture.session.subagents.worker.messages[0].blocks[0];
      block.state = 'done'; window.__fixture.emit(); }""")
    expect(page.locator('#agent-tab-content [data-action="subagent-stop-tool"]')).to_have_count(0)
    expect(now).to_be_disabled()
    # The main agent continued it: a new run, which can be asked again.
    page.evaluate("() => { window.__fixture.session.subagents.worker.run = 2; window.__fixture.emit(); }")
    expect(now).to_be_enabled()
    page.evaluate("() => { window.__fixture.session.subagents.worker.status = 'completed'; window.__fixture.emit(); }")
    expect(now).to_have_count(0)
    assert page.evaluate("window.uiErrors") == []
