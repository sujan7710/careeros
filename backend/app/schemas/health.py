"""Health endpoint response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class DatabaseHealth(BaseModel):
    status: Literal["connected", "unavailable"]
    dialect: str
    error_type: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    environment: str
    timestamp_utc: datetime
    database: DatabaseHealth

