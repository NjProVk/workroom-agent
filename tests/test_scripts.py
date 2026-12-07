"""Foreign scripts in an answer (Settings -> Experimental): which scripts are the reader's own, where
a run of another one is a slip, and look-alike letters in names."""
from __future__ import annotations

from sim_gui.services import scripts
from sim_gui.services.scripts import Watch, mixed_words, own_scripts, script_of, straighten

RU = own_scripts(["Почини тест в parser.py"])


def stream(watch, *pieces):
    """The pieces fed one by one: (everything shown, the slip the answer was cut before)."""
    shown = []
    for piece in pieces:
        text, slip = watch.feed(piece)
        shown.append(text)
        if slip:
            return "".join(shown), slip
    text, slip = watch.end()
    return "".join(shown) + text, slip


def test_letters_are_told_apart_by_script():
    assert [script_of(char) for char in "aяі中あ한ع1 ，。α×"] == [
        "latin", "cyrillic", "cyrillic", "han", "kana", "hangul", "arabic", "", "", "wide", "wide", "greek", ""]
    assert script_of("é") == "latin" and script_of("ệ") == "latin" and script_of("ह") == "devanagari"


def test_the_readers_own_scripts_come_from_what_they_wrote():
    assert RU == {"latin", "greek", "cyrillic"}
    assert own_scripts(["fix the parser", "and the tests"]) == {"latin", "greek"}
    # A pasted word of another script is not a share of the user's text; a pasted page is.
    assert "han" not in own_scripts(["Что значит 重要 в этом логе? Объясни подробно, пожалуйста."])
    assert "han" in own_scripts(["Переведи: 今天我们需要修改配置文件，然后重新启动服务。"])
    assert own_scripts(["帮我修一下这个测试"]) == {"latin", "greek", "han"}
    assert own_scripts(["このテストを直して"]) == {"latin", "greek", "han", "kana"}
    # The app's own English notes around a message take nothing away from it.
    assert "cyrillic" in own_scripts(["[The user accepted your change to src/app.py and adds a note] " * 20 + "почини"])
    # Named in the settings, a script is the user's own in every chat.
    assert own_scripts(["hi"], ["kana", "nonsense"]) == {"latin", "greek", "kana", "han"}
    assert not scripts.foreign("wide", {"latin", "han"}) and scripts.foreign("wide", RU) and not scripts.foreign("", RU)


def test_a_foreign_word_in_running_text_is_a_slip():
    assert stream(Watch(RU), "Это очень ", "重要", " для проекта.") == ("Это очень ", "重要")
    # However the stream cuts it, and inside a word too.
    assert stream(Watch(RU), "Это оч", "ень 重", "要 для") == ("Это очень ", "重要")
    assert stream(Watch(RU), "важ", "要", "но") == ("важ", "要")
    assert stream(Watch(RU), "Сначала проверил код, 然后 запустил тесты.") == ("Сначала проверил код, ", "然后")
    assert stream(Watch(RU), "Это **", "重要", "** момент.") == ("Это **", "重要")
    # The model went on in another language in the middle of a paragraph.
    assert stream(Watch(RU), "Сначала я проверил код. 然后我们需要修改配置。") == ("Сначала я проверил код. ", "然后我们需要修改配置")
    # A run that ends the answer is judged too.
    assert stream(Watch(RU), "Это очень 重要") == ("Это очень ", "重要")
    # For a reader of Chinese it is the Cyrillic word that is foreign; for one of English, both.
    han = own_scripts(["帮我修一下这个测试"])
    assert stream(Watch(han), "这个问题很 важно 需要处理") == ("这个问题很 ", "важно")
    assert stream(Watch(own_scripts(["fix it"])), "This is very важно for us") == ("This is very ", "важно")
    assert stream(Watch(han), "这个问题很重要，需要处理。") == ("这个问题很重要，需要处理。", None)


def test_a_foreign_word_that_is_meant_stays():
    for text in ("По-китайски «спасибо» будет «谢谢».", "Перевод: 谢谢", "- 谢谢 — спасибо\n- 你好 — привет",
                 "谢谢 значит спасибо", "| слово | 重要 |", "Иероглиф (重要) значит «важно».", "спасибо — 谢谢",
                 "В коде есть `重要` и это нормально.", "Вот файл:\n```\nname = 重要\nочень 重要\n```\nГотово.",
                 "Формула: α + β = γ, а угол равен π.", "Текст «非常 重要 的» целиком."):
        assert stream(Watch(RU), text) == (text, None), text
    # What the conversation already has is a quote, wherever it stands.
    seen = Watch(RU, seen=lambda run: run in "в логе написано 重要")
    assert stream(seen, "Слово 重要 в логе значит «важно», а 然后 нет.") == ("Слово 重要 в логе значит «важно», а ", "然后")
    # Only looking: nothing is cut, and what was found is told to whoever asks.
    found = []
    assert stream(Watch(RU, cutting=lambda run: found.append(run) and False, repair=False),
                  "Это очень 重要， и 然后 всё.") == ("Это очень 重要， и 然后 всё.", None)
    assert found == ["重要", "然后"]


def test_a_long_passage_is_not_held_back():
    watch = Watch(RU)
    text, slip = watch.feed("Он сказал: " + "中" * 60)
    assert slip is None and len(text) == len("Он сказал: ") + 48 and len(watch.run) == 12  # let through in parts
    assert stream(Watch(RU), "Дальше " + "中" * 60) == ("Дальше ", "中" * Watch.LIMIT)


def test_wide_signs_become_plain_ones():
    assert stream(Watch(RU), "Привет，как дела？Хорошо。") == ("Привет, как дела? Хорошо.", None)
    assert stream(Watch(RU), "Привет，", " мир：", "да") == ("Привет, мир: да", None)
    assert stream(Watch(RU), "функция（тест）и【блок】") == ("функция (тест)и[блок]", None)
    # Not in code, not inside a passage of that script, not for a reader of that script.
    assert stream(Watch(RU), "`a，b` и «你好，世界»") == ("`a，b` и «你好，世界»", None)
    assert stream(Watch(own_scripts(["你好"])), "你好，世界。") == ("你好，世界。", None)
    assert stream(Watch(RU, repair=False), "Привет，мир") == ("Привет，мир", None)


def test_lookalike_letters_in_a_name_are_found():
    assert mixed_words("src/соnfig.py") == [("соnfig", "config", "со")]
    assert straighten("git add src/соnfig.py Сhrome") == "git add src/config.py Chrome"
    assert mixed_words("PDF-файл Pythonом config.py отчёт.docx USB") == []
    # A Latin letter in a Cyrillic name is looked for in a path, not in a command.
    assert mixed_words("oтчёт.docx") == [("oтчёт", "отчёт", "o")]
    assert mixed_words("Обновил APIшку и oтчёт", both=False) == []
    assert straighten("oтчёт.docx", both=False) == "oтчёт.docx"
