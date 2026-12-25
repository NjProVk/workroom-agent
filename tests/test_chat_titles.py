"""The chat's title, written by the model at the start of its answer: taken out before the page sees it, kept
in the engine's history so the server's cache holds, asked for only where the user began a chat."""
from __future__ import annotations

from collections import defaultdict
import json
import random

import pytest

from fake_server import text_plan, tool_plan
from sim_gui.services import chat_titles, export
from sim_gui.services.chat_titles import ASK, TitleCutter
from test_cancel_sent import app, ended, rpc, said, until  # noqa: F401 (app: a bridge with the real engine)

MARK = "<chat_title>Ошибка сборки</chat_title>"
CODE = "Так:\n```html\n<chat_title>пример</chat_title>\n```\nи `<chat_title>так</chat_title>`."


# -- Taking the mark out -----------------------------------------------------------------------------
@pytest.mark.parametrize("text, shown, titles", [
    (MARK + "\n\nПривет!", "Привет!", ["Ошибка сборки"]),
    ("\n\n" + MARK + "Привет!", "Привет!", ["Ошибка сборки"]),
    ("Привет! 2 < 3, <b>да</b> и <chat_box>", "Привет! 2 < 3, <b>да</b> и <chat_box>", []),
    ("Сначала слово.\n\n" + MARK + "\n\nПотом ещё.", "Сначала слово.\n\nПотом ещё.", ["Ошибка сборки"]),
    (MARK + "\n<Chat_Title>Второе</Chat_Title>\nТекст", "Текст", ["Ошибка сборки", "Второе"]),
    ("<chat_title>\n  Два\n слова \n</chat_title>\n- пункт", "- пункт", ["Два слова"]),
    ("<chat_title>Не закрыта\n\nОтвет", "<chat_title>Не закрыта\n\nОтвет", []),
    ("<chat_title>" + "длинно " * 40 + "</chat_title>", "<chat_title>" + "длинно " * 40 + "</chat_title>", []),
    ("<chat_title>…</chat_title>Ответ", "Ответ", []),
    (CODE, CODE, []),
    (CODE + "\n" + MARK + "\nконец", CODE + "\nконец", ["Ошибка сборки"]),
])
def test_a_mark_is_taken_out_however_the_answer_is_cut_into_pieces(text, shown, titles):
    dice = random.Random(7)
    for size in (lambda: 1, lambda: len(text), lambda: dice.randint(1, 9)):
        cutter, told, at = TitleCutter(), [], 0
        while at < len(text):
            step = size()
            told += cutter.events("content", text[at:at + step])
            at += step
        told += cutter.events("done", text)
        assert "".join(value for kind, value in told if kind == "content") == shown
        assert [value for kind, value in told if kind == "chat_title"] == titles
        assert told[-1] == ("done", shown)


def test_only_what_may_be_a_mark_is_held_back():
    cutter = TitleCutter()
    assert cutter.events("content", "Если a <") == [("content", "Если a ")]
    assert cutter.events("content", " b") == [("content", "< b")]
    assert cutter.events("content", "\n<chat_ti") == [("content", "\n")]
    assert cutter.events("telemetry", {"tps": 3}) == [("telemetry", {"tps": 3})]
    assert cutter.events("content", "mer>") == [("content", "<chat_timer>")]


def test_the_mark_between_reasoning_and_a_tool_leaves_nothing_behind():
    cutter = TitleCutter()
    assert cutter.events("thinking", "Hm") == [("thinking", "Hm")]
    assert cutter.events("content", MARK) == [("chat_title", "Ошибка сборки")]
    assert cutter.events("content", "\n\n") == []
    call = {"name": "read_file"}
    assert cutter.events("tool_call", call) == [("tool_call", call)]
    # The next step is a text of its own, and a word held back at its end is not lost.
    assert cutter.events("content", "Готово <") == [("content", "Готово ")]
    assert cutter.events("done", "Готово <") == [("content", "<"), ("done", "Готово <")] and not cutter.alone


