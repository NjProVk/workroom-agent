"""Takes the keys, tokens, passwords, cookies and logins out of a text that is to be kept or shown: a line of a
program's journal, the words and the evidence of a finding, a report.

A value is a secret by the name it is given to, however that is written: a header, a cookie, a field of a form, of
JSON or of XML, a setting, an option of curl, "password: ..." in a sentence. The well-known kinds of keys are
secrets wherever they stand. What is round them stays, and so does what only looks alike: a sentence ("Missing
authorization: any user reads the orders of others"), a stand-in ($TOKEN), and an attack (password=' OR '1'='1),
which is what a report is about.

A text is gone through once, name by name, and nothing looks far ahead: what a site answers may be anything at all.
"""
from __future__ import annotations

import re

from sim_gui.engine.secret_mask import FORMATS

HIDDEN = "***"
# What the name of a secret has in it, and the short names that are secrets only as a word of their own.
WORDS = (r"token|secret|passw(?:or)?d|passwort|kennwort|passphrase|passcode|(?:api|access|private|account|shared|signing|encryption|master|client|app)[_-]?key|session|sessid|signature|credential|cookie|"
         r"пароль|contraseña|senha|hasło|密码|口令|비밀번호|암호|(?<![^\W_])(?:otp|pin|pwd|pass|sid|jwt|[cx]srf)(?![^\W_])")
SPACED = ("mot de passe", "mật khẩu", "كلمة المرور", "पासवर्ड", "পাসওয়ার্ড", "پاس ورڈ")  # not one run of letters
SECRET = re.compile(rf"(?i){WORDS}|^x-auth|(?<![^\W_])authorization$|{'|'.join(SPACED)}")
FIELD = re.compile(rf"(?i){SECRET.pattern[4:]}|^(?:auth|key|sig|code)$")
HEADER = re.compile(r"(?i)(?:proxy-)?authorization|(?:set-)?cookie")
# "password": 1234 is a secret, "tokens": 1234 is a count.
COUNTED = re.compile(r"(?i)(?:token|session|cookie|secret|password|credential)s(?![^\W_])|timeout|expir|limit|count|length|size|max|ttl|left|used")
PASSWORD = re.compile(rf"(?i)passw|passphrase|passcode|kennwort|пароль|contraseña|senha|hasło|密码|口令|비밀번호|암호|{'|'.join(SPACED)}|(?<![^\W_])(?:otp|pin|pwd)(?![^\W_])")

