"""Tests for multi-post persistence, evidence conflict detection, corrigenda, cancellation, reprocessing, and API."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collectors.base import compute_content_hash
from app.models.enums import (
    ConnectorType,
    DocumentExtractionStatus,
    FieldVerificationStatus,
    NotificationRelationshipType,
    OpportunityCategory,
    OpportunityStatus,
    PipelineType,
    SourceReviewStatus,
    SourceType,
)
from app.models.government_intelligence import (
    NotificationFieldChange,
    NotificationRelationship,
    RecruitmentFieldEvidence,
    RecruitmentPost,
)
from app.models.opportunity import NotificationVersion
from app.models.source import RawDocument, Source
from app.schemas.government_notice import (
    EvidenceRecord,
    StructuredPostExtraction,
    StructuredRecruitmentExtraction,
)
from app.services.government_intelligence_service import GovernmentIntelligenceService
from tests.test_government_parsers import _build_multipage_pdf


def _make_govt_source(db: Session) -> Source:
    src = Source(
        name="TNPSC Test Source",
        organization="TNPSC",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.TNPSC,
        base_url="https://tnpsc.gov.in/English/Notification.aspx",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    return src


def test_multiple_posts_distinct_eligibility_and_pay(db_session: Session) -> None:
    source = _make_govt_source(db_session)
    svc = GovernmentIntelligenceService(db_session)

    extraction = StructuredRecruitmentExtraction(
        organization="TNPSC",
        recruitment_title="Combined Technical & Administrative Notification",
        advertisement_number="21/2026",
        job_category=OpportunityCategory.TNPSC,
        official_notification_link="https://tnpsc.gov.in/doc/21-2026.pdf",
        posts=[
            StructuredPostExtraction(
                post_name="Assistant Engineer (CS)",
                vacancies_count=20,
                required_degree="B.E./B.Tech",
                required_specialization="Computer Science",
                min_age=21,
                max_age=32,
                age_cutoff_date=date(2026, 7, 1),
                pay_level="Level 20",
                basic_pay=Decimal("37700"),
                currency="INR",
            ),
            StructuredPostExtraction(
                post_name="Junior Assistant",
                vacancies_count=150,
                required_degree="Any Degree",
                min_age=18,
                max_age=30,
                pay_level="Level 8",
                basic_pay=Decimal("19500"),
                currency="INR",
            ),
        ],
    )
    opp, stats = svc.persist_extraction(source, extraction, external_id="tnpsc:21-2026")
    assert stats["posts_upserted"] == 2
    posts = db_session.scalars(
        select(RecruitmentPost).where(RecruitmentPost.opportunity_id == opp.id)
    ).all()
    assert len(posts) == 2
    by_name = {p.post_name: p for p in posts}
    assert by_name["Assistant Engineer (CS)"].pay_level == "Level 20"
    assert by_name["Junior Assistant"].pay_level == "Level 8"
    assert by_name["Assistant Engineer (CS)"].required_specialization == "Computer Science"
    assert by_name["Junior Assistant"].required_specialization is None


def test_corrigendum_deadline_vacancy_and_cancellation_preserve_original(
    db_session: Session,
) -> None:
    source = _make_govt_source(db_session)
    svc = GovernmentIntelligenceService(db_session)

    initial = StructuredRecruitmentExtraction(
        organization="TNPSC",
        recruitment_title="Recruitment Notification 05/2026",
        advertisement_number="05/2026",
        job_category=OpportunityCategory.TNPSC,
        application_closing_date=date(2026, 12, 31),
        vacancy_count=100,
        official_notification_link="https://tnpsc.gov.in/doc/05-2026.pdf",
        evidence=[
            EvidenceRecord(
                field="application_closing_date",
                value="2026-12-31",
                source_url="https://tnpsc.gov.in/doc/05-2026.pdf",
                page_number=2,
                evidence_text="Last date: 31 December 2026",
                extraction_method="pdf_text",
            )
        ],
    )
    opp, _ = svc.persist_extraction(source, initial, external_id="tnpsc:05-2026")

    corrigendum = StructuredRecruitmentExtraction(
        organization="TNPSC",
        recruitment_title="Corrigendum: Extension of last date and revised vacancies",
        advertisement_number="05/2026",
        job_category=OpportunityCategory.TNPSC,
        application_closing_date=date(2027, 1, 20),
        vacancy_count=125,
        official_notification_link="https://tnpsc.gov.in/doc/05-2026-corr.pdf",
        is_corrigendum=True,
        relationship_type=NotificationRelationshipType.DEADLINE_EXTENSION,
        evidence=[
            EvidenceRecord(
                field="application_closing_date",
                value="2027-01-20",
                source_url="https://tnpsc.gov.in/doc/05-2026-corr.pdf",
                page_number=1,
                evidence_text="Extended last date: 20 January 2027",
                extraction_method="pdf_text",
            )
        ],
    )
    rel, changes = svc.apply_corrigendum(opp, corrigendum)
    assert rel.relationship_type == NotificationRelationshipType.DEADLINE_EXTENSION
    changed_fields = {c.field_name: (c.previous_value_json, c.new_value_json) for c in changes}
    assert changed_fields["vacancies_count"] == (100, 125)
    assert "2026-12-31" in changed_fields["application_deadline_at"][0]
    assert "2027-01-20" in changed_fields["application_deadline_at"][1]
    assert opp.status == OpportunityStatus.ACTIVE

    # Apply explicit official cancellation
    cancel = StructuredRecruitmentExtraction(
        organization="TNPSC",
        recruitment_title="Cancellation of Notification 05/2026",
        advertisement_number="05/2026",
        job_category=OpportunityCategory.TNPSC,
        official_notification_link="https://tnpsc.gov.in/doc/05-2026-cancel.pdf",
        is_cancellation=True,
        relationship_type=NotificationRelationshipType.CANCELLATION,
    )
    svc.apply_corrigendum(opp, cancel)
    assert opp.status == OpportunityStatus.CANCELLED

    # Original version + corrigendum + cancellation all preserved!
    versions = db_session.scalars(
        select(NotificationVersion).where(NotificationVersion.opportunity_id == opp.id)
    ).all()
    assert len(versions) == 3
    rels = db_session.scalars(
        select(NotificationRelationship).where(
            NotificationRelationship.original_opportunity_id == opp.id
        )
    ).all()
    assert len(rels) == 2


def test_conflicting_official_evidence_preserves_both_and_flags_conflict(
    db_session: Session,
) -> None:
    source = _make_govt_source(db_session)
    svc = GovernmentIntelligenceService(db_session)

    doc1 = StructuredRecruitmentExtraction(
        organization="TNPSC",
        recruitment_title="Notice Conflict Test",
        advertisement_number="99/2026",
        job_category=OpportunityCategory.TNPSC,
        official_notification_link="https://tnpsc.gov.in/doc/99-a.pdf",
        evidence=[
            EvidenceRecord(
                field="vacancy_count",
                value=50,
                source_url="https://tnpsc.gov.in/doc/99-a.pdf",
                page_number=1,
                evidence_text="Total vacancies: 50",
                extraction_method="pdf_text",
            )
        ],
    )
    doc2 = StructuredRecruitmentExtraction(
        organization="TNPSC",
        recruitment_title="Notice Conflict Test",
        advertisement_number="99/2026",
        job_category=OpportunityCategory.TNPSC,
        official_notification_link="https://tnpsc.gov.in/doc/99-b.pdf",
        evidence=[
            EvidenceRecord(
                field="vacancy_count",
                value=65,
                source_url="https://tnpsc.gov.in/doc/99-b.pdf",
                page_number=1,
                evidence_text="Total vacancies: 65",
                extraction_method="html_table",
            )
        ],
    )

    opp, stats1 = svc.persist_extraction(source, doc1, external_id="tnpsc:99-2026")
    assert stats1["conflicts_detected"] == 0
    _opp, stats2 = svc.persist_extraction(source, doc2, external_id="tnpsc:99-2026")
    assert stats2["conflicts_detected"] == 1

    ev_rows = db_session.scalars(
        select(RecruitmentFieldEvidence).where(
            RecruitmentFieldEvidence.opportunity_id == opp.id,
            RecruitmentFieldEvidence.field_name == "vacancy_count",
        )
    ).all()
    assert len(ev_rows) == 2
    assert all(e.verification_status == FieldVerificationStatus.CONFLICTING for e in ev_rows)


def test_reprocess_notice_idempotency_and_api_endpoints(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    source = _make_govt_source(db_session)
    pdf_bytes = _build_multipage_pdf(
        ["Advertisement No: 12/2026\nTotal Vacancies: 40\nLast date for online application is 28 February 2027."]
    )
    pdf_path = tmp_path / "notice_12.pdf"
    pdf_path.write_bytes(pdf_bytes)

    doc = RawDocument(
        source_id=source.id,
        source_url="https://tnpsc.gov.in/doc/12-2026.pdf",
        content_type="application/pdf",
        content_hash=compute_content_hash(pdf_bytes),
        storage_uri=str(pdf_path),
        extraction_status=DocumentExtractionStatus.PENDING,
        byte_size=len(pdf_bytes),
    )
    db_session.add(doc)
    db_session.flush()

    svc = GovernmentIntelligenceService(db_session)
    opp, _ = svc.persist_extraction(
        source,
        StructuredRecruitmentExtraction(
            organization="TNPSC",
            recruitment_title="Test PDF Reprocess Notice",
            advertisement_number="12/2026",
            job_category=OpportunityCategory.TNPSC,
            official_notification_link=doc.source_url,
        ),
        external_id="tnpsc:12-2026",
        source_document_id=doc.id,
    )

    # First reprocess adds evidence; second reprocess adds 0 duplicates!
    r1 = client.post(f"/api/v1/government-notices/{opp.id}/reprocess")
    assert r1.status_code == 200
    assert r1.json()["evidence_added"] >= 2
    assert r1.json()["extraction_status"] == "EXTRACTED"

    r2 = client.post(f"/api/v1/government-notices/{opp.id}/reprocess")
    assert r2.status_code == 200
    assert r2.json()["evidence_added"] == 0

    # Verify list/detail/evidence/versions/changes/posts endpoints
    listing = client.get("/api/v1/government-notices", params={"category": "TNPSC", "limit": 10})
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    detail = client.get(f"/api/v1/government-notices/{opp.id}")
    assert detail.status_code == 200
    assert detail.json()["verification_status"] == "UNVERIFIED"
    # No arbitrary storage paths exposed over API
    assert "storage_uri" not in detail.json()

    ev = client.get(f"/api/v1/government-notices/{opp.id}/evidence")
    assert ev.status_code == 200
    assert all(item["page_number"] == 1 for item in ev.json())

    assert client.get(f"/api/v1/government-notices/{opp.id}/versions").status_code == 200
    assert client.get(f"/api/v1/government-notices/{opp.id}/changes").status_code == 200
    assert client.get(f"/api/v1/government-notices/{opp.id}/posts").status_code == 200

