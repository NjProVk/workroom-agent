"""The Watchers window over the app's own code: the list with what each saw, the form in three steps that looks before it
starts one, the journal, and the card under the answer of the agent that set one up. Only the looking is played here."""
import json
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services import watch_sources, watchers  # noqa: E402
from sim_gui.services.watch_sources import Reading, Trouble  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_qt_bridge import bridge_with_chat, spin_until  # noqa: E402

HOUR, DAY = 3600, 86400
FLAT, COIN, NEWS = "https://homes.example.com/flat/12", "https://api.example.com/price?ids=bitcoin", "https://models.example.com/blog"


def entries(*titles):
    return [{"id": title, "title": title, "link": f"{NEWS}/{index}", "text": ""} for index, title in enumerate(titles)]


class World:
    """The page, the app behind it, and what stands at each address."""

    def __init__(self, page, app, bridge, monkeypatch):  # noqa: F811
        self.page, self.app, self.bridge, self.hub = page, app, bridge, bridge.watchers
        self.there = {FLAT: Reading(text="92 000", number=92000, title="Двухкомнатная на Лесной"), NEWS: Reading(items=entries("Muse 5 вышла", "Обзор моделей"), title="Блог о моделях"),
                      COIN: Reading(text='{"bitcoin": …}', title="api.example.com", choices=[{"path": "bitcoin.usd", "value": "92000.5"}, {"path": "bitcoin.name", "value": "BTC"}])}
        self.told, self.answers = [], {}
        monkeypatch.setattr(watch_sources, "read", self.read)
        bridge.changed.connect(lambda raw: self.told.append(json.loads(raw)))
        bridge.response.connect(lambda raw: self.answers.update({json.loads(raw)["id"]: json.loads(raw)}))
        page.expose_function("fixtureAnswer", self.answer)

    def read(self, source, address, _context):
        found = self.there.get(address or source.get("folder") or source.get("command"))
        if isinstance(found, Trouble) or found is None:
            raise found or Trouble("missing", "404")
        if source.get("path") and found.choices:
            value = next((row["value"] for row in found.choices if row["path"] == source["path"]), None)
            return Reading(text=value, number=watchers.number(value), title=source["path"], choices=found.choices)
        return found

    def answer(self, method, args):
        self.answers.pop("p", None)
        self.bridge.request(json.dumps({"id": "p", "method": method, "args": json.loads(args)}))
        spin_until(self.app, lambda: "p" in self.answers)
        answer = self.answers["p"]
        return json.dumps({"error": answer.get("error"), "result": answer.get("result"), "wrong": answer.get("wrong")})

    def settle(self):
        spin_until(self.app, lambda: not self.hub.busy and not self.hub.asked and not self.hub.jobs and not self.bridge.tasks)

    def heard(self):
        """What the app told the page meanwhile."""
        self.settle()
        self.page.evaluate("(view) => window.__fixture.send('watchers', view)", self.hub.view())

    def save(self, **row):
        saved = self.hub.save({"when": [{"is": "change"}], "do": [{"do": "app"}], **row}, "", {"by": "user"})
        self.settle()
        return saved

    def write(self, row, *rows, **state):
        """The journal as days of work would have left it: (kind, seconds ago, the rest of the line)."""
        own, now = self.hub.state(row["id"]), time.time()
        own["journal"] = [{"kind": kind, "at": now - ago, **{key: now - value if key in {"until", "next"} else value for key, value in more.items()}} for kind, ago, more in rows]
        own.update(started=True, at=now - rows[-1][1], next=now + HOUR, **state)

    def show(self, **settings):
        self.page.evaluate("(more) => { window.fixtureAnswers = ['watchers']; const f = window.__fixture; Object.assign(f.settings, { watchers: true, ...more }); f.send('settings', f.settings); }", settings)
        return self.page.locator("#watchers-link")


@pytest.fixture
def world(page, tmp_path, monkeypatch):  # noqa: F811
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "ru"})
    bridge.settings.values["watchers"] = True
    bridge.schedule_timer.stop()
    made = World(page, app, bridge, monkeypatch)
    yield made
    bridge.close()