MARK = r"\\{0,8}[\"'`]"  # a quotation mark, with what a text inside JSON puts before it
CUT = r"\\{1,8}[nr]"  # the end of a line, as a text inside JSON has it
COLON = r"[:：](?:\*\*(?=[ \t]))?"  # **Password:** in Markdown
GIVEN = rf"(?:{MARK}|\*\*)?\s{{0,9}}(?::=|=>|={{1,3}}|{COLON})\s{{0,9}}"  # "password": as JSON has it, and as code does
STRING = rf"(?P<open>{MARK})(?P<value>(?:(?!(?<!\\)(?P=open))[^\r\n])*+)"  # to the mark that closes it, or the end of a line that was cut
# A name and what makes it one: a colon or an equals sign after it.
NAMES = re.compile(rf"(?i)(?<![\w.-])[\w.-]++(?=(?:{MARK}|\*\*)?\s{{0,9}}[:=：]|%3D)")
IN_WORDS = re.compile(rf"(?i)(?<!\w)(?:{'|'.join(SPACED)})(?=\s{{0,3}}[:：=])")
QUOTED = re.compile(GIVEN + STRING)
HELD = re.compile(rf"{GIVEN}(?P<value>\[[^\[\]]*+|\{{[^{{}}]*+)")  # "tokens": ["...", "..."], "session": {"id": "..."}
IN_LIST = re.compile(STRING + r"(?P=open)?")
IN_OBJECT = re.compile(rf"(?i)\b(?:value|id|key|hash)(?:{MARK})?\s{{0,9}}(?:=>|:)\s{{0,9}}{STRING}")
NUMBER = re.compile(rf"(?P<open>{MARK})\s{{0,9}}:\s{{0,9}}(?P<value>\d{{3,}}+)(?![.\w])")
SIGN = re.compile(rf"(?:\*\*)?\s{{0,3}}(?:=|{COLON})[ \t]{{0,9}}")
WHOLE = re.compile(rf"(?i)(?:digest|oauth|hawk|aws4-)[^\r\n]*+|(?:=\\{{0,8}}\"[^\"\r\n]*\"|(?!{MARK}|{CUT})[^\r\n])*+")  # a header's value: a line, or as far as a quotation mark
ASSIGNED = re.compile(r"=(?P<value>[^\s&#\"'`<>\\;|]++)")
ENCODED = re.compile(r"(?i)%3D(?P<value>(?:%(?!2[036])[0-9a-f]{2}|[^\s&#\"'`<>\\;|%])++)")
SAID = re.compile(rf"(?:`|\*\*)?(?:\s{{0,3}}{COLON}[ \t]{{0,9}}|[ \t]{{1,3}}=[ \t]{{1,3}})(?P<value>[^\s\"'`<>,;|\\，。；、]++)")
LAST = re.compile(rf"[.,;:!?)\]}}]{{0,3}}(?:{MARK}|[ \t]{{0,20}}(?:{CUT}|[\r\n]|\Z))")  # nothing more on the line, or in the quotes

STANDS_IN = re.compile(r"(?i)\*+|x{3,}|\.{3}|…|<[^<>]*>|\[[^\[\]]*\]|\{+[^{}]*\}+|\$\w+|\$\{[^{}]*\}|%\w+%|your\S*|"
                       r"null|none|nil|undefined|true|false|yes|no|(?:in)?valid|missing|absent|empty|required|optional|unused|expired|redacted|hidden|"
                       r"never|always|static|constant|predictable|guessable|reused|leaked|exposed|visible|weak|short|unchanged|default")
ATTACK = re.compile(r"(?i)['\"`]\s{0,9}(?:(?:or|and|union|having)\b|;|--|#|/\*|\|\||\)|\+)|<\w|\$\{|\{\{|\.\./|%27|%3c")
BROKEN_OUT = re.compile(r"(?i)\s{0,9}(?:(?:or|and|union|having)\b\s|;\s?\w+\s|\|\||\)|(?:--|#)\s?$)")  # password=' OR ...: no quotation, its mark is the attack
MACHINES = re.compile(r"[_-]|[a-z][A-Z]")  # csrf_token, X-Api-Key, sessionId: names no sentence has
CODE = re.compile(r"(?i)https?://|/|[a-z_$][\w.$]*[(\[]|[a-z_$]+(?:\??\.[a-z_$]+)+;?$")  # an address, a path, a call, a field of something
CODE_WORDS = re.compile(r"[{}()\[\]<>]|^/|^https?://|^(?:GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS)\s")  # the token: `POST /login`
CHOICE = re.compile(rf"\?\s{{0,3}}{MARK}\Z")  # signed_in ? "session" : "guest"
LISTED = re.compile(r"(?i)(?:digest|oauth|hawk|hmac\S{0,40}|aws4-\S{1,40}|signature)\s+(?=[^=\r\n]{1,80}=)")
SCHEME = re.compile(r"(?i)(?:bearer|basic|token|api-?key|jwt|negotiate|ntlm|key)[ \t]+(?=\S)")
OF_IT = re.compile(r"(?i)(?:auth(?:entication|ori[sz]ation)?|tokens?|schemes?|headers?|keys?|only|credentials?)[.,;:!?]?")
PAIR = re.compile(r"(?<![^\s;,])(?P<name>[^\s;,=]++)\s?=\s?(?P<open>\\{0,8}\")?(?P<value>(?(open)[^\"\\\r\n]*|(?:<[^<>\r\n]*>|[^\s;]+)))")
ATTRIBUTES = {"path", "domain", "expires", "max-age", "samesite", "priority", "version", "comment"}


