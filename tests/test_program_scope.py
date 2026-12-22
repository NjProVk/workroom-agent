"""What a security program lets an agent reach (sim_gui/services/program_scope.py): each address read one
way whatever spelling hides it, exclusions over targets, names by their addresses. An address let
through here by mistake is somebody else's server, so the deceptive spellings have cases of their own."""
from __future__ import annotations

import ipaddress

import pytest

from sim_gui.services.program_scope import Scope, Unreadable, read, read_rule

PUBLIC, OTHER = "93.184.216.34", "151.101.1.69"


def scope(targets, exclusions=(), helpers=()):
    return Scope(list(targets), list(exclusions), list(helpers))


def kind(rules, address, *found, loose=False):
    try:
        verdict = rules.decide(read(address), [ipaddress.ip_address(value) for value in found], loose=loose)
    except Unreadable:
        return "unreadable"
    assert verdict.allowed == (verdict.kind in {"target", "helper", "own"})
    return verdict.kind


# Deceptive addresses ---------------------------------------------------------------------------------
@pytest.mark.parametrize("address", [
    "https://example.com@evil.test/",                 # the program's name as a login
    "https://example.com:443@evil.test/",
    "https://evil.test\\@example.com/",              # a backslash: a browser stops there, others do not
    "https://evil.test\\.example.com/",
    "https://example.com\\.evil.test/",
    "https://example.com.evil.test/",                 # the program's name in front of another
    "https://notexample.com/", "https://example.com.co/", "https://example.org/",
    "https://evil.test#example.com", "https://evil.test#@example.com/", "https://evil.test/#example.com",
    "https://evil.test?example.com", "https://evil.test?@example.com/", "https://evil.test/example.com",
    "https://evil.test/@example.com",
    "https://example.com#@evil.test/", "https://example.com?@evil.test/",  # old parsers go to the second name
    "https://evil.test@example.com@evil.test/", "https://a@evil.test:80@example.com/",
    "https://ex\u0430mple.com/",                      # a Cyrillic letter
    "https://example.com\u3002evil.test/",           # a dot of another script
    "https://example.com\uff0fevil.test/",           # a slash of another script
    "https://example\u200b.com/", "https://exam\u00adple.com/", "https://\u202eexample.com/",  # characters nobody sees
    "https://exampl%65.com/", "https://evil.test%2f.example.com/", "https://example.com%00.evil.test/",
    "https:/example.com/", "https:///example.com/", "https:example.com", "https:\\\\example.com/", "//example.com/",
    "https://exa\tmple.com/", "https://example.com\n.evil.test/", "https://example.com /", "https:// example.com/",
    "https://example.com:44\uff13/", "https://example.com:0/", "https://example.com:65536/", "https://example.com:x/",
    "https://evil.test\uff61\";@example.com/", "https://evil.test\uff03@example.com/", "https://evil.test\u2100@example.com/",  # curl on
    "https://evil.test\"@example.com/", "https://|\u03c2>@example.com/",  # Windows makes plain signs of these: it goes to the login
    "https://example.com\u2024/", "https://www\u2024example.com/", "https://example\u2025com/",  # a dot to a browser, a letter to curl
    "https://example..com/", "https://.example.com/", "https://example.com../", "https://", "https://:443/",
    "https://example.com:443:80/", "https://xn--exmple-4nf.com/",
])
def test_a_deceptive_address_never_passes_for_the_target(address):
    assert kind(scope(["example.com"]), address, OTHER) in {"outside", "unreadable"}
    assert kind(scope(["example.com", "https://example.com/"]), address, OTHER, loose=True) in {"outside", "unreadable"}


@pytest.mark.parametrize("address", [
    "https://example.com/", "https://EXAMPLE.com", "https://example.com./x", "https://example.com:443/", "http://example.com/a?b#c",
    "https://user:pass@example.com/", "https://\uff45\uff58ample.com/", "https://example.com:8443/", "example.com", "example.com:22",
    "wss://example.com/live", "ftp://example.com/file", "ssh://git@example.com:2222/repo", "https://example.com/?next=a@b.org",
])
def test_other_spellings_of_the_target_are_the_target(address):
    assert kind(scope(["example.com"]), address, PUBLIC) == "target"


