"""Migrations, mixins, naming conventions and per-test rollback."""

import uuid
from collections.abc import Iterator
from datetime import UTC

import pytest
from sqlalchemy import Engine, ForeignKey, String, create_engine, func, inspect, pool, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.core.config import Settings
from app.core.db_admin import drop_database, recreate_database
from app.core.migrations import downgrade_base, head_revision, upgrade_head
from app.core.models import (
    NAMING_CONVENTION,
    OwnedByPetMixin,
    OwnedByUserMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

# --- migrations -----------------------------------------------------------------


def test_head_has_vector_extension_and_knowledge_schema(db_session: Session) -> None:
    extensions = db_session.scalars(text("SELECT extname FROM pg_extension")).all()
    schemas = db_session.scalars(text("SELECT nspname FROM pg_namespace")).all()
    version = db_session.scalar(text("SELECT version_num FROM alembic_version"))
    assert "vector" in extensions
    assert "knowledge" in schemas
    assert version == head_revision()


def test_migrations_upgrade_downgrade_upgrade(settings: Settings) -> None:
    name = f"{settings.database_name}_roundtrip"
    recreate_database(settings, name)
    engine = create_engine(settings.database_url(name), poolclass=pool.NullPool)
    try:
        for step in (upgrade_head, downgrade_base, upgrade_head):
            with engine.begin() as connection:
                step(connection)
        with engine.connect() as connection:
            version = connection.scalar(text("SELECT version_num FROM alembic_version"))
            assert version == head_revision()
            assert connection.scalar(text("SELECT to_regnamespace('knowledge')")) is not None
    finally:
        engine.dispose()
        drop_database(settings, name)


# --- mixins on throwaway tables -----------------------------------------------------
# Defined on a separate metadata and created inside the rolled-back test transaction, in a
# private schema put first on search_path, so they never clash with real tables.


class _TestBase(DeclarativeBase):
    pass


_TestBase.metadata.naming_convention = NAMING_CONVENTION


class _User(UUIDPrimaryKeyMixin, TimestampMixin, _TestBase):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(100), unique=True)


class _Pet(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, _TestBase):
    __tablename__ = "pets"
    name: Mapped[str] = mapped_column(String(50))


class _Note(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, _TestBase):
    __tablename__ = "notes"
    text_value: Mapped[str] = mapped_column(String(200))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("notes.id", ondelete="SET NULL"))


@pytest.fixture
def mixin_session(db_session: Session) -> Iterator[Session]:
    db_session.execute(text("CREATE SCHEMA mixin_test"))
    db_session.execute(text("SET LOCAL search_path TO mixin_test"))
    _TestBase.metadata.create_all(db_session.connection())
    yield db_session


def test_uuid7_primary_keys_are_time_ordered(mixin_session: Session) -> None:
    users = [_User(email=f"u{i}@example.com") for i in range(3)]
    mixin_session.add_all(users)
    mixin_session.flush()
    ids = [user.id for user in users]
    assert all(isinstance(value, uuid.UUID) and value.version == 7 for value in ids)
    assert ids == sorted(ids)


def test_timestamps_are_timezone_aware_utc(mixin_session: Session) -> None:
    user = _User(email="t@example.com")
    mixin_session.add(user)
    mixin_session.flush()
    mixin_session.refresh(user)
    assert user.created_at.tzinfo is not None
    assert user.created_at.utcoffset() == UTC.utcoffset(None)
    assert user.updated_at >= user.created_at

    columns = {c["name"]: c for c in inspect(mixin_session.connection()).get_columns("users")}
    assert columns["created_at"]["type"].timezone is True
    assert columns["updated_at"]["type"].timezone is True


def test_update_refreshes_updated_at(mixin_session: Session) -> None:
    user = _User(email="before@example.com")
    mixin_session.add(user)
    mixin_session.flush()
    statements: list[str] = []

    from sqlalchemy import event

    @event.listens_for(mixin_session.connection(), "before_cursor_execute")
    def _capture(conn, cursor, statement, params, context, executemany):
        statements.append(statement)

    user.email = "after@example.com"
    mixin_session.flush()
    update = next(s for s in statements if s.startswith("UPDATE users"))
    assert "updated_at=now()" in update.replace(" ", "")


def test_deleting_user_cascades_to_owned_rows(mixin_session: Session) -> None:
    user = _User(email="owner@example.com")
    mixin_session.add(user)
    mixin_session.flush()
    pet = _Pet(name="초코", user_id=user.id)
    mixin_session.add(pet)
    mixin_session.flush()
    mixin_session.add(_Note(text_value="산책", user_id=user.id, pet_id=pet.id))
    mixin_session.flush()

    mixin_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id})
    assert mixin_session.scalar(select(func.count()).select_from(_Pet)) == 0
    assert mixin_session.scalar(select(func.count()).select_from(_Note)) == 0


def test_constraint_names_follow_convention(mixin_session: Session) -> None:
    inspector = inspect(mixin_session.connection())
    assert inspector.get_pk_constraint("users")["name"] == "pk_users"
    assert {fk["name"] for fk in inspector.get_foreign_keys("pets")} == {"fk_pets_user_id_users"}
    assert {fk["name"] for fk in inspector.get_foreign_keys("notes")} == {
        "fk_notes_user_id_users",
        "fk_notes_pet_id_pets",
        "fk_notes_parent_id_notes",
    }
    assert {uq["name"] for uq in inspector.get_unique_constraints("users")} == {"uq_users_email"}
    assert "ix_pets_user_id" in {ix["name"] for ix in inspector.get_indexes("pets")}
    rules = {
        fk["name"]: fk["options"].get("ondelete") for fk in inspector.get_foreign_keys("notes")
    }
    assert rules == {
        "fk_notes_user_id_users": "CASCADE",
        "fk_notes_pet_id_pets": "CASCADE",
        "fk_notes_parent_id_notes": "SET NULL",
    }


# --- per-test rollback ----------------------------------------------------------------


@pytest.mark.parametrize("run", [1, 2])
def test_each_test_starts_clean(mixin_session: Session, run: int) -> None:
    # Runs twice: if the first run leaked, CREATE SCHEMA in the fixture or the count would fail.
    assert mixin_session.scalar(select(func.count()).select_from(_User)) == 0
    mixin_session.add(_User(email=f"run{run}@example.com"))
    mixin_session.commit()  # only releases a savepoint inside the outer transaction
    assert mixin_session.scalar(select(func.count()).select_from(_User)) == 1


def test_committed_rows_are_invisible_to_other_connections(
    mixin_session: Session, db_engine: Engine
) -> None:
    mixin_session.add(_User(email="hidden@example.com"))
    mixin_session.commit()
    with db_engine.connect() as other:
        assert other.scalar(text("SELECT to_regnamespace('mixin_test')")) is None