def sound(text: str) -> str:
    """The text as a file can hold it: the halves of a sign put together, a half alone replaced."""
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def spared(value: str) -> bool:
    """A stand-in for a secret, or an attack: what a report is about."""
    return STANDS_IN.fullmatch(value.strip()) is not None or ATTACK.search(value) is not None


def plain(word: str) -> bool:
    """A word of a sentence, not a key: letters of one case, and not many."""
    word = word.strip(".,:;!?()[]«»“”'’")
    return len(word) < 16 and not re.search(r"[\d_=+/~@#$%^&*|\\]", word) and (word[1:] == word[1:].lower() or word == word.upper())


# What is left of a value ------------------------------------------------------------------------------------------
def cookies(text: str) -> str | None:
    """a=1; b=2; Path=/ without the values of its cookies; None: there are none in it."""
    found = []

    def hide(match):
        if match["name"].casefold() in ATTRIBUTES:
            return match.group(0)
        found.append(match)
        value = match["value"]
        return match.group(0) if not value or spared(value) else match.group(0)[:-len(value)] + HIDDEN + ("," if value.endswith(",") else "")
    told = PAIR.sub(hide, text)
    return told if found else None


def authorization(text: str) -> str | None:
    """Bearer ***, with what stands after it in the sentence; None: it is no such header's value."""
    listed = LISTED.match(text)
    if listed:
        return listed.group(0) + HIDDEN
    scheme = SCHEME.match(text)
    if scheme:
        rest = text[scheme.end():]
        word = re.match(r"<[^<>]*>|\S*", rest).group(0)
        if spared(word):
            return text
        # "Basic authentication", "token is not checked": a sentence, if there is more of it or the word says so.
        return None if plain(word) and (rest[len(word):].strip() or OF_IT.fullmatch(word)) else scheme.group(0) + HIDDEN + rest[len(word):]
    word = text.strip()
    if not word or re.search(r"\s", word) or plain(word):
        return None
    return text if spared(word) else HIDDEN


def in_words(name: str, text: str) -> str:
    """What stands after a header's name in any text: it may be the header, and it may be a sentence."""
    told = cookies(text) if "cookie" in name.casefold() else authorization(text)
    return text if told is None else told


def of_a_name(name: str, text: str) -> str:
    """A value that was surely given to the name of a secret."""
    if not text.strip() or spared(text) or (text.strip().isdigit() and COUNTED.search(name)):
        return text
    told = cookies(text) if "cookie" in name.casefold() else authorization(text) if "authorization" in name.casefold() else None
    return HIDDEN if told is None else told


def assigned(name: str, text: str) -> str:
    """name=value: what ends a sentence is not the value's."""
    value = text.rstrip(".,:!?)]}") or text
    return text if re.fullmatch(r"(?i)[a-z_$][\w.$]*[(\[]", text) else of_a_name(name, value) + text[len(value):]


def among(name: str, text: str) -> str:
    """One string of a list, or of a call, with the name of a secret: a key has digits in it, a word of code has none."""
    return of_a_name(name, text) if re.search(r"\d", text) or len(text) >= 32 else text


def said(name: str, text: str, last: bool, code: bool) -> str:
    """name: value, in a setting, in a header or in a sentence: a key, or one more word. last: nothing comes after it.
    code: it is name = value, and a word may be a name itself."""
    bare = text.rstrip(".,:!?)]}")
    if name.casefold() == "pass" and not re.search(r"[^\W\d_].*\d|\d.*[^\W\d_]", bare):
        return text  # checks pass: 12/15
    if not bare or spared(bare) or CODE.match(text) or plain(bare) and (code or not MACHINES.search(name)) or bare.isdigit() and COUNTED.search(name):
        return text
    letters, digits, password = re.search(r"[^\W\d_]", bare), sum(sign.isdigit() for sign in bare), PASSWORD.search(name)
    if last:
        secret = password or MACHINES.search(name) or len(bare) >= 4
    else:
        secret = letters and (digits and len(bare) >= 5 if password else digits >= 3 and len(bare) >= 12)
    return HIDDEN + text[len(bare):] if secret else text


