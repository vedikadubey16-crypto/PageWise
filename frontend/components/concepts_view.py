"""Key Concepts, Definitions, Terminology, and Takeaways view."""

import html
from typing import Any, Optional

import streamlit as st

from frontend.api_client import BackendAPIError, PageWiseAPIClient
from frontend.components.upload_widget import render_document_header_bar


def _concepts_to_markdown(doc_name: str, data: dict[str, Any]) -> str:
    lines = [f"# Key Concepts & Takeaways — {doc_name}", ""]
    if data.get("important_topics"):
        lines.append("## Important Topics")
        for topic in data["important_topics"]:
            lines.append(f"- {topic}")
        lines.append("")

    if data.get("key_concepts"):
        lines.append("## Key Concepts & Definitions")
        for item in data["key_concepts"]:
            pages = ", ".join(str(p) for p in item.get("pages", []))
            suffix = f" (Pages: {pages})" if pages else ""
            lines.append(f"- **{item['term']}**{suffix}: {item['definition']}")
        lines.append("")

    if data.get("important_terminology"):
        lines.append("## Important Terminology")
        for item in data["important_terminology"]:
            pages = ", ".join(str(p) for p in item.get("pages", []))
            suffix = f" (Pages: {pages})" if pages else ""
            lines.append(f"- **{item['term']}**{suffix}: {item['definition']}")
        lines.append("")

    if data.get("main_takeaways"):
        lines.append("## Main Takeaways")
        for takeaway in data["main_takeaways"]:
            lines.append(f"- {takeaway}")
    return "\n".join(lines)


def render_concepts_view(
    client: PageWiseAPIClient,
    active_doc: Optional[dict[str, Any]],
    key_prefix: str = "concepts",
    embedded: bool = False,
) -> None:
    """Render extracted topics, key concepts, terminology, and takeaways."""
    if not embedded:
        st.markdown(
            '<div class="pw-header-title">Key Concepts & Important Points</div>'
            '<div class="pw-header-sub">'
            "Extract core topics, definitions, terminology, and takeaways directly from your PDF."
            "</div>",
            unsafe_allow_html=True,
        )

    if active_doc is None:
        st.info("Upload and select a PDF document first to extract key concepts.")
        return

    if not embedded:
        render_document_header_bar(active_doc)

    if active_doc.get("status") != "indexed":
        st.warning("This document must finish indexing before extracting concepts.")
        return

    doc_id = active_doc["document_id"]
    concepts_cache = st.session_state.setdefault("concepts_cache", {})
    cached = concepts_cache.get(doc_id)

    btn_label = "Re-extract Key Concepts" if cached else "Extract Key Concepts"
    if st.button(btn_label, type="primary", key=f"{key_prefix}_btn_{doc_id}"):
        batch_size = st.session_state.get("setting_batch_size")
        with st.spinner("Analyzing document batches to extract concepts and terminology..."):
            try:
                cached = client.extract_concepts(document_id=doc_id, batch_size=batch_size)
                concepts_cache[doc_id] = cached
            except BackendAPIError as exc:
                st.error(f"Concept extraction failed: {exc}")
                return

    if not cached:
        st.info(
            f"Click **Extract Key Concepts** to analyze **{active_doc['filename']}**."
        )
        return

    st.caption(
        f"Analyzed **{cached.get('chunks_processed', 0)}** chunks across "
        f"**{cached.get('batches_processed', 0)}** batches."
    )

    topics = cached.get("important_topics") or []
    if topics:
        st.markdown("#### Important Topics")
        chips_html = "".join(
            f'<span class="pw-topic-chip">{html.escape(str(t))}</span>' for t in topics
        )
        st.markdown(chips_html, unsafe_allow_html=True)
        st.write("")

    col_left, col_right = st.columns(2, gap="large")
    with col_left:
        st.markdown("#### Key Concepts & Definitions")
        concepts = cached.get("key_concepts") or []
        if not concepts:
            st.caption("No explicit concept definitions extracted.")
        for item in concepts:
            with st.container(border=True):
                pages = ", ".join(str(p) for p in item.get("pages", []))
                page_badge = (
                    f' <span class="pw-page-badge">Page {pages}</span>' if pages else ""
                )
                st.markdown(f"**{item['term']}**{page_badge}", unsafe_allow_html=True)
                st.write(item.get("definition", ""))

    with col_right:
        st.markdown("#### Important Terminology")
        terms = cached.get("important_terminology") or []
        if not terms:
            st.caption("No specialized terminology extracted.")
        for item in terms:
            with st.container(border=True):
                pages = ", ".join(str(p) for p in item.get("pages", []))
                page_badge = (
                    f' <span class="pw-page-badge">Page {pages}</span>' if pages else ""
                )
                st.markdown(f"**{item['term']}**{page_badge}", unsafe_allow_html=True)
                st.write(item.get("definition", ""))

    takeaways = cached.get("main_takeaways") or []
    if takeaways:
        st.markdown("#### Main Takeaways")
        with st.container(border=True):
            for idx, item in enumerate(takeaways, start=1):
                st.markdown(f"{idx}. {item}")

    md_export = _concepts_to_markdown(active_doc["filename"], cached)
    st.download_button(
        label="Download Concepts (.md)",
        data=md_export,
        file_name=f"{active_doc['filename'].rsplit('.', 1)[0]}_concepts.md",
        mime="text/markdown",
        key=f"{key_prefix}_dl_{doc_id}",
    )
