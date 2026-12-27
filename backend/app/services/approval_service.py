"""Human-in-the-loop approval service bound to user, exact payload SHA-256, and expiry TTL."""

import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.collectors.base import compute_content_hash
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.database.base import utc_now
from app.models.assistant import AssistantApproval
from app.models.audit import AuditEvent
from app.models.auth import User
from app.models.enums import (
    ActorType,
    ApprovalActionType,
    ApprovalStatus,
    ApplicationStatus,
    ApplicationType,
    SkillProficiency,
)
from app.schemas.application import ApplicationCreate, ApplicationUpdate
from app.services.alert_service import AlertService
from app.services.application_service import ApplicationService
from app.services.skill_normalization_service import SkillNormalizationService


def _canonical_payload_hash(action_type: ApprovalActionType, payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"action_type": action_type.value, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
    )
    return compute_content_hash(canonical)


class ApprovalService:
    """Creates, validates, expires, and executes user-approved mutating assistant actions."""

    def __init__(self, db: Session, *, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()

    def create_approval(
        self,
        *,
        user: User,
        conversation_id: uuid.UUID,
        action_type: ApprovalActionType,
        action_summary: str,
        payload: dict[str, Any],
        message_id: uuid.UUID | None = None,
    ) -> AssistantApproval:
        expires_at = utc_now() + timedelta(minutes=self.settings.assistant_approval_ttl_minutes)
        approval = AssistantApproval(
            user_id=user.id,
            conversation_id=conversation_id,
            message_id=message_id,
            action_type=action_type,
            action_summary=action_summary[:500],
            payload_json=payload,
            payload_hash=_canonical_payload_hash(action_type, payload),
            status=ApprovalStatus.PENDING,
            expires_at=expires_at,
        )
        self.db.add(approval)
        self.db.flush()
        self.db.add(
            AuditEvent(
                actor_type=ActorType.AGENT,
                actor_id=str(user.id),
                action="ASSISTANT_APPROVAL_REQUESTED",
                entity_type="assistant_approval",
                entity_id=str(approval.id),
                details_json={"action_type": action_type.value, "payload_hash": approval.payload_hash},
            )
        )
        self.db.commit()
        self.db.refresh(approval)
        return approval

    def _get_owned(self, user: User, approval_id: uuid.UUID) -> AssistantApproval:
        row = self.db.scalars(
            select(AssistantApproval).where(
                AssistantApproval.id == approval_id,
                AssistantApproval.user_id == user.id,
            )
        ).first()
        if row is None:
            raise NotFoundError(f"Approval {approval_id} was not found.")
        return row

    def approve_and_execute(self, user: User, approval_id: uuid.UUID) -> AssistantApproval:
        row = self._get_owned(user, approval_id)
        if row.status != ApprovalStatus.PENDING:
            raise ConflictError(
                f"Approval cannot be replayed or decided again (current status: {row.status.value})."
            )
        now = utc_now()
        if row.expires_at.replace(tzinfo=now.tzinfo) <= now:
            row.status = ApprovalStatus.EXPIRED
            row.decided_at = now
            self.db.commit()
            raise AppError(
                "This approval request has expired. Please request the action again.",
                code="APPROVAL_EXPIRED",
                status_code=410,
            )

        # Verify payload integrity against bound SHA-256 hash before claiming execution slot
        expected_hash = _canonical_payload_hash(row.action_type, row.payload_json or {})
        if row.payload_hash != expected_hash:
            row.status = ApprovalStatus.FAILED
            row.decided_at = now
            self.db.commit()
            raise AppError(
                "Approval payload integrity verification failed.",
                code="APPROVAL_HASH_MISMATCH",
                status_code=409,
            )

        # Single atomic database transaction for claim + business operation + audit + EXECUTED.
        # Because all currently supported actions are pure DB operations in the same PostgreSQL
        # database, a crash before commit rolls back BOTH the approval claim and business writes,
        # leaving the approval cleanly PENDING (no stuck APPROVED limbo, no partial side effects).
        claim = self.db.execute(
            update(AssistantApproval)
            .where(
                AssistantApproval.id == approval_id,
                AssistantApproval.user_id == user.id,
                AssistantApproval.status == ApprovalStatus.PENDING,
            )
            .values(status=ApprovalStatus.EXECUTED, decided_at=now, executed_at=now)
        )
        if (claim.rowcount or 0) != 1:
            self.db.rollback()
            raise ConflictError("Approval was already claimed, executed, or rejected concurrently.")

        try:
            result = self._execute_action(user, row.action_type, row.payload_json or {}, commit=False)
            self.db.execute(
                update(AssistantApproval)
                .where(AssistantApproval.id == approval_id)
                .values(execution_result_json=result)
            )
            self.db.add(
                AuditEvent(
                    actor_type=ActorType.USER,
                    actor_id=str(user.id),
                    action="ASSISTANT_APPROVAL_EXECUTED",
                    entity_type="assistant_approval",
                    entity_id=str(row.id),
                    details_json={"action_type": row.action_type.value, "result": result},
                )
            )
            self.db.commit()
            self.db.refresh(row)
            return row
        except Exception as exc:
            # Roll back the uncommitted EXECUTED claim AND any partial business flushes atomically.
            self.db.rollback()
            self.db.execute(
                update(AssistantApproval)
                .where(
                    AssistantApproval.id == approval_id,
                    AssistantApproval.user_id == user.id,
                    AssistantApproval.status == ApprovalStatus.PENDING,
                )
                .values(
                    status=ApprovalStatus.FAILED,
                    decided_at=now,
                    execution_result_json={"error": str(exc)[:300]},
                )
            )
            self.db.commit()
            raise

    def reject(self, user: User, approval_id: uuid.UUID) -> AssistantApproval:
        row = self._get_owned(user, approval_id)
        now = utc_now()
        claim = self.db.execute(
            update(AssistantApproval)
            .where(
                AssistantApproval.id == approval_id,
                AssistantApproval.user_id == user.id,
                AssistantApproval.status == ApprovalStatus.PENDING,
            )
            .values(status=ApprovalStatus.REJECTED, decided_at=now)
        )
        if (claim.rowcount or 0) != 1:
            self.db.rollback()
            raise ConflictError(f"Approval already finalized (status: {row.status.value}).")
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="ASSISTANT_APPROVAL_REJECTED",
                entity_type="assistant_approval",
                entity_id=str(row.id),
                details_json={"action_type": row.action_type.value},
            )
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def _execute_action(
        self,
        user: User,
        action_type: ApprovalActionType,
        payload: dict[str, Any],
        *,
        commit: bool = False,
    ) -> dict[str, Any]:
        if action_type == ApprovalActionType.CREATE_APPLICATION:
            created = ApplicationService(self.db).create_application(
                user,
                ApplicationCreate(
                    organization=str(payload["organization"]),
                    title=str(payload["title"]),
                    application_type=ApplicationType(payload.get("application_type", "PRIVATE_JOB")),
                    status=ApplicationStatus(payload.get("status", "INTERESTED")),
                    opportunity_id=uuid.UUID(payload["opportunity_id"]) if payload.get("opportunity_id") else None,
                    notes=payload.get("notes"),
                ),
                commit=commit,
            )
            return {"application_id": str(created.id), "status": created.status.value}

        if action_type == ApprovalActionType.UPDATE_APPLICATION_STATUS:
            updated = ApplicationService(self.db).update_application(
                user,
                uuid.UUID(str(payload["application_id"])),
                ApplicationUpdate(status=ApplicationStatus(str(payload["status"]))),
                commit=commit,
            )
            return {"application_id": str(updated.id), "status": updated.status.value}

        if action_type == ApprovalActionType.DISMISS_ALERT:
            dismissed = AlertService(self.db).dismiss(
                user, uuid.UUID(str(payload["alert_id"])), commit=commit
            )
            return {"alert_id": str(dismissed.id), "status": dismissed.status.value}

        if action_type == ApprovalActionType.CONFIRM_RESUME_SKILL:
            skill = SkillNormalizationService(self.db).confirm_skill(
                user=user,
                resume_id=uuid.UUID(str(payload["resume_id"])),
                skill_id=uuid.UUID(str(payload["skill_id"])),
                proficiency=SkillProficiency(payload.get("proficiency", "UNKNOWN")),
                commit=commit,
            )
            return {
                "resume_skill_id": str(skill.id),
                "normalized_name": skill.normalized_name,
                "confirmation_status": skill.confirmation_status.value,
            }

        raise AppError(f"Unsupported approval action type: {action_type.value}", code="UNSUPPORTED_ACTION")

