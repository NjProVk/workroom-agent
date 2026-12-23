"""The head of a GGUF model file: what the model is, and which of its parts the file holds.

Some models keep a very large table of word pairs (the n-gram table, "engram", PLE) apart: one file
of it serves every build of the model, and publishers lay it out as they like, beside the builds, in a
folder, as the missing last part of a split file or in no file at all. The names promise nothing; the
list of tensors in the head says what is there. A head is read from a site by its first megabytes."""
from __future__ import annotations

import mmap
import re
import struct

TABLE = "per_layer_token_embd.weight"
LAZY = 4 * 2 ** 30            # llama.cpp reads a table larger than this from disk as needed (--lazy-mode auto)
STEPS = (2 ** 20, 2 ** 24, 2 ** 26, 2 ** 27)  # bytes of a head asked for at first, and when it is longer
FORMS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}


class Short(Exception):
    """The head goes on past what was read."""


def parse(data) -> dict:
    """{"keys": {...}, "tensors": {name: bytes to the next one, or 0}} of a file's first bytes (or the
    whole file, mapped). ValueError: not a GGUF file. Long lists are kept as their length alone."""
    if data[:4] != b"GGUF":
        raise ValueError("not a GGUF file")
    length, end = struct.Struct("<Q").unpack_from, len(data)

    def text(at):
        size, = length(data, at)
        if at + 8 + size > end:
            raise Short()
        return data[at + 8:at + 8 + size].decode("utf-8", "replace"), at + 8 + size
    try:
        tensors, count = struct.unpack_from("<QQ", data, 8)
        if tensors > 10 ** 6 or count > 10 ** 5:
            raise ValueError("not a GGUF file")
        at, keys = 24, {}
        for _ in range(count):
            key, at = text(at)
            kind, = struct.unpack_from("<I", data, at)
            at += 4
            if kind == 8:
                keys[key], at = text(at)
            elif kind == 9:
                inner, size = struct.unpack_from("<IQ", data, at)
                at += 12
                if inner == 8:
                    for _word in range(size):  # a tokenizer's words are hundreds of thousands
                        at += 8 + length(data, at)[0]
                    keys[key] = size
                else:
                    form = FORMS[inner]
                    keys[key] = list(struct.unpack_from(f"<{size}{form}", data, at)) if size <= 1024 else size
                    at += struct.calcsize("<" + form) * size
            else:
                keys[key], = struct.unpack_from("<" + FORMS[kind], data, at)
                at += struct.calcsize("<" + FORMS[kind])
        places = []
        for _ in range(tensors):
            name, at = text(at)
            dimensions, = struct.unpack_from("<I", data, at)
            at += 8 + 8 * dimensions
            places.append((length(data, at)[0], name))
            at += 8
    except (struct.error, IndexError) as error:
        raise Short() from error
    except KeyError as error:
        raise ValueError("not a GGUF file") from error
    places.sort()
    after = [place for place, _name in places[1:]]
    return {"keys": keys, "tensors": {name: (after[index] - place if index < len(after) else 0) for index, (place, name) in enumerate(places)}}


def cache(kind: str, keys: dict, tensors) -> tuple[int, int]:
    """(bytes for each token of context, bytes whatever the context) of the model's cache at 16 bits. Layers
    with a state instead of attention keep nothing per token, layers with a sliding window only the
    window, and layers run several times keep a cache for each run."""
    own = lambda name, other=0: keys.get(f"{kind}.{name}") or other
    layers, heads, window = own("block_count") - own("nextn_predict_layers"), own("attention.head_count_kv"), own("attention.sliding_window")
    count = own("attention.head_count")
    wide = own("embedding_length") // count if isinstance(count, int) and count else 0
    whole = own("attention.key_length", wide) + own("attention.value_length", wide)
    narrow = own("attention.key_length_swa", whole / 2) + own("attention.value_length_swa", whole / 2)
    slides = own("attention.sliding_window_pattern", [])
    state = {name.split(".")[1] for name in tensors if ".ssm_" in name}
    runs, start, end = own("loop.count", own("num_loops", 1)), own("loop.start"), own("loop.end", layers)
    grows = stays = 0
    for layer in range(layers):
        here = heads[layer] if isinstance(heads, list) and layer < len(heads) else heads if isinstance(heads, int) else 0
        if str(layer) in state:
            continue
        times = runs if start <= layer < end else 1
        if isinstance(slides, list) and layer < len(slides) and slides[layer]:
            stays += int(here * narrow * 2 * times * (window + 512))
        else:
            grows += int(here * whole * 2 * times)
    return grows, stays


def about(head: dict, size: int = 0) -> dict:
    """What a choice needs of a head. "table": "inside", "only" (the file is the table alone), "missing"
    (the model needs one and it is not in this file), or "" for a model that has none; "disk": the bytes
    read from disk as needed; "kv" and "fixed": cache(); "kv" is 0 when the head does not say."""
    keys, tensors = head["keys"], head["tensors"]
    kind = str(keys.get("general.architecture") or "")
    own = lambda name: keys.get(f"{kind}.{name}")
    table = "only" if set(tensors) == {TABLE} else "inside" if TABLE in tensors else "missing" if own("ple.layers") else ""
    bytes_of = size if table == "only" else tensors.get(TABLE) or 0
    grows, stays = cache(kind, keys, tensors)
    return {"architecture": kind, "name": str(keys.get("general.name") or ""), "context": own("context_length") or 0,
            "tools": bool(re.search(r"\btools\b", str(keys.get("tokenizer.chat_template") or ""))), "table": table,
            "disk": bytes_of if bytes_of > LAZY else 0, "kv": grows, "fixed": stays, "moe": bool(own("expert_count")),
            "parts": int(keys.get("split.count") or 1), "part": int(keys.get("split.no") or 0),
            "declared": int(keys.get("split.tensors.count") or 0), "tensors": len(tensors)}


def local(path) -> dict:
    """about() of a file here; {} when it is no GGUF file or is cut short."""
    try:
        with open(path, "rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return about(parse(data), len(data))
    except (OSError, ValueError, Short):
        return {}


def remote(web, url: str, size: int, headers=None) -> dict:
    """about() of a file on a site, from as little of it as holds the head, and the "head" itself."""
    from .downloads import Trouble
    for step in STEPS:
        data = web.start(url, min(step, size or step), headers)
        try:
            head = parse(data)
            return {**about(head, size), "head": head}
        except ValueError as error:
            raise Trouble("file", url.rsplit("/", 1)[-1]) from error
        except Short:
            if size and len(data) >= size:
                break
    raise Trouble("file", url.rsplit("/", 1)[-1])
