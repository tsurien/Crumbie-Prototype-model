"""Alembic environment: DB URL from Settings, all app models, `public` + `knowledge` schemas."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, create_engine, pool

import app.models  # noqa: F401 (registers every table on Base.metadata)
from app.core.config import get_settings
from app.core.models import KNOWLEDGE_SCHEMA, Base

config = context.config

if config.config_file_name is not None and not config.attributes.get("skip_logging_config"):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
MANAGED_SCHEMAS = {None, "public", KNOWLEDGE_SCHEMA}


def include_name(name: str | None, type_: str, parent_names: dict) -> bool:
    # Only compare schemas we own; ignore anything else in the database.
    if type_ == "schema":
        return name in MANAGED_SCHEMAS
    return True


def _configure(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_schemas=True,
        include_name=include_name,
        compare_type=True,
        compare_server_default=True,
        process_revision_directives=_skip_empty_autogenerate,
    )


def _skip_empty_autogenerate(context_, revision, directives) -> None:
    # `alembic revision --autogenerate` with no model changes should not create an empty file.
    if getattr(config.cmd_opts, "autogenerate", False):
        script = directives[0]
        if script.upgrade_ops.is_empty():
            directives[:] = []
            print("No model changes detected; no migration created.")


def run_migrations_offline() -> None:
    context.configure(
        url=get_settings().database_url().render_as_string(hide_password=False),
        target_metadata=target_metadata,
        include_schemas=True,
        include_name=include_name,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure(connection)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(get_settings().database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        _configure(connection)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
