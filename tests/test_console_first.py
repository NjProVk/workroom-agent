"""The first start in a terminal: the servers that answer are found, one in the cloud wants a key, and the model is asked before anything begins."""
from __future__ import annotations

import pytest

from a_desk import CHAT, SETTINGS, Desk
from sim_gui.console.words import Words
from sim_gui.services import providers

NEW = {**SETTINGS, "language": "en", "model": "", "ollama_host": "", "connections": [], "setup_done": False}
LLAMA = {**next(row for row in providers.PRESETS if row["id"] == "llamacpp"), "models": ["models/qwen3-coder-30b"]}
OLLAMA = {**next(row for row in providers.PRESETS if row["id"] == "ollama"), "models": [f"m{n}" for n in range(7)]}
ANSWERS = {"ok": True, "host": LLAMA["url"], "model": "models/qwen3-coder-30b", "seconds": 0.8, "context": 128000, "sees": True}
REFUSED = {"ok": False, "why": "modelKeyRefused", "detail": "HTTP 401"}
OF_THE_APP = {"presets": providers.PRESETS, "has_api_key": False, "host": "", "network": {"available": True, "enabled": True}, "browser": {"available": True, "enabled": False}}


@pytest.fixture
def desk(monkeypatch):
    def begin(found=(LLAMA, OLLAMA), settings=None, **about):
        one = Desk(monkeypatch, settings={**NEW, **(settings or {})}, **{"columns": 84, "rows": 30, **about})
        one.answer("setup_presets", OF_THE_APP)
        if found is not None:
            one.answer("setup_detect", list(found))
        return one
    return begin


def test_the_first_screen_of_the_mockup(desk):
    one = desk()
    said = one.lines
    assert said[0] == "Workroom Agent" + " " * 42 + "язык: русский, L сменить" or said[0].endswith("язык: русский, L сменить")
    assert said[2] == "С какой моделью работать?" and said[4] == "  На этом компьютере"
    assert said[5].startswith(" ›  1  llama.cpp") and "127.0.0.1:8080" in said[5] and "qwen3-coder-30b" in said[5] and said[5].endswith("отвечает")
    assert "моделей: 7" in said[6] and said[6].endswith("отвечает") and said[7].endswith("не запущен") and "LM Studio" in said[7]
    assert said[8] == "  В облаке, нужен ключ" and said[9].strip().startswith("4  OpenRouter, Claude, OpenAI, DeepSeek и другие") and said[10].strip() == "5  Другой адрес"
    # The one model that is ready is asked at once.
    assert one.wanted("model_check") == [{"url": LLAMA["url"], "key": "", "model": "models/qwen3-coder-30b", "provider": "llamacpp"}] and one.shows("Проверяю")
    one.answer("model_check", ANSWERS)
    assert one.shows("✓ ответила за 0,8 с, контекст 128 000, видит картинки") and one.shows("✓ папка: /srv/shop, ветка main") and one.shows("агент сможет искать в интернете")
    assert one.lines[29].startswith("↑↓ выбрать   Enter начать") and one.lines[29].endswith("Esc настрою потом")


def test_the_moment_before_the_servers_are_known_is_no_vain_search(monkeypatch):
    """The app has not told yet which servers there are, and the first words anyone saw of it were "Nothing found. Try another word"."""
    one = Desk(monkeypatch, settings=NEW, columns=84, rows=30)
    assert one.shows("С какой моделью работать?") and one.shows("Загрузка…") and not one.shows("Ничего не нашлось")
    one.answer("setup_presets", OF_THE_APP)
    one.answer("setup_detect", [OLLAMA])
    one.press("\r", *"zzz")
    assert one.shows("Ничего не нашлось") and not one.shows("Загрузка…")  # its models are searched


def test_enter_keeps_the_choice_and_the_conversation_begins(desk):
    one = desk(text="Почини тесты")
    assert one.wanted("send") == []
    one.answer("model_check", ANSWERS)
    one.press("\r")
    assert one.wanted("setup_finish") == [{"url": LLAMA["url"], "provider": "llamacpp", "model": "models/qwen3-coder-30b", "language": "ru", "network": True}]
    one.answer("setup_finish", {**NEW, "language": "ru", "setup_done": True, "model": "models/qwen3-coder-30b", "ollama_host": LLAMA["url"]})
    assert one.talk.page is None and one.wanted("send")[-1]["text"] == "Почини тесты" and one.talk.model.endswith("qwen3-coder-30b")


