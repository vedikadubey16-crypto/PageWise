"""Main Streamlit entrypoint for PageWise."""

from pathlib import Path
import sys
from uuid import uuid4

import streamlit as st

# Ensure project root is importable when launched via `streamlit run frontend/app.py`.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from frontend.api_client import BackendAPIError, PageWiseAPIClient
from frontend.components.chat_view import render_chat_view
from frontend.components.concepts_view import render_concepts_view
from frontend.components.dashboard import render_dashboard
from frontend.components.documents import render_documents_view
from frontend.components.settings_view import render_settings_view
from frontend.components.sidebar import render_sidebar
from frontend.components.summary_view import render_summary_view
from frontend.styles import inject_styles

st.set_page_config(
    page_title="PageWise — AI PDF Learning Assistant",
    page_icon="📘",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _init_session_state() -> None:
    if "session_id" not in st.session_state:
        st.session_state["session_id"] = f"pw_{uuid4().hex[:16]}"
    if "nav_radio" not in st.session_state:
        st.session_state["nav_radio"] = "Dashboard"
    if "summary_cache" not in st.session_state:
        st.session_state["summary_cache"] = {}
    if "concepts_cache" not in st.session_state:
        st.session_state["concepts_cache"] = {}


def main() -> None:
    _init_session_state()
    inject_styles()

    if "pending_page" in st.session_state:
        st.session_state["nav_radio"] = st.session_state.pop("pending_page")

    client = PageWiseAPIClient(session_id=st.session_state["session_id"])

    health = None
    documents = []
    backend_error = None
    try:
        health = client.health()
        documents = client.list_documents()
    except BackendAPIError as exc:
        backend_error = str(exc)

    active_doc = None
    if documents:
        active_id = st.session_state.get("active_document_id")
        active_doc = next((d for d in documents if d["document_id"] == active_id), documents[0])
        st.session_state["active_document_id"] = active_doc["document_id"]

    selected_page = render_sidebar(documents=documents, active_doc=active_doc, health=health)

    if backend_error:
        st.error(backend_error)
        st.caption("Start the FastAPI server with: `uvicorn backend.main:app --reload`")
        if selected_page == "Settings":
            render_settings_view(health=None)
        return

    if selected_page == "Dashboard":
        render_dashboard(client=client, documents=documents, active_doc=active_doc)
    elif selected_page == "My Documents":
        render_documents_view(client=client, documents=documents, active_doc=active_doc)
    elif selected_page == "Summary":
        render_summary_view(client=client, active_doc=active_doc)
    elif selected_page == "Chat with PDF":
        render_chat_view(client=client, active_doc=active_doc)
    elif selected_page == "Key Concepts":
        render_concepts_view(client=client, active_doc=active_doc)
    elif selected_page == "Settings":
        render_settings_view(health=health)


if __name__ == "__main__":
    main()
