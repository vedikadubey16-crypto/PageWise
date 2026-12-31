"""Email delivery service for OTP verification codes (Resend HTTPS API, SMTP fallback, or dev fallback)."""

from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
import logging
from pathlib import Path
import smtplib
import ssl

import httpx

from backend.config import get_settings

logger = logging.getLogger("pagewise.email")

_SMTP_TIMEOUT_SECONDS = 20
_RESEND_TIMEOUT_SECONDS = 20.0
_RESEND_API_URL = "https://api.resend.com/emails"


class EmailDeliveryError(RuntimeError):
    """Raised when OTP email delivery fails or is misconfigured."""


def _sanitize_smtp_detail(exc: Exception, *secrets: str) -> str:
    """Format an exception message with passwords, OTPs, and secrets redacted."""
    detail = str(exc).strip() or type(exc).__name__
    for secret in secrets:
        cleaned = (secret or "").strip()
        if cleaned:
            detail = detail.replace(cleaned, "[REDACTED]")
    return detail[:240]


def _normalize_smtp_password(host: str, password: str) -> str:
    """Strip surrounding whitespace and Gmail App Password grouping spaces safely."""
    cleaned = (password or "").strip()
    if "gmail" in host.lower():
        compact = cleaned.replace(" ", "")
        if len(compact) == 16 and cleaned.count(" ") == 3:
            return compact
    return cleaned


def _build_from_header(from_email: str, from_name: str) -> str:
    clean_email = (from_email or "").strip() or "no-reply@pagewise.local"
    clean_name = (from_name or "").strip()
    if clean_name and "<" not in clean_email:
        return formataddr((clean_name, clean_email))
    return clean_email


