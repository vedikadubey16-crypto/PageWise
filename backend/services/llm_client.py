"""Groq LLM client factory, rate-limit/timeout handling, and safe invocation helpers."""

import logging
import random
import re
import threading
import time
from typing import TYPE_CHECKING, Any, Optional, Sequence

from fastapi import HTTPException, status

from backend.config import get_settings

if TYPE_CHECKING:
    from langchain_core.messages import BaseMessage
    from langchain_groq import ChatGroq

logger = logging.getLogger("pagewise.llm")

_GROQ_RATE_LOCK = threading.Lock()
_GROQ_NEXT_ALLOWED_AT = 0.0

_PERMANENT_ERROR_MARKERS = (
    "invalid_api_key",
    "invalid api key",
    "authentication",
    "unauthorized",
    "permission_denied",
    "model_not_found",
    "model_decommissioned",
    "does not exist",
    "400 ",
    "401 ",
    "403 ",
    "404 ",
    "error code: 400",
    "error code: 401",
    "error code: 403",
    "error code: 404",
)

_TIMEOUT_MARKERS = (
    "504",
    "deadline_exceeded",
    "deadline expired",
    "timed out",
    "timeout",
    "readtimeout",
    "connecttimeout",
    "remoteprotocolerror",
    "server disconnected",
)

_RATE_LIMIT_MARKERS = (
    "429",
    "rate_limit_exceeded",
    "rate limit",
    "rate_limit",
    "too many requests",
    "tokens per minute",
    "requests per minute",
    "tpm",
    "rpm",
    "quota",
)

_DAILY_QUOTA_MARKERS = (
    "per day",
    "requests per day",
    "tokens per day",
    "requestsperday",
    "tokensperday",
    " rpd",
    " tpd",
)

_UNAVAILABLE_MARKERS = (
    "503",
    "502",
    "500",
    "service unavailable",
    "bad gateway",
    "internal server error",
    "overloaded",
    "connectionerror",
    "connection reset",
)

_RETRY_IN_TEXT_RE = re.compile(
    r"try again in\s+(?:(\d+(?:\.\d+)?)m(?!s))?\s*(\d+(?:\.\d+)?)\s*(ms|s)\b",
    re.IGNORECASE,
)

_HEADER_DURATION_RE = re.compile(
    r"^(?:(\d+(?:\.\d+)?)h)?\s*(?:(\d+(?:\.\d+)?)m(?!s))?\s*(?:(\d+(?:\.\d+)?)(ms|s)?)?$",
    re.IGNORECASE,
)


class LLMConfigurationError(RuntimeError):
    """Raised when Groq LLM provider, API key, or model is missing or invalid."""


class LLMInvocationError(RuntimeError):
    """Raised when the Groq API call fails at runtime."""


class LLMTimeoutError(LLMInvocationError):
    """Raised when a Groq request exceeds its deadline or times out."""


class LLMServiceUnavailableError(LLMInvocationError):
    """Raised when Groq returns a transient 5xx service error."""


class LLMRateLimitError(LLMInvocationError):
    """Raised when Groq rate limits or TPM/daily quotas are exceeded (429)."""

    def __init__(
        self,
        message: str,
        retry_after_seconds: Optional[float] = None,
        is_daily_limit: bool = False,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
        self.is_daily_limit = is_daily_limit


def _sanitize_llm_error(exc: Exception) -> str:
    """Strip any configured Groq API key from runtime error messages."""
    message = str(exc) or exc.__class__.__name__
    key = (get_settings().groq_api_key or "").strip()
    if key and len(key) > 6:
        message = message.replace(key, "[REDACTED]")
    return message


def _parse_duration_seconds(raw_value: Any) -> Optional[float]:
    """Parse Groq duration strings such as '25s', '1m12.5s', '450ms', or '12.5' into seconds."""
    if raw_value is None:
        return None
    text = str(raw_value).strip()
    if not text:
        return None
    try:
        return max(0.1, float(text))
    except ValueError:
        pass
    match = _HEADER_DURATION_RE.match(text)
    if not match:
        return None
    hours_part, mins_part, num_part, unit_part = match.groups()
    if not any([hours_part, mins_part, num_part]):
        return None
    total = 0.0
    if hours_part:
        total += float(hours_part) * 3600.0
    if mins_part:
        total += float(mins_part) * 60.0
    if num_part:
        val = float(num_part)
        if unit_part and unit_part.lower() == "ms":
            total += val / 1000.0
        else:
            total += val
    return max(0.1, total) if total > 0 else None


def _extract_retry_after_seconds(exc: Exception, safe_msg: str) -> Optional[float]:
    """Extract Retry-After / TPM / RPM reset delay (in seconds) from headers or Groq error text."""
    candidates: list[float] = []
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) if response is not None else None
    if headers:
        lowered_headers = {str(k).lower(): v for k, v in headers.items()}
        if "retry-after-ms" in lowered_headers:
            try:
                candidates.append(max(0.1, float(str(lowered_headers["retry-after-ms"]).strip()) / 1000.0))
            except ValueError:
                pass
        if "retry-after" in lowered_headers:
            parsed = _parse_duration_seconds(lowered_headers["retry-after"])
            if parsed is not None:
                candidates.append(parsed)

        # Inspect Groq TPM & RPM reset headers when remaining quota is exhausted (or low)
        rem_tokens = lowered_headers.get("x-ratelimit-remaining-tokens")
        rem_reqs = lowered_headers.get("x-ratelimit-remaining-requests")
        reset_tokens = _parse_duration_seconds(lowered_headers.get("x-ratelimit-reset-tokens"))
        reset_reqs = _parse_duration_seconds(lowered_headers.get("x-ratelimit-reset-requests"))

        if reset_tokens is not None and (rem_tokens is None or str(rem_tokens).strip() == "0" or "tpm" in safe_msg.lower() or "tokens" in safe_msg.lower()):
            candidates.append(reset_tokens)
        if reset_reqs is not None and (rem_reqs is None or str(rem_reqs).strip() == "0" or "rpm" in safe_msg.lower() or "requests" in safe_msg.lower()):
            candidates.append(reset_reqs)

    match = _RETRY_IN_TEXT_RE.search(safe_msg)
    if match:
        minutes_part, num_part, unit = match.groups()
        total_sec = float(minutes_part) * 60.0 if minutes_part else 0.0
        val = float(num_part)
        total_sec += (val / 1000.0) if unit.lower() == "ms" else val
        candidates.append(max(0.1, total_sec))

    return max(candidates) if candidates else None


