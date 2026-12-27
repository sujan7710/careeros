"""Pytest fixtures providing isolated SQLite DB, unauthenticated client, and authenticated owner client."""

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

# Ensure settings load cleanly for tests before importing app modules.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("OWNER_INIT_TOKEN", "test-setup-token-123456")

from app.core.security import login_rate_limiter  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
import app.models  # noqa: F401, E402


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    login_rate_limiter._attempts.clear()
    try:
        import redis
        r = redis.from_url("redis://localhost:6379/0", socket_connect_timeout=0.5)
        keys = r.keys("careeros:auth:rl:*")
        if keys:
            r.delete(*keys)
    except Exception:
        pass


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_careeros.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def anon_client(db_session: Session) -> Generator[TestClient, None, None]:
    """Unauthenticated TestClient for testing 401 rejections, owner init, and login."""
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Authenticated owner TestClient with session cookie and CSRF header pre-wired."""
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        init_res = test_client.post(
            "/api/v1/auth/initialize-owner",
            headers={"X-Setup-Token": os.environ["OWNER_INIT_TOKEN"]},
            json={
                "email": "owner@example.com",
                "username": "owner",
                "password": "StrongOwnerPassword!2026",
            },
        )
        assert init_res.status_code == 201, init_res.text
        csrf_token = init_res.json()["csrf_token"]
        test_client.headers.update({"X-CSRF-Token": csrf_token})
        yield test_client
    app.dependency_overrides.clear()
