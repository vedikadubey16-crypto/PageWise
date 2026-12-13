"""Email delivery service for OTP verification codes (SMTP or local dev log)."""

from datetime import datetime, timezone
from email.message import EmailMessage
import logging
from pathlib import Path
import smtplib

from backend.config import get_settings

logger = logging.getLogger("pagewise.email")


def send_otp_email(recipient_email: str, otp_code: str, purpose: str = "register") -> str:
    """Deliver a 6-digit OTP via SMTP when configured, else record to dev log/outbox."""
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

    if settings.smtp_host.strip():
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.smtp_from.strip() or settings.smtp_user.strip() or "no-reply@pagewise.local"
        msg["To"] = recipient_email
        msg.set_content(body)

        if settings.smtp_port == 465:
            with smtplib.SMTP_SSL(settings.smtp_host.strip(), settings.smtp_port, timeout=15) as server:
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host.strip(), settings.smtp_port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        return "smtp"

    # Local development fallback when SMTP is not configured in .env:
    # Write to backend log & data/auth/dev_outbox.log (never sent to frontend responses).
    outbox_dir = settings.resolved_data_dir / "auth"
    outbox_dir.mkdir(parents=True, exist_ok=True)
    outbox_file: Path = outbox_dir / "dev_outbox.log"
    timestamp = datetime.now(timezone.utc).isoformat()
    log_line = f"[{timestamp}] TO={recipient_email} PURPOSE={purpose} OTP={otp_code}\n"
    with outbox_file.open("a", encoding="utf-8") as fh:
        fh.write(log_line)

    logger.info("[PageWise Dev OTP] To=%s | Purpose=%s | Code=%s", recipient_email, purpose, otp_code)
    print(f"[PageWise Dev Email] To: {recipient_email} | Purpose: {purpose} | OTP: {otp_code}")
    return "console_dev"
