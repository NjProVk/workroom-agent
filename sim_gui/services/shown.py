"""An action the person showed once in the app's browser, as data: its steps, what of them may go, what changes from one
time to the next, what is asked about always, its words for people and for an agent, and the file it travels in.

The steps come from engine/page_record.py and are done again by engine/page_replay.py; sim_gui/shown_hub.py keeps the
actions and runs them. A step is never thrown away by the app: what looks like a detour is put aside (`off`, with the
reason), and the person puts it back with a click."""
from __future__ import annotations

from datetime import datetime, timedelta
import calendar
import copy
import hashlib
import hmac
from pathlib import Path
import re
import unicodedata
import uuid
from urllib.parse import urlsplit, urlunsplit

from ..engine.secret_mask import FORMATS
from .watchers import SECRET_PART, shown_address

from .wrong import Wrong

FORMAT = "workroom-action"
STEPS, NAME = 200, 120
DO = {"open", "click", "type", "choose", "check", "key", "back", "forward", "refresh", "tab"}
PLACED = {"click", "type", "choose", "check"}  # they are about an element
ANYWHERE = {"back", "forward", "refresh", "tab"}  # nothing is written or pressed by them
SECRETS = {"password", "code", "card"}
COMMAND = re.compile(r"[^\W_][\w-]*")
THUMB = re.compile(r"data:image/jpeg;base64,[A-Za-z0-9+/=]{1,200000}")
# What cannot be undone, by the words on the button: paying, ordering, sending, deleting, agreeing. For Python and for
# JavaScript alike (show_probe.js); a word of a language without spaces counts wherever it stands.
WORDS = {
    r"(?:^|[^\w])(?:%s)(?![\w])": "pay|pay now|buy|buy now|purchase|order now|place (?:the |your )?order|check ?out|delete|remove|erase|destroy|send|submit|publish|post|transfer|withdraw|"
        "i agree|agree|accept|unsubscribe|cancel (?:my )?(?:account|subscription|order)|close account|"
        "confirm|complete (?:the |your |my )?(?:order|purchase|payment)|sign(?! ?(?:in|up|on|out|-))|charge|clear (?:all|cart|basket|everything|history)|empty (?:cart|basket|trash)|"
        "confirmer|signer|valider|vider(?: le panier)?|confirmar|firmar|vaciar|assinar|esvaziar",
    r"%s": "подтвердит[ье]|подтверждаю|подписать(?!ся)|списать|оформить|очистить|завершить (?:покупку|заказ|оплату)|"
        "підтвердити|підтверджую|підписати(?!ся)|списати|оформити|очистити|potwierdź|potwierdzam|podpisz|wyczyść|obciąż|bestätige|unterschreib|signieren|abschließen|(?:^|\\s)leeren|"
        "确认|签署|清空|扣款|확인|서명|비우기|xác nhận|^ký(?:$|\\s(?!tự))|dọn sạch|पुष्टि|हस्ताक्षर|खाली कर|নিশ্চিত|স্বাক্ষর|খালি কর|تأكيد|توقيع|إفراغ|تصدیق|دستخط|خالی کر|"
        "оплат|заплат|купить|удал|стереть|отправ|опублик|перевести|соглас|принимаю|принять услов|отписат|"
        "сплат|купити|замовити|видал|надісла|опублік|погодж|приймаю|"
        "zapła|kup teraz|kupuj|zamawiam|usuń|usun|wyślij|opublikuj|zgadzam|akceptuj|"
        "bezahl|kaufen|bestellen|lösch|senden|absenden|veröffentlich|zustimm|akzeptier|überweis|"
        "payer|acheter|commander|supprim|envoy|publier|accepte|virement|"
        "pagar|comprar|elimin|borrar|enviar|publicar|acepto|aceptar|transferir|excluir|apagar|finalizar compra|concordo|aceito|"
        "支付|付款|购买|下单|删除|发送|提交|发布|同意|转账|결제|구매|주문하기|삭제|보내기|전송|게시|동의|송금|"
        "thanh toán|mua ngay|đặt hàng|xóa|xoá|gửi|đăng bài|đồng ý|chuyển khoản|"
        "भुगतान|खरीद|हटा|मिटा|भेजें|सहमत|প্রদান করুন|পেমেন্ট|কিনুন|মুছ|পাঠান|সম্মত|"
        "ادفع|الدفع|شراء|احذف|حذف|إرسال|ارسل|أرسل|أوافق|موافق|نشر|ادائیگی|خریدیں|بھیج|متفق",
}
RISKY = "|".join(form % (f"(?:{words})" if form == "%s" else words) for form, words in WORDS.items())
SENDS = re.compile(r"^DELETE |[/_-](?:pay|payments?|payouts?|checkouts?|purchases?|orders?|deletes?|removes?|removal|destroy|send|transfers?|transactions?|confirm|confirmations?|charges?|refunds?|"
                   r"withdraw(?:al)?s?|unsubscribe|subscriptions?)(?:[/_.?-]|$)", re.I)
