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
        assert 'href="/login"' in home.text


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
