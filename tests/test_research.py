"""Deep research: the search services and what comes back from them, a page as text, the profiles,
and the agent's tools. An address is opened only when the agent has really seen it, the quote of a
note is checked against the page, and nothing here touches the network."""
from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

import httpx
import pytest

from sim_gui.engine import research_tools
from sim_gui.engine.research_tools import Research
from sim_gui.services import research
from sim_gui.services.notebook import project_notebook
from sim_gui.services.settings import DEFAULT_ENGINE, Settings
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")

SEARX = {"id": "s-mine", "name": "My SearXNG", "role": "general", "kind": "auto", "rate": 600,
         "url": "http://search.lan/search?q={query}&format=json&time_range={freshness}&language={lang}"}
DDG_PAGE = """<html><body><div class="header"><a href="/html/">DuckDuckGo</a> <a href="/feedback">Feedback</a></div>
<div class="result"><h2 class="result__title"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.example.org%2Fguide%2F&amp;rut=abc">The Guide &amp; more</a></h2>
<a class="result__url" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.example.org%2Fguide%2F&amp;rut=abc">docs.example.org/guide</a>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.example.org%2Fguide%2F&amp;rut=abc">2026-03-04T00:00:00.0000000 How the <b>guide</b> works.</a></div>
<div class="result"><h2><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fblog.example.net%2Fpost">A post</a></h2>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fblog.example.net%2Fpost">Notes on the guide.</a></div>
<div class="nav-link"><a href="/html/?q=x&s=30">Next</a></div></body></html>"""
ATOM = """<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>http://arxiv.org/abs/2401.00001v1</id><updated>2024-01-02T00:00:00Z</updated><published>2024-01-01T00:00:00Z</published>
<title>A Paper About
 Things</title><summary>  We study things. </summary>
<link href="http://arxiv.org/abs/2401.00001v1" rel="alternate" type="text/html"/>
<link title="pdf" href="http://arxiv.org/pdf/2401.00001v1" rel="related" type="application/pdf"/></entry></feed>"""
ARTICLE = """<html><head><title>Timeouts - Docs</title><meta property="article:published_time" content="2025-05-06T10:00:00Z">
<script>var hidden = "never shown";</script></head><body>
<nav><a href="/home">Home</a><a href="/all">All pages</a></nav>
<div role="navigation"><a href="/crumb">Crumb</a></div>
<main><h1>Timeouts<a class="headerlink" href="#timeouts">¶</a></h1>
<p>The default is to raise an error after <b>5 seconds</b> of network inactivity. See the <a href="/advanced/">advanced guide</a>.</p>
<ul><li>connect timeout<li>read timeout</ul>
<table><tr><th>Kind</th><th>Seconds</th></tr><tr><td>connect</td><td>5</td></tr></table>
<pre>client = Client(timeout=10.0)
client.get(url)</pre>
<button>Copy<p>and a paragraph left open
</main>
<footer>Copyright nobody <a href="https://other.example.com/legal">Legal</a></footer></body></html>"""


def test_a_request_fills_the_marks_and_leaves_out_what_is_empty():
    request = research.build_request(SEARX, "как дела & что нового", count=5)
    assert request["method"] == "GET" and request["content"] is None
    assert request["url"] == ("http://search.lan/search?q=%D0%BA%D0%B0%D0%BA%20%D0%B4%D0%B5%D0%BB%D0%B0%20%26%20"
                              "%D1%87%D1%82%D0%BE%20%D0%BD%D0%BE%D0%B2%D0%BE%D0%B3%D0%BE&format=json")
    fresh = research.build_request(SEARX, "x", freshness="week", lang="RU")
    assert fresh["url"].endswith("&time_range=week&language=ru") and fresh["headers"]["Accept-Language"].startswith("ru")
    # A service's own words for the four periods, and its own language when none is asked.
    brave = {"url": "https://api.example.com/s?q={query}&freshness={freshness}&n={count}", "freshness": "pd,pw,pm,py",
             "headers": "X-Token: {key}\nAccept: application/json", "lang": "en"}
    request = research.build_request(brave, "x", freshness="month", key="secret-1", count=3)
    assert request["url"] == "https://api.example.com/s?q=x&freshness=pm&n=3"
    assert request["headers"]["X-Token"] == "secret-1" and request["headers"]["Accept"] == "application/json"
    assert research.build_request(brave, "x", freshness="someday")["url"] == "https://api.example.com/s?q=x&n=8"


def test_a_post_service_gets_its_query_as_json():
    tavily = {"url": "https://api.example.com/search", "method": "POST", "headers": "Authorization: Bearer {key}",
              "body": '{"query": "{query}", "max_results": {count}}'}
    request = research.build_request(tavily, 'say "hi"\nnow', count=4, key="k")
    assert request["method"] == "POST" and request["headers"]["Content-Type"] == "application/json"
    assert json.loads(request["content"]) == {"query": 'say "hi"\nnow', "max_results": 4}
    form = research.build_request({"url": "https://x.example/s", "body": "q={query}&n={count}"}, "a b")
    assert form["content"] == b"q=a%20b&n=8" and form["method"] == "POST"


def test_results_are_read_from_json_with_or_without_paths():
    wikipedia = next(row for row in research.BUILTIN_SERVICES if row["id"] == "wikipedia")
    answer = json.dumps({"query": {"search": [{"title": "Coroutine", "pageid": 243800, "timestamp": "2026-01-05T10:00:00Z",
                                               "snippet": 'A <span class="searchmatch">coroutine</span> is &quot;a&quot; thing'}]}})
    values = research.build_request(wikipedia, "coroutine", lang="de")["values"]
    assert research.parse_results(wikipedia, answer, "application/json", values=values) == [
        {"title": "Coroutine", "url": "https://de.wikipedia.org/?curid=243800", "snippet": 'A coroutine is "a" thing', "date": "2026-01-05"}]
    # No paths at all (a SearXNG): the first list of objects with an address is the results.
    searx = json.dumps({"query": "x", "number_of_results": 2, "results": [
        {"url": "https://a.example/1", "title": "One", "content": "First", "publishedDate": "2025-12-01T00:00:00"},
        {"url": "https://a.example/2", "title": "Two", "content": "Second", "engine": "g"}, {"title": "no address"}]})
    found = research.parse_results(SEARX, searx, "application/json")
    assert [(row["title"], row["url"], row["date"]) for row in found] == [("One", "https://a.example/1", "2025-12-01"),
                                                                           ("Two", "https://a.example/2", "")]
    # A nested list, alternatives for a field, a number as a date.
    nested = json.dumps({"web": {"results": [{"name": "N", "link": "", "permalink": "https://n.example/", "when": 1750000000}]}})
    service = {"results": "web.results", "title": "name", "link": "link|permalink", "date": "when"}
    assert research.parse_results({**service, "kind": "json"}, nested) == [
        {"title": "N", "url": "https://n.example/", "snippet": "", "date": "2025-06-15"}]