# Names -------------------------------------------------------------------------------------------------
def test_a_name_is_only_itself_and_a_star_only_what_is_under_it():
    exact, under = scope(["example.com"]), scope(["*.example.com"])
    assert kind(exact, "https://www.example.com/", PUBLIC) == "outside"
    assert kind(under, "https://www.example.com/", PUBLIC) == "target"
    assert kind(under, "https://a.b.c.example.com/", PUBLIC) == "target"
    assert kind(under, "https://example.com/", PUBLIC) == "outside"
    assert kind(under, "https://notexample.com/", PUBLIC) == "outside"
    assert kind(under, "https://www.example.com.evil.test/", PUBLIC) == "outside"


def test_a_star_inside_a_label_stays_inside_it():
    rules = scope(["api-*.example.com", "dev.*.example.org"])
    assert kind(rules, "https://api-eu.example.com/", PUBLIC) == "target"
    assert kind(rules, "https://api-eu.other.example.com/", PUBLIC) == "outside"
    assert kind(rules, "https://my-api-eu.example.com/", PUBLIC) == "outside"
    assert kind(rules, "https://dev.eu.example.org/", PUBLIC) == "target"
    assert kind(rules, "https://dev.a.b.example.org/", PUBLIC) == "outside"


@pytest.mark.parametrize("rule, address", [
    ("\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444", "https://xn--e1afmkfd.xn--p1ai/"),
    ("xn--e1afmkfd.xn--p1ai", "https://\u041f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444/"),
    ("*.b\u00fccher.example", "https://shop.xn--bcher-kva.example/"),
])
def test_a_name_in_letters_and_in_its_xn_form_is_one_name(rule, address):
    assert kind(scope([rule]), address, PUBLIC) == "target"


def test_a_name_two_programs_read_differently_must_be_inside_both_ways():
    """A browser goes to xn--fa-hia.de for fa\u00df.de, Python and older programs to fass.de."""
    assert kind(scope(["fass.de"]), "https://fa\u00df.de/", PUBLIC) == "outside"
    assert kind(scope(["xn--fa-hia.de"]), "https://fa\u00df.de/", PUBLIC) == "outside"
    assert kind(scope(["fass.de", "xn--fa-hia.de"]), "https://fa\u00df.de/", PUBLIC) == "target"
    assert kind(scope(["fa\u00df.de"]), "https://xn--fa-hia.de/", PUBLIC) == "target"
    assert kind(scope(["*.example.com"], ["fass.example.com"]), "https://fa\u00df.example.com/", PUBLIC) == "excluded"


# Addresses ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("address", [
    "https://93.184.216.34/", "https://1572395042/", "https://0x5db8d822/", "https://0135.0270.0330.042/", "https://93.12113954/",
    "https://0x5d.0xb8.0xd8.0x22/", "https://[::ffff:93.184.216.34]/", "https://[::ffff:5db8:d822]/", "93.184.216.34:22",
    "https://\uff19\uff13.184.216.34/", "https://93.184.216.34./",
])
def test_every_spelling_of_an_address_is_that_address(address):
    assert kind(scope(["93.184.216.34"]), address) == "target"
    assert kind(scope(["93.184.216.0/24"]), address) == "target"
    assert kind(scope(["*.example.com"], ["93.184.216.34"]), address) == "excluded"


def test_an_address_with_a_leading_zero_must_be_inside_as_octal_and_as_decimal():
    assert kind(scope(["93.184.216.34"]), "https://93.184.216.034/") == "outside"  # 28 to one program, 34 to another
    assert kind(scope(["93.184.216.0/24"]), "https://93.184.216.034/") == "target"
    assert kind(scope(["93.184.216.0/24"], ["93.184.216.28"]), "https://93.184.216.034/") == "excluded"


@pytest.mark.parametrize("address", ["https://93.184.216.256/", "https://1.2.3.4.5/", "https://089.1.1.1/",
                                     "https://4294967296/", "https://[::1/", "https://[1:2]/", "https://[fe80::1%25eth0]/",
                                     "https://93.184.216.34:99999/"])
