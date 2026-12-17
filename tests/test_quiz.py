"""Tests for PDF-based Quiz Generation, Evaluation, Learning Analytics, and User Isolation."""

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pymupdf

from backend.config import get_settings
from backend.main import create_app
from backend.services.llm_client import LLMInvocationError
from backend.services.quiz_generator import QuizGeneratorService


class _FakeQuizLLM:
    """Deterministic test double for ChatGroq returning PDF-grounded quiz JSON."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[list[str]] = []

    def invoke(self, messages):
        contents = [str(m.content) for m in messages]
        self.calls.append(contents)
        return SimpleNamespace(content=self._handler(len(self.calls), contents))


def _register_and_login(client: TestClient, captured_otps: list, name: str, email: str):
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": name,
            "email": email,
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    otp = captured_otps[-1][1]
    ver = client.post("/api/auth/verify-otp", json={"email": email, "otp": otp})
    assert ver.status_code == 200


def _make_tiny_pdf() -> bytes:
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Short title page only.", fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def test_quiz_endpoints_require_authentication(isolated_env):
    app = create_app()
    with TestClient(app) as client:
        assert client.post("/api/quiz/generate", json={"document_id": "abc"}).status_code == 401
        assert client.get("/api/quiz/quiz_12345678").status_code == 401
        assert client.post("/api/quiz/quiz_12345678/submit", json={"answers": {"q1": "A"}}).status_code == 401
        assert client.get("/api/quiz/quiz_12345678/results").status_code == 401
        assert client.get("/api/quiz/analytics").status_code == 401
        assert client.get("/api/quiz/topics/doc123").status_code == 401


def test_full_quiz_lifecycle_mcq_tf_analytics_and_isolation(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    sent_otps = []
    monkeypatch.setattr(
        "backend.routes.auth.send_otp_email",
        lambda recipient, otp_code, purpose="register": sent_otps.append((recipient, otp_code)) or "test",
    )

    def _quiz_handler(_call_idx: int, contents: list[str]) -> str:
        joined = "\n".join(contents)
        if "identify the main topics" in joined.lower():
            return json.dumps(
                {
                    "topics": [
                        "Retrieval-Augmented Generation",
                        "Chunking and Embeddings",
                        "Map-Reduce Summarization",
                    ]
                }
            )
        if "requested questions: 10" in joined.lower():
            qs = []
            for i in range(10):
                qs.append(
                    {
                        "question_text": f"Practice question {i + 1} grounded in RAG guide?",
                        "question_type": "mcq",
                        "options": ["Option A", "Option B", "Option C", "Option D"],
                        "correct_answer": "Option A",
                        "explanation": "Supported by the uploaded PDF guide.",
                        "topic": "Retrieval-Augmented Generation" if i < 5 else "Chunking and Embeddings",
                        "page_number": (i % 3) + 1,
                    }
                )
            return json.dumps({"insufficient_content": False, "questions": qs})

        # 5-question mixed MCQ + True/False across 3 topics
        return json.dumps(
            {
                "insufficient_content": False,
                "questions": [
                    {
                        "question_text": "What does RAG combine with large language models?",
                        "question_type": "mcq",
                        "options": [
                            "Dense vector retrieval",
                            "Image compression",
                            "Audio synthesis",
                            "Compiler optimization",
                        ],
                        "correct_answer": "Dense vector retrieval",
                        "explanation": "Page 1 states RAG combines dense vector retrieval with LLMs.",
                        "topic": "Retrieval-Augmented Generation",
                        "page_number": 1,
                    },
                    {
                        "question_text": "Grounded generation cites explicit source pages.",
                        "question_type": "true_false",
                        "options": ["True", "False"],
                        "correct_answer": "True",
                        "explanation": "Page 1 defines Grounded Generation with explicit page citations.",
                        "topic": "Retrieval-Augmented Generation",
                        "page_number": 1,
                    },
                    {
                        "question_text": "Which embedding model is described on Page 2?",
                        "question_type": "mcq",
                        "options": ["all-MiniLM-L6-v2", "ResNet-50", "Whisper-v3", "YOLOv8"],
                        "correct_answer": "all-MiniLM-L6-v2",
                        "explanation": "Page 2 names all-MiniLM-L6-v2 for 384-dim embeddings.",
                        "topic": "Chunking and Embeddings",
                        "page_number": 2,
                    },
                    {
                        "question_text": "ChromaDB stores chunk embeddings without page metadata.",
                        "question_type": "true_false",
                        "options": ["True", "False"],
                        "correct_answer": "False",
                        "explanation": "Page 2 explains ChromaDB stores document_name, page_number, and chunk_id.",
                        "topic": "Chunking and Embeddings",
                        "page_number": 2,
                    },
                    {
                        "question_text": "Why is batch map-reduce used for long documents?",
                        "question_type": "mcq",
                        "options": [
                            "To process chunks in batches and merge intermediate summaries",
                            "To delete pages automatically",
                            "To bypass PDF text extraction",
                            "To disable session isolation",
                        ],
                        "correct_answer": "To process chunks in batches and merge intermediate summaries",
                        "explanation": "Page 3 describes batch map-reduce summarization.",
                        "topic": "Map-Reduce Summarization",
                        "page_number": 3,
                    },
                ],
            }
        )

    fake_llm = _FakeQuizLLM(_quiz_handler)
    monkeypatch.setattr(
        "backend.routes.quiz.get_quiz_generator",
        lambda: QuizGeneratorService(llm=fake_llm),
    )

    app = create_app()

    with TestClient(app) as client_a:
        _register_and_login(client_a, sent_otps, "User Alpha", "alpha@example.edu")
        up = client_a.post(
            "/api/dashboard/documents/upload?process_async=false",
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201
        doc_id = up.json()["document_id"]

        # 1. Extract topics from PDF
        topics_resp = client_a.get(f"/api/quiz/topics/{doc_id}")
        assert topics_resp.status_code == 200
        assert "Retrieval-Augmented Generation" in topics_resp.json()["topics"]

        # 2. Generate Quick Quiz (5 questions, mixed)
        gen = client_a.post(
            "/api/quiz/generate",
            json={
                "document_id": doc_id,
                "mode": "quick",
                "difficulty": "medium",
                "question_format": "mixed",
            },
        )
        assert gen.status_code == 201, gen.text
        quiz = gen.json()
        quiz_id = quiz["quiz_id"]
        assert quiz["total_questions"] == 5
        assert quiz["status"] == "pending"
        # Ensure correct_answer and explanation are NOT exposed before submission
        for q in quiz["questions"]:
            assert "correct_answer" not in q
            assert "explanation" not in q

        # Fetch endpoint also hides answer key
        fetched = client_a.get(f"/api/quiz/{quiz_id}")
        assert fetched.status_code == 200
        assert all("correct_answer" not in q for q in fetched.json()["questions"])

        # Results before submission -> 409 Conflict
        assert client_a.get(f"/api/quiz/{quiz_id}/results").status_code == 409

        # Empty submission -> 422 (min_length=1) or 400
        empty_sub = client_a.post(f"/api/quiz/{quiz_id}/submit", json={"answers": {}})
        assert empty_sub.status_code in (400, 422)

        # Partial submission -> 400
        first_qid = quiz["questions"][0]["question_id"]
        partial_sub = client_a.post(
            f"/api/quiz/{quiz_id}/submit",
            json={"answers": {first_qid: "Dense vector retrieval"}},
        )
        assert partial_sub.status_code == 400

        # Full valid submission: 3 correct, 2 incorrect -> Topic A 100%, Topic B 50%, Topic C 0%
        qs = quiz["questions"]
        answers = {
            qs[0]["question_id"]: "Dense vector retrieval",  # correct (RAG)
            qs[1]["question_id"]: "True",                    # correct (RAG)
            qs[2]["question_id"]: "all-MiniLM-L6-v2",        # correct (Chunking)
            qs[3]["question_id"]: "True",                    # wrong (Chunking, correct=False)
            qs[4]["question_id"]: "To delete pages automatically",  # wrong (Map-Reduce)
        }
        sub = client_a.post(f"/api/quiz/{quiz_id}/submit", json={"answers": answers})
        assert sub.status_code == 200, sub.text
        res = sub.json()
        assert res["score"] == 3
        assert res["correct_answers"] == 3
        assert res["incorrect_answers"] == 2
        assert res["percentage"] == 60.0
        assert len(res["question_reviews"]) == 5
        assert all(r["correct_answer"] and r["explanation"] for r in res["question_reviews"])

        # Verify topic-wise performance & weak topics
        perf_map = {t["topic"]: t for t in res["topic_performance"]}
        assert perf_map["Retrieval-Augmented Generation"]["accuracy_percentage"] == 100.0
        assert perf_map["Chunking and Embeddings"]["accuracy_percentage"] == 50.0
        assert perf_map["Map-Reduce Summarization"]["accuracy_percentage"] == 0.0
        weak_names = [w["topic"] for w in res["weak_topics"]]
        assert "Map-Reduce Summarization" in weak_names
        assert "Chunking and Embeddings" in weak_names
        assert "Retrieval-Augmented Generation" not in weak_names

        # Duplicate submission -> 409 Conflict
        dup = client_a.post(f"/api/quiz/{quiz_id}/submit", json={"answers": answers})
        assert dup.status_code == 409

        # GET results after submission succeeds
        assert client_a.get(f"/api/quiz/{quiz_id}/results").status_code == 200

        # Cumulative analytics endpoint
        analytics = client_a.get("/api/quiz/analytics")
        assert analytics.status_code == 200
        an_data = analytics.json()
        assert an_data["total_quizzes_taken"] == 1
        assert an_data["total_questions_answered"] == 5
        assert an_data["overall_accuracy_percentage"] == 60.0

        # Practice test (10 questions)
        prac = client_a.post(
            "/api/quiz/generate",
            json={
                "document_id": doc_id,
                "mode": "practice",
                "difficulty": "hard",
                "question_format": "mcq",
                "question_count": 10,
            },
        )
        assert prac.status_code == 201
        assert prac.json()["total_questions"] == 10

        # Topic-Wise quiz with unrelated topic -> 422 InsufficientContentError
        bad_topic = client_a.post(
            "/api/quiz/generate",
            json={
                "document_id": doc_id,
                "mode": "topic_wise",
                "selected_topic": "Quantum Astrophysics",
            },
        )
        assert bad_topic.status_code == 422

        # Invalid quiz ID format -> 400; nonexistent valid ID -> 404
        assert client_a.get("/api/quiz/bad!id").status_code == 400
        assert client_a.get("/api/quiz/quiz_missing999").status_code == 404

    # User B isolation check
    with TestClient(app) as client_b:
        _register_and_login(client_b, sent_otps, "User Beta", "beta@example.edu")
        assert client_b.get(f"/api/quiz/{quiz_id}").status_code == 404
        assert client_b.get(f"/api/quiz/{quiz_id}/results").status_code == 404
        assert (
            client_b.post(
                "/api/quiz/generate",
                json={"document_id": doc_id, "mode": "quick"},
            ).status_code
            == 404
        )
        assert client_b.get("/api/quiz/analytics").json()["total_quizzes_taken"] == 0


def test_quiz_error_handling_insufficient_pdf_rate_limit_and_missing_key(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    monkeypatch.setenv("LLM_RETRY_BASE_DELAY_SECONDS", "0.01")
    get_settings.cache_clear()
    sent_otps = []
    monkeypatch.setattr(
        "backend.routes.auth.send_otp_email",
        lambda recipient, otp_code, purpose="register": sent_otps.append((recipient, otp_code)) or "test",
    )

    app = create_app()
    with TestClient(app) as client:
        _register_and_login(client, sent_otps, "User Gamma", "gamma@example.edu")

        # 1. Tiny PDF -> 422 insufficient content
        tiny_up = client.post(
            "/api/dashboard/documents/upload?process_async=false",
            files={"file": ("tiny.pdf", _make_tiny_pdf(), "application/pdf")},
        )
        tiny_doc_id = tiny_up.json()["document_id"]
        tiny_quiz = client.post(
            "/api/quiz/generate",
            json={"document_id": tiny_doc_id, "mode": "quick"},
        )
        assert tiny_quiz.status_code == 422

        # 2. Groq 429 rate limit -> 429 Too Many Requests
        full_up = client.post(
            "/api/dashboard/documents/upload?process_async=false",
            files={"file": ("rag.pdf", sample_pdf_bytes, "application/pdf")},
        )
        full_doc_id = full_up.json()["document_id"]

        class _RateLimitLLM:
            def invoke(self, _msgs):
                raise LLMInvocationError("Groq LLM request failed: Error code: 429 rate limit exceeded")

        monkeypatch.setattr(
            "backend.routes.quiz.get_quiz_generator",
            lambda: QuizGeneratorService(llm=_RateLimitLLM()),
        )
        rl_resp = client.post(
            "/api/quiz/generate",
            json={"document_id": full_doc_id, "mode": "quick"},
        )
        assert rl_resp.status_code == 429

        # 3. Missing Groq API key -> 503 Service Unavailable
        monkeypatch.setattr("backend.routes.quiz.get_quiz_generator", QuizGeneratorService)
        monkeypatch.setenv("GROQ_API_KEY", "")
        get_settings.cache_clear()
        no_key_resp = client.post(
            "/api/quiz/generate",
            json={"document_id": full_doc_id, "mode": "quick"},
        )
        assert no_key_resp.status_code == 503

        # 4. Concurrent duplicate quiz generation -> 409 Conflict
        import threading

        started = threading.Event()
        release = threading.Event()

        class _SlowQuizLLM:
            def invoke(self, _msgs):
                started.set()
                release.wait(timeout=5)
                raise LLMInvocationError("Error code: 429 daily quota requests per day (RPD)")

        monkeypatch.setenv("GROQ_API_KEY", "test_groq_key_placeholder")
        get_settings.cache_clear()
        monkeypatch.setattr(
            "backend.routes.quiz.get_quiz_generator",
            lambda: QuizGeneratorService(llm=_SlowQuizLLM()),
        )
        first_res: dict[str, int] = {}

        def _run_first():
            r = client.post(
                "/api/quiz/generate",
                json={"document_id": full_doc_id, "mode": "quick"},
            )
            first_res["status"] = r.status_code

        t = threading.Thread(target=_run_first)
        t.start()
        assert started.wait(timeout=3)

        dup_resp = client.post(
            "/api/quiz/generate",
            json={"document_id": full_doc_id, "mode": "quick"},
        )
        assert dup_resp.status_code == 409
        release.set()
        t.join(timeout=5)
        assert first_res["status"] == 429