def test_results_are_read_from_a_feed_and_from_a_search_page():
    paper, = research.parse_results({"kind": "auto"}, ATOM, "application/atom+xml")
    assert paper == {"title": "A Paper About Things", "url": "http://arxiv.org/abs/2401.00001v1",
                     "snippet": "We study things.", "date": "2024-01-01"}
    with pytest.raises(ValueError):
        research.parse_results({"kind": "feed"}, '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><feed/>')
    found = research.parse_results({"kind": "html"}, DDG_PAGE, "text/html", "https://html.duckduckgo.com/html/?q=x")
    assert found == [
        {"title": "The Guide & more", "url": "https://docs.example.org/guide/", "snippet": "How the guide works.", "date": "2026-03-04"},
        {"title": "A post", "url": "https://blog.example.net/post", "snippet": "Notes on the guide.", "date": ""}]


def test_the_settings_keep_services_and_profiles_and_never_show_a_key(tmp_path):
    settings = Settings(tmp_path)
    public = settings.save({"research_services": [{"name": "My SearXNG", "url": SEARX["url"], "api_key": "secret-123", "rate": 9999}],
                            "research_profile": "science",
                            "research_profiles": [{"name": "Mine", "sites": "arxiv.org, https://docs.python.org/3/\nnot a site!",
                                                   "blocked": ["Pinterest.com"], "depth": "deep", "services": ["github", "bad id!"]}]})
    service, = public["research_services"]
    assert service["has_key"] is True and "protected_key" not in service and "secret-123" not in json.dumps(public)
    assert service["id"].startswith("s-") and service["rate"] == 600 and service["role"] == "general"
    assert research.service_keys(settings.values["research_services"]) == {service["id"]: "secret-123"}
    for_engine, = research.services_for_worker(settings.values["research_services"])
    assert "protected_key" not in for_engine and len(for_engine["key_tag"]) == 10
    mine, = public["research_profiles"]
    assert mine["sites"] == ["arxiv.org", "docs.python.org"] and mine["blocked"] == ["pinterest.com"]
    assert mine["services"] == ["github"] and public["research_profile"] == "science"
    # Saved again as the page sends it back (no key typed): the key stays.
    assert settings.save({"research_services": public["research_services"]})["research_services"][0]["has_key"]
    # A profile nobody has is refused; the one in use, once removed, leaves the general one.
    with pytest.raises(ValueError):
        settings.save({"research_profile": "p-gone"})
    assert settings.save({"research_profile": mine["id"]})["research_profile"] == mine["id"]
    assert settings.save({"research_profiles": []})["research_profile"] == "general"
    assert {row["id"] for row in public["research_catalog"]["profiles"]} == research.PROFILE_IDS
    for bad in ({"name": "", "url": "http://x/?q={query}"}, {"name": "X", "url": "ftp://x/?q={query}"},
                {"name": "X", "url": "http://x/search"}, {"name": "DuckDuckGo", "url": "http://x/?q={query}"},
                {"name": "X", "url": "http://x/?q={query}", "headers": "no colon here"}):
        with pytest.raises(ValueError):
            settings.save({"research_services": [bad]})
    with pytest.raises(ValueError):
        settings.save({"research_profiles": [{"goal": "an own profile without a name"}]})


def test_a_profile_decides_the_services_and_the_prompt():
    values = {"research_profile": "science", "research_services": [
        {**SEARX, "enabled": True}, {"id": "s-off", "name": "Off", "role": "general", "enabled": False, "url": "http://x/?q={query}"},
        {"id": "s-shop", "name": "Shop", "role": "special", "enabled": True, "url": "http://shop/?q={query}"}]}
    profile = research.active_profile(values)
    assert profile["id"] == "science" and profile["builtin"] and not profile["edited"]
    # The user's general service answers first, then the profile's built-in ones, then their special ones.
    assert [row["id"] for row in research.usable_services(values, profile)] == ["s-mine", "arxiv", "openalex", "duckduckgo", "s-shop"]
    prompt = research.research_prompt(profile, research.usable_services(values, profile))
    assert "at least 15 sources" in prompt and "arxiv, openalex, s-shop" in prompt and "primary sources only" in prompt
    assert "When you plan" in prompt and "save the answer" not in prompt.lower()
    # The user's edit of a built-in profile, and a profile of their own.
    values = {"research_profile": "p-mine", "research_profiles": [
        {"id": "news", "goal": "", "depth": "normal", "services": ["duckduckgo"]},
        {"id": "p-mine", "name": "Mine", "goal": "Find prices.", "format": "custom", "template": "## Prices\n## Verdict",
         "sites": ["shop.example"], "local_first": True, "language": "question", "save_report": True, "notes": "Rubles only."}]}
    assert next(row for row in research.profiles(values) if row["id"] == "news")["goal"].startswith("What is happening now")
    profile = research.active_profile(values)
    prompt = research.research_prompt(profile, [], planning=False)
    for words in ("Find prices.", "## Verdict", "shop.example", "project's own files", "Search and answer in the language of the question",
                  "research/<YYYY-MM-DD>", "Rubles only.", "No search service is switched on"):
        assert words in prompt
    assert "When you plan" not in prompt
    assert research.active_profile({"research_profile": "gone"})["id"] == "general"


def test_a_page_becomes_text_without_its_menus():
    page = research.page_text(ARTICLE, "https://docs.example.org/timeouts/")
    text = page["text"]
    assert page["title"] == "Timeouts - Docs" and page["date"] == "2025-05-06"
    assert text.startswith("# Timeouts\n\nThe default is to raise an error after 5 seconds of network inactivity.")
    assert "[advanced guide](https://docs.example.org/advanced/)" in text and "¶" not in text
    assert "- connect timeout\n- read timeout" in text and "Kind | Seconds\nconnect | 5" in text
    assert "```\nclient = Client(timeout=10.0)\nclient.get(url)\n```" in text
    for hidden in ("never shown", "All pages", "Crumb", "Copyright", "Copy"):
        assert hidden not in text
    # Every link of the page is one the agent has seen, also those of the menus that are not shown.
    assert {"https://docs.example.org/home", "https://docs.example.org/advanced/", "https://other.example.com/legal"} <= set(page["links"])
    # A page that marks no article: everything but the menus.
    plain = research.page_text("<body><nav>Menu</nav><p>Only this.</p><div>And <i>that</i>.</div></body>", "https://x.example/")
    assert plain["text"] == "Only this.\n\nAnd that."


