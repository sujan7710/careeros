"""Unit tests for private-sector collector parsers and hashing."""

from app.collectors.base import compute_content_hash
from app.collectors.private_jobs.greenhouse import parse_greenhouse_job
from app.collectors.private_jobs.lever import parse_lever_posting
from app.models.enums import OpportunityCategory, PayStatus, PipelineType


def test_greenhouse_parser_preserves_provenance_and_undisclosed_pay() -> None:
    sample = {
        "id": 98765,
        "title": "Software Engineer I",
        "absolute_url": "https://boards.greenhouse.io/acme/jobs/98765",
        "location": {"name": "Bengaluru, India"},
        "departments": [{"name": "Engineering"}],
        "updated_at": "2026-12-01T10:30:00Z",
        "content": "<p>Build reliable backend services.</p>",
    }
    opp = parse_greenhouse_job(sample, organization="Acme", board_token="acme")
    assert opp.external_id == "greenhouse:acme:98765"
    assert opp.source_url == sample["absolute_url"]
    assert opp.pipeline == PipelineType.PRIVATE
    assert opp.category == OpportunityCategory.PRIVATE
    assert opp.pay_status == PayStatus.PAY_NOT_DISCLOSED
    assert opp.compensation_min_annual is None
    assert opp.department == "Engineering"
    assert len(opp.content_hash or "") == 64


def test_lever_parser_preserves_provenance_and_undisclosed_pay() -> None:
    sample = {
        "id": "abc-123",
        "text": "Platform Engineer",
        "hostedUrl": "https://jobs.lever.co/acme/abc-123",
        "createdAt": 1764585000000,
        "categories": {
            "team": "Infrastructure",
            "location": "Chennai, India",
            "commitment": "Full-time",
        },
        "descriptionPlain": "Manage cloud systems.",
    }
    opp = parse_lever_posting(sample, organization="Acme", company_slug="acme")
    assert opp.external_id == "lever:acme:abc-123"
    assert opp.source_url == sample["hostedUrl"]
    assert opp.pay_status == PayStatus.PAY_NOT_DISCLOSED
    assert opp.compensation_max_annual is None
    assert opp.published_at is not None


def test_compute_content_hash_is_deterministic() -> None:
    assert compute_content_hash("careeros") == compute_content_hash(b"careeros")
    assert compute_content_hash("a") != compute_content_hash("b")

