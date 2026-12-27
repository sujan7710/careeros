"""Auditable manual evidence verification and explicit conflict-resolution service."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.models.audit import AuditEvent
from app.models.auth import User
from app.models.eligibility import EvidenceVerificationAction
from app.models.enums import ActorType, FieldVerificationStatus
from app.models.government_intelligence import RecruitmentFieldEvidence
from app.schemas.eligibility import ResolveConflictRequest, VerifyEvidenceRequest


class EvidenceVerificationService:
    """Handles manual verification of extracted evidence with immutable audit logs.

    Reviewer identity is ALWAYS derived from the authenticated session `User` —
    never from client-supplied request fields.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def verify_evidence(
        self,
        opportunity_id: uuid.UUID,
        evidence_id: uuid.UUID,
        payload: VerifyEvidenceRequest,
        *,
        reviewer: User,
    ) -> EvidenceVerificationAction:
        evidence = self.db.scalars(
            select(RecruitmentFieldEvidence).where(
                RecruitmentFieldEvidence.id == evidence_id,
                RecruitmentFieldEvidence.opportunity_id == opportunity_id,
            )
        ).first()
        if evidence is None:
            raise NotFoundError(
                f"Evidence {evidence_id} was not found for notice {opportunity_id}."
            )

        # Reject promoting a field to VERIFIED without a source reference.
        if payload.new_status == FieldVerificationStatus.VERIFIED and not (
            evidence.source_document_id or (evidence.source_url and evidence.evidence_text)
        ):
            raise AppError(
                "Cannot mark field VERIFIED without a supporting document or official source evidence reference.",
                code="MISSING_EVIDENCE_REFERENCE",
            )

        if payload.new_status == FieldVerificationStatus.CONFLICTING:
            raise AppError(
                "CONFLICTING status is managed automatically or via conflict resolution.",
                code="INVALID_VERIFICATION_STATUS",
            )

        # Refuse silently overwriting a CONFLICTING field through plain verify endpoint.
        if (
            evidence.verification_status == FieldVerificationStatus.CONFLICTING
            and payload.new_status == FieldVerificationStatus.VERIFIED
        ):
            raise AppError(
                "Conflicting evidence must be resolved explicitly via /resolve-conflict with justification.",
                code="CONFLICT_REQUIRES_RESOLUTION",
            )

        prev_status = evidence.verification_status
        evidence.verification_status = payload.new_status

        reviewer_id = str(reviewer.id)
        action = EvidenceVerificationAction(
            evidence_id=evidence.id,
            opportunity_id=opportunity_id,
            source_document_id=evidence.source_document_id,
            field_name=evidence.field_name,
            action_type="VERIFY",
            previous_status=prev_status,
            new_status=payload.new_status,
            reviewer_id=reviewer_id,
            reviewer_is_authenticated=True,
            reviewer_notes=payload.reviewer_notes,
            selected_value_json=evidence.extracted_value_json,
            superseded_evidence_ids_json=[],
        )
        self.db.add(action)
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=reviewer_id,
                action="EVIDENCE_VERIFIED",
                entity_type="recruitment_field_evidence",
                entity_id=str(evidence.id),
                details_json={
                    "opportunity_id": str(opportunity_id),
                    "field_name": evidence.field_name,
                    "from": prev_status.value,
                    "to": payload.new_status.value,
                    "reviewer_email": reviewer.email,
                    "reviewer_is_authenticated": True,
                },
            )
        )
        self.db.commit()
        self.db.refresh(action)
        return action

    def resolve_conflict(
        self,
        opportunity_id: uuid.UUID,
        evidence_id: uuid.UUID,
        payload: ResolveConflictRequest,
        *,
        reviewer: User,
    ) -> EvidenceVerificationAction:
        selected = self.db.scalars(
            select(RecruitmentFieldEvidence).where(
                RecruitmentFieldEvidence.id == evidence_id,
                RecruitmentFieldEvidence.opportunity_id == opportunity_id,
            )
        ).first()
        if selected is None:
            raise NotFoundError(
                f"Evidence {evidence_id} was not found for notice {opportunity_id}."
            )

        # Find all sibling evidence rows for the exact same field/post.
        siblings = list(
            self.db.scalars(
                select(RecruitmentFieldEvidence).where(
                    RecruitmentFieldEvidence.opportunity_id == opportunity_id,
                    RecruitmentFieldEvidence.recruitment_post_id == selected.recruitment_post_id,
                    RecruitmentFieldEvidence.field_name == selected.field_name,
                    RecruitmentFieldEvidence.id != selected.id,
                )
            ).all()
        )
        if not siblings:
            raise AppError(
                "No conflicting sibling evidence exists for this field.",
                code="NO_CONFLICT_FOUND",
            )

        prev_status = selected.verification_status
        selected.verification_status = FieldVerificationStatus.VERIFIED

        # Preserve every sibling evidence row untouched in DB; record them as superseded.
        superseded_ids: list[str] = []
        for sib in siblings:
            if sib.verification_status == FieldVerificationStatus.CONFLICTING:
                sib.verification_status = FieldVerificationStatus.UNKNOWN
            superseded_ids.append(str(sib.id))

        reviewer_id = str(reviewer.id)
        action = EvidenceVerificationAction(
            evidence_id=selected.id,
            opportunity_id=opportunity_id,
            source_document_id=selected.source_document_id,
            field_name=selected.field_name,
            action_type="RESOLVE_CONFLICT",
            previous_status=prev_status,
            new_status=FieldVerificationStatus.VERIFIED,
            reviewer_id=reviewer_id,
            reviewer_is_authenticated=True,
            reviewer_notes=payload.reviewer_notes,
            resolution_explanation=payload.resolution_explanation,
            selected_value_json=selected.extracted_value_json,
            superseded_evidence_ids_json=superseded_ids,
        )
        self.db.add(action)
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=reviewer_id,
                action="EVIDENCE_CONFLICT_RESOLVED",
                entity_type="recruitment_field_evidence",
                entity_id=str(selected.id),
                details_json={
                    "opportunity_id": str(opportunity_id),
                    "field_name": selected.field_name,
                    "superseded_evidence_ids": superseded_ids,
                    "resolution_explanation": payload.resolution_explanation,
                    "reviewer_email": reviewer.email,
                    "reviewer_is_authenticated": True,
                },
            )
        )
        self.db.commit()
        self.db.refresh(action)
        return action

