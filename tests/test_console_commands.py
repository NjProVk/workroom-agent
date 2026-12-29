"""The commands of the console: found by any word, run by their names in the reader's language and in English, and what each asks the app for."""
from __future__ import annotations

import base64

import pytest

from a_desk import CHAT, SETTINGS, Desk, answer
from sim_gui import i18n
from sim_gui.console.acts import ACTS
from sim_gui.console.commands import ALIASES, BY_NAME, COMMANDS, meant, names
from sim_gui.console.words import Words
from sim_gui.services.settings import DEFAULTS

IDLE = {**CHAT, "status": "idle", "messages": [CHAT["messages"][0], answer("Готово: 12 из 12.")]}


@pytest.fixture
def desk(monkeypatch):
    def begin(chat=None, settings=None, **about):
        one = Desk(monkeypatch, settings={**DEFAULTS, **SETTINGS, **(settings or {})}, **{"rows": 34, **about})
        if chat:
            one.press("Почини", "\r")
            one.answer("send", CHAT)
            one.chat(**{key: value for key, value in chat.items() if key != "id"})
        return one
    return begin


def typed(one, words):
    one.press(*words)
    return [line.strip(" ›").split("   ")[0].strip() for line in one.lines if line.startswith((" › /", "   /"))]


def run(one, words):
    one.press("\x1b", pause=1)
    one.wait(0.1)
    one.press("\x15", *words, "\r")


def test_every_command_has_a_name_an_act_and_words():
    assert {one.name for one in COMMANDS} == set(ACTS) and set(ALIASES.values()) <= set(BY_NAME) and not set(ALIASES) & set(BY_NAME)
    for language in i18n.names():
        words = Words(language)
        own = names(words)
        assert set(i18n.strings(language)["consoleCommands"]) == set(own) and len(set(own.values())) == len(own) and set(i18n.strings(language)["consoleAlso"]) <= set(own)
        for name, word in own.items():
            assert word == word.lower() and not set(word) & set(" /\n") and words.has("consoleCmd_" + name)
            assert meant(words, word) == meant(words, name) == name


def test_the_menu_of_the_mockup(desk):
    one = desk()
    assert typed(one, "/") == ["/модель", "/чаты", "/права", "/правки", "/настройки", "/помощь"]
    assert one.shows("  Чаты     /чаты  /новый  /найти  /ветка  /экспорт") and one.shows("английские имена тоже работают")
    assert typed(one, "мод") == ["/модель", "/режим"]
    line = next(line for line in one.lines if "/модель" in line)
    assert line.startswith(" › /модель      сменить модель этого чата") and line.endswith("qwen3-coder")
    assert one.shows("Настройка    Подключение, Ждать молчащую модель, секунд") and not one.shows("спрашивает   контекст")
    one.press("\x1b", pause=1)
    one.wait(0.1)
    assert one.talk.field.text == "" and one.shows("/ команды")


@pytest.mark.parametrize("words, first", [("/do not ask", "/права"), ("/permission", "/права"), ("/подешевле", "/модель"), ("/чтоб не спрашивал", "/права"), ("/хочу найти", "/найти"), ("/undo", "/откатить"), ("/quit", "/выход"), ("/revert", "/откатить"), ("/сколько потрачено", "/расходы")])
def test_what_is_wanted_is_found_in_a_persons_words(desk, words, first):
    assert typed(desk(), words)[0] == first


def test_the_arrows_and_tab_choose_and_enter_runs(desk):
    one = desk()
    one.press(*"/мод", "\x1b[B", "\t")
    assert one.talk.field.text == "/режим "
    one.press("\r")
    assert one.shows("Как работать?") and one.shows("Оркестратор")
    one.press("2")
    assert one.wanted("save_settings") == [{"mode": "chat"}]
    one.answer("save_settings", {**SETTINGS, "mode": "chat"})
    assert one.shows("Режим: Чат")


def test_a_setting_that_is_found_is_opened(desk):
    one = desk()
    one.press(*"/молчащую", "\r")
    assert one.lines[0].startswith("Настройки   найти:") and one.talk.page.at == "model_silence_timeout" and one.shows("› Ждать молчащую модель, секунд")


def test_a_path_and_an_unknown_word_are_messages(desk):
    one = desk()
    one.press(*"/etc/nginx не читается")
    assert not one.shows("Такой команды нет")
    one.press("\r")
    assert one.wanted("send")[-1]["text"] == "/etc/nginx не читается"
    one = desk()
    one.press(*"/xyzzy")
    assert one.shows("Такой команды нет. Enter отправит это как сообщение.")
    one.press("\r")
    assert one.wanted("send")[-1]["text"] == "/xyzzy"