def sample(world):
    """A week of a person's life with four watchers."""
    flat = world.save(name="Квартира на Лесной", source={"kind": "page", "address": FLAT, "place": {"near": "Цена"}, "local": True}, every=30, when=[{"is": "below", "value": 90000}],
                      do=[{"do": "app"}, {"do": "channel", "to": "telegram", "after": 15}, {"do": "agent", "task": "Подготовь письмо продавцу, ничего не отправляй"}], quiet={"on": True})
    news = world.save(name="Новые модели", source={"kind": "feed", "address": NEWS, "local": True}, every=60, when=[{"is": "new"}], judge={"on": True, "ask": "только новые модели, без обзоров"})
    server = world.save(name="Домашний сервер", source={"kind": "alive", "address": "nas.home.example:443", "local": True}, every=5, when=[{"is": "down", "times": 2}, {"is": "up"}])
    bills = world.save(name="Счета из «Загрузок»", source={"kind": "folder", "folder": "C:/Users/me/Downloads", "mask": "*.pdf"}, when=[{"is": "new"}], paused=True)
    world.write(flat, ("start", 8 * DAY, {"to": "96 000"}), ("same", 7 * DAY, {"to": "96 000", "until": 2 * DAY, "count": 240}),
                ("event", 1.4 * DAY, {"why": ["change"], "from": "96 000", "to": "92 000", "did": [{"do": "app"}, {"do": "channel", "to": "Telegram"}]}),
                ("same", 1.3 * DAY, {"to": "92 000", "until": 12 * HOUR, "count": 41}), ("gap", 11 * HOUR, {"until": 5 * HOUR, "why": "asleep"}),
                ("event", 4 * HOUR, {"why": ["below"], "from": "92 000", "to": "89 500", "tokens": 4120, "did": [{"do": "app"}, {"do": "channel", "note": "later"}, {"do": "agent", "chat": "fixture-session"}]}),
                ("notSeen", 3.75 * HOUR, {"to": "Telegram"}), ("same", 3 * HOUR, {"to": "89 500", "until": 600, "count": 6}), last="89500", unseen=1)
    world.write(news, ("start", 5 * DAY, {"to": "Обзор моделей"}), ("event", 9 * HOUR, {"why": ["new"], "items": [{"title": "Обзор пяти моделей", "link": NEWS + "/r"}], "tokens": 640, "did": [{"do": "judge", "note": "no", "text": "это обзор"}]}),
                ("event", 2 * HOUR, {"why": ["new"], "items": [{"title": "Muse 5 вышла", "link": NEWS + "/5"}], "tokens": 655, "did": [{"do": "judge", "note": "yes", "text": "новая модель"}, {"do": "app"}]}), last="Muse 5 вышла")
    world.write(server, ("start", 3 * DAY, {"to": "12 ms"}), ("same", 3 * DAY, {"to": "12 ms", "until": 8 * HOUR, "count": 700}), ("trouble", 7 * HOUR, {"why": "local", "text": "nas.home.example:443", "until": 300, "count": 80}), last="12 ms",
                trouble={"code": "local", "detail": "nas.home.example:443", "since": time.time() - 7 * HOUR}, unseen=0)
    world.hub.bridge.notify("watchers", world.hub.view())
    return flat, news, server, bills


def test_the_link_is_there_only_while_switched_on_and_counts_what_waits(world, page):  # noqa: F811
    expect(page.locator("#watchers-link")).to_be_hidden()
    sample(world)
    link = world.show()
    expect(link).to_be_visible()
    expect(link.locator(".watch-mark")).to_contain_text("2")  # one with news, one that cannot look
    world.show(watchers=False)
    expect(link).to_be_hidden()


