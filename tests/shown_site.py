"""A small customer's office to record in and to repeat in: a sign-in, a month to choose, invoices to download, an
advertisement to click by accident. `site.version = 2` is the same office made over: other words, another order.
`site.year` is the year its list of months is of."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PASSWORD = "Sunny-Harbor-91!"
MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]
STYLE = "<style>body{font:16px sans-serif;margin:30px}td{padding:12px 26px 12px 0}a,button{display:inline-block;padding:7px 12px}form *{margin:6px}</style>"


class Office(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def page(self, title, body, status=200, **headers):
        data = f"<!doctype html><html lang=ru><meta charset=utf-8><title>{title}</title>{STYLE}{body}".encode()
        self.answer(data, "text/html; charset=utf-8", status, **headers)

    def answer(self, data, kind, status=200, **headers):
        self.send_response(status)
        for key, value in {"Content-Type": kind, "Content-Length": len(data), "Cache-Control": "no-store", **headers}.items():
            self.send_header(key.replace("_", "-"), str(value))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        form = {key: value[0] for key, value in parse_qs(self.rfile.read(size).decode()).items()}
        self.server.posts.append((self.path, form))
        if self.path == "/login" and form.get("password") != PASSWORD:
            return self.page("Вход", "<h1>Неверный пароль</h1>")
        self.answer(b"", "text/html", 303, Location="/invoices", Set_Cookie="in=1; Path=/")

    def do_DELETE(self):
        self.server.posts.append((self.path, {}))
        self.answer(b"{}", "application/json")

    def do_GET(self):
        url, new = urlsplit(self.path), self.server.version == 2
        if url.path == "/":
            return self.page("Кабинет", "<h1>Кабинет</h1><form method=post action=/login><label for=mail>Почта</label><input id=mail name=mail>"
                             "<label for=pass>Пароль</label><input id=pass name=password type=password><button>Войти</button></form>")
        if url.path == "/ad":
            return self.page("Скидка", "<h1>Скидка 50%</h1>")
        if url.path.startswith("/file/"):
            return self.answer(b"%PDF " + url.path.encode(), "application/pdf", Content_Disposition=f'attachment; filename="invoice-{url.path[6:]}.pdf"')
        if url.path == "/invoices" and "in=1" in (self.headers.get("Cookie") or ""):
            return self.page("Счета", self.invoices(parse_qs(url.query).get("month", [f"{self.server.year}-12"])[0], new))
        self.answer(b"", "text/html", 303, Location="/")

    def invoices(self, month, new):
        year = self.server.year
        options = "".join(f'<option value="{year}-{n:02}"{" selected" if month == f"{year}-{n:02}" else ""}>{MONTHS[n - 1]} {year}</option>' for n in range(12, 0, -1))
        choose = f'<label for=month>Период</label><select id=month onchange="location=\'/invoices?month=\'+this.value">{options}</select>'
        number = int(month[-2:]) * 100
        word, remove = ("Выгрузить", "Удалить") if new else ("Скачать", "Удалить")
        rows = "".join(f"<tr><td><b>№ {number + n}</b></td><td>{MONTHS[int(month[-2:]) - 1]}</td><td>"
                       + (f'<button onclick="fetch(\'/invoice/{number + n}\',{{method:\'DELETE\'}})">{remove}</button> <a class=get href="/file/{number + n}">{word}</a>' if new
                          else f'<a class=get href="/file/{number + n}">{word}</a> <button onclick="fetch(\'/invoice/{number + n}\',{{method:\'DELETE\'}})">{remove}</button>')
                       + "</td></tr>" for n in range(3, 0, -1))
        table = f"<h1>{'Документы' if new else 'Счета'}</h1><p><a href=/ad>Скидка 50% только сегодня</a></p>"
        note = '<p><label for=note>Заметка</label><textarea id=note></textarea></p>'
        return (choose + table + f"<table>{rows}</table>" + note) if new else (table + choose + f"<table>{rows}</table>" + note)


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Office)
    server.version, server.year, server.posts, server.address = 1, 2026, [], f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
