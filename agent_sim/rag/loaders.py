"""Document loaders for RAG ingest."""
import os
from pathlib import Path

# Extensions that we load as plain text
TEXT_EXTENSIONS = {".txt", ".py", ".js", ".ts", ".json", ".yaml", ".yml", ".md", ".rst", ".html", ".css", ".sh", ".bat", ".ps1"}

# The largest file ingest reads (AGENT_SIM_RAG_MAX_FILE_MB, 0 for no limit): a stray multi-GB log
# or dump in an imported folder would otherwise be read and split whole in memory.
DEFAULT_MAX_FILE_MB = 20.0


def max_file_bytes() -> int | None:
    raw = os.environ.get("AGENT_SIM_RAG_MAX_FILE_MB", "").strip()
    try:
        megabytes = float(raw) if raw else DEFAULT_MAX_FILE_MB
    except ValueError:
        megabytes = DEFAULT_MAX_FILE_MB
    return int(megabytes * 1024 * 1024) if megabytes > 0 else None


def load_document(path: str | Path):
    """
    Load a document from file path. Supports txt, md, py, and other text formats.

    Returns:
        List of Document objects (usually one).
    """
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    limit = max_file_bytes()
    size = path.stat().st_size
    if limit is not None and size > limit:
        raise ValueError(f"File is too large to index ({size / 1048576:.1f} MB; the limit is "
                         f"{limit / 1048576:g} MB, AGENT_SIM_RAG_MAX_FILE_MB): {path}")

    ext = path.suffix.lower()
    if ext not in TEXT_EXTENSIONS:
        # Try anyway for unknown extensions
        pass

    from langchain_core.documents import Document

    return [Document(page_content=read_text(path), metadata={"source": str(path)})]


# Bytes that are letters in Windows-1251 (Cyrillic) above ASCII: А-я and Ё, ё, Ukrainian and
# Belarusian letters. In Windows-1252 the same bytes are accented Latin letters and signs.
_HIGH_LETTERS = frozenset(range(0xC0, 0x100)) | {0xA8, 0xB8, 0xAA, 0xBA, 0xAF, 0xBF, 0xB2, 0xB3, 0xA5, 0xB4, 0xA1, 0xA2}


def _utf16(data: bytes) -> str | None:
    """UTF-16 only when the bytes say so: a byte-order mark, or the zero bytes of mostly-ASCII
    text in every other place (UTF-8 text has no zero bytes). Python's utf-16 codec reads almost
    any even-length file without error, so trying it blindly turns Windows-1251/1252 text into
    CJK-looking garbage."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    head = data[:4096]
    if len(head) < 4 or len(head) % 2:
        return None
    even, odd = head[0::2].count(0), head[1::2].count(0)
    half = len(head) // 2
    for zeros, others, codec in ((odd, even, "utf-16-le"), (even, odd, "utf-16-be")):
        if zeros >= half * 0.3 and others == 0:
            try:
                return data.decode(codec)
            except UnicodeDecodeError:
                return None
    return None


def _code_page(data: bytes) -> str:
    """Windows-1251 or Windows-1252 for text in a legacy code page. Cyrillic words are runs of
    letters above ASCII; Western text has single accented letters inside Latin words (café,
    naïve). Windows-1251 reads nearly every byte, so it cannot simply be tried first."""
    sample = data[:65536]
    together = apart = 0  # neighbouring letters above ASCII / one of them beside a Latin letter
    for left, right in zip(sample, sample[1:]):
        high_left, high_right = left in _HIGH_LETTERS, right in _HIGH_LETTERS
        if high_left and high_right:
            together += 1
        elif high_left or high_right:
            other = right if high_left else left
            if 0x41 <= other <= 0x5A or 0x61 <= other <= 0x7A:
                apart += 1
    return "cp1251" if together > apart else "cp1252"


def read_text(path: Path) -> str:
    """The file's text: UTF-16 when it is that, UTF-8 (with or without a BOM), else the Windows
    code page its letters point to (Cyrillic or Western)."""
    data = path.read_bytes()
    # First: UTF-16 of plain text is valid UTF-8 too (with a NUL after every letter).
    text = _utf16(data)
    if text is not None:
        return text
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    first = _code_page(data)
    for encoding in (first, "cp1252" if first == "cp1251" else "cp1251"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")
