"""Shared PDF upload and live processing status polling component."""

import html
import time
from typing import Any, Optional

import streamlit as st

from frontend.api_client import BackendAPIError, PageWiseAPIClient
from frontend.styles import format_file_size, status_pill_html

_TERMINAL_STATES = {"indexed", "failed"}
_PROGRESS_MAP = {
    "pending": 0.15,
    "extracting": 0.35,
    "chunking": 0.55,
    "embedding": 0.80,
    "indexed": 1.0,
    "failed": 1.0,
}


def poll_document_until_ready(
    client: PageWiseAPIClient,
    document_id: str,
    timeout_seconds: int = 120,
) -> dict[str, Any]:
    """Poll backend status endpoint with a live progress indicator until indexed or failed."""
    progress_bar = st.progress(0.1, text="Queued for processing...")
    status_box = st.empty()
    deadline = time.time() + timeout_seconds

    latest = client.get_document_status(document_id)
    while latest.get("status") not in _TERMINAL_STATES and time.time() < deadline:
        state = latest.get("status", "pending")
        msg = latest.get("status_message") or f"Status: {state}"
        progress_bar.progress(_PROGRESS_MAP.get(state, 0.25), text=msg)
        status_box.caption(f"Processing `{latest.get('filename', 'PDF')}` — {msg}")
        time.sleep(0.5)
        latest = client.get_document_status(document_id)

    final_state = latest.get("status")
    if final_state == "indexed":
        progress_bar.progress(1.0, text="Document indexed and ready!")
        status_box.success(
            f"Indexed **{latest['filename']}** "
            f"({latest.get('page_count', 0)} pages, {latest.get('chunk_count', 0)} chunks)."
        )
    elif final_state == "failed":
        progress_bar.empty()
        detail = latest.get("error_detail") or latest.get("status_message") or "Unknown error."
        status_box.error(f"Processing failed: {detail}")
    else:
        status_box.warning("Processing is still running in the background. Refresh shortly.")
    return latest


def render_pdf_uploader(
    client: PageWiseAPIClient,
    key_prefix: str = "main",
    replace_document_id: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Render PDF uploader and handle upload or replacement with live status tracking."""
    label = (
        "Select replacement PDF file"
        if replace_document_id
        else "Upload a PDF document to turn it into an interactive learning workspace"
    )
    uploaded_file = st.file_uploader(
        label,
        type=["pdf"],
        accept_multiple_files=False,
        key=f"{key_prefix}_pdf_uploader",
    )

    if uploaded_file is None:
        return None

    file_bytes = uploaded_file.getvalue()
    st.caption(
        f"Selected: **{uploaded_file.name}** ({format_file_size(len(file_bytes))})"
    )

    button_label = "Replace & Re-index PDF" if replace_document_id else "Process & Index PDF"
    if st.button(
        button_label,
        type="primary",
        key=f"{key_prefix}_process_btn",
        use_container_width=True,
    ):
        try:
            if replace_document_id:
                created = client.replace_document(
                    document_id=replace_document_id,
                    filename=uploaded_file.name,
                    file_bytes=file_bytes,
                    process_async=True,
                )
                # Clear cached client-side summaries/concepts for replaced document.
                st.session_state.get("summary_cache", {}).pop(replace_document_id, None)
                st.session_state.get("concepts_cache", {}).pop(replace_document_id, None)
            else:
                created = client.upload_document(
                    filename=uploaded_file.name,
                    file_bytes=file_bytes,
                    process_async=True,
                )

            final_doc = poll_document_until_ready(client, created["document_id"])
            if final_doc.get("status") == "indexed":
                st.session_state["active_document_id"] = final_doc["document_id"]
            st.rerun()
        except BackendAPIError as exc:
            st.error(f"Upload failed: {exc}")
    return None


def render_document_header_bar(doc: dict[str, Any]) -> None:
    """Render active document identity, basic info, and status pill."""
    pill = status_pill_html(doc.get("status", "pending"))
    size_str = format_file_size(int(doc.get("file_size_bytes", 0)))
    safe_name = html.escape(str(doc.get("filename", "Untitled.pdf")))
    st.markdown(
        f"""
        <div class="pw-card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div>
                    <div class="pw-card-title">{safe_name}</div>
                    <div class="pw-card-muted">
                        Pages: <b>{doc.get("page_count", 0)}</b> &nbsp;•&nbsp;
                        Chunks: <b>{doc.get("chunk_count", 0)}</b> &nbsp;•&nbsp;
                        Size: <b>{size_str}</b>
                    </div>
                </div>
                <div>{pill}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
