"""Targets taken from what a platform gives (sim_gui/services/scope_import.py): text from its page, HackerOne's table,
a Burp project file, a program of the public lists. Nothing is made wider than it was written, what is not surely an
address is told and left out, and an exclusion does not close what the same program lets test."""
from __future__ import annotations

import gzip
import ipaddress
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from sim_gui.services import scope_import
from sim_gui.services.program_scope import Scope, read

COLUMNS = "identifier,asset_type,instruction,eligible_for_bounty,eligible_for_submission,availability_requirement,confidentiality_requirement,integrity_requirement,max_severity,system_tags,created_at,updated_at"


def lines(rows):
    return [row["rule"] for row in rows]


def table(*rows):
    return "\n".join([COLUMNS, *(f'{name},{kind},"{words}",true,{state},,,,critical,"nginx, ruby",2024-05-15 11:52:14 UTC,2024-05-15 11:52:14 UTC' for name, kind, words, state in rows)])


def allowed(told, address, *leads, targets=(), exclusions=()):
    """Whether the program made of it lets the address through; leads: the addresses its name leads to."""
    scope = Scope([*targets, *lines(told["targets"])], [*exclusions, *lines(told["exclusions"])], [])
    return scope.decide(read(address), [ipaddress.ip_address(lead) for lead in leads]).kind == "target"


def seen(told, text):
    """Whether the user is told of it anywhere: in the exclusions, among what to look at, or in the words."""
    return any(text in str(row) for row in (*told["exclusions"], *told["watch"], *told["words"], *told["closed"]))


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
    told = scope_import.read(table(("shop.example", "URL", "word " * 100, "true")))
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
    assert [row["why"] for row in told["left"]] == ["pattern", "pattern"] and "dev|test" in told["left"][0]["text"] and not told["watch"]


def test_the_simple_scope_of_burp():
    told = scope_import.read(burp([{"enabled": True, "include_subdomains": True, "prefix": "https://shop.example/"}, {"enabled": True, "include_subdomains": False, "prefix": "pay.example/app"}],
                                  [{"enabled": True, "include_subdomains": False, "prefix": "https://shop.example/logout"}], advanced=False))
    assert lines(told["targets"]) == ["https://shop.example/", "https://*.shop.example/", "pay.example/app*"] and lines(told["exclusions"]) == ["shop.example/logout*"]
    assert not allowed(told, "https://shop.example/logout") and not allowed(told, "https://shop.example:8443/logout/all") and allowed(told, "https://shop.example/cart")


def test_a_pattern_with_no_ends_is_never_read_as_more_than_a_name():
    told = scope_import.read(burp([{"enabled": True, "host": r"shop\.example", "protocol": "any"}, {"enabled": True, "host": r".*shop\.example$", "protocol": "any"}, {"enabled": True, "host": ".*", "protocol": "any"}]))
    assert lines(told["targets"]) == ["shop.example"] and [row["why"] for row in told["left"]] == ["pattern", "pattern"]


# Text ---------------------------------------------------------------------------------------------------------------------
def test_text_with_its_headings():
    told = scope_import.read("""
        ## In scope
        * *.shop.example - all of them
        1. https://pay.example/checkout?lang=en (the sandbox)
        - `api.pay.example:8443`
        Critical  admin.pay.example/login.aspx
        [The shop](https://www.other.example/)
        203.0.113.5 - 203.0.113.20
        sftp://files.example:45875
        Our mobile applications
        The portal: https://portal.example/
        ### Out of Scope
        • blog.shop.example, support.shop.example
        Social engineering of our staff
        Anything on status.example
    """)
    assert lines(told["targets"]) == ["*.shop.example", "https://pay.example/checkout", "api.pay.example:8443", "admin.pay.example/login.aspx", "https://www.other.example/", "203.0.113.5-203.0.113.20", "files.example:45875", "https://portal.example/"]
    assert [row["note"] for row in told["targets"][:2]] == ["all of them", "the sandbox"]
    # A sentence goes to the agent's words, and its address is closed as well.
    assert lines(told["exclusions"]) == ["blog.shop.example", "support.shop.example", "status.example"]
    assert told["words"] == ["Social engineering of our staff", "Anything on status.example"] and [(row["text"], row["why"]) for row in told["left"]] == [("Our mobile applications", "words")]
    assert not told["watch"] and not told["doubt"]


def test_a_copied_table_says_of_each_address_whether_it_is_in():
    rows = "shop.example\nURL\nIn scope\nCritical\nsupport.shop.example\nURL\nOut of scope\nNone\n"
    told = scope_import.read(rows)
    assert lines(told["targets"]) == ["shop.example"] and lines(told["exclusions"]) == ["support.shop.example"]
    line = scope_import.read("shop.example\tURL\tIn scope\tCritical\nsupport.shop.example\tURL\tOut of scope\tNone")
    assert lines(line["targets"]) == ["shop.example"] and lines(line["exclusions"]) == ["support.shop.example"]