# Where the values stand ---------------------------------------------------------------------------------------------
def given(text: str, start: int, end: int) -> tuple[int, int, str] | None:
    """What is given to the name of a secret that stands there: (its place, and what is left of it)."""
    before = text[max(0, start - 9):start]
    # %3Ftoken, \ntoken: an encoding has glued something to the name.
    glued = 2 if before.endswith("%") else 1 if before.endswith("\\") and text[start] in "nrt" else 0
    name = text[start + glued:end]
    if not SECRET.search(name) or CHOICE.search(text[max(0, start - 14):start]):
        return None
    header = HEADER.fullmatch(name)
    match = QUOTED.match(text, end)
    if match:
        value = match["value"]
        if text[match.start("open") - 1] == "=" and BROKEN_OUT.match(value) or match["open"] == "`" and not header and CODE_WORDS.search(value):
            return None
        return (*match.span("value"), (in_words if header else of_a_name)(name, value))
    match = HELD.match(text, end)
    if match:
        held = match["value"]
        return (*match.span("value"), names_in(replaced(IN_OBJECT, lambda one: of_a_name(name, one["value"]), held) if "{" in held else replaced(IN_LIST, lambda one: among(name, one["value"]), held)))
    match = NUMBER.match(text, end)
    if match:
        return None if COUNTED.search(name) else (*match.span("value"), match["open"] + HIDDEN + match["open"])
    sign = SIGN.match(text, end)
    if sign and (header or SCHEME.match(text, sign.end())):
        mark = re.search(rf"{MARK}\Z", before)
        rest = re.compile(rf"(?:(?!(?<!\\){re.escape(mark.group(0))}|{CUT})[^\r\n])*+") if mark else WHOLE  # -H "Cookie: ...": as far as the mark it began with
        match = rest.match(text, sign.end())
        return (*match.span(), in_words(name if header else "authorization", match.group(0)))
    match = ASSIGNED.match(text, end) or ENCODED.match(text, end)
    if match:
        return (*match.span("value"), assigned(name, match["value"]))
    match = SAID.match(text, end)
    if match and (glued or not before.endswith(("/", "\\"))):  # /etc/passwd: is a file
        return (*match.span("value"), said(name, match["value"], LAST.match(text, match.end()) is not None, "=" in text[end:match.start("value")]))
    return None


NAME = rf"(?<![\w.-])(?=[\w.-]*?(?:{WORDS}|authorization))[\w.-]++"
# <password>...</password>; name="password" value="...", in either order, as a form or JSON has it; a part of a form that
# carries files; ?key=...
ELSEWHERE = [re.compile(pattern) for pattern in (
    rf"(?i)<(?P<name>(?:[\w-]{{1,40}}:)?{NAME})(?:\s[^<>]{{0,300}})?>(?P<value>[^<]+)(?=</(?P=name)>)",
    rf"(?i)\bname(?:{MARK})?\s{{0,9}}[:=]\s{{0,9}}(?:{MARK})?(?P<name>{NAME})(?:{MARK})?[^<>{{}}]{{0,300}}?\bvalue(?:{MARK})?\s{{0,9}}[:=]\s{{0,9}}{MARK}(?P<value>[^\"'`<>\\\r\n]++)",
    rf"(?i)\bvalue(?:{MARK})?\s{{0,9}}[:=]\s{{0,9}}{MARK}(?P<value>[^\"'`<>\\\r\n]++){MARK}[^<>{{}}]{{0,300}}?\bname(?:{MARK})?\s{{0,9}}[:=]\s{{0,9}}(?:{MARK})?(?P<name>{NAME})",
    rf"(?i)\bname=(?:{MARK})?(?P<name>{NAME})(?:{MARK})?(?:(?:\r?\n|\\r\\n|\\n)[\w-]{{1,60}}:(?:(?!{CUT})[^\r\n]){{0,300}}){{0,5}}(?:(?:\r?\n){{2}}|(?:\\r\\n|\\n){{2}})(?P<value>(?:(?!{CUT})[^\r\n])++)",
    r"(?i)(?<=[?&;])(?P<name>key|sig|auth|code)=(?P<value>[^\s&#\"'`<>\\;|]++)")]