def test_the_list_and_one_watcher_with_its_journal(world, page):  # noqa: F811
    flat, news, server, _bills = sample(world)
    world.show().click()
    window = page.locator(".watchers-modal")
    rows = window.locator(".watch-row")
    expect(rows).to_have_count(4)
    expect(rows.nth(0)).to_contain_text("Квартира на Лесной")
    expect(rows.nth(0)).to_contain_text("Страница · каждые 30 мин")
    expect(rows.nth(0)).to_contain_text("Сейчас: 89 500 · скажу, когда станет ниже 90 000")
    expect(rows.nth(1)).to_contain_text("раз в час")
    expect(rows.nth(2).locator(".watch-badge")).to_have_text("посмотри")
    expect(rows.nth(3).locator(".watch-badge")).to_have_text("на паузе")
    expect(window.locator("#watch-gap")).to_contain_text("никто не смотрел: компьютер спал")
    detail = window.locator("#watch-detail")
    expect(detail.locator(".watch-seen strong")).to_have_text("89 500")
    expect(detail).to_contain_text("Станет ниже 90 000")
    expect(detail).to_contain_text("Если не увидишь за 15 мин, написать в Telegram")
    lines = detail.locator(".watch-journal li")
    expect(lines).to_have_count(8)
    expect(lines.nth(0)).to_contain_text("89 500, без изменений")
    expect(lines.nth(2)).to_contain_text("92 000 → 89 500")
    expect(lines.nth(2)).to_contain_text("4 120 токенов")
    expect(lines.nth(3)).to_contain_text("компьютер спал")
    expect(lines.nth(5)).to_contain_text("модель не нужна")
    # Opened is seen: its mark goes, here and in the app.
    assert world.hub.state(flat["id"])["unseen"] == 0
    rows.nth(1).click()
    expect(detail.locator(".watch-journal li").nth(0)).to_contain_text("модель: важно. новая модель")
    expect(detail.locator(".watch-journal a").first).to_have_text("Muse 5 вышла")
    # From the keyboard, and paused from here.
    rows.nth(0).focus()
    page.keyboard.press("Enter")
    expect(rows.nth(0)).to_have_attribute("aria-pressed", "true")
    detail.locator("#watch-pause").click()
    expect(rows.nth(0).locator(".watch-badge")).to_have_text("на паузе")
    assert world.hub.find(flat["id"])["paused"]
    expect(detail.locator("#watch-pause")).to_have_text("Продолжить")
    detail.locator('[data-action="watch-remove"]').click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(rows).to_have_count(3)


ORDER = """(node) => { const pieces = [], walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT), range = document.createRange();
  for (let text; (text = walk.nextNode());) for (const found of text.data.matchAll(/89|500|₴/g)) {
    range.setStart(text, found.index); range.setEnd(text, found.index + found[0].length); pieces.push([range.getBoundingClientRect().x, found[0]]); }
  return pieces.sort((a, b) => a[0] - b[0]).map((piece) => piece[1]).join(' '); }"""


@pytest.mark.parametrize("language", ["ar", "ur", "ru"])
def test_a_price_reads_the_same_way_in_every_language(world, page, language):  # noqa: F811
    """Among Arabic words the groups of a number and its currency would change places: "₴ 500 89"."""
    flat, *_rest = sample(world)
    world.hub.state(flat["id"])["last"] = "89 500 ₴"
    world.there[FLAT] = Reading(text="89 500 ₴", number=89500, title="Двухкомнатная на Лесной")
    page.evaluate("""(ids) => { const s = window.__fixture.session; s.messages.push({ id: 'a9', role: 'assistant', complete: true, watchers: ids, blocks: [{ type: 'content', text: 'Готово, слежу.' }] }); window.__fixture.emit(); }""", [flat["id"]])
    link = world.show(language=language)
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    world.heard()
    card = page.locator('[data-message="a9"] .watch-card dd').first
    expect(card).to_contain_text("89")
    assert card.evaluate(ORDER) == "89 500 ₴", "the agent's card"
    link.click()
    window = page.locator(".watchers-modal")
    assert window.locator(".watch-seen strong").evaluate(ORDER) == "89 500 ₴", "written large"
    assert window.locator(".watch-row .watch-now").first.evaluate(ORDER).startswith("89 500 ₴"), "in the list"
    window.locator("#watch-new").click()
    window.locator("#watch-kind-page").click()
    window.locator("#watch-address").fill(FLAT)
    window.locator("#watch-try").click()
    found = window.locator(".watch-found strong")  # in the form, and beside it in the watcher as it will be
    expect(found).to_have_count(2)
    assert [node.evaluate(ORDER) for node in found.all()] == ["89 500 ₴"] * 2, "what the form found"


