"""RAG knowledge ingestion, embedding abstraction, and provenance-preserving retrieval.

NOTE: pgvector is NOT installed in the active `postgres:16-alpine` deployment.
Embeddings are stored in PostgreSQL inside `career_knowledge_chunks.embedding_json`
with exact cosine similarity and strict owner isolation (`owner_user_id IS NULL`
for public recruitment/opportunity data, `owner_user_id == user.id` for private data).
"""

import hashlib
import math
import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.collectors.base import compute_content_hash
from app.core.config import Settings, get_settings
from app.database.base import utc_now
from app.models.assistant import CareerKnowledgeChunk
from app.models.auth import User
from app.models.candidate import CandidateProfile, Resume
from app.models.enums import (
    DocumentExtractionStatus,
    FieldVerificationStatus,
    KnowledgeChunkType,
    PipelineType,
    ResumeExtractionStatus,
    SkillConfirmationStatus,
)
from app.models.government_intelligence import RecruitmentFieldEvidence, RecruitmentPost
from app.models.opportunity import Opportunity
from app.models.resume_intelligence import SkillGapAnalysis
from app.models.tracking import Application

_TOKEN_RE = re.compile(r"[a-z0-9\+\#\.]{2,}")


class EmbeddingProvider(ABC):
    model_name: str
    dim: int

    @abstractmethod
    def embed(self, text: str) -> list[float]:
        """Return a normalized embedding vector for `text`."""


