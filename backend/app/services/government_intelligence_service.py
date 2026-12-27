"""Government recruitment intelligence service: evidence, multi-post persistence, conflicts, and corrigenda."""

import json
import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.collectors.base import compute_content_hash
from app.collectors.government.parsers.common import (
    detect_relationship_type,
    extract_fields_from_pdf_pages,
)
from app.core.exceptions import NotFoundError
from app.database.base import utc_now
from app.models.enums import (
    DocumentExtractionStatus,
    FieldVerificationStatus,
    GeographicScope,
    NotificationRelationshipType,
    NotificationVersionType,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
)
from app.models.government_intelligence import (
    NotificationFieldChange,
    NotificationRelationship,
    RecruitmentFieldEvidence,
    RecruitmentPost,
)
from app.models.opportunity import NotificationVersion, Opportunity
from app.models.source import RawDocument, Source
from app.schemas.government_notice import (
    EvidenceRecord,
    FieldEvidenceResponse,
    GovernmentNoticeChangesResponse,
    GovernmentNoticeDetailResponse,
    GovernmentNoticeListResponse,
    GovernmentNoticeSummaryResponse,
    NotificationFieldChangeResponse,
    NotificationRelationshipResponse,
    RecruitmentPostResponse,
    ReprocessNoticeResponse,
    StructuredPostExtraction,
    StructuredRecruitmentExtraction,
)
from app.services.pdf_extractor import extract_pdf_pages


_IST = ZoneInfo("Asia/Kolkata")


def _date_to_utc_dt(value: date | None) -> datetime | None:
    if value is None:
        return None
    return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)


def _closing_date_end_of_ist_utc(value: date | None) -> datetime | None:
    """Represent a date-only Indian application deadline as 23:59:59 IST converted to UTC."""
    if value is None:
        return None
    return datetime.combine(value, time(23, 59, 59), tzinfo=_IST).astimezone(timezone.utc)


def _json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _evidence_hash(
    opportunity_id: uuid.UUID,
    post_id: uuid.UUID | None,
    _doc_id: uuid.UUID | None,
    ev: EvidenceRecord,
) -> str:
    # Intentionally exclude rotating listing snapshot doc_id (e.g., ASP.NET __VIEWSTATE)
    # so identical evidence text from the same URL deduplicates idempotently across polls.
    payload = json.dumps(
        {
            "opportunity_id": str(opportunity_id),
            "post_id": str(post_id) if post_id else None,
            "field": ev.field,
            "value": _json_safe(ev.value),
            "page": ev.page_number,
            "evidence_text": ev.evidence_text,
            "source_url": ev.source_url,
            "method": ev.extraction_method,
        },
        sort_keys=True,
    )
    return compute_content_hash(payload)


def _map_rel_to_version_type(rel_type: NotificationRelationshipType | None) -> NotificationVersionType:
    if rel_type == NotificationRelationshipType.ADDENDUM:
        return NotificationVersionType.ADDENDUM
    if rel_type in (
        NotificationRelationshipType.CANCELLATION,
        NotificationRelationshipType.WITHDRAWAL,
    ):
        return NotificationVersionType.CANCELLATION
    if rel_type in (
        NotificationRelationshipType.CORRIGENDUM,
        NotificationRelationshipType.DEADLINE_EXTENSION,
        NotificationRelationshipType.VACANCY_MODIFICATION,
        NotificationRelationshipType.EXAM_DATE_MODIFICATION,
        NotificationRelationshipType.QUALIFICATION_MODIFICATION,
        NotificationRelationshipType.AGE_LIMIT_MODIFICATION,
    ):
        return NotificationVersionType.CORRIGENDUM
    return NotificationVersionType.REVISION


