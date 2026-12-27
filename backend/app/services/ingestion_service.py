"""Central ingestion, persistence, deduplication, and version-tracking orchestrator.

Shared identically by:
- Manual API source checks (`POST /api/v1/sources/{id}/check`)
- Batch monitoring runs (`POST /api/v1/monitor/run`)
- Scheduled Celery worker tasks (`app/workers/tasks.py`)

Data integrity guarantees:
- Failed source checks NEVER close or deactivate previously collected opportunities.
- Identical raw payloads (same source + SHA-256) are not duplicated on disk or in DB.
- Changed documents at the same URL append a new immutable RawDocument version.
- Opportunities deduplicate on (source_id, external_id), preserve first_seen_at,
  update last_seen_at, and append NotificationVersion records on content change.
"""

import logging
import time
import uuid
from datetime import timezone
from typing import Any

from sqlalchemy.orm import Session

from app.collectors.base import (
    AccessRestrictedError,
    BaseCollector,
    CollectionResult,
    CollectorError,
    NormalizedOpportunity,
    RateLimitExceededError,
    RawArtifact,
    RobotsDisallowedError,
    compute_content_hash,
)
from app.collectors.government.parsers import PARSER_REGISTRY
from app.collectors.government.parsers.tnpsc import (
    TnpscExamDashboardParser,
    classify_non_employment_notice,
)
from app.collectors.http_client import SafeHttpClient
from app.collectors.registry import build_collector_for_source
from app.services.application_links import build_application_link_metadata
from app.services.department_classifier import (
    classify_banking_role,
    classify_experience_detailed,
    classify_opportunity,
    classify_upsc_notice_kind,
)
from app.services.government_intelligence_service import GovernmentIntelligenceService
from app.core.config import Settings, get_settings
from app.database.base import utc_now
from app.models.audit import AuditEvent
from app.models.enums import (
    ActorType,
    ConnectorType,
    MonitorRunStatus,
    NotificationVersionType,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    SourceCheckStatus,
    SourceType,
)
from app.models.opportunity import NotificationVersion, Opportunity
from app.models.source import MonitorRun, RawDocument, Source, SourceCheck
from app.repositories.document_repository import DocumentRepository
from app.repositories.opportunity_repository import OpportunityRepository
from app.repositories.source_repository import SourceRepository
from app.services.deduplication import (
    DIRECT_EMPLOYER_SOURCE_TYPES,
    are_distinct_requisitions,
    build_source_reference,
    compute_dedup_fingerprint,
    merge_source_reference,
)
from app.services.storage import ContentAddressedStorage

logger = logging.getLogger(__name__)


def _build_source_config(source: Source) -> dict[str, Any]:
    config = dict(source.config_json or {})
    config.setdefault("base_url", source.base_url)
    config.setdefault("organization", source.organization or source.name)
    config.setdefault("category", source.category.value)
    if source.robots_policy_url:
        config.setdefault("robots_policy_url", source.robots_policy_url)
    return config