class LocalHashEmbeddingProvider(EmbeddingProvider):
    """Deterministic local n-gram feature-hashing embedder (zero external API required)."""

    def __init__(self, *, model_name: str = "careeros-hash-v1", dim: int = 128) -> None:
        self.model_name = model_name
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = _TOKEN_RE.findall((text or "").lower())
        if not tokens:
            return vec
        # Unigrams + bigrams for better phrase matching (e.g., "group ii", "data analyst")
        features = list(tokens) + [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
        for feat in features:
            h = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            sign = 1.0 if (h[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [round(v / norm, 6) for v in vec]
        return vec


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """Optional OpenAI embeddings provider via httpx."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "text-embedding-3-small",
        dim: int = 1536,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: int = 20,
    ) -> None:
        self._api_key = api_key
        self.model_name = model_name
        self.dim = dim
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def embed(self, text: str) -> list[float]:
        with httpx.Client(timeout=self.timeout_seconds) as client:
            res = client.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"model": self.model_name, "input": text[:8000]},
            )
            res.raise_for_status()
            vec = res.json()["data"][0]["embedding"]
            return [float(x) for x in vec]


def build_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    if cfg.embedding_provider.lower() == "openai" and cfg.llm_api_key:
        return OpenAIEmbeddingProvider(
            api_key=cfg.llm_api_key,
            model_name=cfg.embedding_model or "text-embedding-3-small",
            dim=cfg.embedding_dim,
            base_url=cfg.llm_base_url or "https://api.openai.com/v1",
        )
    return LocalHashEmbeddingProvider(model_name=cfg.embedding_model or "careeros-hash-v1", dim=cfg.embedding_dim)


def chunk_text(text: str, *, max_chars: int = 900, overlap: int = 120) -> list[str]:
    """Deterministic paragraph/window chunker preserving readable boundaries."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + max_chars, len(cleaned))
        if end < len(cleaned):
            space = cleaned.rfind(" ", start + max_chars // 2, end)
            if space > start:
                end = space
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return chunks


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


@dataclass(slots=True)
class RetrievedChunk:
    chunk_id: uuid.UUID
    knowledge_type: KnowledgeChunkType
    title: str
    content: str
    score: float
    verification_status: FieldVerificationStatus
    source_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    recruitment_post_id: uuid.UUID | None
    document_id: uuid.UUID | None
    source_url: str | None
    page_number: int | None
    version_info: str | None

    def to_citation_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": str(self.chunk_id),
            "knowledge_type": self.knowledge_type.value,
            "title": self.title,
            "excerpt": self.content[:280],
            "score": round(self.score, 4),
            "verification_status": self.verification_status.value,
            "opportunity_id": str(self.opportunity_id) if self.opportunity_id else None,
            "recruitment_post_id": str(self.recruitment_post_id) if self.recruitment_post_id else None,
            "document_id": str(self.document_id) if self.document_id else None,
            "source_url": self.source_url,
            "page_number": self.page_number,
            "version_info": self.version_info,
        }


class CareerKnowledgeService:
    """Indexes CAREEROS public & private records and retrieves provenance-tagged chunks."""

    def __init__(
        self,
        db: Session,
        *,
        settings: Settings | None = None,
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.embedder = embedder or build_embedding_provider(self.settings)

    def _upsert_chunk(
        self,
        *,
        owner_user_id: uuid.UUID | None,
        knowledge_type: KnowledgeChunkType,
        source_ref_id: str,
        chunk_index: int,
        title: str,
        content: str,
        verification_status: FieldVerificationStatus,
        source_id: uuid.UUID | None = None,
        opportunity_id: uuid.UUID | None = None,
        recruitment_post_id: uuid.UUID | None = None,
        document_id: uuid.UUID | None = None,
        source_url: str | None = None,
        page_number: int | None = None,
        version_info: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> bool:
        """Upsert chunk idempotently. Returns True if created or updated."""
        cleaned = (content or "").strip()
        if not cleaned:
            return False
        content_hash = compute_content_hash(f"{title}\n{cleaned}\n{verification_status.value}")

        existing = self.db.scalars(
            select(CareerKnowledgeChunk).where(
                CareerKnowledgeChunk.knowledge_type == knowledge_type,
                CareerKnowledgeChunk.source_ref_id == source_ref_id,
                CareerKnowledgeChunk.chunk_index == chunk_index,
            )
        ).first()

        if existing is not None:
            if (
                existing.content_hash == content_hash
                and existing.embedding_model == self.embedder.model_name
                and existing.owner_user_id == owner_user_id
            ):
                return False
            existing.owner_user_id = owner_user_id
            existing.title = title[:500]
            existing.content = cleaned
            existing.content_hash = content_hash
            existing.verification_status = verification_status
            existing.source_url = source_url
            existing.page_number = page_number
            existing.version_info = version_info
            existing.embedding_model = self.embedder.model_name
            vec = self.embedder.embed(f"{title} {cleaned}")
            existing.embedding_dim = len(vec)
            existing.embedding_json = vec
            existing.metadata_json = metadata_json or {}
            existing.indexed_at = utc_now()
            return True

        vec = self.embedder.embed(f"{title} {cleaned}")
        self.db.add(
            CareerKnowledgeChunk(
                owner_user_id=owner_user_id,
                knowledge_type=knowledge_type,
                source_ref_id=source_ref_id[:160],
                chunk_index=chunk_index,
                source_id=source_id,
                opportunity_id=opportunity_id,
                recruitment_post_id=recruitment_post_id,
                document_id=document_id,
                source_url=source_url,
                page_number=page_number,
                version_info=version_info,
                verification_status=verification_status,
                title=title[:500],
                content=cleaned,
                content_hash=content_hash,
                embedding_model=self.embedder.model_name,
                embedding_dim=len(vec),
                embedding_json=vec,
                metadata_json=metadata_json or {},
                indexed_at=utc_now(),
            )
        )
        return True

    def reindex_for_user(self, user: User) -> dict[str, int]:
        """Reindex public opportunities/notices/evidence plus this user's private records."""
        counts = {"public_indexed": 0, "private_indexed": 0, "skipped_ocr_required": 0}

        # A. Public opportunities (owner_user_id = None)
        for opp in self.db.scalars(select(Opportunity)).all():
            ktype = (
                KnowledgeChunkType.GOVERNMENT_NOTICE
                if opp.pipeline == PipelineType.GOVERNMENT
                else KnowledgeChunkType.PRIVATE_OPPORTUNITY
            )
            ver = FieldVerificationStatus.VERIFIED if opp.is_verified else FieldVerificationStatus.UNVERIFIED
            parts = [
                f"Title: {opp.title}",
                f"Organization: {opp.organization}",
                f"Category: {opp.category.value}",
            ]
            if opp.advertisement_number:
                parts.append(f"Advertisement No: {opp.advertisement_number}")
            if opp.location_text:
                parts.append(f"Location: {opp.location_text}")
            if opp.application_deadline_at:
                parts.append(f"Application deadline: {opp.application_deadline_at.date().isoformat()}")
            if opp.exam_date_at:
                parts.append(f"Exam date: {opp.exam_date_at.date().isoformat()}")
            if opp.vacancies_count is not None:
                parts.append(f"Vacancies: {opp.vacancies_count}")
            if opp.pay_level:
                parts.append(f"Pay level: {opp.pay_level}")
            if opp.eligibility_summary:
                parts.append(f"Eligibility: {opp.eligibility_summary}")
            if opp.description_text:
                parts.append(opp.description_text)

            for idx, piece in enumerate(chunk_text("\n".join(parts))):
                if self._upsert_chunk(
                    owner_user_id=None,
                    knowledge_type=ktype,
                    source_ref_id=str(opp.id),
                    chunk_index=idx,
                    title=f"{opp.organization} — {opp.title}",
                    content=piece,
                    verification_status=ver,
                    source_id=opp.source_id,
                    opportunity_id=opp.id,
                    document_id=opp.raw_document_id,
                    source_url=opp.source_url,
                    version_info=f"v{opp.current_version_number}",
                    metadata_json={"category": opp.category.value, "pay_status": opp.pay_status.value},
                ):
                    counts["public_indexed"] += 1

        # B. Recruitment posts
        for post in self.db.scalars(select(RecruitmentPost)).all():
            text_parts = [f"Post: {post.post_name}"]
            if post.vacancies_count is not None:
                text_parts.append(f"Vacancies: {post.vacancies_count}")
            if post.required_degree:
                text_parts.append(f"Degree: {post.required_degree}")
            if post.required_specialization:
                text_parts.append(f"Specialization: {post.required_specialization}")
            if post.min_age is not None or post.max_age is not None:
                text_parts.append(f"Age: {post.min_age}-{post.max_age} (cutoff: {post.age_cutoff_date})")
            if post.pay_level:
                text_parts.append(f"Pay level: {post.pay_level}")
            if self._upsert_chunk(
                owner_user_id=None,
                knowledge_type=KnowledgeChunkType.RECRUITMENT_POST,
                source_ref_id=str(post.id),
                chunk_index=0,
                title=f"Post: {post.post_name}",
                content="; ".join(text_parts),
                verification_status=post.verification_status,
                opportunity_id=post.opportunity_id,
                recruitment_post_id=post.id,
            ):
                counts["public_indexed"] += 1

        # C. Recruitment field evidence (preserving VERIFIED / UNVERIFIED / CONFLICTING / OCR_REQUIRED)
        for ev in self.db.scalars(select(RecruitmentFieldEvidence)).all():
            if ev.verification_status == FieldVerificationStatus.OCR_REQUIRED:
                counts["skipped_ocr_required"] += 1
                continue
            body = f"Field {ev.field_name}: {ev.extracted_value_text or 'UNKNOWN'}. Evidence: {ev.evidence_text}"
            if self._upsert_chunk(
                owner_user_id=None,
                knowledge_type=KnowledgeChunkType.FIELD_EVIDENCE,
                source_ref_id=str(ev.id),
                chunk_index=0,
                title=f"Evidence ({ev.field_name})",
                content=body,
                verification_status=ev.verification_status,
                opportunity_id=ev.opportunity_id,
                recruitment_post_id=ev.recruitment_post_id,
                document_id=ev.source_document_id,
                source_url=ev.source_url,
                page_number=ev.page_number,
            ):
                counts["public_indexed"] += 1

        # D. Private candidate profile (isolated by user.id)
        prof = self.db.scalars(select(CandidateProfile).where(CandidateProfile.profile_key == "default")).first()
        if prof is not None:
            p_parts = [
                f"Degree: {prof.degree or 'UNKNOWN'}",
                f"Specialization: {prof.specialization or 'UNKNOWN'}",
                f"Education status: {prof.education_status.value if prof.education_status else 'UNKNOWN'}",
                f"Domicile: {prof.state_of_domicile or 'UNKNOWN'}",
                f"Skills: {', '.join(s.name for s in prof.skills) if prof.skills else 'None confirmed'}",
            ]
            if self._upsert_chunk(
                owner_user_id=user.id,
                knowledge_type=KnowledgeChunkType.CANDIDATE_PROFILE,
                source_ref_id=f"{user.id}:profile",
                chunk_index=0,
                title="Candidate Profile Summary",
                content="; ".join(p_parts),
                verification_status=FieldVerificationStatus.VERIFIED,
                version_info=f"profile-v{prof.profile_version}",
            ):
                counts["private_indexed"] += 1

        # E. User's resumes (NEVER index OCR_REQUIRED or FAILED as valid text)
        user_resumes = list(self.db.scalars(select(Resume).where(Resume.user_id == user.id)).all())
        for res in user_resumes:
            if res.extraction_status == ResumeExtractionStatus.OCR_REQUIRED:
                counts["skipped_ocr_required"] += 1
                continue
            if res.extraction_status == ResumeExtractionStatus.FAILED or not res.extracted_text:
                continue
            confirmed = [
                s.normalized_name
                for s in res.extracted_skills
                if s.confirmation_status == SkillConfirmationStatus.CONFIRMED
            ]
            if confirmed:
                if self._upsert_chunk(
                    owner_user_id=user.id,
                    knowledge_type=KnowledgeChunkType.RESUME_SECTION,
                    source_ref_id=f"{res.id}:confirmed_skills",
                    chunk_index=0,
                    title=f"Resume v{res.version_number} Confirmed Skills",
                    content=f"Confirmed skills: {', '.join(confirmed)}",
                    verification_status=FieldVerificationStatus.VERIFIED,
                    version_info=f"v{res.version_number}",
                ):
                    counts["private_indexed"] += 1
            for idx, piece in enumerate(chunk_text(res.extracted_text)):
                if self._upsert_chunk(
                    owner_user_id=user.id,
                    knowledge_type=KnowledgeChunkType.RESUME_SECTION,
                    source_ref_id=str(res.id),
                    chunk_index=idx,
                    title=f"Resume v{res.version_number} — {res.title}",
                    content=piece,
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                    version_info=f"v{res.version_number}",
                ):
                    counts["private_indexed"] += 1

        # F. User's persisted skill gap analyses
        for ga in self.db.scalars(select(SkillGapAnalysis).where(SkillGapAnalysis.user_id == user.id)).all():
            summary_txt = f"Skill gap summary counts: {ga.summary_counts_json}. Note: {ga.overall_note}"
            if self._upsert_chunk(
                owner_user_id=user.id,
                knowledge_type=KnowledgeChunkType.SKILL_GAP,
                source_ref_id=str(ga.id),
                chunk_index=0,
                title="Persisted Skill Gap Analysis",
                content=summary_txt,
                verification_status=FieldVerificationStatus.UNVERIFIED,
                opportunity_id=ga.opportunity_id,
            ):
                counts["private_indexed"] += 1

        # G. User's applications
        for app_row in self.db.scalars(select(Application).where(Application.user_id == user.id)).all():
            a_txt = (
                f"Application: {app_row.title_snapshot} at {app_row.organization_snapshot} | "
                f"Status: {app_row.status.value} | Deadline: {app_row.application_deadline or 'UNKNOWN'} | "
                f"Exam: {app_row.exam_date or 'UNKNOWN'}"
            )
            if self._upsert_chunk(
                owner_user_id=user.id,
                knowledge_type=KnowledgeChunkType.APPLICATION,
                source_ref_id=str(app_row.id),
                chunk_index=0,
                title=f"Application: {app_row.title_snapshot}",
                content=a_txt,
                verification_status=FieldVerificationStatus.VERIFIED,
                opportunity_id=app_row.opportunity_id,
                source_url=app_row.source_url_snapshot,
            ):
                counts["private_indexed"] += 1

        self.db.commit()
        return counts

    def retrieve(
        self,
        *,
        user: User,
        query: str,
        top_k: int = 5,
        knowledge_types: list[KnowledgeChunkType] | None = None,
        opportunity_id: uuid.UUID | None = None,
    ) -> list[RetrievedChunk]:
        """Retrieve relevant chunks strictly enforcing user isolation (`NULL` or `user.id`)."""
        conditions = [
            or_(
                CareerKnowledgeChunk.owner_user_id.is_(None),
                CareerKnowledgeChunk.owner_user_id == user.id,
            )
        ]
        if knowledge_types:
            conditions.append(CareerKnowledgeChunk.knowledge_type.in_(knowledge_types))
        if opportunity_id is not None:
            conditions.append(CareerKnowledgeChunk.opportunity_id == opportunity_id)

        rows = list(self.db.scalars(select(CareerKnowledgeChunk).where(*conditions)).all())
        if not rows:
            return []

        q_vec = self.embedder.embed(query)
        q_tokens = set(_TOKEN_RE.findall((query or "").lower()))

        scored: list[tuple[float, CareerKnowledgeChunk]] = []
        for row in rows:
            sim = cosine_similarity(q_vec, row.embedding_json or [])
            # Light lexical boost so exact acronym queries (e.g., "TNPSC", "UPSC", "SQL") rank sharply
            row_tokens = set(_TOKEN_RE.findall(f"{row.title} {row.content}".lower()))
            lexical = len(q_tokens & row_tokens) / max(len(q_tokens), 1) if q_tokens else 0.0
            score = 0.65 * max(sim, 0.0) + 0.35 * lexical
            # Guard against feature-hash bucket collisions returning unrelated chunks
            if (lexical > 0.0 and score > 0.08) or sim >= 0.25:
                scored.append((score, row))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            RetrievedChunk(
                chunk_id=r.id,
                knowledge_type=r.knowledge_type,
                title=r.title,
                content=r.content,
                score=sc,
                verification_status=r.verification_status,
                source_id=r.source_id,
                opportunity_id=r.opportunity_id,
                recruitment_post_id=r.recruitment_post_id,
                document_id=r.document_id,
                source_url=r.source_url,
                page_number=r.page_number,
                version_info=r.version_info,
            )
            for sc, r in scored[: max(1, min(top_k, 12))]
        ]

