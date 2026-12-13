"""Main Dashboard view: welcome, PDF upload, recent documents, quick cards, and workspace."""

from typing import Any, Optional

import streamlit as st

from frontend.api_client import PageWiseAPIClient
from frontend.components.chat_view import render_chat_view
from frontend.components.concepts_view import render_concepts_view
from frontend.components.summary_view import render_summary_view
from frontend.components.upload_widget import (
    render_document_header_bar,
    render_pdf_uploader,
)
from frontend.styles import format_file_size, status_pill_html


def render_dashboard(
    client: PageWiseAPIClient,
    documents: list[dict[str, Any]],
    active_doc: Optional[dict[str, Any]],
) -> None:
    """Render the PageWise main dashboard and document workspace."""
    st.markdown(
        '<div class="pw-header-title">Welcome to PageWise</div>'
        '<div class="pw-header-sub">'
        "Upload any PDF document to generate RAG-grounded summaries, ask questions with page citations, "
        "and extract key concepts."
        "</div>",
        unsafe_allow_html=True,
    )

    col_upload, col_recent = st.columns([1.15, 1.0], gap="large")

    with col_upload:
        st.markdown("#### Upload PDF")
        with st.container(border=True):
            render_pdf_uploader(client, key_prefix="dashboard")

    with col_recent:
        st.markdown("#### Recently Uploaded Documents")
        with st.container(border=True):
            if not documents:
                st.caption(
                    "Your uploaded PDFs appear here. Documents are strictly scoped to your current browser session."
                )
            else:
                for doc in documents[:4]:
                    c1, c2 = st.columns([3, 1])
                    with c1:
                        st.markdown(
                            f"**{doc['filename']}** {status_pill_html(doc['status'])}",
                            unsafe_allow_html=True,
                        )
                        st.caption(
                            f"{doc.get('page_count', 0)} pages • "
                            f"{doc.get('chunk_count', 0)} chunks • "
                            f"{format_file_size(int(doc.get('file_size_bytes', 0)))}"
                        )
                    with c2:
                        is_active = active_doc and active_doc["document_id"] == doc["document_id"]
                        btn_label = "Active" if is_active else "Open"
                        if st.button(
                            btn_label,
                            key=f"dash_select_{doc['document_id']}",
                            disabled=bool(is_active),
                            use_container_width=True,
                        ):
                            st.session_state["active_document_id"] = doc["document_id"]
                            st.rerun()

    st.markdown("#### Quick Access")
    q1, q2, q3 = st.columns(3, gap="medium")
    with q1:
        with st.container(border=True):
            st.markdown("**Document Summary**")
            st.caption("Complete, section-wise, short, detailed, and key points via batch RAG.")
            if st.button("Open Summary", key="qa_summary_btn", use_container_width=True):
                st.session_state["pending_page"] = "Summary"
                st.rerun()
    with q2:
        with st.container(border=True):
            st.markdown("**Chat with PDF**")
            st.caption("Ask follow-up questions grounded in retrieved chunks with page citations.")
            if st.button("Open Chat", key="qa_chat_btn", use_container_width=True):
                st.session_state["pending_page"] = "Chat with PDF"
                st.rerun()
    with q3:
        with st.container(border=True):
            st.markdown("**Key Concepts**")
            st.caption("Extract important topics, definitions, terminology, and takeaways.")
            if st.button("Open Concepts", key="qa_concepts_btn", use_container_width=True):
                st.session_state["pending_page"] = "Key Concepts"
                st.rerun()

    if active_doc is not None:
        st.divider()
        st.markdown("#### Document Workspace")
        render_document_header_bar(active_doc)
        if active_doc.get("status") == "indexed":
            tab_summary, tab_chat, tab_concepts = st.tabs(
                ["Summary", "Chat", "Key Concepts"]
            )
            with tab_summary:
                render_summary_view(client, active_doc, key_prefix="ws_sum", embedded=True)
            with tab_chat:
                render_chat_view(client, active_doc, key_prefix="ws_chat", embedded=True)
            with tab_concepts:
                render_concepts_view(client, active_doc, key_prefix="ws_con", embedded=True)
        elif active_doc.get("status") == "failed":
            st.error(
                active_doc.get("error_detail")
                or "This document failed processing. Replace or delete it in My Documents."
            )
        else:
            st.info(active_doc.get("status_message") or "Document is still processing...")
