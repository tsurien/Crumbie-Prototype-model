"""Background cleanup of temporary medical documents (NFR-007).

A small thread started with the app. Every few minutes it expires unreviewed documents and
deletes their originals. The API also runs the same cleanup on each upload and status read, so
nothing depends on this thread alone.
"""

import logging
import threading
from collections.abc import Callable

from app.care import documents
from app.core.db import SessionFactory, get_engine
from app.core.models import utcnow
from app.core.storage import get_storage

logger = logging.getLogger(__name__)


def run_once() -> int:
    with SessionFactory(bind=get_engine()) as db:
        return documents.cleanup_expired(db, get_storage(), utcnow())


def start(interval_seconds: int) -> Callable[[], None]:
    """Start the loop. Returns a function that stops it. 0 = do not start."""
    if interval_seconds <= 0:
        return lambda: None
    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(interval_seconds):
            try:
                count = run_once()
                if count:
                    logger.info("expired temp documents", extra={"jobs": {"expired": count}})
            except Exception:
                logger.exception("temp document cleanup failed")

    thread = threading.Thread(target=loop, name="temp-document-cleanup", daemon=True)
    thread.start()
    return stop.set
