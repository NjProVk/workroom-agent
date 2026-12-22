"""Targets taken from what a platform gives (sim_gui/services/scope_import.py): text from its page, HackerOne's table,
a Burp project file, a program of the public lists. Nothing is made wider than it was written, what is not surely an
address is told and left out, and an exclusion does not close what the same program lets test."""
from __future__ import annotations

import gzip
import json
import os
import time
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from sim_gui.services import scope_import
from sim_gui.services.program_scope import Scope, read

COLUMNS = "identifier,asset_type,instruction,eligible_for_bounty,eligible_for_submission,availability_requirement,confidentiality_requirement,integrity_requirement,max_severity,system_tags,created_at,updated_at"


def lines(rows):
    return [row["rule"] for row in rows]


def table(*rows):
    return "\n".join([COLUMNS, *(f'{name},{kind},"{words}",true,{state},,,,critical,"nginx, ruby",2024-05-15 11:52:14 UTC,2024-05-15 11:52:14 UTC' for name, kind, words, state in rows)])


def allowed(told, address):
    scope = Scope(lines(told["targets"]), lines(told["exclusions"]), [])
    return scope.decide(read(address)).kind == "target"


# HackerOne's table --------------------------------------------------------------------------------------------------
def test_the_table_of_hackerone():
    told = scope_import.read(table(
        ("shop.example", "URL", "Our main application, written in Ruby.\nPlease be careful, \"\"thanks\"\".", "true"),
        ("https://*.shop-content.example/", "URL", "", "true"), ("*.shop.example", "WILDCARD", "", "true"), ("203.0.113.0/28", "CIDR", "", "true"), ("*.vpn.shop.example", "OTHER", "", "true"),
        ("support.shop.example", "URL", "Hosted by a helpdesk.", "false"), ("com.shop.android", "GOOGLE_PLAY_APP_ID", "", "true"), ("1234567890", "APPLE_STORE_APP_ID", "", "true"),
        ("https://github.com/shop/widgets", "SOURCE_CODE", "", "true"), ("https://github.com/shop/datepicker", "OTHER", "", "true"), ("The doorbell", "HARDWARE", "", "true")))
    assert lines(told["targets"]) == ["shop.example", "https://*.shop-content.example/", "*.shop.example", "203.0.113.0/28", "*.vpn.shop.example"]
    assert told["targets"][0]["note"] == 'Our main application, written in Ruby. Please be careful, "thanks".' and lines(told["exclusions"]) == ["support.shop.example"]
    assert [(row["text"], row["why"]) for row in told["left"]] == [("com.shop.android", "app"), ("1234567890", "app"), ("https://github.com/shop/widgets", "code"),
                                                                   ("https://github.com/shop/datepicker", "code"), ("The doorbell", "app")]
    assert allowed(told, "https://api.shop.example/") and not allowed(told, "https://support.shop.example/") and not allowed(told, "https://github.com/shop/datepicker")


def test_a_long_remark_is_cut_and_a_table_from_a_spreadsheet_is_read_too():
    told = scope_import.read(table(("shop.example", "URL", "word " * 100, "true")).replace(",", "\t", 0))
    assert len(told["targets"][0]["note"]) <= scope_import.NOTE and told["targets"][0]["note"].endswith("…")
    tabs = scope_import.read("identifier\tasset_type\teligible_for_submission\nshop.example\tURL\ttrue\nold.shop.example\tURL\tFALSE")
    assert lines(tabs["targets"]) == ["shop.example"] and lines(tabs["exclusions"]) == ["old.shop.example"]


# Burp Suite ------------------------------------------------------------------------------------------------------------
def burp(include, exclude=(), advanced=True):
    return json.dumps({"target": {"scope": {"advanced_mode": advanced, "include": list(include), "exclude": list(exclude)}}})


def both(host, file="^/.*"):
    """A host as HackerOne writes it into the file: over http and over https."""
    return [{"enabled": True, "file": file, "host": host, "port": "^80$", "protocol": "http"}, {"enabled": True, "file": file, "host": host, "port": "^443$", "protocol": "https"}]


def test_the_project_file_of_burp():
    told = scope_import.read(burp(
        [*both(r"^shop\.example$"), {"enabled": True, "file": "^/.*", "host": r"^.*\.shop-content\.example$", "port": "^443$", "protocol": "https"},
         {"enabled": True, "file": "^/app/.*", "host": r"^pay\.example$", "port": "^443$", "protocol": "https"}, {"enabled": True, "host": r"^(.*\.)?all\.example$", "protocol": "any"},
         {"enabled": True, "file": "", "host": r"^api\.pay\.example$", "port": "^8443$", "protocol": "any"}, {"enabled": True, "host": "203.0.113.0/28", "protocol": "any"},
         {"enabled": False, "host": r"^off\.example$", "protocol": "any"}, {"enabled": True, "host": r"^(dev|test)[0-9]+\.shop\.example$", "protocol": "any"}, {"enabled": True, "host": "", "protocol": "any"}],
        both(r"^help\.shop\.example$")))
    assert lines(told["targets"]) == ["shop.example", "https://*.shop-content.example/", "https://pay.example/app/*", "all.example", "*.all.example", "api.pay.example:8443", "203.0.113.0/28"]
    assert lines(told["exclusions"]) == ["help.shop.example"]
    assert [row["why"] for row in told["left"]] == ["pattern", "pattern"] and "dev|test" in told["left"][0]["text"]


