"""Stage 5 verification: frontend imports, Streamlit AppTest rendering, and navigation checks."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from frontend.api_client import PageWiseAPIClient

APP_PATH = Path(__file__).resolve().parent.parent / "frontend" / "app.py"


def test_frontend_modules_import_cleanly():
    import frontend.api_client  # noqa: F401
    import frontend.app  # noqa: F401
    import frontend.components.chat_view  # noqa: F401
    import frontend.components.dashboard  # noqa: F401
    import frontend.components.documents  # noqa: F401
    import frontend.components.settings_view  # noqa: F401
    import frontend.components.sidebar  # noqa: F401
    import frontend.components.summary_view  # noqa: F401
    import frontend.components.upload_widget  # noqa: F401
    import frontend.styles  # noqa: F401


def test_streamlit_app_renders_dashboard_and_nav_with_mocked_client(
    monkeypatch, sample_pdf_bytes: bytes
):
    """Verify Streamlit app executes cleanly across all navigation views without errors."""

    class _FakeClient(PageWiseAPIClient):
        def health(self):
            return {
                "status": "ok",
                "app_name": "PageWise API",
                "version": "1.0.0",
                "llm_provider": "groq",
                "groq_configured": True,
                "groq_model": "openai/gpt-oss-120b",
                "embedding_model": "all-MiniLM-L6-v2",
                "chunk_size": 1000,
                "chunk_overlap": 200,
                "retrieval_top_k": 5,
                "summary_batch_size": 6,
            }

        def list_documents(self):
            return [
                {
                    "document_id": "doc_ui_001",
                    "session_id": self.session_id,
                    "filename": "rag_guide.pdf",
                    "file_size_bytes": len(sample_pdf_bytes),
                    "page_count": 3,
                    "chunk_count": 3,
                    "status": "indexed",
                    "status_message": "Ready",
                }
            ]

        def get_chat_history(self, document_id: str):
            return []

    monkeypatch.setattr("frontend.api_client.PageWiseAPIClient", _FakeClient)

    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.run()
    assert not at.exception

    # Switch through sidebar radio pages to ensure no Streamlit key/widget errors occur.
    assert "Key Concepts" not in list(at.sidebar.radio[0].options)
    for page_name in ["My Documents", "Summary", "Chat with PDF", "Settings", "Dashboard"]:
        at.sidebar.radio[0].set_value(page_name).run()
        assert not at.exception

    # Verify Quick Access navigation button switches to Summary cleanly.
    at.button(key="qa_summary_btn").click().run()
    assert not at.exception
    assert at.sidebar.radio[0].value == "Summary"
