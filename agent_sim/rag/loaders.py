"""Document loaders for RAG ingest."""
import os
from pathlib import Path

from agent_sim.core import text_files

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


def read_text(path: Path) -> str:
    return text_files.decode(path.read_bytes())
