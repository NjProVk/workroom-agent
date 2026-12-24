"""Deep research: the search services, what comes back from them, a page as text, and the profiles.

A search service is an address with {query} in it. The ones that come with the app need no key;
the user's own (a SearXNG of theirs, a paid API) are kept in the settings, their keys apart from
them like every other key. Nothing here needs a package beyond httpx."""
from __future__ import annotations

import contextlib
import functools
from datetime import datetime, timezone
import html
from html.parser import HTMLParser
import ipaddress
import json
from pathlib import Path
import re
import socket
import time
from urllib.parse import parse_qsl, quote, urljoin, urlsplit, urlunsplit
import uuid

from sim_gui.services.updates import REPOSITORY
from sim_gui.services.wrong import Wrong
from sim_gui.version import VERSION

FRESH = ("day", "week", "month", "year")
TOKEN = re.compile(r"\{(query|count|freshness|lang|key)\}")
# A query parameter whose whole value is one placeholder: left out when that value is empty.
LONE = re.compile(r"[^=]*=\{(query|count|freshness|lang|key)\}")
LANG = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z]{2,4})?")
URL_IN_TEXT = re.compile(r"https?://[^\s<>\"'`\]\[)(}{|\\^]+")
AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
         "Chrome/126.0 Safari/537.36")
# Sites that turn away a browser's name from a program ask for the program's own: what it is and
# where its makers are found. Wikimedia answers 403 to everything else, a browser's name included.
TOOL_AGENT = f"WorkroomAgent/{VERSION} (+https://github.com/{REPOSITORY}; desktop research tool)"
OWN_NAME_SITES = ("wikipedia.org", "wikimedia.org", "wiktionary.org", "wikidata.org", "wikibooks.org", "wikiquote.org",
                  "wikisource.org", "wikivoyage.org", "wikinews.org", "wikiversity.org", "mediawiki.org")
MAX_SERVICES = 12
MAX_PROFILES = 20
PAGE_BYTES = 3_000_000
PDF_BYTES = 20_000_000
SERVICE_TEXT = {"name": 60, "about": 300, "url": 1000, "headers": 2000, "body": 4000, "results": 120, "title": 200,
                "link": 300, "snippet": 200, "date": 120, "freshness": 120, "lang": 12}
KINDS = {"auto", "json", "html", "feed"}
ROLES = {"general", "special"}

# No key needed. "special" ones answer only when the agent names them; the first "general" one
# of a profile takes every other query.
BUILTIN_SERVICES = [
    {"id": "duckduckgo", "name": "DuckDuckGo", "about": "General web search.", "role": "general", "kind": "html",
     "url": "https://html.duckduckgo.com/html/?q={query}&df={freshness}", "freshness": "d,w,m,y", "rate": 20},
    {"id": "wikipedia", "name": "Wikipedia", "about": "Encyclopedia articles; pass language for another edition.",
     "role": "special", "kind": "json", "lang": "en", "rate": 30, "headers": "User-Agent: " + TOOL_AGENT,
     "url": "https://{lang}.wikipedia.org/w/api.php?action=query&list=search&srsearch={query}&srlimit={count}&format=json&utf8=1",
     "results": "query.search", "title": "title", "link": "https://{lang}.wikipedia.org/?curid={pageid}",
     "snippet": "snippet", "date": "timestamp"},
    {"id": "arxiv", "name": "arXiv", "about": "Scientific preprints: physics, mathematics, computer science.",
     "role": "special", "kind": "feed", "rate": 15,
     "url": "https://export.arxiv.org/api/query?search_query=all:{query}&max_results={count}&sortBy=relevance"},
    {"id": "openalex", "name": "OpenAlex", "about": "Scholarly papers of every field, with DOI links.",
     "role": "special", "kind": "json", "rate": 30,
     "url": "https://api.openalex.org/works?search={query}&per-page={count}",
     "results": "results", "title": "display_name", "link": "doi|id", "date": "publication_date",
     "snippet": "primary_location.source.display_name"},
    {"id": "github", "name": "GitHub", "about": "Code repositories by name, topic or description.",
     "role": "special", "kind": "json", "rate": 8, "headers": "Accept: application/vnd.github+json",
     "url": "https://api.github.com/search/repositories?q={query}&per_page={count}",
     "results": "items", "title": "full_name", "link": "html_url", "snippet": "description", "date": "pushed_at"},
    {"id": "stackexchange", "name": "Stack Overflow", "about": "Programming questions with answers.",
     "role": "special", "kind": "json", "rate": 20,
     "url": "https://api.stackexchange.com/2.3/search/advanced?order=desc&sort=relevance&q={query}&site=stackoverflow&pagesize={count}",
     "results": "items", "title": "title", "link": "link", "date": "last_activity_date"},
]
BUILTIN_IDS = {row["id"] for row in BUILTIN_SERVICES}

# sources to read, rounds of search, results per query
DEPTHS = {"quick": (3, 2, 5), "normal": (8, 4, 8), "deep": (15, 6, 10)}
FORMATS = {"short", "detailed", "table", "custom"}
LANGUAGES = {"both", "question"}
BUILTIN_PROFILES = [
    {"id": "general", "depth": "normal", "format": "short", "services": ["duckduckgo", "wikipedia"],
     "goal": "A well-sourced answer to the question as it was asked."},
    {"id": "tech", "depth": "normal", "format": "short", "services": ["duckduckgo", "github", "stackexchange"],
     "sites": [], "local_first": True,
     "goal": "A technical answer: official documentation, source code and issue trackers come before blogs. "
             "Say which version each statement holds for, and show code that works."},
    {"id": "science", "depth": "deep", "format": "detailed", "services": ["arxiv", "openalex", "duckduckgo"],
     "goal": "A review of the scientific literature: primary sources only (papers, preprints), each with its "
             "authors, year and DOI or identifier. Keep what the authors conclude apart from what you conclude."},
    {"id": "compare", "depth": "normal", "format": "table", "services": ["duckduckgo"],
     "goal": "A comparison of products, services or options: the same criteria for each, taken from the "
             "makers' own pages first. Prices come with their date and region."},
    {"id": "news", "depth": "quick", "format": "short", "services": ["duckduckgo"],
     "goal": "What is happening now: the newest reports first, each fact with the date it was published. "
             "Search with freshness set, and say what is still unconfirmed."},
    {"id": "osint", "depth": "deep", "format": "detailed", "services": ["duckduckgo"],
     "goal": "An investigation from open sources: follow every name, number and document you discover with "
             "new queries (site:, filetype: and exact phrases help), check each key fact in an independent "
             "source, and give a timeline where events matter."},
]
PROFILE_IDS = {row["id"] for row in BUILTIN_PROFILES}
# The interface's texts of the brief as the user reads it outside the app (a messenger, a channel,
# the tray). The app sends them with each message of a user who is there to answer; the engine has none.
BRIEF_TEXTS = ("researchBrief", "researchBriefPlan", "researchBriefQueries", "researchBriefAssume",
               "researchBriefWhere", "researchBriefReply", "researchBriefStart")
