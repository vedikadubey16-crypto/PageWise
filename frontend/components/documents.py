"""My Documents management view: inspect, upload, replace, switch, and delete PDFs."""

from typing import Any, Optional

import streamlit as st

from frontend.api_client import BackendAPIError, PageWiseAPIClient
from frontend.components.upload_widget import (
    poll_document_until_ready,
    render_pdf_uploader,
)
from frontend.styles import format_file_size, status_pill_html


def render_documents_view(
    client: PageWiseAPIClient,
    documents: list[dict[str, Any]],
    active_doc: Optional[dict[str, Any]],
) -> None:
    """Render the My Documents management page."""
    st.markdown(
        '<div class="pw-header-title">My Documents</div>'
        '<div class="pw-header-sub">'
        "Manage PDFs uploaded in this session, inspect processing status, replace files, or remove indexed data."
        "</div>",
        unsafe_allow_html=True,
    )

    with st.expander("Upload a new PDF", expanded=not bool(documents)):
        render_pdf_uploader(client, key_prefix="my_docs")

    if not documents:
        st.info("No documents uploaded yet. Upload a PDF above to begin.")
        return

    for doc in documents:
        doc_id = doc["document_id"]
        is_active = active_doc and active_doc["document_id"] == doc_id
        with st.container(border=True):
            top_left, top_right = st.columns([3, 1.5])
            with top_left:
                title_suffix = " (Active)" if is_active else ""
                st.markdown(
                    f"**{doc['filename']}{title_suffix}** &nbsp; {status_pill_html(doc['status'])}",
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"Pages: {doc.get('page_count', 0)} • "
                    f"Chunks: {doc.get('chunk_count', 0)} • "
                    f"Size: {format_file_size(int(doc.get('file_size_bytes', 0)))}"
                )
                if doc.get("pdf_title"):
                    st.caption(f"PDF Title: {doc['pdf_title']}")
                if doc.get("error_detail"):
                    st.error(doc["error_detail"])
                elif doc.get("status") not in ("indexed", "failed"):
                    st.info(doc.get("status_message", "Processing..."))

            with top_right:
                b1, b2 = st.columns(2)
                with b1:
                    if st.button(
                        "Select",
                        key=f"select_doc_{doc_id}",
                        disabled=bool(is_active),
                        use_container_width=True,
                    ):
                        st.session_state["active_document_id"] = doc_id
                        st.rerun()
                with b2:
                    if st.button(
                        "Delete",
                        key=f"delete_doc_{doc_id}",
                        use_container_width=True,
                    ):
                        try:
                            client.delete_document(doc_id)
                            st.session_state.get("summary_cache", {}).pop(doc_id, None)
                            st.session_state.get("concepts_cache", {}).pop(doc_id, None)
                            if st.session_state.get("active_document_id") == doc_id:
                                st.session_state.pop("active_document_id", None)
                            st.rerun()
                        except BackendAPIError as exc:
                            st.error(f"Could not delete document: {exc}")

                if doc.get("status") not in ("indexed", "failed"):
                    if st.button("Refresh Status", key=f"refresh_{doc_id}", use_container_width=True):
                        poll_document_until_ready(client, doc_id, timeout_seconds=5)
                        st.rerun()

            with st.expander("Replace this PDF"):
                render_pdf_uploader(
                    client,
                    key_prefix=f"replace_{doc_id}",
                    replace_document_id=doc_id,
                )
