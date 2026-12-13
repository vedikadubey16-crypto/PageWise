"""Chat With Your PDF view: grounded RAG Q&A with history and page citations."""

from typing import Any, Optional

import streamlit as st

from frontend.api_client import BackendAPIError, PageWiseAPIClient
from frontend.components.upload_widget import render_document_header_bar


def _render_sources(sources: list[dict[str, Any]]) -> None:
    if not sources:
        return
    pages = sorted({s["page_number"] for s in sources})
    page_summary = ", ".join(str(p) for p in pages)
    with st.expander(f"Source References (Pages: {page_summary})", expanded=False):
        for idx, src in enumerate(sources, start=1):
            st.markdown(
                f"**{idx}. {src['document_name']} — Page {src['page_number']}** "
                f"(Relevance: `{src['score']:.2f}` | Chunk `{src['chunk_id']}`)"
            )
            st.caption(src.get("excerpt", ""))


def render_chat_view(
    client: PageWiseAPIClient,
    active_doc: Optional[dict[str, Any]],
    key_prefix: str = "chat",
    embedded: bool = False,
) -> None:
    """Render the interactive grounded PDF Q&A chat interface."""
    if not embedded:
        st.markdown(
            '<div class="pw-header-title">Chat with PDF</div>'
            '<div class="pw-header-sub">'
            "Ask questions and follow-ups answered strictly from retrieved chunks with page references."
            "</div>",
            unsafe_allow_html=True,
        )

    if active_doc is None:
        st.info("Upload and select a PDF document first to start chatting.")
        return

    if not embedded:
        render_document_header_bar(active_doc)

    if active_doc.get("status") != "indexed":
        st.warning("This document must finish indexing before asking questions.")
        return

    doc_id = active_doc["document_id"]

    header_left, header_right = st.columns([3, 1])
    with header_left:
        st.caption(f"Grounded session chat for **{active_doc['filename']}**")
    with header_right:
        if st.button("Clear Chat", key=f"{key_prefix}_clear_{doc_id}", use_container_width=True):
            try:
                client.clear_chat_history(doc_id)
                st.rerun()
            except BackendAPIError as exc:
                st.error(f"Could not clear chat history: {exc}")

    try:
        messages = client.get_chat_history(doc_id)
    except BackendAPIError as exc:
        st.error(f"Unable to load chat history: {exc}")
        return

    if not messages:
        st.info(
            f"Ask anything about **{active_doc['filename']}** below. "
            "PageWise retrieves relevant excerpts and cites exact page numbers."
        )

    for msg in messages:
        role = msg.get("role", "assistant")
        with st.chat_message(role):
            st.markdown(msg.get("content", ""))
            if role == "assistant":
                _render_sources(msg.get("sources") or [])

    # Notice st.chat_input cannot be placed inside st.tabs() cleanly in older Streamlit versions
    # when multiple chat_inputs exist on a page; use a clean text_input form when embedded in tabs.
    if embedded:
        with st.form(key=f"{key_prefix}_form_{doc_id}", clear_on_submit=True):
            c_in, c_btn = st.columns([4, 1])
            with c_in:
                prompt = st.text_input(
                    "Ask a question",
                    placeholder=f"Ask a question about {active_doc['filename']}...",
                    label_visibility="collapsed",
                )
            with c_btn:
                submitted = st.form_submit_button("Ask", type="primary", use_container_width=True)
        question = prompt.strip() if submitted and prompt else ""
    else:
        raw_q = st.chat_input(
            f"Ask a question about {active_doc['filename']}...",
            key=f"{key_prefix}_input_{doc_id}",
        )
        question = raw_q.strip() if raw_q else ""

    if not question:
        return

    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Searching document chunks and generating grounded answer..."):
            try:
                top_k = st.session_state.get("setting_top_k")
                resp = client.chat(
                    document_id=doc_id,
                    question=question,
                    top_k=top_k,
                    include_history=True,
                )
                st.markdown(resp.get("answer", ""))
                if not resp.get("sufficient_context", True):
                    st.caption("No matching answer found in the uploaded document.")
                else:
                    _render_sources(resp.get("sources") or [])
            except BackendAPIError as exc:
                st.error(f"Chat request failed: {exc}")
                return
    st.rerun()