PROFILE_DEFAULTS = {"name": "", "goal": "", "depth": "normal", "format": "short", "template": "", "services": [],
                    "sites": [], "blocked": [], "local_first": False, "language": "both", "save_report": False,
                    "brief": True, "notes": ""}


# The user's search services ------------------------------------------------------------------
def clean_services(rows, previous=()):
    """Validated services for settings.json. A typed key replaces the stored one, an empty field
    keeps it, clear_key forgets it."""
    from .secrets import forget_key, protect

    if not isinstance(rows, list) or len(rows) > MAX_SERVICES:
        raise Wrong(f"Search services: at most {MAX_SERVICES}", "wrongTooMany", tab="research", most=MAX_SERVICES)
    stored = {row.get("id"): row for row in previous if isinstance(row, dict)}
    result, names = [], {row["name"].casefold() for row in BUILTIN_SERVICES}
    for number, row in enumerate(rows):
        item = normal_service(row, number)
        if item["name"].casefold() in names:
            raise Wrong(f"Search services: the name {item['name']!r} is used twice", "wrongNameTwice", tab="research", row=number, field="name", name=item["name"])
        names.add(item["name"].casefold())
        old = stored.get(item["id"], {})
        protected = old.get("protected_key", "")
        if row.get("clear_key"):
            forget_key(protected)
            protected = ""
        if str(row.get("api_key") or "").strip():
            protected = protect(str(row["api_key"]).strip())
        if protected:
            item["protected_key"] = protected
        result.append(item)
    for identifier, old in stored.items():
        if old.get("protected_key") and not any(row["id"] == identifier for row in result):
            forget_key(old["protected_key"])
    return result


def normal_service(row, number=None):
    """One service as it is kept, without its key; ValueError says what is wrong with it."""
    if not isinstance(row, dict):
        raise ValueError("Search services: invalid entry")
    place = {"tab": "research", "row": number}
    item = {key: str(row.get(key) or "").strip()[:limit] for key, limit in SERVICE_TEXT.items()}
    identifier = str(row.get("id") or "")
    item["id"] = identifier if re.fullmatch(r"[a-z0-9-]{4,40}", identifier) and identifier not in BUILTIN_IDS \
        else "s-" + uuid.uuid4().hex[:10]
    if not item["name"]:
        raise Wrong("Search services: each needs a name", "wrongNoName", **place, field="name")
    parsed = urlsplit(TOKEN.sub("x", item["url"]))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise Wrong(f"{item['name']}: the address must start with http:// or https://", "wrongAddress", **place, field="url")
    if "{query}" not in item["url"] and "{query}" not in item["body"]:
        raise Wrong(f"{item['name']}: put {{query}} where the search words go", "wrongNoQuery", **place, field="url")
    item["method"] = "POST" if str(row.get("method") or "").upper() == "POST" or item["body"] else "GET"
    item["kind"] = str(row.get("kind") or "auto") if str(row.get("kind") or "auto") in KINDS else "auto"
    item["role"] = "special" if row.get("role") == "special" else "general"
    item["enabled"] = row.get("enabled") is not False
    try:
        item["rate"] = max(1, min(600, int(row.get("rate") or 30)))
    except (TypeError, ValueError):
        item["rate"] = 30
    for line in item["headers"].splitlines():
        if line.strip() and not re.fullmatch(r"[A-Za-z0-9-]{1,60}\s*:\s*.+", line.strip()):
            raise Wrong(f"{item['name']}: headers go one per line, as Name: value", "wrongHeaders", **place, field="headers")
    if item["lang"] and not LANG.fullmatch(item["lang"]):
        raise Wrong(f"{item['name']}: the language is a code such as en or ru", "wrongLanguage", **place, field="lang")
    return item


def catalog():
    """What the settings page shows of the built-in services and profiles."""
    return {"services": [{key: row.get(key, "") for key in ("id", "name", "about", "role")} for row in BUILTIN_SERVICES],
            "profiles": [{**PROFILE_DEFAULTS, **row} for row in BUILTIN_PROFILES]}


def public_services(rows):
    """What the page may see: everything but the key."""
    return [{**{k: v for k, v in row.items() if k != "protected_key"}, "has_key": bool(row.get("protected_key"))}
            for row in rows or []]


def services_for_worker(rows):
    """The engine gets the services without keys; a changed key still starts a new engine."""
    import hashlib
    return [{**{k: v for k, v in row.items() if k != "protected_key"},
             "key_tag": hashlib.sha256(row["protected_key"].encode()).hexdigest()[:10] if row.get("protected_key") else ""}
            for row in rows or []]


def service_keys(rows):
    from .secrets import unprotect
    return {row["id"]: unprotect(row["protected_key"]) for row in rows or [] if row.get("protected_key")}


# Profiles ------------------------------------------------------------------------------------
def _lines(value, limit, length=120):
    rows = value if isinstance(value, list) else str(value or "").replace(",", "\n").splitlines()
    seen = []
    for row in rows:
        text = str(row or "").strip()[:length]
        if text and text not in seen:
            seen.append(text)
    return seen[:limit]


def site_name(text):
    """docs.python.org from "https://docs.python.org/3/" or "docs.python.org/3"."""
    text = str(text or "").strip().lower()
    host = urlsplit(text if "://" in text else "//" + text).hostname or ""
    return host.removeprefix("www.") if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}|[a-z0-9-]+", host) else ""


