"""Models for the agent: a small table kept with the app, what fits this computer, and a search.

What a model takes is its weights, the cache for the context, its vision part and the engine's own
buffers. The numbers choose what to download; how the layers are really placed is the engine's to
decide (llama.cpp's --fit), so nothing here ends up in its command."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

from . import gguf
from .downloads import Trouble
from .hardware import main_card

TABLE = Path(__file__).with_name("models.json")
HUB = "https://huggingface.co"
CONTEXT = 32768              # the least an agent needs: its tools, a file or two and the talk
BUFFERS = 600_000_000        # an engine's own memory while it computes
MARGIN = 1024 * 2 ** 20      # what llama.cpp's --fit leaves free on a card
DESKTOP = 500_000_000        # the system's own windows on the card
SMALL = 50 * 2 ** 20         # a file this small is no model
OWN_KV = 40_000              # bytes per token of context of a model the table does not know
SLOW_BYTES = 4_000_000_000   # read from memory for one token: more than this is too slow for a processor
REPO = re.compile(r"[\w.-]{1,96}/[\w.-]{1,96}")
SHARD = re.compile(r"-(\d{5})-of-(\d{5})(?=\.gguf$)", re.IGNORECASE)
QUANT = re.compile(r"(?:UD-)?(?:[IT]?Q\d+(?:_[A-Z0-9]+)*|BF16|F16|F32)", re.IGNORECASE)
# What lies beside models under the same ending: drafts, adapters, vision parts, tables for quantizing.
NOT_A_MODEL = re.compile(r"(^|[/._-])(mmproj|mtp|dflash-?\d*|dspark|eagle\d*|imatrix|draft|lora|cvec|vectors?|token-embd|vocab)([/._-]|$)", re.IGNORECASE)
# A file that may be the table of word pairs alone (gguf.py), and a build that says it comes without one.
MAYBE_TABLE = re.compile(r"(^|[/._-])(n-?gram|engram|ple)(?=[/._-]|I?Q|BF|MXFP|$)", re.IGNORECASE)
NO_TABLE = re.compile(r"no-?(ple|n-?gram|engram)", re.IGNORECASE)


# -- The table -------------------------------------------------------------------------------------------
def table() -> list[dict]:
    return json.loads(TABLE.read_text(encoding="utf-8"))["models"]


def sound(row) -> bool:
    """Whether a row of somebody's own table says all that a download and a choice need."""
    try:
        files = [file for build in row["builds"] for file in build["files"]] + ([row["vision"]] if row.get("vision") else [])
        return bool(re.fullmatch(r"[\w.-]{1,80}", row["id"]) and str(row["name"]).strip() and REPO.fullmatch(row["repo"])
                    and re.fullmatch(r"[\w.-]{1,80}", row["revision"]) and row["builds"] and float(row["active"]) > 0
                    and all(build["name"] and build["files"] for build in row["builds"]) and int(row["kv"]) >= 0
                    and all(int(file["size"]) > 0 and re.fullmatch(r"[0-9a-f]{64}", file["sha256"]) and safe(file["path"]) for file in files))
    except (KeyError, TypeError, ValueError):
        return False


def safe(path) -> bool:
    return not (str(path).startswith("/") or ".." in str(path).split("/") or re.search(r"[\\:\0]", str(path)))


def own_table(web, address: str) -> list[dict]:
    """A table of the user's own (the same form as models.json) at an address they gave."""
    try:
        rows = json.loads(web.text(address)).get("models")
    except (ValueError, AttributeError) as error:
        raise Trouble("table", address) from error
    kept = [{"fixed": 0, "moe": False, "rank": 0, "license": "", "license_url": "", "ollama": None, "vision": None, "sources": [], **row}
            for row in rows if sound(row)] if isinstance(rows, list) else []
    if not kept:
        raise Trouble("table", address)
    return kept


def together(own: list[dict], builtin: list[dict]) -> list[dict]:
    names = {row["id"] for row in own}
    return own + [row for row in builtin if row["id"] not in names]


def for_ollama(models: list[dict]) -> list[dict]:
    """The models Ollama's library has, each as the one build it keeps there: Ollama fetches them by
    name and packs them its own way."""
    return [{**row, "builds": [{"name": row["ollama"]["name"], "files": [{"size": row["ollama"]["size"]}]}],
             "vision": {"size": row["ollama"]["vision"]} if row["ollama"].get("vision") else None} for row in models if row.get("ollama")]


