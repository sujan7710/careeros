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
)
from app.repositories.opportunity_repository import OpportunityRepository
from app.schemas.opportunity import (
    OpportunityDetailResponse,
    OpportunityListResponse,
    OpportunitySummaryResponse,
)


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
        state: str | None = None,
        department: str | None = None,
        search: str | None = None,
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
            state=state,
            department=department,
            search=search,
            limit=limit,
            offset=offset,
        )
        items: list[OpportunitySummaryResponse] = []
        for opp in rows:
            schema = OpportunitySummaryResponse.model_validate(opp)
            schema.source_name = opp.source.name if opp.source else None
            items.append(schema)

        return OpportunityListResponse(items=items, total=total, limit=limit, offset=offset)

    def get_opportunity_detail(self, opportunity_id: uuid.UUID) -> OpportunityDetailResponse:
        opp = self.repo.get_by_id(opportunity_id)
        if opp is None:
            raise NotFoundError(f"Opportunity {opportunity_id} was not found.")
        detail = OpportunityDetailResponse.model_validate(opp)
        detail.source_name = opp.source.name if opp.source else None
        return detail

