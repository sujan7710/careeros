"""Single-owner authentication and server-side session lifecycle service."""

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ConflictError
from app.core.security import (
    constant_time_equal,
    generate_token,
    hash_password,
    hash_token,
    needs_rehash,
    validate_password_strength,
    verify_dummy_password,
    verify_password,
)
from app.database.base import utc_now
from app.models.audit import AuditEvent
from app.models.auth import User, UserSession
from app.models.enums import ActorType


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g., from SQLite) to timezone-aware UTC."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class AuthService:
    def __init__(self, db: Session, *, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()

    def owner_exists(self) -> bool:
        count = int(self.db.scalar(select(func.count(User.id))) or 0)
        return count > 0

    def initialize_owner(
        self,
        *,
        email: str,
        password: str,
        username: str | None = None,
    ) -> User:
        if self.owner_exists():
            raise ConflictError("An owner account has already been initialized.")

        pw_errors = validate_password_strength(password)
        if pw_errors:
            raise AppError(
                "Password does not meet security requirements.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="WEAK_PASSWORD",
                details=pw_errors,
            )

        clean_email = email.strip().lower()
        clean_username = username.strip().lower() if username else None

        user = User(
            email=clean_email,
            username=clean_username,
            password_hash=hash_password(password),
            role="OWNER",
            is_active=True,
        )
        self.db.add(user)
        self.db.flush()
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="OWNER_INITIALIZED",
                entity_type="user",
                entity_id=str(user.id),
                details_json={"role": user.role},
            )
        )
        self.db.commit()
        self.db.refresh(user)
        return user

    def authenticate_user(self, identifier: str, password: str) -> User | None:
        key = identifier.strip().lower()
        user = self.db.scalars(
            select(User).where(or_(User.email == key, User.username == key))
        ).first()
        if user is None:
            verify_dummy_password(password)
            return None
        if not user.is_active:
            verify_dummy_password(password)
            return None
        if not verify_password(password, user.password_hash):
            return None

        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        user.last_login_at = utc_now()
        self.db.commit()
        self.db.refresh(user)
        return user

    def create_session(
        self,
        user: User,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[UserSession, str, str]:
        """Create a new server-side session returning (session, raw_session_token, raw_csrf_token)."""
        raw_session_token = generate_token()
        raw_csrf_token = generate_token()
        now = utc_now()
        expires_at = now + timedelta(hours=self.settings.auth_session_ttl_hours)

        session_row = UserSession(
            user_id=user.id,
            token_hash=hash_token(raw_session_token),
            csrf_token_hash=hash_token(raw_csrf_token),
            created_at=now,
            expires_at=expires_at,
            ip_address=ip_address[:64] if ip_address else None,
            user_agent=user_agent[:300] if user_agent else None,
        )
        self.db.add(session_row)
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="USER_LOGIN",
                entity_type="user_session",
                entity_id=str(user.id),
                details_json={"session_expires_at": expires_at.isoformat()},
                ip_address=ip_address[:64] if ip_address else None,
            )
        )
        self.db.commit()
        self.db.refresh(session_row)
        return session_row, raw_session_token, raw_csrf_token

    def get_active_session(self, raw_token: str | None) -> tuple[User, UserSession] | None:
        if not raw_token:
            return None
        token_digest = hash_token(raw_token)
        row = self.db.scalars(
            select(UserSession).where(UserSession.token_hash == token_digest)
        ).first()
        if row is None:
            return None
        if row.revoked_at is not None:
            return None
        if _ensure_utc(row.expires_at) <= utc_now():
            return None
        user = self.db.get(User, row.user_id)
        if user is None or not user.is_active:
            return None
        return user, row

    def verify_csrf(self, session_row: UserSession, header_token: str | None) -> bool:
        if not header_token:
            return False
        return constant_time_equal(session_row.csrf_token_hash, hash_token(header_token))

    def revoke_session(self, session_row: UserSession, *, actor_id: str) -> None:
        session_row.revoked_at = utc_now()
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=actor_id,
                action="USER_LOGOUT",
                entity_type="user_session",
                entity_id=str(session_row.id),
                details_json={},
            )
        )
        self.db.commit()

    def change_password(
        self,
        user: User,
        current_session: UserSession,
        *,
        current_password: str,
        new_password: str,
    ) -> None:
        if not verify_password(current_password, user.password_hash):
            raise AppError(
                "Current password is incorrect.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="INVALID_CURRENT_PASSWORD",
            )
        pw_errors = validate_password_strength(new_password)
        if pw_errors:
            raise AppError(
                "New password does not meet security requirements.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="WEAK_PASSWORD",
                details=pw_errors,
            )

        user.password_hash = hash_password(new_password)
        now = utc_now()
        # Revoke all other sessions on password change.
        other_sessions = list(
            self.db.scalars(
                select(UserSession).where(
                    UserSession.user_id == user.id,
                    UserSession.id != current_session.id,
                    UserSession.revoked_at.is_(None),
                )
            ).all()
        )
        for sess in other_sessions:
            sess.revoked_at = now

        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="PASSWORD_CHANGED",
                entity_type="user",
                entity_id=str(user.id),
                details_json={"other_sessions_revoked": len(other_sessions)},
            )
        )
        self.db.commit()

