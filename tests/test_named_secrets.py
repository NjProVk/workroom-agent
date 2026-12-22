"""The user's own secrets: where a value is hidden and where the same letters are something else.

Each row is a text as it stands in a file, with {l} and {p} where the model must see a placeholder
and L_ and P_ where the same letters must stay. Every hidden text must come back byte for byte."""
import base64
import json
import time

import pytest

from sim_gui.services import named_secrets
from sim_gui.services.named_secrets import NamedSecrets, Secret

LOGIN, WORD = "my_login", "my_" + "password"
L, P = "[[SECRET:login]]", "[[SECRET:user_password]]"
MINE = NamedSecrets([Secret("login", LOGIN, "login"), Secret("user_password", WORD, "password")])
CUPCAKE = NamedSecrets([Secret("sweet", "cupcake_now", "password")])
C = "[[SECRET:sweet]]"


def seen(text, path="", secrets=MINE):
    result, _counts = secrets.hide(text, path)
    assert secrets.back(result) == text, "what was hidden must come back as it was"
    return result


ROWS = [
    # The user's own examples.
    ("app.py", 'login(lg="{l}", pwd="{p}")'),
    ("app.py", 'login("{l}", "{p}")'),
    ("app.py", "connect(user='{l}', password='{p}', timeout=5)"),
    ("app.py", 'Client(auth=("{l}", "{p}"))'),
    ("app.py", 'rows = ["{l}", "{p}"]'),
    ("config.json", '{{"user": "{l}", "pass": "{p}"}}'),
    ("config.yml", "user: {l}\npass: {p}\n"),
    ("config.toml", 'user = "{l}"\npass = "{p}"\n'),
    ("config.xml", "<user>{l}</user><password>{p}</password>"),
    (".env", "creds = {l}:{p}"),
    ("", "postgres://{l}:{p}@db.example.test/shop"),
    ("", "{l}:{p}@host"),
    ("app.py", 'url = f"{{base}}?u={l}&p={p}"'),
    ("run.sh", "mysql -u {l} -p{p} shop"),
    ("run.sh", "tool --password={p}"),
    ("run.sh", 'export PASS={p}; run "$PASS"'),
    ("app.py", 'login(\n    lg="{l}",  # who\n    pwd="{p}",  # and how\n)'),
    ("app.py", 'text = "{{\\"user\\": \\"{l}\\", \\"pass\\": \\"{p}\\"}}"'),
    ("app.py", "pwd = P_"),
    (".env", "pwd = {p}"),
    ("app.ini", "pwd = {p}"),
    ("app.py", "P__hash = get_P_()\nx = 'not P__at_all'"),
    ("app.py", 'print("L_ page")\nclass L_:\n    pass'),
    ("app.py", 'os.system("mysql -u {l} -p{p} shop")'),
    ("app.py", 'run(["mysql", "-u", "{l}", "-p{p}", "shop"])'),
    ("app.js", "exec(`mysql -u {l} -p{p} shop`);"),
    # Other languages.
    ("app.js", "const c = new Client({{ user: '{l}', password: '{p}' }});"),
    ("app.ts", 'const pwd: string = "{p}";\nconst login: string = `{l}`;'),
    ("App.java", 'props.setProperty("user", "{l}"); props.setProperty("password", "{p}");'),
    ("App.java", 'conn.setUsername("{l}");\nconn.setPassword("{p}");'),
    ("App.cs", 'var s = "Server=db;User Id={l};Password={p};";'),
    ("App.cs", 'new NetworkCredential("{l}", @"{p}")'),
    ("main.go", 'var user string = "{l}"\nreq.SetBasicAuth("{l}", "{p}")'),
    ("db.php", "$cfg = ['user' => '{l}', 'password' => '{p}'];\ndefine('DB_USER', '{l}');"),
    ("db.rb", 'connect(:username => "{l}", :password => "{p}")'),
    ("main.rs", 'let user: &str = "{l}";\nlet pwd = String::from("{p}");'),
    ("run.ps1", '$password = "{p}"\nConnect-Thing -User {l} -Password {p}'),
    ("setup.sql", "CREATE USER '{l}'@'localhost' IDENTIFIED BY '{p}';"),
    ("setup.sql", "alter user {l} with password '{p}';"),
    ("compose.yml", "environment:\n  - DB_USER={l}\n  - DB_PASSWORD={p}\n"),
    ("k8s.yml", "- name: DB_USER\n  value: {l}\n- name: DB_PASSWORD\n  value: {p}\n"),
    ("web.config", '<add key="DbUser" value="{l}"/><add key="DbPassword" value="{p}"/>'),
    ("page.html", '<input name="login" value="{l}"><input name="password" value="{p}">'),
    ("app.py", 'os.environ["DB_PASSWORD"] = "{p}"\nuser = os.getenv("DB_USER", "{l}")'),
    ("app.py", 'def f(user: str = "{l}", pwd: str = "{p}"): ...'),
    ("app.py", 'if user == "{l}" and pwd == "{p}":\n    pass'),
    ("app.py", "x = 1  # the password is {p}"),
    # A page's field, by its selector.
    ("app.js", "await page.type('input[name=lg]', '{l}');"),
    ("app.js", "await page.fill('[name=\"lg\"]', '{l}'); await page.fill('#username', '{l}');"),
    ("app.py", "page.locator('#login').fill('{l}')\npage.get_by_label(\"User name\").fill(\"{l}\")"),
    ("app.py", 'driver.find_element(By.NAME, "user").send_keys("{l}")'),
    ("app.js", "await page.type('input[name=title]', 'L_');"),
    # What commands print, prose, tables.
    ("", "curl -u {l}:{p} https://example.test"),
    ("", "ssh {l}@db.example.test"),
    ("", "| login | {l} |\n| password | {p} |"),
    ("", "Log in as {l} with the password {p}."),
    ("", "connecting to {l}:{p}@db:5432\n\x1b[31m{p}\x1b[0m"),
    ("", "+DB_PASSWORD={p}\n-{p}\n"),
    ("", "     3\tDB_PASSWORD={p}\n     4\tDB_USER={l}\n"),
    # The same letters, something else.
    ("app.py", "from P_ import x\nself.P_ = P_\nP_.run()"),
    ("app.py", "def P_():\n    return P_"),
    ("app.js", "const P_ = require('x');\nfunction P_() {{}}"),
    ("run.sh", 'echo "$P_ ${{P_}}"'),
    ("run.cmd", "echo %P_%"),
    ("config.yml", "P_: 5\nother: ${{P_}}\n"),
    (".env", "P_=5"),
    ("", "new_P_ my-P_ P_s P_-old"),
    ("", "the L_ module writes to /srv/L_/log"),
    ("", "mail to L_@example.test"),
    ("notes.md", "Open the L_ page and read it."),
]


