"""Tests for SMTP TLS email delivery, env var resolution, error logging, and production guards."""

import logging
import smtplib

from fastapi.testclient import TestClient
import pytest

from backend.config import get_settings
from backend.main import create_app
from backend.services.email_service import EmailDeliveryError, send_otp_email


def test_gmail_smtp_tls_port_587_delivery_and_formatted_from(isolated_env, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "sender@gmail.com")
    monkeypatch.setenv("SMTP_FROM_NAME", "PageWise")
    get_settings.cache_clear()

    recorded = {}

    class _FakeSMTP:
        def __init__(self, host, port, timeout=20):
            recorded["host"] = host
            recorded["port"] = port
            recorded["events"] = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            recorded["events"].append("ehlo")

        def starttls(self, context=None):
            recorded["events"].append("starttls")
            recorded["tls_context"] = context is not None

        def login(self, user, password):
            recorded["login_user"] = user
            recorded["login_password"] = password

        def send_message(self, msg):
            recorded["from"] = msg["From"]
            recorded["to"] = msg["To"]
            recorded["subject"] = msg["Subject"]
            recorded["body"] = msg.get_content()

    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)

    mode = send_otp_email("recipient@example.com", "654321", purpose="register")
    assert mode == "smtp"
    assert recorded["host"] == "smtp.gmail.com"
    assert recorded["port"] == 587
    assert recorded["events"] == ["ehlo", "starttls", "ehlo"]
    assert recorded["tls_context"] is True
    assert recorded["login_user"] == "sender@gmail.com"
    assert recorded["login_password"] == "abcdefghijklmnop"
    assert recorded["from"] == "PageWise <sender@gmail.com>"
    assert recorded["to"] == "recipient@example.com"
    assert "654321" in recorded["body"]


def test_smtp_auth_error_logs_sanitized_message_without_secrets(
    isolated_env, monkeypatch, caplog
):
    secret_pw = "super_secret_app_pw"
    otp = "918273"
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", secret_pw)
    get_settings.cache_clear()

    class _FailingSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, user, password):
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

    monkeypatch.setattr(smtplib, "SMTP", _FailingSMTP)

    with caplog.at_level(logging.ERROR, logger="pagewise.email"):
        with pytest.raises(EmailDeliveryError, match="authenticate"):
            send_otp_email("recipient@example.com", otp, purpose="register")

    assert secret_pw not in caplog.text
    assert otp not in caplog.text


def test_production_mode_blocks_dev_otp_logging(isolated_env, monkeypatch, caplog):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SMTP_HOST", "")
    get_settings.cache_clear()

    with caplog.at_level(logging.INFO, logger="pagewise.email"):
        with pytest.raises(EmailDeliveryError, match="production"):
            send_otp_email("recipient@example.com", "334455", purpose="register")

    assert "334455" not in caplog.text


