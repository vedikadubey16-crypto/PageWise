"""Document chunk retrieval with extensible hooks for hybrid search and reranking."""

from abc import ABC, abstractmethod
from typing import Optional, Protocol

from backend.config import get_settings
from backend.services.embedding_manager import EmbeddingManager, get_embedding_manager
from backend.services.vector_store import StoredChunk, VectorStore, get_vector_store


class BaseReranker(Protocol):
    """Protocol for future cross-encoder or LLM reranking implementations."""

    def rerank(self, query: str, chunks: list[StoredChunk], top_k: int) -> list[StoredChunk]:
        """Reorder retrieved chunks by relevance to the query."""
        ...


class BaseRetriever(ABC):
    """Abstract retriever interface allowing similarity, hybrid, and reranked strategies."""

    @abstractmethod
    def retrieve(
        self,
        session_id: str,
        document_id: str,
        query: str,
        top_k: Optional[int] = None,
    ) -> list[StoredChunk]:
        """Retrieve relevant document chunks scoped strictly to (session_id, document_id)."""


class VectorRetriever(BaseRetriever):
    """Dense similarity retriever backed by SentenceTransformers and ChromaDB."""

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        embedding_manager: Optional[EmbeddingManager] = None,
        reranker: Optional[BaseReranker] = None,
    ) -> None:
        self._vector_store = vector_store or get_vector_store()
        self._embedding_manager = embedding_manager or get_embedding_manager()
        self._reranker = reranker

    def retrieve(
        self,
        session_id: str,
        document_id: str,
        query: str,
        top_k: Optional[int] = None,
    ) -> list[StoredChunk]:
        effective_top_k = top_k or get_settings().retrieval_top_k
        candidate_k = effective_top_k * 2 if self._reranker is not None else effective_top_k

        query_embedding = self._embedding_manager.embed_query(query)
        chunks = self._vector_store.similarity_search(
            session_id=session_id,
            document_id=document_id,
            query_embedding=query_embedding,
            top_k=candidate_k,
        )

        if self._reranker is not None and chunks:
            return self._reranker.rerank(query=query, chunks=chunks, top_k=effective_top_k)

        return chunks[:effective_top_k]


def get_retriever() -> VectorRetriever:
    """Return a VectorRetriever configured with current services."""
    return VectorRetriever()