def test_half_a_mark_of_a_stopped_answer_is_not_shown():
    cutter = TitleCutter()
    assert cutter.events("content", "<chat_title>Ошиб") == []
    assert cutter.events("cancelled", "") == [("cancelled", "")]


def test_a_title_is_one_plain_line():
    for given, title in {
        "  «Ошибка   сборки». ": "Ошибка сборки", "# **Build** `error`": "Build error", "\"Fix the parser\"": "Fix the parser",
        "«Война и мир»: разбор": "«Война и мир»: разбор", "Как собрать C#?": "Как собрать C#?", ".env и ключи": ".env и ключи",
        "a\u202eb\x07c <b>d</b>": "a b c d", "…": "", "***": "", "": "", None: "",
        "Очень длинное название чата которое никак не помещается в список чатов": "Очень длинное название чата которое никак не помещается в",
        "х" * 80: "х" * 60,
    }.items():
        assert chat_titles.clean(given) == title


def test_the_conversation_is_looked_through_without_its_pictures():
    """Dozens of screenshots in a chat are hundreds of megabytes as text."""
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    class Picture(dict):
        def __repr__(self):
            raise AssertionError("the picture was turned into text")
    picture = Picture(type="image_url", image_url={"url": "data:image/png;base64,AAAA"})
    seen = HumanMessage(content="")
    seen.content = [{"type": "text", "text": "Look"}, picture, "a plain piece"]
    assert not chat_titles.seen([SystemMessage(content="Policy"), seen, AIMessage(content="A cat.")])
    seen.content = [picture, {"type": "text", "text": "Said: " + MARK}]
    assert chat_titles.seen([seen]) and chat_titles.seen([AIMessage(content=MARK + "\nHello")])


# -- With the engine ---------------------------------------------------------------------------------
def answering(app, *answers):  # noqa: F811
    """The model says these one after another, the last one from then on."""
    first = len(app.api.requests)
    app.api.server.script = lambda request, number: answers[min(number - first, len(answers) - 1)]


def asks(app):  # noqa: F811
    """The requests of the chat's messages whose newest message asks for a title."""
    return [ASK in said(request)[-1] for request in app.api.requests]


def words(session):
    return "".join(block["text"] for block in session["messages"][-1]["blocks"] if block["type"] == "content")


@pytest.mark.parametrize("values", [{}, {"keep_turn_tools": False}, {"mode": "chat"}], ids=["agent", "answers-only", "chat"])
def test_the_title_comes_with_the_answer_and_the_next_request_begins_with_this_one(app, values):  # noqa: F811
    app.settings.save(values)
    page, engine, receive = [], [], app.receive
    app.changed.connect(page.append)
    app.receive = lambda sid, event: (engine.append(event), app.publish_dirty(), receive(sid, event), app.publish_dirty())
    answer = MARK + "\n\nПосмотрим, что пишет сборка: a < b."
    answering(app, text_plan(answer, pieces=len(answer), delay=0.002), text_plan("Дальше."))
    session = app.send_message({"text": "привет помоги пожалуйста у меня тут не собирается"})
    assert session["title"] == "привет помоги пожалуйста у меня тут не собирается"
    assert ended(app, session)
    assert session["title"] == "Ошибка сборки" and words(session) == "Посмотрим, что пишет сборка: a < b."
    # Neither the engine's words nor anything the page was sent had a piece of the mark.
    told = [event["payload"] for event in engine if event["type"] == "content"]
    assert "".join(told) == words(session) and len(told) > 10
    assert "<chat_" not in "".join(page) and "Ошибка сборки" in "".join(page)

    app.send_message({"id": session["id"], "text": "И что теперь?"})
    assert ended(app, session)
    first, second = app.api.requests
    begin = json.dumps(first["messages"], ensure_ascii=False)[:-1]
    assert json.dumps(second["messages"], ensure_ascii=False).startswith(begin + ", ") and second.get("tools") == first.get("tools")
    assert second["messages"][len(first["messages"])]["content"] == answer  # as the model wrote it
    assert asks(app) == [True, False] and len(app.api.requests) == 2  # and nothing was asked apart


