"""Demo account for local demos (python -m app.scripts.seed)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import AuthIdentity, AuthProvider, User
from app.auth.service import normalize_email
from app.core.config import get_settings
from app.core.security import hash_password


def seed_demo_user(session: Session) -> int:
    """Create the demo user if missing. Needs DEMO_USER_PASSWORD in .env; otherwise skipped."""
    settings = get_settings()
    if settings.demo_user_password is None:
        return 0
    email = normalize_email(settings.demo_user_email)
    if session.scalar(select(User.id).where(User.login_email == email)) is not None:
        return 0
    user = User(login_email=email)
    session.add(user)
    session.flush()
    session.add(
        AuthIdentity(
            user_id=user.id,
            provider=AuthProvider.PASSWORD,
            provider_user_id=str(user.id),
            password_hash=hash_password(settings.demo_user_password.get_secret_value()),
            email=email,
        )
    )
    return 1