def test_register_returns_502_when_smtp_delivery_fails(isolated_env, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "")  # missing password -> misconfigured
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as client:
        resp = client.post(
            "/api/auth/register",
            json={
                "full_name": "Vedika Dubey",
                "email": "vedika_test@example.com",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
    assert resp.status_code == 502
    assert "misconfigured" in resp.json()["detail"].lower()


def test_gmail_smtp_ssl_port_465_delivery(isolated_env, monkeypatch):
    import ssl

    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "sender@gmail.com")
    monkeypatch.setenv("SMTP_FROM_NAME", "PageWise")
    get_settings.cache_clear()

    recorded = {"starttls_called": False}

    class _UnexpectedSMTP:
        def __init__(self, *args, **kwargs):
            recorded["starttls_called"] = True
            raise AssertionError("Port 465 must use smtplib.SMTP_SSL, not smtplib.SMTP")

    class _FakeSMTPSSL:
        def __init__(self, host, port, timeout=20, context=None):
            recorded["host"] = host
            recorded["port"] = port
            recorded["timeout"] = timeout
            recorded["is_ssl_context"] = isinstance(context, ssl.SSLContext)
            recorded["events"] = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            recorded["events"].append("ehlo")

        def login(self, user, password):
            recorded["login_user"] = user
            recorded["login_password"] = password

        def send_message(self, msg):
            recorded["from"] = msg["From"]
            recorded["to"] = msg["To"]
            recorded["body"] = msg.get_content()

    monkeypatch.setattr(smtplib, "SMTP", _UnexpectedSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTPSSL)

    mode = send_otp_email("recipient@example.com", "246810", purpose="reset")
    assert mode == "smtp"
    assert recorded["starttls_called"] is False
    assert recorded["host"] == "smtp.gmail.com"
    assert recorded["port"] == 465
    assert recorded["timeout"] == 20
    assert recorded["is_ssl_context"] is True
    assert recorded["events"] == ["ehlo"]
    assert recorded["login_user"] == "sender@gmail.com"
    assert recorded["login_password"] == "abcdefghijklmnop"
    assert recorded["from"] == "PageWise <sender@gmail.com>"
    assert recorded["to"] == "recipient@example.com"
    assert "246810" in recorded["body"]


def test_smtp_timeout_and_connection_error_logs_sanitized_diagnostic(
    isolated_env, monkeypatch, caplog
):
    secret_pw = "very_secret_pw_999"
    otp = "774411"
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", secret_pw)
    get_settings.cache_clear()

    class _TimeoutSMTPSSL:
        def __init__(self, *args, **kwargs):
            raise TimeoutError(f"timed out reaching smtp.gmail.com using {secret_pw} otp={otp}")

    monkeypatch.setattr(smtplib, "SMTP_SSL", _TimeoutSMTPSSL)

    with caplog.at_level(logging.ERROR, logger="pagewise.email"):
        with pytest.raises(EmailDeliveryError, match="Timed out"):
            send_otp_email("recipient@example.com", otp, purpose="register")

    assert "SMTP_SSL" in caplog.text
    assert "port=465" in caplog.text
    assert secret_pw not in caplog.text
    assert otp not in caplog.text


def test_resend_https_api_otp_delivery_and_secret_redaction(
    isolated_env, monkeypatch, caplog
):
    import httpx

    secret_key = "re_test_super_secret_key_123"
    otp = "556677"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RESEND_API_KEY", secret_key)
    monkeypatch.setenv("RESEND_FROM_EMAIL", "onboarding@resend.dev")
    monkeypatch.setenv("RESEND_FROM_NAME", "PageWise")
    monkeypatch.setenv("SMTP_HOST", "")
    get_settings.cache_clear()

    captured = {}

    class _FakeResendResponse:
        status_code = 200
        text = '{"id":"email_123"}'

        @staticmethod
        def json():
            return {"id": "email_123"}

    def _fake_post(url, json=None, headers=None, timeout=20.0):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        captured["timeout"] = timeout
        return _FakeResendResponse()

    monkeypatch.setattr(httpx, "post", _fake_post)

    mode = send_otp_email("student@example.edu", otp, purpose="register")
    assert mode == "resend"
    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["headers"]["Authorization"] == f"Bearer {secret_key}"
    assert captured["json"]["from"] == "PageWise <onboarding@resend.dev>"
    assert captured["json"]["to"] == ["student@example.edu"]
    assert otp in captured["json"]["text"]
    assert otp in captured["json"]["html"]

    class _FakeFailResponse:
        status_code = 403
        text = f"Invalid api key {secret_key} for otp={otp}"

        @staticmethod
        def json():
            return {"message": f"Invalid api key {secret_key} for otp={otp}"}

    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeFailResponse())
    with caplog.at_level(logging.ERROR, logger="pagewise.email"):
        with pytest.raises(EmailDeliveryError, match="RESEND_API_KEY"):
            send_otp_email("student@example.edu", otp, purpose="register")

    assert secret_key not in caplog.text
    assert otp not in caplog.text


def test_resend_ignores_gmail_smtp_from_fallback_when_resend_from_unset(isolated_env, monkeypatch):
    import httpx

    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_456")
    monkeypatch.setenv("RESEND_FROM_EMAIL", "")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "student@gmail.com")
    get_settings.cache_clear()

    captured = {}

    class _OkResp:
        status_code = 200
        text = '{"id":"ok"}'

        @staticmethod
        def json():
            return {"id": "ok"}

    def _fake_post(url, json=None, headers=None, timeout=20.0):
        captured["from"] = json["from"]
        return _OkResp()

    monkeypatch.setattr(httpx, "post", _fake_post)

    assert send_otp_email("student@gmail.com", "123456", purpose="register") == "resend"
    assert captured["from"] == "PageWise <onboarding@resend.dev>"
