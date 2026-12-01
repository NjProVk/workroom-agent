"""Document loaders for RAG ingest."""
from pathlib import Path

# Extensions that we load as plain text
TEXT_EXTENSIONS = {".txt", ".py", ".js", ".ts", ".json", ".yaml", ".yml", ".md", ".rst", ".html", ".css", ".sh", ".bat", ".ps1"}


def load_document(path: str | Path):
    """
    Load a document from file path. Supports txt, md, py, and other text formats.

    Returns:
        List of Document objects (usually one).
    """
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")

    ext = path.suffix.lower()
    if ext not in TEXT_EXTENSIONS:
        # Try anyway for unknown extensions
        pass

    from langchain_core.documents import Document

    return [Document(page_content=read_text(path), metadata={"source": str(path)})]


# Tried in turn when a file is not UTF-8: UTF-16 with its BOM, then the common single-byte code pages.
FALLBACK_ENCODINGS = ("utf-16", "cp1251", "cp1252", "latin-1")


def read_text(path: Path) -> str:
    """The file's text: UTF-8 (with or without a BOM), else the first encoding that reads it cleanly."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    for encoding in FALLBACK_ENCODINGS:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")
