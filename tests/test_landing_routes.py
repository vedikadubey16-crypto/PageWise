"""Tests verifying public landing page routes and static assets without breaking RAG API."""

from fastapi.testclient import TestClient

from backend.main import create_app


def test_landing_routes_and_static_assets(isolated_env):
    app = create_app()
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "Turn Your PDFs Into" in home.text
        assert "AI-POWERED PDF LEARNING ASSISTANT" in home.text

        privacy = client.get("/privacy")
        assert privacy.status_code == 200
        assert "Privacy Policy" in privacy.text

        terms = client.get("/terms")
        assert terms.status_code == 200
        assert "Terms of Service" in terms.text

        pub_cfg = client.get("/api/public-config")
        assert pub_cfg.status_code == 200
        cfg = pub_cfg.json()
        assert "app_url" in cfg
        assert "groq_api_key" not in cfg

        css = client.get("/landing/assets/css/sections.css")
        assert css.status_code == 200
        assert ".hero-section" in css.text

        js = client.get("/landing/assets/js/main.js")
        assert js.status_code == 200
        assert "initDemoModal" in js.text
