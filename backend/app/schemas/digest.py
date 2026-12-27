"""Daily career digest Pydantic v2 schemas."""

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel, PaginatedResponse


class DigestGenerateRequest(BaseModel):
    digest_date: date | None = Field(
        default=None,
        description="Optional Asia/Kolkata date override; defaults to today IST.",
    )
    force_refresh: bool = False


class DigestResponse(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    digest_date: date
    timezone: str
    delivery_status: str
    summary_json: dict[str, Any]
    generated_at: datetime


class DigestListResponse(PaginatedResponse):
    items: list[DigestResponse]