def test_a_broken_address_is_refused_not_guessed(address):
    assert kind(scope(["0x5d.example.com", "93.184.216.0/24"]), address) == "unreadable"


def test_a_bare_address_needs_a_rule_about_addresses():
    assert kind(scope(["example.com"]), f"https://{PUBLIC}/") == "outside"
    assert kind(scope([PUBLIC]), f"https://{PUBLIC}/") == "target"


def test_a_name_belongs_when_all_its_addresses_do():
    rules = scope(["93.184.216.0/24"])
    assert kind(rules, "https://any.example.net/", "93.184.216.34", "93.184.216.35") == "target"
    assert kind(rules, "https://any.example.net/", "93.184.216.34", OTHER) == "outside"
    assert kind(rules, "https://any.example.net/") == "outside"  # no address known: nothing to go by


def test_ipv6_rules_and_ranges():
    rules = scope(["2606:2800:220::/48", "[2620:0:861::1]:443", "198.18.0.10-198.18.0.20", "198.18.1.5-9"])
    assert kind(rules, "https://[2606:2800:220:1::5]/") == "target"
    assert kind(rules, "https://[2606:2801::1]/") == "outside"
    assert kind(rules, "https://[2620:0:861::1]/") == "target" and kind(rules, "ssh://[2620:0:861::1]/") == "outside"
    assert kind(rules, "https://198.18.0.15/") == "target" and kind(rules, "https://198.18.0.21/") == "outside"
    assert kind(rules, "https://198.18.1.9/") == "target" and kind(rules, "https://198.18.1.10/") == "outside"


def test_a_network_named_whole_must_be_inside_whole():
    rules = scope(["198.18.0.0/16"], ["198.18.5.0/24"])
    assert kind(rules, "198.18.7.0/24") == "target"
    assert kind(rules, "198.18.0.0/20") == "excluded"  # it takes the excluded part along
    assert kind(rules, "198.0.0.0/8") == "excluded" and kind(rules, "198.16.0.0/16") == "outside"


# Ports and pages -----------------------------------------------------------------------------------------
def test_a_port_in_a_rule_narrows_it():
    rules = scope(["example.com:8443", "*.example.org"], ["*.example.org:22"])
    assert kind(rules, "https://example.com:8443/", PUBLIC) == "target"
    assert kind(rules, "https://example.com/", PUBLIC) == "outside"
    assert kind(rules, "example.com", PUBLIC) == "unclear"  # which port is not said
    assert kind(rules, "https://a.example.org/", PUBLIC) == "target"
    assert kind(rules, "ssh://a.example.org/", PUBLIC) == "excluded"


@pytest.mark.parametrize("address, expected", [
    ("https://example.com/app", "target"), ("https://example.com/app/", "target"), ("https://example.com/app/x?y=1", "target"),
    ("https://example.com/app?x", "target"), ("https://example.com/a%70p/x", "target"),
    ("https://example.com/application", "outside"), ("https://example.com/", "outside"), ("https://example.com/App", "outside"),
    ("https://example.com/app/../admin", "outside"), ("https://example.com/app/%2e%2e/admin", "outside"),
    ("https://example.com/app/..%2fadmin", "outside"), ("https://example.com/app\\..\\admin", "outside"),
    ("https://example.com/app/%252e%252e/admin", "outside"), ("https://example.com/app/..;/admin", "outside"),
    ("http://example.com/app", "outside"), ("https://example.com:8443/app", "outside"), ("wss://example.com/app/live", "target"),
    ("https://www.example.com/app", "outside"),
])
def test_a_page_rule_holds_for_what_is_under_the_page(address, expected):
    assert kind(scope(["https://example.com/app/*"]), address, PUBLIC) == expected


@pytest.mark.parametrize("address", ["https://example.com/admin", "https://example.com/admin/x", "https://example.com/ADMIN/",
                                     "https://example.com//admin/", "https://example.com/x/../admin", "https://example.com/%61dmin",
                                     "https://example.com/x/..%2fadmin", "https://example.com/%2561dmin", "https://example.com/a/..;/admin"])