def clean_profiles(rows):
    """The user's own profiles and their edits of the built-in ones (a row with a built-in id)."""
    if not isinstance(rows, list) or len(rows) > MAX_PROFILES:
        raise Wrong(f"Research profiles: at most {MAX_PROFILES}", "wrongTooMany", tab="research", most=MAX_PROFILES)
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Research profiles: invalid entry")
        identifier = str(row.get("id") or "")
        if not re.fullmatch(r"[a-z0-9-]{3,40}", identifier):
            identifier = "p-" + uuid.uuid4().hex[:10]
        if identifier in seen:
            continue
        seen.add(identifier)
        item = {"id": identifier, "name": str(row.get("name") or "").strip()[:60],
                "goal": str(row.get("goal") or "").strip()[:2000], "template": str(row.get("template") or "").strip()[:4000],
                "notes": str(row.get("notes") or "").strip()[:4000],
                "depth": row.get("depth") if row.get("depth") in DEPTHS else "normal",
                "format": row.get("format") if row.get("format") in FORMATS else "short",
                "language": row.get("language") if row.get("language") in LANGUAGES else "both",
                "local_first": bool(row.get("local_first")), "save_report": bool(row.get("save_report")),
                # On unless it was switched off: a profile saved before the brief existed has no value.
                "brief": row.get("brief") is not False,
                "services": [name for name in _lines(row.get("services"), 20, 40) if re.fullmatch(r"[a-z0-9-]{3,40}", name)],
                "sites": [name for name in map(site_name, _lines(row.get("sites"), 30)) if name],
                "blocked": [name for name in map(site_name, _lines(row.get("blocked"), 60)) if name]}
        if identifier not in PROFILE_IDS and not item["name"]:
            raise Wrong("Research profiles: each of your own needs a name", "wrongProfileName", tab="research", field="profile", profile=identifier)
        result.append(item)
    return result


def profiles(values):
    """Every profile as the engine uses it: the built-in ones (with the user's edits) and their own."""
    own = {row["id"]: row for row in values.get("research_profiles") or [] if isinstance(row, dict)}
    rows = []
    for base in BUILTIN_PROFILES:
        edit = own.pop(base["id"], None)
        row = {**PROFILE_DEFAULTS, **base, **(edit or {})}
        if edit is not None and not edit.get("goal"):
            row["goal"] = base["goal"]
        rows.append({**row, "builtin": True, "edited": edit is not None})
    return rows + [{**PROFILE_DEFAULTS, **row, "builtin": False} for row in own.values()]


def active_profile(values):
    rows = profiles(values)
    chosen = str(values.get("research_profile") or "general")
    return next((row for row in rows if row["id"] == chosen), rows[0])


def usable_services(values, profile):
    """The services of a profile in the order they are tried: the user's own general ones first
    (they chose to add them), then the profile's built-in ones, then the user's special ones."""
    own = [row for row in values.get("research_services") or [] if isinstance(row, dict) and row.get("enabled", True)]
    builtin = {row["id"]: row for row in BUILTIN_SERVICES}
    picked = [row for row in own if row.get("role") != "special"]
    picked += [builtin[name] for name in profile.get("services", []) if name in builtin]
    picked += [row for row in own if row.get("role") == "special"]
    seen, result = set(), []
    for row in picked:
        if row["id"] not in seen:
            seen.add(row["id"])
            result.append(row)
    return result


FORMAT_TEXT = {
    "short": "a short answer: the conclusion first, then the findings that support it, in a few paragraphs or a list",
    "detailed": "a detailed report: a summary first, then sections with the figures, dates and exact names; "
                "a timeline where events matter, the contradictions between sources, and what stays unknown",
    "table": "a comparison table with the same criteria for every option, then a short verdict on which fits "
             "what; each cell's fact carries its source",
}
DEPTH_TEXT = {
    "quick": "A quick look: read at least {sources} sources, one or two rounds of search.",
    "normal": "Read at least {sources} sources from different sites, up to {rounds} rounds of search, and check "
              "each key fact in a second, independent source.",
    "deep": "Go deep: read at least {sources} sources from different sites, {rounds} rounds of search or more. "
            "Check every key fact in two independent sources, prefer primary sources, and follow the names, "
            "terms and documents you discover with new queries.",
}


def research_prompt(profile, services, planning=True):
    """The part of the system prompt that deep research adds to the agent's usual rules."""
    sources, rounds, _count = DEPTHS[profile.get("depth") if profile.get("depth") in DEPTHS else "normal"]
    general = [row for row in services if row.get("role") != "special"]
    special = [row for row in services if row.get("role") == "special"]
    lines = [
        "## Deep research",
        "The user switched on deep research: answer from sources you actually read, not from memory. Work in "
        "rounds: search, read the best pages in full, note what you found, then search again with what you "
        "learned. Your other rules and tools stay as they are.",
        "- web_search takes several queries at once and returns titles, addresses and snippets. A snippet only "
        "points the way: never cite one, read the page.",
        "- read_pages returns several pages as text at once. With focus you get only the passages about your "
        "question, which keeps a long page small.",
        "- research_note records a finding with its address and the page's exact words; the app checks the quote "
        "against the page. Write one as soon as you find something: notes stay when the context is compacted, "
        "and research_notes returns them.",
    ]
    if profile.get("brief", True):
        lines.append(
            "- research_brief shows the user how you understood the question and what you will find out, and "
            "waits for their answer: they start the research, choose another depth or write what to change. "
            "Call it once, before the first web_search on a new question; web_search refuses to work until the "
            "user has seen a brief in this chat. A follow-up to a research they already agreed to needs none, "
            "and neither does reading an address they gave you.")
    lines += [
        "read_pages opens only an address that came from search results, a page you read, another tool's result "
        "or the user's message: never make an address up. When a page is blocked, empty or asks for a captcha, "
        "leave it and look for the same facts elsewhere.",
        DEPTH_TEXT[profile.get("depth") if profile.get("depth") in DEPTH_TEXT else "normal"].format(sources=sources, rounds=rounds),
    ]
    if profile.get("goal"):
        lines.append("What this research is for: " + profile["goal"])
    if special:
        lines.append("Besides " + (general[0]["name"] if general else "the general search") + ", use these sources by name "
                     "(services=[…]) where they fit: " + ", ".join(row["id"] for row in special) + ".")
    if not services:
        lines.append("No search service is switched on (Settings, Research): tell the user, and work with the "
                     "addresses they give you.")
    if profile.get("sites"):
        lines.append("Search these sites first (site:name in the query), the rest of the web after them: "
                     + ", ".join(profile["sites"]) + ".")
    if profile.get("local_first"):
        lines.append("Look in the project's own files first (and its knowledge base, when you have a tool for it); "
                     "go to the web for what they do not answer.")
    lines.append("Search in English and in the language of the question; write the answer in the language of the question."
                 if profile.get("language") != "question" else
                 "Search and answer in the language of the question.")
    if profile.get("format") == "custom" and profile.get("template"):
        shape = "follow this template:\n" + profile["template"]
    else:
        shape = FORMAT_TEXT.get(profile.get("format"), FORMAT_TEXT["short"])
    lines.append("The answer: " + shape + ". Put [n] after every fact and end with a Sources list, one line per "
                 "[n] with the page's title and address, only pages you read. Where sources disagree, show both "
                 "sides; what you could not find, say plainly.")
    if profile.get("save_report"):
        lines.append("Also save the answer as a file research/<YYYY-MM-DD>-<topic-in-a-few-words>.md in the project "
                     "folder, and tell the user its path.")
    if planning:
        lines.append("When you plan: split the question into sub-questions and write the first queries for each.")
    if profile.get("notes"):
        lines.append("The user's own instructions for research:\n" + profile["notes"])
    return "\n".join(lines)


