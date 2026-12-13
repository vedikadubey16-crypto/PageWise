"""Typed HTTP client communicating with the PageWise FastAPI backend."""

import os
from typing import Any, Optional

import requests
from dotenv import load_dotenv

load_dotenv()

DEFAULT_BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


class BackendAPIError(Exception):
    """Raised when the FastAPI backend returns an error or cannot be reached."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class PageWiseAPIClient:
    """Session-scoped HTTP client for PageWise backend endpoints."""

    def __init__(self, session_id: str, base_url: str = DEFAULT_BACKEND_URL) -> None:
        self.session_id = session_id
        self.base_url = base_url.rstrip("/")
        self._http = requests.Session()
        self._http.headers.update({"X-Session-ID": session_id})

    def _request(
        self,
        method: str,
        path: str,
        timeout: int = 120,
        **kwargs: Any,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            resp = self._http.request(method, url, timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            raise BackendAPIError(
                f"Unable to reach PageWise backend at {self.base_url}. "
                f"Ensure FastAPI is running. ({exc})"
            ) from exc

        if resp.status_code >= 400:
            detail = f"Request failed with status {resp.status_code}."
            try:
                body = resp.json()
                if isinstance(body, dict) and body.get("detail"):
                    detail = str(body["detail"])
            except ValueError:
                if resp.text:
                    detail = resp.text
            raise BackendAPIError(detail, status_code=resp.status_code)

        return resp.json()

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/api/health", timeout=5)

    def list_documents(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/api/documents", timeout=15)
        return data.get("documents", [])

    def upload_document(
        self,
        filename: str,
        file_bytes: bytes,
        process_async: bool = True,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/documents/upload",
            params={"process_async": str(process_async).lower()},
            files={"file": (filename, file_bytes, "application/pdf")},
            timeout=180,
        )

    def replace_document(
        self,
        document_id: str,
        filename: str,
        file_bytes: bytes,
        process_async: bool = True,
    ) -> dict[str, Any]:
        return self._request(
            "PUT",
            f"/api/documents/{document_id}/replace",
            params={"process_async": str(process_async).lower()},
            files={"file": (filename, file_bytes, "application/pdf")},
            timeout=180,
        )

    def get_document_status(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/documents/{document_id}/status", timeout=15)

    def delete_document(self, document_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/documents/{document_id}", timeout=30)

    def chat(
        self,
        document_id: str,
        question: str,
        top_k: Optional[int] = None,
        include_history: bool = True,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "document_id": document_id,
            "question": question,
            "include_history": include_history,
        }
        if top_k is not None:
            payload["top_k"] = top_k
        return self._request("POST", "/api/chat", json=payload, timeout=120)

    def get_chat_history(self, document_id: str) -> list[dict[str, Any]]:
        data = self._request("GET", f"/api/chat/{document_id}/history", timeout=15)
        return data.get("messages", [])

    def clear_chat_history(self, document_id: str) -> list[dict[str, Any]]:
        data = self._request("DELETE", f"/api/chat/{document_id}/history", timeout=15)
        return data.get("messages", [])

    def generate_summary(
        self,
        document_id: str,
        summary_type: str,
        batch_size: Optional[int] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "document_id": document_id,
            "summary_type": summary_type,
        }
        if batch_size is not None:
            payload["batch_size"] = batch_size
        return self._request("POST", "/api/summary", json=payload, timeout=300)

    def extract_concepts(
        self,
        document_id: str,
        batch_size: Optional[int] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"document_id": document_id}
        if batch_size is not None:
            payload["batch_size"] = batch_size
        return self._request("POST", "/api/concepts", json=payload, timeout=300)
