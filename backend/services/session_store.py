"""Session-scoped persistence for document metadata, PDFs, summaries, and chat history."""

import json
from pathlib import Path
import threading
from typing import Any, Optional

from backend.config import get_settings
from backend.database.repositories import SupabaseDocumentRepository
from backend.database.supabase_client import resolve_supabase_repository
from backend.models.schemas import ChatMessage, DocumentMetadata
from backend.utils.text_utils import validate_session_id


class SessionStore:
    """Thread-safe persistence partitioned by session_id (Supabase + local fallback)."""

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        supabase_repo: Optional[Any] = None,
    ) -> None:
        self._data_dir = data_dir or get_settings().resolved_data_dir
        self._sessions_dir = self._data_dir / "sessions"
        self._uploads_dir = self._data_dir / "uploads"
        self._sessions_dir.mkdir(parents=True, exist_ok=True)
        self._uploads_dir.mkdir(parents=True, exist_ok=True)
        self._supabase_repo = supabase_repo
        self._lock = threading.RLock()

    def _repo(self) -> Optional[Any]:
        return resolve_supabase_repository(self._supabase_repo, SupabaseDocumentRepository)

    def _session_file(self, session_id: str) -> Path:
        sid = validate_session_id(session_id)
        session_dir = self._sessions_dir / sid
        session_dir.mkdir(parents=True, exist_ok=True)
        return session_dir / "store.json"

    def _read_state(self, session_id: str) -> dict:
        store_path = self._session_file(session_id)
        if not store_path.exists():
            return {"documents": {}, "chat_histories": {}, "summaries": {}}
        try:
            data = json.loads(store_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {"documents": {}, "chat_histories": {}, "summaries": {}}
        data.setdefault("documents", {})
        data.setdefault("chat_histories", {})
        data.setdefault("summaries", {})
        return data

    def _write_state(self, session_id: str, state: dict) -> None:
        store_path = self._session_file(session_id)
        tmp_path = store_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")
        tmp_path.replace(store_path)

    def pdf_path(self, session_id: str, document_id: str) -> Path:
        sid = validate_session_id(session_id)
        doc_dir = self._uploads_dir / sid
        doc_dir.mkdir(parents=True, exist_ok=True)
        return doc_dir / f"{document_id}.pdf"

    def save_pdf_bytes(self, session_id: str, document_id: str, content: bytes) -> Path:
        with self._lock:
            target = self.pdf_path(session_id, document_id)
            target.write_bytes(content)
            return target

    def delete_pdf_file(self, session_id: str, document_id: str) -> None:
        with self._lock:
            target = self.pdf_path(session_id, document_id)
            if target.exists():
                target.unlink()

    def upsert_document(self, metadata: DocumentMetadata) -> DocumentMetadata:
        repo = self._repo()
        if repo is not None:
            return repo.upsert_document(metadata)
        with self._lock:
            state = self._read_state(metadata.session_id)
            state["documents"][metadata.document_id] = metadata.model_dump(mode="json")
            self._write_state(metadata.session_id, state)
            return metadata

    def get_document(self, session_id: str, document_id: str) -> Optional[DocumentMetadata]:
        repo = self._repo()
        if repo is not None:
            return repo.get_document(session_id, document_id)
        with self._lock:
            state = self._read_state(session_id)
            raw = state["documents"].get(document_id)
            if not raw:
                return None
            return DocumentMetadata.model_validate(raw)

    def list_documents(self, session_id: str) -> list[DocumentMetadata]:
        repo = self._repo()
        if repo is not None:
            return repo.list_documents(session_id)
        with self._lock:
            state = self._read_state(session_id)
            docs = [DocumentMetadata.model_validate(item) for item in state["documents"].values()]
            docs.sort(key=lambda d: d.uploaded_at, reverse=True)
            return docs

    def delete_document(self, session_id: str, document_id: str) -> bool:
        repo = self._repo()
        if repo is not None:
            deleted = repo.delete_document(session_id, document_id)
            self.delete_pdf_file(session_id, document_id)
            return deleted
        with self._lock:
            state = self._read_state(session_id)
            existed = document_id in state["documents"]
            state["documents"].pop(document_id, None)
            state["chat_histories"].pop(document_id, None)
            state["summaries"].pop(document_id, None)
            self._write_state(session_id, state)
            self.delete_pdf_file(session_id, document_id)
            return existed

    def get_chat_history(self, session_id: str, document_id: str) -> list[ChatMessage]:
        repo = self._repo()
        if repo is not None:
            return repo.get_chat_history(session_id, document_id)
        with self._lock:
            state = self._read_state(session_id)
            raw_msgs = state["chat_histories"].get(document_id, [])
            return [ChatMessage.model_validate(m) for m in raw_msgs]

    def append_chat_messages(
        self, session_id: str, document_id: str, messages: list[ChatMessage]
    ) -> list[ChatMessage]:
        repo = self._repo()
        if repo is not None:
            return repo.append_chat_messages(session_id, document_id, messages)
        with self._lock:
            state = self._read_state(session_id)
            existing = state["chat_histories"].get(document_id, [])
            existing.extend([m.model_dump(mode="json") for m in messages])
            state["chat_histories"][document_id] = existing
            self._write_state(session_id, state)
            return [ChatMessage.model_validate(m) for m in existing]

    def clear_chat_history(self, session_id: str, document_id: str) -> None:
        repo = self._repo()
        if repo is not None:
            repo.clear_chat_history(session_id, document_id)
            return
        with self._lock:
            state = self._read_state(session_id)
            state["chat_histories"].pop(document_id, None)
            self._write_state(session_id, state)

    def save_summary(
        self,
        session_id: str,
        document_id: str,
        summary_type: str,
        content: str,
        payload: dict,
        chunks_processed: int,
        batches_processed: int,
    ) -> dict:
        repo = self._repo()
        if repo is not None:
            return repo.save_summary(
                session_id=session_id,
                document_id=document_id,
                summary_type=summary_type,
                content=content,
                payload=payload,
                chunks_processed=chunks_processed,
                batches_processed=batches_processed,
            )
        with self._lock:
            state = self._read_state(session_id)
            doc_summaries = state["summaries"].setdefault(document_id, {})
            entry = {
                "document_id": document_id,
                "session_id": session_id,
                "summary_type": summary_type,
                "content": content,
                "payload": payload,
                "chunks_processed": chunks_processed,
                "batches_processed": batches_processed,
            }
            doc_summaries[summary_type] = entry
            self._write_state(session_id, state)
            return entry

    def list_summaries(self, session_id: str, document_id: str) -> list[dict]:
        repo = self._repo()
        if repo is not None:
            return repo.list_summaries(session_id, document_id)
        with self._lock:
            state = self._read_state(session_id)
            return list(state["summaries"].get(document_id, {}).values())

    def clear_summaries(self, session_id: str, document_id: str) -> None:
        repo = self._repo()
        if repo is not None:
            repo.clear_summaries(session_id, document_id)
            return
        with self._lock:
            state = self._read_state(session_id)
            state["summaries"].pop(document_id, None)
            self._write_state(session_id, state)

    def get_cached_summary(
        self, document: DocumentMetadata, summary_type: str
    ) -> Optional[Any]:
        """Return persisted SummaryResponse if available so identical summaries avoid redundant LLM calls."""
        from backend.models.schemas import SectionSummaryItem, SummaryResponse, SummaryType

        for row in self.list_summaries(document.session_id, document.document_id):
            if row.get("summary_type") != summary_type:
                continue
            content = str(row.get("content") or "").strip()
            if not content:
                continue
            payload = row.get("payload") or {}
            sections = [
                SectionSummaryItem.model_validate(s)
                for s in (payload.get("sections") or [])
            ]
            return SummaryResponse(
                document_id=document.document_id,
                document_name=document.filename,
                summary_type=SummaryType(summary_type),
                content=content,
                sections=sections,
                chunks_processed=int(row.get("chunks_processed") or document.chunk_count or 0),
                batches_processed=int(row.get("batches_processed") or 1),
                pages_covered=[int(p) for p in (payload.get("pages_covered") or [])],
            )
        return None

    def get_cached_concepts(self, document: DocumentMetadata) -> Optional[Any]:
        """Return persisted ConceptsResponse if already extracted for this document."""
        from backend.models.schemas import ConceptDefinition, ConceptsResponse

        for row in self.list_summaries(document.session_id, document.document_id):
            if row.get("summary_type") != "concepts":
                continue
            payload = row.get("payload") or {}
            topics = list(payload.get("important_topics") or [])
            concepts = [ConceptDefinition.model_validate(c) for c in (payload.get("key_concepts") or [])]
            terms = [ConceptDefinition.model_validate(t) for t in (payload.get("important_terminology") or [])]
            takeaways = list(payload.get("main_takeaways") or [])
            if not any([topics, concepts, terms, takeaways]):
                continue
            return ConceptsResponse(
                document_id=document.document_id,
                document_name=document.filename,
                important_topics=topics,
                key_concepts=concepts,
                important_terminology=terms,
                main_takeaways=takeaways,
                chunks_processed=int(row.get("chunks_processed") or document.chunk_count or 0),
                batches_processed=int(row.get("batches_processed") or 1),
            )
        return None

    def save_summary_response(self, session_id: str, res: Any) -> dict:
        """Persist a SummaryResponse without altering summarization pipeline behavior."""
        return self.save_summary(
            session_id=session_id,
            document_id=res.document_id,
            summary_type=res.summary_type.value,
            content=res.content,
            payload={
                "sections": [s.model_dump(mode="json") for s in res.sections],
                "pages_covered": list(res.pages_covered),
            },
            chunks_processed=res.chunks_processed,
            batches_processed=res.batches_processed,
        )

    def save_concepts_response(self, session_id: str, res: Any) -> dict:
        """Persist a ConceptsResponse under summary_type='concepts'."""
        return self.save_summary(
            session_id=session_id,
            document_id=res.document_id,
            summary_type="concepts",
            content="\n".join(res.main_takeaways),
            payload={
                "important_topics": list(res.important_topics),
                "key_concepts": [c.model_dump(mode="json") for c in res.key_concepts],
                "important_terminology": [
                    t.model_dump(mode="json") for t in res.important_terminology
                ],
                "main_takeaways": list(res.main_takeaways),
            },
            chunks_processed=res.chunks_processed,
            batches_processed=res.batches_processed,
        )


_session_store_lock = threading.Lock()
_session_store: Optional[SessionStore] = None
_session_store_dir: Optional[Path] = None


def get_session_store() -> SessionStore:
    """Return a singleton SessionStore synchronized with current settings."""
    global _session_store, _session_store_dir
    data_dir = get_settings().resolved_data_dir
    with _session_store_lock:
        if _session_store is None or _session_store_dir != data_dir:
            _session_store = SessionStore(data_dir=data_dir)
            _session_store_dir = data_dir
        return _session_store