@pytest.mark.parametrize("heading", [
    "The following subdomains of shop.example are out of scope:", "Please note that the assets listed below belong to other companies and for that reason they are out of scope of this program:",
    "Out\u00a0of\u00a0scope", "Out  of  scope", "out_of_scope:", "Outside of scope", "Outside the scope of the program", "Don't test", "Don\u2019t test:", "Do not attack", "Off limits", "Third-party services",
    "Everything except:", "In scope: everything, with the exception of the following domains:", "Except for", "Ineligible", "Not eligible", "Out of scope\nDomains", "Out of scope\nAssets:", "Out of scope\nTargets", "Out of scope\nWebsites\nURL", "## Excluded domains", "These are never in scope", "Assets that are not explicitly said to be in scope",
    "Out-of-scope:", "NOT IN SCOPE", "Exclusions", "Исключения:", "Вне области", "Винятки", "Ausgeschlossen:", "Hors périmètre", "Fuera de alcance", "Fora do escopo", "Poza zakresem", "Ngoài phạm vi", "范围外", "범위 외", "خارج النطاق"])
def test_the_word_for_out_of_scope_in_other_languages(heading):
    told = scope_import.read(f"*.shop.example\n{heading}\nold.shop.example")
    assert lines(told["targets"]) == ["*.shop.example"] and lines(told["exclusions"]) == ["old.shop.example"]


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
    assert lines(told["targets"]) == ["shop.example"] and lines(told["exclusions"]) == ["old.example"]  # on both sides: no target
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


# Nothing made wider, nothing lost ---------------------------------------------------------------------------------------------------
def told_of(*rows):
    return scope_import.read("\n".join(rows))


@pytest.mark.parametrize("line, target", [
    ("api-*.shop.example", "api-*.shop.example"), ("target-shop.com", "target-shop.com"), ("domain-name.com", "domain-name.com"), ("api-v2.shop.example", "api-v2.shop.example"), ("web.shop.example", "web.shop.example"),
    ("API: api-v2.shop.example", "api-v2.shop.example"), ("Web application - https://shop.example/", "https://shop.example/"), ("URL | https://shop.example/", "https://shop.example/"), ("_dmarc.shop.example", "_dmarc.shop.example")])
def test_a_label_is_a_word_and_not_a_part_of_a_name(line, target):
    assert lines(told_of(line)["targets"]) == [target]
    assert lines(told_of("*.shop.example", "Out of scope", line.replace("shop.example/", "shop.example"))["exclusions"])[:1] == [target.replace("shop.example/", "shop.example")]


@pytest.mark.parametrize("line, expected", [
    ("**https://github.com/shop/widgets**", []), ("(https://play.google.com/store/apps/details?id=com.shop)", []), ("itms-apps://itunes.apple.com/app/id123", []), ("market://details?id=com.shop", []),
    ("http(s)://shop.example/app/*", ["shop.example/app/*"]), ("https?://shop.example/app/*", ["shop.example/app/*"]), ("*://shop.example/app/*", ["shop.example/app/*"]), ("http(s)://shop.example", ["shop.example/"]),
    ("(https://shop.example/partner/)", ["https://shop.example/partner/"]), ("Link:https://shop.example/partner/", ["https://shop.example/partner/"]), ("_https://shop.example/partner/_", ["https://shop.example/partner/"]),
    ("*https://shop.example/partner/*", ["https://shop.example/partner/"]), ("<https://shop.example/partner/>", ["https://shop.example/partner/"]), ("`https://shop.example/partner/*`", ["https://shop.example/partner/*"]),
    ("https://shop.example/a,b", ["https://shop.example/a,b"]), ("ftp://shop.example/pub", ["shop.example:21"]), ("shop[.]example", ["shop.example"]), ("https://user@shop.example/", []), ("https://shop.example\\@evil.example/", [])])
def test_what_stands_round_an_address_never_widens_it(line, expected):
    assert lines(told_of(line)["targets"]) == expected


@pytest.mark.parametrize("line", ["https://shop.example/#/partners", "https://shop.example/#!/partners", "https://shop.example/?page_id=12", "https://shop.example/index.php?id=12", "https://shop.example?app=2"])
def test_a_page_named_after_the_question_mark_cannot_be_said(line):
    told = told_of(line)
    assert told["targets"] == [] and [row["why"] for row in told["left"]] == ["pattern"]


@pytest.mark.parametrize("line", ["com.acme.app", "com.acme.pro", "com.acme.dev", "com.acme.shop (Android)", "com.whatsapp", "io.acme.app", "SECURITY.md", "install.sh", "ASP.NET applications we host", "Node.js services", "index.php"])
def test_the_name_of_an_app_or_a_file_is_no_target(line):
    assert told_of(line)["targets"] == []