class IngestionService:
    """Coordinates fetching, archiving, deduplication, and persistence per source."""

    def __init__(
        self,
        db: Session,
        *,
        settings: Settings | None = None,
        storage: ContentAddressedStorage | None = None,
        http_client: Any = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.storage = storage or ContentAddressedStorage(self.settings.raw_document_storage_dir)
        self.http_client = http_client
        self.source_repo = SourceRepository(db)
        self.opp_repo = OpportunityRepository(db)
        self.doc_repo = DocumentRepository(db)
        # Per-source O(1) cross-source dedup fingerprint index (avoids O(N*M) full-table scans)
        self._fp_index_cache: dict[uuid.UUID, dict[str, list[uuid.UUID]]] = {}

    def _get_cross_source_fp_index(self, source_id: uuid.UUID) -> dict[str, list[uuid.UUID]]:
        cached = self._fp_index_cache.get(source_id)
        if cached is not None:
            return cached
        from sqlalchemy import select

        index: dict[str, list[uuid.UUID]] = {}
        rows = self.db.execute(
            select(Opportunity.id, Opportunity.metadata_json).where(
                Opportunity.pipeline == PipelineType.PRIVATE,
                Opportunity.source_id != source_id,
            )
        ).all()
        for opp_id, meta in rows:
            fp = (meta or {}).get("dedup_fingerprint")
            if fp:
                index.setdefault(str(fp), []).append(opp_id)
        self._fp_index_cache[source_id] = index
        return index

    def _persist_artifact(
        self, source: Source, check: SourceCheck, artifact: RawArtifact
    ) -> tuple[RawDocument, bool, bool]:
        """Persist immutable raw document with SHA-256 dedup & URL version linking.

        Returns (document, is_new, is_modified_version).
        """
        existing_same_hash = self.doc_repo.get_by_source_and_hash(source.id, artifact.content_hash)
        if existing_same_hash is not None:
            return existing_same_hash, False, False

        raw_bytes = (
            artifact.body.encode("utf-8")
            if isinstance(artifact.body, str)
            else artifact.body
        )
        digest, storage_uri, byte_size = self.storage.save_bytes(
            raw_bytes,
            content_type=artifact.content_type,
            content_hash=artifact.content_hash,
        )

        # Keep text inline only for modest non-binary payloads; PDFs keep extracted_text only.
        raw_text_inline: str | None = None
        clean_ct = (artifact.content_type or "").split(";", 1)[0].strip().lower()
        if clean_ct in ("application/json", "text/html", "text/plain", "application/xhtml+xml"):
            if byte_size <= 250_000:
                raw_text_inline = raw_bytes.decode("utf-8", errors="replace")

        previous_for_url = self.doc_repo.get_latest_for_url(source.id, artifact.source_url)
        parent_id: uuid.UUID | None = None
        version_number = 1
        is_modified = False

        if previous_for_url is not None:
            parent_id = previous_for_url.id
            version_number = previous_for_url.version_number + 1
            previous_for_url.is_latest = False
            is_modified = True

        doc = RawDocument(
            source_id=source.id,
            source_check_id=check.id,
            parent_document_id=parent_id,
            external_id=artifact.external_id,
            source_url=artifact.source_url,
            source_page_url=artifact.source_page_url,
            document_title=(artifact.document_title or "")[:500] or None,
            content_type=artifact.content_type[:120] if artifact.content_type else None,
            content_hash=digest,
            storage_uri=storage_uri,
            raw_content=raw_text_inline,
            extracted_text=artifact.extracted_text,
            extraction_status=artifact.extraction_status,
            version_number=version_number,
            is_latest=True,
            http_status=artifact.http_status,
            byte_size=byte_size,
            http_etag=artifact.http_etag,
            http_last_modified=artifact.http_last_modified,
            headers_json=artifact.headers or {},
            fetched_at=utc_now(),
        )
        self.db.add(doc)
        self.db.flush()
        return doc, True, is_modified

    def _upsert_opportunity(
        self,
        source: Source,
        item: NormalizedOpportunity,
        raw_doc_id: uuid.UUID | None,
    ) -> tuple[Opportunity, bool, bool]:
        """Insert or safely update a normalized opportunity.

        Preserves first_seen_at; never closes opportunities on absent results.
        Returns (opportunity, is_new, is_modified).
        """
        now = utc_now()
        existing = self.opp_repo.get_by_source_and_external_id(source.id, item.external_id)

        metadata = dict(item.metadata_json or {})
        primary_department = item.department[:300] if item.department else None
        is_direct_employer = source.source_type in DIRECT_EMPLOYER_SOURCE_TYPES
        metadata.setdefault("is_direct_employer", is_direct_employer)
        metadata.setdefault("source_category", source.source_type.value)
        dedup_fp: str | None = None

        preserve_canonical = bool(
            metadata.get("preserve_canonical_url")
            or (source.config_json or {}).get("preserve_canonical_url")
        )
        if preserve_canonical:
            metadata["preserve_canonical_url"] = True

        opp_type = item.opportunity_type
        if item.pipeline == PipelineType.PRIVATE:
            cls = classify_opportunity(
                title=item.title,
                source_department=item.department,
                description_text=item.description_text,
                location_text=item.location_text,
                work_mode=item.work_mode.value,
            )
            exp_cls = classify_experience_detailed(
                title=item.title,
                description_text=item.description_text,
                experience_raw=metadata.get("experience_level_raw"),
                has_disclosed_pay=(item.pay_status == PayStatus.DISCLOSED),
            )
            if exp_cls.is_internship and opp_type == OpportunityType.DIRECT_JOB:
                opp_type = OpportunityType.INTERNSHIP
            if item.department:
                metadata.setdefault("source_department", item.department)
            primary_department = cls.primary_department
            metadata.update(
                {
                    "primary_department": cls.primary_department,
                    "specialization": cls.specialization,
                    "experience_level": exp_cls.experience_level,
                    "experience_category": exp_cls.experience_category,
                    "min_years_required": exp_cls.min_years_required,
                    "max_years_required": exp_cls.max_years_required,
                    "is_fresher_friendly": exp_cls.is_fresher_friendly,
                    "is_internship": exp_cls.is_internship,
                    "internship_pay_status": exp_cls.internship_pay_status,
                    "is_graduate_programme": exp_cls.is_graduate_programme,
                    "graduation_years": exp_cls.graduation_years,
                    "experience_reason": exp_cls.experience_reason,
                    "qualification": cls.qualification,
                    "required_skills": cls.required_skills,
                    "is_india_relevant": cls.is_india_relevant,
                    "is_international_remote": cls.is_international_remote,
                    "location_category": cls.location_category,
                }
            )
            dedup_fp = compute_dedup_fingerprint(
                organization=item.organization,
                title=item.title,
                location_text=item.location_text,
                work_mode=item.work_mode.value,
            )
            if dedup_fp:
                metadata["dedup_fingerprint"] = dedup_fp
        else:
            metadata.setdefault("location_category", "INDIA")
            metadata.setdefault("is_india_relevant", True)

        # Populate safe application link metadata & exact UI button label
        link_meta = build_application_link_metadata(
            pipeline=item.pipeline,
            opportunity_type=opp_type,
            status=existing.status if existing is not None else OpportunityStatus.ACTIVE,
            source_url=item.source_url,
            metadata=metadata,
            verified_at_iso=now.isoformat(),
        )
        metadata.update(link_meta)

        incoming_ref = build_source_reference(
            source_id=str(source.id),
            source_name=source.name,
            source_type=source.source_type.value,
            external_id=item.external_id,
            source_url=item.source_url,
            is_direct_employer=is_direct_employer,
            seen_at_iso=now.isoformat(),
            preserve_canonical_url=preserve_canonical,
        )

        # Conservative cross-source deduplication (PRIVATE pipeline only, different source_id).
        # Never merges distinct openings from the same source, different cities, different
        # seniority levels, OR different explicit employer requisition/ref numbers.
        if existing is None and item.pipeline == PipelineType.PRIVATE and dedup_fp is not None:
            fp_index = self._get_cross_source_fp_index(source.id)
            candidate_ids = fp_index.get(dedup_fp, [])
            cross_match = None
            for cand_id in candidate_ids:
                cand = self.db.get(Opportunity, cand_id)
                if cand is not None and not are_distinct_requisitions(cand.metadata_json, metadata):
                    cross_match = cand
                    break
            if cross_match is not None:
                cmeta = dict(cross_match.metadata_json or {})
                cmeta["source_references"] = merge_source_reference(
                    cmeta.get("source_references"), incoming_ref
                )
                # Prefer verified direct employer URL ONLY when the existing canonical record
                # does NOT come from a source whose terms require preserving its canonical URL (e.g. Jobicy).
                existing_is_direct = bool(cmeta.get("is_direct_employer", False))
                existing_must_preserve = bool(cmeta.get("preserve_canonical_url", False))
                if is_direct_employer and not existing_is_direct and not existing_must_preserve:
                    cross_match.source_url = item.source_url
                    cmeta["is_direct_employer"] = True
                    cmeta["application_url"] = item.source_url
                    cmeta["source_category"] = source.source_type.value
                cross_match.metadata_json = cmeta
                cross_match.last_seen_at = now
                if not cross_match.description_text and item.description_text:
                    cross_match.description_text = item.description_text
                if cross_match.application_deadline_at is None and item.application_deadline_at is not None:
                    cross_match.application_deadline_at = item.application_deadline_at
                return cross_match, False, False

        metadata["source_references"] = merge_source_reference(
            metadata.get("source_references"), incoming_ref
        )

        if existing is None:
            opp = Opportunity(
                source_id=source.id,
                raw_document_id=raw_doc_id,
                external_id=item.external_id,
                source_url=item.source_url,
                pipeline=item.pipeline,
                opportunity_type=opp_type,
                category=item.category,
                title=item.title[:500],
                organization=item.organization[:300],
                department=primary_department,
                advertisement_number=item.advertisement_number,
                summary=item.summary,
                description_text=item.description_text,
                location_text=item.location_text[:300] if item.location_text else None,
                state=item.state,
                country=item.country,
                work_mode=item.work_mode,
                geographic_scope=item.geographic_scope,
                pay_status=item.pay_status,
                pay_currency=item.pay_currency,
                compensation_min_annual=item.compensation_min_annual,
                compensation_max_annual=item.compensation_max_annual,
                pay_level=item.pay_level,
                basic_pay=item.basic_pay,
                allowances_info=item.allowances_info,
                compensation_raw=item.compensation_raw,
                published_at=item.published_at,
                application_start_at=item.application_start_at,
                application_deadline_at=item.application_deadline_at,
                fee_payment_deadline_at=item.fee_payment_deadline_at,
                exam_date_at=item.exam_date_at,
                vacancies_count=item.vacancies_count,
                eligibility_summary=item.eligibility_summary,
                first_seen_at=now,
                last_seen_at=now,
                content_hash=item.content_hash,
                current_version_number=1,
                metadata_json=metadata,
                is_verified=False,
            )
            self.db.add(opp)
            self.db.flush()

            if opp.pipeline == PipelineType.GOVERNMENT:
                self.db.add(
                    NotificationVersion(
                        opportunity_id=opp.id,
                        raw_document_id=raw_doc_id,
                        version_number=1,
                        version_type=NotificationVersionType.INITIAL,
                        title=opp.title,
                        source_url=opp.source_url,
                        content_hash=opp.content_hash,
                        published_at=opp.published_at,
                        change_summary="Initial notice captured.",
                        recorded_at=now,
                    )
                )
            return opp, True, False

        # Existing record: always refresh last_seen_at, preserve first_seen_at.
        existing.last_seen_at = now
        if raw_doc_id is not None:
            existing.raw_document_id = raw_doc_id

        content_changed = bool(
            item.content_hash and existing.content_hash and item.content_hash != existing.content_hash
        )
        if not content_changed and existing.title == item.title[:500]:
            return existing, False, False

        diff: dict[str, Any] = {}
        mutable_fields = (
            "title",
            "organization",
            "department",
            "source_url",
            "description_text",
            "location_text",
            "work_mode",
            "published_at",
            "application_deadline_at",
            "exam_date_at",
            "vacancies_count",
        )
        for field in mutable_fields:
            new_val = getattr(item, field)
            if field == "title" and isinstance(new_val, str):
                new_val = new_val[:500]
            if field == "department" and isinstance(new_val, str):
                new_val = new_val[:300]
            if field == "location_text" and isinstance(new_val, str):
                new_val = new_val[:300]
            old_val = getattr(existing, field)
            if new_val is not None and new_val != old_val:
                diff[field] = {"from": str(old_val), "to": str(new_val)}
                setattr(existing, field, new_val)

        if metadata:
            # Preserve previously merged cross-source references when updating the canonical record.
            prev_refs = (existing.metadata_json or {}).get("source_references")
            if isinstance(prev_refs, list):
                merged = list(prev_refs)
                for ref in metadata.get("source_references") or []:
                    merged = merge_source_reference(merged, ref)
                metadata["source_references"] = merged
            existing.metadata_json = metadata
        if primary_department and item.pipeline == PipelineType.PRIVATE:
            existing.department = primary_department
        existing.content_hash = item.content_hash
        existing.current_version_number += 1

        if existing.pipeline == PipelineType.GOVERNMENT:
            self.db.add(
                NotificationVersion(
                    opportunity_id=existing.id,
                    raw_document_id=raw_doc_id,
                    version_number=existing.current_version_number,
                    version_type=NotificationVersionType.REVISION,
                    title=existing.title,
                    source_url=existing.source_url,
                    content_hash=existing.content_hash,
                    published_at=existing.published_at,
                    change_summary="Content hash changed during subsequent monitoring check.",
                    diff_json=diff,
                    recorded_at=now,
                )
            )
        return existing, False, True

    async def check_source(
        self,
        source: Source,
        *,
        collector: BaseCollector | None = None,
    ) -> SourceCheck:
        """Execute a complete monitored check for one Source and persist results."""
        started_at = utc_now()
        perf_start = time.perf_counter()

        check = SourceCheck(
            source_id=source.id,
            started_at=started_at,
            status=SourceCheckStatus.SKIPPED,
            request_metadata={},
        )
        self.db.add(check)
        self.db.flush()

        try:
            active_collector = collector or build_collector_for_source(
                source,
                user_agent=self.settings.collector_user_agent,
                default_timeout_seconds=self.settings.collector_timeout_seconds,
                max_retries=self.settings.collector_max_retries,
                backoff_base_seconds=self.settings.collector_backoff_base_seconds,
                respect_robots_txt=self.settings.collector_respect_robots_txt,
                max_gov_documents_per_check=self.settings.collector_max_gov_documents_per_check,
                http_client=self.http_client,
            )
            result: CollectionResult = await active_collector.collect(_build_source_config(source))
        except RateLimitExceededError as exc:
            return self._finalize_failure(
                source, check, SourceCheckStatus.RATE_LIMITED, exc.message, exc.http_status, perf_start
            )
        except RobotsDisallowedError as exc:
            return self._finalize_failure(
                source, check, SourceCheckStatus.SKIPPED, exc.message, None, perf_start
            )
        except AccessRestrictedError as exc:
            return self._finalize_failure(
                source, check, SourceCheckStatus.FAILED, exc.message, exc.http_status, perf_start
            )
        except CollectorError as exc:
            return self._finalize_failure(
                source, check, SourceCheckStatus.FAILED, exc.message, exc.http_status, perf_start
            )
        except Exception as exc:
            logger.exception("Unexpected error checking source %s", source.name)
            return self._finalize_failure(
                source,
                check,
                SourceCheckStatus.FAILED,
                f"{exc.__class__.__name__}: {exc}",
                None,
                perf_start,
            )

        # Persist raw artifacts first and map URL -> doc ID for opportunity provenance.
        docs_by_url: dict[str, uuid.UUID] = {}
        primary_doc_id: uuid.UUID | None = None
        docs_new = 0
        docs_modified = 0

        for artifact in result.artifacts:
            doc, is_new, is_mod = self._persist_artifact(source, check, artifact)
            docs_by_url[artifact.source_url] = doc.id
            if primary_doc_id is None:
                primary_doc_id = doc.id
            if is_new:
                docs_new += 1
            if is_mod:
                docs_modified += 1

        opps_new = 0
        opps_modified = 0
        opps_expired = 0
        non_employment_excluded: list[dict[str, str | None]] = []
        parser_key = (source.config_json or {}).get("parser_key")
        structured_parser = PARSER_REGISTRY.get(str(parser_key)) if parser_key else None

        if isinstance(structured_parser, TnpscExamDashboardParser) and result.artifacts:
            # Two-stage static HTML ingestion: index cards -> individual detail pages via SafeHttpClient.
            listing_art = result.artifacts[0]
            listing_text = (
                listing_art.body.decode("utf-8", errors="replace")
                if isinstance(listing_art.body, bytes)
                else listing_art.body
            )
            gov_svc = GovernmentIntelligenceService(self.db)
            max_structured = int((source.config_json or {}).get("max_notices_per_check", 25))
            cards = structured_parser.parse_card_links(
                listing_text, base_url=listing_art.source_url
            )[:max_structured]
            detail_client: SafeHttpClient = self.http_client or SafeHttpClient(
                user_agent=self.settings.collector_user_agent,
                timeout_seconds=source.request_timeout_seconds or self.settings.collector_timeout_seconds,
                max_retries=self.settings.collector_max_retries,
                backoff_base_seconds=self.settings.collector_backoff_base_seconds,
                request_delay_seconds=source.request_delay_seconds,
                respect_robots_txt=self.settings.collector_respect_robots_txt,
            )
            for card in cards:
                detail_url = str(card["detail_url"] or "")
                if not detail_url:
                    continue
                try:
                    detail_resp = await detail_client.get(
                        detail_url,
                        accept="text/html,application/xhtml+xml,*/*",
                        check_robots_txt=self.settings.collector_respect_robots_txt,
                        robots_policy_url=source.robots_policy_url,
                        delay_seconds=source.request_delay_seconds,
                    )
                    d_hash = compute_content_hash(detail_resp.content)
                    d_artifact = RawArtifact(
                        source_url=detail_resp.url,
                        source_page_url=listing_art.source_url,
                        document_title=card["title"] or "TNPSC Exam Dashboard Detail",
                        content_type=detail_resp.content_type,
                        content_hash=d_hash,
                        body=detail_resp.content,
                        http_status=detail_resp.status_code,
                        http_etag=detail_resp.etag,
                        http_last_modified=detail_resp.last_modified,
                        headers=detail_resp.headers,
                    )
                    d_doc, d_new, d_mod = self._persist_artifact(source, check, d_artifact)
                    if d_new:
                        docs_new += 1
                    if d_mod:
                        docs_modified += 1
                    notice = structured_parser.parse_detail_page(
                        detail_resp.text,
                        detail_url=detail_resp.url,
                        fallback_title=card["title"],
                        fallback_advt=card["advertisement_number"],
                    )
                    if notice is None:
                        result.warnings.append(f"Could not parse TNPSC detail page: {detail_url}")
                        continue
                    exclusion_reason = classify_non_employment_notice(
                        notice.recruitment_title, detail_resp.text[:3000]
                    )
                    if exclusion_reason is not None:
                        # Archive raw official evidence in raw_documents, but do NOT classify
                        # school-admission notices (e.g., RIMC Class VIII) as employment opportunities.
                        non_employment_excluded.append(
                            {
                                "advertisement_number": notice.advertisement_number,
                                "title": notice.recruitment_title,
                                "detail_url": detail_resp.url,
                                "notification_url": notice.official_notification_link,
                                "reason": exclusion_reason,
                            }
                        )
                        continue
                    ext_key = (
                        f"{notice.official_notification_link}|{notice.recruitment_title[:120]}"
                        if (notice.is_listing_page_fallback and not notice.advertisement_number)
                        else f"{notice.official_notification_link}|{notice.advertisement_number or ''}"
                    )
                    ext_id = f"{parser_key}:{compute_content_hash(ext_key)[:24]}"
                    is_existing = (
                        self.opp_repo.get_by_source_and_external_id(source.id, ext_id) is not None
                    )
                    _opp, p_stats = gov_svc.persist_extraction(
                        source,
                        notice,
                        external_id=ext_id,
                        source_document_id=d_doc.id,
                    )
                    if not is_existing:
                        opps_new += 1
                    elif p_stats["evidence_added"] > 0:
                        opps_modified += 1
                except CollectorError as exc:
                    result.warnings.append(f"Skipped TNPSC detail {detail_url}: {exc.message}")
            opps_expired += self.expire_past_deadline_opportunities(source_id=source.id)
            discovered_count = len(cards)
            new_count = opps_new
            mod_count = opps_modified
        elif structured_parser is not None and result.artifacts:
            # Run portal-specific structured parser against the archived listing artifact.
            listing_art = result.artifacts[0]
            listing_text = (
                listing_art.body.decode("utf-8", errors="replace")
                if isinstance(listing_art.body, bytes)
                else listing_art.body
            )
            gov_svc = GovernmentIntelligenceService(self.db)
            max_structured = int((source.config_json or {}).get("max_notices_per_check", 50))
            parsed_notices = structured_parser.parse_listing(
                listing_text, base_url=listing_art.source_url
            )[:max_structured]
            for notice in parsed_notices:
                if notice.is_listing_page_fallback and not notice.advertisement_number:
                    ext_key = f"{notice.official_notification_link}|{notice.recruitment_title[:120]}"
                else:
                    ext_key = f"{notice.official_notification_link}|{notice.advertisement_number or ''}"
                ext_id = f"{parser_key}:{compute_content_hash(ext_key)[:24]}"
                is_existing = (
                    self.opp_repo.get_by_source_and_external_id(source.id, ext_id) is not None
                )
                opp, p_stats = gov_svc.persist_extraction(
                    source,
                    notice,
                    external_id=ext_id,
                    source_document_id=primary_doc_id,
                )
                # Enrich UPSC & Banking classification metadata transparently without inventing facts.
                meta = dict(opp.metadata_json or {})
                changed_meta = False
                if not meta.get("location_category"):
                    meta["location_category"] = "INDIA"
                    meta["is_india_relevant"] = True
                    changed_meta = True
                if not meta.get("application_button_label"):
                    meta.update(
                        build_application_link_metadata(
                            pipeline=opp.pipeline,
                            opportunity_type=opp.opportunity_type,
                            status=opp.status,
                            source_url=opp.source_url,
                            metadata=meta,
                            verified_at_iso=utc_now().isoformat(),
                        )
                    )
                    changed_meta = True
                if parser_key == "upsc_active_exams":
                    from app.models.enums import OpportunityType as _OppType

                    opp.opportunity_type = _OppType.COMPETITIVE_EXAM
                    meta["upsc_notice_kind"] = classify_upsc_notice_kind(
                        notice.recruitment_title, source_hint="COMPETITIVE_EXAM"
                    )
                    changed_meta = True
                elif parser_key == "upsc_rss_feed":
                    meta["upsc_notice_kind"] = classify_upsc_notice_kind(
                        notice.recruitment_title, source_hint="DIRECT_RECRUITMENT"
                    )
                    changed_meta = True
                elif parser_key in ("sbi_careers", "ibps"):
                    meta["banking_role_category"] = classify_banking_role(
                        f"{notice.recruitment_title} {notice.advertisement_number or ''}"
                    )
                    changed_meta = True
                if changed_meta:
                    opp.metadata_json = meta
                    self.db.commit()
                if not is_existing:
                    opps_new += 1
                elif p_stats["evidence_added"] > 0:
                    opps_modified += 1
            opps_expired += self.expire_past_deadline_opportunities(source_id=source.id)
            discovered_count = len(parsed_notices)
            new_count = opps_new
            mod_count = opps_modified
        else:
            self._fp_index_cache.pop(source.id, None)
            seen_external_ids: set[str] = set()
            for item in result.opportunities:
                seen_external_ids.add(item.external_id)
                doc_id = docs_by_url.get(item.source_url) or primary_doc_id
                _opp, is_new, is_mod = self._upsert_opportunity(source, item, doc_id)
                if is_new:
                    opps_new += 1
                if is_mod:
                    opps_modified += 1

            # For complete private-board API snapshots (HTTP 200), detect removed postings
            # and mark them EXPIRED while preserving historical records intact.
            # SmartRecruiters only expires on complete snapshots (never on truncated pagination).
            is_complete = bool(result.request_metadata.get("is_complete_snapshot", True))
            if (
                source.connector_type
                in (
                    ConnectorType.GREENHOUSE,
                    ConnectorType.LEVER,
                    ConnectorType.ASHBY,
                    ConnectorType.SMARTRECRUITERS,
                )
                and result.http_status == 200
                and is_complete
            ):
                opps_expired = self._expire_removed_board_opportunities(
                    source, seen_external_ids
                )
            opps_expired += self.expire_past_deadline_opportunities(source_id=source.id)

            discovered_count = (
                len(result.opportunities) if result.opportunities else len(result.artifacts)
            )
            new_count = opps_new if result.opportunities else docs_new
            mod_count = opps_modified if result.opportunities else docs_modified

        finished_at = utc_now()
        duration_ms = int((time.perf_counter() - perf_start) * 1000)

        check.completed_at = finished_at
        check.duration_ms = duration_ms
        check.status = (
            SourceCheckStatus.PARTIAL if result.warnings else SourceCheckStatus.SUCCESS
        )
        check.http_status = result.http_status
        check.items_discovered = discovered_count
        check.items_new = new_count
        check.items_updated = mod_count
        check.items_modified = mod_count
        check.request_metadata = {
            **result.request_metadata,
            "warnings": result.warnings,
            "artifacts_count": len(result.artifacts),
            "documents_new": docs_new,
            "documents_modified": docs_modified,
            "opportunities_discovered": len(result.opportunities),
            "opportunities_expired": opps_expired,
            "opportunities_duplicate": max(
                0, discovered_count - new_count - mod_count - len(non_employment_excluded)
            ),
            "non_employment_excluded": non_employment_excluded,
        }

        source.last_checked_at = finished_at
        source.last_successful_check_at = finished_at
        source.last_status = check.status
        if result.primary_content_hash:
            source.last_content_hash = result.primary_content_hash

        self.db.add(
            AuditEvent(
                actor_type=ActorType.COLLECTOR,
                actor_id=source.connector_key,
                action="SOURCE_CHECK_COMPLETED",
                entity_type="source",
                entity_id=str(source.id),
                details_json={
                    "check_id": str(check.id),
                    "status": check.status.value,
                    "discovered": discovered_count,
                    "new": new_count,
                    "modified": mod_count,
                },
            )
        )
        self.db.commit()
        self.db.refresh(check)
        return check

    def _finalize_failure(
        self,
        source: Source,
        check: SourceCheck,
        status: SourceCheckStatus,
        error_message: str,
        http_status: int | None,
        perf_start: float,
    ) -> SourceCheck:
        """Record failure metadata WITHOUT modifying or closing existing opportunities."""
        finished_at = utc_now()
        check.completed_at = finished_at
        check.duration_ms = int((time.perf_counter() - perf_start) * 1000)
        check.status = status
        check.http_status = http_status
        check.error_message = error_message[:2000]

        source.last_checked_at = finished_at
        source.last_status = status

        self.db.add(
            AuditEvent(
                actor_type=ActorType.COLLECTOR,
                actor_id=source.connector_key,
                action="SOURCE_CHECK_FAILED",
                entity_type="source",
                entity_id=str(source.id),
                details_json={
                    "check_id": str(check.id),
                    "status": status.value,
                    "http_status": http_status,
                },
            )
        )
        self.db.commit()
        self.db.refresh(check)
        return check

    def expire_past_deadline_opportunities(self, *, source_id: uuid.UUID | None = None) -> int:
        """Transition ACTIVE opportunities with past application deadlines to EXPIRED.

        Historical records are retained intact; missing deadlines are never invented.
        """
        from sqlalchemy import select

        now = utc_now()
        stmt = select(Opportunity).where(
            Opportunity.status == OpportunityStatus.ACTIVE,
            Opportunity.application_deadline_at.is_not(None),
        )
        if source_id is not None:
            stmt = stmt.where(Opportunity.source_id == source_id)
        expired_count = 0
        for opp in self.db.scalars(stmt).all():
            dl = opp.application_deadline_at
            if dl is None:
                continue
            dl_utc = dl.replace(tzinfo=timezone.utc) if dl.tzinfo is None else dl.astimezone(timezone.utc)
            if dl_utc < now:
                opp.status = OpportunityStatus.EXPIRED
                expired_count += 1
        return expired_count

    def _expire_removed_board_opportunities(
        self, source: Source, seen_external_ids: set[str]
    ) -> int:
        """Mark ACTIVE postings absent from a successful full board snapshot as EXPIRED."""
        from sqlalchemy import select

        active_opps = list(
            self.db.scalars(
                select(Opportunity).where(
                    Opportunity.source_id == source.id,
                    Opportunity.status == OpportunityStatus.ACTIVE,
                )
            ).all()
        )
        now_iso = utc_now().isoformat()
        expired_count = 0
        for opp in active_opps:
            if opp.external_id not in seen_external_ids:
                opp.status = OpportunityStatus.EXPIRED
                meta = dict(opp.metadata_json or {})
                meta["removed_from_board_at"] = now_iso
                opp.metadata_json = meta
                expired_count += 1
        return expired_count

    @staticmethod
    def _is_source_due(source: Source, now) -> bool:
        """Check whether a source's check_interval_minutes has elapsed (60s jitter buffer)."""
        if source.last_checked_at is None:
            return True
        last_checked = (
            source.last_checked_at.replace(tzinfo=timezone.utc)
            if source.last_checked_at.tzinfo is None
            else source.last_checked_at.astimezone(timezone.utc)
        )
        now_utc = (
            now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
        )
        interval_seconds = max(0, (source.check_interval_minutes * 60) - 60)
        elapsed = (now_utc - last_checked).total_seconds()
        return elapsed >= interval_seconds

    async def run_monitoring_batch(
        self,
        *,
        source_ids: list[uuid.UUID] | None = None,
        trigger_type: str = "MANUAL",
        only_due: bool = False,
    ) -> MonitorRun:
        """Run checks sequentially across targeted or all active+reviewed sources."""
        if source_ids:
            targets = [
                src
                for sid in source_ids
                if (src := self.source_repo.get_by_id(sid)) is not None
            ]
        else:
            targets = self.source_repo.list_enabled_for_monitoring()

        not_due_names: list[str] = []
        if only_due:
            now = utc_now()
            due_targets: list[Source] = []
            for src in targets:
                if self._is_source_due(src, now):
                    due_targets.append(src)
                else:
                    not_due_names.append(src.name)
            targets = due_targets

        run = MonitorRun(
            trigger_type=trigger_type,
            status=MonitorRunStatus.RUNNING,
            started_at=utc_now(),
            sources_targeted=len(targets),
            summary_json={},
        )
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)

        check_summaries: list[dict[str, Any]] = []
        succeeded = 0
        failed = 0
        skipped = len(not_due_names)
        total_discovered = 0
        total_new = 0
        total_modified = 0

        for source in targets:
            check = await self.check_source(source)
            total_discovered += check.items_discovered
            total_new += check.items_new
            total_modified += check.items_modified

            if check.status in (SourceCheckStatus.SUCCESS, SourceCheckStatus.PARTIAL):
                succeeded += 1
            elif check.status == SourceCheckStatus.SKIPPED:
                skipped += 1
            else:
                failed += 1

            check_summaries.append(
                {
                    "source_id": str(source.id),
                    "source_name": source.name,
                    "check_id": str(check.id),
                    "status": check.status.value,
                    "http_status": check.http_status,
                    "discovered": check.items_discovered,
                    "new": check.items_new,
                    "modified": check.items_modified,
                    "error_message": check.error_message,
                }
            )

        if failed == 0:
            run.status = MonitorRunStatus.COMPLETED
        elif succeeded > 0:
            run.status = MonitorRunStatus.PARTIAL
        else:
            run.status = MonitorRunStatus.FAILED

        self.expire_past_deadline_opportunities()
        run.completed_at = utc_now()
        run.sources_succeeded = succeeded
        run.sources_failed = failed
        run.sources_skipped = skipped
        run.items_discovered = total_discovered
        run.items_new = total_new
        run.items_modified = total_modified
        run.summary_json = {
            "checks": check_summaries,
            "sources_not_due": not_due_names,
        }
        self.db.commit()
        self.db.refresh(run)
        return run

