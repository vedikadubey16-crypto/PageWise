"""Tests verifying public landing page routes and React/Vite static assets without breaking RAG API."""

from pathlib import Path, PurePosixPath
from fnmatch import fnmatch

from fastapi.testclient import TestClient

from backend.config import PROJECT_ROOT, resolve_project_path
from backend.main import create_app


def _matches_vercelignore(rel_path: str, patterns: list[str]) -> bool:
    """Evaluate .gitignore-style ignore/negation rules for a repository-relative path."""
    ignored = False
    parts = PurePosixPath(rel_path).parts
    for raw in patterns:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        negate = line.startswith("!")
        pat = line[1:] if negate else line
        anchored = pat.startswith("/")
        pat = pat.lstrip("/")
        is_dir = pat.endswith("/")
        pat = pat.rstrip("/")

        matched = False
        if is_dir:
            if anchored:
                matched = rel_path == pat or rel_path.startswith(f"{pat}/")
            else:
                matched = pat in parts[:-1] or rel_path == pat
        elif anchored:
            matched = fnmatch(rel_path, pat)
        elif "/" in pat:
            matched = fnmatch(rel_path, pat)
        else:
            matched = any(fnmatch(segment, pat) for segment in parts)

        if matched:
            ignored = not negate
    return ignored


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

        for app_asset in (
            "/app-ui/assets/css/auth.css",
            "/app-ui/assets/css/dashboard.css",
            "/app-ui/assets/css/quiz.css",
            "/app-ui/assets/js/liquid-bg.js",
            "/app-ui/assets/js/login.js",
            "/app-ui/assets/js/verify-otp.js",
            "/app-ui/assets/js/dashboard.js",
            "/app-ui/assets/images/pagewise-mascot.gif",
            "/app-ui/assets/images/mascot-chat-calm.webp",
        ):
            assert client.get(app_asset).status_code == 200

        assert "/app-ui/assets/js/liquid-bg.js" in privacy.text
        assert "/app-ui/assets/js/liquid-bg.js" in terms.text
        assert "/app-ui/assets/js/liquid-bg.js" in client.get("/login").text
        assert "/app-ui/assets/js/liquid-bg.js" in client.get("/verify-otp").text


def test_vercelignore_preserves_landing_and_app_ui_assets():
    patterns = (PROJECT_ROOT / ".vercelignore").read_text(encoding="utf-8").splitlines()

    required_in_bundle = [
        "landing/index.html",
        "landing/privacy.html",
        "landing/terms.html",
        "landing/assets/pagewise-landing.js",
        "landing/assets/pagewise-landing.css",
        "landing/assets/liquid-texture.webp",
        "app_ui/login.html",
        "app_ui/verify-otp.html",
        "app_ui/dashboard.html",
        "app_ui/assets/css/dashboard.css",
        "app_ui/assets/js/dashboard.js",
        "app_ui/assets/images/pagewise-mascot.gif",
        "backend/main.py",
    ]
    for path in required_in_bundle:
        assert not _matches_vercelignore(path, patterns), f"{path} is unexpectedly excluded by .vercelignore"

    excluded_dev_paths = [
        "index.html",
        "src/App.tsx",
        "public/assets/liquid-texture.webp",
        "package.json",
        "tests/test_landing_routes.py",
        "data/sample.pdf",
        "chroma_db/chroma.sqlite3",
        ".env",
    ]
    for path in excluded_dev_paths:
        assert _matches_vercelignore(path, patterns), f"{path} should be excluded by .vercelignore"


def test_static_paths_resolve_independently_of_cwd(monkeypatch, tmp_path: Path, isolated_env):
    monkeypatch.chdir(tmp_path)
    assert resolve_project_path("landing", "index.html") == PROJECT_ROOT / "landing" / "index.html"
    assert resolve_project_path("app_ui", "assets") == PROJECT_ROOT / "app_ui" / "assets"

    app = create_app()
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/login").status_code == 200
        assert client.get("/landing/assets/pagewise-landing.css").status_code == 200
        assert client.get("/app-ui/assets/css/dashboard.css").status_code == 200


def test_missing_html_asset_returns_clean_500(monkeypatch, tmp_path: Path, isolated_env):
    from backend.routes import landing as landing_route

    monkeypatch.setattr(landing_route, "LANDING_DIR", tmp_path / "missing_landing")
    monkeypatch.setattr(landing_route, "resolve_project_path", lambda *parts: tmp_path.joinpath(*parts))

    app = create_app()
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 500
        assert "landing/index.html" in resp.json()["detail"]
