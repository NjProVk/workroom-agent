"""What is taken out of a text before it is kept or shown (sim_gui/services/quiet_text.py): keys, tokens, passwords,
cookies and logins, in whatever a request, an answer or a command is written; the words round them stay, and so do
sentences and the attacks a report is about."""
from __future__ import annotations

import json
import time

import pytest

from sim_gui.services.quiet_text import masked, quiet_value

REQUEST = """POST /login?next=%2Forders HTTP/1.1
Host: shop.example
Authorization: Bearer zq1
Cookie: sid=zq2.zq3; theme="zq4 zq5"; cart=zq6
X-Api-Key: 70451
X-CSRF-Token: zq7
Accept: application/json

{"login": "anna", "password": "zq8", "remember": true, "profile": {"access_token": "zq9\\"zq10", "pin": 70452, "tokens_left": 5, "city": "Oslo"}}"""


def test_a_request_keeps_everything_but_its_secrets():
    text = masked(REQUEST)
    assert "zq" not in text and "7045" not in text
    assert text == """POST /login?next=%2Forders HTTP/1.1
Host: shop.example
Authorization: Bearer ***
Cookie: sid=***; theme="***"; cart=***
X-Api-Key: ***
X-CSRF-Token: ***
Accept: application/json

{"login": "anna", "password": "***", "remember": true, "profile": {"access_token": "***", "pin": "***", "tokens_left": 5, "city": "Oslo"}}"""


@pytest.mark.parametrize("text, left", [
    ("password=zq1&login=anna", "password=***&login=anna"), ("login=anna&password=zq1", "login=anna&password=***"), ("https://shop.example/?q=shoes&token=zq1#top", "https://shop.example/?q=shoes&token=***#top"),
    ("https://shop.example/cb?code=zq1&state=5", "https://shop.example/cb?code=***&state=5"), ("https://shop.example/login?next=%2Forders%3Ftoken%3Dzq1%26page%3D2", "https://shop.example/login?next=%2Forders%3Ftoken%3D***%26page%3D2"),
    ("Set-Cookie: sid=zq1; Path=/; HttpOnly; SameSite=Lax", "Set-Cookie: sid=***; Path=/; HttpOnly; SameSite=Lax"),
    ("set-cookie: a=zq1; Expires=Wed, 21 Oct 2026 07:28:00 GMT, b=zq2; Path=/", "set-cookie: a=***; Expires=Wed, 21 Oct 2026 07:28:00 GMT, b=***; Path=/"),
    ('< HTTP/2 200\r\n< set-cookie: sid=zq1; secure\r\n< x: 1', '< HTTP/2 200\r\n< set-cookie: sid=***; secure\r\n< x: 1'),
    ("""curl -s -H "Authorization: Bearer zq1" -H 'Cookie: sid=zq2; a=zq3' -H "X-Api-Key: zq4" -b "sid=zq5" -u anna:zq6 --data 'login=anna&password=zq7' https://shop.example/orders/7""",
     """curl -s -H "Authorization: Bearer ***" -H 'Cookie: sid=***; a=***' -H "X-Api-Key: ***" -b "sid=***" -u anna:*** --data 'login=anna&password=***' https://shop.example/orders/7"""),
    ('Authorization: Digest username="anna", realm="shop", response="zq1zq2"', "Authorization: Digest ***"), ("Proxy-Authorization: Basic zq1", "Proxy-Authorization: Basic ***"), ("Authorization: zq1zq2", "Authorization: ***"),
    ('{"headers": {"Authorization": "Bearer zq1", "Cookie": "sid=zq2; b=zq3", "X-Auth-Token": "zq4"}}', '{"headers": {"Authorization": "Bearer ***", "Cookie": "sid=***; b=***", "X-Auth-Token": "***"}}'),
    ("{'refresh_token': 'zq1', 'user': 'anna'}", "{'refresh_token': '***', 'user': 'anna'}"), ("API_TOKEN=zq1\nexport DB_PASSWORD=\"zq2 zq3\"\nLEVEL=5", "API_TOKEN=***\nexport DB_PASSWORD=\"***\"\nLEVEL=5"),
    ("db:\n  user: shop\n  password: zq1zq2\n  port: 5432", "db:\n  user: shop\n  password: ***\n  port: 5432"), ('{"access_token": "zq1zq2', '{"access_token": "***'),
    ("<user><name>anna</name><password>zq1</password><ns:token x='1'>zq2</ns:token></user>", "<user><name>anna</name><password>***</password><ns:token x='1'>***</ns:token></user>"),
    ('<input type="hidden" name="csrf_token" value="zq1"><input value="zq2" name="password"><input name="city" value="Oslo">', '<input type="hidden" name="csrf_token" value="***"><input value="***" name="password"><input name="city" value="Oslo">'),
    ('--b1\r\nContent-Disposition: form-data; name="password"\r\n\r\nzq1 zq2\r\n--b1\r\nContent-Disposition: form-data; name="city"\r\n\r\nOslo\r\n', '--b1\r\nContent-Disposition: form-data; name="password"\r\n\r\n***\r\n--b1\r\nContent-Disposition: form-data; name="city"\r\n\r\nOslo\r\n'),
    ('{"password": "orange zq1", "secret": "--zq2", "token": "#zq3"}', '{"password": "***", "secret": "***", "token": "***"}'), ("SECRET='zq1 zq2'", "SECRET='***'"),
    ("Authorization: Bearer zqzqzq\nHost: shop.example", "Authorization: Bearer ***\nHost: shop.example"), ("csrf_token: zqzqzq\ncity: Oslo", "csrf_token: ***\ncity: Oslo"), ("sessionId: zqzqzq", "sessionId: ***"), ("id:zq session:zq12 next session", "id:zq session:zq12 next session"),
    ("https://anna:zq1zq2@shop.example/", "https://anna:***@shop.example/"), ("wget --user=anna --password=zq1 https://shop.example/", "wget --user=anna --password=*** https://shop.example/")])