# A field whose words are nobody else's: by its name, or by the look of what was written there. The page's own word for a
# password's, a code's or a card's field came with the step already (show_probe.js).
FIELDS = [
    ("card", re.compile(r"cvv|cvc|card.?num|номер карт|номер картк", re.I)),
    ("code", re.compile(r"\botp\b|one.?time|2fa|(?:sms|verif\w*|auth\w*).{0,3}code|код (?:из|подтв|з )|смс", re.I)),
    ("password", re.compile(
        r"passw|pwd|парол|senha|contraseñ|mot de passe|kennwort|hasł|密码|비밀번호|mật khẩu|पासवर्ड|পাসওয়ার্ড|كلمة (?:ال)?(?:مرور|سر)|پاس ?ورڈ|"
        r"\bapi.?key|(?:access|secret|private|security|licen[sc]e|recovery|encryption).{0,2}(?:key|phrase|word)|\btoken\b|secret(?!ar)|\bpin\b|seed.?phrase|mnemonic|passport|social security|\bssn\b|"
        r"\bпин\b|паспорт|секрет|ключ (?:api|доступ|апи)|снилс|\bпін\b|ключ доступу|klucz (?:api|dost)|paszport|\bsekret|\bpesel\b|(?:api|zugangs|geheim).?schlüssel|geheim|reisepass|"
        r"clé (?:api|secr|priv|d.acc)|passeport|clave (?:api|secr|priv|de acc)|pasaporte|chave (?:api|secr|priv|de acesso)|segredo|passaporte|"
        r"密钥|令牌|口令|助记词|护照|비밀 ?키|토큰|핀 ?번호|여권|mã pin|khóa (?:api|bí mật)|hộ chiếu|पिन|टोकन|पासपोर्ट|गुप्त|পিন|টোকেন|পাসপোর্ট|গোপন|"
        r"مفتاح|جواز (?:ال)?سفر|الرقم السري|پاسپورٹ|پن کوڈ|ٹوکن|خفیہ", re.I)),
]
SEED = re.compile(r"(?:[a-z]{3,8} ){11}(?:(?:[a-z]{3,8} ){12})?[a-z]{3,8}")
# A file that acts when it is opened, or that tells an agent what to do: never put into a folder unasked.
PROGRAMS = set("exe com scr bat cmd ps1 psm1 vbs vbe js jse mjs cjs wsf wsh hta msi msp msix appx appinstaller lnk url pif cpl dll ocx sys drv reg inf scf chm jar py pyw pyz rb pl php sh bash zsh fish command app dmg "
               "pkg deb rpm run desktop appimage apk iso img vhd vhdx docm dotm xlsm xltm xlam xlsb xll pptm potm ppam ppsm sldm mdb accdb settings-ms library-ms search-ms website".split())