def _send_via_resend(
    *,
    api_key: str,
    from_header: str,
    recipient_email: str,
    subject: str,
    text_body: str,
    otp_code: str,
    expiry_minutes: int,
    purpose: str,
) -> str:
    if not from_header or from_header.endswith("@pagewise.local"):
        raise EmailDeliveryError(
            "Email delivery is misconfigured. Set RESEND_FROM_EMAIL to a verified Resend sender."
        )

    html_body = (
        "<div style=\"font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;\">"
        "<h2 style=\"color:#14112B;margin:0 0 12px;\">PageWise Verification Code</h2>"
        "<p style=\"color:#475569;font-size:15px;line-height:1.5;\">"
        "Enter the 6-digit code below to continue:</p>"
        f"<div style=\"font-size:32px;font-weight:700;letter-spacing:6px;color:#5B21B6;"
        "background:#F5F3FF;border:1px solid #DDD6FE;border-radius:10px;padding:16px;text-align:center;"
        f"margin:16px 0;\">{otp_code}</div>"
        f"<p style=\"color:#64748B;font-size:13px;\">This code expires in {expiry_minutes} minutes. "
        "If you did not request this code, you can safely ignore this message.</p>"
        "</div>"
    )
    payload = {
        "from": from_header,
        "to": [recipient_email],
        "subject": subject,
        "text": text_body,
        "html": html_body,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        resp = httpx.post(
            _RESEND_API_URL,
            json=payload,
            headers=headers,
            timeout=_RESEND_TIMEOUT_SECONDS,
        )
    except httpx.TimeoutException as exc:
        logger.error("Resend HTTPS request timed out after %ss.", _RESEND_TIMEOUT_SECONDS)
        raise EmailDeliveryError(
            "Timed out connecting to the email service. Please try again shortly."
        ) from exc
    except httpx.HTTPError as exc:
        logger.error(
            "Resend HTTPS delivery failed (%s): %s",
            type(exc).__name__,
            _sanitize_smtp_detail(exc, api_key, otp_code),
        )
        raise EmailDeliveryError(
            "Unable to deliver verification email right now. Please try again later."
        ) from exc

    if resp.status_code >= 400:
        err_msg = ""
        try:
            err_json = resp.json()
            err_msg = str(err_json.get("message") or err_json.get("error") or "")
        except Exception:
            err_msg = resp.text[:200]
        safe_msg = _sanitize_smtp_detail(RuntimeError(err_msg), api_key, otp_code)
        logger.error(
            "Resend API rejected OTP email (status=%s to=%s purpose=%s detail=%s).",
            resp.status_code,
            recipient_email,
            purpose,
            safe_msg,
        )
        if resp.status_code in (401, 403):
            raise EmailDeliveryError(
                "Email service authentication failed. Verify RESEND_API_KEY and RESEND_FROM_EMAIL."
            )
        raise EmailDeliveryError(
            "Unable to deliver verification email right now. Please verify sender configuration."
        )

    logger.info("OTP email delivered via Resend HTTPS API to=%s purpose=%s", recipient_email, purpose)
    return "resend"


def send_otp_email(recipient_email: str, otp_code: str, purpose: str = "register") -> str:
    """Deliver a 6-digit OTP via Resend HTTPS API, SMTP fallback, or local dev outbox."""
    settings = get_settings()
    subject = (
        "PageWise — Verify your email address"
        if purpose == "register"
        else "PageWise — Password reset verification code"
    )
    body = (
        f"Your PageWise verification code is: {otp_code}\n\n"
        f"This code expires in {settings.otp_expiry_minutes} minutes.\n"
        "If you did not request this code, you can safely ignore this message."
    )

    if settings.is_resend_configured:
        from_header = _build_from_header(
            settings.effective_resend_from_email,
            settings.resend_from_name,
        )
        return _send_via_resend(
            api_key=settings.resend_api_key.strip(),
            from_header=from_header,
            recipient_email=recipient_email,
            subject=subject,
            text_body=body,
            otp_code=otp_code,
            expiry_minutes=settings.otp_expiry_minutes,
            purpose=purpose,
        )

    host = settings.smtp_host.strip()
    port = int(settings.smtp_port or 587)
    user = settings.smtp_user.strip()
    password = _normalize_smtp_password(host, settings.smtp_password)

    if host:
        if not user or not password:
            logger.error(
                "SMTP misconfiguration for host=%s port=%s: SMTP_USER or SMTP_PASSWORD is missing.",
                host,
                port,
            )
            raise EmailDeliveryError(
                "Email delivery is misconfigured. Missing SMTP credentials."
            )

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = _build_from_header(
            settings.effective_smtp_from_email,
            settings.smtp_from_name,
        )
        msg["To"] = recipient_email
        msg.set_content(body)

        tls_context = ssl.create_default_context()
        transport = "SMTP_SSL" if port == 465 else "STARTTLS"
        try:
            if port == 465:
                with smtplib.SMTP_SSL(
                    host,
                    port,
                    timeout=_SMTP_TIMEOUT_SECONDS,
                    context=tls_context,
                ) as server:
                    server.ehlo()
                    server.login(user, password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(
                    host,
                    port,
                    timeout=_SMTP_TIMEOUT_SECONDS,
                ) as server:
                    server.ehlo()
                    server.starttls(context=tls_context)
                    server.ehlo()
                    server.login(user, password)
                    server.send_message(msg)
            logger.info(
                "OTP email delivered via %s host=%s port=%s to=%s purpose=%s",
                transport,
                host,
                port,
                recipient_email,
                purpose,
            )
            return "smtp"
        except smtplib.SMTPAuthenticationError as exc:
            logger.error(
                "SMTP authentication failed via %s for host=%s port=%s user=%s (code=%s).",
                transport,
                host,
                port,
                user,
                getattr(exc, "smtp_code", "unknown"),
            )
            raise EmailDeliveryError(
                "Unable to authenticate with the SMTP server. Check SMTP_USER and App Password."
            ) from exc
        except TimeoutError as exc:
            logger.error(
                "SMTP connection timed out via %s for host=%s port=%s timeout=%ss (%s).",
                transport,
                host,
                port,
                _SMTP_TIMEOUT_SECONDS,
                _sanitize_smtp_detail(exc, password, settings.smtp_password, otp_code),
            )
            raise EmailDeliveryError(
                "Timed out connecting to the SMTP server. Check SMTP_HOST, SMTP_PORT, and network access."
            ) from exc
        except (smtplib.SMTPException, OSError) as exc:
            logger.error(
                "SMTP delivery failed via %s for host=%s port=%s user=%s error=%s detail=%s",
                transport,
                host,
                port,
                user,
                type(exc).__name__,
                _sanitize_smtp_detail(exc, password, settings.smtp_password, otp_code),
            )
            raise EmailDeliveryError(
                "Unable to deliver verification email right now. Please try again later."
            ) from exc

    if settings.is_production:
        logger.error("SMTP_HOST is not configured in production; refusing dev email fallback.")
        raise EmailDeliveryError(
            "Email service is not configured for production delivery."
        )

    # Local development fallback when SMTP is intentionally unconfigured:
    outbox_dir = settings.resolved_data_dir / "auth"
    outbox_dir.mkdir(parents=True, exist_ok=True)
    outbox_file: Path = outbox_dir / "dev_outbox.log"
    timestamp = datetime.now(timezone.utc).isoformat()
    log_line = f"[{timestamp}] TO={recipient_email} PURPOSE={purpose} OTP={otp_code}\n"
    with outbox_file.open("a", encoding="utf-8") as fh:
        fh.write(log_line)

    logger.info("[PageWise Dev OTP] To=%s | Purpose=%s", recipient_email, purpose)
    print(f"[PageWise Dev Email] To: {recipient_email} | Purpose: {purpose} | OTP: {otp_code}")
    return "console_dev"
