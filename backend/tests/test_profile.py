"""Tests for editable candidate profile endpoints."""

from fastapi.testclient import TestClient


def test_get_creates_blank_profile_without_hardcoded_pii(client: TestClient) -> None:
    res = client.get("/api/v1/profile")
    assert res.status_code == 200
    profile = res.json()
    assert profile["full_name"] is None
    assert profile["email"] is None
    assert profile["date_of_birth"] is None
    assert profile["min_compensation_annual"] == "600000.00"
    assert profile["monitoring_daily_digest"] is True
    assert profile["monitoring_urgent_alerts"] is True
    assert "All India" in profile["preferred_locations"]
    assert "Tamil Nadu" in profile["preferred_locations"]


def test_update_profile_and_skills_roundtrip(client: TestClient) -> None:
    payload = {
        "full_name": "Test Candidate",
        "email": "candidate@example.com",
        "date_of_birth": "2004-05-15",
        "nationality": "Indian",
        "home_state": "Tamil Nadu",
        "degree": "B.E.",
        "specialization": "Computer Science",
        "education_status": "FINAL_YEAR",
        "expected_graduation_date": "2027-05-30",
        "result_availability_window": "June–July 2027",
        "cgpa": 8.45,
        "cgpa_scale": 10.0,
        "preferred_roles": ["Software Engineer", "Backend Developer", "software engineer"],
        "preferred_locations": ["All India", "Tamil Nadu", "Chennai"],
        "preferred_gov_categories": ["BANKING", "SSC", "TNPSC", "UPSC"],
        "min_compensation_annual": 750000,
        "compensation_currency": "inr",
        "monitoring_daily_digest": True,
        "monitoring_urgent_alerts": True,
        "urgent_alert_days_before": 5,
        "skills": [
            {"name": "Python", "category": "Backend", "proficiency": "ADVANCED"},
            {"name": "TypeScript", "category": "Frontend", "proficiency": "INTERMEDIATE"},
        ],
    }

    put_res = client.put("/api/v1/profile", json=payload)
    assert put_res.status_code == 200
    updated = put_res.json()
    assert updated["full_name"] == "Test Candidate"
    assert updated["compensation_currency"] == "INR"
    # Deduplicated case-insensitively
    assert updated["preferred_roles"] == ["Software Engineer", "Backend Developer"]
    assert len(updated["skills"]) == 2

    get_res = client.get("/api/v1/profile")
    assert get_res.status_code == 200
    assert get_res.json()["home_state"] == "Tamil Nadu"
    assert get_res.json()["urgent_alert_days_before"] == 5


def test_update_profile_validation_rejects_invalid_email(client: TestClient) -> None:
    res = client.put("/api/v1/profile", json={"email": "not-an-email"})
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"