def test_the_form_looks_first_and_starts_from_what_it_saw(world, page):  # noqa: F811
    world.bridge.shown.rows = [{"id": "a1", "name": "Счёт за месяц"}]
    world.show().click()
    window = page.locator(".watchers-modal")
    expect(window.locator(".watch-empty")).to_contain_text("Дозорных пока нет")
    window.locator('#watch-new').click()
    form = window.locator("#watch-form")
    expect(form.locator("#watch-say")).to_be_focused()
    form.locator("#watch-kind-json").click()
    expect(form.locator("#watch-kind-json")).to_be_focused()
    # An address that is none is said at its field.
    form.locator("#watch-address").fill("nowhere")
    form.locator("#watch-try").click()
    expect(form.locator("#watch-address")).to_have_attribute("aria-invalid", "true")
    expect(form).to_contain_text("Адрес начинается с https://")
    form.locator("#watch-address").fill(COIN)
    page.keyboard.press("Enter")
    # Several values: one is chosen from what there is.
    window.locator(".watch-choices button:visible").first.click()
    expect(form.locator("#watch-path")).to_have_value("bitcoin.usd")
    expect(window.locator(".watch-found strong:visible")).to_have_text("92 000,5")
    form.locator("#watch-name").fill("Биткоин")
    form.locator("select#watch-when-0").evaluate("node => { node.value = 'below'; node.dispatchEvent(new Event('change', { bubbles: true })); }")
    form.locator("#watch-save").click()
    expect(form).to_contain_text("Впиши число")
    form.locator("#watch-when-0-value").fill("90 000")
    # The steps change places from the keyboard, and keep what is typed into them.
    form.locator('[data-do="agent"]').click()
    form.locator("#watch-do-1").fill("Напиши, почему упала")
    form.locator("#watch-do-up-1").focus()
    page.keyboard.press("Enter")
    expect(form.locator(".watch-do strong").first).to_have_text("Дать задачу агенту")
    expect(form.locator("#watch-do-0")).to_have_value("Напиши, почему упала")
    # What was shown once in the browser is a step as well.
    form.locator('[data-do="shown"]').click()
    form.locator("select#watch-do-2").evaluate("node => { node.value = 'a1'; node.dispatchEvent(new Event('change', { bubbles: true })); }")
    form.locator("#watch-save").click()
    expect(window.locator("#watch-title")).to_have_text("Биткоин")
    expect(window).to_contain_text("действие «Счёт за месяц»")
    row, = world.hub.rows
    assert row["source"]["path"] == "bitcoin.usd" and row["when"] == [{"is": "below", "value": 90000}] and [step["do"] for step in row["do"]] == ["agent", "app", "shown"] and row["do"][2]["action"] == "a1"
    assert world.hub.state(row["id"])["last"] == "92000.5"
    expect(window.locator(".watch-journal li")).to_contain_text("Начал следить. Сейчас: 92 000,5")
    # Changed: the form comes back as it was.
    window.locator("#watch-edit").click()
    expect(form.locator("#watch-when-0-value")).to_have_value("90000")
    form.locator("#watch-name").fill("Bitcoin")
    # What is typed is still there after the window was closed.
    page.keyboard.press("Escape")
    expect(window).to_have_count(0)
    page.locator("#watchers-link").click()
    expect(form.locator("#watch-name")).to_have_value("Bitcoin")
    form.locator("#watch-save").click()
    expect(window.locator("#watch-title")).to_have_text("Bitcoin")
    assert world.hub.rows[0]["name"] == "Bitcoin" and len(world.hub.rows) == 1