def test_skills_and_the_users_own_commands(desk):
    one = desk(settings={"custom_commands": [{"name": "review", "description": "Проверить правки", "text": "Проверь {{args}}", "action": "send"}, {"name": "note", "description": "", "text": "Запиши", "action": "insert"}]})
    one.press("/")
    one.answer("skills", [{"name": "sql-tuning", "description": "Speeds up queries", "overridden": False}, {"name": "old", "description": "x", "overridden": True}])
    assert typed(one, "rev")[0] == "/revert" or one.shows("/review")
    one.press(*"iew")
    assert one.shows("› /review") and one.shows("своя")
    one.press(*" cart.py", "\r")
    assert one.wanted("send")[-1]["text"] == "/review cart.py"
    one = desk(settings={"custom_commands": [{"name": "note", "description": "", "text": "Запиши", "action": "insert"}]})
    one.press("/")
    one.answer("skills", [{"name": "sql-tuning", "description": "Speeds up queries", "overridden": False}])
    one.press(*"sql", "\r")
    assert one.talk.field.text == "/sql-tuning " and one.wanted("send") == []
    one.press("\x15", *"/note", "\r")
    one.answer("command_expand", {"name": "note", "text": "Запиши: "})
    assert one.talk.field.text == "Запиши: "


def test_the_chat_is_branched_exported_and_begun_anew(desk, tmp_path):
    one = desk(IDLE)
    run(one, "/ветка")
    assert one.wanted("fork_session") == [{"id": "c", "message_id": "a"}]
    one.answer("fork_session", {"session": {**IDLE, "id": "d", "title": "Скидка, ветка"}})
    assert one.wanted("get_session") == [{"id": "d"}]
    one.answer("get_session", {**IDLE, "id": "d", "title": "Скидка, ветка"})
    assert one.shows("Это копия разговора") and one.shows("Скидка, ветка")
    run(one, "/export " + str(tmp_path / "talk.html"))
    assert one.wanted("export") == [{"id": "d"}] and one.paths["export"] == [tmp_path / "talk.html"]
    one.answer("export", {"path": str(tmp_path / "talk.html"), "hidden": 2})
    assert one.shows("Сохранено:") and one.shows("секретов скрыто: 2")
    run(one, "/clear")
    assert one.wanted("show_session") == [{"id": None}]


def test_a_file_that_is_there_is_not_written_over_by_itself(desk, tmp_path):
    one = desk(IDLE, folder=str(tmp_path))
    (tmp_path / "talk.md").write_text("mine", encoding="utf-8")
    run(one, "/экспорт talk.md")
    assert one.wanted("export") == [] and one.shows("talk.md уже есть. Записать поверх?")
    one.press("1")
    assert one.wanted("export") == [{"id": "c", "write_over": True}]
    one.answer("export", {"path": str(tmp_path / "talk.md"), "hidden": 0})
    (tmp_path / "Скидка.md").write_text("mine", encoding="utf-8")
    run(one, "/экспорт")
    assert one.shows("Текст, чтобы читать") and one.shows("Скидка 2.md")
    one.press("1")
    assert one.paths["export"] == [tmp_path / "Скидка 2.md"]


def test_the_work_is_steered(desk):
    one = desk(IDLE)
    run(one, "/цель все тесты проходят")
    assert one.wanted("send")[-1]["text"] == "/goal все тесты проходят"
    one.answer("send", IDLE)
    run(one, "/сжать оставь решения")
    assert one.wanted("send")[-1]["text"] == "/compact оставь решения"
    one.answer("send", IDLE)
    run(one, "/план")
    assert one.wanted("permission")[-1] == {"id": "c", "mode": "plan"}
    run(one, "/права")
    assert one.shows("О чём агент спрашивает?") and one.shows("полный доступ")
    one.press("2")
    assert one.wanted("permission")[-1] == {"id": "c", "mode": "acceptEdits"}
    run(one, "/цель")
    assert one.talk.field.text == "/цель " and one.shows("Напиши условие")
    one.press("\x15")
    one.chat(status="idle", goal={"condition": "все тесты проходят", "paused": "stopped"})
    run(one, "/цель")
    one.press("1")
    assert one.wanted("goal") == [{"id": "c", "action": "resume"}]


