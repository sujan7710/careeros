"""Authentication request/response Pydantic v2 schemas (never expose password hashes)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.common import ORMModel


class InitializeOwnerRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    email: EmailStr
    username: str | None = Field(default=None, min_length=3, max_length=80)
    password: str = Field(..., min_length=12, max_length=256)


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    identifier: str = Field(..., min_length=3, max_length=255, description="Email or username.")
    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=12, max_length=256)


class UserResponse(ORMModel):
    id: uuid.UUID
    email: str
    username: str | None
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None


class AuthSessionResponse(BaseModel):
    user: UserResponse
    session_expires_at: datetime
    csrf_token: str

