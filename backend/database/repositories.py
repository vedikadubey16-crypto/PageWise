"""Relational Supabase PostgREST repositories for PageWise structured entities."""

from datetime import datetime, timezone
import logging
from typing import Any, Optional

from backend.database.supabase_client import (
    SupabaseConnectionError,
    get_supabase_client,
    is_rls_or_permission_error,
    mark_supabase_schema_unavailable,
    sanitize_supabase_error,
)
from backend.models.auth_schemas import ActivityEntry
from backend.models.quiz_schemas import QuizQuestionFull, QuizRecord, QuizStatus
from backend.models.schemas import ChatMessage, DocumentMetadata, SourceReference

logger = logging.getLogger("pagewise.supabase.repo")


class SupabaseSchemaMissingError(SupabaseConnectionError):
    """Raised when required Supabase tables have not yet been created."""


class SupabasePermissionError(SupabaseConnectionError):
    """Raised when Supabase blocks access due to RLS or missing backend credentials."""


def _is_missing_table_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "pgrst205" in msg or "could not find the table" in msg or "does not exist" in msg


def _run_query(operation: str, fn):
    """Execute a PostgREST SDK call with consistent, secret-safe error translation."""
    try:
        return fn()
    except Exception as exc:
        if _is_missing_table_error(exc):
            mark_supabase_schema_unavailable()
            logger.error("Supabase missing table during %s.", operation)
            raise SupabaseSchemaMissingError(
                f"Supabase table missing during {operation}. Apply backend/database/migrations/001_initial_schema.sql and 002_enable_rls_and_isolation.sql."
            ) from exc
        if is_rls_or_permission_error(exc):
            mark_supabase_schema_unavailable()
            logger.error("Supabase RLS/permission denied during %s.", operation)
            raise SupabasePermissionError(
                "Supabase blocked the operation due to RLS/permissions. Verify backend-only SUPABASE_SERVICE_ROLE_KEY is configured in .env."
            ) from exc
        safe_err = sanitize_supabase_error(exc)
        logger.error("Supabase %s error: %s", operation, safe_err)
        raise SupabaseConnectionError(f"Database operation failed ({operation}).") from exc


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


class SupabaseAuthRepository:
    """Persistence adapter for user_profiles, otp_verifications, and user_activities."""

    def __init__(self, client: Optional[Any] = None) -> None:
        self._client = client

    def _sb(self) -> Any:
        return self._client or get_supabase_client()

    def get_user_by_email(self, email: str) -> Optional[dict]:
        resp = _run_query(
            "get_user_by_email",
            lambda: self._sb()
            .table("user_profiles")
            .select("*")
            .eq("email", email)
            .limit(1)
            .execute(),
        )
        rows = resp.data or []
        return rows[0] if rows else None

    def get_user_by_id(self, user_id: str) -> Optional[dict]:
        resp = _run_query(
            "get_user_by_id",
            lambda: self._sb()
            .table("user_profiles")
            .select("*")
            .eq("user_id", user_id)
            .limit(1)
            .execute(),
        )
        rows = resp.data or []
        return rows[0] if rows else None

    def upsert_user(self, record: dict) -> dict:
        payload = {
            "user_id": record["user_id"],
            "full_name": record["full_name"],
            "email": record["email"],
            "password_hash": record["password_hash"],
            "is_verified": bool(record.get("is_verified", False)),
            "created_at": record.get("created_at") or _iso(datetime.now(timezone.utc)),
            "last_login_at": record.get("last_login_at"),
        }
        resp = _run_query(
            "upsert_user",
            lambda: self._sb()
            .table("user_profiles")
            .upsert(payload, on_conflict="user_id")
            .execute(),
        )
        rows = resp.data or []
        return rows[0] if rows else payload

    def get_otp(self, email: str, purpose: str) -> Optional[dict]:
        resp = _run_query(
            "get_otp",
            lambda: self._sb()
            .table("otp_verifications")
            .select("*")
            .eq("email", email)
            .eq("purpose", purpose)
            .limit(1)
            .execute(),
        )
        rows = resp.data or []
        return rows[0] if rows else None

    def upsert_otp(self, record: dict) -> dict:
        payload = {
            "email": record["email"],
            "purpose": record["purpose"],
            "otp_hash": record["otp_hash"],
            "expires_at": record["expires_at"],
            "attempts": int(record.get("attempts", 0)),
            "resend_timestamps": list(record.get("resend_timestamps") or []),
            "last_sent_at": record["last_sent_at"],
        }
        resp = _run_query(
            "upsert_otp",
            lambda: self._sb()
            .table("otp_verifications")
            .upsert(payload, on_conflict="email,purpose")
            .execute(),
        )
        rows = resp.data or []
        return rows[0] if rows else payload

    def delete_otp(self, email: str, purpose: str) -> None:
        _run_query(
            "delete_otp",
            lambda: self._sb()
            .table("otp_verifications")
            .delete()
            .eq("email", email)
            .eq("purpose", purpose)
            .execute(),
        )

    def insert_activity(self, user_id: str, entry: ActivityEntry) -> ActivityEntry:
        payload = {
            "activity_id": entry.activity_id,
            "user_id": user_id,
            "document_id": entry.document_id,
            "document_name": entry.document_name,
            "activity_type": entry.activity_type,
            "detail": entry.detail,
            "created_at": _iso(entry.timestamp),
        }
        _run_query(
            "insert_activity",
            lambda: self._sb().table("user_activities").insert(payload).execute(),
        )
        return entry

    def list_activities(self, user_id: str, limit: int = 20) -> list[ActivityEntry]:
        resp = _run_query(
            "list_activities",
            lambda: self._sb()
            .table("user_activities")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute(),
        )
        items: list[ActivityEntry] = []
        for row in resp.data or []:
            items.append(
                ActivityEntry(
                    activity_id=row["activity_id"],
                    document_id=row["document_id"],
                    document_name=row["document_name"],
                    activity_type=row["activity_type"],
                    detail=row.get("detail") or "",
                    timestamp=row.get("created_at") or datetime.now(timezone.utc),
                )
            )
        return items