# -- What fits ----------------------------------------------------------------------------------------------
def weights(build: dict) -> int:
    return sum(file["size"] for file in build["files"])


def resident(model: dict, build: dict) -> int:
    """The weights that must be in memory: a table read from disk as needed is not among them."""
    whole = sum(file["size"] for index, file in enumerate(build["files"]) if index != model.get("on_disk"))
    return max(0, whole - int(build.get("disk") or 0))


def budget(computer: dict) -> dict:
    """fast: memory a model runs quickly in (the card's, or a Mac's shared one); slow: what else of
    the computer's memory may hold a part of it."""
    whole = computer["memory"]["total"]
    kept = max(3_000_000_000, min(6_000_000_000, int(whole * 0.3)))  # the system and the user's programs
    if computer["unified"]:
        # macOS lets the graphics have about two thirds of a small memory, three quarters of a large one.
        return {"kind": "unified", "fast": max(0, int(whole * (0.67 if whole < 36 * 2 ** 30 else 0.75)) - MARGIN), "slow": 0}
    card = main_card(computer)
    if card and card["memory"] >= 5 * 2 ** 30:
        return {"kind": "card", "fast": card["memory"] - MARGIN - DESKTOP, "slow": int(whole * 0.6)}
    return {"kind": "processor", "fast": 0, "slow": max(0, whole - kept)}


def judge(model: dict, build: dict, memory: dict, context=CONTEXT) -> dict:
    """How a build of a model would sit in this memory: {"fits": "fast" | "partly" | "no", "need",
    "spill": the share of its weights outside the fast memory, "vision": "" | "gpu" | "cpu"}."""
    base = resident(model, build)
    need = base + build.get("kv", model["kv"]) * min(context, model.get("context") or context) + build.get("fixed", model.get("fixed", 0)) + BUFFERS
    vision = (model.get("vision") or {}).get("size", 0)
    if memory["kind"] == "processor":
        return {"fits": "partly" if need <= memory["slow"] else "no", "need": need, "spill": 1.0,
                "vision": "cpu" if vision and need + vision <= memory["slow"] else ""}
    seen = "" if not vision else "gpu" if need + vision <= memory["fast"] else "cpu" if memory["kind"] == "card" else ""
    if need <= memory["fast"]:
        return {"fits": "fast", "need": need, "spill": 0.0, "vision": seen}
    outside = need - memory["fast"]
    return {"fits": "partly" if outside <= memory["slow"] and outside < base else "no", "need": need,
            "spill": round(outside / base, 3), "vision": seen}


def per_token(model: dict, build: dict) -> float:
    """Bytes of weights read for one token: what the speed goes by, on a processor above all."""
    return resident(model, build) * min(1.0, model["active"] / (model.get("billions") or model["active"]))


def size_of(model: dict, build: dict, vision=True) -> int:
    return weights(build) + ((model.get("vision") or {}).get("size", 0) if vision else 0)


def pick(computer: dict, models: list[dict], room: int = 0) -> list[dict]:
    """Up to three models for this computer: "best" is the strongest that runs well here, "smarter" a
    stronger one that runs slower, partly outside the card's memory, "lighter" a smaller download that
    leaves memory for other programs. room: free bytes where it goes."""
    memory = budget(computer)
    rows = []
    for model in models:
        for build in model["builds"]:
            verdict = judge(model, build, memory)
            size = size_of(model, build, bool(verdict["vision"]))
            if verdict["fits"] != "no" and (not room or size <= room):
                rows.append({"model": model, "build": build, "size": size, **verdict})

    def largest(found):  # of one model, the build that loses least
        return max(found, key=lambda row: (row["model"]["rank"], weights(row["build"])), default=None)

    if memory["kind"] == "processor":
        good = [row for row in rows if per_token(row["model"], row["build"]) <= SLOW_BYTES]
    else:
        good = [row for row in rows if row["fits"] == "fast"]
    best = largest(good) or min(rows, key=lambda row: (row["spill"], row["need"]), default=None)
    if best is None:
        return []
    found = [{**best, "role": "best"}]
    stronger = [row for row in rows if row["model"]["rank"] > best["model"]["rank"]]
    if stronger:
        top = max(row["model"]["rank"] for row in stronger)
        same = [row for row in stronger if row["model"]["rank"] == top]
        # A third of a model in the computer's memory still runs well; past that, the smallest build.
        easy = [row for row in same if row["spill"] <= 1 / 3]
        smarter = largest(easy) or min(same, key=lambda row: row["spill"])
        if smarter["spill"] <= 0.75 or memory["kind"] == "processor":
            found.append({**smarter, "role": "smarter"})
    lighter = [row for row in good if row["model"]["rank"] < best["model"]["rank"] and row["size"] <= best["size"] * 0.65]
    if lighter:
        found.append({**largest(lighter), "role": "lighter"})
    return found


