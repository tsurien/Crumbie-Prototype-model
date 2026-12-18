"""Create, drop and reset whole databases. Local development and tests only."""

import psycopg
from psycopg import sql
from sqlalchemy import create_engine, pool

from app.core.config import Settings
from app.core.migrations import upgrade_head


class UnsafeEnvironmentError(RuntimeError):
    pass


def _admin_connection(settings: Settings) -> psycopg.Connection:
    # Connect to the maintenance database; a database cannot drop itself.
    return psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        dbname="postgres",
        connect_timeout=settings.db_connect_timeout_seconds,
        autocommit=True,
    )


def recreate_database(settings: Settings, name: str) -> None:
    """Drop (closing open connections) and create an empty database."""
    if settings.is_prod:
        raise UnsafeEnvironmentError("refusing to drop a database in prod")
    with _admin_connection(settings) as connection:
        connection.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def drop_database(settings: Settings, name: str) -> None:
    if settings.is_prod:
        raise UnsafeEnvironmentError("refusing to drop a database in prod")
    with _admin_connection(settings) as connection:
        connection.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )


def reset_database(settings: Settings, name: str | None = None) -> str:
    """Empty the database and apply every migration. Returns the database name."""
    name = name or settings.database_name
    recreate_database(settings, name)
    engine = create_engine(settings.database_url(name), poolclass=pool.NullPool)
    try:
        with engine.begin() as connection:
            upgrade_head(connection)
    finally:
        engine.dispose()
    return name