class SupabaseDocumentRepository:
    """Persistence adapter for documents, chat_messages, and document_summaries."""

    def __init__(self, client: Optional[Any] = None) -> None:
        self._client = client

    def _sb(self) -> Any:
        return self._client or get_supabase_client()

    def _resolve_nullable_user_id(self, session_id: str) -> Optional[str]:
        if not session_id.startswith("user_"):
            return None
        candidate = session_id[len("user_") :].strip()
        if not candidate:
            return None
        resp = _run_query(
            "resolve_document_user",
            lambda: self._sb()
            .table("user_profiles")
            .select("user_id")
            .eq("user_id", candidate)
            .limit(1)
            .execute(),
        )
        rows = resp.data or []
        return candidate if rows else None

    @staticmethod
    def _row_to_document(row: dict) -> DocumentMetadata:
        return DocumentMetadata.model_validate(
            {
                "document_id": row["document_id"],
                "session_id": row["session_id"],
                "filename": row["filename"],
                "file_size_bytes": row["file_size_bytes"],
                "page_count": row.get("page_count", 0),
                "chunk_count": row.get("chunk_count", 0),
                "status": row.get("status", "pending"),
                "status_message": row.get("status_message", ""),
                "error_detail": row.get("error_detail"),
                "pdf_title": row.get("pdf_title"),
                "pdf_author": row.get("pdf_author"),
                "uploaded_at": row["uploaded_at"],
                "processed_at": row.get("processed_at"),
            }
        )

    def upsert_document(self, metadata: DocumentMetadata) -> DocumentMetadata:
        user_id = self._resolve_nullable_user_id(metadata.session_id)
        payload = {
            "document_id": metadata.document_id,
            "session_id": metadata.session_id,
            "user_id": user_id,
            "filename": metadata.filename,
            "file_size_bytes": metadata.file_size_bytes,
            "page_count": metadata.page_count,
            "chunk_count": metadata.chunk_count,
            "status": metadata.status.value,
            "status_message": metadata.status_message,
            "error_detail": metadata.error_detail,
            "pdf_title": metadata.pdf_title,
            "pdf_author": metadata.pdf_author,
            "uploaded_at": _iso(metadata.uploaded_at),
            "processed_at": _iso(metadata.processed_at),
        }
        resp = _run_query(
            "upsert_document",
            lambda: self._sb()
            .table("documents")
            .upsert(payload, on_conflict="document_id")
            .execute(),
        )
        rows = resp.data or []
        return self._row_to_document(rows[0]) if rows else metadata

    def get_document(self, session_id: str, document_id: str) -> Optional[DocumentMetadata]:
        resp = _run_query(
            "get_document",
            lambda: self._sb()
            .table("documents")
            .select("*")
            .eq("session_id", session_id)
            .eq("document_id", document_id)
            .limit(1)
            .execute(),
        )
        rows = resp.data or []
        return self._row_to_document(rows[0]) if rows else None

    def list_documents(self, session_id: str) -> list[DocumentMetadata]:
        resp = _run_query(
            "list_documents",
            lambda: self._sb()
            .table("documents")
            .select("*")
            .eq("session_id", session_id)
            .order("uploaded_at", desc=True)
            .execute(),
        )
        return [self._row_to_document(row) for row in (resp.data or [])]

    def delete_document(self, session_id: str, document_id: str) -> bool:
        resp = _run_query(
            "delete_document",
            lambda: self._sb()
            .table("documents")
            .delete()
            .eq("session_id", session_id)
            .eq("document_id", document_id)
            .execute(),
        )
        deleted = bool(resp.data)
        if deleted and session_id.startswith("user_"):
            user_id = session_id[len("user_") :].strip()
            if user_id:
                SupabaseQuizRepository(self._sb()).sync_user_learning_analytics(user_id)
        return deleted

    @staticmethod
    def _row_to_chat_message(row: dict) -> ChatMessage:
        sources = [SourceReference.model_validate(s) for s in (row.get("sources") or [])]
        return ChatMessage(
            role=row["role"],
            content=row["content"],
            sources=sources,
            timestamp=row.get("created_at") or datetime.now(timezone.utc),
        )

    def get_chat_history(self, session_id: str, document_id: str) -> list[ChatMessage]:
        resp = _run_query(
            "get_chat_history",
            lambda: self._sb()
            .table("chat_messages")
            .select("*")
            .eq("session_id", session_id)
            .eq("document_id", document_id)
            .order("id", desc=False)
            .execute(),
        )
        return [self._row_to_chat_message(row) for row in (resp.data or [])]

    def append_chat_messages(
        self, session_id: str, document_id: str, messages: list[ChatMessage]
    ) -> list[ChatMessage]:
        user_id = self._resolve_nullable_user_id(session_id)
        rows_to_insert = [
            {
                "document_id": document_id,
                "session_id": session_id,
                "user_id": user_id,
                "role": msg.role,
                "content": msg.content,
                "sources": [s.model_dump(mode="json") for s in msg.sources],
                "created_at": _iso(msg.timestamp),
            }
            for msg in messages
        ]
        if rows_to_insert:
            _run_query(
                "append_chat_messages",
                lambda: self._sb().table("chat_messages").insert(rows_to_insert).execute(),
            )
        return self.get_chat_history(session_id, document_id)

    def clear_chat_history(self, session_id: str, document_id: str) -> None:
        _run_query(
            "clear_chat_history",
            lambda: self._sb()
            .table("chat_messages")
            .delete()
            .eq("session_id", session_id)
            .eq("document_id", document_id)
            .execute(),
        )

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
        user_id = self._resolve_nullable_user_id(session_id)
        row = {
            "document_id": document_id,
            "session_id": session_id,
            "user_id": user_id,
            "summary_type": summary_type,
            "content": content,
            "payload": payload,
            "chunks_processed": chunks_processed,
            "batches_processed": batches_processed,
        }
        resp = _run_query(
            "save_summary",
            lambda: self._sb()
            .table("document_summaries")
            .upsert(row, on_conflict="session_id,document_id,summary_type")
            .execute(),
        )
        rows = resp.data or []
        return rows[0] if rows else row

    def list_summaries(self, session_id: str, document_id: str) -> list[dict]:
        resp = _run_query(
            "list_summaries",
            lambda: self._sb()
            .table("document_summaries")
            .select("*")
            .eq("session_id", session_id)
            .eq("document_id", document_id)
            .order("updated_at", desc=True)
            .execute(),
        )
        return list(resp.data or [])

    def clear_summaries(self, session_id: str, document_id: str) -> None:
        _run_query(
            "clear_summaries",
            lambda: self._sb()
            .table("document_summaries")
            .delete()
            .eq("session_id", session_id)
            .eq("document_id", document_id)
            .execute(),
        )


