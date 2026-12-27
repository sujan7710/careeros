"""Health endpoint and root API tests."""

from fastapi.testclient import TestClient


def test_health_endpoint_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app_name"] == "CAREEROS"
    assert body["database"]["status"] == "connected"
    assert body["database"]["dialect"] == "sqlite"
    assert "timestamp_utc" in body
    assert response.headers.get("X-Request-ID")


def test_openapi_docs_accessible(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    openapi = client.get("/api/v1/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    for expected in (
        "/api/v1/health",
        "/api/v1/sources",
        "/api/v1/opportunities",
        "/api/v1/dashboard/summary",
        "/api/v1/profile",
    ):
        assert expected in paths

