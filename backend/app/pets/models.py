"""Pet profile (step 4). One per account in P0~P2 (FR-004), enforced by UNIQUE(user_id)."""

from datetime import date
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, OwnedByUserMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.pets.age import MAX_MONTHS, MAX_YEARS, AgeUnit

NAME_MAX_LENGTH = 20


class Species(StrEnum):
    DOG = "dog"
    CAT = "cat"


class PetStatus(StrEnum):
    """P2 (FR-069). Always LIVING until then and never exposed by the API."""

    LIVING = "living"
    MOVED = "moved"
    DECEASED = "deceased"


def _in(values: type[StrEnum], column: str) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in values)})"


class Pet(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    __tablename__ = "pets"
    __table_args__ = (
        # One pet per account in P0~P2 (FR-004). P3 drops this constraint (DECISIONS.md S4-01).
        UniqueConstraint("user_id"),
        CheckConstraint(_in(Species, "species"), name="species"),
        CheckConstraint(_in(AgeUnit, "age_unit"), name="age_unit"),
        CheckConstraint(_in(PetStatus, "status"), name="status"),
        CheckConstraint(
            f"age_value >= 0 AND ((age_unit = 'year' AND age_value <= {MAX_YEARS}) "
            f"OR (age_unit = 'month' AND age_value <= {MAX_MONTHS}))",
            name="age_range",
        ),
        CheckConstraint(f"char_length(name) BETWEEN 1 AND {NAME_MAX_LENGTH}", name="name_length"),
    )

    name: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH), nullable=False)
    species: Mapped[str] = mapped_column(String(10), nullable=False)
    age_value: Mapped[int] = mapped_column(Integer, nullable=False)
    age_unit: Mapped[str] = mapped_column(String(10), nullable=False)
    # Business-time (Asia/Seoul) date the age was entered (planning doc 1.2).
    age_reference_date: Mapped[date] = mapped_column(Date, nullable=False)
    birth_date: Mapped[date | None] = mapped_column(Date)
    adoption_date: Mapped[date | None] = mapped_column(Date)
    profile_photo_key: Mapped[str | None] = mapped_column(String(255))  # step 7
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=PetStatus.LIVING, server_default=PetStatus.LIVING
    )