# Requests ------------------------------------------------------------------------------------
def build_request(service, query, *, count=8, freshness="", lang="", key=""):
    """The HTTP request of one search: method, address, headers and body."""
    names = [value.strip() for value in str(service.get("freshness") or "").split(",")]
    fresh = ""
    if freshness in FRESH:
        fresh = names[FRESH.index(freshness)] if len(names) == 4 and names[FRESH.index(freshness)] else freshness
    lang = lang.lower() if LANG.fullmatch(str(lang or "")) else str(service.get("lang") or "")
    values = {"query": str(query), "count": str(int(count)), "freshness": fresh, "lang": lang, "key": str(key or "")}
    template = str(service["url"])
    base, mark, rest = template.partition("?")
    if mark:
        rest, hash_mark, fragment = rest.partition("#")
        kept = [part for part in rest.split("&") if part and not ((found := LONE.fullmatch(part)) and not values[found.group(1)])]
        template = base + ("?" + "&".join(kept) if kept else "") + hash_mark + fragment
    url = TOKEN.sub(lambda match: quote(values[match.group(1)], safe=""), template)
    headers = {"User-Agent": AGENT, "Accept": "*/*"}
    if lang:
        headers["Accept-Language"] = lang + ",en;q=0.7"
    for line in str(service.get("headers") or "").splitlines():
        name, mark, value = line.partition(":")
        if mark and name.strip():
            headers[name.strip()] = TOKEN.sub(lambda match: values[match.group(1)], value.strip())
    content = None
    body = str(service.get("body") or "")
    if body:
        if body.lstrip()[:1] in "{[":
            content = TOKEN.sub(lambda match: json.dumps(values[match.group(1)], ensure_ascii=False)[1:-1], body)
            headers.setdefault("Content-Type", "application/json")
        else:
            content = TOKEN.sub(lambda match: quote(values[match.group(1)], safe=""), body)
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    method = "POST" if service.get("method") == "POST" or content is not None else "GET"
    return {"method": method, "url": url, "headers": headers, "content": content.encode("utf-8") if content is not None else None,
            "values": values}


def hide_key(text, key):
    """An error may quote the address: never with the key in it."""
    text = str(text)
    for secret in {key, quote(key, safe="")} if key else ():
        text = text.replace(secret, "***")
    return text


# What a service answered ---------------------------------------------------------------------
URL_KEYS = ("url", "link", "href", "html_url", "permalink", "doi", "id")
TITLE_KEYS = ("title", "name", "full_name", "display_name", "headline")
TEXT_KEYS = ("content", "snippet", "description", "text", "body", "summary", "abstract", "excerpt")
DATE_KEYS = ("publishedDate", "published_date", "date", "published", "page_age", "age", "publication_date",
             "updated_at", "pushed_at", "created_at", "timestamp")
TAG = re.compile(r"<[^>]{0,2000}>")
SPACES = re.compile(r"\s+")


def plain(value, limit):
    text = html.unescape(TAG.sub(" ", str(value if value is not None else "")))
    text = SPACES.sub(" ", text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _path(data, spec):
    for key in str(spec).split("."):
        if isinstance(data, dict):
            data = data.get(key)
        elif isinstance(data, list) and key.lstrip("-").isdigit() and -len(data) <= int(key) < len(data):
            data = data[int(key)]
        else:
            return None
    return data


def _pick(row, spec, guesses, values):
    if spec and "{" in spec:
        return re.sub(r"\{([\w.-]+)\}", lambda match: str(values.get(match.group(1)) or _path(row, match.group(1)) or ""), spec)
    for name in (spec.split("|") if spec else guesses):
        value = _path(row, name.strip())
        if value not in (None, "", [], {}):
            return value
    return ""


def _find_rows(data, depth=0):
    """Without a path: the first list of objects that have an address."""
    if isinstance(data, list):
        if any(isinstance(row, dict) and any(str(row.get(key) or "").startswith("http") for key in URL_KEYS) for row in data):
            return data
        data = dict(enumerate(data[:5]))
    if isinstance(data, dict) and depth < 4:
        for value in data.values():
            found = _find_rows(value, depth + 1)
            if found:
                return found
    return []


def _date(value):
    if isinstance(value, (int, float)) and 10**8 < value < 10**11:
        return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d")
    text = str(value or "").strip()
    found = re.match(r"\d{4}-\d{2}-\d{2}", text)
    return found.group(0) if found else plain(text, 30)


STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2})T[\d:.]+Z?\s*")


def _result(title, link, snippet="", date=""):
    link = str(link or "").strip()
    snippet = plain(snippet, 400)
    stamp = STAMP.match(snippet)  # a search page may put the date in front of the snippet
    if stamp:
        snippet, date = snippet[stamp.end():], date or stamp.group(1)
    if link.startswith("//"):
        link = "https:" + link
    if not link.startswith(("http://", "https://")):
        return None
    return {"title": plain(title, 200) or link, "url": link, "snippet": plain(snippet, 240), "date": _date(date)}


def _json_results(service, data, values):
    rows = _path(data, service["results"]) if service.get("results") else _find_rows(data)
    results = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict):
            item = _result(_pick(row, service.get("title"), TITLE_KEYS, values), _pick(row, service.get("link"), URL_KEYS, values),
                           _pick(row, service.get("snippet"), TEXT_KEYS, values), _pick(row, service.get("date"), DATE_KEYS, values))
            if item:
                results.append(item)
    return results


def _feed_results(text):
    """Atom and RSS: arXiv, a site's own search feed."""
    return [{key: value for key, value in row.items() if key != "id"} for row in feed_entries(text)]