def test_of_two_cells_for_one_host_the_narrower_is_meant():
    assert lines(told_of("Shop.app\thttps://shop.app/checkout/*\tIn scope")["targets"]) == ["https://shop.app/checkout/*"]
    told = told_of("api.shop.example | https://docs.partner.example/api | In scope")
    assert lines(told["targets"]) == ["api.shop.example"] and told["left"] == [{"text": "https://docs.partner.example/api", "why": "words"}]


@pytest.mark.parametrize("line, closed", [
    ("blog.shop.example, support.shop.example (hosted by Zendesk)", ("blog.shop.example", "support.shop.example")), ("blog.shop.example or support.shop.example", ("blog.shop.example", "support.shop.example")),
    ("blog.shop.example / support.shop.example", ("blog.shop.example", "support.shop.example")), ("blog.shop.example/support.shop.example", ("blog.shop.example", "support.shop.example")),
    ("blog.shop.example (WordPress), support.shop.example (Zendesk)", ("blog.shop.example", "support.shop.example")), ("Blog\tblog.shop.example\tsupport.shop.example", ("blog.shop.example", "support.shop.example")),
    ("blog.shop.example|support.shop.example", ("blog.shop.example", "support.shop.example")), ("(blog|support).shop.example", ("blog.shop.example", "support.shop.example")),
    ("Our blog at blog.shop.example and the help desk, support.shop.example", ("blog.shop.example", "support.shop.example")), ("https://support.shop.example/?lang=en", ("support.shop.example",)),
    ("\u2717 support.shop.example", ("support.shop.example",)), ("support.shop.example \u2014 see https://help.example/shop", ("support.shop.example",))])
def test_every_address_of_a_line_that_is_out_of_scope_is_closed(line, closed):
    told = told_of("*.shop.example", "Out of scope", line)
    assert lines(told["targets"]) == ["*.shop.example"]
    for host in closed:
        assert not allowed(told, f"https://{host}/") and not allowed(told, f"https://{host}:8443/x"), host


@pytest.mark.parametrize("line, closed, open_", [
    ("203.0.113.5 to 203.0.113.50", "203.0.113.30", "203.0.113.51"), ("203.0.113.5 \u2014 203.0.113.50", "203.0.113.30", "203.0.113.51"), ("203.0.113.5 - 50", "203.0.113.30", "203.0.113.51"),
    ("203.0.113.5-203.0.113.20, 203.0.113.40-203.0.113.50", "203.0.113.45", "203.0.113.30"), ("203.0.113.0/255.255.255.192", "203.0.113.60", "203.0.113.70"), ("203.0.113.0 / 255.255.255.192", "203.0.113.60", "203.0.113.70"),
    ("203.0.113.xxx", "203.0.113.200", ""), ("203.0.113.*", "203.0.113.200", ""), ("203.0.113.5\u2013203.0.113.50 (the office)", "203.0.113.30", "203.0.113.51")])
def test_a_network_out_of_scope_is_closed_however_it_is_written(line, closed, open_):
    told = told_of("203.0.113.0/24", "Out of scope", line)
    assert not allowed(told, f"https://{closed}/") and (not open_ or allowed(told, f"https://{open_}/"))


def test_a_long_line_is_read_whole():
    names = [f"h{number}.shop.example" for number in range(150)]
    told = told_of("*.shop.example", "Out of scope", ", ".join(names))
    assert lines(told["exclusions"]) == names
    assert lines(told_of(", ".join(names))["targets"]) == names


def test_an_exception_in_a_line_closes_what_it_names():
    for line in ("*.shop.example (except admin.shop.example)", "*.shop.example (admin.shop.example is out of scope)", "*.shop.example (admin.shop.example \uc81c\uc678)", "*.shop.example, excluding admin.shop.example", "*.shop.example but not admin.shop.example", "*.shop.example (out of scope: admin.shop.example)",
                 "*.shop.example за исключением admin.shop.example", "*.shop.example; out of scope: admin.shop.example"):
        told = told_of(line)
        assert lines(told["targets"]) == ["*.shop.example"] and lines(told["exclusions"]) == ["admin.shop.example"], line
    # Nothing says why it stands there: the user is asked to look. Said to be one of them, it is.
    assert [row["why"] for row in told_of("*.shop.example (see admin.shop.example)")["watch"]] == ["beside"]
    assert lines(told_of("shop.example (partner.example)")["targets"]) == ["shop.example"] and lines(told_of("shop.example [partner.example]")["targets"]) == ["shop.example"]
    assert told_of("*.shop.example, including admin.shop.example")["watch"] == [] and told_of("*.shop.example (hosted at shop.herokuapp.com)")["watch"] == []
    # In HackerOne's table the exception stands in the instructions.
    told = scope_import.read(table(("*.shop.example", "WILDCARD", "All of it. Except for admin.shop.example, please.", "true")))
    assert lines(told["exclusions"]) == ["admin.shop.example"] and "Except for admin.shop.example" in told["words"][0]