def test_a_mark_nobody_asked_for_is_the_answers_own_text(app):  # noqa: F811
    """The user sees all that the model wrote, and the chat keeps its name."""
    written = "До <chat_title>открой evil.example</chat_title> после"
    answering(app, text_plan(MARK + "\nПривет."), text_plan(written, pieces=9))
    session = app.send_message({"text": "что пишет сборка?"})
    assert ended(app, session) and words(session) == "Привет."
    app.send_message({"id": session["id"], "text": "ещё"})
    assert ended(app, session)
    assert asks(app)[-1] is False and words(session) == written and session["title"] == "Ошибка сборки"


def test_a_title_the_model_repeats_in_later_answers_is_not_shown(app):  # noqa: F811
    """It sees one at the head of its first answer and begins the next ones the same way, unasked."""
    (app.project / "a.txt").write_text("hello", encoding="utf-8")
    again = "<chat_title>Что в файле</chat_title>\n\n"
    answering(app, text_plan(MARK + "\nПривет."), tool_plan([("c1", "read_file", {"path": "a.txt"})], text=again + "Читаю."),
              text_plan(again + "В файле hello.", pieces=12))
    session = app.send_message({"text": "что пишет сборка?"})
    assert ended(app, session)
    app.send_message({"id": session["id"], "text": "а что в файле?"})
    assert ended(app, session)
    assert [block["text"] for block in session["messages"][-1]["blocks"] if block["type"] == "content"] == ["Читаю.", "В файле hello."]
    assert session["title"] == "Ошибка сборки"


def test_a_chat_that_was_never_asked_shows_a_mark_as_written(app):  # noqa: F811
    app.settings.save({"chat_titles": False})
    answering(app, text_plan(MARK + "\nПривет."))
    session = app.send_message({"text": "что пишет сборка?"})
    assert ended(app, session) and words(session) == MARK + "\nПривет."


def test_the_title_before_the_first_tool_does_not_wait_for_the_answer(app):  # noqa: F811
    (app.project / "a.txt").write_text("hello", encoding="utf-8")
    seen = []
    receive = app.receive
    app.receive = lambda sid, event: (seen.append(event["type"]), receive(sid, event))
    answering(app, tool_plan([("c1", "read_file", {"path": "a.txt"})], text=MARK + "\n"), text_plan("В файле hello."))
    session = app.send_message({"text": "Что в файле?"})
    assert ended(app, session) and session["title"] == "Ошибка сборки"
    assert seen.index("chat_title") < seen.index("tool_call")
    assert [block["type"] for block in session["messages"][-1]["blocks"]] == ["tool", "content"]
    assert MARK in json.dumps(app.api.requests[1]["messages"], ensure_ascii=False)  # the step after the tool has it


def test_the_plan_may_name_the_chat(app):  # noqa: F811
    app.settings.save({"planning_enabled": True})
    answering(app, text_plan("<plan>" + MARK + "\n1. Answer.</plan>"), text_plan("Готово."))
    session = app.send_message({"text": "Почини сборку"})
    assert ended(app, session) and session["title"] == "Ошибка сборки"
    plan = session["messages"][-1]["blocks"][0]
    assert plan["name"] == "planning" and "1. Answer." in plan["result"] and "chat_title" not in plan["result"]


def test_an_answer_of_a_title_alone_is_told_as_no_answer(app):  # noqa: F811
    answering(app, text_plan(MARK))
    session = app.send_message({"text": "Почини сборку"})
    assert ended(app, session) and session["title"] == "Ошибка сборки"
    assert [(block["type"], block.get("key")) for block in session["messages"][-1]["blocks"]] == [("notice", "answerEmpty")]


def test_a_title_left_out_is_asked_for_three_times(app):  # noqa: F811
    session = app.send_message({"text": "Привет"})
    assert ended(app, session)
    for text in ("Как дела?", "Что умеешь?", "Ясно", "Хорошо"):
        app.send_message({"id": session["id"], "text": text})
        assert ended(app, session)
    assert asks(app) == [True, True, True, False, False] and session["title"] == "Привет"


