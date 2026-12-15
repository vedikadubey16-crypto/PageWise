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