# -- Files and addresses --------------------------------------------------------------------------------------
def hub_of(mirror: str) -> str:
    """Hugging Face, or the user's mirror of it."""
    value = str(mirror or "").strip().rstrip("/")
    if not value:
        return HUB
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.query or parts.fragment:
        raise Trouble("address", value)
    return value


def files_of(model: dict, build: dict, hub: str = HUB, vision=True, token="") -> list[dict]:
    """What to download, each with its place under the folder for models: publisher/model/file, the
    way LM Studio keeps them, so other programs find them too."""
    wanted = build["files"] + ([model["vision"]] if vision and model.get("vision") else [])
    # The key goes to Hugging Face alone, never to a mirror.
    headers = bearer(hub, token)
    return [{"url": address(hub, model["repo"], model["revision"], file["path"]), "name": file["path"].split("/")[-1],
             "size": file["size"], "sha256": file["sha256"], "ple": bool(file.get("ple")), "place": f"{model['repo']}/{file.get('place') or file['path'].split('/')[-1]}",
             **({"headers": headers} if headers else {})} for file in wanted]


def search(web, query: str, hub: str = HUB, token="", limit=20) -> list[dict]:
    """Models on Hugging Face with GGUF files, the most downloaded first."""
    fields = ["gguf", "downloads", "likes", "gated", "cardData", "lastModified"]
    query = urlencode([("search", str(query)[:200]), ("filter", "gguf"), ("sort", "downloads"), ("limit", limit)] + [("expand[]", field) for field in fields])
    rows = []
    for row in json.loads(web.text(f"{hub}/api/models?{query}", bearer(hub, token))):
        gguf, card = row.get("gguf") or {}, row.get("cardData") or {}
        rows.append({"repo": row["id"], "downloads": row.get("downloads") or 0, "likes": row.get("likes") or 0,
                     "updated": str(row.get("lastModified") or "")[:10], "gated": bool(row.get("gated")), "license": license_of(card),
                     "architecture": gguf.get("architecture") or "", "context": gguf.get("context_length") or 0,
                     "tools": calls_tools(gguf.get("chat_template"))})
    return rows


def bearer(hub: str, token: str) -> dict:
    return {"Authorization": "Bearer " + token} if token and hub == HUB else {}


def license_of(card: dict) -> str:
    name = card.get("license_name") if card.get("license") == "other" else card.get("license")
    return str(name[0] if isinstance(name, list) and name else name or "")


def calls_tools(template) -> bool | None:
    """Whether a model was made to call tools: its chat template has a place for them. None: the site shows
    no template (it reads one file of a repository, and that may be a table or a vision part)."""
    return bool(re.search(r"\btools\b", str(template))) if template else None


