"""Poll for reminders in a dedicated process: python -m app.notifications.worker."""

import logging
import time

from app.core.db import SessionFactory, get_engine
from app.core.mail import get_mailer
from app.notifications.service import run_once

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            with SessionFactory(bind=get_engine()) as db:
                run_once(db, get_mailer())
        except Exception as exc:
            # Never log SQL parameters, addresses or notification content.
            logger.error("notification worker cycle failed: %s", type(exc).__name__)
        time.sleep(60)


if __name__ == "__main__":
    main()