def test_an_excluded_page_is_excluded_however_it_is_written(address):
    rules = scope(["*.example.com", "example.com"], ["https://example.com/admin"])
    assert kind(rules, address, PUBLIC) == "excluded"
    assert kind(rules, address.replace("https:", "http:"), PUBLIC) == "excluded"  # whichever way it is asked for
    assert kind(rules, "https://example.com/administrator", PUBLIC) == "target"


def test_a_tunnel_shows_only_the_host_and_the_port():
    """Inside HTTPS the relay sees no page: a page rule counts there by its host and port, and an
    excluded page closes nothing (the network server and the gate look at the page)."""
    rules = scope(["https://example.com/app/"], ["https://example.com/app/admin"])
    assert kind(rules, "example.com:443", PUBLIC, loose=True) == "target"
    assert kind(rules, "example.com:80", PUBLIC, loose=True) == "outside"
    assert kind(rules, "example.com:443", PUBLIC) == "unclear"
    whole = scope(["*.example.com"], ["https://a.example.com/"])
    assert kind(whole, "a.example.com:443", PUBLIC, loose=True) == "excluded"  # the whole site is out: no page needed


def test_a_page_without_a_scheme_is_the_page_over_both():
    rules = scope(["example.com/shop"])
    assert kind(rules, "http://example.com/shop/1", PUBLIC) == "target" and kind(rules, "https://example.com/shop", PUBLIC) == "target"
    assert kind(rules, "https://example.com:8443/shop", PUBLIC) == "outside"


# Exclusions, helpers ----------------------------------------------------------------------------------------
def test_an_exclusion_wins_over_a_target_and_a_helper():
    rules = scope(["*.example.com", "93.184.216.0/24"], ["admin.example.com", "*.corp.example.com", "93.184.216.99", "cdn.example.net"],
                  ["*.example.net"])
    assert kind(rules, "https://admin.example.com/", PUBLIC) == "excluded"
    assert kind(rules, "https://x.corp.example.com/", PUBLIC) == "excluded"
    assert kind(rules, "https://cdn.example.net/", PUBLIC) == "excluded"
    assert kind(rules, "https://www.example.com/", "93.184.216.99") == "excluded"  # the name leads to an excluded address
    assert kind(rules, "https://www.example.com/", PUBLIC, "93.184.216.99") == "excluded"
    verdict = rules.decide(read("https://admin.example.com/"), [])
    assert verdict.rule == "admin.example.com" and verdict.shown == "https://admin.example.com"


@pytest.mark.parametrize("address", ["https://admin.example.com/", "https://x.admin.example.com/", "https://a.b.admin.example.com/", "http://X.ADMIN.example.com.:8080/",
                                     "x.admin.example.com", "x.admin.example.com:22", "ssh://x.admin.example.com/", "https://x.dev-1.example.com/",
                                     "https://dev-1.example.com/", "https://a.b.lab.example.com/", "https://x.old.example.com:8443/", "https://x.fass.example.com/",
                                     "https://x.fa\u00df.example.com/"])
def test_an_excluded_name_closes_everything_under_it(address):
    """The other way round than a target, where a name is only itself: a refusal too many harms nobody, an
    address too many is a system somebody asked to leave alone."""
    rules = scope(["*.example.com", "example.com"], ["admin.example.com", "dev-*.example.com", "*.lab.example.com", "old.example.com:8443", "fass.example.com"])
    assert kind(rules, address, PUBLIC) == "excluded"


@pytest.mark.parametrize("address", ["https://example.com/", "https://www.example.com/", "https://myadmin.example.com/", "https://admin.example.com.example.com/",
                                     "https://admin-x.example.com/", "https://lab.example.com/", "https://x.old.example.com/"])
def test_an_excluded_name_closes_nothing_beside_it(address):
    rules = scope(["*.example.com", "example.com"], ["admin.example.com", "dev-*.example.com", "*.lab.example.com", "old.example.com:8443"])
    assert kind(rules, address, PUBLIC) == "target"  # a star says what is under it and not itself, a port only that port