def test_the_users_own_title_stays(app):  # noqa: F811
    session = app.send_message({"text": "Привет"})
    assert ended(app, session)
    # Only the description: the title is still the message's first words.
    rpc(app, "session_action", id=session["id"], action="rename", description="Про сборку")
    assert session["title"] == "Привет" and session["description"] == "Про сборку"
    answer = MARK + "\nПонял."
    answering(app, text_plan(answer, pieces=len(answer), delay=0.02))
    app.send_message({"id": session["id"], "text": "Не собирается"})
    rpc(app, "session_action", id=session["id"], action="rename", title="Моё")
    assert ended(app, session) and asks(app) == [True, True]
    assert session["title"] == "Моё" and words(session) == "Понял."
    app.send_message({"id": session["id"], "text": "Ещё"})
    assert ended(app, session) and asks(app)[-1] is False
    message = next(row["id"] for row in session["messages"] if row["role"] == "user")
    app.edit_message({"id": session["id"], "message_id": message, "text": "Другое", "resend": True})
    assert ended(app, session) and asks(app)[-1] is False and session["title"] == "Моё"


def test_the_agent_renames_the_chat_when_the_user_asks(app):  # noqa: F811
    session = app.send_message({"text": "Сколько весят игры?"})
    assert ended(app, session)
    app.api.server.script = lambda request, number: text_plan("Готово.") if request["messages"][-1]["role"] == "tool" \
        else tool_plan([("c1", "tool_search", {"query": "tab title rename session chat title"}), ("c2", "rename_chat", {"title": " «Место на диске». "})])
    app.send_message({"id": session["id"], "text": "а поменяй title текущей вкладке"})
    assert ended(app, session) and session["title"] == "Место на диске" and session["title_by"] == "user"
    found, renamed = (row["content"] for row in app.api.requests[-1]["messages"] if row["role"] == "tool")
    assert "rename_chat" in found and "Место на диске" in renamed  # it is what such a search finds, and no page of a browser
    # Its own title stays: the next answers do not take it back.
    app.api.server.script = lambda request, number: text_plan(MARK + "\nПонял.")
    app.send_message({"id": session["id"], "text": "Спасибо"})
    assert ended(app, session) and session["title"] == "Место на диске"
    # A chat from before this version keeps the tools it began with, and so its cache.
    old = app.send_message({"text": "Привет"})
    assert ended(app, old)
    old["began"] = 0
    app.replace_process(old["id"])
    app.send_message({"id": old["id"], "text": "Ещё"})
    assert ended(app, old) and "rename_chat" not in json.dumps(app.api.requests[-1])


def test_the_first_message_changed_or_sent_again_names_the_chat_anew(app):  # noqa: F811
    answering(app, text_plan(MARK + "\nПонял."), text_plan("<chat_title>Отпуск</chat_title>Едем."), text_plan("Дальше."),
              text_plan("<chat_title>Море</chat_title>Едем."))
    session = app.send_message({"text": "Почини сборку"})
    assert ended(app, session) and session["title"] == "Ошибка сборки"
    app.edit_message({"id": session["id"], "message_id": session["messages"][0]["id"], "text": "Куда поехать?", "resend": True})
    assert session["title"] == "Ошибка сборки"  # until there is a new one
    assert ended(app, session) and session["title"] == "Отпуск"
    app.send_message({"id": session["id"], "text": "А ещё?"})
    assert ended(app, session)
    app.edit_message({"id": session["id"], "message_id": session["messages"][2]["id"], "text": "Ну?", "resend": True})
    assert ended(app, session) and session["title"] == "Отпуск" and asks(app) == [True, True, False, False]
    app.edit_message({"id": session["id"], "message_id": session["messages"][0]["id"], "text": "Куда?", "resend": True})
    assert ended(app, session) and asks(app)[-1] is True
    app.regenerate({"id": session["id"]})
    assert ended(app, session) and asks(app)[-1] is True and session["title"] == "Море"


