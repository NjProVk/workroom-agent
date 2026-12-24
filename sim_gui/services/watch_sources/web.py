"""A page or one place on it, a feed, a value of a JSON answer: read as the app reads any page (services/research.py),
through the user's proxy, no address of the local network but the one the user gave to this watcher."""
from __future__ import annotations

import json
import re
import socket
from urllib.parse import urljoin, urlsplit

from .. import research
from .base import Context, Reading, Trouble, run

FEED = "application/rss+xml,application/atom+xml,application/xml;q=0.9,text/xml;q=0.8,*/*;q=0.5"
# Where a site that does not name its feed usually has it.
USUAL = ("feed", "rss.xml", "atom.xml", "feed.xml", "index.xml", "rss")
NEVER = re.compile(r"(?i)169\.254\.|fe80:|metadata\.google\.internal$|instance-data$")  # what a cloud tells its machines
CHOICES = 40
THIN = 40    # characters: a page with less in it, and with scripts, is drawn by them
SILENT = {"away", "late", "noName"}  # nobody answered: a site that is down, or this computer without a network
SHORT = 200  # a text of this size may be one value


def fetch(url, accept, source, context: Context, remember=True) -> dict | None:
    """The answer, or None when the site says that nothing changed since the last time."""
    async def go():
        own = (urlsplit(url).hostname or "").lower()

        async def allowed(host):
            if NEVER.search(host):
                return False
            return bool(source.get("local")) and host.lower() == own or await research.public_host(host)
        headers = {}
        if remember and context.kept.get("url") == url:
            headers = {name: context.kept[key] for name, key in (("If-None-Match", "etag"), ("If-Modified-Since", "modified")) if context.kept.get(key)}
        async with research.web_client(context.proxy) as client:
            return await research.fetch_page(client, url, accept, headers=headers, allowed=allowed)
    try:
        answer = run(go(), context.stop)
    except Trouble:
        raise
    except research.Blocked as exc:
        where = stands(urlsplit(url).hostname or "")
        if where == "nowhere":
            raise Trouble("noName", urlsplit(url).hostname) from None
        if where == "near" and not source.get("local"):
            raise Trouble("local", urlsplit(url).netloc.rpartition("@")[2]) from None
        raise Trouble("blocked", exc) from None
    except Exception as exc:
        raise unanswered(exc, urlsplit(url).hostname) from None
    status, told = answer["status"], answer.get("headers") or {}
    if status == 304:
        return None
    if status in {429, 503}:
        raise Trouble("slow", status, wait=research.seconds(told.get("retry-after")))
    if status >= 400:
        raise Trouble("refused" if status in {401, 403} else "missing" if status in {404, 410} else "server", status)
    if remember:
        context.kept.clear()
        context.kept.update(url=url, etag=told.get("etag") or "", modified=told.get("last-modified") or "")
    return {**answer, "text": research.decode(answer["body"], answer["type"])}


def unanswered(exc, host) -> Trouble:
    """Why nothing came, by a name the page has a sentence for."""
    import httpx
    if isinstance(exc, httpx.TimeoutException):
        return Trouble("late")
    said = str(exc)
    return Trouble("certificate") if "CERTIFICATE" in said else Trouble("noName", host) if re.search(r"getaddrinfo|[Nn]ame or service|nodename", said) else Trouble("away")


def stands(host) -> str:
    """Where a name leads: "far", "near" (this computer or its network) or "nowhere"."""
    if research.near(host):
        return "near"
    if run(research.public_host(host)):
        return "far"
    try:
        socket.getaddrinfo(str(host).strip("[]"), None)
    except OSError:
        return "nowhere"
    return "near"


def page(source, address, context: Context) -> Reading | None:
    from . import place
    from ..watchers import number
    wanted, drawn = source.get("place") or {}, bool(source.get("render"))
    named = bool(wanted.get("selector") or wanted.get("near"))
    if drawn:
        text, base = rendered(address, source, context), address
    else:
        answer = fetch(address, "text/html,*/*", source, context)
        if answer is None:
            return None
        text, base = answer["text"], answer["url"]
        if "html" not in answer["type"] and "<html" not in text[:2000].lower():
            return Reading(text=text[:200_000], number=number(text) if len(text) < SHORT else None, title=urlsplit(base).netloc)
    try:
        root = place.tree(text)
        found = where(root, wanted) if named else None
    except ValueError as exc:
        raise Trouble("place", exc) from None
    body = research.page_text(text, base)
    if not drawn and (found is None if named else len(body["text"]) < THIN and "<script" in text.lower()):
        # What is looked for is not in the page as it comes: its scripts may put it there.
        if context.render is None:
            raise Trouble("scripts" if "<script" in text.lower() and len(body["text"]) < THIN else "place")
        context.kept.clear()  # an unchanged source says nothing of what the scripts draw
        reading = page({**source, "render": True}, address, context)
        return Reading(**{**vars(reading), "found": {**reading.found, "render": True}})
    if named and found is None:
        raise Trouble("place")
    said = found if named else body["text"]
    return Reading(text=said, number=number(said) if named else None, title=body["title"], found={"place": {**wanted, "text": " ".join(said.split())[:300]}} if named else {})