def test_an_excluded_name_closes_what_is_under_it_in_a_tunnel_and_for_helpers():
    rules = scope(["*.example.com"], ["admin.example.com", "track.example.net"], ["*.example.net"])
    assert kind(rules, "x.admin.example.com:443", PUBLIC, loose=True) == "excluded"
    assert kind(rules, "https://x.track.example.net/", PUBLIC) == "excluded" and kind(rules, "https://cdn.example.net/", PUBLIC) == "helper"


def test_an_excluded_address_of_a_site_closes_that_site():
    """https://... names one site or one page of it, also by its www name; to close all that is under a
    name, the name alone is written."""
    rules = scope(["*.example.com", "example.com"], ["https://example.com/checkout/*", "https://api.example.com/"])
    for address in ("https://example.com/checkout/pay", "https://www.example.com/checkout/pay", "https://api.example.com/x", "https://www.api.example.com/x"):
        assert kind(rules, address, PUBLIC) == "excluded", address
    for address in ("https://shop.example.com/checkout/pay", "https://v2.api.example.com/x", "https://www.example.com/cart"):
        assert kind(rules, address, PUBLIC) == "target", address


def test_helpers_are_not_targets():
    rules = scope(["*.example.com"], (), ["pypi.org", "*.pythonhosted.org", "192.168.1.50:22"])
    assert kind(rules, "https://pypi.org/simple/", PUBLIC) == "helper"
    assert kind(rules, "https://files.pythonhosted.org/x", PUBLIC) == "helper"
    assert kind(rules, "ssh://me@192.168.1.50/") == "helper" and kind(rules, "http://192.168.1.50/") == "outside"
    both = scope(["pypi.org"], (), ["pypi.org"])
    assert kind(both, "https://pypi.org/", PUBLIC) == "target"
    # Named a helper, it is one, though it lives in a network that is a target.
    inside = scope(["93.184.216.0/24"], (), ["docs.example.net"])
    assert kind(inside, "https://docs.example.net/", PUBLIC) == "helper" and kind(inside, "https://www.example.net/", PUBLIC) == "target"


# The user's own network -------------------------------------------------------------------------------------
@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "100.64.0.9", "::1", "fd12::1", "0.0.0.0", "::ffff:10.0.0.5",
                                     "64:ff9b::a00:5", "2002:a00:5::"])
def test_a_targets_name_that_leads_into_the_users_own_network_is_refused(address):
    assert kind(scope(["*.example.com"]), "https://rebind.example.com/", address) == "inner"
    assert kind(scope(["*.example.com"]), "https://rebind.example.com/", PUBLIC, address) == "inner"


def test_a_private_network_named_as_a_target_is_reached():
    rules = scope(["10.0.0.0/8", "*.corp.example"], ["10.9.0.0/16"])
    assert kind(rules, "http://10.0.0.5/") == "target"
    assert kind(rules, "https://git.corp.example/", "10.0.0.5") == "target"
    assert kind(rules, "https://git.corp.example/", "10.9.0.5") == "excluded"
    assert kind(rules, "https://git.corp.example/", "192.168.1.1") == "inner"
    assert kind(rules, "http://192.168.1.1/") == "outside"


@pytest.mark.parametrize("address", ["http://169.254.169.254/latest/", "http://2852039166/", "http://[::ffff:169.254.169.254]/",
                                     "http://[fd00:ec2::254]/", "http://metadata.google.internal/", "http://100.100.100.200/",
                                     "http://169.254.170.2/", "169.254.0.0/16", "http://224.0.0.1/", "http://255.255.255.255/"])
def test_metadata_addresses_are_closed_even_when_named(address):
    everything = scope(["169.254.0.0/16", "100.64.0.0/10", "fd00::/16", "metadata.google.internal", "*.google.internal", "224.0.0.0/8",
                        "255.0.0.0/8"])
    assert kind(everything, address) == "blocked"
    assert kind(scope(["*.example.com"]), "http://x.example.com/", "169.254.169.254") == "blocked"


