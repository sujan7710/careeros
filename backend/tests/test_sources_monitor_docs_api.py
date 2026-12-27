"""API integration tests for sources CRUD, monitoring endpoints, and documents."""

from fastapi.testclient import TestClient


def test_sources_crud_and_checks_endpoints(client: TestClient) -> None:
    create_payload = {
        "name": "Example Test Source",
        "organization": "Example Org",
        "pipeline": "PRIVATE",
        "source_type": "PRIVATE_JOB_BOARD",
        "connector_type": "GREENHOUSE",
        "category": "PRIVATE",
        "base_url": "https://boards-api.greenhouse.io/v1/boards/example/jobs?content=true",
        "config_json": {"board_token": "example"},
    }
    created = client.post("/api/v1/sources", json=create_payload)
    assert created.status_code == 201
    source_id = created.json()["id"]

    # Duplicate rejected with 409
    dup = client.post("/api/v1/sources", json=create_payload)
    assert dup.status_code == 409

    # Get single source
    fetched = client.get(f"/api/v1/sources/{source_id}")
    assert fetched.status_code == 200
    assert fetched.json()["connector_type"] == "GREENHOUSE"

    # Patch source
    patched = client.patch(
        f"/api/v1/sources/{source_id}",
        json={"is_active": False, "review_status": "PAUSED", "check_interval_minutes": 720},
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False
    assert patched.json()["review_status"] == "PAUSED"
    assert patched.json()["check_interval_minutes"] == 720

    # Checks history starts empty
    checks = client.get(f"/api/v1/sources/{source_id}/checks")
    assert checks.status_code == 200
    assert checks.json()["total"] == 0


def test_monitor_and_documents_endpoints(client: TestClient) -> None:
    status_res = client.get("/api/v1/monitor/status")
    assert status_res.status_code == 200
    assert status_res.json()["total_sources"] == 0
    assert status_res.json()["ocr_required_documents"] == 0

    runs_res = client.get("/api/v1/monitor/runs")
    assert runs_res.status_code == 200
    assert runs_res.json()["total"] == 0

    docs_res = client.get("/api/v1/documents")
    assert docs_res.status_code == 200
    assert docs_res.json()["total"] == 0