def test_a_server_with_many_models_asks_which(desk):
    one = desk(found=[OLLAMA])
    assert one.wanted("model_check") == []  # to ask one of these might load gigabytes
    one.press("\r")
    assert one.shows("Какая модель, Ollama?") and one.shows("› m0")
    one.press(*"m3", "\r")
    assert one.wanted("model_check")[-1]["model"] == "m3"
    one.answer("model_check", {**ANSWERS, "ok": False, "why": "consoleModelFailed", "detail": "out of memory"})
    assert one.shows("✗ Модель не ответила") and one.shows("out of memory") and one.wanted("setup_finish") == []
    one.press("\r")
    one.answer("model_check", ANSWERS)
    assert one.wanted("setup_finish")[-1]["model"] == "m3"


def test_a_cloud_wants_a_key_that_is_typed_unseen(desk):
    one = desk(found=[])
    assert one.shows("Запусти его, например: llama-server")
    one.press("4", "\r")
    assert one.shows("У какого провайдера?") and one.shows("1  OpenRouter") and one.shows("Anthropic (Claude)")
    one.press("\r")
    assert one.shows("Ключ для OpenRouter, взять его здесь: https://openrouter.ai/keys")
    one.press(*"sk-or-1", "\r")
    assert not one.shows("sk-or-1") and one.wanted("setup_check") == [{"url": "https://openrouter.ai/api/v1", "key": "sk-or-1"}]
    one.answer("setup_check", {"ok": True, "models": ["deepseek/v4", "qwen/qwen4"]})
    one.press(*"deep", "\r")
    one.answer("model_check", REFUSED)
    assert one.shows("✗ Сервер модели не принял ключ") and one.shows("Впиши другой ключ") and one.wanted("setup_finish") == []
    one.press("\r")
    assert one.shows("Ключ для OpenRouter") and one.lines[-1].startswith("Enter дальше") and one.lines[-1].endswith("Esc назад")
    one.press(*"sk-or-2", "\r")
    one.answer("setup_check", {"ok": True, "models": ["deepseek/v4", "qwen/qwen4"]})
    one.press(*"deep", "\r")
    one.answer("model_check", ANSWERS)
    assert one.wanted("setup_finish")[-1]["key"] == "sk-or-2" and "sk-or-" not in one.terminal.raw


def test_another_address_asks_for_a_key_only_when_the_server_does(desk):
    one = desk(found=[])
    one.press("5", "\r")
    assert one.shows("Адрес сервера, например")
    one.press("\x15", *"192.168.1.5:8080", "\r")
    assert one.wanted("setup_check") == [{"url": "http://192.168.1.5:8080", "key": ""}]
    one.answer("setup_check", {"ok": False, "models": [], "error": "the key was refused", "status": 401})
    assert one.shows("Ключ для 192.168.1.5:8080")
    one.press(*"abc", "\r")
    one.answer("setup_check", {"ok": False, "models": [], "error": "the key was refused", "status": 401})
    assert one.shows("Ключ для 192.168.1.5:8080") and one.shows("192.168.1.5:8080: Сервер модели не принял ключ")  # the address was right: only the key is asked for again
    one.press(*"abcd", "\r")
    one.answer("setup_check", {"ok": False, "models": [], "error": "refused"})
    assert one.shows("192.168.1.5:8080: Сервер модели не отвечает")
    one.press("\r")
    assert one.shows("› http://192.168.1.5:8080")  # what was typed stands there, to be put right


def test_esc_goes_back_to_the_row_it_was_entered_by(desk):
    one = desk(found=[OLLAMA])
    one.press("4", "\r", "\x1b", pause=1)
    one.wait(0.1)
    assert one.shows("›  4  OpenRouter")
    one.press("1", "\r")
    assert one.shows("Какая модель, Ollama?")
    one.press("\x1b", pause=1)
    one.wait(0.1)
    assert one.shows("›  1  Ollama")


def test_a_server_that_was_started_meanwhile_is_found(desk):
    one = desk(found=[])
    one.press("\r")
    assert one.shows("Ищу ещё раз")
    one.answer("setup_detect", [LLAMA])
    assert not one.shows("Ищу ещё раз") and one.wanted("model_check")[-1]["url"] == LLAMA["url"]  # and it is asked, as at the first look


