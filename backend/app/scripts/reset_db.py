"""Delete everything in the local database and re-apply all migrations.

Usage (from backend/): python -m app.scripts.reset_db --yes
Refuses to run when APP_ENV=prod.
"""

import argparse
import sys

from app.core.config import get_settings
from app.core.db_admin import UnsafeEnvironmentError, reset_database


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="로컬 DB를 지우고 마이그레이션을 처음부터 적용합니다."
    )
    parser.add_argument("--yes", action="store_true", help="확인 없이 실행 (데이터가 모두 지워짐)")
    args = parser.parse_args(argv)

    settings = get_settings()
    if not args.yes:
        print(f"'{settings.database_name}' DB의 데이터가 모두 지워집니다.")
        print("계속하려면 --yes를 붙이세요.")
        return 1
    try:
        name = reset_database(settings)
    except UnsafeEnvironmentError:
        print("APP_ENV=prod에서는 실행할 수 없습니다.")
        return 2
    print(f"'{name}' DB를 초기화하고 마이그레이션을 적용했습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
