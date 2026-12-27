"""Secure resume upload, private storage, versioning, parsing, and comparison service."""

import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.collectors.base import compute_content_hash
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models.audit import AuditEvent
from app.models.auth import User
from app.models.candidate import Resume
from app.models.enums import ActorType, SkillConfirmationStatus
from app.models.resume_intelligence import ResumeSkill
from app.repositories.profile_repository import ProfileRepository
from app.services.resume_parser import ResumeParser, TextPdfResumeParser
from app.services.skill_normalization_service import SkillNormalizationService
from app.services.storage import ContentAddressedStorage

_PDF_MAGIC = b"%PDF-"
_ALLOWED_MIMES = {"application/pdf", "application/x-pdf", "application/octet-stream"}


def sanitize_filename(name: str | None) -> str:
    base = Path(name or "resume.pdf").name
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip(" ._")
    if not cleaned:
        cleaned = "resume.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:200]


class ResumeService:
    """Manages private PDF resume versions, parsing, skill review, and comparisons."""

    def __init__(
        self,
        db: Session,
        *,
        settings: Settings | None = None,
        parser: ResumeParser | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.storage = ContentAddressedStorage(self.settings.resume_storage_dir)
        self.parser = parser or TextPdfResumeParser()
        self.skill_service = SkillNormalizationService(db)
        self.profile_repo = ProfileRepository(db)

    def _validate_pdf_upload(
        self, *, file_bytes: bytes, file_name: str | None, content_type: str | None
    ) -> str:
        if not file_bytes:
            raise AppError("Uploaded resume file is empty.", code="EMPTY_FILE", status_code=400)
        if len(file_bytes) > self.settings.resume_max_upload_bytes:
            max_mb = self.settings.resume_max_upload_bytes / (1024 * 1024)
            raise AppError(
                f"Resume file exceeds maximum allowed size of {max_mb:.1f} MB.",
                code="FILE_TOO_LARGE",
                status_code=413,
            )

        clean_mime = (content_type or "").split(";", 1)[0].strip().lower()
        if clean_mime and clean_mime not in _ALLOWED_MIMES:
            raise AppError(
                "Only PDF resumes are accepted (application/pdf).",
                code="INVALID_MIME_TYPE",
                status_code=415,
            )

        if not file_bytes.lstrip()[:5].startswith(_PDF_MAGIC):
            raise AppError(
                "File content does not match a valid PDF header (%PDF-).",
                code="INVALID_PDF_CONTENT",
                status_code=400,
            )

        return sanitize_filename(file_name)

    def _get_owned(self, user: User, resume_id: uuid.UUID) -> Resume:
        row = self.db.scalars(
            select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
        ).first()
        if row is None:
            raise NotFoundError(f"Resume {resume_id} was not found.")
        return row

    def _read_stored_bytes(self, resume: Resume) -> bytes:
        if not resume.storage_uri:
            raise NotFoundError("Stored PDF file is missing for this resume.")
        base_dir = Path(self.settings.resume_storage_dir).resolve()
        target = Path(resume.storage_uri).resolve()
        if base_dir not in target.parents:
            raise AppError("Invalid resume storage reference.", code="INVALID_STORAGE_PATH", status_code=400)
        if not target.exists():
            raise NotFoundError("Stored PDF file could not be found on disk.")
        return target.read_bytes()

    def upload_resume(
        self,
        *,
        user: User,
        file_bytes: bytes,
        file_name: str | None,
        content_type: str | None,
        title: str | None = None,
        version_label: str | None = None,
        activate: bool = False,
    ) -> Resume:
        safe_name = self._validate_pdf_upload(
            file_bytes=file_bytes, file_name=file_name, content_type=content_type
        )
        content_hash = compute_content_hash(file_bytes)

        duplicate = self.db.scalars(
            select(Resume).where(
                Resume.user_id == user.id,
                Resume.content_hash == content_hash,
            )
        ).first()
        if duplicate is not None:
            raise ConflictError(
                f"Duplicate resume detected (matches existing version v{duplicate.version_number}: {duplicate.title})."
            )

        profile = self.profile_repo.get_or_create_default()
        _, storage_uri, byte_size = self.storage.save_bytes(
            file_bytes, content_type="application/pdf", content_hash=content_hash
        )

        max_ver = int(
            self.db.scalar(
                select(func.max(Resume.version_number)).where(Resume.user_id == user.id)
            )
            or 0
        )
        existing_count = int(
            self.db.scalar(select(func.count(Resume.id)).where(Resume.user_id == user.id)) or 0
        )
        should_activate = activate or existing_count == 0
        if should_activate:
            for other in self.db.scalars(
                select(Resume).where(Resume.user_id == user.id, Resume.is_active.is_(True))
            ).all():
                other.is_active = False

        parsed = self.parser.parse(file_bytes)
        resume = Resume(
            user_id=user.id,
            profile_id=profile.id,
            version_number=max_ver + 1,
            title=(title or "").strip() or safe_name.rsplit(".", 1)[0],
            version_label=(version_label or "").strip() or f"v{max_ver + 1}",
            file_name=safe_name,
            storage_uri=storage_uri,
            content_hash=content_hash,
            byte_size=byte_size,
            mime_type="application/pdf",
            extraction_status=parsed.status,
            extraction_method=parsed.extraction_method,
            parser_version=parsed.parser_version,
            page_count=parsed.page_count,
            extraction_error=parsed.error_message,
            extracted_text=parsed.raw_text,
            parsed_data_json=parsed.to_parsed_dict(),
            metadata_json={"ocr_enabled": False},
            is_active=should_activate,
        )
        self.db.add(resume)
        self.db.flush()

        # Extract & normalize skills strictly as PENDING (never auto-added to candidate_skills)
        skill_candidates = self.skill_service.extract_from_parsed_resume(parsed)
        self.skill_service.persist_extracted_skills(
            resume=resume,
            user_id=user.id,
            candidates=skill_candidates,
            preserve_existing_reviews=False,
        )

        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="RESUME_UPLOADED",
                entity_type="resume",
                entity_id=str(resume.id),
                details_json={
                    "version_number": resume.version_number,
                    "content_hash": content_hash,
                    "extraction_status": resume.extraction_status.value,
                    "skills_extracted": len(skill_candidates),
                    "is_active": resume.is_active,
                },
            )
        )
        self.db.commit()
        self.db.refresh(resume)
        return resume

    def list_resumes(
        self, user: User, *, limit: int = 25, offset: int = 0
    ) -> tuple[list[Resume], int]:
        total = int(
            self.db.scalar(select(func.count(Resume.id)).where(Resume.user_id == user.id)) or 0
        )
        items = list(
            self.db.scalars(
                select(Resume)
                .where(Resume.user_id == user.id)
                .order_by(Resume.version_number.desc(), Resume.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

    def get_resume(self, user: User, resume_id: uuid.UUID) -> Resume:
        return self._get_owned(user, resume_id)

    def get_resume_download(self, user: User, resume_id: uuid.UUID) -> tuple[bytes, str]:
        resume = self._get_owned(user, resume_id)
        return self._read_stored_bytes(resume), sanitize_filename(resume.file_name)

    def activate_resume(self, user: User, resume_id: uuid.UUID) -> Resume:
        resume = self._get_owned(user, resume_id)
        for other in self.db.scalars(
            select(Resume).where(Resume.user_id == user.id, Resume.is_active.is_(True))
        ).all():
            other.is_active = False
        resume.is_active = True
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="RESUME_ACTIVATED",
                entity_type="resume",
                entity_id=str(resume.id),
                details_json={"version_number": resume.version_number},
            )
        )
        self.db.commit()
        self.db.refresh(resume)
        return resume

    def reparse_resume(self, user: User, resume_id: uuid.UUID) -> Resume:
        resume = self._get_owned(user, resume_id)
        file_bytes = self._read_stored_bytes(resume)
        parsed = self.parser.parse(file_bytes)

        resume.extraction_status = parsed.status
        resume.extraction_method = parsed.extraction_method
        resume.parser_version = parsed.parser_version
        resume.page_count = parsed.page_count
        resume.extraction_error = parsed.error_message
        resume.extracted_text = parsed.raw_text
        resume.parsed_data_json = parsed.to_parsed_dict()

        skill_candidates = self.skill_service.extract_from_parsed_resume(parsed)
        self.skill_service.persist_extracted_skills(
            resume=resume,
            user_id=user.id,
            candidates=skill_candidates,
            preserve_existing_reviews=True,
        )

        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="RESUME_REPARSED",
                entity_type="resume",
                entity_id=str(resume.id),
                details_json={
                    "extraction_status": resume.extraction_status.value,
                    "skills_extracted": len(skill_candidates),
                },
            )
        )
        self.db.commit()
        self.db.refresh(resume)
        return resume

    def delete_resume(self, user: User, resume_id: uuid.UUID) -> None:
        resume = self._get_owned(user, resume_id)
        storage_uri = resume.storage_uri
        was_active = resume.is_active
        details = {
            "title": resume.title,
            "version_number": resume.version_number,
            "content_hash": resume.content_hash,
        }
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="RESUME_DELETED",
                entity_type="resume",
                entity_id=str(resume.id),
                details_json=details,
            )
        )
        self.db.delete(resume)
        self.db.flush()

        # Promote most recent remaining resume if active resume was deleted
        if was_active:
            fallback = self.db.scalars(
                select(Resume)
                .where(Resume.user_id == user.id)
                .order_by(Resume.version_number.desc())
            ).first()
            if fallback is not None:
                fallback.is_active = True

        still_referenced = 0
        if storage_uri:
            still_referenced = int(
                self.db.scalar(
                    select(func.count(Resume.id)).where(Resume.storage_uri == storage_uri)
                )
                or 0
            )
        self.db.commit()

        # Only unlink blob when no other DB record references it
        if storage_uri and still_referenced == 0:
            try:
                base_dir = Path(self.settings.resume_storage_dir).resolve()
                target = Path(storage_uri).resolve()
                if base_dir in target.parents and target.exists():
                    target.unlink()
            except OSError:
                pass

    def list_skills(
        self,
        user: User,
        resume_id: uuid.UUID,
        *,
        confirmation_status: SkillConfirmationStatus | None = None,
    ) -> list[ResumeSkill]:
        self._get_owned(user, resume_id)
        conditions = [ResumeSkill.resume_id == resume_id, ResumeSkill.user_id == user.id]
        if confirmation_status is not None:
            conditions.append(ResumeSkill.confirmation_status == confirmation_status)
        return list(
            self.db.scalars(
                select(ResumeSkill)
                .where(*conditions)
                .order_by(ResumeSkill.is_explicit.desc(), ResumeSkill.normalized_name)
            ).all()
        )

    def skill_counts_map(self, resume_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
        if not resume_ids:
            return {}
        rows = self.db.execute(
            select(
                ResumeSkill.resume_id,
                ResumeSkill.confirmation_status,
                func.count(ResumeSkill.id),
            )
            .where(ResumeSkill.resume_id.in_(resume_ids))
            .group_by(ResumeSkill.resume_id, ResumeSkill.confirmation_status)
        ).all()
        out: dict[uuid.UUID, dict[str, int]] = {}
        for rid, st, cnt in rows:
            bucket = out.setdefault(rid, {"total": 0, "confirmed": 0, "pending": 0, "rejected": 0})
            bucket["total"] += int(cnt)
            bucket[st.value.lower()] = int(cnt)
        return out

    def compare_resumes(
        self, user: User, left_id: uuid.UUID, right_id: uuid.UUID
    ) -> dict[str, Any]:
        left = self._get_owned(user, left_id)
        right = self._get_owned(user, right_id)

        left_skills = {
            s.normalized_name: s
            for s in self.list_skills(user, left_id)
            if s.confirmation_status != SkillConfirmationStatus.REJECTED
        }
        right_skills = {
            s.normalized_name: s
            for s in self.list_skills(user, right_id)
            if s.confirmation_status != SkillConfirmationStatus.REJECTED
        }

        left_keys = set(left_skills)
        right_keys = set(right_skills)

        def _section_counts(r: Resume) -> dict[str, int]:
            pd = r.parsed_data_json or {}
            return {
                k: len(pd.get(k, []))
                for k in (
                    "education",
                    "experience",
                    "internships",
                    "projects",
                    "certifications",
                    "achievements",
                )
            }

        return {
            "left": {
                "id": left.id,
                "title": left.title,
                "version_number": left.version_number,
                "extraction_status": left.extraction_status,
                "page_count": left.page_count,
                "skill_count": len(left_keys),
                "section_counts": _section_counts(left),
            },
            "right": {
                "id": right.id,
                "title": right.title,
                "version_number": right.version_number,
                "extraction_status": right.extraction_status,
                "page_count": right.page_count,
                "skill_count": len(right_keys),
                "section_counts": _section_counts(right),
            },
            "shared_skills": sorted(left_keys & right_keys),
            "only_in_left": sorted(left_keys - right_keys),
            "only_in_right": sorted(right_keys - left_keys),
        }