def repository(web, repo: str, hub: str = HUB, token="") -> dict:
    """A repository as a row of the table, pinned to the commit it was read at: each build with its own
    files and no others, however they are laid out. "tables": the files of the table of word pairs, when
    they are kept apart; whether a build needs one is told by inspect(), from the build itself."""
    if not REPO.fullmatch(repo):
        raise Trouble("gone", repo)
    headers = bearer(hub, token)
    about = json.loads(web.text(f"{hub}/api/models/{repo}?" + urlencode([("expand[]", name) for name in ("sha", "gguf", "cardData", "gated")]), headers))
    revision = str(about["sha"])
    tree = json.loads(web.text(f"{hub}/api/models/{repo}/tree/{quote(revision, safe='')}?recursive=true", headers))
    files = [{"path": row["path"], "size": row["size"], "sha256": row["lfs"]["oid"]} for row in tree
             if row.get("path", "").lower().endswith(".gguf") and (row.get("lfs") or {}).get("oid") and safe(row["path"])]
    names = [file["path"].split("/")[-1].lower() for file in files]
    for file in files:
        if names.count(file["path"].split("/")[-1].lower()) > 1:
            file["place"] = file["path"]  # the same name in two folders: each keeps its own
    groups: dict[str, list] = {}
    for file in files:
        if not NOT_A_MODEL.search(file["path"]) and file["size"] >= SMALL:
            groups.setdefault(SHARD.sub("", file["path"]), []).append(file)
    read = lambda file: gguf.remote(web, address(hub, repo, revision, file["path"]), file["size"], headers)
    tables = tables_among(groups, read)
    builds = []
    for path, parts in groups.items():
        parts.sort(key=lambda file: file["path"])
        shard = SHARD.search(parts[0]["path"])
        short = int(shard[2]) - len(parts) if shard else 0
        # A split build may leave out the one part that is the table; any other gap is a broken upload.
        if short > 1 or (short and (not tables or shard[1] != "00001")):
            continue
        builds.append({"path": path, "files": parts, "apart": bool(tables and (short or NO_TABLE.search(path)))})
    named(builds)
    for build in builds:
        if build["apart"]:  # its size is said with the table from the start; inspect() makes sure of both
            build["files"].append({**fitting_table(tables, build["name"]), "ple": True})
            build["disk"] = build["files"][-1]["size"]
    sight = sorted((file for file in files if "mmproj" in file["path"].lower()), key=lambda file: (abs(file["size"] - 10 ** 9), file["path"]))
    said, card = about.get("gguf") or {}, about.get("cardData") or {}
    link = str(card.get("license_link") or "")
    return {"id": repo.replace("/", "--"), "name": repo.split("/")[1], "maker": repo.split("/")[0], "repo": repo, "revision": revision,
            "license": license_of(card), "license_url": link if link.startswith("https://") else f"{HUB}/{repo}", "ollama": None,
            "architecture": said.get("architecture") or "", "context": said.get("context_length") or 0, "kv": OWN_KV, "fixed": 0,
            "active": (said.get("total") or 0) / 1e9 or 1.0, "moe": False, "rank": 0, "tools": calls_tools(said.get("chat_template")),
            "gated": bool(about.get("gated")), "sources": [f"{HUB}/{repo}"], "vision": sight[0] if sight else None, "tables": tables,
            "builds": sorted(builds, key=weights)}


def address(hub, repo, revision, path) -> str:
    return f"{hub}/{repo}/resolve/{revision}/{quote(path)}"


def tables_among(groups: dict, read) -> list[dict]:
    """The files that are a table of word pairs and nothing else, taken out of the groups; the smallest
    first. A name only hints ("ngram" may be the model's own name), the file itself says."""
    hinted = [path for path, parts in groups.items() if MAYBE_TABLE.search(path) and not NO_TABLE.search(path) and len(parts) == 1]
    if len(hinted) == len(groups) and hinted and read(groups[hinted[0]][0])["table"] != "only":
        return []  # every file is called so: it is the model's name
    found = []
    for path in hinted[:24]:
        file = groups[path][0]
        if read(file)["table"] == "only":
            found.append(file)
            del groups[path]
    return sorted(found, key=lambda file: file["size"])


def named(builds: list[dict]) -> None:
    """A short name for each build: what its file's name has beyond the ones of the others."""
    stems = [build.pop("path").removesuffix(".gguf") for build in builds]
    words = [re.split(r"(?<=[-.])", stem.split("/")[-1]) for stem in stems]
    same = 0
    while len(words) > 1 and all(len(row) > same + 1 and row[same] == words[0][same] for row in words):
        same += 1
    for build, stem, row in zip(builds, stems, words):
        kinds = QUANT.findall(stem.split("/")[-1])
        build["name"] = "".join(row[same:]) if same else kinds[-1] if kinds else stem.split("/")[-1]
    names = [build["name"] for build in builds]
    for build, stem in zip(builds, stems):
        if names.count(build["name"]) > 1:
            build["name"] = stem


def bits(name: str) -> int:
    """Roughly how many bits a weight takes, by a file's name; 0 when it does not say."""
    found = re.findall(r"(?:Q|MXFP)\W*(\d+)|BF\W*16|(?<![A-Z])F\W*(16|32)", name.upper())
    return int(found[-1][0] or found[-1][1] or 16) if found else 0


def fitting_table(tables: list[dict], build: str) -> dict:
    """The table for a build: the smallest that is no coarser than the build, with four bits enough for the
    small ones and eight for the large ones. (Its publishers pair them so; a finer one changes little.)"""
    wanted = min(8, max(4, bits(build)))
    return next((file for file in tables if bits(file["path"].split("/")[-1]) >= wanted), tables[-1])


