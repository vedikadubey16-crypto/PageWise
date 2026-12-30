"""Tests for authentication, scrypt password storage, OTP verification, rate limiting, and dashboard protection."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import create_app


def test_unauthenticated_dashboard_redirects_and_api_blocks(isolated_env):
    app = create_app()
    with TestClient(app) as client:
        dash = client.get("/dashboard", follow_redirects=False)
        assert dash.status_code == 303
        assert dash.headers["location"] == "/login"

        assert client.get("/login").status_code == 200
        assert client.get("/verify-otp").status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/dashboard/overview").status_code == 401

        home = client.get("/")
        assert home.status_code == 200
        assert "/landing/assets/pagewise-landing.js" in home.text
        landing_bundle = client.get("/landing/assets/pagewise-landing.js")
        assert landing_bundle.status_code == 200
        assert "/login" in landing_bundle.text


def test_register_otp_rate_limit_login_and_dashboard_isolation(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    sent_otps: list[tuple[str, str, str]] = []

    def _capture_email(recipient: str, otp_code: str, purpose: str = "register") -> str:
        sent_otps.append((recipient, otp_code, purpose))
        return "captured_test"

    monkeypatch.setattr("backend.routes.auth.send_otp_email", _capture_email)

    app = create_app()
    data_dir: Path = isolated_env["data_dir"]

    with TestClient(app) as client:
        # 1. Register user A
        reg = client.post(
            "/api/auth/register",
            json={
                "full_name": "Alex Rivera",
                "email": "alex@example.edu",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
        assert reg.status_code == 201, reg.text
        assert reg.json()["requires_otp"] is True
        assert len(sent_otps) == 1
        otp_code = sent_otps[-1][1]
        assert len(otp_code) == 6 and otp_code.isdigit()

        # Verify plaintext password and plaintext OTP are NEVER stored on disk
        users_raw = json.loads((data_dir / "auth" / "users.json").read_text(encoding="utf-8"))
        stored_user = users_raw["alex@example.edu"]
        assert stored_user["password_hash"].startswith("scrypt$")
        assert "StrongPassword123!" not in json.dumps(users_raw)

        otps_raw = json.loads((data_dir / "auth" / "otps.json").read_text(encoding="utf-8"))
        assert otp_code not in json.dumps(otps_raw)

        # 2. Resend immediately triggers 429 cooldown rate limit
        too_soon = client.post(
            "/api/auth/resend-otp",
            json={"email": "alex@example.edu", "purpose": "register"},
        )
        assert too_soon.status_code == 429
        assert "Retry-After" in too_soon.headers

        # 3. Wrong OTP is rejected
        bad_otp = client.post(
            "/api/auth/verify-otp",
            json={"email": "alex@example.edu", "otp": "000000" if otp_code != "000000" else "999999"},
        )
        assert bad_otp.status_code == 400
        assert "attempt(s) remaining" in bad_otp.json()["detail"]

        # 4. Login before verification still requires OTP & grants no session
        unverified_login = client.post(
            "/api/auth/login",
            json={"email": "alex@example.edu", "password": "StrongPassword123!"},
        )
        assert unverified_login.status_code == 200
        assert unverified_login.json()["requires_otp"] is True
        assert unverified_login.json()["authenticated"] is False
        fresh_otp = sent_otps[-1][1]

        # 5. Verify with real OTP -> sets HttpOnly cookie and grants /dashboard access
        verified = client.post(
            "/api/auth/verify-otp",
            json={"email": "alex@example.edu", "otp": fresh_otp, "remember_me": True},
        )
        assert verified.status_code == 200, verified.text
        assert verified.json()["authenticated"] is True
        assert client.get("/dashboard", follow_redirects=False).status_code == 200

        # 6. Dashboard overview shows real empty stats before upload
        ov1 = client.get("/api/dashboard/overview").json()
        assert ov1["user"]["email"] == "alex@example.edu"
        assert ov1["stats"]["documents_count"] == 0
        assert ov1["recent_activity"] == []

        # 7. Upload PDF in authenticated dashboard
        up = client.post(
            "/api/dashboard/documents/upload?process_async=false",
            files={"file": ("rag_notes.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["document_id"]
        assert up.json()["status"] == "indexed"

        # Retry endpoint safely re-indexes without duplicating chunks
        retry_up = client.post(
            f"/api/dashboard/documents/{doc_id}/retry?process_async=false",
        )
        assert retry_up.status_code == 200, retry_up.text
        assert retry_up.json()["status"] == "indexed"

        ov2 = client.get("/api/dashboard/overview").json()
        assert ov2["stats"]["documents_count"] == 1
        assert ov2["stats"]["total_pages"] == 3
        assert ov2["recent_activity"][0]["activity_type"] == "Uploaded PDF"

        # 8. Logout destroys session and blocks dashboard again
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/dashboard", follow_redirects=False).status_code == 303

        # 9. Verify second user cannot see user A's PDF
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Sam Lee",
                "email": "sam@example.edu",
                "password": "AnotherPassword99!",
                "confirm_password": "AnotherPassword99!",
            },
        )
        sam_otp = sent_otps[-1][1]
        client.post("/api/auth/verify-otp", json={"email": "sam@example.edu", "otp": sam_otp})
        sam_ov = client.get("/api/dashboard/overview").json()
        assert sam_ov["stats"]["documents_count"] == 0
        assert client.delete(f"/api/dashboard/documents/{doc_id}").status_code == 404


def test_dashboard_ui_removed_key_concepts_and_reopens_learning_activities(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    from types import SimpleNamespace
    from backend.config import PROJECT_ROOT
    from backend.services.quiz_generator import QuizGeneratorService
    from backend.services.rag_pipeline import RAGPipeline
    from backend.services.summarizer import SummarizerService

    dash_html = (PROJECT_ROOT / "app_ui" / "dashboard.html").read_text(encoding="utf-8")
    dash_js = (PROJECT_ROOT / "app_ui" / "assets" / "js" / "dashboard.js").read_text(encoding="utf-8")
    dash_css = (PROJECT_ROOT / "app_ui" / "assets" / "css" / "dashboard.css").read_text(encoding="utf-8")
    login_html = (PROJECT_ROOT / "app_ui" / "login.html").read_text(encoding="utf-8")

    # 1. Verify Key Concepts is completely removed from student-facing Dashboard & Login UI assets
    assert "Key Concepts" not in dash_html
    assert "key concepts" not in login_html.lower()
    assert 'data-dash-view="concepts"' not in dash_html
    assert 'data-view-panel="concepts"' not in dash_html
    assert "concepts-doc-select" not in dash_js
    assert "run-concepts-btn" not in dash_js
    assert "/api/dashboard/concepts" not in dash_js
    assert "repeat(2, minmax(0, 1fr))" in dash_css
    assert "activity-detail-card" in dash_html
    assert "activity-back-btn" in dash_html
    assert "/api/dashboard/activities" in dash_js
    assert "syncUrlState" in dash_js
    assert "restoreRouteFromLocation" in dash_js
    assert "activity_id" in dash_js
    assert "dashboard.js?v=20261217f" in dash_html
    assert "chat-mascot-companion" in dash_html
    assert "Hey! Got your answer! 💜" in dash_html
    assert "chat-mascot-bulb-wrap" in dash_html
    assert "chat-violet-spinner" in dash_html
    assert "setChatMascotState" in dash_js
    assert '"Thinking..."' in dash_js
    assert 'setChatMascotState("error"' in dash_js
    assert "mascotSlowBlink" in dash_css
    assert "mascotThinkMotion" in dash_css
    assert "mascotFingerTap" in dash_css
    assert "violetQmarkFade" in dash_css
    assert "softSparkle" in dash_css
    assert "width: 112px;" in dash_css

    sent_otps: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        "backend.routes.auth.send_otp_email",
        lambda recipient, otp_code, purpose="register": sent_otps.append((recipient, otp_code, purpose)) or "ok",
    )

    class _FakeLLM:
        def invoke(self, messages):
            joined = "\n".join(str(getattr(m, "content", m)) for m in messages)
            if "educational assessment generator" in joined.lower():
                return SimpleNamespace(
                    content=json.dumps(
                        {
                            "insufficient_content": False,
                            "questions": [
                                {
                                    "question_text": f"Question {idx}: What does RAG retrieve?",
                                    "question_type": "mcq",
                                    "options": ["Passages", "Audio", "Shaders", "Frames"],
                                    "correct_answer": "Passages",
                                    "explanation": "Page 1 mentions retrieving passages.",
                                    "topic": "RAG Basics",
                                    "page_number": 1,
                                }
                                for idx in range(1, 6)
                            ],
                        }
                    )
                )
            if "helpful assistant" in joined.lower() or "context" in joined.lower() or "question" in joined.lower():
                if "detailed" in joined.lower():
                    return SimpleNamespace(content="Preserved detailed summary [Page 1].")
                if "Batch " in joined or "intermediate summaries" in joined.lower() or "Summary Type" in joined:
                    return SimpleNamespace(content="Preserved short summary [Page 1].")
                return SimpleNamespace(content="RAG retrieves external passages before generation [Page 1].")
            if "detailed" in joined.lower():
                return SimpleNamespace(content="Preserved detailed summary [Page 1].")
            return SimpleNamespace(content="Preserved short summary [Page 1].")

    fake_llm = _FakeLLM()
    monkeypatch.setattr("backend.routes.dashboard.get_summarizer_service", lambda: SummarizerService(llm=fake_llm))
    monkeypatch.setattr("backend.routes.dashboard.get_rag_pipeline", lambda: RAGPipeline(llm=fake_llm))
    monkeypatch.setattr("backend.routes.quiz.get_quiz_generator", lambda: QuizGeneratorService(llm=fake_llm))

    app = create_app()
    with TestClient(app) as client_a, TestClient(app) as client_b:
        # Register & verify Student A
        client_a.post(
            "/api/auth/register",
            json={
                "full_name": "Priya Sharma",
                "email": "priya@example.edu",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
        client_a.post(
            "/api/auth/verify-otp",
            json={"email": "priya@example.edu", "otp": sent_otps[-1][1]},
        )

        # Register & verify Student B
        client_b.post(
            "/api/auth/register",
            json={
                "full_name": "Rohan Verma",
                "email": "rohan@example.edu",
                "password": "AnotherPassword99!",
                "confirm_password": "AnotherPassword99!",
            },
        )
        client_b.post(
            "/api/auth/verify-otp",
            json={"email": "rohan@example.edu", "otp": sent_otps[-1][1]},
        )

        # Upload PDF, create Summary, ask Chat Q&A, generate & submit Quiz
        doc_resp = client_a.post(
            "/api/dashboard/documents/upload?process_async=false",
            files={"file": ("notes.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert doc_resp.status_code == 201
        doc_id = doc_resp.json()["document_id"]

        sum_resp = client_a.post(
            "/api/dashboard/summary",
            json={"document_id": doc_id, "summary_type": "short"},
        )
        assert sum_resp.status_code == 200
        original_summary_text = sum_resp.json()["content"]

        det_sum_resp = client_a.post(
            "/api/dashboard/summary",
            json={"document_id": doc_id, "summary_type": "detailed"},
        )
        assert det_sum_resp.status_code == 200
        detailed_summary_text = det_sum_resp.json()["content"]

        chat_resp = client_a.post(
            "/api/dashboard/chat",
            json={"document_id": doc_id, "question": "What does RAG retrieve?"},
        )
        assert chat_resp.status_code == 200

        quiz_gen = client_a.post(
            "/api/quiz/generate",
            json={"document_id": doc_id, "mode": "quick", "difficulty": "easy", "question_format": "mcq"},
        )
        assert quiz_gen.status_code == 201
        quiz_data = quiz_gen.json()
        answers = {q["question_id"]: "Passages" for q in quiz_data["questions"]}
        quiz_sub = client_a.post(f"/api/quiz/{quiz_data['quiz_id']}/submit", json={"answers": answers})
        assert quiz_sub.status_code == 200

        # Second quiz on the same document with 0/5 score to test exact activity ID matching
        quiz_gen2 = client_a.post(
            "/api/quiz/generate",
            json={"document_id": doc_id, "mode": "quick", "difficulty": "hard", "question_format": "mcq"},
        )
        assert quiz_gen2.status_code == 201
        quiz_data2 = quiz_gen2.json()
        answers2 = {q["question_id"]: "Audio" for q in quiz_data2["questions"]}
        quiz_sub2 = client_a.post(f"/api/quiz/{quiz_data2['quiz_id']}/submit", json={"answers": answers2})
        assert quiz_sub2.status_code == 200

        # Ensure NO LLM calls are made when listing or reopening any activity
        class _FailIfCalledLLM:
            def invoke(self, _msgs):
                raise AssertionError("Reopening historical activity must NOT invoke the LLM!")

        monkeypatch.setattr("backend.routes.dashboard.get_summarizer_service", lambda: SummarizerService(llm=_FailIfCalledLLM()))
        monkeypatch.setattr("backend.routes.dashboard.get_rag_pipeline", lambda: RAGPipeline(llm=_FailIfCalledLLM()))
        monkeypatch.setattr("backend.routes.quiz.get_quiz_generator", lambda: QuizGeneratorService(llm=_FailIfCalledLLM()))

        acts_resp = client_a.get("/api/dashboard/activities")
        assert acts_resp.status_code == 200
        activities = acts_resp.json()
        types = {a["activity_type"] for a in activities}
        assert {"Quiz", "PDF Summary", "Chat / Q&A", "Uploaded PDF"}.issubset(types)

        quiz_acts = [a for a in activities if a["activity_type"] == "Quiz"]
        assert len(quiz_acts) == 2
        quiz_act_1 = next(a for a in quiz_acts if a["resource_id"] == quiz_data["quiz_id"])
        quiz_act_2 = next(a for a in quiz_acts if a["resource_id"] == quiz_data2["quiz_id"])
        short_sum_act = next(a for a in activities if a["activity_type"] == "PDF Summary" and a["resource_id"] == "short")
        detailed_sum_act = next(a for a in activities if a["activity_type"] == "PDF Summary" and a["resource_id"] == "detailed")
        chat_act = next(a for a in activities if a["activity_type"] == "Chat / Q&A")
        assert quiz_act_1["score_display"] == "5/5 (100%)"
        assert quiz_act_2["score_display"] == "0/5 (0%)"

        # Reopen OLDER Quiz #1 (not latest Quiz #2) -> exact 5/5 quiz results preserved
        quiz_detail = client_a.get(f"/api/dashboard/activities/{quiz_act_1['activity_id']}").json()
        assert quiz_detail["kind"] == "quiz_results"
        assert quiz_detail["available"] is True
        assert quiz_detail["quiz_results"]["quiz_id"] == quiz_data["quiz_id"]
        assert quiz_detail["quiz_results"]["score"] == 5
        assert len(quiz_detail["quiz_results"]["question_reviews"]) == 5
        assert quiz_detail["quiz_results"]["question_reviews"][0]["user_answer"] == "Passages"
        assert quiz_detail["quiz_results"]["question_reviews"][0]["correct_answer"] == "Passages"
        assert "Passages" in quiz_detail["quiz_results"]["question_reviews"][0]["options"]

        # Refreshing dashboard with ?view=activity&activity_id=... serves protected dashboard shell cleanly
        refresh_page = client_a.get(f"/dashboard?view=activity&activity_id={quiz_act_1['activity_id']}")
        assert refresh_page.status_code == 200
        assert "dashboard.js?v=20261217" in refresh_page.text
        assert "dash-mascot-stage" in refresh_page.text
        assert "/app-ui/assets/images/pagewise-mascot.webp" in refresh_page.text
        assert "/app-ui/assets/images/pagewise-mascot.gif" in refresh_page.text

        # Mascot animated WebP & GIF + Chat layered WebP assets serve cleanly with valid size
        webp_res = client_a.get("/app-ui/assets/images/pagewise-mascot.webp")
        gif_res = client_a.get("/app-ui/assets/images/pagewise-mascot.gif")
        assert webp_res.status_code == 200 and len(webp_res.content) > 10000
        assert gif_res.status_code == 200 and len(gif_res.content) > 10000
        for asset in (
            "mascot-chat-calm.webp",
            "mascot-chat-think-up.webp",
            "mascot-chat-blink.webp",
            "mascot-chat-finger.webp",
            "mascot-chat-happy.webp",
        ):
            asset_res = client_a.get(f"/app-ui/assets/images/{asset}")
            assert asset_res.status_code == 200 and len(asset_res.content) > 2000

        # Failed dashboard chat request returns clear HTTP error (never faking success)
        failed_chat = client_a.post(
            "/api/dashboard/chat",
            json={"document_id": "missing_doc_999", "question": "What is RAG?"},
        )
        assert failed_chat.status_code == 404
        from backend.services.llm_client import LLMServiceUnavailableError

        class _ErrorChatRAG:
            def answer_question(self, **_kwargs):
                raise LLMServiceUnavailableError("Groq temporary 503 outage")

        monkeypatch.setattr("backend.routes.dashboard.get_rag_pipeline", lambda: _ErrorChatRAG())
        failed_llm_chat = client_a.post(
            "/api/dashboard/chat",
            json={"document_id": doc_id, "question": "Trigger error state"},
        )
        assert failed_llm_chat.status_code == 503

        # Reopen OLDER Short Summary (not latest Detailed Summary) -> exact content preserved
        sum_detail = client_a.get(f"/api/dashboard/activities/{short_sum_act['activity_id']}").json()
        assert sum_detail["kind"] == "summary"
        assert sum_detail["summary"]["summary_type"] == "short"
        assert sum_detail["summary"]["content"] == original_summary_text
        assert detailed_summary_text != original_summary_text

        # Reopen Chat
        chat_detail = client_a.get(f"/api/dashboard/activities/{chat_act['activity_id']}").json()
        assert chat_detail["kind"] == "chat"
        assert len(chat_detail["chat_messages"]) == 2
        assert chat_detail["chat_messages"][0]["content"] == "What does RAG retrieve?"

        # Strict user-level isolation & missing activity 404
        assert client_b.get(f"/api/dashboard/activities/{quiz_act_1['activity_id']}").status_code == 404
        assert client_b.get(f"/api/dashboard/activities/{short_sum_act['activity_id']}").status_code == 404
        assert client_a.get("/api/dashboard/activities/nonexistent_activity_999").status_code == 404

        # Graceful handling after document deletion
        assert client_a.delete(f"/api/dashboard/documents/{doc_id}").status_code == 200
        deleted_sum = client_a.get(f"/api/dashboard/activities/{short_sum_act['activity_id']}").json()
        assert deleted_sum["available"] is False
        assert deleted_sum["kind"] == "unavailable"
        assert deleted_sum["message"]


def test_forwarded_https_sets_secure_cookie(isolated_env, monkeypatch):
    sent_otps = []
    monkeypatch.setattr(
        "backend.routes.auth.send_otp_email",
        lambda email, otp, purpose="register": sent_otps.append((email, otp)) or "console_dev",
    )
    app = create_app()
    with TestClient(app) as client:
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Proxy User",
                "email": "proxy@example.edu",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
        client.post(
            "/api/auth/verify-otp",
            json={"email": "proxy@example.edu", "otp": sent_otps[-1][1], "remember_me": False},
        )
        forwarded_login = client.post(
            "/api/auth/login",
            headers={"X-Forwarded-Proto": "https"},
            json={"email": "proxy@example.edu", "password": "StrongPassword123!"},
        )
        assert forwarded_login.status_code == 200
        assert "secure" in forwarded_login.headers.get("set-cookie", "").lower()


def test_login_page_redirects_only_for_valid_sessions_and_clears_invalid_cookies(
    isolated_env, monkeypatch
):
    from datetime import datetime, timezone
    import hashlib
    import hmac
    import json
    from backend.services.auth_store import _b64url_encode, get_auth_store

    sent_otps = []
    monkeypatch.setattr(
        "backend.routes.auth.send_otp_email",
        lambda email, otp, purpose="register": sent_otps.append((email, otp)) or "console_dev",
    )
    app = create_app()
    with TestClient(app) as client:
        # 1. Unauthenticated access -> 200 OK (no redirect), no-store headers, overview returns 401
        anon_login = client.get("/login", follow_redirects=False)
        assert anon_login.status_code == 200
        assert "no-store" in anon_login.headers.get("cache-control", "")
        assert client.get("/api/dashboard/overview").status_code == 401

        # 2. Tampered/invalid session cookie -> 200 OK on /login and clears stale cookie
        client.cookies.set("pagewise_session", "tampered.invalid.token")
        tampered_login = client.get("/login", follow_redirects=False)
        assert tampered_login.status_code == 200
        assert "max-age=0" in tampered_login.headers.get("set-cookie", "").lower()
        assert client.get("/api/dashboard/overview").status_code == 401

        # 3. Register + verify -> valid authenticated session redirects /login -> 303 /dashboard
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Session Checker",
                "email": "session@example.edu",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
        verify_resp = client.post(
            "/api/auth/verify-otp",
            json={
                "email": "session@example.edu",
                "otp": sent_otps[-1][1],
                "remember_me": False,
            },
        )
        assert verify_resp.status_code == 200
        user_id = verify_resp.json()["user"]["user_id"]

        auth_login_redirect = client.get("/login", follow_redirects=False)
        assert auth_login_redirect.status_code == 303
        assert auth_login_redirect.headers["location"] == "/dashboard"
        assert "no-store" in auth_login_redirect.headers.get("cache-control", "")
        assert client.get("/api/dashboard/overview").status_code == 200

        # 4. Expired signed token -> treated as unauthenticated, /login -> 200 & clears cookie
        store = get_auth_store()
        expired_payload = _b64url_encode(
            json.dumps(
                {
                    "uid": user_id,
                    "exp": int(datetime.now(timezone.utc).timestamp()) - 10,
                    "jti": "expiredtest",
                },
                separators=(",", ":"),
            ).encode("utf-8")
        )
        expired_sig = _b64url_encode(
            hmac.new(
                store._get_signing_key(), expired_payload.encode("ascii"), hashlib.sha256
            ).digest()
        )
        client.cookies.clear()
        client.cookies.set("pagewise_session", f"{expired_payload}.{expired_sig}")
        expired_login = client.get("/login", follow_redirects=False)
        assert expired_login.status_code == 200
        assert "max-age=0" in expired_login.headers.get("set-cookie", "").lower()
        assert client.get("/api/dashboard/overview").status_code == 401

        # 5. Re-login then logout -> /login returns 200 again
        assert (
            client.post(
                "/api/auth/login",
                json={"email": "session@example.edu", "password": "StrongPassword123!"},
            ).status_code
            == 200
        )
        assert client.get("/login", follow_redirects=False).status_code == 303
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/login", follow_redirects=False).status_code == 200
        assert client.get("/api/dashboard/overview").status_code == 401
