"""Schemes in the team mode, on the page: the mode only with the experiment on, the leader in place of
the start, links that only say what two blocks talk about, the helpers under each block, and what a
run shows (who works, who waits for whom, and stop buttons only on what works)."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import builtin, page, preload  # noqa: F401,E402 (fixture)


def calls(page, method):
    return page.evaluate("(method) => window.__fixture.calls.filter((c) => c.method === method).map((c) => c.args)", method)


def open_schemes(page):
    page.locator('[data-action="schemes-open"]').click()
    expect(page.locator("#scheme-canvas")).to_be_visible()


def close_schemes(page):
    page.locator('.schemes-modal [data-action="close-modal"]').click()
    expect(page.locator(".schemes-modal")).to_have_count(0)


def team_on(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    page.locator('[data-experiment-switch="scheme_team_mode"]').check()
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator(".settings-modal")).to_have_count(0)


def with_scheme(page, scheme, runs=()):
    """The schemes window shows this scheme first (and these runs), with the experiment on."""
    open_schemes(page)
    close_schemes(page)
    page.evaluate("""([scheme, runs]) => {
      window.__fixture.settings.scheme_team_mode = true;
      window.__fixture.schemes.schemes.unshift(scheme);
      window.__fixture.schemes.runs.push(...runs);
    }""", [scheme, list(runs)])
    open_schemes(page)


def helper(id, name, kind, **extra):
    return {"id": id, "name": name, "kind": kind, "when": "", "prompt": "", "tools": "all", "tool_list": [], "mcp": False,
            "mcp_servers": [], "permission_mode": "", "max_parallel": 1, "profile": "", "model": "", "reasoning": "",
            "subagents": False, **extra}


def block(id, name, x, y, **extra):
    return {"id": id, "name": name, "prompt": "", "x": x, "y": y, "start": False, "main": False, "tools": "all", "tool_list": [],
            "mcp": False, "subagents": False, "model": "", "permission_mode": "", "asks": "sender", "helpers": [], **extra}


def team(blocks, links, **extra):
    return {"id": "t1", "name": "Команда", "project": "F:/work/atlas", "mode": "team", "done_when": "", "max_steps": 20,
            "max_turns": 60, "cost_limit": 0, "permission_mode": "acceptEdits", "close_engines": True,
            "checks": {"commands": [], "on_fail": "stop"}, "after": {"notify": True, "git": "none", "commands": []},
            "finish": {"x": 0, "y": 0}, "blocks": blocks, "links": links, **extra}


def test_the_team_mode_shows_only_with_the_experiment_and_draws_helpers(page):  # noqa: F811
    open_schemes(page)
    expect(page.locator('#scheme-inspector [data-scheme-field="mode"]')).to_have_count(0)
    close_schemes(page)
    team_on(page)
    open_schemes(page)
    page.locator('#scheme-inspector [data-scheme-field="mode"]').select_option("team")
    canvas = page.locator("#scheme-canvas")
    expect(canvas.locator(".scheme-tag.leader")).to_have_count(1)
    expect(canvas.locator(".scheme-tag.main")).to_have_count(0)
    expect(canvas.locator(".scheme-link-label:not(.done)")).to_have_count(0)  # no conditions in a team
    expect(page.locator('#scheme-inspector [data-scheme-field="max_turns"]')).to_have_value("60")
    second = canvas.locator(".scheme-block:not(.scheme-finish)").nth(1)
    second.locator('[data-action="scheme-helper-add"]').click()
    form = page.locator("#scheme-inspector")
    form.locator('[data-scheme-field="helper.name"]').fill("Вёрстка")
    form.locator('[data-scheme-field="helper.kind"]').select_option("subsession")
    expect(second.locator(".scheme-helper")).to_contain_text("Вёрстка")
    # A link in a team says what two blocks talk about, nothing of conditions.
    canvas.locator(".scheme-link[data-link] .hit").first.click(force=True)
    expect(form.locator('[data-scheme-field="link.kind"]')).to_have_count(0)
    form.locator('[data-scheme-field="link.about"]').fill("план")
    expect(canvas.locator(".scheme-link-label:not(.done)")).to_contain_text("план")
    page.locator('[data-action="scheme-save"]').click()
    saved = calls(page, "scheme_save")[-1]
    assert saved["mode"] == "team" and saved["blocks"][1]["helpers"][0]["kind"] == "subsession"
    assert saved["blocks"][1]["helpers"][0]["name"] == "Вёрстка" and saved["links"][0]["about"] == "план"
    assert page.evaluate("window.uiErrors") == []


def test_lines_go_round_the_helper_trays(page):  # noqa: F811
    tray = [helper("h1", "Поиск", "subagent"), helper("h2", "Вёрстка", "subsession"), helper("h3", "Отзывы", "session")]
    with_scheme(page, team([block("c", "Тест", 40, 300, start=True), block("a", "Разработчик", 300, 150, helpers=tray),
                            block("b", "Ревью", 620, 100)], [{"id": "l1", "from": "c", "to": "b", "kind": "always", "text": "",
                                                               "context": "keep", "about": ""}]))
    layout = page.evaluate("""() => {
      const boxes = [...document.querySelectorAll('#scheme-blocks [data-block]')].map((node) => ({
        id: node.dataset.block, x: node.offsetLeft, y: node.offsetTop, w: node.offsetWidth, h: node.offsetHeight }));
      const lines = [...document.querySelectorAll('#scheme-links .scheme-link')].map((group) => {
        const line = group.querySelector('.line'), total = line.getTotalLength(), points = [];
        for (let at = 0; at <= total; at += 2) { const p = line.getPointAtLength(at); points.push({ x: p.x, y: p.y }); }
        return { id: group.dataset.link || 'done', points };
      });
      return { boxes, lines };
    }""")
    developer = next(box for box in layout["boxes"] if box["id"] == "a")
    assert developer["h"] > 150  # the card holds its helpers
    for line in layout["lines"]:
        for box in layout["boxes"]:
            assert not any(box["x"] + 2 < p["x"] < box["x"] + box["w"] - 2 and box["y"] + 2 < p["y"] < box["y"] + box["h"] - 2
                           for p in line["points"]), (line["id"], box["id"])


def test_a_subagent_helper_offers_no_more_than_its_block(page):  # noqa: F811
    with_scheme(page, team([block("lead", "Лид", 40, 60, start=True, permission_mode="default",
                                  helpers=[helper("h1", "Поиск", "subagent")])], []))
    page.locator('#scheme-canvas [data-helper="lead/h1"]').click()
    form = page.locator("#scheme-inspector")
    expect(form.locator('[data-scheme-field="helper.mcp"]')).to_have_count(0)  # its block has no MCP
    modes = form.locator('[data-scheme-field="helper.permission_mode"] option')
    assert [modes.nth(index).get_attribute("value") for index in range(modes.count())] == ["", "default", "plan"]
    form.locator('[data-scheme-field="helper.kind"]').select_option("subsession")
    expect(form.locator('[data-scheme-field="helper.mcp"]')).to_have_count(1)
    modes = form.locator('[data-scheme-field="helper.permission_mode"] option')
    assert modes.count() == 5 and form.locator('[data-scheme-field="helper.profile"]').count() == 1


def test_only_working_blocks_and_helpers_have_stop_buttons(page):  # noqa: F811
    link = {"kind": "always", "text": "", "context": "keep"}
    scheme = team([block("lead", "Лид", 40, 60, start=True), block("dev", "Разработчик", 380, 60, helpers=[helper("lay", "Вёрстка", "subsession")]),
                   block("test", "Тест", 380, 380)],
                  [{**link, "id": "l1", "from": "lead", "to": "dev", "about": "код"}, {**link, "id": "l2", "from": "dev", "to": "test", "about": ""}])
    row = {"chat": "", "state": "idle", "waiting_for": [], "queued": 0, "thinking": False}
    run = {"id": "r1", "scheme_id": "t1", "name": "Команда", "task": "Сделай лендинг", "status": "running", "chat": "fixture-session",
           "current_block": "", "started": 1, "finished": None, "result": "", "reason": "", "steps": [], "asking": "",
           "team": {"leader": "lead", "turns": 1, "max_turns": 60, "cost": 0.0123, "cost_limit": 0,
                    "blocks": {"lead": {**row, "chat": "c-lead", "state": "waiting", "waiting_for": ["Разработчик"]},
                               "dev": {**row, "chat": "c-dev", "state": "working", "queued": 1, "thinking": True},
                               "test": row},
                    "calls": [{"from": "lead", "to": "dev", "status": "working"}],
                    "helpers": {"dev": {"lay": [
                        {"instance": "i1", "number": 1, "kind": "subsession", "chat": "c-lay1", "subagent": "", "status": "working",
                         "thinking": False, "browser": True},
                        {"instance": "i2", "number": 2, "kind": "subsession", "chat": "c-lay2", "subagent": "", "status": "done",
                         "thinking": False, "browser": False}]}}}}
    with_scheme(page, scheme, [run])
    canvas = page.locator("#scheme-canvas")
    dev, test, lead = (canvas.locator(f'.scheme-block[data-block="{key}"]') for key in ("dev", "test", "lead"))
    expect(dev).to_have_class(re.compile(r"\brunning\b"))
    expect(dev.locator('.scheme-team-state [data-action="scheme-stop-turn"]')).to_have_count(1)
    expect(dev.locator('.scheme-team-state [data-action="scheme-stop-thinking"]')).to_have_count(1)
    expect(dev.locator(".scheme-team-state")).to_contain_text("в очереди: 1")
    expect(test.locator('[data-action^="scheme-stop"]')).to_have_count(0)
    expect(lead).to_have_class(re.compile(r"\bwaiting\b"))
    expect(lead.locator(".scheme-team-state")).to_contain_text("ждёт ответа: Разработчик")
    expect(lead.locator('[data-action="scheme-stop-thinking"]')).to_have_count(0)  # it does not think now
    first, second = dev.locator(".scheme-instance").nth(0), dev.locator(".scheme-instance").nth(1)
    expect(first.locator('[data-action="scheme-stop-turn"]')).to_have_count(1)
    expect(first.locator('[data-action="scheme-open-browser"]')).to_have_count(1)
    expect(second.locator('[data-action^="scheme-stop"]')).to_have_count(0)
    expect(second.locator('[data-action="scheme-open-browser"]')).to_have_count(0)
    expect(canvas.locator(".scheme-link.waiting")).to_have_count(1)
    expect(page.locator("#scheme-runs")).to_contain_text("ходов 1 из 60")
    expect(page.locator("#scheme-runs")).to_contain_text("$0.0123")
    dev.locator('.scheme-team-state [data-action="scheme-stop-thinking"]').click()
    assert calls(page, "stop_thinking")[-1] == {"id": "c-dev"}
    first.locator('[data-action="scheme-stop-turn"]').click()
    assert calls(page, "cancel")[-1] == {"id": "c-lay1"}
    assert page.evaluate("window.uiErrors") == []


def test_link_words_stand_out_from_their_lines_and_grow_with_the_text(page):  # noqa: F811
    """A line's words in the colour of text, not of the line (grey on grey was hard to read), a size
    larger, and growing with the text size of Settings -> Appearance."""
    open_schemes(page)  # the template: a chain with words on its lines
    looks = """() => {
      const label = document.querySelector('#scheme-words .scheme-link-label:not(.done):not(.selected) text');
      const line = document.querySelector('#scheme-links .scheme-link:not(.selected) .line');
      const probe = document.createElement('span');
      probe.style.color = 'var(--ink)';
      document.body.append(probe);
      const ink = getComputedStyle(probe).color;
      probe.remove();
      return { text: getComputedStyle(label).fill, line: getComputedStyle(line).stroke, ink,
               size: parseFloat(getComputedStyle(label).fontSize) };
    }"""
    seen = page.evaluate(looks)
    assert seen["text"] != seen["line"] and seen["text"] == seen["ink"] and seen["size"] >= 12
    close_schemes(page)
    page.evaluate("document.documentElement.style.setProperty('--text-scale', '1.5')")
    open_schemes(page)
    assert page.evaluate(looks)["size"] >= 18
    words = page.evaluate("""() => [...document.querySelectorAll('#scheme-words .scheme-link-label text')].map((text) => {
      const box = text.getBBox(); return { x: box.x, y: box.y, w: box.width, h: box.height }; })""")
    for index, one in enumerate(words):  # larger words still keep clear of each other
        for other in words[index + 1:]:
            assert not (one["x"] < other["x"] + other["w"] and other["x"] < one["x"] + one["w"]
                        and one["y"] < other["y"] + other["h"] and other["y"] < one["y"] + one["h"]), (one, other)


def test_how_a_block_and_a_helper_fared_is_told_by_a_sign_too(page):  # noqa: F811
    """Not by the colour of an edge or a dot alone."""
    names = {"b1": "Кодер", "b2": "Проверяющий", "b3": "Документы", "b4": "Сборка"}
    blocks = [block(id, name, 40 + 280 * at, 40, start=id == "b1") for at, (id, name) in enumerate(names.items())]
    step = lambda id, **more: {"block": id, "name": names[id], "chat": "fixture-session", "status": "done", "confident": True, **more}  # noqa: E731
    run = {"id": "r1", "scheme_id": "t1", "name": "Команда", "task": "x", "chat": "fixture-session", "current_block": "", "started": 1, "finished": 2, "result": "", "reason": ""}
    with_scheme(page, team(blocks, [], mode="chain"), [{**run, "status": "running", "steps": [step("b1"), step("b2", confident=False), step("b3", status="running")]}])
    sign = lambda id: page.locator(f'#scheme-blocks [data-block="{id}"] .scheme-sign')  # noqa: E731
    expect(sign("b1")).to_have_attribute("aria-label", "Блок уверен в результате")
    expect(sign("b2")).to_have_attribute("aria-label", "Блок не уверен")
    expect(sign("b3")).to_have_attribute("aria-label", re.compile("абота"))
    expect(sign("b4")).to_have_count(0)  # it has not run
    assert len({sign(id).inner_html() for id in ("b1", "b2", "b3")}) == 3
    close_schemes(page)
    # The helpers of a block in the team mode, and a block whose turn failed after all is over.
    page.evaluate("() => { window.__fixture.schemes.runs.length = 0; window.__fixture.schemes.schemes.shift(); }")
    helpers = [{"id": f"i{at}", "number": at, "status": status, "chat": "fixture-session"} for at, status in enumerate(("working", "done", "failed", "stopped"), 1)]
    blocks = [block("b1", "Главный", 40, 40, start=True, helpers=[helper("h1", "Помощник", "agent", max_parallel=4)]), block("b2", "Второй", 440, 40)]
    with_scheme(page, team(blocks, []), [{**run, "status": "done", "steps": [], "team": {"blocks": {"b1": {"state": "idle", "chat": "fixture-session"}, "b2": {"state": "failed", "chat": "fixture-session"}},
                                                                                         "helpers": {"b1": {"h1": helpers}}}}])
    expect(sign("b2")).to_have_count(1)
    marks = page.locator(".scheme-instance-open")
    expect(marks).to_have_count(4)
    assert len(set(marks.evaluate_all("(nodes) => nodes.map((node) => node.firstElementChild.outerHTML)"))) == 4