GUIDES = {"agents.md", "agent.md", "claude.md", "gemini.md", "skill.md", "copilot-instructions.md", "mcp.json", "desktop.ini", "autorun.inf"}
SAME = {".jpeg": ".jpg", ".htm": ".html", ".tiff": ".tif"}
TEXT = {"role": 20, "name": 80, "tag": 60, "selector": 800, "path": 1500, "url": 2000, "title": 200, "kind": 10}
HINTS = {"id": 120, "type": 40, "called": 120, "placeholder": 120, "link": 400, "heading": 90, "row": 130}


def _text(value, room) -> str:
    return str(value if value is not None else "")[:room]


def plain(value, room=200) -> str:
    """Words of others for a question a person answers: one line, with nothing in it that turns the text about."""
    text = " ".join("".join(" " if unicodedata.category(sign) == "Cc" else sign for sign in str(value or "") if unicodedata.category(sign) != "Cf").split())
    return text if len(text) <= room else f"{text[:room]}… (+{len(text) - room})"


def address(url) -> str:
    """An address as it really is: a host in other letters by its technical name, as the browser says it too."""
    parts = urlsplit(plain(url, 4000))
    host = parts.netloc.rpartition("@")[2]
    try:
        host = host if host.isascii() else host.encode("idna").decode()
    except UnicodeError:
        host = ascii(host)
    return urlunsplit(parts._replace(netloc=host))


def site(url) -> str:
    """Whose page it is: how it is reached and the host's name (engine/page_replay.py says it the same way)."""
    parts = urlsplit(address(url))
    return f"{parts.scheme}://{parts.netloc}".lower() if parts.scheme else ""


def home(step) -> str:
    """The site a step was shown on."""
    return site(step.get("url") or (step.get("place") or {}).get("url") or "")


def card(text) -> bool:
    digits = re.sub(r"[\s-]", "", str(text))
    return bool(re.fullmatch(r"\d{13,19}", digits)) and not sum(sum(divmod(int(one) * (1 + at % 2), 10)) for at, one in enumerate(reversed(digits))) % 10