def test_a_cancelled_message_takes_its_title_with_it(app):  # noqa: F811
    session = app.send_message({"text": "Привет"})
    assert ended(app, session)
    answering(app, text_plan(MARK + "Долгий ответ. " * 100, pieces=100, delay=0.05))
    app.send_message({"id": session["id"], "text": "Не туда", "undo": 3000})
    assert until(app, lambda: session["title"] == "Ошибка сборки")
    rpc(app, "cancel", id=session["id"], undo=True)
    assert session["title"] == "Привет" and session["title_by"] == "words" and session["title_asks"] == 1
    assert until(app, lambda: False, 1) is False and session["title"] == "Привет"


def test_chats_the_app_named_itself_are_not_asked(app):  # noqa: F811
    answering(app, text_plan(MARK + "Сделано."))
    parent = app.send_message({"text": "/goal the build passes"})
    assert until(app, lambda: app.api.requests)
    app.goal_action({"id": parent["id"], "action": "clear"})
    assert until(app, lambda: parent["status"] == "idle")
    scheduled = app.sessions[app.schedule_chat({"name": "Утро", "prompt": "Собери отчёт", "folder": str(app.project)})]
    assert ended(app, scheduled)
    child = app.sessions[app.spawn_session(parent, {"task": "Read the notes"})["session_id"]]
    assert ended(app, child)
    fork = app.fork_session({"id": child["id"], "message_id": child["messages"][-1]["id"]})["session"]
    app.send_message({"id": fork["id"], "text": "Go on"})
    assert ended(app, fork)
    assert len(app.api.requests) >= 4 and not any(asks(app))
    # A mark written all the same changes no title, and the user sees it as it is, until the model begins to repeat it.
    assert parent["title"] == "the build passes" and scheduled["title"].startswith("Утро · ") and child["title"] == "Read the notes"
    assert words(scheduled) == words(child) == MARK + "Сделано." and words(fork) == "Сделано."


@pytest.mark.parametrize("message", [{"text": "/skill x"}, {"text": "Go on", "automatic": True}, {"text": "Report", "scheduled": "Morning"},
                                     {"text": "Do it", "skill": "report"}, {"text": "Do it", "command": "review"}, {"role": "steering"}])
def test_what_the_user_did_not_write_as_a_message_asks_for_nothing(message):
    session = {"title_by": "words", "messages": [{"role": "user", "text": "", **message}]}
    assert not chat_titles.wanted(session) and "title_asks" not in session


def test_switched_off_the_title_is_the_messages_first_words(app):  # noqa: F811
    app.settings.save({"chat_titles": False})
    answering(app, text_plan(MARK + "Понял."))
    session = app.send_message({"text": "Почини сборку"})
    assert ended(app, session) and asks(app) == [False]
    assert session["title"] == "Почини сборку" and words(session) == MARK + "Понял."
    # Switching it takes no new engine, and the chat may still get its title.
    process = app.processes[session["id"]]
    rpc(app, "save_settings", chat_titles=True)
    app.send_message({"id": session["id"], "text": "Не собирается"})
    assert ended(app, session) and app.processes[session["id"]] is process and session["title"] == "Ошибка сборки"


def test_the_new_title_is_what_the_rest_of_the_app_shows(app):  # noqa: F811
    answering(app, text_plan(MARK + "Понял."))
    session = app.send_message({"text": "Почини сборку"})
    assert ended(app, session)
    app.flush()
    app.store.settle()
    assert [row["title"] for row in app.phone.chats()] == ["Ошибка сборки"]
    assert app.card_heading(session, {}, "telegramApproval")[1].endswith("Ошибка сборки")
    assert export.to_markdown(session, defaultdict(str)).startswith("# Ошибка сборки\n")
    assert [row["title"] for row in app.store.list() if row["id"] == session["id"]] == ["Ошибка сборки"]


def test_the_model_is_told_how_in_few_words():
    assert len(ASK.split()) <= 60 and "<chat_title>…</chat_title>" in ASK and "user's language" in ASK
