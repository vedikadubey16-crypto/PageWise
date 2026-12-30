"""Email delivery service for OTP verification codes (SMTP TLS/SSL or dev fallback)."""

from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
import logging
from pathlib import Path
import smtplib
import ssl

from backend.config import get_settings

logger = logging.getLogger("pagewise.email")

_SMTP_TIMEOUT_SECONDS = 20


class EmailDeliveryError(RuntimeError):
    """Raised when SMTP email delivery fails or is misconfigured."""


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


def send_otp_email(recipient_email: str, otp_code: str, purpose: str = "register") -> str:
    """Deliver a 6-digit OTP via SMTP when configured, else record to dev log in development."""
    settings = get_settings()
    host = settings.smtp_host.strip()
    port = int(settings.smtp_port or 587)
    user = settings.smtp_user.strip()
    password = _normalize_smtp_password(host, settings.smtp_password)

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