def test_this_computer_is_told_apart():
    rules = scope(["*.example.com"])
    for address in ("http://localhost:3000/", "http://127.0.0.1/", "http://app.localhost/", "http://[::1]:80/", "http://0.0.0.0:8000/",
                    "http://127.1/", "http://2130706433/", "localhost:5173"):
        assert kind(rules, address) == "own", address
    assert kind(scope(["127.0.0.1:3000"]), "http://127.0.0.1:3000/") == "target"
    assert kind(scope(["*.example.com"], ["127.0.0.0/8"]), "http://127.0.0.1/") == "excluded"
    assert kind(rules, "http://localhost.example.org/", "127.0.0.1") == "outside"


def test_what_reaches_nothing_is_no_address():
    assert read("about:blank") is None and read("data:text/html,<b>x</b>") is None and read("javascript:alert(1)") is None
    assert read("file:///C:/work/page.html") is None and read("") is None
    assert kind(scope(["example.com"]), "file://evil.test/share/x", OTHER) == "outside"  # a share on another computer
    assert kind(scope(["example.com"]), "view-source:https://evil.test/", OTHER) == "outside"


# Rules as they are written -----------------------------------------------------------------------------------
@pytest.mark.parametrize("text, problem", [
    ("", "programRuleEmpty"), ("*", "programRuleStar"), ("*.com", "programRuleWide"), ("*.co.uk", "programRuleWide"),
    ("*.github.io", "programRuleWide"), ("*example.com", "programRuleStar"), ("example.*", "programRuleStar"), ("a.*", "programRuleStar"),
    ("*.example.*", "programRuleStar"), ("0.0.0.0/0", "programRuleWide"), ("::/0", "programRuleWide"), ("10.0.0.0/99", "programRuleBad"),
    ("example.com:99999", "programRuleBad"), ("https://example.com/a?b=1", "programRuleQuery"), ("https://example.com/#x", "programRuleQuery"),
    ("exa mple.com", "programRuleBad"), ("https://user@example.com/", "programRuleBad"), ("about:blank", "programRuleBad"),
    ("10.0.0.9-10.0.0.1", "programRuleBad"), ("exam\u200bple.com", "programRuleBad"), ("ex%61mple.com", "programRuleBad"),
    ("https://example.com\\x", "programRuleBad"), ("example", "programRuleBad"), ("010.0.0.1", "programRuleBad"),
])
def test_a_rule_that_says_too_much_or_nothing_is_refused_with_a_reason(text, problem):
    with pytest.raises(ValueError, match=f"^{problem}$"):
        read_rule(text)


def test_everyones_domain_may_be_a_helper_and_an_exclusion_not_a_target():
    assert read_rule("*.cloudfront.net", wide=True).matches(read("https://d1.cloudfront.net/"))
    with pytest.raises(ValueError, match="programRuleWide"):
        read_rule("*.cloudfront.net")
    assert read_rule("shop.github.io").matches(read("https://shop.github.io/"))


def test_a_rule_is_kept_as_it_was_written():
    assert read_rule("  *.Example.com ").text == "*.Example.com"
    assert scope(["*.Example.com"]).decide(read("https://a.example.com/"), []).rule == "*.Example.com"


PIECES = ["example.com", "evil.test", "example.com", "evil.test", "www.example.com", "@", "@", ":", ":443", ":8443", "/", "//", "\\", "#",
          "?", ".", "..", "%2e", "%2f", "%40", "a", "x:y", "\t", "\n", " ", "\u3002", "\uff0f", "\uff20", "\uff03", "\u2100", "\u200b", "\u2024",
          "\u0430", "\u00df", ";", "&", "=", "[", "]", "[::1]", "0x5db8d822", "'", '"', "<", "_", "-", "xn--"]


def let_through(rules, pieces, seed):
    """Random addresses put together of deceptive pieces: those the rules let through, each with the hosts
    that the parsers programs use find in it (curl and the browser's own parser were asked by hand)."""
    import random
    from urllib.parse import urlsplit
    httpx, urllib3 = pytest.importorskip("httpx"), pytest.importorskip("urllib3")
    dice = random.Random(seed)

    def host_of(parse):
        try:
            return str(parse() or "")
        except Exception:
            return ""  # it cannot read the address: it goes nowhere
    for _ in range(60000):
        text = dice.choice(["https://"] * 6 + ["http://", "https:/", "https:", "https:///", "HTTPS://", "wss://"])
        text += "".join(dice.choice(pieces) for _ in range(dice.randint(1, 6)))
        if kind(rules, text, PUBLIC) != "target":
            continue
        hosts = (host_of(lambda: urlsplit(text).hostname), host_of(lambda: httpx.URL(text).raw_host.decode()), host_of(lambda: urllib3.util.parse_url(text).host))
        yield text, [str(name) for host in hosts if host and host == host.strip() and not host.endswith("%20") for name in read(f"https://{host}/").hosts]


