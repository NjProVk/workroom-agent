"""Models for the agent: a small table kept with the app, what fits this computer, and a search.

What a model takes is its weights, the cache for the context, its vision part and the engine's own
buffers. The numbers choose what to download; how the layers are really placed is the engine's to
decide (llama.cpp's --fit), so nothing here ends up in its command."""
from __future__ import annotations

import json
import mmap
import re
import struct
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

from .downloads import Trouble
from .hardware import main_card

TABLE = Path(__file__).with_name("models.json")
HUB = "https://huggingface.co"
CONTEXT = 32768              # the least an agent needs: its tools, a file or two and the talk
BUFFERS = 600_000_000        # an engine's own memory while it computes
MARGIN = 1024 * 2 ** 20      # what llama.cpp's --fit leaves free on a card
DESKTOP = 500_000_000        # the system's own windows on the card
OWN_KV = 40_000              # bytes per token of context of a model the table does not know
SLOW_BYTES = 4_000_000_000   # read from memory for one token: more than this is too slow for a processor
REPO = re.compile(r"[\w.-]{1,96}/[\w.-]{1,96}")
SHARD = re.compile(r"-(\d{5})-of-(\d{5})(?=\.gguf$)", re.IGNORECASE)
QUANT = re.compile(r"(?:UD-)?(?:I?Q\d+(?:_[A-Z0-9]+)*|BF16|F16|F32)", re.IGNORECASE)
NOT_A_MODEL = re.compile(r"(^|[/._-])(mmproj|mtp|dflash\d*|dspark|imatrix|draft)([/._-]|$)", re.IGNORECASE)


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
    return sum(file["size"] for index, file in enumerate(build["files"]) if index != model.get("on_disk"))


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
    need = base + model["kv"] * min(context, model.get("context") or context) + model.get("fixed", 0) + BUFFERS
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
    headers = {"Authorization": "Bearer " + token} if token and hub == HUB else {}
    return [{"url": f"{hub}/{model['repo']}/resolve/{model['revision']}/{quote(file['path'])}", "name": file["path"].split("/")[-1],
             "size": file["size"], "sha256": file["sha256"], "place": f"{model['repo']}/{file['path'].split('/')[-1]}",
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


def calls_tools(template) -> bool:
    """Whether a model was made to call tools: its chat template has a place for them."""
    return bool(re.search(r"\btools\b", str(template or "")))


def repository(web, repo: str, hub: str = HUB, token="") -> dict:
    """A repository as a row of the table: its builds (the parts of a split one together) with sizes and
    SHA-256, pinned to the commit they were read at."""
    if not REPO.fullmatch(repo):
        raise Trouble("gone", repo)
    headers = bearer(hub, token)
    about = json.loads(web.text(f"{hub}/api/models/{repo}?" + urlencode([("expand[]", name) for name in ("sha", "gguf", "cardData", "gated")]), headers))
    revision = str(about["sha"])
    tree = json.loads(web.text(f"{hub}/api/models/{repo}/tree/{quote(revision, safe='')}?recursive=true", headers))
    files = [{"path": row["path"], "size": row["size"], "sha256": row["lfs"]["oid"]} for row in tree
             if row.get("path", "").lower().endswith(".gguf") and (row.get("lfs") or {}).get("oid") and safe(row["path"])]
    groups: dict[str, list] = {}
    for file in files:
        if not NOT_A_MODEL.search(file["path"]):
            groups.setdefault(SHARD.sub("", file["path"]), []).append(file)
    builds = []
    for path, parts in groups.items():
        parts.sort(key=lambda file: file["path"])
        shard = SHARD.search(parts[0]["path"])
        if shard and len(parts) != int(shard[2]):
            continue
        stem = path.split("/")[-1][:-len(".gguf")]
        names = QUANT.findall(stem)
        builds.append({"name": names[-1] if names else stem, "files": parts})
    sight = sorted((file for file in files if "mmproj" in file["path"].lower()), key=lambda file: (abs(file["size"] - 10 ** 9), file["path"]))
    gguf, card = about.get("gguf") or {}, about.get("cardData") or {}
    link = str(card.get("license_link") or "")
    billions = (gguf.get("total") or 0) / 1e9
    return {"id": repo.replace("/", "--"), "name": repo.split("/")[1], "maker": repo.split("/")[0], "repo": repo, "revision": revision,
            "license": license_of(card), "license_url": link if link.startswith("https://") else f"{HUB}/{repo}", "ollama": None,
            "architecture": gguf.get("architecture") or "", "context": gguf.get("context_length") or 0, "kv": OWN_KV, "fixed": 0,
            "active": billions or 1.0, "moe": False, "rank": 0, "tools": calls_tools(gguf.get("chat_template")), "gated": bool(about.get("gated")),
            "sources": [f"{HUB}/{repo}"], "vision": sight[0] if sight else None, "builds": sorted(builds, key=weights)}


# -- Files that are here already --------------------------------------------------------------------------------
def gguf_info(path) -> dict:
    """What a model file says of itself, from its head: {"architecture", "name", "context", "tools"};
    {} when it is no GGUF file."""
    form = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
    try:
        with open(path, "rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
            if data[:4] != b"GGUF":
                return {}
            count, = struct.unpack_from("<Q", data, 16)
            at, wanted = 24, {}
            length = struct.Struct("<Q").unpack_from  # a tokenizer's words are hundreds of thousands
            for _ in range(min(count, 4096)):
                size, = length(data, at)
                key, at = data[at + 8:at + 8 + min(size, 1000)].decode("utf-8", "replace"), at + 8 + size
                kind, = struct.unpack_from("<I", data, at)
                at += 4
                if kind == 8:
                    size, = length(data, at)
                    if key in ("general.architecture", "general.name", "tokenizer.chat_template"):
                        wanted[key.split(".")[-1]] = data[at + 8:at + 8 + size].decode("utf-8", "replace")
                    at += 8 + size
                elif kind == 9:
                    inner, size = struct.unpack_from("<IQ", data, at)
                    at += 12
                    if inner == 8:
                        for _word in range(size):
                            at += 8 + length(data, at)[0]
                    else:
                        at += struct.calcsize("<" + form[inner]) * size
                else:
                    if key.endswith(".context_length"):
                        wanted["context"], = struct.unpack_from("<" + form[kind], data, at)
                    at += struct.calcsize("<" + form[kind])
            return {"architecture": wanted.get("architecture", ""), "name": wanted.get("name", ""),
                    "context": wanted.get("context", 0), "tools": calls_tools(wanted.get("chat_template"))}
    except (OSError, ValueError, KeyError, IndexError, struct.error):
        return {}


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
        said = gguf_info(file["value"])
        if said.get("tools") or model:
            rows.append({**file, "known": model["name"] if model else "", "rank": model["rank"] if model else 0, "fits": verdict["fits"],
                         "name": model["name"] if model else said.get("name") or file["label"]})
    return sorted(rows, key=lambda row: (-row["rank"], row["fits"] != "fast", -row["size"]))
