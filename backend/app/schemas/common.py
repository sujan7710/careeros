"""Shared Pydantic schema helpers."""

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    """Base response schema supporting ORM object serialization."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedResponse(BaseModel):
    """Generic paginated list response."""

    total: int
    limit: int
    offset: int

