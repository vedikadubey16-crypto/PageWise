"""Grounded RAG question-answering pipeline with session history and page citations."""

from typing import Any, Optional

from backend.models.schemas import ChatMessage, ChatResponse, DocumentMetadata, SourceReference
from backend.services.llm_client import get_chat_llm, invoke_llm
from backend.services.retriever import BaseRetriever, get_retriever
from backend.services.vector_store import StoredChunk

INSUFFICIENT_INFO_TEXT = (
    "The uploaded document does not contain sufficient information to answer this question."
)

_QA_SYSTEM_PROMPT = """You are PageWise, an accurate and helpful AI document learning assistant.
Answer the user's question strictly using ONLY the provided document excerpts below.

Strict Rules:
1. Base every statement solely on the provided excerpts from the uploaded PDF. Do NOT use outside or pretrained knowledge.
2. Include inline page citations like [Page X] using ONLY the page numbers shown in the excerpts.
3. Never invent facts, numbers, definitions, or page references.
4. If the provided excerpts do not contain enough information to answer the question, respond clearly with:
"The uploaded document does not contain sufficient information to answer this question."
5. Keep the explanation clear, structured, and educational."""

_REWRITE_SYSTEM_PROMPT = """Given the conversation history and a follow-up question about a PDF document, rewrite the follow-up question into a concise standalone search query.
Do NOT answer the question. Return ONLY the rewritten standalone query."""


def _build_context_block(chunks: list[StoredChunk]) -> str:
    """Format retrieved chunks with explicit page and chunk provenance."""
    sections: list[str] = []
    for idx, chunk in enumerate(chunks, start=1):
        sections.append(
            f"[Excerpt {idx} | Document: {chunk.document_name} | Page {chunk.page_number} | Chunk ID: {chunk.chunk_id}]\n"
            f"{chunk.text}"
        )
    return "\n\n---\n\n".join(sections)


def _format_excerpt(text: str, max_len: int = 280) -> str:
    compact = " ".join(text.split())
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 3].rstrip() + "..."


def _chunks_to_sources(chunks: list[StoredChunk]) -> list[SourceReference]:
    return [
        SourceReference(
            document_id=c.document_id,
            document_name=c.document_name,
            page_number=c.page_number,
            chunk_id=c.chunk_id,
            chunk_index=c.chunk_index,
            score=c.score,
            excerpt=_format_excerpt(c.text),
        )
        for c in chunks
    ]


class RAGPipeline:
    """Orchestrates query contextualization, retrieval, and grounded generation."""

    def __init__(
        self,
        retriever: Optional[BaseRetriever] = None,
        llm: Optional[Any] = None,
    ) -> None:
        self._retriever = retriever
        self._llm = llm

    def _get_retriever(self) -> BaseRetriever:
        return self._retriever or get_retriever()

    def _get_llm(self) -> Any:
        return self._llm or get_chat_llm()

    def _contextualize_query(
        self,
        llm: Any,
        question: str,
        history: list[ChatMessage],
    ) -> str:
        """Condense follow-up questions into standalone queries using recent chat turns."""
        recent = history[-6:]
        if not recent:
            return question

        from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

        messages = [SystemMessage(content=_REWRITE_SYSTEM_PROMPT)]
        for msg in recent:
            if msg.role == "user":
                messages.append(HumanMessage(content=msg.content))
            else:
                messages.append(AIMessage(content=msg.content))
        messages.append(HumanMessage(content=f"Follow-up question: {question}"))

        try:
            rewritten = invoke_llm(llm, messages).strip()
            return rewritten or question
        except Exception:
            return question

    def answer_question(
        self,
        document: DocumentMetadata,
        question: str,
        history: Optional[list[ChatMessage]] = None,
        top_k: Optional[int] = None,
        include_history: bool = True,
    ) -> ChatResponse:
        """Retrieve relevant document chunks and generate a grounded answer with citations."""
        cleaned_question = question.strip()
        llm = self._get_llm()
        retriever = self._get_retriever()

        effective_history = history if (include_history and history) else []
        search_query = self._contextualize_query(llm, cleaned_question, effective_history)

        chunks = retriever.retrieve(
            session_id=document.session_id,
            document_id=document.document_id,
            query=search_query,
            top_k=top_k,
        )

        if not chunks:
            return ChatResponse(
                document_id=document.document_id,
                document_name=document.filename,
                question=cleaned_question,
                answer=INSUFFICIENT_INFO_TEXT,
                sources=[],
                sufficient_context=False,
            )

        from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

        context_block = _build_context_block(chunks)
        messages = [SystemMessage(content=_QA_SYSTEM_PROMPT)]
        for msg in effective_history[-6:]:
            if msg.role == "user":
                messages.append(HumanMessage(content=msg.content))
            else:
                messages.append(AIMessage(content=msg.content))

        user_prompt = (
            f"Document Name: {document.filename}\n\n"
            f"Retrieved Context Excerpts:\n{context_block}\n\n"
            f"Question: {cleaned_question}\n\n"
            "Provide a grounded answer based strictly on the retrieved excerpts above, "
            "citing page numbers as [Page X]."
        )
        messages.append(HumanMessage(content=user_prompt))

        answer = invoke_llm(llm, messages)
        lowered = answer.lower()
        insufficient = "does not contain sufficient information" in lowered

        return ChatResponse(
            document_id=document.document_id,
            document_name=document.filename,
            question=cleaned_question,
            answer=answer,
            sources=[] if insufficient else _chunks_to_sources(chunks),
            sufficient_context=not insufficient,
        )


def get_rag_pipeline() -> RAGPipeline:
    """Return default RAGPipeline instance."""
    return RAGPipeline()