def iban(text) -> bool:
    text = re.sub(r"\s", "", str(text)).upper()
    return bool(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", text)) and int("".join(str(int(one, 36)) for one in text[4:] + text[:4])) % 97 == 1


def secret_kind(place, text="") -> str:
    """"password", "code", "card" or "": what is written there is kept nowhere and asked for each time."""
    hints = place.get("hints") or {}
    names = " ".join(str(one or "") for one in (place.get("name"), hints.get("called"), hints.get("id"), hints.get("placeholder")))
    named = "password" if hints.get("type") == "password" else next((kind for kind, says in FIELDS if says.search(names)), "")
    text = str(text or "").strip()
    if named or not text:
        return named
    if card(text):
        return "card"
    looks = any(form.search(text) for form, _group in FORMATS) or SEED.fullmatch(text) or SECRET_PART.fullmatch(text) and not text.isdigit() and not iban(text)
    return "password" if looks else ""


def file_kind(name) -> str:
    """The end of a file's name, the same for one kind of file."""
    end = Path(name).suffix.lower()
    return SAME.get(end, end)


def careful_file(name) -> bool:
    return name.lower() in GUIDES or name.startswith(".") or file_kind(name)[1:] in PROGRAMS or name.lower().endswith((".mdc", ".instructions.md", ".prompt.md"))


def file_name(name) -> str:
    """A file's name as a folder may have it."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).rstrip(". ") or "file"


def _quiet(url) -> str:
    """An address without a key among its parameters. The path stays: a page is known again by it."""
    return urlunsplit(urlsplit(url)._replace(query=urlsplit(shown_address(url)).query)) if urlsplit(url).query else url


def _line(value, room) -> str:
    return " ".join(_text(value, room * 4).split())[:room]


# What was shown ---------------------------------------------------------------------------------------------

def _date(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    found = {key: int(value[key]) for key in ("y", "m", "d") if isinstance(value.get(key), (int, float))}
    return found if 1 <= found.get("m", 0) <= 12 and 1 <= found.get("d", 1) <= 31 and 1900 < found.get("y", 2000) < 2200 else None


def _place(value) -> dict | None:
    if not isinstance(value, dict) or not value.get("tag") or not (value.get("selector") or value.get("path")):
        return None
    hints = value.get("hints") if isinstance(value.get("hints"), dict) else {}
    place = {key: _text(value.get(key), room) for key, room in TEXT.items()}
    place["hints"] = {**{key: _text(hints.get(key), room) for key, room in HINTS.items()},
                      "classes": [_text(one, 80) for one in (hints.get("classes") if isinstance(hints.get("classes"), list) else [])[:6]]}
    return {**place, **({"date": _date(value["date"])} if _date(value.get("date")) else {})}


def clean_step(raw) -> dict:
    """A step as far as it is what it should be; ValueError for one that is not."""
    if not isinstance(raw, dict) or raw.get("do") not in DO:
        raise ValueError("Unknown step")
    do, effect = raw["do"], raw.get("effect") if isinstance(raw.get("effect"), dict) else {}
    place = _place(raw.get("place"))
    if do in PLACED and place is None:
        raise ValueError("A step without its place")
    url = _text(raw.get("url"), 2000)
    if do == "open" and urlsplit(url).scheme not in {"http", "https"}:
        raise ValueError("A step opens an http(s) address")
    step = {"id": _text(raw.get("id"), 12) or uuid.uuid4().hex[:8], "do": do, "url": url, "title": _line(raw.get("title"), 200),
            "effect": {**{key: _text(effect[key], 2000) for key in ("url", "title", "download", "sends") if effect.get(key)}, **({"opens": True} if effect.get("opens") else {})},
            "off": _text(raw.get("off"), 20), "careful": raw.get("careful") is True, "place": place,
            **({"repair": _line(raw["repair"], 80)} if raw.get("repair") else {}), **({"why": _line(raw["why"], 160)} if raw.get("why") else {}), **({"was": [_line(one, 80) for one in raw["was"][-5:]]} if isinstance(raw.get("was"), list) else {})}
    if do == "key":
        step["key"] = raw.get("key") if raw.get("key") in {"Enter", "Escape"} else "Enter"
    if do == "check":
        step["on"] = raw.get("on") is not False
    if do in {"type", "choose"} or (do == "click" and raw.get("value")):
        step["value"] = clean_value(raw.get("value"))
    if isinstance(raw.get("offer"), dict):
        step["offer"] = clean_value(raw["offer"])
    if THUMB.fullmatch(str(raw.get("image") or "")):
        step["image"] = raw["image"]
    return step


def clean_value(raw) -> dict:
    """What is written or chosen: words as shown, words given at the start, a date that moves, a line of a file, a
    secret of the user's, or what the person is asked for each time."""
    raw = raw if isinstance(raw, dict) else {}
    kind, date = raw.get("kind"), _date(raw.get("date"))
    if kind == "secret":
        return {"kind": "secret", "id": _text(raw.get("id"), 64)}
    if kind == "ask":
        return {"kind": "ask", **({"secret": raw["secret"]} if raw.get("secret") in SECRETS else {})}
    if kind == "date" and raw.get("what") in {"day", "month", "month_start", "month_end"}:
        back = int(raw["back"]) if isinstance(raw.get("back"), (int, float)) else 0
        return {"kind": "date", "what": raw["what"], "back": max(-120, min(120, back)), **({"like": _text(raw["like"], 60)} if raw.get("like") else {}),
                **({"was": _date(raw.get("was"))} if _date(raw.get("was")) else {})}
    if kind == "given":
        return {"kind": "given", "name": _line(raw.get("name"), 40) or "1", "text": _text(raw.get("text"), 20000)}
    if kind == "line":
        return {"kind": "line", "path": _text(raw.get("path"), 1000)}
    return {"kind": "text", "text": _text(raw.get("text"), 20000), **({"date": date} if date else {})}


def begin(steps, secrets=(), salt="", now: datetime | None = None) -> dict:
    """The recorder's steps as an action not named yet. secrets: (id, name, value) of the user's own; what was typed is
    held against them here, a password by its print alone."""
    now = now or datetime.now()

    def told(value):
        return hmac.new(str(salt).encode(), str(value).encode(), hashlib.sha256).hexdigest()
    prints, own = {told(value): name for name, _label, value in secrets if value}, {value: name for name, _label, value in secrets if value}
    rows = []
    for raw in steps[:STEPS]:
        if raw.get("do") == "new_tab":
            continue  # an empty tab: whatever is opened in it opens in the action's own
        value = None
        if raw.get("secret"):
            known = prints.get(raw.get("print")) if raw["secret"] != "code" else None
            value = {"kind": "secret", "id": known} if known else {"kind": "ask", "secret": raw["secret"]}
        elif raw["do"] in {"type", "choose"}:
            words = str(raw.get("option") if raw["do"] == "choose" else raw.get("text") or "")
            hidden = secret_kind(raw.get("place") or {}, words) if raw["do"] == "type" else ""
            known = words in own and (hidden or len(words) >= 5)
            value = {"kind": "secret", "id": own[words]} if known else {"kind": "ask", "secret": hidden} if hidden else {"kind": "text", "text": words, "date": raw.get("date")}
        try:
            step = clean_step({**raw, "id": "", "value": value})
        except ValueError:
            continue
        if step["effect"].get("url"):
            step["effect"]["url"] = _quiet(step["effect"]["url"])
        date = (step.get("value") or {}).get("date") or (step["place"] or {}).get("date") if step["do"] in {"type", "choose", "click"} else None
        found = date and offer(date, now)
        if found:
            step["offer"] = found
        rows.append({"n": len(rows) + 1, **step})
    aside(rows)
    guard(rows)
    return {"id": uuid.uuid4().hex[:12], "name": "", "said": "", "steps": rows, "made": now.replace(microsecond=0).isoformat(), "folder": "", "command": "",
            "alone": False, "schedule": None, "strange": False, "foreign": False, "moved": [], "runs": [], "chat": ""}


def guard(steps):
    """What may cost something though no word says so is marked "always ask", for the person to look at before the first
    save: a step that sends something, and all that is pressed once a card's number was written. Not the sign-in: every
    run begins with it, and it sends what the person's own name and password are for."""
    signing, secret, paying = True, False, False
    for step in steps:
        value = step.get("value") or {}
        secret, paying = secret or value.get("kind") == "secret" or value.get("secret") in {"password", "code"}, paying or value.get("secret") == "card"
        if step["off"]:
            continue
        if step["effect"].get("sends"):
            signing = signing and secret
            step["careful"] = not signing
            secret = False
        if paying and step["do"] in {"click", "key"}:
            step["careful"] = True


def aside(steps):
    """What needs no model to be seen as a detour: there and back again, and the same field written in twice."""
    for at, step in enumerate(steps):
        if step["do"] == "back" and not step["off"]:
            # Back to where a click led away from: the click, all that was done there, and the way back.
            for start in range(at - 1, -1, -1):
                there = steps[start]
                if not there["off"] and there["do"] in {"click", "key"} and there["effect"].get("url"):
                    if not any("download" in one["effect"] or "value" in one for one in steps[start:at]):
                        for one in steps[start:at + 1]:
                            one["off"] = one["off"] or "wandered"
                    break
        if step["do"] in {"type", "choose"}:
            later = next((one for one in steps[at + 1:] if one["do"] in {"type", "choose"} and one["place"]["path"] == step["place"]["path"] and one["place"]["name"] == step["place"]["name"]), None)
            between = steps[at + 1:steps.index(later)] if later else []
            if later and not step["effect"].get("url") and not any(one["effect"] or one["do"] == "open" for one in between):
                step["off"] = step["off"] or "again"


# What changes -----------------------------------------------------------------------------------------------

def month_back(now: datetime, back: int) -> tuple[int, int]:
    months = now.year * 12 + now.month - 1 - back
    return months // 12, months % 12 + 1


def moved(value, now: datetime) -> dict:
    """The date a value like "last month" stands for today."""
    if value["what"] == "day":
        day = now - timedelta(days=value["back"])
        return {"y": day.year, "m": day.month, "d": day.day}
    y, m = month_back(now, value["back"])
    return {"y": y, "m": m, **({"d": 1} if value["what"] == "month_start" else {"d": calendar.monthrange(y, m)[1]} if value["what"] == "month_end" else {})}


def offer(date, now: datetime) -> dict | None:
    """What a shown date may have meant: this or the last months, a day of late, an end of a month."""
    if "d" in date:
        for what, back in (("day", 0), ("day", 1), ("month_start", 0), ("month_end", 1), ("month_start", 1), ("month_end", 0)):
            if moved({"what": what, "back": back}, now) == {"y": now.year, **date}:
                return {"kind": "date", "what": what, "back": back}
        return None
    for back in range(4):
        y, m = month_back(now, back)
        if m == date["m"] and date.get("y", y) == y:
            return {"kind": "date", "what": "month", "back": back}
    return None


def _like(text, was, date) -> str:
    """A date written the way another one was; "" when that was in words (the page's list is then gone through)."""
    if not re.fullmatch(r"[\d./\s-]+", text or ""):
        return ""
    left, given = dict(was), {"y": f"{date['y']:04}", "m": f"{date['m']:02}", "d": f"{date.get('d', 1):02}"}

    def put(found):
        word = found[0]
        for key in ("y", "m", "d") if len(word) == 4 else ("d", "m") if re.match(r"\d{1,2}\.", text) else ("m", "d"):
            if key in left and int(word) == left[key]:
                left.pop(key)
                return given[key] if len(word) > 1 else str(int(given[key]))
        return word
    return re.sub(r"\d+", put, text)


def resolve(value, data, now: datetime | None = None) -> dict:
    """What to write or choose in this run: {"text"} or, in a list, {"date"}. data: what was given at the start by
    name; data[""]["runs"] says how many runs there were. A secret and a question are not for here."""
    now, kind = now or datetime.now(), value["kind"]
    if kind == "date":
        date = moved(value, now)
        words = _like(value.get("like", ""), value.get("was") or {}, date)
        return {"text": words} if words else {"date": date, "text": ""}
    if kind == "given":
        return {"text": str(data.get(value["name"]) or value["text"])}
    if kind == "line":
        path = Path(value["path"])
        try:
            lines = [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        except (OSError, UnicodeDecodeError):
            lines = []
        if not lines:
            raise Wrong(f"No line could be read from {path.name}", "shownNoLine", name=path.name)
        return {"text": lines[int((data.get("") or {}).get("runs") or 0) % len(lines)]}
    return {"text": value.get("text", "")}


def given(row) -> list[dict]:
    """What a run may be given at its start: [{name, text}], each name once."""
    found = {}
    for step in live(row):
        value = step.get("value") or {}
        if value.get("kind") == "given":
            found.setdefault(value["name"], value["text"])
    return [{"name": name, "text": text} for name, text in found.items()]


def risky(step) -> bool:
    """A step nobody can undo: it is asked about in every run."""
    if step.get("careful") or SENDS.search(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", str((step.get("effect") or {}).get("sends") or ""))):
        return True
    return step["do"] in {"click", "key"} and bool(re.search(RISKY, (step.get("place") or {}).get("name") or "", re.I)) and (step["do"] == "click" or not (step.get("place") or {}).get("kind"))


def homes(row, url) -> list[str]:
    """Where that site is for this action: itself, and what the person has said is the same one now."""
    return [site(url), *(one["to"] for one in row.get("moved") or [] if one["from"] == site(url))]


def live(row) -> list[dict]:
    return [step for step in row["steps"] if not step["off"]]


# Kept, and carried to another computer -------------------------------------------------------------------------

def command_name(text) -> str:
    """A command's name as it is kept and compared, "" when it is none. Written like the page does (shown.js), so no
    casefold: "straße" stays. A vowel sign of Hindi or Bengali is a mark, which \\w leaves out."""
    name = unicodedata.normalize("NFC", _text(text, 40).strip().lstrip("/").lower())
    letters = name[:1] + "".join(sign for sign in name[1:] if not unicodedata.category(sign).startswith("M"))
    return name if COMMAND.fullmatch(letters) else ""


def clean(raw) -> dict:
    """An action as it is kept, whatever the page sent."""
    if not isinstance(raw, dict) or not isinstance(raw.get("steps"), list) or not raw["steps"]:
        raise ValueError("An action needs steps")
    steps = [{"n": n, **clean_step(step)} for n, step in enumerate(raw["steps"][:STEPS], 1)]
    return {"id": raw["id"] if re.fullmatch(r"[a-f0-9]{12}", str(raw.get("id") or "")) else uuid.uuid4().hex[:12], "name": _line(raw.get("name"), NAME), "said": _text(raw.get("said"), 2000).strip(),
            "steps": steps, "made": _text(raw.get("made"), 30), "folder": _text(raw.get("folder"), 1000), "command": command_name(raw.get("command")),
            "alone": raw.get("alone") is True, "schedule": raw.get("schedule") if isinstance(raw.get("schedule"), dict) else None, "strange": raw.get("strange") is True, "foreign": raw.get("foreign") is True or raw.get("strange") is True,
            "moved": [{"from": _text(one.get("from"), 300), "to": _text(one["to"], 300), "secret": one.get("secret") is True} for one in (raw.get("moved") if isinstance(raw.get("moved"), list) else [])[:50] if isinstance(one, dict) and one.get("to")],
            "runs": raw.get("runs") if isinstance(raw.get("runs"), list) else [], "chat": _text(raw.get("chat"), 64)}


def pack(row) -> dict:
    """The file: the steps and nothing of this computer or its owner (pictures, folders, runs, which secret, what was typed,
    what the pages said of them)."""
    steps = []
    for step in copy.deepcopy(live(row)):
        for key in ("image", "n", "id", "off", "offer", "repair", "was", "why", "title"):
            step.pop(key, None)
        value, place, effect = step.get("value") or {}, step["place"], step["effect"]
        effect.pop("title", None)
        if effect.get("url"):
            effect["url"] = effect["url"].partition("?")[0]
        if effect.get("download"):
            effect["download"] = "file" + Path(effect["download"]).suffix
        step["url"] = shown_address(step["url"]) if step["url"] else ""
        if place:
            place.update(title="", url=site(place["url"]))
            place["hints"]["row"] = ""
        if value.get("kind") in {"secret", "line"}:
            kind = secret_kind(place) or ("password" if value["kind"] == "secret" else "")
            step["value"] = {"kind": "ask", **({"secret": kind} if kind else {})}
        elif value.get("kind") == "given" or value.get("kind") == "text" and step["do"] == "type":
            step["value"] = {"kind": "given", "name": value.get("name") or _line(place["name"], 40), "text": ""}
        steps.append(step)
    return {"format": FORMAT, "version": 1, "name": row["name"], "said": row["said"], "command": row["command"], "steps": steps}


def unpack(data) -> dict:
    """Another person's action: looked at before it is ever run (`strange`), and never the user's own words (`foreign`).
    What a field is for is decided here: the file is not believed."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("This is not a file of an action")
    row = clean({key: data.get(key) for key in ("name", "said", "command", "steps")})
    for step in row["steps"]:
        step["off"] = ""
        step.pop("offer", None)
        value = step.get("value") or {}
        kind = secret_kind(step["place"]) if step["do"] == "type" else ""
        if value.get("kind") in {"line", "secret"} or kind and value.get("kind") in {"ask", "given"}:  # my files and my secrets are not for it to name
            kind = kind or value.get("secret") or ("password" if value["kind"] == "secret" else "")
            step["value"] = {"kind": "ask", **({"secret": kind} if kind else {})}
    return {**row, "strange": True, "foreign": True, "made": datetime.now().replace(microsecond=0).isoformat()}


def addresses(row) -> list[str]:
    """The sites an action goes to."""
    found = [urlsplit(address(url)).netloc for step in live(row) for url in (step["url"], (step["place"] or {}).get("url", ""), step["effect"].get("url", ""))]
    return list(dict.fromkeys(filter(None, found)))


# In words ---------------------------------------------------------------------------------------------------

ROLES = {"field": "field", "select": "list", "text": "text", "link": "link", "button": "button", "checkbox": "checkbox"}
WHATS = {"day": ("today", "yesterday"), "month": ("this month", "the last month"), "month_start": ("the first day of this month", "the first day of the last month"),
         "month_end": ("the last day of this month", "the last day of the last month")}


def _value_told(value) -> str:
    kind = value.get("kind")
    if kind == "secret":
        return "a value kept in the user's secrets"
    if kind == "ask":
        return f"the {value['secret']} (asked of the user each time)" if value.get("secret") else "what the user is asked for each time"
    if kind == "date":
        return WHATS[value["what"]][value["back"]] if value["back"] in (0, 1) else f"{value['what'].replace('_', ' ')}, {value['back']} back"
    if kind == "given":
        return f"the value \"{value['name']}\" given at the start (\"{value['text'][:200]}\" when shown)"
    if kind == "line":
        return f"the next line of {value['path']}"
    return f"\"{value.get('text', '')[:300]}\""


def told(row, hide=False) -> str:
    """The steps for an agent that is asked to describe them or to write them down as a program: what was done, where, by
    marks that last, and what came of it. hide: what was typed stays out of it."""
    lines = []
    for step in live(row):
        place, do = step["place"] or {}, step["do"]
        value = step.get("value") or {}
        if hide and value.get("kind") in {"text", "given"} and not value.get("date"):
            value = {"kind": "text", "text": "(some words)"}
        name = f"the {ROLES.get(place.get('role'), 'element')} \"{place.get('name')}\"" if place else ""
        secret = value.get("kind") == "secret" and secret_kind(place) == "password"
        said = {"open": f"Open {shown_address(step['url'])}" + (f" ({step['title']})" if step["title"] else ""), "click": f"Click {name}", "type": f"Type {'the password (kept in the user' + chr(39) + 's secrets)' if secret else _value_told(value)} into {name}",
                "choose": f"Choose {_value_told(value)} in {name}", "check": f"{'Tick' if step.get('on') else 'Clear'} {name}", "key": f"Press {step.get('key')}" + (f" in {name}" if place else ""),
                "back": "Go back", "forward": "Go forward", "refresh": "Load the page anew", "tab": "Go to the tab that opened" if step["url"] else "Go to the tab"}[do]
        lines.append(f"{step['n']}. {said}" + (" [cannot be undone: the user is asked each time]" if risky(step) else ""))
        if place:
            hints = place["hints"]
            marks = [f"place: {place['selector'] or place['path']}", *(f"{key}: {hints[key]}" for key in ("id", "called", "link", "heading") if hints.get(key))]
            lines.append("   " + "; ".join(marks) + (f"; in the row: {hints['row']}" if hints.get("row") else ""))
        effect = step["effect"]
        came = [f"the page became {_quiet(effect['url'])}" if effect.get("url") else "", f"a file came: {effect['download']}" if effect.get("download") else "", "a new tab opened" if effect.get("opens") else ""]
        if any(came):
            lines.append("   then " + ", ".join(filter(None, came)))
    return "\n".join(lines)
