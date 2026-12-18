import pytest
from sqlalchemy import create_engine, pool, text
from sqlalchemy.orm import Session

from app.core.config import Environment, Settings
from app.core.db_admin import UnsafeEnvironmentError, drop_database, reset_database
from app.core.migrations import head_revision
from app.scripts import reset_db
from app.scripts.seed import run_seeders


def test_seed_runner_is_idempotent_with_get_or_create_seeders(db_session: Session) -> None:
    db_session.execute(text("CREATE TEMP TABLE demo (key text PRIMARY KEY)"))

    def demo_seeder(session: Session) -> int:
        existing = session.scalar(text("SELECT count(*) FROM demo WHERE key = 'demo'"))
        if existing:
            return 0
        session.execute(text("INSERT INTO demo (key) VALUES ('demo')"))
        return 1

    seeders = [("demo", demo_seeder)]
    assert run_seeders(db_session, seeders) == {"demo": 1}
    assert run_seeders(db_session, seeders) == {"demo": 0}
    assert db_session.scalar(text("SELECT count(*) FROM demo")) == 1


def test_seed_runner_without_seeders_does_nothing(db_session: Session) -> None:
    assert run_seeders(db_session, []) == {}


def test_reset_database_rebuilds_schema(settings: Settings) -> None:
    name = f"{settings.database_name}_reset"
    try:
        reset_database(settings, name)
        engine = create_engine(settings.database_url(name), poolclass=pool.NullPool)
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE leftover (id int)"))
        engine.dispose()

        reset_database(settings, name)
        engine = create_engine(settings.database_url(name), poolclass=pool.NullPool)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT to_regclass('public.leftover')")) is None
            version = connection.scalar(text("SELECT version_num FROM alembic_version"))
            assert version == head_revision()
        engine.dispose()
    finally:
        drop_database(settings, name)


def test_reset_refuses_in_prod() -> None:
    prod = Settings(_env_file=None, app_env=Environment.PROD, jwt_secret="x" * 40)
    with pytest.raises(UnsafeEnvironmentError):
        reset_database(prod, "anything")


def test_reset_script_requires_yes_flag(capsys: pytest.CaptureFixture[str]) -> None:
    assert reset_db.main([]) == 1
    assert "--yes" in capsys.readouterr().out


def test_seeded_demo_account_can_log_in_and_has_pet(
    client, db_session: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic import SecretStr

    from app.scripts.seed import SEEDERS

    monkeypatch.setattr(settings, "demo_user_password", SecretStr("demo-pass-1"))
    assert run_seeders(db_session, SEEDERS) == {"demo_user": 1, "demo_pet": 1, "demo_chat": 4}
    assert run_seeders(db_session, SEEDERS) == {"demo_user": 0, "demo_pet": 0, "demo_chat": 0}

    login = client.post(
        "/api/v1/auth/login",
        json={"email": settings.demo_user_email, "password": "demo-pass-1"},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    pets = client.get("/api/v1/pets", headers=headers).json()["items"]
    assert [pet["name"] for pet in pets] == ["초코"]
    activities = client.get(f"/api/v1/pets/{pets[0]['id']}/activities", headers=headers).json()
    assert [a["type"] for a in activities["items"]] == ["walk", "grooming", "vet"]
    assert all(a["source_message_id"] for a in activities["items"])
