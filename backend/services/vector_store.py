"""ChromaDB vector store with strict session and document isolation."""

from dataclasses import dataclass
import logging
from pathlib import Path
import threading
from typing import TYPE_CHECKING, Optional

from backend.config import get_settings
from backend.services.pdf_processor import ProcessedChunk
from backend.utils.text_utils import chunk_batches

if TYPE_CHECKING:
    from chromadb.api.models.Collection import Collection

logger = logging.getLogger("pagewise.vector_store")


@dataclass(frozen=True)
class StoredChunk:
    """Chunk retrieved or fetched from ChromaDB."""

    chunk_id: str
    text: str
    session_id: str
    document_id: str
    document_name: str
    page_number: int
    chunk_index: int
    score: float = 1.0


def _build_where_filter(session_id: str, document_id: str) -> dict:
    """Build strict ChromaDB filter enforcing session and document boundaries."""
    return {
        "$and": [
            {"session_id": {"$eq": session_id}},
            {"document_id": {"$eq": document_id}},
        ]
    }


class VectorStore:
    """Persistent ChromaDB store partitioned by (session_id, document_id) metadata."""

    def __init__(
        self,
        persist_dir: Optional[Path] = None,
        collection_name: Optional[str] = None,
    ) -> None:
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        settings = get_settings()
        self._persist_dir = persist_dir or settings.resolved_chroma_dir
        self._collection_name = collection_name or settings.chroma_collection_name
        self._persist_dir.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=str(self._persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection: "Collection" = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self._lock = threading.RLock()
        logger.info(
            "Initialized ChromaDB VectorStore: persist_dir=%s collection=%s existing_vectors=%d",
            self._persist_dir,
            self._collection_name,
            self._collection.count(),
        )

    @property
    def collection_name(self) -> str:
        return self._collection_name

    @property
    def persist_dir(self) -> Path:
        return self._persist_dir

    def total_vector_count(self) -> int:
        with self._lock:
            return self._collection.count()

    def count_document_chunks(self, session_id: str, document_id: str) -> int:
        where_filter = _build_where_filter(session_id, document_id)
        with self._lock:
            existing = self._collection.get(where=where_filter, include=[])
            return len(existing.get("ids") or [])

    def upsert_chunks(
        self,
        chunks: list[ProcessedChunk],
        embeddings: list[list[float]],
    ) -> int:
        """Store chunk texts, embeddings, and metadata in ChromaDB."""
        if len(chunks) != len(embeddings):
            raise ValueError("Chunks count and embeddings count must match.")
        if not chunks:
            return 0
        expected_dim = len(embeddings[0]) if embeddings[0] else 0
        if expected_dim <= 0 or any(len(vec) != expected_dim for vec in embeddings):
            raise ValueError("All chunk embeddings must be non-empty vectors with uniform dimensions.")

        paired = list(zip(chunks, embeddings))
        with self._lock:
            for batch in chunk_batches(paired, batch_size=256):
                batch_chunks = [item[0] for item in batch]
                batch_embeddings = [item[1] for item in batch]
                self._collection.upsert(
                    ids=[c.chunk_id for c in batch_chunks],
                    embeddings=batch_embeddings,
                    documents=[c.text for c in batch_chunks],
                    metadatas=[
                        {
                            "session_id": c.session_id,
                            "document_id": c.document_id,
                            "document_name": c.document_name,
                            "page_number": c.page_number,
                            "chunk_id": c.chunk_id,
                            "chunk_index": c.chunk_index,
                        }
                        for c in batch_chunks
                    ],
                )
        logger.info(
            "Upserted chunks into ChromaDB: document_id=%s session_id=%s collection=%s persist_dir=%s stored_chunks=%d",
            chunks[0].document_id,
            chunks[0].session_id,
            self._collection_name,
            self._persist_dir,
            len(chunks),
        )
        return len(chunks)

    def similarity_search(
        self,
        session_id: str,
        document_id: str,
        query_embedding: list[float],
        top_k: int = 5,
    ) -> list[StoredChunk]:
        """Perform cosine similarity search strictly scoped to one user session & document."""
        where_filter = _build_where_filter(session_id, document_id)
        with self._lock:
            existing = self._collection.get(where=where_filter, include=[])
            available_count = len(existing.get("ids", []))
            if available_count == 0:
                logger.warning(
                    "Similarity search found 0 chunks: document_id=%s session_id=%s collection=%s persist_dir=%s total_collection_vectors=%d",
                    document_id,
                    session_id,
                    self._collection_name,
                    self._persist_dir,
                    self._collection.count(),
                )
                return []

            n_results = min(max(1, top_k), available_count)
            results = self._collection.query(
                query_embeddings=[query_embedding],
                n_results=n_results,
                where=where_filter,
                include=["documents", "metadatas", "distances"],
            )

        ids_list = (results.get("ids") or [[]])[0]
        docs_list = (results.get("documents") or [[]])[0]
        metas_list = (results.get("metadatas") or [[]])[0]
        distances_list = (results.get("distances") or [[]])[0]

        chunks: list[StoredChunk] = []
        for chunk_id, text, meta, distance in zip(
            ids_list, docs_list, metas_list, distances_list
        ):
            # Cosine distance in ChromaDB is in [0, 2]; convert to similarity in [0, 1].
            similarity = max(0.0, min(1.0, 1.0 - float(distance)))
            chunks.append(
                StoredChunk(
                    chunk_id=str(meta.get("chunk_id", chunk_id)),
                    text=text or "",
                    session_id=str(meta["session_id"]),
                    document_id=str(meta["document_id"]),
                    document_name=str(meta["document_name"]),
                    page_number=int(meta["page_number"]),
                    chunk_index=int(meta["chunk_index"]),
                    score=round(similarity, 4),
                )
            )
        return chunks

    def get_document_chunks(self, session_id: str, document_id: str) -> list[StoredChunk]:
        """Return all chunks for a document in reading order (page_number, chunk_index)."""
        where_filter = _build_where_filter(session_id, document_id)
        with self._lock:
            results = self._collection.get(
                where=where_filter,
                include=["documents", "metadatas"],
            )

        ids_list = results.get("ids") or []
        docs_list = results.get("documents") or []
        metas_list = results.get("metadatas") or []

        chunks: list[StoredChunk] = []
        for chunk_id, text, meta in zip(ids_list, docs_list, metas_list):
            chunks.append(
                StoredChunk(
                    chunk_id=str(meta.get("chunk_id", chunk_id)),
                    text=text or "",
                    session_id=str(meta["session_id"]),
                    document_id=str(meta["document_id"]),
                    document_name=str(meta["document_name"]),
                    page_number=int(meta["page_number"]),
                    chunk_index=int(meta["chunk_index"]),
                    score=1.0,
                )
            )

        chunks.sort(key=lambda c: (c.page_number, c.chunk_index))
        if not chunks:
            logger.warning(
                "Retrieved 0 chunks from ChromaDB: document_id=%s session_id=%s collection=%s persist_dir=%s total_collection_vectors=%d",
                document_id,
                session_id,
                self._collection_name,
                self._persist_dir,
                self.total_vector_count(),
            )
        else:
            logger.info(
                "Retrieved chunks from ChromaDB: document_id=%s session_id=%s collection=%s retrieved_chunks=%d",
                document_id,
                session_id,
                self._collection_name,
                len(chunks),
            )
        return chunks

    def delete_document_chunks(self, session_id: str, document_id: str) -> int:
        """Delete all vector chunks belonging to a specific (session_id, document_id)."""
        where_filter = _build_where_filter(session_id, document_id)
        with self._lock:
            existing = self._collection.get(where=where_filter, include=[])
            count = len(existing.get("ids", []))
            if count > 0:
                self._collection.delete(where=where_filter)
            return count


_store_lock = threading.Lock()
_vector_store: Optional[VectorStore] = None
_vector_store_key: Optional[tuple[Path, str]] = None


def get_vector_store() -> VectorStore:
    """Return a cached VectorStore synchronized with current settings."""
    global _vector_store, _vector_store_key
    settings = get_settings()
    key = (settings.resolved_chroma_dir, settings.chroma_collection_name)
    with _store_lock:
        if _vector_store is None or _vector_store_key != key:
            _vector_store = VectorStore(
                persist_dir=settings.resolved_chroma_dir,
                collection_name=settings.chroma_collection_name,
            )
            _vector_store_key = key
        return _vector_store
