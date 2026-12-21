"""Deep research in a chat: the brief, web_search, read_pages and the research notes.

The agent searches with several queries at once and reads several pages at once, as text. An
address is opened only when the agent has really seen it: in search results, on a page it read,
in another tool's result or in the user's message. That is checked here, not asked of the model.
The notes are kept in the chat's own folder, outside the context, so compaction cannot lose them.
Before the first search of a chat the agent shows the user a brief (how it understood the question,
what it will find out) and waits for their answer; the search refuses to work until then."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import json
import threading
import time
from urllib.parse import urlsplit

from sim_gui.services import proxies, research
from sim_gui.services.settings import atomic_json

MAX_QUERIES = 6
MAX_PAGES = 8
MAX_NOTES = 400
KEPT_PAGES = 150
KEPT_QUERIES = 300
TOOLS = ("web_search", "read_pages", "research_note", "research_notes", "research_brief")
BRIEF_TEXTS = research.BRIEF_TEXTS


class Research:
    def __init__(self, worker, runtime, options, keys=None):
        self.worker = worker
        self.profile = research.active_profile(options)
        self.services = research.usable_services(options, self.profile)
        self.keys = keys or {}
        # Under a security program the services are asked as the user's own proxies say, and pages are read
        # by the chat's port of the relay, each with the program's word (PageLeave).
        self.program = bool(options.get("program"))
        self.proxy = proxies.url_for(options.get("proxies"), "search" if self.program else "http")
        self.pages_proxy = proxies.url_for(options.get("proxies"), "pages") if self.program else self.proxy
        self.blocked = set(self.profile.get("blocked") or [])
        self.depth = self.profile.get("depth") if self.profile.get("depth") in research.DEPTHS else "normal"
        self.count = research.DEPTHS[self.depth][2]
        # The brief: shown before the first search of a chat, when the user is there to answer it.
        self.brief = bool(self.profile.get("brief", True))
        self.state = runtime / "research-state.json"
        try:
            saved = json.loads(self.state.read_text(encoding="utf-8")) if self.state.exists() else {}
        except (OSError, ValueError):
            saved = {}
        self.agreed = bool(isinstance(saved, dict) and saved.get("brief"))
        self.present, self.answered = None, False
        context = int(options.get("model_context_tokens") or 0)
        # Characters one read_pages call may return: about an eighth of a small context.
        self.budget = max(6000, min(30000, context // 2 if context else 20000))
        self.planning = bool(options.get("planning_enabled", True))
        self.seen, self.hosts, self.user_hosts = set(), set(), set()
        self.pages, self.read = OrderedDict(), OrderedDict()
        self.path = runtime / "research-notes.json"
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else []
        except (OSError, ValueError):
            saved = []
        self.notes = [row for row in saved if isinstance(row, dict) and row.get("fact")][:MAX_NOTES]
        for note in self.notes:
            self.see(note.get("url"))
        # The pages read and the queries asked, kept in the chat's folder too: the Sources panel
        # shows them, and a page read before a restart is still one the agent has read.
        self.sources = runtime / "research-sources.json"
        try:
            kept = json.loads(self.sources.read_text(encoding="utf-8")) if self.sources.exists() else {}
        except (OSError, ValueError):
            kept = {}
        kept = kept if isinstance(kept, dict) else {}
        self.queries = [row for row in kept.get("queries") or [] if isinstance(row, dict)][-KEPT_QUERIES:]
        for row in kept.get("pages") or []:
            key = self.see(row.get("url")) if isinstance(row, dict) else ""
            if key:
                self.read[key] = row
        self.remind = False
        self.lock, self.last = threading.Lock(), {}

    # What the agent has seen ---------------------------------------------------------------
    def see(self, url):
        key = research.url_key(url)
        if key:
            self.seen.add(key)
            self.hosts.add(key.split("/")[0].split("?")[0])
        return key

    def keep_sources(self):
        """The pages and queries into the chat's folder, and their count to the app."""
        pages = list({row["url"]: row for row in self.read.values()}.values())[-KEPT_PAGES * 2:]
        try:
            atomic_json(self.sources, {"pages": pages, "queries": self.queries[-KEPT_QUERIES:]})
        except OSError:
            pass
        self.told()

    def told(self):
        """The app shows the Sources tab once there is something in it, and reads it again when it grows."""
        try:
            self.worker.event("research_sources", {"pages": len({row["url"] for row in self.read.values()}),
                                                   "notes": len(self.notes), "queries": len(self.queries)})
        except Exception:
            pass

    def user_text(self, text, present=None):
        """A turn begins. Addresses the user typed: the agent may open them, in a private network
        too. present: the brief's texts when the user is there to answer one, None in a run nobody
        watches (a schedule, a webhook, a scheme's block, the app's own messages)."""
        self.present = present if isinstance(present, dict) else None
        self.answered = False
        self.typed(text)

    def typed(self, text):
        for url in research.urls_in(text):
            if self.see(url):
                self.user_hosts.add((urlsplit(url).hostname or "").lower())

    def tool_result(self, payload):
        """Another tool's result: the addresses in it count as really seen only when they came from
        outside the model's hands, from an MCP server (a search, a browser) or from the user's answer
        to ask_user. A file the agent read or a command's output can carry an address the model wrote
        itself (a secret in its query) and read_pages would fetch it."""
        if not isinstance(payload, dict) or payload.get("name") in TOOLS:
            return
        name = str(payload.get("name") or "")
        from agent_sim.core.tool_meta import get_tool_meta
        if name != "ask_user" and not get_tool_meta(name).is_mcp:
            return
        for url in research.urls_in(str(payload.get("result") or "")[:300000]):
            self.see(url)

    def known(self, url):
        key = research.url_key(url)
        parts = urlsplit(url)
        home = parts.path in ("", "/") and not parts.query
        return bool(key) and (key in self.seen or (home and key.split("/")[0] in self.hosts))

    def excluded(self, url):
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
        return any(host == name or host.endswith("." + name) for name in self.blocked)

    def leave(self):
        if not self.program:
            return None
        from sim_gui.engine.program_gate import PageLeave
        return PageLeave(self.worker.program_gate)

    async def allowed(self, host):
        return host.lower() in self.user_hosts or await research.public_host(host)

    def after_compaction(self):
        self.remind = bool(self.notes)

    def tail(self):
        if not (self.remind and self.notes):
            return ""
        self.remind = False
        return (f"\n\n(The context was compacted since your last call. {len(self.notes)} research notes are kept "
                "outside it: research_notes returns them.)")

    def prompt(self):
        return research.research_prompt(self.profile, self.services, self.planning)

    def unknown_links(self, answer):
        """Addresses in the answer that the agent never saw anywhere: most likely made up."""
        return [url for url in research.urls_in(answer, 80) if not self.known(url)][:12]

    # Searching -----------------------------------------------------------------------------
    def service(self, name):
        name = str(name or "").strip().casefold()
        return next((row for row in self.services if row["id"].casefold() == name or row["name"].casefold() == name), None)

    def wait_for(self, service):
        """Seconds until this service may be asked again; the turn is taken at once."""
        gap = 60 / max(1, int(service.get("rate") or 30))
        with self.lock:
            now = time.monotonic()
            at = max(now, self.last.get(service["id"], 0) + gap)
            if at - now > 20:
                return None
            self.last[service["id"]] = at
            return at - now

    async def ask(self, client, service, query, freshness, language):
        wait = self.wait_for(service)
        if wait is None:
            return [], "asked too often, wait a little"
        if wait:
            await asyncio.sleep(wait)
        results, error = await research.search(client, service, query, count=self.count, freshness=freshness,
                                               lang=language, key=self.keys.get(service["id"], ""))
        return [row for row in results if not self.excluded(row["url"])], error

    def search_doc(self):
        general = [row for row in self.services if row.get("role") != "special"]
        listed = "; ".join(f"{row['id']}: {row.get('about') or row['name']}" for row in self.services)
        return ("Search the web with several queries at once. Each result is a title, an address and a snippet; a "
                "snippet only points the way, so open the page with read_pages before you rely on it.\n"
                f"queries: 1-{MAX_QUERIES} queries of a few words each. On the general search, site:name, "
                "\"an exact phrase\" and -word work.\n"
                "services: empty asks the general search (" + (general[0]["id"] if general else "none is switched on")
                + "); name services to ask them instead. Services: " + (listed or "none") + ".\n"
                "freshness: day, week, month or year for recent results only. language: a code such as en or ru. "
                "Both apply where the service supports them.")

    async def web_search(self, queries: list[str], services: list[str] | None = None, freshness: str = "",
                         language: str = "") -> str:
        asked = [str(query).strip()[:300] for query in (queries if isinstance(queries, list) else [queries])]
        asked = list(dict.fromkeys(query for query in asked if query))[:MAX_QUERIES]
        if not asked:
            return "Error: give at least one query."
        if not self.services:
            return "Error: no search service is switched on (Settings, Research). Tell the user."
        if self.brief and self.present is not None and not self.agreed:
            from sim_gui.engine.subagents import CURRENT_SUBAGENT
            if CURRENT_SUBAGENT.get() is not None:
                return ("Error: the user has not seen a research brief in this chat yet, and only the main agent "
                        "shows it (research_brief). Stop and say so in your result.")
            return ("Error: the user has not seen a research brief in this chat yet. Call research_brief first, with "
                    "the question as you understood it and what you will find out, and search after they answer.")
        named, unknown = [], []
        for name in services or []:
            found = self.service(name)
            (named if found else unknown).append(found or str(name))
        if unknown and not named:
            return f"Error: no service named {', '.join(unknown)}. Services: {', '.join(row['id'] for row in self.services)}."
        general = [row for row in self.services if row.get("role") != "special"] or self.services[:1]
        gate = asyncio.Semaphore(4)

        async def one(client, query):
            async with gate:
                if named:
                    return [(service, *await self.ask(client, service, query, freshness, language)) for service in named]
                failed = []
                for service in general:
                    results, error = await self.ask(client, service, query, freshness, language)
                    if results:
                        return [(service, results, "; ".join(failed))]
                    failed.append(f"{service['name']}: {error or 'nothing found'}")
                return [(general[0], [], "; ".join(failed))]

        async with research.web_client(self.proxy, 20) as client:
            answers = await asyncio.gather(*(one(client, query) for query in asked))
        lines, listed, total = [], set(), 0
        for query, sections in zip(asked, answers):
            for service, results, error in sections:
                self.queries.append({"query": query, "service": service["name"], "found": len(results), "at": int(time.time())})
                lines.append(f"### {query} ({service['name']})")
                if error and results:
                    lines.append(f"({error})")
                if not results:
                    lines.append("No results" + (f": {error}" if error else "") + ".")
                repeats, number = 0, 0
                for row in results:
                    key = self.see(row["url"])
                    if key in listed:
                        repeats += 1
                        continue
                    listed.add(key)
                    number += 1
                    total += 1
                    lines.append(f"{number}. {row['title']}" + (f" ({row['date']})" if row["date"] else ""))
                    lines.append("   " + row["url"])
                    if row["snippet"]:
                        lines.append("   " + row["snippet"])
                if repeats:
                    lines.append(f"(+{repeats} already listed above)")
                lines.append("")
        if unknown:
            lines.append(f"(No service named {', '.join(unknown)}.)")
        if not total:
            lines.append("Nothing was found: try other words, fewer of them, or another service.")
        self.keep_sources()
        return "\n".join(lines).rstrip() + self.tail()

    # Reading -------------------------------------------------------------------------------
    async def page(self, client, url):
        key = research.url_key(url)
        if not key:
            return {"url": url, "error": "not a web address"}
        if not self.known(url):
            return {"url": url, "error": "this address did not appear in search results, on a page you read, in a tool's "
                                         "result or in the user's message. Search for the page instead of guessing its address"}
        if self.excluded(url):
            return {"url": url, "error": "this site is excluded in the research settings"}
        if key in self.pages:
            self.pages.move_to_end(key)
            return self.pages[key]
        try:
            answer = await research.fetch_page(client, url, "text/html,*/*", allowed=self.allowed, leave=self.leave())
        except research.Blocked as exc:
            return {"url": url, "error": str(exc).rstrip(".")}
        except Exception as exc:
            return {"url": url, "error": f"{type(exc).__name__}: {str(exc)[:200]}. Look for the same facts on another site"}
        if answer["status"] >= 400:
            return {"url": url, "error": f"HTTP {answer['status']}: the site did not give the page. Do not try to get "
                                         "around it; look for the same facts on another site"}
        kind, final = answer["type"], answer["url"]
        if "pdf" in kind or answer["body"][:5] == b"%PDF-":
            text = await asyncio.to_thread(research.pdf_text, answer["body"])
            if text is None:
                return {"url": url, "error": "a PDF file, and this installation has no pypdf package to read it"}
            page = {"url": final, "title": final.rsplit("/", 1)[-1], "date": "", "text": text, "links": []}
        elif "html" in kind or "xml" in kind or not kind:
            page = await asyncio.to_thread(research.page_text, research.decode(answer["body"], kind), final)
            page["url"] = final
        else:
            page = {"url": final, "title": final.rsplit("/", 1)[-1], "date": "", "text": research.decode(answer["body"], kind), "links": []}
        if answer["cut"]:
            page["text"] += "\n\n(The file is larger than the app reads; this is its beginning.)"
        if len(page["text"]) < 200 and "html" in kind:
            page["text"] += "\n\n(The page gave almost no text: it may need JavaScript or a login. Look for the same facts elsewhere.)"
        for link in page.pop("links", []):
            self.see(link)
        for one in {key, self.see(final)}:
            self.pages[one] = page
            self.read[one] = {"url": final, "title": page["title"], "date": page.get("date") or "",
                              "chars": len(page["text"]), "at": int(time.time())}
        while len(self.pages) > KEPT_PAGES:
            self.pages.popitem(last=False)
        return page

    async def read_pages(self, urls: list[str], focus: str = "", start: int = 0) -> str:
        """Read web pages as text, several at once; PDF files too.
        urls: 1-8 addresses, each exactly as it appeared in search results, on a page you read, in
        another tool's result or in the user's message (links on a page come as [words](address)).
        focus: words of your question; then only the passages of each page that match come back,
        which keeps long pages small. start: with a single address, go on from this character of a
        long page."""
        asked = [str(url).strip() for url in (urls if isinstance(urls, list) else [urls])]
        asked = list(dict.fromkeys(url for url in asked if url))[:MAX_PAGES]
        if not asked:
            return "Error: give at least one address."
        async with research.web_client(self.pages_proxy, 25, everything=self.program) as client:
            pages = await asyncio.gather(*(self.page(client, url) for url in asked))
        self.keep_sources()
        share = max(2500, self.budget // len(asked))
        parts = []
        for url, page in zip(asked, pages):
            if page.get("error"):
                parts.append(f"## {url}\nNot read: {page['error']}.")
                continue
            text, begin = page["text"], max(0, int(start or 0)) if len(asked) == 1 else 0
            head = f"## {page['title'] or page['url']}\n{page['url']}" + (f" ({page['date']})" if page.get("date") else "")
            if focus.strip() and not begin:
                shown, matched = research.focused(text, focus, share)
                note = (f"(Passages about “{focus.strip()[:80]}” out of {len(text)} characters; without focus the whole page comes.)"
                        if matched and len(shown) < len(text) else
                        "(Nothing on the page matches the focus words; this is its beginning.)" if not matched and len(text) > len(shown) else "")
            else:
                shown = text[begin:begin + share]
                left = len(text) - begin - len(shown)
                note = (f"(… {left} more characters: read_pages(urls=[\"{page['url']}\"], start={begin + len(shown)}) goes on, "
                        "focus narrows it.)" if left > 0 else "")
            parts.append(head + "\n\n" + shown.strip() + ("\n\n" + note if note else ""))
        return "\n\n---\n\n".join(parts) + self.tail()

    # Notes ---------------------------------------------------------------------------------
    def research_note(self, fact: str, url: str, quote: str = "") -> str:
        """Record a finding of the research: fact in your own words, url of the page it comes from,
        quote with the page's exact words that support it (a sentence or two). The app checks the
        quote against the page you read and says whether it is there. Notes are kept outside the
        context: compaction does not lose them, and the answer is written from them."""
        fact, url, quote = str(fact or "").strip()[:800], str(url or "").strip()[:600], str(quote or "").strip()[:700]
        if len(fact) < 8:
            return "Error: write the finding in a full sentence."
        if len(self.notes) >= MAX_NOTES:
            return f"Error: {MAX_NOTES} notes is the limit for one chat. Write the answer from what you have."
        key = research.url_key(url)
        page = self.pages.get(key)
        if not key:
            checked, verdict = None, "No address was given, so this note has no source."
        elif key not in self.read:
            checked, verdict = None, "You have not read that page in this chat: read it (read_pages) before you cite it."
        elif page is None:
            checked, verdict = None, "The page is no longer in memory, so the quote was not checked."
        else:
            checked = research.quote_found(page["text"], quote) if quote else None
            verdict = ("The quote is on the page." if checked else
                       "The quote is NOT on that page: correct the wording or the address before you rely on it." if checked is False else
                       "No quote long enough to check: add the page's exact words next time.")
        number = max((int(row.get("n") or 0) for row in self.notes), default=0) + 1
        self.notes.append({"n": number, "fact": fact, "url": url, "quote": quote, "checked": checked,
                           "title": (self.read.get(key) or {}).get("title", ""), "at": int(time.time())})
        # A note's address is the model's own words: it never makes a page one read_pages may fetch.
        try:
            atomic_json(self.path, self.notes)
        except OSError:
            pass
        self.told()
        return f"Note {number} saved. {verdict}" + self.tail()

    def research_notes(self, query: str = "") -> str:
        """The findings recorded with research_note in this chat, numbered, each with its address
        and whether its quote was found on the page. query keeps only the notes with those words.
        Call it before you write the answer, and after the context was compacted."""
        self.remind = False
        from sim_gui.services.notebook import terms
        words = terms(query)
        said = [(row, (row["fact"] + " " + row.get("quote", "") + " " + row.get("title", "")).casefold()) for row in self.notes]
        # The notes with every word; with none of those, the notes with any of them.
        rows = ([row for row, text in said if all(word in text for word in words)]
                or [row for row, text in said if any(word in text for word in words)]) if words else list(self.notes)
        if not rows:
            return "No research notes yet." if not self.notes else "No note has those words."
        marks = {True: "quote checked", False: "QUOTE NOT ON THE PAGE", None: "not checked"}
        lines = []
        for row in rows:
            lines.append(f"[{row['n']}] {row['fact']}")
            lines.append(f"    {row.get('title') + ' — ' if row.get('title') else ''}{row.get('url') or 'no address'} ({marks[row.get('checked')]})")
            if row.get("quote"):
                lines.append(f"    “{row['quote']}”")
        return "\n".join(lines)

    # The brief ------------------------------------------------------------------------------
    @staticmethod
    def brief_answer(value, start):
        """What the user answered to a brief: None when the turn was stopped; {"late": True} when
        nobody answered in time; else the depth they chose and the changes they wrote, each
        possibly empty. The app's card answers with JSON; a messenger or a channel with words."""
        text = value.strip() if isinstance(value, str) else ""
        if not text:
            return None
        if text.startswith("SYSTEM EVENT:"):
            return {"late": True}
        if text.startswith("{"):
            try:
                data = json.loads(text)
            except ValueError:
                data = None
            if isinstance(data, dict) and "brief" in data:
                return {"depth": data.get("depth") if data.get("depth") in research.DEPTHS else "",
                        "changes": str(data.get("text") or "").strip()[:4000]}
        if text.casefold().strip(" .!\"'«»“”") in {start.casefold(), "ok", "+"}:
            return {"depth": "", "changes": ""}
        return {"depth": "", "changes": text[:4000]}

    def research_brief(self, question: str, subquestions: list[str], queries: list[str] | None = None,
                       assumptions: str = "") -> str:
        """Show the user the research brief before you search, and wait for their answer: they
        start the research as it is, choose another depth or write what to change.
        question: the user's question as you understood it, in a sentence or two, in the user's
        language. subquestions: 2-6 things you will find out to answer it. queries: the first
        search queries (optional). assumptions: what you take for granted where the question
        leaves a choice, such as "I take it you mean X, not Y" (optional)."""
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        if CURRENT_SUBAGENT.get() is not None:
            return "Error: only the main agent shows the brief. Do the task you were given."

        def rows(value, limit, length):
            items = value if isinstance(value, (list, tuple)) else [value] if value else []
            return list(dict.fromkeys(row for row in (" ".join(str(item).split())[:length] for item in items) if row))[:limit]

        question, assumed = " ".join(str(question or "").split())[:600], " ".join(str(assumptions or "").split())[:600]
        parts, first = rows(subquestions, 8, 240), rows(queries, MAX_QUERIES, 160)
        if len(question) < 8 or not parts:
            return "Error: give the question as you understood it and at least one thing you will find out."
        if self.present is None:
            return ("Nobody is here to answer a brief now. Start the research by this plan, and say in the answer "
                    "what you assumed.")
        if self.answered:
            return "The user has already answered the brief in this turn. Go on with the research."
        text = lambda key: str(self.present.get(key) or key)  # noqa: E731
        names, sites = [row["name"] for row in self.services][:12], list(self.profile.get("sites") or [])[:12]
        lines = [text("researchBrief"), question, "", text("researchBriefPlan") + ":"]
        lines += [f"{number}. {row}" for number, row in enumerate(parts, 1)]
        if first:
            lines += ["", text("researchBriefQueries") + ": " + "; ".join(first)]
        if assumed:
            lines += ["", text("researchBriefAssume") + ": " + assumed]
        if names:
            lines += ["", text("researchBriefWhere") + ": " + ", ".join(names)]
        start = text("researchBriefStart")
        lines += ["", text("researchBriefReply").replace("{word}", start)]
        brief = {"question": question, "subquestions": parts, "queries": first, "assumptions": assumed,
                 "profile": {"id": self.profile.get("id", ""), "name": self.profile.get("name", ""),
                             "builtin": bool(self.profile.get("builtin"))},
                 "depth": self.depth, "services": names, "sites": sites}
        answer = self.brief_answer(self.worker.question("text", "\n".join(lines), default=[start], extra={"brief": brief}), start)
        if answer is None:
            return "The turn was stopped before the user answered the brief."
        self.agreed = self.answered = True
        try:
            atomic_json(self.state, {"brief": True})
        except OSError:
            pass
        if answer.get("late"):
            return ("The user did not answer the brief in time and may be away. Start the research by your brief, "
                    "and say in the answer what you assumed.")
        depth = ""
        if answer["depth"] and answer["depth"] != self.depth:
            self.depth = answer["depth"]
            sources, rounds, self.count = research.DEPTHS[self.depth]
            depth = (" They chose another depth, which replaces the one in your instructions for this research: "
                     + research.DEPTH_TEXT[self.depth].format(sources=sources, rounds=rounds))
        if answer["changes"]:
            self.typed(answer["changes"])  # an address the user wrote there may be opened
            return ("The user read the brief and wants changes. Follow them:\n<changes>\n" + answer["changes"]
                    + "\n</changes>" + depth + "\nStart the research with these changes now; do not show the brief again.")
        return "The user agreed with the brief." + depth + " Start the research now."

    def tools(self, StructuredTool):
        brief = [StructuredTool.from_function(self.research_brief, name="research_brief")] if self.brief else []
        return brief + [
            StructuredTool.from_function(coroutine=self.web_search, name="web_search", description=self.search_doc()),
            StructuredTool.from_function(coroutine=self.read_pages, name="read_pages"),
            StructuredTool.from_function(self.research_note, name="research_note"),
            StructuredTool.from_function(self.research_notes, name="research_notes")]