def inspect(web, model: dict, build: dict, hub: str = HUB, token="", table: str = "") -> dict:
    """The build as it must be downloaded, told by the heads of its files: with the table of word pairs when
    the model needs one and the build has none ("ple", and "table" its name), and without when it has its own.
    table: the path of the one the user picked. Its memory is counted from what the files say."""
    parts = [file for file in build["files"] if not file.get("ple")]
    heads = [gguf.remote(web, address(hub, model["repo"], model["revision"], file["path"]), file["size"], bearer(hub, token)) for file in parts]
    first = heads[0]
    holds = any(head["table"] in ("inside", "only") for head in heads)
    needs = first["table"] == "missing" and not holds
    count, tables = sum(head["tensors"] for head in heads), model.get("tables") or []
    if first["parts"] > 1 and first["declared"] and count + (1 if needs else 0) != first["declared"]:
        raise Trouble("broken_build", build["name"])
    if needs and not tables:
        raise Trouble("no_table", build["name"])
    kv, fixed = gguf.cache(first["architecture"], first["head"]["keys"], [name for head in heads for name in head["head"]["tensors"]])
    extra = [{**(next((file for file in tables if file["path"] == table), None) or fitting_table(tables, build["name"])), "ple": True}] if needs else []
    return {**build, "files": parts + extra, "apart": bool(extra), "seen": True, "table": extra[0]["path"] if extra else "",
            "disk": sum(head["disk"] for head in heads) + sum(file["size"] for file in extra), "tools": first["tools"],
            "kv": kv or OWN_KV, "fixed": fixed, "moe": first["moe"]}


def learn(model: dict, seen: dict) -> None:
    """What one build's head said, taken for the others until theirs is read: they are the same model."""
    for build in model["builds"]:
        if not build.get("seen"):
            build.update({key: seen[key] for key in ("kv", "fixed", "moe")})
            if not build["apart"] and not seen["apart"]:
                build["disk"] = min(seen["disk"], weights(build))


def judged(model: dict, memory: dict) -> list[dict]:
    """The builds of a repository with how each would sit here, and "best" at the one to begin with: the
    largest that fits the fast memory, between three bits (fewer spoil a model) and eight (more give
    nothing); a model of experts may keep a third of itself outside."""
    rows = []
    for build in model["builds"]:
        verdict = judge(model, build, memory)
        rows.append({**build, "size": weights(build), **{key: verdict[key] for key in ("fits", "spill", "vision", "need")}})
    good = [row for row in rows if row["fits"] != "no" and (3 <= bits(row["name"]) <= 8 or not bits(row["name"]))]
    order = ([row for row in good if row["fits"] == "fast"], [row for row in good if row.get("moe") and row["spill"] <= 1 / 3],
             [row for row in rows if row["fits"] == "fast"])
    best = next((max(found, key=lambda row: row["size"]) for found in order if found), None) or \
        min(good or [row for row in rows if row["fits"] != "no"], key=lambda row: row["need"], default=None)
    for row in rows:
        row["best"] = row is best
    return rows


# -- Files that are here already --------------------------------------------------------------------------------
def at_hand(files: list[dict], models: list[dict], memory: dict) -> list[dict]:
    """Model files found on this computer (model_catalog.gguf_files) that would run here and call tools:
    the ones of the table first, then the largest. Each gets "known": the table's name for it."""
    known = {build["files"][0]["path"].split("/")[-1].lower(): (model, build) for model in models for build in model["builds"]}
    rows = []
    for file in files:
        name = Path(file["value"]).name
        model, build = known.get(name.lower(), (None, None))
        if model and file["size"] != weights(build):
            model = None
        shape = model or {"kv": OWN_KV, "active": 1.0, "moe": False, "vision": None}
        verdict = judge(shape, build if model else {"files": [{"size": file["size"]}]}, memory)
        if verdict["fits"] == "no" or (verdict["spill"] > 1 / 3 and memory["kind"] != "processor" and not model):
            continue
        said = gguf.local(file["value"])
        # A build without its table of word pairs does not start by itself (a split one may have it in another part).
        if not said or (said["table"] == "missing" and not SHARD.search(name)):
            continue
        if said["tools"] or model:
            rows.append({**file, "known": model["name"] if model else "", "rank": model["rank"] if model else 0, "fits": verdict["fits"],
                         "name": model["name"] if model else said.get("name") or file["label"]})
    return sorted(rows, key=lambda row: (-row["rank"], row["fits"] != "fast", -row["size"]))
