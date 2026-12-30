"""Tests verifying public landing page routes and React/Vite static assets without breaking RAG API."""

from fastapi.testclient import TestClient

from backend.main import create_app


def test_landing_routes_and_static_assets(isolated_env):
    app = create_app()
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "PageWise" in home.text
        assert "/landing/assets/pagewise-landing.js" in home.text
        assert "/landing/assets/pagewise-landing.css" in home.text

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

        bundle_js = client.get("/landing/assets/pagewise-landing.js")
        assert bundle_js.status_code == 200
        assert "Turn Your PDFs Into" in bundle_js.text
        assert "Knowledge" in bundle_js.text
        assert "AI-POWERED PDF LEARNING ASSISTANT" in bundle_js.text
        assert "Start Learning Free" in bundle_js.text
        assert "Watch Demo" not in bundle_js.text

        bundle_css = client.get("/landing/assets/pagewise-landing.css")
        assert bundle_css.status_code == 200
        assert "anim-core-pulse" in bundle_css.text

        liquid_tex = client.get("/landing/assets/liquid-texture.webp")
        assert liquid_tex.status_code == 200
        assert len(liquid_tex.content) > 10000

        for shared_css in ("tokens.css", "base.css", "legal.css"):
            assert client.get(f"/landing/assets/css/{shared_css}").status_code == 200

        assert client.get("/app-ui/assets/js/liquid-bg.js").status_code == 200
        assert "/app-ui/assets/js/liquid-bg.js" in privacy.text
        assert "/app-ui/assets/js/liquid-bg.js" in terms.text
        assert "/app-ui/assets/js/liquid-bg.js" in client.get("/login").text
        assert "/app-ui/assets/js/liquid-bg.js" in client.get("/verify-otp").text
