"""FastAPI authentication and CSRF protection dependencies."""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.auth import User, UserSession
from app.services.auth_service import AuthService

_SAFE_HTTP_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> tuple[User, UserSession]:
    """Validate HttpOnly session cookie and enforce double-submit CSRF on mutating calls."""
    raw_token = request.cookies.get(settings.auth_session_cookie_name)
    auth_service = AuthService(db, settings=settings)
    result = auth_service.get_active_session(raw_token)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required or session expired.",
        )

    user, session_row = result
    if settings.auth_csrf_enabled and request.method not in _SAFE_HTTP_METHODS:
        csrf_header = request.headers.get(settings.auth_csrf_header_name)
        if not auth_service.verify_csrf(session_row, csrf_header):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token.",
            )

    return user, session_row


def get_current_user(
    pair: tuple[User, UserSession] = Depends(get_current_session),
) -> User:
    """Return the authenticated User model for protected endpoints."""
    return pair[0]

