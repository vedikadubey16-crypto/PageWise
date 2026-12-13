"""Text cleaning, sanitization, JSON extraction, and batching utilities."""

import json
import re
from pathlib import Path
from typing import Any, Optional, TypeVar

T = TypeVar("T")

_HYPHEN_LINEBREAK_RE = re.compile(r"([A-Za-z])-\n([a-z])")
_MULTI_SPACE_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_SAFE_SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{4,128}$")


def clean_extracted_text(text: str) -> str:
    """Normalize PDF-extracted text while preserving paragraph structure."""
    if not text:
        return ""

    cleaned = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _HYPHEN_LINEBREAK_RE.sub(r"\1\2", cleaned)
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in cleaned.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def sanitize_filename(filename: str) -> str:
    """Return a clean base filename without directory traversal components."""
    base = Path(filename or "document.pdf").name.strip()
    sanitized = re.sub(r"[^\w.\- ()]", "_", base)
    return sanitized or "document.pdf"


def validate_session_id(session_id: str) -> str:
    """Ensure session_id is safe for filesystem paths and metadata filtering."""
    value = (session_id or "").strip()
    if not _SAFE_SESSION_RE.match(value):
        raise ValueError(
            "Invalid X-Session-ID header. Must be 4-128 characters of [A-Za-z0-9_-]."
        )
    return value


def chunk_batches(items: list[T], batch_size: int) -> list[list[T]]:
    """Partition a sequence into fixed-size non-empty batches."""
    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")
    return [items[i : i + batch_size] for i in range(0, len(items), batch_size)]


def parse_json_object(raw_text: str) -> Optional[dict[str, Any]]:
    """Best-effort parser extracting a JSON object from LLM text output."""
    if not raw_text:
        return None
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None