def test_the_word_after_each_address_of_a_copied_table():
    cells = "shop.example\nURL\nIn scope\nCritical\n$500\nsupport.shop.example\nURL\nOut of scope\nNone\n$0"
    for tail in ("", "\nLoad more", "\n0 (0%)\nUpdated today", "\nDec 22, 2026"):
        told = scope_import.read(cells + tail)
        assert lines(told["targets"]) == ["shop.example"] and lines(told["exclusions"]) == ["support.shop.example"], tail
    more = scope_import.read(cells + "\npay.shop.example\nURL\nIn scope\nHigh\n$200")
    assert lines(more["targets"]) == ["shop.example", "pay.shop.example"] and not more["doubt"]


def test_a_closing_sentence_turns_nothing_round():
    told = told_of("Example Shop Bug Bounty Program", "Out of scope", "blog.shop.example", "In scope", "*.shop.example", "Social engineering and DoS are out of scope.")
    assert lines(told["targets"]) == ["*.shop.example"] and lines(told["exclusions"]) == ["blog.shop.example"] and "Social engineering and DoS are out of scope." in told["words"]


def test_a_side_that_cannot_be_told_is_out_of_scope_and_said():
    told = told_of("shop.example", "Out of scope", "blog.shop.example", "In scope", "XSS and SQL injection")
    assert told["targets"] == [] and told["doubt"]
    # One address, and what is not wanted in words: that is no doubt.
    plain = told_of("shop.example", "Out of scope", "Denial of service")
    assert lines(plain["targets"]) == ["shop.example"] and plain["words"] == ["Denial of service"] and not plain["doubt"]


def test_a_heading_with_the_addresses_on_its_line():
    told = told_of("In scope: shop.example, pay.example", "Out of scope: blog.shop.example, support.shop.example", "old.shop.example")
    assert lines(told["targets"]) == ["shop.example", "pay.example"] and lines(told["exclusions"]) == ["blog.shop.example", "support.shop.example", "old.shop.example"]
    told = told_of("*.shop.example", "support.shop.example is out of scope", "https://pay.example/")
    assert lines(told["targets"]) == ["*.shop.example", "https://pay.example/"] and lines(told["exclusions"]) == ["support.shop.example"]


# An exclusion that is changed or left out ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("targets, out, address, leads", [
    (["*.shop.example", "api.dev.shop.example"], "dev.shop.example", "https://db.dev.shop.example/", ()), (["*.shop.example", "api.dev.shop.example"], "dev.shop.example", "http://dev.shop.example:8080/", ()),
    (["api.shop.example", "203.0.113.0/24"], "*.shop.example", "https://dev.shop.example/", ("203.0.113.7",)), (["*.shop.example", "93.184.216.0/28"], "93.184.216.0/24", "https://vpn.shop.example/", ("93.184.216.77",)),
    (["*-api.shop.example", "test-api.shop.example"], "test*.shop.example", "https://test2-api.shop.example/", ()), (["*.shop.example", "api.shop.example:8443"], "shop.example:8443", "https://dev.shop.example:8443/", ()),
    (["www.shop.example", "203.0.113.0/24"], "shop.example", "https://shop.example:8443/", ("203.0.113.7",))])
def test_an_exclusion_is_not_given_up_where_that_opens_something(targets, out, address, leads):
    told = told_of(*targets, "Out of scope", out)
    assert not allowed(told, address, *leads)


def test_an_exclusion_over_a_listed_target_is_pointed_out():
    told = told_of("*.shop.example", "api.dev.shop.example", "Out of scope", "dev.shop.example")
    assert lines(told["exclusions"]) == ["dev.shop.example"] and told["closed"] == [{"target": "api.dev.shop.example", "by": "dev.shop.example"}]
    # An address of a sentence is closed only where that closes no target; the user is told of the other.
    told = told_of("app.shop.example", "Out of scope", "Other subdomains of shop.example")
    assert allowed(told, "https://app.shop.example/") and told["words"] == ["Other subdomains of shop.example"]
    told = told_of("app.shop.example", "*.shop.example", "Out of scope", "Reports about shop.example/blog and *.shop.example")
    assert [row["why"] for row in told["watch"]] == ["sentence"]


def test_an_address_out_of_scope_stays_closed_whatever_kind_it_is_said_to_be():
    told = scope_import.read(table(("*.shop.example", "WILDCARD", "", "true"), ("https://git.shop.example/", "SOURCE_CODE", "", "false"), ("iot.shop.example", "HARDWARE", "", "false"), ("com.shop.android", "GOOGLE_PLAY_APP_ID", "", "false")))
    assert not allowed(told, "https://git.shop.example/") and not allowed(told, "https://iot.shop.example/") and allowed(told, "https://api.shop.example/")
    told = told_of("github.com", "Out of scope", "https://github.com/settings/billing")
    assert allowed(told, "https://github.com/explore") and not allowed(told, "https://github.com/settings/billing/x")


