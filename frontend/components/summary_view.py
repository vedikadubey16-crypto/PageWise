"""Summary generation and structured display view."""

from typing import Any, Optional

import streamlit as st

from frontend.api_client import BackendAPIError, PageWiseAPIClient
from frontend.components.upload_widget import render_document_header_bar

_SUMMARY_MODES = {
    "complete": "Complete Document Summary",
    "section": "Chapter / Section-wise Summary",
    "short": "Short Summary",
    "detailed": "Detailed Summary",
    "important_points": "Important Points",
}


def render_summary_view(
    client: PageWiseAPIClient,
    active_doc: Optional[dict[str, Any]],
    key_prefix: str = "summary",
    embedded: bool = False,
) -> None:
    """Render the RAG-based document summarization interface."""
    if not embedded:
        st.markdown(
            '<div class="pw-header-title">Document Summary</div>'
            '<div class="pw-header-sub">'
            "Generate structured summaries via controlled batch map-reduce RAG over your indexed PDF chunks."
            "</div>",
            unsafe_allow_html=True,
        )

    if active_doc is None:
        st.info("Upload and select a PDF document first to generate a summary.")
        return

    if not embedded:
        render_document_header_bar(active_doc)

    if active_doc.get("status") != "indexed":
        st.warning("This document must finish indexing before generating summaries.")
        return

    doc_id = active_doc["document_id"]
    summary_cache = st.session_state.setdefault("summary_cache", {}).setdefault(doc_id, {})

    c1, c2 = st.columns([2.2, 1.0])
    with c1:
        summary_type = st.selectbox(
            "Summary Format",
            options=list(_SUMMARY_MODES.keys()),
            format_func=lambda k: _SUMMARY_MODES[k],
            key=f"{key_prefix}_mode_{doc_id}",
        )
    with c2:
        st.write("")
        st.write("")
        has_cached = summary_type in summary_cache
        generate_clicked = st.button(
            "Regenerate Summary" if has_cached else "Generate Summary",
            type="primary",
            key=f"{key_prefix}_gen_{doc_id}",
            use_container_width=True,
        )

    if generate_clicked:
        batch_size = st.session_state.get("setting_batch_size")
        with st.spinner("Processing document chunks in batches and synthesizing summary..."):
            try:
                result = client.generate_summary(
                    document_id=doc_id,
                    summary_type=summary_type,
                    batch_size=batch_size,
                )
                summary_cache[summary_type] = result
            except BackendAPIError as exc:
                st.error(f"Summarization error: {exc}")
                return

    cached = summary_cache.get(summary_type)
    if not cached:
        st.info(
            f"Choose a format above and click **Generate Summary** to run the RAG pipeline on **{active_doc['filename']}**."
        )
        return

    st.caption(
        f"Processed **{cached.get('chunks_processed', 0)}** chunks across "
        f"**{cached.get('batches_processed', 0)}** batches • "
        f"Pages covered: {', '.join(str(p) for p in cached.get('pages_covered', [])) or 'N/A'}"
    )

    sections = cached.get("sections") or []
    if summary_type == "section" and sections:
        for sec in sections:
            with st.container(border=True):
                header = sec.get("title", "Section")
                if sec.get("page_range"):
                    header += f" ({sec['page_range']})"
                st.markdown(f"#### {header}")
                st.markdown(sec.get("summary", ""))
    else:
        with st.container(border=True):
            st.markdown(cached.get("content", ""))

    st.download_button(
        label="Download Summary (.md)",
        data=cached.get("content", ""),
        file_name=f"{active_doc['filename'].rsplit('.', 1)[0]}_{summary_type}_summary.md",
        mime="text/markdown",
        key=f"{key_prefix}_dl_{doc_id}_{summary_type}",
    )
