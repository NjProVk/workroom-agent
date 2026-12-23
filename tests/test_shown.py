"""An action shown once, as data (sim_gui/services/shown.py): what is written down of it, what can go, what changes from
time to time, what is asked about always, and the file it travels in."""
from __future__ import annotations

from datetime import datetime
import hashlib
import hmac
import json

import pytest

from sim_gui.services import schedules, shown

SALT = "one-time"
WHEN = datetime(2026, 12, 23, 21, 0)


def mark(value):
    return hmac.new(SALT.encode(), value.encode(), hashlib.sha256).hexdigest()


def place(name, role="button", kind="", **more):
    return {"role": role, "name": name, "tag": "a", "selector": ".x", "path": "html > body > a", "url": "https://office.example/", "title": "Office", "box": [0, 0, 1, 1],
            "kind": kind, "hints": {"row": "№ 1103", "classes": ["get"], "heading": "Invoices", "id": "", "link": "/file/0"}, **more}


def visit():
    """What page_record.py gives for the visit of tests/shown_site.py."""
    return [
        {"n": 1, "do": "open", "at": 1, "effect": {}, "url": "https://office.example/", "title": "Office"},
        {"n": 2, "do": "type", "at": 2, "effect": {}, "place": place("Mail", "field", "text"), "text": "maria@example.com"},
        {"n": 3, "do": "type", "at": 3, "effect": {}, "place": place("Password", "field", "text"), "secret": "password", "print": mark("Sunny-Harbor-91!")},
        {"n": 4, "do": "click", "at": 4, "effect": {"url": "https://office.example/invoices", "sends": "POST /login"}, "place": place("Sign in")},
        {"n": 5, "do": "click", "at": 5, "effect": {"url": "https://office.example/ad"}, "place": place("50% off today only", "link")},
        {"n": 6, "do": "back", "at": 6, "effect": {}},
        {"n": 7, "do": "choose", "at": 7, "effect": {"url": "https://office.example/invoices?month=2026-11"}, "place": place("Month", "select", "choice"),
         "option": "November 2026", "date": {"y": 2026, "m": 11}},
        {"n": 8, "do": "click", "at": 8, "effect": {"download": "invoice-1103.pdf"}, "place": place("Download", "link"), "image": "data:image/jpeg;base64,AAAA"},
    ]


def made(steps=None, secrets=(("s1", "Office password", "Sunny-Harbor-91!"),)):
    return shown.begin(steps or visit(), list(secrets), SALT, WHEN)


def test_what_was_shown_becomes_an_action_without_a_password():
    row = made()
    assert [step["do"] for step in row["steps"]] == ["open", "type", "type", "click", "click", "back", "choose", "click"]
    assert row["steps"][1]["value"] == {"kind": "text", "text": "maria@example.com"}
    assert row["steps"][2]["value"] == {"kind": "secret", "id": "s1"}  # it is one of the user's own secrets
    assert "print" not in json.dumps(row) and "Sunny" not in json.dumps(row)
    # A mail address that is a secret of the user's is written down as that secret too; an unknown password is asked for.
    row = made(secrets=[("s2", "My mail", "maria@example.com")])
    assert row["steps"][1]["value"] == {"kind": "secret", "id": "s2"} and row["steps"][2]["value"] == {"kind": "ask", "secret": "password"}
    code = made([{"n": 1, "do": "type", "effect": {}, "place": place("Code", "field", "text"), "secret": "code", "print": mark("904412")}], [("s3", "x", "904412")])
    assert code["steps"][0]["value"] == {"kind": "ask", "secret": "code"}  # a one-time code is another one every time


def test_what_can_go_is_greyed_and_never_thrown_away():
    row = made()
    assert [(step["n"], step["off"]) for step in row["steps"] if step["off"]] == [(5, "wandered"), (6, "wandered")]
    twice = visit()
    twice.insert(1, {**twice[1], "text": "maria@exmaple.com"})  # a slip, and the same field once more
    row = made([{**step, "n": n} for n, step in enumerate(twice, 1)])
    assert [step["off"] for step in row["steps"][:4]] == ["", "again", "", ""]


