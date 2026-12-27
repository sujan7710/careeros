"""Business logic for opportunity querying and detail retrieval."""

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.enums import (
    GeographicScope,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    WorkMode,
)
from app.repositories.opportunity_repository import OpportunityRepository
from app.schemas.opportunity import (
    OpportunityDetailResponse,
    OpportunityListResponse,
    OpportunitySummaryResponse,
)
from app.services.application_links import build_application_link_metadata


def _ensure_link_metadata(schema: OpportunitySummaryResponse) -> OpportunitySummaryResponse:
    meta = dict(schema.metadata_json or {})
    if not meta.get("application_button_label"):
        meta.update(
            build_application_link_metadata(
                pipeline=schema.pipeline,
                opportunity_type=schema.opportunity_type,
                status=schema.status,
                source_url=schema.source_url,
                metadata=meta,
            )
        )
        schema.metadata_json = meta
    return schema


class OpportunityService:
    def __init__(self, db: Session) -> None:
        self.repo = OpportunityRepository(db)

    def list_opportunities(
        self,
        *,
        pipeline: PipelineType | None = None,
        category: OpportunityCategory | None = None,
        opportunity_type: OpportunityType | None = None,
        status: OpportunityStatus | None = None,
        pay_status: PayStatus | None = None,
        geographic_scope: GeographicScope | None = None,
        work_mode: WorkMode | None = None,
        source_id: uuid.UUID | None = None,
        state: str | None = None,
        department: str | None = None,
        organization: str | None = None,
        search: str | None = None,
        closing_within_days: int | None = None,
        core_engineering_only: bool = False,
        data_ai_only: bool = False,
        experience_category: str | None = None,
        graduation_year: int | None = None,
        fresher_only: bool = False,
        internship_only: bool = False,
        graduate_programme_only: bool = False,
        specialization: str | None = None,
        sort: str = "deadline",
        limit: int = 25,
        offset: int = 0,
    ) -> OpportunityListResponse:
        rows, total = self.repo.list_opportunities(
            pipeline=pipeline,
            category=category,
            opportunity_type=opportunity_type,
            status=status,
            pay_status=pay_status,
            geographic_scope=geographic_scope,
            work_mode=work_mode,
            source_id=source_id,
            state=state,
            department=department,
            organization=organization,
            search=search,
            closing_within_days=closing_within_days,
            core_engineering_only=core_engineering_only,
            data_ai_only=data_ai_only,
            experience_category=experience_category,
            graduation_year=graduation_year,
            fresher_only=fresher_only,
            internship_only=internship_only,
            graduate_programme_only=graduate_programme_only,
            specialization=specialization,
            sort=sort,
            limit=limit,
            offset=offset,
        )
        items: list[OpportunitySummaryResponse] = []
        for opp in rows:
            schema = OpportunitySummaryResponse.model_validate(opp)
            schema.source_name = opp.source.name if opp.source else None
            _ensure_link_metadata(schema)
            items.append(schema)

        return OpportunityListResponse(items=items, total=total, limit=limit, offset=offset)

    def get_opportunity_detail(self, opportunity_id: uuid.UUID) -> OpportunityDetailResponse:
        opp = self.repo.get_by_id(opportunity_id)
        if opp is None:
            raise NotFoundError(f"Opportunity {opportunity_id} was not found.")
        detail = OpportunityDetailResponse.model_validate(opp)
        detail.source_name = opp.source.name if opp.source else None
        _ensure_link_metadata(detail)
        return detail
