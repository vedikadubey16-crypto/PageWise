"""Settings view: model/RAG inspection (no secrets exposed) and session controls."""

from typing import Any, Optional
from uuid import uuid4

import streamlit as st


def render_settings_view(health: Optional[dict[str, Any]]) -> None:
    """Render runtime configuration and session isolation controls."""
    st.markdown(
        '<div class="pw-header-title">Settings</div>'
        '<div class="pw-header-sub">'
        "Inspect active RAG parameters, adjust session retrieval depth, or start a fresh isolated session."
        "</div>",
        unsafe_allow_html=True,
    )

    col_sys, col_rag = st.columns(2, gap="large")

    with col_sys:
        st.markdown("#### Backend & Model Configuration")
        with st.container(border=True):
            if health:
                groq_status = "Configured" if health.get("groq_configured") else "Missing (set GROQ_API_KEY in .env)"
                st.markdown(f"- **API Status:** `{health.get('status', 'unknown')}`")
                st.markdown(f"- **Groq API Key:** `{groq_status}`")
                st.markdown(f"- **LLM Model (`GROQ_MODEL`):** `{health.get('groq_model')}`")
                st.markdown(f"- **Embedding Model:** `{health.get('embedding_model')}`")
                st.markdown(
                    f"- **Chunking:** `{health.get('chunk_size')}` chars / "
                    f"`{health.get('chunk_overlap')}` overlap"
                )
            else:
                st.error("Backend is offline. Start FastAPI with `uvicorn backend.main:app --reload`.")

    with col_rag:
        st.markdown("#### Session RAG Preferences")
        with st.container(border=True):
            default_k = int(health.get("retrieval_top_k", 5)) if health else 5
            default_batch = int(health.get("summary_batch_size", 6)) if health else 6

            top_k = st.slider(
                "Retrieved Chunks per Question (top_k)",
                min_value=1,
                max_value=15,
                value=int(st.session_state.get("setting_top_k", default_k)),
            )
            batch_size = st.slider(
                "Chunks per Summarization Batch",
                min_value=2,
                max_value=15,
                value=int(st.session_state.get("setting_batch_size", default_batch)),
            )
            st.session_state["setting_top_k"] = top_k
            st.session_state["setting_batch_size"] = batch_size
            st.caption("Applied immediately to Chat with PDF, Summary, and Key Concepts.")

    st.markdown("#### Session Isolation")
    with st.container(border=True):
        st.caption(
            "Every browser session has an isolated workspace and ChromaDB filter. "
            "Documents uploaded in one session never appear in another."
        )
        st.code(st.session_state.get("session_id", ""), language=None)
        if st.button("Start Fresh Session", type="secondary"):
            st.session_state["session_id"] = f"pw_{uuid4().hex[:16]}"
            st.session_state.pop("active_document_id", None)
            st.session_state["summary_cache"] = {}
            st.session_state["concepts_cache"] = {}
            st.session_state["pending_page"] = "Dashboard"
            st.rerun()
