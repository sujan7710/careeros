"""Authentication endpoints: owner initialization, login, logout, current user, password change."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_session
from app.core.config import Settings, get_settings
from app.core.rate_limiter import RateLimiterUnavailableError, RedisLoginRateLimiter
from app.core.security import constant_time_equal
from app.database.session import get_db
from app.models.auth import User, UserSession
from app.schemas.auth import (
    AuthSessionResponse,
    ChangePasswordRequest,
    InitializeOwnerRequest,
    LoginRequest,
    UserResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_auth_cookies(
    response: Response,
    settings: Settings,
    raw_session_token: str,
    raw_csrf_token: str,
) -> None:
    max_age = settings.auth_session_ttl_hours * 3600
    response.set_cookie(
        key=settings.auth_session_cookie_name,
        value=raw_session_token,
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=settings.auth_csrf_cookie_name,
        value=raw_csrf_token,
        httponly=False,
        secure=settings.effective_cookie_secure,
        samesite="lax",
        max_age=max_age,
        path="/",
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=settings.auth_session_cookie_name, path="/")
    response.delete_cookie(key=settings.auth_csrf_cookie_name, path="/")


@router.post(
    "/initialize-owner",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initialize the single owner account (gated by OWNER_INIT_TOKEN; usable only once)",
)
def initialize_owner(
    payload: InitializeOwnerRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    # Require explicit server-side setup token so this endpoint is never open by default.
    setup_header = request.headers.get("X-Setup-Token")
    if not settings.owner_init_token or not constant_time_equal(
        setup_header, settings.owner_init_token
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner initialization requires a valid X-Setup-Token matching OWNER_INIT_TOKEN.",
        )

    svc = AuthService(db, settings=settings)
    user = svc.initialize_owner(
        email=payload.email,
        username=payload.username,
        password=payload.password,
    )
    session_row, raw_session, raw_csrf = svc.create_session(
        user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    _set_auth_cookies(response, settings, raw_session, raw_csrf)
    return AuthSessionResponse(
        user=UserResponse.model_validate(user),
        session_expires_at=session_row.expires_at,
        csrf_token=raw_csrf,
    )


@router.post(
    "/login",
    response_model=AuthSessionResponse,
    summary="Authenticate using email/username and password",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    client_ip = request.client.host if request.client else "unknown"
    limiter_key = f"{client_ip}:{payload.identifier.strip().lower()}"
    limiter = RedisLoginRateLimiter(
        redis_url=settings.redis_url,
        max_attempts=settings.auth_login_max_attempts,
        window_seconds=settings.auth_login_window_seconds,
        fail_closed=settings.effective_rate_limit_fail_closed,
    )

    try:
        allowed, retry_after = limiter.check_allowed(limiter_key)
    except RateLimiterUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    svc = AuthService(db, settings=settings)
    user = svc.authenticate_user(payload.identifier, payload.password)
    if user is None:
        try:
            limiter.record_failure(limiter_key)
        except RateLimiterUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )

    limiter.reset(limiter_key)
    session_row, raw_session, raw_csrf = svc.create_session(
        user,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
    )
    _set_auth_cookies(response, settings, raw_session, raw_csrf)
    return AuthSessionResponse(
        user=UserResponse.model_validate(user),
        session_expires_at=session_row.expires_at,
        csrf_token=raw_csrf,
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current session and clear auth cookies",
)
def logout(
    response: Response,
    pair: tuple[User, UserSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    user, session_row = pair
    AuthService(db, settings=settings).revoke_session(session_row, actor_id=str(user.id))
    _clear_auth_cookies(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Return the currently authenticated user",
)
def get_me(
    pair: tuple[User, UserSession] = Depends(get_current_session),
) -> UserResponse:
    user, _session = pair
    return UserResponse.model_validate(user)


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change password and revoke all other active sessions",
)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    pair: tuple[User, UserSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    user, session_row = pair
    AuthService(db, settings=settings).change_password(
        user,
        session_row,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response