def test_the_simple_scope_of_burp():
    told = scope_import.read(burp([{"enabled": True, "include_subdomains": True, "prefix": "https://shop.example/"}, {"enabled": True, "include_subdomains": False, "prefix": "pay.example/app"}],
                                  [{"enabled": True, "include_subdomains": False, "prefix": "https://shop.example/logout"}], advanced=False))
    assert lines(told["targets"]) == ["https://shop.example/", "https://*.shop.example/", "pay.example/app*"] and lines(told["exclusions"]) == ["https://shop.example/logout*"]


def test_a_pattern_with_no_ends_is_never_read_as_more_than_a_name():
    told = scope_import.read(burp([{"enabled": True, "host": r"shop\.example", "protocol": "any"}, {"enabled": True, "host": r".*shop\.example$", "protocol": "any"}, {"enabled": True, "host": ".*", "protocol": "any"}]))
    assert lines(told["targets"]) == ["shop.example"] and [row["why"] for row in told["left"]] == ["pattern", "pattern"]


# Text ---------------------------------------------------------------------------------------------------------------------
def test_text_with_its_headings():
    told = scope_import.read("""
        ## In scope
        * *.shop.example - all of them
        1. https://pay.example/checkout?step=1 (the sandbox)
        - `api.pay.example:8443`
        Critical  admin.pay.example/login.aspx
        [The shop](https://www.other.example/)
        203.0.113.5 - 203.0.113.20
        sftp://files.example:45875
        Our mobile applications
        ### Out of Scope
        • blog.shop.example, support.shop.example
        Social engineering of our staff
        Anything on status.example
    """)
    assert lines(told["targets"]) == ["*.shop.example", "https://pay.example/checkout", "api.pay.example:8443", "admin.pay.example/login.aspx", "https://www.other.example/", "203.0.113.5 - 203.0.113.20", "files.example:45875"]
    assert [row["note"] for row in told["targets"][:2]] == ["all of them", "the sandbox"]
    assert lines(told["exclusions"]) == ["blog.shop.example", "support.shop.example"]
    # What is said in words goes to the agent's words, not into a guess.
    assert told["words"] == ["Social engineering of our staff", "Anything on status.example"] and [(row["text"], row["why"]) for row in told["left"]] == [("Our mobile applications", "words")]


def test_a_copied_table_says_of_each_address_whether_it_is_in():
    rows = "shop.example\nURL\nIn scope\nCritical\nsupport.shop.example\nURL\nOut of scope\nNone\n"
    told = scope_import.read(rows)
    assert lines(told["targets"]) == ["shop.example"] and lines(told["exclusions"]) == ["support.shop.example"]
    line = scope_import.read("shop.example\tURL\tIn scope\tCritical\nsupport.shop.example\tURL\tOut of scope\tNone")
    assert lines(line["targets"]) == ["shop.example"] and lines(line["exclusions"]) == ["support.shop.example"]


@pytest.mark.parametrize("heading", ["Out-of-scope:", "NOT IN SCOPE", "Exclusions", "Исключения:", "Вне области", "Винятки", "Ausgeschlossen:", "Hors périmètre", "Fuera de alcance", "Fora do escopo", "Poza zakresem", "Ngoài phạm vi", "范围外", "범위 외", "خارج النطاق"])
def test_the_word_for_out_of_scope_in_other_languages(heading):
    told = scope_import.read(f"shop.example\n{heading}\nold.shop.example")
    assert lines(told["targets"]) == ["shop.example"] and lines(told["exclusions"]) == ["old.shop.example"]


def test_several_names_written_as_one():
    told = scope_import.read("https://www.shop.(example|test)/\nauth.shop.(example|co.example))\n(api|admin).pay.example")
    assert lines(told["targets"]) == ["https://www.shop.example/", "https://www.shop.test/", "auth.shop.example", "auth.shop.co.example", "api.pay.example", "admin.pay.example"]
    many = scope_import.read("(%s).(%s).example" % ("|".join(f"a{n}" for n in range(40)), "|".join(f"b{n}" for n in range(40))))
    assert not many["targets"] and many["left"][0]["why"] == "pattern"