def test_files_go_back_and_answers_go_on(desk):
    files = [{"path": "/srv/shop/cart.py"}, {"path": "/srv/shop/cart.py"}, {"path": "/srv/shop/a.py"}]
    one = desk({**IDLE, "messages": [IDLE["messages"][0], answer("Готово.", turn_files=files)]})
    run(one, "/откатить")
    assert one.shows("Вернуть файлы, как были до последнего ответа с правками?") and one.shows("cart.py, a.py")
    one.press("1")
    assert one.wanted("turn_revert") == [{"id": "c", "message_id": "a"}]
    one.answer("turn_revert", {"restored": ["cart.py", "a.py"]})
    assert one.shows("Возвращено: 2 файла")
    run(one, "/продолжить")
    assert one.wanted("continue") == [] and one.shows("Последний ответ закончен")
    run(one, "/заново")
    assert one.wanted("regenerate") == [{"id": "c", "background": "ask"}]
    one.answer("regenerate", {**IDLE, "status": "running", "messages": [IDLE["messages"][0], answer(complete=False, id="b")]})
    one.chat(messages=[IDLE["messages"][0], answer("Иначе.", id="b")], status="idle")
    assert one.shows("Иначе.")
    one = desk({**IDLE, "messages": [IDLE["messages"][0], answer("Перв", interrupted=True)]})
    run(one, "/continue")
    assert one.wanted("continue") == [{"id": "c", "background": "ask", "message_id": "a"}]
    one = desk({**CHAT})
    run(one, "/откатить")
    assert one.shows("Агент работает. Останови его")


def test_a_file_goes_with_the_next_message(desk, tmp_path):
    (tmp_path / "план.pdf").write_bytes(b"%PDF")
    one = desk(folder=str(tmp_path))
    run(one, "/файл план.pdf")
    assert one.shows("+ план.pdf")
    one.press(*"Прочти", "\r")
    assert one.wanted("send")[-1]["files"] == [{"name": "план.pdf", "data": base64.b64encode(b"%PDF").decode()}] and one.talk.files == []
    run(one, "/файл нет.pdf")
    assert one.shows("Нет такого файла:")
    run(one, "/файл .")
    assert one.shows("это папка")


def test_the_answer_is_copied_through_the_terminal(desk):
    one = desk(IDLE)
    one.terminal.glass.copies = True
    run(one, "/копировать")
    assert f"\x1b]52;c;{base64.b64encode('Готово: 12 из 12.'.encode()).decode()}\x07" in one.terminal.raw and one.shows("буфер обмена")


def test_a_model_is_chosen_and_its_key_kept(desk):
    rows = [{"id": "first", "name": "llama.cpp", "host": "http://127.0.0.1:8080/v1", "model": "qwen3-coder", "has_key": False}, {"id": "or", "name": "OpenRouter", "host": "https://openrouter.ai/api/v1", "model": "deepseek/v4", "has_key": True}]
    one = desk(IDLE, settings={"connections": rows, "connection": "first", "model": "qwen3-coder"})
    one.chat(status="idle", options={"permission_mode": "default", "model": "qwen3-coder"})
    run(one, "/модель")
    assert one.wanted("models") == [{"connection": "first"}]
    one.answer("models", {"connected": True, "models": ["qwen3-coder", "qwen3-coder-30b"]})
    assert one.shows("  llama.cpp, 127.0.0.1:8080") and one.shows("› qwen3-coder ") and one.shows("  OpenRouter, openrouter.ai") and one.shows("Показать все модели")
    one.press(*"deep", "\r")
    assert one.wanted("pick_model") == [{"id": "c", "connection": "or", "model": "deepseek/v4"}]
    one.answer("pick_model", {"connection": "or", "model": "deepseek/v4"})
    assert one.talk.page is None and one.shows("Дальше отвечает deepseek/v4")
    # A key is typed unseen.
    run(one, "/модель")
    one.press(*"ключ", "\r", *"sk-secret")
    assert not one.shows("sk-secret") and one.shows("•••••••••")
    one.press("\r")
    assert one.wanted("save_settings") == [{"api_key": "sk-secret"}]
    # A new chat begins with the one that was chosen.
    one = desk(settings={"connections": rows, "connection": "first"})
    run(one, "/модель")
    one.press(*"deep", "\r", *"Привет", "\r")
    assert one.wanted("send")[-1]["model"] == "deepseek/v4" and one.wanted("send")[-1]["connection"] == "or"


def test_a_model_the_server_does_not_name_is_taken_by_its_name(desk):
    one = desk(settings={"connections": [], "model": "qwen3-coder", "ollama_host": "http://127.0.0.1:8080/v1"})
    run(one, "/модель")
    one.answer("models", {"connected": False, "models": []})
    assert one.shows("Сервер не отвечает")
    one.press(*"llama-5", "\r")
    assert one.talk.chosen == "llama-5"
