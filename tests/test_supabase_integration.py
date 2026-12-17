"""Comprehensive tests for Supabase client singleton, FastAPI DI, schema probes, and full relational persistence."""

from copy import deepcopy
from datetime import datetime, timezone
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend.config import get_settings
from backend.database import (
    REQUIRED_TABLES,
    SupabaseConfigurationError,
    check_supabase_connection,
    get_optional_supabase_client,
    get_supabase_client,
    reset_supabase_client,
)
from backend.database.repositories import SupabaseSchemaMissingError
from backend.main import create_app


class _FakeAPIResponse:
    def __init__(self, data, count=None):
        self.data = data
        self.count = count


class _FakeTableQuery:
    """In-memory PostgREST-compatible query builder implementing eq/in_/order/limit/upsert/insert/delete."""

    def __init__(self, db: dict[str, list[dict]], table: str) -> None:
        self._db = db
        self._table = table
        self._op = "select"
        self._payload = None
        self._on_conflict = None
        self._filters: list[tuple[str, str, object]] = []
        self._order_col: str | None = None
        self._order_desc: bool = False
        self._limit: int | None = None
        self._count_mode: str | None = None

    def select(self, *_cols, count: str | None = None):
        self._op = "select"
        self._count_mode = count
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload, on_conflict: str | None = None):
        self._op = "upsert"
        self._payload = payload
        self._on_conflict = on_conflict
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col: str, val: object):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col: str, vals: list):
        self._filters.append(("in", col, list(vals)))
        return self

    def order(self, col: str, desc: bool = False):
        self._order_col = col
        self._order_desc = desc
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        for kind, col, val in self._filters:
            if kind == "eq" and row.get(col) != val:
                return False
            if kind == "in" and row.get(col) not in val:
                return False
        return True

    def _conflict_cols(self) -> list[str]:
        if self._on_conflict:
            return [c.strip() for c in self._on_conflict.split(",") if c.strip()]
        pk_defaults = {
            "user_profiles": ["user_id"],
            "documents": ["document_id"],
            "quizzes": ["quiz_id"],
            "quiz_attempts": ["quiz_id"],
            "user_activities": ["activity_id"],
        }
        return pk_defaults.get(self._table, [])

    def execute(self):
        rows = self._db.setdefault(self._table, [])
        if self._op == "select":
            matched = [deepcopy(r) for r in rows if self._matches(r)]
            if self._order_col:
                matched.sort(key=lambda r: str(r.get(self._order_col) or ""), reverse=self._order_desc)
            total = len(matched)
            if self._limit is not None:
                matched = matched[: self._limit]
            return _FakeAPIResponse(matched, count=total if self._count_mode else None)

        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for item in items:
                row = deepcopy(item)
                if self._table == "chat_messages":
                    row.setdefault("id", len(rows) + 1)
                    row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
                rows.append(row)
                inserted.append(deepcopy(row))
            return _FakeAPIResponse(inserted)

        if self._op == "upsert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            conflict_cols = self._conflict_cols()
            saved = []
            for item in items:
                row = deepcopy(item)
                now_iso = datetime.now(timezone.utc).isoformat()
                row.setdefault("created_at", now_iso)
                row.setdefault("updated_at", now_iso)
                target_idx = None
                if conflict_cols:
                    for idx, existing in enumerate(rows):
                        if all(existing.get(c) == row.get(c) for c in conflict_cols):
                            target_idx = idx
                            break
                if target_idx is not None:
                    rows[target_idx].update(row)
                    saved.append(deepcopy(rows[target_idx]))
                else:
                    rows.append(row)
                    saved.append(deepcopy(row))
            return _FakeAPIResponse(saved)

        if self._op == "delete":
            removed = [deepcopy(r) for r in rows if self._matches(r)]
            self._db[self._table] = [r for r in rows if not self._matches(r)]
            # Emulate ON DELETE CASCADE for documents -> chat_messages/document_summaries/quizzes
            if self._table == "documents":
                doc_ids = {r["document_id"] for r in removed}
                for child in ("chat_messages", "document_summaries", "quizzes", "quiz_attempts"):
                    if child in self._db:
                        self._db[child] = [
                            r for r in self._db[child] if r.get("document_id") not in doc_ids
                        ]
            return _FakeAPIResponse(removed)

        raise AssertionError(f"Unsupported op: {self._op}")