def test_a_secret_goes_and_what_is_round_it_stays(text, left):
    assert masked(text) == left


@pytest.mark.parametrize("text, left", [
    ('{"tokens": ["zq1", "zq2"], "roles": ["buyer"]}', '{"tokens": ["***", "***"], "roles": ["buyer"]}'), ('"backup_secrets": [\n  "zq1",\n  "zq2"\n]', '"backup_secrets": [\n  "***",\n  "***"\n]'),
    ('{"name": "password", "value": "zq1"}, {"name": "city", "value": "Oslo"}', '{"name": "password", "value": "***"}, {"name": "city", "value": "Oslo"}'), ('{"name": "session"}, {"name": "city", "value": "Oslo"}', '{"name": "session"}, {"name": "city", "value": "Oslo"}'),
    ('{\n "value": "zq1",\n "name": "session_id"\n}', '{\n "value": "***",\n "name": "session_id"\n}'), ('{"session": {"user": "anna", "id": "zq1"}, "order": {"id": "7"}}', '{"session": {"user": "anna", "id": "***"}, "order": {"id": "7"}}'),
    ('{"credentials": {"user": "anna", "pass": "zq1"}}', '{"credentials": {"user": "anna", "pass": "***"}}'), ('localStorage.setItem("token", "zq1"); list("token", "a")', 'localStorage.setItem("token", "***"); list("token", "a")'),
    ('xhr.setRequestHeader("Authorization", "Bearer zq1")', 'xhr.setRequestHeader("Authorization", "Bearer ***")'), ('headers.Authorization = "Bearer zq1"', 'headers.Authorization = "Bearer ***"'), ('document.cookie = "sid=zq1; path=/"', 'document.cookie = "sid=***; path=/"'),
    ("['password' => 'zq1', 'user' => 'anna']", "['password' => '***', 'user' => 'anna']"), ('password := "zq1"', 'password := "***"'), ("tool --user anna --password zq1 --verbose", "tool --user anna --password *** --verbose"), ('tool --api-key "zq1 zq2" --token $TOKEN', 'tool --api-key "***" --token $TOKEN'),
    ("DefaultEndpointsProtocol=https;AccountName=shop;AccountKey=zq1==;EndpointSuffix=core", "DefaultEndpointsProtocol=https;AccountName=shop;AccountKey=***;EndpointSuffix=core"), ("Server=db;User Id=anna;Password=zq1;", "Server=db;User Id=anna;Password=***;")])