CALL = re.compile(rf"(?i)\w\(\s{{0,9}}{MARK}(?P<name>{NAME}){MARK}\s{{0,9}},\s{{0,9}}{STRING}")
COOKIES = re.compile(r"(?<!\S)(?:-b|--cookie)[\s=]{1,9}(?P<value>\\{0,8}\"[^\"\r\n]*+\"|\\{0,8}'[^'\r\n]*+'|[^\s\"']++)")
LONG = re.compile(rf"(?i)(?<!\S)(?=-)(?P<name>{NAME})\s{{1,3}}(?P<value>\"[^\"\r\n]*+\"|'[^'\r\n]*+'|[^\s\"'-][^\s\"']*+)")  # --password ...
LOGIN = re.compile(rf"(?<!\S)(?:-u|-U|--user|--proxy-user)[\s=]{{1,9}}(?:{MARK})?[^\s\"'`:/\\]{{1,200}}:(?!//)(?P<value>[^\s\"'`\\]++)")


def option(match) -> str:
    """What an option is given, in quotation marks or without. curl -b "a=1" is pairs; a name alone is a file with cookies."""
    value = match["value"]
    mark = re.match(rf"{MARK}|", value).group(0)
    inner = value[len(mark):len(value) - len(mark)] if mark else value
    return mark + ((cookies(inner) or inner) if match.re is COOKIES else of_a_name(match["name"], inner)) + mark


def replaced(pattern, told, text) -> str:
    """The text with the values the pattern finds told anew."""
    return pattern.sub(lambda match: match.group(0)[:match.start("value") - match.start()] + told(match) + match.group(0)[match.end("value") - match.start():], text)


def names_in(text: str) -> str:
    """The text without what is given to the names of secrets in it."""
    lower = text.lower()
    for names in [NAMES] + [IN_WORDS] * any(name in lower for name in SPACED):
        pieces, done = [], 0
        for match in names.finditer(text):
            found = given(text, *match.span()) if match.start() >= done else None
            if found:
                pieces += [text[done:found[0]], found[2]]
                done = found[1]
        text = "".join([*pieces, text[done:]])
    return text


def masked(text) -> str:
    """The text without the secrets it may hold."""
    text = str(text if text is not None else "")
    for pattern, group in FORMATS:
        text = pattern.sub(lambda match: match.group(0)[:match.start(group) - match.start()] + HIDDEN + match.group(0)[match.end(group) - match.start():], text)
    for pattern in ELSEWHERE:
        text = replaced(pattern, lambda match: of_a_name(match["name"], match["value"]), text)
    text = replaced(LONG, option, replaced(CALL, lambda match: among(match["name"], match["value"]), text))
    if "curl" in text:
        text = replaced(LOGIN, lambda match: match["value"] if spared(match["value"]) else HIDDEN, replaced(COOKIES, option, text))
    return names_in(text)


def quiet_value(name, value):
    """A value and its name, as a recording of requests keeps them apart: the value without its secrets."""
    if not FIELD.search(str(name)):
        return masked(value) if isinstance(value, str) else value
    if isinstance(value, bool) or value is None or not isinstance(value, (str, int, float)):
        return value
    told = of_a_name(str(name), str(value))
    return value if told == str(value) else told
