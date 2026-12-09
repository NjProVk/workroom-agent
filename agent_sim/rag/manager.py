"""Lazy Chroma storage, editable source documents and bounded hybrid retrieval."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import re
import uuid

from agent_sim.core.config import embedding_base_url, get_chroma_path, get_settings


class RAGManager:
    """Keep existing agent_sim_docs collections compatible; load backends on demand."""

    def __init__(self, collection_name: str = "agent_sim_docs", persist_path: Path | None = None,
                 embed_model: str | None = None, chunk_size: int | None = None,
                 chunk_overlap: int | None = None, *, embeddings=None, client=None):
        settings = get_settings()
        self._path = Path(persist_path) if persist_path is not None else get_chroma_path()
        self._collection_name = collection_name
        self._collection = collection_name  # Kept for the existing test_rag.py diagnostic script
        self._embed_model = embed_model or settings.embed_model
        self._chunk_size = settings.rag_chunk_size if chunk_size is None else chunk_size
        self._chunk_overlap = settings.rag_chunk_overlap if chunk_overlap is None else chunk_overlap
        if self._chunk_size <= 0 or not 0 <= self._chunk_overlap < self._chunk_size:
            raise ValueError("Require chunk_size > 0 and 0 <= chunk_overlap < chunk_size")
        self._client_instance = client
        self._embedding_instance = embeddings
        self._chunks_instance = None
        self._sources_instance = None

    @property
    def _client(self):
        if self._client_instance is None:
            from chromadb import PersistentClient
            from chromadb.config import Settings

            self._path.mkdir(parents=True, exist_ok=True)
            self._client_instance = PersistentClient(
                path=str(self._path), settings=Settings(anonymized_telemetry=False))
        return self._client_instance

    @property
    def _chunks(self):
        if self._chunks_instance is None:
            self._chunks_instance = self._client.get_or_create_collection(
                self._collection_name, embedding_function=None,
                metadata={"hnsw:space": "cosine"})
        return self._chunks_instance

    @property
    def _sources(self):
        if self._sources_instance is None:
            self._sources_instance = self._client.get_or_create_collection(
                self._collection_name + "_sources", embedding_function=None)
        return self._sources_instance

    @property
    def _embeddings(self):
        if self._embedding_instance is None:
            from langchain_ollama import OllamaEmbeddings

            self._embedding_instance = OllamaEmbeddings(
                model=self._embed_model, base_url=embedding_base_url())
        return self._embedding_instance

    @staticmethod
    def _group(result) -> list[dict[str, Any]]:
        by_doc = {}
        for vec_id, meta in zip(result["ids"], result["metadatas"] or []):
            meta = meta or {}
            doc_id = meta.get("doc_id") or vec_id
            record = by_doc.setdefault(doc_id, {
                "doc_id": doc_id, "filename": meta.get("filename", "unknown"),
                "title": meta.get("title") or meta.get("filename", "unknown"),
                "source": meta.get("source", ""), "updated_at": meta.get("updated_at", ""),
                "chunk_count": 0,
            })
            record["chunk_count"] += 1
        return sorted(by_doc.values(), key=lambda d: (d["filename"].casefold(), d["doc_id"]))

    def list_documents(self) -> list[dict[str, Any]]:
        return self._group(self._chunks.get(include=["metadatas"]))

    def _documents(self, where: dict[str, Any]) -> list[dict[str, Any]]:
        # Chroma finds them by metadata: reading every chunk's metadata for each file imported
        # into a base of a hundred thousand chunks would take longer than the import.
        return self._group(self._chunks.get(where=where, include=["metadatas"]))

    def documents_for_source(self, source: str | Path) -> list[dict[str, Any]]:
        """The documents imported from this file (auto_index can ask this too)."""
        return self._documents({"source": str(source)})

    def _matching(self, doc_id_or_name: str) -> list[dict[str, Any]]:
        """Documents with this doc_id, else those with this filename."""
        exact = self._documents({"doc_id": doc_id_or_name})
        if not exact:
            # Older databases: a chunk without a doc_id stands for one under its own vector id.
            legacy = self._chunks.get(ids=[doc_id_or_name], include=["metadatas"])
            exact = [d for d in self._group(legacy) if d["doc_id"] == doc_id_or_name]
        return exact or self._documents({"filename": doc_id_or_name})

    def _resolve(self, doc_id_or_name: str) -> dict[str, Any]:
        matches = self._matching(doc_id_or_name)
        if not matches:
            raise KeyError(f"Document not found: {doc_id_or_name}")
        if len(matches) > 1:
            raise ValueError("Several documents have this filename; select a doc_id")
        return matches[0]

    def _get_chunks(self, record, include=None):
        # Older databases can have chunks without a doc_id.
        if record["doc_id"] in self._chunks.get(ids=[record["doc_id"]], include=[])["ids"]:
            return self._chunks.get(ids=[record["doc_id"]], include=include or ["documents", "metadatas"])
        return self._chunks.get(where={"doc_id": record["doc_id"]},
                                include=include or ["documents", "metadatas"])

    def get_document(self, doc_id_or_name: str) -> dict[str, Any]:
        record = self._resolve(doc_id_or_name)
        original = self._sources.get(ids=[record["doc_id"]], include=["documents"])
        if original["ids"]:
            return {**record, "text": original["documents"][0], "reconstructed": False}
        # Legacy imports stored overlapping chunks only. Never pretend this is the original.
        chunks = self._get_chunks(record)
        pairs = list(zip(chunks["documents"], chunks["metadatas"]))
        if pairs and all("chunk_index" in (m or {}) for _, m in pairs):
            pairs.sort(key=lambda p: p[1]["chunk_index"])
        text = ""
        for part, _ in pairs:
            overlap = 0
            for n in range(min(len(text), len(part), self._chunk_size), 0, -1):
                if text.endswith(part[:n]):
                    overlap = n
                    break
            text += ("\n\n" if text and not overlap else "") + part[overlap:]
        return {**record, "text": text, "reconstructed": True}

    def _write(self, doc_id: str, text: str, filename: str, source: str, title: str) -> dict[str, Any]:
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        if not text.strip() or not filename.strip():
            raise ValueError("Document text and filename must not be empty")
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=self._chunk_size, chunk_overlap=self._chunk_overlap, add_start_index=True)
        splits = splitter.create_documents([text])
        vectors = []
        # Embed everything before touching the previous revision.
        for offset in range(0, len(splits), 64):
            vectors.extend(self._embeddings.embed_documents(
                [s.page_content for s in splits[offset:offset + 64]]))
        if len(vectors) != len(splits):
            raise ValueError("Embedding server returned an unexpected number of vectors")
        old_ids = self._chunks.get(where={"doc_id": doc_id}, include=[])["ids"]
        if not old_ids:
            old_ids = self._chunks.get(ids=[doc_id], include=[])["ids"]
        revision = uuid.uuid4().hex
        ids = [f"{doc_id}:{revision}:{i:08d}" for i in range(len(splits))]
        meta = {"doc_id": doc_id, "filename": filename, "source": source,
                "title": title or filename, "updated_at": datetime.now(timezone.utc).isoformat()}
        old_source = self._sources.get(ids=[doc_id], include=["documents", "metadatas"])
        source_written = False
        try:
            batch_size = min(256, self._client.get_max_batch_size())
            for offset in range(0, len(splits), batch_size):
                batch = splits[offset:offset + batch_size]
                self._chunks.add(
                    ids=ids[offset:offset + batch_size],
                    documents=[s.page_content for s in batch],
                    embeddings=vectors[offset:offset + batch_size],
                    metadatas=[{**meta, "chunk_index": offset + i,
                                "start_index": s.metadata["start_index"]} for i, s in enumerate(batch)])
            # Explicit dummy vectors: source documents never use an embedding model.
            self._sources.upsert(ids=[doc_id], documents=[text], metadatas=[meta], embeddings=[[0.0]])
            source_written = True
            if old_ids:
                self._chunks.delete(ids=old_ids)
        except Exception:
            self._chunks.delete(ids=ids)
            if source_written:
                if old_source["ids"]:
                    self._sources.upsert(ids=[doc_id], documents=old_source["documents"],
                                         metadatas=old_source["metadatas"], embeddings=[[0.0]])
                else:
                    self._sources.delete(ids=[doc_id])
            raise
        return {**meta, "chunk_count": len(splits)}

    def add_text(self, text: str, filename: str = "note.md", title: str = "") -> dict[str, Any]:
        return self._write(str(uuid.uuid4()), text, filename.strip(), "", title.strip())

    def ingest(self, path_or_name: str) -> dict[str, Any]:
        from agent_sim.rag.loaders import load_document

        path = Path(path_or_name).expanduser().resolve()
        docs = load_document(path)
        text = "\n\n".join(d.page_content for d in docs)
        if not text.strip():
            raise ValueError(f"Document is empty: {path}")
        existing = self.documents_for_source(path)
        doc_id = existing[0]["doc_id"] if existing else str(uuid.uuid4())
        result = self._write(doc_id, text, path.name, str(path), path.name)
        for duplicate in existing[1:]:
            self.delete(duplicate["doc_id"])
        return result

    def update_text(self, doc_id: str, text: str, filename: str | None = None,
                    title: str | None = None) -> dict[str, Any]:
        record = self._resolve(doc_id)
        return self._write(record["doc_id"], text,
                           record["filename"] if filename is None else filename.strip(),
                           record["source"], record["title"] if title is None else title.strip())

    def update_from_file(self, doc_id: str, path: str) -> dict[str, Any]:
        from agent_sim.rag.loaders import load_document

        record = self._resolve(doc_id)
        file = Path(path).expanduser().resolve()
        text = "\n\n".join(d.page_content for d in load_document(file))
        return self._write(record["doc_id"], text, file.name, str(file), record["title"])

    def delete(self, doc_id_or_filename: str) -> int:
        count = 0
        for record in self._matching(doc_id_or_filename):
            ids = self._get_chunks(record, include=["metadatas"])["ids"]
            if ids:
                self._chunks.delete(ids=ids)
                self._sources.delete(ids=[record["doc_id"]])
                count += len(ids)
        return count

    def search(self, query: str, k: int | None = None) -> list[str]:
        settings = get_settings()
        k = settings.rag_search_k if k is None else k
        if not 1 <= k <= 50:
            raise ValueError("k must be between 1 and 50")
        query = query.strip()
        if not query or not self._chunks.count():
            return []
        limit = min(self._chunks.count(), max(k * 3, 12))
        # Exact API names/code identifiers can be missed by semantic search.
        words = list(dict.fromkeys(re.findall(r"[\w.-]{3,}", query)))[:8]
        lexical = None
        if words:
            clauses = [{"$contains": w} for w in words]
            lexical = self._chunks.get(
                where_document=clauses[0] if len(clauses) == 1 else {"$or": clauses},
                limit=limit, include=["documents", "metadatas"])
        try:
            semantic = self._chunks.query(query_embeddings=[self._embeddings.embed_query(query)],
                                          n_results=limit, include=["documents", "metadatas"])
            semantic = {key: semantic[key][0] for key in ("ids", "documents", "metadatas")}
        except Exception:
            if not lexical or not lexical["ids"]:
                raise
            semantic = {"ids": [], "documents": [], "metadatas": []}
        ranked = {}
        for result in (semantic, lexical):
            if result is None:
                continue
            for rank, (vec_id, text, meta) in enumerate(zip(
                    result["ids"], result["documents"], result["metadatas"]), 1):
                item = ranked.setdefault(vec_id, {"text": text, "meta": meta or {}, "score": 0.0})
                item["score"] += 1 / (60 + rank)
        output, seen, used = [], set(), 0
        budget = max(256, settings.rag_max_context_chars)
        for item in sorted(ranked.values(), key=lambda d: d["score"], reverse=True):
            text, meta = item["text"], item["meta"]
            normalized = " ".join(text.split())
            if normalized in seen:
                continue
            seen.add(normalized)
            header = (f"--- RESULT {len(output) + 1} | Source: {meta.get('filename', 'unknown')}"
                      f" | doc_id: {meta.get('doc_id', '')} | chunk: {meta.get('chunk_index', '?')} ---\n")
            remaining = budget - used - len(header)
            if remaining < 80:
                break
            excerpt = text if len(text) <= remaining else text[:max(0, remaining - 14)] + "\n[truncated]"
            output.append(header + excerpt)
            used += len(output[-1]) + 2
            if len(output) >= k:
                break
        return output