def test_a_secret_goes_from_code_and_settings_too(text, left):
    assert masked(text) == left


@pytest.mark.parametrize("text", [
    "Log in as anna@shop.example, password: Zq1zq2, and open /orders", "Войди как anna, пароль: Zq1zq2", "Mit dem Konto anna (Passwort: Zq1zq2) anmelden.", "Compte anna, mot de passe : Zq1zq2", "usuario anna, contraseña: Zq1zq2",
    "账号 anna，密码：Zq1zq2，然后打开 /orders", "anna, mật khẩu: Zq1zq2", "The token: zq1a2b3c4d5e6f7 works after logging out", "session = zq1a2b3c4d5", "Token: zq1a2b3c4d5",
    "**Password:** Zq1zq2", "- **password**: `Zq1zq2`, then open /orders", "`password`: Zq1zq2", "Token: `zqzqzq`", "Credentials: anna:Zq1zq2", "X-Auth: Token zq1"])
def test_a_secret_said_in_words_goes(text):
    told = masked(text)
    assert "zq" not in told.casefold() and "***" in told and told[:4] == text[:4] and ("/orders" in told) == ("/orders" in text)


def test_a_text_kept_inside_json_loses_them_too():
    text = json.dumps({"request": REQUEST.replace("\n", "\r\n") + "\r\n\r\npassword=zq11&a=1", "note": "x"})
    told = masked(text)
    assert "zq" not in told and "7045" not in told
    back = json.loads(told)
    assert back["note"] == "x" and back["request"].endswith("password=***&a=1") and "Host: shop.example\r\n" in back["request"]


@pytest.mark.parametrize("text", [
    "Missing authorization: any user reads the orders of others", "Broken object level authorization: GET /api/orders/{id}", "Authorization: missing on /api/orders", "Missing authorization: token is not checked", "Authorization: Basic authentication over HTTP",
    "The session: after logging out it still works", "Session: never ends", "Token: never expires", "Cookie: the session is not marked Secure", "session cookie: HttpOnly is missing", "Set-Cookie: no SameSite", "cookie: path=/ is too wide",
    "Password reset token: https://shop.example/reset", "password: required", "Password: 8-16 characters", "Weak password policy: 4 characters are enough", "Tokens: 5", "token: base64-encoded JSON", "CSRF token: sha256(session_id) is predictable",
    "status code: 200", '{"code": "E1234", "token": null, "session": true, "tokens": 512}', "cat /etc/passwd: root:x:0:0:root:/root:/bin/bash", "GET /download?file=../../etc/passwd", "hotpot=5", "Checks passed: 12/15",
    '["token", "password", "session"]', "fields: 'token', 'password'", 'tests: {"pass": 12, "fail": 0}', "tool --session", "tool --token --verbose", 'f("x", "password")', "Checks pass: 12/15", '"session": {"order": {"id": "7"}}', "pass: all of them",
    "Missing authorization: Basic authentication", "Authorization: Bearer token.", "session_id: predictable", "access_token: never expires", "csrf_token: missing",
    "the same token: `{\"status\": \"done\"}`", "`token`: never checked", "**Token:** is not checked", "session: `GET /orders`", '{"token": 12, "session": {"id": null}}',
    'const SECRET_FIELDS = ["api_key", "telegram_token"];', 'scope("session", "sessionChanges")', 'values.get("secret_mask", "off")', "chip._signature = signature;", "session = self.sessions[number]", 'connect(lambda sid=session["id"]: 1)',
    "token = get_token()", "const token = view.hookToken;", 'open(user ? "session" : "guest", 1)', 'token = response.json()["token"]', "sqlmap -u \"https://shop.example/?id=1\" --batch", "nuclei -u https://shop.example:8443 -t exposures", "docker run -u 1000:1000 image", "密码：错误", "Пароль: неверный"])
