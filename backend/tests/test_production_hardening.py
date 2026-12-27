"""Milestone 8 tests: production config validation, health probes, security headers, metrics, and SSRF guard."""

import pytest

from app.collectors.base import CollectorError
from app.collectors.http_client import validate_public_url
from app.core.config import Settings


def test_production_settings_validation_rejects_insecure_defaults() -> None:
    bad = Settings(
        app_env="production",
        debug=True,
        auth_cookie_secure=False,
        auth_csrf_enabled=False,
        cors_origins="*",
        database_url="postgresql+psycopg://careeros:careeros_dev_password@localhost:5432/careeros",
        llm_provider="openai",
        llm_api_key="",
    )
    errs = bad.validate_production_settings()
    assert len(errs) >= 5
    assert any("DEBUG" in e for e in errs)
    assert any("CORS_ORIGINS" in e for e in errs)
    assert any("DATABASE_URL" in e for e in errs)
    assert any("LLM_API_KEY" in e for e in errs)

    good = Settings(
        app_env="production",
        debug=False,
        auth_cookie_secure=True,
        auth_csrf_enabled=True,
        cors_origins="https://careeros.example.com",
        database_url="postgresql+psycopg://careeros:UniqueStrongProdPass99@postgres:5432/careeros",
        llm_provider="none",
    )
    assert good.validate_production_settings() == []


def test_health_probes_security_headers_and_metrics(anon_client) -> None:
    live = anon_client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"
    assert live.headers["x-content-type-options"] == "nosniff"
    assert live.headers["x-frame-options"] == "DENY"
    assert live.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "x-request-id" in live.headers

    ready = anon_client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "up"

    metrics = anon_client.get("/api/v1/metrics")
    assert metrics.status_code == 200
    assert "careeros_http_requests_total" in metrics.text
    assert 'dependency="postgresql"' in metrics.text


@pytest.mark.parametrize(
    "blocked_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file",
        "http://localhost:8000/api/v1/health",
        "http://127.0.0.1:5432/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.1/admin",
        "http://postgres.internal:5432/",
    ],
)
def test_ssrf_guard_blocks_internal_and_non_http_urls(blocked_url: str) -> None:
    with pytest.raises(CollectorError):
        validate_public_url(blocked_url)