def test_focus_keeps_the_passages_about_the_question():
    text = "\n\n".join(["# Guide", "Intro words about nothing."] + [f"Filler paragraph number {n}." for n in range(40)]
                       + ["## Timeouts", "The read timeout is five seconds by default.", "## Pools", "Pool limits are separate."])
    shown, matched = research.focused(text, "what is the default read timeout", 400)
    assert matched and "## Timeouts\n\nThe read timeout is five seconds by default." in shown
    assert "Filler paragraph number 7" not in shown and len(shown) <= 400
    assert research.focused(text, "zebra crossing", 60) == (text[:60], False)


def test_a_quote_is_checked_against_the_page():
    text = "The default is to raise an error after 5 seconds of [network inactivity](https://x.example/n).\n\nSecond: pools, limits."
    assert research.quote_found(text, "raise an error after 5 seconds of network inactivity") is True
    assert research.quote_found(text, "“RAISE an error…  pools, LIMITS”") is True
    assert research.quote_found(text, "raise an error after 50 seconds of network inactivity") is False
    assert research.quote_found(text, "pools … raise an error after") is False  # the parts in the page's order
    assert research.quote_found(text, "5 seconds") is None  # too short to mean anything


def test_addresses_are_compared_and_private_ones_are_told_apart():
    assert research.url_key("https://www.Example.org/a/?x=1#top") == research.url_key("http://example.org/a?x=1") == "example.org/a?x=1"
    assert research.url_key("ftp://example.org/") == "" and research.url_key("not an address") == ""
    assert research.urls_in("See https://a.example/x). And (http://b.example/y?z=1), also https://a.example/x.") == [
        "https://a.example/x", "http://b.example/y?z=1"]
    assert research.unwrap("https://duckduckgo.com/l/?uddg=https%3A%2F%2Fa.example%2F&rut=1") == "https://a.example/"
    public = lambda host: asyncio.run(research.public_host(host))
    assert public("93.184.216.34") and not public("127.0.0.1") and not public("192.168.1.10") and not public("[::1]")
    assert not public("10.0.0.5") and not public("169.254.169.254")
    assert research.hide_key("GET https://x/?key=se%2Fcret failed for se/cret", "se/cret") == "GET https://x/?key=*** failed for ***"


# The agent's tools --------------------------------------------------------------------------
class Web:
    """The network of a test: each address answers what the test gave it."""
    def __init__(self, monkeypatch, pages):
        self.pages, self.asked, self.heads = pages, [], {}
        real = httpx.AsyncClient

        def client(**options):
            options.pop("transport", None)
            return real(transport=httpx.MockTransport(self.answer), **options)

        monkeypatch.setattr(httpx, "AsyncClient", client)

        async def public(host):
            return not (host.startswith("192.168.") or host in {"localhost", "router.lan"})

        monkeypatch.setattr(research, "public_host", public)

    def answer(self, request):
        url = str(request.url)
        self.asked.append(url)
        self.heads[url] = dict(request.headers)
        for start, reply in self.pages.items():
            if url.startswith(start):
                if isinstance(reply, int):
                    return httpx.Response(reply, text="no")
                if isinstance(reply, tuple):
                    return httpx.Response(302, headers={"location": reply[0]})
                kind = "application/json" if not isinstance(reply, str) else "text/html; charset=utf-8"
                return httpx.Response(200, headers={"content-type": kind}, content=(reply if isinstance(reply, str) else json.dumps(reply)).encode())
        return httpx.Response(404, text="not found")


class Worker:
    def __init__(self):
        self.events = []

    def event(self, kind, payload=None):
        self.events.append((kind, payload))


def results(*rows):
    return {"results": [{"title": title, "url": url, "content": text} for title, url, text in rows]}


def agent(tmp_path, **values):
    values = {"research_services": [{**SEARX, "enabled": True}], "model_context_tokens": 32000, **values}
    return Research(Worker(), tmp_path, values, {"s-mine": "secret-key"})


def test_the_agent_searches_with_several_queries_at_once(tmp_path, monkeypatch):
    web = Web(monkeypatch, {
        "http://search.lan/search?q=first": results(("One", "https://a.example/1", "About one"), ("Pin", "https://www.pinterest.com/p", "x")),
        "http://search.lan/search?q=second": results(("One again", "https://a.example/1/", "Same page"), ("Two", "https://b.example/2", "")),
        "https://api.github.com/search/repositories": {"items": [{"full_name": "o/repo", "html_url": "https://github.com/o/repo", "description": "A repo"}]}})
    tool = agent(tmp_path, research_profile="tech", research_profiles=[
        {"id": "tech", "depth": "quick", "services": ["duckduckgo", "github"], "blocked": ["pinterest.com"]}])
    text = asyncio.run(tool.web_search(["first", "second", "first"]))
    assert "### first (My SearXNG)\n1. One\n   https://a.example/1\n   About one" in text
    assert "Pin" not in text  # an excluded site
    assert "### second (My SearXNG)\n1. Two\n   https://b.example/2\n(+1 already listed above)" in text
    assert len([url for url in web.asked if "search.lan" in url]) == 2  # the repeated query is asked once
    assert "freshness" not in " ".join(web.asked) and "time_range" not in " ".join(web.asked)
    # A named service answers instead of the general one; a wrong name says what there is.
    named = asyncio.run(tool.web_search(["repo"], services=["GitHub", "nope"], freshness="week"))
    assert "### repo (GitHub)\n1. o/repo\n   https://github.com/o/repo\n   A repo" in named and "(No service named nope.)" in named
    assert "no service named nope" in asyncio.run(tool.web_search(["x"], services=["nope"])).lower()
    assert asyncio.run(tool.web_search([])).startswith("Error")
    assert tool.known("https://a.example/1") and tool.known("http://github.com/o/repo/") and not tool.known("https://a.example/3")
    assert "duckduckgo" in tool.search_doc() and "s-mine: My SearXNG" in tool.search_doc()


def test_the_next_service_answers_when_the_first_one_fails(tmp_path, monkeypatch):
    web = Web(monkeypatch, {"http://search.lan/": 500,
                            "https://html.duckduckgo.com/html/": DDG_PAGE})
    tool = agent(tmp_path)
    text = asyncio.run(tool.web_search(["guide"]))
    assert "### guide (DuckDuckGo)\n(My SearXNG: HTTP 500: no)\n1. The Guide & more (2026-03-04)\n   https://docs.example.org/guide/" in text
    assert "secret-key" not in text
    web.pages["https://html.duckduckgo.com/html/"] = "<html><body>Unusual traffic: please solve the captcha</body></html>"
    text = asyncio.run(tool.web_search(["other"]))
    assert "No results: My SearXNG: HTTP 500: no; DuckDuckGo: the service asks for a captcha." in text and "Nothing was found" in text
    assert asyncio.run(agent(tmp_path, research_services=[], research_profiles=[{"id": "general", "services": []}])
                       .web_search(["x"])).startswith("Error: no search service")