def test_what_to_watch_may_be_said_in_ones_own_words(world, page):  # noqa: F811
    """The fields want an address. In words, the agent finds where to look, in a chat of its own."""
    words, sent = "Скажи, когда билеты до Лиссабона станут дешевле 120 €", "window.__fixture.calls.filter((call) => call.method === 'send').map((call) => call.args)"
    page.locator('[data-action="session"]').first.click()
    page.locator("#prompt").fill("Недописанное")
    world.show().click()
    window = page.locator(".watchers-modal")
    said = window.locator("#watch-say")
    window.locator("#watch-say-send").click()
    expect(window.locator(".field-wrong")).to_have_text("Напиши, за чем следить")
    said.fill(words)
    # What is written goes along to the form, and stays while the form is drawn anew or the window is closed.
    window.locator(".watch-empty").locator('[data-action="watch-new"]').click()
    expect(said).to_have_value(words)
    window.locator("#watch-kind-json").click()
    expect(said).to_have_value(words)
    page.keyboard.press("Escape")
    page.locator("#watchers-link").click()
    expect(said).to_have_value(words)
    said.press("Shift+Enter")
    assert page.evaluate(sent) == []
    said.fill(words)
    # Fields that were filled are lost only at the user's word.
    window.locator("#watch-name").fill("Билеты")
    said.press("Enter")
    confirm(page, False)
    assert page.evaluate(sent) == [] and window.count() == 1
    said.press("Enter")
    confirm(page, True)
    expect(window).to_have_count(0)
    (message,) = page.evaluate(sent)
    assert message["text"] == "Поставь дозорного (watch): " + words and not message.get("id") and message["attachments"] == message["images"] == []
    # What stood unfinished in the open chat is still its own.
    assert page.evaluate("Object.values(window.__fixture.calls.filter((call) => call.method === 'save_draft').at(-1).args)").count("Недописанное") == 1
    # Sent once: the next watcher begins with an empty field, and one that is there has none.
    page.locator("#watchers-link").click()
    window.locator("#watch-new").click()
    expect(said).to_have_value("")
    flat, *_rest = sample(world)
    world.heard()
    window.locator('[data-action="watch-cancel"]').click()
    window.locator(".watch-row").first.click()
    window.locator("#watch-edit").click()
    expect(window.locator("#watch-name")).to_be_focused()
    expect(said).to_have_count(0)


def test_beside_the_form_stands_the_watcher_as_it_will_be(world, page):  # noqa: F811
    page.set_viewport_size({"width": 1820, "height": 980})
    world.show().click()
    window = page.locator(".watchers-modal")
    window.evaluate("(node) => { node.style.width = '1780px'; node.style.maxWidth = 'none'; }")
    page.locator("#watch-new").click()
    ahead = page.locator("#watch-ahead")
    expect(ahead).to_contain_text("Как это будет")
    expect(ahead).to_contain_text("Новый дозорный")
    facts = ahead.locator(".watch-facts")
    expect(facts).to_contain_text("Сообщить в приложении")
    expect(ahead.locator(".watch-card-head")).to_contain_text("Страница · раз в час")
    expect(ahead).to_contain_text("здесь появится то, что дозорный видит прямо сейчас")
    # It follows what is typed, and leaves the field where the typing goes on.
    page.locator("#watch-name").fill("Квартира на Лесной")
    expect(ahead.locator(".watch-card-head")).to_contain_text("Квартира на Лесной")
    page.locator("#watch-address").fill(FLAT)
    page.locator("#watch-address").press("Enter")
    expect(ahead.locator(".watch-found")).to_contain_text("92 000")
    expect(page.locator("#watch-tried")).to_be_hidden()  # said once, where there is room
    page.locator("#watch-when-0").locator("xpath=ancestor::*[contains(@class, 'inline-select')]").locator(".inline-select-trigger").click()
    page.get_by_role("option", name="число станет ниже").click()
    expect(facts).not_to_contain_text("Когда сообщить")  # half of a condition says nothing yet
    page.locator("#watch-when-0-value").press_sequentially("90000")
    expect(facts).to_contain_text("90 000")
    expect(page.locator("#watch-when-0-value")).to_be_focused()
    gap = ahead.evaluate("(node) => node.getBoundingClientRect().left - document.querySelector('#watch-form').getBoundingClientRect().right")
    assert 16 <= gap <= 48
    # No room beside it: what was seen stands under its button, as before.
    window.evaluate("(node) => { node.style.width = '1000px'; }")
    expect(ahead).to_be_hidden()
    expect(page.locator("#watch-tried")).to_contain_text("92 000")