class SupabaseQuizRepository:
    """Persistence adapter for quizzes, quiz_questions, quiz_attempts, and learning_analytics."""

    def __init__(self, client: Optional[Any] = None) -> None:
        self._client = client

    def _sb(self) -> Any:
        return self._client or get_supabase_client()

    def save_quiz(self, quiz: QuizRecord) -> QuizRecord:
        quiz_row = {
            "quiz_id": quiz.quiz_id,
            "user_id": quiz.user_id,
            "document_id": quiz.document_id,
            "document_name": quiz.document_name,
            "title": quiz.title,
            "mode": quiz.mode.value,
            "difficulty": quiz.difficulty.value,
            "question_format": quiz.question_format.value,
            "selected_topic": quiz.selected_topic,
            "total_questions": quiz.total_questions,
            "status": quiz.status.value,
            "created_at": _iso(quiz.created_at),
            "submitted_at": _iso(quiz.submitted_at),
        }
        _run_query(
            "upsert_quiz",
            lambda: self._sb()
            .table("quizzes")
            .upsert(quiz_row, on_conflict="quiz_id")
            .execute(),
        )

        question_rows = [
            {
                "quiz_id": quiz.quiz_id,
                "question_id": q.question_id,
                "question_order": idx,
                "question_text": q.question_text,
                "question_type": q.question_type.value,
                "options": list(q.options),
                "correct_answer": q.correct_answer,
                "explanation": q.explanation,
                "topic": q.topic,
                "page_number": q.page_number,
            }
            for idx, q in enumerate(quiz.questions)
        ]
        if question_rows:
            _run_query(
                "upsert_quiz_questions",
                lambda: self._sb()
                .table("quiz_questions")
                .upsert(question_rows, on_conflict="quiz_id,question_id")
                .execute(),
            )

        if quiz.status == QuizStatus.SUBMITTED and quiz.submitted_at is not None:
            from backend.services.quiz_evaluator import build_results_from_record

            results = build_results_from_record(quiz)
            attempt_row = {
                "quiz_id": quiz.quiz_id,
                "user_id": quiz.user_id,
                "document_id": quiz.document_id,
                "user_responses": dict(quiz.user_responses),
                "score": results.score,
                "correct_count": results.correct_answers,
                "incorrect_count": results.incorrect_answers,
                "total_questions": results.total_questions,
                "percentage": results.percentage,
                "topic_performance": [tp.model_dump(mode="json") for tp in results.topic_performance],
                "weak_topics": [wt.model_dump(mode="json") for wt in results.weak_topics],
                "submitted_at": _iso(quiz.submitted_at),
            }
            _run_query(
                "upsert_quiz_attempt",
                lambda: self._sb()
                .table("quiz_attempts")
                .upsert(attempt_row, on_conflict="quiz_id")
                .execute(),
            )
            self.sync_user_learning_analytics(quiz.user_id)

        return quiz

    def sync_user_learning_analytics(self, user_id: str) -> None:
        """Recompute and synchronize persisted topic mastery rows for a user."""
        from backend.services.learning_analytics import compute_user_learning_analytics

        all_quizzes = self.list_quizzes(user_id)
        analytics = compute_user_learning_analytics(all_quizzes)
        analytics_rows = [
            {
                "user_id": user_id,
                "topic": item.topic,
                "questions_attempted": item.questions_attempted,
                "correct_answers": item.correct_answers,
                "incorrect_answers": item.incorrect_answers,
                "accuracy_percentage": item.accuracy_percentage,
                "is_weak_topic": item.is_weak_topic,
            }
            for item in analytics.topic_performance
        ]
        if not analytics_rows:
            _run_query(
                "clear_learning_analytics",
                lambda: self._sb()
                .table("learning_analytics")
                .delete()
                .eq("user_id", user_id)
                .execute(),
            )
            return

        _run_query(
            "upsert_learning_analytics",
            lambda: self._sb()
            .table("learning_analytics")
            .upsert(analytics_rows, on_conflict="user_id,topic")
            .execute(),
        )
        active_topics = {row["topic"] for row in analytics_rows}
        existing_resp = _run_query(
            "list_learning_analytics_topics",
            lambda: self._sb()
            .table("learning_analytics")
            .select("topic")
            .eq("user_id", user_id)
            .execute(),
        )
        for existing_row in existing_resp.data or []:
            topic_name = existing_row.get("topic")
            if topic_name and topic_name not in active_topics:
                _run_query(
                    "prune_stale_learning_analytics",
                    lambda t=topic_name: self._sb()
                    .table("learning_analytics")
                    .delete()
                    .eq("user_id", user_id)
                    .eq("topic", t)
                    .execute(),
                )

    @staticmethod
    def _hydrate_quiz(
        quiz_row: dict,
        question_rows: list[dict],
        attempt_row: Optional[dict],
    ) -> QuizRecord:
        questions = [
            QuizQuestionFull.model_validate(
                {
                    "question_id": qr["question_id"],
                    "question_text": qr["question_text"],
                    "question_type": qr["question_type"],
                    "options": qr.get("options") or [],
                    "correct_answer": qr["correct_answer"],
                    "explanation": qr["explanation"],
                    "topic": qr["topic"],
                    "page_number": qr.get("page_number"),
                }
            )
            for qr in sorted(question_rows, key=lambda item: int(item.get("question_order", 0)))
        ]
        attempt = attempt_row or {}
        return QuizRecord.model_validate(
            {
                "quiz_id": quiz_row["quiz_id"],
                "user_id": quiz_row["user_id"],
                "document_id": quiz_row["document_id"],
                "document_name": quiz_row["document_name"],
                "title": quiz_row["title"],
                "mode": quiz_row["mode"],
                "difficulty": quiz_row["difficulty"],
                "question_format": quiz_row["question_format"],
                "selected_topic": quiz_row.get("selected_topic"),
                "questions": questions,
                "user_responses": attempt.get("user_responses") or {},
                "score": attempt.get("score"),
                "correct_count": attempt.get("correct_count"),
                "incorrect_count": attempt.get("incorrect_count"),
                "total_questions": quiz_row["total_questions"],
                "percentage": float(attempt["percentage"]) if attempt.get("percentage") is not None else None,
                "status": quiz_row.get("status", "pending"),
                "created_at": quiz_row["created_at"],
                "submitted_at": attempt.get("submitted_at") or quiz_row.get("submitted_at"),
            }
        )

    def get_quiz(self, user_id: str, quiz_id: str) -> Optional[QuizRecord]:
        quiz_resp = _run_query(
            "get_quiz",
            lambda: self._sb()
            .table("quizzes")
            .select("*")
            .eq("user_id", user_id)
            .eq("quiz_id", quiz_id)
            .limit(1)
            .execute(),
        )
        quiz_rows = quiz_resp.data or []
        if not quiz_rows:
            return None

        q_resp = _run_query(
            "get_quiz_questions",
            lambda: self._sb()
            .table("quiz_questions")
            .select("*")
            .eq("quiz_id", quiz_id)
            .order("question_order", desc=False)
            .execute(),
        )
        a_resp = _run_query(
            "get_quiz_attempt",
            lambda: self._sb()
            .table("quiz_attempts")
            .select("*")
            .eq("user_id", user_id)
            .eq("quiz_id", quiz_id)
            .limit(1)
            .execute(),
        )
        attempts = a_resp.data or []
        return self._hydrate_quiz(
            quiz_rows[0],
            q_resp.data or [],
            attempts[0] if attempts else None,
        )

    def list_quizzes(
        self, user_id: str, document_id: Optional[str] = None
    ) -> list[QuizRecord]:
        def _query():
            q = (
                self._sb()
                .table("quizzes")
                .select("*")
                .eq("user_id", user_id)
                .order("created_at", desc=True)
            )
            if document_id:
                q = q.eq("document_id", document_id)
            return q.execute()

        quiz_resp = _run_query("list_quizzes", _query)
        quiz_rows = quiz_resp.data or []
        if not quiz_rows:
            return []

        quiz_ids = [row["quiz_id"] for row in quiz_rows]
        questions_resp = _run_query(
            "list_quiz_questions",
            lambda: self._sb()
            .table("quiz_questions")
            .select("*")
            .in_("quiz_id", quiz_ids)
            .execute(),
        )
        attempts_resp = _run_query(
            "list_quiz_attempts",
            lambda: self._sb()
            .table("quiz_attempts")
            .select("*")
            .in_("quiz_id", quiz_ids)
            .execute(),
        )

        questions_by_quiz: dict[str, list[dict]] = {}
        for row in questions_resp.data or []:
            questions_by_quiz.setdefault(row["quiz_id"], []).append(row)

        attempt_by_quiz: dict[str, dict] = {
            row["quiz_id"]: row for row in (attempts_resp.data or [])
        }

        return [
            self._hydrate_quiz(
                row,
                questions_by_quiz.get(row["quiz_id"], []),
                attempt_by_quiz.get(row["quiz_id"]),
            )
            for row in quiz_rows
        ]


