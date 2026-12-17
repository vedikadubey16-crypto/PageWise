"""Stage 1 verification tests: config and health endpoint."""

from fastapi.testclient import TestClient

from backend.main import create_app


def test_health_endpoint_does_not_leak_secrets(isolated_env):
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_name"] == "PageWise API"
    assert payload["embedding_model"] == "all-MiniLM-L6-v2"
    assert payload["llm_provider"] == "groq"
    assert payload["groq_configured"] is True
    assert payload["groq_model"] == "openai/gpt-oss-120b"
    assert "groq_api_key" not in payload
    assert "test_groq_key_placeholder" not in str(payload)
