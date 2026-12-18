"""keep one weight per pet per day (data only)

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Older rows of the same pet and day are dropped; the newest one stays.
    op.execute(
        """
        DELETE FROM weight_measurements w USING (
            SELECT id, row_number() OVER (
                PARTITION BY pet_id, measured_on ORDER BY created_at DESC, id DESC
            ) AS rn FROM weight_measurements
        ) d WHERE w.id = d.id AND d.rn > 1
        """
    )


def downgrade() -> None:
    pass  # deleted duplicates cannot be restored