class _FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict]] = {name: [] for name in REQUIRED_TABLES}

    def table(self, name: str) -> _FakeTableQuery:
        return _FakeTableQuery(self.tables, name)


def test_supabase_client_singleton_validation_and_secret_safety(isolated_env, monkeypatch):
    # 1. Missing configuration raises clear error without secrets
    with pytest.raises(SupabaseConfigurationError):
        get_supabase_client()

    # 2. Invalid URL fails validation cleanly
    monkeypatch.setenv("SUPABASE_URL", "not-a-valid-url")
    monkeypatch.setenv("SUPABASE_KEY", "sb_publishable_fake_secret_value")
    get_settings.cache_clear()
    reset_supabase_client()
    with pytest.raises(SupabaseConfigurationError):
        get_supabase_client()

    # 3. Valid configuration reuses a single SDK client across calls
    created_calls = []

    def _fake_create_client(url, key, options=None):
        sentinel = SimpleNamespace(url=url, key=key, options=options)
        created_calls.append(sentinel)
        return sentinel

    monkeypatch.setenv("SUPABASE_URL", "https://demo-proj.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "sb_publishable_secret_token_value")
    get_settings.cache_clear()
    reset_supabase_client()
    monkeypatch.setattr("supabase.create_client", _fake_create_client)

    client1 = get_supabase_client()
    client2 = get_supabase_client()
    assert client1 is client2
    assert len(created_calls) == 1

    # 4. Missing-table error returns helpful schema status and never leaks credentials
    class _MissingTableClient:
        def table(self, _name):
            class _Q:
                def select(self, *_a, **_kw):
                    return self

                def limit(self, _n):
                    return self

                def execute(self):
                    raise RuntimeError(
                        "PGRST205 https://demo-proj.supabase.co sb_publishable_secret_token_value"
                    )

            return _Q()

    monkeypatch.setattr("backend.main.is_supabase_ready", lambda force_refresh=False: False)
    app = create_app()
    app.dependency_overrides[get_optional_supabase_client] = lambda: _MissingTableClient()
    with TestClient(app) as client:
        resp = client.get("/api/health/supabase")
    assert resp.status_code == 200
    body = resp.json()
    assert body["configured"] is True
    assert body["schema_ready"] is False
    assert set(body["missing_tables"]) == set(REQUIRED_TABLES)
    assert "sb_publishable_secret_token_value" not in json.dumps(body)
    assert "demo-proj.supabase.co" not in json.dumps(body)

    # 5. RLS/permission-denied (42501) surfaces rls_blocked=True cleanly without exposing credentials
    class _RLSBlockedClient:
        def table(self, _name):
            class _Q:
                def select(self, *_a, **_kw):
                    return self

                def limit(self, _n):
                    return self

                def execute(self):
                    raise RuntimeError("42501 permission denied for table user_profiles")

            return _Q()

    app.dependency_overrides[get_optional_supabase_client] = lambda: _RLSBlockedClient()
    with TestClient(app) as client:
        rls_resp = client.get("/api/health/supabase")
    assert rls_resp.status_code == 200
    rls_body = rls_resp.json()
    assert rls_body["schema_ready"] is True
    assert rls_body["rls_blocked"] is True
    assert rls_body["service_role_configured"] is False

    # 6. SUPABASE_SERVICE_ROLE_KEY takes precedence over publishable key on backend
    created_calls.clear()
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_backend_only_key")
    get_settings.cache_clear()
    reset_supabase_client()
    elevated_client = get_supabase_client()
    assert elevated_client.key == "sb_secret_backend_only_key"


def test_full_end_to_end_supabase_persistence_across_auth_docs_chat_summary_and_quiz(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    fake_sb = _FakeSupabaseClient()
    sent_otps: list[tuple[str, str]] = []

    monkeypatch.setenv("SUPABASE_URL", "https://pagewise-test.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "sb_publishable_test_key")
    get_settings.cache_clear()
    reset_supabase_client()

    monkeypatch.setattr("backend.database.supabase_client.get_supabase_client", lambda: fake_sb)
    monkeypatch.setattr("backend.database.repositories.get_supabase_client", lambda: fake_sb)
    monkeypatch.setattr("backend.database.supabase_client.is_supabase_ready", lambda force_refresh=False: True)
    monkeypatch.setattr("backend.routes.health.is_supabase_ready", lambda force_refresh=False: True)
    monkeypatch.setattr("backend.routes.health.get_optional_supabase_client", lambda: fake_sb)
    monkeypatch.setattr("backend.main.is_supabase_ready", lambda force_refresh=False: True)

    monkeypatch.setattr(
        "backend.routes.auth.send_otp_email",
        lambda recipient, otp_code, purpose="register": sent_otps.append((recipient, otp_code)) or "test",
    )

    class _FakeLLM:
        def invoke(self, messages):
            text = "\n".join(str(m.content) for m in messages).lower()
            if "important_topics" in text or "extract structured learning insights" in text:
                return SimpleNamespace(
                    content=json.dumps(
                        {
                            "important_topics": ["RAG"],
                            "key_concepts": [{"term": "RAG", "definition": "Retrieval + LLM", "pages": [1]}],
                            "important_terminology": [{"term": "ChromaDB", "definition": "Vector DB", "pages": [2]}],
                            "main_takeaways": ["RAG reduces hallucinations."],
                        }
                    )
                )
            if "generate quiz questions" in text or "requested questions" in text:
                return SimpleNamespace(
                    content=json.dumps(
                        {
                            "insufficient_content": False,
                            "questions": [
                                {
                                    "question_text": f"Question {i + 1}: What does RAG combine with LLMs?",
                                    "question_type": "mcq",
                                    "options": ["Dense retrieval", "Video", "Audio", "CSS"],
                                    "correct_answer": "Dense retrieval",
                                    "explanation": "Supported on Page 1.",
                                    "topic": "RAG Basics",
                                    "page_number": 1,
                                }
                                for i in range(5)
                            ],
                        }
                    )
                )
            return SimpleNamespace(content="RAG combines dense retrieval with LLMs [Page 1].")

    monkeypatch.setattr("backend.services.rag_pipeline.get_chat_llm", lambda temperature=None: _FakeLLM())
    monkeypatch.setattr("backend.services.summarizer.get_chat_llm", lambda temperature=None: _FakeLLM())
    monkeypatch.setattr("backend.services.quiz_generator.get_chat_llm", lambda temperature=None: _FakeLLM())

    status_probe = check_supabase_connection(fake_sb)
    assert status_probe.connected is True and status_probe.schema_ready is True

    app = create_app()
    with TestClient(app) as client:
        # 1. Health reflects active Supabase cleanly
        health = client.get("/api/health").json()
        assert health["supabase_configured"] is True
        assert health["supabase_schema_ready"] is True

        # 2. Register & Verify OTP -> persisted in user_profiles + otp_verifications
        reg = client.post(
            "/api/auth/register",
            json={
                "full_name": "Vedika Dubey",
                "email": "vedika@example.edu",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
        assert reg.status_code == 201
        assert len(fake_sb.tables["user_profiles"]) == 1
        assert fake_sb.tables["user_profiles"][0]["is_verified"] is False
        assert len(fake_sb.tables["otp_verifications"]) == 1

        ver = client.post(
            "/api/auth/verify-otp",
            json={"email": "vedika@example.edu", "otp": sent_otps[-1][1]},
        )
        assert ver.status_code == 200
        assert fake_sb.tables["user_profiles"][0]["is_verified"] is True
        assert len(fake_sb.tables["otp_verifications"]) == 0

        # 3. Upload PDF in Dashboard -> persisted in documents & user_activities; chunks indexed in ChromaDB
        up = client.post(
            "/api/dashboard/documents/upload?process_async=false",
            files={"file": ("guide.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201
        doc_id = up.json()["document_id"]
        assert len(fake_sb.tables["documents"]) == 1
        assert fake_sb.tables["documents"][0]["status"] == "indexed"
        assert fake_sb.tables["documents"][0]["user_id"] == fake_sb.tables["user_profiles"][0]["user_id"]

        # 4. Dashboard Chat -> grounded ChromaDB retrieval + messages stored in chat_messages
        chat = client.post(
            "/api/dashboard/chat",
            json={"document_id": doc_id, "question": "What is RAG?"},
        )
        assert chat.status_code == 200
        assert len(fake_sb.tables["chat_messages"]) == 2
        assert fake_sb.tables["chat_messages"][0]["role"] == "user"
        assert fake_sb.tables["chat_messages"][1]["role"] == "assistant"

        # 5. Summary & Key Concepts -> persisted in document_summaries
        summ = client.post(
            "/api/dashboard/summary",
            json={"document_id": doc_id, "summary_type": "short"},
        )
        assert summ.status_code == 200
        conc = client.post(
            "/api/dashboard/concepts",
            json={"document_id": doc_id},
        )
        assert conc.status_code == 200
        assert len(fake_sb.tables["document_summaries"]) == 2

        # 6. Quiz Generate & Submit -> persisted in quizzes, quiz_questions, quiz_attempts, learning_analytics
        q_gen = client.post(
            "/api/quiz/generate",
            json={"document_id": doc_id, "mode": "quick", "difficulty": "medium", "question_format": "mcq"},
        )
        assert q_gen.status_code == 201
        quiz = q_gen.json()
        assert len(fake_sb.tables["quizzes"]) == 1
        assert len(fake_sb.tables["quiz_questions"]) == 5

        answers = {q["question_id"]: "Dense retrieval" for q in quiz["questions"]}
        q_sub = client.post(f"/api/quiz/{quiz['quiz_id']}/submit", json={"answers": answers})
        assert q_sub.status_code == 200
        assert len(fake_sb.tables["quiz_attempts"]) == 1
        assert fake_sb.tables["quiz_attempts"][0]["score"] == 5
        assert len(fake_sb.tables["learning_analytics"]) == 1
        assert fake_sb.tables["learning_analytics"][0]["accuracy_percentage"] == 100.0

        # 7. Dashboard Overview & Analytics read cleanly from Supabase tables
        ov = client.get("/api/dashboard/overview").json()
        assert ov["stats"]["documents_count"] == 1
        assert ov["stats"]["summaries_generated"] == 1
        assert ov["stats"]["questions_asked"] == 1
        assert ov["stats"]["concepts_extracted"] == 1
        assert len(fake_sb.tables["user_activities"]) >= 6
        assert len(ov["recent_activity"]) == 4

        an = client.get("/api/quiz/analytics").json()
        assert an["total_quizzes_taken"] == 1
        assert an["overall_accuracy_percentage"] == 100.0

        # 8. Cross-user isolation: unauthenticated, X-Session-ID spoofing, and User B cannot access User A's records
        alpha_uid = fake_sb.tables["user_profiles"][0]["user_id"]
        with TestClient(app) as anon_client:
            assert anon_client.get("/api/dashboard/overview").status_code == 401
            assert anon_client.get(f"/api/quiz/{quiz['quiz_id']}").status_code == 401
            assert anon_client.get("/api/documents", headers={"X-Session-ID": f"user_{alpha_uid}"}).status_code == 401

        with TestClient(app) as client_b:
            client_b.post(
                "/api/auth/register",
                json={
                    "full_name": "Student Beta",
                    "email": "beta@example.edu",
                    "password": "StrongPassword123!",
                    "confirm_password": "StrongPassword123!",
                },
            )
            client_b.post(
                "/api/auth/verify-otp",
                json={"email": "beta@example.edu", "otp": sent_otps[-1][1]},
            )
            assert client_b.get("/api/dashboard/overview").json()["stats"]["documents_count"] == 0
            assert client_b.get(f"/api/dashboard/chat/{doc_id}/history").status_code == 404
            assert client_b.get(f"/api/quiz/{quiz['quiz_id']}").status_code == 404
            assert client_b.delete(f"/api/dashboard/documents/{doc_id}").status_code == 404
            assert client_b.get("/api/documents", headers={"X-Session-ID": f"user_{alpha_uid}"}).status_code == 403

        # 9. Delete Document cascades DB rows, syncs learning_analytics, and clears ChromaDB chunks
        del_resp = client.delete(f"/api/dashboard/documents/{doc_id}")
        assert del_resp.status_code == 200
        assert fake_sb.tables["documents"] == []
        assert fake_sb.tables["chat_messages"] == []
        assert fake_sb.tables["document_summaries"] == []
        assert fake_sb.tables["learning_analytics"] == []

        # Verify Supabase mode did not write users, OTPs, or quizzes to local JSON fallback
        data_dir = isolated_env["data_dir"]
        assert not (data_dir / "auth" / "users.json").exists()
        assert not (data_dir / "auth" / "otps.json").exists()
        assert list((data_dir / "sessions").glob("*/store.json")) == []
        assert list((data_dir / "quizzes").glob("*/quizzes.json")) == []


def test_configured_supabase_rls_block_returns_503_and_never_falls_back_to_local_json(
    isolated_env, caplog, monkeypatch
):
    from backend.database.supabase_client import SupabaseConnectionError
    from backend.services.auth_store import get_auth_store
    from backend.services.quiz_store import get_quiz_store
    from backend.services.session_store import get_session_store

    monkeypatch.setenv("SUPABASE_URL", "https://rls-locked.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "sb_publishable_public_only_key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    get_settings.cache_clear()
    reset_supabase_client()

    class _RLSBlockedClient:
        def table(self, _name):
            class _Q:
                def select(self, *_a, **_kw):
                    return self

                def limit(self, _n):
                    return self

                def execute(self):
                    raise RuntimeError(
                        "42501 permission denied https://rls-locked.supabase.co sb_publishable_public_only_key"
                    )

            return _Q()

    monkeypatch.setattr(
        "backend.database.supabase_client.get_supabase_client",
        lambda: _RLSBlockedClient(),
    )

    data_dir = isolated_env["data_dir"]
    app = create_app()
    with caplog.at_level("ERROR", logger="pagewise"), TestClient(app) as client:
        # 1. Health endpoint still exposes clear non-secret diagnostic
        sb_health = client.get("/api/health/supabase").json()
        assert sb_health["rls_blocked"] is True
        assert sb_health["service_role_configured"] is False

        # 2. Auth register & resend-otp return 503 instead of silently saving to local JSON
        reg = client.post(
            "/api/auth/register",
            json={
                "full_name": "Blocked User",
                "email": "blocked@example.edu",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
        assert reg.status_code == 503
        assert "RLS" in reg.json()["detail"] or "SUPABASE_SERVICE_ROLE_KEY" in reg.json()["detail"]

        resend = client.post(
            "/api/auth/resend-otp",
            json={"email": "blocked@example.edu", "purpose": "register"},
        )
        assert resend.status_code == 503

        # 3. Document & session-backed routes fail closed with 503
        docs_resp = client.get("/api/documents", headers={"X-Session-ID": "sess_rls_test"})
        assert docs_resp.status_code == 503

    # 4. Direct store calls for AuthStore, SessionStore, QuizStore also fail closed with SupabaseConnectionError
    with pytest.raises(SupabaseConnectionError):
        get_auth_store().get_user_by_id("user123")
    with pytest.raises(SupabaseConnectionError):
        get_session_store().list_documents("sess_rls_test")
    with pytest.raises(SupabaseConnectionError):
        get_quiz_store().list_quizzes("user123")

    # 5. Confirm NO silent JSON files were created on disk and NO secrets appear in logs
    assert not (data_dir / "auth" / "users.json").exists()
    assert not (data_dir / "auth" / "otps.json").exists()
    assert list((data_dir / "sessions").glob("*/store.json")) == []
    assert list((data_dir / "quizzes").glob("*/quizzes.json")) == []
    assert "sb_publishable_public_only_key" not in caplog.text
    assert "rls-locked.supabase.co" not in caplog.text


def test_local_fallback_only_used_when_supabase_unconfigured(isolated_env, monkeypatch):
    from backend.services.auth_store import get_auth_store
    from backend.services.session_store import get_session_store

    monkeypatch.setattr(
        "backend.routes.auth.send_otp_email",
        lambda recipient, otp_code, purpose="register": "dev",
    )

    app = create_app()
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "full_name": "Local Dev Student",
                "email": "localdev@example.edu",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
        assert reg.status_code == 201

    assert get_auth_store()._repo() is None
    assert get_session_store()._repo() is None
    data_dir = isolated_env["data_dir"]
    assert (data_dir / "auth" / "users.json").exists()
    assert (data_dir / "auth" / "otps.json").exists()