@pytest.mark.parametrize("path, row", ROWS, ids=[f"{index:02}-{path or 'printed'}" for index, (path, _row) in enumerate(ROWS)])
def test_a_place(path, row):
    row = row.replace("P_", "\1").replace("L_", "\2")

    def fill(login, word):
        return row.format(l=login, p=word).replace("\1", WORD).replace("\2", LOGIN)
    assert seen(fill(LOGIN, WORD), path) == fill(L, P)


@pytest.mark.parametrize("text, expected", [
    ("i_want_cupcake_now_pleas", "i_want_cupcake_now_pleas"),
    ("def cupcake_now():", "def cupcake_now():"),
    ('PASSWORD = "cupcake_now"', f'PASSWORD = "{C}"'),
    ("it was cupcake_now, I think", f"it was {C}, I think"),
    ("Cupcake_Now CUPCAKE_NOW", "Cupcake_Now CUPCAKE_NOW"),
    ("cupcake_now2 cupcake_nowhere", "cupcake_now2 cupcake_nowhere"),
])
def test_the_users_cupcake(text, expected):
    assert seen(text, "", CUPCAKE) == expected


@pytest.mark.parametrize("text, hidden", [
    ("https://x.test/?q=my%5Fpassword&z=1", 1), ("https://x.test/?q=my%5fpassword", 1), (r'{"a": "my\u005fpassword"}', 1),
    ("https://x.test/?q=not%20my%5Fpassword", 1), ("q=x%5Fmy%5Fpassword", 0),
    ("Authorization: Basic " + base64.b64encode(f"{LOGIN}:{WORD}".encode()).decode(), 1),
    ("data=" + base64.b64encode(f"A=1\nDB_PASSWORD={WORD}\n".encode()).decode(), 1),
    ("data=" + base64.b64encode(f"x{WORD}_hash = 1".encode()).decode(), 0),
])
def test_written_otherwise(text, hidden):
    result = seen(text)
    assert ("[[SECRET:user_password:" in result) == bool(hidden)
    if hidden:
        assert not any(core in result for core in named_secrets.cores(WORD)) and "password" not in result.replace("user_password", "")


def test_a_value_with_signs_of_its_own():
    odd = 'pa"ss\\w/ord&1<\u00e9'
    mine = NamedSecrets([Secret("odd", odd)])
    for text in (json.dumps({"password": odd}), json.dumps({"password": odd}, ensure_ascii=False), json.dumps({"x": json.dumps({"password": odd})}),
                 "p=pa%22ss%5Cw%2Ford%261%3C%C3%A9", "<password>pa&quot;ss\\w/ord&amp;1&lt;\u00e9</password>", f"PASSWORD={odd}"):
        result = seen(text, "", mine)
        assert "/ord" not in result and "%2Ford" not in result and "[[SECRET:odd" in result, result


