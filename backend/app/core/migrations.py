"""Run Alembic from Python (tests, reset script)."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection

BACKEND_DIR = Path(__file__).resolve().parents[2]


def alembic_config(connection: Connection | None = None) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    # Programmatic runs must not reconfigure application logging.
    config.attributes["skip_logging_config"] = True
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def head_revision() -> str:
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    assert head is not None  # noqa: S101
    return head


def upgrade_head(connection: Connection | None = None) -> None:
    command.upgrade(alembic_config(connection), "head")


def downgrade_base(connection: Connection | None = None) -> None:
    command.downgrade(alembic_config(connection), "base")