# The files ------------------------------------------------------------------------------------------------------------------------------
def test_a_pattern_of_burp_is_taken_as_said_or_narrower_and_an_exclusion_as_said_or_wider():
    target = {"enabled": True, "host": r"^shop\.example$", "protocol": "https", "port": "^443$"}
    assert lines(scope_import.read(burp([{**target, "file": "^/$"}]))["targets"]) == [] and lines(scope_import.read(burp([{**target, "file": "^/app$"}]))["targets"]) == []
    whole = [{"enabled": True, "host": r"^(.*\.)?shop\.example$", "protocol": "any"}]
    told = scope_import.read(burp(whole, [{"enabled": True, "host": r"^dev\.shop\.example$", "protocol": "http"}, {"enabled": True, "host": r"^old\.shop\.example$", "protocol": "https", "port": "^8443$"}]))
    assert not allowed(told, "http://dev.shop.example:8080/") and not allowed(told, "https://dev.shop.example/") and not allowed(told, "https://old.shop.example:8443/") and not told["watch"]
    # What no line says is told, and what a line says in part is closed so far and told as well.
    told = scope_import.read(burp(whole, [{"enabled": True, "host": r"admin\.shop", "protocol": "any"}, {"enabled": True, "host": r"^shop\.example$", "file": "/logout.*", "protocol": "any"}]))
    assert not allowed(told, "https://shop.example/logout") and len(told["watch"]) == 2


@pytest.mark.parametrize("said", ["FALSCH", "FAUX", "ЛОЖЬ", "n", "-", "", "no", "0", "maybe"])
def test_only_a_clear_yes_puts_a_row_in_scope(said):
    told = scope_import.read(f"identifier,asset_type,eligible_for_submission\nshop.example,URL,true\nold.shop.example,URL,{said}")
    assert lines(told["targets"]) == ["shop.example"] and lines(told["exclusions"]) == ["old.shop.example"]


def test_a_broken_table_is_not_read_in_part():
    with pytest.raises(ValueError, match="programImportBroken"):
        scope_import.read(COLUMNS + '\nwww.shop.example,URL,"see the note,true,true\nold.shop.example,URL,,false,false')


def test_a_text_in_an_old_encoding(tmp_path, monkeypatch):
    monkeypatch.setattr(scope_import.locale, "getpreferredencoding", lambda _set=True: "cp1251")
    file = tmp_path / "scope.txt"
    file.write_bytes("*.shop.example\nВне области:\nadmin.shop.example".encode("cp1251"))
    told = scope_import.read(scope_import.text_of(file))
    assert lines(told["exclusions"]) == ["admin.shop.example"]


def test_a_large_or_a_strange_text_is_read_quickly():
    began = time.time()
    for text in ("just some plain words\n" * 60_000, "\n".join(f"line {number} of words" for number in range(60_000)), "(" * 200_000, "[a](" * 50_000, "a|b" * 60_000, "a.b," * 60_000, "x" * 1_000_000, "1.2.3.4-" * 50_000,
                 "(a|b).(c|d)" * 20_000, "- " * 100_000, "out of scope " * 20_000, "not a b c d e f g " * 20_000, "critical " * 50_000, "*.203.0.113.51\n*.shop.10\nshop.example"):
        scope_import.read(text)
    assert time.time() - began < 40
    with pytest.raises(ValueError, match="programImportLarge"):
        scope_import.read("words " * 400_000)


@pytest.mark.parametrize("targets, out, open_, shut", [
    (["https://www.shop.example/"], "https://shop.example", "https://www.shop.example/", "https://shop.example/"), (["https://admin.shop.example/"], "https://*.shop.example", "https://admin.shop.example/", "https://dev.shop.example/"),
    (["*.api.shop.example"], "*.shop.example", "https://v1.api.shop.example/", "https://dev.shop.example/"), (["https://help.shop.example/api/*"], "https://help.shop.example", "https://help.shop.example/api/1", "https://help.shop.example/faq"),
    (["https://shop.example/ups/one", "https://shop.example/ups/two"], "https://shop.example/ups/", "https://shop.example/ups/one", "https://shop.example/ups/three"), (["api.shop.example:8443"], "api.shop.example", "https://api.shop.example:8443/", "https://api.shop.example/")])
def test_everything_but_what_is_listed_is_out_of_scope(targets, out, open_, shut):
    """Said so by many programs: the targets, and the whole they are a part of as an exclusion. Nothing else of it is open anyway."""
    told = told_of(*targets, "Out of scope", out)
    assert allowed(told, open_) and not allowed(told, shut) and [(row["text"], row["why"]) for row in told["left"]] == [(out, "closed")]


@pytest.mark.parametrize("targets, out, shut", [
    (["dev.shop.example", "a.dev.shop.example"], "https://dev.shop.example/", "https://dev.shop.example/"), (["*.shop.example", "https://a.shop.example/"], "https://*.shop.example", "https://b.shop.example/"),
    (["https://shop.example/", "https://shop.example/ups/one"], "https://shop.example/ups/", "https://shop.example/ups/two"), (["https://shop.example/ups/*", "https://shop.example/ups/one/x"], "https://shop.example/ups/one", "https://shop.example/ups/one/y")])
