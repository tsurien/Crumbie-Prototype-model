"""Insert demo data. Safe to run any number of times (idempotent).

Usage (from backend/): python -m app.scripts.seed
Refuses to run when APP_ENV=prod.

Each later step registers a seeder in SEEDERS. A seeder must look rows up by a fixed natural
key (e.g. the demo user's email) and only insert what is missing, then return how many rows
it created. Running the script twice must create nothing the second time.
"""

import sys
from collections.abc import Callable, Sequence

from sqlalchemy.orm import Session

from app.auth.seed import seed_demo_user
from app.chat.seed import seed_demo_chat
from app.core.config import get_settings
from app.core.db import SessionFactory, get_engine
from app.pets.seed import seed_demo_pet

Seeder = Callable[[Session], int]

# (name, function) in dependency order.
SEEDERS: list[tuple[str, Seeder]] = [
    ("demo_user", seed_demo_user),  # step 3
    ("demo_pet", seed_demo_pet),  # step 4
    ("demo_chat", seed_demo_chat),  # step 6: conversation + 3 activities
]


def run_seeders(
    session: Session, seeders: Sequence[tuple[str, Seeder]] = SEEDERS
) -> dict[str, int]:
    created: dict[str, int] = {}
    for name, seeder in seeders:
        created[name] = seeder(session)
        session.flush()
    return created


def main() -> int:
    settings = get_settings()
    if settings.is_prod:
        print("APP_ENV=prod에서는 실행할 수 없습니다.")
        return 2
    with SessionFactory(bind=get_engine()) as session:
        created = run_seeders(session)
        session.commit()
    if not created:
        print("등록된 시드가 없습니다.")
    for name, count in created.items():
        print(f"{name}: {count}건 추가")
    return 0


if __name__ == "__main__":
    sys.exit(main())