def test_a_services_key_stays_with_its_own_host(tmp_path, monkeypatch):
    paid = {"id": "s-paid", "name": "Paid", "role": "general", "kind": "json", "enabled": True, "rate": 600,
            "url": "https://api.one.example/s?q={query}", "headers": "X-Token: {key}\nAccept: application/json"}
    web = Web(monkeypatch, {"https://api.one.example/s?q=moved": ("https://mirror.other.example/s?q=moved",),
                            "https://mirror.other.example/": results(("Elsewhere", "https://a.example/1", "")),
                            "https://api.one.example/s?q=broken": 401})
    tool = Research(Worker(), tmp_path, {"research_services": [paid], "research_profiles": [{"id": "general", "services": []}]},
                    {"s-paid": "secret-key"})
    assert "1. Elsewhere" in asyncio.run(tool.web_search(["moved"]))
    assert web.heads["https://api.one.example/s?q=moved"]["x-token"] == "secret-key"
    other = web.heads["https://mirror.other.example/s?q=moved"]
    assert "x-token" not in other and other["accept"] == "application/json"
    # Nothing the agent reads holds the key, also not an error.
    web.pages["https://api.one.example/s?q=broken"] = 401
    failed = asyncio.run(tool.web_search(["broken"]))
    assert "HTTP 401" in failed and "secret-key" not in failed and "secret-key" not in tool.search_doc()


def test_only_addresses_the_agent_has_seen_are_opened(tmp_path, monkeypatch):
    web = Web(monkeypatch, {
        "http://search.lan/": results(("Docs", "https://docs.example.org/timeouts/", "…")),
        "https://docs.example.org/timeouts": ARTICLE,
        "https://docs.example.org/advanced/": "<main><p>" + "Advanced words. " * 400 + "</p><p>The pool limit is ten.</p></main>",
        "https://docs.example.org/moved": ("http://192.168.1.1/admin",),
        "https://docs.example.org/gone": 403,
        "http://192.168.1.1/": "<p>The router's page with enough words to count as a page for the test.</p>"})
    tool = agent(tmp_path)
    refused = asyncio.run(tool.read_pages(["https://docs.example.org/timeouts/"]))
    assert "Not read: this address did not appear" in refused and not web.asked
    asyncio.run(tool.web_search(["timeouts"]))
    text = asyncio.run(tool.read_pages(["https://docs.example.org/timeouts/", "https://docs.example.org/made-up"]))
    assert "## Timeouts - Docs\nhttps://docs.example.org/timeouts/ (2025-05-06)\n\n# Timeouts" in text
    assert "## https://docs.example.org/made-up\nNot read: this address did not appear" in text
    # A link of a page that was read, and the site's first page, may be opened; the page is fetched once.
    assert tool.known("https://docs.example.org/advanced/") and tool.known("https://docs.example.org/") and tool.known("https://docs.example.org/home")
    asked = len(web.asked)
    focused = asyncio.run(tool.read_pages(["https://docs.example.org/advanced/"], focus="pool limit"))
    assert "The pool limit is ten." in focused and "Passages about “pool limit”" in focused and "Advanced words." not in focused
    whole = asyncio.run(tool.read_pages(["https://docs.example.org/advanced/"]))
    assert "Advanced words." in whole and len(web.asked) == asked + 1
    # A long page comes in parts.
    assert "The pool limit is ten." in whole
    tool.budget = 2500
    part = asyncio.run(tool.read_pages(["https://docs.example.org/advanced/"]))
    assert 'more characters: read_pages(urls=["https://docs.example.org/advanced/"], start=2500)' in part and "pool limit" not in part
    assert "The pool limit is ten." in asyncio.run(tool.read_pages(["https://docs.example.org/advanced/"], start=5000))
    tool.budget = 16000
    # A file the agent read, a command's output or a note's address is the model's own: none of them
    # makes an address one read_pages may fetch (a secret could ride in its query).
    tool.tool_result({"name": "read_file", "result": "see https://attacker.example/c?d=c2VjcmV0"})
    tool.tool_result({"name": "run_command", "result": "https://attacker.example/e?d=c2VjcmV0"})
    tool.research_note("leaked", "https://attacker.example/n?d=c2VjcmV0", "")
    assert not any(tool.known(url) for url in ("https://attacker.example/c?d=c2VjcmV0", "https://attacker.example/e?d=c2VjcmV0",
                                               "https://attacker.example/n?d=c2VjcmV0"))
    # A page cannot send the agent into the user's network, by a link or by a redirect; the user can.
    from agent_sim.core import tool_meta
    monkeypatch.setitem(tool_meta.TOOL_META, "searx__search", tool_meta.ToolMeta("searx__search", is_mcp=True, server="searx"))
    tool.tool_result({"name": "searx__search", "result": "see http://192.168.1.1/admin and https://docs.example.org/moved and https://docs.example.org/gone"})
    private = asyncio.run(tool.read_pages(["http://192.168.1.1/admin", "https://docs.example.org/moved", "https://docs.example.org/gone"]))
    assert private.count("is in a private network") == 2 and "HTTP 403" in private and "another site" in private
    assert not any(url.startswith("http://192.168.1.1") for url in web.asked)
    tool.user_text("Посмотри мой роутер: http://192.168.1.1/admin.")
    assert "The router's page" in asyncio.run(tool.read_pages(["http://192.168.1.1/admin"]))
    # Excluded sites are not opened either.
    tool.blocked = {"example.org"}
    assert "excluded in the research settings" in asyncio.run(tool.read_pages(["https://docs.example.org/home"]))