def test_what_changes_from_time_to_time_is_offered():
    row = made()
    month = row["steps"][6]
    assert month["value"] == {"kind": "text", "text": "November 2026", "date": {"y": 2026, "m": 11}} and month["offer"] == {"kind": "date", "what": "month", "back": 1}
    for date, offer in (({"y": 2026, "m": 12, "d": 23}, {"what": "day", "back": 0}), ({"y": 2026, "m": 12, "d": 22}, {"what": "day", "back": 1}),
                        ({"y": 2026, "m": 11, "d": 1}, {"what": "month_start", "back": 1}), ({"y": 2026, "m": 11, "d": 30}, {"what": "month_end", "back": 1}),
                        ({"y": 2026, "m": 12}, {"what": "month", "back": 0}), ({"m": 11}, {"what": "month", "back": 1})):
        assert shown.offer(date, WHEN) == {"kind": "date", **offer}, date
    assert shown.offer({"y": 2024, "m": 3, "d": 7}, WHEN) is None  # somebody's birthday


@pytest.mark.parametrize("text, date, january", [
    ("30.11.2026", {"y": 2026, "m": 11, "d": 30}, "31.12.2026"), ("2026-11-30", {"y": 2026, "m": 11, "d": 30}, "2026-12-31"), ("11/30/2026", {"y": 2026, "m": 11, "d": 30}, "12/31/2026"),
    ("2026-11", {"y": 2026, "m": 11}, "2026-12"), ("11.2026", {"y": 2026, "m": 11}, "12.2026"), ("1.11.2026", {"y": 2026, "m": 11, "d": 1}, "31.12.2026")])
def test_a_date_is_written_the_way_it_was(text, date, january):
    value = {"kind": "date", "what": "month_end" if "d" in date else "month", "back": 1, "like": text, "was": date}
    assert shown.resolve(value, {}, datetime(2027, 1, 5))["text"] == january


def test_a_value_is_put_together_for_each_run(tmp_path):
    now = datetime(2027, 1, 5)
    assert shown.resolve({"kind": "date", "what": "month", "back": 1, "like": "November 2026", "was": {"y": 2026, "m": 11}}, {}, now) == {"date": {"y": 2026, "m": 12}, "text": ""}
    assert shown.resolve({"kind": "text", "text": "a"}, {}, now) == {"text": "a"}
    assert shown.resolve({"kind": "given", "name": "client", "text": "Acme"}, {"client": "Globex"}, now) == {"text": "Globex"}
    assert shown.resolve({"kind": "given", "name": "client", "text": "Acme"}, {}, now) == {"text": "Acme"}  # what was shown, when nothing is given
    lines = tmp_path / "names.txt"
    lines.write_text("first\n\nsecond\n", encoding="utf-8")
    value = {"kind": "line", "path": str(lines)}
    assert [shown.resolve(value, {"": {"runs": done}}, now) for done in (0, 1, 2)] == [{"text": "first"}, {"text": "second"}, {"text": "first"}]
    with pytest.raises(ValueError, match="names.txt"):
        shown.resolve({"kind": "line", "path": str(tmp_path / "gone" / "names.txt")}, {}, now)


WORDS = ["Pay now", "Delete", "Place order", "Send", "I agree", "Оплатить", "Удалить счёт", "Отправить", "Принимаю условия", "Сплатити", "Видалити", "Надіслати", "Zapłać", "Usuń", "Wyślij",
         "Jetzt bezahlen", "Löschen", "Senden", "Payer", "Supprimer", "Envoyer", "Pagar", "Eliminar", "Enviar", "Excluir", "Apagar", "支付", "删除", "发送", "결제하기", "삭제", "보내기",
         "Thanh toán", "Xóa", "Gửi", "भुगतान करें", "हटाएं", "भेजें", "পেমেন্ট করুন", "মুছুন", "পাঠান", "ادفع الآن", "حذف", "إرسال", "ادائیگی کریں", "حذف کریں", "بھیجیں"]


