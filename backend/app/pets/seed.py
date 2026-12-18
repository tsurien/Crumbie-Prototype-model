"""Demo pet for the demo account (python -m app.scripts.seed)."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.service import normalize_email
from app.core.config import get_settings
from app.core.models import utcnow
from app.core.timeutil import business_date
from app.pets.models import Pet


def seed_demo_pet(session: Session) -> int:
    """Give the demo user the mock-up pet "초코" if it has none. Needs the demo user."""
    settings = get_settings()
    user = session.scalar(
        select(User).where(User.login_email == normalize_email(settings.demo_user_email))
    )
    if user is None or session.scalar(select(Pet.id).where(Pet.user_id == user.id)):
        return 0
    session.add(
        Pet(
            user_id=user.id,
            name="초코",
            species="dog",
            age_value=3,
            age_unit="year",
            age_reference_date=business_date(utcnow(), settings.business_timezone),
            birth_date=date(2023, 4, 2),
        )
    )
    user.pet_registered_at = utcnow()
    return 1