def feed_entries(text):
    """The entries of a feed as results, each with its own id."""
    if re.search(r"<!(DOCTYPE|ENTITY)", text[:20000], re.I):
        raise ValueError("the feed declares entities; it is not read")
    from xml.etree import ElementTree
    root = ElementTree.fromstring(text.encode("utf-8"))
    local = lambda node: node.tag.rsplit("}", 1)[-1].lower() if isinstance(node.tag, str) else ""
    results = []
    for entry in root.iter():
        if local(entry) not in {"entry", "item"}:
            continue
        fields, link = {}, ""
        for child in entry:
            name = local(child)
            if name == "link":
                target = child.get("href") or (child.text or "").strip()
                if target and (not link or child.get("rel") in (None, "alternate")) and child.get("type") != "application/pdf":
                    link = target
            elif name not in fields:
                fields[name] = "".join(child.itertext())
        item = _result(fields.get("title"), link or fields.get("id") or fields.get("guid"),
                       fields.get("summary") or fields.get("description") or fields.get("content"),
                       fields.get("published") or fields.get("updated") or fields.get("pubdate") or fields.get("date"))
        if item:
            results.append({**item, "id": fields.get("guid") or fields.get("id") or ""})
    return results


def seconds(told) -> float:
    """What Retry-After says: seconds, or a date to wait for."""
    try:
        return max(0.0, float(told))
    except (TypeError, ValueError):
        pass
    from email.utils import parsedate_to_datetime
    try:
        return max(0.0, parsedate_to_datetime(str(told)).timestamp() - time.time())
    except (TypeError, ValueError):
        return 0.0


WRAPPED = ("uddg", "url", "u", "q", "target", "to", "redirect", "dest", "r")


def unwrap(link):
    """A search page's redirect link (…/l/?uddg=https%3A…) to the address it leads to."""
    parts = urlsplit(link)
    for name, value in parse_qsl(parts.query):
        if name in WRAPPED and value.startswith(("http://", "https://")):
            return value
    return link


def site_of(url):
    """example.co from www.docs.example.co: enough to tell a search page's own links from results."""
    host = (urlsplit(url).hostname or "").lower()
    pieces = host.split(".")
    return ".".join(pieces[-2:]) if len(pieces) > 2 and not host.replace(".", "").isdigit() else host


class _Anchors(HTMLParser):
    """A page as a run of links and the text between them."""
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.items, self.skip, self.link, self.text = base, [], 0, None, []

    def flush(self):
        text = SPACES.sub(" ", "".join(self.text)).strip()
        self.text = []
        if text:
            self.items.append((self.link, text))

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "template", "svg", "select"}:
            self.skip += 1
        elif tag == "a" and not self.skip:
            self.flush()
            self.link = urljoin(self.base, dict(attrs).get("href") or "")
        elif tag in {"br", "p", "div", "td", "li", "h1", "h2", "h3", "h4"}:
            self.text.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "template", "svg", "select"}:
            self.skip = max(0, self.skip - 1)
        elif tag == "a" and self.link is not None:
            self.flush()
            self.link = None

    def handle_data(self, data):
        if not self.skip:
            self.text.append(data)


def _html_results(text, base):
    """A search page without an API: each run of links to the same outside address is one result,
    its first link the title, the text around it the snippet."""
    parser = _Anchors(base)
    parser.feed(text)
    parser.close()
    parser.flush()
    home = site_of(base)
    results, current = [], None
    for link, words in parser.items:
        target = unwrap(link) if link else ""
        outside = target.startswith(("http://", "https://")) and site_of(target) != home
        if outside:
            key = url_key(target)
            if current is None or current["key"] != key:
                current = {"key": key, "url": target, "title": "", "snippet": []}
                results.append(current)
            looks_like_address = " " not in words and ("." in words or "/" in words)
            if not current["title"] and not looks_like_address and len(words) >= 3:
                current["title"] = words
            elif not looks_like_address:
                current["snippet"].append(words)
        elif current is not None and link is None and len(" ".join(current["snippet"])) < 320:
            current["snippet"].append(words)
        elif link:
            current = None
    return [item for item in (_result(row["title"], row["url"], " ".join(row["snippet"])) for row in results if row["title"]) if item]


def parse_results(service, text, content_type="", url="", values=None):
    kind = service.get("kind") or "auto"
    start = text.lstrip()[:200].lower()
    if kind == "auto":
        if "json" in content_type or start[:1] in ("{", "["):
            kind = "json"
        elif start.startswith("<?xml") or start.startswith(("<feed", "<rss")) or any(word in content_type for word in ("atom", "rss", "/xml")):
            kind = "feed"
        else:
            kind = "html"
    if kind == "json":
        return _json_results(service, json.loads(text), values or {})
    if kind == "feed":
        return _feed_results(text)
    return _html_results(text, url or service.get("url", ""))