def test_what_is_no_target():
    told = scope_import.read("""https://play.google.com/store/apps/details?id=com.shop
https://apps.apple.com/app/shop/id123
https://github.com/shop/widgets
*.github.io
*.com
███████████
index.php
Node.js
com.shop.android
hxxps://shop[.]example/
""")
    assert lines(told["targets"]) == ["https://shop.example/"]
    assert [row["why"] for row in told["left"]] == ["app", "app", "code", "wide", "wide", "hidden", "words", "words", "app"]
    # The site of the store itself is one, where the program is the store's own.
    assert lines(scope_import.read("github.com\nhttps://play.google.com/")["targets"]) == ["github.com", "https://play.google.com/"]


def test_an_address_is_there_once():
    told = scope_import.read("shop.example\nSHOP.example.\nshop.example  (again)\nold.example\nOut of scope\nold.example")
    assert lines(told["targets"]) == ["shop.example", "old.example"] and lines(told["exclusions"]) == ["old.example"]
    assert told["closed"] == [{"target": "old.example", "by": "old.example"}]


# An exclusion beside the targets ---------------------------------------------------------------------------------------------
def test_the_root_of_a_starred_name_closes_only_itself():
    told = scope_import.read("*.shop.example\nOut of scope\nshop.example\nblog.shop.example")
    assert lines(told["exclusions"]) == ["https://shop.example/", "blog.shop.example"] and not told["closed"]
    assert allowed(told, "https://api.shop.example/") and not allowed(told, "http://shop.example/") and not allowed(told, "https://a.blog.shop.example/")


def test_an_exclusion_that_only_repeats_what_is_closed_anyway_is_left_out():
    told = scope_import.read("api.shop.example\nwww.pay.example\nOut of scope\n*.shop.example\npay.example")
    assert told["exclusions"] == [] and [(row["text"], row["why"]) for row in told["left"]] == [("*.shop.example", "closed"), ("pay.example", "closed")]
    assert allowed(told, "https://api.shop.example/") and not allowed(told, "https://other.shop.example/")


def test_an_exclusion_inside_a_wider_target_stays_and_what_it_closes_is_told():
    told = scope_import.read("*.shop.example\napi.dev.shop.example\nOut of scope\n*.dev.shop.example")
    assert lines(told["exclusions"]) == ["*.dev.shop.example"] and told["closed"] == [{"target": "api.dev.shop.example", "by": "*.dev.shop.example"}]


def test_what_the_program_has_already_is_not_offered_again_and_counts():
    told = scope_import.read("*.shop.example\nOut of scope\nshop.example\nold.example", targets=["*.SHOP.example"], exclusions=["old.example"])
    assert told["targets"] == [] and lines(told["exclusions"]) == ["https://shop.example/"]


# The public lists ----------------------------------------------------------------------------------------------------------------
LISTS = {
    "hackerone": [{"handle": "shop", "name": "Example Shop", "url": "https://hackerone.com/shop?type=team", "targets": {
        "in_scope": [{"asset_identifier": "*.shop.example", "asset_type": "WILDCARD", "instruction": "All of it", "eligible_for_submission": True}, {"asset_identifier": "com.shop", "asset_type": "GOOGLE_PLAY_APP_ID"}],
        "out_of_scope": [{"asset_identifier": "blog.shop.example", "asset_type": "URL", "instruction": None}]}},
        {"handle": "workshop", "name": "Tools", "url": "https://hackerone.com/workshop", "targets": {"in_scope": [], "out_of_scope": []}}],
    "bugcrowd": [{"name": "Example Shop", "url": "https://bugcrowd.com/engagements/shop", "safe_harbor": "full", "allows_disclosure": True, "targets": {
        "in_scope": [{"type": "website", "target": "https://shop.example/", "uri": "", "name": "The shop"}, {"type": "website", "target": "The admin pages", "uri": "https://admin.shop.example", "name": "Admin"}],
        "out_of_scope": [{"type": "other", "target": "Other subdomains of shop.example"}]}}],
    "intigriti": [{"name": "Example Shop", "handle": "shop", "company_handle": "example", "url": "https://www.intigriti.com/programs/example/shop/detail", "targets": {
        "in_scope": [{"type": "iprange", "endpoint": "203.0.113.0/28", "description": "##### The office\n> Asset"}, {"type": "device", "endpoint": "Doorbell", "description": ""}], "out_of_scope": [{"type": "url", "endpoint": "old.shop.example"}]}}],
    "yeswehack": [{"id": "example-shop", "name": "Example Shop", "targets": {"in_scope": [{"target": "https://(www|m).shop.example", "type": "web-application"}], "out_of_scope": [{"target": "Denial of service", "type": "other"}]}}]}