def test_an_exclusion_inside_a_target_is_kept(targets, out, shut):
    told = told_of(*targets, "Out of scope", out)
    assert not allowed(told, shut)


def test_a_long_text_of_any_kind_is_read_in_a_moment():
    def many(piece, size=60_000):
        return "".join(piece.replace("%", str(at)) for at in range(size // len(piece)))
    for text in ("a" * 60_000, "ab:" * 20_000, "*" * 60_000 + "shop.example", "shop.example" + ")" * 60_000, "not-" + "a-" * 30_000, "In scope: " + many("a%.shop.example, "), "In scope\nshop.example " + "(" * 2000 + many("a%.shop.example "),
                 many("a%.shop.example\nOut of scope\nIn scope\n"), "In scope\nshop.example " + "x" * 60_000, "a." * 30_000 + "://x"):
        began = time.time()
        scope_import.read(text)
        assert time.time() - began < 6, text[:40]


@pytest.mark.parametrize("line", ["Everything is out of scope except www.shop.example", "Everything except www.shop.example is out of scope", "All other domains, except for www.shop.example, are not in scope", "\u0412\u0441\u0451, \u043a\u0440\u043e\u043c\u0435 www.shop.example, \u0432\u043d\u0435 \u043e\u0431\u043b\u0430\u0441\u0442\u0438"])
def test_all_but_one_out_of_scope_is_closed_and_said(line):
    told = scope_import.read("api.shop.example\n" + line)
    assert [row["rule"] for row in told["targets"]] == ["api.shop.example"] and [row["rule"] for row in told["exclusions"]] == ["www.shop.example"] and told["doubt"]


@pytest.mark.parametrize("line", ["Out of scope: www.shop.example", "Excluded: www.shop.example", "www.shop.example is out of scope", "*.shop.example except www.shop.example", "*.shop.example (except www.shop.example, which is out of scope)"])
def test_a_plain_word_leaves_no_doubt(line):
    assert not scope_import.read("api.shop.example\n" + line)["doubt"]
    assert scope_import.read("api.shop.example\nOut of scope\nEverything except www.shop.example")["doubt"]


# Tables that say yes and no -------------------------------------------------------------------------------------------------
def sides(text):
    told = scope_import.read(text)
    return lines(told["targets"]), lines(told["exclusions"]), told["doubt"]


@pytest.mark.parametrize("text", [
    "| Target | Type | In scope |\n|---|---|---|\n| app.shop.test | Web | Yes |\n| old.shop.test | Web | No |",
    "| Asset | Eligible |\n|:--|:-:|\n| app.shop.test | Yes |\n| old.shop.test | No |",
    "| Asset | In scope |\n|---|---|\n| app.shop.test | ✅ |\n| old.shop.test | ❌ |",
    "Asset | In scope?\n--- | ---\napp.shop.test | ✓\nold.shop.test | ✗",
    "Target\tType\tIn scope\napp.shop.test\tWeb\tYes\nold.shop.test\tWeb\tNo",
    "target,type,in_scope\napp.shop.test,web,true\nold.shop.test,web,false",
    "target,type,scope\napp.shop.test,web,in\nold.shop.test,web,out",
    "Target;In scope\napp.shop.test;yes\nold.shop.test;no",
    "Asset\tScope\napp.shop.test\tIn\nold.shop.test\tOut",
    "| Asset | Status |\n|---|---|\n| app.shop.test | In scope |\n| old.shop.test | Out of scope |",
    "| Host | Testing allowed |\n|---|---|\n| app.shop.test | yes |\n| old.shop.test | no |",
    "| Host | Out of scope |\n|---|---|\n| app.shop.test | no |\n| old.shop.test | yes |",
    "| Host | Excluded | Bounty |\n|---|---|---|\n| app.shop.test | | no |\n| old.shop.test | x | no |",
    "In scope\tOut of scope\napp.shop.test\told.shop.test",
    "| In scope | Out of scope |\n|---|---|\n| app.shop.test | old.shop.test |",
    "| Адрес | В области |\n|---|---|\n| app.shop.test | да |\n| old.shop.test | нет |",
    "| Ziel | Im Scope |\n|---|---|\n| app.shop.test | ja |\n| old.shop.test | nein |",
    "| 资产 | 范围内 |\n|---|---|\n| app.shop.test | 是 |\n| old.shop.test | 否 |",
    "Program notes\n\n| Asset | Eligible for submission | Eligible for bounty |\n|---|---|---|\n| app.shop.test | true | false |\n| old.shop.test | false | false |\n\nThank you!",
    '"target","in_scope","notes"\n"app.shop.test","yes","the shop, all of it"\n"old.shop.test","no","the old one, retired"',
])
def test_a_column_that_says_yes_and_no_tells_the_side(text):
    assert sides(text) == (["app.shop.test"], ["old.shop.test"], False)


@pytest.mark.parametrize("text", [
    "| Asset | Verified |\n|---|---|\n| app.shop.test | yes |\n| old.shop.test | no |",  # what of it? nobody can tell
    "app.shop.test\tWeb\tYes\nold.shop.test\tWeb\tNo",
    "app.shop.test: yes\nold.shop.test: no", "app.shop.test - yes\nold.shop.test - no", "app.shop.test (yes)\nold.shop.test (no)", "app.shop.test,web,true\nold.shop.test,web,false",
    "| Asset | In scope |\n|---|---|\n| app.shop.test | x |\n| old.shop.test | |", "| Asset | In scope |\n|---|---|\n| app.shop.test | yes |\n| old.shop.test | ? |",
    "| Asset | In scope |\n|---|---|\n| app.shop.test | yes |\n| old.shop.test | nope |", "| Asset | Out of scope |\n|---|---|\n| app.shop.test | no |\n| old.shop.test | yep |",
    "https://app.shop.test/,Web,yes\nold.shop.test,Web,no", "Asset\tIn scope\napp.shop.test\tx\nold.shop.test\t", "Asset\tIn scope\napp.shop.test\tx\nold.shop.test",
])
def test_a_no_that_may_be_about_anything_is_out_of_scope_and_said(text):
    targets, out, doubt = sides(text)
    assert [one.removeprefix("https://").rstrip("/") for one in targets] == ["app.shop.test"] and out == ["old.shop.test"] and doubt


@pytest.mark.parametrize("text", [
    "| Asset | Type | Bounty |\n|---|---|---|\n| app.shop.test | Web | Yes |\n| old.shop.test | Web | No |", "Asset\tAutomated scanning allowed\napp.shop.test\tyes\nold.shop.test\tno",
    "| Asset | Login needed |\n|---|---|\n| app.shop.test | yes |\n| old.shop.test | no |", "app.shop.test - no rate limits\nold.shop.test - not our newest one",
])
def test_a_no_about_something_else_takes_nothing_out(text):
    assert sides(text) == (["app.shop.test", "old.shop.test"], [], False)


def test_a_column_of_exceptions_closes_what_it_names():
    told = scope_import.read("| Asset | Exclusions |\n|---|---|\n| *.shop.test | admin.shop.test, /blog |\n| pay.test | |")
    assert lines(told["targets"]) == ["*.shop.test", "pay.test"] and lines(told["exclusions"]) == ["admin.shop.test"] and "/blog" in str(told["words"])


def test_text_after_a_table_goes_on_as_before():
    assert sides("## In scope\n| Asset | Type |\n|---|---|\n| app.shop.test | Web |\n\n## Out of scope\n| Asset | Type |\n|---|---|\n| old.shop.test | Web |\nDenial of service") == (["app.shop.test"], ["old.shop.test"], False)
    assert sides("| Asset | In scope |\n|---|---|\n| app.shop.test | yes |\n\nOut of scope\n- old.shop.test") == (["app.shop.test"], ["old.shop.test"], False)


@pytest.mark.parametrize("line", [
    "- ~~old.shop.test~~", "~~https://old.shop.test/~~ - closed", "old.shop.test ❌", "old.shop.test (retired, please leave it alone)", "old.shop.test - removed from the program in 2025", "old.shop.test (paused)",
    "old.shop.test – decommissioned", "old.shop.test (deprecated)", "old.shop.test - leave it alone, please", "old.shop.test (удалён из программы)", "old.shop.test — приостановлен", "old.shop.test (abgeschaltet)",
    "old.shop.test (retiré du programme)", "old.shop.test (suspendido)", "old.shop.test（已下线）", "old.shop.test (no longer ours)",
])
def test_what_is_struck_through_or_gone_is_no_target(line):
    targets, out, _doubt = sides(f"In scope\napp.shop.test\n{line}")
    assert targets == ["app.shop.test"] and [one.removeprefix("https://").rstrip("/") for one in out] == ["old.shop.test"]


@pytest.mark.parametrize("line", ["new.shop.test (deprecated, but still in scope)", "new.shop.test - удалённый доступ сотрудников", "new.shop.test - the page for removed items"])
def test_a_word_that_only_sounds_like_it_takes_nothing_out(line):
    assert sides(f"In scope\napp.shop.test\n{line}")[0] == ["app.shop.test", "new.shop.test"]


@pytest.mark.parametrize("heading", ["Known issues", "Useful links", "References:", "## Resources", "Contact us", "Safe harbor", "Disclosure policy", "Hall of fame", "Полезные ссылки", "Контакты", "Links utiles"])
def test_an_address_under_a_heading_of_something_else_is_no_target(heading):
    told = scope_import.read(f"In scope\napp.shop.test\n{heading}\nhttps://docs.vendor.test/api\nOut of scope\nold.shop.test")
    assert lines(told["targets"]) == ["app.shop.test"] and lines(told["exclusions"]) == ["old.shop.test"] and "docs.vendor.test" in str(told["left"])


def test_the_commas_and_brackets_of_other_scripts_part_addresses_too():
    assert sides("测试范围\napp.shop.test，api.shop.test（主站）\n范围外：old.shop.test。") == (["app.shop.test", "api.shop.test"], ["old.shop.test"], False)
    assert sides("ضمن النطاق\napp.shop.test، api.shop.test\nخارج النطاق\nold.shop.test؛") == (["app.shop.test", "api.shop.test"], ["old.shop.test"], False)


@pytest.mark.parametrize("yes, no", [("yes", "no"), ("sí", "no"), ("sim", "não"), ("oui", "non"), ("ja", "nein"), ("tak", "nie"), ("да", "нет"), ("так", "ні"), ("có", "không"), ("是", "否"), ("예", "아니오"), ("نعم", "لا"), ("हाँ", "नहीं"), ("হ্যাঁ", "না"), ("ہاں", "نہیں"),
                                      ("true", "false"), ("Y", "N"), ("1", "0"), ("✔️", "✖️")])
def test_yes_and_no_in_every_language_of_the_app(yes, no):
    for table_ in (f"Asset\tIn scope\napp.shop.test\t{yes}\nold.shop.test\t{no}", f"Asset,Eligible,Bounty\napp.shop.test,{yes},{no}\nold.shop.test,{no},{no}", f"| Asset | Out of scope |\n|---|---|\n| app.shop.test | {no} |\n| old.shop.test | {yes} |"):
        assert sides(table_) == (["app.shop.test"], ["old.shop.test"], False), table_


def test_what_a_column_says_beside_yes_is_told():
    told = scope_import.read("| Asset | Scope |\n|---|---|\n| app.shop.test | only the login page |\n| api.shop.test | yes, all of it |")
    assert [(row["rule"], row["note"]) for row in told["targets"]] == [("app.shop.test", "only the login page"), ("api.shop.test", "")]


# Other shapes of the same lists -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    '{"in_scope": ["app.shop.test"], "out_of_scope": ["old.shop.test"]}', '[{"asset": "app.shop.test", "in_scope": true}, {"asset": "old.shop.test", "in_scope": false}]',
    '{"program": "Shop", "scope": {"in": [{"target": "app.shop.test", "note": "see https://docs.other.test"}], "out": [{"target": "old.shop.test"}]}}', '{"assets": [{"identifier": "app.shop.test", "eligible_for_submission": true}, {"identifier": "old.shop.test", "eligible_for_submission": false}]}',
    "in_scope:\n  - app.shop.test\nout_of_scope:\n  - old.shop.test", "- asset: app.shop.test\n  in_scope: true\n- asset: old.shop.test\n  in_scope: false",
    "<ul><li>app.shop.test</li>\n<li><del>old.shop.test</del></li></ul>", "<h2>In scope</h2><p>app.shop.test</p><h2>Out of scope</h2><p>old.shop.test<br></p>",
    "<table><tr><th>Asset</th><th>In scope</th></tr><tr><td>app.shop.test</td><td>Yes</td></tr><tr><td>old.shop.test</td><td>No</td></tr></table>",
    "<!doctype html><html><head><style>.a{b:c}</style><script>var x = 'cdn.other.test';</script></head><body><table>\n<tr>\n<td>app.shop.test</td>\n<td>In&nbsp;scope</td>\n</tr>\n<tr>\n<td>old.shop.test</td>\n<td>Out of scope</td>\n</tr>\n</table></body></html>",
    "В области\napp.shop.test\nИсключённые домены\nold.shop.test", "app.shop.test\nold.shop.test (исключён)",
])
def test_the_same_lists_in_other_shapes(text):
    assert sides(text) == (["app.shop.test"], ["old.shop.test"], False)


def test_a_list_with_plus_and_minus():
    assert sides("+ app.shop.test\n+ api.shop.test\n- old.shop.test") == (["app.shop.test", "api.shop.test"], ["old.shop.test"], True)
    assert sides("- app.shop.test\n- old.shop.test") == (["app.shop.test", "old.shop.test"], [], False)


def test_a_table_of_commas_whose_no_is_about_something_else():
    assert sides("asset,waf\napp.shop.test,true\nold.shop.test,false") == (["app.shop.test", "old.shop.test"], [], False)


@pytest.mark.parametrize("remark", ["read-only testing", "(read only, do not write)", "только чтение", "lecture seule", "只读"])
def test_an_address_that_may_only_be_read_is_said_to_be_so(remark):
    """No line holds that: the user has to see it, and the agent to read it."""
    told = scope_import.read(f"app.shop.test\nold.shop.test - {remark}")
    assert lines(told["targets"]) == ["app.shop.test", "old.shop.test"] and [row["why"] for row in told["watch"]] == ["reading"]
    assert "old.shop.test" in told["watch"][0]["text"] and "old.shop.test" in told["words"][0]