# Addresses -----------------------------------------------------------------------------------
def url_key(url):
    """One key for http and https, with and without www. or a closing slash; "" when it is no web address."""
    parts = urlsplit(str(url or "").strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return ""
    host = parts.hostname.lower().removeprefix("www.")
    if parts.port and parts.port not in (80, 443):
        host += f":{parts.port}"
    return host + (parts.path.rstrip("/") or "") + ("?" + parts.query if parts.query else "")


def urls_in(text, limit=400):
    found = []
    for match in URL_IN_TEXT.finditer(str(text or "")):
        url = match.group(0).rstrip(".,;:!?…»”’'\"")
        if url not in found:
            found.append(url)
            if len(found) >= limit:
                break
    return found


async def public_host(host):
    """Whether a name leads only to public addresses: a page must not send the agent into the
    user's own network."""
    host = str(host or "").split("%")[0].strip("[]")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            import asyncio
            found = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except OSError:
            return False
        addresses = [ipaddress.ip_address(row[4][0].split("%")[0]) for row in found]
    return bool(addresses) and all(address.is_global for address in addresses)


@functools.lru_cache(maxsize=1)
def trust():
    """The certificates sites are checked against: reading them takes a fifth of a second of work, once for all clients."""
    import httpx
    return httpx.create_ssl_context()


def web_client(proxy="", timeout=25.0, everything=False):
    """The client the app itself reads the web with (search, pages, pictures): through the proxy
    chosen for HTTP tools (Settings -> Proxies), except what is on this computer or the local network
    (a search service of the user's own). An answer that came through it says so ("proxied").
    everything: also the local network goes through it (a chat under a security program)."""
    import httpx
    limits = httpx.Timeout(timeout, connect=10)
    if not proxy:
        return httpx.AsyncClient(timeout=limits, follow_redirects=False, verify=trust())

    class Routed(httpx.AsyncBaseTransport):
        def __init__(self):
            self.direct, self.through = httpx.AsyncHTTPTransport(verify=trust()), httpx.AsyncHTTPTransport(verify=trust(), proxy=proxy)

        async def handle_async_request(self, request):
            if near(request.url.host) and not everything:
                return await self.direct.handle_async_request(request)
            response = await self.through.handle_async_request(request)
            response.extensions["proxied"] = True
            return response

        async def aclose(self):
            await self.direct.aclose()
            await self.through.aclose()
    return httpx.AsyncClient(timeout=limits, follow_redirects=False, transport=Routed())


def near(host) -> bool:
    """A host named as one on this computer or the local network."""
    host = str(host or "").strip("[]").lower()
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return host == "localhost" or host.endswith((".localhost", ".local"))


class Blocked(Exception):
    pass


PLAIN_HEADERS = {"user-agent", "accept", "accept-language"}


def agent_for(url) -> str:
    """The name the app gives when it asks a site for a page or a file."""
    host = (urlsplit(str(url)).hostname or "").lower()
    return TOOL_AGENT if any(host == site or host.endswith("." + site) for site in OWN_NAME_SITES) else AGENT


async def fetch_page(client, url, accept, headers=None, **options):
    """A page or a file for the reader. A site that refuses a browser's name from a program (403) is
    asked once more under the program's own name; that is saying who asks, not a way around a refusal.
    Under a security program the name is the program's to choose, and nothing is asked twice."""
    agent = agent_for(url)
    answer = await fetch(client, url, headers={**(headers or {}), "User-Agent": agent, "Accept": accept}, **options)
    if answer["status"] == 403 and agent != TOOL_AGENT and options.get("leave") is None:
        answer = await fetch(client, url, headers={"User-Agent": TOOL_AGENT, "Accept": accept}, **options)
    return answer


async def fetch(client, url, *, method="GET", headers=None, content=None, limit=PAGE_BYTES, allowed=None, leave=None):
    """One request, redirects followed by hand so each hop is checked. allowed(host) says whether a
    host may be opened at all (None: any). leave: the word of a chat's security program on each request
    (engine/program_gate.py, PageLeave); what it lets go needs no other but on this computer."""
    before = ""
    for _hop in range(6):
        host = urlsplit(url).hostname or ""
        told = None
        if leave is not None:
            try:
                told = await leave.ask(method, url, before)
            except PermissionError as exc:
                raise Blocked(str(exc)) from None
            given = told.get("headers") or {}
            headers = {**{name: value for name, value in (headers or {}).items() if name.lower() not in {key.lower() for key in given}}, **given}
        if allowed is not None and (told is None or told.get("kind") == "own") and not await allowed(host):
            raise Blocked(f"{host} is in a private network: the app does not open it for a page's sake. "
                          "The user can give this address themselves.")
        # A public name checked above may answer with a private address when it is asked again to
        # connect (DNS rebinding): the address really connected to is checked once more. What a cloud
        # keeps for its machines (169.254.…) is closed under any name, one of the user's own network too.
        public = allowed is not None and told is None and await public_host(host)
        async with asked(client, leave, told, method, url, headers=headers, content=content) as response:
            if allowed is not None and told is None and not response.extensions.get("proxied"):  # there the address is the proxy's
                stream = response.extensions.get("network_stream")
                peer = stream.get_extra_info("server_addr") if stream is not None else None
                if peer and (public and not await public_host(str(peer[0])) or ipaddress.ip_address(str(peer[0]).split("%")[0]).is_link_local):
                    raise Blocked(f"{host} led to an address in a private network: the app does not open it for a page's sake.")
            if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("location"):
                before, url = url, urljoin(url, response.headers["location"])
                if headers and (urlsplit(url).hostname or "") != host:
                    # Another host gets none of the service's own headers: its key may be one of them.
                    headers = {name: value for name, value in headers.items() if name.lower() in PLAIN_HEADERS}
                if response.status_code == 303:
                    method, content = "GET", None
                continue
            kind = response.headers.get("content-type", "").lower()
            ceiling = PDF_BYTES if "pdf" in kind else limit
            chunks, size = [], 0
            async for chunk in response.aiter_bytes():
                chunks.append(chunk)
                size += len(chunk)
                if size >= ceiling:
                    break
            return {"url": url, "status": response.status_code, "type": kind, "body": b"".join(chunks)[:ceiling],
                    "cut": size >= ceiling, "headers": response.headers}
    raise Blocked("too many redirects")


@contextlib.asynccontextmanager
async def asked(client, leave, told, method, url, **request):
    """The answer to a request; a security program's desk hears how it went."""
    try:
        async with client.stream(method, url, **request) as response:
            if told is not None:
                await leave.ended(told, response.status_code, response.headers.get("retry-after"))
                told = None
            yield response
    except Exception as exc:
        if told is not None:
            await leave.ended(told, type(exc).__name__)
        raise


def decode(body, content_type=""):
    found = re.search(r"charset=[\"']?([\w.-]+)", content_type) or re.search(rb"charset=[\"']?([\w.-]+)", body[:4096])
    name = found.group(1) if found else "utf-8"
    name = name.decode("ascii", "replace") if isinstance(name, bytes) else name
    try:
        return body.decode(name, "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


async def search(client, service, query, *, count=8, freshness="", lang="", key=""):
    """One query on one service: (results, error). The error never holds the key."""
    request = build_request(service, query, count=count, freshness=freshness, lang=lang, key=key)
    try:
        answer = await fetch(client, request["url"], method=request["method"], headers=request["headers"],
                             content=request["content"])
    except Blocked as exc:
        return [], str(exc)
    except Exception as exc:
        return [], hide_key(f"{type(exc).__name__}: {exc}"[:300], key)
    text = decode(answer["body"], answer["type"])
    if answer["status"] >= 400:
        return [], f"HTTP {answer['status']}" + (": " + hide_key(plain(text, 160), key) if text.strip() else "")
    try:
        results = parse_results(service, text, answer["type"], answer["url"], request["values"])
    except Exception as exc:
        return [], f"the answer could not be read ({type(exc).__name__}: {str(exc)[:120]})"
    if not results and re.search(r"captcha|anomaly|unusual traffic|are you a robot", text[:20000], re.I):
        return [], "the service asks for a captcha"
    return results[:max(1, int(count))], ""


def try_service(service, query, key="", count=5, proxy=""):
    """Settings -> Research -> Test: what a query returns, for the page."""
    async def run():
        async with web_client(proxy, 20) as client:
            return await search(client, service, query, count=count, key=key)

    import asyncio
    started = time.monotonic()
    try:
        results, error = asyncio.run(run())
    except Exception as exc:
        results, error = [], hide_key(f"{type(exc).__name__}: {exc}"[:300], key)
    return {"ok": bool(results) and not error, "error": error or ("" if results else "no results"),
            "results": results, "seconds": round(time.monotonic() - started, 1)}


# A page as text ------------------------------------------------------------------------------
SKIPPED = {"script", "style", "noscript", "template", "svg", "canvas", "iframe", "nav", "footer", "aside",
           "button", "select", "textarea", "dialog", "object", "video", "audio"}
BLOCKS = {"p", "div", "section", "article", "main", "ul", "ol", "table", "thead", "tbody", "tr", "dl", "dt", "dd",
          "figure", "figcaption", "header", "address", "details", "summary", "h1", "h2", "h3", "h4",
          "h5", "h6", "li", "pre", "blockquote", "body", "html", "form", "fieldset"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "source", "track", "wbr", "param"}
SKIPPED_ROLES = {"navigation", "banner", "contentinfo", "search", "complementary", "dialog", "menu", "toolbar"}
MARKED = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "#### ", "h6": "#### ", "li": "- ",
          "blockquote": "> "}


class _Page(HTMLParser):
    """Every open element is kept on a stack, so a part to leave out (a menu, a footer) or the
    article itself ends where its own tag closes, also when tags inside it were never closed."""
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.blocks, self.links, self.buffer, self.open = [], [], [], []
        # How many elements of each name are open, and the links as a set: a hostile page with
        # hundreds of thousands of unclosed tags or links must cost a linear time, not a square one.
        self.counts, self.seen_links = {}, set()
        self.skip = self.main = self.pre = 0
        self.prefix = ""
        self.title, self.heading, self.date = "", "", ""
        self.in_title = False
        self.anchor = None
        self.linked = set()

    def flush(self):
        raw = "".join(self.buffer)
        self.buffer = []
        text = raw.strip("\n") if self.pre else SPACES.sub(" ", raw).strip()
        if not text or text in ("|", "-"):
            return
        if self.pre:
            text = "```\n" + text + "\n```"
        elif self.prefix:
            text = self.prefix + text
        self.blocks.append((text, self.main > 0))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            name = (attrs.get("property") or attrs.get("name") or "").lower()
            if name == "og:title" and not self.heading:
                self.heading = attrs.get("content") or ""
            if name in {"article:published_time", "date", "dc.date", "citation_publication_date", "pubdate"} and not self.date:
                self.date = _date(attrs.get("content"))
            return
        if tag in VOID:
            if tag in {"br", "hr"} and not self.skip:
                self.flush()
            return
        role = (attrs.get("role") or "").lower()
        if tag in SKIPPED or role in SKIPPED_ROLES or (tag == "header" and not self.main):
            self.skip += 1
            self.push(tag, "skip")
            return
        if tag in {"main", "article"} or role == "main":
            if not self.skip:
                self.flush()
            self.main += 1
            self.push(tag, "main")
            return
        self.push(tag, "")
        if tag == "a":
            target = urljoin(self.base, attrs.get("href") or "").split("#")[0]
            if target.startswith(("http://", "https://")):
                if target not in self.seen_links:
                    self.seen_links.add(target)
                    self.links.append(target)
                if not self.skip:
                    self.anchor = (target, len(self.buffer))
            return
        if self.skip:
            return
        if tag == "title":
            self.in_title = True
        elif tag in {"td", "th"}:
            self.buffer.append(" | " if self.buffer else "")
        elif tag in BLOCKS:
            self.flush()
            if tag in MARKED:
                self.prefix = MARKED[tag]
            if tag == "pre":
                self.pre += 1

    def push(self, tag, flag):
        self.open.append((tag, flag))
        self.counts[tag] = self.counts.get(tag, 0) + 1

    def handle_endtag(self, tag):
        if not self.counts.get(tag):
            return
        while self.open:
            name, flag = self.open.pop()
            self.counts[name] -= 1
            if flag == "skip":
                self.skip = max(0, self.skip - 1)
            elif flag == "main":
                if not self.skip:
                    self.flush()
                self.main = max(0, self.main - 1)
            elif not self.skip:
                self.closed(name, name == tag)
            if name == tag:
                break

    def closed(self, name, own):
        """The end of an element: by its own tag, or by the end of one around it (a list item
        nobody closed must not leave its mark on what follows the list)."""
        if name == "title":
            self.in_title = False
        elif name == "a" and self.anchor:
            target, start = self.anchor
            self.anchor = None
            words = SPACES.sub(" ", "".join(self.buffer[start:])).strip()
            if not own:
                return
            if not any(letter.isalnum() for letter in words):
                del self.buffer[start:]  # a mark beside a heading, an icon
            elif target not in self.linked and not self.pre and len(words) < 200 and url_key(target) != url_key(self.base):
                self.linked.add(target)
                self.buffer[start:] = [f"[{words}]({target})"]
        elif name in BLOCKS:
            self.flush()
            if name == "pre":
                self.pre = max(0, self.pre - 1)
            if name in MARKED:
                self.prefix = ""

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.buffer.append(data)


def page_text(source, url):
    """A page's title, date, links and its text as light Markdown: the article when the page marks
    one, the whole page without its menus otherwise."""
    parser = _Page(url)
    try:
        parser.feed(source)
        parser.close()
    except Exception:
        pass
    parser.flush()
    inside = [text for text, main in parser.blocks if main]
    everything = [text for text, _main in parser.blocks]
    size = sum(map(len, inside))
    blocks = inside if size >= 600 and size >= 0.3 * sum(map(len, everything)) else everything
    parts, previous = [], ""
    for text in blocks:
        if text == previous:
            continue
        joined = bool(parts) and text.startswith("- ") and previous.startswith("- ") or (" | " in text and " | " in previous)
        parts.append(("\n" if joined else "\n\n") + text if parts else text)
        previous = text
    title = plain(parser.title or parser.heading, 200)
    return {"title": title, "date": parser.date, "text": "".join(parts), "links": parser.links}


def pdf_text(body, limit=400_000):
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    import io
    reader = PdfReader(io.BytesIO(body))
    parts, size = [], 0
    for number, page in enumerate(reader.pages, 1):
        words = (page.extract_text() or "").strip()
        if words:
            parts.append(f"(page {number})\n{words}")
            size += len(words)
            if size >= limit:
                break
    return "\n\n".join(parts)


def focused(text, focus, budget):
    """Only the passages of a page that share words with the question, in the page's order."""
    from .notebook import terms
    words = terms(focus, 30)
    blocks = [block for block in text.split("\n\n") if block.strip()]
    if not words or not blocks:
        return text[:budget], False
    scored = []
    for index, block in enumerate(blocks):
        folded = block.casefold()
        hits = sum(1 for word in words if word in folded)
        if hits:
            scored.append((hits * (2 if block.startswith("#") else 1), index))
    if not scored:
        return text[:budget], False
    keep, used = set(), 0
    for _score, index in sorted(scored, key=lambda row: (-row[0], row[1])):
        # The heading above a passage says what it is about.
        above = next((i for i in range(index - 1, max(-1, index - 6), -1) if blocks[i].startswith("#")), None)
        for one in ([above] if above is not None else []) + [index]:
            if one not in keep and used + len(blocks[one]) <= budget:
                keep.add(one)
                used += len(blocks[one]) + 2
        if used >= budget:
            break
    if not keep:
        return blocks[scored[0][1]][:budget], True
    parts, last = [], None
    for index in sorted(keep):
        if last is not None and index != last + 1:
            parts.append("[…]")
        parts.append(blocks[index])
        last = index
    return "\n\n".join(parts), True


LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
WORD = re.compile(r"\w+")


def _words(text):
    return " ".join(WORD.findall(LINK.sub(r"\1", str(text)).casefold()))


def quote_found(text, quote):
    """Whether a page holds the words quoted from it. Case, punctuation and line breaks do not
    count; "…" in the quote stands for words left out."""
    page = " " + _words(text) + " "
    pieces = [piece for piece in (_words(part) for part in re.split(r"\.{3,}|…|\[\.\.\.\]|\[…\]", str(quote))) if piece]
    if not pieces or sum(map(len, pieces)) < 12:
        return None
    at = 0
    for piece in pieces:
        at = page.find(" " + piece + " ", at)
        if at < 0:
            return False
        at += len(piece)
    return True


# The sources of a chat's research ------------------------------------------------------------
def _load(path, empty):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    return value if isinstance(value, type(empty)) else empty


def host_of(url):
    """The site a page is on, as its address names it (docs.example.org), without a leading www."""
    return (urlsplit(str(url or "")).hostname or "").removeprefix("www.")


def sources_view(runtime, answers=()):
    """What a chat's research left in its folder, for the Sources panel: the pages it read, each
    with how many notes cite it, how many of their quotes the app found on the page and whether
    the answers name it; the notes themselves; the queries that were asked."""
    runtime = Path(runtime)
    saved = _load(runtime / "research-sources.json", {})
    notes = [row for row in _load(runtime / "research-notes.json", []) if isinstance(row, dict) and row.get("fact")]
    cited = {url_key(url) for answer in answers for url in urls_in(str(answer or ""), 2000)}
    rows = {}

    def row(url, title="", read=False, **more):
        key = url_key(url)
        if not key:
            return None
        found = rows.get(key)
        if found is None:
            found = rows[key] = {"url": url, "title": title, "site": host_of(url), "read": False, "cited": key in cited,
                                 "notes": 0, "checked": 0, "failed": 0, "at": 0, "date": ""}
        found["read"] = found["read"] or read
        found["title"] = found["title"] or title
        found.update({key: value for key, value in more.items() if value})
        return found

    for page in saved.get("pages") or []:
        if isinstance(page, dict):
            row(str(page.get("url") or ""), str(page.get("title") or ""), True, at=int(page.get("at") or 0),
                date=str(page.get("date") or ""))
    shown = []
    for note in notes:
        found = row(str(note.get("url") or ""), str(note.get("title") or ""))
        if found is not None:
            found["notes"] += 1
            found["checked"] += note.get("checked") is True
            found["failed"] += note.get("checked") is False
        shown.append({"n": int(note.get("n") or 0), "fact": str(note.get("fact") or ""), "url": str(note.get("url") or ""),
                      "quote": str(note.get("quote") or ""), "checked": note.get("checked"),
                      "title": str(note.get("title") or "")})
    queries = [{"query": str(item.get("query") or ""), "service": str(item.get("service") or ""), "found": int(item.get("found") or 0)}
               for item in (saved.get("queries") or [])[-200:] if isinstance(item, dict) and item.get("query")]
    return {"pages": list(rows.values()), "notes": shown, "queries": queries}


SOURCE_WORDS = ("researchSources", "researchSourceNotes", "researchSourceQueries", "researchSourceRead", "researchSourceUnread",
                "researchSourceCited", "researchQuoteChecked", "researchQuoteMissing", "researchQuoteNone")


def sources_markdown(view, title, words):
    """The same as a document to keep or send: the sources with their links, the notes with their
    quotes, the queries. words: the interface's texts for the headings and marks (SOURCE_WORDS)."""
    say = lambda key: str(words.get(key) or key)  # noqa: E731
    clean = lambda value: " ".join(str(value or "").split())  # noqa: E731
    lines = [f"# {clean(title) or say('researchSources')}", "", f"## {say('researchSources')}", ""]
    for number, page in enumerate(view["pages"], 1):
        marks = [say("researchSourceRead" if page["read"] else "researchSourceUnread")]
        if page["cited"]:
            marks.append(say("researchSourceCited"))
        if page["notes"]:
            marks.append(f"{say('researchSourceNotes')}: {page['notes']} (✓ {page['checked']}, ✗ {page['failed']})")
        lines.append(f"{number}. [{clean(page['title']) or page['site'] or page['url']}]({page['url']}) — " + "; ".join(marks))
    if view["notes"]:
        lines += ["", f"## {say('researchSourceNotes')}", ""]
        for note in view["notes"]:
            source = f" — [{clean(note['title']) or host_of(note['url']) or note['url']}]({note['url']})" if note["url"] else ""
            lines.append(f"{note['n']}. {clean(note['fact'])}{source}")
            if note["quote"]:
                mark = {True: "researchQuoteChecked", False: "researchQuoteMissing"}.get(note["checked"], "researchQuoteNone")
                lines.append(f"   > “{clean(note['quote'])}” — {say(mark)}")
    if view["queries"]:
        lines += ["", f"## {say('researchSourceQueries')}", ""]
        lines += [f"- {clean(item['query'])} — {clean(item['service'])} ({item['found']})" for item in view["queries"]]
    return "\n".join(lines) + "\n"