class GovernmentIntelligenceService:
    """Handles structured extraction persistence, evidence conflicts, corrigenda, and API queries."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _record_evidence_with_conflict_detection(
        self,
        *,
        opportunity_id: uuid.UUID,
        post_id: uuid.UUID | None,
        source_document_id: uuid.UUID | None,
        ev: EvidenceRecord,
        is_explicit_revision: bool = False,
    ) -> tuple[RecruitmentFieldEvidence | None, bool, bool]:
        """Persist evidence idempotently and flag CONFLICTING when official documents disagree.

        Returns (evidence_row, was_added, conflict_detected).
        """
        doc_id = ev.source_document_id or source_document_id
        ev_hash = _evidence_hash(opportunity_id, post_id, doc_id, ev)

        existing_exact = self.db.scalars(
            select(RecruitmentFieldEvidence).where(
                RecruitmentFieldEvidence.opportunity_id == opportunity_id,
                RecruitmentFieldEvidence.evidence_hash == ev_hash,
            )
        ).first()
        if existing_exact is not None:
            return existing_exact, False, False

        val_json = _json_safe(ev.value)
        val_text = None if val_json is None else (
            val_json if isinstance(val_json, str) else json.dumps(val_json, sort_keys=True)
        )

        # Compare against existing official evidence for the same field/post.
        prior_same_field = list(
            self.db.scalars(
                select(RecruitmentFieldEvidence).where(
                    RecruitmentFieldEvidence.opportunity_id == opportunity_id,
                    RecruitmentFieldEvidence.recruitment_post_id == post_id,
                    RecruitmentFieldEvidence.field_name == ev.field,
                )
            ).all()
        )

        conflict = False
        new_status = ev.verification_status
        if prior_same_field and not is_explicit_revision:
            for prior in prior_same_field:
                if (
                    prior.extracted_value_text is not None
                    and val_text is not None
                    and prior.extracted_value_text != val_text
                ):
                    conflict = True
                    prior.verification_status = FieldVerificationStatus.CONFLICTING
            if conflict:
                new_status = FieldVerificationStatus.CONFLICTING

        row = RecruitmentFieldEvidence(
            opportunity_id=opportunity_id,
            recruitment_post_id=post_id,
            source_document_id=doc_id,
            field_name=ev.field,
            extracted_value_text=val_text,
            extracted_value_json=val_json,
            source_url=ev.source_url,
            page_number=ev.page_number,
            evidence_text=ev.evidence_text[:1000],
            extraction_method=ev.extraction_method,
            evidence_hash=ev_hash,
            verification_status=new_status,
            confidence_score=ev.confidence_score,
        )
        self.db.add(row)
        self.db.flush()
        return row, True, conflict

    def _upsert_post(
        self,
        opportunity_id: uuid.UUID,
        post_data: StructuredPostExtraction,
        *,
        source_document_id: uuid.UUID | None,
        is_explicit_revision: bool = False,
    ) -> tuple[RecruitmentPost, int, int]:
        """Upsert an individual post while preserving distinct pay and eligibility."""
        existing = self.db.scalars(
            select(RecruitmentPost).where(
                RecruitmentPost.opportunity_id == opportunity_id,
                RecruitmentPost.post_name == post_data.post_name[:300],
            )
        ).first()

        if existing is None:
            post = RecruitmentPost(
                opportunity_id=opportunity_id,
                post_name=post_data.post_name[:300],
                post_code=post_data.post_code,
                department=post_data.department,
                vacancies_count=post_data.vacancies_count,
                qualification_text=post_data.qualification_text,
                required_degree=post_data.required_degree,
                required_specialization=post_data.required_specialization,
                required_experience=post_data.required_experience,
                min_age=post_data.min_age,
                max_age=post_data.max_age,
                age_cutoff_date=post_data.age_cutoff_date,
                age_relaxations_json=post_data.age_relaxations,
                nationality_requirement=post_data.nationality_requirement,
                domicile_requirement=post_data.domicile_requirement,
                pay_level=post_data.pay_level,
                basic_pay=post_data.basic_pay,
                pay_scale=post_data.pay_scale,
                allowances_info=post_data.allowances_info,
                currency=post_data.currency,
                verification_status=FieldVerificationStatus.UNVERIFIED,
            )
            self.db.add(post)
            self.db.flush()
        else:
            post = existing
            for field in (
                "post_code",
                "department",
                "vacancies_count",
                "qualification_text",
                "required_degree",
                "required_specialization",
                "required_experience",
                "min_age",
                "max_age",
                "age_cutoff_date",
                "nationality_requirement",
                "domicile_requirement",
                "pay_level",
                "basic_pay",
                "pay_scale",
                "allowances_info",
                "currency",
            ):
                new_val = getattr(post_data, field)
                if new_val is not None:
                    setattr(post, field, new_val)
            if post_data.age_relaxations:
                post.age_relaxations_json = post_data.age_relaxations

        ev_added = 0
        conflicts = 0
        for ev in post_data.evidence:
            _row, added, conflict = self._record_evidence_with_conflict_detection(
                opportunity_id=opportunity_id,
                post_id=post.id,
                source_document_id=source_document_id,
                ev=ev,
                is_explicit_revision=is_explicit_revision,
            )
            if added:
                ev_added += 1
            if conflict:
                conflicts += 1
                post.verification_status = FieldVerificationStatus.CONFLICTING

        return post, ev_added, conflicts

    def persist_extraction(
        self,
        source: Source,
        extraction: StructuredRecruitmentExtraction,
        *,
        external_id: str,
        source_document_id: uuid.UUID | None = None,
    ) -> tuple[Opportunity, dict[str, int]]:
        """Persist a structured government notification with full evidence and post fidelity."""
        now = utc_now()
        opp = self.db.scalars(
            select(Opportunity).where(
                Opportunity.source_id == source.id,
                Opportunity.external_id == external_id,
            )
        ).first()

        pay_status = (
            PayStatus.DISCLOSED
            if (extraction.pay_level or extraction.basic_pay or extraction.pay_scale)
            else PayStatus.PAY_NOT_DISCLOSED
        )
        closing_dt = _closing_date_end_of_ist_utc(extraction.application_closing_date)
        if extraction.is_cancellation:
            computed_status = OpportunityStatus.CANCELLED
        elif closing_dt is None:
            # Never imply applications are open when the closing date is unknown/missing.
            computed_status = OpportunityStatus.UNKNOWN
        elif closing_dt < now:
            computed_status = OpportunityStatus.EXPIRED
        else:
            computed_status = OpportunityStatus.ACTIVE

        if opp is None:
            opp = Opportunity(
                source_id=source.id,
                raw_document_id=source_document_id,
                external_id=external_id,
                source_url=extraction.official_notification_link,
                pipeline=PipelineType.GOVERNMENT,
                opportunity_type=OpportunityType.GOVT_RECRUITMENT,
                category=extraction.job_category,
                title=extraction.recruitment_title[:500],
                organization=extraction.organization[:300],
                department=extraction.department[:300] if extraction.department else None,
                advertisement_number=extraction.advertisement_number,
                geographic_scope=(
                    GeographicScope.TAMIL_NADU
                    if extraction.job_category == OpportunityCategory.TNPSC
                    else GeographicScope.ALL_INDIA
                ),
                state="Tamil Nadu" if extraction.job_category == OpportunityCategory.TNPSC else None,
                pay_status=pay_status,
                pay_currency=extraction.currency,
                pay_level=extraction.pay_level,
                basic_pay=extraction.basic_pay,
                allowances_info=extraction.allowances,
                published_at=_date_to_utc_dt(extraction.publication_date),
                application_start_at=_date_to_utc_dt(extraction.application_opening_date),
                application_deadline_at=closing_dt,
                fee_payment_deadline_at=_closing_date_end_of_ist_utc(extraction.fee_payment_deadline),
                exam_date_at=_date_to_utc_dt(extraction.examination_date),
                vacancies_count=extraction.vacancy_count,
                eligibility_summary=extraction.qualification_requirements,
                status=computed_status,
                is_verified=False,
                first_seen_at=now,
                last_seen_at=now,
                current_version_number=1,
                metadata_json={
                    "selection_process": extraction.selection_process,
                    "official_application_link": extraction.official_application_link,
                    "notification_link_type": (
                        "LISTING_PAGE" if extraction.is_listing_page_fallback else "PDF"
                    ),
                    "pay_scale": extraction.pay_scale,
                    "age_cutoff_date": (
                        extraction.age_cutoff_date.isoformat()
                        if extraction.age_cutoff_date
                        else None
                    ),
                },
            )
            self.db.add(opp)
            self.db.flush()

            self.db.add(
                NotificationVersion(
                    opportunity_id=opp.id,
                    raw_document_id=source_document_id,
                    version_number=1,
                    version_type=NotificationVersionType.INITIAL,
                    title=opp.title,
                    source_url=opp.source_url,
                    published_at=opp.published_at,
                    change_summary="Initial structured notice persisted.",
                    recorded_at=now,
                )
            )
        else:
            opp.last_seen_at = now
            if source_document_id is not None:
                opp.raw_document_id = source_document_id
            # Fill missing official dates/URLs without overwriting already verified data.
            if opp.published_at is None and extraction.publication_date is not None:
                opp.published_at = _date_to_utc_dt(extraction.publication_date)
            if opp.application_start_at is None and extraction.application_opening_date is not None:
                opp.application_start_at = _date_to_utc_dt(extraction.application_opening_date)
            if opp.application_deadline_at is None and closing_dt is not None:
                opp.application_deadline_at = closing_dt
            if opp.exam_date_at is None and extraction.examination_date is not None:
                opp.exam_date_at = _date_to_utc_dt(extraction.examination_date)
            if opp.status == OpportunityStatus.ACTIVE and opp.application_deadline_at is not None:
                dl_utc = (
                    opp.application_deadline_at.replace(tzinfo=timezone.utc)
                    if opp.application_deadline_at.tzinfo is None
                    else opp.application_deadline_at.astimezone(timezone.utc)
                )
                if dl_utc < now:
                    opp.status = OpportunityStatus.EXPIRED
            elif extraction.is_cancellation:
                opp.status = OpportunityStatus.CANCELLED

        # Record top-level evidence (detecting conflicts if official docs disagree).
        ev_added = 0
        conflicts = 0
        for ev in extraction.evidence:
            _row, added, conflict = self._record_evidence_with_conflict_detection(
                opportunity_id=opp.id,
                post_id=None,
                source_document_id=source_document_id,
                ev=ev,
                is_explicit_revision=False,
            )
            if added:
                ev_added += 1
            if conflict:
                conflicts += 1

        # Upsert separate post rows if supplied.
        posts_upserted = 0
        for post_data in extraction.posts:
            _post, p_ev, p_conf = self._upsert_post(
                opp.id,
                post_data,
                source_document_id=source_document_id,
                is_explicit_revision=False,
            )
            posts_upserted += 1
            ev_added += p_ev
            conflicts += p_conf

        # Record linked corrigendum references referenced inside the listing row.
        for ref in extraction.corrigendum_references:
            ref_url = ref.get("url")
            ref_title = ref.get("title") or "Corrigendum / Addendum"
            exists_rel = self.db.scalars(
                select(NotificationRelationship).where(
                    NotificationRelationship.original_opportunity_id == opp.id,
                    NotificationRelationship.reference_url == ref_url,
                )
            ).first()
            if exists_rel is None:
                rel_type = (
                    detect_relationship_type(f"{ref_title} {ref_url or ''}")
                    or NotificationRelationshipType.CORRIGENDUM
                )
                self.db.add(
                    NotificationRelationship(
                        original_opportunity_id=opp.id,
                        source_document_id=source_document_id,
                        relationship_type=rel_type,
                        title=ref_title[:500],
                        reference_url=ref_url,
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )

        self.db.commit()
        self.db.refresh(opp)
        return opp, {
            "evidence_added": ev_added,
            "posts_upserted": posts_upserted,
            "conflicts_detected": conflicts,
        }

    def apply_corrigendum(
        self,
        original_opp: Opportunity,
        revision: StructuredRecruitmentExtraction,
        *,
        source_document_id: uuid.UUID | None = None,
    ) -> tuple[NotificationRelationship, list[NotificationFieldChange]]:
        """Apply an explicit official corrigendum/revision/cancellation while preserving history."""
        rel_type = (
            revision.relationship_type
            or detect_relationship_type(revision.recruitment_title)
            or NotificationRelationshipType.CORRIGENDUM
        )

        # Avoid duplicating the same relationship on idempotent reprocessing.
        existing_rel = self.db.scalars(
            select(NotificationRelationship).where(
                NotificationRelationship.original_opportunity_id == original_opp.id,
                NotificationRelationship.relationship_type == rel_type,
                NotificationRelationship.title == revision.recruitment_title[:500],
                NotificationRelationship.reference_url == revision.official_notification_link,
            )
        ).first()
        if existing_rel is not None:
            existing_changes = list(
                self.db.scalars(
                    select(NotificationFieldChange).where(
                        NotificationFieldChange.relationship_id == existing_rel.id
                    )
                ).all()
            )
            return existing_rel, existing_changes

        rel = NotificationRelationship(
            original_opportunity_id=original_opp.id,
            source_document_id=source_document_id,
            relationship_type=rel_type,
            title=revision.recruitment_title[:500],
            reference_url=revision.official_notification_link,
            publication_date=revision.publication_date,
            reference_text=f"Official revision referencing advertisement {original_opp.advertisement_number or original_opp.external_id}",
            verification_status=FieldVerificationStatus.UNVERIFIED,
        )
        self.db.add(rel)
        self.db.flush()

        # Compare tracked fields explicitly.
        comparable_fields: list[tuple[str, Any, Any]] = [
            ("application_deadline_at", original_opp.application_deadline_at, _date_to_utc_dt(revision.application_closing_date)),
            ("fee_payment_deadline_at", original_opp.fee_payment_deadline_at, _date_to_utc_dt(revision.fee_payment_deadline)),
            ("exam_date_at", original_opp.exam_date_at, _date_to_utc_dt(revision.examination_date)),
            ("vacancies_count", original_opp.vacancies_count, revision.vacancy_count),
            ("pay_level", original_opp.pay_level, revision.pay_level),
            ("basic_pay", original_opp.basic_pay, revision.basic_pay),
            ("eligibility_summary", original_opp.eligibility_summary, revision.qualification_requirements),
        ]

        # Record revision evidence first and link changes to the matching evidence ID.
        ev_id_by_field: dict[str, uuid.UUID] = {}
        for ev in revision.evidence:
            row, _added, _conflict = self._record_evidence_with_conflict_detection(
                opportunity_id=original_opp.id,
                post_id=None,
                source_document_id=source_document_id,
                ev=ev,
                is_explicit_revision=True,
            )
            if row is not None:
                ev_id_by_field.setdefault(ev.field, row.id)

        changes: list[NotificationFieldChange] = []
        diff_summary: dict[str, Any] = {}
        for opp_field, old_val, new_val in comparable_fields:
            if new_val is None or new_val == old_val:
                continue
            ev_key = {
                "application_deadline_at": "application_closing_date",
                "fee_payment_deadline_at": "fee_payment_deadline",
                "exam_date_at": "examination_date",
                "vacancies_count": "vacancy_count",
                "eligibility_summary": "qualification_requirements",
            }.get(opp_field, opp_field)

            change = NotificationFieldChange(
                opportunity_id=original_opp.id,
                relationship_id=rel.id,
                evidence_id=ev_id_by_field.get(ev_key),
                field_name=opp_field,
                previous_value_json=_json_safe(old_val),
                new_value_json=_json_safe(new_val),
                verification_status=FieldVerificationStatus.UNVERIFIED,
            )
            self.db.add(change)
            changes.append(change)
            diff_summary[opp_field] = {"from": _json_safe(old_val), "to": _json_safe(new_val)}
            setattr(original_opp, opp_field, new_val)

        # ONLY mark cancelled if explicit official cancellation/withdrawal is established.
        if revision.is_cancellation or rel_type in (
            NotificationRelationshipType.CANCELLATION,
            NotificationRelationshipType.WITHDRAWAL,
        ):
            prev_status = original_opp.status.value
            original_opp.status = OpportunityStatus.CANCELLED
            change = NotificationFieldChange(
                opportunity_id=original_opp.id,
                relationship_id=rel.id,
                field_name="status",
                previous_value_json=prev_status,
                new_value_json=OpportunityStatus.CANCELLED.value,
                verification_status=FieldVerificationStatus.UNVERIFIED,
            )
            self.db.add(change)
            changes.append(change)
            diff_summary["status"] = {"from": prev_status, "to": OpportunityStatus.CANCELLED.value}

        original_opp.current_version_number += 1
        original_opp.last_seen_at = utc_now()
        meta = dict(original_opp.metadata_json or {})
        meta["needs_review_due_to_corrigendum"] = True
        original_opp.metadata_json = meta

        self.db.add(
            NotificationVersion(
                opportunity_id=original_opp.id,
                raw_document_id=source_document_id,
                version_number=original_opp.current_version_number,
                version_type=_map_rel_to_version_type(rel_type),
                title=revision.recruitment_title[:500],
                source_url=revision.official_notification_link,
                published_at=_date_to_utc_dt(revision.publication_date),
                change_summary=f"{rel_type.value}: {len(changes)} field(s) changed.",
                diff_json=diff_summary,
                recorded_at=utc_now(),
            )
        )
        self.db.commit()
        return rel, changes

    def reprocess_notice(self, opportunity_id: uuid.UUID) -> ReprocessNoticeResponse:
        """Idempotently re-extract page-numbered evidence from archived official PDFs."""
        opp = self.db.scalars(
            select(Opportunity).where(Opportunity.id == opportunity_id)
        ).first()
        if opp is None or opp.pipeline != PipelineType.GOVERNMENT:
            raise NotFoundError(f"Government notice {opportunity_id} was not found.")

        docs = list(
            self.db.scalars(
                select(RawDocument)
                .where(RawDocument.source_id == opp.source_id)
                .where(
                    (RawDocument.source_url == opp.source_url)
                    | (RawDocument.id == opp.raw_document_id)
                )
            ).all()
        )

        docs_processed = 0
        evidence_added = 0
        conflicts_detected = 0
        last_status: DocumentExtractionStatus | None = None

        for doc in docs:
            if not doc.content_type or "pdf" not in doc.content_type.lower():
                continue
            if not doc.storage_uri:
                continue
            path = Path(doc.storage_uri)
            if not path.is_file():
                continue

            docs_processed += 1
            pdf_res = extract_pdf_pages(path.read_bytes())
            doc.extraction_status = pdf_res.status
            if pdf_res.extracted_text:
                doc.extracted_text = pdf_res.extracted_text
            last_status = pdf_res.status

            if pdf_res.status != DocumentExtractionStatus.EXTRACTED:
                continue

            _fields, ev_list = extract_fields_from_pdf_pages(
                pdf_res.pages, source_url=doc.source_url
            )
            for ev in ev_list:
                _row, added, conflict = self._record_evidence_with_conflict_detection(
                    opportunity_id=opp.id,
                    post_id=None,
                    source_document_id=doc.id,
                    ev=ev,
                    is_explicit_revision=False,
                )
                if added:
                    evidence_added += 1
                if conflict:
                    conflicts_detected += 1

        self.db.commit()
        posts_count = int(
            self.db.scalar(
                select(func.count(RecruitmentPost.id)).where(
                    RecruitmentPost.opportunity_id == opp.id
                )
            )
            or 0
        )
        return ReprocessNoticeResponse(
            opportunity_id=opp.id,
            documents_processed=docs_processed,
            evidence_added=evidence_added,
            posts_upserted=posts_count,
            changes_detected=0,
            conflicts_detected=conflicts_detected,
            extraction_status=last_status,
        )

    # --- API Query Helpers ---

    def _compute_verification_status(
        self, opp: Opportunity, doc_status: DocumentExtractionStatus | None
    ) -> tuple[FieldVerificationStatus, bool]:
        statuses = set(
            self.db.scalars(
                select(RecruitmentFieldEvidence.verification_status).where(
                    RecruitmentFieldEvidence.opportunity_id == opp.id
                )
            ).all()
        )
        has_conflict = FieldVerificationStatus.CONFLICTING in statuses
        if has_conflict:
            return FieldVerificationStatus.CONFLICTING, True
        if doc_status == DocumentExtractionStatus.OCR_REQUIRED:
            return FieldVerificationStatus.OCR_REQUIRED, False
        if opp.is_verified or (statuses and statuses == {FieldVerificationStatus.VERIFIED}):
            return FieldVerificationStatus.VERIFIED, False
        if statuses:
            return FieldVerificationStatus.UNVERIFIED, False
        return FieldVerificationStatus.UNKNOWN, False

    def _to_summary(self, opp: Opportunity) -> GovernmentNoticeSummaryResponse:
        posts_count = int(
            self.db.scalar(
                select(func.count(RecruitmentPost.id)).where(
                    RecruitmentPost.opportunity_id == opp.id
                )
            )
            or 0
        )
        corrigendum_count = int(
            self.db.scalar(
                select(func.count(NotificationRelationship.id)).where(
                    NotificationRelationship.original_opportunity_id == opp.id
                )
            )
            or 0
        )
        doc_status = None
        if opp.raw_document_id:
            doc = self.db.get(RawDocument, opp.raw_document_id)
            doc_status = doc.extraction_status if doc else None

        v_status, has_conflict = self._compute_verification_status(opp, doc_status)
        return GovernmentNoticeSummaryResponse(
            id=opp.id,
            title=opp.title,
            organization=opp.organization,
            department=opp.department,
            category=opp.category,
            advertisement_number=opp.advertisement_number,
            source_url=opp.source_url,
            status=opp.status,
            publication_date=opp.published_at.date() if opp.published_at else None,
            application_opening_date=opp.application_start_at.date() if opp.application_start_at else None,
            application_deadline=opp.application_deadline_at.date() if opp.application_deadline_at else None,
            fee_payment_deadline=opp.fee_payment_deadline_at.date() if opp.fee_payment_deadline_at else None,
            examination_date=opp.exam_date_at.date() if opp.exam_date_at else None,
            vacancies_count=opp.vacancies_count,
            pay_level=opp.pay_level,
            basic_pay=opp.basic_pay,
            posts_count=posts_count,
            version_number=opp.current_version_number,
            has_corrigendum=corrigendum_count > 0,
            has_conflict=has_conflict,
            document_status=doc_status,
            verification_status=v_status,
            first_seen_at=opp.first_seen_at,
            last_seen_at=opp.last_seen_at,
        )

    def list_notices(
        self,
        *,
        category: OpportunityCategory | None = None,
        has_corrigendum: bool | None = None,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> GovernmentNoticeListResponse:
        conditions = [Opportunity.pipeline == PipelineType.GOVERNMENT]
        if category is not None:
            conditions.append(Opportunity.category == category)
        if search:
            term = f"%{search.strip()}%"
            conditions.append(
                Opportunity.title.ilike(term)
                | Opportunity.organization.ilike(term)
                | Opportunity.advertisement_number.ilike(term)
            )

        rows = list(
            self.db.scalars(
                select(Opportunity)
                .where(*conditions)
                .order_by(Opportunity.last_seen_at.desc())
            ).all()
        )
        summaries = [self._to_summary(row) for row in rows]
        if has_corrigendum is not None:
            summaries = [s for s in summaries if s.has_corrigendum is has_corrigendum]

        total = len(summaries)
        page_items = summaries[offset : offset + limit]
        return GovernmentNoticeListResponse(
            items=page_items, total=total, limit=limit, offset=offset
        )

    def get_notice_detail(self, opportunity_id: uuid.UUID) -> GovernmentNoticeDetailResponse:
        opp = self.db.scalars(
            select(Opportunity)
            .where(Opportunity.id == opportunity_id, Opportunity.pipeline == PipelineType.GOVERNMENT)
            .options(joinedload(Opportunity.source))
        ).unique().first()
        if opp is None:
            raise NotFoundError(f"Government notice {opportunity_id} was not found.")

        summary = self._to_summary(opp)
        posts = list(
            self.db.scalars(
                select(RecruitmentPost).where(RecruitmentPost.opportunity_id == opp.id)
            ).all()
        )
        rels = list(
            self.db.scalars(
                select(NotificationRelationship)
                .where(NotificationRelationship.original_opportunity_id == opp.id)
                .order_by(NotificationRelationship.created_at.desc())
            ).all()
        )
        ev_count = int(
            self.db.scalar(
                select(func.count(RecruitmentFieldEvidence.id)).where(
                    RecruitmentFieldEvidence.opportunity_id == opp.id
                )
            )
            or 0
        )
        changes_count = int(
            self.db.scalar(
                select(func.count(NotificationFieldChange.id)).where(
                    NotificationFieldChange.opportunity_id == opp.id
                )
            )
            or 0
        )

        return GovernmentNoticeDetailResponse(
            **summary.model_dump(),
            allowances_info=opp.allowances_info,
            eligibility_summary=opp.eligibility_summary,
            evidence_count=ev_count,
            changes_count=changes_count,
            relationships=[NotificationRelationshipResponse.model_validate(r) for r in rels],
            posts=[RecruitmentPostResponse.model_validate(p) for p in posts],
        )

    def list_evidence(self, opportunity_id: uuid.UUID) -> list[FieldEvidenceResponse]:
        self._ensure_exists(opportunity_id)
        rows = list(
            self.db.scalars(
                select(RecruitmentFieldEvidence)
                .where(RecruitmentFieldEvidence.opportunity_id == opportunity_id)
                .order_by(
                    RecruitmentFieldEvidence.field_name.asc(),
                    RecruitmentFieldEvidence.created_at.desc(),
                )
            ).all()
        )
        return [FieldEvidenceResponse.model_validate(r) for r in rows]

    def list_versions(self, opportunity_id: uuid.UUID) -> list[NotificationVersion]:
        opp = self.db.scalars(
            select(Opportunity)
            .where(Opportunity.id == opportunity_id, Opportunity.pipeline == PipelineType.GOVERNMENT)
            .options(selectinload(Opportunity.notification_versions))
        ).unique().first()
        if opp is None:
            raise NotFoundError(f"Government notice {opportunity_id} was not found.")
        return list(opp.notification_versions)

    def list_changes(self, opportunity_id: uuid.UUID) -> GovernmentNoticeChangesResponse:
        self._ensure_exists(opportunity_id)
        rels = list(
            self.db.scalars(
                select(NotificationRelationship)
                .where(NotificationRelationship.original_opportunity_id == opportunity_id)
                .order_by(NotificationRelationship.created_at.desc())
            ).all()
        )
        changes = list(
            self.db.scalars(
                select(NotificationFieldChange)
                .where(NotificationFieldChange.opportunity_id == opportunity_id)
                .order_by(NotificationFieldChange.detected_at.desc())
            ).all()
        )
        return GovernmentNoticeChangesResponse(
            opportunity_id=opportunity_id,
            relationships=[NotificationRelationshipResponse.model_validate(r) for r in rels],
            field_changes=[NotificationFieldChangeResponse.model_validate(c) for c in changes],
        )

    def list_posts(self, opportunity_id: uuid.UUID) -> list[RecruitmentPostResponse]:
        self._ensure_exists(opportunity_id)
        posts = list(
            self.db.scalars(
                select(RecruitmentPost)
                .where(RecruitmentPost.opportunity_id == opportunity_id)
                .order_by(RecruitmentPost.post_name.asc())
            ).all()
        )
        return [RecruitmentPostResponse.model_validate(p) for p in posts]

    def _ensure_exists(self, opportunity_id: uuid.UUID) -> None:
        exists = self.db.scalar(
            select(Opportunity.id).where(
                Opportunity.id == opportunity_id,
                Opportunity.pipeline == PipelineType.GOVERNMENT,
            )
        )
        if exists is None:
            raise NotFoundError(f"Government notice {opportunity_id} was not found.")

