"""Milestone 5 deterministic tests: resume management, parsing, skills, gap analysis, and auth."""

import io
import uuid
from pathlib import Path

import pytest
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit import AuditEvent
from app.models.auth import User
from app.models.candidate import CandidateSkill, Resume
from app.models.eligibility import CandidateProfileVersion
from app.models.enums import (
    EligibilityRuleType,
    OpportunityCategory,
    OpportunityType,
    PipelineType,
    ResumeExtractionStatus,
    SkillConfirmationStatus,
    SkillGapStatus,
    SkillRequirementLevel,
    SourceType,
)
from app.models.opportunity import EligibilityRule, Opportunity
from app.models.source import Source
from app.services.auth_service import AuthService
from app.services.resume_parser import TextPdfResumeParser
from app.services.skill_normalization_service import normalize_skill_token


def _make_text_pdf(pages_lines: list[list[str]]) -> bytes:
    """Construct a real, valid multi-page text PDF using pure PDF 1.4 operators."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")  # placeholder
    pages_id = add_obj(b"")    # placeholder
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for lines in pages_lines:
        stream_parts = [b"BT", b"/F1 11 Tf", b"50 760 Td", b"14 TL"]
        for line in lines:
            escaped = (
                line.replace("\\", "\\\\")
                .replace("(", "\\(")
                .replace(")", "\\)")
            )
            stream_parts.append(f"({escaped}) Tj T*".encode("latin-1"))
        stream_parts.append(b"ET")
        stream = b"\n".join(stream_parts)
        content_id = add_obj(
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    )
    objects[catalog_id - 1] = (
        f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    )

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode("ascii"))
        out.extend(obj)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def _make_blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_encrypted_pdf(password: str = "secret123") -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.fixture()
def isolated_resume_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    rdir = tmp_path / "private_resumes"
    rdir.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    monkeypatch.setattr(settings, "resume_storage_dir", str(rdir))
    monkeypatch.setattr(settings, "resume_max_upload_bytes", 1024 * 1024)
    return rdir


def _seed_opportunity(
    db_session: Session,
    *,
    title: str = "Backend Python Engineer",
    description: str | None = None,
    eligibility_summary: str | None = None,
    metadata: dict | None = None,
    skill_rules: list[tuple[list[str], bool]] | None = None,
) -> Opportunity:
    src = Source(
        name=f"Src-{uuid.uuid4().hex[:6]}",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        category=OpportunityCategory.PRIVATE,
        connector_key="test",
        base_url="https://example.com/jobs",
    )
    db_session.add(src)
    db_session.flush()
    opp = Opportunity(
        source_id=src.id,
        external_id=f"ext-{uuid.uuid4().hex[:8]}",
        source_url="https://example.com/jobs/123",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization="Example Corp",
        description_text=description,
        eligibility_summary=eligibility_summary,
        metadata_json=metadata or {},
    )
    db_session.add(opp)
    db_session.flush()
    for skills, mandatory in skill_rules or []:
        db_session.add(
            EligibilityRule(
                opportunity_id=opp.id,
                rule_type=EligibilityRuleType.SKILL,
                value_json=skills,
                description=f"Skills: {', '.join(skills)}",
                is_mandatory=mandatory,
            )
        )
    db_session.commit()
    db_session.refresh(opp)
    return opp


def test_skill_normalization_aliases_and_categories() -> None:
    assert normalize_skill_token("py") == ("Python", "Languages")
    assert normalize_skill_token("python3") == ("Python", "Languages")
    assert normalize_skill_token("postgres") == ("PostgreSQL", "Databases")
    assert normalize_skill_token("k8s") == ("Kubernetes", "Cloud & DevOps")
    assert normalize_skill_token("reactjs") == ("React", "Frameworks")
    assert normalize_skill_token("js") == ("JavaScript", "Languages")
    assert normalize_skill_token("CustomInternalTool") == ("CustomInternalTool", "Other")


def test_parser_handles_blank_encrypted_corrupt_and_partial_pdfs() -> None:
    parser = TextPdfResumeParser()

    blank = parser.parse(_make_blank_pdf())
    assert blank.status == ResumeExtractionStatus.OCR_REQUIRED
    assert blank.page_count == 1
    assert blank.blank_page_numbers == [1]

    encrypted = parser.parse(_make_encrypted_pdf())
    assert encrypted.status == ResumeExtractionStatus.FAILED
    assert "encrypted" in (encrypted.error_message or "").lower()

    corrupt = parser.parse(b"%PDF-1.4 broken binary garbage")
    assert corrupt.status == ResumeExtractionStatus.FAILED

    empty = parser.parse(b"")
    assert empty.status == ResumeExtractionStatus.FAILED

    partial_pdf = _make_text_pdf([["Jane Doe", "Just a plain line with no standard headings"]])
    partial = parser.parse(partial_pdf)
    assert partial.status == ResumeExtractionStatus.PARTIAL
    assert partial.raw_text is not None


def test_unauthenticated_resume_endpoints_rejected(anon_client) -> None:
    assert anon_client.get("/api/v1/resumes").status_code == 401
    assert anon_client.post(
        "/api/v1/resumes/upload",
        files={"file": ("cv.pdf", _make_blank_pdf(), "application/pdf")},
    ).status_code == 401
    assert anon_client.get("/api/v1/skill-gaps").status_code == 401


def test_resume_upload_validation_duplicate_versioning_and_download(
    client, db_session: Session, isolated_resume_dir: Path
) -> None:
    # Reject invalid MIME type
    bad_mime = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_mime.status_code == 415

    # Reject spoofed PDF (wrong magic bytes)
    bad_magic = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("fake.pdf", b"NOT_A_PDF_HEADER", "application/pdf")},
    )
    assert bad_magic.status_code == 400

    # Reject oversized PDF
    settings = get_settings()
    settings.resume_max_upload_bytes = 50
    too_big = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("big.pdf", b"%PDF-" + b"0" * 100, "application/pdf")},
    )
    assert too_big.status_code == 413
    settings.resume_max_upload_bytes = 1024 * 1024

    # Valid upload v1 (auto-activated)
    pdf1 = _make_text_pdf([
        [
            "Alex Candidate",
            "alex@example.com | +91 9876543210",
            "github.com/alexcandidate",
            "Technical Skills",
            "Languages: Python, postgres, ReactJS",
            "Projects",
            "Built an async service using Docker and Redis.",
        ],
        [
            "Education",
            "B.E. Computer Science, Anna University, 2026",
            "Certifications",
            "AWS Certified Cloud Practitioner",
        ],
    ])
    r1 = client.post(
        "/api/v1/resumes/upload",
        data={"title": "Backend CV", "version_label": "v1-initial", "activate": "false"},
        files={"file": ("../evil/backend_cv.pdf", pdf1, "application/pdf")},
    )
    assert r1.status_code == 201, r1.text
    d1 = r1.json()
    assert d1["version_number"] == 1
    assert d1["is_active"] is True
    assert d1["extraction_status"] == "SUCCESS"
    assert d1["page_count"] == 2
    assert d1["file_name"] == "backend_cv.pdf"
    assert "storage_uri" not in d1

    # Duplicate SHA-256 detection
    dup = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("copy.pdf", pdf1, "application/pdf")},
    )
    assert dup.status_code == 409

    # Upload v2 (different bytes, not active)
    pdf2 = _make_text_pdf([
        [
            "Technical Skills",
            "Python, FastAPI, Kubernetes",
            "Education",
            "B.Tech CSE",
        ]
    ])
    r2 = client.post(
        "/api/v1/resumes/upload",
        data={"title": "Cloud CV", "activate": "false"},
        files={"file": ("cloud_cv.pdf", pdf2, "application/pdf")},
    )
    assert r2.status_code == 201, r2.text
    d2 = r2.json()
    assert d2["version_number"] == 2
    assert d2["is_active"] is False

    # Activate v2
    act = client.post(f"/api/v1/resumes/{d2['id']}/activate")
    assert act.status_code == 200
    assert act.json()["is_active"] is True
    assert client.get(f"/api/v1/resumes/{d1['id']}").json()["is_active"] is False

    # Authenticated download returns raw PDF bytes with nosniff
    dl = client.get(f"/api/v1/resumes/{d1['id']}/download")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/pdf"
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert dl.content == pdf1

    # Verify stored strictly inside isolated private dir
    stored_files = list(isolated_resume_dir.rglob("*.pdf"))
    assert len(stored_files) == 2

    # Parsed data preserves page numbers and contact evidence
    parsed = client.get(f"/api/v1/resumes/{d1['id']}/parsed").json()
    assert parsed["parsed_data"]["contact"]["email"]["value"] == "alex@example.com"
    assert parsed["parsed_data"]["contact"]["email"]["page_number"] == 1
    assert parsed["parsed_data"]["education"][0]["page_number"] == 2

    # Resume comparison
    cmp = client.get(f"/api/v1/resumes/compare?left_id={d1['id']}&right_id={d2['id']}")
    assert cmp.status_code == 200
    cmp_data = cmp.json()
    assert "Python" in cmp_data["shared_skills"]
    assert "PostgreSQL" in cmp_data["only_in_left"]
    assert "Kubernetes" in cmp_data["only_in_right"]

    # Delete v2 promotes v1 back to active, deletes unreferenced blob, & writes audit event
    v2_blob_path = Path(db_session.get(Resume, uuid.UUID(d2["id"])).storage_uri)
    assert v2_blob_path.exists()
    del_res = client.delete(f"/api/v1/resumes/{d2['id']}")
    assert del_res.status_code == 204
    assert not v2_blob_path.exists()
    assert client.get(f"/api/v1/resumes/{d1['id']}").json()["is_active"] is True
    audit = db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "RESUME_DELETED")
    ).first()
    assert audit is not None


def test_skill_extraction_never_auto_adds_and_supports_confirm_reject(
    client, db_session: Session, isolated_resume_dir: Path
) -> None:
    pdf = _make_text_pdf([
        [
            "Technical Skills",
            "python3, postgres",
            "Projects",
            "Deployed microservices with Docker and Pytest",
        ]
    ])
    up = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("skills.pdf", pdf, "application/pdf")},
    )
    assert up.status_code == 201
    resume_id = up.json()["id"]

    skills = client.get(f"/api/v1/resumes/{resume_id}/skills").json()
    by_name = {s["normalized_name"]: s for s in skills}

    # Explicit vs inferred preserved + original text preserved
    assert by_name["Python"]["original_text"] == "python3"
    assert by_name["Python"]["is_explicit"] is True
    assert by_name["PostgreSQL"]["original_text"] == "postgres"
    assert by_name["PostgreSQL"]["is_explicit"] is True
    assert by_name["Docker"]["is_explicit"] is False
    assert by_name["Docker"]["page_number"] == 1
    assert "Docker" in by_name["Docker"]["evidence_text"]

    # CRITICAL: Nothing auto-added to candidate_skills before explicit confirmation
    assert db_session.scalars(select(CandidateSkill)).all() == []
    assert all(s["confirmation_status"] == "PENDING" for s in skills)

    # Confirm Python -> added to candidate_skills
    cf = client.post(
        f"/api/v1/resumes/{resume_id}/skills/{by_name['Python']['id']}/confirm",
        json={"proficiency": "ADVANCED"},
    )
    assert cf.status_code == 200
    assert cf.json()["confirmation_status"] == "CONFIRMED"
    assert cf.json()["candidate_skill_id"] is not None
    cand_skills = db_session.scalars(select(CandidateSkill)).all()
    assert [c.name for c in cand_skills] == ["Python"]
    latest_ver = db_session.scalars(
        select(CandidateProfileVersion).order_by(CandidateProfileVersion.version_number.desc())
    ).first()
    assert latest_ver is not None
    assert "Python" in latest_ver.snapshot_json["skills"]

    # Reject Docker -> NOT added to candidate_skills
    rj = client.post(
        f"/api/v1/resumes/{resume_id}/skills/{by_name['Docker']['id']}/reject"
    )
    assert rj.status_code == 200
    assert rj.json()["confirmation_status"] == "REJECTED"
    assert [c.name for c in db_session.scalars(select(CandidateSkill)).all()] == ["Python"]

    # Reparse preserves confirmed/rejected statuses
    rp = client.post(f"/api/v1/resumes/{resume_id}/reparse")
    assert rp.status_code == 200
    after = {s["normalized_name"]: s for s in client.get(f"/api/v1/resumes/{resume_id}/skills").json()}
    assert after["Python"]["confirmation_status"] == "CONFIRMED"
    assert after["Docker"]["confirmation_status"] == "REJECTED"


def test_explainable_skill_gap_classifications_and_digest_integration(
    client, db_session: Session, isolated_resume_dir: Path
) -> None:
    pdf = _make_text_pdf([
        [
            "Technical Skills",
            "Python, PostgreSQL",
            "Projects",
            "Implemented caching layer using Redis",
        ]
    ])
    up = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("gap_cv.pdf", pdf, "application/pdf")},
    )
    resume_id = up.json()["id"]

    opp = _seed_opportunity(
        db_session,
        title="Platform Backend Engineer",
        description=(
            "Required:\n"
            "- Strong proficiency in Python and SQL\n"
            "- Experience with Redis\n"
            "- Experience with Kubernetes\n"
            "- Strong communication skills\n"
            "Preferred:\n"
            "- Experience with GraphQL\n"
        ),
    )

    res = client.post(
        "/api/v1/skill-gaps/analyze",
        json={"resume_id": resume_id, "opportunity_id": str(opp.id)},
    )
    assert res.status_code == 201, res.text
    analysis = res.json()
    assert "EligibilityEvaluationService" in analysis["overall_note"]

    items_by_skill = {it["normalized_skill"]: it for it in analysis["items"] if it["normalized_skill"]}
    assert items_by_skill["Python"]["status"] == SkillGapStatus.MATCHED.value
    assert items_by_skill["Python"]["requirement_level"] == SkillRequirementLevel.MANDATORY.value
    assert items_by_skill["SQL"]["status"] == SkillGapStatus.PARTIAL_MATCH.value  # PostgreSQL related
    assert items_by_skill["Redis"]["status"] == SkillGapStatus.PARTIAL_MATCH.value  # inferred only
    assert items_by_skill["Kubernetes"]["status"] == SkillGapStatus.MISSING.value
    assert "does not prove" in items_by_skill["Kubernetes"]["explanation"].lower()
    assert items_by_skill["GraphQL"]["requirement_level"] == SkillRequirementLevel.PREFERRED.value
    assert items_by_skill["GraphQL"]["status"] == SkillGapStatus.MISSING.value

    subjective = [it for it in analysis["items"] if it["normalized_skill"] is None]
    assert any(it["status"] == SkillGapStatus.NEEDS_REVIEW.value for it in subjective)

    # Opportunity with NO parseable requirements -> explicit UNKNOWN
    empty_opp = _seed_opportunity(db_session, title="General Officer", description=None)
    empty_res = client.post(
        "/api/v1/skill-gaps/analyze",
        json={"resume_id": resume_id, "opportunity_id": str(empty_opp.id)},
    )
    assert empty_res.status_code == 201
    assert empty_res.json()["items"][0]["status"] == SkillGapStatus.UNKNOWN.value

    # Opportunity listing endpoint returns persisted analyses
    opp_gaps = client.get(f"/api/v1/skill-gaps/opportunities/{opp.id}")
    assert opp_gaps.status_code == 200
    assert opp_gaps.json()["total"] == 1

    # Application linking to owned resume works
    app_res = client.post(
        "/api/v1/applications",
        json={
            "organization": "Example Corp",
            "title": "Platform Backend Engineer",
            "application_type": "PRIVATE_JOB",
            "opportunity_id": str(opp.id),
            "resume_id": resume_id,
        },
    )
    assert app_res.status_code == 201
    assert app_res.json()["resume_id"] == resume_id

    # Daily digest includes persisted skill_gap_highlights
    dg = client.post("/api/v1/digest/generate", json={"force_refresh": True})
    assert dg.status_code == 200
    highlights = dg.json()["summary_json"]["skill_gap_highlights"]
    assert len(highlights) >= 1
    assert any(h["opportunity_id"] == str(opp.id) for h in highlights)


def test_cross_user_resume_ownership_enforced(
    client, db_session: Session, isolated_resume_dir: Path
) -> None:
    up = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("owner_cv.pdf", _make_blank_pdf(), "application/pdf")},
    )
    assert up.status_code == 201
    owner_resume_id = uuid.UUID(up.json()["id"])

    # Create a second user directly in DB and verify owner cannot access their resume
    other_user = User(
        email="other@example.com",
        username="other",
        password_hash="unused-hash",
        is_active=True,
    )
    db_session.add(other_user)
    db_session.flush()
    other_resume = Resume(
        user_id=other_user.id,
        profile_id=db_session.get(Resume, owner_resume_id).profile_id,
        version_number=1,
        title="Other User CV",
        file_name="other.pdf",
        extraction_status=ResumeExtractionStatus.PENDING,
    )
    db_session.add(other_resume)
    db_session.commit()

    assert client.get(f"/api/v1/resumes/{other_resume.id}").status_code == 404
    assert client.get(f"/api/v1/resumes/{other_resume.id}/download").status_code == 404
    assert client.delete(f"/api/v1/resumes/{other_resume.id}").status_code == 404
    assert client.post(f"/api/v1/resumes/{other_resume.id}/activate").status_code == 404