def test_what_cannot_be_read_is_said_before_it_starts(world, page):  # noqa: F811
    world.there[FLAT] = Trouble("place")
    world.show().click()
    form = page.locator("#watch-form")
    page.locator("#watch-new").click()
    form.locator("#watch-name").fill("Квартира")
    form.locator("#watch-address").fill(FLAT)
    form.locator("#watch-near").fill("Цена")
    form.locator("#watch-save").click()
    expect(form.locator("#watch-tried")).to_contain_text("Место на странице не нашлось")
    assert world.hub.rows == []
    form.locator('[data-action="watch-anyway"]').click()
    expect(page.locator("#watch-title")).to_have_text("Квартира")
    assert len(world.hub.rows) == 1


def test_the_agents_watcher_is_a_card_under_its_answer(world, page):  # noqa: F811
    flat, news, *_rest = sample(world)
    world.show()
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""(ids) => { const s = window.__fixture.session; s.messages.push({ id: 'u9', role: 'user', text: 'Смотри новости про модели', attachments: [] },
      { id: 'a9', role: 'assistant', complete: true, watchers: ids, blocks: [{ type: 'content', text: 'Готово, слежу.' }] }); window.__fixture.emit(); }""", [news["id"], "gone"])
    card = page.locator('[data-message="a9"] .watch-card')
    expect(card.first).to_contain_text("Новые модели")
    expect(card.first).to_contain_text("Появится новое, если модель сочтёт важным")
    expect(card.nth(1)).to_have_text("Этого дозорного уже нет")
    card.first.locator('[data-action="watch-pause"]').click()
    expect(card.first.locator(".watch-badge")).to_have_text("на паузе")
    assert world.hub.find(news["id"])["paused"]
    # What the app says later is drawn in the card without a new answer.
    world.hub.pause(news["id"], False)
    world.heard()
    expect(card.first.locator(".watch-badge")).to_have_text("смотрит")
    card.first.locator('[data-action="watch-change"]').click()
    expect(page.locator("#watch-form #watch-name")).to_have_value("Новые модели")


def confirm(page, yes):  # noqa: F811
    page.locator(f'.settings-confirm [data-confirm="{"yes" if yes else "no"}"]').click()


def test_a_form_is_left_only_at_the_users_word(world, page):  # noqa: F811
    flat, news, *_rest = sample(world)
    world.show().click()
    form, rows = page.locator("#watch-form"), page.locator(".watch-row")
    page.locator("#watch-new").click()
    rows.nth(1).click()  # nothing typed: nothing asked
    expect(page.locator("#watch-title")).to_have_text("Новые модели")
    page.locator("#watch-new").click()
    form.locator("#watch-name").fill("Билеты")
    for leave in (lambda: rows.nth(1).click(), lambda: page.locator("#watch-new").click()):
        leave()
        expect(page.locator(".settings-confirm")).to_contain_text("Изменения не сохранены")
        confirm(page, False)
        expect(form.locator("#watch-name")).to_have_value("Билеты")
    page.keyboard.press("Escape")
    expect(page.locator(".watchers-modal")).to_have_count(0)
    page.evaluate("(id) => window.__fixture.send('page_command', { action: 'chat', id: 'watch:' + id })", news["id"])
    confirm(page, False)
    expect(form.locator("#watch-name")).to_have_value("Билеты")
    rows.nth(0).click()
    confirm(page, True)
    expect(page.locator("#watch-title")).to_have_text("Квартира на Лесной")


def test_a_model_whose_connection_is_gone_is_chosen_anew(world, page):  # noqa: F811
    from sim_gui.services import connections
    settings, made = world.bridge.settings, []
    for name, host in (("Home", "http://127.0.0.1:9/v1"), ("Cloud", "https://cloud.example/v1")):
        settings.save_connection(name, {"ollama_host": host, "model": "home-14b", "api_provider": "openai"})
        made.append(settings.values["connection"])
    settings.use_connection(made[0])
    row = world.save(name="Flat", source={"kind": "page", "address": FLAT}, judge={"on": True, "ask": "cheap", "model": "home-14b"},
                     do=[{"do": "agent", "task": "Write", "model": "home-14b"}])
    settings.use_connection(made[1])
    settings.delete_connection(made[0])
    parts = lambda: [world.hub.rows[0][key] for key in ("judge",)] + world.hub.rows[0]["do"]  # noqa: E731
    world.show(connections=connections.public(settings.values), connection=made[1]).click()
    form, lost = page.locator("#watch-form"), page.locator("#watch-form .connection-lost")

    def edit():
        page.locator(".watch-row").first.click()
        page.locator("#watch-edit").click()

    def choose(node, value):
        form.locator(f"select#{node}").evaluate("(node, value) => { node.value = value; node.dispatchEvent(new Event('change', { bubbles: true })); }", value)

    def saved():
        form.locator("#watch-save").click()
        expect(page.locator("#watch-title")).to_be_visible()
        expect(form).to_have_count(0)
    edit()
    expect(lost).to_have_count(2)
    expect(lost.first).to_contain_text("home-14b")
    expect(form.locator("select#watch-judge-model")).to_have_value("home-14b")
    saved()  # changed in nothing, it still goes nowhere
    assert [part["connection"] for part in parts()] == [made[0]] * 2
    edit()
    for node in ("watch-judge-model", "watch-do-0-model"):
        choose(node, "")
        choose(node, "home-14b")
    expect(lost).to_have_count(0)
    saved()
    assert [(part["model"], part["connection"]) for part in parts()] == [("home-14b", made[1])] * 2 and row["id"] == world.hub.rows[0]["id"]


def test_a_look_that_is_no_longer_wanted_changes_nothing(world, page):  # noqa: F811
    """The answer to "Check" comes after "Cancel", or after the address was put right."""
    page.evaluate("""() => { const ask = window.fixtureAnswer; window.held = [];
      window.fixtureAnswer = (method, args) => { const told = ask(method, args); return JSON.parse(args).action === 'try' ? new Promise((go) => window.held.push(() => told.then(go))) : told; }; }""")
    world.show().click()
    form = page.locator("#watch-form")
    begin = lambda: (page.locator("#watch-new").click(), form.locator("#watch-kind-feed").click(), form.locator("#watch-address").fill(NEWS), form.locator("#watch-try").click())  # noqa: E731
    begin()
    form.locator('[data-action="watch-cancel"]').click()
    page.evaluate("window.held.shift()()")
    page.wait_for_timeout(200)
    expect(form).to_have_count(0)
    expect(page.locator(".toast")).to_have_count(0)
    begin()
    form.locator("#watch-address").fill(NEWS + "/right")
    page.evaluate("window.held.shift()()")
    expect(form.locator("#watch-try")).to_be_enabled()
    expect(form.locator("#watch-address")).to_have_value(NEWS + "/right")
    expect(form.locator("#watch-tried")).to_be_empty()


def test_the_form_is_filled_on_while_the_first_look_is_taken(world, page):  # noqa: F811
    """The address is left with Tab, which begins the look, and its answer comes in the middle of the next words."""
    page.evaluate("""() => { const ask = window.fixtureAnswer; window.held = [];
      window.fixtureAnswer = (method, args) => { const told = ask(method, args); return JSON.parse(args).action === 'try' ? new Promise((go) => window.held.push(() => told.then(go))) : told; }; }""")
    world.show().click()
    page.locator("#watch-new").click()
    form = page.locator("#watch-form")
    for field, first, then, whole in (("#watch-name", "Квартира ", "на Лесной", "Квартира на Лесной"), ("#watch-most-told", "1", "2", "12")):
        form.locator("#watch-address").fill(FLAT)
        form.locator("#watch-try").click()
        page.wait_for_function("window.held.length === 1")
        form.locator(field).click()
        page.keyboard.press("Control+a")
        page.keyboard.type(first)
        page.evaluate("window.held.shift()()")
        expect(form.locator("#watch-tried")).to_contain_text("92 000")
        page.keyboard.type(then)
        expect(form.locator(field)).to_have_value(whole)


def test_a_site_that_never_answered_is_not_called_unseen(world, page):  # noqa: F811
    world.there[FLAT] = Trouble("away")
    row = world.save(name="Квартира", source={"kind": "page", "address": FLAT, "local": True})
    for _ in range(2):
        world.hub.look_now(row["id"])
        world.settle()
    world.show().click()
    detail = page.locator("#watch-detail")
    expect(detail.locator(".watch-seen")).to_contain_text("Пока ничего не прочитал")
    expect(detail.locator(".watch-trouble strong")).to_have_text("Не отвечает")
    expect(detail).not_to_contain_text("Ещё не смотрел")


def test_a_damaged_file_is_told_until_the_user_has_heard(world, page):  # noqa: F811
    sample(world)
    world.hub.damaged = {"file": "watchers.damaged-2026-12-24.json", "left": 4}
    link = world.show()
    expect(link.locator(".watch-mark")).to_contain_text("3")
    link.click()
    told = page.locator("#watch-damaged")
    expect(told).to_contain_text("Из копии вернулось: 4")
    expect(told).to_contain_text("watchers.damaged-2026-12-24.json")
    told.locator("button").click()
    expect(told).to_be_empty()
    assert world.hub.damaged is None


def test_a_notification_opens_its_watcher(world, page):  # noqa: F811
    flat, news, *_rest = sample(world)
    world.show()
    page.evaluate("(id) => window.__fixture.send('page_command', { action: 'chat', id: 'watch:' + id })", news["id"])
    expect(page.locator("#watch-title")).to_have_text("Новые модели")


def test_a_notice_has_the_watchers_name_on_a_line_of_its_own(world, page):  # noqa: F811
    world.show()
    page.evaluate("window.__fixture.send('watch_told', { id: 'w1', name: 'Квартира на Лесной', text: '92 000 → 89 500' })")
    assert page.locator(".toast span").inner_text() == "Квартира на Лесной\n92 000 → 89 500"


@pytest.mark.parametrize("language, width", [("ru", 900), ("ar", 1000), ("ar", 1440)])
def test_nothing_sticks_out_whichever_way_the_page_is_read(world, page, language, width):  # noqa: F811
    sample(world)
    world.bridge.settings.values["language"] = language
    page.set_viewport_size({"width": width, "height": 800})
    world.show(language=language).click()
    out = """() => { const box = document.querySelector('.watchers-modal').getBoundingClientRect(); const told = [];
      for (const node of document.querySelectorAll('.watchers-modal *')) { const at = node.getBoundingClientRect(); if (!at.width || node.closest('.sr-only, .frame-handle')) continue;
        if (at.left < box.left - 1 || at.right > box.right + 1) told.push(node.className || node.localName);
        if (node.scrollWidth > node.clientWidth + 2 && getComputedStyle(node).overflowX === 'auto') told.push('scrolls: ' + node.className); } return told; }"""
    expect(page.locator(".watch-journal li").first).to_be_visible()
    assert page.evaluate(out) == []
    page.locator("#watch-edit").click()
    expect(page.locator("#watch-form")).to_be_visible()
    page.locator('[data-do="post"]').click()
    assert page.evaluate(out) == []
    if language == "ar":
        side, detail = (page.locator(one).bounding_box() for one in (".watch-side", ".watch-detail"))
        assert side["x"] > detail["x"]