def test_a_program_of_each_public_list():
    told = {name: scope_import.read_program(name, rows[0]) for name, rows in LISTS.items()}
    assert lines(told["hackerone"]["targets"]) == ["*.shop.example"] and lines(told["hackerone"]["exclusions"]) == ["blog.shop.example"] and told["hackerone"]["link"] == "https://hackerone.com/shop"
    assert lines(told["bugcrowd"]["targets"]) == ["https://shop.example/", "https://admin.shop.example"] and told["bugcrowd"]["words"] == ["Other subdomains of shop.example"]
    assert (told["bugcrowd"]["safe_harbor"], told["bugcrowd"]["disclosure"]) == ("full", "coordinated") and told["bugcrowd"]["targets"][1]["note"] == "The admin pages"
    assert lines(told["intigriti"]["targets"]) == ["203.0.113.0/28"] and lines(told["intigriti"]["exclusions"]) == ["old.shop.example"] and told["intigriti"]["left"] == [{"text": "Doorbell", "why": "app"}]
    assert lines(told["yeswehack"]["targets"]) == ["https://www.shop.example", "https://m.shop.example"] and told["yeswehack"]["link"] == "https://yeswehack.com/programs/example-shop"
    assert all(row["name"] == "Example Shop" and row["platform"] == name for name, row in told.items())


def test_a_program_is_found_by_its_name():
    found = scope_import.find("hackerone", LISTS["hackerone"], "shop")
    assert [(row["name"], row["targets"], row["exclusions"]) for row in found] == [("Example Shop", 2, 1), ("Tools", 0, 0)]
    assert scope_import.find("hackerone", LISTS["hackerone"], "https://hackerone.com/shop?type=team")[0]["name"] == "Example Shop"
    assert scope_import.find("hackerone", LISTS["hackerone"], "  ") == [] and scope_import.find("hackerone", LISTS["hackerone"], "nobody") == []


class Server(BaseHTTPRequestHandler):
    asked, body, status = [], b"[]", 200

    def do_GET(self):
        type(self).asked.append((self.path, dict(self.headers)))
        self.send_response(self.status)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_args):
        pass


@pytest.fixture
def server():
    kind = type("Here", (Server,), {"asked": [], "body": json.dumps(LISTS["yeswehack"]).encode(), "status": 200})
    running = HTTPServer(("127.0.0.1", 0), kind)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    kind.url = f"http://127.0.0.1:{running.server_port}/"
    yield kind
    running.shutdown()
    running.server_close()


def test_a_list_is_downloaded_when_asked_for_and_kept_for_an_hour(server, tmp_path):
    assert scope_import.listing("yeswehack", tmp_path, server.url)[0]["id"] == "example-shop"
    assert scope_import.listing("yeswehack", tmp_path, server.url) and len(server.asked) == 1
    path, headers = server.asked[0]
    assert path == "/yeswehack_data.json" and "shop" not in json.dumps(headers).lower()
    kept = next(tmp_path.iterdir())
    os.utime(kept, (time.time() - 4000, time.time() - 4000))
    assert scope_import.listing("yeswehack", tmp_path, server.url) and len(server.asked) == 2
    with pytest.raises(KeyError):
        scope_import.listing("own", tmp_path, server.url)


def test_a_list_that_cannot_be_had_says_so(server, tmp_path, monkeypatch):
    server.status = 503
    with pytest.raises(ValueError, match="programListAnswer"):
        scope_import.listing("yeswehack", tmp_path, server.url)
    server.status, server.body = 200, b"<html>"
    with pytest.raises(ValueError, match="programListAnswer"):
        scope_import.listing("yeswehack", tmp_path, server.url)
    monkeypatch.setattr(scope_import, "MOST_BYTES", 10)
    server.body = b"[" + b" " * 100 + b"]"
    with pytest.raises(ValueError, match="programListAnswer"):
        scope_import.listing("yeswehack", tmp_path, server.url)
    with pytest.raises(ValueError, match="programListAway"):
        scope_import.listing("yeswehack", tmp_path, "http://127.0.0.1:1/")
    assert not list(tmp_path.iterdir())
    # An older copy is better than none.
    (tmp_path / "yeswehack.json.gz").write_bytes(gzip.compress(json.dumps(LISTS["yeswehack"]).encode()))
    os.utime(tmp_path / "yeswehack.json.gz", (time.time() - 90000, time.time() - 90000))
    assert scope_import.listing("yeswehack", tmp_path, "http://127.0.0.1:1/")[0]["id"] == "example-shop"


@pytest.mark.parametrize("text", ["", "   \n ", "{", "[]", "{}", '{"target": 5}', '{"target": {"scope": {"include": "x"}}}', "identifier,asset_type\n", "\x00\x01", "((((", "[a](", "(" * 5000, "a|" * 5000])
def test_nonsense_is_read_as_nothing(text):
    told = scope_import.read(text)
    assert told["targets"] == [] and told["exclusions"] == []