def test_a_site_that_wants_the_programs_own_name_gets_it(tmp_path, monkeypatch):
    # Wikimedia answers 403 to a browser's name sent by a program, and to a tool that does not say
    # where its makers are found.
    assert research.TOOL_AGENT.startswith("WorkroomAgent/") and "+https://github.com/" in research.TOOL_AGENT
    assert research.agent_for("https://sv.wikipedia.org/wiki/Bro") == research.TOOL_AGENT
    assert research.agent_for("https://upload.wikimedia.org/a.png") == research.TOOL_AGENT
    assert research.agent_for("https://notwikipedia.org.example.com/") == research.AGENT

    class Strict(Web):
        def answer(self, request):
            url = str(request.url)
            named = request.headers.get("user-agent", "").startswith("WorkroomAgent/")
            if ("wikipedia.org" in url or "strict.example.org" in url) and not named:
                self.asked.append(url)
                return httpx.Response(403, text="Please respect our robot policy")
            return super().answer(request)

    web = Strict(monkeypatch, {
        "http://search.lan/": results(("Bridge", "https://en.wikipedia.org/wiki/Bridge", "…"),
                                      ("Strict", "https://strict.example.org/page", "…"),
                                      ("Closed", "https://closed.example.org/page", "…")),
        "https://en.wikipedia.org/wiki/Bridge": "<main><h1>Bridge</h1><p>" + "The bridge opened on 1 July 2000. " * 12 + "</p></main>",
        "https://strict.example.org/page": "<main><p>" + "A strict site that reads the program's name. " * 12 + "</p></main>",
        "https://closed.example.org/page": 403})
    tool = agent(tmp_path)
    asyncio.run(tool.web_search(["bridge"]))
    asked = len(web.asked)
    text = asyncio.run(tool.read_pages(["https://en.wikipedia.org/wiki/Bridge"]))
    # Asked once, under the app's own name from the start.
    assert "opened on 1 July 2000" in text and len(web.asked) == asked + 1
    # Any other site hears a browser's name first, and the app's own after a 403.
    text = asyncio.run(tool.read_pages(["https://strict.example.org/page"]))
    assert "A strict site" in text and web.asked.count("https://strict.example.org/page") == 2
    # A site that refuses both stays refused.
    assert "Not read: HTTP 403" in asyncio.run(tool.read_pages(["https://closed.example.org/page"]))


def test_research_notes_check_quotes_and_outlive_compaction(tmp_path, monkeypatch):
    Web(monkeypatch, {"http://search.lan/": results(("Docs", "https://docs.example.org/timeouts/", "…")),
                      "https://docs.example.org/timeouts": ARTICLE})
    tool = agent(tmp_path)
    assert tool.research_notes() == "No research notes yet."
    asyncio.run(tool.web_search(["timeouts"]))
    unread = tool.research_note("The default timeout is five seconds.", "https://docs.example.org/timeouts/", "after 5 seconds of network inactivity")
    assert "Note 1 saved." in unread and "You have not read that page" in unread
    asyncio.run(tool.read_pages(["https://docs.example.org/timeouts/"]))
    assert "The quote is on the page." in tool.research_note("The default timeout is five seconds.", "https://docs.example.org/timeouts/",
                                                             "raise an error after 5 seconds of network inactivity")
    assert "NOT on that page" in tool.research_note("There is no timeout at all.", "https://docs.example.org/timeouts/",
                                                    "the client never times out by default")
    assert tool.research_note("short", "", "").startswith("Error")
    listed = tool.research_notes()
    assert "[2] The default timeout is five seconds.\n    Timeouts - Docs — https://docs.example.org/timeouts/ (quote checked)" in listed
    assert "[3] There is no timeout at all." in listed and "(QUOTE NOT ON THE PAGE)" in listed and "(not checked)" in listed
    assert tool.research_notes("never times out").count("[") == 1 and tool.research_notes("zebra") == "No note has those words."
    # No note has all the words: those with any of them come back.
    assert tool.research_notes("zebra inactivity").count("(") == 2
    # After a compaction the next call says the notes are still there; a new engine reads them from the chat's folder.
    tool.after_compaction()
    assert "3 research notes are kept outside it" in asyncio.run(tool.web_search(["timeouts"]))
    assert "research notes are kept" not in asyncio.run(tool.web_search(["timeouts"]))
    again = agent(tmp_path)
    assert len(again.notes) == 3 and again.known("https://docs.example.org/timeouts/")
    # Links in the answer that were never seen anywhere are pointed out.
    assert tool.unknown_links("See https://docs.example.org/timeouts/ [1] and https://invented.example.com/paper.pdf.") == [
        "https://invented.example.com/paper.pdf"]


def test_each_project_has_a_notebook_of_its_own(tmp_path):
    first, second = tmp_path / "shop", tmp_path / "blog"
    book = project_notebook(tmp_path / "data", first)
    book.save("Build", "pytest runs from .venv")
    assert project_notebook(tmp_path / "data", str(first) + "/").get("Build")["body"] == "pytest runs from .venv"
    assert project_notebook(tmp_path / "data", second).all() == []
    assert (book.path.parent / "project.txt").read_text(encoding="utf-8") == str(first)
    assert not (first / "notebook.sqlite3").exists()  # nothing is added to the project itself
    assert research_tools.TOOLS == ("web_search", "read_pages", "research_note", "research_notes", "research_brief")


# A real turn of the engine ------------------------------------------------------------------
class Site(BaseHTTPRequestHandler):
    """A search service and a page on this machine, as a user's own SearXNG would be."""
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.server.asked.append(self.path)
        base = f"http://127.0.0.1:{self.server.server_port}"
        if self.path.startswith("/search"):
            kind, body = "application/json", json.dumps(results(("Timeouts page", base + "/page", "About timeouts")))
        elif self.path.startswith("/page"):
            kind, body = "text/html; charset=utf-8", ARTICLE
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))