def test_a_sentence_stays_as_it_is(text):
    assert masked(text) == text


@pytest.mark.parametrize("text", [
    "password=' OR '1'='1", "login=admin&password=' OR 1=1-- -", "password=';WAITFOR DELAY '0:0:5'--", "password='||(select 1)||'", "password='--", '{"login": "admin", "password": "\' OR \'1\'=\'1"}', '{"password": "admin\'--"}', '{"password": {"$ne": null}}', "password[$ne]=x", "token=<script>alert(1)</script>", '{"session": "../../etc/passwd"}',
    "https://shop.example/?token=%27%20OR%201%3D1--", "https://shop.example/?token=%3Cscript%3Ealert(1)%3C/script%3E", "token={{7*7}}", '{"token": "${jndi:ldap://x.example/a}"}',
    "token=<the other user's token>", "password=$PASSWORD", "token=${TOKEN}", '{"password": "<password>"}', "Authorization: Bearer <token of user B>", "Authorization: Bearer $TOKEN", "Cookie: session=<session of user B>", "password=***"])
def test_the_attack_and_a_stand_in_stay(text):
    assert masked(text) == text


@pytest.mark.parametrize("text", [REQUEST, 'curl -u anna:zq1 -b "a=zq2" https://shop.example', "password: Zq1zq2, then", '"pin": 1234', "Authorization: Digest a=\"b\", c=d", "Set-Cookie: a=b; Path=/", "<token>zq1</token>"])
def test_what_was_taken_out_once_is_not_changed_again(text):
    assert masked(masked(text)) == masked(text) != text


@pytest.mark.parametrize("name, value, left", [
    ("Authorization", "Bearer zq1", "Bearer ***"), ("authorization", "zq1", "***"), ("Cookie", "a=zq1; b=zq2", "a=***; b=***"), ("Set-Cookie", "a=zq1; Path=/", "a=***; Path=/"), ("X-Api-Key", "zq1", "***"), ("session", "zq1", "***"), ("password", "' OR '1'='1", "' OR '1'='1"),
    ("X-Bug-Bounty", "anna", "anna"), ("Referer", "https://shop.example/?token=zq1", "https://shop.example/?token=***"), ("Accept", "*/*", "*/*"), ("Authorization", "", ""), ("X-Auth", "zq1", "***"), ("Cookie", "zq1", "***"), ("pin", 1234, "***")])
def test_a_value_given_to_a_name(name, value, left):
    assert quiet_value(name, value) == left


def test_a_long_text_is_read_once():
    began = time.time()
    for piece in ("password", '"tokens": [', '"name": "token", ', '"session": {', 'f("token", ', "--token ", '"value": "a", ', "=>", "password", "token**", "token:** ", "token=", '"password": "', "'token': '", "Cookie: ", "cookie=", "Authorization: ", "a-", "a=", 'name="password" ', "<password>", "<a token>", "curl ", "curl -u a", "\\", "\\\"", '\\"token\\": \\"', "token : ", "token\n", "value='", "%3Dtoken",
                  "password.", "session\t", "пароль ", "Set-Cookie: a=b, ", "a;b=", "Bearer ", "://", "-u a:b ", "\n\n", "x" * 50 + " "):
        started = time.time()
        masked(piece * (200_000 // len(piece)))
        assert time.time() - started < 2, piece
    assert time.time() - began < 25