def where(root, wanted) -> str | None:
    """By the selector, and by the words beside it when the page was made anew and the selector leads nowhere."""
    from . import place
    if wanted.get("selector"):
        node = place.select(root, wanted["selector"])
        if node is not None and node.lines():
            return "\n".join(node.lines())
        if node is not None and node.attributes.get("content"):
            return node.attributes["content"]  # <meta itemprop="price" content="92000">
    return place.beside(root, wanted["near"]) if wanted.get("near") else None


def rendered(address, source, context: Context) -> str:
    if context.render is None:
        raise Trouble("scripts")
    return context.render(address, bool(source.get("local")))


def feed(source, address, context: Context) -> Reading | None:
    """A feed, or the feed of a site: the one its page names, else where feeds usually are."""
    answer = fetch(address, FEED, source, context)
    if answer is None:
        return None
    rows = entries(answer["text"])
    if rows is not None:
        return Reading(items=rows, title=feed_title(answer["text"]) or urlsplit(answer["url"]).netloc)
    named = links(answer["text"], answer["url"])
    for url in list(dict.fromkeys([*named, *(urljoin(answer["url"], "/" + name) for name in USUAL)]))[:8]:
        if urlsplit(url).netloc != urlsplit(answer["url"]).netloc and url not in named:
            continue
        try:
            other = fetch(url, FEED, source, context)
        except Trouble as trouble:
            if trouble.code in {"slow", "closing", *SILENT}:
                raise
            continue
        rows = entries(other["text"]) if other else None
        if rows:
            return Reading(items=rows, title=feed_title(other["text"]) or research.page_text(answer["text"], url)["title"], found={"address": other["url"]})
    raise Trouble("noFeed")


def links(text, base) -> list[str]:
    from . import place
    found = []
    for node in place.tree(text[:400_000]).walk():
        if node.tag == "link" and "alternate" in node.attributes.get("rel", "").lower().split() and re.search(r"rss|atom", node.attributes.get("type", ""), re.I):
            found.append(urljoin(base, node.attributes.get("href", "")))
    return [url for url in found if url.startswith(("http://", "https://"))]


def entries(text) -> list[dict] | None:
    """The entries of a feed, newest first; None for what is not a feed."""
    head = text.lstrip("\ufeff \r\n\t")[:4000].lower()
    if not re.search(r"<(rss|feed|rdf:rdf)[\s>]", head):
        return None
    try:
        rows = research.feed_entries(text)
    except Exception:  # broken XML is no feed
        return None
    return [{"id": row["id"] or row["url"], "title": row["title"], "link": row["url"], "text": row["snippet"], "date": row["date"]} for row in rows][:300]


def feed_title(text) -> str:
    found = re.search(r"<title[^>]*>(.*?)</title>", text[:20_000], re.S | re.I)
    return research.plain(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", found[1], flags=re.S), 120) if found else ""


def json_value(source, address, context: Context) -> Reading | None:
    from ..watchers import number
    answer = fetch(address, "application/json,*/*;q=0.5", source, context)
    if answer is None:
        return None
    try:
        data = json.loads(answer["text"])
    except ValueError:
        raise Trouble("noJson") from None
    rows, path = leaves(data), source.get("path") or ""
    if not path and len(rows) == 1:
        path = rows[0][0]
    choices = [{"path": name, "value": said(value)[:120]} for name, value in rows[:CHOICES]]
    if not path and isinstance(data, (dict, list)):
        return Reading(text=json.dumps(data, ensure_ascii=False, indent=1)[:200_000], title=urlsplit(address).netloc, choices=choices)
    there, value = at(data, path)
    if not there or value is None:
        raise Trouble("path", path)
    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    return Reading(text=said(value), number=float(value) if numeric else number(value) if isinstance(value, str) else None, title=path or urlsplit(address).netloc,
                   found={"path": path} if path != (source.get("path") or "") else {}, choices=choices)


def said(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def at(data, path) -> tuple[bool, object]:
    """The value at "data.rows[0].price"; a name with a dot in it is found too."""
    names = [name for name in re.split(r"\.|\[(\d+)\]", path.removeprefix("$").strip(".")) if name]
    while names:
        if isinstance(data, list) and names[0].isdigit() and int(names[0]) < len(data):
            data, names = data[int(names[0])], names[1:]
        elif isinstance(data, dict):
            size = next((size for size in range(len(names), 0, -1) if ".".join(names[:size]) in data), 0)
            if not size:
                return False, None
            data, names = data[".".join(names[:size])], names[size:]
        else:
            return False, None
    return True, data


def leaves(data, path="", depth=0) -> list[tuple]:
    """Every single value of an answer with the path to it, the numbers first: what there is to choose from."""
    found = []
    if isinstance(data, dict) and depth < 6:
        for name, value in list(data.items())[:60]:
            found += leaves(value, f"{path}.{name}" if path else str(name), depth + 1)
    elif isinstance(data, list) and depth < 6:
        for index, value in enumerate(data[:5]):
            found += leaves(value, f"{path}[{index}]", depth + 1)
    elif path and not isinstance(data, (dict, list)) and data is not None:
        found.append((path, data))
    if depth == 0:
        found.sort(key=lambda row: isinstance(row[1], bool) or not isinstance(row[1], (int, float)))
    return found[:400]