def _classify_groq_exception(exc: Exception, safe_msg: str) -> tuple[bool, LLMInvocationError]:
    """Classify a Groq exception as (is_transient, typed_error)."""
    lowered = f"{exc.__class__.__name__} {safe_msg}".lower()
    retry_after = _extract_retry_after_seconds(exc, safe_msg)

    if any(marker in lowered for marker in _PERMANENT_ERROR_MARKERS):
        return False, LLMInvocationError(f"Groq LLM request failed: {safe_msg}")

    if any(marker in lowered for marker in _RATE_LIMIT_MARKERS):
        is_daily = any(marker in lowered for marker in _DAILY_QUOTA_MARKERS) or (
            retry_after is not None and retry_after > 60.0
        )
        return (
            not is_daily,
            LLMRateLimitError(
                f"Groq rate limit or quota exceeded (429): {safe_msg}",
                retry_after_seconds=retry_after,
                is_daily_limit=is_daily,
            ),
        )

    if any(marker in lowered for marker in _TIMEOUT_MARKERS) or isinstance(exc, TimeoutError):
        return True, LLMTimeoutError(f"Groq LLM request timed out: {safe_msg}")

    if any(marker in lowered for marker in _UNAVAILABLE_MARKERS):
        return True, LLMServiceUnavailableError(
            f"Groq service temporarily unavailable: {safe_msg}"
        )

    return False, LLMInvocationError(f"Groq LLM request failed: {safe_msg}")


def get_chat_llm(
    temperature: float | None = None,
    timeout_seconds: float | None = None,
    max_tokens: int | None = None,
) -> "ChatGroq":
    """Create a configured ChatGroq instance from environment settings."""
    settings = get_settings()
    if settings.active_llm_provider != "groq":
        raise LLMConfigurationError(
            f"Unsupported LLM_PROVIDER '{settings.llm_provider}'. Set LLM_PROVIDER=groq in .env."
        )
    if not settings.is_groq_configured:
        raise LLMConfigurationError(
            "GROQ_API_KEY is not configured. Set a valid GROQ_API_KEY in your .env file."
        )
    model_name = (settings.groq_model or "").strip()
    if not model_name:
        raise LLMConfigurationError(
            "GROQ_MODEL is not configured. Set GROQ_MODEL in your .env file."
        )

    from langchain_groq import ChatGroq

    effective_temp = settings.llm_temperature if temperature is None else temperature
    effective_timeout = (
        float(settings.llm_request_timeout_seconds)
        if timeout_seconds is None
        else float(timeout_seconds)
    )
    kwargs: dict[str, Any] = {
        "groq_api_key": settings.groq_api_key.strip(),
        "model_name": model_name,
        "temperature": effective_temp,
        "request_timeout": effective_timeout,
        # Retry loop in invoke_llm handles Retry-After/TPM/RPM headers and jittered backoff cleanly.
        "max_retries": 0,
    }
    if max_tokens is not None and int(max_tokens) > 0:
        kwargs["max_tokens"] = int(max_tokens)
    return ChatGroq(**kwargs)


