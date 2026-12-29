"""What the companies behind a model on OpenRouter do with a request: the shields in the table of Settings -> Connection.

Two of the lists are part of OpenRouter's API. /endpoints/zdr names the offers that keep nothing of a request, and that is
the whole word on it: an offer is in it or it is not. /providers says where a company is and where its own rules stand. How
long it keeps requests, whether it learns from them and whether it looks through what is asked is only in the table that
OpenRouter's site is drawn from. Its address is promised to nobody and has moved once: without it the shields stand on the
first list alone, and the card says less.

No key goes with these questions, and nothing of the user's: the lists are the same for everybody.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import gzip
import io
import json
import re
import time
import urllib.request
import zlib

from . import app_requests, providers

ROOT = "https://openrouter.ai/api"
AGE = 3600         # seconds a list serves
STALE = 24 * 3600  # and the last one there was, when OpenRouter does not answer
LARGEST = 20_000_000
_kept: dict[str, tuple[float, dict]] = {}


def _link(value) -> str:
    value = str(value or "").strip()
    return value[:500] if re.match(r"https?://", value, re.I) else ""


def _country(value) -> str:
    return value.upper() if isinstance(value, str) and re.fullmatch(r"[A-Za-z]{2}", value) else ""


def _nothing(rows) -> dict:
    """model -> tag -> whether what is asked may be kept all the same to look into abuse (OpenRouter's "safety retention")."""
    found: dict[str, dict[str, bool]] = {}
    for row in rows:
        found.setdefault(str(row.get("model_id") or ""), {})[str(row.get("tag") or "").strip()] = bool(row.get("safety_retention"))
    return found


def _companies(rows) -> dict:
    return {str(row.get("slug") or ""): {"title": str(row.get("name") or "")[:80], "country": _country(row.get("headquarters")),
                                         "link": _link(row.get("privacy_policy_url")) or _link(row.get("terms_of_service_url"))} for row in rows}


def _site(rows) -> dict:
    found = {}
    for row in rows:
        said = row.get("dataPolicy")
        if not isinstance(said, dict):
            continue
        days = said.get("retentionDays")
        found[str(row.get("slug") or "")] = {
            "title": str(row.get("displayName") or row.get("name") or "")[:80], "country": _country(row.get("headquarters")),
            "link": _link(said.get("privacyPolicyURL")) or _link(said.get("termsOfServiceURL")),
            # OpenRouter itself is not sure of the company yet: what is said of it is no word to go by.
            "unsure": bool(row.get("isProvisional")), "keeps": bool(said.get("retainsPrompts")), "safety": bool(said.get("safetyRetention")),
            "trains": bool(said.get("training")), "moderates": bool(row.get("moderationRequired")),
            "days": days if isinstance(days, int) and not isinstance(days, bool) and 0 < days < 10_000 else 0}
    return found


LISTS = {"nothing": ("/v1/endpoints/zdr", _nothing), "companies": ("/v1/providers", _companies), "site": ("/frontend/v1/all-providers", _site)}


def _asked(path: str, timeout: float) -> list:
    url = ROOT + path
    app_requests.told(url)
    request = urllib.request.Request(url, headers={"Accept": "application/json", "Accept-Encoding": "gzip", "User-Agent": "WorkroomAgent"})
    with providers.KEYED.open(request, timeout=timeout) as answer:
        raw = answer.read(LARGEST)
        if str(answer.headers.get("Content-Encoding") or "").lower() == "gzip":
            raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read(LARGEST)
    data = json.loads(raw)
    rows = data.get("data") if isinstance(data, dict) else data
    if not isinstance(rows, list) or not rows:
        raise ValueError("not a list")
    return [row for row in rows if isinstance(row, dict)]


def _list(name: str, fresh=False, timeout=8.0) -> dict | None:
    """One of the lists; None when there is none to be had."""
    at, rows = _kept.get(name, (0.0, None))
    if rows is not None and not fresh and time.time() - at < AGE:
        return rows
    path, read = LISTS[name]
    try:
        found = read(_asked(path, timeout))
    except (OSError, ValueError, EOFError, zlib.error):
        return rows if rows is not None and time.time() - at < STALE else None
    _kept[name] = (time.time(), found)
    return found


def _offer(listed: bool | None, company: dict, site: dict | None) -> dict:
    """listed: None when the offer is not among those that keep nothing, else whether it may keep something against abuse.

    state  none    keeps nothing                       safety  keeps requests only to look into abuse
           keeps   keeps them                          trains  keeps them and learns from them
           unsure  nobody confirms that it keeps nothing"""
    known = site is not None and not site["unsure"]
    if listed is not None:
        state = "safety" if listed else "none"
    elif not known:
        state = "unsure"
    else:
        state = "trains" if site["trains"] else "keeps" if site["keeps"] else "safety" if site["safety"] else "unsure"
    told = {"state": state, "title": (site or company).get("title") or "", "country": (site or {}).get("country") or company.get("country") or "",
            "link": (site or {}).get("link") or company.get("link") or ""}
    if known:  # what an offer does not keep its company does not learn from, whatever it does with its other offers
        told.update(trains=state == "trains", moderates=site["moderates"], **({"days": site["days"]} if state in {"keeps", "trains"} and site["days"] else {}))
    return told


def rules(model: str, tags: list[str], fresh=False) -> dict:
    """{tag: what its company does with a request} for these offers of a model; ok: False when OpenRouter did not say who keeps nothing."""
    with ThreadPoolExecutor(len(LISTS)) as pool:
        nothing, companies, site = pool.map(lambda name: _list(name, fresh), LISTS)
    if nothing is None:
        return {"ok": False, "offers": {}}
    mine, offers = nothing.get(model) or {}, {}
    for tag in tags:
        slug = tag.split("/", 1)[0]
        offers[tag] = _offer(mine.get(tag), (companies or {}).get(slug) or {}, (site or {}).get(slug))
    return {"ok": True, "offers": offers}