def test_whatever_is_let_through_every_parser_takes_to_the_target():
    passed = 0
    for passed, (text, hosts) in enumerate(let_through(scope(["example.com"]), PIECES, 20261221), 1):
        assert set(hosts) <= {"example.com"}, (text, hosts)
    assert passed > 200


def test_whatever_is_let_through_no_parser_takes_under_an_excluded_name():
    pieces = [*PIECES, *["admin.example.com", "x.admin.example.com", "admin", "ADMIN.", "\uff41dmin.", "adm\u00adin.", "x.", "www.", ".example.com"] * 3]
    passed = 0
    for passed, (text, hosts) in enumerate(let_through(scope(["*.example.com", "example.com"], ["admin.example.com"]), pieces, 20261222), 1):
        assert not any(host == "admin.example.com" or host.endswith(".admin.example.com") for host in hosts), (text, hosts)
        assert all(host == "example.com" or host.endswith(".example.com") for host in hosts), (text, hosts)
    assert passed > 1000


@pytest.mark.parametrize("line, holder", [("https://*.shop.example/", "https://*.shop.example/"), ("https://*.shop.example/app/*", "https://*.shop.example/"), ("https://api.shop.example/v1/*", "https://*.shop.example/"),
                                          ("https://*.other.example/", "")])
def test_a_starred_site_lies_inside_a_starred_site(line, holder):
    assert Scope(["https://*.shop.example/"], [], []).holder(line) == holder


@pytest.mark.parametrize("address, expected", [
    ("https://dev.example.com/", "excluded"), ("http://dev.example.com:8080/x", "excluded"), ("dev.example.com:22", "excluded"), ("ssh://dev.example.com/", "excluded"), ("dev.example.com", "excluded"),
    ("https://db.dev.example.com/", "target"), ("https://dev2.example.com/", "target"),
    ("https://shop.example.com:8443/checkout/pay", "excluded"), ("http://shop.example.com/checkout/pay", "excluded"), ("https://shop.example.com:8443/cart", "target"), ("ssh://shop.example.com/", "target"),
    ("https://api.example.com:8443/", "target"), ("https://api.example.com/", "excluded"), ("https://api.example.com:443/", "excluded")])
def test_an_excluded_site_is_closed_on_every_port_unless_it_names_one(address, expected):
    """Somebody else's machine is no less theirs on another port. One port alone is written with the site."""
    rules = scope(["*.example.com"], ["https://dev.example.com/", "https://shop.example.com/checkout/*", "https://api.example.com:443/"])
    assert kind(rules, address, PUBLIC) == expected


@pytest.mark.parametrize("line", ["*.203.0.113.51", "*.shop.10", "api-*.shop.0x1f"])
def test_a_star_before_an_address_is_no_rule(line):
    with pytest.raises(ValueError, match="programRuleBad"):
        read_rule(line, wide=True)


@pytest.mark.parametrize("line, host, top", [
    ("Shop.example", "shop.example", "shop.example"), ("*.Shop.example:8443", "*.shop.example", "shop.example"), ("https://api-*.dev.shop.example/app/*", "api-*.dev.shop.example", "dev.shop.example"),
    ("https://web.shop.example/r/https://x.example/*", "web.shop.example", "web.shop.example"), ("магазин.рф", "магазин.рф", "xn--80aairftm.xn--p1ai"), ("203.0.113.0/24", "", ""), ("https://[2001:db8::1]:8443/x", "", "")])
def test_a_rule_knows_its_host_and_what_all_its_names_lie_under(line, host, top):
    rule = read_rule(line)
    assert (rule.host, rule.top) == (host, top)