def test_the_language_is_the_systems_until_another_is_chosen(desk):
    one = desk()
    one.press("д")  # L, on a keyboard that writes Cyrillic
    assert one.lines[0].startswith("Язык") and one.shows("› Русский")
    one.press(*"english", "\r")
    assert one.shows("Which model to work with?") and one.lines[0].endswith("language: English, L change")


def test_the_conversation_begins_in_the_language_that_was_chosen(desk):
    """Its first line was printed before anybody was asked."""
    one = desk()
    one.press("l", *"english", "\r")
    one.answer("model_check", ANSWERS)
    one.press("\r")
    one.answer("setup_finish", {**NEW, "setup_done": True, "model": "models/qwen3-coder-30b", "ollama_host": LLAMA["url"]})
    one.wait(1)
    assert one.talk.page is None and one.lines[0].startswith("New chat  ") and one.lines[0].endswith("shop, branch main")
    assert "".join(one.lines).count("New chat") == 1 and not one.shows("Новый чат") and one.shows("Describe a task")


def test_a_language_the_terminal_cannot_write_is_the_apps_all_the_same(desk):
    one = desk()
    one.press("l", *"العربية", "\r")
    assert one.shows("Which model to work with?") and one.shows("This terminal writes from left to right only") and one.lines[0].endswith("العربية, L change")
    one.answer("model_check", ANSWERS)
    one.press("\r")
    assert one.wanted("setup_finish")[-1]["language"] == "ar"


def test_later_means_later_and_a_message_waits_for_the_model(desk):
    one = desk()
    one.answer("model_check", ANSWERS)
    one.press("\x1b")
    one.wait(0.1)
    assert one.talk.page is None and one.wanted("setup_finish") == []
    # The line under the field says that there is none, first of all, and what to type.
    under = [line for line in one.lines if line][-1]
    assert under.startswith("модель не выбрана: /модель   спрашивает") and under.endswith("/ команды")
    one.press(*"/модель", "\r")
    assert one.shows("С какой моделью работать?")
    one.press("\x1b")
    one.wait(0.1)
    one.press("Привет", "\r")
    assert one.wanted("send") == [] and one.shows("С какой моделью работать?")


def test_nothing_is_asked_of_whoever_has_a_model(desk, monkeypatch):
    one = Desk(monkeypatch, settings={"setup_done": False, "model": "qwen3-coder"})
    assert one.talk.page is None and one.wanted("setup_detect") == []


def test_another_server_is_added_from_the_models(desk, monkeypatch):
    row = {"id": "first", "name": "llama.cpp", "host": LLAMA["url"], "model": "qwen3-coder"}
    one = Desk(monkeypatch, settings={"connections": [row], "connection": "first", "setup_done": True}, rows=30)
    one.press("Почини", "\r")
    one.answer("send", CHAT)
    one.chat(status="idle")
    one.press(*"/модель", "\r")
    one.press(*"добавить", "\r")
    one.answer("setup_presets", OF_THE_APP)
    one.answer("setup_detect", [OLLAMA])
    assert one.lines[0] == "Другой сервер" and not one.shows("папка:")
    one.press("\r", *"m3", "\r")
    one.answer("model_check", ANSWERS)
    assert one.wanted("setup_finish") == [{"url": OLLAMA["url"], "provider": "ollama", "model": "m3"}]
    one.answer("setup_finish", {**one.talk.settings, "connection": "new", "connections": [row, {"id": "new", "name": "Ollama", "host": OLLAMA["url"], "model": "m3"}]})
    assert one.wanted("pick_model") == [{"id": "c", "connection": "new", "model": "m3"}]


def test_a_task_of_a_script_says_that_there_is_no_model(monkeypatch):
    import io
    import queue

    from sim_gui.console import run
    from sim_gui.console.paper import Nobody
    said = io.StringIO()
    one = Desk(monkeypatch, settings=NEW, make=lambda _terminal, words, folder, data, **about: run.Run(Nobody(queue.SimpleQueue(), said), Words("ru"), folder, data, "Почини", **about))
    assert one.talk.over and one.talk.ending == run.FAILED and "Модель ещё не выбрана. Набери workroom и выбери её, потом повтори." in said.getvalue()
