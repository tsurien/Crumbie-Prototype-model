"""Process durable diary generation jobs in a dedicated worker."""

import logging
import time

from app.ai.llm import get_llm
from app.core.db import SessionFactory, get_engine
from app.diaries.service import process_one

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    llm = get_llm()
    while True:
        try:
            with SessionFactory(bind=get_engine()) as db:
                worked = process_one(db, llm)
        except Exception as exc:
            logger.error("diary worker cycle failed: %s", type(exc).__name__)
            worked = False
        if not worked:
            time.sleep(5)


if __name__ == "__main__":
    main()
