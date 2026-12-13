"""Session-scoped persistence for document metadata, PDFs, and chat history."""

import json
import threading
from pathlib import Path
from typing import Optional

from backend.config import get_settings
from backend.models.schemas import ChatMessage, DocumentMetadata
from backend.utils.text_utils import validate_session_id


class SessionStore:
    """Thread-safe JSON & filesystem store strictly partitioned by session_id."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self._data_dir = data_dir or get_settings().resolved_data_dir
        self._sessions_dir = self._data_dir / "sessions"
        self._uploads_dir = self._data_dir / "uploads"
        self._sessions_dir.mkdir(parents=True, exist_ok=True)
        self._uploads_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _session_file(self, session_id: str) -> Path:
        sid = validate_session_id(session_id)
        session_dir = self._sessions_dir / sid
        session_dir.mkdir(parents=True, exist_ok=True)
        return session_dir / "store.json"

    def _read_state(self, session_id: str) -> dict:
        store_path = self._session_file(session_id)
        if not store_path.exists():
            return {"documents": {}, "chat_histories": {}}
        try:
            data = json.loads(store_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {"documents": {}, "chat_histories": {}}
        data.setdefault("documents", {})
        data.setdefault("chat_histories", {})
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
        with self._lock:
            state = self._read_state(metadata.session_id)
            state["documents"][metadata.document_id] = metadata.model_dump(mode="json")
            self._write_state(metadata.session_id, state)
            return metadata

    def get_document(self, session_id: str, document_id: str) -> Optional[DocumentMetadata]:
        with self._lock:
            state = self._read_state(session_id)
            raw = state["documents"].get(document_id)
            if not raw:
                return None
            return DocumentMetadata.model_validate(raw)

    def list_documents(self, session_id: str) -> list[DocumentMetadata]:
        with self._lock:
            state = self._read_state(session_id)
            docs = [DocumentMetadata.model_validate(item) for item in state["documents"].values()]
            docs.sort(key=lambda d: d.uploaded_at, reverse=True)
            return docs

    def delete_document(self, session_id: str, document_id: str) -> bool:
        with self._lock:
            state = self._read_state(session_id)
            existed = document_id in state["documents"]
            state["documents"].pop(document_id, None)
            state["chat_histories"].pop(document_id, None)
            self._write_state(session_id, state)
            self.delete_pdf_file(session_id, document_id)
            return existed

    def get_chat_history(self, session_id: str, document_id: str) -> list[ChatMessage]:
        with self._lock:
            state = self._read_state(session_id)
            raw_msgs = state["chat_histories"].get(document_id, [])
            return [ChatMessage.model_validate(m) for m in raw_msgs]

    def append_chat_messages(
        self, session_id: str, document_id: str, messages: list[ChatMessage]
    ) -> list[ChatMessage]:
        with self._lock:
            state = self._read_state(session_id)
            existing = state["chat_histories"].get(document_id, [])
            existing.extend([m.model_dump(mode="json") for m in messages])
            state["chat_histories"][document_id] = existing
            self._write_state(session_id, state)
            return [ChatMessage.model_validate(m) for m in existing]

    def clear_chat_history(self, session_id: str, document_id: str) -> None:
        with self._lock:
            state = self._read_state(session_id)
            state["chat_histories"].pop(document_id, None)
            self._write_state(session_id, state)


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
