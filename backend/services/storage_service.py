"""Supabase Storage adapter for direct-to-storage large PDF uploads and recovery."""

from dataclasses import dataclass
import logging
from typing import Any, Optional

from backend.config import get_settings
from backend.database.supabase_client import (
    get_optional_supabase_client,
    sanitize_supabase_error,
)

logger = logging.getLogger("pagewise.storage")


@dataclass(frozen=True)
class SignedUploadTarget:
    """Presigned direct-to-storage upload metadata for a user PDF."""

    document_id: str
    storage_path: str
    signed_url: str
    token: str = ""


class StorageServiceError(RuntimeError):
    """Raised when persistent object storage is unavailable or rejects an operation."""


class SupabasePDFStorage:
    """Manages private PDF objects in Supabase Storage when configured."""

    def __init__(self, client: Optional[Any] = None, bucket: Optional[str] = None) -> None:
        settings = get_settings()
        self._client = client
        self._bucket = (bucket or settings.supabase_storage_bucket or "pagewise-pdfs").strip()
        self._bucket_checked = False

    def _sb(self) -> Optional[Any]:
        return self._client if self._client is not None else get_optional_supabase_client()

    @property
    def is_available(self) -> bool:
        return self._sb() is not None

    @staticmethod
    def object_path(session_id: str, document_id: str) -> str:
        return f"{session_id}/{document_id}.pdf"

    def _ensure_bucket(self, sb: Any) -> None:
        if self._bucket_checked:
            return
        try:
            buckets = sb.storage.list_buckets() or []
            existing_names = {
                getattr(b, "name", None) or (b.get("name") if isinstance(b, dict) else None)
                for b in buckets
            }
            if self._bucket not in existing_names:
                sb.storage.create_bucket(
                    self._bucket,
                    options={"public": False},
                )
            self._bucket_checked = True
        except Exception as exc:
            # Bucket may already exist even if list_buckets lacks admin scope; log and proceed.
            logger.debug("Bucket check skipped for %s: %s", self._bucket, sanitize_supabase_error(exc))
            self._bucket_checked = True

    def create_signed_upload(self, session_id: str, document_id: str) -> SignedUploadTarget:
        sb = self._sb()
        if sb is None:
            raise StorageServiceError(
                "Persistent PDF object storage is not configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY."
            )
        storage_path = self.object_path(session_id, document_id)
        self._ensure_bucket(sb)
        try:
            res = sb.storage.from_(self._bucket).create_signed_upload_url(storage_path)
        except Exception as exc:
            raise StorageServiceError(
                f"Failed to prepare direct PDF upload URL: {sanitize_supabase_error(exc)}"
            ) from exc

        if isinstance(res, dict):
            signed_url = str(res.get("signed_url") or res.get("signedUrl") or "").strip()
            token = str(res.get("token") or "").strip()
        else:
            signed_url = str(getattr(res, "signed_url", "") or getattr(res, "signedUrl", "")).strip()
            token = str(getattr(res, "token", "")).strip()

        if not signed_url:
            raise StorageServiceError("Supabase Storage did not return a signed upload URL.")

        return SignedUploadTarget(
            document_id=document_id,
            storage_path=storage_path,
            signed_url=signed_url,
            token=token,
        )

    def upload_pdf_bytes(self, session_id: str, document_id: str, content: bytes) -> bool:
        sb = self._sb()
        if sb is None or not content:
            return False
        storage_path = self.object_path(session_id, document_id)
        self._ensure_bucket(sb)
        try:
            sb.storage.from_(self._bucket).upload(
                path=storage_path,
                file=content,
                file_options={"content-type": "application/pdf", "upsert": "true"},
            )
            return True
        except Exception as exc:
            logger.warning(
                "Optional PDF object backup failed for %s: %s",
                storage_path,
                sanitize_supabase_error(exc),
            )
            return False

    def download_pdf_bytes(self, session_id: str, document_id: str) -> bytes:
        sb = self._sb()
        if sb is None:
            raise StorageServiceError("Persistent PDF object storage is not configured.")
        storage_path = self.object_path(session_id, document_id)
        try:
            data = sb.storage.from_(self._bucket).download(storage_path)
        except Exception as exc:
            raise StorageServiceError(
                f"Unable to retrieve uploaded PDF from storage: {sanitize_supabase_error(exc)}"
            ) from exc
        if not isinstance(data, (bytes, bytearray)):
            raise StorageServiceError("Downloaded storage object did not return binary PDF bytes.")
        return bytes(data)

    def delete_pdf_object(self, session_id: str, document_id: str) -> None:
        sb = self._sb()
        if sb is None:
            return
        storage_path = self.object_path(session_id, document_id)
        try:
            sb.storage.from_(self._bucket).remove([storage_path])
        except Exception as exc:
            logger.debug(
                "Storage object cleanup skipped for %s: %s",
                storage_path,
                sanitize_supabase_error(exc),
            )
