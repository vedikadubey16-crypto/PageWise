"""Sidebar navigation, branding, active document selector, and backend status."""

from typing import Any, Optional

import streamlit as st

NAV_ITEMS = [
    "Dashboard",
    "My Documents",
    "Summary",
    "Chat with PDF",
    "Key Concepts",
    "Settings",
]


def render_sidebar(
    documents: list[dict[str, Any]],
    active_doc: Optional[dict[str, Any]],
    health: Optional[dict[str, Any]],
) -> str:
    """Render sidebar navigation and return the selected page name."""
    with st.sidebar:
        st.markdown(
            """
            <div class="pw-brand">
                <div class="pw-logo-mark">PW</div>
                <div>
                    <div class="pw-brand-title">PageWise</div>
                    <div class="pw-brand-sub">AI PDF Learning Assistant</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        selected_page = st.radio(
            "Navigation",
            NAV_ITEMS,
            key="nav_radio",
            label_visibility="collapsed",
        )

        st.divider()
        st.caption("ACTIVE DOCUMENT")
        if documents:
            doc_options = {d["document_id"]: d for d in documents}
            doc_ids = list(doc_options.keys())
            current_id = (
                active_doc["document_id"]
                if active_doc and active_doc["document_id"] in doc_options
                else doc_ids[0]
            )
            chosen_id = st.selectbox(
                "Select PDF",
                options=doc_ids,
                index=doc_ids.index(current_id),
                format_func=lambda did: f"{doc_options[did]['filename']} ({doc_options[did]['status']})",
                label_visibility="collapsed",
            )
            st.session_state["active_document_id"] = chosen_id
            chosen = doc_options[chosen_id]
            st.caption(
                f"{chosen.get('page_count', 0)} pages • {chosen.get('chunk_count', 0)} chunks"
            )
        else:
            st.info("No PDF uploaded in this session yet.")

        st.divider()
        if health:
            model_name = health.get("groq_model", "Groq")
            if health.get("groq_configured"):
                st.success(f"Backend Ready • {model_name}", icon="✅")
            else:
                st.warning("Backend Online • Set GROQ_API_KEY in .env", icon="⚠️")
        else:
            st.error("Backend Offline", icon="🔌")

    return selected_page
