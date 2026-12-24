"""The table the engine counts tokens by, cl100k_base. It comes with the program: tiktoken would fetch it from the network
at the first start, and again whenever the temporary folder it keeps it in has been cleaned."""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

NAME = "cl100k_base"
FILE = Path(__file__).with_name(NAME + ".tiktoken")


def table(address: str = "", expected_hash: str | None = None) -> dict[bytes, int]:
    """In place of tiktoken's own loader, with its arguments: the address is never asked."""
    data = FILE.read_bytes().replace(b"\r\n", b"\n")  # as Git may have written it on Windows
    if expected_hash and hashlib.sha256(data).hexdigest() != expected_hash:
        raise ValueError(f"{FILE.name} is not the table this tiktoken knows")
    return {base64.b64decode(piece): int(rank) for piece, rank in (line.split() for line in data.splitlines() if line)}


def encoding():
    import tiktoken
    from tiktoken_ext import openai_public
    load = openai_public.load_tiktoken_bpe
    openai_public.load_tiktoken_bpe = table
    try:
        return tiktoken.get_encoding(NAME)
    finally:
        openai_public.load_tiktoken_bpe = load
