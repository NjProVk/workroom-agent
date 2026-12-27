"""The encoding of short files, and a file written back the way it was."""
from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core import text_files
from agent_sim.core.text_files import NoSuchCharacter, decode, encoding_of, written

SHORT = {"a price list": "Прайс\r\nКружка 450\r\nТарелка 300\r\n", "a batch file": "@echo off\r\nrem Запуск Сборки проекта\r\necho Готово\r\npause\r\n",
         "settings": "[Магазин]\r\nНазвание=Кружки и Тарелки\r\nАдрес=Киев, Лесная 5\r\nОткрыт=Да\r\n", "one word": "Да\n", "all capitals": "ВНИМАНИЕ! НЕ УДАЛЯТЬ\r\n",
         "code": "# Считает сумму корзины\ndef total(items):\n    return sum(items)\n", "a letter": "Добрый день! Высылаю Вам счёт за ноябрь. Оплатить его нужно до пятницы.\r\n",
         "signs": "Файл № 5 «Отчёт»\r\n"}
UKRAINIAN = {"a price list": "Ціна\r\nЧашка 450\r\n", "a letter": "Доброго дня! Надсилаю рахунок за листопад. Якщо є питання, пишіть. Ґанок, їжа, єдність.\r\n"}


@pytest.fixture(params=[("cp1251", "cp866"), ()], ids=["a Russian Windows", "a system that tells nothing"])
def pages(request, monkeypatch):
    monkeypatch.setattr(text_files, "_own_pages", lambda: request.param)


@pytest.mark.parametrize("page", ["cp1251", "cp866"])
@pytest.mark.parametrize("name", SHORT)
def test_short_russian_files_are_read_right(pages, name, page):
    try:
        raw = SHORT[name].encode(page)
    except UnicodeEncodeError:
        pytest.skip("the page has no such signs")
    assert encoding_of(raw) == page and decode(raw) == SHORT[name]


@pytest.mark.parametrize("name", UKRAINIAN)
def test_short_ukrainian_files_are_read_right(pages, name):
    assert decode(UKRAINIAN[name].encode("cp1251")) == UKRAINIAN[name]


@pytest.mark.parametrize("text", ["Café\n", "Prix : tasse 450 €, assiette à 300 €\r\n", "Voilà l'été : où êtes-vous ? Ça va très bien, garçon.\r\n", "Größe\n", "¿Dónde está el niño? ¡Mañana será otro día!\r\n",
                                  "Você não está sozinho, coração.\r\n", "It’s “quoted” text – done…\r\n", "10 à 20\n"])
def test_western_files_are_no_cyrillic(pages, text):
    assert encoding_of(text.encode("cp1252")) == "cp1252"


@pytest.mark.parametrize("own, page, text", [(("cp1250", "cp852"), "cp1250", "Cena: filiżanka 450 zł, talerz 300 zł\r\n"), (("cp1256", "cp720"), "cp1256", "السعر: كوب 450، طبق 300\r\n"),
                                             (("gb18030",), "gb18030", "价格：杯子450，盘子300\r\n"), (("cp949",), "cp949", "가격: 컵 450원\r\n"), (("cp1255", "cp862"), "cp1255", "בוקר טוב! אני שולח לכם את החשבונית.\r\n"),
                                             (("cp1252", "cp850"), "cp1251", SHORT["a price list"])])
def test_the_systems_own_page_decides(monkeypatch, own, page, text):
    monkeypatch.setattr(text_files, "_own_pages", lambda: own)
    assert encoding_of(text.encode(page)) == page


def test_a_log_cut_off_inside_a_letter_is_utf_8(pages):
    raw = "".join(f"Строка {number}: заказ принят\n" for number in range(9)).encode() + b"\xd0\nend\n"
    assert encoding_of(raw) == "utf-8" and decode(raw).count("\ufffd") == 1
    # The line with the broken letter stays as it is, byte for byte.
    assert written(raw, decode(raw).replace("Строка 1:", "Строка один:"), "utf-8") == raw.replace("Строка 1:".encode(), "Строка один:".encode())


def test_utf_16_that_does_not_say_so():
    for name in ("utf-16-le", "utf-16-be"):
        raw = "name=shop\r\nprice=450\r\n".encode(name)
        assert encoding_of(raw) == name and written(raw, decode(raw).replace("\r\n", "\n").replace("450", "990"), name) == raw.replace("450".encode(name), "990".encode(name))


@pytest.mark.parametrize("raw", [SHORT["a price list"].encode("cp1251"), SHORT["a price list"].encode("cp866"), "\ufeffПрайс\r\nКружка 450\r\n".encode(), "Прайс\nКружка 450\n".encode("utf-16"),
                                 b"\xfe\xff" + "Прайс\r\nКружка 450".encode("utf-16-be"), "Прайс\nКружка 450\r\nТарелка\nЛожка\r\n".encode(), "Прайс\nКружка 450\r\nТарелка 300".encode("cp1251"), b"a\rb 450\rc\r"])
def test_only_what_was_changed_differs(pages, raw):
    encoding = encoding_of(raw)
    text = decode(raw, encoding).replace("\r\n", "\n").replace("\r", "\n")
    codec = {"utf-16": "utf-16-be" if raw.startswith(b"\xfe\xff") else "utf-16-le"}.get(encoding, "utf-8" if encoding == "utf-8-sig" else encoding)
    assert written(raw, text, encoding) == raw
    assert written(raw, text.replace("450", "990"), encoding) == raw.replace("450".encode(codec), "990".encode(codec))


def test_lines_put_between_others_end_as_their_neighbours():
    raw = b"one\ntwo\r\nthree\r\nfour\n"
    assert written(raw, "one\ntwo\nnew\nthree\nfour\n", "utf-8") == b"one\ntwo\r\nnew\r\nthree\r\nfour\n"
    assert written(raw, "zero\none\ntwo\nthree\nfour\n", "utf-8") == b"zero\none\ntwo\r\nthree\r\nfour\n"
    assert written(raw, "one\nthree\nfour", "utf-8") == b"one\nthree\r\nfour"
    assert written(raw, "", "utf-8") == b""


def test_what_the_page_does_not_know_is_refused_and_named():
    raw = "Сумма 450\r\n".encode("cp1251")
    with pytest.raises(NoSuchCharacter, match="cp1251, which has no '₴', '→', '✓'") as refused:
        written(raw, "Сумма 990 ₴ → до пятницы ✓\n", "cp1251")
    assert refused.value.characters == "₴→✓"
