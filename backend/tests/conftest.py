"""Shared fixtures.

Database strategy (DECISIONS.md S2-04):
- Once per test session the test database (<POSTGRES_DB>_test) is dropped, recreated and
  migrated to head, so every run starts from the real schema.
- Each test gets a connection with an open transaction that is rolled back at the end.
  Code under test may call session.commit(); it only releases a savepoint.
"""

import os
import tempfile

os.environ["APP_ENV"] = "test"  # must be set before app modules read settings
os.environ["CLEANUP_INTERVAL_SECONDS"] = "0"
# Uploaded files of the whole test run go to a throwaway folder (step 7).
os.environ["STORAGE_LOCAL_PATH"] = tempfile.mkdtemp(prefix="crumbie-test-storage-")

from collections.abc import Iterator

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, get_db
from app.core.db_admin import reset_database
from app.core.mail import MemoryMailer, get_mailer
from app.main import create_app


@pytest.fixture(scope="session")
def settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()


@pytest.fixture(scope="session")
def test_database(settings: Settings) -> str:
    """Fresh test database at migration head. Fails with a hint if Postgres is down."""
    try:
        return reset_database(settings)
    except psycopg.OperationalError as exc:
        pytest.fail(
            "Postgres에 연결할 수 없어요. `docker compose up -d postgres`로 DB를 먼저 띄우고 "
            f".env의 POSTGRES_* 값을 확인하세요. ({type(exc).__name__})",
            pytrace=False,
        )


@pytest.fixture(scope="session")
def db_engine(settings: Settings, test_database: str) -> Iterator[Engine]:
    engine = create_db_engine(settings)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    """Session inside an outer transaction that is always rolled back."""
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def mailer() -> MemoryMailer:
    return MemoryMailer()


@pytest.fixture
def app(db_session: Session, mailer: MemoryMailer) -> Iterator[FastAPI]:
    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session
    application.dependency_overrides[get_mailer] = lambda: mailer
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # raise_server_exceptions=False so 500 responses can be asserted like a real client sees them.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