def extract_message_text(response: Any) -> str:
    """Extract clean text from a LangChain AIMessage or string response."""
    if isinstance(response, str):
        return response.strip()
    content = getattr(response, "content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return "\n".join(parts).strip()
    return str(content).strip()


def _compute_backoff_with_jitter(
    attempt: int,
    base_delay: float,
    retry_after: Optional[float],
) -> float:
    """Compute bounded exponential backoff with jitter while honoring Groq Retry-After/reset headers."""
    if base_delay <= 0 and retry_after is None:
        return 0.0
    exp_delay = min(45.0, base_delay * (2**attempt)) if base_delay > 0 else 0.0
    if retry_after is not None:
        # Honor provider Retry-After / x-ratelimit-reset-tokens up to 65s instead of clamping at 20s
        target = min(65.0, max(exp_delay, retry_after))
        jitter = random.uniform(0.15, min(1.5, max(0.35, target * 0.1))) if base_delay > 0 else 0.0
        return round(target + jitter, 2)
    jitter = random.uniform(0.05, min(2.0, max(0.2, exp_delay * 0.35)))
    return round(min(45.0, exp_delay + jitter), 2)


def _respect_shared_cooldown() -> None:
    """If an earlier Groq call recorded a rate-limit cooldown, wait before sending the next request."""
    global _GROQ_NEXT_ALLOWED_AT
    with _GROQ_RATE_LOCK:
        remaining = _GROQ_NEXT_ALLOWED_AT - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)


def _record_shared_cooldown(delay_seconds: float) -> None:
    global _GROQ_NEXT_ALLOWED_AT
    if delay_seconds <= 0:
        return
    with _GROQ_RATE_LOCK:
        candidate = time.monotonic() + delay_seconds
        if candidate > _GROQ_NEXT_ALLOWED_AT:
            _GROQ_NEXT_ALLOWED_AT = candidate


def reset_groq_cooldown() -> None:
    """Clear shared process-wide Groq cooldown window (used between isolated tests)."""
    global _GROQ_NEXT_ALLOWED_AT
    with _GROQ_RATE_LOCK:
        _GROQ_NEXT_ALLOWED_AT = 0.0


def invoke_llm(
    llm: Any,
    messages: Sequence["BaseMessage"],
    max_retries: Optional[int] = None,
) -> str:
    """Invoke ChatGroq with bounded exponential backoff + jitter, Retry-After support, and key redaction."""
    settings = get_settings()
    retries = settings.llm_max_retries if max_retries is None else max(0, int(max_retries))
    base_delay = max(0.0, float(settings.llm_retry_base_delay_seconds))
    msg_list = list(messages)

    last_error: Optional[LLMInvocationError] = None
    total_attempts = 1 + retries

    for attempt in range(total_attempts):
        _respect_shared_cooldown()
        try:
            response = llm.invoke(msg_list)
            return extract_message_text(response)
        except LLMConfigurationError:
            raise
        except Exception as exc:
            safe_msg = _sanitize_llm_error(exc)
            is_transient, typed_err = _classify_groq_exception(exc, safe_msg)
            last_error = typed_err

            if not is_transient or attempt >= retries:
                logger.error(
                    "Groq LLM call failed permanently or exhausted retries (%d/%d): %s",
                    attempt + 1,
                    total_attempts,
                    typed_err,
                )
                raise typed_err from exc

            retry_after = getattr(typed_err, "retry_after_seconds", None)
            delay = _compute_backoff_with_jitter(attempt, base_delay, retry_after)
            if isinstance(typed_err, LLMRateLimitError) and delay > 0:
                _record_shared_cooldown(delay)
            logger.warning(
                "Transient Groq error on attempt %d/%d (%s). Retrying in %.2fs...",
                attempt + 1,
                total_attempts,
                type(typed_err).__name__,
                delay,
            )
            if delay > 0:
                time.sleep(delay)

    assert last_error is not None
    raise last_error


def raise_http_for_llm_error(exc: Exception) -> None:
    """Translate Groq configuration/runtime errors into clear HTTP status responses."""
    if isinstance(exc, LLMConfigurationError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if isinstance(exc, LLMTimeoutError):
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=(
                "Groq request timed out (504 DEADLINE_EXCEEDED). "
                "Please retry in a moment or reduce batch size for large PDFs."
            ),
        ) from exc
    if isinstance(exc, LLMServiceUnavailableError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Groq service is temporarily unavailable (503). Please retry in a few moments."
            ),
        ) from exc
    if isinstance(exc, LLMRateLimitError):
        headers = (
            {"Retry-After": str(max(1, int(exc.retry_after_seconds)))}
            if exc.retry_after_seconds
            else None
        )
        msg = (
            "Groq daily quota exhausted (429). Please try again after your quota resets."
            if exc.is_daily_limit
            else "Groq rate limit / TPM quota reached (429). Please wait a moment and try again."
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=msg,
            headers=headers,
        ) from exc
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=str(exc),
    ) from exc
