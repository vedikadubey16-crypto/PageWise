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


def test_settings_handles_blank_numeric_env_vars_and_auth_placeholders(monkeypatch):
    from backend.config import Settings, get_settings

    monkeypatch.setenv("SMTP_PORT", "")
    monkeypatch.setenv("CHUNK_SIZE", "")
    monkeypatch.setenv("AUTH_SECRET_KEY", "your_auth_secret_key")
    get_settings.cache_clear()

    s = Settings(_env_file=None)
    assert s.smtp_port == 587
    assert s.chunk_size == 1000
    assert s.is_auth_secret_configured is False
    get_settings.cache_clear()