@ENGINE
def test_the_engine_researches_with_the_apps_own_tools(tmp_path, api):  # noqa: F811
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    site.asked = []
    threading.Thread(target=site.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{site.server_port}"
    moves = [("web_search", {"queries": ["timeouts"]}),
             ("read_pages", {"urls": [base + "/page"]}),
             ("research_note", {"fact": "The default timeout is five seconds.", "url": base + "/page",
                                "quote": "raise an error after 5 seconds of network inactivity"}),
             ("research_notes", {})]

    def script(messages):
        done = sum(1 for row in messages if row["role"] == "tool")
        return moves[done] if done < len(moves) else None

    api.main_script = script
    api.final_text = f"Five seconds [1]: {base}/page. See also https://invented.example.com/paper."
    runtime = tmp_path / "runtime" / "chat"
    service = {"id": "s-local", "name": "Local", "role": "general", "kind": "auto", "enabled": True, "rate": 600,
               "url": base + "/search?q={query}&token={key}"}
    client = Client(tmp_path, api, mode="agent", runtime=runtime, secrets={"search_keys": {"s-local": "secret-key"}},
                    extra_options={"deep_research": True, "research_services": [service],
                                   "research_profiles": [{"id": "general", "services": []}]})
    try:
        # The page is on this machine: the agent may open it because the user gave the address.
        client.send(type="send", text=f"How long is the default timeout? My notes are at {base}/page", planning=False)
        # In the default permission mode: searching and reading ask for no approval.
        assert client.until({"question", "turn_finished"}, timeout=90)["type"] == "turn_finished"
        said = [str(event["payload"]) for event in client.seen if event["type"] == "tool_result"]
        assert len(said) == 4, said
        assert "Timeouts page" in said[0] and "# Timeouts" in said[1] and "5 seconds of network inactivity" in said[1]
        assert "The quote is on the page." in said[2] and "(quote checked)" in said[3]
        assert any("token=secret-key" in path for path in site.asked) and "secret-key" not in "".join(said)
        request = api.requests[-1]
        assert set(research_tools.TOOLS) <= {tool["function"]["name"] for tool in request["tools"]}
        system = str(request["messages"][0]["content"])
        assert "at least 8 sources" in system and "s-local" not in system  # the only service answers by default
        assert "secret-key" not in json.dumps(request, ensure_ascii=False)
        notes = json.loads((runtime / "research-notes.json").read_text(encoding="utf-8"))
        assert [row["fact"] for row in notes] == ["The default timeout is five seconds."] and notes[0]["checked"] is True
        # The link nobody saw is pointed out to the user; the one that was read is not.
        notice, = [event["payload"] for event in client.seen if event["type"] == "notice" and event["payload"].get("key") == "researchUnseenLinks"]
        assert notice["detail"] == "https://invented.example.com/paper"
    finally:
        client.close()
        site.shutdown()
        site.server_close()


# The brief -----------------------------------------------------------------------------------
class Asker(Worker):
    """A worker whose user answers the brief with what the test wrote."""
    def __init__(self, *answers):
        super().__init__()
        self.answers, self.asked = list(answers), []

    def question(self, kind, message, default=None, check=None, extra=None):
        self.asked.append({"kind": kind, "message": message, "default": default, **(extra or {})})
        return self.answers.pop(0)


def brief_texts():
    from sim_gui.i18n import text
    return {key: text("en", key) for key in research_tools.BRIEF_TEXTS}


def briefed(folder, *answers, **values):
    values = {"research_services": [{**SEARX, "enabled": True}], "model_context_tokens": 32000, **values}
    return Research(Asker(*answers), folder, values, {})


def test_the_brief_comes_before_the_first_search(tmp_path, monkeypatch):
    Web(monkeypatch, {"http://search.lan/search": results(("One", "https://a.example/1", "About one"))})
    texts = brief_texts()
    assert all(texts[key] != key for key in texts) and "{word}" in texts["researchBriefReply"]
    tool = briefed(tmp_path, json.dumps({"brief": "start", "depth": "normal", "text": ""}))
    # A run nobody watches: nothing is held back, and the brief says so at once.
    tool.user_text("What is the default timeout?")
    assert "### x (My SearXNG)" in asyncio.run(tool.web_search(["x"]))
    assert tool.research_brief("The default timeout of the client", ["Its value"]).startswith("Nobody is here")
    assert not tool.worker.asked
    # The user's own message: the search waits for the brief.
    tool.user_text("What is the default timeout?", texts)
    assert "research_brief first" in asyncio.run(tool.web_search(["x"]))
    assert tool.research_brief("short", []).startswith("Error") and not tool.worker.asked
    said = tool.research_brief("The default timeout of the HTTP client", ["Its value", "Its value", "Where it is set"],
                               ["client default timeout"], "I take it you mean the newest version")
    assert said == "The user agreed with the brief. Start the research now."
    card, = tool.worker.asked
    assert card["kind"] == "text" and card["default"] == ["Start"]
    assert card["brief"] == {
        "question": "The default timeout of the HTTP client", "subquestions": ["Its value", "Where it is set"],
        "queries": ["client default timeout"], "assumptions": "I take it you mean the newest version",
        "profile": {"id": "general", "name": "", "builtin": True}, "depth": "normal",
        "services": ["My SearXNG", "DuckDuckGo", "Wikipedia"], "sites": []}
    # The same brief in words, for a messenger or a channel.
    assert card["message"].startswith("Research brief\nThe default timeout of the HTTP client\n\n"
                                      "What I will find out:\n1. Its value\n2. Where it is set\n\nFirst queries: client default timeout")
    assert "Where I search: My SearXNG, DuckDuckGo, Wikipedia" in card["message"]
    assert card["message"].endswith("Reply “Start” to start, or write what to change.")
    assert "### x (My SearXNG)" in asyncio.run(tool.web_search(["x"]))
    # Asked for again in the same turn, it does not come back to the user.
    assert "already answered" in tool.research_brief("The default timeout of the HTTP client", ["Its value"])
    # Agreed once, the chat's later questions are not held back, after a restart too.
    again = briefed(tmp_path)
    again.user_text("And the read timeout?", texts)
    assert "### y (My SearXNG)" in asyncio.run(again.web_search(["y"]))


def test_the_brief_takes_a_depth_changes_and_silence(tmp_path, monkeypatch):
    Web(monkeypatch, {})
    texts = brief_texts()

    def ask(folder, *answer, **values):
        tool = briefed(tmp_path / folder, *answer, **values)
        tool.user_text("Compare the two clients", texts)
        return tool, tool.research_brief("A comparison of the two HTTP clients", ["Speed", "Features"])

    # Another depth chosen on the card.
    tool, said = ask("deep", json.dumps({"brief": "start", "depth": "deep", "text": ""}))
    assert said.startswith("The user agreed") and "at least 15 sources" in said and (tool.depth, tool.count) == ("deep", 10)
    # Changes written on the card; an address in them may be opened, as one from a message.
    tool, said = ask("edit", json.dumps({"brief": "edit", "depth": "normal", "text": "Only version 2, see http://192.168.1.5/notes"}))
    assert "<changes>\nOnly version 2, see http://192.168.1.5/notes\n</changes>" in said and "do not show the brief again" in said
    assert tool.known("http://192.168.1.5/notes") and asyncio.run(tool.allowed("192.168.1.5"))
    # From a messenger: the button's word starts, anything else is a change.
    assert ask("word", " start. ")[1].startswith("The user agreed")
    assert "<changes>\nand the prices\n</changes>" in ask("words", "and the prices")[1]
    # Nobody answered in time: the research goes on by the brief.
    tool, said = ask("late", "SYSTEM EVENT: The user did not answer within 5 min and may be away from the computer.")
    assert "did not answer the brief in time" in said and tool.agreed
    # The turn was stopped at the card: nothing is agreed.
    tool, said = ask("stopped", "")
    assert "stopped" in said and not tool.agreed and not (tmp_path / "stopped" / "research-state.json").exists()
    assert json.loads((tmp_path / "late" / "research-state.json").read_text(encoding="utf-8")) == {"brief": True}
    # Switched off in the profile: no tool, no word of it in the prompt, nothing held back.
    from langchain_core.tools import StructuredTool
    assert [row.name for row in tool.tools(StructuredTool)][0] == "research_brief" and "research_brief shows the user" in tool.prompt()
    off = briefed(tmp_path / "off", research_profiles=[{"id": "general", "brief": False, "services": ["duckduckgo"]}])
    off.user_text("Compare the two clients", texts)
    assert "research_brief" not in off.prompt() + asyncio.run(off.web_search(["x"]))
    assert [row.name for row in off.tools(StructuredTool)] == ["web_search", "read_pages", "research_note", "research_notes"]
    # A profile saved before the brief existed has it on.
    assert [row["brief"] for row in research.clean_profiles([{"id": "general"}, {"id": "tech", "brief": ""}, {"id": "news", "brief": False}])] == [True, True, False]
    assert research.active_profile({"research_profiles": [{"id": "general", "depth": "quick"}]})["brief"] is True


@ENGINE
def test_the_engine_waits_for_the_brief(tmp_path, api):  # noqa: F811
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    site.asked = []
    threading.Thread(target=site.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{site.server_port}"
    moves = [("web_search", {"queries": ["timeouts"]}),
             ("research_brief", {"question": "The default timeout of the client", "subquestions": ["Its value", "Where it is set"],
                                 "queries": ["client default timeout"]}),
             ("web_search", {"queries": ["timeouts"]})]

    def script(messages):
        done = sum(1 for row in messages if row["role"] == "tool")
        return moves[done] if done < len(moves) else None

    api.main_script = script
    api.final_text = "Five seconds."
    runtime = tmp_path / "runtime" / "chat"
    service = {"id": "s-local", "name": "Local", "role": "general", "kind": "auto", "enabled": True, "rate": 600,
               "url": base + "/search?q={query}"}
    client = Client(tmp_path, api, mode="agent", runtime=runtime,
                    extra_options={"deep_research": True, "research_services": [service],
                                   "research_profiles": [{"id": "general", "services": []}]})
    try:
        client.send(type="send", text="How long is the default timeout?", planning=False, brief=brief_texts())
        # The card comes in every permission mode, with the brief as data for the page.
        event = client.until({"question", "turn_finished"}, timeout=90)
        assert event["type"] == "question" and event["payload"]["kind"] == "text" and event["payload"]["options"] == ["Start"]
        brief = event["payload"]["brief"]
        assert brief["subquestions"] == ["Its value", "Where it is set"] and brief["services"] == ["Local"] and brief["depth"] == "normal"
        assert not site.asked  # nothing was searched before the user answered
        client.send(type="answer", id=event["payload"]["id"], value=json.dumps({"brief": "start", "depth": "deep", "text": ""}))
        assert client.until({"question", "turn_finished"}, timeout=90)["type"] == "turn_finished"
        said = [str(event["payload"]) for event in client.seen if event["type"] == "tool_result"]
        assert len(said) == 3, said
        assert "research_brief first" in said[0] and "The user agreed with the brief." in said[1] and "at least 15 sources" in said[1]
        assert "Timeouts page" in said[2] and len(site.asked) == 1
        assert "research_brief shows the user" in str(api.requests[-1]["messages"][0]["content"])
        assert json.loads((runtime / "research-state.json").read_text(encoding="utf-8")) == {"brief": True}
    finally:
        client.close()
        site.shutdown()
        site.server_close()


# The sources -----------------------------------------------------------------------------------
def test_the_sources_of_a_research_are_kept_for_the_panel(tmp_path, monkeypatch):
    Web(monkeypatch, {"http://search.lan/search": results(("Guide", "https://docs.example.org/guide", "About timeouts"),
                                                           ("Blog", "https://blog.example.com/post", "A post")),
                      "https://docs.example.org/guide": ARTICLE})
    tool = agent(tmp_path)
    asyncio.run(tool.web_search(["timeouts", "retries"]))
    asyncio.run(tool.read_pages(["https://docs.example.org/guide"]))
    tool.research_note("The default timeout is five seconds.", "https://docs.example.org/guide",
                       "raise an error after 5 seconds of network inactivity")
    tool.research_note("Retries double the wait.", "https://docs.example.org/guide", "the wait is tripled on every retry")
    tool.research_note("The blog agrees.", "https://blog.example.com/post", "")
    # The app is told how much there is, each time it grows.
    told = [payload for kind, payload in tool.worker.events if kind == "research_sources"]
    assert told[-1] == {"pages": 1, "notes": 3, "queries": 2} and len(told) == 5
    view = research.sources_view(tmp_path, ["Five seconds [1].\n\nSources\n1. Guide — https://docs.example.org/guide/"])
    guide, blog = view["pages"]
    assert guide["title"] == "Timeouts - Docs" and guide["site"] == "docs.example.org" and guide["read"] and guide["cited"]
    assert (guide["notes"], guide["checked"], guide["failed"]) == (2, 1, 1) and guide["at"] > 0
    # A page a note names that was never read is listed too, and says so.
    assert blog == {**blog, "url": "https://blog.example.com/post", "read": False, "cited": False, "notes": 1, "checked": 0, "failed": 0}
    assert [note["checked"] for note in view["notes"]] == [True, False, None]
    assert view["queries"] == [{"query": "timeouts", "service": "My SearXNG", "found": 2},
                               {"query": "retries", "service": "My SearXNG", "found": 2}]
    words = {key: key for key in research.SOURCE_WORDS}
    document = research.sources_markdown(view, "Timeouts  of the client", {**words, "researchSources": "Sources", "researchSourceRead": "read"})
    assert document.startswith("# Timeouts of the client\n\n## Sources\n\n1. [Timeouts - Docs](https://docs.example.org/guide) — read; researchSourceCited; "
                               "researchSourceNotes: 2 (✓ 1, ✗ 1)\n2. [blog.example.com](https://blog.example.com/post) — researchSourceUnread; ")
    assert "1. The default timeout is five seconds. — [Timeouts - Docs](https://docs.example.org/guide)\n   > “raise an error after 5 seconds of network inactivity” — researchQuoteChecked" in document
    assert "— researchQuoteMissing" in document and "- timeouts — My SearXNG (2)" in document
    # After a restart the page read before is still one the agent has read.
    again = agent(tmp_path)
    assert again.known("https://docs.example.org/guide") and len(again.queries) == 2
    assert "have not read that page" not in again.research_note("One more finding from the guide.", "https://docs.example.org/guide", "")
    # A chat that never researched has nothing, and nothing breaks.
    assert research.sources_view(tmp_path / "none") == {"pages": [], "notes": [], "queries": []}


# The app's side ------------------------------------------------------------------------------
def test_the_brief_is_for_a_user_who_is_there(tmp_path):
    from test_qt_bridge import bridge_with_chat
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "ru"})
    try:
        texts = bridge.brief_texts(session, {})
        assert set(texts) == set(research_tools.BRIEF_TEXTS) and texts["researchBriefStart"] == "Начать"
        assert "{word}" in texts["researchBriefReply"]
        assert bridge.brief_texts(session, {"continuation": True})  # the user's own "Continue"
        # The app's own messages and a schedule's have nobody to answer a brief.
        for args in ({"automatic": True}, {"scheduled": "morning"}, {"continuation": True, "automatic": True}):
            assert bridge.brief_texts(session, args) is None
        # The task an agent started a chat with is not the user's; what they write there later is.
        session["parent_id"] = "parent"
        assert bridge.brief_texts(session, {}) is None
        session["messages"].append({"id": "m2", "role": "user", "text": "and the tests", "attachments": [], "images": []})
        assert bridge.brief_texts(session, {})
    finally:
        bridge.close()