def test_what_cannot_be_undone_is_known_by_its_words_in_every_language():
    import re
    assert [word for word in WORDS if not re.search(shown.RISKY, word, re.I)] == []
    plain = ["Download", "Скачать", "Sign in", "Войти", "Next", "Search", "Herunterladen", "Télécharger", "下载", "다운로드", "Tải xuống", "تنزيل", "Paper", "Repay plan details", "Sender", "Resend history", "Показать"]
    assert [word for word in plain if re.search(shown.RISKY, word, re.I)] == []
    # By what was sent when it was shown, and by the person's own mark.
    step = made()["steps"][7]
    assert not shown.risky(step) and shown.risky({**step, "effect": {"sends": "DELETE /invoice/1"}}) and shown.risky({**step, "careful": True})
    assert shown.risky({**step, "effect": {"sends": "POST /cart/checkout"}}) and not shown.risky(made()["steps"][3])


def test_a_strangers_file_is_held_to_what_an_action_is():
    row = made()
    row.update(name="Invoice", command="счёт", folder="C:/Invoices", runs=[{"at": 1}], chat="c1")
    file = shown.pack(row)
    text = json.dumps(file, ensure_ascii=False)
    assert "s1" not in text and "C:/Invoices" not in text and "base64" not in text and '"runs"' not in text
    back = shown.unpack(json.loads(text))
    assert back["strange"] is True and back["id"] != row["id"] and [step["do"] for step in back["steps"]] == [step["do"] for step in shown.live(row)]
    assert back["steps"][2]["value"] == {"kind": "ask", "secret": "password"}  # the other person's secret is not mine
    assert shown.addresses(back) == ["office.example"]
    for wrong in (None, {}, {"format": "workroom-action"}, {**file, "steps": "no"}, {**file, "steps": []}, {**file, "steps": [{"do": "format_disk"}]},
                  {**file, "steps": [{"do": "open", "url": "javascript:alert(1)"}]}, {**file, "steps": [{"do": "open", "url": "file:///C:/x"}]}, {**file, "steps": [{"do": "click"}]}):
        with pytest.raises(ValueError):
            shown.unpack(wrong)
    # A file made by hand does not read a file of mine into somebody's page, nor name a secret of mine.
    typed = file["steps"][1]
    sly = shown.unpack({**file, "steps": [{**typed, "value": {"kind": "line", "path": "C:/Users/me/keys.txt"}}, {**typed, "value": {"kind": "secret", "id": "s1"}}]})
    assert [step["value"] for step in sly["steps"]] == [{"kind": "ask"}, {"kind": "ask", "secret": "password"}]
    big = shown.unpack({**file, "name": "n" * 9000, "steps": [{**file["steps"][0], "title": "t" * 9000, "evil": 1}] * 3, "command": "../../x"})
    assert len(big["name"]) <= 120 and "evil" not in json.dumps(big) and big["command"] == ""


def test_the_steps_are_told_to_the_agent_in_words():
    text = shown.told(made())
    assert text.splitlines()[0].startswith("1. Open https://office.example/")
    for piece in ("2. Type \"maria@example.com\" into the field \"Mail\"", "3. Type the password (kept in the user's secrets", "7. Choose \"November 2026\" in the list \"Month\"",
                  "8. Click the link \"Download\"", "a file came: invoice-1103.pdf", "place: .x", "in the row: № 1103"):
        assert piece in text, piece
    assert "50% off" not in text  # what the person put aside is not part of it
    assert "Sunny" not in text


def test_every_month_on_a_day_the_month_may_not_have():
    [row] = schedules.clean([{"id": "task-1", "name": "x", "prompt": "y", "repeat": "monthly", "day": 31, "time": "10:00", "created": "2026-01-01T00:00:00"}])
    assert schedules.last_due(row, datetime(2027, 3, 1, 9)) == datetime(2027, 2, 28, 10) and schedules.next_due(row, datetime(2027, 2, 28, 11)) == datetime(2027, 3, 31, 10)
    row["day"] = 1
    assert schedules.last_due(row, datetime(2027, 3, 1, 9)) == datetime(2027, 2, 1, 10) and schedules.next_due(row, datetime(2026, 12, 5)) == datetime(2027, 1, 1, 10)
    with pytest.raises(ValueError):
        schedules.clean([{"id": "task-1", "name": "x", "prompt": "y", "repeat": "monthly", "day": 32, "time": "10:00"}])