class SupabaseVectorChunkRepository:
    """Optional persistent vector-chunk backing store for rehydrating ChromaDB on serverless cold starts."""

    _missing_table_logged: bool = False

    def __init__(self, client: Optional[Any] = None) -> None:
        self._client = client

    def _sb(self) -> Any:
        return self._client or get_supabase_client()

    @classmethod
    def _handle_chunk_error(cls, operation: str, exc: Exception) -> None:
        if _is_missing_table_error(exc):
            if not cls._missing_table_logged:
                cls._missing_table_logged = True
                logger.warning(
                    "Supabase table 'document_chunks' is missing during %s. Apply backend/database/migrations/003_persistent_vector_chunks.sql for persistent ChromaDB hydration across serverless restarts.",
                    operation,
                )
            return
        safe_err = sanitize_supabase_error(exc)
        logger.warning("Persistent vector chunk sync skipped (%s): %s", operation, safe_err)

    def _resolve_user_id(self, session_id: str) -> Optional[str]:
        if not session_id.startswith("user_"):
            return None
        candidate = session_id[len("user_") :].strip()
        return candidate or None

    def upsert_document_chunks(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        try:
            sb = self._sb()
            uid = self._resolve_user_id(str(rows[0]["session_id"]))
            payload_rows = [
                {
                    "chunk_id": str(r["chunk_id"]),
                    "session_id": str(r["session_id"]),
                    "document_id": str(r["document_id"]),
                    "user_id": uid,
                    "document_name": str(r["document_name"]),
                    "page_number": int(r["page_number"]),
                    "chunk_index": int(r["chunk_index"]),
                    "text": str(r["text"]),
                    "embedding": list(r["embedding"]),
                }
                for r in rows
            ]
            batch_size = 64
            for i in range(0, len(payload_rows), batch_size):
                sb.table("document_chunks").upsert(
                    payload_rows[i : i + batch_size],
                    on_conflict="chunk_id",
                ).execute()
            return len(payload_rows)
        except Exception as exc:
            self._handle_chunk_error("upsert_document_chunks", exc)
            return 0

    def get_document_chunks(self, session_id: str, document_id: str) -> list[dict]:
        try:
            resp = (
                self._sb()
                .table("document_chunks")
                .select("*")
                .eq("session_id", session_id)
                .eq("document_id", document_id)
                .order("page_number", desc=False)
                .execute()
            )
            rows = list(resp.data or [])
            rows.sort(key=lambda r: (int(r.get("page_number", 0)), int(r.get("chunk_index", 0))))
            return rows
        except Exception as exc:
            self._handle_chunk_error("get_document_chunks", exc)
            return []

    def delete_document_chunks(self, session_id: str, document_id: str) -> None:
        try:
            (
                self._sb()
                .table("document_chunks")
                .delete()
                .eq("session_id", session_id)
                .eq("document_id", document_id)
                .execute()
            )
        except Exception as exc:
            self._handle_chunk_error("delete_document_chunks", exc)