@pytest.mark.parametrize("value, kind, expected", [
    ("tok_9Qv2LmXr84TsBw61", "token", "random"), ("5f4dcc3b5aa765d61d8327deb882cf99", "token", "random"),
    ("3f2504e0-4f89-11d3-9a0c-0305e82c3301", "token", "random"), ("cupcake_now", "password", "whole"),
    ("correct-horse-battery-staple", "password", "whole"), ("Zebra-mint-7741-lantern", "password", "whole"),
    ("hunter2024", "password", "whole"), ("x7#Kq!", "password", "whole"), ("1234", "password", "value"), ("admin", "password", "value"),
    ("cupcake", "password", "value"), ("anna", "login", "value"), ("anna.smith_1987", "login", "value"), ("anna@example.test", "login", "whole"),
])
def test_how_unusual_a_value_is(value, kind, expected):
    assert named_secrets.way(Secret("x", value, kind)) == expected


def test_a_token_is_hidden_inside_a_longer_string_too():
    token = NamedSecrets([Secret("api", "tok_9Qv2LmXr84TsBw61", "token")])
    assert seen("xxtok_9Qv2LmXr84TsBw61yy def tok_9Qv2LmXr84TsBw61():", "a.py", token) == "xx[[SECRET:api]]yy def [[SECRET:api]]():"


@pytest.mark.parametrize("text, expected", [
    ("login=anna", "login=[[SECRET:who]]"), ("user: anna", "user: [[SECRET:who]]"), ('"password": "1234"', '"password": "[[SECRET:pin]]"'),
    ("tool -u anna --password 1234", "tool -u [[SECRET:who]] --password [[SECRET:pin]]"),
    ("https://anna:1234@host/", "https://[[SECRET:who]]:[[SECRET:pin]]@host/"),
    ('sign_in("anna", "1234")', 'sign_in("[[SECRET:who]]", "[[SECRET:pin]]")'),
    ('sign_in("anna", True, "1234")', 'sign_in("[[SECRET:who]]", True, "[[SECRET:pin]]")'),
    ("anna went home at 1234", "anna went home at 1234"), ("port=1234", "port=1234"), ("susanna joanna", "susanna joanna"), ("id: 1234", "id: 1234"),
    ('names = ["anna", "boris"]', 'names = ["anna", "boris"]'), ("/home/anna/x", "/home/anna/x"), ("password=12345", "password=12345"),
])
def test_common_words_only_as_values(text, expected):
    assert seen(text, "", NamedSecrets([Secret("who", "anna", "login"), Secret("pin", "1234")])) == expected


def test_what_to_say_of_a_value():
    assert [named_secrets.advice(value) for value in ("ab", "1234", "admin", "cupcake_now")] == ["short", "value", "value", ""]
    assert named_secrets.advice("anna", "login") == ""


def test_the_users_word_about_a_place():
    text = "a cupcake_now b\nPASSWORD=cupcake_now\n"
    at = text.index("cupcake_now")
    line = named_secrets.line_mark(text, at, at + 11)
    assert "cupcake" not in line
    mine = NamedSecrets([Secret("sweet", "cupcake_now", not_here=({"line": line},))])
    assert seen(text, "x.txt", mine) == f"a cupcake_now b\nPASSWORD={C}\n"
    assert seen("     1\t" + text, "x.txt", mine).startswith("     1\ta cupcake_now b")  # the same line as read_file shows it
    mine = NamedSecrets([Secret("sweet", "cupcake_now", not_here=({"path": "docs/x.md"},))])
    assert seen(text, "F:\\shop\\docs\\x.md", mine) == text and seen(text, "x.md", mine) != text
    everywhere = NamedSecrets([Secret("sweet", "cupcake_now", everywhere=True)])
    assert seen("i_want_cupcake_now_pleas", "", everywhere) == f"i_want_{C}_pleas"


def test_places_in_doubt_and_missed_ones_can_be_shown():
    hits = CUPCAKE.look('PASSWORD="cupcake_now"\nsay cupcake_now\nmy_cupcake_now\ndef cupcake_now():', "")
    assert [(hit.hidden, hit.why, hit.doubt) for hit in hits] == [
        (True, "named", False), (True, "whole", True), (False, "part", False), (False, "name", False)]


def test_hidden_twice_is_hidden_once_and_unknown_marks_stay():
    once = seen(f"PASSWORD={WORD}")
    assert MINE.hide(once)[0] == once
    assert MINE.back("[[SECRET:nobody]] [[SECRET:login:abcdef]]") == "[[SECRET:nobody]] [[SECRET:login:abcdef]]"
    tricky = NamedSecrets([Secret("odd", "SECRET", everywhere=True)])
    assert tricky.hide("[[SECRET:login]] SECRET")[0] == "[[SECRET:login]] [[SECRET:odd]]"


def test_a_long_text_is_quick():
    text = "x = compute(%d) + my_other_value  # nothing here\n" * 20000
    many = NamedSecrets([Secret(f"s{index}", f"word_{index}_pass") for index in range(30)])
    started = time.perf_counter()
    many.look(text)
    assert time.perf_counter() - started < 5