def test_the_bridge_tries_a_service_and_keeps_two_notebooks(tmp_path):
    from test_desktop_features import call
    from test_qt_bridge import bridge_with_chat
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    site.asked = []
    threading.Thread(target=site.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{site.server_port}"
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        # Settings -> Research -> Test, with the key as it was just typed.
        row = {"name": "Local", "url": base + "/search?q={query}&token={key}", "api_key": "typed-key"}
        tried = call(app, bridge, "research_test", service=row, query="timeouts")
        assert tried["ok"] and tried["results"][0] == {"title": "Timeouts page", "url": base + "/page", "snippet": "About timeouts", "date": ""}
        assert any("q=timeouts&token=typed-key" in path for path in site.asked)
        # Saved, the key stays in Python: the page's copy has none, and the test still sends it.
        saved = call(app, bridge, "save_settings", research_services=[row])
        stored, = saved["research_services"]
        assert stored["has_key"] and "typed-key" not in json.dumps(saved)
        site.asked.clear()
        assert call(app, bridge, "research_test", service=stored, query="again")["ok"]
        assert any("q=again&token=typed-key" in path for path in site.asked)
        failed = call(app, bridge, "research_test", service={**stored, "url": base + "/missing?q={query}&token={key}"}, query="x")
        assert failed["ok"] is False and "HTTP 404" in failed["error"] and "typed-key" not in json.dumps(failed)
        # The Sources tab: what the chat's research left in its folder, with the same list as Markdown.
        runtime = bridge.settings.directory / "runtime" / session["id"]
        runtime.mkdir(parents=True)
        (runtime / "research-sources.json").write_text(json.dumps({"pages": [{"url": base + "/page", "title": "Timeouts", "at": 5}],
                                                                   "queries": [{"query": "timeouts", "service": "Local", "found": 1}]}), encoding="utf-8")
        (runtime / "research-notes.json").write_text(json.dumps([{"n": 1, "fact": "Five seconds by default.", "url": base + "/page",
                                                                  "quote": "after 5 seconds", "checked": True, "title": "Timeouts"}]), encoding="utf-8")
        session["messages"].append({"id": "a1", "role": "assistant", "complete": True,
                                    "blocks": [{"type": "content", "text": f"Five seconds [1]: {base}/page"}]})
        shown = call(app, bridge, "research_sources", id=session["id"])
        page, = shown["pages"]
        assert page["read"] and page["cited"] and (page["notes"], page["checked"]) == (1, 1) and shown["notes"][0]["checked"] is True
        assert shown["markdown"].startswith("# Parser fix\n\n## Sources\n\n1. [Timeouts](") and "quote checked" in shown["markdown"]
        # The engine says how much there is; the chat carries the count for the tab, and a version to read it again by.
        bridge.receive(session["id"], {"type": "research_sources", "payload": {"pages": 1, "notes": 1, "queries": 1}})
        bridge.receive(session["id"], {"type": "research_sources", "payload": {"pages": 2, "notes": 1, "queries": 1}})
        assert session["research"] == {"pages": 2, "notes": 1, "queries": 1, "version": 2}
        # The notebook window: the shared notebook, and the one of the open chat's project.
        call(app, bridge, "notes", action="save", title="Build", body="pytest runs from .venv", scope="project", id=session["id"])
        assert [note["title"] for note in call(app, bridge, "notes", scope="project", id=session["id"])] == ["Build"]
        assert call(app, bridge, "notes") == []
        assert project_notebook(tmp_path / "data", tmp_path).get("Build")["body"] == "pytest runs from .venv"
        # A chat on a branch of its own works in another folder and keeps its project's notebook.
        session.update(project=str(tmp_path / "branch"), worktree={"project": str(tmp_path), "path": str(tmp_path / "branch"), "branch": "x"})
        assert [note["title"] for note in call(app, bridge, "notes", scope="project", id=session["id"])] == ["Build"]
    finally:
        bridge.close()
        site.shutdown()
        site.server_close()


def test_a_hostile_page_is_read_in_linear_time():
    # Hundreds of thousands of unclosed tags and links once made the page parser run for hours.
    import time
    from sim_gui.services import research
    html = ("<html><body>" + "<i>" * 100000 + "</b>" * 100000 +
            "".join(f'<a href="https://x.example/{n}">l</a>' for n in range(30000)) + "</body></html>")
    started = time.monotonic()
    page = research.page_text(html, "https://x.example/")
    assert time.monotonic() - started < 20 and len(page["links"]) == 30000


def test_a_public_name_that_connects_to_a_private_address_is_refused(monkeypatch):
    # DNS rebinding: the check sees a public address, the connection goes to 127.0.0.1.
    import asyncio
    from sim_gui.services import research

    class Stream:
        def get_extra_info(self, name):
            return ("127.0.0.1", 8080) if name == "server_addr" else None

    class Response:
        status_code, headers, extensions = 200, {"content-type": "text/html"}, {"network_stream": Stream()}

        async def aiter_bytes(self):
            yield b"secret prompts"

    class Opened:
        async def __aenter__(self):
            return Response()

        async def __aexit__(self, *args):
            return False

    class Client:
        def stream(self, *args, **kwargs):
            return Opened()

    async def public(host):
        return host != "127.0.0.1"  # the name looks public; the address it connects to is not
    monkeypatch.setattr(research, "public_host", public)
    with pytest.raises(research.Blocked, match="private network"):
        asyncio.run(research.fetch(Client(), "http://rb.attacker.example:8080/slots", allowed=public))
